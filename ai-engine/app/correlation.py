"""Bounded, explainable event correlation. No raw log interpretation."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from app.schemas import AnalysisRequest

SEVERITY = {"INFO": 0.0, "LOW": .05, "MEDIUM": .12, "HIGH": .20, "CRITICAL": .25}
MAX_EVENTS = 2000
MAX_EVIDENCE = 12
CORRELATION_SECONDS = 30 * 60


@dataclass(frozen=True)
class Event:
    id: str
    kind: str
    source: str
    severity: str
    time: datetime
    environment: str | None


@dataclass(frozen=True)
class Finding:
    code: str
    cause: str
    score: float
    evidence: tuple[Event, ...]
    action: str
    reason: str
    risk: str = "LOW"


# Only recognized canonical event types are exported to an optional remote model.
RULES = {
    "DATABASE_TIMEOUT": ("database", "Database connectivity or capacity problems may be causing request failures", "Inspect database health, connection pools and query latency", "Database timeouts indicate failed or slow requests"),
    "DATABASE_CONNECTION_ERROR": ("database", "Database connectivity or capacity problems may be causing request failures", "Inspect database health, connection pools and query latency", "Database connection errors indicate failed requests"),
    "CPU_SPIKE": ("cpu", "CPU saturation may be contributing to service degradation", "Inspect process CPU usage, load and request rates", "High CPU may be a symptom of another failure"),
    "MEMORY_SPIKE": ("memory", "Memory pressure may be contributing to service degradation", "Inspect memory consumption, allocation and container limits", "Memory pressure can reduce availability"),
    "MEMORY_HIGH": ("memory", "Memory pressure may be contributing to service degradation", "Inspect memory consumption, allocation and container limits", "Memory pressure can reduce availability"),
    "OUT_OF_MEMORY": ("memory", "Memory exhaustion may be causing service failures", "Inspect memory limits and out-of-memory events", "Memory exhaustion can terminate processes"),
    "OOM_KILLED": ("memory", "Memory exhaustion may be causing service failures", "Inspect memory limits and out-of-memory events", "Memory exhaustion can terminate processes"),
    "FAILED_LOGIN_BURST": ("authentication", "Repeated failed logins may indicate an attempted brute-force attack", "Review authentication audit records and verify rate limits", "Failed logins do not prove account compromise"),
    "BRUTE_FORCE": ("authentication", "Repeated failed logins may indicate an attempted brute-force attack", "Review authentication audit records and verify rate limits", "Failed logins do not prove account compromise"),
    "PRIVILEGE_ESCALATION": ("privilege", "An unexpected privilege change may indicate unauthorized access", "Verify the change against approved access requests and audit logs", "A privilege change may be legitimate or unauthorized"),
    "UNAUTHORIZED_PRIVILEGE_CHANGE": ("privilege", "An unexpected privilege change may indicate unauthorized access", "Verify the change against approved access requests and audit logs", "A privilege change may be legitimate or unauthorized"),
    "SUSPICIOUS_PRIVILEGE_CHANGE": ("privilege", "An unexpected privilege change may indicate unauthorized access", "Verify the change against approved access requests and audit logs", "A privilege change may be legitimate or unauthorized"),
    "UNEXPECTED_NETWORK_CONNECTION": ("network", "Unexpected network activity may indicate a security or connectivity issue", "Review network flow records and approved destinations", "Unexpected connections alone do not establish exfiltration"),
    "SUSPICIOUS_NETWORK_CONNECTION": ("network", "Unexpected network activity may indicate a security or connectivity issue", "Review network flow records and approved destinations", "Unexpected connections alone do not establish exfiltration"),
    "SERVICE_DOWN": ("availability", "Service unavailability requires further investigation", "Check health probes, process status and upstream dependencies", "Availability alerts identify symptoms, not necessarily root causes"),
    "HTTP_ERROR_RATE": ("availability", "Elevated HTTP errors may indicate service or dependency failure", "Inspect HTTP error codes and upstream dependencies", "HTTP errors may have several causes"),
    "LATENCY_SPIKE": ("availability", "Elevated latency may indicate service or dependency degradation", "Inspect request latency and dependency response times", "Latency alone does not identify the root cause"),
}
DEPLOYMENTS = {"DEPLOYMENT_COMPLETED", "DEPLOYMENT", "DEPLOYMENT_SUCCEEDED"}
OPERATIONAL = {"database", "cpu", "memory", "availability"}


def prepare(request: AnalysisRequest) -> tuple[list[Event], list[str]]:
    """Filter to the requested service/window, deduplicate, and sort chronologically."""
    seen: dict = {}
    events = []
    ignored = Counter()
    for raw in request.events:
        event_id = raw["event_id"]
        if event_id in seen:
            ignored["duplicate"] += 1
            continue
        seen[event_id] = raw
        when = datetime.fromisoformat(raw["timestamp"].replace("Z", "+00:00"))
        if raw["service"] != request.service:
            ignored["other-service"] += 1
            continue
        if not request.time_window.start <= when <= request.time_window.end:
            ignored["outside-window"] += 1
            continue
        events.append(Event(event_id, raw["event_type"], raw["source"], raw["severity"], when, raw.get("environment")))
    events.sort(key=lambda e: (e.time, e.id))
    limitations = [f"Excluded {count} {kind} event(s)." for kind, count in sorted(ignored.items())]
    return events, limitations


def compatible(a: Event, b: Event) -> bool:
    return not (a.environment and b.environment and a.environment != b.environment)


def correlated(a: Event, b: Event) -> bool:
    return compatible(a, b) and 0 < (b.time - a.time).total_seconds() <= CORRELATION_SECONDS


def score(base: float, evidence: list[Event], bonus: float = 0) -> float:
    """Heuristic ranking, not a calibrated probability; repeat contribution is capped."""
    return round(min(.95, base + max(SEVERITY[e.severity] for e in evidence)
                     + min(.10, .025 * (len(evidence) - 1)) + bonus), 3)


def investigate(events: list[Event]) -> list[Finding]:
    groups: dict[str, list[Event]] = {}
    for event in events:
        rule = RULES.get(event.kind)
        if rule and SEVERITY[event.severity] >= SEVERITY["MEDIUM"]:
            groups.setdefault(rule[0], []).append(event)
    findings = []
    for code, group in groups.items():
        # Use the strongest event and temporally/environment-compatible evidence only.
        anchor = max(group, key=lambda e: (SEVERITY[e.severity], e.time, e.id))
        related = [e for e in group if compatible(anchor, e) and abs((e.time - anchor.time).total_seconds()) <= CORRELATION_SECONDS]
        selected = sorted(related, key=lambda e: (-SEVERITY[e.severity], e.time, e.id))[:MAX_EVIDENCE]
        # An unspecified environment is not a license to merge explicitly different ones.
        known_environment = anchor.environment or next((e.environment for e in selected if e.environment), None)
        selected = [e for e in selected if not e.environment or e.environment == known_environment]
        _, cause, action, reason = RULES[anchor.kind]
        bonus = 0.0
        if code == "database":
            # A later CPU/latency symptom is corroboration, not proof of a retry storm.
            downstream = [e for k in ("cpu", "availability") for e in groups.get(k, [])
                          if e.severity in {"HIGH", "CRITICAL"} and correlated(anchor, e)
                          and (not e.environment or not known_environment or e.environment == known_environment)]
            if downstream:
                downstream.sort(key=lambda e: (-SEVERITY[e.severity], e.time, e.id))
                selected = selected[:MAX_EVIDENCE - 1] + [downstream[0]]
                bonus = .06
                reason += "; a later CPU or availability symptom is consistent with downstream degradation, but does not prove causality"
        findings.append(Finding(code, cause, score(.36 if code in {"database", "memory", "authentication", "privilege", "network"} else .26, selected, bonus), tuple(selected), action, reason))

    # A deployment is only a candidate when it precedes an operational symptom.
    # Keep the most recent qualifying deployment; never link security alerts to a deployment.
    deployments = [e for e in events if e.kind in DEPLOYMENTS]
    symptoms = [e for code, group in groups.items() if code in OPERATIONAL for e in group if e.severity in {"HIGH", "CRITICAL"}]
    for deployment in reversed(deployments):
        linked = [e for e in symptoms if correlated(deployment, e)]
        if linked:
            linked.sort(key=lambda e: (-SEVERITY[e.severity], e.time, e.id))
            known_environment = deployment.environment or next((e.environment for e in linked if e.environment), None)
            linked = [e for e in linked if not e.environment or e.environment == known_environment]
            evidence = [deployment] + linked[:MAX_EVIDENCE - 1]
            diverse = len({RULES[e.kind][0] for e in evidence if e.kind in RULES})
            findings.append(Finding("deployment", "A recent deployment may have introduced a regression; temporal association is not proof", score(.40 if diverse >= 2 else .18, evidence, .14 if diverse >= 2 else .02), tuple(evidence), "Compare the deployment diff and configuration with the last healthy version", "The deployment preceded operational symptoms within 30 minutes; verify before considering rollback"))
            break

    # Unknown severe events remain visible, but their type alone cannot establish a cause.
    unknown = [e for e in events if e.kind not in RULES and e.kind not in DEPLOYMENTS and e.severity in {"HIGH", "CRITICAL"}]
    if unknown:
        # Unknown event names provide no semantic basis for joining independent
        # alerts. Keep only events near the strongest anchor and never combine
        # two explicitly different environments.
        anchor = max(unknown, key=lambda e: (SEVERITY[e.severity], e.time, e.id))
        related = [e for e in unknown if compatible(anchor, e)
                   and abs((e.time - anchor.time).total_seconds()) <= CORRELATION_SECONDS]
        evidence = sorted(related, key=lambda e: (-SEVERITY[e.severity], e.time, e.id))[:MAX_EVIDENCE]
        known_environment = anchor.environment or next((e.environment for e in evidence if e.environment), None)
        evidence = [e for e in evidence if not e.environment or e.environment == known_environment]
        findings.append(Finding("unknown", "Unclassified severe events require investigation; no specific cause is established", score(.08, evidence), tuple(evidence), "Review the linked events and collect service health and dependency evidence", "The event types do not match a supported investigation rule"))
    return sorted(findings, key=lambda f: (-f.score, f.code))[:5]
