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


def test_sync_index_honors_file_policy_and_resolves_override_commands(tmp_path: Path) -> None:
    core_install(tmp_path, source=SOURCE)
    options = tmp_path / ".sdd" / "init-options.json"
    options.write_text('{"allow_symlinks": "yes"}\n', encoding="utf-8")
    bad = CliRunner().invoke(app, ["core", "sync-index", str(tmp_path), "--json"])
    assert bad.exit_code == 1
    assert json.loads(bad.stdout)["ok"] is False
    options.unlink()

    override = tmp_path / ".sdd" / "templates" / "overrides" / "agents-template.md"
    override.parent.mkdir(exist_ok=True)
    override.write_text(
        "- **Custom governance**: `.sdd/governance.json` (`__SDD_COMMAND_GOVERN__`). <!-- sdd:index:governance -->\n",
        encoding="utf-8",
    )
    assert sync(tmp_path)["changed"]
    rendered = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "__SDD_COMMAND_" not in rendered
    assert "`sdd.govern`" in rendered


def test_sync_index_upgrades_pre_pr112_agents_md_and_handles_bom_and_duplicates(tmp_path: Path) -> None:
    core_install(tmp_path, source=SOURCE)
    path = tmp_path / "AGENTS.md"
    legacy = (
        "# AGENTS.md\n"
        "- **Governance & boundaries**: `.sdd/governance.json` — single JSON authority for delivery phase "
        "(`OFFLINE_ITERATION` / `ONLINE_MAINTENANCE`), `SYS/SUB/CMP` boundaries (managed via `sdd.govern`).\n"
        "- Governance conversion notes for maintainers.\n"
    )
    path.write_text(legacy, encoding="utf-8")
    report = sync(tmp_path)
    assert report["changed"] is True
    assert report["review_lines"] == [2]
    updated = path.read_text(encoding="utf-8")
    assert updated.startswith(legacy)
    assert "<!-- sdd:index:governance -->" in updated
    assert not sync(tmp_path)["changed"]

    # Leading BOM on line 1 managed marker + duplicate managed marker are refreshed and deduplicated.
    dup = (
        "\ufeff- **Old gov**: `.sdd/governance.json`. <!-- sdd:index:governance -->\n"
        "- **Dup gov**: `.sdd/governance.json`. <!-- sdd:index:governance -->\n"
    )
    path.write_bytes(dup.encode("utf-8"))
    assert sync(tmp_path)["changed"] is True
    cleaned = path.read_bytes()
    assert cleaned.startswith(b"\xef\xbb\xbf- **Project governance**")
    assert cleaned.count(b"<!-- sdd:index:governance -->") == 1
    assert not sync(tmp_path)["changed"]
