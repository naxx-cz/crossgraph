#!/usr/bin/env bash
# Pre-PR checks: lint, unit tests, Postgres, package, Docker, GitHub Action fixture, security scan.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

echo "==> lint"
bash "${ROOT}/scripts/lint.sh"

echo "==> unit tests"
bash "${ROOT}/scripts/test.sh"

echo "==> postgres tests"
bash "${ROOT}/scripts/test-postgres.sh"

echo "==> package"
bash "${ROOT}/scripts/package.sh"

echo "==> docker smoke"
bash "${ROOT}/scripts/docker-smoke.sh"

echo "==> github action fixture"
bash "${ROOT}/scripts/github-action-fixture.sh"

echo "==> security scan"
bash "${ROOT}/scripts/security-scan.sh"

echo "check-all succeeded"
