"""Project-level Harness native Role adapter and retirement helper for sdd-init.

Lives exclusively inside ``skills/sdd-init/`` (never in Core) so Core stays
100% Harness-neutral. Reads the project's ``.sdd/contracts/roles.json`` and
renders thin native Role configurations containing identity, boundaries, and
operation indices pointing to ``.sdd/roles/<role>.md`` and
``.sdd/commands/<cmd>.md`` (never pasting full Command bodies).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import stat
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from sdd_workflow.core.roles import (
    FORBIDDEN_ROLE_NAMES,
    RoleRegistry,
    RoleSpec,
    load_role_registry,
)
from sdd_workflow.file_helper import FileHelper, FileHelperError, SymlinkDeniedError

HARNESS_ROLE_DIRS: dict[str, tuple[str, str]] = {
    "codex": (".codex/agents", ".toml"),
    "agy": (".agents/agents", ".md"),
    "codebuddy": (".codebuddy/agents", ".md"),
    "copilot": (".github/agents", ".md"),
}

HARNESS_SKILL_DIRS: dict[str, tuple[str, ...]] = {
    "codex": (".codex/skills", ".agents/skills"),
    "agy": (".agents/skills",),
    "codebuddy": (".codebuddy/skills",),
    "copilot": (".github/skills", ".agents/skills"),
}

AGY_MODEL_TIERS: tuple[str, ...] = ("inherit", "pro", "flash", "flash_lite")

MANIFEST_PATH = ".sdd/harness-roles.manifest.json"
LEGACY_MANIFEST_PATH = ".sdd/connection/harness-roles.manifest.json"
CORE_ENTRY_SKILL_PATH = ".sdd/skills/sdd-workflow/SKILL.md"
_STALE_PROTOCOL_MARKER = "invoke the named Skill"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _rel_posix(files: FileHelper, path: Path) -> str:
    if path.is_absolute():
        return path.relative_to(files.canonical_root).as_posix()
    return path.as_posix()


def _is_safe_rel_path(raw: str) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    p = Path(raw)
    return not p.is_absolute() and ".." not in p.parts


def _toml_quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False).replace("\u007f", "\\u007f")


def _toml_multiline(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    return f'"""\n{escaped}\n"""'


def _yaml_quote(value: str) -> str:
    return yaml.safe_dump(value, default_style='"', allow_unicode=True, width=4096).strip()


def _role_instruction_body(role: RoleSpec, registry: RoleRegistry) -> str:
    """Thin role instruction body: identity, boundaries, and operation index only."""
    has_guides = any(bool(registry.commands[op].guides) for op in role.commands)
    lines = [
        f"You are the SDD native Role `{role.role_id}` ({role.display_name} — {role.title}).",
        "",
        f"Core Role definition: `.sdd/roles/{role.role_id}.md`",
        "Repository governance entrypoint: `AGENTS.md` and `.sdd/memory/constitution.md`",
        "",
        "## Responsibilities",
        role.summary,
        "",
        "## Operation Index (Load Only Requested Command On Demand)",
    ]
    for op in role.commands:
        cmd = registry.commands[op]
        modes = ", ".join(cmd.modes.keys())
        line = f"- `{op}` (modes: {modes}) -> `{cmd.command_path}`"
        if cmd.guides:
            guides = ", ".join(f"{k}=`{v}`" for k, v in cmd.guides.items())
            line += f" | on-demand guides: {guides}"
        lines.append(line)
    load_rule = (
        "- Load ONLY the requested Command module and, for `sdd.implement`, ONLY the Guide(s) matching explicitly assigned Task Types."
        if has_guides
        else "- Load ONLY the requested Command module on demand."
    )
    lines.extend(
        [
            "",
            "## Strict Boundaries",
            f"- Isolation: `{role.isolation}`.",
            load_rule,
            "- Effective permissions are the intersection of this Role ceiling, active Command+Mode scope, verified authorization, request scope, and Harness permissions.",
            "- Never touch or read `.sdd/memory/domain.md` outside explicit `sdd.align`.",
            "- Never invoke other Roles, start/advance workflows, or emit routing keys.",
        ]
    )
    for boundary in role.boundaries:
        lines.append(f"- {boundary}")
    return "\n".join(lines)


def render_native_role(
    harness: str,
    role: RoleSpec,
    registry: RoleRegistry,
    *,
    model: str | None = None,
    effort: str | None = None,
) -> tuple[str, bytes]:
    """Render one Harness-native Role config file (project-relative path, UTF-8 bytes)."""
    if harness not in HARNESS_ROLE_DIRS:
        raise ValueError(
            f"Unsupported harness {harness!r}; expected one of: {', '.join(sorted(HARNESS_ROLE_DIRS))}"
        )
    if role.role_id in FORBIDDEN_ROLE_NAMES:
        raise ValueError(f"Forbidden legacy Role name: {role.role_id!r}")
    base_dir, ext = HARNESS_ROLE_DIRS[harness]
    rel_path = f"{base_dir}/{role.role_id}{ext}"
    body = _role_instruction_body(role, registry)

    if harness == "codex":
        lines = [
            f"name = {_toml_quote(role.role_id)}",
            f"description = {_toml_quote(role.summary)}",
        ]
        if model:
            lines.append(f"model = {_toml_quote(model)}")
        if effort:
            lines.append(f"model_reasoning_effort = {_toml_quote(effort)}")
        lines.append(f"developer_instructions = {_toml_multiline(body)}")
        content = "\n".join(lines) + "\n"
        return rel_path, content.encode("utf-8")

    # Markdown-based native agent files (AGY, CodeBuddy, GitHub Copilot CLI)
    fm_lines = [
        f"name: {_yaml_quote(role.role_id)}",
        f"description: {_yaml_quote(role.summary)}",
    ]
    if harness == "agy":
        # AGY custom agent frontmatter accepts coarse model tiers only (raw model IDs
        # cause AGY CLI to silently ignore the agent file) and NEVER fabricates effort fields.
        if model:
            if model not in AGY_MODEL_TIERS:
                raise ValueError(
                    f"Unsupported AGY model tier {model!r}; expected one of: {', '.join(AGY_MODEL_TIERS)}"
                )
            fm_lines.append(f"model: {_yaml_quote(model)}")
    elif harness == "codebuddy":
        if model:
            fm_lines.append(f"model: {_yaml_quote(model)}")
        if effort:
            fm_lines.append(f"effort: {_yaml_quote(effort)}")
    elif harness == "copilot":
        if model:
            fm_lines.append(f"model: {_yaml_quote(model)}")
        if effort:
            fm_lines.append(f"reasoning-effort: {_yaml_quote(effort)}")
        # Official GitHub Copilot CLI custom agent keys (`infer: true` is retired).
        fm_lines.append("include-custom-instructions: true")
        fm_lines.append("user-invocable: true")

    content = "---\n" + "\n".join(fm_lines) + "\n---\n\n" + body + "\n"
    return rel_path, content.encode("utf-8")


def _load_manifest(files: FileHelper) -> dict[str, Any]:
    raw_text: str | None = None
    for candidate in (MANIFEST_PATH, LEGACY_MANIFEST_PATH):
        try:
            raw_text = files.read_text(candidate)
            break
        except (FileNotFoundError, FileHelperError):
            continue
    if raw_text is None:
        return {"schema": 1, "harnesses": {}}
    try:
        data = json.loads(raw_text)
    except ValueError:
        return {"schema": 1, "harnesses": {}}
    if not isinstance(data, dict) or not isinstance(data.get("harnesses"), dict):
        return {"schema": 1, "harnesses": {}}
    sanitized_harnesses: dict[str, Any] = {}
    for h_name, h_data in data["harnesses"].items():
        if not isinstance(h_name, str) or not isinstance(h_data, dict):
            continue
        raw_files = h_data.get("files") if isinstance(h_data.get("files"), dict) else {}
        safe_files = {
            k: v
            for k, v in raw_files.items()
            if _is_safe_rel_path(k) and isinstance(v, str)
        }
        raw_retired = (
            h_data.get("retired_skill_hashes")
            if isinstance(h_data.get("retired_skill_hashes"), dict)
            else {}
        )
        safe_retired = {
            k: v
            for k, v in raw_retired.items()
            if _is_safe_rel_path(k) and isinstance(v, str)
        }
        entry: dict[str, Any] = {"files": safe_files}
        if safe_retired:
            entry["retired_skill_hashes"] = safe_retired
        sanitized_harnesses[h_name] = entry
    return {"schema": 1, "harnesses": sanitized_harnesses}


def _save_manifest(files: FileHelper, data: dict[str, Any]) -> None:
    files.mkdir(Path(MANIFEST_PATH).parent, parents=True, exist_ok=True)
    files.write_text(MANIFEST_PATH, json.dumps(data, indent=2, sort_keys=True) + "\n")


def _load_core_manifest_data(files: FileHelper) -> tuple[dict[str, str], dict[str, str], dict[str, list[str]]]:
    try:
        cm = json.loads(files.read_text(".sdd/core.manifest.json"))
    except (FileNotFoundError, ValueError, FileHelperError):
        return {}, {}, {}
    if not isinstance(cm, dict):
        return {}, {}, {}
    cur_files = cm.get("files") if isinstance(cm.get("files"), dict) else {}
    retired = cm.get("retired_hashes") if isinstance(cm.get("retired_hashes"), dict) else {}
    previous = cm.get("previous_hashes") if isinstance(cm.get("previous_hashes"), dict) else {}
    return (
        {k: v for k, v in cur_files.items() if isinstance(k, str) and isinstance(v, str)},
        {k: v for k, v in retired.items() if isinstance(k, str) and isinstance(v, str)},
        {
            k: [item for item in v if isinstance(item, str)]
            for k, v in previous.items()
            if isinstance(k, str) and isinstance(v, list)
        },
    )


def _target_skill_dirs(
    harness: str,
    *,
    skill_dir: str | None = None,
    skill_dirs: Sequence[str] | None = None,
) -> list[str]:
    ordered: list[str] = []
    if skill_dirs:
        ordered.extend(skill_dirs)
    elif skill_dir:
        ordered.append(skill_dir)
    else:
        ordered.extend(HARNESS_SKILL_DIRS[harness])
    deduped: list[str] = []
    for item in ordered:
        norm = Path(item).as_posix()
        if norm not in deduped:
            deduped.append(norm)
    return deduped


def _known_hashes_for_retired_file(
    rel_inside_skill: str,
    retired_name: str,
    *,
    core_files: dict[str, str],
    core_retired: dict[str, str],
    harness_retired: dict[str, str],
    target_rel: str,
) -> set[str]:
    known: set[str] = set()
    sdd_key = f".sdd/skills/{retired_name}/{rel_inside_skill}"
    for mapping in (core_files, core_retired, harness_retired):
        val = mapping.get(sdd_key)
        if val:
            known.add(val)
    if target_rel in harness_retired:
        known.add(harness_retired[target_rel])
    return known


def _unlink_symlink_safely(project_root: Path, rel_path: str) -> None:
    """Unlink a leaf symlink without following it using a scoped FileHelper."""
    with FileHelper(project_root, allow_symlinks=True) as sym_files:
        sym_files.delete(rel_path, directory=False)


def _retire_legacy_harness_skills(
    project_root: Path,
    files: FileHelper,
    harness: str,
    registry: RoleRegistry,
    *,
    target_dirs: Sequence[str],
    core_files: dict[str, str],
    core_retired: dict[str, str],
    harness_retired: dict[str, str],
    force: bool = False,
) -> tuple[list[str], list[str], dict[str, str]]:
    """Retire strictly hash-verified unmodified Harness-side copies of retired vertical Skills."""
    removed: list[str] = []
    conflicts: list[str] = []
    recorded_hashes = dict(harness_retired)

    for raw_dir in target_dirs:
        base = Path(raw_dir)
        if not files.directory_exists(base):
            continue
        for retired_name in sorted(registry.retired_vertical_skills):
            entry = base / retired_name
            entry_rel = entry.as_posix()
            try:
                st = files.stat(entry)
            except FileNotFoundError:
                continue
            except SymlinkDeniedError:
                if force:
                    _unlink_symlink_safely(project_root, entry_rel)
                    removed.append(entry_rel)
                else:
                    conflicts.append(entry_rel)
                continue
            except (FileHelperError, NotADirectoryError):
                conflicts.append(entry_rel)
                continue

            if stat.S_ISLNK(st.st_mode):
                if force:
                    _unlink_symlink_safely(project_root, entry_rel)
                    removed.append(entry_rel)
                else:
                    conflicts.append(entry_rel)
                continue

            if stat.S_ISREG(st.st_mode):
                conflicts.append(entry_rel)
                continue

            if not stat.S_ISDIR(st.st_mode):
                continue

            # Walk every entry inside the retired skill directory first before deleting anything.
            stack: list[Path] = [entry]
            dirs: list[Path] = []
            file_entries: list[tuple[str, str]] = []
            symlink_entries: list[str] = []
            has_conflict = False
            while stack:
                cur = stack.pop()
                dirs.append(cur)
                try:
                    children = list(files.iterdir(cur))
                except SymlinkDeniedError:
                    symlink_entries.append(_rel_posix(files, cur))
                    has_conflict = True
                    continue
                except (FileHelperError, OSError):
                    has_conflict = True
                    continue
                for child in children:
                    child_rel = _rel_posix(files, child)
                    try:
                        cst = files.stat(child)
                    except SymlinkDeniedError:
                        symlink_entries.append(child_rel)
                        if not force:
                            has_conflict = True
                        continue
                    except (FileHelperError, OSError):
                        has_conflict = True
                        continue
                    if stat.S_ISLNK(cst.st_mode):
                        symlink_entries.append(child_rel)
                        if not force:
                            has_conflict = True
                    elif stat.S_ISDIR(cst.st_mode):
                        stack.append(Path(child_rel))
                    elif stat.S_ISREG(cst.st_mode):
                        try:
                            raw = files.read_bytes(child_rel)
                        except (FileHelperError, OSError):
                            has_conflict = True
                            continue
                        digest = _sha256(raw)
                        rel_inside = Path(child_rel).relative_to(entry).as_posix()
                        known = _known_hashes_for_retired_file(
                            rel_inside,
                            retired_name,
                            core_files=core_files,
                            core_retired=core_retired,
                            harness_retired=harness_retired,
                            target_rel=child_rel,
                        )
                        if not force and digest not in known:
                            conflicts.append(child_rel)
                            has_conflict = True
                        else:
                            file_entries.append((child_rel, digest))
                    else:
                        has_conflict = True

            if has_conflict and not force:
                if entry_rel not in conflicts and not any(
                    c.startswith(entry_rel + "/") for c in conflicts
                ):
                    conflicts.append(entry_rel)
                conflicts.extend(symlink_entries)
                continue

            if not file_entries and not symlink_entries and not force:
                conflicts.append(entry_rel)
                continue

            for sym_rel in symlink_entries:
                _unlink_symlink_safely(project_root, sym_rel)
                removed.append(sym_rel)
            for child_rel, digest in file_entries:
                files.delete(child_rel, directory=False)
                removed.append(child_rel)
                recorded_hashes[child_rel] = digest
            for directory in reversed(dirs):
                try:
                    files.delete(_rel_posix(files, directory), directory=True)
                except (OSError, FileHelperError):
                    pass

    return sorted(set(removed)), sorted(set(conflicts)), recorded_hashes


def _sync_entry_skill_copies(
    files: FileHelper,
    *,
    target_dirs: Sequence[str],
    prior_files: dict[str, str],
    new_tracked: dict[str, str],
    core_previous: dict[str, list[str]],
    force: bool,
) -> tuple[list[str], list[str], list[str]]:
    """Keep existing Harness copies of sdd-workflow/SKILL.md synchronized with Core."""
    written: list[str] = []
    unchanged: list[str] = []
    conflicts: list[str] = []
    try:
        core_bytes = files.read_bytes(CORE_ENTRY_SKILL_PATH)
    except (FileNotFoundError, FileHelperError):
        return written, unchanged, conflicts

    core_digest = _sha256(core_bytes)
    known_previous = set(core_previous.get(CORE_ENTRY_SKILL_PATH, ()))

    for raw_dir in target_dirs:
        copy_rel = f"{Path(raw_dir).as_posix()}/sdd-workflow/SKILL.md"
        try:
            st = files.stat(copy_rel)
        except FileNotFoundError:
            continue
        except SymlinkDeniedError:
            conflicts.append(copy_rel)
            continue
        except (FileHelperError, NotADirectoryError):
            conflicts.append(copy_rel)
            continue
        if not stat.S_ISREG(st.st_mode):
            conflicts.append(copy_rel)
            continue
        existing = files.read_bytes(copy_rel)
        cur_digest = _sha256(existing)
        if cur_digest == core_digest:
            unchanged.append(copy_rel)
            new_tracked[copy_rel] = core_digest
            continue
        prior_hash = prior_files.get(copy_rel)
        is_unmodified_core_copy = (
            cur_digest in known_previous
            or (prior_hash is not None and cur_digest == prior_hash)
        )
        if not force and not is_unmodified_core_copy:
            conflicts.append(copy_rel)
            if prior_hash is not None:
                new_tracked[copy_rel] = prior_hash
            continue
        files.mkdir(Path(copy_rel).parent, parents=True, exist_ok=True)
        files.write_bytes(copy_rel, core_bytes, respect_umask=True)
        written.append(copy_rel)
        new_tracked[copy_rel] = core_digest

    return written, unchanged, conflicts


def _parse_kv_overrides(items: Sequence[str] | None, flag_name: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in items or ():
        if "=" not in item:
            raise ValueError(f"Invalid {flag_name} value {item!r}; expected '<role>=<value>'.")
        k, v = item.split("=", 1)
        role_id, val = k.strip(), v.strip()
        if not role_id or not val:
            raise ValueError(f"Invalid {flag_name} value {item!r}; expected non-empty '<role>=<value>'.")
        parsed[role_id] = val
    return parsed


def apply_harness_roles(
    project_root: Path,
    harness: str,
    *,
    model: str | None = None,
    effort: str | None = None,
    role_models: dict[str, str] | None = None,
    role_efforts: dict[str, str] | None = None,
    skill_dir: str | None = None,
    skill_dirs: Sequence[str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Generate or refresh native Role files for *harness* idempotently."""
    warnings: list[str] = []
    if harness == "agy" and (effort or role_efforts):
        warnings.append(
            "AGY does not support reasoning effort configuration; ignoring --effort/--role-effort without fabricating unsupported frontmatter."
        )

    with FileHelper(project_root) as files:
        registry = load_role_registry(files.canonical_root / ".sdd" / "contracts")
        manifest = _load_manifest(files)
        prior_entry = manifest["harnesses"].get(harness) or {}
        prior_files: dict[str, str] = dict(prior_entry.get("files") or {})
        prior_retired: dict[str, str] = dict(prior_entry.get("retired_skill_hashes") or {})
        core_files, core_retired, core_previous = _load_core_manifest_data(files)
        target_dirs = _target_skill_dirs(harness, skill_dir=skill_dir, skill_dirs=skill_dirs)

        written: list[str] = []
        unchanged: list[str] = []
        conflicts: list[str] = []
        new_tracked: dict[str, str] = {}
        role_ids = list(registry.roles.keys())

        for role_id in role_ids:
            role = registry.roles[role_id]
            eff_model = (role_models or {}).get(role_id, model)
            eff_effort = (role_efforts or {}).get(role_id, effort)
            rel_path, content = render_native_role(
                harness, role, registry, model=eff_model, effort=eff_effort
            )
            digest = _sha256(content)
            try:
                existing = files.read_bytes(rel_path)
            except FileNotFoundError:
                existing = None
            except SymlinkDeniedError:
                conflicts.append(rel_path)
                continue
            if existing is not None:
                cur_digest = _sha256(existing)
                if cur_digest == digest:
                    unchanged.append(rel_path)
                    new_tracked[rel_path] = digest
                    continue
                if not force and prior_files.get(rel_path) != cur_digest:
                    conflicts.append(rel_path)
                    if rel_path in prior_files:
                        new_tracked[rel_path] = prior_files[rel_path]
                    continue
            files.mkdir(Path(rel_path).parent, parents=True, exist_ok=True)
            files.write_bytes(rel_path, content, respect_umask=True)
            written.append(rel_path)
            new_tracked[rel_path] = digest

        # Sync existing Harness copies of sdd-workflow/SKILL.md against Core.
        sync_written, sync_unchanged, sync_conflicts = _sync_entry_skill_copies(
            files,
            target_dirs=target_dirs,
            prior_files=prior_files,
            new_tracked=new_tracked,
            core_previous=core_previous,
            force=force,
        )
        written.extend(sync_written)
        unchanged.extend(sync_unchanged)
        conflicts.extend(sync_conflicts)

        # Remove stale managed legacy role files listed in FORBIDDEN_ROLE_NAMES
        stale_removed: list[str] = []
        for old_rel, old_hash in sorted(prior_files.items()):
            if old_rel in new_tracked:
                continue
            if not _is_safe_rel_path(old_rel):
                continue
            try:
                cur_bytes = files.read_bytes(old_rel)
            except FileNotFoundError:
                continue
            except SymlinkDeniedError:
                conflicts.append(old_rel)
                continue
            if force or _sha256(cur_bytes) == old_hash:
                files.delete(old_rel, directory=False)
                stale_removed.append(old_rel)
            else:
                conflicts.append(old_rel)

        # Also clean up or surface any leftover forbidden legacy role config in base_dir
        base_dir, ext = HARNESS_ROLE_DIRS[harness]
        for forbidden in sorted(FORBIDDEN_ROLE_NAMES):
            forbidden_rel = f"{base_dir}/{forbidden}{ext}"
            if forbidden_rel in stale_removed or forbidden_rel in conflicts:
                continue
            try:
                files.stat(forbidden_rel)
            except FileNotFoundError:
                continue
            except SymlinkDeniedError:
                if force:
                    _unlink_symlink_safely(files.canonical_root, forbidden_rel)
                    stale_removed.append(forbidden_rel)
                else:
                    conflicts.append(forbidden_rel)
                continue
            except (FileHelperError, NotADirectoryError):
                conflicts.append(forbidden_rel)
                continue
            if force:
                files.delete(forbidden_rel, directory=False)
                stale_removed.append(forbidden_rel)
            else:
                conflicts.append(forbidden_rel)

        retired_removed, retired_conflicts, updated_retired_hashes = _retire_legacy_harness_skills(
            files.canonical_root,
            files,
            harness,
            registry,
            target_dirs=target_dirs,
            core_files=core_files,
            core_retired=core_retired,
            harness_retired=prior_retired,
            force=force,
        )
        conflicts.extend(retired_conflicts)

        # Surface any leftover retired skills preserved in .sdd/skills/
        if files.directory_exists(".sdd/skills"):
            for entry in sorted(files.iterdir(".sdd/skills"), key=lambda p: p.name):
                if entry.name != "sdd-workflow":
                    conflicts.append(f".sdd/skills/{entry.name}")

        manifest_entry: dict[str, Any] = {"files": new_tracked}
        if updated_retired_hashes:
            manifest_entry["retired_skill_hashes"] = dict(sorted(updated_retired_hashes.items()))
        manifest["harnesses"][harness] = manifest_entry
        _save_manifest(files, manifest)

        payload: dict[str, Any] = {
            "ok": not conflicts,
            "harness": harness,
            "roles": role_ids,
            "written": sorted(set(written)),
            "unchanged": sorted(set(unchanged)),
            "stale_removed": sorted(set(stale_removed)),
            "retired_skills_removed": retired_removed,
            "conflicts": sorted(set(conflicts)),
        }
        if warnings:
            payload["warnings"] = warnings
        return payload


def check_harness_roles(
    project_root: Path,
    harness: str,
    *,
    skill_dir: str | None = None,
    skill_dirs: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Verify native Role configs, operation indices, sdd-workflow sync, and retired Skill cleanup."""
    errors: list[str] = []
    checked_roles: list[str] = []
    with FileHelper(project_root) as files:
        registry = load_role_registry(files.canonical_root / ".sdd" / "contracts")
        base_dir, ext = HARNESS_ROLE_DIRS[harness]
        target_dirs = _target_skill_dirs(harness, skill_dir=skill_dir, skill_dirs=skill_dirs)

        for forbidden in sorted(FORBIDDEN_ROLE_NAMES):
            forbidden_path = f"{base_dir}/{forbidden}{ext}"
            try:
                files.stat(forbidden_path)
                errors.append(f"Forbidden legacy Role config exists: {forbidden_path}")
            except FileNotFoundError:
                pass
            except SymlinkDeniedError:
                errors.append(f"Forbidden legacy Role symlink exists: {forbidden_path}")

        for role_id in registry.roles:
            role = registry.roles[role_id]
            rel_path = f"{base_dir}/{role_id}{ext}"
            try:
                text = files.read_text(rel_path)
            except FileNotFoundError:
                errors.append(f"Missing native Role config: {rel_path}")
                continue
            except SymlinkDeniedError:
                errors.append(f"Native Role config must not be a symlink: {rel_path}")
                continue
            checked_roles.append(rel_path)
            for op in role.commands:
                cmd = registry.commands[op]
                if op not in text or cmd.command_path not in text:
                    errors.append(
                        f"Role config {rel_path} is missing operation index entry for {op} ({cmd.command_path})"
                    )
            norm_text = text.replace("\r\n", "\n")
            if harness == "agy":
                if "reasoning_effort" in norm_text or "reasoningEffort" in norm_text or "reasoning-effort" in norm_text:
                    errors.append(
                        f"AGY Role config {rel_path} must not fabricate unsupported reasoning effort fields"
                    )
                if norm_text.startswith("---\n"):
                    parts = norm_text.split("\n---\n", 1)
                    if len(parts) == 2:
                        try:
                            fm = yaml.safe_load(parts[0][4:]) or {}
                        except yaml.YAMLError:
                            fm = {}
                        fm_model = fm.get("model") if isinstance(fm, dict) else None
                        if fm_model is not None and fm_model not in AGY_MODEL_TIERS:
                            errors.append(
                                f"AGY Role config {rel_path} uses unsupported model value {fm_model!r}; expected one of: {', '.join(AGY_MODEL_TIERS)}"
                            )
            if harness == "copilot":
                if "include-custom-instructions: true" not in norm_text:
                    errors.append(
                        f"Copilot Role config {rel_path} must set 'include-custom-instructions: true'"
                    )
                if "\nreasoningEffort:" in norm_text:
                    errors.append(
                        f"Copilot Role config {rel_path} must use 'reasoning-effort:', not unsupported 'reasoningEffort:'"
                    )
                if "\ninfer:" in norm_text:
                    errors.append(
                        f"Copilot Role config {rel_path} must not use retired 'infer:' key"
                    )
            if "## Execution Steps" in text or "## Scope Guard" in text:
                errors.append(
                    f"Role config {rel_path} must reference Command modules by index, not paste Command bodies"
                )

        core_entry_bytes: bytes | None = None
        try:
            core_entry_bytes = files.read_bytes(CORE_ENTRY_SKILL_PATH)
        except (FileNotFoundError, FileHelperError):
            pass

        for raw_dir in target_dirs:
            s_dir = Path(raw_dir)
            if not files.directory_exists(s_dir):
                continue
            for retired in sorted(registry.retired_vertical_skills):
                candidate = s_dir / retired
                try:
                    files.stat(candidate)
                    errors.append(
                        f"Retired vertical Skill still present in Harness dir: {candidate.as_posix()}"
                    )
                except FileNotFoundError:
                    pass
                except SymlinkDeniedError:
                    errors.append(
                        f"Retired vertical Skill symlink still present in Harness dir: {candidate.as_posix()}"
                    )

            copy_rel = f"{s_dir.as_posix()}/sdd-workflow/SKILL.md"
            try:
                copy_bytes = files.read_bytes(copy_rel)
            except FileNotFoundError:
                pass
            except SymlinkDeniedError:
                errors.append(f"Harness sdd-workflow copy must not be a symlink: {copy_rel}")
            else:
                copy_text = copy_bytes.decode("utf-8", errors="replace")
                if _STALE_PROTOCOL_MARKER in copy_text:
                    errors.append(
                        f"Harness sdd-workflow copy uses stale protocol ({_STALE_PROTOCOL_MARKER!r}): {copy_rel}"
                    )
                elif core_entry_bytes is not None and _sha256(copy_bytes) != _sha256(core_entry_bytes):
                    errors.append(
                        f"Harness sdd-workflow copy is out of sync with {CORE_ENTRY_SKILL_PATH}: {copy_rel}"
                    )

        sdd_skills = Path(".sdd/skills")
        if files.directory_exists(sdd_skills):
            found = sorted(p.name for p in files.iterdir(sdd_skills))
            if found != ["sdd-workflow"]:
                errors.append(f".sdd/skills must contain strictly ['sdd-workflow'], found {found}")

    return {
        "ok": not errors,
        "harness": harness,
        "checked_roles": checked_roles,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)

    p_apply = sub.add_parser("apply", help="Generate/refresh native Harness Role configs.")
    p_apply.add_argument("--harness", required=True, choices=sorted(HARNESS_ROLE_DIRS))
    p_apply.add_argument("--model")
    p_apply.add_argument("--effort")
    p_apply.add_argument("--role-model", action="append", default=[], help="Per-role model override '<role>=<model>'")
    p_apply.add_argument("--role-effort", action="append", default=[], help="Per-role effort override '<role>=<effort>'")
    p_apply.add_argument("--skill-dir", action="append", default=[], help="Harness skill directory to scan (repeatable)")
    p_apply.add_argument("--force", action="store_true")

    p_check = sub.add_parser("check", help="Verify native Harness Role configs and retired Skill cleanup.")
    p_check.add_argument("--harness", required=True, choices=sorted(HARNESS_ROLE_DIRS))
    p_check.add_argument("--skill-dir", action="append", default=[], help="Harness skill directory to check (repeatable)")

    args = parser.parse_args(argv)
    if args.action == "apply":
        role_models = _parse_kv_overrides(args.role_model, "--role-model")
        role_efforts = _parse_kv_overrides(args.role_effort, "--role-effort")
        payload = apply_harness_roles(
            Path.cwd(),
            args.harness,
            model=args.model,
            effort=args.effort,
            role_models=role_models or None,
            role_efforts=role_efforts or None,
            skill_dirs=args.skill_dir or None,
            force=args.force,
        )
    else:
        payload = check_harness_roles(
            Path.cwd(),
            args.harness,
            skill_dirs=args.skill_dir or None,
        )
    print(json.dumps(payload, indent=2))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
