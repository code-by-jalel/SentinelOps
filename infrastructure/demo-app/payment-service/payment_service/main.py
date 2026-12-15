"""payment-service: the service we deliberately break in the demo.

POST /pay                     write a payment to demo-db
POST /admin/faults            inject latency / DB timeouts / CPU burn / held connections
GET|DELETE /admin/faults      read / reset the faults
POST /admin/version           set the version shown in /health (used by deploy.sh)
POST /admin/outbound          simulate an outbound connection (audit line net.connection)

The /admin endpoints are intentionally unauthenticated demo tooling. Compose only
publishes them on 127.0.0.1. Never expose this service to a real network.
"""
import os
import random
import threading
import time
from contextlib import asynccontextmanager

import psycopg2
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from common import db, metrics
from common.jsonlog import setup_logging

SERVICE = "payment-service"
log = setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    threading.Thread(target=_burn_loop, name="cpu-burn", daemon=True).start()
    log.info("started", extra={"event": "service.started", "version": _version})
    yield


app = FastAPI(title=SERVICE, lifespan=lifespan)
metrics.install(app, SERVICE, log)

DB_TIMEOUT_MS = int(os.getenv("DB_TIMEOUT_MS", "700"))  # how long a simulated timeout "hangs"


# ----------------------------------------------------------------- fault state
class Faults(BaseModel):
    latency_ms: int = Field(0, ge=0, le=30000)
    db_timeout_rate: float = Field(0.0, ge=0.0, le=1.0)
    cpu_burn: int = Field(0, ge=0, le=100, description="percent of one core")
    hold_connections: int = Field(0, ge=0, le=100, description="DB connections kept open")


class FaultsUpdate(BaseModel):
    latency_ms: int | None = Field(None, ge=0, le=30000)
    db_timeout_rate: float | None = Field(None, ge=0.0, le=1.0)
    cpu_burn: int | None = Field(None, ge=0, le=100)
    hold_connections: int | None = Field(None, ge=0, le=100)


_lock = threading.Lock()
_faults = Faults()
_version = os.getenv("SERVICE_VERSION", "v1.9")
_held: list = []


def _snapshot() -> Faults:
    with _lock:
        return _faults.model_copy()


def _set_hold(n: int) -> None:
    """Open/close DB connections until exactly n are held (best effort)."""
    with _lock:
        while len(_held) < n:
            try:
                _held.append(db.open_connection(SERVICE))
            except psycopg2.Error as exc:
                log.error("cannot hold connection", extra={"event": "fault.hold_failed",
                                                          "error": str(exc).strip()[:200]})
                break
        while len(_held) > n:
            db.close_connection(SERVICE, _held.pop())


def _burn_loop() -> None:
    """Busy-loop for cpu_burn percent of every 100 ms slice."""
    slice_s = 0.1
    while True:
        pct = _faults.cpu_burn
        if pct <= 0:
            time.sleep(0.2)
            continue
        end = time.perf_counter() + slice_s * pct / 100
        while time.perf_counter() < end:
            pass
        if pct < 100:
            time.sleep(slice_s * (100 - pct) / 100)


# --------------------------------------------------------------------- routes
@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE, "version": _version}


class PayRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    amount: float = Field(gt=0, le=1_000_000)


@app.post("/pay")
def pay(req: PayRequest):
    f = _snapshot()
    if f.latency_ms:
        time.sleep(f.latency_ms / 1000)

    for attempt in (1, 2):
        # first attempt times out with probability p; the retry only fails when p == 1
        timed_out = random.random() < f.db_timeout_rate if attempt == 1 else f.db_timeout_rate >= 1.0
        if not timed_out:
            break
        time.sleep(DB_TIMEOUT_MS / 1000)
        log.warning("Database timeout", extra={"event": "db.timeout", "timeout_ms": DB_TIMEOUT_MS,
                                              "attempt": attempt})
        if attempt == 1:
            log.warning("Retrying request", extra={"event": "db.retry", "attempt": 2})
            continue
        log.error("Payment failed: database timeout after retry", extra={"event": "payment.failed"})
        raise HTTPException(504, "database timeout")

    try:
        with db.connection(SERVICE) as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO payments (username, amount, status) VALUES (%s, %s, 'paid') RETURNING id",
                (req.username, req.amount),
            )
            payment_id = cur.fetchone()[0]
    except psycopg2.OperationalError as exc:
        log.error("Database connection failed", extra={"event": "db.connection_failed",
                                                      "error": str(exc).strip()[:200]})
        raise HTTPException(503, "database unavailable")
    log.info("payment stored", extra={"event": "payment.paid", "payment_id": payment_id,
                                      "user": req.username, "amount": req.amount})
    return {"status": "paid", "payment_id": payment_id, "amount": req.amount}


@app.get("/admin/faults")
def get_faults():
    return _snapshot()


@app.post("/admin/faults")
def set_faults(update: FaultsUpdate):
    """Idempotent: sets the given keys, leaves the others unchanged."""
    global _faults
    with _lock:
        _faults = _faults.model_copy(update=update.model_dump(exclude_none=True))
        current = _faults.model_copy()
    _set_hold(current.hold_connections)
    log.warning("faults updated", extra={"event": "fault.updated", **current.model_dump()})
    return current


@app.delete("/admin/faults")
def reset_faults():
    global _faults
    with _lock:
        _faults = Faults()
    _set_hold(0)
    log.info("faults reset", extra={"event": "fault.reset"})
    return _snapshot()


class VersionRequest(BaseModel):
    version: str = Field(min_length=1, max_length=32)


@app.post("/admin/version")
def set_version(req: VersionRequest):
    global _version
    previous, _version = _version, req.version
    log.info("version changed", extra={"event": "deploy.version_set", "version": _version,
                                       "previous_version": previous})
    return {"version": _version, "previous_version": previous}


class OutboundRequest(BaseModel):
    destination_ip: str = Field(min_length=7, max_length=45)
    destination_port: int = Field(443, ge=1, le=65535)


@app.post("/admin/outbound")
def simulate_outbound(req: OutboundRequest):
    """Writes the audit line the security module watches (no real connection is made)."""
    log.warning("outbound connection", extra={"event": "net.connection", "direction": "outbound",
                                              "destination_ip": req.destination_ip,
                                              "destination_port": req.destination_port,
                                              "simulated": True})
    return {"status": "logged"}
