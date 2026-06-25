"""Sandbox manager — a thin, safe wrapper around ACA Sandboxes.

Two implementations behind one interface:

* ``RealSandboxManager`` uses the verified ``azure-containerapps-sandbox``
  SDK (control plane: ``SandboxGroupManagementClient``; data plane:
  ``SandboxGroupClient`` / ``SandboxClient``).
* ``FakeSandboxManager`` is an in-memory stand-in for local/offline tests.

Verified API facts (spike, 2026-06-25):
  - create group: mgmt.create_group(name, location, tags=)
  - data-plane endpoint: endpoint_for_region(region)
  - create sandbox: gclient.begin_create_sandbox(disk='ubuntu', cpu='1000m',
    memory='2048Mi', labels=).result()
  - exec: gclient.get_sandbox_client(id).exec(cmd) -> ExecResult(exit_code, stdout, stderr)
  - delete: gclient.delete_sandbox(id)
  - data-plane RBAC role required: "Container Apps SandboxGroup Data Owner"
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Protocol

from app.config import Settings

OWNER_LABEL = "agent-platform"


@dataclass
class ExecOutcome:
    stdout: str
    stderr: str
    exit_code: int
    duration: float


class SandboxManager(Protocol):
    def create_sandbox(
        self, *, purpose: str, task_id: str, repo: str = "", disk: str = "ubuntu"
    ) -> str: ...

    def exec_command(self, sandbox_id: str, command: str, timeout_seconds: int = 600) -> ExecOutcome: ...

    def write_file(self, sandbox_id: str, path: str, content: str) -> None: ...

    def set_coding_egress_policy(self, sandbox_id: str, allowed_hosts: list[str]) -> None: ...

    def list_sandboxes(self, labels: dict[str, str] | None = None) -> list[dict]: ...

    def delete_sandbox(self, sandbox_id: str) -> None: ...


def _labels(purpose: str, task_id: str, repo: str) -> dict[str, str]:
    return {"created_by": OWNER_LABEL, "purpose": purpose, "task_id": task_id, "repo": repo}


# --------------------------------------------------------------------------- #
# Real implementation                                                         #
# --------------------------------------------------------------------------- #
class RealSandboxManager:
    """Talks to Azure. Requires `az login` (local) or a managed identity with
    the `Container Apps SandboxGroup Data Owner` role (cloud)."""

    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self._cred = None
        self._mgmt = None
        self._group = None
        self._group_ready = False

    # -- lazy clients ------------------------------------------------------ #
    def _credential(self):
        if self._cred is None:
            from azure.identity import DefaultAzureCredential

            self._cred = DefaultAzureCredential()
        return self._cred

    def _mgmt_client(self):
        if self._mgmt is None:
            import azure.containerapps.sandbox as s

            self._mgmt = s.SandboxGroupManagementClient(
                self._credential(),
                subscription_id=self._s.azure_subscription_id,
                resource_group=self._s.aca_resource_group,
            )
        return self._mgmt

    def _group_client(self):
        if self._group is None:
            import azure.containerapps.sandbox as s

            self._group = s.SandboxGroupClient(
                s.endpoint_for_region(self._s.aca_region),
                self._credential(),
                subscription_id=self._s.azure_subscription_id,
                resource_group=self._s.aca_resource_group,
                sandbox_group=self._s.aca_sandbox_group,
            )
        return self._group

    def _ensure_group(self) -> None:
        if self._group_ready:
            return
        mgmt = self._mgmt_client()
        try:
            mgmt.get_group(self._s.aca_sandbox_group)
        except Exception:
            mgmt.create_group(
                self._s.aca_sandbox_group,
                self._s.aca_region,
                tags={"created_by": OWNER_LABEL},
            )
        self._group_ready = True

    @staticmethod
    def _sandbox_id(sb) -> str:
        return getattr(sb, "id", None) or getattr(sb, "sandbox_id", None) or getattr(sb, "name")

    # -- operations -------------------------------------------------------- #
    def create_sandbox(
        self, *, purpose: str, task_id: str, repo: str = "", disk: str = "ubuntu"
    ) -> str:
        self._ensure_group()
        poller = self._group_client().begin_create_sandbox(
            disk=disk,
            cpu="1000m",
            memory="2048Mi",
            labels=_labels(purpose, task_id, repo),
        )
        return self._sandbox_id(poller.result())

    def exec_command(self, sandbox_id: str, command: str, timeout_seconds: int = 600) -> ExecOutcome:
        sc = self._group_client().get_sandbox_client(sandbox_id)
        sc.ensure_running(timeout=min(timeout_seconds, 300))
        start = time.time()
        r = sc.exec(command)
        return ExecOutcome(
            stdout=r.stdout or "",
            stderr=r.stderr or "",
            exit_code=r.exit_code,
            duration=time.time() - start,
        )

    def write_file(self, sandbox_id: str, path: str, content: str) -> None:
        sc = self._group_client().get_sandbox_client(sandbox_id)
        sc.write_file(path, content, create_dirs=True)

    def set_coding_egress_policy(self, sandbox_id: str, allowed_hosts: list[str]) -> None:
        sc = self._group_client().get_sandbox_client(sandbox_id)
        sc.set_egress_default("Deny")
        for host in allowed_hosts:
            sc.add_egress_host_rule(host, action="Allow")

    def list_sandboxes(self, labels: dict[str, str] | None = None) -> list[dict]:
        items = self._group_client().list_sandboxes(labels=labels)
        out = []
        for sb in items:
            out.append(
                {
                    "id": self._sandbox_id(sb),
                    "labels": getattr(sb, "labels", {}) or {},
                    "created_at": getattr(sb, "created_at", None),
                }
            )
        return out

    def delete_sandbox(self, sandbox_id: str) -> None:
        try:
            self._group_client().delete_sandbox(sandbox_id)
        except Exception as exc:  # best-effort — janitor will sweep leftovers
            import logging

            logging.getLogger(__name__).warning("delete_sandbox %s failed: %s", sandbox_id, exc)


# --------------------------------------------------------------------------- #
# Fake implementation (offline tests / dry-run)                               #
# --------------------------------------------------------------------------- #
@dataclass
class _FakeSandbox:
    id: str
    labels: dict[str, str]
    files: dict[str, str] = field(default_factory=dict)
    egress_default: str = "Allow"
    allowed_hosts: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)


class FakeSandboxManager:
    """In-memory sandbox. ``exec_command`` returns canned output unless an
    ``exec_handler`` is provided (tests inject one to simulate pytest, etc.)."""

    def __init__(self, settings: Settings | None = None, exec_handler=None) -> None:
        self.sandboxes: dict[str, _FakeSandbox] = {}
        self.deleted: list[str] = []
        self._exec_handler = exec_handler

    def create_sandbox(self, *, purpose, task_id, repo="", disk="ubuntu") -> str:
        sid = f"fake-{uuid.uuid4().hex[:8]}"
        self.sandboxes[sid] = _FakeSandbox(id=sid, labels=_labels(purpose, task_id, repo))
        return sid

    def exec_command(self, sandbox_id, command, timeout_seconds=600) -> ExecOutcome:
        if self._exec_handler:
            stdout, stderr, code = self._exec_handler(sandbox_id, command)
            return ExecOutcome(stdout, stderr, code, 0.0)
        return ExecOutcome(stdout=f"$ {command}\n(fake ok)", stderr="", exit_code=0, duration=0.0)

    def write_file(self, sandbox_id, path, content) -> None:
        self.sandboxes[sandbox_id].files[path] = content

    def set_coding_egress_policy(self, sandbox_id, allowed_hosts) -> None:
        sb = self.sandboxes[sandbox_id]
        sb.egress_default = "Deny"
        sb.allowed_hosts = list(allowed_hosts)

    def list_sandboxes(self, labels=None) -> list[dict]:
        out = []
        for sb in self.sandboxes.values():
            if labels and not all(sb.labels.get(k) == v for k, v in labels.items()):
                continue
            out.append({"id": sb.id, "labels": sb.labels, "created_at": sb.created_at})
        return out

    def delete_sandbox(self, sandbox_id) -> None:
        self.sandboxes.pop(sandbox_id, None)
        self.deleted.append(sandbox_id)


def get_sandbox_manager(settings: Settings) -> SandboxManager:
    if settings.sandbox_mode == "real":
        return RealSandboxManager(settings)
    return FakeSandboxManager(settings)
