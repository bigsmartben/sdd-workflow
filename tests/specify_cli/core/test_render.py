"""Tests for Harness-neutral Core Skill rendering."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from specify_cli._assets import _repo_root
from specify_cli.core.render import (
    render_skill,
    render_skills,
    resolve_command_refs,
    rewrite_project_paths,
    split_frontmatter,
)

COMMANDS_DIR = _repo_root() / "templates" / "commands"
CORE_SKILLS = {
    "sdd-align",
    "sdd-analyze",
    "sdd-bug",
    "sdd-checklist",
    "sdd-clarify",
    "sdd-cleanup",
    "sdd-constitution",
    "sdd-converge",
    "sdd-implement",
    "sdd-refactor",
    "sdd-research",
    "sdd-specify",
    "sdd-tasks",
}


def _write_template(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / f"{name}.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_renders_every_core_command_deterministically() -> None:
    first = render_skills(COMMANDS_DIR, version="9.9.9")
    second = render_skills(COMMANDS_DIR, version="9.9.9")

    assert [s.name for s in first] == sorted(CORE_SKILLS)
    assert first == second
    for skill in first:
        frontmatter, body = split_frontmatter(skill.content)
        assert frontmatter["name"] == skill.name
        assert frontmatter["description"]
        assert frontmatter["metadata"]["version"] == "9.9.9"
        assert "{SCRIPT}" not in body
        assert "{ARGS}" not in body
        assert "__SPECKIT_COMMAND_" not in skill.content
        assert "/speckit." not in body


def test_script_placeholder_runs_python_outside_the_user_project(tmp_path: Path) -> None:
    template = _write_template(
        tmp_path,
        "demo",
        "---\ndescription: Demo\nscript: scripts/python/run.py --json\n---\n"
        "Run `{SCRIPT}` with {ARGS}.\n",
    )

    assert (
        'Run `uv run --no-project --python ">=3.11" python -X utf8 '
        '.sdd/scripts/python/run.py --json` with $ARGUMENTS.'
        in render_skill(template).content
    )


@pytest.mark.parametrize("frontmatter", ["", "script: []\n", 'script: " "\n'])
def test_script_placeholder_requires_a_command(tmp_path: Path, frontmatter: str) -> None:
    template = _write_template(tmp_path, "demo", f"---\n{frontmatter}---\nRun `{{SCRIPT}}`.\n")

    with pytest.raises(ValueError, match="demo.md: .* requires a Python script"):
        render_skill(template)


def test_atomic_skill_renderer_rejects_static_handoffs(tmp_path: Path) -> None:
    template = _write_template(
        tmp_path,
        "coupled",
        "---\n"
        "description: Coupled\n"
        "handoffs:\n"
        "  - label: Build tasks\n"
        "    agent: speckit.tasks\n"
        "    send: true\n"
        "---\n"
        "Body\n",
    )
    with pytest.raises(ValueError, match="static 'handoffs' are disallowed"):
        render_skill(template)


def test_command_refs_and_paths_are_neutral() -> None:
    assert resolve_command_refs("run __SPECKIT_COMMAND_TASKS__ then __SPECKIT_COMMAND_GIT_COMMIT__") == (
        "run sdd-tasks then sdd-git-commit"
    )
    assert rewrite_project_paths("see scripts/python/x.py and ../../templates/t.md") == (
        "see .sdd/scripts/python/x.py and .sdd/templates/t.md"
    )
    assert rewrite_project_paths("keep .sdd/memory/c.md") == "keep .sdd/memory/c.md"


def test_frontmatter_is_valid_yaml_with_quoted_description(tmp_path: Path) -> None:
    template = _write_template(
        tmp_path, "demo", '---\ndescription: "Colon: and # hash"\n---\nBody\n'
    )

    meta, _ = split_frontmatter(render_skill(template).content)
    assert meta["description"] == "Colon: and # hash"
    assert yaml.safe_load(yaml.safe_dump(meta)) == meta


def test_research_skill_renders_granularity_templates_and_neutral_refs() -> None:
    rendered = render_skill(COMMANDS_DIR / "research.md", version="1.0.0")
    assert rendered.name == "sdd-research"
    assert ".sdd/scripts/python/resolve_template.py research-system-template --json" in rendered.content
    for template_name in (
        "research-system-template",
        "research-subsystem-template",
        "research-component-template",
        "research-module-template",
        "research-tech-template",
    ):
        assert template_name in rendered.content
    for target_skill in ("sdd-constitution", "sdd-tasks", "sdd-implement", "sdd-research"):
        assert target_skill in rendered.content
    assert "__SPECKIT_COMMAND_" not in rendered.content
    assert "/speckit." not in rendered.content


def test_rendered_research_handoff_preserves_scope_and_evidence():
    def skill(name):
        return " ".join(render_skill(COMMANDS_DIR / f"{name}.md").content.split())

    tasks = skill("tasks")
    assert "tests/research/" in tasks and "tests/explore/" in tasks
    assert "reuse the existing ID" in tasks
    assert "`TASKS_READY`" in tasks and "`EVIDENCE_REUSED`" in tasks
    implement = skill("implement")
    assert "sdd-tasks" in implement and "sdd-research" in implement
    assert "explicit" in implement.lower() and "EMPTY_TASK_SELECTION" in implement
    assert "original selection" in implement and "resume" in implement
    assert "`NEEDS_PREREQUISITES`" in implement and "`NEEDS_EVIDENCE`" in implement
    research = skill("research")
    assert "Mode takes precedence over the task ID" in research
    assert "`FEASIBLE`" in research and "`UNRESOLVED`" in research
    assert "STRICTLY READ-ONLY elsewhere" in research
    for rendered_text in (tasks, implement, research):
        for forbidden in (
            "ask the Harness to invoke",
            "On a request from",
            "Keep the current Implement request open",
        ):
            assert forbidden.lower() not in rendered_text.lower()


def test_bug_skill_is_read_only_and_classifies_against_the_contract() -> None:
    rendered = render_skill(COMMANDS_DIR / "bug.md", version="1.0.0")
    text = " ".join(rendered.content.split())
    assert rendered.name == "sdd-bug"
    assert "resolve_template.py acceptance-template --json" in text
    for label in (
        "`MISSING`",
        "`DEFECT`",
        "`SPEC_CONFORMING`",
        "`UNSPECIFIED`",
        "`CONTRACT_CONFLICT`",
        "`ENVIRONMENT`",
        "`REPRODUCED`",
        "`NOT_REPRODUCED`",
        "`FIX`",
        "`CHANGE_REQUEST`",
        "`CLARIFY`",
        "`ENVIRONMENT_ACTION`",
        "`DEFER`",
        "`NO_CHANGE`",
    ):
        assert label in text
    assert "| `SUSPENDED` |" not in rendered.content
    assert "bug-package.json" in text
    assert "`FIX_REQUIRED`" in text and "`NO_FIX_REQUIRED`" in text
    assert "## Handoffs" not in rendered.content
    assert "__SPECKIT_COMMAND_" not in rendered.content


@pytest.mark.parametrize("key", ["absent", "other_input", "../goal", None, []])
def test_entry_rejects_invalid_input_and_mismatched_id(key):
    from specify_cli.core.render import render_workflow_entry

    root = _repo_root() / "workflows"
    raw = yaml.safe_load((root / "sdd/workflow.yml").read_text("utf-8"))
    raw["workflow"]["entry_input"] = key
    with pytest.raises(ValueError, match="entry_input"):
        render_workflow_entry("sdd", yaml.safe_dump(raw), "", None)
    raw["workflow"]["entry_input"] = "goal"
    with pytest.raises(ValueError, match="mismatched"):
        render_workflow_entry("other", yaml.safe_dump(raw), "", None)


def test_entry_uses_metadata_and_rejects_retired_prefix():
    from specify_cli.core.render import render_workflow_entry

    root = _repo_root() / "workflows"
    raw = yaml.safe_load((root / "sdd/workflow.yml").read_text("utf-8"))
    template = (root / "entry.md").read_text("utf-8")
    entry = render_workflow_entry("sdd", yaml.safe_dump(raw), template, "1")
    metadata, body = split_frontmatter(entry.content)
    assert metadata["name"] == "sdd-workflow"
    assert metadata["description"] == raw["workflow"]["description"]
    assert 'workflow run sdd --input "goal=<goal>"' in body
    assert "authorize-delivery" not in body and "speckit.tasks" not in body
    raw["steps"] = raw["steps"][:1]
    assert render_workflow_entry("sdd", yaml.safe_dump(raw), template, "1") == entry

    raw_retired = yaml.safe_load((root / "sdd/workflow.yml").read_text("utf-8"))
    raw_retired["workflow"]["entry_skill"] = "sdd-wf-deliver"
    with pytest.raises(ValueError, match="sdd-workflow"):
        render_workflow_entry("sdd", yaml.safe_dump(raw_retired), template, "1")
    raw_other = yaml.safe_load((root / "sdd/workflow.yml").read_text("utf-8"))
    raw_other["workflow"]["id"] = "custom"
    raw_other["workflow"]["entry_skill"] = "sdd-wf-custom"
    with pytest.raises(ValueError, match="sdd-wf-"):
        render_workflow_entry("custom", yaml.safe_dump(raw_other), template, "1")


def test_implement_renders_five_on_demand_guides_deterministically() -> None:
    first = render_skill(COMMANDS_DIR / "implement.md", version="1.0.0")
    second = render_skill(COMMANDS_DIR / "implement.md", version="1.0.0")
    assert first == second
    assert sorted(rel for rel, _ in first.supporting_files) == [
        "guides/bugfix.md",
        "guides/demo.md",
        "guides/feature.md",
        "guides/refactor.md",
        "guides/research.md",
    ]
    for rel, content in first.supporting_files:
        assert "{SCRIPT}" not in content, rel
        assert "__SPECKIT_COMMAND_" not in content, rel
        assert "/speckit." not in content, rel


def test_supporting_guide_rejects_handoffs_and_script_placeholder(tmp_path: Path) -> None:
    _write_template(tmp_path, "demo", "---\ndescription: Demo\n---\nBody\n")
    guides = tmp_path / "demo" / "guides"
    guides.mkdir(parents=True)
    bad = guides / "bad.md"
    bad.write_text("---\nhandoffs: []\n---\nGuide\n", encoding="utf-8")
    with pytest.raises(ValueError, match="static 'handoffs' are disallowed"):
        render_skill(tmp_path / "demo.md")
    bad.write_text("Run {SCRIPT}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"\{SCRIPT\} is not supported"):
        render_skill(tmp_path / "demo.md")
