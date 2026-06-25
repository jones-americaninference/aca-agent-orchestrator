"""SQLite-backed task store.

Tasks are persisted as a JSON blob keyed by id. This is intentionally simple
for the local POC; swap the backend for Postgres when moving to the cloud
without changing the public method signatures.
"""

from __future__ import annotations

import json
import sqlite3
import threading

from app.models.task import Task


class TaskStore:
    def __init__(self, db_path: str) -> None:
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id          TEXT PRIMARY KEY,
                repo        TEXT NOT NULL,
                status      TEXT NOT NULL,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL,
                data        TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def create(self, task: Task) -> Task:
        with self._lock:
            self._conn.execute(
                "INSERT INTO tasks (id, repo, status, created_at, updated_at, data) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    task.id,
                    task.repo,
                    task.status.value,
                    task.created_at,
                    task.updated_at,
                    task.model_dump_json(),
                ),
            )
            self._conn.commit()
        return task

    def save(self, task: Task) -> Task:
        task.touch()
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET status = ?, updated_at = ?, data = ? WHERE id = ?",
                (task.status.value, task.updated_at, task.model_dump_json(), task.id),
            )
            self._conn.commit()
        return task

    def get(self, task_id: str) -> Task | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT data FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return Task.model_validate_json(row[0]) if row else None

    def list(self, limit: int = 100) -> list[Task]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT data FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [Task.model_validate_json(r[0]) for r in rows]
