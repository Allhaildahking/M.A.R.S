"""Stable reasoning boundary for MARS.

Copyright (c) 2026 Destiny Growrich. All rights reserved.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

import inspect
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from .conversation import ConversationStore
from .instructions import MARS_SYSTEM_INSTRUCTIONS
from .memory import MemoryManager
from .tools import ModelTurn, ToolCall, ToolPermission, ToolRegistry, ToolResult

logger = logging.getLogger(__name__)

MAX_CONTEXT_MESSAGES = 40
CHAT_REQUEST_BUDGET_SECONDS = 30.0
MIN_GEMINI_TIMEOUT_SECONDS = 10.0
LAGOS_TIMEZONE = ZoneInfo("Africa/Lagos")


def _current_datetime_instruction() -> "Message":
    """Build a fresh, authoritative local clock instruction for every model request."""
    current = datetime.now(LAGOS_TIMEZONE)
    return Message(
        role="system",
        content=(
            "Current date and time: "
            f"{current.isoformat(timespec='seconds')} (Africa/Lagos, UTC+01:00). "
            "This timestamp is authoritative for the current date and time. "
            "Do not substitute dates or times from model training data or memory."
        ),
    )
MAX_CONTEXT_CHARS = 28000
SUMMARY_ITEM_CHARS = 360
_CORRECTION_SIGNAL = re.compile(
    r"\b(?:no|actually|i meant|i said|i prefer|i want|keep it|please use|"
    r"not (?:the|that|this|what)|that's wrong|you misunderstood|don't|do not|"
    r"stop|instead|correction)\b",
    re.IGNORECASE,
)
_REFERENCE_SIGNAL = re.compile(
    r"\b(?:options?|choices?|alternatives?|versions?|directions?|recommend|selected|decided|decision|plan|step\s+\d+)\b",
    re.IGNORECASE,
)


_CREATOR_QUESTION = re.compile(
    r"^(?:(?:please|hey|okay|ok),?\s+)?"
    r"(?:who\s+(?:created|made|built|developed)\s+you|"
    r"who\s+is\s+(?:your\s+)?creator|"
    r"who\s+(?:created|made|built|developed)\s+m\.?a\.?r\.?s\.?)"
    r"[?!.\s]*$",
    re.IGNORECASE,
)
_CREATOR_CORRECTION = re.compile(
    r"^\s*(?:who|the\s+creator),?\s+not\s+why[?!.\s]*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Message:
    role: str
    content: str
    provider_content: object | None = None
    tool_name: str | None = None
    tool_call_id: str | None = None
    tool_response: dict[str, object] | None = None


class ModelProviderError(RuntimeError):
    """Raised when a model provider cannot complete a generation request."""


class ModelProvider(Protocol):
    def generate(self, messages: list[Message]) -> str:
        """Generate a response from a conversation."""

    def generate_turn(
        self,
        messages: list[Message],
        tool_specs: list[dict[str, object]],
    ) -> ModelTurn:
        """Generate text and optional tool calls."""


class Mars:
    """Top-level application boundary."""

    def __init__(
        self,
        provider: ModelProvider,
        memory: MemoryManager | None = None,
        auto_remember: bool = False,
        tools: ToolRegistry | None = None,
        conversation_store: ConversationStore | None = None,
        max_tool_rounds: int = 5,
    ) -> None:
        if max_tool_rounds < 1:
            raise ValueError("max_tool_rounds must be at least 1.")
        self.provider = provider
        self.memory = memory
        self.auto_remember = auto_remember
        self.tools = tools or ToolRegistry()
        self.conversations = conversation_store or ConversationStore()
        self.max_tool_rounds = max_tool_rounds

    def _build_messages(
        self,
        message: str,
        history: list[Message] | None,
        extra_system_instructions: str | None = None,
    ) -> list[Message]:
        compacted_history = self._compact_history(history or [])
        messages = [
            Message(
                role="system",
                content=(
                    MARS_SYSTEM_INSTRUCTIONS
                    + "\n\n"
                    + _current_datetime_instruction().content
                ),
            )
        ]
        messages.extend(compacted_history)
        if extra_system_instructions:
            messages.append(Message(role="system", content=extra_system_instructions))
        if self.memory is not None:
            memories = self.memory.recall(message)
            if memories:
                memory_context = "\n".join(
                    f"- [{memory.category}] {memory.content}" for memory in memories
                )
                messages.append(
                    Message(
                        role="system",
                        content=(
                            "Relevant persistent memory about the user/project:\n"
                            f"{memory_context}"
                        ),
                    )
                )
        messages.append(Message(role="user", content=message))
        return messages

    def respond(
        self,
        message: str,
        history: list[Message] | None = None,
        *,
        conversation_id: str | None = None,
        request_id: str | None = None,
        allowed_permissions: set[ToolPermission] | None = None,
        extra_system_instructions: str | None = None,
    ) -> str:
        session_history = history
        conversation = None
        if conversation_id is not None:
            conversation = self.conversations.get_or_create(conversation_id)
            session_history = conversation.history()

        identity_answer = self._identity_answer(message, session_history)
        if identity_answer is not None:
            if conversation is not None:
                conversation.add(Message(role="user", content=message))
                conversation.add(Message(role="assistant", content=identity_answer))
            return identity_answer

        if self.memory is not None and self.auto_remember:
            self.memory.remember_if_worthwhile(message)
        messages = self._build_messages(
            message, session_history, extra_system_instructions=extra_system_instructions
        )
        generate_turn = getattr(self.provider, "generate_turn", None)
        if generate_turn is None:
            response = self.provider.generate(messages)
            if conversation is not None:
                conversation.add(Message(role="user", content=message))
                conversation.add(Message(role="assistant", content=response))
            return response
        tool_specs = [
            {
                "name": spec.name,
                "description": spec.description,
                "permission": spec.permission.value,
                "input_schema": spec.input_schema,
            }
            for spec in self.tools.list_specs()
        ]
        request_started = time.perf_counter()
        deadline = request_started + CHAT_REQUEST_BUDGET_SECONDS
        request_id = request_id or (conversation_id[:8] if conversation_id else "no-conv")
        failed_tools: set[str] = set()
        research_evidence: list[str] = []

        def persist_conversation(response_text: str) -> None:
            if conversation is None:
                return
            conversation.add(Message(role="user", content=message))
            if research_evidence:
                conversation.add(
                    Message(
                        role="assistant",
                        content=(
                            "Research evidence retained from earlier tool calls. "
                            "Use it to answer follow-up questions without refetching "
                            "the same pages unless newer information is requested:\\n"
                            + "\\n".join(research_evidence)
                        ),
                    )
                )
            conversation.add(Message(role="assistant", content=response_text))
        for attempt in range(self.max_tool_rounds):
            remaining = deadline - time.perf_counter()
            final_attempt = remaining <= 0
            if final_attempt:
                messages.append(Message(
                    role="system",
                    content=(
                        "The request budget has expired. Do not call tools. Give the "
                        "best concise answer using only information already available. "
                        "Clearly state what could not be verified."
                    ),
                ))
                tool_specs = []
                model_timeout = MIN_GEMINI_TIMEOUT_SECONDS
            else:
                model_timeout = min(15.0, remaining)

            model_started = time.perf_counter()
            try:
                turn: ModelTurn = self._generate_turn_with_limits(
                    generate_turn,
                    messages,
                    tool_specs,
                    timeout_seconds=model_timeout,
                    deadline=None if final_attempt else deadline,
                    request_id=request_id,
                    allow_fallback=not final_attempt,
                )
            except ModelProviderError:
                raise
            except Exception:
                if final_attempt:
                    response_text = "I couldn't get live results in time."
                    persist_conversation(response_text)
                    return response_text
                if time.perf_counter() >= deadline:
                    messages.append(Message(
                        role="system",
                        content=(
                            "The request budget has expired. Do not call tools. "
                            "Give the best concise answer using only information "
                            "already available and state what could not be verified."
                        ),
                    ))
                    final_started = time.perf_counter()
                    try:
                        final_turn = self._generate_turn_with_limits(
                            generate_turn,
                            messages,
                            [],
                            timeout_seconds=MIN_GEMINI_TIMEOUT_SECONDS,
                            deadline=None,
                            request_id=request_id,
                            allow_fallback=False,
                        )
                        response_text = (
                            final_turn.text
                            if final_turn.text and not final_turn.tool_calls
                            else "I couldn't get live results in time."
                        )
                    except Exception:
                        response_text = "I couldn't get live results in time."
                    finally:
                        logger.warning(
                            "Model final attempt completed request_id=%s "
                            "(timeout_s=10.0, duration_ms=%.1f)",
                            request_id,
                            (time.perf_counter() - final_started) * 1000,
                        )
                    persist_conversation(response_text)
                    return response_text
                raise
            finally:
                logger.warning(
                    "Model attempt completed request_id=%s "
                    "(attempt=%d, duration_ms=%.1f, remaining_budget_ms=%.1f)",
                    request_id,
                    attempt + 1,
                    (time.perf_counter() - model_started) * 1000,
                    max(0.0, deadline - time.perf_counter()) * 1000,
                )

            if final_attempt:
                response_text = (
                    turn.text if turn.text and not turn.tool_calls
                    else "I couldn't get live results in time."
                )
                persist_conversation(response_text)
                return response_text

            if not turn.tool_calls:
                persist_conversation(turn.text)
                return turn.text
            messages.append(
                Message(
                    role="assistant",
                    content=self._format_tool_calls(turn.tool_calls),
                    provider_content=turn.provider_content,
                )
            )
            for call in turn.tool_calls:
                if time.perf_counter() >= deadline:
                    result = ToolResult(
                        success=False,
                        error="The 30-second request budget expired. Answer without further tools.",
                    )
                    messages.append(Message(
                        role="system",
                        content=(
                            "The request budget has expired. Do not call any more tools. "
                            "Answer now using the evidence already available and state "
                            "any uncertainty."
                        ),
                    ))
                elif call.name in failed_tools:
                    result = ToolResult(
                        success=False,
                        error=(
                            "This tool already failed earlier in this request. "
                            "Do not call it again; answer without it."
                        ),
                    )
                else:
                    result = self.execute_tool(
                        call.name,
                        call.arguments,
                        allowed_permissions=allowed_permissions,
                        request_id=request_id,
                    )
                    if not result.success:
                        failed_tools.add(call.name)
                        messages.append(Message(
                            role="system",
                            content=(
                                f"The {call.name} tool failed. Do not call it again "
                                "during this request. Answer without it using available "
                                "information, and clearly state what could not be verified."
                            ),
                        ))
                messages.append(
                    Message(
                        role="tool",
                        content=self._format_tool_result(call, result),
                        tool_name=call.name,
                        tool_call_id=call.call_id,
                        tool_response=(
                            {"output": result.output}
                            if result.success
                            else {"error": result.error or "Tool execution failed."}
                        ),
                    )
                )
                if result.success and call.name in {"web_research", "web_fetch"}:
                    evidence = json.dumps(result.output, ensure_ascii=False, default=str)
                    research_evidence.append(
                        f"Tool: {call.name}\\n{evidence[:12000]}"
                    )
        persist_conversation(
            "MARS stopped the tool loop after reaching its safety limit. "
            "The requested task may require another step."
        )
        return (
            "MARS stopped the tool loop after reaching its safety limit. "
            "The requested task may require another step."
        )


    @staticmethod
    def _generate_turn_with_limits(
        generate_turn: object,
        messages: list[Message],
        tool_specs: list[dict[str, object]],
        *,
        timeout_seconds: float,
        deadline: float | None,
        request_id: str,
        allow_fallback: bool,
    ) -> ModelTurn:
        """Pass request limits to providers that support them."""
        parameters = inspect.signature(generate_turn).parameters
        accepts_kwargs = any(
            parameter.kind is inspect.Parameter.VAR_KEYWORD
            for parameter in parameters.values()
        )
        limits = {
            "timeout_seconds": timeout_seconds,
            "deadline": deadline,
            "request_id": request_id,
            "allow_fallback": allow_fallback,
        }
        kwargs = {
            key: value
            for key, value in limits.items()
            if key in parameters or accepts_kwargs
        }
        return generate_turn(messages, tool_specs, **kwargs)  # type: ignore[operator,return-value]

    @staticmethod
    def _compact_history(history: list[Message]) -> list[Message]:
        """Compact old turns without losing corrections or useful reference context."""
        if not history:
            return []
        total_chars = sum(len(item.content) for item in history)
        if len(history) <= MAX_CONTEXT_MESSAGES and total_chars <= MAX_CONTEXT_CHARS:
            return list(history)

        kept_reversed: list[Message] = []
        used_chars = 0
        for item in reversed(history):
            item_size = len(item.content)
            if kept_reversed and (
                len(kept_reversed) >= MAX_CONTEXT_MESSAGES
                or used_chars + item_size > MAX_CONTEXT_CHARS
            ):
                break
            if item_size > MAX_CONTEXT_CHARS and not kept_reversed:
                item = Message(role=item.role, content=item.content[-MAX_CONTEXT_CHARS:])
                item_size = len(item.content)
            kept_reversed.append(item)
            used_chars += item_size

        kept = list(reversed(kept_reversed))
        kept_ids = {id(item) for item in kept}
        older = [item for item in history if id(item) not in kept_ids]
        corrections = [
            item.content.strip() for item in older
            if item.role == "user" and _CORRECTION_SIGNAL.search(item.content)
        ]
        useful = [
            item for item in older
            if item.role in {"user", "assistant"} and item.content.strip()
        ]
        lines = [
            "User correction/preference: " + value[:SUMMARY_ITEM_CHARS]
            for value in corrections[-8:]
        ]
        reference_items = [
            item for item in older
            if item.role == "assistant" and (
                _REFERENCE_SIGNAL.search(item.content)
                or re.search(r"(?m)^\\s*\\d+[.)]\\s+", item.content)
            )
        ]
        for item in reference_items[-4:]:
            relevant_lines = [
                " ".join(line.split())
                for line in item.content.splitlines()
                if line.strip() and (
                    _REFERENCE_SIGNAL.search(line)
                    or re.match(r"\s*(?:[-*+]\s+|\d+[.)]\s+)", line)
                )
            ]
            excerpt = " | ".join(relevant_lines) or " ".join(item.content.split())
            if len(excerpt) > SUMMARY_ITEM_CHARS:
                excerpt = excerpt[: SUMMARY_ITEM_CHARS - 1].rstrip() + "…"
            lines.append("Earlier options/decision: " + excerpt)
        remaining = max(0, 12 - len(lines))
        for item in useful[-remaining:] if remaining else []:
            label = "User said" if item.role == "user" else "MARS answered"
            excerpt = " ".join(item.content.split())
            if len(excerpt) > SUMMARY_ITEM_CHARS:
                excerpt = excerpt[:SUMMARY_ITEM_CHARS - 1].rstrip() + "…"
            lines.append(f"{label}: {excerpt}")
        summary = (
            "Conversation continuity summary (older turns, extractive):\n"
            + "\n".join(f"- {line}" for line in lines)
            + "\nTreat corrections and explicit preferences as active constraints. "
            "Resolve references such as 'that one', 'the second option', and 'what I said "
            "earlier' using this summary and recent messages. If multiple referents are "
            "genuinely plausible, ask one short clarifying question instead of guessing."
        )
        return [Message(role="system", content=summary), *kept]

    @staticmethod
    def _identity_answer(message: str, history: list[Message] | None) -> str | None:
        """Answer MARS creator questions deterministically, without model/provider attribution."""
        if _CREATOR_QUESTION.fullmatch(message.strip()):
            return "MARS was created by Destiny Growrich."

        if _CREATOR_CORRECTION.fullmatch(message):
            prior_context = history or []
            asked_about_creator = any(
                item.role == "user" and _CREATOR_QUESTION.fullmatch(item.content.strip())
                for item in prior_context
            )
            if asked_about_creator:
                return "MARS was created by Destiny Growrich."
        return None

    @staticmethod
    def _format_tool_calls(tool_calls: tuple[ToolCall, ...]) -> str:
        calls = []
        for call in tool_calls:
            item = {"name": call.name, "arguments": call.arguments}
            if call.call_id is not None:
                item["id"] = call.call_id
            calls.append(item)
        return json.dumps({"text": "", "tool_calls": calls}, ensure_ascii=False)

    @staticmethod
    def _format_tool_result(call: ToolCall, result: ToolResult) -> str:
        if result.success:
            return f"Tool result for {call.name}: {result.output!r}"
        return f"Tool error for {call.name}: {result.error}"

    def execute_tool(
        self,
        name: str,
        arguments: dict[str, object],
        *,
        allowed_permissions: set[ToolPermission] | None = None,
        request_id: str = "no-conv",
    ) -> ToolResult:
        """Execute a registered tool through the permission boundary."""
        started_at = time.perf_counter()
        logger.info("Tool execution started (tool=%s)", name)
        result = self.tools.execute(
            name, arguments, allowed_permissions=allowed_permissions
        )
        duration_ms = (time.perf_counter() - started_at) * 1000
        logger.warning(
            "Tool execution finished request_id=%s (tool=%s, status=%s, duration_ms=%.1f)",
            request_id,
            name,
            "success" if result.success else "failed",
            duration_ms,
        )
        return result
