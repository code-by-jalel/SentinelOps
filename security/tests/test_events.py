from security_monitor.events import build_security_event
from security_monitor.detectors import SecurityDetectors
from datetime import datetime, timedelta, timezone

def test_event_uses_canonical_contract():
    event = build_security_event("FAILED_LOGIN_BURST", "identity-service", "HIGH", "Repeated failures")
    assert event["source"] == "security"
    assert event["schema_version"] == "1.0"
    assert event["timestamp"].endswith("Z")
    assert event["attributes"] == {}


def test_failed_login_detector_is_thresholded_bounded_and_does_not_emit_username():
    detector = SecurityDetectors(failed_login_threshold=3, failed_login_window_seconds=30)
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    for offset in range(2):
        assert detector.record_failed_login(service="identity-service", username="alice", source_ip="192.0.2.10", timestamp=now + timedelta(seconds=offset)) is None
    event = detector.record_failed_login(service="identity-service", username="alice", source_ip="192.0.2.10", timestamp=now + timedelta(seconds=2))
    assert event["event_type"] == "FAILED_LOGIN_BURST"
    assert event["severity"] == "HIGH"
    assert event["attributes"]["attempts"] == 3
    assert "alice" not in str(event)
    assert detector.record_failed_login(service="identity-service", username="alice", source_ip="192.0.2.10", timestamp=now + timedelta(seconds=3)) is None


def test_failed_login_detector_expires_old_attempts():
    detector = SecurityDetectors(failed_login_threshold=2, failed_login_window_seconds=10)
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    detector.record_failed_login(service="identity-service", username="alice", source_ip="192.0.2.10", timestamp=now)
    assert detector.record_failed_login(service="identity-service", username="alice", source_ip="192.0.2.10", timestamp=now + timedelta(seconds=11)) is None


def test_privilege_change_detector_only_alerts_unauthorized_changes():
    detector = SecurityDetectors()
    assert detector.detect_privilege_change(service="identity-service", actor="admin", action="grant", target_role="operator", authorized=True) is None
    event = detector.detect_privilege_change(service="identity-service", actor="admin", action="grant", target_role="operator", authorized=False)
    assert event["event_type"] == "UNAUTHORIZED_PRIVILEGE_CHANGE"
    assert event["severity"] == "CRITICAL"
    assert "admin" not in str(event)


def test_connection_detector_allows_configured_endpoint_and_reports_unknown_endpoint():
    detector = SecurityDetectors(expected_connections={("192.0.2.20", 443)})
    assert detector.detect_connection(service="api-service", remote_address="192.0.2.20", remote_port=443, protocol="TCP") is None
    event = detector.detect_connection(service="api-service", remote_address="192.0.2.21", remote_port=443, protocol="TCP")
    assert event["event_type"] == "UNEXPECTED_NETWORK_CONNECTION"
    assert event["attributes"] == {"remote_address": "192.0.2.21", "remote_port": 443, "protocol": "tcp"}


def test_detectors_reject_invalid_input():
    detector = SecurityDetectors()
    try:
        detector.detect_connection(service="api-service", remote_address="not-an-ip", remote_port=443, protocol="tcp")
    except ValueError:
        pass
    else:
        raise AssertionError("invalid IP should be rejected")


def test_emitted_event_types_match_the_shared_contract():
    """The AI engine tests the same file; renaming a type here must update shared/event-types.json."""
    import json
    from pathlib import Path

    contract = json.loads((Path(__file__).resolve().parents[2] / "shared" / "event-types.json").read_text(encoding="utf-8"))
    detectors = SecurityDetectors(failed_login_threshold=1, expected_connections=set())
    emitted = {
        detectors.record_failed_login(service="identity-service", username="a", source_ip="192.0.2.10")["event_type"],
        detectors.detect_privilege_change(service="identity-service", actor="x", action="grant", target_role="r", authorized=False)["event_type"],
        detectors.detect_connection(service="api-service", remote_address="192.0.2.21", remote_port=443, protocol="tcp")["event_type"],
    }
    assert emitted == set(contract["security"])
