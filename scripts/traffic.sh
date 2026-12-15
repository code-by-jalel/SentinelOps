#!/usr/bin/env bash
# Background traffic for the demo.   usage: scripts/traffic.sh start [rps] | stop | status
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
case "${1:-status}" in
  start)  traffic_start "${2:-5}";;
  stop)   traffic_stop;;
  status) if traffic_running; then echo "running (pid $(cat "$STATE_DIR/traffic.pid"))"; tail -n 2 "$STATE_DIR/traffic.log"; else echo "not running"; fi;;
  *) die "usage: traffic.sh start [rps] | stop | status";;
esac
