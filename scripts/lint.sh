#!/usr/bin/env bash
# Lint, format-check changed Python files, and typecheck.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

sync_dev

echo "==> ruff check"
uv run ruff check

echo "==> ruff format --check (changed Python files)"
format_base="${CROSSGRAPH_FORMAT_BASE:-}"
if [[ -z "${format_base}" ]]; then
  if git rev-parse --verify origin/main >/dev/null 2>&1; then
    format_base="origin/main"
  elif git rev-parse --verify main >/dev/null 2>&1; then
    format_base="main"
  fi
fi

mapfile -t format_files < <(
  {
    if [[ -n "${format_base}" ]]; then
      git diff --name-only --diff-filter=ACMR "${format_base}" -- '*.py' || true
    fi
    git diff --name-only --diff-filter=ACMR -- '*.py' || true
    git ls-files --others --exclude-standard -- '*.py' || true
  } | awk 'NF && $0 !~ /^tests\/fixtures\//' | sort -u
)

if [[ "${#format_files[@]}" -eq 0 ]]; then
  echo "No changed Python files to format-check"
else
  uv run ruff format --check "${format_files[@]}"
fi

echo "==> typecheck"
bash "${ROOT}/scripts/typecheck.sh"
