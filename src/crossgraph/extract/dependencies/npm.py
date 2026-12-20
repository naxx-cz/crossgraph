"""npm / package.json artifact and dependency extraction."""

from __future__ import annotations

import json

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.dependencies.coords import npm_coordinate
from crossgraph.extract.dependencies.emit import depend_on_artifact, provide_artifact

DEPENDENCY_FIELDS = (
    ("dependencies", "runtime"),
    ("devDependencies", "dev"),
    ("peerDependencies", "peer"),
    ("optionalDependencies", "optional"),
)


def extract_npm(ctx: FileContext) -> Extraction:
    result = Extraction()
    try:
        data = json.loads(ctx.source)
    except json.JSONDecodeError:
        return result
    if not isinstance(data, dict):
        return result
    name = str(data.get("name") or "").strip()
    version = str(data.get("version") or "").strip()
    private = bool(data.get("private"))
    if name:
        provide_artifact(
            result,
            ctx,
            npm_coordinate(name),
            ecosystem="npm",
            name=name,
            version=version or None,
            extra={"private": private},
        )
    for field, scope in DEPENDENCY_FIELDS:
        deps = data.get(field) or {}
        if not isinstance(deps, dict):
            continue
        for dep_name, dep_version in deps.items():
            package = str(dep_name).strip()
            if not package:
                continue
            depend_on_artifact(
                result,
                ctx,
                npm_coordinate(package),
                ecosystem="npm",
                name=package,
                version=str(dep_version).strip() or None,
                scope=scope,
            )
    return result
