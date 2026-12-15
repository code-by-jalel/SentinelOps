"""Tiny client for the backend: POST {BACKEND_URL}/api/v1/events.

Never raises: an adapter must keep running when the backend is down.
202 = accepted, 409 = this event_id was already received (retries are safe, so also success),
422 = our bug (retrying will not help).
"""
import json
import logging
import os
import time
import urllib.error
import urllib.request

log = logging.getLogger("backend-client")

BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000").rstrip("/")
API_KEY = os.getenv("API_KEY", "")  # the backend does not check it today; sent only if set


def _post(path: str, body: dict, timeout: float = 5.0):
    headers = {"Content-Type": "application/json"}
    if API_KEY:
        headers["X-API-Key"] = API_KEY
    req = urllib.request.Request(BACKEND_URL + path, data=json.dumps(body).encode(),
                                 headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def post_event(event: dict, retries: int = 4) -> bool:
    delay = 1.0
    for attempt in range(1, retries + 1):
        try:
            status, _ = _post("/api/v1/events", event)
            if status in (200, 202):
                log.info("event sent", extra={"event": "event.sent", "event_id": event["event_id"],
                                              "event_type": event["event_type"], "status": status})
                return True
        except urllib.error.HTTPError as exc:
            if exc.code == 409:
                log.info("event already known", extra={"event": "event.duplicate", "event_id": event["event_id"]})
                return True
            if exc.code == 422:
                log.error("event rejected (422)", extra={"event": "event.rejected", "event_id": event.get("event_id"),
                          "body": exc.read()[:500].decode(errors="replace")})
                return False
            log.warning("backend error", extra={"status": exc.code, "attempt": attempt})
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            log.warning("backend unreachable", extra={"error": str(exc), "attempt": attempt})
        if attempt < retries:
            time.sleep(delay)
            delay = min(delay * 2, 8.0)
    log.error("giving up on event", extra={"event": "event.dropped", "event_id": event.get("event_id")})
    return False
