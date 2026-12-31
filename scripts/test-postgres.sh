#!/usr/bin/env bash
# Run PostgreSQL backend tests.
# Uses CROSSGRAPH_TEST_DATABASE_URL when set (CI service container).
# Otherwise starts postgres:16-alpine with Docker when available.
# Skips when neither a URL nor Docker is available, unless CROSSGRAPH_REQUIRE_POSTGRES=1.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

sync_dev

PG_TESTS=(tests/test_incremental_postgres.py tests/test_postgres_backend.py)
STARTED_CONTAINER=""

cleanup() {
  if [[ -n "${STARTED_CONTAINER}" ]]; then
    docker rm -f "${STARTED_CONTAINER}" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

wait_for_postgres() {
  local url="$1"
  uv run python - "$url" <<'PY'
import sys
import time

from sqlalchemy import create_engine, text

url = sys.argv[1]
deadline = time.time() + 60
last_error = None
while time.time() < deadline:
    try:
        engine = create_engine(url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        raise SystemExit(0)
    except Exception as exc:  # noqa: BLE001 - wait loop surfaces the last error
        last_error = exc
        time.sleep(1)
raise SystemExit(f"PostgreSQL did not become ready: {last_error}")
PY
}

if [[ -n "${CROSSGRAPH_TEST_DATABASE_URL:-}" ]]; then
  echo "==> using CROSSGRAPH_TEST_DATABASE_URL"
  wait_for_postgres "${CROSSGRAPH_TEST_DATABASE_URL}"
  uv run pytest "${PG_TESTS[@]}" "$@"
  exit 0
fi

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  STARTED_CONTAINER="crossgraph-test-postgres-$$"
  HOST_PORT="${CROSSGRAPH_TEST_POSTGRES_PORT:-55432}"
  echo "==> starting ${STARTED_CONTAINER} on port ${HOST_PORT}"
  docker run -d --rm \
    --name "${STARTED_CONTAINER}" \
    -e POSTGRES_USER=crossgraph \
    -e POSTGRES_PASSWORD=crossgraph \
    -e POSTGRES_DB=crossgraph \
    -p "${HOST_PORT}:5432" \
    postgres:16-alpine >/dev/null
  export CROSSGRAPH_TEST_DATABASE_URL="postgresql+psycopg://crossgraph:crossgraph@127.0.0.1:${HOST_PORT}/crossgraph"
  wait_for_postgres "${CROSSGRAPH_TEST_DATABASE_URL}"
  uv run pytest "${PG_TESTS[@]}" "$@"
  exit 0
fi

skip_or_fail "PostgreSQL tests need CROSSGRAPH_TEST_DATABASE_URL or Docker" "CROSSGRAPH_REQUIRE_POSTGRES"
