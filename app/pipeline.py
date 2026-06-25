"""Glue between the HTTP layer and the worker: build Deps, load policy, enqueue."""

from __future__ import annotations

import logging

from fastapi import BackgroundTasks, FastAPI

from app.models.task import Task
from app.services.policy import RepoPolicy
from app.workers.task_worker import Deps, run_task

log = logging.getLogger(__name__)


def _load_policy(app: FastAPI, repo: str, ref: str) -> RepoPolicy:
    try:
        text = app.state.github.get_file_text(repo, "agent-platform.yml", ref)
    except Exception as exc:  # noqa: BLE001
        log.warning("could not load agent-platform.yml for %s: %s", repo, exc)
        text = None
    return RepoPolicy.from_yaml(text)


def _run(app: FastAPI, task: Task) -> None:
    if app.state.llm is None:
        log.error("no LLM client configured (ANTHROPIC_API_KEY unset); task %s left queued", task.id)
        return
    deps = Deps(
        settings=app.state.settings,
        store=app.state.store,
        sandbox=app.state.sandbox,
        github=app.state.github,
        llm=app.state.llm,
    )
    policy = _load_policy(app, task.repo, task.base_branch)
    run_task(task, deps, policy=policy)


def enqueue_task(app: FastAPI, task: Task, bg: BackgroundTasks) -> None:
    """Schedule the autonomous pipeline to run after the HTTP response is sent."""
    bg.add_task(_run, app, task)
