#!/usr/bin/env bash
# Quit/restart agent apps first: their old MCP connections can respawn writers.
# Preview by default. --apply sends TERM only to this user's native memory processes.
set -euo pipefail
case "${1:-}" in ''|--apply) ;; *) echo 'Usage: bash scripts/stop-native.sh [--apply]' >&2; exit 2 ;; esac
pattern='[r]elate_tap[.]worker|[r]elate-tap memory-server|[/]services/relate-memory_mcp[.]py|[/]memory_mcp[.]py|[p]ython[^ ]* -m memory_mcp( |$)'
if matches="$(pgrep -u "$(id -u)" -f "$pattern")"; then
  scan_status=0
else
  scan_status=$?
fi
if [ "$scan_status" -gt 1 ]; then
  echo 'Cannot inspect native processes; no stop action was taken.' >&2
  exit "$scan_status"
fi
pids=()
while IFS= read -r pid; do
  [ -n "$pid" ] || continue
  command_name="$(ps -p "$pid" -o comm= 2>/dev/null || true)"
  case "$command_name" in
    */python|*/python[0-9.]*|*/Python|python|python[0-9.]*|Python|*/relate-tap|relate-tap) ;;
    *) continue ;;
  esac
  pids+=("$pid")
done <<< "$matches"
if [ "${#pids[@]}" -eq 0 ]; then
  echo 'No native Relate memory servers or writers are running.'
  exit 0
fi
for pid in "${pids[@]}"; do ps -p "$pid" -o pid=,comm= || true; done
if [ "${1:-}" != --apply ]; then
  echo 'Preview only. Quit agent apps, then rerun with --apply.'
  exit 0
fi
for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
for attempt in {1..50}; do
  remaining=0
  for pid in "${pids[@]}"; do
    if kill -0 "$pid" 2>/dev/null; then remaining=1; fi
  done
  [ "$remaining" -eq 0 ] && break
  sleep 0.1
done
if [ "$remaining" -ne 0 ]; then
  echo 'Some processes are still exiting. Check that agent apps are closed.' >&2
  exit 1
fi
echo 'Stopped native memory servers and writers. No .rl files were deleted.'
