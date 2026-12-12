import json
import os
from datetime import datetime
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from app.core.database import SessionLocal
from app.models.records import EventRecord, IncidentRecord

SCHEMA_PATH = Path(os.getenv("EVENT_SCHEMA_PATH", Path(__file__).resolve().parents[3] / "shared/schemas/event.schema.json"))
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())

class InvalidEvent(ValueError):
    pass

def validate_event(payload: dict) -> None:
    errors = sorted(VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    if errors:
        raise InvalidEvent("; ".join(f"{'.'.join(map(str, e.path)) or 'event'}: {e.message}" for e in errors))

def store_event(payload: dict) -> tuple[bool, str | None]:
    validate_event(payload)
    with SessionLocal() as session:
        existing = session.query(EventRecord).filter_by(event_id=payload["event_id"]).one_or_none()
        if existing:
            return False, existing.incident_id
        severity = payload["severity"]
        incident_id = None
        if severity in {"HIGH", "CRITICAL"}:
            incident = session.query(IncidentRecord).filter_by(service=payload["service"], status="active").one_or_none()
            if incident is None:
                incident_id = f"INC-{payload['event_id']}"
                incident = IncidentRecord(incident_id=incident_id, service=payload["service"], started_at=datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00")))
                session.add(incident)
                session.flush()
            else:
                incident_id = incident.incident_id
        session.add(EventRecord(event_id=payload["event_id"], service=payload["service"], timestamp=datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00")), severity=severity, payload=payload, incident_id=incident_id))
        session.commit()
        return True, incident_id

def list_events(limit: int = 100) -> list[dict]:
    with SessionLocal() as session:
        return [row.payload for row in session.query(EventRecord).order_by(EventRecord.timestamp.desc()).limit(limit).all()]

def list_incidents() -> list[dict]:
    with SessionLocal() as session:
        rows = session.query(IncidentRecord).order_by(IncidentRecord.started_at.desc()).all()
        return [{"incident_id": r.incident_id, "service": r.service, "status": r.status, "started_at": r.started_at.isoformat(), "report": r.report} for r in rows]

def incident_detail(incident_id: str) -> dict | None:
    with SessionLocal() as session:
        incident = session.query(IncidentRecord).filter_by(incident_id=incident_id).one_or_none()
        if incident is None: return None
        events = session.query(EventRecord).filter_by(incident_id=incident_id).order_by(EventRecord.timestamp.asc()).all()
        return {"incident_id": incident.incident_id, "service": incident.service, "status": incident.status, "started_at": incident.started_at.isoformat(), "events": [e.payload for e in events], "report": incident.report}

def save_report(incident_id: str, report: dict) -> bool:
    with SessionLocal() as session:
        incident = session.query(IncidentRecord).filter_by(incident_id=incident_id).one_or_none()
        if incident is None: return False
        incident.report = report
        session.commit()
        return True
