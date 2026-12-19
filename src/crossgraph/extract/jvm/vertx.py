"""Vert.x Web router and WebClient extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, line_of

ROUTER_VERB = re.compile(
    r"""(?:router|Router)\s*\.\s*(?P<verb>get|post|put|patch|delete|head|options)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)
ROUTER_ROUTE = re.compile(
    r"""(?:router|Router)\s*\.\s*route\(\s*(?:HttpMethod\.)?(?P<verb>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s*,\s*[\"'](?P<path>[^\"']+)[\"']""",
)
WEBCLIENT = re.compile(
    r"""(?:webClient|WebClient|client)\s*\.\s*(?P<verb>get|post|put|patch|delete|getAbs|postAbs|requestAbs)\(\s*(?:HttpMethod\.(?P<absverb>GET|POST|PUT|PATCH|DELETE)\s*,\s*)?[\"'](?P<url>[^\"']+)[\"']""",
)


def extract_vertx(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not _looks_like_vertx(source):
        return
    for match in ROUTER_VERB.finditer(source):
        add_endpoint(
            result,
            ctx,
            match.group("verb"),
            match.group("path"),
            line_of(source, match.start()),
            "vertx",
        )
    for match in ROUTER_ROUTE.finditer(source):
        add_endpoint(
            result,
            ctx,
            match.group("verb"),
            match.group("path"),
            line_of(source, match.start()),
            "vertx",
        )
    for match in WEBCLIENT.finditer(source):
        verb = match.group("absverb") or match.group("verb")
        method = {
            "getAbs": "GET",
            "postAbs": "POST",
            "requestAbs": match.group("absverb") or "GET",
        }.get(verb, verb)
        add_client_call(
            result,
            ctx,
            method,
            match.group("url"),
            line_of(source, match.start()),
            "vertx-webclient",
        )


def _looks_like_vertx(source: str) -> bool:
    return "io.vertx" in source or "Router.router" in source or "WebClient.create" in source
