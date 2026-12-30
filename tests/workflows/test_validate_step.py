"""Tests for the restricted built-in ``validate`` step type."""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from sdd_workflow.workflows import STEP_REGISTRY, get_step_type
from sdd_workflow.workflows.base import RunStatus, StepContext, StepStatus
from sdd_workflow.workflows.engine import WorkflowDefinition, WorkflowEngine, validate_workflow
from sdd_workflow.workflows.step.validate import FORBIDDEN_FIELDS, ValidateStep
from tests.workflows._exit_fixtures import make_tasks_json, stage_accept_exit, stage_deliver_exit


def test_validate_step_is_explicitly_registered_and_shell_retired() -> None:
    assert isinstance(get_step_type("validate"), ValidateStep)
    assert "validate" in STEP_REGISTRY
    assert "shell" not in STEP_REGISTRY
    assert get_step_type("shell") is None


@pytest.mark.parametrize(
    ("config", "match"),
    [
        ({"id": "v1", "type": "validate"}, "missing required string field 'check'"),
        ({"id": "v1", "type": "validate", "check": "run_anything"}, "unknown check"),
        (
            {"id": "v1", "type": "validate", "check": "{{ inputs.check_name }}"},
            "expressions are forbidden",
        ),
        (
            {"id": "v1", "type": "validate", "check": "engineering_governance", "inputs": {"extra": 1}},
            "unknown input key",
        ),
        (
            {"id": "v1", "type": "validate", "check": "engineering_governance", "inputs": "bad"},
            "must be a mapping",
        ),
        *[
            ({"id": "v1", "type": "validate", "check": "engineering_governance", field: "x"}, "forbidden field")
            for field in sorted(FORBIDDEN_FIELDS)
        ],
    ],
)
def test_validate_step_rejects_unsafe_or_unknown_config(config: dict, match: str) -> None:
    step = ValidateStep()
    errors = step.validate(config)
    assert any(match in err for err in errors), errors
    res = step.execute(config, StepContext(project_root="."))
    assert res.status is StepStatus.FAILED
    assert res.output["valid"] is False


def test_engineering_governance_start_compare_and_drift(tmp_path: Path) -> None:
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))

    start = step.execute({"id": "gov-start", "type": "validate", "check": "engineering_governance"}, ctx)
    assert start.status is StepStatus.COMPLETED
    fingerprint = start.output["data"]["fingerprint"]
    assert fingerprint.startswith("sha256:")

    ctx.steps["gov-start"] = {"output": start.output}
    ok = step.execute(
        {
            "id": "gov-check",
            "type": "validate",
            "check": "engineering_governance",
            "inputs": {
                "compare": True,
                "expected_fingerprint": "{{ steps.gov-start.output.data.fingerprint }}",
            },
        },
        ctx,
    )
    assert ok.status is StepStatus.COMPLETED
    assert ok.output["valid"] is True

    # Missing/invalid expected_fingerprint fails closed.
    bad_fp = step.execute(
        {
            "id": "gov-bad",
            "type": "validate",
            "check": "engineering_governance",
            "inputs": {"compare": True, "expected_fingerprint": "not-a-sha"},
        },
        ctx,
    )
    assert bad_fp.status is StepStatus.FAILED

    # Drift in .sdd/governance.json fails comparison.
    gov = tmp_path / ".sdd" / "governance.json"
    gov.parent.mkdir(parents=True, exist_ok=True)
    gov.write_text(
        json.dumps({"schema_version": "1.0", "artifact": "governance", "approved_decisions": []}),
        encoding="utf-8",
    )
    drifted = step.execute(
        {
            "id": "gov-drift",
            "type": "validate",
            "check": "engineering_governance",
            "inputs": {
                "compare": True,
                "expected_fingerprint": fingerprint,
            },
        },
        ctx,
    )
    assert drifted.status is StepStatus.FAILED
    assert drifted.output["valid"] is False
    assert drifted.output["violations"]


def test_deliver_exit_validate_and_resume_without_shell(tmp_path: Path) -> None:
    from tests.governance import ratify

    ratify(tmp_path)
    fx = stage_deliver_exit(tmp_path, state_name="exit-state.json")
    state_file = tmp_path / "exit-state.json"
    good_bytes = state_file.read_bytes()
    tampered = json.loads(good_bytes.decode("utf-8"))
    tampered["test_reports"][0]["digest"] = "sha256:" + "0" * 64
    state_file.write_text(json.dumps(tampered), encoding="utf-8")

    definition = WorkflowDefinition.from_string(
        """
schema_version: "1.0"
workflow:
  id: custom-validate-deliver
  name: Custom Validate Deliver
  version: "1.0.0"
inputs: {}
steps:
  - id: verify-deliver-exit
    type: validate
    check: deliver_exit
    inputs:
      authorization:
        outcome: AUTHORIZED
        scope:
          object_id: wrong-char-retry
          contract_revision: v1
          included: [FR-001, FR-002, SC-001, UAT-001, UAT-002, proto:wrong-char-list]
      deliverable:
        outcome: DELIVERABLE_READY
        product_version: "1.0.0"
      converge:
        outcome: CONVERGED
        required_conditions: []
      handoff:
        outcome: READY_FOR_ACCEPTANCE
        human_decision_state: PENDING
        state_path: exit-state.json
      handoff_evidence: [exit-state.json]
"""
    )
    # Inject actual authorization and required_conditions from fixture.
    definition.data["steps"][0]["inputs"]["authorization"] = fx["auth"]
    definition.data["steps"][0]["inputs"]["deliverable"] = fx["deliverable"]
    definition.data["steps"][0]["inputs"]["converge"] = fx["converge"]
    definition.data["steps"][0]["inputs"]["handoff"] = fx["handoff"]
    definition.data["steps"][0]["inputs"]["handoff_evidence"] = [fx["state_path"]]
    assert validate_workflow(definition) == []

    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(definition, {})
    assert state.status is RunStatus.FAILED
    assert state.current_step_id == "verify-deliver-exit"

    # Repair file on disk and resume only the validate step.
    state_file.write_bytes(good_bytes)
    resumed = engine.resume(state.run_id)
    assert resumed.status is RunStatus.COMPLETED, resumed.error
    assert resumed.step_results["verify-deliver-exit"]["output"]["valid"] is True


def test_accept_repair_and_accept_exit_validate_without_shell(tmp_path: Path) -> None:
    from tests.governance import ratify

    ratify(tmp_path)
    fx = stage_accept_exit(tmp_path, findings=("F-001",), signoff_key="release_signoff", prefix="val")
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))

    repair_ok = step.execute(
        {
            "id": "check-repair",
            "type": "validate",
            "check": "accept_repair_exit",
            "inputs": {
                "prepare": fx["prepare"],
                "fix_auth": {"outcome": "FIX_AUTHORIZED", "included": ["F-001"]},
                "fix_auth_request_id": "req-auth",
                "verify": fx["verified"],
                "verify_evidence": [fx["verified_path"]],
                "verify_request_id": "req-ver",
            },
        },
        ctx,
    )
    assert repair_ok.status is StepStatus.COMPLETED, repair_ok.error

    # Tampering scope fails closed.
    repair_bad = step.execute(
        {
            "id": "check-repair-bad",
            "type": "validate",
            "check": "accept_repair_exit",
            "inputs": {
                "prepare": fx["prepare"],
                "fix_auth": {"outcome": "FIX_AUTHORIZED", "included": ["F-999"]},
                "fix_auth_request_id": "req-auth",
                "verify": fx["verified"],
                "verify_evidence": [fx["verified_path"]],
                "verify_request_id": "req-ver",
            },
        },
        ctx,
    )
    assert repair_bad.status is StepStatus.FAILED

    accept_ok = step.execute(
        {
            "id": "check-accept",
            "type": "validate",
            "check": "accept_exit",
            "inputs": {
                "prepare": fx["prepare"],
                "signoff_choice": "signoff-release",
                "round": {"outcome": "READY_FOR_SIGNOFF", "product_version": fx["signoff_version"]},
                "record_signoff": fx["record_signoff"],
                "closeout": fx["accepted"],
                "closeout_evidence": [fx["accepted_path"]],
            },
        },
        ctx,
    )
    assert accept_ok.status is StepStatus.COMPLETED, accept_ok.error

    accept_bad = step.execute(
        {
            "id": "check-accept-bad",
            "type": "validate",
            "check": "accept_exit",
            "inputs": {
                "prepare": fx["prepare"],
                "signoff_choice": "signoff-item",
                "round": {"outcome": "READY_FOR_SIGNOFF", "product_version": fx["signoff_version"]},
                "record_signoff": fx["record_signoff"],
                "closeout": fx["accepted"],
                "closeout_evidence": [fx["accepted_path"]],
            },
        },
        ctx,
    )
    assert accept_bad.status is StepStatus.FAILED


def test_validate_step_is_thread_safe_under_concurrent_calls(tmp_path: Path) -> None:
    from tests.governance import ratify

    ratify(tmp_path)
    fx = stage_deliver_exit(tmp_path, state_name="conc-state.json")
    step = ValidateStep()
    cfg = {
        "id": "conc-exit",
        "type": "validate",
        "check": "deliver_exit",
        "inputs": {
            "authorization": fx["auth"],
            "deliverable": fx["deliverable"],
            "converge": fx["converge"],
            "handoff": fx["handoff"],
            "handoff_evidence": [fx["state_path"]],
        },
    }
    ctx = StepContext(project_root=str(tmp_path))

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: step.execute(cfg, ctx), range(12)))
    assert all(r.status is StepStatus.COMPLETED and r.output["valid"] is True for r in results)


def test_validate_task_steps_reject_uat_tasks_and_skipped_reports(tmp_path: Path) -> None:
    import hashlib
    from tests.governance import ratify

    ratify(tmp_path)
    tasks = tmp_path / "tasks.json"
    tasks.write_text(
        json.dumps(
            make_tasks_json([
                {"task_id": "T001", "task_type": "FEATURE", "description": "Implement retry", "refs": ["FR-001"], "done_when": "test passes"},
            ]),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))

    assign_ok = step.execute(
        {
            "id": "assign-ok",
            "type": "validate",
            "check": "task_assignment",
            "inputs": {"tasks_path": "tasks.json", "assigned_tasks": ["T001"]},
        },
        ctx,
    )
    assert assign_ok.status is StepStatus.COMPLETED, assign_ok.error

    # tasks.json strictly forbids UAT task types.
    tasks.write_text(
        json.dumps(
            make_tasks_json([
                {"task_id": "T001", "task_type": "FEATURE", "description": "Implement retry", "refs": ["FR-001"], "done_when": "test passes"},
                {"task_id": "T002", "task_type": "UAT", "description": "Forbidden UAT", "refs": ["UAT-001"], "depends": ["T001"], "done_when": "forbidden"},
            ]),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    assign_uat = step.execute(
        {
            "id": "assign-uat",
            "type": "validate",
            "check": "task_assignment",
            "inputs": {"tasks_path": "tasks.json", "assigned_tasks": ["T001"]},
        },
        ctx,
    )
    assert assign_uat.status is StepStatus.FAILED
    assert {v["code"] for v in assign_uat.output["violations"]} & {"FORBIDDEN_UAT_TASK", "INVALID_TASK_TYPE", "SCHEMA_ENUM_ERROR"}

    # Completion rejects skipped-only JUnit, accepts passing JUnit.
    tasks.write_text(
        json.dumps(
            make_tasks_json([
                {"task_id": "T001", "task_type": "FEATURE", "description": "Implement retry", "refs": ["FR-001"], "done_when": "test passes", "status": "COMPLETED"},
            ]),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    skip_xml = b'<testsuites><testsuite><testcase classname="t" name="s"><skipped/></testcase></testsuite></testsuites>'
    pass_xml = b'<testsuites><testsuite><testcase classname="t" name="p"/></testsuite></testsuites>'
    (tmp_path / "skip.xml").write_bytes(skip_xml)
    (tmp_path / "pass.xml").write_bytes(pass_xml)

    def report_entry(rid: str, filename: str, raw: bytes) -> dict:
        return {
            "report_id": rid,
            "path": filename,
            "format": "junit-xml",
            "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
            "product_version": "1.0.0",
            "contract_revision": "v1",
            "entrypoint": f"pytest --junitxml={filename}",
        }

    done_skip = step.execute(
        {
            "id": "done-skip",
            "type": "validate",
            "check": "task_completion",
            "inputs": {
                "tasks_path": "tasks.json",
                "assigned_tasks": ["T001"],
                "completed_tasks": ["T001"],
                "product_version": "1.0.0",
                "contract_revision": "v1",
                "test_reports": [report_entry("R-SKIP", "skip.xml", skip_xml)],
            },
        },
        ctx,
    )
    assert done_skip.status is StepStatus.FAILED
    assert "REQUIRED_VERIFICATION_SKIPPED" in {v["code"] for v in done_skip.output["violations"]}

    done_pass = step.execute(
        {
            "id": "done-pass",
            "type": "validate",
            "check": "task_completion",
            "inputs": {
                "tasks_path": "tasks.json",
                "assigned_tasks": ["T001"],
                "completed_tasks": ["T001"],
                "product_version": "1.0.0",
                "contract_revision": "v1",
                "test_reports": [report_entry("R-PASS", "pass.xml", pass_xml)],
            },
        },
        ctx,
    )
    assert done_pass.status is StepStatus.COMPLETED, done_pass.error


def test_evaluate_cycle_and_deliver_exit_persist_atomic_state(tmp_path: Path) -> None:
    from tests.governance import ratify

    fx = stage_deliver_exit(tmp_path, state_name="seed-deliver.json")
    ratify(tmp_path)
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))

    # Unknown retired remediation_exit check is rejected cleanly.
    errs = step.validate({"id": "old-rem", "type": "validate", "check": "remediation_exit"})
    assert any("unknown check" in e for e in errs)

    # Engine-native persist writes deliver-exit.json via FileHelper.
    res = step.execute(
        {
            "id": "persist-exit",
            "type": "validate",
            "check": "deliver_exit",
            "inputs": {
                "authorization": fx["auth"],
                "deliverable": fx["deliverable"],
                "converge": fx["converge"],
                "handoff": fx["handoff"],
                "handoff_evidence": [fx["state_path"]],
            },
            "persist": {
                "state_path": "evidence/state/deliver-exit.json",
                "scenario": "sdd",
            },
        },
        ctx,
    )
    assert res.status is StepStatus.COMPLETED, res.error
    assert (tmp_path / "evidence/state/deliver-exit.json").is_file()

    # evaluate_cycle settles EXIT_COMPLETE when handoff_outcome is READY_FOR_ACCEPTANCE.
    cyc = step.execute(
        {
            "id": "eval-ok",
            "type": "validate",
            "check": "evaluate_cycle",
            "inputs": {
                "primary_outcome": "DELIVER",
                "work_kind": "DELIVER",
                "handoff_outcome": "READY_FOR_ACCEPTANCE",
                "converge_result": {"outcome": "CONVERGED"},
            },
        },
        ctx,
    )
    assert cyc.status is StepStatus.COMPLETED, cyc.error
    assert cyc.output["data"]["outcome"] in {"READY_FOR_ACCEPTANCE"}


def test_validate_step_enforces_typed_tasks_conclusions_and_experiment_demo_exit(tmp_path: Path) -> None:
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))

    # Retired BUILD rejected at ValidateStep boundary
    retired = tmp_path / "retired.json"
    retired.write_text(
        json.dumps(make_tasks_json([{"task_id": "T001", "task_type": "BUILD", "description": "Old", "refs": ["FR-001"], "done_when": "ok"}]), indent=2) + "\n",
        encoding="utf-8",
    )
    r_res = step.execute(
        {"id": "v-ret", "type": "validate", "check": "task_assignment", "inputs": {"tasks_path": "retired.json", "assigned_tasks": ["T001"]}},
        ctx,
    )
    assert r_res.status is StepStatus.FAILED
    assert "RETIRED_TASK_TYPE" in {v["code"] for v in r_res.output["violations"]}

    # Infeasible research conclusion blocks dependent FEATURE via JSON-encoded research_conclusions
    mixed = tmp_path / "mixed.json"
    mixed.write_text(
        json.dumps(
            make_tasks_json([
                {"task_id": "T001", "task_type": "RESEARCH", "mode": "TECH", "description": "Probe", "refs": ["FR-001"], "done_when": "measured", "status": "COMPLETED"},
                {"task_id": "T002", "task_type": "FEATURE", "description": "Ship", "refs": ["FR-001"], "depends": ["T001"], "done_when": "passes"},
            ]),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    blk = step.execute(
        {
            "id": "v-blk",
            "type": "validate",
            "check": "task_assignment",
            "inputs": {
                "tasks_path": "mixed.json",
                "assigned_tasks": ["T002"],
                "research_conclusions": '{"T001":"INFEASIBLE"}',
            },
        },
        ctx,
    )
    assert blk.status is StepStatus.FAILED
    assert "INFEASIBLE_RESEARCH_DEPENDENCY" in {v["code"] for v in blk.output["violations"]}

    # experiment_exit detects completed DEMO task in tasks_path and blocks research-only evidence
    exp_dir = tmp_path / "tests/explore/EXP-001-mixed"
    exp_dir.mkdir(parents=True)
    demo_file = exp_dir / "demo.py"
    demo_file.write_text("print('hi')\n", encoding="utf-8")
    (exp_dir / "tasks.json").write_text(
        json.dumps(
            make_tasks_json(
                [
                    {"task_id": "T001", "task_type": "RESEARCH", "mode": "TECH", "description": "Benchmark", "refs": ["EXP-001"], "done_when": "metrics", "status": "COMPLETED"},
                    {"task_id": "T002", "task_type": "DEMO", "description": "Experience demo", "refs": ["EXP-001"], "done_when": "runnable", "status": "COMPLETED"},
                ],
                kind="explore",
            ),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    ev_base = {
        "schema_version": "1.0",
        "evidence_kind": "EXPERIMENT_RUN",
        "version_binding": {"product_version": {"version_id": "1.0.0"}, "contract_ref": None, "source_digests": {}},
        "environment": {"os": "Windows 11", "runtime": "Python 3.14", "deployment_target": "local", "data_profile": "synthetic", "contains_sensitive_data": False},
        "input": {"summary": "safe", "sample_refs": [], "parameters": {}},
        "recorded_at": "2026-12-23T00:00:00Z",
        "execution_status": "PASSED",
        "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implementer"},
        "test_asset": {"test_id": "EXP-001", "asset_path": "tests/explore/EXP-001-mixed/demo.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []},
    }
    ev_r = {**ev_base, "evidence_id": "EVD-701", "subject": {"object_kind": "experiment", "object_id": "EXP-001", "target_refs": ["EXP-001", "T001"]}, "method": {"kind": "benchmark", "command_or_steps": "py", "reproducible": True}, "actual_result": {"summary": "metrics", "metrics": {"ms": 12}, "artifacts": []}}
    ev_d = {**ev_base, "evidence_id": "EVD-702", "subject": {"object_kind": "experiment", "object_id": "EXP-001", "target_refs": ["EXP-001", "T002"]}, "method": {"kind": "demo_execution", "command_or_steps": "py demo.py", "reproducible": True}, "actual_result": {"summary": "ran", "metrics": {}, "artifacts": ["tests/explore/EXP-001-mixed/demo.py"], "demo_runnable": True}}
    ev_r_rel = "tests/explore/EXP-001-mixed/EVD-701.json"
    ev_d_rel = "tests/explore/EXP-001-mixed/EVD-702.json"
    (tmp_path / ev_r_rel).write_text(json.dumps(ev_r), encoding="utf-8")
    (tmp_path / ev_d_rel).write_text(json.dumps(ev_d), encoding="utf-8")

    exp_bad = step.execute(
        {
            "id": "v-exp-bad",
            "type": "validate",
            "check": "experiment_exit",
            "inputs": {
                "explore_dir": "tests/explore/EXP-001-mixed",
                "tasks_path": "tests/explore/EXP-001-mixed/tasks.json",
                "written_paths": ["tests/explore/EXP-001-mixed/demo.py"],
                "evidence_paths": [ev_r_rel],
            },
        },
        ctx,
    )
    assert exp_bad.status is StepStatus.FAILED
    assert "DEMO_NOT_RUNNABLE" in {v["code"] for v in exp_bad.output["violations"]}

    exp_ok = step.execute(
        {
            "id": "v-exp-ok",
            "type": "validate",
            "check": "experiment_exit",
            "inputs": {
                "explore_dir": "tests/explore/EXP-001-mixed",
                "tasks_path": "tests/explore/EXP-001-mixed/tasks.json",
                "written_paths": ["tests/explore/EXP-001-mixed/demo.py"],
                "evidence_paths": [ev_r_rel, ev_d_rel],
            },
        },
        ctx,
    )
    assert exp_ok.status is StepStatus.COMPLETED, exp_ok.error

    # PR #85 r5030427216: deleting the demo artifact fails experiment_exit & task_completion.
    demo_file.unlink()
    exp_deleted = step.execute(
        {
            "id": "v-exp-deleted",
            "type": "validate",
            "check": "experiment_exit",
            "inputs": {
                "explore_dir": "tests/explore/EXP-001-mixed",
                "tasks_path": "tests/explore/EXP-001-mixed/tasks.json",
                "written_paths": [],
                "evidence_paths": [ev_r_rel, ev_d_rel],
            },
        },
        ctx,
    )
    assert exp_deleted.status is StepStatus.FAILED
    assert "DEMO_NOT_RUNNABLE" in {v["code"] for v in exp_deleted.output["violations"]}
    demo_task_deleted = step.execute(
        {
            "id": "v-demo-deleted",
            "type": "validate",
            "check": "task_completion",
            "inputs": {
                "tasks_path": "tests/explore/EXP-001-mixed/tasks.json",
                "assigned_tasks": ["T002"],
                "completed_tasks": ["T002"],
                "work_kind": "EXPERIMENT",
                "explore_dir": "tests/explore/EXP-001-mixed",
                "product_version": "1.0.0",
                "evidence_records": [ev_d_rel],
            },
        },
        ctx,
    )
    assert demo_task_deleted.status is StepStatus.FAILED
    assert "DEMO_NOT_RUNNABLE" in {v["code"] for v in demo_task_deleted.output["violations"]}

    # PR #85 r5030427190: second BUGFIX without its own bound regression pair fails task_completion.
    bug_tasks = tmp_path / "bugs/BUG-TWO/tasks.json"
    bug_tasks.parent.mkdir(parents=True, exist_ok=True)
    bug_tasks.write_text(
        json.dumps(
            make_tasks_json(
                [
                    {"task_id": "T001", "task_type": "BUGFIX", "description": "Fix login", "refs": ["F-001"], "done_when": "login fixed", "status": "COMPLETED"},
                    {"task_id": "T002", "task_type": "BUGFIX", "description": "Fix billing", "refs": ["F-002"], "done_when": "billing fixed", "status": "COMPLETED"},
                ],
                kind="bug",
            ),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    b_xml = '<?xml version="1.0"?><testsuite><testcase classname="s" name="test_login"><failure/></testcase></testsuite>\n'
    a_xml = '<?xml version="1.0"?><testsuite><testcase classname="s" name="test_login"/></testsuite>\n'
    (tmp_path / "b.xml").write_bytes(b_xml.encode("utf-8"))
    (tmp_path / "a.xml").write_bytes(a_xml.encode("utf-8"))
    b_rep = {
        "report_id": "B-1", "path": "b.xml", "format": "junit-xml",
        "digest": "sha256:" + hashlib.sha256(b_xml.encode("utf-8")).hexdigest(),
        "product_version": "1.0.0", "contract_revision": "v1", "entrypoint": "pytest",
        "phase": "BEFORE_FIX", "target_tests": {"F-001": ["s::test_login"]},
    }
    a_rep = {
        "report_id": "A-1", "path": "a.xml", "format": "junit-xml",
        "digest": "sha256:" + hashlib.sha256(a_xml.encode("utf-8")).hexdigest(),
        "product_version": "1.0.1", "contract_revision": "v1", "entrypoint": "pytest",
        "phase": "AFTER_FIX", "target_tests": {"F-001": ["s::test_login"]},
    }
    bug_bad = step.execute(
        {
            "id": "v-bug-two",
            "type": "validate",
            "check": "task_completion",
            "inputs": {
                "tasks_path": "bugs/BUG-TWO/tasks.json",
                "assigned_tasks": ["T001", "T002"],
                "completed_tasks": ["T001", "T002"],
                "work_kind": "BUG_FIX",
                "product_version": "1.0.1",
                "contract_revision": "v1",
                "test_reports": [b_rep, a_rep],
            },
        },
        ctx,
    )
    assert bug_bad.status is StepStatus.FAILED
    assert [v["path"] for v in bug_bad.output["violations"] if v["code"] == "INVALID_BEFORE_AFTER_EVIDENCE"] == [
        "completed_tasks.T002",
    ]


def test_issue87_verify_authorization_forbids_combined_gate_and_enforces_engine_binding(tmp_path: Path) -> None:
    """Issue #87: REVIEW_APPROVAL and DELIVERY_AUTHORIZATION must come from distinct persisted Engine gates."""
    from sdd_workflow.workflows.step.gate import compute_gate_prompt_digest
    from tests.workflows._exit_fixtures import stage_deliver_exit, stage_human_decision

    fx = stage_deliver_exit(tmp_path)
    run_id = "run-issue87-bind"
    run_dir = tmp_path / ".sdd" / "workflows" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    g_review_id = "gate-rev-001"
    g_auth_id = "gate-auth-002"
    rev_digest = compute_gate_prompt_digest(
        step_id="review-prototype",
        message="Confirm prototype",
        options=["confirm-prototype", "revise-prototype", "pause"],
    )
    auth_digest = compute_gate_prompt_digest(
        step_id="authorize-post-freeze-delivery",
        message="Authorize delivery",
        options=["authorize-delivery", "select-partial-scope", "defer-delivery", "reject"],
    )

    rev_record = {
        "gate_id": g_review_id,
        "choice": "confirm-prototype",
        "question": "Confirm prototype",
        "prompt_digest": rev_digest,
        "provenance": {
            "channel": "native_select",
            "trust_level": "verified_human",
            "prompt_digest": rev_digest,
            "harness": "codex",
            "gate_id": g_review_id,
            "interaction_id": "turn-rev",
            "reference": f"run:run-issue87:gate:{g_review_id}:.sdd/attestations/rev.json",
        },
    }
    auth_record = {
        "gate_id": g_auth_id,
        "choice": "authorize-delivery",
        "question": "Authorize delivery",
        "prompt_digest": auth_digest,
        "provenance": {
            "channel": "native_select",
            "trust_level": "verified_human",
            "prompt_digest": auth_digest,
            "harness": "codex",
            "gate_id": g_auth_id,
            "interaction_id": "turn-auth",
            "reference": f"run:run-issue87:gate:{g_auth_id}:.sdd/attestations/auth.json",
        },
    }
    (run_dir / "state.json").write_text(
        json.dumps({
            "run_id": run_id,
            "workflow_id": "sdd",
            "checkpoint_schema": 4,
            "status": "running",
            "step_results": {
                "review-prototype": {"type": "gate", "status": "completed", "output": {"choice": "confirm-prototype", "last_decision": rev_record, "decisions": [rev_record]}},
                "authorize-post-freeze-delivery": {"type": "gate", "status": "completed", "output": {"choice": "authorize-delivery", "last_decision": auth_record, "decisions": [auth_record]}},
            },
        }),
        encoding="utf-8",
    )

    target_files = [
        "specs/001-wrong-char-retry/v1/contract.json",
        "specs/001-wrong-char-retry/v1/prototype.html",
        "specs/001-wrong-char-retry/v1/uat.json",
    ]
    rev_dec = stage_human_decision(
        tmp_path,
        decision_id="DEC-871",
        decision_kind="REVIEW_APPROVAL",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=target_files,
        included=["FR-001", "FR-002"],
        rel_path="decisions/DEC-871-review.json",
        source_override={
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": rev_record["provenance"]["reference"],
            "gate_id": g_review_id,
            "choice": "confirm-prototype",
            "selection_channel": "native_select",
            "harness": "codex",
            "prompt_digest": rev_digest,
        },
    )
    # 1. Negative: DELIVERY_AUTHORIZATION sharing the same gate_id as REVIEW_APPROVAL -> COMBINED_DECISION_FORBIDDEN
    combined_dec = stage_human_decision(
        tmp_path,
        decision_id="DEC-872",
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=target_files,
        included=["FR-001"],
        prerequisites=["DEC-871"],
        rel_path="decisions/DEC-872-combined.json",
        source_override={
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": rev_record["provenance"]["reference"],
            "gate_id": g_review_id,
            "choice": "confirm-prototype",
            "selection_channel": "native_select",
            "harness": "codex",
            "prompt_digest": rev_digest,
        },
    )
    from tests.governance import ratify

    ratify(tmp_path)
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path), run_id=run_id)
    combined_res = step.execute(
        {
            "id": "v-combined",
            "type": "validate",
            "check": "verify_authorization",
            "inputs": {
                "required_kind": "DELIVERY_AUTHORIZATION",
                "contract_path": fx["contract_path"],
                "review_approval_path": rev_dec,
                "authorization_path": combined_dec,
                "gate_decision": json.dumps(auth_record),
                "expected_choices": '["authorize-delivery"]',
                "require_gate_binding": True,
            },
        },
        ctx,
    )
    assert combined_res.output["data"]["outcome"] == "NEEDS_AUTHORIZATION", combined_res.output
    assert "COMBINED_DECISION_FORBIDDEN" in {v["code"] for v in combined_res.output["data"]["details"]}

    # 2. Negative: Forged gate_id not present in Engine state.json
    stage_human_decision(
        tmp_path,
        decision_id="DEC-873",
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=target_files,
        included=["FR-001"],
        prerequisites=["DEC-871"],
        rel_path="decisions/DEC-873-forged.json",
        source_override={
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": "run:run-issue87:gate:gate-forged-999:.sdd/attestations/forged.json",
            "gate_id": "gate-forged-999",
            "choice": "authorize-delivery",
            "selection_channel": "native_select",
            "harness": "codex",
            "prompt_digest": auth_digest,
        },
    )
    # Gate binding verification via record_human_decision rejects forged gate_id
    from sdd_workflow.core.data_contracts import record_human_decision

    forged_persist = record_human_decision(
        tmp_path,
        run_id=run_id,
        gate_step_or_id="gate-forged-999",
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        digest_paths=target_files,
        included=["FR-001"],
        prerequisites=["DEC-871"],
    )
    assert forged_persist["valid"] is False
    assert {"GATE_NOT_FOUND", "GATE_RECORD_NOT_FOUND"} & {v["code"] for v in forged_persist["violations"]}

    # 3. Negative: Partial authorization claiming ALL or exceeding REVIEW_APPROVAL scope fails
    bad_partial_dec = stage_human_decision(
        tmp_path,
        decision_id="DEC-874",
        decision_kind="DELIVERY_AUTHORIZATION",
        verdict="PARTIAL_APPROVE",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=target_files,
        included=["ALL"],
        excluded=["FR-002"],
        prerequisites=["DEC-871"],
        rel_path="decisions/DEC-874-partial-all.json",
        source_override={
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": auth_record["provenance"]["reference"],
            "gate_id": g_auth_id,
            "choice": "authorize-delivery",
            "selection_channel": "native_select",
            "harness": "codex",
            "prompt_digest": auth_digest,
        },
    )
    bad_partial_res = step.execute(
        {
            "id": "v-partial-all",
            "type": "validate",
            "check": "verify_authorization",
            "inputs": {
                "required_kind": "DELIVERY_AUTHORIZATION",
                "contract_path": fx["contract_path"],
                "review_approval_path": rev_dec,
                "authorization_path": bad_partial_dec,
                "gate_decision": json.dumps(auth_record),
                "expected_choices": '["authorize-delivery"]',
                "require_gate_binding": True,
            },
        },
        ctx,
    )
    assert bad_partial_res.output["data"]["outcome"] == "NEEDS_AUTHORIZATION"

    # 4. Positive: Distinct persisted Engine gates for REVIEW_APPROVAL and DELIVERY_AUTHORIZATION pass
    valid_dec = stage_human_decision(
        tmp_path,
        decision_id="DEC-875",
        decision_kind="DELIVERY_AUTHORIZATION",
        verdict="PARTIAL_APPROVE",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=target_files,
        included=["FR-001"],
        excluded=["FR-002"],
        prerequisites=["DEC-871"],
        rel_path="decisions/DEC-875-valid.json",
        source_override={
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": auth_record["provenance"]["reference"],
            "gate_id": g_auth_id,
            "choice": "authorize-delivery",
            "selection_channel": "native_select",
            "harness": "codex",
            "prompt_digest": auth_digest,
        },
    )
    ok_res = step.execute(
        {
            "id": "v-valid",
            "type": "validate",
            "check": "verify_authorization",
            "inputs": {
                "required_kind": "DELIVERY_AUTHORIZATION",
                "contract_path": fx["contract_path"],
                "review_approval_path": rev_dec,
                "authorization_path": valid_dec,
                "gate_decision": json.dumps(auth_record),
                "expected_choices": '["authorize-delivery"]',
                "require_gate_binding": True,
                "expected_scope": '["FR-001"]',
                "expected_excluded": '["FR-002"]',
            },
        },
        ctx,
    )
    assert ok_res.status is StepStatus.COMPLETED
    assert ok_res.output["data"]["outcome"] == "AUTHORIZED", ok_res.output


def test_issue87_validate_contract_enforces_confirmed_requirements_and_exclusions(tmp_path: Path) -> None:
    """Issue #87: validate_contract blocks unconfirmed requirements and excluded scope creep."""
    from sdd_workflow.workflows.step.gate import compute_gate_prompt_digest
    from tests.workflows._exit_fixtures import stage_deliver_exit

    fx = stage_deliver_exit(tmp_path)
    run_id = "run-issue87-contract"
    run_dir = tmp_path / ".sdd" / "workflows" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    req_gate_id = "gate-req-001"
    req_digest = compute_gate_prompt_digest(
        step_id="confirm-requirements",
        message="Confirm requirements",
        options=["confirm-requirements", "revise-requirements", "pause"],
    )
    req_record = {
        "gate_id": req_gate_id,
        "choice": "confirm-requirements",
        "question": "Confirm requirements",
        "prompt_digest": req_digest,
        "binding": {"stage": "requirement_confirmation", "scope_excluded": ["FR-999"]},
        "provenance": {
            "channel": "native_select",
            "trust_level": "verified_human",
            "prompt_digest": req_digest,
            "harness": "codex",
            "gate_id": req_gate_id,
            "interaction_id": "turn-req",
            "reference": f"run:run-issue87:gate:{req_gate_id}:.sdd/attestations/req.json",
        },
    }
    excl_gate_id = "gate-req-excl"
    excl_record = {
        **req_record,
        "gate_id": excl_gate_id,
        "binding": {"stage": "requirement_confirmation", "scope_excluded": ["FR-001"]},
        "provenance": {
            **req_record["provenance"],
            "gate_id": excl_gate_id,
            "reference": f"run:run-issue87:gate:{excl_gate_id}:.sdd/attestations/req-excl.json",
        },
    }
    (run_dir / "state.json").write_text(
        json.dumps({
            "run_id": run_id,
            "workflow_id": "sdd",
            "checkpoint_schema": 4,
            "status": "running",
            "step_results": {
                "confirm-requirements": {"type": "gate", "status": "completed", "output": {"choice": "confirm-requirements", "last_decision": req_record, "decisions": [req_record, excl_record]}},
            },
        }),
        encoding="utf-8",
    )

    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path), run_id=run_id)

    # 1. Missing confirmed requirements gate fails when required
    missing = step.execute(
        {
            "id": "vc-missing",
            "type": "validate",
            "check": "validate_contract",
            "inputs": {
                "contract_path": fx["contract_path"],
                "require_confirmed_requirements": True,
            },
        },
        ctx,
    )
    assert missing.status is StepStatus.FAILED

    # 2. Stale prompt_digest fails
    stale_rec = dict(req_record, prompt_digest="sha256:" + "1" * 64)
    stale = step.execute(
        {
            "id": "vc-stale",
            "type": "validate",
            "check": "validate_contract",
            "inputs": {
                "contract_path": fx["contract_path"],
                "require_confirmed_requirements": True,
                "confirmed_requirements_gate": json.dumps(stale_rec),
            },
        },
        ctx,
    )
    assert stale.status is StepStatus.FAILED
    assert "STALE_GATE_DIGEST" in {v["code"] for v in stale.output["violations"]}

    # 3. Excluded item from confirmed requirements appearing in contract scope fails with EXCLUDED_SCOPE_VIOLATION
    excluded_hit = step.execute(
        {
            "id": "vc-excl",
            "type": "validate",
            "check": "validate_contract",
            "inputs": {
                "contract_path": fx["contract_path"],
                "strict": True,
                "require_confirmed_requirements": True,
                "confirmed_requirements_gate": json.dumps(excl_record),
            },
        },
        ctx,
    )
    assert excluded_hit.status is StepStatus.FAILED
    assert "EXCLUDED_SCOPE_VIOLATION" in {v["code"] for v in excluded_hit.output["violations"]}

    # 4. Valid confirmed requirements gate passes and returns confirmed_requirements_gate_id
    ok = step.execute(
        {
            "id": "vc-ok",
            "type": "validate",
            "check": "validate_contract",
            "inputs": {
                "contract_path": fx["contract_path"],
                "require_confirmed_requirements": True,
                "confirmed_requirements_gate": json.dumps(req_record),
            },
        },
        ctx,
    )
    assert ok.status is StepStatus.COMPLETED, ok.error
    assert ok.output["data"]["confirmed_requirements_gate_id"] == req_gate_id


def test_scope_snapshot_validate_check_is_deterministic_and_readonly(tmp_path: Path) -> None:
    from sdd_workflow.workflows.step.validate import _load_contract_check

    cc = _load_contract_check()

    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))
    eff = {"outcome": "BUG", "scope_included": ["Fix rate limiter"], "matched_domains": ["DOM-CLI-SDK"]}
    goal = "Fix off-by-one in src/limiter.py"

    res = step.execute(
        {
            "id": "snap-scope",
            "type": "validate",
            "check": "scope_snapshot",
            "inputs": {"effective_context": eff, "user_goal": goal, "clarification_decisions": []},
        },
        ctx,
    )
    assert res.status is StepStatus.COMPLETED, res.error
    assert res.output["valid"] is True
    expected = cc._compute_effective_context_digest(eff, user_goal=goal, clarification_decisions=[])
    assert res.output["data"]["scope_snapshot_digest"] == expected
    assert list(tmp_path.iterdir()) == []

    bad = step.execute(
        {"id": "snap-bad", "type": "validate", "check": "scope_snapshot", "inputs": {"unknown": 1}},
        ctx,
    )
    assert bad.status is StepStatus.FAILED

    # evaluate_cycle routes CONTRACT_CONFLICT to EXIT_TO_UPSTREAM even when tasks_path was not written.
    ev = step.execute(
        {
            "id": "eval-conflict",
            "type": "validate",
            "check": "evaluate_cycle",
            "inputs": {
                "primary_outcome": "SPECIFY",
                "work_kind": "DELIVER",
                "tasks_path": "specs/001-unwritten/tasks.json",
                "tasks_result": {"outcome": "CONTRACT_CONFLICT"},
                "engineering_ran": True,
                "stage06_ran": False,
                "stage07_ran": False,
            },
        },
        ctx,
    )
    assert ev.status is StepStatus.COMPLETED, ev.error
    assert ev.output["data"]["outcome"] == "EXIT_TO_UPSTREAM"
