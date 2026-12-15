"""user-service: login, role administration and checkout (calls payment-service).

Audit lines (one JSON object per line on stdout, see docs/infrastructure.md):
  auth.login_success  auth.login_failed  auth.role_changed  auth.user_created

The /admin endpoints are intentionally unauthenticated demo tooling (they exist to
produce audit lines for the security module). Compose publishes them on 127.0.0.1 only.
"""
import hashlib
import ipaddress
import json
import os
import urllib.error
import urllib.request
from contextlib import asynccontextmanager

import psycopg2
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from common import db, metrics
from common.jsonlog import setup_logging

SERVICE = "user-service"
log = setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log.info("started", extra={"event": "service.started", "version": VERSION})
    yield


app = FastAPI(title=SERVICE, lifespan=lifespan)
metrics.install(app, SERVICE, log)

PAYMENT_URL = os.getenv("PAYMENT_URL", "http://payment-service:8102").rstrip("/")
PAYMENT_TIMEOUT_S = float(os.getenv("PAYMENT_TIMEOUT_S", "10"))
VERSION = os.getenv("SERVICE_VERSION", "v1.0")
ROLES = {"user", "support", "admin"}


def hash_password(password: str) -> str:
    return hashlib.sha256(("demo-salt:" + password).encode()).hexdigest()


def client_ip(request: Request) -> str:
    """Demo feature: X-Forwarded-For lets scripts pretend to be different clients."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    try:
        return str(ipaddress.ip_address(forwarded))
    except ValueError:
        return request.client.host if request.client else "unknown"


def _db_down(exc: Exception) -> HTTPException:
    log.error("Database connection failed", extra={"event": "db.connection_failed",
                                                  "error": str(exc).strip()[:200]})
    return HTTPException(503, "database unavailable")


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE, "version": VERSION}


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


@app.post("/login")
def login(req: LoginRequest, request: Request):
    ip = client_ip(request)
    try:
        with db.connection(SERVICE) as conn, conn.cursor() as cur:
            cur.execute("SELECT password_hash, role FROM users WHERE username = %s", (req.username,))
            row = cur.fetchone()
    except psycopg2.OperationalError as exc:
        raise _db_down(exc)

    if row is None or row[0] != hash_password(req.password):
        log.warning("login failed", extra={"event": "auth.login_failed", "user": req.username,
                                           "source_ip": ip,
                                           "reason": "unknown_user" if row is None else "bad_password"})
        raise HTTPException(401, "invalid credentials")

    log.info("login ok", extra={"event": "auth.login_success", "user": req.username,
                                "source_ip": ip, "role": row[1]})
    return {"token": f"demo-{req.username}", "role": row[1]}


class RoleRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    new_role: str
    changed_by: str = Field("unknown", max_length=64)


@app.post("/admin/role")
def change_role(req: RoleRequest, request: Request):
    if req.new_role not in ROLES:
        raise HTTPException(422, f"role must be one of {sorted(ROLES)}")
    try:
        with db.connection(SERVICE) as conn, conn.cursor() as cur:
            cur.execute("SELECT role FROM users WHERE username = %s FOR UPDATE", (req.username,))
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "user not found")
            old_role = row[0]
            cur.execute("UPDATE users SET role = %s WHERE username = %s", (req.new_role, req.username))
    except psycopg2.OperationalError as exc:
        raise _db_down(exc)
    log.warning("role changed", extra={"event": "auth.role_changed", "user": req.username,
                                       "old_role": old_role, "new_role": req.new_role,
                                       "changed_by": req.changed_by, "source_ip": client_ip(request)})
    return {"user": req.username, "old_role": old_role, "new_role": req.new_role}


class NewUserRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    role: str = "user"
    created_by: str = Field("unknown", max_length=64)


@app.post("/admin/users", status_code=201)
def create_user(req: NewUserRequest, request: Request):
    if req.role not in ROLES:
        raise HTTPException(422, f"role must be one of {sorted(ROLES)}")
    try:
        with db.connection(SERVICE) as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s) "
                "ON CONFLICT (username) DO NOTHING RETURNING id",
                (req.username, hash_password(req.password), req.role),
            )
            if cur.fetchone() is None:
                raise HTTPException(409, "user already exists")
    except psycopg2.OperationalError as exc:
        raise _db_down(exc)
    log.warning("user created", extra={"event": "auth.user_created", "user": req.username,
                                       "role": req.role, "created_by": req.created_by,
                                       "source_ip": client_ip(request)})
    return {"user": req.username, "role": req.role}


class VersionRequest(BaseModel):
    version: str = Field(min_length=1, max_length=32)


@app.post("/admin/version")
def set_version(req: VersionRequest):
    global VERSION
    previous, VERSION = VERSION, req.version
    log.info("version changed", extra={"event": "deploy.version_set", "version": VERSION,
                                       "previous_version": previous})
    return {"version": VERSION, "previous_version": previous}


class CheckoutRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    amount: float = Field(gt=0, le=1_000_000)


@app.post("/checkout")
def checkout(req: CheckoutRequest):
    """user-service depends on payment-service: if it is slow, this is slow."""
    body = json.dumps({"username": req.username, "amount": req.amount}).encode()
    call = urllib.request.Request(PAYMENT_URL + "/pay", data=body, method="POST",
                                  headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(call, timeout=PAYMENT_TIMEOUT_S) as resp:
            return {"user": req.username, **json.loads(resp.read())}
    except urllib.error.HTTPError as exc:
        log.error("payment-service request failed", extra={"event": "upstream.failed",
                                                          "upstream": "payment-service",
                                                          "status": exc.code})
        raise HTTPException(502, f"payment-service returned {exc.code}")
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        log.error("payment-service unavailable", extra={"event": "upstream.failed",
                                                       "upstream": "payment-service",
                                                       "error": str(exc)[:200]})
        raise HTTPException(502, "payment-service unavailable")
