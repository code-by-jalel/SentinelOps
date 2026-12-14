import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.models.records import EventRecord, IncidentAnalysisReportRecord, IncidentHistoryRecord, IncidentRecord

SCHEMA_PATH = Path(os.getenv("EVENT_SCHEMA_PATH", Path(__file__).resolve().parents[3] / "shared/schemas/event.schema.json"))
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())

OPEN_STATUSES = ("ACTIVE", "ACKNOWLEDGED", "REOPENED")

# Lower-severity events (for example a deployment) that happened shortly BEFORE
# an incident started are useful evidence. They are attached to the incident so
# the dashboard and the AI engine can see them. 0 disables the feature.
CONTEXT_LOOKBACK = timedelta(minutes=max(int(os.getenv("INCIDENT_CONTEXT_LOOKBACK_MINUTES", "30")), 0))
CONTEXT_EVENT_LIMIT = 50
VALID_TRANSITIONS = {
    "ACTIVE": {"ACKNOWLEDGED", "RESOLVED"},
    "ACKNOWLEDGED": {"RESOLVED"},
    "RESOLVED": {"REOPENED"},
    "REOPENED": {"ACKNOWLEDGED", "RESOLVED"},
}


class InvalidEvent(ValueError):
    pass


class IncidentNotFound(LookupError):
    pass


class InvalidIncidentTransition(ValueError):
    pass


class ConcurrentIncidentTransition(InvalidIncidentTransition):
    pass


def validate_event(payload: dict) -> None:
    errors = sorted(VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    if errors:
        raise InvalidEvent("; ".join(f"{'.'.join(map(str, error.path)) or 'event'}: {error.message}" for error in errors))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_event_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _isoformat(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _begin_write_transaction(session) -> None:
    # SQLite's default deferred transactions permit simultaneous writers to
    # race after the same read. Acquire its write reservation before lookup.
    if session.get_bind().dialect.name == "sqlite":
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _open_incident(session, service: str, *, lock: bool = False) -> IncidentRecord | None:
    query = session.query(IncidentRecord).filter(
        IncidentRecord.service == service,
        IncidentRecord.status.in_(OPEN_STATUSES),
    )
    if lock:
        query = query.with_for_update()
    return query.one_or_none()


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _link_context_events(session, incident_id: str, service: str, anchor: datetime) -> None:
    """Attach unlinked lower-severity events of the service that preceded ``anchor``.

    Only events inside the lookback window (before the trigger, never after it)
    are linked, and at most CONTEXT_EVENT_LIMIT of them, newest first.
    """
    if not CONTEXT_LOOKBACK:
        return
    anchor = _aware(anchor)
    ids = session.execute(
        select(EventRecord.id)
        .where(
            EventRecord.service == service,
            EventRecord.incident_id.is_(None),
            EventRecord.timestamp >= anchor - CONTEXT_LOOKBACK,
            EventRecord.timestamp <= anchor,
        )
        .order_by(EventRecord.timestamp.desc())
        .limit(CONTEXT_EVENT_LIMIT)
    ).scalars().all()
    if ids:
        session.execute(
            update(EventRecord)
            .where(EventRecord.id.in_(ids))
            .values(incident_id=incident_id)
            .execution_options(synchronize_session=False)
        )


def _late_context_incident_id(session, payload: dict, event_time: datetime) -> str | None:
    """Incident id for a lower-severity event that arrives AFTER its incident was created
    but whose timestamp lies in the lookback window before the incident started."""
    if not CONTEXT_LOOKBACK:
        return None
    incident = _open_incident(session, payload["service"])
    if incident is None:
        return None
    started = _aware(incident.started_at)
    if started - CONTEXT_LOOKBACK <= _aware(event_time) <= started:
        return incident.incident_id
    return None


def _history(
    session,
    incident_id: str,
    previous_status: str | None,
    new_status: str,
    changed_at: datetime,
    reason: str | None,
    actor: str,
) -> None:
    session.add(IncidentHistoryRecord(
        incident_id=incident_id,
        previous_status=previous_status,
        new_status=new_status,
        changed_at=changed_at,
        reason=reason,
        actor=actor,
    ))


def _reopen_for_event(session, incident: IncidentRecord, event_id: str, changed_at: datetime) -> IncidentRecord | None:
    result = session.execute(
        update(IncidentRecord)
        .where(IncidentRecord.id == incident.id, IncidentRecord.status == "RESOLVED")
        .values(
            status="REOPENED",
            updated_at=changed_at,
            acknowledged_at=None,
            resolved_at=None,
            reopened_at=changed_at,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 1:
        _history(
            session,
            incident.incident_id,
            "RESOLVED",
            "REOPENED",
            changed_at,
            f"Automatically reopened by event {event_id}",
            "system",
        )
        session.flush()
        session.expire(incident)
        return incident
    return _open_incident(session, incident.service, lock=True)


def _store_event_in_session(session, payload: dict) -> tuple[bool, str | None]:
    existing = session.query(EventRecord).filter_by(event_id=payload["event_id"]).one_or_none()
    if existing:
        return False, existing.incident_id

    now = _utcnow()
    event_time = _parse_event_time(payload["timestamp"])
    incident_id = None
    link_context = False
    if payload["severity"] in {"HIGH", "CRITICAL"}:
        incident = _open_incident(session, payload["service"], lock=True)
        if incident is None:
            link_context = True
            resolved = (
                session.query(IncidentRecord)
                .filter_by(service=payload["service"], status="RESOLVED")
                .order_by(IncidentRecord.resolved_at.desc(), IncidentRecord.started_at.desc())
                .with_for_update()
                .first()
            )
            if resolved is not None:
                incident = _reopen_for_event(session, resolved, payload["event_id"], now)

        if incident is None:
            incident_id = f"INC-{payload['event_id']}"
            incident = IncidentRecord(
                incident_id=incident_id,
                service=payload["service"],
                status="ACTIVE",
                started_at=event_time,
                updated_at=now,
            )
            session.add(incident)
            session.flush()
            _history(
                session,
                incident_id,
                None,
                "ACTIVE",
                now,
                f"Created from event {payload['event_id']}",
                "system",
            )
        incident.updated_at = now
        incident_id = incident.incident_id
    else:
        incident_id = _late_context_incident_id(session, payload, event_time)

    session.add(EventRecord(
        event_id=payload["event_id"],
        service=payload["service"],
        timestamp=event_time,
        severity=payload["severity"],
        payload=payload,
        incident_id=incident_id,
    ))
    if link_context:
        # Flush so the trigger event is stored, then pull in preceding context
        # (e.g. the deployment that happened shortly before the incident).
        session.flush()
        _link_context_events(session, incident_id, payload["service"], event_time)
    session.commit()
    return True, incident_id


def store_event(payload: dict) -> tuple[bool, str | None]:
    validate_event(payload)
    try:
        with SessionLocal() as session:
            _begin_write_transaction(session)
            return _store_event_in_session(session, payload)
    except IntegrityError:
        # The partial unique service index or the unique event ID may have
        # selected a concurrent winner. Reuse its incident or report duplicate.
        with SessionLocal() as session:
            existing = session.query(EventRecord).filter_by(event_id=payload["event_id"]).one_or_none()
            if existing is not None:
                return False, existing.incident_id
            if payload["severity"] in {"HIGH", "CRITICAL"}:
                incident = _open_incident(session, payload["service"], lock=True)
                if incident is not None:
                    session.add(EventRecord(
                        event_id=payload["event_id"],
                        service=payload["service"],
                        timestamp=_parse_event_time(payload["timestamp"]),
                        severity=payload["severity"],
                        payload=payload,
                        incident_id=incident.incident_id,
                    ))
                    session.commit()
                    return True, incident.incident_id
        raise


def list_events(limit: int = 100) -> list[dict]:
    with SessionLocal() as session:
        return [row.payload for row in session.query(EventRecord).order_by(EventRecord.timestamp.desc()).limit(limit).all()]


def _incident_summary(row: IncidentRecord) -> dict:
    return {
        "incident_id": row.incident_id,
        "service": row.service,
        "status": row.status.upper(),
        "started_at": _isoformat(row.started_at),
        "updated_at": _isoformat(row.updated_at) or _isoformat(row.started_at),
        "acknowledged_at": _isoformat(row.acknowledged_at),
        "resolved_at": _isoformat(row.resolved_at),
        "reopened_at": _isoformat(row.reopened_at),
        "report": row.report,
    }


def list_incidents(
    status: str | None = None,
    service: str | None = None,
    severity: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict], int]:
    with SessionLocal() as session:
        query = session.query(IncidentRecord)
        if status is not None:
            query = query.filter(IncidentRecord.status == status.upper())
        if service is not None:
            query = query.filter(IncidentRecord.service == service)
        if severity is not None:
            query = query.filter(
                exists(
                    select(1).where(
                        EventRecord.incident_id == IncidentRecord.incident_id,
                        EventRecord.severity == severity,
                    )
                )
            )
        count = query.count()
        rows = (
            query.order_by(IncidentRecord.started_at.desc(), IncidentRecord.incident_id)
            .offset(offset)
            .limit(limit)
            .all()
        )
        return [_incident_summary(row) for row in rows], count


def incident_detail(incident_id: str) -> dict | None:
    with SessionLocal() as session:
        incident = session.query(IncidentRecord).filter_by(incident_id=incident_id).one_or_none()
        if incident is None:
            return None
        events = session.query(EventRecord).filter_by(incident_id=incident_id).order_by(EventRecord.timestamp.asc()).all()
        history = (
            session.query(IncidentHistoryRecord)
            .filter_by(incident_id=incident_id)
            .order_by(IncidentHistoryRecord.changed_at.asc(), IncidentHistoryRecord.id.asc())
            .all()
        )
        reports = (
            session.query(IncidentAnalysisReportRecord)
            .filter_by(incident_id=incident_id)
            .order_by(IncidentAnalysisReportRecord.created_at.asc(), IncidentAnalysisReportRecord.id.asc())
            .all()
        )
        return {
            **_incident_summary(incident),
            "events": [event.payload for event in events],
            "status_history": [
                {
                    "previous_status": item.previous_status,
                    "new_status": item.new_status,
                    "changed_at": _isoformat(item.changed_at),
                    "reason": item.reason,
                    "actor": item.actor,
                }
                for item in history
            ],
            "analysis_reports": [item.report for item in reports],
        }


def transition_incident(incident_id: str, new_status: str, reason: str, actor: str = "api") -> dict:
    new_status = new_status.upper()
    with SessionLocal() as session:
        _begin_write_transaction(session)
        incident = (
            session.query(IncidentRecord)
            .filter_by(incident_id=incident_id)
            .with_for_update()
            .one_or_none()
        )
        if incident is None:
            raise IncidentNotFound(incident_id)
        previous_status = incident.status.upper()
        if new_status not in VALID_TRANSITIONS.get(previous_status, set()):
            raise InvalidIncidentTransition(f"Transition from {previous_status} to {new_status} is not allowed")

        now = _utcnow()
        values = {"status": new_status, "updated_at": now}
        if new_status == "ACKNOWLEDGED":
            values["acknowledged_at"] = now
        elif new_status == "RESOLVED":
            values["resolved_at"] = now
        elif new_status == "REOPENED":
            values.update(acknowledged_at=None, resolved_at=None, reopened_at=now)

        result = session.execute(
            update(IncidentRecord)
            .where(IncidentRecord.id == incident.id, IncidentRecord.status == previous_status)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise ConcurrentIncidentTransition("Incident status changed during this request")
        _history(session, incident_id, previous_status, new_status, now, reason, actor)
        session.commit()

    updated = incident_detail(incident_id)
    if updated is None:
        raise IncidentNotFound(incident_id)
    return updated


def save_report(incident_id: str, report: dict) -> bool:
    with SessionLocal() as session:
        incident = session.query(IncidentRecord).filter_by(incident_id=incident_id).one_or_none()
        if incident is None:
            return False
        created_at = datetime.now(timezone.utc)
        session.add(IncidentAnalysisReportRecord(
            incident_id=incident_id,
            report=report,
            created_at=created_at,
        ))
        incident.report = report
        incident.updated_at = created_at
        session.commit()
        return True
