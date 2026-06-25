"""The autonomous pipeline: plan -> code -> validate -> PR -> review -> (fix) -> gate.

This is the brain of the platform. It is deliberately *not* interactive: a task
runs start to finish with no human in the loop, except at the final risk gate
where sensitive/high-risk changes stop for human approval (see ``_decide_gate``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.agents import coder, fixer, planner, reviewer, validator
from app.agents.llm_client import LLMClient
from app.config import Settings
from app.models.task import Task, TaskStatus
from app.services.github_app import GitHubApp
from app.services.policy import RepoPolicy
from app.services.sandbox_manager import SandboxManager
from app.services.task_store import TaskStore

log = logging.getLogger(__name__)


@dataclass
class Deps:
    settings: Settings
    store: TaskStore
    sandbox: SandboxManager
    github: GitHubApp
    llm: LLMClient


def _clone_url(github: GitHubApp, repo: str) -> str:
    """Short-lived tokenized clone URL. The token is for clone/push of this repo
    only; it is the one credential that enters the sandbox (POC tradeoff)."""
    token = github.installation_token()
    return f"https://x-access-token:{token}@github.com/{repo}.git"


def _decide_gate(settings: Settings, policy: RepoPolicy, plan: dict, changed_files: list[str]) -> str:
    """Return 'auto' (safe to merge/deploy) or 'human' (needs approval)."""
    if not settings.auto_deploy:
        return "human"
    if (plan or {}).get("risk_level") == "high":
        return "human"
    if policy.touches_sensitive_path(changed_files):
        return "human"
    return "auto"


def run_task(task: Task, deps: Deps, *, policy: RepoPolicy | None = None) -> Task:
    s, store, sandbox, github, llm = (
        deps.settings,
        deps.store,
        deps.sandbox,
        deps.github,
        deps.llm,
    )
    policy = policy or RepoPolicy()
    validate_cmd = policy.validate[0] if policy.validate else "pytest -q"
    branch = f"agent/issue-{task.issue_number}-{task.id}"
    task.branch = branch

    def _set(status: TaskStatus, step: str) -> None:
        task.status, task.current_step = status, step
        store.save(task)
        log.info("task %s -> %s (%s)", task.id, status.value, step)

    try:
        issue = github.get_issue(task.repo, task.issue_number)
        issue_title, issue_body = issue.get("title", ""), issue.get("body", "") or ""

        # 1. Plan
        _set(TaskStatus.PLANNING, "planner")
        task.plan = planner.make_plan(
            llm=llm, model=s.planner_model, repo=task.repo,
            issue_title=issue_title, issue_body=issue_body,
        )
        store.save(task)

        # 2. Code (in coder sandbox)
        _set(TaskStatus.CODING, "coder")
        clone = _clone_url(github, task.repo)
        coded = coder.run_coder(
            llm=llm, model=s.coder_model, sandbox=sandbox, task_id=task.id,
            repo=task.repo, branch=branch, clone_url=clone,
            issue_title=issue_title, issue_body=issue_body, plan=task.plan,
            validate_cmd=validate_cmd, max_iterations=s.max_fix_iterations,
        )
        task.sandbox_ids.append(coded["coder_sandbox"])
        store.save(task)

        # 3. Validate in a CLEAN sandbox (push branch first so it's reachable)
        _set(TaskStatus.VALIDATING, "validator")
        sandbox.exec_command(coded["coder_sandbox"], f"cd /work && git commit -am 'agent fix' && git push origin {branch}")
        result = validator.validate_branch(
            sandbox=sandbox, policy=policy, task_id=task.id, repo=task.repo,
            branch=branch, clone_url=clone,
        )
        task.validation_result = result
        if result["validator_sandbox"]:
            task.sandbox_ids.append(result["validator_sandbox"])
        store.save(task)

        # 4. Bounded fixer loop if validation failed
        iterations = 0
        while not result["passed"] and iterations < s.max_fix_iterations:
            iterations += 1
            fixed = fixer.run_fixer(
                llm=llm, model=s.coder_model, sandbox=sandbox,
                coder_sandbox_id=coded["coder_sandbox"], repo=task.repo,
                validate_cmd=validate_cmd, failure_logs=result["summary"],
            )
            sandbox.exec_command(coded["coder_sandbox"], f"cd /work && git commit -am 'agent fix iter {iterations}' && git push origin {branch}")
            result = validator.validate_branch(
                sandbox=sandbox, policy=policy, task_id=task.id, repo=task.repo,
                branch=branch, clone_url=clone,
            )
            task.validation_result = result
            coded["diff"] = fixed["diff"]
            store.save(task)

        if not result["passed"]:
            _set(TaskStatus.FAILED, f"validation failed after {iterations} fix attempts")
            return task

        # 5. Open draft PR
        _set(TaskStatus.PR_CREATED, "pull_request")
        pr = github.create_pull_request(
            task.repo, title=f"[agent] {issue_title}", head=branch, base=task.base_branch,
            body=f"Fixes #{task.issue_number}\n\n{coded['summary']}\n\n_Validation passed in a clean sandbox._",
            draft=True,
        )
        task.pr_url, task.pr_number = pr.get("html_url"), pr.get("number")
        store.save(task)

        # 6. Independent AI review
        _set(TaskStatus.REVIEWING, "reviewer")
        task.ai_review_result = reviewer.review(
            llm=llm, model=s.reviewer_model, issue_title=issue_title, plan=task.plan,
            diff=coded["diff"], validation_passed=True, validation_summary=result["summary"],
        )
        store.save(task)

        # 7. Risk gate
        changed = [ln[6:] for ln in coded["diff"].splitlines() if ln.startswith("+++ b/")]
        gate = _decide_gate(s, policy, task.plan or {}, changed)
        if task.ai_review_result.get("verdict") != "pass" or gate == "human":
            _set(TaskStatus.NEEDS_HUMAN, f"awaiting human approval (gate={gate})")
        else:
            # auto-deploy path — TODO: invoke deploy via a host-side credentialed tool
            _set(TaskStatus.COMPLETED, "auto-approved (low risk, all checks green)")
        return task

    except Exception as exc:  # noqa: BLE001
        log.exception("task %s crashed", task.id)
        task.logs_summary = f"{type(exc).__name__}: {exc}"
        _set(TaskStatus.FAILED, "exception")
        return task
    finally:
        # Best-effort: tear down this task's sandboxes.
        for sid in task.sandbox_ids:
            sandbox.delete_sandbox(sid)
