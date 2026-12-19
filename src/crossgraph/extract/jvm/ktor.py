"""Ktor server routing and client extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_client_call, add_endpoint, line_of
from crossgraph.http_paths import join_http_paths

ROUTE_BLOCK = re.compile(r"""\broute\(\s*[\"'](?P<prefix>[^\"']+)[\"']\s*\)\s*\{""")
VERB = re.compile(
    r"""(?<![.\w])(?P<verb>get|post|put|patch|delete|head|options)\(\s*[\"'](?P<path>[^\"']+)[\"']""",
)
CLIENT = re.compile(
    r"""(?:client|httpClient|HttpClient)\s*\.\s*(?P<verb>get|post|put|patch|delete|request)\s*(?:<[^>]+>)?\s*\(\s*[\"'](?P<url>[^\"']+)[\"']""",
)


def extract_ktor(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    if ctx.language != "kotlin" or not _looks_like_ktor(source):
        return
    prefixes = _route_prefixes(source)
    for match in VERB.finditer(source):
        prefix = _prefix_at(prefixes, match.start())
        add_endpoint(
            result,
            ctx,
            match.group("verb"),
            join_http_paths(prefix, match.group("path")),
            line_of(source, match.start()),
            "ktor",
        )
    for match in CLIENT.finditer(source):
        verb = match.group("verb")
        add_client_call(
            result,
            ctx,
            "GET" if verb == "request" else verb,
            match.group("url"),
            line_of(source, match.start()),
            "ktor-client",
        )


def _looks_like_ktor(source: str) -> bool:
    return "io.ktor" in source or "routing {" in source or "embeddedServer" in source


def _route_prefixes(source: str) -> list[tuple[int, int, str]]:
    """Return (start, end, prefix) ranges for nested Ktor route blocks."""
    ranges: list[tuple[int, int, str]] = []
    for match in ROUTE_BLOCK.finditer(source):
        start = match.end() - 1
        end = _matching_brace(source, start)
        ranges.append((start, end, match.group("prefix")))
    return ranges


def _prefix_at(ranges: list[tuple[int, int, str]], index: int) -> str:
    active = [prefix for start, end, prefix in ranges if start <= index <= end]
    path = ""
    for prefix in active:
        path = join_http_paths(path, prefix)
    return path


def _matching_brace(source: str, open_index: int) -> int:
    depth = 0
    for index in range(open_index, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return len(source) - 1
