# CrossGraph agent instructions

Development on this repository is usually done by coding agents. Run the repo scripts yourself at the moments below. Do not wait for a CI round-trip to discover a local failure.

Public docs are English. Keep pull request titles in Conventional Commits.

## Before opening or updating a pull request

```bash
uv sync --extra dev
bash scripts/check-all.sh
bash scripts/check-pr-title.sh "feat: short description"
```

`scripts/check-all.sh` runs lint, unit tests, PostgreSQL tests, package smoke, Docker smoke, the GitHub Action fixture, and `pip-audit`. PostgreSQL and Docker skip when those tools are missing; install them or set `CROSSGRAPH_TEST_DATABASE_URL` when you can.

Fix every failure before you push. After the pull request is open, wait until GitHub Actions is green, including `test-postgres`, CodeQL, and the Security workflow jobs.

## Pull request titles and squash merges

This repository squash-merges. The pull request title becomes the commit on `main`. release-please reads that commit to choose the next version and to write `CHANGELOG.md`.

- Title must match Conventional Commits, for example `feat: add Helm extractor`.
- The squash commit title must equal the pull request title.
- Keep the branch commit subject identical to the pull request title when the branch has one commit.
- Allowed types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`.

Details: [CONTRIBUTING.md](CONTRIBUTING.md).

## After a release pull request merges

release-please opens `chore(main): release X.Y.Z`. Do not merge that pull request unless the repository owner has approved the release.

After the owner merges it, wait for the publish workflows, then run:

```bash
CROSSGRAPH_VERIFY_WAIT=600 bash scripts/verify-release.sh X.Y.Z
```

That script checks the GitHub release, PyPI, the GHCR manifest, the MCP Registry `isLatest` flag, and the moving `v0` tag.

## Skills

| When | Skill |
| --- | --- |
| Opening or updating a pull request | `.cursor/skills/pre-pr-checks/SKILL.md` |
| Adding a language, framework, or boundary | `.cursor/skills/add-technology/SKILL.md` |
| Cutting or verifying a release | `.cursor/skills/release/SKILL.md` |

## Scripts

See [scripts/README.md](scripts/README.md).
