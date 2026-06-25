from app.agents import planner, reviewer


class FakeLLM:
    """Offline stand-in implementing the LLMClient surface."""

    def complete_text(self, **_):
        return "ok"

    def complete_json(self, **_):
        return {"summary": "s", "risk_level": "low", "verdict": "pass"}

    def run_tools(self, **_):
        return "done"


def test_planner_returns_plan():
    plan = planner.make_plan(
        llm=FakeLLM(), model="m", repo="o/r", issue_title="bug", issue_body="details"
    )
    assert plan["summary"] == "s"
    assert plan["risk_level"] == "low"


def test_reviewer_cannot_pass_when_validation_failed():
    result = reviewer.review(
        llm=FakeLLM(), model="m", issue_title="bug", plan={}, diff="--- a",
        validation_passed=False, validation_summary="tests failed",
    )
    assert result["verdict"] == "changes_requested"  # hard safety override
