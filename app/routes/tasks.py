"""Task status API + manual task launcher (used by the dashboard)."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel

from app.models.task import Task
from app.pipeline import enqueue_task

router = APIRouter(prefix="/api")


@router.get("/tasks")
def list_tasks(request: Request) -> list[dict]:
    return [t.model_dump() for t in request.app.state.store.list()]


@router.get("/tasks/{task_id}")
def get_task(task_id: str, request: Request) -> dict:
    task = request.app.state.store.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task.model_dump()


class ManualTask(BaseModel):
    repo: str
    issue_number: int
    command: str = "/agent fix"
    base_branch: str = "main"
    operator_code: str | None = None


@router.post("/tasks/manual", status_code=202)
def create_manual_task(body: ManualTask, request: Request, bg: BackgroundTasks) -> dict:
    settings = request.app.state.settings
    if not settings.repo_is_allowed(body.repo):
        raise HTTPException(status_code=403, detail=f"repo {body.repo} not in ALLOWED_REPOS")
    task = Task(
        repo=body.repo, issue_number=body.issue_number,
        command=body.command, base_branch=body.base_branch, sender="manual",
    )
    request.app.state.store.create(task)
    enqueue_task(request.app, task, bg)
    return {"task_id": task.id, "status": task.status.value}
