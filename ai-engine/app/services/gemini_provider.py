"""Privacy-first Gemini investigation with local evidence and schema guardrails."""
import asyncio
import json
import os
import re
from datetime import datetime, timezone

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.correlation import Event
from app.schemas import AnalysisRequest, AnalysisResponse, ProbableCause, Recommendation


class ModelCause(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cause: str = Field(min_length=1, max_length=500)
    confidence: float = Field(ge=0, le=1)
    evidence_aliases: list[str] = Field(min_length=1, max_length=12)


class ModelRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=500)
    risk: str = Field(pattern="^(LOW|MEDIUM|HIGH)$")


class ModelInvestigation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=1200)
    probable_causes: list[ModelCause] = Field(max_length=5)
    recommendations: list[ModelRecommendation] = Field(min_length=1, max_length=5)


RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "probable_causes": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "properties": {
                    "cause": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "evidence_aliases": {
                        "type": "array", "minItems": 1, "maxItems": 12,
                        "items": {"type": "string"},
                    },
                },
                "required": ["cause", "confidence", "evidence_aliases"],
            },
        },
        "recommendations": {
            "type": "array",
            "minItems": 1,
            "maxItems": 5,
            "items": {
                "type": "object",
                "properties": {
                    "action": {"type": "string"},
                    "reason": {"type": "string"},
                    "risk": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH"]},
                },
                "required": ["action", "reason", "risk"],
            },
        },
    },
    "required": ["summary", "probable_causes", "recommendations"],
}


class GeminiProvider:
    def __init__(self, api_key: str, model: str, timeout: float = 8.0, transport=None):
        if not api_key or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}", model):
            raise ValueError("Gemini credentials/model not configured")
        if not 0 < timeout <= 8:
            raise ValueError("Gemini timeout must be in (0, 8] seconds")
        self.api_key, self.model, self.timeout, self.transport = api_key, model, timeout, transport

    @classmethod
    def from_env(cls):
        return cls(
            os.getenv("GEMINI_API_KEY", ""),
            os.getenv("GEMINI_MODEL", ""),
            float(os.getenv("GEMINI_TIMEOUT_SECONDS", "8")),
        )

    async def analyze(self, request: AnalysisRequest, events: list[Event]) -> AnalysisResponse:
        if not events:
            raise ValueError("Gemini requires at least one in-scope event")

        aliases = {f"E{i}": event for i, event in enumerate(events, start=1)}
        environment_aliases: dict[str, str] = {}
        first_time = events[0].time
        facts = []
        for alias, event in aliases.items():
            environment_scope = "UNSPECIFIED"
            if event.environment:
                environment_scope = environment_aliases.setdefault(
                    event.environment, f"ENV{len(environment_aliases) + 1}"
                )
            facts.append({
                "evidence_alias": alias,
                "event_type": event.kind,
                "source": event.source,
                "severity": event.severity,
                "offset_seconds": int((event.time - first_time).total_seconds()),
                "environment_scope": environment_scope,
            })

        body = {
            "systemInstruction": {"parts": [{"text": (
                "Act as a cautious SRE and security incident analyst. Analyze only the supplied "
                "sanitized events. Produce ranked hypotheses, evidence aliases, and advisory "
                "recommendations. Temporal association is not proof. Do not invent observations, "
                "identifiers, dependencies, commands, or evidence aliases. Do not combine explicit "
                "environment scopes. Confidence is an uncalibrated ranking score. Return only the "
                "requested JSON object."
            )}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps({"events": facts})}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": RESPONSE_SCHEMA,
                "maxOutputTokens": 2048,
                "temperature": .1,
            },
        }
        model_result = await self._generate(body)

        causes = []
        for cause in model_result.probable_causes:
            if len(set(cause.evidence_aliases)) != len(cause.evidence_aliases):
                raise ValueError("Gemini returned duplicate evidence aliases")
            if any(alias not in aliases for alias in cause.evidence_aliases):
                raise ValueError("Gemini returned unsupported evidence aliases")
            evidence = [aliases[alias] for alias in cause.evidence_aliases]
            explicit_environments = {event.environment for event in evidence if event.environment}
            if len(explicit_environments) > 1:
                raise ValueError("Gemini combined evidence from different environments")
            causes.append(ProbableCause(
                cause=cause.cause,
                confidence=cause.confidence,
                evidence_event_ids=[event.id for event in evidence],
            ))

        recommendations = [
            Recommendation(action=item.action, reason=item.reason, risk=item.risk)
            for item in model_result.recommendations
        ]
        return AnalysisResponse(
            incident_id=request.incident_id,
            summary="Gemini-generated investigation (unverified): " + model_result.summary,
            probable_causes=causes,
            recommendations=recommendations,
            limitations=[
                "Gemini generated the hypotheses, ranking scores and recommendations from sanitized event metadata; its conclusions are unverified.",
                "Only event type, source, severity, relative timing and anonymous environment/evidence aliases were sent to Gemini.",
                "Raw messages, attributes, event IDs, service names, hosts, trace IDs and exact timestamps were not sent.",
                "Recommendations are advisory; no remediation is executed.",
            ],
            generated_at=datetime.now(timezone.utc),
        )

    async def _generate(self, body: dict) -> ModelInvestigation:
        async with asyncio.timeout(self.timeout):
            async with httpx.AsyncClient(
                timeout=self.timeout,
                transport=self.transport,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                    headers={"x-goog-api-key": self.api_key},
                    json=body,
                )
                response.raise_for_status()
                candidate = response.json()["candidates"][0]
                if candidate.get("finishReason") != "STOP":
                    raise ValueError("Incomplete model output")
                text = "".join(
                    part.get("text", "")
                    for part in candidate["content"]["parts"]
                    if not part.get("thought")
                )
                return ModelInvestigation.model_validate_json(text)
