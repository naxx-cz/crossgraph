"""Shared text helpers for proto and GraphQL parsing."""

from __future__ import annotations


def line_of(source: str, index: int) -> int:
    return source[:index].count("\n") + 1


def strip_c_comments(source: str) -> str:
    """Remove // and /* */ comments while preserving newlines and string contents."""
    out: list[str] = []
    i = 0
    n = len(source)
    quote: str | None = None
    while i < n:
        char = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if quote:
            out.append(char)
            if char == "\\" and i + 1 < n:
                out.append(source[i + 1])
                i += 2
                continue
            if char == quote:
                quote = None
            i += 1
            continue
        if char in {'"', "'"}:
            quote = char
            out.append(char)
            i += 1
            continue
        if char == "/" and nxt == "/":
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if char == "/" and nxt == "*":
            out.append(" ")
            out.append(" ")
            i += 2
            while i < n and not (source[i] == "*" and i + 1 < n and source[i + 1] == "/"):
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append(" ")
                out.append(" ")
                i += 2
            continue
        out.append(char)
        i += 1
    return "".join(out)


def strip_hash_comments(source: str) -> str:
    out: list[str] = []
    i = 0
    n = len(source)
    quote: str | None = None
    triple = False
    while i < n:
        if source.startswith('"""', i) or source.startswith("'''", i):
            marker = source[i : i + 3]
            out.append(marker)
            i += 3
            end = source.find(marker, i)
            if end == -1:
                out.append(source[i:])
                break
            out.append(source[i:end])
            out.append(marker)
            i = end + 3
            continue
        char = source[i]
        if quote:
            out.append(char)
            if char == "\\" and i + 1 < n:
                out.append(source[i + 1])
                i += 2
                continue
            if char == quote:
                quote = None
            i += 1
            continue
        if char in {'"', "'"}:
            quote = char
            out.append(char)
            i += 1
            continue
        if char == "#" and not triple:
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        out.append(char)
        i += 1
    return "".join(out)


def matching_brace(source: str, open_index: int) -> int:
    depth = 0
    quote: str | None = None
    i = open_index
    while i < len(source):
        char = source[i]
        if quote:
            if char == "\\":
                i += 2
                continue
            if char == quote:
                quote = None
            i += 1
            continue
        if char in {'"', "'", "`"}:
            quote = char
            i += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def iter_named_blocks(source: str, keyword: str) -> list[tuple[str, str, int, int]]:
    """Return (name, body, start, body_start) for `keyword Name { ... }` blocks."""
    import re

    pattern = re.compile(rf"\b{keyword}\s+([A-Za-z_][\w.]*)\s*\{{")
    blocks: list[tuple[str, str, int, int]] = []
    for match in pattern.finditer(source):
        open_index = match.end() - 1
        close_index = matching_brace(source, open_index)
        if close_index == -1:
            continue
        blocks.append((match.group(1), source[open_index + 1 : close_index], match.start(), open_index + 1))
    return blocks
