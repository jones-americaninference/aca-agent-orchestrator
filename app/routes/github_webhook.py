"""GitHub webhook receiver: validates the signature, parses ``/agent fix``
comments, creates a task, and returns 202 quickly."""

from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, Request, Response

from app.models.task import Task
from app.pipeline import enqueue_task
from app.services.github_app import verify_signature

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/github")

SUPPORTED_COMMANDS = {"/agent fix"}


def parse_command(body: str | None) -> str | None:
    """Return the recognised command if the comment starts with one, else None."""
    if not body:
        return None
    first_line = body.strip().splitlines()[0].strip().lower()
    for cmd in SUPPORTED_COMMANDS:
        if first_line.startswith(cmd):
            return cmd
    return None


@router.post("/webhook", status_code=202)
async def webhook(request: Request, bg: BackgroundTasks) -> Response:
    settings = request.app.state.settings
    raw = await request.body()

    if not verify_signature(settings.github_webhook_secret, raw, request.headers.get("X-Hub-Signature-256")):
        return Response(status_code=401, content="invalid signature")

    event = request.headers.get("X-GitHub-Event", "")
    payload = await request.json()

    if event != "issue_comment" or payload.get("action") != "created":
        return Response(status_code=202, content="ignored")

    sender = payload.get("comment", {}).get("user", {}).get("login", "")
    if sender.endswith("[bot]"):
        return Response(status_code=202, content="ignored bot")

    command = parse_command(payload.get("comment", {}).get("body"))
    if not command:
        return Response(status_code=202, content="no command")

    repo = payload.get("repository", {}).get("full_name", "")
    if not settings.repo_is_allowed(repo):
        log.warning("ignoring command for disallowed repo %s", repo)
        return Response(status_code=202, content="repo not allowed")

    issue_number = payload.get("issue", {}).get("number")
    base_branch = payload.get("repository", {}).get("default_branch", "main")

    task = Task(repo=repo, issue_number=issue_number, command=command,
                base_branch=base_branch, sender=sender)
    request.app.state.store.create(task)
    enqueue_task(request.app, task, bg)
    log.info("created task %s from %s on %s#%s", task.id, sender, repo, issue_number)
    return Response(status_code=202, content=task.id)
