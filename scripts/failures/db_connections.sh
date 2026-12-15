#!/usr/bin/env bash
# payment-service opens and HOLDS N connections to demo-db (max_connections is 30).
# More than 24 in total fires DbConnectionsHigh.   usage: db_connections.sh [n=26]
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
N="${1:-26}"
set_faults "{\"hold_connections\": $N}"
log "payment-service: holding $N connections to demo-db"
