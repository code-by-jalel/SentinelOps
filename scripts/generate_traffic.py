#!/usr/bin/env python3
"""Steady, boring background load against user-service (standard library only).

Normal traffic means: valid logins from each user's usual IP, and checkouts.
There are NO failed logins by default, so the security module must stay silent
(that is the "no security events" moment of the demo).

  python scripts/generate_traffic.py --rps 5 --duration 300
  python scripts/generate_traffic.py --duration 0        # until Ctrl+C
"""
import argparse
import json
import random
import signal
import sys
import threading
import time
import urllib.error
import urllib.request

# each demo user always connects from the same documentation-range IP (RFC 5737)
USERS = {
    "alice": ("alice-pass", "192.0.2.11"),
    "bob": ("bob-pass", "192.0.2.12"),
    "carol": ("carol-pass", "192.0.2.13"),
}

stop = threading.Event()
stats = {"ok": 0, "errors": 0, "slow": 0}
lock = threading.Lock()


def call(base: str, path: str, body: dict, ip: str, timeout: float = 15.0) -> int:
    req = urllib.request.Request(
        base + path, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Forwarded-For": ip},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, OSError, TimeoutError):
        return 0


def worker(base: str, delay: float, typo_rate: float) -> None:
    names = list(USERS)
    while not stop.is_set():
        name = random.choice(names)
        password, ip = USERS[name]
        started = time.perf_counter()
        if random.random() < 0.3:
            if random.random() < typo_rate:
                password = password + "x"
            status = call(base, "/login", {"username": name, "password": password}, ip)
            good = status in (200, 401) if typo_rate else status == 200
        else:
            status = call(base, "/checkout", {"username": name, "amount": round(random.uniform(5, 200), 2)}, ip)
            good = status == 200
        took = time.perf_counter() - started
        with lock:
            stats["ok" if good else "errors"] += 1
            if took > 2:
                stats["slow"] += 1
        stop.wait(delay)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default="http://localhost:8101")
    ap.add_argument("--rps", type=float, default=5.0, help="requests per second in total (default 5)")
    ap.add_argument("--duration", type=float, default=0, help="seconds, 0 = until Ctrl+C")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--typo-rate", type=float, default=0.0,
                    help="share of logins with a wrong password (keep 0 unless testing the security rules)")
    args = ap.parse_args()

    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    delay = args.workers / max(args.rps, 0.1)
    threads = [threading.Thread(target=worker, args=(args.base_url.rstrip("/"), delay, args.typo_rate), daemon=True)
               for _ in range(args.workers)]
    for t in threads:
        t.start()
    print(f"traffic: {args.rps} req/s -> {args.base_url} ({'forever' if not args.duration else f'{args.duration:.0f}s'})",
          flush=True)

    end = time.time() + args.duration if args.duration else None
    last = 0.0
    while not stop.is_set() and (end is None or time.time() < end):
        stop.wait(1.0)
        if time.time() - last >= 10:
            last = time.time()
            with lock:
                print(f"traffic: ok={stats['ok']} errors={stats['errors']} slow(>2s)={stats['slow']}", flush=True)
    stop.set()
    for t in threads:
        t.join(timeout=20)
    print(f"traffic finished: ok={stats['ok']} errors={stats['errors']} slow(>2s)={stats['slow']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
