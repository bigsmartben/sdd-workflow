"""Tests for ``sdd workflow attest`` CLI and cryptographic gate attestation."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from tests.workflows._exit_fixtures import create_gate_test_authority

_STRICT_GATE_WF = """
schema_version: "1.0"
workflow:
  id: "attest-wf"
  name: "Attest Gate WF"
  version: "1.0.0"
steps:
  - id: confirm-requirements
    type: gate
    record_decisions: true
    strict_choice: true
    require_provenance: true
    binding:
      stage: requirement_confirmation
      version_basis: v1
      scope_included: ["FR-001"]
      scope_excluded: ["FR-999"]
    message: "Confirm requirements summary"
    options: [confirm-requirements, revise-requirements, pause, reject]
    on_reject: abort
"""


def _invoke(project_dir: Path, args: list[str], *, trust_anchor: Path | None = None):
    from sdd_workflow import app
    from sdd_workflow.workflows.step.gate import attestation as att_mod

    with patch.object(Path, "cwd", return_value=project_dir):
        if trust_anchor is not None:
            with patch.object(att_mod, "default_gate_trust_anchor", return_value=trust_anchor):
                return CliRunner().invoke(app, args, catch_exceptions=False)
        return CliRunner().invoke(app, args, catch_exceptions=False)


def _start_strict_run(project_dir: Path, *, trust_anchor: Path | None = None) -> tuple[str, dict, Path]:
    wf = project_dir / "attest.yml"
    wf.write_text(_STRICT_GATE_WF, encoding="utf-8")
    res = _invoke(project_dir, ["workflow", "run", str(wf), "--json"], trust_anchor=trust_anchor)
    assert res.exit_code == 0, res.output
    payload = json.loads(res.stdout)
    state_path = project_dir / ".sdd" / "workflows" / "runs" / payload["run_id"] / "state.json"
    return payload["run_id"], payload["gate"], state_path


def test_workflow_attest_signs_and_resumes_with_verified_trust_anchor(project_dir, tmp_path):
    authority = create_gate_test_authority(tmp_path / "external-auth")
    run_id, gate, state_path = _start_strict_run(project_dir, trust_anchor=authority.trust_anchor)
    gid = gate["gate_id"]
    before_bytes = state_path.read_bytes()

    assert gate["attestation_namespace"] == "sdd-workflow-gate-v1"
    assert gate["trust_anchor_configured"] is True
    assert gate["binding_digest"].startswith("sha256:")

    att_rel = ".sdd/attestations/confirm-req.json"
    res = _invoke(
        project_dir,
        [
            "workflow", "attest", run_id,
            "--gate", gid,
            "--choice", "confirm-requirements",
            "--signer", authority.signer,
            "--key", str(authority.private_key),
            "--output", att_rel,
            "--channel", "human_cli",
            "--harness", "human-cli",
            "--json",
        ],
        trust_anchor=authority.trust_anchor,
    )
    assert res.exit_code == 0, res.output
    summary = json.loads(res.stdout)
    assert summary["verified_against_trust_anchor"] is True
    assert summary["namespace"] == "sdd-workflow-gate-v1"
    assert summary["binding_digest"] == gate["binding_digest"]
    assert summary["prompt_digest"] == gate["prompt_digest"]
    assert summary["attestation_sha256"].startswith("sha256:")
    # `workflow attest` is strictly read-only on state.json
    assert state_path.read_bytes() == before_bytes

    envelope = json.loads((project_dir / att_rel).read_text(encoding="utf-8"))
    assert envelope["kind"] == "sdd_gate_attestation"
    assert envelope["signature"]["format"] == "sshsig"
    assert envelope["signature"]["namespace"] == "sdd-workflow-gate-v1"
    assert envelope["payload"]["binding"] == gate["binding"]

    resumed = _invoke(
        project_dir,
        [
            "workflow", "resume", run_id,
            "--gate-response", f"{gid}=confirm-requirements",
            "--gate-source", att_rel,
            "--json",
        ],
        trust_anchor=authority.trust_anchor,
    )
    assert resumed.exit_code == 0, resumed.stderr
    assert json.loads(resumed.stdout)["status"] == "completed"
    final_state = json.loads(state_path.read_text(encoding="utf-8"))
    prov = final_state["step_results"]["confirm-requirements"]["output"]["last_decision"]["provenance"]
    assert prov["verification_method"] == "sshsig_allowed_signers"
    assert prov["signer"] == authority.signer
    assert prov["channel"] == "human_cli"
    assert prov["attestation_sha256"] == summary["attestation_sha256"]
    assert prov["binding_digest"] == gate["binding_digest"]


def test_workflow_attest_rejects_in_repo_key_bad_choice_and_invalid_inputs(project_dir, tmp_path):
    authority = create_gate_test_authority(tmp_path / "external-auth")
    in_repo_key = project_dir / "agent-key"
    in_repo_key.write_text(authority.private_key.read_text(encoding="utf-8"), encoding="utf-8")

    run_id, gate, state_path = _start_strict_run(project_dir, trust_anchor=authority.trust_anchor)
    gid = gate["gate_id"]
    before_bytes = state_path.read_bytes()

    # Key inside project_root is rejected
    bad_key = _invoke(
        project_dir,
        [
            "workflow", "attest", run_id,
            "--gate", gid,
            "--choice", "confirm-requirements",
            "--signer", authority.signer,
            "--key", str(in_repo_key),
            "--output", "att.json",
            "--json",
        ],
        trust_anchor=authority.trust_anchor,
    )
    assert bad_key.exit_code == 1
    assert "outside the project root" in " ".join(bad_key.stderr.split())

    # Natural language, wrong gate, path escape, bad signer, bad channel all rejected
    for extra_args in (
        ["--gate", gid, "--choice", "looks good", "--signer", authority.signer, "--output", "att.json"],
        ["--gate", "wrong-gate", "--choice", "confirm-requirements", "--signer", authority.signer, "--output", "att.json"],
        ["--gate", gid, "--choice", "confirm-requirements", "--signer", "-evil", "--output", "att.json"],
        ["--gate", gid, "--choice", "confirm-requirements", "--signer", "*", "--output", "att.json"],
        ["--gate", gid, "--choice", "confirm-requirements", "--signer", authority.signer, "--output", "../escape.json"],
        ["--gate", gid, "--choice", "confirm-requirements", "--signer", authority.signer, "--output", "att.txt"],
        ["--gate", gid, "--choice", "confirm-requirements", "--signer", authority.signer, "--output", "att.json", "--channel", "terminal_tty"],
    ):
        res = _invoke(
            project_dir,
            ["workflow", "attest", run_id, "--key", str(authority.private_key), *extra_args, "--json"],
            trust_anchor=authority.trust_anchor,
        )
        assert res.exit_code == 1, extra_args
        assert not res.stdout and "Error:" in res.stderr
    assert state_path.read_bytes() == before_bytes


def test_workflow_attest_without_trust_anchor_surfaces_capability_boundary_on_resume(project_dir, tmp_path):
    missing_anchor = tmp_path / "missing-config" / "gate-allowed-signers"
    authority = create_gate_test_authority(tmp_path / "external-key-only")
    run_id, gate, state_path = _start_strict_run(project_dir, trust_anchor=missing_anchor)
    gid = gate["gate_id"]
    assert gate["trust_anchor_configured"] is False
    before_bytes = state_path.read_bytes()

    att_res = _invoke(
        project_dir,
        [
            "workflow", "attest", run_id,
            "--gate", gid,
            "--choice", "confirm-requirements",
            "--signer", authority.signer,
            "--key", str(authority.private_key),
            "--output", "att.json",
            "--json",
        ],
        trust_anchor=missing_anchor,
    )
    assert att_res.exit_code == 0, att_res.output
    assert json.loads(att_res.stdout)["verified_against_trust_anchor"] is False

    # Resuming fails closed and leaves state.json untouched when no trust anchor exists
    resume_res = _invoke(
        project_dir,
        [
            "workflow", "resume", run_id,
            "--gate-response", f"{gid}=confirm-requirements",
            "--gate-source", "att.json",
            "--json",
        ],
        trust_anchor=missing_anchor,
    )
    assert resume_res.exit_code == 1
    assert "remain PAUSED" in resume_res.stderr
    assert state_path.read_bytes() == before_bytes
