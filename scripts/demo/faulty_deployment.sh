#!/usr/bin/env bash
# THE DEMO: a bad deployment of payment-service, then the cascade it causes.
#   T+0            deploy payment-service v2.0          -> DEPLOYMENT_COMPLETED
#   T+DELAY        CPU burn                             -> CPU_SPIKE (after ~30 s above 90 %)
#   T+2*DELAY      database timeouts (50 % of payments) -> DATABASE_TIMEOUT
#   T+3*DELAY      slow payments (1.8 s)                -> LATENCY_SPIKE on payment-service and user-service
# DELAY = DEMO_DELAY seconds (default 5).  Undo with scripts/demo/rollback.sh
# Traffic is started automatically: without requests there is nothing to be slow.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
FAILURES="$SCRIPTS_DIR/failures"

curl -sf -m 5 "$PAYMENT_URL/health" >/dev/null || die "payment-service is not reachable at $PAYMENT_URL (docker compose up -d)"
traffic_start 5
sleep 3   # a moment of healthy traffic before the deployment

date +%s >"$STATE_DIR/fault_started_at"
log "=== faulty deployment starts ==="
"$SCRIPTS_DIR/deploy.sh" payment-service v2.0
sleep "$DEMO_DELAY"
"$FAILURES/cpu_burn.sh" 100
sleep "$DEMO_DELAY"
"$FAILURES/db_timeouts.sh" 0.5
sleep "$DEMO_DELAY"
"$FAILURES/slow_payment.sh" 1800
log "=== cascade running. Watch the dashboard; roll back with scripts/demo/rollback.sh ==="
