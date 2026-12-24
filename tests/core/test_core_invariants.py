"""Frozen Core invariants for the Core Workflow-only restructuring.

See ``design/core-workflow-only.md`` (Freeze Boundary). These assertions must
hold before, during, and after every migration phase.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from specify_cli.core.render import render_commands, render_roles
from specify_cli.core.roles import FORBIDDEN_ROLE_NAMES, REQUIRED_ROLES, load_role_registry

REPO_ROOT = Path(__file__).resolve().parents[2]
COMMANDS_DIR = REPO_ROOT / "templates" / "commands"
WORKFLOWS_DIR = REPO_ROOT / "workflows"
BUNDLED_WORKFLOWS = ("sdd",)

CORE_COMMANDS = (
    "align",
    "analyze",
    "architect",
    "bug",
    "checklist",
    "clarify",
    "cleanup",
    "constitution",
    "converge",
    "implement",
    "refactor",
    "research",
    "specify",
    "tasks",
)

EXPECTED_SCRIPTS = {
    "align": "resolve-template align-template --json",
    "analyze": "check-prerequisites --json --require-spec --include-tasks",
    "architect": "contract-check check-engineering-governance --json",
    "bug": "resolve-template acceptance-template --json",
    "checklist": "check-prerequisites --json --template checklist-template",
    "clarify": "check-prerequisites --json --require-contract",
    "cleanup": "cleanup-check --json",
    "constitution": "resolve-template constitution-template --json",
    "converge": "check-prerequisites --json --include-tasks",
    "implement": "check-prerequisites --json --require-contract --require-tasks --include-tasks",
    "refactor": "resolve-template refactor-template --json",
    "research": "resolve-template research-system-template --json",
    "specify": "resolve-template spec-template --json",
    "tasks": "setup-tasks --json",
}

ARTIFACT_TEMPLATES = (
    "acceptance-template.md",
    "agents-template.md",
    "align-template.md",
    "checklist-template.md",
    "constitution-template.md",
    "prototype-template.md",
    "refactor-template.md",
    "research-component-template.md",
    "research-module-template.md",
    "research-subsystem-template.md",
    "research-system-template.md",
    "research-tech-template.md",
    "spec-template.json",
    "tasks-template.json",
    "uat-template.json",
)

_VERTICAL_COUPLING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("static_handoff_heading", re.compile(r"(?:^|\n)##\s+Handoffs\b", re.IGNORECASE)),
    (
        "static_handoff_prompt",
        re.compile(
            r"\b(?:offer\s+these\s+follow-up\s+Skills|may\s+run\s+without\s+further\s+confirmation|"
            r"Provide\s+Next\s+Actions|Prepare\s+hand-offs)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "harness_delegated_skill_call",
        re.compile(
            r"\b(?:(?:ask|instruct|tell|request)\s+the\s+Harness\s+to\s+(?:invoke|run|call|dispatch)|"
            r"request\s+(?:__SPECKIT_COMMAND_[A-Z0-9_-]+__|sdd-[a-z0-9-]+)[^.\n]{0,80}\bthrough\s+the\s+Harness|"
            r"The\s+Harness\s+owns\s+dispatch|"
            r"Keep\s+the\s+current\s+[A-Za-z0-9_-]+\s+request\s+open|"
            r"Resume\s+at\s+this\s+step\s+after\s+[A-Za-z0-9_-]+\s+returns)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "direct_cross_skill_call",
        re.compile(
            r"(?<!not\s)(?<!never\s)\b(?:auto-invoke|directly\s+invoke)\s+"
            r"(?:__SPECKIT_COMMAND_[A-Z0-9_-]+__|sdd-[a-z0-9-]+)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "caller_identity_branching",
        re.compile(
            r"\b(?:On\s+a\s+request\s+from\s+(?:__SPECKIT_COMMAND_[A-Z0-9_-]+__|sdd-[a-z0-9-]+|"
            r"Implement|Tasks|Constitution|Research)|"
            r"For\s+an\s+(?:Implement|Tasks|Constitution|Research)\s+handoff|"
            r"When\s+a\s+workflow\s+request\s+asks|"
            r"In\s+(?:interactive\s+)?standalone\s+mode|"
            r"In\s+(?:non-interactive\s+or\s+)?workflow\s+mode|"
            r"For\s+standalone\s+requests,\s+recommended\s+next\s+action)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "workflow_control_plane_command",
        re.compile(
            r"`[^`\n]*\b(?:sdd|ENGINE)\s+workflow\s+(?:run|next|complete|resume)\b[^`\n]*`"
        ),
    ),
)


def find_vertical_skill_coupling_violations(text: str) -> list[str]:
    """Return rule IDs of any vertical-Skill coupling pattern matched in *text*."""
    collapsed = re.sub(r"[ \t]+", " ", text)
    compact = " ".join(text.split())
    violations: list[str] = []
    for rule_id, pattern in _VERTICAL_COUPLING_PATTERNS:
        target = collapsed if rule_id in {"static_handoff_heading", "workflow_control_plane_command"} else compact
        if pattern.search(target):
            violations.append(rule_id)
    return violations


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---"), path
    end = text.index("\n---", 3)
    return yaml.safe_load(text[3:end]) or {}


def test_core_command_set_is_complete() -> None:
    names = sorted(p.stem for p in COMMANDS_DIR.glob("*.md"))
    assert names == sorted(CORE_COMMANDS)
    registry = load_role_registry()
    assert set(registry.roles) == set(REQUIRED_ROLES)
    assert not (set(registry.roles) & set(FORBIDDEN_ROLE_NAMES))
    assert registry.role_for_operation("speckit.tasks") == "sdd-planner"
    roles = render_roles(version="1.0.0")
    assert [r.name for r in roles] == sorted(REQUIRED_ROLES)


def test_core_commands_keep_python_script_contracts() -> None:
    for name in CORE_COMMANDS:
        frontmatter = _frontmatter(COMMANDS_DIR / f"{name}.md")
        assert "scripts" not in frontmatter, name
        script, *args = frontmatter["script"].split()
        path = Path(script)
        assert path.parent.as_posix() == "scripts/python" and path.suffix == ".py", name
        assert " ".join([path.stem.replace("_", "-"), *args]) == EXPECTED_SCRIPTS[name], name
        assert (REPO_ROOT / path).is_file(), name


def test_core_commands_declare_no_static_handoffs() -> None:
    for name in CORE_COMMANDS:
        frontmatter = _frontmatter(COMMANDS_DIR / f"{name}.md")
        assert "handoffs" not in frontmatter, name
    for rendered in render_commands(COMMANDS_DIR, version="1.0.0", role_registry=load_role_registry()):
        assert "## Handoffs" not in rendered.content, rendered.name
        assert "may run without further confirmation" not in rendered.content, rendered.name


def test_vertical_skills_remain_independent_across_templates_and_rendered_skills() -> None:
    for name in CORE_COMMANDS:
        raw = (COMMANDS_DIR / f"{name}.md").read_text(encoding="utf-8")
        assert find_vertical_skill_coupling_violations(raw) == [], f"template:{name}"
    for guide in sorted((COMMANDS_DIR / "implement" / "guides").glob("*.md")):
        raw = guide.read_text(encoding="utf-8")
        assert find_vertical_skill_coupling_violations(raw) == [], f"guide:{guide.stem}"
    for rendered in render_commands(COMMANDS_DIR, version="1.0.0", role_registry=load_role_registry()):
        assert find_vertical_skill_coupling_violations(rendered.content) == [], rendered.name
        for rel, content in rendered.supporting_files:
            assert find_vertical_skill_coupling_violations(content) == [], f"{rendered.name}/{rel}"


@pytest.mark.parametrize(
    ("bad_sample", "expected_rule"),
    [
        ("Auto-invoke sdd-tasks whenever tasks.md is missing.", "direct_cross_skill_call"),
        (
            "Ask the Harness to invoke sdd-research and Keep the current Implement request open.",
            "harness_delegated_skill_call",
        ),
        (
            "Request __SPECKIT_COMMAND_RESEARCH__ constitution-sync through the Harness.",
            "harness_delegated_skill_call",
        ),
        (
            "On a request from sdd-implement, update only incremental edges.",
            "caller_identity_branching",
        ),
        (
            "In interactive standalone mode ask the user; in workflow mode return JSON.",
            "caller_identity_branching",
        ),
        (
            "## Handoffs\n\nWhen this Skill completes, offer these follow-up Skills:",
            "static_handoff_heading",
        ),
        (
            "Run `uvx --from pin sdd workflow complete 123 --status completed` after editing.",
            "workflow_control_plane_command",
        ),
    ],
)
def test_vertical_skill_coupling_detector_blocks_regressions(
    bad_sample: str, expected_rule: str
) -> None:
    assert expected_rule in find_vertical_skill_coupling_violations(bad_sample)


@pytest.mark.parametrize(
    "good_sample",
    [
        'Run `uv run --no-project --python ">=3.11" python -X utf8 '
        ".sdd/scripts/python/research_evidence.py sys-repository --json` from repo root.",
        "`checklists/requirements.md` is maintained by `sdd-specify` and `sdd-clarify`; "
        "`.sdd/memory/domain.md` belongs exclusively to `sdd-align`; `sdd-tasks` owns `tasks.md`.",
        "Never auto-invoke sdd-research, never directly invoke __SPECKIT_COMMAND_TASKS__, "
        "and never start or advance a workflow run (`workflow run` / `complete` belong to Harness).",
    ],
)
def test_vertical_skill_coupling_detector_allows_scripts_and_ownership_prose(
    good_sample: str,
) -> None:
    assert find_vertical_skill_coupling_violations(good_sample) == []


def test_bundled_workflow_is_strictly_unified_sdd_and_valid() -> None:
    from specify_cli.workflows.engine import WorkflowDefinition, validate_workflow

    discovered = sorted(p.name for p in WORKFLOWS_DIR.iterdir() if p.is_dir())
    assert discovered == list(BUNDLED_WORKFLOWS)
    for retired in ("accept", "deliver", "explore", "refactor", "specify", "speckit", "govern"):
        assert not (WORKFLOWS_DIR / retired).exists(), retired

    raw_text = (WORKFLOWS_DIR / "sdd" / "workflow.yml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)
    assert data["workflow"]["id"] == "sdd"
    assert data["workflow"]["entry_input"] == "goal"
    assert data["workflow"]["entry_skill"] == "sdd-workflow"
    assert list(data["inputs"].keys()) == ["goal"]
    assert validate_workflow(WorkflowDefinition.from_string(raw_text)) == []
    assert "workflow: speckit" not in raw_text
    assert "DIRECT_FIX" not in raw_text


def test_bundled_workflow_is_integration_and_shell_neutral() -> None:
    data = yaml.safe_load((WORKFLOWS_DIR / "sdd" / "workflow.yml").read_text(encoding="utf-8"))
    assert "integrations" not in (data.get("requires") or {})
    assert "integration" not in data["inputs"]

    def _walk(steps):
        for step in steps:
            yield step
            for key in ("steps", "then", "else"):
                if isinstance(step.get(key), list):
                    yield from _walk(step[key])
            for branch in (step.get("cases") or {}).values():
                yield from _walk(branch or [])

    for step in _walk(data["steps"]):
        assert "integration" not in step, step["id"]
        assert step.get("type") != "shell", step["id"]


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
    guides_dir = COMMANDS_DIR / "implement" / "guides"
    assert sorted(p.stem for p in guides_dir.glob("*.md")) == [
        "bugfix",
        "demo",
        "feature",
        "refactor",
        "research",
    ]
    for guide in sorted(guides_dir.glob("*.md")):
        lowered = guide.read_text(encoding="utf-8").lower()
        for token in forbidden:
            assert token.lower() not in lowered, (f"implement/guides/{guide.name}", token)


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
            "common", "check_prerequisites", "cleanup_check", "contract_check", "create_new_feature",
            "data_contracts", "refactor_package", "research_evidence", "resolve_template", "setup_tasks"
        )
    }
