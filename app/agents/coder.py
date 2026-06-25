"""Coder agent: edits code and runs tests inside a disposable coder sandbox.

The LLM only ever acts through the sandbox-backed tools below — it never gets
cloud credentials. The loop is bounded; it stops when the validate command
passes or after ``max_iterations``.
"""

from __future__ import annotations

from typing import Any

from app.agents.llm_client import LLMClient
from app.services.sandbox_manager import SandboxManager

CODER_SYSTEM = """You are Coder Agent. You may inspect and edit repository files
ONLY through the provided tools. Make the smallest safe change that satisfies
the issue. Run the tests after editing. Do not weaken tests, skip validation,
disable security checks, or hide failures. When the tests pass, stop and give a
one-paragraph summary of what you changed.
"""

# Tool surface exposed to the model. Each maps to a sandbox operation.
TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_files",
        "description": "List files under a path in the repo (defaults to repo root).",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
        },
    },
    {
        "name": "read_file",
        "description": "Read a file from the repo.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Overwrite a file in the repo with new contents.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    },
    {
        "name": "run_command",
        "description": "Run a shell command in the repo working directory (e.g. the test command).",
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
    {
        "name": "git_diff",
        "description": "Show the current uncommitted diff.",
        "input_schema": {"type": "object", "properties": {}},
    },
]

WORKDIR = "/work"


def _make_tool_handler(sandbox: SandboxManager, sid: str):
    def handler(name: str, args: dict[str, Any]) -> str:
        if name == "list_files":
            path = args.get("path", ".")
            return sandbox.exec_command(sid, f"cd {WORKDIR} && ls -la {path}").stdout
        if name == "read_file":
            return sandbox.exec_command(sid, f"cd {WORKDIR} && cat {args['path']}").stdout
        if name == "write_file":
            sandbox.write_file(sid, f"{WORKDIR}/{args['path']}", args["content"])
            return f"wrote {args['path']}"
        if name == "run_command":
            out = sandbox.exec_command(sid, f"cd {WORKDIR} && {args['command']}")
            return f"exit={out.exit_code}\nstdout:\n{out.stdout}\nstderr:\n{out.stderr}"
        if name == "git_diff":
            return sandbox.exec_command(sid, f"cd {WORKDIR} && git diff").stdout
        return f"unknown tool: {name}"

    return handler


def run_coder(
    *,
    llm: LLMClient,
    model: str,
    sandbox: SandboxManager,
    task_id: str,
    repo: str,
    branch: str,
    clone_url: str,
    issue_title: str,
    issue_body: str,
    plan: dict[str, Any] | None,
    validate_cmd: str,
    max_iterations: int = 3,
) -> dict[str, Any]:
    """Create the coder sandbox, clone the repo on a fresh branch, and run the
    bounded edit/test loop. Returns the patch and a summary."""
    sid = sandbox.create_sandbox(purpose="coder", task_id=task_id, repo=repo)

    # Clone + branch. NOTE: clone_url embeds a short-lived token (clone only).
    setup = [
        f"git clone {clone_url} {WORKDIR}",
        f"cd {WORKDIR} && git checkout -b {branch}",
        f"cd {WORKDIR} && git config user.email agent@platform && git config user.name 'agent-platform'",
    ]
    for cmd in setup:
        sandbox.exec_command(sid, cmd)

    handler = _make_tool_handler(sandbox, sid)
    user = (
        f"Repository {repo} is checked out at {WORKDIR} on branch {branch}.\n"
        f"Issue: {issue_title}\n{issue_body}\n\n"
        f"Plan: {plan}\n\n"
        f"Fix the issue, then run `{validate_cmd}` until it passes. "
        f"Use the tools; do not assume file contents."
    )
    summary = llm.run_tools(
        model=model,
        system=CODER_SYSTEM,
        user=user,
        tools=TOOLS,
        tool_handler=handler,
        max_iterations=max_iterations * 3,
    )

    diff = sandbox.exec_command(sid, f"cd {WORKDIR} && git diff").stdout
    final = sandbox.exec_command(sid, f"cd {WORKDIR} && {validate_cmd}")
    return {
        "coder_sandbox": sid,
        "diff": diff,
        "summary": summary,
        "final_validate_exit": final.exit_code,
        "final_validate_output": (final.stdout + final.stderr)[-4000:],
    }
