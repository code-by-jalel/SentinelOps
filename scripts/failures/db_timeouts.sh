#!/usr/bin/env bash
# A share of payments hit "Database timeout" and are retried. The log-adapter turns >= 5
# timeouts in 30 s into one DATABASE_TIMEOUT event.   usage: db_timeouts.sh [rate=0.6]
# (rate 1.0 = every attempt times out: payments fail with 504, HIGH_ERROR_RATE fires too)
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
RATE="${1:-0.6}"
set_faults "{\"db_timeout_rate\": $RATE}"
log "payment-service: db_timeout_rate=$RATE (needs traffic: scripts/traffic.sh start)"
