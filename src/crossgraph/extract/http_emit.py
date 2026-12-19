"""Shared helpers for emitting HTTP endpoint and client-call graph nodes."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.http_paths import normalize_method, normalize_path
from crossgraph.ids import file_id, http_client_call_id, http_endpoint_id
from crossgraph.models import Edge, EdgeKind, Node, NodeKind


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
    return "/" in value and " " not in value


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1
