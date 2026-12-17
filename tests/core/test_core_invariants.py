"""Frozen Core invariants for the Core Workflow-only restructuring.

See ``design/core-workflow-only.md`` (Freeze Boundary). These assertions must
hold before, during, and after every migration phase.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
COMMANDS_DIR = REPO_ROOT / "templates" / "commands"
WORKFLOW_FILE = REPO_ROOT / "workflows" / "speckit" / "workflow.yml"

CORE_COMMANDS = (
    "align",
    "analyze",
    "checklist",
    "clarify",
    "cleanup",
    "constitution",
    "converge",
    "implement",
    "research",
    "specify",
    "tasks",
    "triage",
)

EXPECTED_SCRIPTS = {
    "align": "resolve-template align-template --json",
    "analyze": "check-prerequisites --json --require-contract --require-tasks --include-tasks",
    "checklist": "check-prerequisites --json --template checklist-template",
    "clarify": "check-prerequisites --json --require-contract",
    "cleanup": "cleanup-check --json",
    "constitution": "resolve-template constitution-template --json",
    "converge": "check-prerequisites --json --require-contract --require-tasks --include-tasks",
    "implement": "check-prerequisites --json --require-contract --require-tasks --include-tasks",
    "research": "resolve-template research-system-template --json",
    "specify": "resolve-template spec-template --json",
    "tasks": "setup-tasks --json",
    "triage": "check-prerequisites --json --require-contract --require-tasks --include-tasks --template acceptance-template",
}

EXPECTED_HANDOFFS = {
    "align": [],
    "analyze": [],
    "checklist": [],
    "clarify": ["speckit.tasks"],
    "cleanup": [],
    "constitution": ["speckit.specify"],
    "converge": [],
    "implement": [],
    "research": [],
    "specify": ["speckit.tasks", "speckit.clarify"],
    "tasks": ["speckit.analyze", "speckit.implement"],
    "triage": ["speckit.converge", "speckit.specify"],
}

ARTIFACT_TEMPLATES = (
    "acceptance-template.md",
    "agents-template.md",
    "align-template.md",
    "checklist-template.md",
    "constitution-template.md",
    "prototype-template.md",
    "quickstart-template.md",
    "research-component-template.md",
    "research-module-template.md",
    "research-subsystem-template.md",
    "research-system-template.md",
    "research-tech-template.md",
    "spec-template.md",
    "tasks-template.md",
)


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---"), path
    end = text.index("\n---", 3)
    return yaml.safe_load(text[3:end]) or {}


def test_core_command_set_is_complete() -> None:
    names = sorted(p.stem for p in COMMANDS_DIR.glob("*.md"))
    assert names == sorted(CORE_COMMANDS)


def test_core_commands_keep_python_script_contracts() -> None:
    for name in CORE_COMMANDS:
        frontmatter = _frontmatter(COMMANDS_DIR / f"{name}.md")
        assert "scripts" not in frontmatter, name
        script, *args = frontmatter["script"].split()
        path = Path(script)
        assert path.parent.as_posix() == "scripts/python" and path.suffix == ".py", name
        assert " ".join([path.stem.replace("_", "-"), *args]) == EXPECTED_SCRIPTS[name], name
        assert (REPO_ROOT / path).is_file(), name


def test_core_command_handoffs_are_frozen() -> None:
    for name in CORE_COMMANDS:
        handoffs = _frontmatter(COMMANDS_DIR / f"{name}.md").get("handoffs") or []
        assert [h["agent"] for h in handoffs] == EXPECTED_HANDOFFS[name], name
        for handoff in handoffs:
            assert handoff.get("label"), name
            assert handoff.get("prompt"), name


def test_speckit_workflow_shape_is_frozen() -> None:
    data = yaml.safe_load(WORKFLOW_FILE.read_text(encoding="utf-8"))
    assert data["workflow"]["id"] == "speckit"
    steps = data["steps"]
    assert [s["id"] for s in steps] == [
        "specify",
        "review-spec",
        "tasks",
        "implement",
        "resolve-gaps",
        "implementation-decision",
        "verify-implement",
    ]
    assert [s.get("command") for s in steps[:4]] == [
        "speckit.specify",
        None,
        "speckit.tasks",
        "speckit.implement",
    ]
    for step in steps[:4]:
        if step.get("command"):
            assert step["input"] == {"args": "{{ inputs.spec }}"}, step["id"]
    gate = steps[1]
    assert gate["type"] == "gate"
    assert gate["verdict_input"] == "speckit_review_spec_verdict"
    assert gate["message"] == (
        "Review the generated specification and UAT contract before task generation."
    )
    assert gate["options"] == ["approve", "reject"]
    assert gate["on_reject"] == "abort"
    assert steps[4]["type"] == "while" and steps[4]["on_exhausted"] == "fail"
    assert steps[5]["type"] == "if"
    assert steps[6]["type"] == "switch" and steps[6]["on_unmatched"] == "fail"
    inputs = data["inputs"]
    assert inputs["spec"]["required"] is True
    assert inputs["speckit_review_spec_verdict"]["default"] == ""
    assert inputs["speckit_implement_verdict"]["default"] == ""


def test_speckit_workflow_is_integration_neutral() -> None:
    data = yaml.safe_load(WORKFLOW_FILE.read_text(encoding="utf-8"))
    assert "integrations" not in (data.get("requires") or {})
    assert "integration" not in data["inputs"]
    for step in data["steps"]:
        assert "integration" not in step, step["id"]


def test_core_commands_have_no_hook_preset_or_extension_coupling() -> None:
    forbidden = (
        "extensions.yml",
        "hooks.before_",
        "hooks.after_",
        "Extension Hooks",
        "extension hook",
        ".sdd/presets",
        ".sdd/extensions",
        "Pre-Execution Checks",
        "Post-Execution Checks",
    )
    for name in CORE_COMMANDS:
        text = (COMMANDS_DIR / f"{name}.md").read_text(encoding="utf-8")
        lowered = text.lower()
        for token in forbidden:
            assert token.lower() not in lowered, (name, token)


def test_core_artifact_templates_exist() -> None:
    for name in ARTIFACT_TEMPLATES:
        assert (REPO_ROOT / "templates" / name).is_file(), name


def test_core_artifact_templates_are_packaged_in_wheel() -> None:
    import tomllib

    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        config = tomllib.load(stream)
    force_include = config["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    for name in ARTIFACT_TEMPLATES:
        assert force_include.get(f"templates/{name}") == f"specify_cli/core_pack/templates/{name}"


def test_core_script_sources_only_ship_python() -> None:
    scripts = REPO_ROOT / "scripts"
    assert {p.relative_to(scripts).as_posix() for p in scripts.glob("*/*") if p.is_file()} == {
        f"python/{name}.py" for name in (
            "common", "check_prerequisites", "cleanup_check", "create_new_feature", "research_evidence", "resolve_template", "setup_tasks"
        )
    }
