"""Evidence-linked deterministic investigation, with optional LLM enrichment at the API boundary."""
from datetime import datetime, timezone

from app.correlation import Finding, investigate, prepare
from app.schemas import AnalysisRequest, AnalysisResponse, ProbableCause, Recommendation


def build_report(request: AnalysisRequest) -> tuple[AnalysisResponse, list[Finding]]:
    events, limitations = prepare(request)
    findings = investigate(events)
    limitations += [
        "Confidence values are heuristic ranking scores, not calibrated probabilities or confirmed causes.",
        "Only supplied events from the affected service and time window were analyzed; missing logs, metrics and dependencies may change the result.",
        "Recommendations are advisory; no remediation is executed.",
    ]
    if request.deployment_info is not None:
        limitations.append("Unstructured deployment_info is not used as evidence; provide a canonical deployment event.")
    summary = f"Analyzed {len(events)} in-scope event(s) for {request.service}."
    if findings:
        summary += f" Highest-ranked hypothesis: {findings[0].cause}."
    else:
        summary += " Insufficient evidence to establish a probable cause."
    recommendations = [Recommendation(action=f.action, reason=f.reason, risk=f.risk) for f in findings]
    if not recommendations:
        recommendations = [Recommendation(action="Collect relevant service logs, metrics and recent deployment events", reason="The supplied evidence does not establish a cause", risk="LOW")]
    report = AnalysisResponse(
        incident_id=request.incident_id, summary=summary,
        probable_causes=[ProbableCause(cause=f.cause, confidence=f.score, evidence_event_ids=[e.id for e in f.evidence]) for f in findings],
        recommendations=recommendations, limitations=limitations, generated_at=datetime.now(timezone.utc),
    )
    return report, findings


def analyze(request: AnalysisRequest) -> AnalysisResponse:
    return build_report(request)[0]
