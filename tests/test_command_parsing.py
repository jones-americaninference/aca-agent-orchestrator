from app.routes.github_webhook import parse_command


def test_parses_agent_fix():
    assert parse_command("/agent fix\nplease fix the bug") == "/agent fix"


def test_case_insensitive():
    assert parse_command("/Agent Fix") == "/agent fix"


def test_unknown_command_returns_none():
    assert parse_command("hello there") is None
    assert parse_command("") is None
    assert parse_command(None) is None
