"""Non-sensitive readiness diagnostics for the M.A.R.S. voice integration.

Copyright (c) 2026 Destiny Growrich.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

from fastapi import APIRouter


def build_voice_status_router() -> APIRouter:
    """Expose configuration booleans without returning secrets or secret fragments."""
    router = APIRouter()

    @router.get("/voice/health")
    def voice_health() -> dict[str, bool | str]:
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
        phone_number = os.getenv("TWILIO_PHONE_NUMBER", "").strip()\n        phone_number_valid = bool(__import__("re").fullmatch(r"\\+[1-9]\\d{7,14}", phone_number))\n        ready = token_configured and public_url_valid and phone_number_valid
        return {
            "ok": True,
            "service": "mars-voice",
            "ready": ready,
            "twilio_auth_token_configured": token_configured,
            "public_base_url_valid": public_url_valid,\n            "phone_number_configured": phone_number_valid,\n            "phone_number": phone_number if phone_number_valid else None,
        }

    return router
