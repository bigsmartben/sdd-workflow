"""Guards for the five bundled scenario workflows (excluding legacy speckit/govern)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from specify_cli.workflows.base import RunStatus
from specify_cli.workflows.engine import WorkflowDefinition, validate_workflow
from specify_cli.workflows.handoff import build_outcome
from specify_cli.workflows.step import gate as gate_module

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / "workflows"
SCENARIO_IDS = ("accept", "deliver", "explore", "refactor", "specify")


def test_bundled_workflows_are_strictly_five_scenarios_with_used_inputs() -> None:
    """Only the five target scenarios ship and every declared input is referenced."""
    discovered = sorted(p.name for p in WORKFLOWS_DIR.iterdir() if p.is_dir())
    assert discovered == sorted((*SCENARIO_IDS, "sdd"))
    assert not (WORKFLOWS_DIR / "speckit").exists()
    assert not (WORKFLOWS_DIR / "govern").exists()

    for wf_id in SCENARIO_IDS:
        text = (WORKFLOWS_DIR / wf_id / "workflow.yml").read_text(encoding="utf-8")
        definition = WorkflowDefinition.from_string(text)
        assert validate_workflow(definition) == [], wf_id
        assert definition.id == wf_id
        raw = yaml.safe_load(text)
        assert set(raw.get("inputs", {})) == {"spec"}, wf_id
        assert "speckit_review" not in text
        assert "type: workflow" not in text
        assert "workflow: speckit" not in text
        if wf_id != "specify":
            assert "speckit.specify" not in text, wf_id


def test_deliver_verifies_layered_results_instead_of_rehearsing_uat() -> None:
    """Deliver has no independent UAT rehearsal; its exit is the strict check-state result."""
    text = (WORKFLOWS_DIR / "deliver" / "workflow.yml").read_text(encoding="utf-8")
    assert "rehears" not in text.lower()
    assert "UAT_EXECUTION" not in text
    definition = WorkflowDefinition.from_string(text)
    assert validate_workflow(definition) == []
    prompts = {
        step["id"]: step.get("prompt", "")
        for step in yaml.safe_load(text)["steps"]
        if step.get("type") == "prompt"
    }
    assert {"inventory-gaps", "verify-deliverable", "handoff-acceptance"} <= set(prompts)
    handoff = " ".join(prompts["handoff-acceptance"].split())
    assert "contract_check.py check-state" in handoff
    assert "test_reports" in handoff and "required_verifications" in handoff
    assert "Return READY_FOR_ACCEPTANCE only when check-state passes" in handoff
    assert "human_decision_state=PENDING" in handoff
    assert "never drop a required condition" in " ".join(prompts["inventory-gaps"].split()).lower()
    raw = yaml.safe_load(text)["steps"]
    exit_step = next(step for step in raw if step["id"] == "verify-deliver-exit")
    assert exit_step["type"] == "shell" and exit_step["strict"] is True
    assert exit_step["output_format"] == "json"
    assert "contract_check.py check-deliver-exit --json" in exit_step["run"]


def test_deliver_authorization_gate_preserves_scope_and_blocks_without_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deliver pauses cleanly at authorize-delivery when NEEDS_AUTHORIZATION, never auto-approves."""
    from specify_cli.core.install import core_install
    from specify_cli.workflows.command_next import next_action
    from specify_cli.workflows.engine import WorkflowEngine

    core_install(tmp_path, source="test-pin")
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    definition = engine.load_workflow("deliver")
    assert definition.version == "3.0.0"

    state = engine.execute(definition, {"spec": "wrong-char-retry@v1 slice"})
    assert state.status is RunStatus.PAUSED
    req = next_action(state)["request"]
    (tmp_path / "evd.txt").write_text("checked", encoding="utf-8")
    paused = engine.resume(
        state.run_id,
        outcome=build_outcome(
            req["request_id"],
            "completed",
            evidence=["evd.txt"],
            result={"outcome": "NEEDS_AUTHORIZATION", "summary": "Authorize wrong-char retry slice"},
        ),
    )
    assert paused.status is RunStatus.PAUSED
    gate_id = paused.current_step_id
    prompts: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(
        gate_module,
        "sys",
        SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: False)),
    )
    monkeypatch.setattr(
        gate_module.GateStep, "_prompt", staticmethod(lambda msg, opts: prompts.append((msg, opts)) or "reject")
    )
    # Non-interactive resume without explicit human decision stays paused cleanly
    stayed = engine.resume(paused.run_id)
    assert stayed.status is RunStatus.PAUSED
    assert len(prompts) == 0
    assert stayed.current_step_id == gate_id

    # Explicit rejection aborts before planning or building
    pending_gate_id = paused.step_results[gate_id]["output"]["gate_id"]
    from specify_cli.workflows.step.gate import GateResponse

    aborted = engine.resume(paused.run_id, gate_response=GateResponse(pending_gate_id, "reject"))
    assert aborted.status is RunStatus.ABORTED
    assert "tasks" not in aborted.step_results


def _all_steps(steps):
    for step in steps:
        yield step
        for key in ("steps", "then", "else"):
            if isinstance(step.get(key), list):
                yield from _all_steps(step[key])
        for branch in (step.get("cases") or {}).values():
            yield from _all_steps(branch or [])


def _text(step) -> str:
    body = step.get("prompt") or (step.get("input") or {}).get("args") or ""
    return " ".join(str(body).split())


def test_accept_enforces_structured_uat_and_shared_repair_standard() -> None:
    """Accept 3.0.0 organizes UAT by contract and holds both repair paths to one automated standard."""
    text = (WORKFLOWS_DIR / "accept" / "workflow.yml").read_text(encoding="utf-8")
    definition = WorkflowDefinition.from_string(text)
    assert definition.version == "3.0.0" and validate_workflow(definition) == []
    by_id = {step["id"]: step for step in _all_steps(yaml.safe_load(text)["steps"])}
    for required in (
        "prepare-acceptance", "present-scenarios", "collect-uat-feedback", "record-uat-feedback",
        "evaluate-round", "confirm-signoff", "record-signoff", "acceptance-rounds", "closeout",
    ):
        assert required in by_id, required
    assert set(by_id["prepare-acceptance"]["outcomes"]) >= {"CONTRACT_UAT", "DIRECT_FEEDBACK", "VERSION_MISMATCH"}

    repair_steps = ("direct-fix", "resume-direct-fix", "resume-direct-scope", "converge", "implement",
                    "resume-implement", "remediate-fix")
    for step_id in repair_steps:
        body = _text(by_id[step_id]).lower()
        assert "manual reproduction when automation is infeasible" not in body, step_id
        assert "without an agent" in body and "standard test entry" in body, step_id
        assert "regression test" in body and "fails before the fix" in body, step_id
        assert "real collaboration boundary" in body, step_id

    for step_id in ("verify", "reverify"):
        body = _text(by_id[step_id])
        for phrase in (
            "impact scope", "trace by finding", "test_reports", "BEFORE_FIX", "AFTER_FIX",
            "contract_check.py check-state", "Selective re-verification", "uat.md",
            "human_decision_state=PENDING", "REGRESSION_CHECK",
        ):
            assert phrase in body, (step_id, phrase)

    for step_id in ("record-uat-feedback", "record-signoff"):
        body = _text(by_id[step_id])
        assert "verify-authorization" in body and "check-state" in body, step_id
        assert "ACCEPTANCE_SIGNOFF" in body and "uat.md" in body, step_id
    assert "check-state" in _text(by_id["closeout"]) and "sdd-wf-specify" in _text(by_id["closeout"])
    assert "deliver_exit_satisfied" in _text(by_id["record-signoff"])
    assert by_id["collect-uat-feedback"]["options"][-1] == "reject"
    for shell_id, cmd in (
        ("check-accept-repair-exit", "check-accept-repair-exit --json"),
        ("verify-accept-exit", "check-accept-exit --json"),
    ):
        assert by_id[shell_id]["type"] == "shell"
        assert by_id[shell_id]["strict"] is True
        assert by_id[shell_id]["output_format"] == "json"
        assert f"contract_check.py {cmd}" in by_id[shell_id]["run"]
