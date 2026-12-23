"""Cross-process generic advice against real CLI checkpoints, without a model."""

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

    def guard(mode, key, *args):
        return invoke(str(hook), mode, key, *args, "--client", host,
                      "--probe", "--lab", str(tmp_path))

    token = guard("key", "test")["key"]
    start = workflow("run", "deliver", "--input", "spec=smoke")
    run = start["run_id"]
    state = tmp_path / ".sdd/workflows/runs" / run / "state.json"

    def bind():
        guard("bind", token, run)

    def complete(request, *args):
        evd = tmp_path / "evd.txt"
        evd.write_text("fixture evidence", encoding="utf-8")
        return workflow(
            "complete", run, "--request", request["request_id"],
            "--status", "completed", "--evidence", "evd.txt", *args,
        )

    def check_stop(request):
        before = state.read_bytes()
        reply = guard("check", token)
        assert reply["action"] == "remind"
        assert request["request_id"] in reply["reason"]
        assert state.read_bytes() == before
        assert workflow("next", run)["request"] == request

    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(tmp_path)
    bind()
    check_stop(start["request"])
    inv = complete(start["request"], "--result", json.dumps(exit_fx["auth"]))["request"]
    complete(inv, "--result", '{"outcome":"GAPS_INVENTORIED"}')
    tasks = workflow("next", run)["request"]
    assert tasks["skill"] == "sdd-tasks"
    bind()
    check_stop(tasks)
    implement = complete(tasks, "--result", '{"outcome":"TASKS_READY"}')["request"]
    assert implement["skill"] == "sdd-implement"
    check_stop(implement)
    assert guard("check", token)["action"] == "pause"
    assert guard("check", token) == {}
    bind()
    verify = complete(implement, "--result", '{"outcome":"COMPLETE"}')["request"]
    assert verify["step_id"] == "verify-deliverable"
    converge = complete(verify, "--result", json.dumps(exit_fx["deliverable"]))["request"]
    assert converge["skill"] == "sdd-converge"
    handoff = complete(converge, "--result", json.dumps(exit_fx["converge"]))["request"]
    assert handoff["step_id"] == "handoff-acceptance"
    assert workflow(
        "complete", run, "--request", handoff["request_id"], "--status", "completed",
        "--evidence", exit_fx["state_path"], "--result", json.dumps(exit_fx["handoff"]),
    )["status"] == "completed"
    assert guard("check", token) == {}
    assert workflow("next", run)["type"] == "done"

    rejected = workflow("run", "specify", "--input", "spec=decline")
    run = rejected["run_id"]
    scoped = complete(rejected["request"], "--result", '{"outcome":"SCOPED"}')["request"]
    consistency = complete(scoped, "--result", '{"outcome":"DRAFT_READY"}')["request"]
    gate = complete(consistency, "--result", '{"outcome":"READY_FOR_REVIEW"}')["gate"]
    bind()
    assert workflow("resume", run, "--gate-response", f"{gate['gate_id']}=reject",
                    code=1)["status"] == "aborted"
    assert guard("check", token) == {}
    assert workflow("next", run)["type"] == "none"
