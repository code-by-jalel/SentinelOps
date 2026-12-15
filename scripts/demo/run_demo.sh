#!/usr/bin/env bash
# One command, whole demo, with timings (the rehearsal tool):
#   reset -> traffic -> faulty deployment -> wait for the symptom events -> ask the AI -> print numbers
#   usage: run_demo.sh [--no-reset] [--rollback]
# Target from the plan: fault -> AI report in under about 60 s.
# Note: the backend runs the analysis on request (POST /incidents/{id}/analyze), so this script asks for it
# as soon as DATABASE_TIMEOUT, LATENCY_SPIKE and CPU_SPIKE are all part of the incident.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
RESET=1; ROLLBACK=0
for a in "$@"; do case "$a" in --no-reset) RESET=0;; --rollback) ROLLBACK=1;; *) die "unknown option $a";; esac; done

curl -sf -m 5 "$API_V1/health" >/dev/null || die "backend not reachable at $HOST_BACKEND_URL (/api/v1/health)"
[ "$RESET" = 0 ] || "$SCRIPTS_DIR/demo/reset_demo.sh"

"$SCRIPTS_DIR/demo/faulty_deployment.sh"
T0="$(cat "$STATE_DIR/fault_started_at")"
INC="$(cat "$STATE_DIR/last_incident_id" 2>/dev/null || true)"
[ -n "$INC" ] || die "the backend did not attach the deployment event to an incident (severity too low?)"
log "incident $INC; waiting for the symptom events ..."

T_EVENTS=""; T_REPORT=""; RESULT=""
if T_EVENTS="$(backend_py wait-events "$INC" --types DATABASE_TIMEOUT,LATENCY_SPIKE,CPU_SPIKE --since "$T0" --timeout 150)"; then
  log "all symptoms are in the incident after ${T_EVENTS}s; asking the AI ..."
  if RESULT="$(backend_py analyze "$INC")"; then T_REPORT=$(( $(date +%s) - T0 )); fi
fi

echo
echo "================ DEMO RESULT ================"
echo "incident            : $INC"
echo "fault -> all events : ${T_EVENTS:-timeout}s"
echo "fault -> AI report  : ${T_REPORT:-failed}s"
if [ -n "$RESULT" ]; then
  echo "$RESULT" | "$PY" -c '
import sys, json
r = json.load(sys.stdin)
print("analysis took       :", r["seconds"], "s")
print("top cause           :", r["top_cause"], "(confidence", r["confidence"], ")")
for cause, conf in r["causes"][1:]:
    print("other hypothesis    :", cause, "(", conf, ")")'
fi
echo "============================================="
[ "$ROLLBACK" = 0 ] || "$SCRIPTS_DIR/demo/rollback.sh"
[ -n "$T_REPORT" ] || exit 1
