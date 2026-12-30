#!/usr/bin/env bash
set -euo pipefail

action_path="${GITHUB_ACTION_PATH:?GITHUB_ACTION_PATH is required}"
install_from="${INPUT_INSTALL_FROM:-pypi}"
version="${INPUT_CROSSGRAPH_VERSION:-}"
venv_dir="${RUNNER_TEMP:-/tmp}/crossgraph-action-venv"

if [[ -z "${version}" ]]; then
  version="$(
    python3 - <<PY
import re
from pathlib import Path
text = Path("${action_path}/src/crossgraph/__init__.py").read_text(encoding="utf-8")
match = re.search(r'^__version__ = "([^"]+)"$', text, re.M)
if not match:
    raise SystemExit("Could not read CrossGraph version from the action checkout")
print(match.group(1))
PY
  )"
fi

uv venv --python 3.12 "${venv_dir}"
python_bin="${venv_dir}/bin/python"

install_from_action() {
  echo "Installing CrossGraph from the action checkout at ${action_path}"
  uv pip install --python "${python_bin}" "${action_path}"
}

if [[ "${install_from}" == "action" || "${install_from}" == "local" ]]; then
  install_from_action
elif [[ "${install_from}" == "pypi" ]]; then
  echo "Installing crossgraph==${version} from PyPI with uv"
  if uv pip install --python "${python_bin}" "crossgraph==${version}"; then
    if ! "${python_bin}" -c "import crossgraph.github_action, crossgraph.pr_comment"; then
      echo "PyPI crossgraph==${version} does not include the GitHub Action modules; installing from the action checkout"
      install_from_action
    fi
  else
    echo "PyPI install failed for crossgraph==${version}; installing from the action checkout"
    install_from_action
  fi
else
  echo "install-from must be pypi or action, got: ${install_from}" >&2
  exit 1
fi

if [[ -n "${GITHUB_PATH:-}" ]]; then
  echo "${venv_dir}/bin" >> "${GITHUB_PATH}"
fi
"${python_bin}" -c "import crossgraph, crossgraph.github_action; print(f'CrossGraph {crossgraph.__version__} ready')"
