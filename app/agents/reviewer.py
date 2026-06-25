"""Reviewer agent: an independent, skeptical critic of the agent's own PR.

Runs in a fresh LLM context (not the coder's) so it does not inherit the
coder's assumptions. It must not pass if validation failed.
"""

from __future__ import annotations

from typing import Any

from app.agents.llm_client import LLMClient

REVIEWER_SYSTEM = """You are Reviewer Agent. Review a pull request written by
another agent. Be skeptical. Focus on correctness, regression risk, security,
test quality, and hidden behavior changes. You must NOT approve if validation
failed.

Output JSON with exactly these keys:
  verdict            ("pass" | "changes_requested")
  risk_level         ("low" | "medium" | "high")
  blocking_findings  (array of strings)
  non_blocking_findings (array of strings)
  missing_tests      (array of strings)
  security_concerns  (array of strings)
  final_summary      (string)
"""


def review(
    *,
    llm: LLMClient,
    model: str,
    issue_title: str,
    plan: dict[str, Any] | None,
    diff: str,
    validation_passed: bool,
    validation_summary: str,
) -> dict[str, Any]:
    user = (
        f"Issue: {issue_title}\n"
        f"Plan: {plan}\n\n"
        f"Validation passed: {validation_passed}\n"
        f"Validation summary:\n{validation_summary}\n\n"
        f"Diff under review:\n{diff}\n"
    )
    result = llm.complete_json(model=model, system=REVIEWER_SYSTEM, user=user, effort="high")
    # Hard safety rule: a failed validation can never yield a pass.
    if not validation_passed:
        result["verdict"] = "changes_requested"
    return result
