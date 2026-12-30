"""Guards for the single bundled unified workflow (workflows/sdd/workflow.yml)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from sdd_workflow.core.install import core_install
from sdd_workflow.workflows.base import RunStatus
from sdd_workflow.workflows.command_next import next_action
from sdd_workflow.workflows.engine import WorkflowEngine
from sdd_workflow.workflows.handoff import build_outcome
from sdd_workflow.workflows.step import gate as gate_module
from sdd_workflow.workflows.step.gate import GateResponse

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / "workflows"


def test_sdd_deliver_authorization_gate_blocks_without_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unified sdd pauses cleanly at authorize-delivery when NEEDS_AUTHORIZATION, never auto-approves."""
    from tests.governance import ratify

    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    from tests.workflows._exit_fixtures import stage_deliver_exit

    fx = stage_deliver_exit(tmp_path)
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    definition = engine.load_workflow("sdd")
    assert definition.id == "sdd"

    state = engine.execute(definition, {"goal": "Deliver wrong-char-retry@v1 slice"})
    assert state.status is RunStatus.PAUSED
    ev = tmp_path / "evd.txt"
    ev.write_text("checked", encoding="utf-8")

    # check-governance-start runs automatically; classify-goal is first request (sdd-analyst).
    req = next_action(state)["request"]
    assert req["operation"] == "sdd.specify"
    assert req["role"] == "sdd-analyst"
    assert req["mode"] == "CLASSIFY"
    # Deterministic verify_authorization runs immediately and pauses at authorize-delivery gate!
    paused = engine.resume(
        state.run_id,
        outcome=build_outcome(
            req["request_id"],
            "completed",
            evidence=["evd.txt"],
            result={"outcome": "DELIVER", "context_kind": "feature", "contract_path": fx["contract_path"]},
            invoked_role="sdd-analyst",
            invoked_mode="CLASSIFY",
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
    stayed = engine.resume(paused.run_id)
    assert stayed.status is RunStatus.PAUSED
    assert len(prompts) == 0
    assert stayed.current_step_id == gate_id

    pending_gate = next_action(paused)["gate"]
    assert pending_gate["strict_choice"] is True
    aborted = engine.resume(
        paused.run_id,
        gate_response=GateResponse(pending_gate["gate_id"], "reject"),
    )
    assert aborted.status is RunStatus.ABORTED
    assert not any(k.split(":")[-1] == "tasks" for k in aborted.step_results)
