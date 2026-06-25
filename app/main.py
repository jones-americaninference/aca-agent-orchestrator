"""FastAPI entrypoint. Builds shared singletons onto ``app.state``.

Run locally:  uvicorn app.main:app --reload
"""

from __future__ import annotations

import logging

from fastapi import FastAPI

from app.agents.llm_client import AnthropicClient
from app.config import get_settings
from app.routes import github_webhook, health, tasks
from app.services.github_app import GitHubApp
from app.services.sandbox_manager import get_sandbox_manager
from app.services.task_store import TaskStore

logging.basicConfig(level=logging.INFO)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="ACA Agent Orchestrator", version="0.1.0")

    app.state.settings = settings
    app.state.store = TaskStore(settings.db_path)
    app.state.sandbox = get_sandbox_manager(settings)
    app.state.github = GitHubApp.from_settings(settings)
    app.state.llm = AnthropicClient(settings.anthropic_api_key) if settings.anthropic_api_key else None

    app.include_router(health.router)
    app.include_router(tasks.router)
    app.include_router(github_webhook.router)
    return app


app = create_app()
