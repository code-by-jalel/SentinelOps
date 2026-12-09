"""Optional, data-minimized Gemini explanation. Never changes evidence or actions."""
import asyncio
import json
import os
import re

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.correlation import DEPLOYMENTS, RULES, Finding


class Narrative(BaseModel):
    model_config = ConfigDict(extra="forbid")
    explanation: str = Field(min_length=1, max_length=700)


class GeminiProvider:
    def __init__(self, api_key: str, model: str, timeout: float = 2.5, transport=None):
        if not api_key or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}", model):
            raise ValueError("Gemini credentials/model not configured")
        if not 0 < timeout <= 3:
            raise ValueError("Gemini timeout must be in (0, 3] seconds")
        self.api_key, self.model, self.timeout, self.transport = api_key, model, timeout, transport

    @classmethod
    def from_env(cls):
        return cls(os.getenv("GEMINI_API_KEY", ""), os.getenv("GEMINI_MODEL", ""), float(os.getenv("GEMINI_TIMEOUT_SECONDS", "2.5")))

    async def explain(self, findings: list[Finding]) -> str:
        # Never transmit raw messages, attributes, IDs, hostnames, service names,
        # deployment metadata, IPs or timestamps. Only controlled vocabulary/counts.
        facts = [{"category": f.code, "hypothesis": f.cause, "ranking_score": f.score,
                  "evidence_types": [e.kind if e.kind in RULES or e.kind in DEPLOYMENTS else "UNKNOWN" for e in f.evidence],
                  "severity": [e.severity for e in f.evidence]} for f in findings]
        body = {
            "systemInstruction": {"parts": [{"text": "Explain these supplied heuristic hypotheses in at most 100 words. Distinguish possible causes from symptoms. Do not introduce facts, identifiers, new hypotheses, commands, or recovery actions. Acknowledge uncertainty. Return JSON with only an explanation string."}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps(facts)}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": {"type": "OBJECT", "properties": {"explanation": {"type": "STRING"}}, "required": ["explanation"]}, "maxOutputTokens": 512, "temperature": .2},
        }
        async with asyncio.timeout(self.timeout):
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport, follow_redirects=False, trust_env=False) as client:
                response = await client.post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent", headers={"x-goog-api-key": self.api_key}, json=body)
                response.raise_for_status()
                candidate = response.json()["candidates"][0]
                if candidate.get("finishReason") != "STOP":
                    raise ValueError("Incomplete model output")
                text = "".join(p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought"))
                return Narrative.model_validate_json(text).explanation.strip()
