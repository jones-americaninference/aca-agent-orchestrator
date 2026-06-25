# aca-agent-orchestrator

Backend for the **autonomous coding-agent platform**. A GitHub issue comment
(`/agent fix`) triggers an end-to-end, no-human-in-the-loop pipeline:

```
issue comment → plan → code (in sandbox) → validate (clean sandbox)
   → draft PR → AI review → risk gate (auto-merge low-risk / human for the rest)
```

Claude runs in the orchestrator (the "brain"); **ACA Sandboxes** are disposable
execution workers. Model/GitHub credentials never enter a sandbox.

## Layout

```
app/
  main.py            FastAPI app + shared singletons on app.state
  config.py          pydantic-settings (env / .env)
  pipeline.py        glue: build deps, load policy, enqueue
  routes/            health, tasks (status + manual), github_webhook
  services/          task_store (SQLite), github_app, sandbox_manager, policy
  agents/            llm_client, planner, coder, validator, reviewer, fixer
  workers/           task_worker (the pipeline), janitor
  models/            Task + TaskStatus
tests/               offline tests (fake sandbox, no network)
```

## Run locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # fill in secrets; keep SANDBOX_MODE=fake to start
uvicorn app.main:app --reload
```

- Health: `GET http://localhost:8000/health`
- Tasks:  `GET /api/tasks`, `GET /api/tasks/{id}`, `POST /api/tasks/manual`
- Webhook: `POST /api/github/webhook` (validates `X-Hub-Signature-256`)

For real GitHub webhook delivery during local testing, expose the port with
`ngrok http 8000` and set that URL on the GitHub App.

## Test

```bash
pytest -q
```

Tests run fully offline: the sandbox is faked and no LLM is called.

## Safety model (key points)

- Secrets stay in the orchestrator/Key Vault, never in a sandbox.
- The validator uses a **fresh** sandbox — the coder's sandbox is never trusted.
- The AI reviewer is independent and **cannot pass a failed validation**.
- Bounded loops: `MAX_FIX_ITERATIONS`, `MAX_SANDBOXES_PER_TASK`, task timeout.
- **Risk gate:** with `AUTO_DEPLOY=false` (default) every PR waits for a human.
  With it on, only low-risk changes that touch no `sensitive_paths` auto-merge;
  everything else still stops for approval.

## Status

Scaffold / skeleton. Runnable, tested (health, webhook, task store, fake
sandbox, agents). The coder/fixer tool-loops and the deploy hook are wired but
need hardening against the live ACA Sandbox + GitHub before turning
`SANDBOX_MODE=real`.
