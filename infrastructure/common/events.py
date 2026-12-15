"""Build platform Events and validate them against the REAL shared schema.

shared/schemas/event.schema.json is authoritative (same file and same validator
setup as backend/app/services/events.py). If an event does not pass, it is never sent.
"""
import json
import os
import re
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

KNOWN_SERVICES = {"user-service", "payment-service", "demo-db"}
SOURCES = {"monitoring", "security", "application", "deployment"}


class InvalidEvent(ValueError):
    pass


def _schema_candidates() -> list[Path]:
    here = Path(__file__).resolve()
    out = []
    if os.getenv("EVENT_SCHEMA_PATH"):
        out.append(Path(os.environ["EVENT_SCHEMA_PATH"]))
    out.append(Path("/app/shared/schemas/event.schema.json"))          # mounted by compose
    out += [p / "shared/schemas/event.schema.json" for p in here.parents]  # running from a checkout
    return out


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    for path in _schema_candidates():
        if path.is_file():
            return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")),
                                        format_checker=FormatChecker())
    raise RuntimeError("shared/schemas/event.schema.json not found (set EVENT_SCHEMA_PATH)")


def check_event(event: dict) -> None:
    errors = sorted(_validator().iter_errors(event), key=lambda e: list(e.path))
    if errors:
        raise InvalidEvent("; ".join(f"{'.'.join(map(str, e.path)) or 'event'}: {e.message}" for e in errors))


def iso_utc(ts: datetime | None = None) -> str:
    ts = ts or datetime.now(timezone.utc)
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(value: str | None) -> datetime:
    """Parse RFC3339 (Alertmanager uses nanoseconds, which Python cannot read)."""
    if not value or value.startswith("0001-"):
        return datetime.now(timezone.utc)
    m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)$", value)
    if not m:
        return datetime.now(timezone.utc)
    base, frac, tz = m.groups()
    frac = (frac or "")[:7]
    tz = "+00:00" if tz == "Z" else tz
    return datetime.fromisoformat(f"{base}{frac}{tz}").astimezone(timezone.utc)


def build_event(event_type: str, source: str, service: str, severity: str, message: str,
                attributes: dict | None = None, timestamp: datetime | None = None,
                event_id: str | None = None) -> dict:
    event = {
        "event_id": event_id or str(uuid.uuid4()),
        "schema_version": "1.0",
        "source": source,
        "event_type": event_type,
        "service": service,
        "severity": severity,
        "timestamp": iso_utc(timestamp),
        "message": message[:2000],
        "attributes": attributes or {},
    }
    check_event(event)
    return event
