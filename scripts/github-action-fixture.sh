#!/usr/bin/env bash
# Run the blast-radius GitHub Action against tests/fixtures/multi-repo.
# Pass --assert-only after CI has already executed the composite action.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

ASSERT_ONLY=0
if [[ "${1:-}" == "--assert-only" ]]; then
  ASSERT_ONLY=1
fi

DIFF_FILE="${CROSSGRAPH_ACTION_DIFF:-${ROOT}/crossgraph-action-fixture.diff}"
COMMENT_PATH="${CROSSGRAPH_COMMENT_PATH:-${ROOT}/crossgraph-blast-radius.md}"
RUNNER_TEMP="${RUNNER_TEMP:-/tmp/crossgraph-action-fixture}"

cleanup() {
  if [[ "${ASSERT_ONLY}" -eq 0 ]]; then
    rm -f "${DIFF_FILE}"
  fi
}
trap cleanup EXIT

assert_comment() {
  echo "==> assert fixture comment"
  test -f "${COMMENT_PATH}"
  grep -q "<!-- crossgraph-blast-radius -->" "${COMMENT_PATH}"
  grep -q "order-events" "${COMMENT_PATH}"
  grep -q "fulfillment" "${COMMENT_PATH}"
  grep -q "inventory-service" "${COMMENT_PATH}"
  grep -q "confidence" "${COMMENT_PATH}"
  cat "${COMMENT_PATH}"
  echo "github action fixture test succeeded"
}

if [[ "${ASSERT_ONLY}" -eq 1 ]]; then
  assert_comment
  exit 0
fi

need_uv

cat > "${DIFF_FILE}" << 'EOF'
diff --git a/src/main/java/com/example/orders/OrderEvents.java b/src/main/java/com/example/orders/OrderEvents.java
--- a/src/main/java/com/example/orders/OrderEvents.java
+++ b/src/main/java/com/example/orders/OrderEvents.java
@@ -12,6 +12,6 @@ public class OrderEvents {
     }

     public void publishCreated(Order order) {
-        kafkaTemplate.send("order-events", order.getSku());
+        kafkaTemplate.send("orders.created", order.getSku());
     }
 }
EOF

export GITHUB_ACTION_PATH="${ROOT}"
export GITHUB_WORKSPACE="${ROOT}"
export RUNNER_TEMP
export INPUT_INSTALL_FROM=action
export INPUT_WORKSPACE="${ROOT}/tests/fixtures/multi-repo"
export INPUT_CONFIG="${ROOT}/tests/fixtures/multi-repo/crossgraph.yaml"
export INPUT_REPO=order-service
export INPUT_DIFF="${DIFF_FILE}"
export INPUT_COMMENT=false
export CROSSGRAPH_COMMENT_PATH="${COMMENT_PATH}"

mkdir -p "${RUNNER_TEMP}"
rm -rf "${RUNNER_TEMP}/crossgraph-action-venv"
rm -f "${COMMENT_PATH}"

echo "==> install CrossGraph from this checkout"
bash "${ROOT}/action/install.sh"

echo "==> run blast-radius action"
bash "${ROOT}/action/run.sh"

assert_comment
