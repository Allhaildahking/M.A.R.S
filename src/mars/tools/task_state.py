"""Persistent approval-gated task plans with mandatory owner scoping."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from uuid import uuid4

from .planning import validate_task_plan


def _validate_owner(owner_id: str) -> str:
    if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 128:
        raise ValueError("A trusted, non-empty owner_id of at most 128 characters is required.")
    return owner_id.strip()


class TaskPlanStore:
    """Persist plans; every read or mutation requires the authenticated owner."""

    def __init__(self, database_path: str = "data/mars_tasks.db") -> None:
        self.database_path = database_path
        self._connection: sqlite3.Connection | None = None
        if database_path == ":memory:":
            self._connection = sqlite3.connect(database_path)
            self._connection.row_factory = sqlite3.Row
            self._connection.execute("PRAGMA foreign_keys = ON")
        else:
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        if self._connection is not None:
            return self._connection
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        connection = self._connect()
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS task_plans (
                id TEXT PRIMARY KEY,
                owner_id TEXT,
                goal TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'planned',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(task_plans)")
        }
        if "owner_id" not in columns:
            # Existing unowned plans remain inaccessible until explicitly migrated.
            connection.execute("ALTER TABLE task_plans ADD COLUMN owner_id TEXT")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS task_steps (
                plan_id TEXT NOT NULL REFERENCES task_plans(id) ON DELETE CASCADE,
                step_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                depends_on TEXT NOT NULL,
                requires_approval INTEGER NOT NULL DEFAULT 0,
                approval_granted INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                PRIMARY KEY (plan_id, step_id)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_task_plans_owner_created "
            "ON task_plans(owner_id, created_at DESC)"
        )
        connection.commit()

    def create_plan(
        self, arguments: dict[str, Any], *, owner_id: str
    ) -> dict[str, Any]:
        """Validate and persist a plan for a trusted authenticated principal."""
        owner = _validate_owner(owner_id)
        plan = validate_task_plan(arguments)
        plan_id = uuid4().hex
        connection = self._connect()
        try:
            connection.execute(
                "INSERT INTO task_plans (id, owner_id, goal) VALUES (?, ?, ?)",
                (plan_id, owner, plan.goal),
            )
            for position, step in enumerate(plan.steps):
                connection.execute(
                    """
                    INSERT INTO task_steps (
                        plan_id, step_id, position, title, description, depends_on,
                        requires_approval
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        plan_id, step.id, position, step.title, step.description,
                        json.dumps(list(step.depends_on)), int(step.requires_approval),
                    ),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        result = self.get_plan(plan_id, owner_id=owner)
        assert result is not None
        return result

    def get_plan(self, plan_id: str, *, owner_id: str) -> dict[str, Any] | None:
        owner = _validate_owner(owner_id)
        connection = self._connect()
        plan = connection.execute(
            """
            SELECT id, goal, status, created_at, updated_at
            FROM task_plans WHERE id = ? AND owner_id = ?
            """,
            (plan_id, owner),
        ).fetchone()
        if plan is None:
            return None
        rows = connection.execute(
            """
            SELECT step_id, title, description, depends_on, requires_approval,
                   approval_granted, status
            FROM task_steps WHERE plan_id = ? ORDER BY position
            """,
            (plan_id,),
        ).fetchall()
        steps = []
        completed = {row["step_id"] for row in rows if row["status"] == "completed"}
        for row in rows:
            dependencies = json.loads(row["depends_on"])
            dependencies_complete = all(item in completed for item in dependencies)
            approval_required = bool(row["requires_approval"])
            approved = bool(row["approval_granted"])
            steps.append({
                "id": row["step_id"],
                "title": row["title"],
                "description": row["description"],
                "depends_on": dependencies,
                "requires_approval": approval_required,
                "approval_granted": approved,
                "status": row["status"],
                "dependencies_complete": dependencies_complete,
                "ready_to_start": (
                    row["status"] == "pending"
                    and dependencies_complete
                    and (not approval_required or approved)
                ),
                "blocked_reason": (
                    "dependencies_incomplete"
                    if row["status"] == "pending" and not dependencies_complete
                    else "approval_required"
                    if row["status"] == "pending" and approval_required and not approved
                    else None
                ),
            })
        return {
            "id": plan["id"],
            "goal": plan["goal"],
            "status": plan["status"],
            "created_at": plan["created_at"],
            "updated_at": plan["updated_at"],
            "execution_policy": "approval_gated",
            "steps": steps,
        }

    def list_plans(
        self, *, owner_id: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        owner = _validate_owner(owner_id)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer from 1 to 100.")
        connection = self._connect()
        rows = connection.execute(
            """
            SELECT id FROM task_plans
            WHERE owner_id = ?
            ORDER BY created_at DESC, id DESC LIMIT ?
            """,
            (owner, limit),
        ).fetchall()
        return [
            plan for row in rows
            if (plan := self.get_plan(row["id"], owner_id=owner)) is not None
        ]

    def approve_step(
        self, plan_id: str, step_id: str, *, owner_id: str
    ) -> dict[str, Any]:
        """Record explicit owner approval; this does not execute the step."""
        owner = _validate_owner(owner_id)
        connection = self._connect()
        row = self._get_step(connection, plan_id, step_id, owner)
        if row["status"] != "pending":
            raise ValueError("Only pending steps can be approved.")
        if not row["requires_approval"]:
            raise ValueError("This step does not require approval.")
        connection.execute(
            """
            UPDATE task_steps SET approval_granted = 1
            WHERE plan_id = ? AND step_id = ?
              AND EXISTS (
                SELECT 1 FROM task_plans WHERE id = ? AND owner_id = ?
              )
            """,
            (plan_id, step_id, plan_id, owner),
        )
        connection.execute(
            "UPDATE task_plans SET updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND owner_id = ?",
            (plan_id, owner),
        )
        connection.commit()
        result = self.get_plan(plan_id, owner_id=owner)
        assert result is not None
        return result

    def start_step(
        self, plan_id: str, step_id: str, *, owner_id: str
    ) -> dict[str, Any]:
        """Mark a ready step in progress after checking owner and dependencies."""
        owner = _validate_owner(owner_id)
        connection = self._connect()
        row = self._get_step(connection, plan_id, step_id, owner)
        if row["status"] != "pending":
            raise ValueError("Only pending steps can be started.")
        dependencies = json.loads(row["depends_on"])
        for dependency in dependencies:
            dependency_row = self._get_step(connection, plan_id, dependency, owner)
            if dependency_row["status"] != "completed":
                raise ValueError(
                    f"Step '{step_id}' is blocked until dependency "
                    f"'{dependency}' is completed."
                )
        if row["requires_approval"] and not row["approval_granted"]:
            raise PermissionError(f"Step '{step_id}' requires explicit approval.")
        connection.execute(
            """
            UPDATE task_steps SET status = 'in_progress'
            WHERE plan_id = ? AND step_id = ?
              AND EXISTS (
                SELECT 1 FROM task_plans WHERE id = ? AND owner_id = ?
              )
            """,
            (plan_id, step_id, plan_id, owner),
        )
        connection.execute(
            """
            UPDATE task_plans SET status = 'in_progress',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND owner_id = ?
            """,
            (plan_id, owner),
        )
        connection.commit()
        result = self.get_plan(plan_id, owner_id=owner)
        assert result is not None
        return result

    def complete_step(
        self, plan_id: str, step_id: str, *, owner_id: str
    ) -> dict[str, Any]:
        """Mark a started step complete; no external action is performed."""
        owner = _validate_owner(owner_id)
        connection = self._connect()
        row = self._get_step(connection, plan_id, step_id, owner)
        if row["status"] != "in_progress":
            raise ValueError("Only in-progress steps can be completed.")
        connection.execute(
            """
            UPDATE task_steps SET status = 'completed'
            WHERE plan_id = ? AND step_id = ?
              AND EXISTS (
                SELECT 1 FROM task_plans WHERE id = ? AND owner_id = ?
              )
            """,
            (plan_id, step_id, plan_id, owner),
        )
        remaining = connection.execute(
            """
            SELECT COUNT(*) AS count FROM task_steps
            WHERE plan_id = ? AND status != 'completed'
            """,
            (plan_id,),
        ).fetchone()["count"]
        status = "completed" if remaining == 0 else "in_progress"
        connection.execute(
            """
            UPDATE task_plans SET status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND owner_id = ?
            """,
            (status, plan_id, owner),
        )
        connection.commit()
        result = self.get_plan(plan_id, owner_id=owner)
        assert result is not None
        return result

    @staticmethod
    def _get_step(
        connection: sqlite3.Connection,
        plan_id: str,
        step_id: str,
        owner_id: str,
    ) -> sqlite3.Row:
        row = connection.execute(
            """
            SELECT s.step_id, s.depends_on, s.requires_approval,
                   s.approval_granted, s.status
            FROM task_steps AS s
            INNER JOIN task_plans AS p ON p.id = s.plan_id
            WHERE s.plan_id = ? AND s.step_id = ? AND p.owner_id = ?
            """,
            (plan_id, step_id, owner_id),
        ).fetchone()
        if row is None:
            # Same response for missing and foreign-owned plans avoids an IDOR oracle.
            raise KeyError("Unknown task plan or step.")
        return row

    def close(self) -> None:
        """Close the dedicated in-memory database connection, if present."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def __enter__(self) -> TaskPlanStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
