#!/usr/bin/env python3
"""Record real events from the backend into a replay file (standard library only).

Run it right after a real demo run, then commit the file under scripts/replays/ and give it
to the AI member (they use it as realistic test input) and to the demo fallback.

  python scripts/record_events.py --since 10m --out scripts/replays/my_run.json
(reads GET /api/v1/events, the latest 500 events)
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

CONTRACT_KEYS = ["event_id", "schema_version", "source", "event_type", "service", "severity", "timestamp",
                 "message", "attributes", "environment", "host", "trace_id"]


def since_to_iso(value: str) -> str:
    m = re.fullmatch(r"(\d+)([smh])", value)
    if m:
        seconds = int(m.group(1)) * {"s": 1, "m": 60, "h": 3600}[m.group(2)]
        return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return value


def extract_events(payload) -> list[dict]:
    items = payload if isinstance(payload, list) else payload.get("items") or payload.get("events") or []
    return [{k: e[k] for k in CONTRACT_KEYS if k in e} for e in items]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="15m", help="e.g. 10m, 2h or an ISO timestamp (default 15m)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--backend-url", default=os.getenv("HOST_BACKEND_URL", "http://localhost:8000"))
    args = ap.parse_args()

    url = f"{args.backend_url.rstrip('/')}/api/v1/events?limit=500"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            events = extract_events(json.load(resp))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"cannot read events from {url}: {exc}", file=sys.stderr)
        return 1
    cutoff = since_to_iso(args.since)  # the API has no "since" filter: filter here
    events = [e for e in events if e["timestamp"] >= cutoff]
    if not events:
        print("no events found in that period", file=sys.stderr)
        return 1
    events.sort(key=lambda e: e["timestamp"])
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(events, fh, indent=2)
        fh.write("\n")
    print(f"{len(events)} events written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
