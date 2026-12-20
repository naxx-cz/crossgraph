#!/bin/sh
set -eu

# Support both:
#   docker run IMAGE
#   docker run IMAGE crossgraph scan ...
#   docker run IMAGE scan ...
if [ "${1:-}" = "crossgraph" ]; then
  shift
fi

if [ "$#" -eq 0 ]; then
  set -- serve --transport http --host 0.0.0.0 --port 8080 --workspace /workspace
fi

exec crossgraph "$@"
