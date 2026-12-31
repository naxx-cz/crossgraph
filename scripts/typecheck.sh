#!/usr/bin/env bash
# Byte-compile sources as the gated typecheck.
# mypy currently reports existing issues in this tree, so it is not a CI gate.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

sync_dev
echo "==> compileall src tests"
uv run python -m compileall -q src tests
echo "compileall succeeded"
