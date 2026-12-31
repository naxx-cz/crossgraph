#!/usr/bin/env bash
# Check that a pull request title follows Conventional Commits.
set -euo pipefail

TITLE="${1:-${TITLE:-}}"
if [[ -z "${TITLE}" ]]; then
  echo "Usage: scripts/check-pr-title.sh 'feat: short description'" >&2
  echo "Or set TITLE to the pull request title." >&2
  exit 1
fi

python3 - "${TITLE}" <<'PY'
import re
import sys

title = sys.argv[1].strip()
pattern = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(\([a-z0-9._/-]+\))?!?: .+"
)
if not pattern.match(title):
    print(
        "PR title must follow Conventional Commits, "
        "for example: feat: add scan filter",
        file=sys.stderr,
    )
    print(f"Got: {title!r}", file=sys.stderr)
    raise SystemExit(1)
print(f"PR title is a Conventional Commit: {title}")
PY
