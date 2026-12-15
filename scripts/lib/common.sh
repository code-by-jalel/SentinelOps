#!/usr/bin/env bash
# Shared helpers for every script in scripts/. Source it, do not run it.
# Needs only: bash, curl, python3 (or python). Docker is needed by the crash/db scripts.

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_ROOT="$(cd "$SCRIPTS_DIR/.." && pwd)"
STATE_DIR="$SCRIPTS_DIR/.state"
mkdir -p "$STATE_DIR"

# cfg NAME DEFAULT : environment variable > root .env > default
cfg() {
  local name="$1" default="$2" val="${!1:-}"
  if [ -z "$val" ] && [ -f "$REPO_ROOT/.env" ]; then
    val="$(grep -E "^${name}=" "$REPO_ROOT/.env" | tail -1 | cut -d= -f2- | tr -d '\r"' || true)"
  fi
  echo "${val:-$default}"
}

# URLs as seen from the host (the containers use service names instead)
HOST_BACKEND_URL="$(cfg HOST_BACKEND_URL http://localhost:8000)"
API_V1="$HOST_BACKEND_URL/api/v1"
USER_URL="$(cfg USER_SERVICE_URL http://localhost:8101)"
PAYMENT_URL="$(cfg PAYMENT_SERVICE_URL http://localhost:8102)"
PROM_URL="$(cfg PROMETHEUS_HOST_URL http://localhost:9090)"
ALERTMANAGER_URL="$(cfg ALERTMANAGER_HOST_URL http://localhost:9093)"
GRAFANA_URL="$(cfg GRAFANA_HOST_URL http://localhost:3001)"
GRAFANA_USER="$(cfg GRAFANA_ADMIN_USER admin)"
GRAFANA_PASSWORD="$(cfg GRAFANA_ADMIN_PASSWORD local-only-change-me)"
DEMO_DELAY="$(cfg DEMO_DELAY 5)"   # seconds between the steps of the faulty deployment

if python3 --version >/dev/null 2>&1; then PY=python3
elif python --version >/dev/null 2>&1; then PY=python
else echo "python3 is required" >&2; exit 1; fi

log()  { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
warn() { printf '[%s] WARNING: %s\n' "$(date +%H:%M:%S)" "$*" >&2; }
die()  { printf '[%s] ERROR: %s\n' "$(date +%H:%M:%S)" "$*" >&2; exit 1; }

need() { command -v "$1" >/dev/null 2>&1 || die "'$1' is required but not installed"; }
need curl

# POST JSON to the payment-service fault endpoint
set_faults() {
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 10 -X POST -H 'Content-Type: application/json' \
          -d "$1" "$PAYMENT_URL/admin/faults" || true)"
  [ "$code" = "200" ] || die "payment-service did not accept the fault ($code). Is the stack up? (docker compose up -d)"
}

container_running() { [ "$(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null || echo false)" = "true" ]; }

check_container_name() {
  case "$1" in
    user-service|payment-service|demo-db) ;;
    *) die "unknown container '$1' (allowed: user-service, payment-service, demo-db)";;
  esac
}

wait_for_http() {  # url timeout_seconds
  local url="$1" timeout="${2:-60}" i=0
  until curl -sf -m 3 -o /dev/null "$url"; do
    i=$((i + 1)); [ "$i" -ge "$timeout" ] && return 1; sleep 1
  done
}

# number of alerts Prometheus currently considers firing (empty output on error)
firing_alerts() {
  curl -sf -m 5 "$PROM_URL/api/v1/alerts" | "$PY" -c \
    'import sys, json; d = json.load(sys.stdin); print(sum(1 for a in d["data"]["alerts"] if a["state"] == "firing"))' 2>/dev/null
}

backend_py() { "$PY" "$SCRIPTS_DIR/lib/backend.py" --url "$HOST_BACKEND_URL" "$@"; }

wait_no_alerts() {  # timeout_seconds
  local timeout="${1:-120}" i=0 n
  while :; do
    n="$(firing_alerts || true)"
    [ "$n" = "0" ] && return 0
    [ -z "$n" ] && { warn "cannot read alerts from Prometheus ($PROM_URL)"; return 1; }
    i=$((i + 3)); [ "$i" -ge "$timeout" ] && return 1; sleep 3
  done
}

# ---- background traffic generator (pid kept in .state) ----
traffic_running() {
  [ -f "$STATE_DIR/traffic.pid" ] && kill -0 "$(cat "$STATE_DIR/traffic.pid")" 2>/dev/null
}
traffic_start() {  # [rps]
  if traffic_running; then return 0; fi
  nohup "$PY" "$SCRIPTS_DIR/generate_traffic.py" --base-url "$USER_URL" --rps "${1:-5}" --duration 0 \
    >"$STATE_DIR/traffic.log" 2>&1 &
  echo $! >"$STATE_DIR/traffic.pid"
  log "traffic generator started (pid $(cat "$STATE_DIR/traffic.pid"), log: scripts/.state/traffic.log)"
}
traffic_stop() {
  if traffic_running; then
    kill "$(cat "$STATE_DIR/traffic.pid")" 2>/dev/null || true
    log "traffic generator stopped"
  fi
  rm -f "$STATE_DIR/traffic.pid"
}
