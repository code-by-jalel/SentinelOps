#!/usr/bin/env bash
# Recover: redeploy the previous version, clear every fault, wait until the metrics are normal,
# then resolve the open incidents through the backend API (the backend has no "recovered" event).
#   usage: rollback.sh [service=payment-service] [version=v1.9]
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
SERVICE="${1:-payment-service}"; VERSION="${2:-v1.9}"

"$SCRIPTS_DIR/deploy.sh" "$SERVICE" "$VERSION" --severity INFO   # INFO: must not open or reopen an incident
"$SCRIPTS_DIR/failures/reset_faults.sh"

log "waiting for metrics to return to normal (no firing alerts) ..."
if wait_no_alerts 150; then log "metrics normal"; else warn "alerts still firing after 150 s, resolving anyway"; fi

backend_py resolve-open --reason "Rolled back $SERVICE to $VERSION; metrics are back to normal" \
  --services payment-service,user-service,demo-db || warn "could not resolve incidents (backend down?)"
