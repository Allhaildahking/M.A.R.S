"""Twilio Conversation Relay adapter for the M.A.R.S. reasoning engine.

Copyright (c) 2026 Destiny Growrich.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from urllib.parse import parse_qsl, urlsplit, urlunsplit
from xml.sax.saxutils import quoteattr

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from twilio.request_validator import RequestValidator

from .core import Mars
from .tools import ToolPermission

logger = logging.getLogger(__name__)

MAX_VOICE_PROMPT_CHARS = 4000
MAX_VOICE_RESPONSE_CHARS = 3200

VOICE_INSTRUCTIONS = (
    "You are M.A.R.S. Voice, a concise telephone research assistant. "
    "Speak naturally and clearly. Keep answers suitable for listening, not reading. "
    "For current or factual research questions, use the available read-only web tools "
    "and explain the key findings and source names. Never invent sources or claim "
    "you completed an external action. If a question is broad, ask one focused "
    "clarifying question. Avoid markdown, tables, URLs read character by character, "
    "and long lists. Usually keep spoken answers under 120 words. Say URLs only when the "
    "caller explicitly asks for one."
)


def _public_base_url() -> str:
    value = os.getenv("MARS_PUBLIC_BASE_URL", "").strip().rstrip("/")
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or not parts.netloc
        or parts.username is not None
        or parts.password is not None
        or parts.path
        or parts.query
        or parts.fragment
    ):
        raise HTTPException(
            status_code=503,
            detail=(
                "MARS_PUBLIC_BASE_URL must be an HTTPS origin only, "
                "for example https://mars-voice.example.com."
            ),
        )
    return value


def _validator() -> RequestValidator:
    token = os.getenv("TWILIO_AUTH_TOKEN")
    if not token:
        raise HTTPException(status_code=503, detail="Twilio voice is not configured.")
    return RequestValidator(token)


def _validate_http_twilio_request(request: Request, body: bytes) -> None:
    validator = _validator()
    signature = request.headers.get("X-Twilio-Signature", "")
    base = _public_base_url()
    path = request.url.path
    query = request.url.query
    url = f"{base}{path}" + (f"?{query}" if query else "")
    params = dict(parse_qsl(body.decode("utf-8"), keep_blank_values=True))
    if not signature or not validator.validate(url, params, signature):
        raise HTTPException(status_code=403, detail="Invalid Twilio request signature.")


def _validate_websocket_twilio_request(websocket: WebSocket) -> bool:
    signature = websocket.headers.get("X-Twilio-Signature", "")
    if not signature:
        return False
    base = _public_base_url()
    base_parts = urlsplit(base)
    url = urlunsplit(("wss", base_parts.netloc, "/voice/ws", websocket.url.query, ""))
    return _validator().validate(url, {}, signature)


def _limit_spoken_text(value: str) -> str:
    """Keep phone responses bounded while ending on a readable boundary."""
    if len(value) <= MAX_VOICE_RESPONSE_CHARS:
        return value
    boundary = value.rfind(". ", 0, MAX_VOICE_RESPONSE_CHARS)
    if boundary >= int(MAX_VOICE_RESPONSE_CHARS * 0.65):
        return value[: boundary + 1] + " I can continue if you'd like."
    shortened = value[:MAX_VOICE_RESPONSE_CHARS].rsplit(" ", 1)[0].rstrip(" ,;:")
    return shortened + "... I can continue if you'd like."


def build_voice_router(get_mars: Callable[[], Mars]) -> APIRouter:
    """Build authenticated TwiML and Conversation Relay WebSocket routes."""
    router = APIRouter()

    @router.post("/voice/incoming")
    async def incoming_call(request: Request) -> Response:
        body = await request.body()
        _validate_http_twilio_request(request, body)
        base = _public_base_url()
        websocket_url = "wss://" + base.removeprefix("https://") + "/voice/ws"
        greeting = "Hello. This is M.A.R.S. Ask me a research question, and I'll investigate it."
        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response><Connect>"
            f"<ConversationRelay url={quoteattr(websocket_url)} "
            f"welcomeGreeting={quoteattr(greeting)} language=\"en-US\" "
            'interruptible="speech" applicationReconnect="true" />'
            "</Connect></Response>"
        )
        return Response(content=twiml, media_type="application/xml")

    @router.websocket("/voice/ws")
    async def conversation_relay(websocket: WebSocket) -> None:
        try:
            valid = _validate_websocket_twilio_request(websocket)
        except HTTPException:
            valid = False
        if not valid:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        session_id: str | None = None
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    logger.warning("Conversation Relay sent malformed JSON.")
                    continue

                if not isinstance(event, dict):
                    logger.warning("Conversation Relay sent a non-object event.")
                    continue

                event_type = event.get("type")
                if event_type == "setup":
                    session_id = str(event.get("sessionId") or event.get("callSid") or "")
                    if not session_id:
                        await websocket.send_text(json.dumps({
                            "type": "text",
                            "token": (
                                "I'm sorry, I couldn't establish this call session. "
                                "Please call again."
                            ),
                            "last": True,
                        }))
                    logger.info(
                        "Conversation Relay session connected (connection_type=%s).",
                        event.get("connectionType", "initial"),
                    )
                    continue

                if event_type == "interrupt":
                    # Twilio stops TTS playback. Remove the unheard assistant turn from history.
                    if session_id:
                        try:
                            conversation = get_mars().conversations.get(session_id)
                            if (
                                conversation.messages
                                and conversation.messages[-1].role == "assistant"
                            ):
                                conversation.messages.pop()
                        except KeyError:
                            logger.info("No stored conversation found for interrupted call.")
                    logger.info("Caller interrupted M.A.R.S. speech.")
                    continue

                if event_type == "prompt":
                    if not event.get("last", False):
                        continue
                    prompt = str(event.get("voicePrompt") or "").strip()
                    if not prompt:
                        continue
                    if not session_id:
                        session_id = str(event.get("callSid") or "voice-session")
                    if len(prompt) > MAX_VOICE_PROMPT_CHARS:
                        answer = (
                            "That's a lot to cover in one phone question. "
                            "Please split it into smaller questions, and I'll research them "
                            "one at a time."
                        )
                    else:
                        try:
                            answer = await run_in_threadpool(
                                get_mars().respond,
                                prompt,
                                conversation_id=session_id,
                                allowed_permissions={ToolPermission.READ},
                                extra_system_instructions=VOICE_INSTRUCTIONS,
                            )
                            answer = " ".join(answer.split())
                            if not answer:
                                answer = (
                                    "I couldn't form a useful answer to that. "
                                    "Could you ask it another way?"
                                )
                        except Exception:
                            logger.exception("M.A.R.S. voice turn failed.")
                            answer = (
                                "I'm having trouble researching that right now. "
                                "Please try again in a moment."
                            )
                    answer = _limit_spoken_text(answer)

                    await websocket.send_text(json.dumps({
                        "type": "text",
                        "token": answer,
                        "last": True,
                        "interruptible": True,
                    }))
                    continue

                if event_type == "error":
                    logger.warning(
                        "Conversation Relay reported an error: %s",
                        event.get("description", ""),
                    )
                    continue

        except WebSocketDisconnect:
            logger.info("Conversation Relay session disconnected.")
        except Exception:
            logger.exception("Unexpected Conversation Relay WebSocket failure.")
            try:
                await websocket.close(code=1011)
            except Exception:
                pass

    return router
