#!/usr/bin/env bash
# Make every payment slow. p95 latency of payment-service AND user-service (its caller)
# rises; HighLatency fires after about 40 s with traffic running.   usage: slow_payment.sh [latency_ms=1800]
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
MS="${1:-1800}"
set_faults "{\"latency_ms\": $MS}"
log "payment-service: latency_ms=$MS"
