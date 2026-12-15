#!/usr/bin/env bash
# Shortcut: scripts/run_demo.sh == scripts/demo/run_demo.sh
exec "$(dirname "${BASH_SOURCE[0]}")/demo/run_demo.sh" "$@"
