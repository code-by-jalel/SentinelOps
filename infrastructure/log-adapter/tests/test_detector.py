from datetime import datetime, timezone

import pytest

from log_adapter.detector import Detector, default_rules
from testsupport.contract import assert_valid_event

T0 = 1_800_000_000.0


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


def rec(clock, msg, service="payment-service", level="WARNING", **extra):
    ts = datetime.fromtimestamp(clock.t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"ts": ts, "level": level, "service": service, "msg": msg, **extra}


@pytest.fixture
def setup():
    clock = Clock()
    emitted = []
    det = Detector(rules=default_rules(), emit=emitted.append, emit_delay=5, cooldown_s=60, clock=clock)
    return clock, det, emitted


def feed_timeouts(clock, det, n):
    for _ in range(n):
        det.ingest([rec(clock, "Database timeout"), rec(clock, "Retrying request")])


def test_below_threshold_emits_nothing(setup):
    clock, det, emitted = setup
    feed_timeouts(clock, det, 4)
    for _ in range(20):
        clock.t += 1
        det.evaluate()
    assert emitted == []


def test_threshold_then_delay_emits_one_valid_event_with_correct_count(setup):
    clock, det, emitted = setup
    feed_timeouts(clock, det, 20)  # the "20 timeouts in 30s" example of the contract
    for _ in range(10):
        clock.t += 1
        det.evaluate()
    assert len(emitted) == 1
    event = emitted[0]
    assert_valid_event(event)
    assert event["event_type"] == "DATABASE_TIMEOUT"
    assert event["source"] == "application"
    assert event["service"] == "payment-service"
    assert event["attributes"]["timeout_count"] == 20
    assert event["attributes"]["window_seconds"] == 30
    assert event["message"] == "20 database timeouts in 30s"
    logs = event["attributes"]["sample_logs"]
    assert 1 <= len(logs) <= 10
    assert any("Database timeout" in line for line in logs)
    assert any("Retrying request" in line for line in logs)
    assert logs[0].startswith("[") and "payment-service:" in logs[0]


def test_one_failure_one_event_then_quiet_during_cooldown(setup):
    clock, det, emitted = setup
    for _ in range(50):  # 50 seconds of continuous timeouts
        feed_timeouts(clock, det, 3)
        clock.t += 1
        det.evaluate()
    assert len(emitted) == 1  # not dozens
    for _ in range(60):  # failure still ongoing after the cooldown -> one more event
        feed_timeouts(clock, det, 3)
        clock.t += 1
        det.evaluate()
    assert len(emitted) == 2


def test_old_lines_fall_out_of_the_window(setup):
    clock, det, emitted = setup
    feed_timeouts(clock, det, 4)
    clock.t += 31
    feed_timeouts(clock, det, 4)  # 4 old ones expired + 4 new = never 5 at once
    for _ in range(10):
        clock.t += 1
        det.evaluate()
    assert emitted == []


def test_connection_failures_become_log_error_pattern(setup):
    clock, det, emitted = setup
    for _ in range(4):
        det.ingest([rec(clock, "Database connection failed", level="ERROR")])
    for _ in range(6):
        clock.t += 1
        det.evaluate()
    assert len(emitted) == 1
    event = emitted[0]
    assert_valid_event(event)
    assert event["event_type"] == "DATABASE_CONNECTION_ERROR"
    assert event["attributes"]["pattern"] == "database connection failed"
    assert event["attributes"]["count"] == 4


def test_upstream_rule_only_applies_to_user_service(setup):
    clock, det, emitted = setup
    for _ in range(6):
        det.ingest([rec(clock, "payment-service request failed", service="payment-service", level="ERROR")])
    for _ in range(8):
        clock.t += 1
        det.evaluate()
    assert emitted == []
    for _ in range(6):
        det.ingest([rec(clock, "payment-service request failed", service="user-service", level="ERROR")])
    for _ in range(8):
        clock.t += 1
        det.evaluate()
    assert [e["service"] for e in emitted] == ["user-service"]
    assert emitted[0]["event_type"] == "UPSTREAM_REQUEST_FAILURE"


def test_normal_traffic_logs_never_trigger(setup):
    clock, det, emitted = setup
    for _ in range(300):
        det.ingest([rec(clock, "request", level="INFO", event="http.request", status=200)])
        det.ingest([rec(clock, "payment stored", level="INFO")])
        clock.t += 0.1
        det.evaluate()
    assert emitted == []


@pytest.mark.parametrize("junk", [None, 5, "text", [], {}, {"service": "payment-service"},
                                  {"msg": "Database timeout"}, {"service": 1, "msg": 2},
                                  {"ts": "garbage", "service": "payment-service", "msg": "Database timeout"}])
def test_malformed_records_never_crash(setup, junk):
    clock, det, emitted = setup
    det.ingest([junk])
    det.evaluate()


def test_log_endpoint_accepts_fluent_bit_batches(monkeypatch):
    from fastapi.testclient import TestClient

    from common import backend_client
    from log_adapter import main

    seen = []
    monkeypatch.setattr(main.detector, "ingest", lambda records: seen.extend(records) or len(records))
    with TestClient(main.app) as client:
        r = client.post("/logs", json=[{"service": "payment-service", "msg": "Database timeout"}] * 3)
        assert r.json() == {"received": 3, "relevant": 3}
        assert client.post("/logs", content=b"not json").json()["received"] == 0
    assert len(seen) == 3


def test_detected_event_is_logged_and_posted_to_the_backend(monkeypatch):
    """Regression: the whole emit path (detector -> main._emit -> backend client) with a valid event."""
    from common import backend_client
    from log_adapter import main

    sent = []
    monkeypatch.setattr(backend_client, "post_event", lambda e, retries=4: sent.append(e) or True)
    monkeypatch.setattr(main._pool, "submit", lambda fn, *a: fn(*a))  # run synchronously
    clock = Clock()
    det = Detector(rules=default_rules(), emit=main._emit, emit_delay=5, cooldown_s=60, clock=clock)
    feed_timeouts(clock, det, 10)
    for _ in range(8):
        clock.t += 1
        det.evaluate()
    assert len(sent) == 1
    assert_valid_event(sent[0])
    assert sent[0]["event_type"] == "DATABASE_TIMEOUT"
