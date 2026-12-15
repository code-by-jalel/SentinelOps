"""Sliding-window detection over structured log records.

A rule fires when `threshold` matching lines are seen within `window_s` seconds
AND the condition has held for `emit_delay` seconds (so the count in the event is
representative, not just "the first 5"). After firing, the same (rule, service)
stays quiet for `cooldown_s` seconds: one failure produces one event, not dozens.
"""
import os
import re
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from common.events import build_event, parse_ts


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Rule:
    name: str
    event_type: str  # DATABASE_TIMEOUT, DATABASE_CONNECTION_ERROR or UPSTREAM_REQUEST_FAILURE
    regex: re.Pattern
    services: frozenset
    window_s: int
    threshold: int
    severity: str
    pattern_label: str = ""  # human-readable name of the log pattern


def default_rules() -> list[Rule]:
    window = _env_int("LOG_WINDOW_SECONDS", 30)
    both = frozenset({"payment-service", "user-service"})
    return [
        Rule("db_timeout", "DATABASE_TIMEOUT", re.compile(r"database timeout", re.I), both,
             window, _env_int("DB_TIMEOUT_THRESHOLD", 5), "HIGH"),
        Rule("db_connection_failed", "DATABASE_CONNECTION_ERROR",
             re.compile(r"database connection failed|could not connect|connection refused", re.I), both,
             window, _env_int("DB_CONNECTION_THRESHOLD", 3), "HIGH",
             "database connection failed"),
        Rule("upstream_failure", "UPSTREAM_REQUEST_FAILURE",
             re.compile(r"payment-service (request failed|unavailable)", re.I), frozenset({"user-service"}),
             window, _env_int("UPSTREAM_THRESHOLD", 5), "MEDIUM",
             "payment-service request failed"),
    ]


@dataclass
class _State:
    pending_since: float | None = None
    cooldown_until: float = 0.0


@dataclass
class Detector:
    rules: list[Rule] = field(default_factory=default_rules)
    emit: Callable[[dict], None] = lambda event: None
    emit_delay: int = _env_int("LOG_EMIT_DELAY", 5)
    cooldown_s: int = _env_int("LOG_COOLDOWN", 60)
    clock: Callable[[], float] = time.time

    def __post_init__(self):
        self._lock = threading.Lock()
        self._hits: dict[tuple, deque] = defaultdict(deque)      # (rule, service) -> deque[ts]
        self._state: dict[tuple, _State] = defaultdict(_State)
        self._recent: dict[str, deque] = defaultdict(lambda: deque(maxlen=200))  # service -> (ts, level, msg)

    # ------------------------------------------------------------------ input
    def _record_time(self, record: dict) -> float:
        now = self.clock()
        raw = record.get("ts")
        if isinstance(raw, str):
            try:
                t = parse_ts(raw if raw.endswith("Z") or "+" in raw[10:] else raw + "Z").timestamp()
                if now - 300 <= t <= now + 5:
                    return t
            except ValueError:
                pass
        return now

    def ingest(self, records: list[dict]) -> int:
        """Feed parsed log records. Returns how many were relevant. Never raises."""
        relevant = 0
        with self._lock:
            for record in records:
                if not isinstance(record, dict):
                    continue
                service, msg = record.get("service"), record.get("msg")
                if not isinstance(service, str) or not isinstance(msg, str):
                    continue
                ts = self._record_time(record)
                level = str(record.get("level", "INFO")).upper()
                if record.get("event") != "http.request" and level in ("WARNING", "ERROR", "CRITICAL"):
                    self._recent[service].append((ts, level, msg))
                for rule in self.rules:
                    if service in rule.services and rule.regex.search(msg):
                        self._hits[(rule.name, service)].append(ts)
                        relevant += 1
        return relevant

    # --------------------------------------------------------------- evaluate
    def evaluate(self) -> list[dict]:
        """Check all rules once. Call about every second. Returns the events emitted."""
        now = self.clock()
        out: list[dict] = []
        with self._lock:
            rules = {r.name: r for r in self.rules}
            for key, hits in list(self._hits.items()):
                rule_name, service = key
                rule = rules[rule_name]
                while hits and hits[0] < now - rule.window_s:
                    hits.popleft()
                state = self._state[key]
                if now < state.cooldown_until:
                    state.pending_since = None
                    continue
                if len(hits) < rule.threshold:
                    state.pending_since = None
                    continue
                if state.pending_since is None:
                    state.pending_since = now
                if now - state.pending_since < self.emit_delay:
                    continue
                out.append(self._build(rule, service, len(hits), hits[-1], now))
                state.pending_since = None
                state.cooldown_until = now + self.cooldown_s
        for event in out:
            self.emit(event)
        return out

    def _build(self, rule: Rule, service: str, count: int, last_ts: float, now: float) -> dict:
        lines = [
            f"[{datetime.fromtimestamp(ts, timezone.utc):%H:%M:%S}] {service}: {msg}"
            for ts, _level, msg in self._recent[service]
            if ts >= now - rule.window_s
        ][-10:]
        attrs: dict = {"window_seconds": rule.window_s}
        if rule.event_type == "DATABASE_TIMEOUT":
            attrs["timeout_count"] = count
            message = f"{count} database timeouts in {rule.window_s}s"
        else:
            attrs.update(pattern=rule.pattern_label, count=count)
            message = f"{count} '{rule.pattern_label}' log lines in {rule.window_s}s"
        if lines:
            attrs["sample_logs"] = lines
        return build_event(
            event_type=rule.event_type, source="application", service=service, severity=rule.severity,
            message=message, attributes=attrs,
            timestamp=datetime.fromtimestamp(last_ts, timezone.utc),
        )
