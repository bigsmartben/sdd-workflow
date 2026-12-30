"""Frozen Core invariants for the Core Workflow-only restructuring.

See ``design/core-workflow-only.md`` (Freeze Boundary). These assertions must
hold before, during, and after every migration phase.
"""

from __future__ import annotations

from pathlib import Path


from sdd_workflow.core.render import render_commands, render_roles
from sdd_workflow.core.roles import FORBIDDEN_ROLE_NAMES, REQUIRED_ROLES, load_role_registry

from linter.rules.prompts.structure import find_vertical_skill_coupling_violations

REPO_ROOT = Path(__file__).resolve().parents[2]
COMMANDS_DIR = REPO_ROOT / "templates" / "commands"


def test_core_command_set_is_complete() -> None:
    registry = load_role_registry()
    assert set(registry.roles) == set(REQUIRED_ROLES)
    assert not (set(registry.roles) & set(FORBIDDEN_ROLE_NAMES))
    assert registry.role_for_operation("sdd.tasks") == "sdd-planner"
    roles = render_roles(version="1.0.0")
    assert [r.name for r in roles] == sorted(REQUIRED_ROLES)


def test_rendered_commands_are_independent() -> None:
    for rendered in render_commands(COMMANDS_DIR, version="1.0.0", role_registry=load_role_registry()):
        assert find_vertical_skill_coupling_violations(rendered.content) == [], rendered.name
        for rel, content in rendered.supporting_files:
            assert find_vertical_skill_coupling_violations(content) == [], f"{rendered.name}/{rel}"
