import os
import tempfile
import asyncio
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
    event = {**EVENT, "event_id": "test-event-valid-medium", "severity": "MEDIUM"}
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

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return report

    monkeypatch.setattr(routes.httpx, "post", lambda *args, **kwargs: FakeResponse())
    analysis = client.post(f"/api/v1/incidents/{incident_id}/analyze")
    assert analysis.status_code == 200
    assert analysis.json()["summary"] == report["summary"]
    detail = client.get(f"/api/v1/incidents/{incident_id}").json()
    assert detail["status"] == "REOPENED"
    assert detail["report"]["summary"] == report["summary"]
