"""Deterministic, Harness-neutral rendering of Core Commands, Roles, and Workflow Skill.

Each ``templates/commands/<name>.md`` renders to ``.sdd/commands/<name>.md``
(with nested on-demand guides such as ``.sdd/commands/implement/guides/*.md``),
each native Role in ``contracts/roles.json`` renders to ``.sdd/roles/<role>.md``,
and the unified workflow ``workflows/sdd/workflow.yml`` renders to the sole
runtime project Skill ``.sdd/skills/sdd-workflow/SKILL.md``.

Rendering never depends on a Harness: command references resolve to stable
operation IDs (``speckit.<name>``), ``$ARGUMENTS`` stays the generic argument
placeholder, and Command modules never declare static cross-Command ``handoffs``.
"""

from __future__ import annotations

import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ..file_helper import FileHelper
from .roles import (
    RoleRegistry,
    load_role_registry,
    render_command_role_table,
    render_role_markdown,
)

SKILL_COMPATIBILITY = "Requires uv and a Spec Kit project with a .sdd/ directory"
SKILL_AUTHOR = "github-spec-kit"
ARG_PLACEHOLDER = "$ARGUMENTS"

_COMMAND_REF = re.compile(r"__SPECKIT_COMMAND_([A-Z][A-Z0-9_-]*)__")
_PROJECT_PATH = re.compile(
    r"""(?:(?<![.\w])(?P<parent>(?:\.\./){2,})|(?P<boundary>^|[\s`"'(\[{<=])(?P<rel>\.sdd/|(?:\.?/))?)(?P<target>scripts|memory|templates)/"""
)


@dataclass(frozen=True)
class RenderedSkill:
    """A rendered Skill: its name, ``SKILL.md`` text, and supporting files."""

    name: str
    content: str
    supporting_files: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class RenderedCommand:
    """A rendered Command module: stem name, operation ID, text, and guides."""

    name: str
    operation: str
    content: str
    supporting_files: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class RenderedRole:
    """A rendered Harness-neutral Core Role definition."""

    name: str
    content: str


def yaml_quote(value: Any) -> str:
    """Return *value* as a double-quoted YAML scalar on one line."""
    return yaml.safe_dump(
        str(value),
        default_style='"',
        allow_unicode=True,
        width=sys.maxsize,
    ).strip()


def operation_id(command: str) -> str:
    """Return the canonical operation ID for a command (``tasks`` -> ``speckit.tasks``)."""
    stem = command.removeprefix("speckit.").replace("_", "-").lower()
    return f"speckit.{stem}"


def resolve_command_refs(content: str) -> str:
    """Replace ``__SPECKIT_COMMAND_<NAME>__`` with canonical operation IDs (``speckit.<name>``)."""
    return _COMMAND_REF.sub(
        lambda m: "speckit." + m.group(1).lower().replace("_", "-"),
        content,
    )


def rewrite_project_paths(text: str) -> str:
    """Rewrite repository-relative asset paths to ``.sdd/`` paths."""

    def _replace(m: re.Match[str]) -> str:
        target = m.group("target")
        if m.group("parent"):
            return f".sdd/{target}/"
        if m.group("rel") == ".sdd/":
            return m.group(0)
        return f"{m.group('boundary')}.sdd/{target}/"

    return _PROJECT_PATH.sub(_replace, text)


def split_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    """Return ``(frontmatter, body)``; the body keeps text after the closing ``---``."""
    if not raw.startswith("---"):
        return {}, raw
    lines = raw.splitlines(keepends=True)
    close = next(
        (i for i in range(1, len(lines)) if lines[i].rstrip() == "---"),
        None,
    )
    if close is None:
        return {}, raw
    try:
        data = yaml.safe_load("".join(lines[1:close]))
    except yaml.YAMLError:
        data = None
    body = lines[close][3:] + "".join(lines[close + 1 :])
    return (data if isinstance(data, dict) else {}), body


def render_body(
    body: str,
    script_command: str = "",
) -> str:
    """Apply the neutral body transformations."""
    if script_command:
        body = body.replace("{SCRIPT}", script_command)
    body = body.replace("{ARGS}", ARG_PLACEHOLDER)
    body = rewrite_project_paths(body)
    return resolve_command_refs(body)


def render_frontmatter(
    name: str, description: str, source: str, version: str | None
) -> str:
    lines = [
        f"name: {yaml_quote(name)}",
        f"description: {yaml_quote(description)}",
        f"compatibility: {yaml_quote(SKILL_COMPATIBILITY)}",
        "metadata:",
        f"  author: {yaml_quote(SKILL_AUTHOR)}",
        f"  source: {yaml_quote(source)}",
    ]
    if version:
        lines.append(f"  version: {yaml_quote(version)}")
    return "\n".join(lines)


def render_command_frontmatter(
    operation: str,
    description: str,
    source: str,
    version: str | None,
    *,
    role: str | None = None,
    modes: tuple[str, ...] = (),
) -> str:
    lines = [
        f"operation: {yaml_quote(operation)}",
    ]
    if role:
        lines.append(f"role: {yaml_quote(role)}")
    if modes:
        lines.append("modes:")
        for mode_name in modes:
            lines.append(f"  - {yaml_quote(mode_name)}")
    lines.extend(
        [
            f"description: {yaml_quote(description)}",
            "metadata:",
            f"  author: {yaml_quote(SKILL_AUTHOR)}",
            f"  source: {yaml_quote(source)}",
        ]
    )
    if version:
        lines.append(f"  version: {yaml_quote(version)}")
    return "\n".join(lines)


def read_template_text(files: FileHelper, path: Path | str) -> str:
    """Read a UTF-8 template and normalize source line endings."""
    return files.read_text(path).replace("\r\n", "\n").replace("\r", "\n")


def _render_supporting_files(
    files: FileHelper, command: str,
) -> tuple[tuple[str, str], ...]:
    """Render nested ``*.md`` supporting files under ``commands/<command>/``."""
    if not files.directory_exists(command):
        return ()
    rendered: list[tuple[str, str]] = []
    pending: list[str] = [command]
    while pending:
        current = pending.pop(0)
        for entry in files.iterdir(current, select=lambda name: not name.startswith(".")):
            mode = files.stat(entry).st_mode
            rel_from_root = f"{current}/{entry.name}"
            if stat.S_ISDIR(mode):
                pending.append(rel_from_root)
                continue
            if not stat.S_ISREG(mode) or not entry.name.endswith(".md"):
                continue
            raw = read_template_text(files, rel_from_root)
            frontmatter, body = split_frontmatter(raw)
            if "handoffs" in frontmatter:
                raise ValueError(
                    f"{rel_from_root}: static 'handoffs' are disallowed in Command modules; "
                    "declare cross-Role orchestration in workflow definitions"
                )
            if "{SCRIPT}" in body:
                raise ValueError(
                    f"{rel_from_root}: {{SCRIPT}} is not supported in supporting Command guides"
                )
            rel_under_command = rel_from_root.removeprefix(f"{command}/")
            rendered.append((rel_under_command, render_body(body)))
    rendered.sort(key=lambda item: item[0])
    return tuple(rendered)


def _render_command(
    files: FileHelper,
    filename: str,
    version: str | None,
    role_registry: RoleRegistry | None = None,
) -> RenderedCommand:
    raw = read_template_text(files, filename)
    frontmatter, body = split_frontmatter(raw)
    if "handoffs" in frontmatter:
        raise ValueError(
            f"{filename}: static 'handoffs' are disallowed in Command modules; "
            "declare cross-Role orchestration in workflow definitions"
        )
    command = Path(filename).stem
    op = operation_id(command)
    script_command = ""
    if "{SCRIPT}" in body:
        script = frontmatter.get("script")
        if not isinstance(script, str) or not script.strip():
            raise ValueError(f"{filename}: {{SCRIPT}} requires a Python script in frontmatter")
        script_command = f'uv run --no-project --python ">=3.11" python -X utf8 {script.strip()}'
    rendered_body = render_body(body, script_command)
    description = str(frontmatter.get("description") or "").strip()
    if not description:
        description = f"Spec Kit: {command} command"
    role_id: str | None = None
    modes: tuple[str, ...] = ()
    if role_registry is not None and op in role_registry.commands:
        spec = role_registry.commands[op]
        role_id = spec.role
        modes = tuple(spec.modes.keys())
    header = render_command_frontmatter(
        op,
        description,
        f"templates/commands/{filename}",
        version,
        role=role_id,
        modes=modes,
    )
    supporting = _render_supporting_files(files, command)
    return RenderedCommand(
        name=command,
        operation=op,
        content=f"---\n{header}\n---\n{rendered_body}",
        supporting_files=supporting,
    )


def render_command(
    template: Path,
    *,
    version: str | None = None,
    role_registry: RoleRegistry | None = None,
) -> RenderedCommand:
    """Render one command template into a Harness-neutral Command module."""
    with FileHelper(template.parent) as files:
        return _render_command(files, template.name, version, role_registry=role_registry)


def render_commands(
    commands_dir: Path,
    *,
    version: str | None = None,
    role_registry: RoleRegistry | None = None,
) -> list[RenderedCommand]:
    """Render every ``*.md`` command template in *commands_dir*, sorted by name."""
    with FileHelper(commands_dir) as files:
        rendered = [
            _render_command(files, path.name, version, role_registry=role_registry)
            for path in files.iterdir(".", select=lambda name: Path(name).match("*.md"))
            if stat.S_ISREG(files.stat(path).st_mode)
        ]
    rendered.sort(key=lambda item: item.name)
    return rendered


def render_roles(
    contracts_dir: Path | None = None,
    *,
    version: str | None = None,
    role_registry: RoleRegistry | None = None,
) -> list[RenderedRole]:
    """Render every Core Role from ``contracts/roles.json`` in stable order."""
    registry = role_registry or load_role_registry(contracts_dir)
    return [
        RenderedRole(
            name=role_id,
            content=render_role_markdown(role_id, registry, version=version),
        )
        for role_id in sorted(registry.roles)
    ]


def render_workflow_entry(
    workflow_id: str,
    content: str,
    template: str,
    version: str | None,
    *,
    role_registry: RoleRegistry | None = None,
) -> RenderedSkill:
    """Derive the runtime workflow Skill from validated YAML metadata and ``roles.json``."""
    from ..workflows._storage import is_workflow_id
    from ..workflows.engine import WorkflowDefinition, validate_workflow

    definition = WorkflowDefinition.from_string(content)
    errors = validate_workflow(definition)
    if errors:
        raise ValueError(f"{workflow_id}: {' '.join(errors)}")
    if definition.id != workflow_id or not is_workflow_id(workflow_id):
        raise ValueError(f"Invalid or mismatched workflow ID: {workflow_id}")
    key = definition.data["workflow"].get("entry_input")
    if (not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", key)
            or key not in definition.inputs or definition.inputs[key].get("type") != "string"
            or definition.inputs[key].get("required") is not True):
        raise ValueError(f"{workflow_id}: entry_input must name a required string input")
    entry_skill = definition.data["workflow"].get("entry_skill")
    if workflow_id == "sdd":
        if key != "goal":
            raise ValueError("sdd: entry_input must be 'goal'")
        if entry_skill != "sdd-workflow":
            raise ValueError("sdd: entry_skill must be 'sdd-workflow'")
    if not isinstance(entry_skill, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", entry_skill):
        raise ValueError(f"{workflow_id}: entry_skill must be a lowercase Skill identifier")
    if entry_skill.startswith("sdd-wf-"):
        raise ValueError(f"{workflow_id}: retired entry Skill prefix 'sdd-wf-' is not allowed")
    registry = role_registry or load_role_registry()
    if entry_skill in registry.retired_vertical_skills:
        raise ValueError(f"{workflow_id}: retired vertical Skill name {entry_skill!r} is not allowed")
    name = entry_skill
    description = definition.description
    if len(name) > 64 or not isinstance(description, str) or not 1 <= len(description.strip()) <= 1024:
        raise ValueError(f"{workflow_id}: invalid Skill name or description")
    header = render_frontmatter(name, description, f"workflows/{workflow_id}/workflow.yml", version)
    mapping_table = render_command_role_table(registry)
    body = (
        template.replace("{{NAME}}", name)
        .replace("{{ID}}", workflow_id)
        .replace("{{INPUT}}", key)
        .replace("{{COMMAND_ROLE_TABLE}}", mapping_table)
    )
    return RenderedSkill(name, f"---\n{header}\n---\n\n{body}")
