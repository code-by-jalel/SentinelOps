from typing import Protocol

from app.correlation import Event
from app.schemas import AnalysisRequest, AnalysisResponse

class AnalysisProvider(Protocol):
    """Provider-independent interface for future local or hosted analyzers."""

    def analyze(self, request: AnalysisRequest) -> AnalysisResponse:
        """Return an evidence-linked advisory report for the supplied incident."""
        ...


class IncidentAnalysisProvider(Protocol):
    """Hosted analysis boundary with locally validated inputs and outputs."""

    async def analyze(self, request: AnalysisRequest, events: list[Event]) -> AnalysisResponse:
        """Generate an evidence-linked report from sanitized in-scope events."""
        ...


def investigation_provider_from_env(name: str) -> IncidentAnalysisProvider:
    """Build a configured incident provider without coupling the API to one vendor."""
    if name != "gemini":
        raise ValueError(f"Unsupported narrative provider: {name}")

    # Lazy import keeps the provider contract independent of vendor dependencies.
    from app.services.gemini_provider import GeminiProvider

    return GeminiProvider.from_env()
