import hashlib
import hmac
import json


def _sig(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_webhook_rejects_bad_signature(client):
    r = client.post(
        "/api/github/webhook",
        content=b"{}",
        headers={"X-Hub-Signature-256": "sha256=deadbeef", "X-GitHub-Event": "issue_comment"},
    )
    assert r.status_code == 401


def test_webhook_creates_task_on_agent_fix(client, app):
    payload = {
        "action": "created",
        "comment": {"body": "/agent fix", "user": {"login": "alice"}},
        "issue": {"number": 7},
        "repository": {"full_name": "o/r", "default_branch": "main"},
    }
    body = json.dumps(payload).encode()
    r = client.post(
        "/api/github/webhook",
        content=body,
        headers={
            "X-Hub-Signature-256": _sig("testsecret", body),
            "X-GitHub-Event": "issue_comment",
            "Content-Type": "application/json",
        },
    )
    assert r.status_code == 202
    tasks = app.state.store.list()
    assert len(tasks) == 1
    assert tasks[0].repo == "o/r"
    assert tasks[0].issue_number == 7


def test_webhook_ignores_non_command_comment(client, app):
    payload = {
        "action": "created",
        "comment": {"body": "just a comment", "user": {"login": "alice"}},
        "issue": {"number": 1},
        "repository": {"full_name": "o/r", "default_branch": "main"},
    }
    body = json.dumps(payload).encode()
    r = client.post(
        "/api/github/webhook",
        content=body,
        headers={
            "X-Hub-Signature-256": _sig("testsecret", body),
            "X-GitHub-Event": "issue_comment",
            "Content-Type": "application/json",
        },
    )
    assert r.status_code == 202
    assert app.state.store.list() == []
