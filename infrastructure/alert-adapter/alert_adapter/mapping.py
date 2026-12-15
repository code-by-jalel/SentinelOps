"""Alertmanager alert -> platform Event (schema 1.0, shared/schemas/event.schema.json).

The Prometheus rules (infrastructure/monitoring/alert_rules.yml) carry labels
`event_type`, `severity`, `service` and annotation `value`; this module only translates
them and refuses to build anything the schema would reject.

event_type names are the ones ai-engine knows (ai-engine/app/correlation.py):
CPU_SPIKE, MEMORY_HIGH, LATENCY_SPIKE, HTTP_ERROR_RATE, SERVICE_DOWN. DB_CONNECTIONS_HIGH
and CONTAINER_RESTART are not (yet) in the AI rules: the AI shows them as unclassified evidence.
"""
import uuid

from common.events import KNOWN_SERVICES, InvalidEvent, build_event, parse_ts

MONITORING_TYPES = {"CPU_SPIKE", "MEMORY_HIGH", "LATENCY_SPIKE", "HTTP_ERROR_RATE", "SERVICE_DOWN",
                    "CONTAINER_RESTART", "DB_CONNECTIONS_HIGH"}

# stable namespace: the same alert always gets the same event_id, so a webhook that
# Alertmanager re-delivers (or repeats) is a harmless duplicate (409) for the backend
_NS = uuid.UUID("6f1c2d9e-7b53-4a55-9a0e-5a1e5ad0c0de")

_SEVERITIES = {"INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"}
_ALIASES = {"WARNING": "MEDIUM", "WARN": "MEDIUM", "ERROR": "HIGH", "PAGE": "HIGH"}


def normalise_severity(raw: str | None) -> str:
    sev = (raw or "").strip().upper()
    if sev in _SEVERITIES:
        return sev
    return _ALIASES.get(sev, "MEDIUM")


def _number(raw, name: str):
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise InvalidEvent(f"annotation {name!r} is not a number: {raw!r}")
    return int(value) if value.is_integer() else round(value, 1)


def build_attributes(event_type: str, labels: dict, annotations: dict) -> dict:
    value = annotations.get("value")
    attrs: dict = {"alertname": labels.get("alertname", "unknown")}
    container = annotations.get("container") or labels.get("service", "")
    if event_type == "CPU_SPIKE":
        attrs["cpu_usage"] = _number(value, "value")
    elif event_type == "MEMORY_HIGH":
        attrs["memory_usage"] = _number(value, "value")
    elif event_type == "LATENCY_SPIKE":
        attrs["p95_latency_ms"] = _number(value, "value")
    elif event_type == "HTTP_ERROR_RATE":
        attrs["error_rate_percent"] = _number(value, "value")
    elif event_type == "DB_CONNECTIONS_HIGH":
        attrs["active_connections"] = int(_number(annotations.get("active_connections"), "active_connections"))
        attrs["max_connections"] = int(_number(annotations.get("max_connections"), "max_connections"))
    elif event_type == "SERVICE_DOWN":
        attrs["container"] = container
    elif event_type == "CONTAINER_RESTART":
        attrs["container"] = container
        attrs["restart_count"] = int(_number(value, "value"))
    return attrs


def alert_to_event(alert: dict) -> dict | None:
    """Valid Event for a firing alert, None for resolved ones. Raises InvalidEvent if impossible."""
    if alert.get("status") != "firing":
        return None
    labels = alert.get("labels", {})
    annotations = alert.get("annotations", {})
    event_type = labels.get("event_type")
    if event_type not in MONITORING_TYPES:
        raise InvalidEvent(f"alert {labels.get('alertname')!r} has no usable event_type label: {event_type!r}")
    service = labels.get("service")
    if service not in KNOWN_SERVICES:
        raise InvalidEvent(f"alert {labels.get('alertname')!r} has unknown service label: {service!r}")
    fingerprint = alert.get("fingerprint") or f"{labels.get('alertname')}/{service}"
    return build_event(
        event_type=event_type, source="monitoring", service=service,
        severity=normalise_severity(labels.get("severity")),
        message=annotations.get("summary") or f"{labels.get('alertname')} firing on {service}",
        attributes=build_attributes(event_type, labels, annotations),
        timestamp=parse_ts(alert.get("startsAt")),
        event_id=str(uuid.uuid5(_NS, f"{fingerprint}|{alert.get('startsAt')}")),
    )
