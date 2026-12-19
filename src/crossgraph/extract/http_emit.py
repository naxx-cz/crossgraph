"""Shared helpers for emitting HTTP endpoint and client-call graph nodes."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.http_paths import normalize_method, normalize_path
from crossgraph.ids import file_id, http_client_call_id, http_endpoint_id, normalize_service_name
from crossgraph.models import Edge, EdgeKind, Node, NodeKind

ENV_KEY_PATTERNS = (
    re.compile(r"\$\{([A-Za-z0-9_.-]+)\}"),
    re.compile(r"process\.env\.([A-Za-z_][\w]*)"),
    re.compile(r"""os\.environ(?:\.get)?\(\s*[\"']([A-Za-z0-9_.-]+)[\"']"""),
    re.compile(r"""os\.environ\[\s*[\"']([A-Za-z0-9_.-]+)[\"']\s*\]"""),
    re.compile(r"""os\.getenv\(\s*[\"']([A-Za-z0-9_.-]+)[\"']"""),
    re.compile(r"""os\.Getenv\(\s*[\"']([A-Za-z0-9_.-]+)[\"']"""),
    re.compile(r"""Environment\.GetEnvironmentVariable\(\s*[\"']([A-Za-z0-9_.-]+)[\"']"""),
)
HOST_PORT = re.compile(r"^(?:https?://)?([A-Za-z0-9_.-]+)(?::\d+)?(?:/|$)")


def add_endpoint(
    result: Extraction,
    ctx: FileContext,
    method: str,
    path: str,
    line: int,
    framework: str,
) -> Node:
    normalized = normalize_path(path)
    http_method = normalize_method(method) if method != "ANY" else "ANY"
    node = Node(
        id=http_endpoint_id(ctx.repo, http_method, normalized),
        kind=NodeKind.HTTP_ENDPOINT,
        name=f"{http_method} {normalized}",
        qualified_name=f"{ctx.repo}:{http_method} {normalized}",
        repo=ctx.repo,
        path=ctx.relative_path,
        language=ctx.language,
        start_line=line,
        extra={"method": http_method, "path": normalized, "raw_path": path, "framework": framework},
    )
    result.nodes.append(node)
    result.edges.append(
        Edge(src=file_id(ctx.repo, ctx.relative_path), dst=node.id, kind=EdgeKind.DEFINES)
    )
    return node


def add_client_call(
    result: Extraction,
    ctx: FileContext,
    method: str,
    url: str,
    line: int,
    client: str,
) -> Node | None:
    if not looks_like_http_target(url):
        return None
    normalized = normalize_path(url)
    http_method = normalize_method(method)
    node = Node(
        id=http_client_call_id(ctx.repo, ctx.relative_path, line, http_method, normalized),
        kind=NodeKind.HTTP_CLIENT_CALL,
        name=f"{http_method} {normalized}",
        qualified_name=f"{ctx.repo}:{ctx.relative_path}:{line}:{http_method} {normalized}",
        repo=ctx.repo,
        path=ctx.relative_path,
        language=ctx.language,
        start_line=line,
        extra={
            "method": http_method,
            "path": normalized,
            "raw_url": url,
            "client": client,
            **http_target_hints(url),
        },
    )
    result.nodes.append(node)
    result.edges.append(
        Edge(src=file_id(ctx.repo, ctx.relative_path), dst=node.id, kind=EdgeKind.CONTAINS)
    )
    return node


def looks_like_http_target(url: str) -> bool:
    value = url.strip()
    if not value or value in {".", "/"}:
        return False
    if value.startswith(("http://", "https://", "/")):
        return True
    if "process.env." in value or "os.environ" in value or "os.getenv" in value:
        return True
    return "/" in value and " " not in value


def http_target_hints(url: str) -> dict[str, str]:
    """Extract host and config-key hints used later by the infra-aware linker."""
    hints: dict[str, str] = {}
    value = url.strip().strip("'\"`")
    if not value:
        return hints
    for pattern in ENV_KEY_PATTERNS:
        match = pattern.search(value)
        if match:
            hints["config_key"] = match.group(1)
            break
    host = _host_from_url(value)
    if host:
        hints["target_host"] = host
        hints["target_service"] = normalize_service_name(host)
    return hints


def _host_from_url(url: str) -> str | None:
    value = url.strip()
    if "://" in value:
        parsed = urlparse(value)
        host = parsed.hostname or ""
        return host or None
    match = HOST_PORT.match(value)
    if not match:
        return None
    host = match.group(1)
    if host.lower() in {"http", "https"}:
        return None
    return host


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1
