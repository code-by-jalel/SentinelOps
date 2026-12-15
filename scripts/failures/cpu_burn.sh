#!/usr/bin/env bash
# Burn CPU inside payment-service. Grafana CPU graph rises within seconds;
# the HighCPU alert (> 90 % for 30 s) fires after about 40 s.   usage: cpu_burn.sh [percent=100]
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
PCT="${1:-100}"
set_faults "{\"cpu_burn\": $PCT}"
log "payment-service: cpu_burn=$PCT%"
