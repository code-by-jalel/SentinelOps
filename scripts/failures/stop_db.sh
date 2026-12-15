#!/usr/bin/env bash
# Stop the demo company's database. Payments fail (503), logs say "Database connection failed",
# pg_up drops to 0 -> CONTAINER_DOWN for demo-db.  Undo with reset_faults.sh.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
need docker
if container_running demo-db; then docker stop demo-db >/dev/null; log "demo-db stopped"; else log "demo-db is already stopped"; fi
