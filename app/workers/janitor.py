"""Janitor: delete stale sandboxes labelled by the platform.

Run on an interval (or manually). Safety net for sandboxes that outlive their
task because of a crash mid-pipeline.
"""

from __future__ import annotations

import logging
import time

from app.services.sandbox_manager import OWNER_LABEL, SandboxManager

log = logging.getLogger(__name__)


def sweep(sandbox: SandboxManager, *, max_age_seconds: int = 3600) -> list[str]:
    """Delete platform-owned sandboxes older than ``max_age_seconds``.
    Returns the ids it deleted."""
    now = time.time()
    deleted: list[str] = []
    for sb in sandbox.list_sandboxes(labels={"created_by": OWNER_LABEL}):
        created = sb.get("created_at")
        age = (now - created) if isinstance(created, (int, float)) else max_age_seconds + 1
        if age > max_age_seconds:
            sandbox.delete_sandbox(sb["id"])
            deleted.append(sb["id"])
            log.info("janitor deleted stale sandbox %s (age=%.0fs)", sb["id"], age)
    return deleted
