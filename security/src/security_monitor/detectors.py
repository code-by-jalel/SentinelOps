"""Bounded, in-memory security event detectors.

These helpers accept normalized observations from a log or network adapter. They
do not retain raw usernames, addresses, commands, or other personal data.
"""

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import ipaddress
import re
from typing import Any

from .events import build_security_event


def _utc(value: datetime | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return value.astimezone(timezone.utc)


def _fingerprint(value: str) -> str:
    return sha256(value.strip().lower().encode("utf-8")).hexdigest()[:16]


class SecurityDetectors:
    """Detect login bursts, privilege changes, and unexpected connections."""

    def __init__(
        self,
        *,
        failed_login_threshold: int = 5,
        failed_login_window_seconds: int = 60,
        expected_connections: set[tuple[str, int]] | None = None,
        history_limit: int = 10_000,
    ) -> None:
        if failed_login_threshold < 1 or failed_login_window_seconds < 1 or history_limit < 1:
            raise ValueError("thresholds, windows, and history_limit must be positive")
        self.failed_login_threshold = failed_login_threshold
        self.failed_login_window = timedelta(seconds=failed_login_window_seconds)
        self.expected_connections = expected_connections or set()
        self.history_limit = history_limit
        self._failures: dict[tuple[str, str], deque[datetime]] = defaultdict(deque)

    def record_failed_login(
        self, *, service: str, username: str, source_ip: str, timestamp: datetime | None = None
    ) -> dict[str, Any] | None:
        """Return an alert when one account/IP pair crosses the burst threshold."""
        moment = _utc(timestamp)
        ip = str(ipaddress.ip_address(source_ip))
        key = (_fingerprint(username), ip)
        attempts = self._failures[key]
        cutoff = moment - self.failed_login_window
        while attempts and attempts[0] < cutoff:
            attempts.popleft()
        attempts.append(moment)
        while len(attempts) > self.history_limit:
            attempts.popleft()
        if len(attempts) != self.failed_login_threshold:
            return None
        return build_security_event(
            "FAILED_LOGIN_BURST", service, "HIGH",
            "Repeated failed login attempts detected",
            {"attempts": len(attempts), "window_seconds": int(self.failed_login_window.total_seconds()),
             "account_fingerprint": key[0], "source_ip": ip},
        )

    def detect_privilege_change(
        self, *, service: str, actor: str, action: str, target_role: str,
        authorized: bool, timestamp: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Alert for privilege grants or modifications that were not authorized."""
        _utc(timestamp)  # Validate the supplied timestamp convention.
        if authorized:
            return None
        safe_action = re.sub(r"[^A-Za-z0-9_-]", "", action)[:64] or "unknown"
        safe_role = re.sub(r"[^A-Za-z0-9_-]", "", target_role)[:64] or "unknown"
        return build_security_event(
            "UNAUTHORIZED_PRIVILEGE_CHANGE", service, "CRITICAL",
            "Unauthorized privilege change detected",
            {"actor_fingerprint": _fingerprint(actor), "action": safe_action, "target_role": safe_role},
        )

    def detect_connection(
        self, *, service: str, remote_address: str, remote_port: int,
        protocol: str, timestamp: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Alert when a normalized remote endpoint is outside the allowlist."""
        _utc(timestamp)
        address = str(ipaddress.ip_address(remote_address))
        if not 1 <= remote_port <= 65535:
            raise ValueError("remote_port must be between 1 and 65535")
        normalized_protocol = protocol.lower()
        if normalized_protocol not in {"tcp", "udp"}:
            raise ValueError("protocol must be tcp or udp")
        if (address, remote_port) in self.expected_connections:
            return None
        return build_security_event(
            "UNEXPECTED_NETWORK_CONNECTION", service, "HIGH",
            "Connection to an unexpected remote endpoint detected",
            {"remote_address": address, "remote_port": remote_port, "protocol": normalized_protocol},
        )
