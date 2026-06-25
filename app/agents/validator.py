"""Validator agent: deterministic, no LLM.

Creates a FRESH sandbox, checks out the agent's branch, and runs the repo's
configured install + validate commands. The coder's (dirty) sandbox is never
trusted for validation.
"""

from __future__ import annotations

from typing import Any

from app.services.policy import RepoPolicy
from app.services.sandbox_manager import SandboxManager


def validate_branch(
    *,
    sandbox: SandboxManager,
    policy: RepoPolicy,
    task_id: str,
    repo: str,
    branch: str,
    clone_url: str,
) -> dict[str, Any]:
    """Run install + validate in a clean sandbox. Returns a structured result.

    ``clone_url`` should already embed a short-lived token for the clone only
    (kept out of long-lived storage). The validator deletes its sandbox on the
    way out.
    """
    sid = sandbox.create_sandbox(purpose="validator", task_id=task_id, repo=repo)
    steps: list[dict[str, Any]] = []
    passed = True
    try:
        commands = (
            [f"git clone --branch {branch} {clone_url} /work", "cd /work"]
            + policy.install
            + policy.validate
        )
        for cmd in commands:
            run = f"cd /work && {cmd}" if not cmd.startswith(("git clone", "cd ")) else cmd
            out = sandbox.exec_command(sid, run, timeout_seconds=600)
            steps.append(
                {
                    "command": cmd,
                    "exit_code": out.exit_code,
                    "stdout": out.stdout[-4000:],
                    "stderr": out.stderr[-2000:],
                    "duration": out.duration,
                }
            )
            if out.exit_code != 0:
                passed = False
                break
    finally:
        sandbox.delete_sandbox(sid)

    return {
        "passed": passed,
        "validator_sandbox": sid,
        "steps": steps,
        "summary": "all validation commands passed"
        if passed
        else f"validation failed at step {len(steps)}",
    }
