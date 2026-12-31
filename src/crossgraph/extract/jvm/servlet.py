"""Jakarta / Java EE servlet endpoint extraction."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.http_emit import add_endpoint, line_of
from crossgraph.extract.jvm.annotations import STRING_ARG
from crossgraph.extract.jvm.webxml import load_webxml, servlet_patterns_for

CLASS_NAME = re.compile(r"\b(?:class|record)\s+([A-Za-z_][\w]*)")
DO_METHODS = {
    "doGet": "GET",
    "doPost": "POST",
    "doPut": "PUT",
    "doDelete": "DELETE",
    "doHead": "HEAD",
    "doOptions": "OPTIONS",
}
NAMED_PATTERNS = re.compile(
    r"""(?:urlPatterns|value)\s*=\s*(?:\{(?P<array>[^}]*)\}|[\"'](?P<single>[^\"']+)[\"'])"""
)


def extract_servlet_http(ctx: FileContext, result: Extraction) -> None:
    source = ctx.source
    class_match = CLASS_NAME.search(source)
    class_name = class_match.group(1) if class_match else ""
    mappings = load_webxml(ctx.repo_root)
    annotated = _webservlet_patterns(source)
    mapped = list(servlet_patterns_for(class_name, mappings)) if class_name else []
    if not annotated and not mapped and not _looks_like_servlet(source):
        return
    patterns = annotated or mapped
    if not patterns:
        return
    methods = _servlet_methods(source)
    if not methods:
        methods = ["ANY"]
    line = line_of(source, class_match.start()) if class_match else 1
    for pattern in patterns:
        path = pattern if pattern.startswith("/") else f"/{pattern}"
        for method in methods:
            add_endpoint(result, ctx, method, path, line, "jakarta-servlet")


def _looks_like_servlet(source: str) -> bool:
    return (
        "@WebServlet" in source
        or "HttpServlet" in source
        or "jakarta.servlet" in source
        or "javax.servlet" in source
    )


def _webservlet_patterns(source: str) -> list[str]:
    patterns: list[str] = []
    for args, _start in _annotation_blocks(source, "WebServlet"):
        named = NAMED_PATTERNS.search(args)
        if named:
            if named.group("single"):
                patterns.append(named.group("single"))
            else:
                patterns.extend(STRING_ARG.findall(named.group("array") or ""))
            continue
        patterns.extend(STRING_ARG.findall(args))
    return [item if item.startswith("/") else f"/{item}" for item in patterns if item]


def _servlet_methods(source: str) -> list[str]:
    methods: list[str] = []
    for name, method in DO_METHODS.items():
        if re.search(rf"\b{name}\s*\(", source):
            methods.append(method)
    if not methods and re.search(r"\bservice\s*\(", source):
        methods.append("ANY")
    return methods


def _annotation_blocks(source: str, name: str) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    needle = f"@{name}"
    start = 0
    while True:
        index = source.find(needle, start)
        if index < 0:
            break
        after = index + len(needle)
        if after < len(source) and (source[after].isalnum() or source[after] == "_"):
            start = after
            continue
        cursor = after
        while cursor < len(source) and source[cursor].isspace():
            cursor += 1
        args = ""
        if cursor < len(source) and source[cursor] == "(":
            end = _matching_paren(source, cursor)
            args = source[cursor + 1 : end]
            start = end + 1
        else:
            start = after
        found.append((args, index))
    return found


def _matching_paren(source: str, open_index: int) -> int:
    depth = 0
    for cursor in range(open_index, len(source)):
        char = source[cursor]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return cursor
    return len(source) - 1
