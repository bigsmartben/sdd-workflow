"""Shared fixtures for workflow tests."""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def temp_dir():
    """Create a temporary directory for tests."""
    tmpdir = tempfile.mkdtemp()
    yield Path(tmpdir)
    shutil.rmtree(tmpdir, ignore_errors=(sys.platform == "win32"))


@pytest.fixture
def project_dir(temp_dir):
    """Create a mock sdd-workflow project with ``.sdd/workflows/`` directory."""
    workflows_dir = temp_dir / ".sdd" / "workflows"
    workflows_dir.mkdir(parents=True, exist_ok=True)
    return temp_dir


@pytest.fixture
def bundled_review(monkeypatch, project_dir):
    """Run a canonical workflow up to a review, without invoking an agent."""
    from sdd_workflow.workflows.base import RunStatus, StepResult, StepStatus
    from sdd_workflow.workflows.engine import WorkflowDefinition, WorkflowEngine
    from sdd_workflow.workflows.step import gate as gate_module
    from sdd_workflow.workflows.step.command import CommandStep

    def start(workflow_id: str, gate_id: str):
        commands: list[str] = []
        tty = False

        def execute_command(self, config, context):
            command = config["command"]
            commands.append(command)
            if command == "sdd.implement":
                return StepResult(StepStatus.COMPLETED, output={"result": {"outcome": "COMPLETE"}})
            return StepResult(status=StepStatus.COMPLETED)

        def approve_previous_review(message, options):
            nonlocal tty
            assert tty
            tty = False
            return "approve"

        monkeypatch.setattr(CommandStep, "execute", execute_command)
        monkeypatch.setattr(
            gate_module, "sys",
            SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: tty)),
        )
        monkeypatch.setattr(
            gate_module.GateStep, "_prompt", staticmethod(approve_previous_review)
        )
        definition = WorkflowDefinition.from_yaml(
            Path(__file__).resolve().parents[2]
            / "workflows" / workflow_id / "workflow.yml"
        )
        engine = WorkflowEngine(project_dir)
        assert engine.validate(definition) == []
        state = engine.execute(definition, inputs={"spec": "Test feature"})
        assert state.status is RunStatus.PAUSED
        assert state.current_step_id == gate_id
        monkeypatch.setattr(
            gate_module.GateStep, "_prompt",
            staticmethod(lambda *_: pytest.fail("Unexpected review prompt")),
        )
        return engine, state, commands

    return start


@pytest.fixture
def resume_bundled_review(monkeypatch, project_dir):
    from typer.testing import CliRunner

    from sdd_workflow import app
    from sdd_workflow.workflows.engine import RunState

    monkeypatch.setenv("SDD_INIT_DIR", str(project_dir))

    def resume(state, input_name: str, value: str):
        result = CliRunner().invoke(
            app, ["workflow", "resume", state.run_id, "--input", f"{input_name}={value}"]
        )
        return result, RunState.load(state.run_id, project_dir)

    return resume
