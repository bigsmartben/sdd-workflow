"""Tests for the restricted built-in ``validate`` step type."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from specify_cli.workflows import STEP_REGISTRY, get_step_type
from specify_cli.workflows.base import RunStatus, StepContext, StepStatus
from specify_cli.workflows.engine import WorkflowDefinition, WorkflowEngine, validate_workflow
from specify_cli.workflows.step.validate import FORBIDDEN_FIELDS, ValidateStep
from tests.workflows._exit_fixtures import stage_accept_exit, stage_deliver_exit


def test_validate_step_is_explicitly_registered_and_shell_retained() -> None:
    assert isinstance(get_step_type("validate"), ValidateStep)
    assert "validate" in STEP_REGISTRY
    # ShellStep stays registered temporarily for custom YAML until #78 retires it.
    assert "shell" in STEP_REGISTRY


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
