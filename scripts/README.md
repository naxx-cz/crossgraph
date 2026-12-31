# Check scripts

These scripts are the local equivalent of GitHub Actions. CI jobs call the same files.

| Script | Purpose |
| --- | --- |
| `scripts/lint.sh` | `ruff check`, format-check changed Python files, byte-compile `src` and `tests` |
| `scripts/format.sh` | Apply `ruff format` |
| `scripts/typecheck.sh` | `compileall` of `src` and `tests` |
| `scripts/test.sh` | Unit tests (`pytest`) |
| `scripts/test-postgres.sh` | PostgreSQL tests; starts Docker Postgres when needed, otherwise skips |
| `scripts/package.sh` | Version-field check, `uv build`, wheel install, `uvx` smoke test |
| `scripts/docker-smoke.sh` | `docker build` plus `--help` / `--version`; skips without Docker |
| `scripts/github-action-fixture.sh` | Blast-radius action against `tests/fixtures/multi-repo` |
| `scripts/check-all.sh` | Pre-PR bundle of the checks above plus `security-scan.sh` |
| `scripts/security-scan.sh` | `uvx pip-audit` against the locked environment |
| `scripts/check-pr-title.sh` | Conventional Commit pull request title |
| `scripts/verify-release.sh` | After a release: GitHub release, PyPI, GHCR, MCP Registry `isLatest`, moving major tag |

```bash
uv sync --extra dev
bash scripts/check-all.sh
bash scripts/verify-release.sh 0.6.0
```

Set `CROSSGRAPH_REQUIRE_POSTGRES=1` or `CROSSGRAPH_REQUIRE_DOCKER=1` to fail instead of skipping those checks. Set `CROSSGRAPH_VERIFY_WAIT=600` to retry `verify-release.sh` while publishes finish.
