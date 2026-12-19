"""Express route extraction with same-file mount prefix resolution."""

from __future__ import annotations

import re

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.web.emit import emit_endpoint
from crossgraph.extract.web.textutil import join_prefix

ROUTE = re.compile(
    r"""(?P<obj>app|router|server|[A-Za-z_][\w]*)\s*\.\s*(?P<verb>get|post|put|patch|delete|head|options|all)\(\s*[\"'`](?P<path>[^\"'`]+)[\"'`]""",
    re.IGNORECASE,
)
MOUNT = re.compile(
    r"""(?:app|server|[A-Za-z_][\w]*)\s*\.\s*use\(\s*[\"'`](?P<prefix>[^\"'`]+)[\"'`]\s*,\s*(?P<router>[A-Za-z_][\w]*)""",
)
ROUTER_CTOR = re.compile(
    r"""(?:const|let|var)\s+(?P<name>[A-Za-z_][\w]*)\s*=\s*(?:express\s*\.\s*)?Router\s*\("""
)


def extract_express(ctx: FileContext) -> Extraction:
    result = Extraction()
    source = ctx.source
    if "express" not in source.lower() and "Router(" not in source:
        return result
    prefixes = _router_prefixes(source)
    routers = {match.group("name") for match in ROUTER_CTOR.finditer(source)}
    routers.update(prefixes)
    for match in ROUTE.finditer(source):
        obj = match.group("obj")
        path = match.group("path")
        prefix = ""
        if obj in prefixes:
            prefix = prefixes[obj]
        elif obj in {"router"} and "router" in prefixes:
            prefix = prefixes["router"]
        elif obj not in {"app", "server", "router"} and obj not in routers and obj not in prefixes:
            continue
        method = "ANY" if match.group("verb").lower() == "all" else match.group("verb")
        emit_endpoint(
            result,
            ctx,
            method,
            join_prefix(prefix, path),
            match.start(),
            "express",
        )
    return result


def _router_prefixes(source: str) -> dict[str, str]:
    prefixes: dict[str, str] = {}
    for match in MOUNT.finditer(source):
        prefixes[match.group("router")] = match.group("prefix")
    return prefixes
