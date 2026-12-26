"""Exercise the Harness connection independently of any user profile."""

import importlib.util
from pathlib import Path

import pytest

from sdd_workflow.file_helper import FileHelper

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("guard", ROOT / "skills/sdd-init/guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


@pytest.fixture
def connection(tmp_path, monkeypatch):
    action = {"type": "request", "status": "paused", "run_id": "run",
              "request": {"kind": "command", "request_id": "tasks", "run_id": "run"}}
    monkeypatch.setattr(guard, "inspect", lambda root, run: action)
    with FileHelper(tmp_path) as files:
        key = guard.session_key("codex", files.root, "one")
        yield files, key, action


def test_explicit_binding_and_isolation(connection, tmp_path):
    files, key, action = connection
    assert guard.handle(files, "check", key) == {}
    assert not (tmp_path / ".sdd").exists()
    guard.bind(files, key, "run")
    for other in (guard.session_key("codex", files.root, "two"),
                  guard.session_key("claude", files.root, "one"),
                  guard.session_key("codex", files.root.parent, "one")):
        assert guard.handle(files, "check", other) == {}
    first = guard.handle(files, "check", key)
    assert first["action"] == "remind" and "tasks" in first["reason"]
    action["request"]["request_id"] = "implement"
    assert "implement" in guard.handle(files, "check", key)["reason"]
    guard.bind(files, key, "run")
    assert guard.handle(files, "check", key)["action"] == "pause"
    assert guard.handle(files, "check", key) == {}


@pytest.mark.parametrize("kind", ["gate", "none", "done", "resume", "unknown"])
def test_only_executable_requests_can_block(connection, kind):
    files, key, action = connection
    guard.bind(files, key, "run")
    action["type"] = kind
    assert guard.handle(files, "check", key) == {}
    action["type"] = "request"
    assert guard.handle(files, "check", key) == {}


def test_reopening_and_rebinding_preserves_other_sessions(connection):
    files, key, _ = connection
    peer = guard.session_key("codex", files.root, "peer")
    for token in (key, peer):
        guard.bind(files, token, "run")
        assert guard.handle(files, "check", token)["action"] == "remind"

    # An internal continuation must not reset the reminder limit.
    guard.bind(files, peer, "run")
    guard.handle(files, "release", key)
    assert guard.handle(files, "check", key) == {}
    guard.bind(files, key, "run")
    assert guard.handle(files, "check", key)["action"] == "remind"
    assert guard.handle(files, "check", peer)["action"] == "pause"


def test_release_on_human_boundary(connection):
    files, key, _ = connection
    guard.bind(files, key, "run")
    assert guard.handle(files, "release", key) == {}
    assert guard.handle(files, "check", key) == {}


def test_inspection_error_releases_binding(connection, monkeypatch):
    files, key, _ = connection
    guard.bind(files, key, "run")
    with monkeypatch.context() as patch:
        def unavailable(root, run):
            raise TimeoutError("next timed out")

        patch.setattr(guard, "inspect", unavailable)
        assert guard.handle(files, "check", key)["action"] == "pause"
    assert guard.handle(files, "check", key) == {}


def test_invalid_binding_and_wrong_run(connection):
    files, key, action = connection
    with pytest.raises(ValueError):
        guard.bind(files, "../invalid", "run")
    with pytest.raises(ValueError):
        guard.bind(files, key, "../other")
    guard.bind(files, key, "run")
    action["request"]["run_id"] = "other"
    assert guard.handle(files, "check", key) == {}


def test_guard_operates_without_cli_role_files_or_role_manifests(connection, tmp_path):
    files, key, action = connection
    assert not (tmp_path / ".codex").exists()
    assert not (tmp_path / ".github" / "agents").exists()
    assert not (tmp_path / ".agents" / "agents").exists()
    guard.bind(files, key, "run")
    reminder = guard.handle(files, "check", key)
    assert reminder["action"] == "remind"
    assert "Never decide a gate." in reminder["reason"]
    paused = guard.handle(files, "check", key)
    assert paused["action"] == "pause"
    assert "No progress" in paused["reason"]
    assert guard.handle(files, "check", key) == {}
