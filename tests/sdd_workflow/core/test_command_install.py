"""Tests for ``sdd core install``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sdd_workflow import app
from sdd_workflow.core import source as source_module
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
    assert ".agents/skills/sdd-workflow/SKILL.md" in payload["written"]
    assert not any(p.startswith(".agents/skills/sdd-tasks/") for p in payload["written"])
    assert not (tmp_path / ".sdd" / "skills").exists()


def test_install_defaults_to_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SDD_INIT_DIR", raising=False)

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
    assert ".agents/skills/sdd-workflow/SKILL.md" in written
    assert not (tmp_path / ".sdd" / "skills").exists()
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


def test_cli_blocks_unmanaged_and_modified_shared_entry_until_forced(tmp_path: Path) -> None:
    runner = CliRunner()
    entry = tmp_path / ".agents" / "skills" / "sdd-workflow" / "SKILL.md"
    sibling = tmp_path / ".agents" / "skills" / "other-skill" / "SKILL.md"
    entry.parent.mkdir(parents=True)
    sibling.parent.mkdir(parents=True)
    entry.write_text("# Pre-existing unmanaged skill\n", encoding="utf-8")
    sibling.write_text("# Sibling user skill\n", encoding="utf-8")

    blocked = runner.invoke(
        app, ["core", "install", str(tmp_path), "--source", SOURCE, "--json"]
    )
    assert blocked.exit_code == 1
    blocked_payload = json.loads(blocked.stdout)
    assert blocked_payload["ok"] is False
    assert ".agents/skills/sdd-workflow/SKILL.md" in blocked_payload["error"]
    assert entry.read_text(encoding="utf-8") == "# Pre-existing unmanaged skill\n"
    assert not (tmp_path / ".sdd").exists()

    forced = runner.invoke(
        app, ["core", "install", str(tmp_path), "--source", SOURCE, "--force", "--json"]
    )
    assert forced.exit_code == 0, forced.output
    assert ".agents/skills/sdd-workflow/SKILL.md" in json.loads(forced.stdout)["written"]

    # Subsequent repeat install without --force is idempotent.
    repeat = runner.invoke(
        app, ["core", "install", str(tmp_path), "--source", SOURCE, "--json"]
    )
    assert repeat.exit_code == 0, repeat.output
    assert json.loads(repeat.stdout)["written"] == []
    assert ".agents/skills/sdd-workflow/SKILL.md" in json.loads(repeat.stdout)["unchanged"]

    # User modification to shared entry is reported by status and blocks non-forced install.
    entry.write_text("# User customized workflow skill\n", encoding="utf-8")
    st = runner.invoke(app, ["core", "status", str(tmp_path), "--json"])
    assert st.exit_code == 0, st.output
    assert json.loads(st.stdout)["modified"] == [".agents/skills/sdd-workflow/SKILL.md"]

    blocked_edit = runner.invoke(
        app, ["core", "install", str(tmp_path), "--source", SOURCE, "--json"]
    )
    assert blocked_edit.exit_code == 1
    assert entry.read_text(encoding="utf-8") == "# User customized workflow skill\n"

    # Forced install restores clean entry; uninstall removes entry while keeping sibling & .agents/skills.
    restored = runner.invoke(
        app, ["core", "install", str(tmp_path), "--source", SOURCE, "--force", "--json"]
    )
    assert restored.exit_code == 0, restored.output
    uninstalled = runner.invoke(app, ["core", "uninstall", str(tmp_path), "--json"])
    assert uninstalled.exit_code == 0, uninstalled.output
    assert not entry.exists()
    assert not entry.parent.exists()
    assert sibling.read_text(encoding="utf-8") == "# Sibling user skill\n"
    assert (tmp_path / ".agents" / "skills").is_dir()
    assert (tmp_path / ".agents").is_dir()
