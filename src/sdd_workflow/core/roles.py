"""Authoritative Core registry for logical Roles, Commands, Modes, and Guides."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .._assets import _locate_core_pack, _repo_root
from ..file_helper import FileHelper

ROLES_CONTRACT_FILE = "roles.json"
REQUIRED_ROLES = (
    "sdd-analyst",
    "sdd-architect",
    "sdd-planner",
    "sdd-implementer",
    "sdd-qa",
)
FORBIDDEN_ROLE_NAMES = frozenset({"sdd-tasks", "sdd-triage", "sdd-implement", "sdd-cleanup"})
_DOMAIN_OUTCOME_RE = re.compile(r"^(?!(?:CALL|INVOKE|GOTO|RUN)_)[A-Z][A-Z0-9_]*$")


@dataclass(frozen=True)
class ModeSpec:
    """Controlled execution mode for a Command module."""

    name: str
    description: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    outcomes: tuple[str, ...] = ()
    requires_human_decision: str | None = None
    requires_non_empty_assignment: bool = False


@dataclass(frozen=True)
class CommandSpec:
    """Authoritative metadata for one built-in Command module."""

    operation: str
    name: str
    role: str
    command_path: str
    default_mode: str
    modes: dict[str, ModeSpec]
    guides: dict[str, str]
    explicit_only: bool = False


@dataclass(frozen=True)
class RoleSpec:
    """Authoritative metadata for one Harness-neutral Core Role."""

    role_id: str
    display_name: str
    title: str
    summary: str
    model_tier: str
    reasoning_effort: str
    isolation: str
    explicit_only: bool
    commands: tuple[str, ...]
    ceiling_reads: tuple[str, ...]
    ceiling_writes: tuple[str, ...]
    boundaries: tuple[str, ...]
    verification: str = ""
    deliverable: str = ""


@dataclass(frozen=True)
class RoleRegistry:
    """Validated view of ``contracts/roles.json``."""

    schema_version: str
    retired_vertical_skills: frozenset[str]
    roles: dict[str, RoleSpec]
    commands: dict[str, CommandSpec]
    retired_commands: frozenset[str] = frozenset()
    actors: dict[str, object] = None  # type: ignore[assignment]
    asset_categories: dict[str, object] = None  # type: ignore[assignment]
    isolation_rules: dict[str, object] = None  # type: ignore[assignment]
    field_ownership: dict[str, object] = None  # type: ignore[assignment]

    def role_for_operation(self, operation: str) -> str | None:
        spec = self.commands.get(operation)
        return spec.role if spec is not None else None

    def validate_operation_and_mode(
        self, operation: str, mode: str | None = None
    ) -> tuple[str, str | None]:
        """Resolve ``(role_id, effective_mode)`` for a built-in operation."""
        spec = self.commands.get(operation)
        if spec is None:
            raise ValueError(
                f"Unknown SDD operation {operation!r}; expected one of: "
                + ", ".join(sorted(self.commands))
            )
        if mode is None:
            return spec.role, spec.default_mode
        if not isinstance(mode, str) or mode not in spec.modes:
            raise ValueError(
                f"Invalid mode {mode!r} for operation {operation!r}; expected one of: "
                + ", ".join(sorted(spec.modes))
            )
        return spec.role, mode


def _covered_by_ceiling(target: str, ceiling: tuple[str, ...]) -> bool:
    return any(target == entry or target.startswith(f"{entry}.") for entry in ceiling)


def _locate_contracts_dir(contracts_dir: Path | None = None) -> Path:
    if contracts_dir is not None:
        return contracts_dir
    core_pack = _locate_core_pack()
    if core_pack is not None:
        with FileHelper(core_pack) as pack_files:
            if pack_files.directory_exists("contracts"):
                return core_pack / "contracts"
    return _repo_root() / "contracts"


def load_role_registry(contracts_dir: Path | None = None) -> RoleRegistry:
    """Load and strictly validate ``contracts/roles.json``."""
    directory = _locate_contracts_dir(contracts_dir)
    with FileHelper(directory) as files:
        raw_text = files.read_text(ROLES_CONTRACT_FILE)
    return parse_role_registry(raw_text)


@lru_cache(maxsize=16)
def parse_role_registry(raw_text: str) -> RoleRegistry:
    raw = json.loads(raw_text)
    if not isinstance(raw, dict):
        raise ValueError("contracts/roles.json must be a JSON object")

    schema_version = str(raw.get("schema_version") or "")
    if not schema_version:
        raise ValueError("contracts/roles.json is missing 'schema_version'")

    raw_retired = raw.get("retired_vertical_skills", [])
    if not isinstance(raw_retired, list) or not all(
        isinstance(item, str) and item.strip() for item in raw_retired
    ):
        raise ValueError("contracts/roles.json 'retired_vertical_skills' must be a list of strings")
    retired = frozenset(raw_retired)

    raw_roles = raw.get("roles")
    raw_commands = raw.get("commands")
    if not isinstance(raw_roles, dict) or not raw_roles:
        raise ValueError("contracts/roles.json must define a non-empty 'roles' mapping")
    if not isinstance(raw_commands, dict) or not raw_commands:
        raise ValueError("contracts/roles.json must define a non-empty 'commands' mapping")

    forbidden_found = sorted(FORBIDDEN_ROLE_NAMES.intersection(raw_roles))
    if forbidden_found:
        raise ValueError(f"Forbidden legacy Role name(s) in roles.json: {', '.join(forbidden_found)}")
    if set(raw_roles.keys()) != set(REQUIRED_ROLES):
        raise ValueError(
            f"roles.json must declare exactly the 5 logical Roles {list(REQUIRED_ROLES)}, "
            f"got {sorted(raw_roles.keys())}"
        )

    roles: dict[str, RoleSpec] = {}
    for role_id, entry in raw_roles.items():
        if not isinstance(entry, dict):
            raise ValueError(f"Role {role_id!r} must be a mapping")
        tier = entry.get("model_tier")
        effort = entry.get("reasoning_effort")
        if tier not in ("flagship", "standard", "fast"):
            raise ValueError(f"Role {role_id!r} has missing or invalid model_tier")
        if effort not in ("low", "medium", "high", "xhigh"):
            raise ValueError(f"Role {role_id!r} has missing or invalid reasoning_effort")
        ceiling = entry.get("permission_ceiling") or {}
        if not isinstance(ceiling, dict):
            raise ValueError(f"Role {role_id!r} 'permission_ceiling' must be a mapping")
        reads = tuple(ceiling.get("reads") or ())
        writes = tuple(ceiling.get("writes") or ())
        cmds = tuple(entry.get("commands") or ())
        boundaries = tuple(entry.get("boundaries") or ())
        if not cmds:
            raise ValueError(f"Role {role_id!r} must own at least one Command")
        roles[role_id] = RoleSpec(
            role_id=role_id,
            model_tier=tier,
            reasoning_effort=effort,
            display_name=str(entry.get("display_name") or role_id),
            title=str(entry.get("title") or role_id),
            summary=str(entry.get("summary") or "").strip(),
            isolation=str(entry.get("isolation") or "standard"),
            explicit_only=bool(entry.get("explicit_only", False)),
            commands=cmds,
            ceiling_reads=reads,
            ceiling_writes=writes,
            boundaries=boundaries,
            verification=str(entry.get("verification") or "").strip(),
            deliverable=str(entry.get("deliverable") or "").strip(),
        )

    commands: dict[str, CommandSpec] = {}
    commands_by_role: dict[str, list[str]] = {role_id: [] for role_id in roles}
    for operation, entry in raw_commands.items():
        if not isinstance(entry, dict):
            raise ValueError(f"Command {operation!r} must be a mapping")
        role_id = entry.get("role")
        if role_id not in roles:
            raise ValueError(f"Command {operation!r} binds to unknown Role {role_id!r}")
        raw_modes = entry.get("modes")
        if not isinstance(raw_modes, dict) or not raw_modes:
            raise ValueError(f"Command {operation!r} must declare at least one mode")
        default_mode = entry.get("default_mode")
        if default_mode not in raw_modes:
            raise ValueError(
                f"Command {operation!r} default_mode {default_mode!r} is not in its modes"
            )
        role_spec = roles[role_id]
        modes: dict[str, ModeSpec] = {}
        for mode_name, mode_entry in raw_modes.items():
            if not isinstance(mode_entry, dict):
                raise ValueError(f"Command {operation!r} mode {mode_name!r} must be a mapping")
            m_reads = tuple(mode_entry.get("reads") or ())
            m_writes = tuple(mode_entry.get("writes") or ())
            raw_outcomes = mode_entry.get("outcomes")
            if raw_outcomes is None:
                raise ValueError(
                    f"Command {operation!r} mode {mode_name!r} must declare a non-empty 'outcomes' list"
                )
            if (
                not isinstance(raw_outcomes, list)
                or not raw_outcomes
                or not all(isinstance(o, str) and _DOMAIN_OUTCOME_RE.fullmatch(o) for o in raw_outcomes)
                or len(set(raw_outcomes)) != len(raw_outcomes)
            ):
                raise ValueError(
                    f"Command {operation!r} mode {mode_name!r} has invalid 'outcomes': {raw_outcomes!r}"
                )
            m_outcomes = tuple(raw_outcomes)
            for item in m_reads:
                if not _covered_by_ceiling(item, role_spec.ceiling_reads):
                    raise ValueError(
                        f"Command {operation!r} mode {mode_name!r} read {item!r} exceeds "
                        f"Role {role_id!r} permission ceiling"
                    )
            for item in m_writes:
                if not _covered_by_ceiling(item, role_spec.ceiling_writes):
                    raise ValueError(
                        f"Command {operation!r} mode {mode_name!r} write {item!r} exceeds "
                        f"Role {role_id!r} permission ceiling"
                    )
            modes[mode_name] = ModeSpec(
                name=mode_name,
                description=str(mode_entry.get("description") or "").strip(),
                reads=m_reads,
                writes=m_writes,
                outcomes=m_outcomes,
                requires_human_decision=mode_entry.get("requires_human_decision"),
                requires_non_empty_assignment=bool(
                    mode_entry.get("requires_non_empty_assignment", False)
                ),
            )
        guides = {
            str(k): str(v) for k, v in (entry.get("guides") or {}).items()
        }
        commands[operation] = CommandSpec(
            operation=operation,
            name=str(entry.get("name") or operation.removeprefix("sdd.")),
            role=role_id,
            command_path=str(entry.get("command_path") or f".sdd/commands/{operation.removeprefix('sdd.')}.md"),
            default_mode=default_mode,
            modes=modes,
            guides=guides,
            explicit_only=bool(entry.get("explicit_only", False)),
        )
        commands_by_role[role_id].append(operation)

    for role_id, role_spec in roles.items():
        if set(role_spec.commands) != set(commands_by_role[role_id]):
            raise ValueError(
                f"Role {role_id!r} command index {list(role_spec.commands)} does not match "
                f"commands bound to it {commands_by_role[role_id]}"
            )

    return RoleRegistry(
        schema_version=schema_version,
        retired_vertical_skills=retired,
        roles=roles,
        commands=commands,
        retired_commands=frozenset(raw.get("retired_commands") or ()),
        actors=dict(raw.get("actors") or {}),
        asset_categories=dict(raw.get("asset_categories") or {}),
        isolation_rules=dict(raw.get("isolation_rules") or {}),
        field_ownership=dict(raw.get("field_ownership") or {}),
    )


def render_role_markdown(
    role_id: str,
    registry: RoleRegistry,
    *,
    version: str | None = None,
) -> str:
    """Render one Harness-neutral Core Role definition (``.sdd/roles/<role>.md``)."""
    role = registry.roles[role_id]
    lines = [
        "---",
        f'name: "{role.role_id}"',
        f'display_name: "{role.display_name}"',
        f'title: "{role.title}"',
        f'model_tier: "{role.model_tier}"',
        f'reasoning_effort: "{role.reasoning_effort}"',
        f'isolation: "{role.isolation}"',
        f"explicit_only: {'true' if role.explicit_only else 'false'}",
        "commands:",
    ]
    for op in role.commands:
        lines.append(f'  - "{op}"')
    lines.extend(
        [
            "metadata:",
            '  source: "contracts/roles.json"',
        ]
    )
    if version:
        lines.append(f'  version: "{version}"')
    lines.extend(
        [
            "---",
            "",
            f"# {role.display_name} (`{role.role_id}`)",
            "",
            "## Goal",
            "",
            role.summary,
            "",
            "## What",
            "",
            *([role.deliverable, ""] if role.deliverable else []),
            "Use the active request, its authorized scope and ratified SYS/SUB/CMP constraints. "
            "Load only the matching Command and Guides for assigned task types. "
            "Use the project schemas for artifact shape and the versioned catalog for rule applicability.",
            "",
            (
                "Use precise English for engineering prose. Reuse canonical domain terms and define ambiguous terms once. "
                "State mandatory rules with MUST or MUST NOT, naming the actor, condition, action and observable result. "
                "Never invent thresholds. Preserve original quotes, localized product strings, accessible names, identifiers, paths, logs and raw evidence exactly."
            ),
            "",
            "### Engineering Principle",
            "",
            "Use code for deterministic computation and rule-based verification.",
            "Use agent reasoning to interpret evidence, assess its sufficiency",
            "and explain uncertainty.",
            "",
            "### Evidence",
            "",
            "Evidence is an immutable snapshot of an action and its outcome.",
            "",
            "Ground implementation claims in the effective source code, configuration,",
            "dependencies and execution paths for the version in question. Use observed",
            "results to establish what happened during a run. Treat documentation,",
            "comments and assertions as leads to verify.",
            "",
            "Preserve historical evidence. Reuse it for a current claim only when",
            "the relevant conditions still hold. Identify any gaps in the evidence.",
            "",
            "### Operation Index",
            "",
            "| Operation | Command Module | Modes | Explicit Only | On-Demand Guides |",
            "|---|---|---|---|---|",
        ]
    )
    for op in role.commands:
        cmd = registry.commands[op]
        modes_str = ", ".join(f"`{m}`" for m in cmd.modes)
        explicit_str = "yes" if cmd.explicit_only else "no"
        if cmd.guides:
            guides_str = ", ".join(f"{k}: `{v}`" for k, v in cmd.guides.items())
        else:
            guides_str = "—"
        lines.append(
            f"| `{cmd.operation}` | `{cmd.command_path}` | {modes_str} | {explicit_str} | {guides_str} |"
        )

    lines.extend(
        [
            "",
            "## What NOT",
            "",
            f"- **Isolation**: `{role.isolation}`",
            "- Respect the field and mode permissions in `.sdd/contracts/roles.json`. "
            "Leave dispatch and workflow transitions to the Harness and Engine.",
        ]
    )
    for boundary in role.boundaries:
        lines.append(f"- {boundary}")
    lines.extend(
        [
            "",
            "## How to Verify",
            "",
            role.verification or "Cite verifiable repository or execution evidence for each claim.",
            "",
            "Return the factual `outcome` for the active mode with evidence and unresolved gaps.",
            "",
        ]
    )
    return "\n".join(lines)


def render_command_role_table(registry: RoleRegistry) -> str:
    """Render the deterministic Command -> Role table for ``sdd-workflow``."""
    lines = [
        "| Operation | Role | Command Module | Modes |",
        "|---|---|---|---|",
    ]
    for op, cmd in registry.commands.items():
        modes = ", ".join(f"`{m}`" for m in cmd.modes)
        lines.append(
            f"| `{op}` | `{cmd.role}` | `{cmd.command_path}` | {modes} |"
        )
    return "\n".join(lines)


def render_role_summary_bullets(registry: RoleRegistry) -> str:
    """Render the concise 5-Role / 8-Command / Mode bullet list for ``AGENTS.md``."""
    lines: list[str] = []
    for role_id, role in registry.roles.items():
        cmd_parts: list[str] = []
        for op in role.commands:
            cmd = registry.commands[op]
            modes = " / ".join(f"`{m}`" for m in cmd.modes)
            tags: list[str] = []
            if cmd.explicit_only:
                tags.append("explicit-only")
            if modes:
                tags.append(modes)
            suffix = f" ({', '.join(tags)})" if tags else ""
            if cmd.guides:
                suffix += " (loads only matching `.sdd/commands/implement/guides/<type>.md` on demand)"
            cmd_parts.append(f"`{op}`{suffix}")
        qualifiers: list[str] = [role.display_name]
        if role.isolation in ("isolated_from_build_roles", "isolated_from_analyst_and_implementer"):
            qualifiers.append("context-isolated from build roles")
        elif role.explicit_only:
            qualifiers.append("explicit-only")
        lines.append(
            f"  - `{role_id}` ({', '.join(qualifiers)}): "
            + ", ".join(cmd_parts)
            + f" — {role.summary}"
        )
    return "\n".join(lines)
