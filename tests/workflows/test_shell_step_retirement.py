"""Retirement verification for Workflow ShellStep (#78).

Confirms that ``type: shell`` has no registered implementation, fails
validation and execution explicitly across top-level/nested/child definitions,
rejects unfinished historical checkpoints strictly read-only with zero lock
files, keeps completed historical runs readable, and preserves non-shell custom
workflow execution and recovery.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sdd_workflow import app
from sdd_workflow.core.install import core_install, core_status
from sdd_workflow.workflows import STEP_REGISTRY, get_step_type
from sdd_workflow.workflows.base import RunStatus
from sdd_workflow.workflows.command_next import next_action
from sdd_workflow.workflows.engine import (
    CHECKPOINT_SCHEMA,
    RunState,
    WorkflowDefinition,
    WorkflowEngine,
    is_resumable_checkpoint,
    validate_workflow,
)
from sdd_workflow.workflows.handoff import build_outcome

runner = CliRunner()


def _seed_shell_run(
    project: Path,
    run_id: str,
    workflow_yaml: str,
    *,
    status: str = "paused",
    checkpoint_schema: int = CHECKPOINT_SCHEMA,
    installed_workflow_id: str | None = None,
    execution: dict | None = None,
) -> tuple[Path, dict[str, bytes]]:
    runs_dir = project / ".sdd" / "workflows" / "runs" / run_id
    runs_dir.mkdir(parents=True, exist_ok=True)
    state_payload: dict = {
        "run_id": run_id,
        "workflow_id": "custom-shell",
        "status": status,
        "checkpoint_schema": checkpoint_schema,
        "current_step_index": 0,
        "current_step_id": "ask",
        "step_results": {
            "ask": {
                "status": "paused" if status == "paused" else status,
                "output": {
                    "request": {
                        "request_id": "req-shell-1",
                        "run_id": run_id,
                        "step_id": "ask",
                        "kind": "prompt",
                        "prompt": "do work",
                        "attempt": 1,
                    }
                },
            }
        },
    }
    if installed_workflow_id is not None:
        state_payload["installed_workflow_id"] = installed_workflow_id
        state_payload["installed_registry_root"] = str(project.resolve())
    if execution is not None:
        state_payload["execution"] = execution
    (runs_dir / "state.json").write_text(json.dumps(state_payload, indent=2), encoding="utf-8")
    (runs_dir / "inputs.json").write_text(json.dumps({"inputs": {}}), encoding="utf-8")
    (runs_dir / "log.jsonl").write_text('{"event":"seeded"}\n', encoding="utf-8")
    (runs_dir / "workflow.yml").write_text(workflow_yaml, encoding="utf-8")
    snapshot = {
        name: (runs_dir / name).read_bytes()
        for name in ("state.json", "inputs.json", "log.jsonl", "workflow.yml")
    }
    return runs_dir, snapshot


TOP_LEVEL_SHELL_YAML = """\
schema_version: "1.0"
workflow:
  id: custom-shell
  name: Custom Shell
  version: "1.0.0"
steps:
  - id: ask
    type: prompt
    prompt: "do work"
  - id: run-sh
    type: shell
    run: "echo hi"
"""


def test_shell_step_is_absent_from_registry_and_unimportable() -> None:
    assert "shell" not in STEP_REGISTRY
    assert get_step_type("shell") is None
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("sdd_workflow.workflows.step.shell")


@pytest.mark.parametrize(
    ("label", "yaml_text"),
    [
        ("top-level", TOP_LEVEL_SHELL_YAML),
        (
            "if-then",
            """\
schema_version: "1.0"
workflow: {id: custom-if, name: Custom If, version: "1.0.0"}
steps:
  - id: branch
    type: if
    condition: "{{ true }}"
    then:
      - {id: sh, type: shell, run: "echo hi"}
""",
        ),
        (
            "switch-case",
            """\
schema_version: "1.0"
workflow: {id: custom-switch, name: Custom Switch, version: "1.0.0"}
steps:
  - id: pick
    type: switch
    expression: "a"
    cases:
      a: [{id: sh, type: shell, run: "echo hi"}]
""",
        ),
        (
            "while-body",
            """\
schema_version: "1.0"
workflow: {id: custom-while, name: Custom While, version: "1.0.0"}
steps:
  - id: loop
    type: while
    condition: "{{ false }}"
    max_iterations: 1
    steps:
      - {id: sh, type: shell, run: "echo hi"}
""",
        ),
        (
            "do-while-body",
            """\
schema_version: "1.0"
workflow: {id: custom-dowhile, name: Custom DoWhile, version: "1.0.0"}
steps:
  - id: loop
    type: do-while
    condition: "{{ false }}"
    max_iterations: 1
    steps:
      - {id: sh, type: shell, run: "echo hi"}
""",
        ),
        (
            "fan-out-template",
            """\
schema_version: "1.0"
workflow: {id: custom-fanout, name: Custom FanOut, version: "1.0.0"}
steps:
  - id: fan
    type: fan-out
    items: "{{ ['a'] }}"
    step: {id: sh, type: shell, run: "echo hi"}
""",
        ),
    ],
)
def test_validate_and_cli_run_reject_shell_step_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, label: str, yaml_text: str
) -> None:
    definition = WorkflowDefinition.from_string(yaml_text)
    errors = validate_workflow(definition)
    assert any("retired step type 'shell'" in err for err in errors), (label, errors)

    wf_file = tmp_path / f"{label}.yml"
    wf_file.write_text(yaml_text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    res = runner.invoke(app, ["workflow", "run", str(wf_file), "--json"])
    assert res.exit_code == 1
    assert "retired step type 'shell'" in res.stderr
    assert not (tmp_path / ".sdd" / "workflows" / "runs").exists()


def test_engine_execute_refuses_shell_step_even_without_validate(tmp_path: Path) -> None:
    definition = WorkflowDefinition.from_string(TOP_LEVEL_SHELL_YAML)
    # Bypass validate_workflow and run directly against step 1 (shell)
    definition.steps = [{"id": "sh", "type": "shell", "run": "echo hi"}]
    state = WorkflowEngine(tmp_path, allow_gate_prompt=False).execute(definition)
    assert state.status is RunStatus.FAILED
    assert "shell" in (state.error or "") and "retired" in (state.error or "")


def test_child_workflow_with_shell_step_is_rejected_on_execution(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")
    child_dir = tmp_path / ".sdd" / "workflows" / "child-shell"
    child_dir.mkdir(parents=True)
    (child_dir / "workflow.yml").write_text(
        """\
schema_version: "1.0"
workflow: {id: child-shell, name: Child Shell, version: "1.0.0"}
steps:
  - {id: sh, type: shell, run: "echo hi"}
""",
        encoding="utf-8",
    )
    parent = WorkflowDefinition.from_string(
        """\
schema_version: "1.0"
workflow: {id: parent-wf, name: Parent, version: "1.0.0"}
steps:
  - {id: call, type: workflow, workflow: child-shell}
"""
    )
    state = WorkflowEngine(tmp_path, allow_gate_prompt=False).execute(parent)
    assert state.status is RunStatus.FAILED
    assert "shell" in (state.error or "").lower()


@pytest.mark.parametrize("status", ["paused", "failed", "running"])
@pytest.mark.parametrize("schema", [1, 2])
def test_unfinished_shell_runs_rejected_read_only_with_identical_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str, schema: int
) -> None:
    core_install(tmp_path, source="test-pin")
    run_id = f"shell-{status}-s{schema}"
    runs_dir, before = _seed_shell_run(
        tmp_path, run_id, TOP_LEVEL_SHELL_YAML, status=status, checkpoint_schema=schema
    )
    monkeypatch.chdir(tmp_path)

    loaded = RunState.load(run_id, tmp_path)
    assert not is_resumable_checkpoint(loaded)
    action = next_action(loaded)
    assert action["type"] == "none" and action.get("legacy") is True
    assert "shell" in action["error"]

    with pytest.raises(ValueError, match="retired step type 'shell'"):
        WorkflowEngine(tmp_path, allow_gate_prompt=False).resume(run_id)

    for args in (
        ["workflow", "next", run_id, "--json"],
        ["workflow", "resume", run_id, "--json"],
        ["workflow", "complete", run_id, "--request", "req-shell-1", "--status", "completed", "--json"],
    ):
        res = runner.invoke(app, args)
        assert res.exit_code == 1, (args, res.output)
        assert "shell" in res.output

    after = {name: (runs_dir / name).read_bytes() for name in before}
    assert after == before
    assert not list((tmp_path / ".sdd" / "workflows").glob(".*.lock"))

    legacy = core_status(tmp_path).legacy_runs
    assert any(entry["run_id"] == run_id and "shell" in entry["reason"] for entry in legacy)


def test_unfinished_bound_child_shell_scope_rejected_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    core_install(tmp_path, source="test-pin")
    parent_yaml = """\
schema_version: "1.0"
workflow: {id: custom-shell, name: Parent, version: "1.0.0"}
steps:
  - {id: call, type: workflow, workflow: child-shell}
"""
    child_yaml = """\
schema_version: "1.0"
workflow: {id: child-shell, name: Child Shell, version: "1.0.0"}
steps:
  - {id: sh, type: shell, run: "echo hi"}
"""
    execution = {
        "version": 2,
        "offset": 0,
        "initial": {},
        "sequence": {
            "source": "- id: call\n  type: workflow\n  workflow: child-shell\n",
            "nodes": [
                {
                    "phase": "blocked",
                    "outcome": "paused",
                    "result": {"status": "paused", "output": {}},
                    "binding": {
                        "workflow": "child-shell",
                        "definition": child_yaml,
                        "inputs": {},
                        "workflow_dir": None,
                    },
                    "children": [{"nodes": [{"phase": "ready"}]}],
                }
            ],
        },
    }
    runs_dir, before = _seed_shell_run(
        tmp_path, "shell-child-scope", parent_yaml, status="paused", execution=execution
    )
    monkeypatch.chdir(tmp_path)

    loaded = RunState.load("shell-child-scope", tmp_path)
    assert not is_resumable_checkpoint(loaded)
    res = runner.invoke(app, ["workflow", "resume", "shell-child-scope", "--json"])
    assert res.exit_code == 1
    assert "retired step type 'shell'" in res.output
    assert {name: (runs_dir / name).read_bytes() for name in before} == before
    assert not list((tmp_path / ".sdd" / "workflows").glob(".*.lock"))


def test_completed_historical_shell_run_remains_readable_but_not_resumable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    core_install(tmp_path, source="test-pin")
    run_id = "shell-completed-hist"
    runs_dir, before = _seed_shell_run(
        tmp_path, run_id, TOP_LEVEL_SHELL_YAML, status="completed", checkpoint_schema=1
    )
    monkeypatch.chdir(tmp_path)

    status_json = runner.invoke(app, ["workflow", "status", run_id, "--json"])
    assert status_json.exit_code == 0, status_json.output
    assert json.loads(status_json.stdout)["status"] == "completed"

    status_text = runner.invoke(app, ["workflow", "status", run_id])
    assert status_text.exit_code == 0
    assert "completed" in status_text.stdout

    defn_res = runner.invoke(app, ["workflow", "definition", run_id, "--json"])
    assert defn_res.exit_code == 0, defn_res.output
    assert json.loads(defn_res.stdout)["definition"]["workflow"]["id"] == "custom-shell"

    nxt_res = runner.invoke(app, ["workflow", "next", run_id, "--json"])
    assert nxt_res.exit_code == 0, nxt_res.output
    assert json.loads(nxt_res.stdout) == {
        "run_id": run_id,
        "status": "completed",
        "type": "done",
    }

    resume_res = runner.invoke(app, ["workflow", "resume", run_id, "--json"])
    assert resume_res.exit_code == 1
    assert "retired step type 'shell'" in resume_res.output
    assert {name: (runs_dir / name).read_bytes() for name in before} == before
    assert not any(
        entry["run_id"] == run_id and "shell" in entry["reason"]
        for entry in core_status(tmp_path).legacy_runs
    )


def test_non_shell_custom_workflow_continues_to_run_and_resume(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")
    definition = WorkflowDefinition.from_string(
        """\
schema_version: "1.0"
workflow: {id: custom-non-shell, name: Custom Non-Shell, version: "1.0.0"}
inputs:
  msg: {type: string, required: true}
steps:
  - id: ask
    type: prompt
    prompt: "Check {{ inputs.msg }}"
  - id: check
    type: validate
    check: engineering_governance
"""
    )
    assert validate_workflow(definition) == []
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    paused = engine.execute(definition, {"msg": "ok"})
    assert paused.status is RunStatus.PAUSED
    req = next_action(paused)["request"]
    done = engine.resume(
        paused.run_id,
        outcome=build_outcome(req["request_id"], "completed", output="done"),
    )
    assert done.status is RunStatus.COMPLETED
