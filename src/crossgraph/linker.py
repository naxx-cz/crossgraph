"""Deterministic cross-repo linker for HTTP, SQL, messaging, gRPC, GraphQL, OpenAPI, infra, BPMN, DMN, artifacts, SOAP, schemas, Redis, MongoDB, Elasticsearch, S3, and SCIP symbols."""

from __future__ import annotations

import re
from collections import defaultdict

from crossgraph.evidence import HTTP_MATCH_CONFIDENCE, annotate_graph
from crossgraph.extract.bpmn.code import default_bean_name
from crossgraph.extract.http_emit import http_target_hints
from crossgraph.extract.infra import service_from_value
from crossgraph.http_paths import methods_match, path_match_kind
from crossgraph.ids import kafka_topic_id, normalize_service_name, rabbitmq_queue_id, repo_id
from crossgraph.models import Edge, EdgeKind, Graph, Node, NodeKind, SymbolKind


def link_graph(graph: Graph) -> Graph:
    _resolve_inherits(graph)
    _link_sql_tables(graph)
    _link_http(graph)
    _link_openapi(graph)
    _link_rabbitmq(graph)
    _link_kafka_patterns(graph)
    _link_grpc(graph)
    _link_infra(graph)
    _link_bpmn(graph)
    _link_artifacts(graph)
    _link_soap(graph)
    _link_schemas(graph)
    _link_scip(graph)
    annotate_graph(graph)
    return graph


def _link_sql_tables(graph: Graph) -> None:
    """Merge schema-qualified tables with the matching unqualified table.

    Migrations often emit ``public.payments`` while services query ``payments``.
    Those names currently become distinct nodes, so a new migration is invisible
    to blast radius. Merge only when the simple name is unambiguous.
    """
    tables = [node for node in graph.nodes.values() if node.kind == NodeKind.DB_TABLE]
    by_simple: dict[str, list[Node]] = defaultdict(list)
    for node in tables:
        simple = (node.qualified_name or node.name).split(".")[-1]
        if simple:
            by_simple[simple].append(node)
    for group in by_simple.values():
        unqualified = [node for node in group if "." not in (node.qualified_name or node.name)]
        qualified = [node for node in group if "." in (node.qualified_name or node.name)]
        if len(unqualified) != 1 or len(qualified) != 1:
            continue
        canonical = unqualified[0]
        incoming = qualified[0]
        canonical.extra = {**incoming.extra, **canonical.extra}
        _rewrite_node(graph, incoming, canonical)


def _resolve_inherits(graph: Graph) -> None:
    symbols_by_name: dict[str, list[Node]] = defaultdict(list)
    for node in graph.nodes.values():
        if node.kind == NodeKind.SYMBOL and node.symbol_kind in {
            SymbolKind.CLASS,
            SymbolKind.INTERFACE,
        }:
            symbols_by_name[node.name].append(node)
    for node in list(graph.nodes.values()):
        if node.kind != NodeKind.SYMBOL:
            continue
        for base in node.extra.get("bases") or []:
            simple = str(base).split(".")[-1]
            for target in symbols_by_name.get(simple, []):
                if target.id == node.id:
                    continue
                graph.add_edge(
                    Edge(
                        src=node.id,
                        dst=target.id,
                        kind=EdgeKind.INHERITS,
                        extra={"linked": True},
                    )
                )


def _link_http(
    graph: Graph,
    *,
    dirty_calls: set[str] | None = None,
    dirty_endpoints: set[str] | None = None,
) -> None:
    endpoints = [node for node in graph.nodes.values() if node.kind == NodeKind.HTTP_ENDPOINT]
    calls = [node for node in graph.nodes.values() if node.kind == NodeKind.HTTP_CLIENT_CALL]
    resolver = _InfraResolver(graph)
    scoped = dirty_calls is not None or dirty_endpoints is not None
    for call in calls:
        call_method = str(call.extra.get("method") or "GET")
        call_path = str(call.extra.get("path") or call.name)
        target_repos = resolver.repos_for_call(call)
        for endpoint in endpoints:
            if scoped:
                call_dirty = bool(dirty_calls) and call.id in dirty_calls
                endpoint_dirty = bool(dirty_endpoints) and endpoint.id in dirty_endpoints
                if not call_dirty and not endpoint_dirty:
                    continue
            if (
                call.repo
                and endpoint.repo
                and call.repo == endpoint.repo
                and call.path == endpoint.path
            ):
                # Skip linking a controller mapping to extracted client noise in the same file.
                continue
            if target_repos and endpoint.repo and endpoint.repo not in target_repos:
                continue
            endpoint_method = str(endpoint.extra.get("method") or "GET")
            endpoint_path = str(endpoint.extra.get("path") or "")
            match_kind = path_match_kind(call_path, endpoint_path)
            if methods_match(call_method, endpoint_method) and match_kind:
                extra = {
                    "client_repo": call.repo,
                    "server_repo": endpoint.repo,
                    "path": endpoint_path,
                    "path_match": match_kind,
                    "client_path": call_path,
                }
                confidence = HTTP_MATCH_CONFIDENCE.get(match_kind, 0.9)
                rule = f"http_method_path_{match_kind}"
                if target_repos:
                    extra["resolved_via"] = "infra"
                    confidence = min(0.98, confidence + 0.02)
                    rule = f"{rule}_infra"
                    if call.extra.get("config_key"):
                        extra["config_key"] = call.extra.get("config_key")
                    if call.extra.get("target_service"):
                        extra["target_service"] = call.extra.get("target_service")
                graph.add_edge(
                    Edge(
                        src=call.id,
                        dst=endpoint.id,
                        kind=EdgeKind.HTTP_CALLS,
                        extra=extra,
                        confidence=confidence,
                        rule=rule,
                    )
                )
                for caller_id in _caller_ids(call):
                    if caller_id in graph.nodes:
                        graph.add_edge(
                            Edge(
                                src=caller_id,
                                dst=endpoint.id,
                                kind=EdgeKind.HTTP_CALLS,
                                extra={**extra, "caller": True},
                                confidence=confidence,
                                rule=rule,
                            )
                        )


def _caller_ids(call: Node) -> list[str]:
    ids: list[str] = []
    primary = call.extra.get("caller_id")
    if isinstance(primary, str) and primary:
        ids.append(primary)
    extra_ids = call.extra.get("caller_ids") or []
    if isinstance(extra_ids, list):
        ids.extend(str(item) for item in extra_ids if item)
    seen: set[str] = set()
    unique: list[str] = []
    for item in ids:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _link_openapi(graph: Graph) -> None:
    endpoints = [node for node in graph.nodes.values() if node.kind == NodeKind.HTTP_ENDPOINT]
    contracts = [node for node in endpoints if node.extra.get("contract")]
    servers = [node for node in endpoints if not node.extra.get("contract")]
    for contract in contracts:
        contract_method = str(contract.extra.get("method") or "GET")
        contract_path = str(contract.extra.get("path") or "")
        for server in servers:
            if contract.repo and server.repo and contract.repo == server.repo:
                continue
            server_method = str(server.extra.get("method") or "GET")
            server_path = str(server.extra.get("path") or "")
            match_kind = path_match_kind(contract_path, server_path)
            if methods_match(contract_method, server_method) and match_kind:
                confidence = HTTP_MATCH_CONFIDENCE.get(match_kind, 0.88)
                graph.add_edge(
                    Edge(
                        src=server.id,
                        dst=contract.id,
                        kind=EdgeKind.OPENAPI_DEFINES,
                        extra={
                            "server_repo": server.repo,
                            "contract_repo": contract.repo,
                            "path": contract_path,
                            "path_match": match_kind,
                            "linked": True,
                        },
                        confidence=confidence,
                        rule=f"openapi_method_path_{match_kind}",
                    )
                )


def _link_kafka_patterns(graph: Graph) -> None:
    """Attach topicPattern consumers to concrete produced topics that match."""
    produced = {
        graph.nodes[edge.dst].name
        for edge in graph.edges.values()
        if edge.kind == EdgeKind.KAFKA_PRODUCES and edge.dst in graph.nodes
    }
    consume_edges = [
        edge
        for edge in graph.edges.values()
        if edge.kind == EdgeKind.KAFKA_CONSUMES and edge.dst in graph.nodes
    ]
    for edge in consume_edges:
        topic = graph.nodes[edge.dst]
        pattern = bool(topic.extra.get("pattern")) or _looks_like_topic_pattern(topic.name)
        if not pattern:
            continue
        try:
            compiled = re.compile(topic.name)
        except re.error:
            continue
        for name in produced:
            if name == topic.name or not compiled.fullmatch(name):
                continue
            graph.add_edge(
                Edge(
                    src=edge.src,
                    dst=kafka_topic_id(name),
                    kind=EdgeKind.KAFKA_CONSUMES,
                    extra={"pattern": topic.name, "linked": True},
                )
            )


def _looks_like_topic_pattern(name: str) -> bool:
    return any(token in name for token in (".*", ".+", "^", "$", "[", "(", "|"))


def _link_rabbitmq(graph: Graph) -> None:
    queues = {
        node.name: node for node in graph.nodes.values() if node.kind == NodeKind.RABBITMQ_QUEUE
    }
    # If a publisher used exchange + routing key, also attach it to a queue whose
    # binding or name matches that routing key so producers and consumers meet.
    publish_edges = [
        edge for edge in graph.edges.values() if edge.kind == EdgeKind.RABBITMQ_PUBLISHES
    ]
    consume_queues = {
        graph.nodes[edge.dst].name
        for edge in graph.edges.values()
        if edge.kind == EdgeKind.RABBITMQ_CONSUMES and edge.dst in graph.nodes
    }
    for edge in publish_edges:
        routing = str(edge.extra.get("routing_key") or "")
        if not routing:
            continue
        candidates = []
        if routing in queues:
            candidates.append(queues[routing])
        for queue_name, queue_node in queues.items():
            if queue_node.extra.get("routing_key") == routing or queue_name.endswith(routing):
                candidates.append(queue_node)
        if not candidates:
            for queue_name in consume_queues:
                if routing in queue_name or queue_name in routing:
                    node = queues.get(queue_name) or Node(
                        id=rabbitmq_queue_id(queue_name),
                        kind=NodeKind.RABBITMQ_QUEUE,
                        name=queue_name,
                        qualified_name=queue_name,
                    )
                    graph.add_node(node)
                    candidates.append(node)
        for queue_node in candidates:
            graph.add_edge(
                Edge(
                    src=edge.src,
                    dst=queue_node.id,
                    kind=EdgeKind.RABBITMQ_PUBLISHES,
                    extra={"routing_key": routing, "linked": True},
                )
            )


def _link_grpc(graph: Graph) -> None:
    _alias_grpc_kind(graph, NodeKind.GRPC_METHOD, "service_method")
    _alias_grpc_kind(graph, NodeKind.GRPC_SERVICE, "service")


def _alias_grpc_kind(graph: Graph, kind: NodeKind, group_key: str) -> None:
    groups: dict[str, list[Node]] = defaultdict(list)
    for node in graph.nodes.values():
        if node.kind != kind:
            continue
        key = str(node.extra.get(group_key) or node.name)
        groups[key].append(node)
    for group in groups.values():
        packaged = [node for node in group if node.extra.get("package")]
        unpackaged = [node for node in group if not node.extra.get("package")]
        if len(packaged) != 1 or not unpackaged:
            continue
        canonical = packaged[0]
        for node in unpackaged:
            _rewrite_node(graph, node, canonical)


def _link_bpmn(graph: Graph) -> None:
    classes = [
        node
        for node in graph.nodes.values()
        if node.kind == NodeKind.SYMBOL
        and node.symbol_kind in {SymbolKind.CLASS, SymbolKind.INTERFACE}
        and (
            node.language in {"java", "kotlin"}
            or node.extra.get("bean_names")
            or node.extra.get("fqcn")
        )
    ]
    by_fqcn: dict[str, list[Node]] = defaultdict(list)
    by_name: dict[str, list[Node]] = defaultdict(list)
    by_bean: dict[str, list[Node]] = defaultdict(list)
    for node in classes:
        by_name[node.name].append(node)
        fqcn = str(node.extra.get("fqcn") or "")
        if fqcn:
            by_fqcn[fqcn].append(node)
        beans = list(node.extra.get("bean_names") or [])
        beans.append(default_bean_name(node.name))
        beans.append(node.name)
        for bean in beans:
            if bean:
                by_bean[str(bean)].append(node)

    pending: list[tuple[str, dict]] = []
    for node in graph.nodes.values():
        if node.kind != NodeKind.BPMN_PROCESS:
            continue
        for item in node.extra.get("pending_delegates") or []:
            if isinstance(item, dict):
                pending.append((node.id, item))
    for edge in graph.edges.values():
        if edge.kind != EdgeKind.BPMN_DEFINES:
            continue
        dst = graph.nodes.get(edge.dst)
        if dst is None or dst.kind != NodeKind.BPMN_PROCESS:
            continue
        for item in edge.extra.get("delegates") or []:
            if isinstance(item, dict):
                pending.append((dst.id, item))

    seen: set[tuple[str, str, str]] = set()
    for process_id, item in pending:
        ref = str(item.get("ref") or "").strip()
        kind = str(item.get("kind") or "bean")
        if not ref:
            continue
        matches = _delegate_matches(ref, kind, by_fqcn, by_name, by_bean)
        for target in matches:
            key = (process_id, target.id, ref)
            if key in seen:
                continue
            seen.add(key)
            graph.add_edge(
                Edge(
                    src=process_id,
                    dst=target.id,
                    kind=EdgeKind.BPMN_DELEGATES_TO,
                    extra={
                        "delegate": ref,
                        "delegate_kind": kind,
                        "linked": True,
                        "target_repo": target.repo,
                    },
                )
            )


def _delegate_matches(
    ref: str,
    kind: str,
    by_fqcn: dict[str, list[Node]],
    by_name: dict[str, list[Node]],
    by_bean: dict[str, list[Node]],
) -> list[Node]:
    simple = ref.split(".")[-1]
    ordered: list[Node] = []
    if kind == "class" or "." in ref:
        ordered.extend(by_fqcn.get(ref, []))
        if not ordered:
            ordered.extend(by_name.get(simple, []))
    else:
        ordered.extend(by_bean.get(ref, []))
        if not ordered:
            ordered.extend(by_name.get(ref, []))
            ordered.extend(by_name.get(simple, []))
            camel = simple[:1].upper() + simple[1:] if simple else ""
            if camel:
                ordered.extend(by_name.get(camel, []))
    unique: list[Node] = []
    seen: set[str] = set()
    for node in ordered:
        if node.id not in seen:
            seen.add(node.id)
            unique.append(node)
    return unique


def _link_artifacts(graph: Graph) -> None:
    providers: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for edge in graph.edges.values():
        if edge.kind != EdgeKind.PROVIDES_ARTIFACT:
            continue
        src = graph.nodes.get(edge.src)
        dst = graph.nodes.get(edge.dst)
        if src is None or dst is None or dst.kind != NodeKind.ARTIFACT:
            continue
        repo_name = src.repo or ""
        if repo_name:
            providers[dst.id].append((repo_name, src.id))

    for node in graph.nodes.values():
        if node.kind != NodeKind.ARTIFACT:
            continue
        owners = providers.get(node.id) or []
        unique_repos = sorted({repo for repo, _src in owners})
        node.extra["internal"] = bool(unique_repos)
        if unique_repos:
            node.extra["providers"] = unique_repos
        else:
            node.extra.pop("providers", None)

    consume_kinds = {EdgeKind.DEPENDS_ON_ARTIFACT, EdgeKind.IMPORTS_BOM}
    for edge in list(graph.edges.values()):
        if edge.kind not in consume_kinds:
            continue
        src = graph.nodes.get(edge.src)
        dst = graph.nodes.get(edge.dst)
        if src is None or dst is None or dst.kind != NodeKind.ARTIFACT:
            continue
        owner_repos = sorted({repo for repo, _src in providers.get(dst.id, [])})
        internal = bool(owner_repos)
        edge.extra["internal"] = internal
        if owner_repos:
            edge.extra["providers"] = owner_repos
        consumer_repo = src.repo
        if not consumer_repo or not internal:
            continue
        consumer_repo_id = repo_id(consumer_repo)
        if consumer_repo_id in graph.nodes:
            graph.add_edge(
                Edge(
                    src=consumer_repo_id,
                    dst=dst.id,
                    kind=edge.kind,
                    extra={
                        **{key: value for key, value in edge.extra.items() if key != "linked"},
                        "linked": True,
                        "consumer_repo": consumer_repo,
                    },
                )
            )
        for provider_repo in owner_repos:
            provider_node = graph.nodes.get(repo_id(provider_repo))
            if provider_node is None:
                continue
            graph.add_edge(
                Edge(
                    src=provider_node.id,
                    dst=dst.id,
                    kind=EdgeKind.PROVIDES_ARTIFACT,
                    extra={
                        "linked": True,
                        "provider_repo": provider_repo,
                        "coordinate": dst.qualified_name,
                    },
                )
            )
            if provider_repo == consumer_repo:
                continue
            if consumer_repo_id not in graph.nodes:
                continue
            graph.add_edge(
                Edge(
                    src=consumer_repo_id,
                    dst=provider_node.id,
                    kind=EdgeKind.DEPENDS_ON,
                    extra={
                        "linked": True,
                        "artifact": dst.qualified_name,
                        "consumer_repo": consumer_repo,
                        "provider_repo": provider_repo,
                        "via": str(edge.kind),
                    },
                )
            )


def _link_infra(graph: Graph) -> None:
    repos = {
        normalize_service_name(node.name): node
        for node in graph.nodes.values()
        if node.kind == NodeKind.REPOSITORY
    }
    services = [
        node
        for node in graph.nodes.values()
        if node.kind in {NodeKind.K8S_SERVICE, NodeKind.INFRA_SERVICE}
    ]
    for service in services:
        repo_node = repos.get(normalize_service_name(service.name))
        if repo_node is None and service.repo:
            repo_node = graph.nodes.get(repo_id(service.repo))
        if repo_node is None:
            continue
        graph.add_edge(
            Edge(
                src=service.id,
                dst=repo_node.id,
                kind=EdgeKind.DEPENDS_ON,
                extra={"linked": True, "service": service.name, "repo": repo_node.name},
            )
        )


class _InfraResolver:
    def __init__(self, graph: Graph) -> None:
        self.graph = graph
        self.repo_aliases: dict[str, set[str]] = defaultdict(set)
        self.config_to_services: dict[str, set[str]] = defaultdict(set)
        self._index()

    def repos_for_call(self, call: Node) -> set[str] | None:
        hints = dict(call.extra)
        raw_url = str(call.extra.get("raw_url") or "")
        hints.update(http_target_hints(raw_url))
        services: set[str] = set()
        host = str(hints.get("target_service") or hints.get("target_host") or "")
        if host:
            services.add(normalize_service_name(host))
        config_key = str(hints.get("config_key") or "")
        if config_key:
            services.update(self._services_for_key(config_key, caller_repo=call.repo))
        if not services:
            return None
        repos: set[str] = set()
        for service in services:
            repos.update(self.repo_aliases.get(service, set()))
            repos.update(self.repo_aliases.get(normalize_service_name(service), set()))
        return repos or None

    def _services_for_key(self, key: str, caller_repo: str | None = None) -> set[str]:
        found: set[str] = set()
        candidates = {
            key,
            key.lower(),
            key.upper(),
            key.replace(".", "_"),
            key.replace("_", "."),
        }
        if "." in key:
            candidates.add(key.split(".")[-1])
        scoped: set[str] = set()
        for candidate in candidates:
            if caller_repo:
                scoped.update(self.config_to_services.get(f"{caller_repo}::{candidate}", set()))
                scoped.update(
                    self.config_to_services.get(f"{caller_repo}::{candidate.lower()}", set())
                )
            found.update(self.config_to_services.get(candidate, set()))
            found.update(self.config_to_services.get(candidate.lower(), set()))
            found.update(self.config_to_services.get(candidate.upper(), set()))
        return scoped or found

    def _bind_key(self, key: str, service: str, owner: str) -> None:
        for candidate in {key, key.lower(), key.upper()}:
            self.config_to_services[candidate].add(service)
            if owner:
                self.config_to_services[f"{owner}::{candidate}"].add(service)
        if "." in key:
            leaf = key.split(".")[-1]
            if leaf.lower() not in {"url", "uri", "host", "endpoint"}:
                self.config_to_services[leaf].add(service)
                self.config_to_services[leaf.lower()].add(service)

    def _index(self) -> None:
        for node in self.graph.nodes.values():
            if node.kind == NodeKind.REPOSITORY:
                alias = normalize_service_name(node.name)
                self.repo_aliases[alias].add(node.name)
            if node.kind in {NodeKind.K8S_SERVICE, NodeKind.INFRA_SERVICE}:
                alias = normalize_service_name(node.name)
                if node.repo and _owns_service_identity(node):
                    self.repo_aliases[alias].add(node.repo)
                config = node.extra.get("config") or {}
                owner = node.repo or ""
                if isinstance(config, dict):
                    for key, value in config.items():
                        service = service_from_value(str(value))
                        if not service:
                            continue
                        self._bind_key(str(key), service, owner)


def _owns_service_identity(node: Node) -> bool:
    if not node.repo:
        return False
    if normalize_service_name(node.repo) == normalize_service_name(node.name):
        return True
    source = str(node.extra.get("source") or "")
    kind = str(node.extra.get("k8s_kind") or "")
    return source in {"helm", "properties", "config"} or kind in {
        "Deployment",
        "StatefulSet",
        "CronJob",
        "Job",
        "Service",
    }


def _link_soap(graph: Graph) -> None:
    operations = [node for node in graph.nodes.values() if node.kind == NodeKind.SOAP_OPERATION]
    if not operations:
        return
    defined_ids = {
        edge.dst
        for edge in graph.edges.values()
        if edge.kind == EdgeKind.SOAP_DEFINES and edge.dst in graph.nodes
    }
    canonical = [node for node in operations if node.id in defined_ids or node.extra.get("wsdl")]
    if not canonical:
        canonical = operations
    alias_index: dict[str, list[Node]] = defaultdict(list)
    for node in canonical:
        for alias in _soap_aliases(node):
            alias_index[alias].append(node)
    for node in list(operations):
        if node.id not in graph.nodes:
            continue
        matches: list[Node] = []
        seen: set[str] = set()
        for alias in _soap_aliases(node):
            for candidate in alias_index.get(alias, []):
                if candidate.id == node.id or candidate.id in seen:
                    continue
                seen.add(candidate.id)
                matches.append(candidate)
        unique = _unique_nodes(matches)
        if len(unique) != 1:
            continue
        target = unique[0]
        if target.id == node.id:
            continue
        if node.id in defined_ids and target.id in defined_ids:
            continue
        _rewrite_node(graph, node, target)


def _soap_aliases(node: Node) -> set[str]:
    aliases = {
        node.name,
        node.qualified_name,
        str(node.extra.get("operation") or ""),
        str(node.extra.get("local_part") or ""),
        str(node.extra.get("soap_action") or ""),
    }
    service = str(node.extra.get("service") or node.extra.get("port_type") or "")
    operation = str(node.extra.get("operation") or "")
    namespace = str(node.extra.get("namespace") or "")
    local_part = str(node.extra.get("local_part") or operation)
    if service and operation:
        aliases.add(f"{service}/{operation}")
    if namespace and local_part:
        aliases.add(f"{{{namespace}}}{local_part}")
        if not local_part.endswith("Request"):
            aliases.add(f"{{{namespace}}}{local_part}Request")
        stripped = local_part.removesuffix("Request").removesuffix("Response")
        if stripped:
            aliases.add(stripped)
            aliases.add(f"{{{namespace}}}{stripped}")
    if namespace and operation:
        aliases.add(f"{{{namespace}}}{operation}")
    for item in node.extra.get("aliases") or []:
        if item:
            aliases.add(str(item))
    return {alias.strip() for alias in aliases if alias and str(alias).strip()}


def _link_schemas(graph: Graph) -> None:
    schemas = [node for node in graph.nodes.values() if node.kind == NodeKind.SCHEMA_TYPE]
    if not schemas:
        return
    defined_ids = {
        edge.dst
        for edge in graph.edges.values()
        if edge.kind == EdgeKind.SCHEMA_DEFINES and edge.dst in graph.nodes
    }
    by_simple: dict[str, list[Node]] = defaultdict(list)
    by_fqcn: dict[str, list[Node]] = defaultdict(list)
    for node in schemas:
        if node.id not in defined_ids and not node.extra.get("schema_kind"):
            continue
        simple = str(node.extra.get("type_name") or node.name or "").strip()
        if simple:
            by_simple[simple].append(node)
        namespace = str(node.extra.get("namespace") or "")
        if namespace and simple:
            by_fqcn[f"{namespace}.{simple}"].append(node)
        by_fqcn[node.qualified_name].append(node)
        by_fqcn[node.qualified_name.split(":")[-1]].append(node)

    for node in list(schemas):
        if node.id not in graph.nodes:
            continue
        if node.id in defined_ids:
            continue
        simple = str(node.extra.get("type_name") or node.name or "").strip()
        fqcn = str(node.extra.get("fqcn") or "")
        matches: list[Node] = []
        if fqcn:
            matches.extend(by_fqcn.get(fqcn, []))
        matches.extend(by_simple.get(simple, []))
        unique = [item for item in _unique_nodes(matches) if item.id in defined_ids]
        if len(unique) == 1 and unique[0].id != node.id:
            _rewrite_node(graph, node, unique[0])
            continue
        if node.extra.get("from_code") and node.id not in defined_ids:
            _drop_unlinked_schema(graph, node)


def _drop_unlinked_schema(graph: Graph, node: Node) -> None:
    incident = [edge for edge in graph.edges.values() if edge.src == node.id or edge.dst == node.id]
    if any(edge.kind == EdgeKind.SCHEMA_DEFINES for edge in incident):
        return
    for key, edge in list(graph.edges.items()):
        if edge.src == node.id or edge.dst == node.id:
            del graph.edges[key]
    graph.nodes.pop(node.id, None)


def _unique_nodes(nodes: list[Node]) -> list[Node]:
    unique: list[Node] = []
    seen: set[str] = set()
    for node in nodes:
        if node.id not in seen:
            seen.add(node.id)
            unique.append(node)
    return unique


def _link_scip(graph: Graph) -> None:
    """Merge SCIP symbols that share a canonical identifier across versions."""
    by_canonical: dict[str, list[Node]] = defaultdict(list)
    for node in graph.nodes.values():
        if node.kind != NodeKind.SCIP_SYMBOL:
            continue
        canonical = str(node.extra.get("canonical_symbol") or node.qualified_name)
        if canonical:
            by_canonical[canonical].append(node)
    for group in by_canonical.values():
        if len(group) < 2:
            continue
        canonical_node = group[0]
        for node in group[1:]:
            _rewrite_node(graph, node, canonical_node)


def _rewrite_node(graph: Graph, old: Node, canonical: Node) -> None:
    if old.id == canonical.id:
        return
    graph.add_node(canonical)
    rewritten: list[Edge] = []
    for key, edge in list(graph.edges.items()):
        src = canonical.id if edge.src == old.id else edge.src
        dst = canonical.id if edge.dst == old.id else edge.dst
        if src == edge.src and dst == edge.dst:
            continue
        del graph.edges[key]
        rewritten.append(
            Edge(
                src=src,
                dst=dst,
                kind=edge.kind,
                extra={**edge.extra, "linked": True},
                confidence=edge.confidence,
                rule=edge.rule,
                evidence=list(edge.evidence),
            )
        )
    for edge in rewritten:
        graph.add_edge(edge)
    graph.nodes.pop(old.id, None)
