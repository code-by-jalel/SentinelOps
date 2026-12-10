import os
import tempfile
import asyncio
import httpx

db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = "sqlite:///" + db.name
from app.core.database import Base, engine
from app.models import records  # noqa: F401
Base.metadata.create_all(engine)
from app.api import routes
from app.main import app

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

client = ASGITestClient()
EVENT = {"event_id":"test-event-001","schema_version":"1.0","source":"monitoring","event_type":"CPU_SPIKE","service":"payment-service","severity":"HIGH","timestamp":"2026-12-06T10:00:00Z","message":"CPU usage reached 95%","attributes":{"cpu_usage":95}}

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
    assert client.get("/api/v1/incidents").json()["count"] >= 1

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
