from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
REQUEST = {"incident_id":"INC-1","service":"payment-service","events":[{"event_id":"EVT-1","schema_version":"1.0","source":"monitoring","event_type":"CPU_SPIKE","service":"payment-service","severity":"HIGH","timestamp":"2026-12-06T10:00:00Z","message":"CPU high","attributes":{}}],"time_window":{"start":"2026-12-06T10:00:00Z","end":"2026-12-06T10:05:00Z"}}

def test_health():
    assert client.get("/health").json()["status"] == "ok"

def test_analysis_is_valid_and_evidence_linked():
    response = client.post("/api/v1/analyze", json=REQUEST)
    assert response.status_code == 200
    report = response.json()
    assert report["incident_id"] == "INC-1"
    assert report["probable_causes"][0]["evidence_event_ids"] == ["EVT-1"]

def test_invalid_request_rejected():
    assert client.post("/api/v1/analyze", json={"incident_id":"bad"}).status_code == 422
