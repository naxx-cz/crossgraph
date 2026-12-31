---
name: pre-pr-checks
description: Run CrossGraph local checks before opening or updating a pull request, and keep the title Conventional Commit.
---

# Pre-PR checks

Use this skill before you open a pull request and again before every push that updates one.

## Steps

1. Install the dev environment: `uv sync --extra dev`.
2. Run `bash scripts/check-all.sh`.
3. If lint reports format drift, run `bash scripts/format.sh` on the files you changed, then re-run lint.
4. Confirm the pull request title with `bash scripts/check-pr-title.sh "<title>"`.
5. Push only after `check-all` succeeds. Then wait for GitHub Actions, including `test-postgres`, CodeQL, and Security.

## Title rules

- Conventional Commits, for example `fix: correct orphan boundary detection`.
- Squash-merge title must equal the pull request title. release-please depends on that commit message.
- One-commit branches should use the same subject as the pull request title.

## Do not

- Skip `check-all` because CI will run later.
- Merge a release-please pull request from this skill.
