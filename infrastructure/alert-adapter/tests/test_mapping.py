import copy
import json
import pathlib

import pytest
import yaml

from alert_adapter.mapping import alert_to_event, normalise_severity
from common.events import InvalidEvent, parse_ts
from testsupport.contract import assert_valid_event

HERE = pathlib.Path(__file__).parent
RULES_FILE = HERE.parent.parent / "monitoring" / "alert_rules.yml"


def alert(event_type="CPU_SPIKE", service="payment-service", value="95.3", **extra_annotations):
    return {
        "status": "firing",
        "labels": {"alertname": "X", "event_type": event_type, "service": service, "severity": "HIGH"},
        "annotations": {"summary": "something is wrong", "value": value, **extra_annotations},
        "startsAt": "2026-12-10T10:00:40.5Z",
        "fingerprint": "abc123",
    }


def test_sample_alertmanager_payload_becomes_valid_event():
    payload = json.loads((HERE / "fixtures" / "alertmanager_cpu_spike.json").read_text())
    event = alert_to_event(payload["alerts"][0])
    assert_valid_event(event)
    assert event["event_type"] == "CPU_SPIKE"
    assert event["source"] == "monitoring"
    assert event["service"] == "payment-service"
    assert event["severity"] == "HIGH"
    assert event["message"] == "CPU above 90% on payment-service"
    assert event["attributes"]["cpu_usage"] == 95.3
    # "when it happened" = startsAt, normalised to whole-second UTC
    assert event["timestamp"] == "2026-12-10T10:00:40Z"


@pytest.mark.parametrize(
    "event_type, extra, key, expected",
    [
        ("CPU_SPIKE", {}, "cpu_usage", 95.3),
        ("MEMORY_HIGH", {}, "memory_usage", 95.3),
        ("LATENCY_SPIKE", {}, "p95_latency_ms", 95.3),
        ("HTTP_ERROR_RATE", {}, "error_rate_percent", 95.3),
        ("DB_CONNECTIONS_HIGH", {"active_connections": "27", "max_connections": "30"}, "active_connections", 27),
        ("SERVICE_DOWN", {"container": "demo-db"}, "container", "demo-db"),
        ("CONTAINER_RESTART", {"container": "payment-service"}, "container", "payment-service"),
    ],
)
def test_every_monitoring_event_type_is_valid(event_type, extra, key, expected):
    event = alert_to_event(alert(event_type, **extra))
    assert_valid_event(event)
    assert event["attributes"][key] == expected


def test_restart_count_comes_from_value():
    event = alert_to_event(alert("CONTAINER_RESTART", value="3", container="payment-service"))
    assert event["attributes"]["restart_count"] == 3
    assert_valid_event(event)


def test_resolved_alerts_are_ignored():
    resolved = alert()
    resolved["status"] = "resolved"
    assert alert_to_event(resolved) is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda a: a["labels"].update(service="billing-service"),   # unknown service
        lambda a: a["labels"].pop("service"),
        lambda a: a["labels"].update(event_type="NOT_A_TYPE"),
        lambda a: a["labels"].pop("event_type"),
        lambda a: a["labels"].update(event_type="FAILED_LOGIN_BURST"),  # not a monitoring type
        lambda a: a["labels"].update(event_type="DATABASE_TIMEOUT"),    # belongs to the log-adapter
        lambda a: a["annotations"].update(value="NaN-ish"),
        lambda a: a["annotations"].pop("value"),
    ],
)
def test_broken_alerts_are_refused_not_sent(mutate):
    broken = copy.deepcopy(alert())
    mutate(broken)
    with pytest.raises(InvalidEvent):
        alert_to_event(broken)


def test_same_alert_same_event_id_new_incident_new_id():
    a = alert()
    again = alert_to_event(copy.deepcopy(a))["event_id"]
    assert alert_to_event(a)["event_id"] == again  # webhook retries are idempotent
    later = copy.deepcopy(a)
    later["startsAt"] = "2026-12-10T11:00:00Z"
    assert alert_to_event(later)["event_id"] != again


def test_nanosecond_and_zero_timestamps():
    assert parse_ts("2026-12-10T10:00:40.123456789Z").second == 40
    assert parse_ts("2026-12-10T10:00:40+02:00").hour == 8
    assert parse_ts("0001-01-01T00:00:00Z").year >= 2026  # "unset" falls back to now


@pytest.mark.parametrize("raw, expected", [("HIGH", "HIGH"), ("critical", "CRITICAL"), ("warning", "MEDIUM"),
                                           ("info", "INFO"), (None, "MEDIUM"), ("weird", "MEDIUM")])
def test_severity_normalisation(raw, expected):
    assert normalise_severity(raw) == expected


def test_every_prometheus_rule_can_be_converted():
    """Guards against drift between alert_rules.yml and the adapter."""
    rules = yaml.safe_load(RULES_FILE.read_text())["groups"][0]["rules"]
    assert len(rules) >= 5
    for rule in rules:
        labels = {**rule["labels"], "alertname": rule["alert"], "service": "payment-service"}
        annotations = {}
        for key, tmpl in rule["annotations"].items():
            # pretend Prometheus rendered the templates
            annotations[key] = {"value": "42", "active_connections": "27"}.get(key, tmpl)
            if "{{" in str(annotations[key]):
                annotations[key] = "payment-service"
        event = alert_to_event({"status": "firing", "labels": labels, "annotations": annotations,
                                "startsAt": "2026-12-10T10:00:00Z", "fingerprint": rule["alert"]})
        assert_valid_event(event)


def test_webhook_endpoint_sends_valid_events(monkeypatch):
    from fastapi.testclient import TestClient

    from alert_adapter import main
    from common import backend_client

    sent = []
    monkeypatch.setattr(backend_client, "post_event", lambda e, retries=4: sent.append(e) or True)
    payload = json.loads((HERE / "fixtures" / "alertmanager_cpu_spike.json").read_text())
    resolved = copy.deepcopy(payload["alerts"][0])
    resolved["status"] = "resolved"
    bad = copy.deepcopy(payload["alerts"][0])
    bad["labels"]["service"] = "nope"
    payload["alerts"] += [resolved, bad]

    with TestClient(main.app) as client:
        r = client.post("/alertmanager", json=payload)
        assert r.status_code == 200
        assert r.json() == {"accepted": 1, "skipped": 1, "invalid": 1}
        assert client.get("/health").json()["status"] == "ok"
    assert len(sent) == 1
    assert_valid_event(sent[0])
