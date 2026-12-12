"""Reproducible offline, synthetic benchmark; run from repository root.
PYTHONPATH=ai-engine python ai-engine/benchmarks/benchmark.py
"""
import json
import math
import os
import platform
import statistics
import time
from datetime import datetime, timedelta, timezone
from importlib.metadata import version

from fastapi.testclient import TestClient

from app.analyzer import build_report
from app.main import app
from app.schemas import AnalysisRequest

BASE = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)


def event(kind, seconds=0, severity="HIGH", i=0, service="payment-service"):
    return {"event_id": f"{kind}-{seconds}-{i}", "schema_version": "1.0", "source": "deployment" if kind.startswith("DEPLOYMENT") else "monitoring", "event_type": kind, "service": service, "severity": severity, "timestamp": (BASE + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z"), "message": "Synthetic benchmark event"}


def request(events):
    return {"incident_id": "BENCH-1", "service": "payment-service", "events": events, "time_window": {"start": "2026-12-06T09:00:00Z", "end": "2026-12-06T11:00:00Z"}}


def stats(samples):
    return {"runs": len(samples), "mean_ms": round(statistics.mean(samples), 3), "p50_ms": round(statistics.median(samples), 3), "p95_ms": round(sorted(samples)[math.ceil(.95 * len(samples)) - 1], 3), "max_ms": round(max(samples), 3)}


def main():
    os.environ["AI_PROVIDER"] = "local"
    scenarios = [
        ("deployment + database + CPU", [event("DEPLOYMENT_COMPLETED", -60, "INFO"), event("DATABASE_TIMEOUT", 10, "CRITICAL"), event("CPU_SPIKE", 20)], "deployment"),
        ("database + later CPU", [event("DATABASE_TIMEOUT", 0, "CRITICAL"), event("CPU_SPIKE", 10)], "database"),
        ("CPU", [event("CPU_SPIKE")], "cpu"),
        ("OOM", [event("OOM_KILLED", severity="CRITICAL")], "memory"),
        ("failed login burst", [event("FAILED_LOGIN_BURST")], "authentication"),
        ("privilege", [event("PRIVILEGE_ESCALATION")], "privilege"),
        ("network", [event("UNEXPECTED_NETWORK_CONNECTION")], "network"),
        ("availability", [event("SERVICE_DOWN")], "availability"),
        ("unknown", [event("UNCLASSIFIED_ALERT")], "unknown"),
        ("deployment only", [event("DEPLOYMENT_COMPLETED", severity="INFO")], None),
        ("empty", [], None),
        ("deployment after symptom", [event("CPU_SPIKE"), event("DEPLOYMENT_COMPLETED", 30, "INFO")], "cpu"),
        ("weak deployment evidence", [event("DEPLOYMENT_COMPLETED", -60, "INFO"), event("DATABASE_TIMEOUT", 1, "CRITICAL")], "database"),
        ("cross-service deployment", [event("DEPLOYMENT_COMPLETED", -60, "INFO", service="unrelated"), event("CPU_SPIKE")], "cpu"),
    ]
    cases = []
    latency = []
    with TestClient(app) as client:
        for name, events, expected in scenarios:
            raw = request(events)
            _, findings = build_report(AnalysisRequest.model_validate(raw))
            actual = findings[0].code if findings else None
            response = client.post("/api/v1/analyze", json=raw)
            response.raise_for_status()
            data = response.json()
            valid = all(set(c["evidence_event_ids"]) <= {e["event_id"] for e in events} for c in data["probable_causes"])
            cases.append({"scenario": name, "expected": expected, "actual": actual, "match": expected == actual, "evidence_valid": valid})
        for n in (10, 100, 500, 2000):
            raw = request([event("CPU_SPIKE" if i % 3 else "DATABASE_TIMEOUT", i % 120, i=i) for i in range(n)])
            parsed = AnalysisRequest.model_validate(raw)
            for _ in range(3):
                client.post("/api/v1/analyze", json=raw).raise_for_status()
            a, b = [], []
            for _ in range(25):
                t = time.perf_counter()
                build_report(parsed)
                a.append((time.perf_counter() - t) * 1000)
                t = time.perf_counter()
                client.post("/api/v1/analyze", json=raw).raise_for_status()
                b.append((time.perf_counter() - t) * 1000)
            latency.append({"events": n, "local_analyzer": stats(a), "in_process_http_api": stats(b)})
    return {"environment": {"python": platform.python_version(), "platform": platform.platform(), "dependencies": {p: version(p) for p in ("fastapi", "pydantic", "jsonschema", "httpx", "pytest")}}, "mode": "local synthetic sequential, no network or Docker", "scenario_count": len(cases), "top1_matches": sum(c["match"] for c in cases), "valid_evidence_cases": sum(c["evidence_valid"] for c in cases), "scenarios": cases, "latency": latency}


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
