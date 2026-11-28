#!/bin/sh
# Upgrade before importing or serving databases. Fail startup if upgrade fails.
set -eu
printf '%s\n' 'Checking for the latest Relate release...' >&2
relate upgrade --yes >&2
relate --version --json >&2
exec "$@"
