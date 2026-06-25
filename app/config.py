"""Central configuration via pydantic-settings.

All values are read from the environment / a local ``.env`` file. Secrets
(API keys, the GitHub private key, the webhook secret) live here only at
runtime and are never written to the repo.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Claude ---
    anthropic_api_key: str = ""
    planner_model: str = "claude-opus-4-8"
    coder_model: str = "claude-sonnet-4-6"
    reviewer_model: str = "claude-opus-4-8"

    # --- GitHub App ---
    github_app_id: str = ""
    github_installation_id: str = ""
    github_webhook_secret: str = ""
    github_private_key_path: str = ""

    # --- Azure / ACA Sandboxes ---
    sandbox_mode: str = "fake"  # "real" | "fake"
    azure_subscription_id: str = ""
    aca_resource_group: str = "rg-aca-agent-platform-dev"
    aca_sandbox_group: str = "sg-agent-dev"
    aca_region: str = "eastus2"

    # --- Policy / safety ---
    allowed_repos: str = ""  # comma-separated owner/repo list
    auto_deploy: bool = False
    max_fix_iterations: int = 3
    max_task_runtime_minutes: int = 30
    max_sandboxes_per_task: int = 4
    preview_ttl_minutes: int = 60

    # --- Local state ---
    db_path: str = "./orchestrator.db"
    artifact_dir: str = "./artifacts"

    @property
    def allowed_repo_set(self) -> set[str]:
        return {r.strip() for r in self.allowed_repos.split(",") if r.strip()}

    def repo_is_allowed(self, full_name: str) -> bool:
        allowed = self.allowed_repo_set
        return not allowed or full_name in allowed


@lru_cache
def get_settings() -> Settings:
    return Settings()
