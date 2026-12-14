#!/usr/bin/env python3
"""Send realistic incident scenarios to the backend (simulated producers).

Use it for demos and for the end-to-end CI check while no real monitoring
pipeline exists. Every run creates fresh event IDs and current timestamps, so it
can be repeated (the sample script sends one fixed event and gets 409 the
second time).

    python scripts/demo_scenarios.py faulty-deployment --analyze
    python scripts/demo_scenarios.py database-outage --analyze --service checkout-service
    python scripts/demo_scenarios.py brute-force --analyze
    python scripts/demo_scenarios.py faulty-deployment --analyze --expect deployment   # exit 1 if wrong

Scenarios
  faulty-deployment  deployment, then CPU spike, database timeouts and latency on one service
  database-outage    database errors and HTTP errors with NO deployment (must not blame one)
  brute-force        five failed logins fed through the real security detectors

If the service already has an open incident the events join it. Use --service
with a new name to start a fresh incident.
"""
import argparse
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "security" / "src"))  # reuse the real security detectors


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def make_event(event_type, source, service, severity, message, at, attributes=None):
    return {
        "event_id": f"EVT-{uuid.uuid4().hex[:10].upper()}",
        "schema_version": "1.0",
        "source": source,
        "event_type": event_type,
        "service": service,
        "severity": severity,
        "timestamp": iso(at),
        "message": message,
        "attributes": attributes or {},
    }


def faulty_deployment(service):
    now = datetime.now(timezone.utc)
    return [
        make_event("DEPLOYMENT_COMPLETED", "deployment", service, "INFO", "Version 2.0.0 deployed", now - timedelta(minutes=5),
                   {"version": "2.0.0", "previous_version": "1.9.3"}),
        make_event("CPU_SPIKE", "monitoring", service, "HIGH", "CPU usage reached 95%", now - timedelta(minutes=4),
                   {"cpu_usage": 95, "memory_usage": 80}),
        make_event("DATABASE_TIMEOUT", "application", service, "CRITICAL", "20 database requests timed out", now - timedelta(minutes=3),
                   {"timeout_ms": 3000, "count": 20}),
        make_event("LATENCY_SPIKE", "monitoring", service, "HIGH", "p95 latency reached 4.5 s", now - timedelta(minutes=2),
                   {"p95_ms": 4500}),
    ]


def database_outage(service):
    now = datetime.now(timezone.utc)
    return [
        make_event("DATABASE_CONNECTION_ERROR", "application", service, "CRITICAL", "Cannot connect to the database", now - timedelta(minutes=3),
                   {"error": "connection refused"}),
        make_event("DATABASE_CONNECTION_ERROR", "application", service, "CRITICAL", "Cannot connect to the database", now - timedelta(minutes=2)),
        make_event("HTTP_ERROR_RATE", "monitoring", service, "HIGH", "HTTP 5xx rate reached 62%", now - timedelta(minutes=1),
                   {"error_rate_percent": 62}),
    ]


def brute_force(service):
    from security_monitor.detectors import SecurityDetectors  # noqa: E402

    detector = SecurityDetectors(failed_login_threshold=5, failed_login_window_seconds=60)
    start = datetime.now(timezone.utc) - timedelta(seconds=30)
    alert = None
    for attempt in range(5):
        alert = detector.record_failed_login(
            service=service, username="demo-account", source_ip="192.0.2.10", timestamp=start + timedelta(seconds=attempt * 3)
        ) or alert
    if alert is None:
        raise SystemExit("the security detector produced no alert")
    return [alert]


SCENARIOS = {
    "faulty-deployment": (faulty_deployment, "payment-service"),
    "database-outage": (database_outage, "checkout-service"),
    "brute-force": (brute_force, "identity-service"),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--backend", default=os.getenv("BACKEND_URL", "http://localhost:8000"))
    parser.add_argument("--service", help="service name (default depends on the scenario)")
    parser.add_argument("--delay", type=float, default=0.0, help="seconds to wait between events (nice for live demos)")
    parser.add_argument("--analyze", action="store_true", help="request the AI analysis afterwards and print the ranking")
    parser.add_argument("--expect", metavar="TEXT", help="with --analyze: exit 1 unless the top cause contains TEXT (case-insensitive)")
    args = parser.parse_args()

    build, default_service = SCENARIOS[args.scenario]
    service = args.service or default_service
    base = args.backend.rstrip("/") + "/api/v1"
    incident_id = None
    with httpx.Client(timeout=15.0) as client:
        for index, event in enumerate(build(service)):
            if index and args.delay:
                time.sleep(args.delay)
            response = client.post(f"{base}/events", json=event)
            body = response.json()
            print(f"{response.status_code} {event['event_type']:<30} {event['severity']:<8} incident={body.get('incident_id')}")
            if response.status_code != 202:
                print(body)
                return 1
            incident_id = body.get("incident_id") or incident_id
        if not incident_id:
            print("No incident was created (the scenario needs at least one HIGH or CRITICAL event).")
            return 1
        print(f"incident: {incident_id}")
        if not args.analyze:
            return 0
        response = client.post(f"{base}/incidents/{incident_id}/analyze")
        if response.status_code != 200:
            print(f"analysis failed: {response.status_code} {response.text}")
            return 1
        causes = response.json()["probable_causes"]
        for rank, cause in enumerate(causes, 1):
            print(f"  {rank}. {cause['confidence']:.2f}  {cause['cause']}  evidence={cause['evidence_event_ids']}")
        if args.expect and args.expect.lower() not in causes[0]["cause"].lower():
            print(f"FAIL: top cause does not mention {args.expect!r}")
            return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except httpx.ConnectError:
        print("Cannot reach the backend. Start the stack first (docker compose up --build) or pass --backend URL.")
        sys.exit(2)
