"""Cross-process generic advice against real CLI checkpoints, without a model."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("host", ["codex", "agy", "copilot", "claude"])
def test_sdd_stop_before_and_after_reporting(tmp_path, host):
    from tests.governance import ratify

    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    assert (tmp_path / ".agents/skills/sdd-workflow/SKILL.md").is_file()
    assert not (tmp_path / ".sdd/skills").exists()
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
        return invoke("-c", "from sdd_workflow import main; main()", "workflow", *args, "--json", code=code)

    def guard(mode, key, *args):
        return invoke(str(hook), mode, key, *args, "--client", host,
                      "--probe", "--lab", str(tmp_path))

    token = guard("key", "test")["key"]
    start = workflow("run", "sdd", "--input", "goal=smoke")
    run = start["run_id"]
    state = tmp_path / ".sdd/workflows/runs" / run / "state.json"

    def bind():
        guard("bind", token, run)

    def complete(request, *args):
        evd = tmp_path / "evd.txt"
        evd.write_text("fixture evidence", encoding="utf-8")
        role_args = []
        if request.get("kind") == "command":
            role_args.extend(["--role", request["role"]])
            if request.get("mode"):
                role_args.extend(["--mode", request["mode"]])
        return workflow(
            "complete", run, "--request", request["request_id"],
            "--status", "completed", *role_args, "--evidence", "evd.txt", *args,
        )

    def check_stop(request):
        before = state.read_bytes()
        reply = guard("check", token)
        assert reply["action"] == "remind"
        assert request["request_id"] in reply["reason"]
        assert state.read_bytes() == before
        assert workflow("next", run)["request"] == request

    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json, stage_deliver_exit

    def resume_gate(run_id: str, gate: dict, choice: str, *, code: int = 0) -> dict:
        return workflow(
            "resume", run_id,
            "--gate-response", f"{gate['gate_id']}={choice}",
            code=code,
        )

    exit_fx = stage_deliver_exit(tmp_path)
    bind()
    # No exit callback. A new Harness process must retire this session's
    # stale binding before checking Stop for ordinary input.
    before = state.read_bytes()
    binding = local / "sessions" / f"{token}.json"
    assert json.loads(binding.read_bytes()) == {"active": True, "run": run}
    assert guard("check", guard("key", "new-chat")["key"]) == {}
    assert guard("key", "test")["key"] == token
    assert guard("release", token) == {}
    assert guard("check", token) == {}
    assert state.read_bytes() == before
    assert workflow("next", run)["request"] == start["request"]
    bind()
    check_stop(start["request"])
    # classify-goal with pre-authorized DELIVER contract -> verify-authorization passes -> tasks
    tasks = complete(
        start["request"],
        "--result",
        json.dumps({
            "outcome": "DELIVER",
            "context_kind": "feature",
            "work_kind": "DELIVER",
            "contract_path": exit_fx["contract_path"],
            "review_approval_path": exit_fx["review_approval_path"],
            "authorization_path": exit_fx["authorization_path"],
        }),
    )["request"]
    assert tasks["operation"] == "sdd.tasks"
    assert tasks["role"] == "sdd-planner"
    bind()
    check_stop(tasks)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tasks_path = tmp_path / tasks_rel
    tasks_path.parent.mkdir(parents=True, exist_ok=True)
    tasks_path.write_text(
        json.dumps(make_deliver_exit_tasks_json(), indent=2) + "\n",
        encoding="utf-8",
    )
    qa_review = complete(tasks, "--result", json.dumps({"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"}))["request"]
    assert qa_review["role"] == "sdd-qa" and qa_review["mode"] == "TASK_REVIEW"
    # Deterministic compute_task_assignment runs automatically after qa-task-review!
    implement = complete(qa_review, "--result", '{"outcome":"PASS"}')["request"]
    assert implement["operation"] == "sdd.implement"
    assert implement["role"] == "sdd-implementer"
    check_stop(implement)
    assert guard("check", token)["action"] == "pause"
    assert guard("check", token) == {}
    bind()
    tasks_path.write_text(
        json.dumps(make_deliver_exit_tasks_json(status="COMPLETED"), indent=2) + "\n",
        encoding="utf-8",
    )
    evd_rel = "specs/001-wrong-char-retry/v1/EVD-701.json"
    (tmp_path / evd_rel).write_text(json.dumps({
        "schema_version": "1.0", "evidence_id": "EVD-701", "evidence_kind": "REGRESSION_CHECK",
        "subject": {"object_kind": "task", "object_id": "T001", "target_refs": ["FR-001", "T001"]},
        "version_binding": {"product_version": {"version_id": "1.0.0"}, "contract_ref": None, "source_digests": {}},
        "environment": {"os": "Windows 11", "runtime": "Python 3.14", "deployment_target": "local", "data_profile": "synthetic", "contains_sensitive_data": False},
        "input": {"summary": "fixture", "sample_refs": [], "parameters": {}},
        "method": {"kind": "automated_test", "command_or_steps": "pytest", "reproducible": True},
        "recorded_at": "2026-12-23T00:00:00Z", "execution_status": "PASSED",
        "actual_result": {"summary": "passed", "metrics": {}, "artifacts": []},
        "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implementer"},
    }), encoding="utf-8")
    converge = complete(implement, "--result", json.dumps({
        "outcome": "COMPLETE", "completed_tasks": ["T001"],
        "product_version": "1.0.0", "evidence_records": [evd_rel],
    }))["request"]
    assert converge["step_id"].split(":")[-1] == "converge"
    assert converge["operation"] == "sdd.converge" and converge["role"] == "sdd-qa" and converge["mode"] == "VERIFY"
    # Engine-native persist-deliver-exit settles directly after converge without any prompt step!
    exit_state = json.loads((tmp_path / exit_fx["state_path"]).read_text(encoding="utf-8"))
    done = workflow(
        "complete", run, "--request", converge["request_id"], "--status", "completed",
        "--role", converge["role"], "--mode", converge["mode"],
        "--evidence", exit_fx["state_path"], "--result", json.dumps({
            **exit_fx["converge"],
            "product_version": "1.0.0",
            "test_reports": exit_state["test_reports"],
            "evidence_records": exit_state["evidence_records"],
            "required_verifications": exit_state["domain_result"]["required_verifications"],
        }),
    )
    assert done["status"] == "completed"
    assert (tmp_path / "evidence/state/deliver-exit.json").is_file()
    assert guard("check", token) == {}
    assert workflow("next", run)["type"] == "done"

    from tests.workflows.test_unified_sdd_workflow import (
        _legacy_build_qa_coverage_report,
        _legacy_materialize_stage_artifact,
    )

    rejected = workflow("run", "sdd", "--input", "goal=decline")
    run = rejected["run_id"]
    req_gate = complete(rejected["request"], "--result", '{"outcome":"SPECIFY","context_kind":"feature"}')["gate"]
    assert req_gate["step_id"].endswith("confirm-requirements")
    gov_req = resume_gate(run, req_gate, "confirm-requirements")["request"]
    spec_req = complete(gov_req, "--result", '{"outcome":"NO_ARCHITECTURAL_CHANGE"}')["request"]
    spec_res = _legacy_materialize_stage_artifact(
        tmp_path, run, "specify", {"outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED"}
    )
    qa_spec = complete(spec_req, "--result", json.dumps(spec_res))["request"]
    qa_cov = _legacy_build_qa_coverage_report(tmp_path, run, "qa-spec-review")
    gate = complete(qa_spec, "--result", json.dumps({"outcome": "PASS", "qa_coverage_report": qa_cov}))["gate"]
    assert gate["step_id"].endswith("review-prototype")
    bind()
    assert resume_gate(run, gate, "reject", code=1)["status"] == "aborted"
    assert guard("check", token) == {}
    assert workflow("next", run)["type"] == "none"
