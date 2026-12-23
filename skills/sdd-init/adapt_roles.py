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
from pathlib import Path
from typing import Any

import yaml

from specify_cli.core.roles import (
    FORBIDDEN_ROLE_NAMES,
    REQUIRED_ROLES,
    RoleRegistry,
    RoleSpec,
    load_role_registry,
)
from specify_cli.file_helper import FileHelper, FileHelperError

HARNESS_ROLE_DIRS: dict[str, tuple[str, str]] = {
    "codex": (".codex/agents", ".toml"),
    "agy": (".agents/agents", ".md"),
    "codebuddy": (".codebuddy/agents", ".md"),
    "copilot": (".github/agents", ".md"),
}

HARNESS_SKILL_DIRS: dict[str, str] = {
    "codex": ".codex/skills",
    "agy": ".agents/skills",
    "codebuddy": ".codebuddy/skills",
    "copilot": ".github/skills",
}

MANIFEST_PATH = ".sdd/connection/harness-roles.manifest.json"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _toml_quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_multiline(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    return f'"""\n{escaped}\n"""'


def _yaml_quote(value: str) -> str:
    return yaml.safe_dump(value, default_style='"', allow_unicode=True, width=4096).strip()


def _role_instruction_body(role: RoleSpec, registry: RoleRegistry) -> str:
    """Thin role instruction body: identity, boundaries, and operation index only."""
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
    lines.extend(
        [
            "",
            "## Strict Boundaries",
            f"- Isolation: `{role.isolation}`.",
            "- Load ONLY the requested Command module and, for `speckit.implement`, ONLY the Guide(s) matching explicitly assigned Task Types.",
            "- Effective permissions are the intersection of this Role ceiling, active Command+Mode scope, verified authorization, request scope, and Harness permissions.",
            "- Never read or touch `.sdd/memory/domain.md` outside explicit `speckit.align`.",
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
        # AGY supports model tier only; NEVER fabricate unsupported reasoning effort fields.
        if model:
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
            fm_lines.append(f"reasoningEffort: {_yaml_quote(effort)}")
        fm_lines.append("infer: true")

    content = "---\n" + "\n".join(fm_lines) + "\n---\n\n" + body + "\n"
    return rel_path, content.encode("utf-8")


def _load_manifest(files: FileHelper) -> dict[str, Any]:
    try:
        data = json.loads(files.read_text(MANIFEST_PATH))
    except FileNotFoundError:
        return {"schema": 1, "harnesses": {}}
    if not isinstance(data, dict) or not isinstance(data.get("harnesses"), dict):
        return {"schema": 1, "harnesses": {}}
    return data


def _save_manifest(files: FileHelper, data: dict[str, Any]) -> None:
    files.mkdir(Path(MANIFEST_PATH).parent, parents=True, exist_ok=True)
    files.write_text(MANIFEST_PATH, json.dumps(data, indent=2, sort_keys=True) + "\n")


def _retire_legacy_harness_skills(
    files: FileHelper,
    harness: str,
    registry: RoleRegistry,
    *,
    skill_dir: str | None = None,
    force: bool = False,
) -> tuple[list[str], list[str]]:
    """Retire unmodified Harness-side copies of retired vertical Skills, preserving user edits."""
    removed: list[str] = []
    conflicts: list[str] = []
    base = Path(skill_dir or HARNESS_SKILL_DIRS[harness])
    if not files.directory_exists(base):
        return removed, conflicts

    core_manifest_hashes: dict[str, str] = {}
    try:
        cm = json.loads(files.read_text(".sdd/core.manifest.json"))
        if isinstance(cm, dict) and isinstance(cm.get("files"), dict):
            core_manifest_hashes = cm["files"]
    except (FileNotFoundError, ValueError, FileHelperError):
        pass

    for retired_name in sorted(registry.retired_vertical_skills):
        entry = base / retired_name
        try:
            st = files.stat(entry)
        except FileNotFoundError:
            continue
        except (FileHelperError, NotADirectoryError):
            continue
        if stat.S_ISLNK(st.st_mode):
            if force:
                files.delete(entry, directory=False)
                removed.append(entry.as_posix())
            else:
                conflicts.append(entry.as_posix())
            continue
        if not stat.S_ISDIR(st.st_mode):
            continue
        skill_md = entry / "SKILL.md"
        try:
            raw = files.read_bytes(skill_md)
        except FileNotFoundError:
            conflicts.append(entry.as_posix())
            continue
        text = raw.decode("utf-8", errors="replace")
        is_managed_copy = (
            'author: "github-spec-kit"' in text
            and "source: \"templates/commands/" in text
        ) or (
            core_manifest_hashes.get(f".sdd/skills/{retired_name}/SKILL.md") == _sha256(raw)
        )
        if not force and not is_managed_copy:
            conflicts.append(skill_md.as_posix())
            continue
        # Remove files inside the retired skill directory safely (bottom-up)
        stack: list[Path] = [entry]
        dirs: list[Path] = []
        while stack:
            cur = stack.pop()
            dirs.append(cur)
            for child in files.iterdir(cur):
                cst = files.stat(child)
                if stat.S_ISDIR(cst.st_mode):
                    stack.append(child)
                else:
                    files.delete(child, directory=False)
                    removed.append(child.as_posix())
        for directory in reversed(dirs):
            try:
                files.delete(directory, directory=True)
            except (OSError, FileHelperError):
                pass
    return sorted(removed), sorted(conflicts)


def apply_harness_roles(
    project_root: Path,
    harness: str,
    *,
    model: str | None = None,
    effort: str | None = None,
    skill_dir: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Generate or refresh native Role files for *harness* idempotently."""
    with FileHelper(project_root) as files:
        registry = load_role_registry(files.canonical_root / ".sdd" / "contracts")
        manifest = _load_manifest(files)
        prior_files: dict[str, str] = dict(
            (manifest["harnesses"].get(harness) or {}).get("files") or {}
        )
        written: list[str] = []
        unchanged: list[str] = []
        conflicts: list[str] = []
        new_tracked: dict[str, str] = {}

        for role_id in REQUIRED_ROLES:
            role = registry.roles[role_id]
            rel_path, content = render_native_role(
                harness, role, registry, model=model, effort=effort
            )
            digest = _sha256(content)
            try:
                existing = files.read_bytes(rel_path)
            except FileNotFoundError:
                existing = None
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

        # Remove stale managed legacy role files (e.g., if sdd-tasks ever existed)
        stale_removed: list[str] = []
        for old_rel, old_hash in sorted(prior_files.items()):
            if old_rel in new_tracked:
                continue
            try:
                cur_bytes = files.read_bytes(old_rel)
            except FileNotFoundError:
                continue
            if force or _sha256(cur_bytes) == old_hash:
                files.delete(old_rel, directory=False)
                stale_removed.append(old_rel)
            else:
                conflicts.append(old_rel)

        retired_removed, retired_conflicts = _retire_legacy_harness_skills(
            files, harness, registry, skill_dir=skill_dir, force=force
        )
        conflicts.extend(retired_conflicts)

        manifest["harnesses"][harness] = {"files": new_tracked}
        _save_manifest(files, manifest)

        return {
            "ok": not conflicts,
            "harness": harness,
            "roles": list(REQUIRED_ROLES),
            "written": sorted(written),
            "unchanged": sorted(unchanged),
            "stale_removed": sorted(stale_removed),
            "retired_skills_removed": retired_removed,
            "conflicts": sorted(set(conflicts)),
        }


def check_harness_roles(
    project_root: Path,
    harness: str,
    *,
    skill_dir: str | None = None,
) -> dict[str, Any]:
    """Verify native Role configs, operation indices, and absence of retired vertical Skills."""
    errors: list[str] = []
    checked_roles: list[str] = []
    with FileHelper(project_root) as files:
        registry = load_role_registry(files.canonical_root / ".sdd" / "contracts")
        base_dir, ext = HARNESS_ROLE_DIRS[harness]

        for forbidden in sorted(FORBIDDEN_ROLE_NAMES):
            forbidden_path = f"{base_dir}/{forbidden}{ext}"
            try:
                files.stat(forbidden_path)
                errors.append(f"Forbidden legacy Role config exists: {forbidden_path}")
            except FileNotFoundError:
                pass

        for role_id in REQUIRED_ROLES:
            role = registry.roles[role_id]
            rel_path = f"{base_dir}/{role_id}{ext}"
            try:
                text = files.read_text(rel_path)
            except FileNotFoundError:
                errors.append(f"Missing native Role config: {rel_path}")
                continue
            checked_roles.append(rel_path)
            for op in role.commands:
                cmd = registry.commands[op]
                if op not in text or cmd.command_path not in text:
                    errors.append(
                        f"Role config {rel_path} is missing operation index entry for {op} ({cmd.command_path})"
                    )
            if harness == "agy" and ("reasoning_effort" in text or "reasoningEffort" in text):
                errors.append(
                    f"AGY Role config {rel_path} must not fabricate unsupported reasoning effort fields"
                )
            if "## Execution Steps" in text or "## Scope Guard" in text:
                errors.append(
                    f"Role config {rel_path} must reference Command modules by index, not paste Command bodies"
                )

        s_dir = Path(skill_dir or HARNESS_SKILL_DIRS[harness])
        if files.directory_exists(s_dir):
            for retired in sorted(registry.retired_vertical_skills):
                candidate = s_dir / retired
                try:
                    files.stat(candidate)
                    errors.append(f"Retired vertical Skill still present in Harness dir: {candidate.as_posix()}")
                except FileNotFoundError:
                    pass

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
    p_apply.add_argument("--skill-dir")
    p_apply.add_argument("--force", action="store_true")

    p_check = sub.add_parser("check", help="Verify native Harness Role configs and retired Skill cleanup.")
    p_check.add_argument("--harness", required=True, choices=sorted(HARNESS_ROLE_DIRS))
    p_check.add_argument("--skill-dir")

    args = parser.parse_args(argv)
    if args.action == "apply":
        payload = apply_harness_roles(
            Path.cwd(),
            args.harness,
            model=args.model,
            effort=args.effort,
            skill_dir=args.skill_dir,
            force=args.force,
        )
    else:
        payload = check_harness_roles(
            Path.cwd(),
            args.harness,
            skill_dir=args.skill_dir,
        )
    print(json.dumps(payload, indent=2))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
