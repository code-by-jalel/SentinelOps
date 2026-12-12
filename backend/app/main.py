import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.api.routes import router
from app.services.ai_engine import AIEngineClient

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.ai_engine_client = AIEngineClient.from_environment()
    try:
        yield
    finally:
        await application.state.ai_engine_client.aclose()


app = FastAPI(title="SentinelOps API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","), allow_methods=["GET", "POST", "PATCH"], allow_headers=["Content-Type"])
app.include_router(router, prefix="/api/v1")

@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException):
    """Keep explicit route error bodies and normalize plain HTTP errors."""
    detail = exc.detail
    if not (isinstance(detail, dict) and isinstance(detail.get("error"), dict)):
        detail = {
            "error": {
                "code": "http_error",
                "message": str(detail) if isinstance(detail, str) else "The request could not be completed",
            }
        }
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": detail},
        headers=exc.headers,
    )

@app.exception_handler(Exception)
async def unexpected_error(_: Request, exc: Exception):
    logger.exception("Unhandled backend error", exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": {"error": {"code": "internal_error", "message": "An unexpected error occurred"}}},
    )
