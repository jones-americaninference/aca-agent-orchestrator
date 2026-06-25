"""Thin Claude wrapper used by the agent roles.

Defaults to adaptive thinking + ``effort`` per the Claude API guidance for
Opus 4.8 / Sonnet 4.6. The class is injectable: tests pass a fake with the
same ``complete_text`` / ``complete_json`` surface so no network is needed.
"""

from __future__ import annotations

import json
from typing import Any, Protocol


class LLMClient(Protocol):
    def complete_text(self, *, model: str, system: str, user: str, effort: str = "high") -> str: ...

    def complete_json(
        self, *, model: str, system: str, user: str, effort: str = "high"
    ) -> dict[str, Any]: ...

    def run_tools(
        self,
        *,
        model: str,
        system: str,
        user: str,
        tools: list[dict[str, Any]],
        tool_handler,
        max_iterations: int = 8,
        effort: str = "high",
    ) -> str:
        """Run a bounded tool-use loop. ``tool_handler(name, input) -> str``.
        Returns the model's final text."""
        ...


def _extract_json(text: str) -> dict[str, Any]:
    """Tolerant JSON extraction (handles ```json fences and surrounding prose)."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("```", 2)[1]
        if t.startswith("json"):
            t = t[4:]
        t = t.strip().rstrip("`").strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start != -1 and end != -1:
            return json.loads(t[start : end + 1])
        raise


class AnthropicClient:
    def __init__(self, api_key: str) -> None:
        import anthropic

        self._client = anthropic.Anthropic(api_key=api_key)

    def complete_text(self, *, model: str, system: str, user: str, effort: str = "high") -> str:
        resp = self._client.messages.create(
            model=model,
            max_tokens=16000,
            thinking={"type": "adaptive"},
            output_config={"effort": effort},
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in resp.content if b.type == "text")

    def complete_json(self, *, model: str, system: str, user: str, effort: str = "high") -> dict[str, Any]:
        text = self.complete_text(
            model=model,
            system=system + "\n\nRespond with a single valid JSON object and nothing else.",
            user=user,
            effort=effort,
        )
        return _extract_json(text)

    def run_tools(
        self,
        *,
        model: str,
        system: str,
        user: str,
        tools: list[dict[str, Any]],
        tool_handler,
        max_iterations: int = 8,
        effort: str = "high",
    ) -> str:
        messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
        final_text = ""
        for _ in range(max_iterations):
            resp = self._client.messages.create(
                model=model,
                max_tokens=16000,
                thinking={"type": "adaptive"},
                output_config={"effort": effort},
                system=system,
                tools=tools,
                messages=messages,
            )
            final_text = "".join(b.text for b in resp.content if b.type == "text") or final_text
            if resp.stop_reason == "end_turn":
                break
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            if not tool_uses:
                break
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for tu in tool_uses:
                out = tool_handler(tu.name, tu.input)
                results.append(
                    {"type": "tool_result", "tool_use_id": tu.id, "content": str(out)}
                )
            messages.append({"role": "user", "content": results})
        return final_text
