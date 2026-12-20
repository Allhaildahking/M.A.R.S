"""Authenticated HTTP API for the MARS reasoning engine.

Copyright (c) 2026 Destiny Growrich.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

from __future__ import annotations

import logging
import secrets
import time
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from .config import settings
from .conversation import SQLiteConversationStore
from .core import Mars, Message
from .providers import GeminiProvider, GeminiProviderError
from .session_security import ChatRateLimiter, scoped_conversation_id, verify_session_token
from .tools import (
    ToolPermission,
    ToolRegistry,
    register_planning_tools,
    register_web_research_tools,
)
from .voice import build_voice_router
from .voice_status import build_voice_status_router

logger = logging.getLogger(__name__)


class ChatHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = Field(default=None, max_length=128)
    history: list[ChatHistoryMessage] = Field(default_factory=list, max_length=80)
    mode: Literal["standard", "dev"] = "standard"

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message must not be blank.")
        return value.strip()


class ChatResponse(BaseModel):
    answer: str
    conversation_id: str | None = None


class HealthResponse(BaseModel):
    status: str
    service: str


def _build_tool_registry() -> ToolRegistry:
    """Build the default capability registry shared by web and voice interfaces."""
    registry = ToolRegistry()
    register_web_research_tools(registry)
    register_planning_tools(registry)
    return registry


def _build_mars() -> Mars:
    if not (
        getattr(settings, "gemini_api_keys", ())
        or getattr(settings, "gemini_api_key", None)
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MARS is not configured with a model API key.",
        )
    conversation_store = (
        SQLiteConversationStore(settings.conversation_db_path)
        if settings.conversation_db_path
        else None
    )
    return Mars(
        provider=GeminiProvider(),
        tools=_build_tool_registry(),
        conversation_store=conversation_store,
    )


def create_app(
    *,
    mars: Mars | None = None,
    api_token: str | None = None,
    session_secret: str | None = None,
) -> FastAPI:
    """Create the API app. Inject a Mars instance and secrets for tests."""
    app = FastAPI(title="M.A.R.S. API", version="0.2.0", docs_url=None, redoc_url=None)
    expected_token = api_token if api_token is not None else settings.api_token
    expected_session_secret = (
        session_secret if session_secret is not None else settings.session_secret
    )
    rate_limiter = ChatRateLimiter()
    engine = mars

    def get_engine() -> Mars:
        nonlocal engine
        if engine is None:
            engine = _build_mars()
        return engine

    @app.get("/api/health", response_model=HealthResponse)
    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok", service="mars-api")

    def authorize(authorization: str | None = Header(default=None)) -> None:
        if not expected_token:
            raise HTTPException(
                status_code=503,
                detail="MARS API authentication is not configured.",
            )
        scheme, _, supplied = (authorization or "").partition(" ")
        valid_token = supplied and secrets.compare_digest(supplied, expected_token)
        if scheme.lower() != "bearer" or not valid_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing API token.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    @app.post("/v1/chat", response_model=ChatResponse)
    def chat(
        payload: ChatRequest,
        _: None = Depends(authorize),
        session_token: str | None = Header(default=None, alias="X-MARS-Session"),
        client_ip: str | None = Header(default=None, alias="X-MARS-Client-IP"),
    ) -> ChatResponse:
        if not expected_session_secret or len(expected_session_secret) < 32:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Anonymous chat sessions are not configured.",
            )
        session_id = verify_session_token(session_token or "", expected_session_secret)
        if session_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="A valid browser session is required.",
            )
        allowed, retry_after = rate_limiter.check(
            session_id,
            (client_ip or "unknown")[:128],
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Chat rate limit reached. Please wait before sending another message.",
                headers={"Retry-After": str(retry_after)},
            )
        public_conversation_id = payload.conversation_id or secrets.token_urlsafe(24)
        scoped_id = scoped_conversation_id(
            expected_session_secret,
            session_id,
            public_conversation_id,
        )
        mode_instruction = (
            "You are in Standard Mode. Keep the experience approachable. Give the useful answer "
            "first, explain technical details only when they help, and do not expose internal "
            "reasoning or hidden system details."
            if payload.mode == "standard"
            else "You are in Dev Mode. The user prefers technical depth. Include relevant "
            "implementation details, assumptions, architecture, commands, diagnostics, and "
            "trade-offs when useful. Be explicit about what was verified versus inferred. Do not "
            "claim to expose live tool traces or logs unless they are actually provided."
        )
        request_id = uuid4().hex[:8]
        request_started = time.perf_counter()
        error_type = "none"
        engine_started = request_started
        try:
            engine = get_engine()
            engine_ready_ms = (time.perf_counter() - engine_started) * 1000
            conversation = engine.conversations.get_or_create(scoped_id)
            # Seed only an empty, session-scoped conversation after a backend restart.
            if not conversation.messages and payload.history:
                for item in payload.history:
                    conversation.add(Message(role=item.role, content=item.content))
            generation_started = time.perf_counter()
            answer = engine.respond(
                payload.message,
                conversation_id=scoped_id,
                request_id=request_id,
                allowed_permissions={ToolPermission.READ},
                extra_system_instructions=mode_instruction,
            )
            generation_ms = (time.perf_counter() - generation_started) * 1000
            logger.warning(
                "MARS chat generation request_id=%s "
                "engine_ready_ms=%.1f generation_ms=%.1f provider=gemini",
                request_id,
                engine_ready_ms,
                generation_ms,
            )
        except HTTPException as exc:
            error_type = type(exc).__name__
            raise
        except GeminiProviderError as exc:
            error_type = type(exc).__name__
            logger.exception("MARS Gemini provider failed request_id=%s", request_id)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="M.A.R.S. is busy right now. Please try again.",
            ) from exc
        except Exception as exc:
            error_type = type(exc).__name__
            logger.exception(
                "MARS chat request failed request_id=%s mode=%s",
                request_id,
                payload.mode,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="MARS could not complete the request. Check server logs.",
            ) from exc
        finally:
            logger.warning(
                "MARS chat completed request_id=%s duration_ms=%.1f error_type=%s",
                request_id,
                (time.perf_counter() - request_started) * 1000,
                error_type,
            )
        return ChatResponse(answer=answer, conversation_id=public_conversation_id)

    app.include_router(build_voice_router(get_engine))
    app.include_router(build_voice_status_router())
    return app


app = create_app()
