from datetime import datetime, timezone
import os
from uuid import uuid4

def build_security_event(event_type: str, service: str, severity: str, message: str, attributes: dict | None = None) -> dict:
    return {"event_id": str(uuid4()), "schema_version": "1.0", "source": "security", "event_type": event_type, "service": service, "severity": severity, "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), "message": message, "attributes": attributes or {}}

def send_security_event(event: dict, backend_url: str | None = None, timeout: float = 5.0) -> dict:
    import httpx

    backend_url = backend_url or os.getenv("BACKEND_URL", "http://localhost:8000")
    response = httpx.post(f"{backend_url.rstrip('/')}/api/v1/events", json=event, timeout=timeout)
    response.raise_for_status()
    return response.json()
