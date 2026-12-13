import json
import os
from typing import Any

import httpx
from fastapi import Request


DEFAULT_AI_ENGINE_URL = "http://ai-engine:8001"
DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_MAX_RESPONSE_BYTES = 1_048_576


class AIEngineError(Exception):
    """Base class for safe, caller-facing AI Engine failures."""


class AIEngineTimeout(AIEngineError):
    pass


class AIEngineUnavailable(AIEngineError):
    pass


class AIEngineInvalidResponse(AIEngineError):
    pass


class AIEngineHTTPError(AIEngineError):
    def __init__(self, status_code: int):
        self.status_code = status_code
        super().__init__(f"AI Engine returned HTTP {status_code}")


def _positive_float(name: str, value: str | None, default: float) -> float:
    try:
        result = default if value is None else float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive number") from exc
    if result <= 0:
        raise ValueError(f"{name} must be a positive number")
    return result


def _positive_int(name: str, value: str | None, default: int) -> int:
    try:
        result = default if value is None else int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if result <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return result


class AIEngineClient:
    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")
        self.base_url = base_url.rstrip("/")
        self.max_response_bytes = max_response_bytes
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
        )

    @classmethod
    def from_environment(cls) -> "AIEngineClient":
        base_url = os.getenv("AI_ENGINE_URL", DEFAULT_AI_ENGINE_URL).strip()
        if not base_url:
            raise ValueError("AI_ENGINE_URL must not be empty")
        timeout = _positive_float(
            "AI_ENGINE_TIMEOUT_SECONDS",
            os.getenv("AI_ENGINE_TIMEOUT_SECONDS"),
            DEFAULT_TIMEOUT_SECONDS,
        )
        max_response_bytes = _positive_int(
            "AI_ENGINE_MAX_RESPONSE_BYTES",
            os.getenv("AI_ENGINE_MAX_RESPONSE_BYTES"),
            DEFAULT_MAX_RESPONSE_BYTES,
        )
        return cls(base_url, timeout, max_response_bytes)

    @property
    def is_closed(self) -> bool:
        return self._client.is_closed

    async def aclose(self) -> None:
        await self._client.aclose()

    async def analyze(self, payload: dict[str, Any]) -> Any:
        response_body = bytearray()
        try:
            async with self._client.stream(
                "POST",
                f"{self.base_url}/api/v1/analyze",
                json=payload,
            ) as response:
                if not response.is_success:
                    raise AIEngineHTTPError(response.status_code)
                async for chunk in response.aiter_bytes():
                    if len(response_body) + len(chunk) > self.max_response_bytes:
                        raise AIEngineInvalidResponse("AI Engine response exceeded configured size limit")
                    response_body.extend(chunk)
        except AIEngineHTTPError:
            raise
        except httpx.TimeoutException as exc:
            raise AIEngineTimeout from exc
        except httpx.RequestError as exc:
            raise AIEngineUnavailable from exc

        try:
            return json.loads(response_body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise AIEngineInvalidResponse("AI Engine response was not valid JSON") from exc


def get_ai_engine_client(request: Request) -> AIEngineClient:
    return request.app.state.ai_engine_client
