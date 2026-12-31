#!/usr/bin/env bash
# Apply Ruff formatting. Pass paths to limit the rewrite.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

sync_dev
if [[ "$#" -eq 0 ]]; then
  uv run ruff format src tests
else
  uv run ruff format "$@"
fi
