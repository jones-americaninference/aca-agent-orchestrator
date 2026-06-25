"""Planner agent: turns an issue into a safe implementation plan (no code)."""

from __future__ import annotations

from typing import Any

from app.agents.llm_client import LLMClient

PLANNER_SYSTEM = """You are Planner Agent for an autonomous coding platform.
Your job is to understand a GitHub issue and produce a safe implementation plan.
Do NOT edit code. Do NOT claim tests pass. Be concrete about which files to
inspect and how the fix will be validated.

Output JSON with exactly these keys:
  summary            (string)
  assumptions        (array of strings)
  files_to_inspect   (array of strings)
  test_strategy      (string)
  implementation_steps (array of strings)
  risk_level         ("low" | "medium" | "high")
  stop_conditions    (array of strings)
"""


def make_plan(
    *,
    llm: LLMClient,
    model: str,
    repo: str,
    issue_title: str,
    issue_body: str,
    failing_logs: str = "",
) -> dict[str, Any]:
    user = (
        f"Repository: {repo}\n"
        f"Issue title: {issue_title}\n"
        f"Issue body:\n{issue_body}\n\n"
        f"Failing test logs (if any):\n{failing_logs or '(none provided)'}\n"
    )
    return llm.complete_json(model=model, system=PLANNER_SYSTEM, user=user, effort="high")
