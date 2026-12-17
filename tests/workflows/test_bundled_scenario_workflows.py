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
    assert discovered == sorted(SCENARIO_IDS)
    assert not (WORKFLOWS_DIR / "speckit").exists()
    assert not (WORKFLOWS_DIR / "govern").exists()

    for wf_id in SCENARIO_IDS:
        text = (WORKFLOWS_DIR / wf_id / "workflow.yml").read_text(encoding="utf-8")
        definition = WorkflowDefinition.from_string(text)
        assert validate_workflow(definition) == [], wf_id
        assert definition.id == wf_id
        raw = yaml.safe_load(text)
        expected_inputs = {
            "accept": {"spec", "triage_verdict"},
            "refactor": {"spec", "contract_verdict", "architecture_verdict"},
        }.get(wf_id, {"spec"})
        assert set(raw.get("inputs", {})).issubset(expected_inputs) and "spec" in raw.get("inputs", {}), wf_id
        assert "speckit_review" not in text
        assert "type: workflow" not in text
        assert "workflow: speckit" not in text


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
    assert definition.version == "2.0.0"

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
