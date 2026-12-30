"""The sdd-init index never owns project prose or the governance baseline."""

import json
from pathlib import Path

from typer.testing import CliRunner

from sdd_workflow import app
from sdd_workflow.core.install import core_install

SOURCE = "git+https://github.com/bigsmartben/sdd-workflow@0123456789abcdef"


def sync(root: Path) -> dict:
    result = CliRunner().invoke(app, ["core", "sync-index", str(root), "--json"])
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def test_create_and_refresh_index(tmp_path: Path) -> None:
    core_install(tmp_path, source=SOURCE)
    path = tmp_path / "AGENTS.md"
    assert not path.exists()
    assert sync(tmp_path)["changed"]
    original = path.read_bytes()
    assert original.count(b".sdd/governance.json") == 1
    assert b"DEC-" not in original and b"ONLINE_MAINTENANCE" not in original
    assert b"__SDD" not in original and b"PROJECT_MISSION" not in original
    assert not sync(tmp_path)["changed"]
    assert path.read_bytes() == original
    text = original.decode()
    old = [line.replace("Project governance", "Obsolete entry") for line in text.splitlines()
           if ".sdd/core.json" not in line]
    path.write_bytes(("\n".join(old) + "\n").encode())
    assert sync(tmp_path)["changed"]
    assert sorted(path.read_bytes().splitlines()) == sorted(original.splitlines())
    assert not sync(tmp_path)["changed"]


def test_upgrade_preserves_unmanaged_lines_and_warns(tmp_path: Path) -> None:
    core_install(tmp_path, source=SOURCE)
    path = tmp_path / "AGENTS.md"
    previous = ("\ufeff# Local\r\nUse .sdd/core.json\r\n## 架构边界与不变量摘要\r\n"
                "治理版本 1.2.3 DEC-003\r\nKeep me!").encode()
    path.write_bytes(previous)
    report = sync(tmp_path)
    after = path.read_bytes()
    assert report["review_lines"] == [3, 4]
    assert after.startswith(previous)
    assert after.count(b".sdd/core.json") == after.count(b".sdd/governance.json") == 1
    assert b"\n" not in after.replace(b"\r\n", b"")
    assert not sync(tmp_path)["changed"]
    assert path.read_bytes() == after


def test_index_override_only_updates_explicitly_managed_entries(tmp_path: Path) -> None:
    core_install(tmp_path, source=SOURCE)
    sync(tmp_path)
    template = tmp_path / ".sdd/templates/agents-template.md"
    override = template.parent / "overrides" / template.name
    override.parent.mkdir(exist_ok=True)
    override.write_text(template.read_text(encoding="utf-8").replace("Project governance", "Local policy")
                        + "\nPrivate draft\n", encoding="utf-8")
    assert sync(tmp_path)["changed"]
    result = (tmp_path / "AGENTS.md").read_bytes()
    assert b"Local policy" in result and b"Private draft" not in result
    assert not sync(tmp_path)["changed"]
