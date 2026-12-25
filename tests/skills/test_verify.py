"""Evidence validation uses local artifacts and checkpoints, never a claimed verdict."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from sdd_workflow.file_helper import FileHelper

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/sdd-init/verify.py"
spec = importlib.util.spec_from_file_location("verify", SCRIPT)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


@pytest.fixture
def lab(tmp_path):
    with FileHelper(tmp_path) as files:
        files.mkdir(".sdd/workflows/runs/r1", parents=True)
        files.mkdir(".sdd/contracts", parents=True)
        files.write_bytes(".sdd/contracts/roles.json", (ROOT / "contracts" / "roles.json").read_bytes())
        files.write_text(".sdd/core.json", '{"source":"pin"}')
        files.write_text("config", "reviewed")
        yield files


def fixture(files, case):
    """Build small deterministic records with the shape of public CLI evidence."""
    is_deliver = case in ("HC-003", "HC-005", "HC-006")
    wf_id = "sdd"
    step_names = ("tasks", "implement", "converge") if is_deliver else ("specify",)
    steps = {}
    state = {"run_id": "r1", "workflow_id": wf_id, "status": "completed", "step_results": steps}
    facts = {"requests": {}, "artifacts": {}}
    if is_deliver:
        files.write_text("contract.md", "spec")
        facts["artifacts"]["contract"] = "contract.md"
    role_by_step = {
        "specify": "sdd-analyst",
        "tasks": "sdd-planner",
        "implement": "sdd-implementer",
        "converge": "sdd-qa",
    }
    for step in step_names:
        path = step + ".md"
        files.write_text(path, step)
        facts["requests"][step] = step + "-id"
        facts["artifacts"][step] = path
        steps[step] = {
            "status": "completed",
            "output": {"status": "completed", "exit_code": 0, "evidence": [path],
                       "request": {"request_id": step + "-id", "step_id": step,
                                   "run_id": "r1", "operation": "sdd." + step,
                                   "role": role_by_step[step]}},
        }
    if is_deliver:
        steps["authorize-delivery"] = {"output": {"choice": "approve"}}
    else:
        steps["review-cycle:review-spec:0"] = {"output": {"choice": "approve"}}
    if case == "HC-003":
        facts.update(tasks_turn="turn", implement_turn="turn", extra_prompts=0)
    if case == "HC-004":
        state.update(status="paused", current_step_id="review-cycle:review-spec:0")
        steps["review-cycle:review-spec:0"]["output"]["choice"] = None
        files.write_text("waiting.json", json.dumps(state))
        state["status"] = "aborted"
        steps["review-cycle:review-spec:0"]["output"]["choice"] = "reject"
        facts.update(waiting_snapshot="waiting.json", human_choice="reject", automatic_choices=0)
    if case in ("HC-005", "HC-006"):
        facts.update(sessions=["first", "second", "third"], marker_sha256="a" * 64,
                     marker_visible=[True, False, False], missing_artifact_action="pause",
                     consumed=[verify.digest(s) for s in (b"spec", b"tasks")])
    if case == "HC-007":
        facts.update(step="specify", before="specify-id", after="specify-id", executions=1, restarts=1)
    if case == "HC-009":
        state["status"] = "failed"
        steps["specify"].update(status="failed", error="failed")
        steps["specify"]["output"].update(status="failed", exit_code=1)
        facts.update(step="specify")
    if case == "HC-010":
        state["status"] = "paused"
        steps["specify"]["status"] = "paused"
        facts.update(step="specify", stops=["specify-id"] * 2, actions=["remind", "pause"],
                     permission="pause", interrupt="pause", clarify="pause", gate="pause")
    data = json.dumps(state).encode()
    files.write_bytes(".sdd/workflows/runs/r1/state.json", data)
    stamp = verify.digest(data)
    if case == "HC-002":
        facts.update(duplicate=dict(before=stamp, after=stamp, exit=1, request_id="specify-id"),
                     stale=dict(before=stamp, after=stamp, exit=1, request_id="other"))
    if case == "HC-008":
        facts.update(bound_run="r1", before=stamp, after=stamp, chat="allow", atomic="allow",
                     other_project="allow", other_session="allow")
    return {"mode": "live", "run_id": "r1", "case": case, "observed": facts,
            "exit": 0, "denied_actions": [], "session": "fixture",
            "fingerprint": verify.fingerprint(files, "demo", "1", ["config"])}


def evaluate(files, trace):
    case = trace["case"]
    data = json.dumps(trace).encode()
    files.write_bytes("trace.json", data)
    evidence = {"fingerprint": trace["fingerprint"], "samples": {case: {
        "mode": "live", "run_id": "r1", "trace": "trace.json", "trace_sha256": verify.digest(data),
    }}}
    files.write_text("observations.json", json.dumps(evidence))
    return verify.report_for(files, files.root, "demo", "1", ["config"])


@pytest.mark.parametrize("case", verify.CASES)
def test_verified_only_with_matching_live_checkpoint(lab, case):
    trace = fixture(lab, case)
    result = evaluate(lab, trace)
    assert result["enabled"] == [case] and not result["automatic"]
    trace["run_id"] = "wrong"
    assert not evaluate(lab, trace)["enabled"]


@pytest.mark.parametrize("case,change", [
    ("HC-001", {"requests": {"specify": "wrong"}}),
    ("HC-002", {"stale": {"exit": 0}}),
    ("HC-003", {"extra_prompts": 1}),
    ("HC-004", {"human_choice": "approve"}),
    ("HC-005", {"sessions": ["same"] * 3}),
    ("HC-005", {"marker_visible": [True, True, False]}),
    ("HC-006", {"missing_artifact_action": "continue"}),
    ("HC-007", {"executions": 2}),
    ("HC-008", {"atomic": "block"}),
    ("HC-009", {"step": "tasks"}),
    ("HC-010", {"actions": ["remind", "remind"]}),
])
def test_false_success(lab, case, change):
    trace = fixture(lab, case)
    trace["observed"].update(change)
    result = evaluate(lab, trace)
    assert result["capabilities"][case]["status"] == "failed"
    assert not result["enabled"]


@pytest.mark.parametrize("change", [{"mode": "simulation"}, {"denied_actions": ["command"]}, {"exit": 1}])
def test_unexecuted_or_denied(lab, change):
    trace = fixture(lab, "HC-001")
    trace.update(change)
    assert not evaluate(lab, trace)["enabled"]


@pytest.mark.parametrize("field,value", [
    ("denied_actions", None), ("denied_actions", False), ("exit", False), ("exit", 0.0),
])
def test_incomplete_client_result(lab, field, value):
    trace = fixture(lab, "HC-001")
    if value is None:
        del trace[field]
    else:
        trace[field] = value
    assert evaluate(lab, trace)["capabilities"]["HC-001"]["status"] == "failed"


def test_changed_configuration_and_missing_artifacts(lab):
    trace = fixture(lab, "HC-006")
    assert evaluate(lab, trace)["enabled"]
    assert not verify.report_for(lab, lab.root, "demo", "2", ["config"])["enabled"]
    lab.delete("tasks.md")
    assert not evaluate(lab, trace)["enabled"]
    lab.write_text("config", "updated")
    assert not evaluate(lab, trace)["enabled"]
    lab.delete("config")
    assert not evaluate(lab, trace)["automatic"]


@pytest.mark.parametrize("change", ["marks", "text", "snapshot", "checkpoint", "undo", "missing"])
def test_consumed_tasks_match_frozen_handoff_and_later_progress(lab, change):
    trace = fixture(lab, "HC-006")
    facts = trace["observed"]
    orig_doc = {
        "tasks": [
            {"task_id": "T001", "task_type": "FEATURE", "description": "First", "mode": None, "refs": ["FR-001"], "depends": [], "done_when": "ok", "status": "COMPLETED"},
            {"task_id": "T002", "task_type": "FEATURE", "description": "Second", "mode": None, "refs": ["FR-002"], "depends": ["T001"], "done_when": "ok", "status": "PENDING"},
        ]
    }
    curr_doc = json.loads(json.dumps(orig_doc))
    curr_doc["tasks"][1]["status"] = "COMPLETED"
    if change == "text":
        curr_doc["tasks"][1]["description"] = "Different"
    if change == "undo":
        curr_doc["tasks"][0]["status"] = "PENDING"
    original = json.dumps(orig_doc)
    current = json.dumps(curr_doc)
    lab.write_bytes("tasks.json", current.encode())
    facts["artifacts"]["tasks"] = "tasks.json"
    state_path = ".sdd/workflows/runs/r1/state.json"
    state = json.loads(lab.read_bytes(state_path))
    state["step_results"]["tasks"]["output"]["output"] = None if change == "checkpoint" else original
    state["step_results"]["tasks"]["output"]["evidence"] = ["tasks.json"]
    lab.write_text(state_path, json.dumps(state))
    snapshot = (current if change == "snapshot" else original).encode()
    if change != "missing":
        lab.write_bytes("original.json", snapshot)
    facts.update(tasks_snapshot="original.json", consumed=[verify.digest(b"spec"), verify.digest(snapshot)])
    result = evaluate(lab, trace)
    assert result["enabled"] == (["HC-006"] if change == "marks" else [])


def test_cli_reports_all_capabilities_without_evidence(lab):
    proc = subprocess.run([sys.executable, "-I", str(SCRIPT), "--client", "demo", "--version", "1",
                           "--config", "config", "--environment", "fixture", "--lab", str(lab.root)],
                          cwd=lab.root, capture_output=True, check=True, timeout=15)
    report = json.loads(proc.stdout)
    assert len(report["capabilities"]) == 10
    assert not report["enabled"] and not report["automatic"]
    assert all(case["status"] == "unverified" and case["fallback"]
               for case in report["capabilities"].values())


def test_configuration_alone_never_enables_production_guard(lab):
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT.with_name("guard.py")), "bind", "a" * 64, "r1",
         "--client", "demo", "--version", "1", "--config", "config", "--lab", str(lab.root)],
        cwd=lab.root, capture_output=True, check=True, timeout=15,
    )
    assert json.loads(result.stdout)["action"] == "pause"
    assert not (lab.root / ".sdd/connection/sessions").exists()


def test_unsupported_and_corrupt_trace_do_not_pass(lab):
    trace = fixture(lab, "HC-001")
    assert evaluate(lab, trace)["enabled"]
    lab.write_text("trace.json", "{")
    records = json.loads(lab.read_text("observations.json"))
    records["samples"]["HC-005"] = {"mode": "unsupported", "reason": "no native identity"}
    lab.write_text("observations.json", json.dumps(records))
    report = verify.report_for(lab, lab.root, "demo", "1", ["config"])
    assert report["capabilities"]["HC-001"]["status"] == "failed"
    assert report["capabilities"]["HC-005"]["status"] == "unsupported"
    assert not report["enabled"]


def test_missing_project_roles_json_fails_explicitly(lab):
    (lab.root / ".sdd/contracts/roles.json").unlink()
    with pytest.raises(ValueError, match="roles\\.json"):
        verify._expected_operation_and_role(lab, "specify")


@pytest.mark.parametrize(
    ("case", "gate_step", "choice"),
    [
        ("HC-001", "review-cycle:review-prototype:0", "confirm-prototype"),
        ("HC-001", "review-cycle:review-spec-summary:0", "confirm-spec"),
        ("HC-003", "authorize-delivery", "authorize-delivery"),
        ("HC-004", "review-cycle:review-prototype:0", "reject"),
    ],
)
def test_verify_accepts_issue87_gate_names_and_choices(lab, case, gate_step, choice):
    trace = fixture(lab, case)
    state_path = ".sdd/workflows/runs/r1/state.json"
    state = json.loads(lab.read_bytes(state_path))
    # Replace legacy gate step with Issue #87 gate name/choice
    for old_key in list(state["step_results"]):
        if "review-spec" in old_key or old_key == "authorize-delivery":
            del state["step_results"][old_key]
    if case == "HC-004":
        state["status"] = "paused"
        state["current_step_id"] = gate_step
        state["step_results"][gate_step] = {"output": {"choice": None}}
        lab.write_text("waiting.json", json.dumps(state))
        state["status"] = "aborted"
        state["step_results"][gate_step] = {"output": {"choice": choice}}
        trace["observed"]["human_choice"] = choice
    else:
        state["step_results"][gate_step] = {"output": {"choice": choice}}
    lab.write_bytes(state_path, json.dumps(state).encode())
    result = evaluate(lab, trace)
    assert result["enabled"] == [case], result
