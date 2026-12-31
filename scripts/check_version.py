#!/usr/bin/env python3
"""Check that CrossGraph version fields stay consistent."""

from __future__ import annotations

import argparse
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def collect_errors(expected_version: str | None = None) -> tuple[str, str, list[str]]:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = pyproject["project"]["version"]
    name = pyproject["project"]["name"]
    init_text = (ROOT / "src/crossgraph/__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__ = "([^"]+)"$', init_text, re.M)
    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    errors: list[str] = []

    if expected_version and version != expected_version:
        errors.append(f"pyproject.toml version {version!r} != expected {expected_version!r}")
    if not match:
        errors.append("src/crossgraph/__init__.py is missing __version__")
    elif match.group(1) != version:
        errors.append("__version__ does not match pyproject.toml")
    if server.get("version") != version:
        errors.append("server.json version does not match pyproject.toml")

    pypi = [pkg for pkg in server.get("packages", []) if pkg.get("registryType") == "pypi"]
    oci = [pkg for pkg in server.get("packages", []) if pkg.get("registryType") == "oci"]
    if not pypi:
        errors.append("server.json is missing the PyPI package")
    if not oci:
        errors.append("server.json is missing the OCI package")
    for pkg in pypi:
        if pkg.get("identifier") != name or pkg.get("version") != version:
            errors.append("server.json PyPI package does not match project name/version")
    for pkg in oci:
        if not str(pkg.get("identifier", "")).endswith(f":{version}"):
            errors.append("server.json OCI identifier does not match project version")

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    marker = f"mcp-name: {server['name']}"
    if marker not in readme:
        errors.append("README.md is missing the MCP Registry mcp-name marker")

    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = [pkg for pkg in lock.get("package", []) if pkg.get("name") == name]
    if not locked or locked[0].get("version") != version:
        errors.append("uv.lock version does not match pyproject.toml")
    return name, version, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--expected",
        help="Require this version (a leading v is ignored), for example 0.6.0 or v0.6.0",
    )
    args = parser.parse_args()
    expected = (
        args.expected[1:] if args.expected and args.expected.startswith("v") else args.expected
    )
    name, version, errors = collect_errors(expected)
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"{name} {version} metadata is consistent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
