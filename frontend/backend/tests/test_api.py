import os
import tempfile

db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = "sqlite:///" + db.name
from app.core.database import Base, engine
from app.models import records  # noqa: F401
Base.metadata.create_all(engine)
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
EVENT = {"event_id":"test-event-001","schema_version":"1.0","source":"monitoring","event_type":"CPU_SPIKE","service":"payment-service","severity":"HIGH","timestamp":"2026-12-06T10:00:00Z","message":"CPU usage reached 95%","attributes":{"cpu_usage":95}}

def test_health():
    assert client.get("/api/v1/health").json()["status"] == "ok"

def test_event_accept_duplicate_and_incident():
    first = client.post("/api/v1/events", json=EVENT)
    assert first.status_code == 202
    assert client.post("/api/v1/events", json=EVENT).status_code == 409
    assert client.get("/api/v1/incidents").json()["count"] >= 1

def test_invalid_event_rejected():
    response = client.post("/api/v1/events", json={"event_id":"bad"})
    assert response.status_code == 422
