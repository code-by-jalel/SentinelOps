#!/usr/bin/env python3
"""Replay a recorded incident to the backend with realistic timing (standard library only).

This is also the DEMO FALLBACK: if Docker, Wi-Fi or a laptop misbehaves on the day, the
platform (backend + AI + dashboard) still receives the same stream of events.

  python scripts/replay_events.py scripts/replays/faulty_deployment.json
  python scripts/replay_events.py scripts/replays/faulty_deployment.json --speed 4
  python scripts/replay_events.py FILE --dry-run

The file is a JSON array of events (or {"events": [...]}). By default the gaps between
events are kept (divided by --speed), timestamps are rebased to "now" and event_ids get a
fresh suffix, so the same file can be replayed again and again without being treated as
duplicates. Events go to POST /api/v1/events (409 = already received counts as sent).
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def load_events(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    events = data["events"] if isinstance(data, dict) else data
    if not isinstance(events, list) or not events:
        raise ValueError("replay file must contain a non-empty list of events")
    return sorted(events, key=lambda e: _parse(e["timestamp"]))


def prepare_events(events: list[dict], start: datetime, speed: float = 1.0,
                   fresh_ids: bool = True, rebase: bool = True) -> list[tuple[float, dict]]:
    """Return [(delay_from_replay_start_seconds, event)], with ids/timestamps adjusted."""
    first = _parse(events[0]["timestamp"])
    suffix = uuid.uuid4().hex[:6]
    out = []
    for ev in events:
        ev = json.loads(json.dumps(ev))  # deep copy
        offset = (_parse(ev["timestamp"]) - first).total_seconds() / speed
        if rebase:
            ev["timestamp"] = _iso(start + timedelta(seconds=offset))
        if fresh_ids:
            ev["event_id"] = f"{ev['event_id'][:57]}-{suffix}"
        out.append((offset, ev))
    return out


def _post(url: str, body: dict, timeout: float = 5.0) -> int:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        print(f"  backend answered {exc.code}: {exc.read()[:300].decode(errors='replace')}", file=sys.stderr)
        return exc.code
    except (urllib.error.URLError, OSError) as exc:
        print(f"  backend unreachable: {exc}", file=sys.stderr)
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--backend-url", default=os.getenv("HOST_BACKEND_URL", "http://localhost:8000"))
    ap.add_argument("--speed", type=float, default=1.0, help="2 = twice as fast (default 1)")
    ap.add_argument("--keep-ids", action="store_true", help="do not give events fresh ids")
    ap.add_argument("--keep-times", action="store_true", help="do not rebase timestamps to now")
    ap.add_argument("--dry-run", action="store_true", help="print the events, send nothing")
    args = ap.parse_args()
    if args.speed <= 0:
        ap.error("--speed must be > 0")

    try:
        events = load_events(args.file)
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot read {args.file}: {exc}", file=sys.stderr)
        return 2
    plan = prepare_events(events, datetime.now(timezone.utc), args.speed, not args.keep_ids, not args.keep_times)

    try:  # validate with the real schema when jsonschema is installed
        import jsonschema
        schema = json.load(open(os.path.join(ROOT, "shared", "schemas", "event.schema.json"), encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
        for _, ev in plan:
            validator.validate(ev)
    except ImportError:
        print("note: jsonschema not installed, events were not validated locally", file=sys.stderr)

    if args.dry_run:
        for offset, ev in plan:
            print(f"+{offset:6.1f}s  {ev['event_type']:<18} {ev['service']:<16} {ev['severity']:<8} {ev['message']}")
        return 0

    base = args.backend_url.rstrip("/")
    started = time.monotonic()
    failures = 0
    try:
        for offset, ev in plan:
            wait = offset - (time.monotonic() - started)
            if wait > 0:
                time.sleep(wait)
            if args.keep_times is False:
                ev["timestamp"] = _iso(datetime.now(timezone.utc))
            code = _post(f"{base}/api/v1/events", ev)
            ok = code in (202, 409)
            failures += not ok
            print(f"{'sent ' if ok else 'FAIL '} +{offset:5.1f}s {ev['event_type']:<18} {ev['service']:<16} -> HTTP {code}")
    except KeyboardInterrupt:
        print("interrupted")
    finally:
        pass
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
