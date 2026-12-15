"""log-adapter: receives structured log records from Fluent Bit (HTTP output),
counts error patterns in sliding windows and emits platform Events.

Fluent Bit sends POST /logs with a JSON array of records (format json).
"""
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from common import backend_client
from common.jsonlog import setup_logging

from .detector import Detector

SERVICE = "log-adapter"
setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger(SERVICE)

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="post")  # posting retries can block


def _emit(event: dict) -> None:
    log.info("event detected", extra={"event": "log.detected", "event_type": event["event_type"],
                                      "service_of_event": event["service"],
                                      "event_message": event["message"]})
    _pool.submit(backend_client.post_event, event)


detector = Detector(emit=_emit)


def _evaluate_forever() -> None:
    while True:
        try:
            detector.evaluate()
        except Exception:  # noqa: BLE001 - detection loop must never die
            log.exception("evaluation failed")
        time.sleep(1.0)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    threading.Thread(target=_evaluate_forever, name="evaluator", daemon=True).start()
    log.info("started", extra={"backend": backend_client.BACKEND_URL})
    yield


app = FastAPI(title=SERVICE, lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE}


@app.post("/logs")
async def receive_logs(request: Request):
    try:
        payload = await request.json()
    except ValueError:
        return {"received": 0, "relevant": 0, "error": "invalid JSON"}
    records = payload if isinstance(payload, list) else [payload]
    return {"received": len(records), "relevant": detector.ingest(records)}
