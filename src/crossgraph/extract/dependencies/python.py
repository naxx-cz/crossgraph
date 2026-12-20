"""Python pyproject.toml / Poetry dependency extraction."""

from __future__ import annotations

import re
import tomllib
from typing import Any

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.dependencies.coords import pypi_coordinate
from crossgraph.extract.dependencies.emit import depend_on_artifact, provide_artifact

PEP508_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
SKIP_POETRY = {"python"}


def extract_python_manifest(ctx: FileContext) -> Extraction:
    result = Extraction()
    try:
        data = tomllib.loads(ctx.source)
    except tomllib.TOMLDecodeError:
        return result
    if not isinstance(data, dict):
        return result
    project = data.get("project") if isinstance(data.get("project"), dict) else {}
    poetry = {}
    tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
    if isinstance(tool.get("poetry"), dict):
        poetry = tool["poetry"]

    name = str(project.get("name") or poetry.get("name") or "").strip()
    version = str(project.get("version") or poetry.get("version") or "").strip()
    if name:
        provide_artifact(
            result,
            ctx,
            pypi_coordinate(name),
            ecosystem="pypi",
            name=name,
            version=version or None,
        )

    for spec in project.get("dependencies") or []:
        _emit_pep508(result, ctx, spec, scope="runtime")
    optional = project.get("optional-dependencies") or {}
    if isinstance(optional, dict):
        for extra_name, specs in optional.items():
            for spec in specs or []:
                _emit_pep508(result, ctx, spec, scope=f"optional:{extra_name}")

    poetry_deps = poetry.get("dependencies") if isinstance(poetry.get("dependencies"), dict) else {}
    for dep_name, spec in poetry_deps.items():
        _emit_poetry(result, ctx, str(dep_name), spec, scope="runtime")
    groups = poetry.get("group") if isinstance(poetry.get("group"), dict) else {}
    for group_name, group in groups.items():
        if not isinstance(group, dict):
            continue
        deps = group.get("dependencies") if isinstance(group.get("dependencies"), dict) else {}
        for dep_name, spec in deps.items():
            _emit_poetry(result, ctx, str(dep_name), spec, scope=f"group:{group_name}")
    extras = poetry.get("extras") if isinstance(poetry.get("extras"), dict) else {}
    for extra_name, packages in extras.items():
        for package in packages or []:
            _emit_poetry(result, ctx, str(package), None, scope=f"optional:{extra_name}")
    dev = poetry.get("dev-dependencies") if isinstance(poetry.get("dev-dependencies"), dict) else {}
    for dep_name, spec in dev.items():
        _emit_poetry(result, ctx, str(dep_name), spec, scope="dev")
    return result


def _emit_pep508(result: Extraction, ctx: FileContext, spec: Any, *, scope: str) -> None:
    if not isinstance(spec, str):
        return
    match = PEP508_NAME.match(spec)
    if not match:
        return
    name = match.group(1)
    version = spec[match.end() :].strip() or None
    depend_on_artifact(
        result,
        ctx,
        pypi_coordinate(name),
        ecosystem="pypi",
        name=name,
        version=version,
        scope=scope,
    )


def _emit_poetry(
    result: Extraction,
    ctx: FileContext,
    name: str,
    spec: Any,
    *,
    scope: str,
) -> None:
    package = name.strip()
    if not package or package.lower() in SKIP_POETRY:
        return
    version = None
    if isinstance(spec, str):
        version = spec
    elif isinstance(spec, dict):
        version = str(spec.get("version") or "") or None
        if spec.get("optional"):
            scope = f"optional:{scope}"
    depend_on_artifact(
        result,
        ctx,
        pypi_coordinate(package),
        ecosystem="pypi",
        name=package,
        version=version,
        scope=scope,
    )
