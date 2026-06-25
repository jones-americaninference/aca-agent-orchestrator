"""GitHub App integration: webhook verification + installation-token REST client.

The App holds repo write access; the orchestrator (never the sandbox) uses it
to comment on issues, push branches, open PRs, and post check runs.
"""

from __future__ import annotations

import hashlib
import hmac
import time

import httpx
import jwt

API = "https://api.github.com"


def verify_signature(secret: str, body: bytes, signature_header: str | None) -> bool:
    """Validate the ``X-Hub-Signature-256`` header against the raw body."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


class GitHubApp:
    def __init__(self, app_id: str, installation_id: str, private_key_pem: str) -> None:
        self._app_id = app_id
        self._installation_id = installation_id
        self._pem = private_key_pem
        self._token: str | None = None
        self._token_exp: float = 0.0

    @classmethod
    def from_settings(cls, settings) -> "GitHubApp":
        pem = ""
        if settings.github_private_key_path:
            try:
                with open(settings.github_private_key_path, "r", encoding="utf-8") as fh:
                    pem = fh.read()
            except FileNotFoundError:
                pem = ""
        return cls(settings.github_app_id, settings.github_installation_id, pem)

    # -- auth -------------------------------------------------------------- #
    def _app_jwt(self) -> str:
        now = int(time.time())
        payload = {"iat": now - 60, "exp": now + 540, "iss": self._app_id}
        return jwt.encode(payload, self._pem, algorithm="RS256")

    def installation_token(self) -> str:
        """Fetch (and cache for ~50 min) an installation access token."""
        if self._token and time.time() < self._token_exp - 300:
            return self._token
        resp = httpx.post(
            f"{API}/app/installations/{self._installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {self._app_jwt()}",
                "Accept": "application/vnd.github+json",
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        self._token = data["token"]
        self._token_exp = time.time() + 3000
        return self._token

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=API,
            headers={
                "Authorization": f"token {self.installation_token()}",
                "Accept": "application/vnd.github+json",
            },
            timeout=30,
        )

    # -- operations (thin REST wrappers) ----------------------------------- #
    def get_issue(self, repo: str, number: int) -> dict:
        with self._client() as c:
            r = c.get(f"/repos/{repo}/issues/{number}")
            r.raise_for_status()
            return r.json()

    def get_file_text(self, repo: str, path: str, ref: str = "HEAD") -> str | None:
        """Return the decoded text of a repo file, or None if absent."""
        import base64

        with self._client() as c:
            r = c.get(f"/repos/{repo}/contents/{path}", params={"ref": ref})
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return base64.b64decode(r.json()["content"]).decode("utf-8")

    def comment_on_issue(self, repo: str, number: int, body: str) -> dict:
        with self._client() as c:
            r = c.post(f"/repos/{repo}/issues/{number}/comments", json={"body": body})
            r.raise_for_status()
            return r.json()

    def create_pull_request(
        self, repo: str, *, title: str, head: str, base: str, body: str, draft: bool = True
    ) -> dict:
        with self._client() as c:
            r = c.post(
                f"/repos/{repo}/pulls",
                json={"title": title, "head": head, "base": base, "body": body, "draft": draft},
            )
            r.raise_for_status()
            return r.json()

    def create_check_run(self, repo: str, *, name: str, head_sha: str, status: str = "in_progress") -> dict:
        with self._client() as c:
            r = c.post(
                f"/repos/{repo}/check-runs",
                json={"name": name, "head_sha": head_sha, "status": status},
            )
            r.raise_for_status()
            return r.json()

    def update_check_run(
        self, repo: str, check_run_id: int, *, conclusion: str, title: str, summary: str
    ) -> dict:
        with self._client() as c:
            r = c.patch(
                f"/repos/{repo}/check-runs/{check_run_id}",
                json={
                    "status": "completed",
                    "conclusion": conclusion,
                    "output": {"title": title, "summary": summary},
                },
            )
            r.raise_for_status()
            return r.json()
