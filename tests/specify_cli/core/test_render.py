"""Tests for Harness-neutral Core Skill rendering."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from specify_cli._assets import _repo_root
from specify_cli.core.render import (
    render_handoffs,
    render_skill,
    render_skills,
    resolve_command_refs,
    rewrite_project_paths,
    split_frontmatter,
)

COMMANDS_DIR = _repo_root() / "templates" / "commands"
CORE_SKILLS = {
    "speckit-align",
    "speckit-analyze",
    "speckit-checklist",
    "speckit-clarify",
    "speckit-constitution",
    "speckit-converge",
    "speckit-implement",
    "speckit-specify",
    "speckit-tasks",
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
        '.specify/scripts/python/run.py --json` with $ARGUMENTS.'
        in render_skill(template).content
    )


@pytest.mark.parametrize("frontmatter", ["", "script: []\n", 'script: " "\n'])
def test_script_placeholder_requires_a_command(tmp_path: Path, frontmatter: str) -> None:
    template = _write_template(tmp_path, "demo", f"---\n{frontmatter}---\nRun `{{SCRIPT}}`.\n")

    with pytest.raises(ValueError, match="demo.md: .* requires a Python script"):
        render_skill(template)


def test_handoffs_render_as_neutral_markdown() -> None:
    section = render_handoffs(
        {
            "handoffs": [
                {"label": "Build tasks", "agent": "speckit.tasks", "prompt": "Go", "send": True},
                {"label": "Clarify", "agent": "speckit.clarify"},
                {"label": "Ignored without agent"},
            ]
        }
    )

    assert section.startswith("## Handoffs\n")
    assert '- **Build tasks**: `speckit-tasks` with prompt "Go" (may run without further confirmation)' in section
    assert "- **Clarify**: `speckit-clarify`\n" in section
    assert "Ignored" not in section
    assert render_handoffs({}) == ""


def test_command_refs_and_paths_are_neutral() -> None:
    assert resolve_command_refs("run __SPECKIT_COMMAND_TASKS__ then __SPECKIT_COMMAND_GIT_COMMIT__") == (
        "run speckit-tasks then speckit-git-commit"
    )
    assert rewrite_project_paths("see scripts/python/x.py and ../../templates/t.md") == (
        "see .specify/scripts/python/x.py and .specify/templates/t.md"
    )
    assert rewrite_project_paths("keep .specify/memory/c.md") == "keep .specify/memory/c.md"


def test_frontmatter_is_valid_yaml_with_quoted_description(tmp_path: Path) -> None:
    template = _write_template(
        tmp_path, "demo", '---\ndescription: "Colon: and # hash"\n---\nBody\n'
    )

    meta, _ = split_frontmatter(render_skill(template).content)
    assert meta["description"] == "Colon: and # hash"
    assert yaml.safe_load(yaml.safe_dump(meta)) == meta
