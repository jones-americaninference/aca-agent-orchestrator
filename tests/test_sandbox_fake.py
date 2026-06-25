from app.services.sandbox_manager import OWNER_LABEL, FakeSandboxManager


def test_fake_sandbox_lifecycle():
    sm = FakeSandboxManager()
    sid = sm.create_sandbox(purpose="coder", task_id="t1", repo="o/r")
    assert sid in [s["id"] for s in sm.list_sandboxes()]

    out = sm.exec_command(sid, "whoami")
    assert out.exit_code == 0

    sm.write_file(sid, "/work/a.py", "x = 1")
    assert sm.sandboxes[sid].files["/work/a.py"] == "x = 1"

    sm.set_coding_egress_policy(sid, ["github.com"])
    assert sm.sandboxes[sid].egress_default == "Deny"
    assert sm.sandboxes[sid].allowed_hosts == ["github.com"]

    assert sm.list_sandboxes(labels={"created_by": OWNER_LABEL})

    sm.delete_sandbox(sid)
    assert sid not in [s["id"] for s in sm.list_sandboxes()]
    assert sid in sm.deleted


def test_fake_exec_handler_injection():
    def handler(sid, cmd):
        return ("custom out", "", 0) if "pytest" in cmd else ("", "no", 1)

    sm = FakeSandboxManager(exec_handler=handler)
    sid = sm.create_sandbox(purpose="validator", task_id="t1")
    assert sm.exec_command(sid, "pytest -q").stdout == "custom out"
    assert sm.exec_command(sid, "ls").exit_code == 1
