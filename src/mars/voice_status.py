"""Non-sensitive readiness diagnostics for the M.A.R.S. voice integration.

Copyright (c) 2026 Destiny Growrich.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

from __future__ import annotations

import os
import re
from urllib.parse import urlsplit

from fastapi import APIRouter


def build_voice_status_router() -> APIRouter:
    """Expose safe voice readiness without returning credentials."""
    router = APIRouter()

    @router.get("/voice/health")
    def voice_health() -> dict[str, bool | str | None]:
        token_configured = bool(os.getenv("TWILIO_AUTH_TOKEN", "").strip())
        public_url = os.getenv("MARS_PUBLIC_BASE_URL", "").strip().rstrip("/")
        parts = urlsplit(public_url)
        public_url_valid = bool(
            parts.scheme == "https"
            and parts.netloc
            and parts.username is None
            and parts.password is None
            and not parts.path
            and not parts.query
            and not parts.fragment
        )
        phone_number = os.getenv("TWILIO_PHONE_NUMBER", "").strip()
        phone_number_valid = bool(re.fullmatch(r"\+[1-9]\d{7,14}", phone_number))
        memory_configured = bool(
            os.getenv("MARS_SUPABASE_URL", "").strip().startswith("https://")
            and (os.getenv("MARS_SUPABASE_SECRET_KEY", "").strip()
            or os.getenv("MARS_SUPABASE_SERVICE_ROLE_KEY", "").strip())
            and len(os.getenv("MARS_SESSION_SECRET", "").strip()) >= 32
        )
        ready = token_configured and public_url_valid and phone_number_valid
        return {
            "ok": True,
            "service": "mars-voice",
            "ready": ready,
            "twilio_auth_token_configured": token_configured,
            "public_base_url_valid": public_url_valid,
            "phone_number_configured": phone_number_valid,
            "phone_number": phone_number if phone_number_valid else None,
            "memory_configured": memory_configured,
        }

    return router
