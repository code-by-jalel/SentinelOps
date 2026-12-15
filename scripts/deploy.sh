#!/usr/bin/env bash
# Announce a deployment: sends a DEPLOYMENT_COMPLETED event to the backend, tells the
# service its new version and puts a marker on the Grafana dashboards.
#
#   scripts/deploy.sh payment-service v2.0 [previous_version] [--severity HIGH] [--dry-run] [--no-event]
#
# Severity matters: the backend only attaches HIGH/CRITICAL events to an incident, and the AI
# can only blame a deployment that is among the incident's events. So the demo deployment is
# HIGH by default (DEPLOY_SEVERITY). A rollback is sent as INFO (it must not open an incident).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

DRY=0; NO_EVENT=0; SEVERITY="$(cfg DEPLOY_SEVERITY HIGH)"; ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1;;
    --no-event) NO_EVENT=1;;
    --severity) SEVERITY="${2:?--severity needs a value}"; shift;;
    -h|--help) sed -n '2,10p' "$0"; exit 0;;
    *) ARGS+=("$1");;
  esac
  shift
done
[ "${#ARGS[@]}" -ge 2 ] || die "usage: scripts/deploy.sh <service> <version> [previous_version] [--severity S] [--dry-run] [--no-event]"
SERVICE="${ARGS[0]}"; VERSION="${ARGS[1]}"; PREVIOUS="${ARGS[2]:-}"
case "$SERVICE" in
  user-service) BASE="$USER_URL";;
  payment-service) BASE="$PAYMENT_URL";;
  *) die "service must be user-service or payment-service";;
esac

if [ -z "$PREVIOUS" ]; then   # what the running service reports is the truth
  PREVIOUS="$(curl -sf -m 5 "$BASE/health" | "$PY" -c 'import sys,json; print(json.load(sys.stdin)["version"])' 2>/dev/null || true)"
  [ -n "$PREVIOUS" ] || PREVIOUS="unknown"
fi

EVENT="$(SERVICE="$SERVICE" VERSION="$VERSION" PREVIOUS="$PREVIOUS" SEVERITY="$SEVERITY" REPO_ROOT="$REPO_ROOT" "$PY" - <<'PYEOF'
import json, os, uuid
from datetime import datetime, timezone
e = os.environ
event = {
    "event_id": f"EVT-DEPLOY-{uuid.uuid4().hex[:12]}",
    "schema_version": "1.0",
    "source": "deployment",
    "event_type": "DEPLOYMENT_COMPLETED",
    "service": e["SERVICE"],
    "severity": e["SEVERITY"],
    "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "message": f"{e['SERVICE']} deployed {e['VERSION']} (previous version {e['PREVIOUS']})",
    "attributes": {"version": e["VERSION"], "previous_version": e["PREVIOUS"], "deployed_by": "scripts/deploy.sh"},
}
try:  # validate with the real schema when jsonschema is installed on this machine
    import jsonschema
    schema = json.load(open(os.path.join(e["REPO_ROOT"], "shared", "schemas", "event.schema.json")))
    jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(event)
except ImportError:
    pass
print(json.dumps(event))
PYEOF
)" || die "could not build the deployment event (does it break shared/schemas/event.schema.json?)"

if [ "$DRY" = 1 ]; then echo "$EVENT"; exit 0; fi

curl -sf -m 5 -X POST -H 'Content-Type: application/json' -d "{\"version\":\"$VERSION\"}" \
  "$BASE/admin/version" >/dev/null || warn "could not set the version on $SERVICE"

if [ "$NO_EVENT" = 0 ]; then
  CODE="$(curl -s -o "$STATE_DIR/last_response.txt" -w '%{http_code}' -m 10 -X POST \
          -H 'Content-Type: application/json' -d "$EVENT" "$API_V1/events" || true)"
  case "$CODE" in
    202|409)
      echo "$EVENT" | "$PY" -c 'import sys,json; print(json.load(sys.stdin)["event_id"])' >"$STATE_DIR/last_deploy_event_id"
      "$PY" -c 'import sys,json; print(json.load(open(sys.argv[1])).get("incident_id") or "")' \
        "$STATE_DIR/last_response.txt" >"$STATE_DIR/last_incident_id" 2>/dev/null || : >"$STATE_DIR/last_incident_id"
      log "DEPLOYMENT_COMPLETED sent: $SERVICE $PREVIOUS -> $VERSION [$SEVERITY] (backend $CODE: $(cat "$STATE_DIR/last_response.txt"))";;
    000) die "backend not reachable at $HOST_BACKEND_URL (is it running? --dry-run shows the event)";;
    *) die "backend rejected the event ($CODE): $(cat "$STATE_DIR/last_response.txt")";;
  esac
fi

curl -s -m 5 -u "$GRAFANA_USER:$GRAFANA_PASSWORD" -X POST -H 'Content-Type: application/json' \
  -d "{\"tags\":[\"deployment\",\"$SERVICE\"],\"text\":\"$SERVICE $VERSION deployed (was $PREVIOUS)\"}" \
  "$GRAFANA_URL/api/annotations" >/dev/null 2>&1 || warn "Grafana annotation skipped"
