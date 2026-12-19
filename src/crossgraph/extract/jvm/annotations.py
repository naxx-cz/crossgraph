"""Shared JVM annotation parsing helpers."""

from __future__ import annotations

import re

ANNOTATION = re.compile(
    r"@(?P<name>[A-Za-z_][\w.]*)\s*(?:\((?P<args>(?:[^()]|\([^()]*\))*)\))?",
)
STRING_ARG = re.compile(r"""[\"']([^\"']+)[\"']""")
NAMED_PATH = re.compile(
    r"""(?:uri|value|path|baseUri|basePath)\s*=\s*[\"']([^\"']+)[\"']""",
)
POSITIONAL_PATH = re.compile(r"""^\s*[\"']([^\"']+)[\"']""")


def iter_annotations(source: str) -> list[tuple[str, str, int]]:
    found: list[tuple[str, str, int]] = []
    for match in ANNOTATION.finditer(source):
        found.append((match.group("name").split(".")[-1], match.group("args") or "", match.start()))
    return found


def annotation_path(args: str) -> str:
    if not args or not args.strip():
        return ""
    named = NAMED_PATH.search(args)
    if named:
        return named.group(1)
    positional = POSITIONAL_PATH.search(args)
    if positional:
        return positional.group(1)
    any_string = STRING_ARG.search(args)
    return any_string.group(1) if any_string else ""


def has_annotation(source: str, *names: str) -> bool:
    wanted = set(names)
    return any(name in wanted for name, _args, _start in iter_annotations(source))


def first_annotation_path(source: str, *names: str) -> str:
    wanted = set(names)
    for name, args, _start in iter_annotations(source):
        if name in wanted:
            path = annotation_path(args)
            if path:
                return path
    return ""
