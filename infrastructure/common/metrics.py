"""Prometheus metrics + request middleware shared by the two demo services."""
import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP requests", ["service", "method", "path", "status"]
)
HTTP_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["service", "method", "path"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 1.5, 2, 2.5, 3, 5, 10),
)
HTTP_ERRORS = Counter(
    "http_errors_total", "HTTP responses with status >= 500", ["service", "method", "path", "status"]
)
DB_ACTIVE_CONNECTIONS = Gauge(
    "db_active_connections", "Database connections currently open by this service", ["service"]
)

# Health checks and scrapes must not dilute latency / error-rate statistics.
_UNTRACKED = {"/metrics", "/health"}


def install(app: FastAPI, service: str, logger) -> None:
    DB_ACTIVE_CONNECTIONS.labels(service=service).set(0)

    @app.middleware("http")
    async def track(request: Request, call_next):
        path = request.url.path
        if path in _UNTRACKED:
            return await call_next(request)
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start
            HTTP_REQUESTS.labels(service, request.method, path, str(status)).inc()
            HTTP_DURATION.labels(service, request.method, path).observe(elapsed)
            if status >= 500:
                HTTP_ERRORS.labels(service, request.method, path, str(status)).inc()
            logger.info(
                "request",
                extra={
                    "event": "http.request",
                    "method": request.method,
                    "path": path,
                    "status": status,
                    "duration_ms": round(elapsed * 1000, 1),
                },
            )

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
