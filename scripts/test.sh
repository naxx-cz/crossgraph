#!/usr/bin/env bash
# Unit tests. PostgreSQL cases skip unless CROSSGRAPH_TEST_DATABASE_URL is set.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

sync_dev
uv run pytest "$@"
