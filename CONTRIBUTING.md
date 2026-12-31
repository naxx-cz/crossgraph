# Contributing

## Check scripts

Install [uv](https://docs.astral.sh/uv/) and run the same checks CI uses:

```bash
uv sync --extra dev
bash scripts/check-all.sh
```

Useful entry points: `scripts/lint.sh`, `scripts/test.sh`, `scripts/test-postgres.sh`, `scripts/package.sh`, `scripts/docker-smoke.sh`, `scripts/github-action-fixture.sh`, `scripts/security-scan.sh`, and `scripts/verify-release.sh <version>`. PostgreSQL tests start Docker Postgres when `CROSSGRAPH_TEST_DATABASE_URL` is unset; they skip when neither a URL nor Docker is available. See [scripts/README.md](scripts/README.md) and [AGENTS.md](AGENTS.md).

## Pull request titles

This repository squash-merges pull requests. The pull request title becomes the commit on `main`, and release-please uses that commit to decide the next version and to write `CHANGELOG.md`.

GitHub's current squash default is `COMMIT_OR_PR_TITLE`: a pull request with one commit lands that commit's subject on `main`. Keep the branch commit subject identical to the Conventional Commit pull request title. If a squash commit on `main` is not parseable, add a release-please override to the merged pull request body:

```
BEGIN_COMMIT_OVERRIDE
feat: short description of the change
END_COMMIT_OVERRIDE
```

Use a [Conventional Commits](https://www.conventionalcommits.org/) title:

| Title | Next version |
| --- | --- |
| `fix: correct orphan boundary detection` | patch (`0.2.0` → `0.2.1`) |
| `feat: add Helm chart extractor` | minor (`0.2.0` → `0.3.0`) |
| `feat!: change MCP blast_radius payload` | major (`0.2.0` → `1.0.0`) |
| `docs: clarify workspace setup` | no release by itself |
| `ci: add release-please` | no release by itself |

A breaking change can also be marked with a `BREAKING CHANGE:` footer in the pull request body.

Allowed types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`. An optional scope is allowed, for example `fix(mcp): ...`.

CI checks the pull request title. Release pull requests opened by release-please already use a conventional title such as `chore(main): release 0.3.0`. Dependabot pull requests use `chore(deps):` or `ci(deps):` titles so they pass the same check.

## Security scans

Pull requests run CodeQL, pip-audit, Ruff security rules, gitleaks, and a Trivy scan of the Docker image. Details and accepted findings: [docs/security-scanning.md](docs/security-scanning.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## Releases

See the Releases section in [README.md](README.md). After a release pull request merges, verify publishes with `bash scripts/verify-release.sh X.Y.Z`. Do not merge a release-please pull request unless the repository owner has approved that release.
