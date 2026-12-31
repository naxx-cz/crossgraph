---
name: release
description: Follow the CrossGraph release-please flow, never merge a release pull request without owner approval, and verify publishes afterwards.
---

# Release

release-please watches `main` and keeps one release pull request up to date. That pull request bumps `pyproject.toml`, `src/crossgraph/__init__.py`, `uv.lock`, and `server.json`, and writes `CHANGELOG.md`.

## Agent rules

- Do not merge a release-please pull request unless the repository owner explicitly approved that release.
- Do not create version-bump commits by hand while release-please is in use.
- Pull request titles on `main` must stay Conventional Commits so the next release pull request is correct.

## After the owner merges the release pull request

1. Wait for `release-please.yml` to create the `vX.Y.Z` tag and GitHub release, then for the dispatched GHCR, PyPI, and MCP Registry publishes.
2. Run:

```bash
CROSSGRAPH_VERIFY_WAIT=600 bash scripts/verify-release.sh X.Y.Z
```

3. Report any missing artifact. Do not republish by hand unless the owner asks.

## Manual publish

A GitHub release with tag `vX.Y.Z` still triggers the same workflows when the version fields match that tag. Prefer the release-please path.
