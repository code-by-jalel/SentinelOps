import json
import os
from pathlib import Path
from datetime import timezone
from time import perf_counter
from starlette.concurrency import run_in_threadpool
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from app.analyzer import build_report
from app.correlation import MAX_EVENTS
from app.metrics import metrics
from app.services.gemini_provider import GeminiProvider
from app.schemas import AnalysisRequest

def load_validator(path_env: str, default: str) -> Draft202012Validator:
    schema = json.loads(Path(os.getenv(path_env, default)).read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())

ROOT = Path(__file__).resolve().parents[2]
RESPONSE_VALIDATOR = load_validator("ANALYSIS_RESPONSE_SCHEMA", str(ROOT / "shared/schemas/analysis-response.schema.json"))
EVENT_SCHEMA = json.loads(Path(os.getenv("EVENT_SCHEMA", str(ROOT / "shared/schemas/event.schema.json"))).read_text(encoding="utf-8"))
REGISTRY = Registry().with_resource(EVENT_SCHEMA["$id"], Resource.from_contents(EVENT_SCHEMA))
REQUEST_VALIDATOR = Draft202012Validator(
    json.loads(Path(os.getenv("ANALYSIS_REQUEST_SCHEMA", str(ROOT / "shared/schemas/analysis-request.schema.json"))).read_text(encoding="utf-8")),
    format_checker=FormatChecker(),
    registry=REGISTRY,
)
app = FastAPI(title="SentinelOps AI Engine", version="0.2.0")

@app.get("/health")
def health():
    return {"status": "ok", "service": "ai-engine"}

@app.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics():
    return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")


@app.middleware("http")
async def measure_analysis(request: Request, call_next):
    if request.url.path != "/api/v1/analyze" or request.method != "POST":
        return await call_next(request)
    start = perf_counter()
    status = "error"
    try:
        response = await call_next(request)
        status = "success" if response.status_code < 400 else "invalid" if response.status_code < 500 else "error"
        return response
    finally:
        metrics.observe(status, perf_counter() - start, getattr(request.state, "event_count", 0))


def invalid(message: str):
    raise HTTPException(status_code=422, detail={"error": {"code": "invalid_analysis_request", "message": message}})


def validate_and_analyze(payload: AnalysisRequest):
    if len(payload.events) > MAX_EVENTS:
        invalid(f"At most {MAX_EVENTS} events are supported per investigation")
    request_data = payload.model_dump(mode="json")
    error = next(REQUEST_VALIDATOR.iter_errors(request_data), None)
    if error:
        invalid(f"Request does not conform to shared schema at {list(error.absolute_path)}")
    if (payload.time_window.start.utcoffset() is None or payload.time_window.end.utcoffset() is None
            or payload.time_window.start > payload.time_window.end):
        invalid("Time window must use timezone-aware timestamps and start must not follow end")
    seen = {}
    for event in request_data["events"]:
        if event["event_id"] in seen and seen[event["event_id"]] != event:
            invalid("Conflicting duplicate event_id in request")
        seen[event["event_id"]] = event
    # REQUEST_VALIDATOR already validates each event through the registered shared schema.
    return build_report(payload)


@app.post("/api/v1/analyze", response_model=None)
async def analyze_incident(payload: AnalysisRequest, request: Request):
    analysis, findings = await run_in_threadpool(validate_and_analyze, payload)
    request.state.event_count = len(payload.events)
    provider = os.getenv("AI_PROVIDER", "local").lower().strip()
    if provider == "gemini" and findings:
        try:
            explanation = await GeminiProvider.from_env().explain(findings)
            if not explanation:
                raise ValueError("Empty narrative")
            analysis.summary += " Model-generated interpretation (unverified): " + explanation
            analysis.limitations.append("Optional Gemini narrative is unverified; ranked causes, scores, evidence and actions are generated locally.")
            metrics.provider("gemini")
        except Exception:
            # Do not log credentials, payloads or external provider error bodies.
            analysis.limitations.append("Gemini explanation unavailable; local evidence-based analysis returned.")
            metrics.provider("fallback")
    elif provider == "gemini":
        metrics.provider("skipped")
    elif provider != "local":
        analysis.limitations.append("Unsupported AI_PROVIDER; local analysis returned.")
        metrics.provider("fallback")
    else:
        metrics.provider("local")
    report = analysis.model_dump(mode="json")
    report["generated_at"] = analysis.generated_at.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    output_errors = list(RESPONSE_VALIDATOR.iter_errors(report))
    ids = {e["event_id"] for e in payload.events}
    if report["incident_id"] != payload.incident_id or any(not cause["evidence_event_ids"] or not set(cause["evidence_event_ids"]).issubset(ids) for cause in report["probable_causes"]):
        raise HTTPException(status_code=500, detail={"error": {"code": "invalid_evidence", "message": "Analysis referenced unsupported evidence"}})
    if output_errors:
        raise HTTPException(status_code=500, detail={"error": {"code": "invalid_analysis_response", "message": "Analysis did not conform to shared schema"}})
    return report
