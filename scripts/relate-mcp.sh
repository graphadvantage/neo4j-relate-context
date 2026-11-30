#!/usr/bin/env bash
# Launch Docker memory or an explicit container server; host domain MCPs stay independent.
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export RELATE_TAP_CLIENT_CWD="$PWD"
# Hostname is connection metadata; id -un supplies the durable Host OS User.
export RELATE_TAP_CLIENT_HOST="$(hostname)"
export RELATE_TAP_CLIENT_USERNAME="$(id -un)"
[[ -n "$RELATE_TAP_CLIENT_USERNAME" ]] || { echo "Could not resolve Host OS User" >&2; exit 1; }
export RELATE_TAP_CLIENT_ORIGIN="$(git remote get-url origin 2>/dev/null || true)"
export RELATE_TAP_CLIENT_GIT_DIR="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
docker_bin="${RELATE_DOCKER_COMMAND:-docker}"
if ! command -v "$docker_bin" >/dev/null 2>&1; then
  docker_bin=/usr/local/bin/docker
fi
forward_env=(-e RELATE_TAP_CLIENT_CWD -e RELATE_TAP_CLIENT_HOST -e RELATE_TAP_CLIENT_USERNAME -e RELATE_TAP_CLIENT_ORIGIN -e RELATE_TAP_CLIENT_GIT_DIR)
for key in NEO4J_URI NEO4J_USERNAME NEO4J_PASSWORD NEO4J_DATABASE NEO4J_READ_ONLY NEO4J_TELEMETRY NEO4J_LOG_LEVEL NEO4J_LOG_FORMAT NEO4J_SCHEMA_SAMPLE_SIZE; do
  if printenv "$key" >/dev/null; then forward_env+=(-e "$key"); fi
done
exec "$docker_bin" compose --project-directory "$package_dir" -f "$package_dir/compose.yaml" exec -T \
  "${forward_env[@]}" console python3 -m relate_tap.docker_mcp "$@"
