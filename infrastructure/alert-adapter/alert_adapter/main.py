"""alert-adapter: Alertmanager webhook -> platform Event -> POST /api/v1/events."""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, Request

from common import backend_client
from common.events import InvalidEvent
from common.jsonlog import setup_logging

from .mapping import alert_to_event

SERVICE = "alert-adapter"
setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger(SERVICE)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log.info("started", extra={"backend": backend_client.BACKEND_URL})
    yield


app = FastAPI(title=SERVICE, lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE}


@app.post("/alertmanager")
async def alertmanager_webhook(request: Request, background: BackgroundTasks):
    payload = await request.json()
    accepted = skipped = invalid = 0
    for alert in payload.get("alerts", []):
        try:
            event = alert_to_event(alert)
        except InvalidEvent as exc:
            invalid += 1
            log.error("alert not converted: %s", exc, extra={"alert": alert.get("labels", {})})
            continue
        except Exception as exc:  # noqa: BLE001 - e.g. shared validator raising ValidationError
            invalid += 1
            log.error("alert failed contract validation: %s", exc, extra={"alert": alert.get("labels", {})})
            continue
        if event is None:
            skipped += 1  # resolved notification
            continue
        accepted += 1
        background.add_task(backend_client.post_event, event)
    # Always 200: a mapping bug must not make Alertmanager retry forever.
    return {"accepted": accepted, "skipped": skipped, "invalid": invalid}
