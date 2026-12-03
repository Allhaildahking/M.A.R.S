"""Short-term conversation state for MARS.

Copyright (c) 2026 Destiny Growrich.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .core import Message


_CORRECTION_SIGNAL = re.compile(
    r"\b(?:no|actually|i meant|i said|i prefer|i want|keep it|please use|"
    r"not (?:the|that|this|what)|that's wrong|you misunderstood|don't|do not|"
    r"stop|instead|correction)\\b",
    re.IGNORECASE,
)


@dataclass
class Conversation:
    """A bounded conversation transcript with durable correction pins."""

    id: str
    messages: list[Message] = field(default_factory=list)
    max_messages: int = 120
    pinned_corrections: list[Message] = field(default_factory=list)
    on_change: Callable[[Conversation], None] | None = field(default=None, repr=False)

    def add(self, message: Message) -> None:
        if message.role == "user" and _CORRECTION_SIGNAL.search(message.content):
            self.pinned_corrections.append(message)
            self.pinned_corrections = self.pinned_corrections[-12:]
        self.messages.append(message)
        excess = len(self.messages) - self.max_messages
        if excess > 0:
            remove_count = min(len(self.messages), excess + (excess % 2))
            del self.messages[:remove_count]
        if self.on_change is not None:
            self.on_change(self)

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


class SQLiteConversationStore(ConversationStore):
    """SQLite-backed conversation store for a single persistent backend instance.

    Use a persistent disk path on the hosting platform. SQLite files on ephemeral
    container storage are not durable, and a local SQLite file must not be shared
    between multiple application instances.
    """

    def __init__(
        self,
        database_path: str,
        *,
        max_conversations: int = 500,
        idle_ttl_seconds: float = 7200,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not database_path.strip() or database_path == ":memory:":
            raise ValueError("database_path must be a persistent file path.")
        self.database_path = database_path
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        super().__init__(
            max_conversations=max_conversations,
            idle_ttl_seconds=idle_ttl_seconds,
            clock=clock,
        )
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    accessed_at REAL NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    conversation_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (conversation_id, sequence),
                    FOREIGN KEY (conversation_id)
                        REFERENCES conversations(conversation_id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_pins (
                    conversation_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    transcript_sequence INTEGER,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    PRIMARY KEY (conversation_id, sequence),
                    FOREIGN KEY (conversation_id)
                        REFERENCES conversations(conversation_id) ON DELETE CASCADE
                )
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _persist(self, conversation: Conversation) -> None:
        pinned_ids = {id(item) for item in conversation.pinned_corrections}
        now = self._clock()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO conversations(conversation_id, accessed_at)
                VALUES (?, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET accessed_at=excluded.accessed_at
                """,
                (conversation.id, now),
            )
            connection.execute(
                "DELETE FROM conversation_messages WHERE conversation_id=?",
                (conversation.id,),
            )
            connection.executemany(
                """
                INSERT INTO conversation_messages
                    (conversation_id, sequence, role, content, pinned)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        conversation.id,
                        index,
                        item.role,
                        item.content,
                        int(id(item) in pinned_ids),
                    )
                    for index, item in enumerate(conversation.messages)
                ],
            )
            connection.execute(
                "DELETE FROM conversation_pins WHERE conversation_id=?",
                (conversation.id,),
            )
            transcript_positions = {
                id(item): index for index, item in enumerate(conversation.messages)
            }
            connection.executemany(
                """
                INSERT INTO conversation_pins
                    (conversation_id, sequence, transcript_sequence, role, content)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        conversation.id,
                        index,
                        transcript_positions.get(id(item)),
                        item.role,
                        item.content,
                    )
                    for index, item in enumerate(conversation.pinned_corrections)
                ],
            )
        self._last_accessed[conversation.id] = now

    def _load(self, conversation_id: str) -> Conversation | None:
        from .core import Message

        with self._connect() as connection:
            row = connection.execute(
                "SELECT accessed_at FROM conversations WHERE conversation_id=?",
                (conversation_id,),
            ).fetchone()
            if row is None:
                return None
            rows = connection.execute(
                """
                SELECT role, content
                FROM conversation_messages
                WHERE conversation_id=?
                ORDER BY sequence
                """,
                (conversation_id,),
            ).fetchall()
            pins = connection.execute(
                """
                SELECT transcript_sequence, role, content
                FROM conversation_pins
                WHERE conversation_id=?
                ORDER BY sequence
                """,
                (conversation_id,),
            ).fetchall()
        messages = [Message(role=row["role"], content=row["content"]) for row in rows]
        conversation = Conversation(
            id=conversation_id,
            messages=messages,
            pinned_corrections=[
                messages[pin["transcript_sequence"]]
                if pin["transcript_sequence"] is not None
                else Message(role=pin["role"], content=pin["content"])
                for pin in pins
            ],
            on_change=self._persist,
        )
        self._last_accessed[conversation_id] = float(row["accessed_at"])
        return conversation

    def _prune_expired(self, now: float) -> int:
        removed = super()._prune_expired(now)
        cutoff = now - self.idle_ttl_seconds
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM conversations WHERE accessed_at <= ?",
                (cutoff,),
            )
            removed += cursor.rowcount
        return removed

    def get_or_create(self, conversation_id: str) -> Conversation:
        normalized_id = conversation_id.strip()
        if not normalized_id:
            raise ValueError("conversation_id cannot be empty.")
        with self._lock:
            now = self._clock()
            self._prune_expired(now)
            conversation = self._conversations.get(normalized_id)
            if conversation is None:
                conversation = self._load(normalized_id)
            if conversation is not None:
                conversation.on_change = self._persist
                self._conversations[normalized_id] = conversation
                self._last_accessed[normalized_id] = now
                self._persist(conversation)
                return conversation
            if len(self._conversations) >= self.max_conversations:
                oldest_id = min(self._last_accessed, key=self._last_accessed.get)
                self.delete(oldest_id)
            conversation = Conversation(
                id=normalized_id,
                on_change=self._persist,
            )
            self._conversations[normalized_id] = conversation
            self._last_accessed[normalized_id] = now
            self._persist(conversation)
            return conversation

    def get(self, conversation_id: str) -> Conversation:
        with self._lock:
            now = self._clock()
            self._prune_expired(now)
            conversation = self._conversations.get(conversation_id)
            if conversation is None:
                conversation = self._load(conversation_id)
            if conversation is None:
                raise KeyError(f"Unknown conversation: {conversation_id}")
            conversation.on_change = self._persist
            self._conversations[conversation_id] = conversation
            self._last_accessed[conversation_id] = now
            self._persist(conversation)
            return conversation

    def delete(self, conversation_id: str) -> None:
        with self._lock:
            self._conversations.pop(conversation_id, None)
            self._last_accessed.pop(conversation_id, None)
            with self._connect() as connection:
                connection.execute(
                    "DELETE FROM conversations WHERE conversation_id=?",
                    (conversation_id,),
                )
