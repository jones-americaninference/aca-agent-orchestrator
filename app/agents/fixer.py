"""Fixer agent: bounded loop that addresses validator/reviewer failures.

Reuses the coder's sandbox-backed tool surface but is seeded with the specific
failures to resolve, and is told to make minimal changes.
"""

from __future__ import annotations

from typing import Any

from app.agents.coder import CODER_SYSTEM, TOOLS, WORKDIR, _make_tool_handler
from app.agents.llm_client import LLMClient
from app.services.sandbox_manager import SandboxManager

FIXER_SYSTEM = (
    CODER_SYSTEM
    + "\n\nYou are now in FIX mode. You are given specific failures (validator "
    "output and/or reviewer findings). Make the MINIMAL change needed to resolve "
    "only those failures. Preserve the original intent and the existing tests. "
    "Stop if a failure appears unrelated or unsafe to fix automatically."
)


def run_fixer(
    *,
    llm: LLMClient,
    model: str,
    sandbox: SandboxManager,
    coder_sandbox_id: str,
    repo: str,
    validate_cmd: str,
    failure_logs: str,
    reviewer_findings: list[str] | None = None,
    max_iterations: int = 3,
) -> dict[str, Any]:
    handler = _make_tool_handler(sandbox, coder_sandbox_id)
    user = (
        f"The branch at {WORKDIR} failed validation or review.\n\n"
        f"Validator/failure logs:\n{failure_logs}\n\n"
        f"Reviewer findings:\n{reviewer_findings or '(none)'}\n\n"
        f"Resolve only these issues, then run `{validate_cmd}` until it passes."
    )
    summary = llm.run_tools(
        model=model,
        system=FIXER_SYSTEM,
        user=user,
        tools=TOOLS,
        tool_handler=handler,
        max_iterations=max_iterations * 3,
    )
    diff = sandbox.exec_command(coder_sandbox_id, f"cd {WORKDIR} && git diff").stdout
    final = sandbox.exec_command(coder_sandbox_id, f"cd {WORKDIR} && {validate_cmd}")
    return {
        "diff": diff,
        "summary": summary,
        "final_validate_exit": final.exit_code,
        "final_validate_output": (final.stdout + final.stderr)[-4000:],
    }
