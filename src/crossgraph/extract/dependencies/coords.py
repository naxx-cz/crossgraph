"""Canonical artifact coordinates for Maven, npm, Go, PyPI, and NuGet."""

from __future__ import annotations

import re

PYPI_NORMALIZE = re.compile(r"[-_.]+")


def maven_coordinate(group_id: str, artifact_id: str) -> str:
    return f"maven:{group_id.strip()}:{artifact_id.strip()}"


def npm_coordinate(name: str) -> str:
    return f"npm:{name.strip()}"


def go_coordinate(module_path: str) -> str:
    return f"go:{module_path.strip()}"


def normalize_pypi_name(name: str) -> str:
    return PYPI_NORMALIZE.sub("-", name.strip()).lower()


def pypi_coordinate(name: str) -> str:
    return f"pypi:{normalize_pypi_name(name)}"


def nuget_coordinate(package_id: str) -> str:
    return f"nuget:{package_id.strip()}"


def artifact_display_name(coordinate: str) -> str:
    if ":" not in coordinate:
        return coordinate
    ecosystem, rest = coordinate.split(":", 1)
    if ecosystem == "maven" and ":" in rest:
        return rest.split(":", 1)[1]
    return rest
