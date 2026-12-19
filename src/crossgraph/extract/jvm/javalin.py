"""Javalin HTTP endpoint extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_endpoint, line_of

JAVALIN_ROUTE = re.compile(
    r"""(?:app|javalin|server)\s*\.\s*(?P<verb>get|post|put|patch|delete|head|options)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)


def extract_javalin(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not _looks_like_javalin(source):
        return
    for match in JAVALIN_ROUTE.finditer(source):
        add_endpoint(
            result,
            ctx,
            match.group("verb"),
            match.group("path"),
            line_of(source, match.start()),
            "javalin",
        )


def _looks_like_javalin(source: str) -> bool:
    return "io.javalin" in source or "Javalin.create" in source
