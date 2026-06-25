"""Per-target-repo policy loaded from ``agent-platform.yml``.

Mirrors Appendix D of the platform plan. Used by the validator (which
commands to run) and by the safety gate (sensitive paths, max changed files).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import yaml

DEFAULT_VALIDATE = ["pytest -q"]
DEFAULT_SENSITIVE = [".github/workflows/**", "infra/**", "secrets/**", "migrations/**"]


@dataclass
class RepoPolicy:
    language: str = "python"
    install: list[str] = field(default_factory=lambda: ["pip install -r requirements.txt"])
    validate: list[str] = field(default_factory=lambda: list(DEFAULT_VALIDATE))
    lint: list[str] = field(default_factory=list)
    max_changed_files: int = 10
    sensitive_paths: list[str] = field(default_factory=lambda: list(DEFAULT_SENSITIVE))
    allowed_egress: list[str] = field(
        default_factory=lambda: ["github.com", "api.github.com", "pypi.org", "files.pythonhosted.org"]
    )

    @classmethod
    def from_yaml(cls, text: str | None) -> "RepoPolicy":
        """Parse an ``agent-platform.yml``; fall back to defaults if absent/empty."""
        if not text:
            return cls()
        raw = yaml.safe_load(text) or {}
        policy = raw.get("policy", {}) or {}
        return cls(
            language=raw.get("language", "python"),
            install=raw.get("install") or ["pip install -r requirements.txt"],
            validate=raw.get("validate") or list(DEFAULT_VALIDATE),
            lint=raw.get("lint") or [],
            max_changed_files=policy.get("max_changed_files", 10),
            sensitive_paths=policy.get("sensitive_paths") or list(DEFAULT_SENSITIVE),
            allowed_egress=raw.get("allowed_egress")
            or ["github.com", "api.github.com", "pypi.org", "files.pythonhosted.org"],
        )

    def touches_sensitive_path(self, changed_files: list[str]) -> list[str]:
        """Return the subset of changed files that match a sensitive glob."""
        import fnmatch

        hits: list[str] = []
        for f in changed_files:
            for pat in self.sensitive_paths:
                if fnmatch.fnmatch(f, pat) or fnmatch.fnmatch(f, pat.rstrip("/*") + "/*"):
                    hits.append(f)
                    break
        return hits
