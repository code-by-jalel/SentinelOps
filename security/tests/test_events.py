from security_monitor.events import build_security_event

def test_event_uses_canonical_contract():
    event = build_security_event("FAILED_LOGIN_BURST", "identity-service", "HIGH", "Repeated failures")
    assert event["source"] == "security"
    assert event["schema_version"] == "1.0"
    assert event["timestamp"].endswith("Z")
    assert event["attributes"] == {}
