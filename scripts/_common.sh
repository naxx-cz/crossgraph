#!/usr/bin/env bash
# Shared helpers for CrossGraph check scripts.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -f "${HOME}/.local/bin/env" ]]; then
  # uv installer layout
  # shellcheck disable=SC1091
  source "${HOME}/.local/bin/env"
fi
export PATH="${HOME}/.local/bin:${PATH}"

need_cmd() {
  local name="$1"
  if ! command -v "$name" >/dev/null 2>&1; then
    echo "Required command not found: ${name}" >&2
    exit 1
  fi
}

need_uv() {
  need_cmd uv
}

sync_dev() {
  need_uv
  uv sync --extra dev
}

truthy() {
  case "${1:-}" in
    1 | true | TRUE | yes | YES | on | ON) return 0 ;;
    *) return 1 ;;
  esac
}

skip_or_fail() {
  local reason="$1"
  local require_var="$2"
  if truthy "${!require_var:-}"; then
    echo "${reason}" >&2
    exit 1
  fi
  echo "SKIP: ${reason}"
  exit 0
}
