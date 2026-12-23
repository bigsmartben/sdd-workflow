"""Tests for skills/sdd-init/adapt_roles.py Harness-native Role adapter and legacy Skill retirement."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from specify_cli.core.install import core_install
from specify_cli.core.roles import REQUIRED_ROLES, load_role_registry

REPO_ROOT = Path(__file__).resolve().parents[2]
ADAPT_SCRIPT = REPO_ROOT / "skills" / "sdd-init" / "adapt_roles.py"


def _load_adapt_module():
    spec = importlib.util.spec_from_file_location("sdd_init_adapt_roles", ADAPT_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(
    ("harness", "role_dir", "ext"),
    [
        ("codex", ".codex/agents", ".toml"),
        ("agy", ".agents/agents", ".md"),
        ("codebuddy", ".codebuddy/agents", ".md"),
        ("copilot", ".github/agents", ".md"),
    ],
)
def test_apply_and_check_harness_roles_idempotent_across_all_four_harnesses(
    tmp_path: Path, harness: str, role_dir: str, ext: str
) -> None:
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")
    registry = load_role_registry(tmp_path / ".sdd" / "contracts")

    first = adapt.apply_harness_roles(tmp_path, harness, model="tier-standard", effort="high")
    assert first["ok"] is True
    assert len(first["written"]) == 6
    assert first["unchanged"] == []
    assert first["conflicts"] == []

    # Check all 6 native Role files exist, zero sdd-tasks, thin index only
    generated = sorted((tmp_path / role_dir).glob(f"*{ext}"))
    assert [p.stem for p in generated] == sorted(REQUIRED_ROLES)
    assert not (tmp_path / role_dir / f"sdd-tasks{ext}").exists()

    for role_id in REQUIRED_ROLES:
        text = (tmp_path / role_dir / f"{role_id}{ext}").read_text(encoding="utf-8")
        assert f".sdd/roles/{role_id}.md" in text
        for cmd in registry.roles[role_id].commands:
            assert cmd in text
            assert registry.commands[cmd].command_path in text
        # Never paste full Command bodies into native Role files
        assert "## Execution Steps" not in text
        assert "## Scope Guard" not in text
        if harness == "codex":
            assert 'model = "tier-standard"' in text
            assert 'model_reasoning_effort = "high"' in text
        elif harness == "agy":
            assert 'model: "tier-standard"' in text
            # AGY must NEVER fabricate unsupported reasoning effort fields
            assert "reasoning_effort" not in text
            assert "reasoningEffort" not in text
            assert "effort:" not in text
        elif harness == "codebuddy":
            assert 'model: "tier-standard"' in text
            assert 'effort: "high"' in text
        elif harness == "copilot":
            assert 'model: "tier-standard"' in text
            assert 'reasoningEffort: "high"' in text
            assert "infer: true" in text

    # Second run is strictly idempotent with zero writes and zero duplicates
    second = adapt.apply_harness_roles(tmp_path, harness, model="tier-standard", effort="high")
    assert second["ok"] is True
    assert second["written"] == []
    assert len(second["unchanged"]) == 6

    check = adapt.check_harness_roles(tmp_path, harness)
    assert check["ok"] is True, check
    assert len(check["checked_roles"]) == 6


def test_apply_retires_unmodified_legacy_skills_preserves_custom_and_user_edited_files(
    tmp_path: Path,
) -> None:
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")

    # Seed unmodified legacy vertical skill copy, user-modified legacy copy, and unrelated custom skill/role
    legacy_unmodified = tmp_path / ".codex" / "skills" / "sdd-tasks" / "SKILL.md"
    legacy_unmodified.parent.mkdir(parents=True, exist_ok=True)
    legacy_unmodified.write_text(
        '---\nname: sdd-tasks\nmetadata:\n  author: "github-spec-kit"\n  source: "templates/commands/tasks.md"\n---\n',
        encoding="utf-8",
    )

    legacy_edited = tmp_path / ".codex" / "skills" / "sdd-specify" / "SKILL.md"
    legacy_edited.parent.mkdir(parents=True, exist_ok=True)
    legacy_edited.write_text("# User custom edited sdd-specify skill\n", encoding="utf-8")

    custom_skill = tmp_path / ".codex" / "skills" / "my-custom-skill" / "SKILL.md"
    custom_skill.parent.mkdir(parents=True, exist_ok=True)
    custom_skill.write_text("# My custom project skill\n", encoding="utf-8")

    custom_role = tmp_path / ".codex" / "agents" / "my-custom-agent.toml"
    custom_role.parent.mkdir(parents=True, exist_ok=True)
    custom_role.write_text('name = "my-custom-agent"\n', encoding="utf-8")

    res = adapt.apply_harness_roles(tmp_path, "codex")
    # Unmodified legacy vertical skill retired; user-edited legacy skill reported as conflict & preserved!
    assert not legacy_unmodified.exists()
    assert legacy_edited.exists()
    assert ".codex/skills/sdd-specify/SKILL.md" in res["conflicts"]
    assert res["ok"] is False
    # Custom user skill and custom user role preserved untouched
    assert custom_skill.read_text(encoding="utf-8") == "# My custom project skill\n"
    assert custom_role.read_text(encoding="utf-8") == 'name = "my-custom-agent"\n'

    # Check flags the remaining retired vertical skill until resolved
    check_before = adapt.check_harness_roles(tmp_path, "codex")
    assert check_before["ok"] is False
    assert any("sdd-specify" in err for err in check_before["errors"])

    # Force resolves conflict cleanly while still keeping unrelated custom assets
    forced = adapt.apply_harness_roles(tmp_path, "codex", force=True)
    assert forced["ok"] is True
    assert not legacy_edited.exists()
    assert custom_skill.exists() and custom_role.exists()
    assert adapt.check_harness_roles(tmp_path, "codex")["ok"] is True


def test_user_edited_managed_role_file_is_preserved_and_reported_as_conflict(tmp_path: Path) -> None:
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")
    assert adapt.apply_harness_roles(tmp_path, "copilot")["ok"] is True

    qa_file = tmp_path / ".github" / "agents" / "sdd-qa.md"
    qa_file.write_text("# User customized QA agent\n", encoding="utf-8")

    rerun = adapt.apply_harness_roles(tmp_path, "copilot")
    assert rerun["ok"] is False
    assert ".github/agents/sdd-qa.md" in rerun["conflicts"]
    assert qa_file.read_text(encoding="utf-8") == "# User customized QA agent\n"


def test_adapt_roles_cli_apply_and_check_json(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")
    apply_proc = subprocess.run(
        [sys.executable, str(ADAPT_SCRIPT), "apply", "--harness", "agy"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert apply_proc.returncode == 0, apply_proc.stderr
    payload = json.loads(apply_proc.stdout)
    assert payload["ok"] is True and payload["harness"] == "agy" and len(payload["written"]) == 6

    check_proc = subprocess.run(
        [sys.executable, str(ADAPT_SCRIPT), "check", "--harness", "agy"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_proc.returncode == 0, check_proc.stderr
    assert json.loads(check_proc.stdout)["ok"] is True
