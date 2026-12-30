#!/usr/bin/env bash
set -euo pipefail

python_bin="${RUNNER_TEMP:-/tmp}/crossgraph-action-venv/bin/python"
if [[ ! -x "${python_bin}" ]]; then
  python_bin="$(command -v python3)"
fi

"${python_bin}" -m crossgraph.github_action
