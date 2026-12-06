from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

class TimeWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: datetime
    end: datetime

class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: str = Field(min_length=1)
    service: str
    events: list[dict[str, Any]]
    time_window: TimeWindow
    deployment_info: dict[str, Any] | None = None

class ProbableCause(BaseModel):
    cause: str
    confidence: float = Field(ge=0, le=1)
    evidence_event_ids: list[str]

class Recommendation(BaseModel):
    action: str
    reason: str
    risk: Literal["LOW", "MEDIUM", "HIGH"]

class AnalysisResponse(BaseModel):
    incident_id: str
    summary: str
    probable_causes: list[ProbableCause]
    recommendations: list[Recommendation]
    limitations: list[str]
    generated_at: datetime

