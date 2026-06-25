"""Task model and status enum for the autonomous pipeline."""

from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    QUEUED = "queued"
    PLANNING = "planning"
    CODING = "coding"
    VALIDATING = "validating"
    PR_CREATED = "pr_created"
    REVIEWING = "reviewing"
    NEEDS_HUMAN = "needs_human"
    FAILED = "failed"
    COMPLETED = "completed"


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


class Task(BaseModel):
    """One unit of autonomous work, triggered by a GitHub issue/comment."""

    id: str = Field(default_factory=_new_id)
    repo: str  # owner/name
    issue_number: int
    command: str = "/agent fix"
    base_branch: str = "main"
    sender: str = ""

    status: TaskStatus = TaskStatus.QUEUED
    current_step: str = ""

    # Filled in as the pipeline progresses.
    plan: dict[str, Any] | None = None
    branch: str | None = None
    pr_url: str | None = None
    pr_number: int | None = None
    sandbox_ids: list[str] = Field(default_factory=list)
    validation_result: dict[str, Any] | None = None
    ai_review_result: dict[str, Any] | None = None
    logs_summary: str = ""

    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)

    def touch(self) -> None:
        self.updated_at = time.time()
