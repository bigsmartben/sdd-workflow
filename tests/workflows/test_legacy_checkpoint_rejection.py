"""Byte-identical read-only rejection of all pre-upgrade checkpoints (#81)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sdd_workflow import app
from sdd_workflow.core.install import core_install
from sdd_workflow.workflows.base import RunStatus
from sdd_workflow.workflows.command_next import next_action
from sdd_workflow.workflows.engine import (
    CHECKPOINT_SCHEMA,
    RunState,
    WorkflowDefinition,
    WorkflowEngine,
    is_resumable_checkpoint,
)

runner = CliRunner()


def _seed_legacy_run(
    project: Path,
    run_id: str,
    workflow_id: str,
    *,
    checkpoint_schema: int | None = None,
    installed_workflow_id: str | None = None,
) -> tuple[Path, dict[str, bytes]]:
    runs_dir = project / ".sdd" / "workflows" / "runs" / run_id
    runs_dir.mkdir(parents=True, exist_ok=True)
    state_payload: dict = {
        "run_id": run_id,
        "workflow_id": workflow_id,
        "installed_workflow_id": installed_workflow_id if installed_workflow_id is not None else workflow_id,
        "installed_registry_root": str(project.resolve()),
        "status": "paused",
        "current_step_index": 0,
        "current_step_id": "step-1",
        "step_results": {
            "step-1": {
                "status": "paused",
                "output": {
                    "request": {
                        "request_id": "req-legacy-1",
                        "run_id": run_id,
                        "step_id": "step-1",
                        "kind": "prompt",
                        "prompt": "legacy prompt",
                        "attempt": 1,
                    }
                },
            }
        },
        "execution": None,
    }
    if checkpoint_schema is not None:
        state_payload["checkpoint_schema"] = checkpoint_schema
    # Remove None execution to satisfy RunState.load cleanly
    state_payload.pop("execution")
    (runs_dir / "state.json").write_text(json.dumps(state_payload, indent=2), encoding="utf-8")
    (runs_dir / "inputs.json").write_text(json.dumps({"inputs": {"spec": "old"}}), encoding="utf-8")
    (runs_dir / "log.jsonl").write_text('{"event":"paused"}\n', encoding="utf-8")
    snapshot = {name: (runs_dir / name).read_bytes() for name in ("state.json", "inputs.json", "log.jsonl")}
    return runs_dir, snapshot


@pytest.mark.parametrize(
    ("workflow_id", "schema"),
    [
        ("specify", None),   # non-Shell, missing checkpoint_schema
        ("explore", 1),      # non-Shell, checkpoint_schema=1
        ("refactor", 1),     # non-Shell, checkpoint_schema=1
        ("deliver", None),   # Shell, missing checkpoint_schema
        ("specify", 2),      # retired bundled workflow ID even with schema=2
        ("sdd", 3),          # pre-v4 checkpoint_schema=3 run rejected read-only
    ],
)
def test_legacy_runs_rejected_read_only_with_zero_locks_and_identical_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    workflow_id: str,
    schema: int | None,
) -> None:
    core_install(tmp_path, source="test-pin")
    run_id = f"leg-{workflow_id}-{schema or 'none'}"
    runs_dir, before = _seed_legacy_run(tmp_path, run_id, workflow_id, checkpoint_schema=schema)
    monkeypatch.chdir(tmp_path)

    loaded = RunState.load(run_id, tmp_path)
    assert not is_resumable_checkpoint(loaded)
    action = next_action(loaded)
    assert action["type"] == "none" and action.get("legacy") is True

    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    with pytest.raises(ValueError, match="cannot be resumed"):
        engine.resume(run_id)

    for args in (
        ["workflow", "next", run_id, "--json"],
        ["workflow", "resume", run_id, "--json"],
        ["workflow", "complete", run_id, "--request", "req-legacy-1", "--status", "completed", "--json"],
    ):
        res = runner.invoke(app, args)
        assert res.exit_code == 1, (args, res.output)
        assert "cannot be resumed" in res.output

    after = {name: (runs_dir / name).read_bytes() for name in before}
    assert after == before
    assert not list((tmp_path / ".sdd" / "workflows").glob(".*.lock"))


def test_custom_yaml_run_resumes_on_checkpoint_schema_four(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")
    wf_yaml = """
schema_version: "1.0"
workflow:
  id: custom-demo
  name: Custom Demo
  version: "1.0.0"
inputs:
  msg: {type: string, required: true}
steps:
  - id: ask
    type: prompt
    prompt: "Say {{ inputs.msg }}"
"""
    definition = WorkflowDefinition.from_string(wf_yaml)
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(definition, {"msg": "hello"})
    assert state.status is RunStatus.PAUSED
    assert state.checkpoint_schema == CHECKPOINT_SCHEMA == 4
    persisted = json.loads((state.runs_dir / "state.json").read_text(encoding="utf-8"))
    assert persisted["checkpoint_schema"] == 4
    assert is_resumable_checkpoint(RunState.load(state.run_id, tmp_path))

    from sdd_workflow.workflows.handoff import build_outcome

    req = next_action(state)["request"]
    done = engine.resume(
        state.run_id,
        outcome=build_outcome(req["request_id"], "completed", output="done"),
    )
    assert done.status is RunStatus.COMPLETED
