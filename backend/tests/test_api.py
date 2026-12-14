import json
import os
import tempfile
import asyncio
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx
from alembic import command
from alembic.config import Config

db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = "sqlite:///" + db.name
alembic_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
command.upgrade(alembic_config, "head")
from app.api import routes
from app.main import app
from app.services.events import save_report, store_event
from app.services.ai_engine import AIEngineClient, get_ai_engine_client
from app.core.database import SessionLocal
from app.models.records import EventRecord, IncidentRecord

class ASGITestClient:
    """Small sync adapter over HTTPX ASGITransport, compatible with pinned httpx."""
    def request(self, method, path, **kwargs):
        async def send():
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.request(method, path, **kwargs)
        return asyncio.run(send())

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def patch(self, path, **kwargs):
        return self.request("PATCH", path, **kwargs)

client = ASGITestClient()
EVENT = {"event_id":"test-event-001","schema_version":"1.0","source":"monitoring","event_type":"CPU_SPIKE","service":"payment-service","severity":"HIGH","timestamp":"2026-12-06T10:00:00Z","message":"CPU usage reached 95%","attributes":{"cpu_usage":95}}

def submit_event(event_id, service, severity="HIGH"):
    payload = {**EVENT, "event_id": event_id, "service": service, "severity": severity}
    response = client.post("/api/v1/events", json=payload)
    assert response.status_code == 202
    return payload, response.json()

def test_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "backend", "database": "ok"}

def test_health_reports_database_unavailable(monkeypatch):
    def unavailable():
        raise RuntimeError("database password must not be exposed")

    monkeypatch.setattr(routes, "check_database_connection", unavailable)
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json() == {"detail": {"error": {"code": "database_unavailable", "message": "Database is unavailable"}}}
    assert "password" not in response.text

def test_event_accept_duplicate_and_incident():
    first = client.post("/api/v1/events", json=EVENT)
    assert first.status_code == 202
    duplicate = client.post("/api/v1/events", json=EVENT)
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": {"error": {"code": "duplicate_event", "message": "event_id has already been received"}}}
    incidents = client.get("/api/v1/incidents").json()
    assert incidents["count"] >= 1
    assert any(item["incident_id"] == first.json()["incident_id"] for item in incidents["items"])
    listed_events = client.get("/api/v1/events").json()
    assert listed_events["count"] == len(listed_events["items"])
    assert any(event["event_id"] == EVENT["event_id"] for event in listed_events["items"])
    detail = client.get(f"/api/v1/incidents/{first.json()['incident_id']}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "ACTIVE"
    assert detail.json()["status_history"][0]["new_status"] == "ACTIVE"

def test_invalid_event_rejected():
    response = client.post("/api/v1/events", json={"event_id":"bad"})
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["code"] == "invalid_event"

def test_valid_event_submission():
    # A MEDIUM event on its own never creates an incident. It uses its own service so it is
    # not treated as context for an unrelated open incident.
    event = {**EVENT, "event_id": "test-event-valid-medium", "severity": "MEDIUM", "service": "medium-only-service"}
    response = client.post("/api/v1/events", json=event)
    assert response.status_code == 202
    assert response.json() == {"event_id": event["event_id"], "status": "accepted", "incident_id": None}

def test_missing_required_event_fields_are_rejected():
    response = client.post("/api/v1/events", json={"event_id": "test-event-missing"})
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["code"] == "invalid_event"

def test_invalid_event_severity_is_rejected():
    event = {**EVENT, "event_id": "test-event-invalid-severity", "severity": "URGENT"}
    response = client.post("/api/v1/events", json=event)
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["code"] == "invalid_event"

def test_http_exception_uses_standard_error_envelope():
    response = client.get("/api/v1/incidents/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"detail": {"error": {"code": "not_found", "message": "Incident not found"}}}

def test_unexpected_exception_is_generic_and_uses_standard_envelope(monkeypatch):
    def fail():
        raise RuntimeError("secret database connection string")

    monkeypatch.setattr(routes, "list_incidents", fail)
    response = client.get("/api/v1/incidents")
    assert response.status_code == 500
    assert response.json() == {"detail": {"error": {"code": "internal_error", "message": "An unexpected error occurred"}}}
    assert "secret database connection string" not in response.text


def test_incident_lifecycle_transitions_and_timestamps():
    _, accepted = submit_event("lifecycle-sequence-001", "lifecycle-sequence")
    incident_id = accepted["incident_id"]
    created = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert created["status"] == "ACTIVE"
    assert created["updated_at"] is not None
    assert created["acknowledged_at"] is None

    acknowledged = client.patch(
        f"/api/v1/incidents/{incident_id}/status",
        json={"status": "ACKNOWLEDGED", "reason": "Investigation started"},
    )
    assert acknowledged.status_code == 200
    assert acknowledged.json()["status"] == "ACKNOWLEDGED"
    assert acknowledged.json()["acknowledged_at"] is not None
    _, acknowledged_event = submit_event("lifecycle-sequence-002", "lifecycle-sequence", "CRITICAL")
    assert acknowledged_event["incident_id"] == incident_id

    resolved = client.post(
        f"/api/v1/incidents/{incident_id}/resolve",
        json={"reason": "Service performance returned to normal"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "RESOLVED"
    assert resolved.json()["resolved_at"] is not None

    reopened = client.post(
        f"/api/v1/incidents/{incident_id}/reopen",
        json={"reason": "The issue returned"},
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "REOPENED"
    assert reopened.json()["reopened_at"] is not None
    assert reopened.json()["resolved_at"] is None

    acknowledged_again = client.patch(
        f"/api/v1/incidents/{incident_id}/status",
        json={"status": "ACKNOWLEDGED", "reason": "Reopened investigation started"},
    )
    assert acknowledged_again.status_code == 200
    resolved_again = client.patch(
        f"/api/v1/incidents/{incident_id}/status",
        json={"status": "RESOLVED", "reason": "Verified recovered"},
    )
    assert resolved_again.status_code == 200
    assert resolved_again.json()["status"] == "RESOLVED"
    assert [entry["new_status"] for entry in resolved_again.json()["status_history"]] == [
        "ACTIVE", "ACKNOWLEDGED", "RESOLVED", "REOPENED", "ACKNOWLEDGED", "RESOLVED"
    ]
    assert all(entry["actor"] == "api" for entry in resolved_again.json()["status_history"][1:])


def test_invalid_lifecycle_transitions_unknown_incidents_and_status_values():
    _, accepted = submit_event("lifecycle-invalid-001", "lifecycle-invalid")
    incident_id = accepted["incident_id"]

    invalid_transition = client.post(
        f"/api/v1/incidents/{incident_id}/reopen", json={"reason": "Cannot reopen an active incident"}
    )
    assert invalid_transition.status_code == 409
    assert invalid_transition.json()["detail"]["error"]["code"] == "invalid_status_transition"

    missing = client.patch(
        "/api/v1/incidents/INC-MISSING/status",
        json={"status": "ACKNOWLEDGED", "reason": "No such incident"},
    )
    assert missing.status_code == 404

    invalid_status = client.patch(
        f"/api/v1/incidents/{incident_id}/status", json={"status": "CLOSED", "reason": "Invalid"}
    )
    assert invalid_status.status_code == 422


def test_direct_active_resolution_and_reopened_resolution():
    _, accepted = submit_event("lifecycle-direct-resolve-001", "lifecycle-direct-resolve")
    incident_id = accepted["incident_id"]
    assert client.post(
        f"/api/v1/incidents/{incident_id}/resolve", json={"reason": "Resolved without acknowledgement"}
    ).json()["status"] == "RESOLVED"
    assert client.post(
        f"/api/v1/incidents/{incident_id}/reopen", json={"reason": "Service regressed"}
    ).json()["status"] == "REOPENED"
    assert client.patch(
        f"/api/v1/incidents/{incident_id}/status",
        json={"status": "RESOLVED", "reason": "Reopened issue is now resolved"},
    ).json()["status"] == "RESOLVED"


def test_grouping_auto_reopen_and_report_preservation():
    event1, accepted1 = submit_event("grouping-same-service-001", "grouping-reopen")
    _, accepted2 = submit_event("grouping-same-service-002", "grouping-reopen", "CRITICAL")
    _, other_service = submit_event("grouping-other-service-001", "grouping-other")
    incident_id = accepted1["incident_id"]
    assert accepted2["incident_id"] == incident_id
    assert other_service["incident_id"] != incident_id

    old_report = {"incident_id": incident_id, "summary": "prior advisory report"}
    assert save_report(incident_id, old_report)
    resolved = client.post(
        f"/api/v1/incidents/{incident_id}/resolve", json={"reason": "Issue resolved"}
    )
    assert resolved.status_code == 200
    resolved_detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert resolved_detail["status"] == "RESOLVED"
    assert resolved_detail["report"] == old_report
    assert len(resolved_detail["events"]) == 2
    _, after_resolution = submit_event("grouping-after-resolution-001", "grouping-reopen", "CRITICAL")
    assert after_resolution["incident_id"] == incident_id

    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert detail["status"] == "REOPENED"
    assert detail["report"] == old_report
    assert {event["event_id"] for event in detail["events"]} == {
        event1["event_id"], "grouping-same-service-002", "grouping-after-resolution-001"
    }
    assert detail["status_history"][-1]["actor"] == "system"
    assert detail["status_history"][-1]["new_status"] == "REOPENED"


def test_incident_filters_pagination_and_filtered_count():
    _, alpha1 = submit_event("filter-alpha-001", "filter-alpha", "HIGH")
    _, alpha2 = submit_event("filter-alpha-002", "filter-alpha", "CRITICAL")
    _, beta = submit_event("filter-beta-001", "filter-beta", "CRITICAL")
    assert alpha1["incident_id"] == alpha2["incident_id"]

    service_filter = client.get("/api/v1/incidents", params={"service": "filter-alpha"}).json()
    assert service_filter["count"] == 1
    assert service_filter["items"][0]["incident_id"] == alpha1["incident_id"]

    critical_filter = client.get(
        "/api/v1/incidents", params={"service": "filter-alpha", "severity": "CRITICAL"}
    ).json()
    assert critical_filter["count"] == 1

    active_page = client.get(
        "/api/v1/incidents", params={"status": "ACTIVE", "service": "filter-beta", "limit": 1, "offset": 0}
    ).json()
    assert active_page["count"] == 1
    assert len(active_page["items"]) == 1
    assert active_page["items"][0]["incident_id"] == beta["incident_id"]

    for incident_id, label in ((alpha1["incident_id"], "alpha"), (beta["incident_id"], "beta")):
        client.post(f"/api/v1/incidents/{incident_id}/resolve", json={"reason": f"Resolve {label}"})
    complete = client.get("/api/v1/incidents", params={"status": "RESOLVED", "limit": 20}).json()
    assert complete["count"] >= 2
    page = client.get("/api/v1/incidents", params={"status": "RESOLVED", "limit": 1, "offset": 1}).json()
    assert page["count"] == complete["count"]
    assert len(page["items"]) == 1


def test_concurrent_urgent_events_share_one_incident():
    events = [
        {**EVENT, "event_id": f"concurrent-event-{index}", "service": "concurrent-service"}
        for index in range(8)
    ]
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(store_event, events))

    assert all(accepted for accepted, _ in results)
    incident_ids = {incident_id for _, incident_id in results}
    assert len(incident_ids) == 1
    incident_id = incident_ids.pop()
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert detail["status"] == "ACTIVE"
    assert len(detail["events"]) == 8


def make_ai_client(handler, monkeypatch, *, timeout=5, max_response_bytes=1_048_576):
    ai_client = AIEngineClient(
        "http://ai.test", timeout_seconds=timeout, max_response_bytes=max_response_bytes,
        transport=httpx.MockTransport(handler),
    )
    monkeypatch.setitem(app.dependency_overrides, get_ai_engine_client, lambda: ai_client)
    return ai_client


def test_analysis_route_remains_available_after_reopen(monkeypatch):
    event, accepted = submit_event("analysis-reopen-001", "analysis-reopen")
    incident_id = accepted["incident_id"]
    client.post(f"/api/v1/incidents/{incident_id}/resolve", json={"reason": "Resolved"})
    client.post(f"/api/v1/incidents/{incident_id}/reopen", json={"reason": "Issue returned"})

    report = {
        "incident_id": incident_id,
        "summary": "Analysis remains available",
        "probable_causes": [{"cause": "Observed event", "confidence": 0.5, "evidence_event_ids": [event["event_id"]]}],
        "recommendations": [{"action": "Review", "reason": "Advisory", "risk": "LOW"}],
        "limitations": [],
        "generated_at": "2026-12-12T10:00:00Z",
    }

    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=report)

    ai_client = make_ai_client(handler, monkeypatch)
    analysis = client.post(f"/api/v1/incidents/{incident_id}/analyze")
    asyncio.run(ai_client.aclose())
    assert analysis.status_code == 200
    assert analysis.json()["summary"] == report["summary"]
    assert requests[0].url.path == "/api/v1/analyze"
    assert requests[0].read()  # The backend sent the canonical analysis request.
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert detail["status"] == "REOPENED"
    assert detail["report"]["summary"] == report["summary"]
    assert detail["analysis_reports"] == [report]


def test_analysis_keeps_previous_reports(monkeypatch):
    event, accepted = submit_event("analysis-history-001", "analysis-history")
    incident_id = accepted["incident_id"]
    reports = [
        {"incident_id": incident_id, "summary": f"Report {number}",
         "probable_causes": [{"cause": "Observed", "confidence": 0.5,
                              "evidence_event_ids": [event["event_id"]]}],
         "recommendations": [], "limitations": [],
         "generated_at": f"2026-12-12T10:0{number}:00Z"}
        for number in (1, 2)
    ]
    index = iter(reports)
    ai_client = make_ai_client(lambda request: httpx.Response(200, json=next(index)), monkeypatch)
    try:
        for _ in reports:
            assert client.post(f"/api/v1/incidents/{incident_id}/analyze").status_code == 200
    finally:
        asyncio.run(ai_client.aclose())
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert detail["report"] == reports[-1]
    assert detail["analysis_reports"] == reports


def test_analysis_failure_mapping_and_response_validation(monkeypatch):
    cases = [
        ("connect", 502, "ai_engine_unavailable"),
        ("timeout", 504, "ai_engine_timeout"),
        ("http", 502, "ai_engine_unavailable"),
        ("json", 502, "invalid_ai_response"),
        ("missing", 502, "invalid_ai_response"),
        ("incident", 502, "invalid_ai_response"),
        ("confidence", 502, "invalid_ai_response"),
        ("evidence", 502, "invalid_ai_response"),
        ("oversized", 502, "invalid_ai_response"),
    ]
    for suffix, status, code in cases:
        event, accepted = submit_event(f"analysis-failure-{suffix}", f"analysis-failure-{suffix}")
        incident_id = accepted["incident_id"]
        valid = {"incident_id": incident_id, "summary": "Analysis",
                 "probable_causes": [{"cause": "Observed", "confidence": 0.5,
                                      "evidence_event_ids": [event["event_id"]]}],
                 "recommendations": [], "limitations": [], "generated_at": "2026-12-12T10:00:00Z"}

        def handler(request, suffix=suffix, valid=valid):
            if suffix == "connect":
                raise httpx.ConnectError("private host and credentials", request=request)
            if suffix == "timeout":
                raise httpx.ReadTimeout("private timeout details", request=request)
            if suffix == "http":
                return httpx.Response(500, text="internal service detail")
            if suffix == "json":
                return httpx.Response(200, content=b"not-json")
            body = dict(valid)
            if suffix == "missing":
                body.pop("summary")
            elif suffix == "incident":
                body["incident_id"] = "another-incident"
            elif suffix == "confidence":
                body["probable_causes"][0]["confidence"] = 1.5
            elif suffix == "evidence":
                body["probable_causes"][0]["evidence_event_ids"] = ["invented-event"]
            elif suffix == "oversized":
                return httpx.Response(200, content=b"x" * 64)
            return httpx.Response(200, json=body)

        ai_client = make_ai_client(handler, monkeypatch, timeout=0.01, max_response_bytes=32 if suffix == "oversized" else 1_048_576)
        try:
            response = client.post(f"/api/v1/incidents/{incident_id}/analyze")
        finally:
            asyncio.run(ai_client.aclose())
            app.dependency_overrides.pop(get_ai_engine_client, None)
        assert response.status_code == status
        assert response.json()["detail"]["error"]["code"] == code
        assert "private" not in response.text


def test_analysis_unknown_and_eventless_incidents():
    ai_client = AIEngineClient("http://ai.test", transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    app.dependency_overrides[get_ai_engine_client] = lambda: ai_client
    try:
        assert client.post("/api/v1/incidents/INC-UNKNOWN-ANALYSIS/analyze").status_code == 404
    finally:
        asyncio.run(ai_client.aclose())
        app.dependency_overrides.pop(get_ai_engine_client, None)
    with SessionLocal() as session:
        session.add(IncidentRecord(
            incident_id="INC-EMPTY-ANALYSIS", service="empty-analysis",
            started_at=datetime.now(timezone.utc), status="ACTIVE",
        ))
        session.commit()
    ai_client = AIEngineClient("http://ai.test", transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    app.dependency_overrides[get_ai_engine_client] = lambda: ai_client
    try:
        empty = client.post("/api/v1/incidents/INC-EMPTY-ANALYSIS/analyze")
    finally:
        asyncio.run(ai_client.aclose())
        app.dependency_overrides.pop(get_ai_engine_client, None)
    assert empty.status_code == 422
    assert empty.json()["detail"]["error"]["code"] == "no_events"


# --- Context events: lower-severity events shortly BEFORE an incident (e.g. a deployment) ---

def submit_at(event_id, service, severity, timestamp, event_type="CPU_SPIKE", source="monitoring"):
    payload = {**EVENT, "event_id": event_id, "service": service, "severity": severity,
               "timestamp": timestamp, "event_type": event_type, "source": source}
    response = client.post("/api/v1/events", json=payload)
    assert response.status_code == 202
    return response.json()


def event_incident_id(event_id):
    with SessionLocal() as session:
        return session.query(EventRecord).filter_by(event_id=event_id).one().incident_id


def test_deployment_before_incident_is_attached_as_context():
    deployment = submit_at("ctx-dep-001", "ctx-service-a", "INFO", "2026-12-13T10:00:00Z",
                           "DEPLOYMENT_COMPLETED", "deployment")
    assert deployment["incident_id"] is None  # nothing is open yet
    trigger = submit_at("ctx-cpu-001", "ctx-service-a", "HIGH", "2026-12-13T10:10:00Z")
    incident_id = trigger["incident_id"]
    assert event_incident_id("ctx-dep-001") == incident_id
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert {event["event_id"] for event in detail["events"]} == {"ctx-dep-001", "ctx-cpu-001"}


def test_old_or_other_service_events_are_not_attached_as_context():
    submit_at("ctx-old-001", "ctx-service-b", "INFO", "2026-12-13T08:00:00Z", "DEPLOYMENT_COMPLETED", "deployment")
    submit_at("ctx-other-001", "ctx-service-other", "INFO", "2026-12-13T10:05:00Z", "DEPLOYMENT_COMPLETED", "deployment")
    trigger = submit_at("ctx-cpu-002", "ctx-service-b", "HIGH", "2026-12-13T10:10:00Z")
    assert event_incident_id("ctx-old-001") is None      # two hours earlier: outside the window
    assert event_incident_id("ctx-other-001") is None    # a different service
    assert event_incident_id("ctx-cpu-002") == trigger["incident_id"]


def test_late_arriving_deployment_is_attached_to_open_incident():
    trigger = submit_at("ctx-cpu-003", "ctx-service-c", "HIGH", "2026-12-13T10:10:00Z")
    late = submit_at("ctx-dep-003", "ctx-service-c", "INFO", "2026-12-13T10:02:00Z", "DEPLOYMENT_COMPLETED", "deployment")
    assert late["incident_id"] == trigger["incident_id"]


def test_lower_severity_events_after_incident_start_stay_unlinked():
    submit_at("ctx-cpu-004", "ctx-service-d", "HIGH", "2026-12-13T10:10:00Z")
    after = submit_at("ctx-info-004", "ctx-service-d", "INFO", "2026-12-13T10:20:00Z", "HEARTBEAT", "monitoring")
    assert after["incident_id"] is None


def test_context_is_attached_when_incident_is_reopened():
    first = submit_at("ctx-cpu-005", "ctx-service-e", "HIGH", "2026-12-13T09:00:00Z")
    incident_id = first["incident_id"]
    assert client.post(f"/api/v1/incidents/{incident_id}/resolve", json={"reason": "Fixed"}).status_code == 200
    submit_at("ctx-dep-005", "ctx-service-e", "INFO", "2026-12-13T11:55:00Z", "DEPLOYMENT_COMPLETED", "deployment")
    again = submit_at("ctx-cpu-005b", "ctx-service-e", "HIGH", "2026-12-13T12:00:00Z")
    assert again["incident_id"] == incident_id
    assert client.get(f"/api/v1/incidents/{incident_id}").json()["status"] == "REOPENED"
    assert event_incident_id("ctx-dep-005") == incident_id


def test_analysis_request_contains_context_events_and_accepts_their_evidence(monkeypatch):
    submit_at("ctx-dep-006", "ctx-service-f", "INFO", "2026-12-13T10:00:00Z", "DEPLOYMENT_COMPLETED", "deployment")
    trigger = submit_at("ctx-cpu-006", "ctx-service-f", "HIGH", "2026-12-13T10:10:00Z")
    incident_id = trigger["incident_id"]
    report = {
        "incident_id": incident_id,
        "summary": "Deployment preceded the incident",
        "probable_causes": [{"cause": "Recent deployment", "confidence": 0.8,
                             "evidence_event_ids": ["ctx-dep-006", "ctx-cpu-006"]}],
        "recommendations": [{"action": "Review the deployment", "reason": "Advisory", "risk": "LOW"}],
        "limitations": [],
        "generated_at": "2026-12-13T10:11:00Z",
    }
    requests = []

    def handler(request):
        requests.append(json.loads(request.read()))
        return httpx.Response(200, json=report)

    ai_client = make_ai_client(handler, monkeypatch)
    analysis = client.post(f"/api/v1/incidents/{incident_id}/analyze")
    asyncio.run(ai_client.aclose())
    assert analysis.status_code == 200
    sent_ids = {event["event_id"] for event in requests[0]["events"]}
    assert sent_ids == {"ctx-dep-006", "ctx-cpu-006"}
    assert requests[0]["time_window"]["start"] == "2026-12-13T10:00:00Z"
