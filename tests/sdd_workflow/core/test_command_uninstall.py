"""Tests for ``sdd core uninstall``."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from sdd_workflow import app
from sdd_workflow.core.install import core_install

SOURCE = "git+https://github.com/bigsmartben/sdd-workflow@0123456789abcdef"


def test_uninstall_removes_core_files(tmp_path: Path) -> None:
    core_install(tmp_path, source=SOURCE)

    result = CliRunner().invoke(app, ["core", "uninstall", str(tmp_path), "--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert ".sdd/core.json" in payload["removed"]
    assert ".agents/skills/sdd-workflow/SKILL.md" in payload["removed"]
    assert payload["preserved"] == []
    assert not (tmp_path / ".agents" / "skills" / "sdd-workflow").exists()
    assert (tmp_path / ".agents" / "skills").is_dir()
    assert (tmp_path / ".agents").is_dir()


def test_uninstall_fails_when_not_installed(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["core", "uninstall", str(tmp_path), "--json"])

    assert result.exit_code == 1
    assert "not installed" in json.loads(result.stdout)["error"]
