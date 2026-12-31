#!/usr/bin/env bash
# Scan Python dependencies for known vulnerabilities.
# Uses uvx pip-audit so the check does not add a project dependency.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

need_uv
sync_dev

echo "==> pip-audit"
uvx pip-audit --progress-spinner off
echo "security scan succeeded"
