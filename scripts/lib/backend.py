#!/usr/bin/env python3
"""Small helpers for the demo scripts that talk to the SentinelOps backend (/api/v1).
Standard library only.

  backend.py resolve-open --reason "..." [--services payment-service,user-service]
  backend.py wait-events INCIDENT_ID --types DATABASE_TIMEOUT,CPU_SPIKE --since EPOCH [--timeout 150]
  backend.py analyze INCIDENT_ID
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

OPEN = {"ACTIVE", "ACKNOWLEDGED", "REOPENED"}


def call(base, method, path, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{base}/api/v1{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.load(exc)
        except ValueError:
            return exc.code, {}


def epoch(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


def cmd_resolve_open(a):
    wanted = set(a.services.split(",")) if a.services else None
    status, data = call(a.url, "GET", "/incidents?limit=500")
    if status != 200:
        print(f"cannot list incidents (HTTP {status})", file=sys.stderr)
        return 1
    for inc in data["items"]:
        if inc["status"] in OPEN and (wanted is None or inc["service"] in wanted):
            code, _ = call(a.url, "POST", f"/incidents/{inc['incident_id']}/resolve", {"reason": a.reason})
            print(f"{inc['incident_id']} ({inc['service']}): resolve -> HTTP {code}")
    return 0


def cmd_wait_events(a):
    want, deadline = set(a.types.split(",")), time.time() + a.timeout
    seen = set()
    while time.time() < deadline:
        status, inc = call(a.url, "GET", f"/incidents/{a.incident_id}")
        if status == 200:
            seen = {e["event_type"] for e in inc["events"] if epoch(e["timestamp"]) >= a.since - 1}
            if want <= seen:
                print(f"{int(time.time() - a.since)}")
                return 0
        time.sleep(2)
    print(f"timeout: saw {sorted(seen)}, missing {sorted(want - seen)}", file=sys.stderr)
    return 1


def cmd_analyze(a):
    started = time.time()
    status, report = call(a.url, "POST", f"/incidents/{a.incident_id}/analyze", timeout=120)
    took = time.time() - started
    if status != 200:
        print(json.dumps({"ok": False, "http": status, "detail": report}), file=sys.stderr)
        return 1
    causes = report.get("probable_causes", [])
    top = causes[0] if causes else {}
    print(json.dumps({"ok": True, "seconds": round(took, 1), "top_cause": top.get("cause", "-"),
                      "confidence": top.get("confidence"), "summary": report.get("summary", ""),
                      "causes": [(c["cause"], c["confidence"]) for c in causes]}))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:8000")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("resolve-open"); r.add_argument("--reason", required=True); r.add_argument("--services")
    r.set_defaults(fn=cmd_resolve_open)
    w = sub.add_parser("wait-events"); w.add_argument("incident_id"); w.add_argument("--types", required=True)
    w.add_argument("--since", type=float, required=True); w.add_argument("--timeout", type=float, default=150)
    w.set_defaults(fn=cmd_wait_events)
    z = sub.add_parser("analyze"); z.add_argument("incident_id"); z.set_defaults(fn=cmd_analyze)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
