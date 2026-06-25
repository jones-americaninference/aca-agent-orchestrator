import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.sandbox_manager import FakeSandboxManager
from app.services.task_store import TaskStore


@pytest.fixture
def app(tmp_path):
    application = create_app()
    db = str(tmp_path / "test.db")
    application.state.settings = Settings(
        github_webhook_secret="testsecret",
        allowed_repos="",  # empty => allow any repo in tests
        sandbox_mode="fake",
        db_path=db,
    )
    application.state.store = TaskStore(db)
    application.state.sandbox = FakeSandboxManager()
    application.state.llm = None  # pipeline no-ops without an LLM (offline tests)
    return application


@pytest.fixture
def client(app):
    return TestClient(app)
