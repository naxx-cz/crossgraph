"""Fastify route extraction with register prefix resolution."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.web.emit import emit_endpoint
from crossgraph.extract.web.textutil import join_prefix

ROUTE_CALL = re.compile(
    r"""(?P<obj>fastify|app|server|instance|[A-Za-z_][\w]*)\s*\.\s*(?P<verb>get|post|put|patch|delete|head|options|all)\(\s*[\"'`](?P<path>[^\"'`]+)[\"'`]""",
    re.IGNORECASE,
)
ROUTE_OBJECT = re.compile(
    r"""(?P<obj>fastify|app|server|instance|[A-Za-z_][\w]*)\s*\.\s*route\(\s*\{(?P<body>[^}]+)\}""",
    re.DOTALL,
)
OBJECT_METHOD = re.compile(r"""method\s*:\s*[\"'`](?P<method>[^\"'`]+)[\"'`]""", re.IGNORECASE)
OBJECT_URL = re.compile(r"""(?:url|path)\s*:\s*[\"'`](?P<url>[^\"'`]+)[\"'`]""")
REGISTER_PREFIX = re.compile(
    r"""\.register\([\s\S]*?prefix\s*:\s*[\"'`](?P<prefix>[^\"'`]+)[\"'`]""",
)


def extract_fastify(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if "fastify" not in source.lower():
        return result
    prefix = _file_prefix(source)
    for match in ROUTE_CALL.finditer(source):
        method = "ANY" if match.group("verb").lower() == "all" else match.group("verb")
        obj = match.group("obj")
        route_prefix = prefix if prefix and obj not in {"fastify"} else ""
        emit_endpoint(
            result,
            ctx,
            method,
            join_prefix(route_prefix, match.group("path")),
            match.start(),
            "fastify",
        )
    for match in ROUTE_OBJECT.finditer(source):
        body = match.group("body")
        url_match = OBJECT_URL.search(body)
        if not url_match:
            continue
        method_match = OBJECT_METHOD.search(body)
        method = method_match.group("method") if method_match else "GET"
        obj = match.group("obj")
        route_prefix = prefix if prefix and obj not in {"fastify"} else ""
        emit_endpoint(
            result,
            ctx,
            method,
            join_prefix(route_prefix, url_match.group("url")),
            match.start(),
            "fastify",
        )
    return result


def _file_prefix(source: str) -> str:
    prefixes = [match.group("prefix") for match in REGISTER_PREFIX.finditer(source)]
    unique = list(dict.fromkeys(prefixes))
    if len(unique) == 1:
        return unique[0]
    return ""
