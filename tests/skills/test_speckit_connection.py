"""Cross-process hook events against real CLI checkpoints, without a model."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from specify_cli.core.install import core_install

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("host", ["codex", "claude"])
def test_speckit_stop_before_and_after_reporting(tmp_path, host):
    core_install(tmp_path, source="test-pin")
    local = tmp_path / ".sdd/connection"
    local.mkdir()
    hook = local / "guard.py"
    shutil.copyfile(ROOT / "skills/sdd-init/guard.py", hook)

    def invoke(*args, data=None, code=0):
        result = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", *args], cwd=tmp_path,
            input=json.dumps(data), capture_output=True, encoding="utf-8", timeout=30,
        )
        assert result.returncode == code, result.stderr
        return json.loads(result.stdout)

    def workflow(*args, code=0):
        return invoke("-c", "from specify_cli import main; main()", "workflow", *args, "--json", code=code)

    def event(name, **kwargs):
        return invoke(str(hook), "hook", host, data={
            "session_id": "test", "cwd": str(tmp_path), "hook_event_name": name, **kwargs,
        })

    token = event("UserPromptSubmit", prompt="workflow run speckit")["hookSpecificOutput"][
        "additionalContext"].split()[-1]
    start = workflow("run", "speckit", "--input", "spec=smoke")
    run = start["run_id"]
    state = tmp_path / ".sdd/workflows/runs" / run / "state.json"

    def bind():
        invoke(str(hook), "bind", token, run)

    def complete(request):
        return workflow("complete", run, "--request", request["request_id"], "--status", "completed")

    def check_stop(request):
        before = state.read_bytes()
        reply = event("Stop")
        assert reply["decision"] == "block"
        assert request["request_id"] in reply["reason"]
        assert state.read_bytes() == before
        assert workflow("next", run)["request"] == request

    bind()
    check_stop(start["request"])
    assert complete(start["request"])["gate"]["step_id"] == "review-spec"
    assert event("Stop") == {}
    assert "tasks" not in json.loads(state.read_bytes())["step_results"]
    tasks = workflow("resume", run, "--input", "speckit_review_spec_verdict=approve")["request"]
    bind()
    check_stop(tasks)
    implement = complete(tasks)["request"]
    assert implement["skill"] == "sdd-implement"
    check_stop(implement)
    assert "systemMessage" in event("Stop", stop_hook_active=True)
    assert event("Stop") == {}
    bind()
    assert complete(implement)["status"] == "completed"
    assert event("Stop") == {}
    assert workflow("next", run)["type"] == "done"

    rejected = workflow("run", "speckit", "--input", "spec=decline")
    run = rejected["run_id"]
    complete(rejected["request"])
    bind()
    assert workflow("resume", run, "--input", "speckit_review_spec_verdict=reject",
                    code=1)["status"] == "aborted"
    assert event("Stop") == {}
    assert workflow("next", run)["type"] == "none"
