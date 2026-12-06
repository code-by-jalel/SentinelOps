import json
import os
from pathlib import Path
import httpx

event = json.loads((Path(__file__).resolve().parents[1] / "shared/examples/cpu-spike.json").read_text(encoding="utf-8"))
response = httpx.post(f"{os.getenv('BACKEND_URL', 'http://localhost:8000')}/api/v1/events", json=event, timeout=5.0)
print(response.status_code, response.json())
response.raise_for_status()
