"""Tests for ``sdd core install``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from specify_cli import app
from specify_cli.core import source as source_module
from tests.conftest import strip_ansi

SOURCE = "git+https://github.com/bigsmartben/sdd-workflow@0123456789abcdef"


def test_install_json_result(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app, ["core", "install", str(tmp_path), "--source", SOURCE, "--json"]
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["source"] == SOURCE
    assert payload["script"] == "py"
    assert ".sdd/commands/tasks.md" in payload["written"]
    assert ".sdd/roles/sdd-planner.md" in payload["written"]
    assert ".sdd/skills/sdd-workflow/SKILL.md" in payload["written"]
    assert ".sdd/skills/sdd-tasks/SKILL.md" not in payload["written"]


def test_install_defaults_to_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPECIFY_INIT_DIR", raising=False)

    result = CliRunner().invoke(app, ["core", "install", "--source", SOURCE])

    assert result.exit_code == 0, result.output
    assert (tmp_path / ".sdd" / "core.json").is_file()


def test_core_uses_sdd_without_accessing_old_project_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    old = tmp_path / ".specify"
    old.mkdir()
    sentinel = old / "core.json"
    sentinel.write_text("unrelated project data", encoding="utf-8")
    runner = CliRunner()

    uninstalled = runner.invoke(app, ["core", "status", "--json"])
    assert uninstalled.exit_code == 1, uninstalled.output
    assert json.loads(uninstalled.stdout)["installed"] is False
    old_only = runner.invoke(app, ["workflow", "list"])
    assert old_only.exit_code == 1
    assert "no .sdd/ directory" in old_only.output

    installed = runner.invoke(app, ["core", "install", "--source", SOURCE, "--json"])
    assert installed.exit_code == 0, installed.output
    written = json.loads(installed.stdout)["written"]
    assert ".sdd/commands/tasks.md" in written
    assert ".sdd/roles/sdd-planner.md" in written
    assert ".sdd/skills/sdd-workflow/SKILL.md" in written
    assert ".sdd/skills/sdd-tasks/SKILL.md" not in written
    assert (tmp_path / ".sdd" / "core.json").is_file()

    workflows = runner.invoke(app, ["workflow", "list"])
    assert workflows.exit_code == 0, workflows.output
    assert "sdd" in workflows.output
    assert "deliver" not in workflows.output
    assert "speckit" not in workflows.output

    removed = runner.invoke(app, ["core", "uninstall", "--json"])
    assert removed.exit_code == 0, removed.output
    assert sentinel.read_text(encoding="utf-8") == "unrelated project data"
    assert list(old.iterdir()) == [sentinel]


def test_install_without_resolvable_source_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(source_module, "read_direct_url", lambda: None)

    result = CliRunner().invoke(app, ["core", "install", str(tmp_path), "--json"])

    assert result.exit_code == 1
    assert "--source" in json.loads(result.stdout)["error"]
    assert not (tmp_path / ".sdd").exists()


def test_install_rejects_removed_script_option(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app, ["core", "install", str(tmp_path), "--script", "ps", "--source", SOURCE]
    )

    assert result.exit_code == 2
    assert "No such option: --script" in strip_ansi(result.stderr)
    assert not (tmp_path / ".sdd").exists()
