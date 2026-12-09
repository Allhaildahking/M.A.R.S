"""Signed anonymous browser sessions and bounded chat rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import time
from collections import deque
from collections.abc import Callable
from threading import Lock


def verify_session_token(token: str, secret: str) -> str | None:
    """Return the opaque session ID only when its HMAC signature is valid."""
    if len(secret) < 32 or len(token) > 160:
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    session_id, expiry_text, signature = parts
    if len(session_id) != 64 or not expiry_text.isdigit() or len(signature) != 64:
        return None
    expires_at = int(expiry_text)
    now = int(time.time())
    if expires_at <= now or expires_at > now + 30 * 86400 + 60:
        return None
    signed_value = f"{session_id}.{expiry_text}".encode()
    expected = hmac.new(secret.encode(), signed_value, hashlib.sha256).hexdigest()
    return session_id if hmac.compare_digest(signature, expected) else None


def scoped_conversation_id(secret: str, session_id: str, conversation_id: str) -> str:
    """Bind a browser-provided chat ID to the verified anonymous session."""
    message = f"conversation:{session_id}:{conversation_id}".encode()
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return f"web-{digest}"


class ChatRateLimiter:
    """Per-process sliding-window limits for session and source IP."""

    def __init__(
        self,
        *,
        session_per_minute: int = 12,
        session_per_day: int = 120,
        ip_per_minute: int = 30,
        ip_per_day: int = 600,
        max_tracked_keys: int = 20000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if min(session_per_minute, session_per_day, ip_per_minute, ip_per_day) < 1:
            raise ValueError("Rate limits must be positive.")
        if max_tracked_keys < 4:
            raise ValueError("max_tracked_keys must be at least 4.")
        self.max_tracked_keys = max_tracked_keys
        self.limits = (
            (60.0, session_per_minute, "session minute"),
            (86400.0, session_per_day, "session day"),
            (60.0, ip_per_minute, "IP minute"),
            (86400.0, ip_per_day, "IP day"),
        )
        self.clock = clock
        self._events: dict[tuple[str, str], deque[float]] = {}
        self._lock = Lock()

    def check(self, session_id: str, client_ip: str) -> tuple[bool, int]:
        now = self.clock()
        keys = (
            ("session-minute", session_id),
            ("session-day", session_id),
            ("ip-minute", client_ip),
            ("ip-day", client_ip),
        )
        with self._lock:
            longest_retry_after = 0
            for (window, limit, _), key in zip(self.limits, keys, strict=True):
                events = self._events.get(key)
                if events is None:
                    continue
                while events and events[0] <= now - window:
                    events.popleft()
                if not events:
                    self._events.pop(key, None)
                elif len(events) >= limit:
                    retry_after = max(1, int(window - (now - events[0])))
                    longest_retry_after = max(longest_retry_after, retry_after)
            if longest_retry_after:
                return False, longest_retry_after

            missing_keys = sum(key not in self._events for key in keys)
            if len(self._events) + missing_keys > self.max_tracked_keys:
                cutoff = now - 86400
                stale = [
                    key
                    for key, events in self._events.items()
                    if not events or events[-1] <= cutoff
                ]
                for key in stale:
                    self._events.pop(key, None)
                projected_size = len(self._events) + sum(
                    key not in self._events for key in keys
                )
                if projected_size > self.max_tracked_keys:
                    return False, 60

            for key in keys:
                self._events.setdefault(key, deque()).append(now)
            return True, 0
