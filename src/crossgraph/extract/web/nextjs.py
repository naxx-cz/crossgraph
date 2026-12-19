"""Next.js App Router and Pages Router HTTP endpoint extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.web.emit import emit_endpoint
from crossgraph.http_paths import normalize_path

APP_ROUTE = re.compile(r"(?:^|/)(?:src/)?app/(?P<rest>.+)/route\.(?:t|j)sx?$")
PAGES_ROUTE = re.compile(r"(?:^|/)(?:src/)?pages/(?P<rest>.+)\.(?:t|j)sx?$")
EXPORT_METHOD = re.compile(
    r"""export\s+(?:async\s+)?(?:function|const|let|var)\s+(?P<method>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b"""
)
REQ_METHOD = re.compile(
    r"""(?:req|request)\.method\s*===?\s*[\"'](?P<method>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)[\"']""",
    re.IGNORECASE,
)


def extract_nextjs(ctx: FileContext) -> Extraction:
    result = Extraction()
    relative = ctx.relative_path.replace("\\", "/")
    app_match = APP_ROUTE.search(relative)
    if app_match:
        path = _route_path_from_app(app_match.group("rest"))
        methods = [match.group("method") for match in EXPORT_METHOD.finditer(ctx.source)]
        if not methods:
            return result
        index = EXPORT_METHOD.search(ctx.source)
        start = index.start() if index else 0
        for method in methods:
            emit_endpoint(result, ctx, method, path, start, "nextjs")
        return result
    pages_match = PAGES_ROUTE.search(relative)
    if not pages_match:
        return result
    rest = pages_match.group("rest")
    if not rest.startswith("api/") and rest != "api":
        return result
    path = _route_path_from_pages(rest)
    methods = [match.group("method").upper() for match in REQ_METHOD.finditer(ctx.source)]
    if not methods:
        methods = ["ANY"]
    for method in dict.fromkeys(methods):
        emit_endpoint(result, ctx, method, path, 0, "nextjs")
    return result


def _route_path_from_app(rest: str) -> str:
    parts = []
    for segment in rest.split("/"):
        if not segment or (segment.startswith("(") and segment.endswith(")")):
            continue
        if segment.startswith("@"):
            continue
        parts.append(_normalize_segment(segment))
    return normalize_path("/" + "/".join(parts) if parts else "/")


def _route_path_from_pages(rest: str) -> str:
    if rest.endswith("/index"):
        rest = rest[: -len("/index")]
    elif rest == "index":
        rest = ""
    parts = [_normalize_segment(segment) for segment in rest.split("/") if segment]
    return normalize_path("/" + "/".join(parts) if parts else "/")


def _normalize_segment(segment: str) -> str:
    if segment.startswith("[[...") and segment.endswith("]]"):
        return "{}"
    if segment.startswith("[...") and segment.endswith("]"):
        return "{}"
    if segment.startswith("[") and segment.endswith("]"):
        return "{}"
    return segment
