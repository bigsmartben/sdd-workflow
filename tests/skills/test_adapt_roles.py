"""Tests for skills/sdd-init/adapt_roles.py Harness-native Role adapter and legacy Skill retirement."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install
from sdd_workflow.core.roles import REQUIRED_ROLES, load_role_registry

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

    chosen_model = "flash" if harness == "agy" else "tier-standard"
    first = adapt.apply_harness_roles(tmp_path, harness, model=chosen_model, effort="high")
    assert first["ok"] is True
    assert len(first["written"]) == 5
    assert first["unchanged"] == []
    assert first["conflicts"] == []

    # Check all 5 native Role files exist, zero sdd-tasks / sdd-cleanup, thin index only
    generated = sorted((tmp_path / role_dir).glob(f"*{ext}"))
    assert [p.stem for p in generated] == sorted(REQUIRED_ROLES)
    assert not (tmp_path / role_dir / f"sdd-tasks{ext}").exists()
    assert not (tmp_path / role_dir / f"sdd-cleanup{ext}").exists()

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
            assert 'model: "flash"' in text
            # AGY must NEVER fabricate unsupported reasoning effort fields
            assert "reasoning_effort" not in text
            assert "reasoningEffort" not in text
            assert "reasoning-effort" not in text
            assert "effort:" not in text
        elif harness == "codebuddy":
            assert 'model: "tier-standard"' in text
            assert 'effort: "high"' in text
        elif harness == "copilot":
            assert 'model: "tier-standard"' in text
            assert 'reasoning-effort: "high"' in text
            assert "reasoningEffort:" not in text
            assert "include-custom-instructions: true" in text
            assert "user-invocable: true" in text
            assert "\ninfer:" not in text

    # Second run is strictly idempotent with zero writes and zero duplicates
    second = adapt.apply_harness_roles(tmp_path, harness, model=chosen_model, effort="high")
    assert second["ok"] is True
    assert second["written"] == []
    assert len(second["unchanged"]) == 5

    check = adapt.check_harness_roles(tmp_path, harness)
    assert check["ok"] is True, check
    assert len(check["checked_roles"]) == 5

    # Retired sdd-cleanup agent file is flagged without --force and removed with --force
    retired_cleanup = tmp_path / role_dir / f"sdd-cleanup{ext}"
    retired_cleanup.write_text("# retired sdd-cleanup\n", encoding="utf-8")
    conflict = adapt.apply_harness_roles(tmp_path, harness, model=chosen_model, effort="high")
    assert conflict["ok"] is False
    assert f"{role_dir}/sdd-cleanup{ext}" in conflict["conflicts"]
    assert retired_cleanup.exists()
    forced = adapt.apply_harness_roles(tmp_path, harness, model=chosen_model, effort="high", force=True)
    assert forced["ok"] is True
    assert not retired_cleanup.exists()
    assert adapt.check_harness_roles(tmp_path, harness)["ok"] is True


def _record_retired_hash(root: Path, rel_key: str, content: bytes) -> None:
    import hashlib

    manifest_path = root / ".sdd" / "core.manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    retired = data.setdefault("retired_hashes", {})
    retired[rel_key] = hashlib.sha256(content).hexdigest()
    manifest_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def test_apply_retires_unmodified_legacy_skills_preserves_custom_and_user_edited_files(
    tmp_path: Path,
) -> None:
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")

    # Seed unmodified legacy vertical skill copy matching core.manifest.json retired_hashes,
    # a user-modified legacy copy, a legacy copy with an extra user file, and custom assets.
    legacy_unmodified = tmp_path / ".codex" / "skills" / "sdd-tasks" / "SKILL.md"
    legacy_unmodified.parent.mkdir(parents=True, exist_ok=True)
    legacy_bytes = (
        '---\nname: sdd-tasks\nmetadata:\n  author: "sdd-workflow"\n  source: "templates/commands/tasks.md"\n---\n'
    ).encode("utf-8")
    legacy_unmodified.write_bytes(legacy_bytes)
    _record_retired_hash(tmp_path, ".sdd/skills/sdd-tasks/SKILL.md", legacy_bytes)

    legacy_extra_dir = tmp_path / ".codex" / "skills" / "sdd-checklist"
    legacy_extra_dir.mkdir(parents=True, exist_ok=True)
    extra_base = b"# Checklist\n"
    (legacy_extra_dir / "SKILL.md").write_bytes(extra_base)
    _record_retired_hash(tmp_path, ".sdd/skills/sdd-checklist/SKILL.md", extra_base)
    (legacy_extra_dir / "user-notes.md").write_text("keep my note\n", encoding="utf-8")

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
    # Hash-matched legacy copy retired with relative POSIX path; extra/edited files preserved!
    assert not legacy_unmodified.exists()
    assert ".codex/skills/sdd-tasks/SKILL.md" in res["retired_skills_removed"]
    assert all(not p.startswith("/") for p in res["retired_skills_removed"])
    assert (legacy_extra_dir / "user-notes.md").exists()
    assert ".codex/skills/sdd-checklist/user-notes.md" in res["conflicts"]
    assert legacy_edited.exists()
    assert ".codex/skills/sdd-specify/SKILL.md" in res["conflicts"]
    assert res["ok"] is False
    # Custom user skill and custom user role preserved untouched
    assert custom_skill.read_text(encoding="utf-8") == "# My custom project skill\n"
    assert custom_role.read_text(encoding="utf-8") == 'name = "my-custom-agent"\n'

    # Check flags remaining retired vertical skills until resolved
    check_before = adapt.check_harness_roles(tmp_path, "codex")
    assert check_before["ok"] is False
    assert any("sdd-specify" in err for err in check_before["errors"])

    # Force resolves conflicts cleanly while still keeping unrelated custom assets
    forced = adapt.apply_harness_roles(tmp_path, "codex", force=True)
    assert forced["ok"] is True
    assert not legacy_edited.exists()
    assert not legacy_extra_dir.exists()
    assert custom_skill.exists() and custom_role.exists()
    assert adapt.check_harness_roles(tmp_path, "codex")["ok"] is True


def test_untracked_author_marker_without_retired_hash_is_not_deleted(tmp_path: Path) -> None:
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")
    legacy = tmp_path / ".codex" / "skills" / "sdd-tasks" / "SKILL.md"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text(
        '---\nname: sdd-tasks\nmetadata:\n  author: "sdd-workflow"\n---\n# My edits\n',
        encoding="utf-8",
    )
    res = adapt.apply_harness_roles(tmp_path, "codex")
    assert res["ok"] is False
    assert legacy.exists()
    assert ".codex/skills/sdd-tasks/SKILL.md" in res["conflicts"]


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


def test_symlink_legacy_skill_conflict_check_no_traceback_and_force_unlink(tmp_path: Path) -> None:
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")
    target = tmp_path / "external_skill_target"
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("do not delete target\n", encoding="utf-8")

    link_path = tmp_path / ".codex" / "skills" / "sdd-tasks"
    link_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        link_path.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")

    res = adapt.apply_harness_roles(tmp_path, "codex")
    assert res["ok"] is False
    assert ".codex/skills/sdd-tasks" in res["conflicts"]
    assert link_path.is_symlink() and sentinel.exists()

    chk = adapt.check_harness_roles(tmp_path, "codex")
    assert chk["ok"] is False
    assert any("sdd-tasks" in e for e in chk["errors"])

    forced = adapt.apply_harness_roles(tmp_path, "codex", force=True)
    assert forced["ok"] is True
    assert not link_path.exists() and not link_path.is_symlink()
    # Target directory and its content were never traversed or deleted
    assert sentinel.read_text(encoding="utf-8") == "do not delete target\n"


def test_harness_entry_skill_sync_check_and_user_edit_conflict(tmp_path: Path) -> None:
    import hashlib

    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")
    core_entry = tmp_path / ".sdd" / "skills" / "sdd-workflow" / "SKILL.md"
    old_bytes = b"old sdd-workflow: invoke the named Skill\n"

    copy_path = tmp_path / ".codex" / "skills" / "sdd-workflow" / "SKILL.md"
    copy_path.parent.mkdir(parents=True, exist_ok=True)
    copy_path.write_bytes(old_bytes)

    manifest_path = tmp_path / ".sdd" / "core.manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data.setdefault("previous_hashes", {})[".sdd/skills/sdd-workflow/SKILL.md"] = [
        hashlib.sha256(old_bytes).hexdigest()
    ]
    manifest_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # check catches stale copy before refresh
    assert adapt.check_harness_roles(tmp_path, "codex")["ok"] is False

    # apply refreshes unmodified previous Core copy cleanly
    refreshed = adapt.apply_harness_roles(tmp_path, "codex")
    assert refreshed["ok"] is True
    assert copy_path.read_bytes() == core_entry.read_bytes()
    assert adapt.check_harness_roles(tmp_path, "codex")["ok"] is True

    # user-edited Harness copy is preserved and flagged as conflict
    copy_path.write_text("# user edited entry\n", encoding="utf-8")
    conflict = adapt.apply_harness_roles(tmp_path, "codex")
    assert conflict["ok"] is False
    assert ".codex/skills/sdd-workflow/SKILL.md" in conflict["conflicts"]
    assert copy_path.read_text(encoding="utf-8") == "# user edited entry\n"


def test_git_tracked_manifest_model_change_and_leftover_sdd_skills_and_agy_warning(
    tmp_path: Path,
) -> None:
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")
    first = adapt.apply_harness_roles(tmp_path, "agy", model="flash", effort="high")
    assert first["ok"] is True
    assert first["warnings"]
    assert (tmp_path / ".sdd" / "harness-roles.manifest.json").is_file()

    # Changing model updates cleanly using git-tracked manifest with zero false conflicts
    second = adapt.apply_harness_roles(
        tmp_path,
        "agy",
        model="flash",
        role_models={"sdd-architect": "pro"},
        role_efforts={"sdd-architect": "high"},
    )
    assert second["ok"] is True
    assert second["conflicts"] == []
    assert second["warnings"]
    arch = (tmp_path / ".agents" / "agents" / "sdd-architect.md").read_text(encoding="utf-8")
    qa = (tmp_path / ".agents" / "agents" / "sdd-qa.md").read_text(encoding="utf-8")
    assert 'model: "pro"' in arch
    assert 'model: "flash"' in qa

    # Codex also retires legacy copies under .agents/skills
    legacy_agents = tmp_path / ".agents" / "skills" / "sdd-tasks" / "SKILL.md"
    legacy_agents.parent.mkdir(parents=True, exist_ok=True)
    lb = b"# legacy agents\n"
    legacy_agents.write_bytes(lb)
    _record_retired_hash(tmp_path, ".sdd/skills/sdd-tasks/SKILL.md", lb)
    codex_res = adapt.apply_harness_roles(tmp_path, "codex")
    assert codex_res["ok"] is True
    assert ".agents/skills/sdd-tasks/SKILL.md" in codex_res["retired_skills_removed"]

    # Leftover retired skill in .sdd/skills/ surfaces as conflict/error
    leftover = tmp_path / ".sdd" / "skills" / "sdd-tasks" / "SKILL.md"
    leftover.parent.mkdir(parents=True, exist_ok=True)
    leftover.write_text("# leftover\n", encoding="utf-8")
    chk = adapt.check_harness_roles(tmp_path, "codex")
    assert chk["ok"] is False
    assert any("sdd-tasks" in e for e in chk["errors"])


def test_adapt_roles_cli_apply_and_check_json(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")
    apply_proc = subprocess.run(
        [sys.executable, str(ADAPT_SCRIPT), "apply", "--harness", "agy", "--role-model", "sdd-qa=pro", "--effort", "high"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert apply_proc.returncode == 0, apply_proc.stderr
    payload = json.loads(apply_proc.stdout)
    assert payload["ok"] is True and payload["harness"] == "agy" and len(payload["written"]) == 5
    assert payload["warnings"]

    check_proc = subprocess.run(
        [sys.executable, str(ADAPT_SCRIPT), "check", "--harness", "agy"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_proc.returncode == 0, check_proc.stderr
    assert json.loads(check_proc.stdout)["ok"] is True


def test_agy_rejects_raw_model_slug_and_check_detects_invalid_tier(tmp_path: Path) -> None:
    """Regression: AGY CLI 1.6.3 silently drops agent files with raw model slugs instead of coarse tiers."""
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")

    with pytest.raises(ValueError, match="Unsupported AGY model tier"):
        adapt.apply_harness_roles(tmp_path, "agy", model="gemini-4-carbon-low")

    # Valid tier succeeds, then mutating the file to a raw slug is flagged by check_harness_roles
    assert adapt.apply_harness_roles(tmp_path, "agy", model="flash")["ok"] is True
    analyst_md = tmp_path / ".agents" / "agents" / "sdd-analyst.md"
    analyst_md.write_text(
        analyst_md.read_text(encoding="utf-8").replace('model: "flash"', 'model: "gemini-4-carbon-low"'),
        encoding="utf-8",
    )
    chk = adapt.check_harness_roles(tmp_path, "agy")
    assert chk["ok"] is False
    assert any("unsupported model value" in err for err in chk["errors"])


def test_copilot_check_rejects_unsupported_camel_case_reasoning_effort(tmp_path: Path) -> None:
    """Regression: Copilot CLI 1.0.124-3 warns and ignores 'reasoningEffort:'; requires 'reasoning-effort:'."""
    adapt = _load_adapt_module()
    core_install(tmp_path, source="test-pin")
    assert adapt.apply_harness_roles(tmp_path, "copilot", effort="low")["ok"] is True

    analyst_md = tmp_path / ".github" / "agents" / "sdd-analyst.md"
    text = analyst_md.read_text(encoding="utf-8")
    assert 'reasoning-effort: "low"' in text
    analyst_md.write_text(text.replace("reasoning-effort:", "reasoningEffort:"), encoding="utf-8")

    chk = adapt.check_harness_roles(tmp_path, "copilot")
    assert chk["ok"] is False
    assert any("reasoningEffort:" in err for err in chk["errors"])
