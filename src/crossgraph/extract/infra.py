"""Kubernetes, Helm, Docker Compose, and config-based service wiring extractors."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import yaml

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, http_target_hints
from crossgraph.ids import (
    file_id,
    infra_service_id,
    k8s_service_id,
    kafka_topic_id,
    normalize_service_name,
    rabbitmq_queue_id,
)
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

K8S_KINDS = {
    "Deployment",
    "StatefulSet",
    "CronJob",
    "Job",
    "Service",
    "Ingress",
    "ConfigMap",
}
COMPOSE_FILE = re.compile(r"^(?:docker-)?compose.*\.ya?ml$", re.IGNORECASE)
HELM_VALUES = re.compile(r"^values(?:-[\w.-]+)?\.ya?ml$", re.IGNORECASE)
HTTP_URL = re.compile(r"https?://[^\s\"']+", re.IGNORECASE)
PY_ENV_CALL = re.compile(
    r"""(?:httpx|requests|aiohttp)\s*\.\s*(?P<verb>get|post|put|patch|delete)\(\s*(?:f|F)?[\"'](?P<url>[^\"']*(?:os\.getenv|os\.environ|ORDER_|INVENTORY_|SERVICE_URL|API)[^\"']*)[\"']""",
    re.IGNORECASE,
)
PY_ENV_CONCAT = re.compile(
    r"""(?:httpx|requests)\s*\.\s*(?P<verb>get|post|put|patch|delete)\(\s*(?:os\.environ(?:\.get)?\(\s*[\"'](?P<key1>[A-Za-z0-9_]+)[\"']|os\.getenv\(\s*[\"'](?P<key2>[A-Za-z0-9_]+)[\"']|os\.environ\[\s*[\"'](?P<key3>[A-Za-z0-9_]+)[\"']\s*\])[^,\n]*?[\"'](?P<path>/[^\"']+)[\"']""",
    re.IGNORECASE,
)
JS_ENV_TEMPLATE = re.compile(
    r"""(?:fetch|axios\.(?:get|post|put|patch|delete)|ofetch|\$fetch)\(\s*`\$\{(?:process\.env\.)?(?P<key>[A-Za-z_][\w]*)\}(?P<path>/[^`]*)`""",
    re.IGNORECASE,
)
JS_ENV_PROCESS = re.compile(
    r"""(?:fetch|axios\.(?:get|post|put|patch|delete))\(\s*`\$\{process\.env\.(?P<key>[A-Za-z_][\w]*)\}(?P<path>/[^`]*)`""",
    re.IGNORECASE,
)
JAVA_ENV_CALL = re.compile(
    r"""(?:getForObject|getForEntity|postForObject|exchange|get|post)\(\s*(?P<var>[A-Za-z_][\w]*)\s*\+\s*[\"'](?P<path>/[^\"']+)[\"']""",
)
CONFIG_KEY_HINT = re.compile(
    r"(url|uri|host|endpoint|service|topic|queue|broker|bootstrap|database|jdbc|datasource)",
    re.IGNORECASE,
)
TOPIC_KEY = re.compile(r"(topic|subject)", re.IGNORECASE)
QUEUE_KEY = re.compile(r"(queue|routing.?key)", re.IGNORECASE)
SKIP_HOSTS = {
    "localhost",
    "127.0.0.1",
    "0.0.0.0",  # noqa: S104 - hostname alias in scanned configs, not a bind address
    "kafka",
    "postgres",
    "postgresql",
    "mysql",
    "redis",
    "rabbitmq",
    "mongo",
    "mongodb",
}


def extract_infra(ctx: FileContext) -> Extraction:
    result = Extraction()
    name = ctx.path.name
    suffix = ctx.path.suffix.lower()
    if suffix in {".yml", ".yaml"}:
        result.extend(_extract_yaml_infra(ctx))
    if suffix == ".properties" or name.endswith(".properties"):
        result.extend(_extract_properties(ctx))
    if ctx.language in {"python", "javascript", "typescript", "tsx", "java", "kotlin", "go", "csharp"}:
        result.extend(_extract_env_http_clients(ctx))
    if COMPOSE_FILE.match(name) or HELM_VALUES.match(name) or name.lower() == "chart.yaml":
        # YAML extraction already ran; keep the branch for readability.
        pass
    return result


def is_infra_file(path_name: str, relative_path: str = "") -> bool:
    name = path_name.lower()
    relative = relative_path.lower().replace("\\", "/")
    if COMPOSE_FILE.match(path_name) or HELM_VALUES.match(path_name) or name == "chart.yaml":
        return True
    if name.endswith((".yml", ".yaml")) and any(
        part in relative for part in ("/k8s/", "/kubernetes/", "/helm/", "/charts/", "/deploy/", "/manifests/")
    ):
        return True
    return name in {
        "deployment.yaml",
        "deployment.yml",
        "service.yaml",
        "service.yml",
        "ingress.yaml",
        "ingress.yml",
    }


def _extract_yaml_infra(ctx: FileContext) -> Extraction:
    result = Extraction()
    documents = _load_yaml_documents(ctx.source)
    name = ctx.path.name
    if COMPOSE_FILE.match(name) or _looks_like_compose(documents):
        result.extend(_extract_compose(ctx, documents))
    if HELM_VALUES.match(name) or name.lower() in {"chart.yaml", "chart.yml"}:
        result.extend(_extract_helm(ctx, documents))
    for document in documents:
        if isinstance(document, dict) and str(document.get("kind") or "") in K8S_KINDS:
            result.extend(_extract_k8s_document(ctx, document))
    if not result.nodes and _looks_like_app_config(ctx):
        result.extend(_extract_generic_config(ctx, documents))
    return result


def _extract_k8s_document(ctx: FileContext, document: dict[str, Any]) -> Extraction:
    result = Extraction()
    kind = str(document.get("kind") or "")
    metadata = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    spec = document.get("spec") if isinstance(document.get("spec"), dict) else {}
    resource_name = str(metadata.get("name") or ctx.repo)
    owner = file_id(ctx.repo, ctx.relative_path)
    line = _key_line(ctx.source, resource_name)
    if kind == "Service":
        node = _k8s_service_node(resource_name, ctx, line, kind, spec)
        result.nodes.append(node)
        result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.DEFINES, extra={"kind": kind}))
        return result
    service_name = _workload_service_name(resource_name, metadata, spec, kind)
    node = _k8s_service_node(service_name, ctx, line, kind, spec)
    result.nodes.append(node)
    result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.DEFINES, extra={"kind": kind}))
    env_values = _collect_k8s_env(spec, kind)
    config_map = document.get("data") if kind == "ConfigMap" and isinstance(document.get("data"), dict) else {}
    bindings = {**{str(k): str(v) for k, v in config_map.items()}, **env_values}
    if bindings:
        node.extra["config"] = bindings
        _emit_binding_edges(result, ctx, node, bindings)
    if kind == "Ingress":
        paths = _ingress_paths(spec)
        if paths:
            node.extra["ingress_paths"] = paths
            for path, backend in paths:
                backend_node = _k8s_service_node(backend, ctx, line, "IngressBackend", {})
                result.nodes.append(backend_node)
                result.edges.append(
                    Edge(
                        src=node.id,
                        dst=backend_node.id,
                        kind=EdgeKind.DEPENDS_ON,
                        extra={"path": path, "ingress": resource_name},
                    )
                )
    return result


def _extract_compose(ctx: FileContext, documents: list[Any]) -> Extraction:
    result = Extraction()
    owner = file_id(ctx.repo, ctx.relative_path)
    for document in documents:
        if not isinstance(document, dict):
            continue
        services = document.get("services")
        if not isinstance(services, dict):
            continue
        for service_name, spec in services.items():
            if not isinstance(spec, dict):
                spec = {}
            line = _key_line(ctx.source, str(service_name))
            node = _infra_service_node(str(service_name), ctx, line, "compose", spec)
            result.nodes.append(node)
            result.edges.append(
                Edge(src=owner, dst=node.id, kind=EdgeKind.DEFINES, extra={"kind": "compose"})
            )
            bindings = _compose_environment(spec.get("environment"))
            if bindings:
                node.extra["config"] = bindings
                _emit_binding_edges(result, ctx, node, bindings)
            for dependency in _compose_depends_on(spec.get("depends_on")):
                dep_node = _infra_service_node(dependency, ctx, line, "compose", {})
                result.nodes.append(dep_node)
                result.edges.append(
                    Edge(
                        src=node.id,
                        dst=dep_node.id,
                        kind=EdgeKind.DEPENDS_ON,
                        extra={"source": "compose"},
                    )
                )
    return result


def _extract_helm(ctx: FileContext, documents: list[Any]) -> Extraction:
    result = Extraction()
    owner = file_id(ctx.repo, ctx.relative_path)
    app_name = ctx.repo
    for document in documents:
        if not isinstance(document, dict):
            continue
        if ctx.path.name.lower() in {"chart.yaml", "chart.yml"}:
            app_name = str(document.get("name") or app_name)
        flat = _flatten(document)
        line = 1
        node = _infra_service_node(app_name, ctx, line, "helm", {})
        bindings = {key: value for key, value in flat.items() if isinstance(value, str)}
        interesting = {
            key: value
            for key, value in bindings.items()
            if CONFIG_KEY_HINT.search(key) or HTTP_URL.search(value) or _looks_like_service_host(value)
        }
        if interesting:
            node.extra["config"] = interesting
        result.nodes.append(node)
        result.edges.append(Edge(src=owner, dst=node.id, kind=EdgeKind.DEFINES, extra={"kind": "helm"}))
        _emit_binding_edges(result, ctx, node, interesting or bindings)
    return result


def _extract_properties(ctx: FileContext) -> Extraction:
    values: dict[str, str] = {}
    for raw in ctx.source.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        if "=" in line:
            key, value = line.split("=", 1)
        elif ":" in line:
            key, value = line.split(":", 1)
        else:
            continue
        values[key.strip()] = value.strip().strip("'\"")
    return _emit_config_service(ctx, values, "properties")


def _extract_generic_config(ctx: FileContext, documents: list[Any]) -> Extraction:
    flat: dict[str, str] = {}
    for document in documents:
        if isinstance(document, dict):
            flat.update({key: value for key, value in _flatten(document).items() if isinstance(value, str)})
    return _emit_config_service(ctx, flat, "config")


def _emit_config_service(ctx: FileContext, values: dict[str, str], source: str) -> Extraction:
    result = Extraction()
    interesting = {
        key: value
        for key, value in values.items()
        if CONFIG_KEY_HINT.search(key) or HTTP_URL.search(str(value))
    }
    if not interesting:
        return result
    node = _infra_service_node(ctx.repo, ctx, 1, source, {})
    node.extra["config"] = interesting
    result.nodes.append(node)
    result.edges.append(
        Edge(
            src=file_id(ctx.repo, ctx.relative_path),
            dst=node.id,
            kind=EdgeKind.DEFINES,
            extra={"kind": source},
        )
    )
    _emit_binding_edges(result, ctx, node, interesting)
    return result


def _extract_env_http_clients(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    _extract_js_env_clients(ctx, result, source)
    _extract_python_env_clients(ctx, result, source)
    _extract_java_env_clients(ctx, result, source)
    return result


def _extract_js_env_clients(ctx: FileContext, result: Extraction, source: str) -> None:
    for pattern in (JS_ENV_PROCESS, JS_ENV_TEMPLATE):
        for match in pattern.finditer(source):
            key = match.group("key")
            path = match.group("path") or "/"
            method = _method_from_call(match.group(0))
            url = f"${{{key}}}{path}"
            node = add_client_call(
                result,
                ctx,
                method,
                url,
                source[: match.start()].count("\n") + 1,
                "env-http",
            )
            if node is not None:
                node.extra["config_key"] = key
                node.extra.update(http_target_hints(url))
                node.extra["config_key"] = key


def _extract_python_env_clients(ctx: FileContext, result: Extraction, source: str) -> None:
    for match in PY_ENV_CONCAT.finditer(source):
        key = match.group("key1") or match.group("key2") or match.group("key3")
        path = match.group("path")
        method = match.group("verb").upper()
        url = f"${{{key}}}{path}"
        node = add_client_call(
            result,
            ctx,
            method,
            url,
            source[: match.start()].count("\n") + 1,
            "env-http",
        )
        if node is not None and key:
            node.extra["config_key"] = key
    for match in PY_ENV_CALL.finditer(source):
        url = match.group("url")
        node = add_client_call(
            result,
            ctx,
            match.group("verb").upper(),
            url,
            source[: match.start()].count("\n") + 1,
            "env-http",
        )
        if node is not None:
            hints = http_target_hints(url)
            node.extra.update(hints)


def _extract_java_env_clients(ctx: FileContext, result: Extraction, source: str) -> None:
    aliases = _java_value_aliases(source)
    for match in JAVA_ENV_CALL.finditer(source):
        var = match.group("var")
        key = aliases.get(var)
        path = match.group("path")
        url = f"${{{key}}}{path}" if key else f"{var}{path}"
        node = add_client_call(
            result,
            ctx,
            "GET",
            url,
            source[: match.start()].count("\n") + 1,
            "env-http",
        )
        if node is not None and key:
            node.extra["config_key"] = key


def _emit_binding_edges(
    result: Extraction,
    ctx: FileContext,
    owner: Node,
    bindings: dict[str, str],
) -> None:
    for key, value in bindings.items():
        target = _service_from_value(value)
        if target and target not in SKIP_HOSTS and target != normalize_service_name(owner.name):
            target_node = _infra_service_node(target, ctx, 1, "resolved", {})
            # Prefer a Kubernetes service node when the owner is Kubernetes.
            if owner.kind == NodeKind.K8S_SERVICE:
                target_node = _k8s_service_node(target, ctx, 1, "ResolvedService", {})
                target_node.repo = None
            result.nodes.append(target_node)
            result.edges.append(
                Edge(
                    src=owner.id,
                    dst=target_node.id,
                    kind=EdgeKind.DEPENDS_ON,
                    extra={"config_key": key, "value": value},
                )
            )
        topic = _topic_from_binding(key, value)
        if topic:
            topic_node = Node(
                id=kafka_topic_id(topic),
                kind=NodeKind.KAFKA_TOPIC,
                name=topic,
                qualified_name=topic,
            )
            result.nodes.append(topic_node)
            result.edges.append(
                Edge(
                    src=owner.id,
                    dst=topic_node.id,
                    kind=EdgeKind.KAFKA_PRODUCES,
                    extra={"config_key": key, "infra": True},
                )
            )
        queue = _queue_from_binding(key, value)
        if queue:
            queue_node = Node(
                id=rabbitmq_queue_id(queue),
                kind=NodeKind.RABBITMQ_QUEUE,
                name=queue,
                qualified_name=queue,
            )
            result.nodes.append(queue_node)
            result.edges.append(
                Edge(
                    src=owner.id,
                    dst=queue_node.id,
                    kind=EdgeKind.RABBITMQ_PUBLISHES,
                    extra={"config_key": key, "infra": True},
                )
            )


def _k8s_service_node(
    name: str,
    ctx: FileContext,
    line: int,
    kind: str,
    spec: dict[str, Any],
) -> Node:
    normalized = normalize_service_name(name)
    ports = _k8s_ports(spec)
    return Node(
        id=k8s_service_id(normalized),
        kind=NodeKind.K8S_SERVICE,
        name=normalized,
        qualified_name=normalized,
        repo=ctx.repo,
        path=ctx.relative_path,
        start_line=line,
        extra={"k8s_kind": kind, "ports": ports, "resource": name},
    )


def _infra_service_node(
    name: str,
    ctx: FileContext,
    line: int,
    source: str,
    spec: dict[str, Any],
) -> Node:
    normalized = normalize_service_name(name)
    extra: dict[str, Any] = {"source": source, "resource": name}
    ports = spec.get("ports") if isinstance(spec, dict) else None
    if ports:
        extra["ports"] = ports
    return Node(
        id=infra_service_id(normalized),
        kind=NodeKind.INFRA_SERVICE,
        name=normalized,
        qualified_name=normalized,
        repo=ctx.repo,
        path=ctx.relative_path,
        start_line=line,
        extra=extra,
    )


def _collect_k8s_env(spec: dict[str, Any], kind: str) -> dict[str, str]:
    containers = _k8s_containers(spec, kind)
    values: dict[str, str] = {}
    for container in containers:
        env = container.get("env") if isinstance(container, dict) else None
        if not isinstance(env, list):
            continue
        for item in env:
            if not isinstance(item, dict) or "name" not in item:
                continue
            if "value" in item and item["value"] is not None:
                values[str(item["name"])] = str(item["value"])
            value_from = item.get("valueFrom")
            if isinstance(value_from, dict):
                config_ref = value_from.get("configMapKeyRef")
                if isinstance(config_ref, dict) and config_ref.get("key"):
                    values.setdefault(str(item["name"]), str(config_ref.get("key")))
    return values


def _k8s_containers(spec: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    template = spec.get("template") if isinstance(spec.get("template"), dict) else {}
    pod_spec = template.get("spec") if isinstance(template.get("spec"), dict) else {}
    if kind == "CronJob":
        job_template = spec.get("jobTemplate") if isinstance(spec.get("jobTemplate"), dict) else {}
        job_spec = job_template.get("spec") if isinstance(job_template.get("spec"), dict) else {}
        template = job_spec.get("template") if isinstance(job_spec.get("template"), dict) else {}
        pod_spec = template.get("spec") if isinstance(template.get("spec"), dict) else {}
    if kind == "Job":
        pod_spec = spec.get("template", {}).get("spec", {}) if isinstance(spec.get("template"), dict) else spec
        if isinstance(spec.get("template"), dict) and isinstance(spec["template"].get("spec"), dict):
            pod_spec = spec["template"]["spec"]
    containers = pod_spec.get("containers") if isinstance(pod_spec, dict) else None
    if isinstance(containers, list):
        return [item for item in containers if isinstance(item, dict)]
    return []


def _k8s_ports(spec: dict[str, Any]) -> list[Any]:
    ports = spec.get("ports")
    if isinstance(ports, list):
        return ports
    return []


def _workload_service_name(
    resource_name: str,
    metadata: dict[str, Any],
    spec: dict[str, Any],
    kind: str,
) -> str:
    labels = metadata.get("labels") if isinstance(metadata.get("labels"), dict) else {}
    for key in ("app", "app.kubernetes.io/name", "app.kubernetes.io/instance"):
        if labels.get(key):
            return str(labels[key])
    selector = spec.get("selector") if isinstance(spec.get("selector"), dict) else {}
    match_labels = selector.get("matchLabels") if isinstance(selector.get("matchLabels"), dict) else selector
    if isinstance(match_labels, dict):
        for key in ("app", "app.kubernetes.io/name"):
            if match_labels.get(key):
                return str(match_labels[key])
    if kind == "ConfigMap":
        return resource_name
    return resource_name


def _ingress_paths(spec: dict[str, Any]) -> list[tuple[str, str]]:
    paths: list[tuple[str, str]] = []
    rules = spec.get("rules") if isinstance(spec.get("rules"), list) else []
    for rule in rules:
        http = rule.get("http") if isinstance(rule, dict) else None
        if not isinstance(http, dict):
            continue
        for item in http.get("paths") or []:
            if not isinstance(item, dict):
                continue
            path = str(item.get("path") or "/")
            backend = item.get("backend") if isinstance(item.get("backend"), dict) else {}
            service = backend.get("service") if isinstance(backend.get("service"), dict) else {}
            name = service.get("name") or backend.get("serviceName")
            if name:
                paths.append((path, str(name)))
    default_backend = spec.get("defaultBackend") or spec.get("backend")
    if isinstance(default_backend, dict):
        service = default_backend.get("service") if isinstance(default_backend.get("service"), dict) else {}
        name = service.get("name") or default_backend.get("serviceName")
        if name:
            paths.append(("/", str(name)))
    return paths


def _compose_environment(raw: Any) -> dict[str, str]:
    values: dict[str, str] = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            if value is not None:
                values[str(key)] = str(value)
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and "=" in item:
                key, value = item.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def _compose_depends_on(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(item) for item in raw]
    if isinstance(raw, dict):
        return [str(key) for key in raw]
    return []


def service_from_value(value: str) -> str | None:
    text = str(value).strip()
    if not text:
        return None
    url_match = HTTP_URL.search(text)
    candidate = url_match.group(0) if url_match else text
    host = None
    if "://" in candidate:
        scheme = candidate.split("://", 1)[0].lower()
        if scheme not in {"http", "https"}:
            return None
        host = urlparse(candidate).hostname
    elif ".svc" in candidate:
        host = candidate.split("/", 1)[0]
    elif re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*:\d+", candidate):
        host = candidate.split(":", 1)[0]
    elif re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*-service", candidate):
        host = candidate
    if not host:
        return None
    normalized = normalize_service_name(host)
    if normalized in SKIP_HOSTS or normalized == "unnamed":
        return None
    if host.count(".") >= 2 and ".svc" not in host and not host.endswith(".local"):
        # Likely a public DNS name rather than a cluster service.
        return None
    return normalized


def _service_from_value(value: str) -> str | None:
    return service_from_value(value)


def _looks_like_service_host(value: str) -> bool:
    return _service_from_value(value) is not None


def _topic_from_binding(key: str, value: str) -> str | None:
    if not TOPIC_KEY.search(key):
        return None
    topic = value.strip()
    if not topic or "://" in topic or topic.startswith("${"):
        return None
    if any(token in topic for token in (" ", "/", ":")):
        return None
    return topic


def _queue_from_binding(key: str, value: str) -> str | None:
    if not QUEUE_KEY.search(key):
        return None
    queue = value.strip()
    if not queue or "://" in queue or queue.startswith("${"):
        return None
    if " " in queue:
        return None
    return queue


def _java_value_aliases(source: str) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for match in re.finditer(
        r"""@Value\(\s*[\"']\$\{(?P<key>[^}:]+)(?::[^}]*)?\}[\"']\s*\)\s*(?:private|protected|public)?\s*[\w.<>,\s]+\s+(?P<name>[A-Za-z_][\w]*)""",
        source,
    ):
        aliases[match.group("name")] = match.group("key")
    return aliases


def _method_from_call(text: str) -> str:
    lowered = text.lower()
    for verb in ("post", "put", "patch", "delete"):
        if f".{verb}" in lowered:
            return verb.upper()
    return "GET"


def _load_yaml_documents(source: str) -> list[Any]:
    try:
        return [doc for doc in yaml.safe_load_all(source) if doc is not None]
    except yaml.YAMLError:
        return []


def _looks_like_compose(documents: list[Any]) -> bool:
    return any(isinstance(doc, dict) and isinstance(doc.get("services"), dict) for doc in documents)


def _looks_like_app_config(ctx: FileContext) -> bool:
    name = ctx.path.name.lower()
    return name.startswith("application") or name in {
        "config.yaml",
        "config.yml",
        "settings.yaml",
        "settings.yml",
    }


def _flatten(data: Any, prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    if isinstance(data, dict):
        for key, value in data.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            flat.update(_flatten(value, path))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            flat.update(_flatten(value, f"{prefix}[{index}]"))
    elif data is not None and prefix:
        flat[prefix] = str(data)
    return flat


def _key_line(source: str, needle: str) -> int:
    if not needle:
        return 1
    for index, line in enumerate(source.splitlines(), start=1):
        if needle in line:
            return index
    return 1
