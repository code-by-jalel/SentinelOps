from datetime import datetime, timezone
from app.schemas import AnalysisRequest, AnalysisResponse, ProbableCause, Recommendation

def analyze(request: AnalysisRequest) -> AnalysisResponse:
    """Deterministic, evidence-linked placeholder; replace with a provider adapter later."""
    ids = [event["event_id"] for event in request.events]
    top = next((event for event in request.events if event.get("severity") in {"CRITICAL", "HIGH"}), None)
    if top:
        cause = ProbableCause(cause=f"A high-severity {top['event_type']} event may be contributing to the incident", confidence=0.55, evidence_event_ids=[top["event_id"]])
        summary = f"{request.service} has {len(request.events)} related event(s), including {top['event_type']}."
    else:
        cause = ProbableCause(cause="The available events do not establish a likely root cause", confidence=0.25, evidence_event_ids=ids[:1])
        summary = f"{request.service} has {len(request.events)} related event(s); more evidence is needed."
    return AnalysisResponse(incident_id=request.incident_id, summary=summary, probable_causes=[cause] if ids else [], recommendations=[Recommendation(action="Review the linked events and service health", reason="This is an advisory next step based on the supplied evidence", risk="LOW")], limitations=["Deterministic placeholder analysis; hypotheses are not confirmed causes."], generated_at=datetime.now(timezone.utc))
