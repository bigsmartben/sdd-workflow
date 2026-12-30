"""Execution and failure propagation tests for the dependency-audit security workflow."""

from __future__ import annotations

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from linter.rules.ci.actions import CHECK_STEPS, PYTHON_CHECK_STEPS


WORKFLOW_SYNC_COMPILE_TEST_EXTRA_DEPS = (
    "uv pip compile pyproject.toml --extra test --universal --generate-hashes "
    "--quiet --no-header --output-file"
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SECURITY_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "lint.yml"
SECURITY_REQUIREMENTS_SYNC_SCRIPT = (
    REPO_ROOT / ".github" / "scripts" / "check_security_requirements.py"
)


def _load_security_workflow() -> dict:
    return yaml.safe_load(SECURITY_WORKFLOW.read_text(encoding="utf-8"))


def _step(job_name: str, step_name: str) -> dict:
    workflow = _load_security_workflow()
    for step in workflow["jobs"][job_name]["steps"]:
        if step.get("name") == step_name:
            return step
    raise AssertionError(f"Step {step_name!r} not found in job {job_name!r}.")


def _load_sync_script():
    spec = importlib.util.spec_from_file_location(
        "check_security_requirements",
        SECURITY_REQUIREMENTS_SYNC_SCRIPT,
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _check_runs(step_name, outcomes, cancelled=False):
    condition = _step("checks", step_name)["if"]
    assert condition.startswith("${{ ") and condition.endswith(" }}")
    terms = condition[4:-3].split(" && ")
    assert terms[0] == "!cancelled()"
    allowed = not cancelled
    for term in terms[1:]:
        match = re.fullmatch(r"steps\.([\w-]+)\.outcome == 'success'", term)
        assert match is not None, f"Unexpected prerequisite: {term}"
        allowed = allowed and outcomes.get(match[1]) == "success"
    return allowed


class TestCombinedChecks:
    @pytest.mark.parametrize("failed_step", [None, *CHECK_STEPS])
    def test_independent_checks_run_even_after_a_check_fails(self, failed_step):
        outcomes = dict.fromkeys(
            ("checkout", "uv", "python", "documentation-globs"), "success"
        )
        if failed_step == "Verify the documentation globs match files":
            outcomes["documentation-globs"] = "failure"
        elif failed_step is not None:
            step_id = _step("checks", failed_step).get("id", failed_step)
            outcomes[step_id] = "failure"
        for step_name in CHECK_STEPS:
            expected = not (
                step_name == "Run markdownlint-cli2"
                and failed_step == "Verify the documentation globs match files"
            )
            assert _check_runs(step_name, outcomes) is expected
        # A failed check is not a prerequisite of another independent check.
        assert all(
            not _check_runs(step_name, outcomes, cancelled=True)
            for step_name in CHECK_STEPS
        )

    @pytest.mark.parametrize("prerequisite", ["checkout", "uv", "python"])
    @pytest.mark.parametrize("outcome", ["failure", "skipped", "cancelled"])
    def test_failed_setup_only_blocks_checks_that_require_it(self, prerequisite, outcome):
        outcomes = dict.fromkeys(
            ("checkout", "uv", "python", "documentation-globs"), "success"
        )
        outcomes[prerequisite] = outcome
        for step_name in CHECK_STEPS:
            expected = prerequisite != "checkout" and step_name not in PYTHON_CHECK_STEPS
            assert _check_runs(step_name, outcomes) is expected


class TestDependencyAuditWorkflow:
    """Guard the dependency-audit security workflow."""

    def test_sync_script_skips_when_dependency_inputs_are_unchanged(self, monkeypatch, capsys):
        sync_script = _load_sync_script()
        commands = []

        def fake_run(command, **kwargs):
            commands.append(command)
            if command[:2] == ["git", "merge-base"]:
                return subprocess.CompletedProcess(command, 0, stdout="base123\n", stderr="")
            assert command == [
                "git", "diff", "--name-only", "base123", "HEAD", "--",
                "pyproject.toml", ".github/security-audit-requirements.txt",
            ]
            assert kwargs["check"] is True
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        monkeypatch.setattr(sync_script.subprocess, "run", fake_run)

        assert sync_script.main() == 0
        assert commands[0] == ["git", "merge-base", "HEAD^", "HEAD"]
        assert "sync check skipped" in capsys.readouterr().out

    def test_sync_script_uses_github_diff_refs_when_available(self, monkeypatch):
        sync_script = _load_sync_script()
        monkeypatch.setenv("DEPENDENCY_DIFF_BASE", "abc123")
        monkeypatch.setenv("DEPENDENCY_DIFF_HEAD", "def456")
        commands = []

        def fake_run(command, **_kwargs):
            commands.append(command)
            if command[:2] == ["git", "merge-base"]:
                return subprocess.CompletedProcess(command, 0, stdout="merge123\n", stderr="")
            assert command == [
                "git", "diff", "--name-only", "merge123", "def456", "--",
                "pyproject.toml", ".github/security-audit-requirements.txt",
            ]
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        monkeypatch.setattr(sync_script.subprocess, "run", fake_run)

        assert sync_script._dependency_inputs_changed() is False
        assert commands[0] == ["git", "merge-base", "abc123", "def456"]

    def test_sync_script_compiles_and_compares_when_dependency_inputs_changed(
        self, monkeypatch, tmp_path
    ):
        sync_script = _load_sync_script()
        committed_requirements = tmp_path / ".github" / "security-audit-requirements.txt"
        generated_requirements = tmp_path / "generated-requirements.txt"
        committed_requirements.parent.mkdir()
        committed_requirements.write_text("pytest==1\n", encoding="utf-8")
        compile_commands = []

        monkeypatch.setattr(sync_script, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(sync_script, "COMMITTED_REQUIREMENTS", committed_requirements)
        monkeypatch.setenv("GENERATED_REQUIREMENTS", str(generated_requirements))

        def fake_run(command, **kwargs):
            if command[:2] == ["git", "merge-base"]:
                return subprocess.CompletedProcess(command, 0, stdout="base123\n", stderr="")
            if command[:2] == ["git", "diff"]:
                return subprocess.CompletedProcess(command, 0, stdout="pyproject.toml\n", stderr="")
            compile_commands.append(command)
            assert kwargs["check"] is True
            assert generated_requirements.read_text(encoding="utf-8") == "pytest==1\n"
            generated_requirements.write_text("pytest==1\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)

        monkeypatch.setattr(sync_script.subprocess, "run", fake_run)

        assert sync_script.main() == 0
        assert len(compile_commands) == 1
        compile_command = " ".join(compile_commands[0])
        assert WORKFLOW_SYNC_COMPILE_TEST_EXTRA_DEPS in compile_command
        assert "--upgrade" not in compile_commands[0]
        assert "--output-file" in compile_commands[0]
        assert str(generated_requirements) in compile_commands[0]

    def test_sync_script_reports_missing_generated_requirements_env(
        self, monkeypatch, capsys
    ):
        sync_script = _load_sync_script()
        monkeypatch.delenv("GENERATED_REQUIREMENTS", raising=False)

        def fake_run(command, **_kwargs):
            if command[0] == "git":
                return subprocess.CompletedProcess(command, 0, stdout="pyproject.toml\n", stderr="")
            raise AssertionError("compile should not run without GENERATED_REQUIREMENTS")

        monkeypatch.setattr(sync_script.subprocess, "run", fake_run)

        assert sync_script.main() == 1
        assert "GENERATED_REQUIREMENTS must be set" in capsys.readouterr().err

    def test_sync_script_fails_when_generated_requirements_differ(
        self, monkeypatch, tmp_path, capsys
    ):
        sync_script = _load_sync_script()
        committed_requirements = tmp_path / ".github" / "security-audit-requirements.txt"
        generated_requirements = tmp_path / "generated-requirements.txt"
        committed_requirements.parent.mkdir()
        committed_requirements.write_text("pytest==1\n", encoding="utf-8")

        monkeypatch.setattr(sync_script, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(sync_script, "COMMITTED_REQUIREMENTS", committed_requirements)
        monkeypatch.setenv("GENERATED_REQUIREMENTS", str(generated_requirements))

        def fake_run(command, **_kwargs):
            if command[0] == "git":
                return subprocess.CompletedProcess(command, 0, stdout="pyproject.toml\n", stderr="")
            generated_requirements.write_text("pytest==2\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)

        monkeypatch.setattr(sync_script.subprocess, "run", fake_run)

        assert sync_script.main() == 1
        assert "Regenerate .github/security-audit-requirements.txt" in capsys.readouterr().err
