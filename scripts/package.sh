#!/usr/bin/env bash
# Build the wheel/sdist and smoke-test install via a clean venv and uvx.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

need_uv
echo "==> version fields"
python3 "${ROOT}/scripts/check_version.py" ${CROSSGRAPH_EXPECTED_VERSION:+--expected "${CROSSGRAPH_EXPECTED_VERSION}"}

echo "==> uv build"
rm -rf dist
uv build

echo "==> install wheel into a clean virtualenv"
WHEEL_VENV="${CROSSGRAPH_WHEEL_VENV:-/tmp/crossgraph-wheel}"
rm -rf "${WHEEL_VENV}"
uv venv "${WHEEL_VENV}"
uv pip install --python "${WHEEL_VENV}/bin/python" dist/*.whl
"${WHEEL_VENV}/bin/crossgraph" --help >/dev/null
"${WHEEL_VENV}/bin/crossgraph" --version
"${WHEEL_VENV}/bin/python" -m crossgraph --help >/dev/null
"${WHEEL_VENV}/bin/python" -c "import crossgraph; assert crossgraph.__version__"

echo "==> uvx from the built wheel"
wheel="$(echo dist/*.whl)"
uvx --from "${wheel}" crossgraph --version
uvx --from "${wheel}" crossgraph --help >/dev/null
uvx --from "${wheel}" crossgraph serve --help >/dev/null
echo "package smoke test succeeded"
