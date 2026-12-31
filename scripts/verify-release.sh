#!/usr/bin/env bash
# Verify that a published CrossGraph version is visible on GitHub, PyPI, GHCR, and the MCP Registry.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

VERSION="${1:-}"
if [[ -z "${VERSION}" ]]; then
  echo "Usage: scripts/verify-release.sh <version>" >&2
  echo "Example: scripts/verify-release.sh 0.6.0" >&2
  exit 1
fi
VERSION="${VERSION#v}"
WAIT_SECONDS="${CROSSGRAPH_VERIFY_WAIT:-0}"

python3 - "${VERSION}" "${WAIT_SECONDS}" <<'PY'
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

version = sys.argv[1]
wait_seconds = int(sys.argv[2])
tag = f"v{version}"
major = f"v{version.split('.', 1)[0]}"
repo = os.environ.get("GITHUB_REPOSITORY", "naxx-cz/crossgraph")
owner, name = repo.split("/", 1)
server_name = "io.github.naxx-cz/crossgraph"
errors: list[str] = []


def fetch(url: str, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "crossgraph-verify-release",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def check_once() -> list[str]:
    found: list[str] = []

    status, body = fetch(
        f"https://api.github.com/repos/{owner}/{name}/releases/tags/{tag}",
        github_headers(),
    )
    if status != 200:
        found.append(f"GitHub release {tag} is missing (HTTP {status})")
    else:
        release = json.loads(body.decode("utf-8"))
        if release.get("draft") or release.get("prerelease"):
            found.append(f"GitHub release {tag} is a draft or prerelease")
        else:
            print(f"GitHub release {tag}: {release.get('html_url')}")

    status, body = fetch(f"https://pypi.org/pypi/crossgraph/{version}/json")
    if status != 200:
        found.append(f"PyPI crossgraph=={version} is missing (HTTP {status})")
    else:
        print(f"PyPI crossgraph=={version} is published")

    token_status, token_body = fetch(
        f"https://ghcr.io/token?service=ghcr.io&scope=repository:{owner}/{name}:pull"
    )
    if token_status != 200:
        found.append(f"GHCR token request failed (HTTP {token_status})")
    else:
        token = json.loads(token_body.decode("utf-8"))["token"]
        manifest_status, _ = fetch(
            f"https://ghcr.io/v2/{owner}/{name}/manifests/{version}",
            {
                "Authorization": f"Bearer {token}",
                "Accept": ",".join(
                    [
                        "application/vnd.oci.image.index.v1+json",
                        "application/vnd.docker.distribution.manifest.list.v2+json",
                        "application/vnd.oci.image.manifest.v1+json",
                        "application/vnd.docker.distribution.manifest.v2+json",
                    ]
                ),
            },
        )
        if manifest_status != 200:
            found.append(f"GHCR ghcr.io/{owner}/{name}:{version} is missing (HTTP {manifest_status})")
        else:
            print(f"GHCR ghcr.io/{owner}/{name}:{version} manifest is present")

    encoded = urllib.request.quote(server_name, safe="")
    status, body = fetch(
        f"https://registry.modelcontextprotocol.io/v0/servers/{encoded}/versions/{version}"
    )
    if status != 200:
        found.append(f"MCP Registry {server_name} {version} is missing (HTTP {status})")
    else:
        payload = json.loads(body.decode("utf-8"))
        meta = payload.get("_meta", {}).get("io.modelcontextprotocol.registry/official", {})
        if payload.get("server", {}).get("version") != version:
            found.append("MCP Registry version field does not match the requested version")
        elif not meta.get("isLatest"):
            found.append(f"MCP Registry {server_name} {version} is not marked isLatest")
        else:
            print(f"MCP Registry {server_name} {version} isLatest=true")

    status, body = fetch(
        f"https://api.github.com/repos/{owner}/{name}/git/ref/tags/{tag}",
        github_headers(),
    )
    version_sha = None
    if status != 200:
        found.append(f"Git tag {tag} is missing (HTTP {status})")
    else:
        ref = json.loads(body.decode("utf-8"))
        version_sha = _resolve_tag_sha(ref)

    status, body = fetch(
        f"https://api.github.com/repos/{owner}/{name}/git/ref/tags/{major}",
        github_headers(),
    )
    if status != 200:
        found.append(f"Moving major tag {major} is missing (HTTP {status})")
    else:
        major_sha = _resolve_tag_sha(json.loads(body.decode("utf-8")))
        if version_sha and major_sha != version_sha:
            found.append(f"{major} points at {major_sha}, expected {tag} ({version_sha})")
        elif version_sha:
            print(f"{major} points at {tag} ({version_sha})")

    return found


def _resolve_tag_sha(ref: dict) -> str:
    obj = ref.get("object") or {}
    sha = obj.get("sha")
    if obj.get("type") == "tag" and sha:
        status, body = fetch(
            f"https://api.github.com/repos/{owner}/{name}/git/tags/{sha}",
            github_headers(),
        )
        if status == 200:
            tagged = json.loads(body.decode("utf-8"))
            return tagged.get("object", {}).get("sha") or sha
    return sha or ""


deadline = time.time() + wait_seconds
while True:
    errors = check_once()
    if not errors:
        print(f"Release {version} is published on GitHub, PyPI, GHCR, and the MCP Registry")
        raise SystemExit(0)
    if time.time() >= deadline:
        raise SystemExit("\n".join(errors))
    print("Release artifacts are not ready yet; retrying...")
    for item in errors:
        print(f"  {item}")
    time.sleep(15)
PY
