#!/usr/bin/env bash
# Preview by default. Pass --apply to back up and update installed agent settings.
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
case "$(uname -s)" in Darwin) platform=macos ;; *) platform=linux ;; esac
run_options=(--rm)
if [ -f "$package_dir/.env" ]; then run_options+=(--env-file "$package_dir/.env"); fi
exec docker run "${run_options[@]}" --user "$(id -u):$(id -g)" --entrypoint python3 \
  --mount "type=bind,source=$HOME,target=/host-home" \
  relate-tap:local -m relate_tap.agent_setup --home /host-home \
  --checkout "$package_dir" --platform "$platform" "$@"
