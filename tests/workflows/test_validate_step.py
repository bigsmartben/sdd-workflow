"""Tests for the restricted built-in ``validate`` step type."""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from specify_cli.workflows import STEP_REGISTRY, get_step_type
from specify_cli.workflows.base import RunStatus, StepContext, StepStatus
from specify_cli.workflows.engine import WorkflowDefinition, WorkflowEngine, validate_workflow
from specify_cli.workflows.step.validate import FORBIDDEN_FIELDS, ValidateStep
from tests.workflows._exit_fixtures import stage_accept_exit, stage_deliver_exit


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

    # Drift in constitution fails comparison.
    constitution = tmp_path / ".sdd" / "memory" / "constitution.md"
    constitution.parent.mkdir(parents=True)
    constitution.write_text("# Constitution\n\n## Approved Engineering Decisions\n\n- Decision: `dec.json`\n", encoding="utf-8")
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


def test_validate_task_steps_preserve_legacy_uat_and_reject_skipped_reports(tmp_path: Path) -> None:
    import hashlib

    tasks = tmp_path / "tasks.md"
    tasks.write_text(
        "- [ ] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes\n"
        "- [ ] T002 [UAT] Legacy UAT | Refs: UAT-001 | Depends: T001 | Done when: legacy pass\n",
        encoding="utf-8",
    )
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))

    # Default preserves legacy [UAT] tasks when assigning unrelated FEATURE work.
    assign_ok = step.execute(
        {
            "id": "assign-ok",
            "type": "validate",
            "check": "task_assignment",
            "inputs": {"tasks_path": "tasks.md", "assigned_tasks": ["T001"]},
        },
        ctx,
    )
    assert assign_ok.status is StepStatus.COMPLETED, assign_ok.error

    # Explicit allow_legacy_uat=False still enforces prohibition on [UAT] tasks.
    assign_strict = step.execute(
        {
            "id": "assign-strict",
            "type": "validate",
            "check": "task_assignment",
            "inputs": {"tasks_path": "tasks.md", "assigned_tasks": ["T001"], "allow_legacy_uat": False},
        },
        ctx,
    )
    assert assign_strict.status is StepStatus.FAILED
    assert "FORBIDDEN_UAT_TASK" in {v["code"] for v in assign_strict.output["violations"]}

    # Allowlist permits preserved legacy ID T002 and blocks newly added T003.
    tasks.write_text(
        "- [X] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes\n"
        "- [ ] T002 [UAT] Legacy UAT | Refs: UAT-001 | Depends: T001 | Done when: legacy pass\n"
        "- [ ] T003 [UAT] New UAT | Refs: UAT-002 | Depends: T001 | Done when: forbidden\n",
        encoding="utf-8",
    )
    assign_new_uat = step.execute(
        {
            "id": "assign-new-uat",
            "type": "validate",
            "check": "task_assignment",
            "inputs": {
                "tasks_path": "tasks.md",
                "assigned_tasks": ["T001"],
                "allowed_legacy_uat_ids": ["T002"],
            },
        },
        ctx,
    )
    assert assign_new_uat.status is StepStatus.FAILED
    assert "FORBIDDEN_UAT_TASK" in {v["code"] for v in assign_new_uat.output["violations"]}

    # Completion preserves legacy T002, rejects skipped-only JUnit, accepts passing JUnit.
    tasks.write_text(
        "- [X] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes\n"
        "- [ ] T002 [UAT] Legacy UAT | Refs: UAT-001 | Depends: T001 | Done when: legacy pass\n",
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
                "tasks_path": "tasks.md",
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
                "tasks_path": "tasks.md",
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


def test_remediation_exit_validates_bug_and_converge_routes(tmp_path: Path) -> None:
    acc_fx = stage_accept_exit(tmp_path, findings=("F-001",), product_version="1.0.1", signoff_key="item_signoff", prefix="rembug")
    del_fx = stage_deliver_exit(tmp_path, state_name="rem-converge-state.json")
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))

    # Standalone BUG positive (VERIFIED state with before/after regression and matching converge conditions)
    bug_ok = step.execute(
        {
            "id": "rem-bug-ok",
            "type": "validate",
            "check": "remediation_exit",
            "inputs": {
                "primary_outcome": "BUG",
                "fix_auth": {"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "excluded": []},
                "fix_auth_request_id": "req-fix",
                "deliverable": {"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"},
                "converge": {"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]},
                "handoff": acc_fx["verified"],
                "handoff_evidence": [acc_fx["verified_path"]],
            },
        },
        ctx,
    )
    assert bug_ok.status is StepStatus.COMPLETED, bug_ok.error

    # Arbitrary non-state evidence file rejected
    bogus = tmp_path / "bogus.txt"
    bogus.write_text("arbitrary", encoding="utf-8")
    bug_bogus = step.execute(
        {
            "id": "rem-bug-bogus",
            "type": "validate",
            "check": "remediation_exit",
            "inputs": {
                "primary_outcome": "BUG",
                "fix_auth": {"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "excluded": []},
                "deliverable": {"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"},
                "converge": {"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]},
                "handoff": {"outcome": "READY_FOR_ACCEPTANCE", "state_path": "bogus.txt"},
                "handoff_evidence": ["bogus.txt"],
            },
        },
        ctx,
    )
    assert bug_bogus.status is StepStatus.FAILED

    # Unauthorized / missing finding rejected
    bug_scope = step.execute(
        {
            "id": "rem-bug-scope",
            "type": "validate",
            "check": "remediation_exit",
            "inputs": {
                "primary_outcome": "BUG",
                "fix_auth": {"outcome": "FIX_AUTHORIZED", "included": ["F-001", "F-002"], "excluded": []},
                "deliverable": {"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"},
                "converge": {"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]},
                "handoff": acc_fx["verified"],
                "handoff_evidence": [acc_fx["verified_path"]],
            },
        },
        ctx,
    )
    assert bug_scope.status is StepStatus.FAILED
    assert "MISSING_REQUIRED_VERIFICATION" in {v["code"] for v in bug_scope.output["violations"]}

    # Standalone BUG claiming READY_FOR_ACCEPTANCE without before/after REGRESSION_CHECK rejected
    del_state = json.loads((tmp_path / del_fx["state_path"]).read_text(encoding="utf-8"))
    del_state["domain_result"]["scope"]["included"].append("F-001")
    bug_rfa_path = "rem-bug-rfa.json"
    (tmp_path / bug_rfa_path).write_text(json.dumps(del_state), encoding="utf-8")
    bug_rfa_bad = step.execute(
        {
            "id": "rem-bug-rfa-bad",
            "type": "validate",
            "check": "remediation_exit",
            "inputs": {
                "primary_outcome": "BUG",
                "fix_auth": {"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "excluded": []},
                "deliverable": del_fx["deliverable"],
                "converge": del_fx["converge"],
                "handoff": {"outcome": "READY_FOR_ACCEPTANCE", "state_path": bug_rfa_path},
                "handoff_evidence": [bug_rfa_path],
            },
        },
        ctx,
    )
    assert bug_rfa_bad.status is StepStatus.FAILED
    assert "INVALID_BEFORE_AFTER_EVIDENCE" in {v["code"] for v in bug_rfa_bad.output["violations"]}

    # Standalone CONVERGE positive (READY_FOR_ACCEPTANCE matching converge.required_conditions)
    conv_ok = step.execute(
        {
            "id": "rem-conv-ok",
            "type": "validate",
            "check": "remediation_exit",
            "inputs": {
                "primary_outcome": "CONVERGE",
                "deliverable": del_fx["deliverable"],
                "converge": del_fx["converge"],
                "handoff": del_fx["handoff"],
                "handoff_evidence": [del_fx["state_path"]],
            },
        },
        ctx,
    )
    assert conv_ok.status is StepStatus.COMPLETED, conv_ok.error

    # Standalone CONVERGE missing converge.required_conditions rejected
    conv_missing = step.execute(
        {
            "id": "rem-conv-missing",
            "type": "validate",
            "check": "remediation_exit",
            "inputs": {
                "primary_outcome": "CONVERGE",
                "deliverable": del_fx["deliverable"],
                "converge": {"outcome": "CONVERGED", "required_conditions": []},
                "handoff": del_fx["handoff"],
                "handoff_evidence": [del_fx["state_path"]],
            },
        },
        ctx,
    )
    assert conv_missing.status is StepStatus.FAILED
    assert "MISSING_REQUIRED_VERIFICATION" in {v["code"] for v in conv_missing.output["violations"]}

    # Standalone CONVERGE version mismatch rejected
    conv_ver = step.execute(
        {
            "id": "rem-conv-ver",
            "type": "validate",
            "check": "remediation_exit",
            "inputs": {
                "primary_outcome": "CONVERGE",
                "deliverable": {"outcome": "DELIVERABLE_READY", "product_version": "9.9.9"},
                "converge": del_fx["converge"],
                "handoff": del_fx["handoff"],
                "handoff_evidence": [del_fx["state_path"]],
            },
        },
        ctx,
    )
    assert conv_ver.status is StepStatus.FAILED
    assert "VERSION_MISMATCH" in {v["code"] for v in conv_ver.output["violations"]}


def test_validate_step_enforces_typed_tasks_conclusions_and_experiment_demo_exit(tmp_path: Path) -> None:
    step = ValidateStep()
    ctx = StepContext(project_root=str(tmp_path))

    # Retired BUILD rejected at ValidateStep boundary
    retired = tmp_path / "retired.md"
    retired.write_text("- [ ] T001 [BUILD] Old | Refs: FR-001 | Depends: none | Done when: ok\n", encoding="utf-8")
    r_res = step.execute(
        {"id": "v-ret", "type": "validate", "check": "task_assignment", "inputs": {"tasks_path": "retired.md", "assigned_tasks": ["T001"]}},
        ctx,
    )
    assert r_res.status is StepStatus.FAILED
    assert "RETIRED_TASK_TYPE" in {v["code"] for v in r_res.output["violations"]}

    # Infeasible research conclusion blocks dependent FEATURE via JSON-encoded research_conclusions
    mixed = tmp_path / "mixed.md"
    mixed.write_text(
        "- [X] T001 [RESEARCH] Probe | Mode: TECH | Refs: FR-001 | Depends: none | Done when: measured\n"
        "- [ ] T002 [FEATURE] Ship | Refs: FR-001 | Depends: T001 | Done when: passes\n",
        encoding="utf-8",
    )
    blk = step.execute(
        {
            "id": "v-blk",
            "type": "validate",
            "check": "task_assignment",
            "inputs": {
                "tasks_path": "mixed.md",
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
    (exp_dir / "tasks.md").write_text(
        "- [X] T001 [RESEARCH] Benchmark | Mode: TECH | Refs: EXP-001 | Depends: none | Done when: metrics\n"
        "- [X] T002 [DEMO] Experience demo | Refs: EXP-001 | Depends: none | Done when: runnable\n",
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
        "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implement"},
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
                "tasks_path": "tests/explore/EXP-001-mixed/tasks.md",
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
                "tasks_path": "tests/explore/EXP-001-mixed/tasks.md",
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
                "tasks_path": "tests/explore/EXP-001-mixed/tasks.md",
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
                "tasks_path": "tests/explore/EXP-001-mixed/tasks.md",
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
    bug_tasks = tmp_path / "bugs/BUG-TWO/tasks.md"
    bug_tasks.parent.mkdir(parents=True, exist_ok=True)
    bug_tasks.write_text(
        "- [X] T001 [BUGFIX] Fix login | Refs: F-001 | Depends: none | Done when: login fixed\n"
        "- [X] T002 [BUGFIX] Fix billing | Refs: F-002 | Depends: none | Done when: billing fixed\n",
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
                "tasks_path": "bugs/BUG-TWO/tasks.md",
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
