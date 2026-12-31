"""Tests for Harness-neutral Core Command, Role, and Workflow Skill rendering."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from sdd_workflow._assets import _repo_root
from sdd_workflow.core.render import (
    render_command,
    render_commands,
    render_roles,
    render_workflow_entry,
    resolve_command_refs,
    rewrite_project_paths,
    split_frontmatter,
)
from sdd_workflow.core.install import core_install
from sdd_workflow.core.roles import REQUIRED_ROLES, load_role_registry, parse_role_registry, render_role_markdown

COMMANDS_DIR = _repo_root() / "templates" / "commands"
CORE_COMMANDS = {
    "bug",
    "converge",
    "govern",
    "implement",
    "refactor",
    "research",
    "specify",
    "tasks",
}


def _write_template(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / f"{name}.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_renders_every_core_command_and_role_deterministically() -> None:
    registry = load_role_registry()
    first = render_commands(COMMANDS_DIR, version="9.9.9", role_registry=registry)
    second = render_commands(COMMANDS_DIR, version="9.9.9", role_registry=registry)

    assert [c.name for c in first] == sorted(CORE_COMMANDS)
    assert first == second
    for cmd in first:
        frontmatter, body = split_frontmatter(cmd.content)
        assert frontmatter["operation"] == f"sdd.{cmd.name}"
        assert frontmatter["role"] == registry.role_for_operation(cmd.operation)
        assert frontmatter["modes"]
        assert frontmatter["description"]
        assert frontmatter["metadata"]["version"] == "9.9.9"
        assert "{SCRIPT}" not in body
        assert "{ARGS}" not in body
        assert "__SDD_COMMAND_" not in cmd.content
        assert "/sdd." not in body
        modes = registry.commands[cmd.operation].modes
        outcomes = body.split("### Allowed outcomes by mode", 1)[1].strip().splitlines()
        assert len(outcomes) == len(modes)
        for line, (mode, spec) in zip(outcomes, modes.items(), strict=True):
            key, values = line.split(" — ")
            assert key == f"- `{mode}`"
            assert tuple(values.split(", ")) == spec.outcomes

    roles_first = render_roles(version="9.9.9", role_registry=registry)
    roles_second = render_roles(version="9.9.9", role_registry=registry)
    assert roles_first == roles_second
    assert [r.name for r in roles_first] == sorted(REQUIRED_ROLES)
    assert "sdd-tasks" not in {r.name for r in roles_first}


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
        in render_command(template).content
    )


@pytest.mark.parametrize("frontmatter", ["", "script: []\n", 'script: " "\n'])
def test_script_placeholder_requires_a_command(tmp_path: Path, frontmatter: str) -> None:
    template = _write_template(tmp_path, "demo", f"---\n{frontmatter}---\nRun `{{SCRIPT}}`.\n")

    with pytest.raises(ValueError, match="demo.md: .* requires a Python script"):
        render_command(template)


def test_command_renderer_rejects_static_handoffs(tmp_path: Path) -> None:
    template = _write_template(
        tmp_path,
        "coupled",
        "---\n"
        "description: Coupled\n"
        "handoffs:\n"
        "  - label: Build tasks\n"
        "    agent: sdd.tasks\n"
        "    send: true\n"
        "---\n"
        "Body\n",
    )
    with pytest.raises(ValueError, match="static 'handoffs' are disallowed"):
        render_command(template)


def test_command_refs_and_paths_are_neutral() -> None:
    assert resolve_command_refs("run __SDD_COMMAND_TASKS__ then __SDD_COMMAND_GIT_COMMIT__") == (
        "run sdd.tasks then sdd.git-commit"
    )
    assert rewrite_project_paths("see scripts/python/x.py and ../../templates/t.md") == (
        "see .sdd/scripts/python/x.py and .sdd/templates/t.md"
    )
    assert rewrite_project_paths("keep .sdd/memory/c.md") == "keep .sdd/memory/c.md"


def test_installed_commands_reference_their_output_templates() -> None:
    """Match runtime consumers to professional outputs, including Guide-specific assets."""
    index = json.loads((COMMANDS_DIR.parent / "command-templates.json").read_bytes())
    outputs = {}
    for commands in index.values():
        for name, command in commands.items():
            if command["templates"]:
                outputs[name] = command["templates"]
            for guide, files in command.get("guides", {}).items():
                if files:
                    outputs[f"{name}.{guide}"] = files

    # One runtime module may serve several scenarios or use a Guide from another one.
    consumers = {
        "specify": ("specify", "prototype", "uat"),  # Synchronizes confirmed QA expectations.
        "govern": ("blueprint", "govern"),
        "research": ("research", "research.experiment-design"),
        "bug": ("diagnose",),
        "refactor": ("implement.refactor", "retirement"),
        "tasks": ("tasks",),
        "implement": ("implement", "automate", "experiment", "demo", "implement.implement-rules", "implement.cleanup"),
        "converge": ("verify", "audit"),
    }
    rendered = {cmd.name: cmd.content for cmd in render_commands(COMMANDS_DIR, role_registry=load_role_registry())}
    assert rendered.keys() == consumers.keys()
    for command, scenarios in consumers.items():
        for scenario in scenarios:
            for template in outputs.pop(scenario):
                assert Path(template).stem in rendered[command], (command, template)
    review_guides = index["Analyzer"]["analyze"]["guides"]
    assert set(outputs) == {"test-design", "analyze", *(f"analyze.{guide}" for guide, files in review_guides.items() if files)}


def test_frontmatter_is_valid_yaml_with_quoted_description(tmp_path: Path) -> None:
    template = _write_template(
        tmp_path, "demo", '---\ndescription: "Colon: and # hash"\n---\nBody\n'
    )

    meta, _ = split_frontmatter(render_command(template).content)
    assert meta["description"] == "Colon: and # hash"
    assert yaml.safe_load(yaml.safe_dump(meta)) == meta


def test_role_deliverable_is_optional_and_scoped_to_what() -> None:
    data = json.loads((_repo_root() / "contracts/roles.json").read_bytes())
    architect = data["roles"]["sdd-architect"]
    deliverable = architect.pop("deliverable")
    old = parse_role_registry(json.dumps(data))
    current = load_role_registry()
    rendered = render_role_markdown("sdd-architect", current)
    what = rendered.split("## What\n", 1)[1].split("### Operation Index", 1)[0]
    assert what.strip().startswith(deliverable)
    assert rendered.replace(deliverable + "\n\n", "", 1) == render_role_markdown("sdd-architect", old)
    for role in REQUIRED_ROLES:
        if role != "sdd-architect":
            assert render_role_markdown(role, current) == render_role_markdown(role, old)


def test_registry_changes_propagate_to_the_matching_mode_only(tmp_path: Path):
    core_install(tmp_path, source="render-test")
    data = json.loads((tmp_path / ".sdd/contracts/roles.json").read_bytes())
    data["roles"]["sdd-qa"]["verification"] = "Compare archived order eligibility."
    data["commands"]["sdd.converge"]["modes"]["VERIFY"]["outcomes"].append("RECHECK")
    registry = parse_role_registry(json.dumps(data))
    qa = render_role_markdown("sdd-qa", registry)
    assert "Compare archived order eligibility." in qa
    converge = render_command(COMMANDS_DIR / "converge.md", role_registry=registry).content
    assert [line.split(" — ")[0] for line in converge.splitlines() if "RECHECK" in line] == ["- `VERIFY`"]
    assert "RECHECK" not in render_command(COMMANDS_DIR / "tasks.md", role_registry=registry).content
    assert "Compare archived order eligibility." not in render_role_markdown("sdd-planner", registry)

    # Historical registries still render without the newer proof guidance.
    del data["roles"]["sdd-qa"]["verification"]
    old = render_role_markdown("sdd-qa", parse_role_registry(json.dumps(data)))
    assert "Compare archived order eligibility." not in old
    assert "isolated_from_build_roles" in old


def test_research_command_renders_parameterized_json_template_and_neutral_refs() -> None:
    rendered = render_command(COMMANDS_DIR / "research.md", version="1.0.0", role_registry=load_role_registry())
    assert rendered.operation == "sdd.research"
    assert ".sdd/scripts/python/resolve_template.py research-template --json" in rendered.content
    for level in ("SYS", "SUB", "CMP", "MOD", "TECH"):
        assert level in rendered.content
    assert "work-package.schema.json" in rendered.content
    assert "explore-template" in rendered.content
    assert "package.json" in rendered.content
    assert "research-*.md" not in rendered.content
    assert "tests/research/<slug>.json" in rendered.content
    assert "__SDD_COMMAND_" not in rendered.content
    assert "/sdd." not in rendered.content


def test_rendered_research_handoff_preserves_scope_and_evidence():
    registry = load_role_registry()

    def cmd(name: str) -> str:
        return " ".join(render_command(COMMANDS_DIR / f"{name}.md", role_registry=registry).content.split())

    tasks = cmd("tasks")
    assert "tests/research/" in tasks and "tests/explore/" in tasks
    assert "TASKS_READY" in tasks and "EVIDENCE_REUSED" in tasks
    assert "ALREADY_SATISFIED" in tasks
    implement = cmd("implement")
    assert "assigned_tasks" in implement and "tests/explore/" in implement
    assert "EMPTY_TASK_SELECTION" in implement
    research = cmd("research")
    assert "FEASIBLE" in research and "INFEASIBLE" in research
    assert "BLOCKED" in research


def test_bug_command_is_read_only_and_classifies_against_the_contract() -> None:
    rendered = render_command(COMMANDS_DIR / "bug.md", version="1.0.0", role_registry=load_role_registry())
    text = " ".join(rendered.content.split())
    assert rendered.operation == "sdd.bug"
    assert "resolve_template.py bug-template --json" in text
    assert "acceptance-template" in text
    assert "scenario-state.schema.json" in text
    findings = json.loads((_repo_root() / "contracts/scenario-state.schema.json").read_bytes())["properties"]["findings"]
    for field in findings["items"]["required"]:
        if field != "finding_id":
            assert field in text
    assert "SPEC_CONFORMING" in text
    assert "| `SUSPENDED` |" not in rendered.content
    assert "bug-package.json" in text
    assert "acceptance.json" in text
    assert "FIX_REQUIRED" in text and "NO_FIX_REQUIRED" in text
    assert "## Handoffs" not in rendered.content
    assert "__SDD_COMMAND_" not in rendered.content


@pytest.mark.parametrize("key", ["absent", "other_input", "../goal", None, []])
def test_entry_rejects_invalid_input_and_mismatched_id(key):
    root = _repo_root() / "workflows"
    raw = yaml.safe_load((root / "sdd/workflow.yml").read_text("utf-8"))
    raw["workflow"]["entry_input"] = key
    with pytest.raises(ValueError, match="entry_input"):
        render_workflow_entry("sdd", yaml.safe_dump(raw), "", None)
    raw["workflow"]["entry_input"] = "goal"
    with pytest.raises(ValueError, match="mismatched"):
        render_workflow_entry("other", yaml.safe_dump(raw), "", None)


def test_entry_uses_metadata_embeds_role_table_and_rejects_retired_names():
    root = _repo_root() / "workflows"
    raw = yaml.safe_load((root / "sdd/workflow.yml").read_text("utf-8"))
    template = (root / "entry.md").read_text("utf-8")
    entry = render_workflow_entry("sdd", yaml.safe_dump(raw), template, "1")
    metadata, body = split_frontmatter(entry.content)
    assert metadata["name"] == "sdd-workflow"
    assert metadata["description"] == raw["workflow"]["description"]
    assert 'workflow run sdd --input "goal=<goal>"' in body
    assert "| `sdd.tasks` | `sdd-planner` |" in body
    assert "| `sdd.govern` | `sdd-architect` |" in body
    assert "sdd-cleanup" not in body and "sdd.architect" not in body
    assert "authorize-delivery" not in body and "sdd-tasks" not in body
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
    raw_vertical = yaml.safe_load((root / "sdd/workflow.yml").read_text("utf-8"))
    raw_vertical["workflow"]["id"] = "custom"
    raw_vertical["workflow"]["entry_skill"] = "sdd-tasks"
    with pytest.raises(ValueError, match="retired vertical Skill"):
        render_workflow_entry("custom", yaml.safe_dump(raw_vertical), template, "1")


def test_implement_renders_five_on_demand_guides_deterministically() -> None:
    registry = load_role_registry()
    first = render_command(COMMANDS_DIR / "implement.md", version="1.0.0", role_registry=registry)
    second = render_command(COMMANDS_DIR / "implement.md", version="1.0.0", role_registry=registry)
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
        assert "__SDD_COMMAND_" not in content, rel
        assert "/sdd." not in content, rel


def test_supporting_guide_rejects_handoffs_and_script_placeholder(tmp_path: Path) -> None:
    _write_template(tmp_path, "demo", "---\ndescription: Demo\n---\nBody\n")
    guides = tmp_path / "demo" / "guides"
    guides.mkdir(parents=True)
    bad = guides / "bad.md"
    bad.write_text("---\nhandoffs: []\n---\nGuide\n", encoding="utf-8")
    with pytest.raises(ValueError, match="static 'handoffs' are disallowed"):
        render_command(tmp_path / "demo.md")
    bad.write_text("Run {SCRIPT}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"\{SCRIPT\} is not supported"):
        render_command(tmp_path / "demo.md")


def test_common_evidence_in_every_registered_role():
    registry = load_role_registry()
    for role in registry.roles:
        text = render_role_markdown(role, registry)
        assert text.count("### Engineering Principle") == text.count("### Evidence") == 1
        section = text.split("## What\n", 1)[1].split("### Operation Index")[0]
        assert "Use code for deterministic computation" in section
        assert "Evidence is an immutable snapshot" in section
        assert "Preserve historical evidence" in section
