"""Tests for ``sdd install`` (global ``sdd-init`` Skill bootstrap)."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from sdd_workflow import command_install
from sdd_workflow.core import source as source_module
from sdd_workflow.command_install import PLACEHOLDER, run

SOURCE = "git+https://github.com/bigsmartben/sdd-workflow@0123456789abcdef"


def _skill(dest: Path) -> str:
    return (dest / "sdd-init" / "SKILL.md").read_text(encoding="utf-8")


def test_bootstrap_runs_without_engine_cli(tmp_path: Path) -> None:
    subprocess.run(
        [
            sys.executable, "-c",
            "import sys; sys.modules['typer'] = sys.modules['sdd_workflow.workflows'] = None; "
            "from sdd_workflow import main; main()",
            "install", "--dest", str(tmp_path), "--source", SOURCE,
        ],
        cwd=tmp_path, check=True,
    )
    assert f"ENGINE = uvx --from {SOURCE} sdd\n" in _skill(tmp_path)


def test_writes_skill_to_default_location(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(command_install.Path, "home", classmethod(lambda cls: tmp_path))

    run(["--source", SOURCE])
    init_dir = tmp_path / ".agents" / "skills" / "sdd-init"
    content = _skill(tmp_path / ".agents" / "skills")
    assert PLACEHOLDER not in content
    assert f"ENGINE = uvx --from {SOURCE} sdd\n" in content
    assert "resolve_template.py agents-template --json" in content
    assert ".agents/skills/sdd-workflow/SKILL.md" in content
    assert "AGENTS.md" in content
    assert "instances.py" in content and "--tier flagship=ID" in content
    assert "adapt_roles" not in content
    assert (init_dir / "SKILL.md").is_file()
    assert (init_dir / "guard.py").is_file()
    assert (init_dir / "verify.py").is_file()
    assert not (init_dir / "adapt_roles.py").exists()
    assert sorted(p.name for p in init_dir.iterdir()) == ["SKILL.md", "guard.py", "instances.py", "verify.py"]
    meta = yaml.safe_load(content.split("---")[1])
    assert meta["name"] == "sdd-init"
    assert meta["metadata"]["pinned-source"] == SOURCE


def test_dest_option_and_resolved_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    commit = "0123456789abcdef0123456789abcdef01234567"
    monkeypatch.setattr(
        source_module,
        "read_direct_url",
        lambda: {"url": "https://github.com/o/r", "vcs_info": {"vcs": "git", "commit_id": commit}},
    )

    run(["--dest", str(tmp_path / "skills")])
    assert f"git+https://github.com/o/r@{commit}" in _skill(tmp_path / "skills")


def test_rerun_upgrades_skill(tmp_path: Path) -> None:
    run(["--dest", str(tmp_path), "--source", "git+https://h/r@aaaaaaa"])
    run(["--dest", str(tmp_path), "--source", "git+https://h/r@bbbbbbb"])

    assert "@bbbbbbb" in _skill(tmp_path)
    assert "@aaaaaaa" not in _skill(tmp_path)


def test_install_preserves_existing_legacy_global_skill(tmp_path: Path) -> None:
    old = tmp_path / "speckit-init" / "SKILL.md"
    old.parent.mkdir()
    old.write_text("user copy", encoding="utf-8")

    run(["--dest", str(tmp_path), "--source", SOURCE])

    assert old.read_text(encoding="utf-8") == "user copy"
    assert "name: sdd-init" in _skill(tmp_path)


def test_fails_without_resolvable_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(source_module, "read_direct_url", lambda: None)

    with pytest.raises(SystemExit) as exc:
        run(["--dest", str(tmp_path)])

    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "--source" in captured.err
    assert not captured.out
    assert not (tmp_path / "sdd-init").exists()


def test_never_touches_current_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)

    run(["--dest", str(tmp_path / "skills"), "--source", SOURCE])

    assert list(project.iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode and umask semantics")
def test_global_skill_install_respects_umask(tmp_path: Path) -> None:
    previous = os.umask(0o077)
    try:
        target = command_install.install_init_skill(tmp_path, SOURCE)
    finally:
        os.umask(previous)
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
