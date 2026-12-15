#!/usr/bin/env bash
# Return everything to a clean, healthy, quiet state before a demo run.
#   usage: reset_demo.sh [--keep-traffic]
# It waits until Prometheus has no firing alerts: an alert that is still firing from the previous
# run would NOT notify again and the next run would produce no events.
# Old incidents are resolved, not deleted (the backend has no delete). For a completely empty
# platform before the real demo: `docker compose --profile observability down -v` and up again.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
KEEP=0; [ "${1:-}" = "--keep-traffic" ] && KEEP=1

[ "$KEEP" = 1 ] || traffic_stop
"$SCRIPTS_DIR/failures/reset_faults.sh"
for svc in payment-service user-service; do
  "$SCRIPTS_DIR/deploy.sh" "$svc" "$([ "$svc" = payment-service ] && echo v1.9 || echo v1.0)" unknown --no-event >/dev/null 2>&1 \
    || warn "could not reset the version of $svc"
done
: >"$REPO_ROOT/infrastructure/audit-logs/audit.log" 2>/dev/null || true

backend_py resolve-open --reason "Demo reset" || warn "backend not reachable: old incidents were NOT resolved"

log "waiting for all alerts to clear (up to 3 min) ..."
if wait_no_alerts 180; then log "quiet: no alerts firing. Ready for a demo run."; else die "alerts are still firing: see $ALERTMANAGER_URL"; fi
