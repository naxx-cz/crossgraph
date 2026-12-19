"""Hono route extraction with basePath prefix resolution."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.web.emit import emit_endpoint
from crossgraph.extract.web.textutil import join_prefix

ROUTE = re.compile(
    r"""(?P<obj>app|hono|router|[A-Za-z_][\w]*)\s*\.\s*(?P<verb>get|post|put|patch|delete|head|options|all)\(\s*[\"'`](?P<path>[^\"'`]+)[\"'`]""",
    re.IGNORECASE,
)
BASE_PATH = re.compile(
    r"""(?:new\s+Hono(?:<[^>]*>)?\s*\([^)]*\)|[A-Za-z_][\w]*)\s*\.\s*basePath\(\s*[\"'`](?P<prefix>[^\"'`]+)[\"'`]"""
)
BASE_PATH_CALL = re.compile(r"""\.basePath\(\s*[\"'`](?P<prefix>[^\"'`]+)[\"'`]""")


def extract_hono(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if "hono" not in source.lower() and "Hono" not in source:
        return result
    prefix = _base_path(source)
    for match in ROUTE.finditer(source):
        method = "ANY" if match.group("verb").lower() == "all" else match.group("verb")
        emit_endpoint(
            result,
            ctx,
            method,
            join_prefix(prefix, match.group("path")),
            match.start(),
            "hono",
        )
    return result


def _base_path(source: str) -> str:
    match = BASE_PATH.search(source) or BASE_PATH_CALL.search(source)
    return match.group("prefix") if match else ""
