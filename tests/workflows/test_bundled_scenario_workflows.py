"""Guards for the single bundled unified workflow (workflows/sdd/workflow.yml)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from specify_cli.core.install import core_install
from specify_cli.workflows.base import RunStatus
from specify_cli.workflows.command_next import next_action
from specify_cli.workflows.engine import WorkflowDefinition, WorkflowEngine, validate_workflow
from specify_cli.workflows.handoff import build_outcome
from specify_cli.workflows.step import gate as gate_module
from specify_cli.workflows.step.gate import GateResponse

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / "workflows"


def _all_steps(steps):
    for step in steps:
        yield step
        for key in ("steps", "then", "else"):
            if isinstance(step.get(key), list):
                yield from _all_steps(step[key])
        for branch in (step.get("cases") or {}).values():
            yield from _all_steps(branch or [])


def test_bundled_workflows_are_strictly_unified_sdd() -> None:
    """Only workflows/sdd ships, with entry_input=goal, entry_skill=sdd-workflow, and zero shell steps."""
    discovered = sorted(p.name for p in WORKFLOWS_DIR.iterdir() if p.is_dir())
    assert discovered == ["sdd"]
    for retired in ("accept", "deliver", "explore", "refactor", "specify", "speckit", "govern"):
        assert not (WORKFLOWS_DIR / retired).exists(), retired

    text = (WORKFLOWS_DIR / "sdd" / "workflow.yml").read_text(encoding="utf-8")
    definition = WorkflowDefinition.from_string(text)
    assert validate_workflow(definition) == []
    assert definition.id == "sdd"
    raw = yaml.safe_load(text)
    assert raw["workflow"]["entry_input"] == "goal"
    assert raw["workflow"]["entry_skill"] == "sdd-workflow"
    assert set(raw.get("inputs", {})) == {"goal"}
    assert "DIRECT_FIX" not in text
    assert "speckit.triage" not in text
    assert all(step.get("type") != "shell" for step in _all_steps(raw["steps"]))


def test_sdd_deliver_authorization_gate_blocks_without_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unified sdd pauses cleanly at authorize-delivery when NEEDS_AUTHORIZATION, never auto-approves."""
    from tests.workflows._exit_fixtures import get_test_gate_authority

    authority = get_test_gate_authority()
    core_install(tmp_path, source="test-pin")
    engine = WorkflowEngine(
        tmp_path,
        allow_gate_prompt=False,
        gate_trust_anchor=authority.trust_anchor,
    )
    definition = engine.load_workflow("sdd")
    assert definition.id == "sdd"

    state = engine.execute(definition, {"goal": "Deliver wrong-char-retry@v1 slice"})
    assert state.status is RunStatus.PAUSED
    ev = tmp_path / "evd.txt"
    ev.write_text("checked", encoding="utf-8")

    # check-governance-start runs automatically; classify-goal is first request (sdd-analyst).
    req = next_action(state)["request"]
    assert req["operation"] == "speckit.specify"
    assert req["role"] == "sdd-analyst"
    assert req["mode"] == "CLASSIFY"
    # Deterministic verify_authorization runs immediately and pauses at authorize-delivery gate!
    paused = engine.resume(
        state.run_id,
        outcome=build_outcome(
            req["request_id"],
            "completed",
            evidence=["evd.txt"],
            result={"outcome": "DELIVER", "context_kind": "feature"},
            invoked_role="sdd-analyst",
            invoked_mode="CLASSIFY",
            role_evidence=f"harness:codex:{req['role']}:{req['request_id']}:sess-1",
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
    assert pending_gate["require_provenance"] is True
    att = authority.attest(tmp_path, paused.run_id, pending_gate, "reject")
    aborted = engine.resume(
        paused.run_id,
        gate_response=GateResponse(
            pending_gate["gate_id"],
            "reject",
            source=att["attestation_path"],
        ),
    )
    assert aborted.status is RunStatus.ABORTED
    assert not any(k.split(":")[-1] == "tasks" for k in aborted.step_results)
