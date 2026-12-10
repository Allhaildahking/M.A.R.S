"""Caller-consented cross-call memory for M.A.R.S. Voice.

Only explicit "remember that ..." requests are stored. Caller numbers are HMACed
with the server session secret and are never written to Postgres.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")
_MAX_MEMORY_CHARS = 4000
_TIMEOUT_SECONDS = 3.0
_SENSITIVE_MEMORY = re.compile(
    r"\b(password|passcode|pin code|api key|secret key|access token|private key|"
    r"seed phrase|recovery phrase|one.time code|otp|credit card|cvv|bank account|"
    r"medical|diagnosis|medication|health condition|diabetes|asthma|cancer|pregnancy|"
    r"blood pressure|mental health|depression|anxiety|bank account|routing number)\b",
    re.IGNORECASE,
)


def parse_remember_command(prompt: str) -> str | None:
    """Return an explicit, bounded remember request; never infer consent."""
    match = re.match(
        r"^(?:please\s+)?remember\s+(?:that\s+|this:\s*)(.{1,1000})$",
        prompt.strip(),
        flags=re.IGNORECASE,
    )
    return match.group(1).strip() if match else None


def is_forget_command(prompt: str) -> bool:
    """Recognize an explicit request to delete saved voice memory."""
    return bool(re.search(
        r"\bforget\s+(?:my\s+)?(?:saved\s+)?memory\b",
        prompt,
        flags=re.IGNORECASE,
    ))


class SupabaseVoiceMemoryStore:
    """Small PostgREST adapter; uses only a server-side service-role key."""

    def __init__(
        self,
        *,
        project_url: str | None = None,
        service_role_key: str | None = None,
        session_secret: str | None = None,
    ) -> None:
        self.project_url = (project_url or os.getenv("MARS_SUPABASE_URL", "")).strip().rstrip("/")
        self.service_role_key = (
            service_role_key
            or os.getenv("MARS_SUPABASE_SECRET_KEY", "")
            or os.getenv("MARS_SUPABASE_SERVICE_ROLE_KEY", "")
        ).strip()
        self.session_secret = (
            session_secret or os.getenv("MARS_SESSION_SECRET", "")
        ).strip()

    @property
    def configured(self) -> bool:
        return bool(
            self.project_url.startswith("https://")
            and self.service_role_key
            and len(self.session_secret) >= 32
        )

    def _caller_hash(self, caller_number: str) -> str | None:
        normalized = caller_number.strip()
        if not self.configured or not _E164.fullmatch(normalized):
            return None
        return hmac.new(
            self.session_secret.encode("utf-8"),
            normalized.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _request(self, method: str, path: str, payload: dict[str, str] | None = None):
        if not self.configured:
            return None
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            f"{self.project_url}/rest/v1/{path}",
            data=body,
            method=method,
            headers={
                "apikey": self.service_role_key,
                "Authorization": f"Bearer {self.service_role_key}",
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=minimal",
            },
        )
        try:
            with urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
                raw = response.read()
                return json.loads(raw) if raw else []
        except (HTTPError, URLError, TimeoutError, OSError, ValueError):
            logger.warning("M.A.R.S. Voice memory storage is temporarily unavailable.")
            return None

    def _purge_expired(self) -> None:
        now = datetime.now(UTC).isoformat()
        query = urlencode({"expires_at": f"lte.{now}"})
        self._request("DELETE", f"voice_call_memories?{query}")

    def load(self, caller_number: str) -> str | None:
        caller_hash = self._caller_hash(caller_number)
        if caller_hash is None:
            return None
        self._purge_expired()
        now = datetime.now(UTC).isoformat()
        query = urlencode({
            "caller_hash": f"eq.{caller_hash}",
            "select": "memory_text",
            "expires_at": f"gt.{now}",
            "limit": "1",
        })
        result = self._request("GET", f"voice_call_memories?{query}")
        if not isinstance(result, list) or not result or not isinstance(result[0], dict):
            return None
        value = result[0].get("memory_text")
        return value[:_MAX_MEMORY_CHARS] if isinstance(value, str) else None

    def remember(self, caller_number: str, content: str) -> bool:
        caller_hash = self._caller_hash(caller_number)
        normalized = " ".join(content.split()).strip()
        if (
            caller_hash is None
            or not normalized
            or _SENSITIVE_MEMORY.search(normalized)
        ):
            return False
        previous = self.load(caller_number) or ""
        if normalized.casefold() in previous.casefold():
            combined = previous
        else:
            combined = "\n".join(part for part in (previous, normalized) if part)
        combined = combined[-_MAX_MEMORY_CHARS:]
        now = datetime.now(UTC)
        payload = {
            "caller_hash": caller_hash,
            "memory_text": combined,
            "updated_at": now.isoformat(),
            "expires_at": (now + timedelta(days=90)).isoformat(),
        }
        result = self._request(
            "POST",
            "voice_call_memories?on_conflict=caller_hash",
            payload,
        )
        return result is not None

    def forget(self, caller_number: str) -> bool:
        caller_hash = self._caller_hash(caller_number)
        if caller_hash is None:
            return False
        self._purge_expired()
        query = urlencode({"caller_hash": f"eq.{caller_hash}"})
        result = self._request("DELETE", f"voice_call_memories?{query}")
        return result is not None
