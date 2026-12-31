#!/usr/bin/env bash
# Build the Docker image and smoke-test the CLI inside it.
# Skips when Docker is unavailable, unless CROSSGRAPH_REQUIRE_DOCKER=1.
set -euo pipefail
# shellcheck source=scripts/_common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_common.sh"

if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  skip_or_fail "Docker is required for the image smoke test" "CROSSGRAPH_REQUIRE_DOCKER"
fi

IMAGE="${CROSSGRAPH_DOCKER_IMAGE:-crossgraph:smoke}"
echo "==> docker build ${IMAGE}"
docker build -t "${IMAGE}" .

echo "==> docker run --help / --version"
docker run --rm "${IMAGE}" --help >/dev/null
docker run --rm "${IMAGE}" --version
docker run --rm "${IMAGE}" serve --help >/dev/null
echo "docker smoke test succeeded"
