import json
import os
from pathlib import Path
from datetime import timezone
from fastapi import FastAPI, HTTPException
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from app.analyzer import analyze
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
EVENT_VALIDATOR = Draft202012Validator(EVENT_SCHEMA, format_checker=FormatChecker())
app = FastAPI(title="SentinelOps AI Engine", version="0.1.0")

@app.get("/health")
def health():
    return {"status": "ok", "service": "ai-engine"}

@app.post("/api/v1/analyze", response_model=None)
def analyze_incident(payload: AnalysisRequest):
    request_data = payload.model_dump(mode="json")
    errors = list(REQUEST_VALIDATOR.iter_errors(request_data))
    event_errors = [(index, error) for index, event in enumerate(request_data["events"]) for error in EVENT_VALIDATOR.iter_errors(event)]
    if errors or event_errors:
        messages = [error.message for error in errors] + [f"events[{index}]: {error.message}" for index, error in event_errors]
        raise HTTPException(status_code=422, detail={"error": {"code": "invalid_analysis_request", "message": "; ".join(messages)}})
    analysis = analyze(payload)
    report = analysis.model_dump(mode="json")
    report["generated_at"] = analysis.generated_at.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    output_errors = list(RESPONSE_VALIDATOR.iter_errors(report))
    if any(event_id not in {e["event_id"] for e in request_data["events"]} for cause in report["probable_causes"] for event_id in cause["evidence_event_ids"]):
        raise HTTPException(status_code=500, detail={"error": {"code": "invalid_evidence", "message": "Analysis referenced an event outside the request"}})
    if output_errors:
        raise HTTPException(status_code=500, detail={"error": {"code": "invalid_analysis_response", "message": output_errors[0].message}})
    return report
