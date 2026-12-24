"""Tests for ``specify workflow next``."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

REPO = Path(__file__).resolve().parents[3]
SDD_WORKFLOW = REPO / "workflows" / "sdd" / "workflow.yml"


def _invoke(project_dir: Path, args: list[str]):
    from sdd_workflow import app

    with patch.object(Path, "cwd", return_value=project_dir):
        return CliRunner().invoke(app, args, catch_exceptions=False)


def _next(project_dir: Path, run_id: str) -> dict:
    result = _invoke(project_dir, ["workflow", "next", run_id, "--json"])
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def _complete(project_dir: Path, run_id: str, request: dict) -> dict:
    step_id = request["step_id"]
    base = step_id.split(":")[-1]
    if base.startswith("classify-goal"):
        outcome = "SPECIFY"
    elif base.startswith("specify"):
        outcome = "DRAFT_READY"
    elif base.startswith("qa-checklist-design"):
        outcome = "CHECKLIST_READY"
    elif base.startswith("qa-spec-review"):
        outcome = "PASS"
    elif base.startswith("qa-checklist-record"):
        outcome = "REVIEW_RECORDED"
    elif base.startswith("finalize-review"):
        outcome = "CONTRACT_APPROVED"
    else:
        outcome = "PASS"
    from tests.workflows.test_unified_sdd_workflow import (
        _legacy_build_qa_coverage_report,
        _legacy_materialize_stage_artifact,
    )

    payload: dict = {"outcome": outcome}
    if base.startswith("specify"):
        payload = _legacy_materialize_stage_artifact(
            project_dir, run_id, "specify", {"outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED"}
        )
    elif base.startswith("qa-spec-review"):
        payload = {
            "outcome": "PASS",
            "qa_coverage_report": _legacy_build_qa_coverage_report(project_dir, run_id, "qa-spec-review"),
        }
    (project_dir / "evd.txt").write_text("fixture evidence", encoding="utf-8")
    role_args: list[str] = []
    if request.get("kind") == "command":
        role_args.extend(["--role", request["role"]])
        if request.get("mode"):
            role_args.extend(["--mode", request["mode"]])
        role_args.extend(["--role-evidence", f"harness:codex:{request['role']}:{request['request_id']}:sess-1"])
    result = _invoke(
        project_dir,
        [
            "workflow", "complete", run_id, "--request", request["request_id"],
            "--status", "completed", *role_args, "--evidence", "evd.txt",
            "--result", json.dumps(payload), "--json",
        ],
    )
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def test_interrupted_harness_continues_from_next(project_dir, monkeypatch):
    """After every pause a fresh Harness session recovers the action from ``next``."""
    from sdd_workflow.core.install import core_install
    from sdd_workflow.workflows.step.gate import attestation as att_mod
    from tests.workflows._exit_fixtures import get_test_gate_authority

    authority = get_test_gate_authority()
    monkeypatch.setattr(att_mod, "default_gate_trust_anchor", lambda: authority.trust_anchor)

    core_install(project_dir, source="test-pin")
    run = json.loads(
        _invoke(
            project_dir,
            ["workflow", "run", str(SDD_WORKFLOW), "--input", "goal=x", "--json"],
        ).stdout
    )
    run_id = run["run_id"]
    seen = []
    gates_seen = []
    while True:
        action = _next(project_dir, run_id)
        seen.append(action["type"])
        if action["type"] == "request":
            assert action["request"] == run.get("request") or run.get("request") is None
            run = _complete(project_dir, run_id, action["request"])
        elif action["type"] == "gate":
            gate = action["gate"]
            step_base = gate["step_id"].split(":")[-1]
            gates_seen.append(step_base)
            assert gate["strict_choice"] is True
            assert gate["require_provenance"] is True
            assert gate["trust_anchor_configured"] is True
            assert gate["attestation_namespace"] == "sdd-workflow-gate-v1"
            assert gate.get("prompt_digest", "").startswith("sha256:")
            assert gate.get("binding_digest", "").startswith("sha256:")
            if step_base == "confirm-requirements":
                assert gate["options"] == ["confirm-requirements", "revise-requirements", "pause", "reject"]
                choice = "confirm-requirements"
            elif step_base == "review-prototype":
                assert gate["options"] == [
                    "confirm-prototype",
                    "revise-prototype",
                    "return-to-requirements",
                    "defer",
                    "abandon",
                    "reject",
                ]
                choice = "confirm-prototype"
            elif step_base == "authorize-post-freeze-delivery":
                assert gate["options"] == [
                    "authorize-delivery",
                    "select-partial-scope",
                    "defer-delivery",
                    "reject",
                ]
                choice = "defer-delivery"
            else:
                raise AssertionError(f"Unexpected gate step: {step_base}")
            gate_id = gate["gate_id"]
            att = authority.attest(project_dir, run_id, gate, choice)
            run = json.loads(
                _invoke(
                    project_dir,
                    [
                        "workflow", "resume", run_id,
                        "--gate-response", f"{gate_id}={choice}",
                        "--gate-source", att["attestation_path"],
                        "--json",
                    ],
                ).stdout
            )
        else:
            break
    # classify-goal -> confirm-requirements gate -> specify -> qa-checklist-design -> qa-spec-review -> qa-checklist-record -> review-prototype gate -> finalize-review -> authorize-post-freeze-delivery gate (defer-delivery) -> done
    assert gates_seen == ["confirm-requirements", "review-prototype", "authorize-post-freeze-delivery"]
    assert seen == ["request", "gate", "request", "request", "request", "request", "gate", "request", "gate", "done"]


def test_failed_run_reports_resume(project_dir):
    from sdd_workflow.core.install import core_install

    core_install(project_dir, source="test-pin")
    run = json.loads(
        _invoke(
            project_dir,
            ["workflow", "run", str(SDD_WORKFLOW), "--input", "goal=x", "--json"],
        ).stdout
    )
    res = _invoke(
        project_dir,
        [
            "workflow", "complete", run["run_id"], "--request",
            run["request"]["request_id"], "--status", "failed",
            "--role", "sdd-analyst", "--mode", "CLASSIFY", "--error", "nope",
        ],
    )
    assert res.exit_code == 1 and "Status: failed" in res.output and "Error: nope" in res.output, res.output
    action = _next(project_dir, run["run_id"])
    assert action["type"] == "resume"
    assert "nope" in action["error"]


def test_human_output_shows_request(project_dir):
    from sdd_workflow.core.install import core_install

    core_install(project_dir, source="test-pin")
    run = json.loads(
        _invoke(
            project_dir,
            ["workflow", "run", str(SDD_WORKFLOW), "--input", "goal=x", "--json"],
        ).stdout
    )
    result = _invoke(project_dir, ["workflow", "next", run["run_id"]])
    assert result.exit_code == 0
    assert run["request"]["request_id"] in result.output.replace("\n", "")


def test_unknown_run_fails(project_dir):
    result = _invoke(project_dir, ["workflow", "next", "missing-run"])
    assert result.exit_code == 1
