from typing import Protocol
from app.schemas import AnalysisRequest, AnalysisResponse

class AnalysisProvider(Protocol):
    """Provider-independent interface for future local or hosted analyzers."""

    def analyze(self, request: AnalysisRequest) -> AnalysisResponse:
        """Return an evidence-linked advisory report for the supplied incident."""
        ...
