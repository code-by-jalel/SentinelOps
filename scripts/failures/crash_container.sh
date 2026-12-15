#!/usr/bin/env bash
# Crash a demo container.  usage: crash_container.sh <user-service|payment-service|demo-db> [--stay-down]
#   default      docker kill -> Docker restarts it: CONTAINER_DOWN, then CONTAINER_RESTART
#   --stay-down  docker stop  -> stays down until reset_faults.sh
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
need docker
NAME="${1:-}"; MODE="${2:-}"
[ -n "$NAME" ] || die "usage: crash_container.sh <container> [--stay-down]"
check_container_name "$NAME"
if ! container_running "$NAME"; then log "$NAME is not running, nothing to crash"; exit 0; fi
if [ "$MODE" = "--stay-down" ]; then docker stop "$NAME" >/dev/null; log "$NAME stopped (stays down)"
else docker kill "$NAME" >/dev/null; log "$NAME killed (Docker will restart it)"; fi
