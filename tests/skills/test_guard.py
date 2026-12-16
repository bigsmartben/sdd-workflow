"""Exercise the Harness connection independently of any user profile."""

import importlib.util
from pathlib import Path

import pytest

from specify_cli.file_helper import FileHelper

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("guard", ROOT / "skills/sdd-init/guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


@pytest.fixture
def connection(tmp_path, monkeypatch):
    event = {"hook_event_name": "Stop", "cwd": str(tmp_path), "session_id": "one"}
    action = {"type": "request", "status": "paused", "run_id": "run",
              "request": {"kind": "command", "request_id": "tasks", "run_id": "run"}}
    monkeypatch.setattr(guard, "inspect", lambda root, run: action)
    with FileHelper(tmp_path) as files:
        key = guard.session_key("codex", files.root, "one")
        yield files, key, event, action


def test_explicit_binding_and_isolation(connection, tmp_path):
    files, key, event, action = connection
    assert guard.handle(files, "codex", event) == {}
    assert not (tmp_path / ".sdd").exists()
    prompt = dict(event, hook_event_name="UserPromptSubmit", prompt="$sdd-wf-deliver demo")
    assert key in guard.handle(files, "codex", prompt)["hookSpecificOutput"]["additionalContext"]
    guard.bind(files, key, "run")
    for changes in ({"session_id": "two"}, {"agent_id": "child"}, {"cwd": str(tmp_path.parent)},
                    {"hook_event_name": "SubagentStop"}, {"session_id": ""}):
        assert guard.handle(files, "codex", event | changes) == {}
    assert guard.handle(files, "claude", event) == {}
    first = guard.handle(files, "codex", event)
    assert first["decision"] == "block" and "tasks" in first["reason"]
    action["request"]["request_id"] = "implement"
    event["stop_hook_active"] = True
    assert "implement" in guard.handle(files, "codex", event)["reason"]
    guard.bind(files, key, "run")
    assert "systemMessage" in guard.handle(files, "codex", event)
    assert guard.handle(files, "codex", event) == {}


@pytest.mark.parametrize("kind", ["gate", "none", "done", "resume", "unknown"])
def test_only_executable_requests_can_block(connection, kind):
    files, key, event, action = connection
    guard.bind(files, key, "run")
    action["type"] = kind
    assert guard.handle(files, "codex", event) == {}
    action["type"] = "request"
    assert guard.handle(files, "codex", event) == {}


@pytest.mark.parametrize("changes", [
    {"hook_event_name": "Interrupt"}, {"hook_event_name": "PermissionRequest"},
    {"hook_event_name": "PermissionDenied"}, {"hook_event_name": "StopFailure"},
    {"hook_event_name": "UserPromptSubmit", "prompt": "hello"},
    {"hook_event_name": "UserPromptSubmit", "prompt": "$sdd-tasks"},
    {"permission_mode": "plan"}, {"last_assistant_message": "SDD_PAUSED need clarification"},
])
def test_human_boundary_releases_binding(connection, changes):
    files, key, event, _ = connection
    guard.bind(files, key, "run")
    assert guard.handle(files, "codex", event | changes) == {}
    assert guard.handle(files, "codex", event) == {}


def test_invalid_binding_and_wrong_run(connection):
    files, key, event, action = connection
    with pytest.raises(ValueError):
        guard.bind(files, "../invalid", "run")
    with pytest.raises(ValueError):
        guard.bind(files, key, "../other")
    guard.bind(files, key, "run")
    action["request"]["run_id"] = "other"
    assert guard.handle(files, "codex", event) == {}
