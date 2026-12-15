#!/usr/bin/env bash
# Undo every failure: clear injected faults and make sure the three demo containers run.
# Safe to run any number of times.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
if command -v docker >/dev/null 2>&1; then
  for c in demo-db payment-service user-service; do
    if docker inspect "$c" >/dev/null 2>&1 && ! container_running "$c"; then
      docker start "$c" >/dev/null && log "$c started"
    fi
  done
fi
# payment-service may need a moment after a restart
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if curl -sf -m 3 -X DELETE "$PAYMENT_URL/admin/faults" >/dev/null; then log "faults cleared"; exit 0; fi
  sleep 2
done
die "could not reach payment-service at $PAYMENT_URL to clear the faults"
