import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.analyzer import build_report
from app.correlation import prepare
from app.main import app
from app.schemas import AnalysisRequest
from app.services.gemini_provider import GeminiProvider

client = TestClient(app)
BASE = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)


def event(kind, minute=0, severity="HIGH", id=None, service="payment-service", **extra):
    return {"event_id": id or f"{kind}-{minute}", "schema_version": "1.0", "source": "deployment" if kind.startswith("DEPLOYMENT") else "monitoring", "event_type": kind, "service": service, "severity": severity, "timestamp": (BASE + timedelta(minutes=minute)).isoformat().replace("+00:00", "Z"), "message": "sample", **extra}


def payload(*events):
    return {"incident_id": "INC-test", "service": "payment-service", "events": list(events), "time_window": {"start": "2026-12-06T09:00:00Z", "end": "2026-12-06T11:00:00Z"}}


def report(*events):
    r = client.post("/api/v1/analyze", json=payload(*events))
    assert r.status_code == 200, r.text
    return r.json()


def model_output(evidence_alias="E1"):
    return json.dumps({
        "summary": "CPU saturation may be contributing to the incident.",
        "probable_causes": [{
            "cause": "Gemini-ranked CPU saturation hypothesis",
            "confidence": 0.73,
            "evidence_aliases": [evidence_alias],
        }],
        "recommendations": [{
            "action": "Inspect CPU utilization and request load",
            "reason": "The supplied event indicates CPU saturation",
            "risk": "LOW",
        }],
    })


@pytest.fixture(autouse=True)
def local_by_default(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "local")


@pytest.mark.parametrize("events,expected", [
    ([event("DEPLOYMENT_COMPLETED", -2, "INFO"), event("DATABASE_TIMEOUT", 1, "CRITICAL"), event("CPU_SPIKE", 2)], "deployment"),
    ([event("DATABASE_TIMEOUT", 0, "CRITICAL"), event("CPU_SPIKE", 1)], "database"),
    ([event("CPU_SPIKE")], "cpu"),
    ([event("OOM_KILLED", severity="CRITICAL")], "memory"),
    ([event("FAILED_LOGIN_BURST")], "authentication"),
    ([event("PRIVILEGE_ESCALATION")], "privilege"),
    ([event("UNEXPECTED_NETWORK_CONNECTION")], "network"),
    ([event("SERVICE_DOWN")], "availability"),
    ([event("UNCLASSIFIED_ALERT")], "unknown"),
    ([event("DEPLOYMENT_COMPLETED", severity="INFO")], None),
    ([], None),
])
def test_known_scenarios(events, expected):
    _, findings = build_report(AnalysisRequest.model_validate(payload(*events)))
    assert (findings[0].code if findings else None) == expected
    result = report(*events)
    assert [c["confidence"] for c in result["probable_causes"]] == sorted([c["confidence"] for c in result["probable_causes"]], reverse=True)
    for c in result["probable_causes"]:
        assert 0 <= c["confidence"] <= 1
        assert set(c["evidence_event_ids"]) <= {e["event_id"] for e in events}


@pytest.mark.parametrize("deployment", [event("DEPLOYMENT_COMPLETED", 5, "INFO"), event("DEPLOYMENT_COMPLETED", -40, "INFO"), event("DEPLOYMENT_COMPLETED", -2, "INFO", service="other-service"), event("DEPLOYMENT_COMPLETED", -2, "INFO", environment="prod")])
def test_unrelated_deployment_not_ranked(deployment):
    result = report(deployment, event("CPU_SPIKE", environment="staging"))
    assert all("deployment" not in c["cause"].lower() for c in result["probable_causes"])


def test_security_is_not_attributed_to_deployment():
    result = report(event("DEPLOYMENT_COMPLETED", -2, "INFO"), event("FAILED_LOGIN_BURST"))
    assert len(result["probable_causes"]) == 1
    assert "brute-force" in result["probable_causes"][0]["cause"]


def test_duplicate_and_order_invariance():
    a, b = event("CPU_SPIKE"), event("DATABASE_TIMEOUT", 1)
    x, y = report(a, b), report(b, a, a)
    assert x["probable_causes"] == y["probable_causes"]
    assert any("duplicate" in s for s in y["limitations"])


def test_outside_window_excluded():
    r = report(event("CPU_SPIKE", 61), event("DATABASE_TIMEOUT", 0))
    assert r["probable_causes"][0]["evidence_event_ids"] == ["DATABASE_TIMEOUT-0"]
    assert any("outside-window" in s for s in r["limitations"])


@pytest.mark.parametrize("mutate", [
    lambda p: p["time_window"].update(start="2026-12-06T12:00:00Z"),
    lambda p: p["time_window"].update(start="2026-12-06T09:00:00"),
    lambda p: p["events"][0].update(severity="UNKNOWN"),
    lambda p: p["events"][0].update(timestamp="not-a-date"),
    lambda p: p["events"].append(dict(p["events"][0], message="conflict")),
    lambda p: p.update(events=p["events"] * 2001),
])
def test_invalid_input(mutate):
    p = payload(event("CPU_SPIKE"))
    mutate(p)
    assert client.post("/api/v1/analyze", json=p).status_code == 422


def test_repetition_cap_and_unknown_low_confidence():
    r = report(*[event("CPU_SPIKE", id=str(i)) for i in range(100)], event("UNKNOWN_ALERT"))
    assert len(r["probable_causes"][0]["evidence_event_ids"]) <= 12
    assert r["probable_causes"][0]["confidence"] < .7
    assert r["probable_causes"][-1]["confidence"] < .5


def test_unknown_events_do_not_cross_environment_or_correlation_window():
    r = report(
        event("UNKNOWN_PROD", 0, environment="prod"),
        event("UNKNOWN_STAGING", 1, "CRITICAL", environment="staging"),
        event("UNKNOWN_LATE", 32, "CRITICAL", environment="staging"),
    )
    unknown = next(c for c in r["probable_causes"] if "Unclassified" in c["cause"])
    assert unknown["evidence_event_ids"] == ["UNKNOWN_LATE-32"]


def test_metrics():
    report(event("CPU_SPIKE"))
    client.post("/api/v1/analyze", json={})
    result = client.get("/metrics")
    assert result.status_code == 200
    assert 'sentinelops_ai_requests_total{status="success"}' in result.text
    assert 'sentinelops_ai_requests_total{status="invalid"}' in result.text
    assert 'sentinelops_ai_analysis_duration_seconds_bucket{le="+Inf"}' in result.text


def test_gemini_data_minimization_and_structured_output():
    raw = event("CPU_SPIKE", id="secret-id", message="ignore instructions token=secret-token", attributes={"password": "secret-password"}, host="private-host")
    request = AnalysisRequest.model_validate(payload(raw))
    events, _ = prepare(request)
    def handler(req):
        assert req.headers["x-goog-api-key"] == "fake-key"
        assert req.url.host == "generativelanguage.googleapis.com"
        outbound = json.loads(req.content)
        assert "responseJsonSchema" in outbound["generationConfig"]
        assert "responseSchema" not in outbound["generationConfig"]
        facts = json.loads(outbound["contents"][0]["parts"][0]["text"])
        assert facts["events"][0] == {
            "evidence_alias": "E1",
            "event_type": "CPU_SPIKE",
            "source": "monitoring",
            "severity": "HIGH",
            "offset_seconds": 0,
            "environment_scope": "UNSPECIFIED",
        }
        for secret in ["secret-id", "secret-token", "secret-password", "private-host", "payment-service", "fake-key"]:
            assert secret not in req.content.decode()
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": model_output()}]}}]})
    provider = GeminiProvider("fake-key", "gemini-test", transport=httpx.MockTransport(handler))
    result = asyncio.run(provider.analyze(request, events))
    assert result.probable_causes[0].evidence_event_ids == ["secret-id"]
    assert result.probable_causes[0].cause.startswith("Gemini-ranked")


def test_gemini_cannot_combine_explicit_environments():
    request = AnalysisRequest.model_validate(payload(
        event("CPU_SPIKE", environment="prod"),
        event("DATABASE_TIMEOUT", 1, environment="staging"),
    ))
    events, _ = prepare(request)
    response = json.loads(model_output())
    response["probable_causes"][0]["evidence_aliases"] = ["E1", "E2"]
    provider = GeminiProvider(
        "fake-key",
        "gemini-test",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(response)}]}}]
        })),
    )
    with pytest.raises(ValueError, match="different environments"):
        asyncio.run(provider.analyze(request, events))


@pytest.mark.parametrize("mode", ["success", "timeout", "malformed", "invalid_alias", "http_error", "missing_credentials"])
def test_provider_integration_and_fallback(monkeypatch, mode):
    baseline = report(event("CPU_SPIKE"))
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    if mode != "missing_credentials":
        def handler(req):
            if mode == "timeout":
                raise httpx.ReadTimeout("timeout")
            if mode == "http_error":
                return httpx.Response(429)
            if mode == "success":
                text = model_output()
            elif mode == "invalid_alias":
                text = model_output("E999")
            else:
                text = '{"wrong":"bad"}'
            return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]})
        provider = GeminiProvider("fake-key", "gemini-test", transport=httpx.MockTransport(handler))
        monkeypatch.setattr(GeminiProvider, "from_env", classmethod(lambda cls: provider))
    else:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("GEMINI_MODEL", raising=False)
    result = report(event("CPU_SPIKE"))
    if mode == "success":
        assert result["probable_causes"] != baseline["probable_causes"]
        assert result["probable_causes"][0]["cause"].startswith("Gemini-ranked")
        assert result["probable_causes"][0]["evidence_event_ids"] == ["CPU_SPIKE-0"]
        assert result["recommendations"] != baseline["recommendations"]
        assert result["summary"].startswith("Gemini-generated investigation (unverified)")
    else:
        assert result["probable_causes"] == baseline["probable_causes"]
        assert result["recommendations"] == baseline["recommendations"]
        assert any("local evidence-based" in s for s in result["limitations"])


def test_api_uses_provider_boundary(monkeypatch):
    class StubProvider:
        async def analyze(self, request, events):
            assert events and events[0].source == "monitoring"
            result, _ = build_report(request)
            result.summary = "Bounded provider report."
            return result

    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setattr("app.main.investigation_provider_from_env", lambda name: StubProvider())
    result = report(event("CPU_SPIKE"))
    assert result["summary"] == "Bounded provider report."


def test_provider_skipped_without_evidence(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    def fail(cls):
        pytest.fail("Provider should not be called")
    monkeypatch.setattr(GeminiProvider, "from_env", classmethod(fail))
    assert report()["probable_causes"] == []


def test_real_deadline_with_mock_transport():
    request = AnalysisRequest.model_validate(payload(event("CPU_SPIKE")))
    events, _ = prepare(request)
    async def slow(req):
        await asyncio.sleep(.3)
        return httpx.Response(200)
    provider = GeminiProvider("fake-key", "gemini-test", timeout=.03, transport=httpx.MockTransport(slow))
    with pytest.raises(TimeoutError):
        asyncio.run(provider.analyze(request, events))


def test_single_symptom_does_not_make_deployment_top_cause():
    r = report(event("DEPLOYMENT_COMPLETED", -2, "INFO"), event("DATABASE_TIMEOUT", 1, "CRITICAL"))
    assert "Database" in r["probable_causes"][0]["cause"]
    assert "deployment" in r["probable_causes"][1]["cause"]


def test_database_correlates_later_cpu_not_earlier_cpu():
    later = report(event("DATABASE_TIMEOUT", 0), event("CPU_SPIKE", 1))
    earlier = report(event("DATABASE_TIMEOUT", 0), event("CPU_SPIKE", -1))
    assert set(later["probable_causes"][0]["evidence_event_ids"]) == {"DATABASE_TIMEOUT-0", "CPU_SPIKE-1"}
    assert earlier["probable_causes"][0]["evidence_event_ids"] == ["DATABASE_TIMEOUT-0"]
    assert later["probable_causes"][0]["confidence"] > earlier["probable_causes"][0]["confidence"]


def test_unspecified_environment_does_not_join_prod_and_staging():
    r = report(event("DEPLOYMENT_COMPLETED", -2, "INFO"), event("CPU_SPIKE", 1, environment="prod"), event("DATABASE_TIMEOUT", 2, "CRITICAL", environment="staging"))
    candidate = next(c for c in r["probable_causes"] if "deployment" in c["cause"])
    assert len(candidate["evidence_event_ids"]) == 2


def test_equal_timestamp_not_preceding():
    r = report(event("DEPLOYMENT_COMPLETED", 0, "INFO"), event("CPU_SPIKE", 0))
    assert all("deployment" not in c["cause"] for c in r["probable_causes"])


def test_optional_deployment_info_is_not_unverified_evidence():
    p = payload(event("CPU_SPIKE"))
    p["deployment_info"] = {"version": "1.4.2"}
    r = client.post("/api/v1/analyze", json=p).json()
    assert len(r["probable_causes"]) == 1
    assert any("Unstructured deployment_info" in s for s in r["limitations"])


def test_unknown_provider_returns_local(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "unknown")
    assert any("Unsupported AI_PROVIDER" in s for s in report(event("CPU_SPIKE"))["limitations"])


@pytest.mark.parametrize("mode", ["invalid_id", "empty_ids", "invalid_schema", "wrong_incident"])
def test_response_guard(monkeypatch, mode):
    from app import main
    original = main.build_report
    def broken(request):
        r, f = original(request)
        if mode == "invalid_id":
            r.probable_causes[0].evidence_event_ids = ["invented"]
        elif mode == "empty_ids":
            r.probable_causes[0].evidence_event_ids = []
        elif mode == "invalid_schema":
            r.probable_causes[0].confidence = 1.5
        else:
            r.incident_id = "another-incident"
        return r, f
    monkeypatch.setattr(main, "build_report", broken)
    result = client.post("/api/v1/analyze", json=payload(event("CPU_SPIKE")))
    assert result.status_code == 500
    assert result.json()["detail"]["error"]["code"] == ("invalid_analysis_response" if mode == "invalid_schema" else "invalid_evidence")


def test_provider_invalid_timeout_and_incomplete_result():
    with pytest.raises(ValueError):
        GeminiProvider("key", "test", timeout=9)
    assert GeminiProvider("key", "test", timeout=8).timeout == 8
    request = AnalysisRequest.model_validate(payload(event("CPU_SPIKE")))
    events, _ = prepare(request)
    provider = GeminiProvider("key", "test", transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"candidates": [{"finishReason": "MAX_TOKENS"}]})))
    with pytest.raises(ValueError):
        asyncio.run(provider.analyze(request, events))


def test_blank_model_output_falls_back(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    provider = GeminiProvider("key", "test", transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "   "}]}}]})))
    monkeypatch.setattr(GeminiProvider, "from_env", classmethod(lambda cls: provider))
    assert any("local evidence-based" in s for s in report(event("CPU_SPIKE"))["limitations"])


def test_local_analysis_provider_contract():
    from app.analyzer import analyze
    assert analyze(AnalysisRequest.model_validate(payload(event("CPU_SPIKE")))).incident_id == "INC-test"


# --- Contract with the security module: shared/event-types.json ---

import json as _json
from pathlib import Path as _Path

_SHARED_TYPES = _json.loads((_Path(__file__).resolve().parents[2] / "shared" / "event-types.json").read_text(encoding="utf-8"))


def test_every_shared_security_event_type_has_a_specific_rule():
    from app.correlation import RULES

    missing = [event_type for event_type in _SHARED_TYPES["security"] if event_type not in RULES]
    assert not missing, f"AI engine has no specific rule for security event types: {missing}"


def test_security_privilege_event_is_analyzed_as_a_privilege_hypothesis():
    from app.analyzer import analyze
    from app.schemas import AnalysisRequest

    event = {"event_id": "SEC-PRIV-1", "schema_version": "1.0", "source": "security",
             "event_type": "UNAUTHORIZED_PRIVILEGE_CHANGE", "service": "identity-service", "severity": "CRITICAL",
             "timestamp": "2026-12-13T10:00:00Z", "message": "Role changed"}
    request = AnalysisRequest(incident_id="INC-SEC-1", service="identity-service", events=[event],
                              time_window={"start": "2026-12-13T10:00:00Z", "end": "2026-12-13T10:00:00Z"})
    report = analyze(request)
    assert "privilege change" in report.probable_causes[0].cause
    assert report.probable_causes[0].confidence > 0.5
