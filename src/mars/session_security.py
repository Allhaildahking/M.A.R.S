"""Signed anonymous sessions and shared HTTP/voice rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
from collections import deque
from collections.abc import Callable
from threading import Lock
from typing import Protocol

logger = logging.getLogger(__name__)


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


class RateLimiter(Protocol):
    """Atomic rate-limit interface shared by HTTP and voice adapters."""

    def check(
        self, session_id: str, client_ip: str, *, scope: str = "chat"
    ) -> tuple[bool, int]: ...


class ChatRateLimiter:
    """Bounded in-process limiter for local development and isolated tests only."""

    _LIMITS = {
        "chat": (12, 120, 30, 600),
        "voice": (8, 120, 120, 2400),
    }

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

    def check(
        self, session_id: str, client_ip: str, *, scope: str = "chat"
    ) -> tuple[bool, int]:
        if scope not in self._LIMITS:
            raise ValueError("Unknown rate-limit scope.")
        limits = self.limits
        if scope == "voice":
            limits = (
                (60.0, 8, "voice session minute"),
                (86400.0, 120, "voice session day"),
                (60.0, 120, "voice IP minute"),
                (86400.0, 2400, "voice IP day"),
            )
        now = self.clock()
        keys = (
            (f"{scope}-session-minute", session_id),
            (f"{scope}-session-day", session_id),
            (f"{scope}-ip-minute", client_ip),
            (f"{scope}-ip-day", client_ip),
        )
        with self._lock:
            longest_retry_after = 0
            for (window, limit, _), key in zip(limits, keys, strict=True):
                events = self._events.get(key)
                if events is None:
                    continue
                while events and events[0] <= now - window:
                    events.popleft()
                if not events:
                    self._events.pop(key, None)
                elif len(events) >= limit:
                    longest_retry_after = max(
                        longest_retry_after,
                        max(1, int(window - (now - events[0]))),
                    )
            if longest_retry_after:
                return False, longest_retry_after

            missing_keys = sum(key not in self._events for key in keys)
            if len(self._events) + missing_keys > self.max_tracked_keys:
                cutoff = now - 86400
                stale = [
                    key for key, events in self._events.items()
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


_REDIS_SLIDING_WINDOW_SCRIPT = """
local time = redis.call('TIME')
local now = (tonumber(time[1]) * 1000) + math.floor(tonumber(time[2]) / 1000)
local retry = 0
for i = 1, 4 do
  local window = tonumber(ARGV[(i - 1) * 2 + 1])
  local limit = tonumber(ARGV[(i - 1) * 2 + 2])
  redis.call('ZREMRANGEBYSCORE', KEYS[i], '-inf', now - window)
  local count = redis.call('ZCARD', KEYS[i])
  if count >= limit then
    local oldest = redis.call('ZRANGE', KEYS[i], 0, 0, 'WITHSCORES')
    if oldest[2] then
      local remaining = math.ceil(window - (now - tonumber(oldest[2])))
      if remaining > retry then retry = remaining end
    end
  end
end
if retry > 0 then return {0, retry} end
for i = 1, 4 do
  local window = tonumber(ARGV[(i - 1) * 2 + 1])
  redis.call('ZADD', KEYS[i], now, ARGV[9] .. ':' .. i)
  redis.call('PEXPIRE', KEYS[i], window + 1000)
end
return {1, 0}
"""


class RedisRateLimiter:
    """Redis-backed atomic sliding windows shared by all API and voice instances."""

    _LIMITS = {
        "chat": ((60000, 12), (86400000, 120), (60000, 30), (86400000, 600)),
        "voice": ((60000, 8), (86400000, 120), (60000, 120), (86400000, 2400)),
    }

    def __init__(self, redis_client: object, *, prefix: str = "mars:rate-limit") -> None:
        self._redis = redis_client
        self._prefix = prefix

    @classmethod
    def from_url(cls, url: str) -> RedisRateLimiter:
        from redis import Redis

        client = Redis.from_url(
            url,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
            health_check_interval=30,
            decode_responses=True,
        )
        return cls(client)

    def check(
        self, session_id: str, client_ip: str, *, scope: str = "chat"
    ) -> tuple[bool, int]:
        if scope not in self._LIMITS:
            raise ValueError("Unknown rate-limit scope.")
        identifiers = (session_id, session_id, client_ip, client_ip)
        dimensions = ("session-minute", "session-day", "ip-minute", "ip-day")
        keys = [
            f"{self._prefix}:{scope}:{dimension}:"
            f"{hashlib.sha256(value.encode()).hexdigest()}"
            for dimension, value in zip(dimensions, identifiers, strict=True)
        ]
        args: list[str | int] = []
        for window_ms, limit in self._LIMITS[scope]:
            args.extend((window_ms, limit))
        args.append(secrets.token_hex(16))
        try:
            result = self._redis.eval(  # type: ignore[attr-defined]
                _REDIS_SLIDING_WINDOW_SCRIPT, 4, *keys, *args
            )
            return bool(int(result[0])), max(0, int(result[1]))
        except Exception:
            # Never bypass quotas because the shared store is unavailable.
            logger.exception("Shared rate-limit store unavailable; rejecting request.")
            return False, 60


def build_rate_limiter(redis_url: str | None, environment: str) -> RateLimiter:
    """Use Redis in deployed environments; local memory is development-only."""
    if redis_url:
        return RedisRateLimiter.from_url(redis_url)
    if environment.strip().lower() in {"production", "prod"}:
        raise RuntimeError("MARS_REDIS_URL is required in production for shared rate limiting.")
    return ChatRateLimiter()
