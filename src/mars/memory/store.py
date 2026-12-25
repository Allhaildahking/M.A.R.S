"""SQLite-backed persistent memory store.

Copyright (c) 2026 Destiny Growrich. All rights reserved.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

import sqlite3
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from threading import RLock
from typing import Any

from ..session_scope import current_data_scope
from .models import Memory


def _synchronized(method: Callable[..., Any]) -> Callable[..., Any]:
    """Serialize operations on the store's shared SQLite connection."""
    @wraps(method)
    def wrapper(self: "SQLiteMemoryStore", *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


class SQLiteMemoryStore:
    """Stores durable MARS memories in SQLite."""

    def __init__(self, database_path: str = "data/mars.db") -> None:
        self.database_path = database_path
        self._lock = RLock()
        if database_path != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._connection: sqlite3.Connection | None = sqlite3.connect(
            database_path,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        if self._connection is None:
            self._connection = sqlite3.connect(
                self.database_path,
                check_same_thread=False,
            )
            self._connection.row_factory = sqlite3.Row
        return self._connection

    def _initialize(self) -> None:
        connection = self._connect()
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id TEXT NOT NULL DEFAULT 'legacy',
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(memories)")
        }
        if "owner_id" not in columns:
            # Existing unowned rows are quarantined as legacy; they are never
            # exposed to an authenticated browser session.
            connection.execute(
                "ALTER TABLE memories ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'legacy'"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_owner_id ON memories(owner_id, id DESC)"
        )
        connection.commit()

    @_synchronized
    def add(self, content: str, category: str = "general") -> Memory:
        content = content.strip()
        if not content:
            raise ValueError("Memory content cannot be empty.")

        connection = self._connect()
        existing = connection.execute(
            """
            SELECT id, content, category
            FROM memories
            WHERE owner_id = ? AND LOWER(TRIM(content)) = LOWER(?)
            ORDER BY id DESC
            LIMIT 1
            """,
            (current_data_scope(), content),
        ).fetchone()
        if existing is not None:
            return Memory(
                id=existing["id"],
                content=existing["content"],
                category=existing["category"],
            )

        cursor = connection.execute(
            "INSERT INTO memories (owner_id, content, category) VALUES (?, ?, ?)",
            (current_data_scope(), content, category),
        )
        connection.commit()
        memory_id = cursor.lastrowid

        return Memory(id=memory_id, content=content, category=category)

    @_synchronized
    def search(self, query: str, limit: int = 5) -> list[Memory]:
        query = query.strip()
        if not query:
            return []

        terms = [term for term in query.lower().split() if term]
        if not terms:
            return []

        clauses = " OR ".join("LOWER(content) LIKE ?" for _ in terms)
        parameters = [f"%{term}%" for term in terms]

        connection = self._connect()
        rows = connection.execute(
            f"""
            SELECT id, content, category
            FROM memories
            WHERE owner_id = ? AND ({clauses})
            ORDER BY id DESC
            LIMIT ?
            """,
            [current_data_scope(), *parameters, limit],
        ).fetchall()

        return [
            Memory(id=row["id"], content=row["content"], category=row["category"])
            for row in rows
        ]

    @_synchronized
    def list_recent(self, limit: int = 20) -> list[Memory]:
        connection = self._connect()
        rows = connection.execute(
            """
            SELECT id, content, category
            FROM memories
            WHERE owner_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (current_data_scope(), limit),
        ).fetchall()

        return [
            Memory(id=row["id"], content=row["content"], category=row["category"])
            for row in rows
        ]

    @_synchronized
    def delete(self, memory_id: int) -> bool:
        connection = self._connect()
        cursor = connection.execute(
            "DELETE FROM memories WHERE id = ? AND owner_id = ?",
            (memory_id, current_data_scope()),
        )
        connection.commit()
        return cursor.rowcount > 0

    @_synchronized
    def delete_matching(self, query: str) -> list[Memory]:
        matches = self.search(query, limit=100)
        for memory in matches:
            if memory.id is not None:
                self.delete(memory.id)
        return matches

    @_synchronized
    def close(self) -> None:
        """Close the shared SQLite connection, if one exists."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def __enter__(self) -> "SQLiteMemoryStore":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
