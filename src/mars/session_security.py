"""Signed anonymous browser sessions and bounded chat rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import time
from collections import defaultdict, deque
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
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limits = (
            (60.0, session_per_minute, "session minute"),
            (86400.0, session_per_day, "session day"),
            (60.0, ip_per_minute, "IP minute"),
            (86400.0, ip_per_day, "IP day"),
        )
        self.clock = clock
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)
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
            for (window, limit, _), key in zip(self.limits, keys, strict=True):
                events = self._events[key]
                while events and events[0] <= now - window:
                    events.popleft()
                if len(events) >= limit:
                    return False, max(1, int(window - (now - events[0])))
            for key in keys:
                self._events[key].append(now)
            if len(self._events) > 10000:
                cutoff = now - 86400
                stale = [
                    key
                    for key, events in self._events.items()
                    if not events or events[-1] <= cutoff
                ]
                for key in stale:
                    self._events.pop(key, None)
            return True, 0
