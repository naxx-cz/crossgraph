"""Emit HTTP nodes and attach the enclosing caller symbol when known."""

from __future__ import annotations

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, looks_like_http_target
from crossgraph.extract.web.textutil import enclosing_caller_ids, line_of
from crossgraph.models import Edge, EdgeKind, Node


def emit_endpoint(
    result: Extraction,
    ctx: FileContext,
    method: str,
    path: str,
    index: int,
    framework: str,
) -> Node:
    return add_endpoint(result, ctx, method, path, line_of(ctx.source, index), framework)


def emit_client(
    result: Extraction,
    ctx: FileContext,
    method: str,
    url: str,
    index: int,
    client: str,
) -> Node | None:
    if not looks_like_http_target(url) and "/" not in url:
        return None
    node = add_client_call(result, ctx, method, url, line_of(ctx.source, index), client)
    if node is None:
        return None
    caller_ids = enclosing_caller_ids(ctx, index)
    if caller_ids:
        node.extra["caller_id"] = caller_ids[0]
        node.extra["caller_ids"] = caller_ids
        for caller_id in caller_ids:
            result.edges.append(Edge(src=caller_id, dst=node.id, kind=EdgeKind.CONTAINS))
    return node
