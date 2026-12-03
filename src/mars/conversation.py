"""Short-term conversation state for MARS.

Copyright (c) 2026 Destiny Growrich.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import RLock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .core import Message


_CORRECTION_SIGNAL = re.compile(
    r"\b(?:no[, ]|actually|i meant|i said|i prefer|i want|keep it|please use|"
    r"not (?:the|that|this|what)|that's wrong|you misunderstood|don't|do not|"
    r"stop|instead|correction)\b",
    re.IGNORECASE,
)


@dataclass
class Conversation:
    """In-memory conversation session."""

    id: str
    messages: list[Message] = field(default_factory=list)
    max_messages: int = 120
    pinned_corrections: list[Message] = field(default_factory=list)

    def add(self, message: Message) -> None:
        if message.role == "user" and _CORRECTION_SIGNAL.search(message.content):
            self.pinned_corrections.append(message)
            self.pinned_corrections = self.pinned_corrections[-12:]
        self.messages.append(message)
        excess = len(self.messages) - self.max_messages
        if excess > 0:
            # Conversation history is user/assistant turn-oriented; evict whole pairs.
            remove_count = min(len(self.messages), excess + (excess % 2))
            del self.messages[:remove_count]

    def history(self) -> list[Message]:
        pinned_ids = {id(message) for message in self.pinned_corrections}
        return [
            *self.pinned_corrections,
            *(message for message in self.messages if id(message) not in pinned_ids),
        ]


class ConversationStore:
    """Thread-safe, bounded in-memory conversation sessions with idle expiry."""

    def __init__(
        self,
        *,
        max_conversations: int = 500,
        idle_ttl_seconds: float = 7200,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_conversations < 1:
            raise ValueError("max_conversations must be at least 1.")
        if idle_ttl_seconds <= 0:
            raise ValueError("idle_ttl_seconds must be greater than 0.")
        self.max_conversations = max_conversations
        self.idle_ttl_seconds = idle_ttl_seconds
        self._clock = clock
        self._conversations: dict[str, Conversation] = {}
        self._last_accessed: dict[str, float] = {}
        self._lock = RLock()

    def _prune_expired(self, now: float) -> int:
        expired = [
            conversation_id
            for conversation_id, accessed_at in self._last_accessed.items()
            if now - accessed_at >= self.idle_ttl_seconds
        ]
        for conversation_id in expired:
            self._conversations.pop(conversation_id, None)
            self._last_accessed.pop(conversation_id, None)
        return len(expired)

    def get_or_create(self, conversation_id: str) -> Conversation:
        normalized_id = conversation_id.strip()
        if not normalized_id:
            raise ValueError("conversation_id cannot be empty.")
        with self._lock:
            now = self._clock()
            self._prune_expired(now)
            conversation = self._conversations.get(normalized_id)
            if conversation is not None:
                self._last_accessed[normalized_id] = now
                return conversation
            if len(self._conversations) >= self.max_conversations:
                oldest_id = min(self._last_accessed, key=self._last_accessed.get)
                self._conversations.pop(oldest_id, None)
                self._last_accessed.pop(oldest_id, None)
            conversation = Conversation(id=normalized_id)
            self._conversations[normalized_id] = conversation
            self._last_accessed[normalized_id] = now
            return conversation

    def get(self, conversation_id: str) -> Conversation:
        with self._lock:
            now = self._clock()
            self._prune_expired(now)
            try:
                conversation = self._conversations[conversation_id]
            except KeyError as error:
                raise KeyError(f"Unknown conversation: {conversation_id}") from error
            self._last_accessed[conversation_id] = now
            return conversation

    def delete(self, conversation_id: str) -> None:
        with self._lock:
            self._conversations.pop(conversation_id, None)
            self._last_accessed.pop(conversation_id, None)
