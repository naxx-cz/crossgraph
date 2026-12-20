"""Dispatch build-manifest extractors for published artifacts and library dependencies."""

from __future__ import annotations

from pathlib import Path

from crossgraph.extract.base import Extraction, FileContext
from crossgraph.extract.dependencies import (
    extract_gomod,
    extract_gradle,
    extract_maven,
    extract_npm,
    extract_nuget,
    extract_python_manifest,
    is_gradle_file,
    is_nuget_file,
)

MANIFEST_NAMES = {
    "pom.xml",
    "package.json",
    "go.mod",
    "pyproject.toml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "libs.versions.toml",
    "directory.packages.props",
}


def is_artifact_manifest(path: Path, relative_path: str = "") -> bool:
    name = path.name.lower()
    if name in MANIFEST_NAMES:
        return True
    return bool(is_gradle_file(path, relative_path) or is_nuget_file(path))


def extract_artifacts(ctx: FileContext) -> Extraction:
    name = ctx.path.name.lower()
    if name == "pom.xml":
        return extract_maven(ctx)
    if is_gradle_file(ctx.path, ctx.relative_path):
        return extract_gradle(ctx)
    if name == "package.json":
        return extract_npm(ctx)
    if name == "go.mod":
        return extract_gomod(ctx)
    if name == "pyproject.toml":
        return extract_python_manifest(ctx)
    if is_nuget_file(ctx.path):
        return extract_nuget(ctx)
    return Extraction()
