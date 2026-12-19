"""Helidon SE functional routing and WebClient extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, line_of
from crossgraph.http_paths import join_http_paths

ROUTE = re.compile(
    r"""\.(?P<verb>get|post|put|patch|delete|head|options)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)
REGISTER = re.compile(r"""\.register\(\s*[\"'](?P<prefix>[^\"']+)[\"']""")
WEBCLIENT_URI = re.compile(
    r"""\.(?P<verb>get|post|put|patch|delete|head|options|method)\(\s*\)(?:\s*\.\s*uri\(\s*[\"'](?P<url>[^\"']+)[\"']\s*\))?""",
)
WEBCLIENT_URI_DIRECT = re.compile(
    r"""(?:webClient|WebClient|client)\s*\.\s*(?P<verb>get|post|put|patch|delete)\(\s*[\"'](?P<url>[^\"']+)[\"']""",
)


def extract_helidon_se(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if not _looks_like_helidon_se(source):
        return
    registers = [(match.start(), match.group("prefix")) for match in REGISTER.finditer(source)]
    for match in ROUTE.finditer(source):
        prefix = ""
        for start, registered in registers:
            if start < match.start():
                prefix = registered
        add_endpoint(
            result,
            ctx,
            match.group("verb"),
            join_http_paths(prefix, match.group("path")) if prefix else match.group("path"),
            line_of(source, match.start()),
            "helidon-se",
        )
    for match in WEBCLIENT_URI_DIRECT.finditer(source):
        add_client_call(
            result,
            ctx,
            match.group("verb"),
            match.group("url"),
            line_of(source, match.start()),
            "helidon-webclient",
        )
    if "WebClient" in source or "webClient" in source:
        for match in WEBCLIENT_URI.finditer(source):
            url = match.group("url")
            if not url:
                window = source[match.end() : match.end() + 160]
                uri = re.search(r"""\.uri\(\s*[\"']([^\"']+)[\"']""", window)
                url = uri.group(1) if uri else ""
            if not url:
                continue
            verb = match.group("verb")
            add_client_call(
                result,
                ctx,
                "GET" if verb == "method" else verb,
                url,
                line_of(source, match.start()),
                "helidon-webclient",
            )


def _looks_like_helidon_se(source: str) -> bool:
    return (
        "io.helidon.webserver" in source
        or "HttpRouting" in source
        or "io.helidon.webclient" in source
        or ("Routing.builder" in source and "helidon" in source.lower())
    )
