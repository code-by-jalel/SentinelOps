#!/usr/bin/env bash
# Kill a container again and again so it keeps restarting (>= 3 restarts in 2 minutes
# fires ContainerRestartLoop).   usage: restart_loop.sh <container> [times=4] [pause_seconds=10]
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
need docker
NAME="${1:-}"; TIMES="${2:-4}"; PAUSE="${3:-10}"
[ -n "$NAME" ] || die "usage: restart_loop.sh <container> [times] [pause_seconds]"
check_container_name "$NAME"
for i in $(seq 1 "$TIMES"); do
  for _ in $(seq 1 30); do container_running "$NAME" && break; sleep 1; done   # wait for Docker's restart
  container_running "$NAME" || die "$NAME did not come back; run scripts/failures/reset_faults.sh"
  docker kill "$NAME" >/dev/null && log "restart loop: kill $i/$TIMES"
  sleep "$PAUSE"
done
