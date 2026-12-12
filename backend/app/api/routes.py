import os
import logging
import time
from datetime import datetime, timezone
from typing import Literal
import httpx
from fastapi import APIRouter, HTTPException, Query
from app.core.database import check_database_connection
from app.schemas.incidents import IncidentStatus, IncidentStatusUpdate, IncidentTransitionRequest
from app.services.events import (
    IncidentNotFound,
    InvalidEvent,
    InvalidIncidentTransition,
    incident_detail,
    list_events,
    list_incidents,
    save_report,
    store_event,
    transition_incident,
)
from app.services.contracts import validate_analysis_request, validate_analysis_response

router = APIRouter()

@router.get("/health", tags=["health"])
def health():
    try:
        check_database_connection()
    except Exception as exc:
        # The exception handler logs unexpected errors; this expected readiness
        # failure is logged here without returning database internals to clients.
        logging.getLogger(__name__).exception("Database readiness check failed", exc_info=exc)
        raise HTTPException(
            status_code=503,
            detail={"error": {"code": "database_unavailable", "message": "Database is unavailable"}},
        ) from exc
    return {"status": "ok", "service": "backend", "database": "ok"}

@router.post("/events", status_code=202, tags=["events"])
def create_event(payload: dict):
    try:
        accepted, incident_id = store_event(payload)
    except InvalidEvent as exc:
        raise HTTPException(status_code=422, detail={"error": {"code": "invalid_event", "message": str(exc)}}) from exc
    if not accepted:
        raise HTTPException(status_code=409, detail={"error": {"code": "duplicate_event", "message": "event_id has already been received"}})
    return {"event_id": payload["event_id"], "status": "accepted", "incident_id": incident_id}

@router.get("/events", tags=["events"])
def get_events(limit: int = Query(default=100, ge=1, le=500)):
    items = list_events(limit)
    return {"items": items, "count": len(items)}

@router.get("/incidents", tags=["incidents"])
def get_incidents(
    status: IncidentStatus | None = None,
    service: str | None = Query(default=None, min_length=1),
    severity: Literal["INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    items, count = list_incidents(
        status=status.value if status is not None else None,
        service=service,
        severity=severity,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "count": count}

@router.get("/incidents/{incident_id}", tags=["incidents"])
def get_incident(incident_id: str):
    result = incident_detail(incident_id)
    if result is None: raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Incident not found"}})
    return result


def _change_incident_status(incident_id: str, status: IncidentStatus, reason: str):
    try:
        return transition_incident(incident_id, status.value, reason)
    except IncidentNotFound as exc:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "not_found", "message": "Incident not found"}},
        ) from exc
    except InvalidIncidentTransition as exc:
        raise HTTPException(
            status_code=409,
            detail={"error": {"code": "invalid_status_transition", "message": str(exc)}},
        ) from exc


@router.patch("/incidents/{incident_id}/status", tags=["incidents"])
def update_incident_status(incident_id: str, payload: IncidentStatusUpdate):
    return _change_incident_status(incident_id, payload.status, payload.reason)


@router.post("/incidents/{incident_id}/resolve", tags=["incidents"])
def resolve_incident(incident_id: str, payload: IncidentTransitionRequest):
    return _change_incident_status(incident_id, IncidentStatus.RESOLVED, payload.reason)


@router.post("/incidents/{incident_id}/reopen", tags=["incidents"])
def reopen_incident(incident_id: str, payload: IncidentTransitionRequest):
    return _change_incident_status(incident_id, IncidentStatus.REOPENED, payload.reason)

@router.post("/incidents/{incident_id}/analyze", tags=["incidents"])
def analyze_incident(incident_id: str):
    incident = incident_detail(incident_id)
    if incident is None: raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Incident not found"}})
    events = incident["events"]
    if not events: raise HTTPException(status_code=422, detail={"error": {"code": "no_events", "message": "Incident has no associated events"}})
    times = [datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")) for event in events]
    request = {"incident_id": incident_id, "service": incident["service"], "events": events, "time_window": {"start": min(times).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "end": max(times).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")}}
    invalid_request = validate_analysis_request(request)
    if invalid_request:
        raise HTTPException(status_code=500, detail={"error": {"code": "invalid_analysis_request", "message": invalid_request}})
    last_error = None
    report = None
    for attempt in range(3):
        try:
            response = httpx.post(f"{os.getenv('AI_ENGINE_URL', 'http://ai-engine:8001')}/api/v1/analyze", json=request, timeout=5.0)
            response.raise_for_status()
            report = response.json()
            break
        except httpx.HTTPStatusError as exc:
            last_error = exc
            if exc.response.status_code < 500:
                break
        except httpx.TransportError as exc:
            last_error = exc
        if attempt < 2:
            time.sleep(0.2 * (2 ** attempt))
    if report is None:
        exc = last_error
        raise HTTPException(status_code=502, detail={"error": {"code": "ai_engine_unavailable", "message": "AI analysis service is unavailable"}}) from exc
    invalid_response = validate_analysis_response(report)
    if invalid_response or report.get("incident_id") != incident_id or any(event_id not in {event["event_id"] for event in events} for cause in report.get("probable_causes", []) for event_id in cause.get("evidence_event_ids", [])):
        raise HTTPException(status_code=502, detail={"error": {"code": "invalid_ai_response", "message": invalid_response or "AI response contains mismatched incident or unsupported evidence"}})
    save_report(incident_id, report)
    return report
