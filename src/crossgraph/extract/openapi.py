"""OpenAPI 3.x and Swagger 2.0 contract extraction."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import yaml

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_endpoint
from crossgraph.http_paths import extract_path, join_http_paths
from crossgraph.ids import file_id
from crossgraph.models import Edge, EdgeKind

OPENAPI_NAMES = {
    "openapi.yaml",
    "openapi.yml",
    "openapi.json",
    "swagger.yaml",
    "swagger.yml",
    "swagger.json",
}
HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options", "trace")
CONFIG_SUFFIXES = {".yml", ".yaml", ".json"}


def is_openapi_config(path_name: str) -> bool:
    name = path_name.lower()
    if name in OPENAPI_NAMES:
        return True
    return name.startswith(("openapi", "swagger")) and name.endswith((".yaml", ".yml", ".json"))


def extract_openapi(ctx: FileContext) -> Extraction:
    result = Extraction()
    suffix = ctx.path.suffix.lower()
    if suffix not in CONFIG_SUFFIXES and not is_openapi_config(ctx.path.name):
        return result
    if not is_openapi_config(ctx.path.name) and not _looks_like_openapi(ctx.source):
        return result
    spec = _load_spec(ctx.source)
    if not isinstance(spec, dict):
        return result
    if "openapi" not in spec and "swagger" not in spec:
        return result
    prefix = _server_prefix(spec)
    paths = spec.get("paths") or {}
    if not isinstance(paths, dict):
        return result
    owner = file_id(ctx.repo, ctx.relative_path)
    version = str(spec.get("openapi") or spec.get("swagger") or "")
    framework = "openapi" if spec.get("openapi") else "swagger"
    for raw_path, item in paths.items():
        if not isinstance(raw_path, str) or not isinstance(item, dict):
            continue
        resolved = _resolve_path_item(spec, item)
        if not isinstance(resolved, dict):
            continue
        full_path = join_http_paths(prefix, raw_path)
        line = _path_line(ctx.source, raw_path)
        for method in HTTP_METHODS:
            operation = resolved.get(method)
            if operation is None:
                continue
            node = add_endpoint(result, ctx, method, full_path, line, framework)
            node.extra["contract"] = True
            node.extra["spec_version"] = version
            if isinstance(operation, dict) and operation.get("operationId"):
                node.extra["operation_id"] = str(operation["operationId"])
            result.edges.append(
                Edge(
                    src=owner,
                    dst=node.id,
                    kind=EdgeKind.OPENAPI_DEFINES,
                    extra={"line": line, "method": method.upper(), "path": full_path},
                )
            )
    return result


def _looks_like_openapi(source: str) -> bool:
    head = source[:400].lower()
    return "openapi:" in head or '"openapi"' in head or "swagger:" in head or '"swagger"' in head


def _load_spec(source: str) -> Any:
    try:
        return yaml.safe_load(source)
    except yaml.YAMLError:
        return None


def _server_prefix(spec: dict[str, Any]) -> str:
    if spec.get("openapi"):
        servers = spec.get("servers") or []
        if isinstance(servers, list):
            for server in servers:
                url = ""
                if isinstance(server, dict):
                    url = str(server.get("url") or "")
                elif isinstance(server, str):
                    url = server
                prefix = _url_path(url)
                if prefix:
                    return prefix
        return ""
    base = spec.get("basePath")
    if isinstance(base, str) and base.strip():
        return extract_path(base)
    return ""


def _url_path(url: str) -> str:
    value = url.strip()
    if not value:
        return ""
    if "://" in value:
        parsed = urlparse(value)
        path = parsed.path or ""
        return extract_path(path) if path and path != "/" else ""
    if value.startswith("/"):
        return extract_path(value)
    return ""


def _resolve_path_item(spec: dict[str, Any], item: dict[str, Any]) -> dict[str, Any] | None:
    ref = item.get("$ref")
    if not isinstance(ref, str):
        return item
    resolved = _resolve_ref(spec, ref)
    return resolved if isinstance(resolved, dict) else None


def _resolve_ref(spec: dict[str, Any], ref: str) -> Any:
    if not ref.startswith("#/"):
        return None
    current: Any = spec
    for part in ref[2:].split("/"):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _path_line(source: str, raw_path: str) -> int:
    needle = raw_path
    for index, line in enumerate(source.splitlines(), start=1):
        if needle in line:
            return index
    return 1
