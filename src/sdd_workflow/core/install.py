"""Core installation operations: ``core install``, ``core status``, ``core uninstall``."""

from __future__ import annotations

import hashlib
import json
import re
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .._assets import _locate_core_pack, _repo_root, get_sdd_version
from ..file_helper import FileHelper, FileHelperError
from .manifest import CoreManifest
from .render import (
    read_template_text,
    render_commands,
    render_roles,
    render_workflow_entry,
    resolve_command_refs,
)
from .roles import (
    FORBIDDEN_ROLE_NAMES,
    REQUIRED_ROLES,
    load_role_registry,
    render_role_summary_bullets,
)
from .source import engine_command, validate_source

CORE_STATE_FILE = ".sdd/core.json"
CORE_STATE_SCHEMA = 1
DATA_CONTRACT_VERSION = 3
CORE_SCRIPT = "py"
LOCK_FILE = ".sdd/core.lock"
SDD_GITIGNORE = """\
# Machine-local SDD Workflow state - not meant to be shared.
# Managed by SDD Workflow Core; safe to edit (your changes are preserved on refresh).

# Local pointer to the current feature directory.
feature.json

# Core install lock and artifact update locks.
core.lock
locks/

# Local Harness identity and continuation state.
connection/
workflows/.*.lock

# Python bytecode from running bundled scripts.
__pycache__/
*.py[cod]
"""
_SKIPPED_TEMPLATES = frozenset({"vscode-settings.json"})
_JSON_DATA_TEMPLATES = {
    "governance-template": ("governance", "1.0"),
    "spec-template": ("requirement-contract", "2.0"),
    "uat-template": ("uat-expectation", "1.0"),
    "tasks-template": ("tasks", "1.0"),
    "research-template": ("research-snapshot", "1.0"),
    "explore-template": ("explore-package", "1.0"),
    "refactor-template": ("refactor-package", "1.0"),
    "bug-template": ("bug-package", "1.0"),
    "acceptance-template": ("acceptance-ledger", "1.0"),
    "retirement-template": ("cleanup-plan", "1.0"),
    "verify-template": (None, "1.0"),
}
_RETIRED_MD_OVERRIDES = frozenset({
    "acceptance-template.md",
    "checklist-template.md",
    "constitution-template.md",
    "refactor-template.md",
    "research-component-template.md",
    "research-module-template.md",
    "research-subsystem-template.md",
    "research-system-template.md",
    "research-tech-template.md",
    "spec-template.md",
    "uat-template.md",
    "tasks-template.md",
})
_LEGACY_DATA_BASENAMES = frozenset({"spec.md", "uat.md", "tasks.md", "acceptance.md", "bug.md"})
RETIRED_BUNDLED_WORKFLOW_IDS = frozenset({"accept", "deliver", "explore", "refactor", "specify"})
REQUIRED_WORKFLOW_ID = "sdd"
REQUIRED_ENTRY_SKILL = "sdd-workflow"
SHARED_SKILLS_DIR = ".agents/skills"
ENTRY_SKILL_PATH = f"{SHARED_SKILLS_DIR}/{REQUIRED_ENTRY_SKILL}/SKILL.md"
_PROTECTED_PRUNE_DIRS = frozenset({
    Path("."),
    Path(".sdd"),
    Path(".agents"),
    Path(".agents/skills"),
})
_CURRENT_CHECKPOINT_SCHEMA = 4


class CoreInstallError(Exception):
    """Expected failure of a Core installation operation."""


@dataclass(frozen=True)
class CoreAssets:
    """Locations of the packaged Core assets."""

    commands: Path
    templates: Path
    scripts: Path
    workflows: Path
    contracts: Path | None = None


@dataclass(frozen=True)
class PlannedFile:
    rel: str
    content: bytes
    mode: int | None = None


@dataclass
class CoreInstallResult:
    project_root: Path
    source: str
    version: str
    written: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    preserved: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    stale_preserved: list[str] = field(default_factory=list)
    legacy_runs: list[dict[str, str]] = field(default_factory=list)
    governance_created: bool = False
    constitution_created: bool = False


@dataclass
class CoreStatus:
    project_root: Path
    installed: bool
    source: str | None = None
    version: str | None = None
    script_type: str | None = None
    data_contract_version: int | None = None
    tracked: int = 0
    modified: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    legacy_runs: list[dict[str, str]] = field(default_factory=list)
    compatibility_issues: list[dict[str, str]] = field(default_factory=list)


@dataclass
class CoreUninstallResult:
    project_root: Path
    removed: list[str] = field(default_factory=list)
    preserved: list[str] = field(default_factory=list)


def locate_core_assets() -> CoreAssets:
    """Return the packaged Core asset locations (wheel ``core_pack`` or checkout)."""
    core_pack = _locate_core_pack()
    if core_pack is not None:
        return CoreAssets(
            commands=core_pack / "commands",
            templates=core_pack / "templates",
            scripts=core_pack / "scripts",
            workflows=core_pack / "workflows",
            contracts=core_pack / "contracts",
        )
    root = _repo_root()
    return CoreAssets(
        commands=root / "templates" / "commands",
        templates=root / "templates",
        scripts=root / "scripts",
        workflows=root / "workflows",
        contracts=root / "contracts",
    )


def plan_core_files(
    *,
    assets: CoreAssets | None = None,
    version: str | None = None,
) -> list[PlannedFile]:
    """Return every Core-managed file in a stable order."""
    assets = assets or locate_core_assets()
    planned: list[PlannedFile] = []

    try:
        role_registry = load_role_registry(assets.contracts)

        with FileHelper(assets.templates) as templates:
            for src in templates.iterdir(
                ".", select=lambda name: name not in _SKIPPED_TEMPLATES and not name.startswith("."),
            ):
                if not stat.S_ISREG(templates.stat(src).st_mode):
                    continue
                raw_text = read_template_text(templates, src)
                if src.name == "agents-template.md":
                    raw_text = raw_text.replace(
                        "{{ROLE_COMMAND_INDEX}}",
                        render_role_summary_bullets(role_registry),
                    )
                text = resolve_command_refs(raw_text)
                planned.append(PlannedFile(f".sdd/templates/{src.name}", text.encode("utf-8")))

        with FileHelper(assets.scripts) as scripts:
            for src in sorted(scripts.iterdir("python", select=lambda name: name.endswith(".py"))):
                mode = scripts.stat(src).st_mode
                if stat.S_ISREG(mode):
                    rel = src.relative_to(scripts.root).as_posix()
                    planned.append(PlannedFile(f".sdd/scripts/{rel}", scripts.read_bytes(src), mode & 0o777))

        if assets.contracts is not None:
            with FileHelper(assets.contracts) as contracts:
                for src in sorted(
                    contracts.iterdir(
                        ".", select=lambda name: name.endswith(".json") and not name.startswith("."),
                    )
                ):
                    if stat.S_ISREG(contracts.stat(src).st_mode):
                        planned.append(
                            PlannedFile(
                                f".sdd/contracts/{src.name}",
                                contracts.read_bytes(src),
                            )
                        )

        commands = render_commands(
            assets.commands, version=version, role_registry=role_registry
        )
        command_ops = {cmd.operation for cmd in commands}
        expected_ops = set(role_registry.commands.keys())
        if command_ops != expected_ops:
            missing_ops = sorted(expected_ops - command_ops)
            extra_ops = sorted(command_ops - expected_ops)
            parts = []
            if missing_ops:
                parts.append(f"missing command(s): {', '.join(missing_ops)}")
            if extra_ops:
                parts.append(f"unexpected command(s): {', '.join(extra_ops)}")
            raise ValueError(f"Command templates do not match roles.json ({'; '.join(parts)})")
        expected_implement_guides = {
            guide_path.split("/implement/", 1)[1]
            for guide_path in role_registry.commands["sdd.implement"].guides.values()
            if "/implement/" in guide_path
        }
        for cmd in commands:
            if cmd.operation == "sdd.implement":
                present_guides = {rel for rel, _ in cmd.supporting_files}
                missing_guides = sorted(expected_implement_guides - present_guides)
                if missing_guides:
                    raise ValueError(
                        f"sdd.implement is missing required guide(s): {', '.join(missing_guides)}"
                    )
            planned.append(
                PlannedFile(f".sdd/commands/{cmd.name}.md", cmd.content.encode("utf-8"))
            )
            for rel, content in cmd.supporting_files:
                planned.append(
                    PlannedFile(f".sdd/commands/{cmd.name}/{rel}", content.encode("utf-8"))
                )

        roles = render_roles(assets.contracts, version=version, role_registry=role_registry)
        role_names = {role.name for role in roles}
        if role_names != set(REQUIRED_ROLES) or FORBIDDEN_ROLE_NAMES & role_names:
            raise ValueError(
                f"Core roles must match {list(REQUIRED_ROLES)} without legacy role names; got {sorted(role_names)}"
            )
        for role in roles:
            planned.append(
                PlannedFile(f".sdd/roles/{role.name}.md", role.content.encode("utf-8"))
            )

        skills = []
        names: set[str] = set()
        with FileHelper(assets.workflows) as workflows:
            template = read_template_text(workflows, "entry.md")
            directories = workflows.iterdir(".", select=lambda name: not name.startswith("."))
            found_workflows: set[str] = set()
            for directory in sorted(directories):
                if not stat.S_ISDIR(workflows.stat(directory).st_mode):
                    continue
                wf_id = directory.name
                if wf_id in RETIRED_BUNDLED_WORKFLOW_IDS:
                    raise ValueError(f"Retired bundled workflow must not be shipped: {wf_id}")
                if wf_id != REQUIRED_WORKFLOW_ID:
                    raise ValueError(f"Unexpected bundled workflow directory: {wf_id}")
                workflow = f"{wf_id}/workflow.yml"
                data = workflows.read_bytes(workflow)
                entry = render_workflow_entry(
                    wf_id,
                    data.decode("utf-8"),
                    template,
                    version,
                    role_registry=role_registry,
                )
                if entry.name in names:
                    raise ValueError(f"Duplicate Skill name: {entry.name}")
                names.add(entry.name)
                found_workflows.add(wf_id)
                skills.append(entry)
                planned.append(PlannedFile(f".sdd/workflows/{workflow}", data))
            retired_skills = sorted(set(role_registry.retired_vertical_skills) & names)
            if retired_skills:
                raise ValueError(
                    f"Retired Skill(s) must not be shipped: {', '.join(retired_skills)}"
                )
            if found_workflows != {REQUIRED_WORKFLOW_ID} or names != {REQUIRED_ENTRY_SKILL}:
                raise ValueError(
                    f"Bundled workflows must ship strictly '{REQUIRED_WORKFLOW_ID}' -> '{REQUIRED_ENTRY_SKILL}'"
                )
    except (OSError, ValueError) as exc:
        raise CoreInstallError(str(exc)) from exc
    for skill in skills:
        planned.append(
            PlannedFile(f"{SHARED_SKILLS_DIR}/{skill.name}/SKILL.md", skill.content.encode("utf-8"))
        )
        for rel, content in skill.supporting_files:
            planned.append(
                PlannedFile(f"{SHARED_SKILLS_DIR}/{skill.name}/{rel}", content.encode("utf-8"))
            )

    planned.append(PlannedFile(".sdd/.gitignore", SDD_GITIGNORE.encode("utf-8")))
    return planned


@contextmanager
def _project_files(project_root: Path) -> Iterator[FileHelper]:
    try:
        files = FileHelper(project_root)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise CoreInstallError(f"Project directory does not exist: {project_root}") from exc
    except (OSError, ValueError) as exc:
        raise CoreInstallError(f"Cannot open project directory {project_root}: {exc}") from exc
    with files:
        yield files


def _load_manifest(files: FileHelper) -> CoreManifest | None:
    try:
        files.stat(".sdd/core.manifest.json")
        return CoreManifest.load_project(files.canonical_root)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise CoreInstallError(f"Cannot read Core manifest: {exc}") from exc


def read_core_state(project_root: Path) -> dict[str, Any] | None:
    """Return ``.sdd/core.json`` as a dict, or None when absent."""
    try:
        with FileHelper(project_root) as files:
            data = json.loads(files.read_text(CORE_STATE_FILE))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, FileHelperError) as exc:
        raise CoreInstallError(f"Cannot read {CORE_STATE_FILE}: {exc}") from exc
    if not isinstance(data, dict):
        raise CoreInstallError(f"{CORE_STATE_FILE} must contain a JSON object")
    return data


def _write_core_state(files: FileHelper, data: dict[str, Any]) -> None:
    content = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    files.write_bytes(CORE_STATE_FILE, content, respect_umask=True)


def _current_hash(files: FileHelper, path: Path) -> str:
    with files.open_read(path) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _prune_empty_parents(files: FileHelper, directory: Path, stop: Path | None = None) -> None:
    stop_dirs = set(_PROTECTED_PRUNE_DIRS)
    if stop is not None:
        stop_dirs.add(stop)
    while directory not in stop_dirs and directory != directory.parent:
        if any(directory == s or directory in s.parents for s in stop_dirs if s != Path(".")):
            return
        try:
            files.delete(directory, directory=True)
        except (OSError, FileHelperError):
            return
        directory = directory.parent


def _is_shared_entry_skill(rel: str) -> bool:
    return rel == ENTRY_SKILL_PATH or rel.startswith(f"{SHARED_SKILLS_DIR}/")


def _check_entry_skill_conflicts(
    files: FileHelper, planned: list[PlannedFile], *, force: bool
) -> None:
    previous = _load_manifest(files)
    prior = previous.files if previous is not None else {}
    for item in planned:
        if not _is_shared_entry_skill(item.rel):
            continue
        path = Path(item.rel)
        ancestors: list[Path] = []
        cur = path.parent
        while cur != Path(".") and cur != cur.parent:
            ancestors.append(cur)
            cur = cur.parent
        for anc in reversed(ancestors):
            try:
                anc_mode = files.stat(anc).st_mode
            except FileNotFoundError:
                break
            except (FileHelperError, OSError) as exc:
                raise CoreInstallError(
                    f"Shared project Skill conflict at {item.rel!r}: unsafe directory {anc.as_posix()!r} ({exc})"
                ) from exc
            if not stat.S_ISDIR(anc_mode):
                raise CoreInstallError(
                    f"Shared project Skill conflict at {item.rel!r}: {anc.as_posix()!r} is not a directory."
                )
        try:
            st = files.stat(path)
        except FileNotFoundError:
            continue
        except (FileHelperError, OSError) as exc:
            raise CoreInstallError(
                f"Shared project Skill conflict at {item.rel!r}: {exc}"
            ) from exc
        if not stat.S_ISREG(st.st_mode):
            raise CoreInstallError(
                f"Shared project Skill conflict at {item.rel!r}: existing path is not a regular file."
            )
        try:
            current = _current_hash(files, path)
        except (FileHelperError, OSError) as exc:
            raise CoreInstallError(
                f"Shared project Skill conflict at {item.rel!r}: cannot read existing file ({exc})"
            ) from exc
        owned = previous is not None and item.rel in prior and previous.owns_file(item.rel)
        if not owned:
            if not force:
                raise CoreInstallError(
                    f"Shared project Skill conflict at {item.rel!r}: existing file is not managed by "
                    "SDD Workflow Core (resolve the conflict or pass --force to overwrite)."
                )
            continue
        if current != prior[item.rel] and not force:
            raise CoreInstallError(
                f"Shared project Skill conflict at {item.rel!r}: managed file was modified locally "
                "(preserve/merge your edits or pass --force to overwrite)."
            )


def _check_missing_governance(files: FileHelper) -> None:
    try:
        files.stat(".sdd/governance.json")
    except FileNotFoundError:
        if files.directory_exists("decisions"):
            from .data_contracts import _load_data_contracts

            dc = _load_data_contracts()
            for entry in files.iterdir("decisions", select=lambda n: n.lower().endswith(".json")):
                try:
                    decision = dc.load_strict_json_bytes(files.read_bytes(entry), str(entry))
                except (OSError, ValueError) as exc:
                    raise CoreInstallError(f"Restore and verify {entry.name} before seeding governance.") from exc
                if dc.may_have_approved_governance(decision):
                    raise CoreInstallError(
                        f"Restore .sdd/governance.json and reconcile decisions/{entry.name} before reinstalling."
                    )


def _ensure_governance(files: FileHelper) -> bool:
    gov = Path(".sdd/governance.json")
    template = Path(".sdd/templates/governance-template.json")
    try:
        files.stat(gov)
    except FileNotFoundError:
        pass
    except FileHelperError:
        return False
    else:
        return False
    try:
        if not stat.S_ISREG(files.stat(template).st_mode):
            return False
        content = files.read_bytes(template)
    except (FileNotFoundError, FileHelperError):
        return False
    files.mkdir(gov.parent, exist_ok=True)
    try:
        files.create_bytes(gov, content)
    except FileExistsError:
        return False
    return True


def core_install(
    project_root: Path,
    *,
    source: str,
    force: bool = False,
    assets: CoreAssets | None = None,
) -> CoreInstallResult:
    """Install or refresh Core in *project_root*."""
    try:
        pinned = validate_source(source)
    except ValueError as exc:
        raise CoreInstallError(str(exc)) from exc
    version = get_sdd_version()
    planned = plan_core_files(assets=assets, version=version)

    try:
        with _project_files(project_root) as files:
            root = files.canonical_root
            # Run strictly read-only compatibility preflight BEFORE creating .sdd/ or writing any file.
            preflight_issues = _collect_compatibility_issues(files)
            if preflight_issues:
                summary = "; ".join(f"{item['code']} ({item['path']}): {item['message']}" for item in preflight_issues)
                raise CoreInstallError(f"Data protocol compatibility preflight failed: {summary}")
            _check_entry_skill_conflicts(files, planned, force=force)
            _check_missing_governance(files)
            result = CoreInstallResult(root, pinned, version)
            files.mkdir(".sdd", exist_ok=True)
            with files.exclusive_lock(LOCK_FILE):
                # Re-verify inside lock before mutating managed files.
                locked_issues = _collect_compatibility_issues(files)
                if locked_issues:
                    summary = "; ".join(f"{item['code']} ({item['path']}): {item['message']}" for item in locked_issues)
                    raise CoreInstallError(f"Data protocol compatibility preflight failed: {summary}")
                _check_entry_skill_conflicts(files, planned, force=force)
                _check_missing_governance(files)
                _install_files(files, planned, result, force=force)
    except CoreInstallError:
        raise
    except (OSError, ValueError) as exc:
        raise CoreInstallError(str(exc)) from exc
    return result


def _strict_json_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, val in pairs:
        if key in seen:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        seen[key] = val
    return seen


def _find_legacy_runs(files: FileHelper) -> list[dict[str, str]]:
    from ..workflows.engine import _find_legacy_data_refs_in_payload

    runs_rel = Path(".sdd/workflows/runs")
    try:
        if not stat.S_ISDIR(files.stat(runs_rel).st_mode):
            return []
        entries = sorted(files.iterdir(runs_rel, select=lambda name: not name.startswith(".")))
    except (FileNotFoundError, FileHelperError, NotADirectoryError):
        return []
    legacy: list[dict[str, str]] = []
    for entry in entries:
        state_rel = entry / "state.json"
        try:
            if not stat.S_ISREG(files.stat(state_rel).st_mode):
                continue
            data = json.loads(files.read_bytes(state_rel).decode("utf-8"))
        except (FileNotFoundError, FileHelperError, OSError, UnicodeDecodeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        raw_schema = data.get("checkpoint_schema")
        schema = raw_schema if isinstance(raw_schema, int) and not isinstance(raw_schema, bool) else 1
        raw_dcv = data.get("data_contract_version")
        dcv = raw_dcv if isinstance(raw_dcv, int) and not isinstance(raw_dcv, bool) else None
        wf_id = data.get("workflow_id")
        installed_wf = data.get("installed_workflow_id")
        reasons: list[str] = []
        if schema != _CURRENT_CHECKPOINT_SCHEMA:
            reasons.append(f"checkpoint_schema={schema} (requires {_CURRENT_CHECKPOINT_SCHEMA})")
        if isinstance(installed_wf, str) and installed_wf in RETIRED_BUNDLED_WORKFLOW_IDS:
            reasons.append(f"retired bundled workflow {installed_wf!r}")
        if (wf_id == REQUIRED_WORKFLOW_ID or installed_wf == REQUIRED_WORKFLOW_ID) and dcv != DATA_CONTRACT_VERSION:
            reasons.append(f"data_contract_version={dcv!r} (requires {DATA_CONTRACT_VERSION})")
        elif dcv is not None and dcv != DATA_CONTRACT_VERSION:
            reasons.append(f"data_contract_version={dcv!r} (requires {DATA_CONTRACT_VERSION})")
        legacy_md, contract_paths = _find_legacy_data_refs_in_payload(
            {"inputs": data.get("inputs"), "step_results": data.get("step_results")}
        )
        if legacy_md:
            reasons.append(f"references legacy Markdown data contract(s) {legacy_md!r}")
        for cpath in contract_paths:
            try:
                cdoc = json.loads(files.read_bytes(cpath).decode("utf-8"))
            except (FileNotFoundError, FileHelperError, OSError, UnicodeDecodeError, ValueError):
                continue
            if isinstance(cdoc, dict) and cdoc.get("schema_version") != "2.0":
                reasons.append(f"references legacy contract {cpath!r} (schema_version={cdoc.get('schema_version')!r})")
        if data.get("status") != "completed":
            wf_rel = entry / "workflow.yml"
            try:
                if stat.S_ISREG(files.stat(wf_rel).st_mode):
                    from ..workflows._yaml import fast_safe_load
                    from ..workflows.engine import _steps_contain_step_type

                    wf_data = fast_safe_load(files.read_bytes(wf_rel).decode("utf-8"))
                    if isinstance(wf_data, dict) and _steps_contain_step_type(wf_data.get("steps"), "shell"):
                        reasons.append("retired step type 'shell'")
            except (FileNotFoundError, FileHelperError, OSError, UnicodeDecodeError, ValueError):
                pass
        if reasons:
            legacy.append(
                {
                    "run_id": str(data.get("run_id") or entry.name),
                    "workflow_id": str(wf_id or installed_wf or ""),
                    "status": str(data.get("status") or "unknown"),
                    "reason": "; ".join(reasons),
                }
            )
    return legacy


def _scan_mixed_contract_dirs(files: FileHelper) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    roots_to_scan = ("specs", "bugs", "refactors", "tests/explore")
    for top in roots_to_scan:
        try:
            if not stat.S_ISDIR(files.stat(top).st_mode):
                continue
        except (FileNotFoundError, FileHelperError, NotADirectoryError):
            continue
        pending: list[Path] = [Path(top)]
        while pending:
            cur = pending.pop(0)
            try:
                entries = sorted(files.iterdir(cur, select=lambda name: not name.startswith(".")))
            except (FileNotFoundError, FileHelperError, NotADirectoryError):
                continue
            names: set[str] = set()
            for entry in entries:
                try:
                    mode = files.stat(entry).st_mode
                except (FileNotFoundError, FileHelperError):
                    continue
                if stat.S_ISDIR(mode):
                    pending.append(entry)
                elif stat.S_ISREG(mode):
                    names.add(entry.name)
            cur_posix = cur.as_posix()
            if "tasks.md" in names and "tasks.json" in names:
                issues.append(
                    {
                        "code": "MIXED_LEGACY_ARTIFACTS",
                        "path": cur_posix,
                        "message": "Directory mixes legacy tasks.md and structured tasks.json.",
                    }
                )
            if "uat.md" in names and "uat.json" in names:
                issues.append(
                    {
                        "code": "MIXED_LEGACY_ARTIFACTS",
                        "path": cur_posix,
                        "message": "Directory mixes legacy uat.md and structured uat.json.",
                    }
                )
            if "spec.md" in names and "work-package.json" in names:
                issues.append(
                    {
                        "code": "MIXED_LEGACY_ARTIFACTS",
                        "path": cur_posix,
                        "message": "Directory mixes legacy spec.md and structured work-package.json.",
                    }
                )
            if "acceptance.md" in names and "acceptance.json" in names:
                issues.append(
                    {
                        "code": "MIXED_LEGACY_ARTIFACTS",
                        "path": cur_posix,
                        "message": "Directory mixes legacy acceptance.md and structured acceptance.json.",
                    }
                )
            if "bug.md" in names and "bug-package.json" in names:
                issues.append(
                    {
                        "code": "MIXED_LEGACY_ARTIFACTS",
                        "path": cur_posix,
                        "message": "Directory mixes legacy bug.md and structured bug-package.json.",
                    }
                )
            if "spec.md" in names and "contract.json" in names:
                try:
                    cdoc = json.loads(files.read_bytes(cur / "contract.json").decode("utf-8"))
                except (FileNotFoundError, FileHelperError, OSError, UnicodeDecodeError, ValueError):
                    cdoc = None
                if isinstance(cdoc, dict) and cdoc.get("schema_version") == "2.0":
                    issues.append(
                        {
                            "code": "MIXED_LEGACY_ARTIFACTS",
                            "path": cur_posix,
                            "message": "Directory mixes legacy spec.md and structured contract.json v2.0.",
                        }
                    )
    return issues


def _check_template_overrides(files: FileHelper) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    overrides = Path(".sdd/templates/overrides")
    try:
        if not stat.S_ISDIR(files.stat(overrides).st_mode):
            return []
        entries = sorted(files.iterdir(overrides, select=lambda name: not name.startswith(".")))
    except (FileNotFoundError, FileHelperError, NotADirectoryError):
        return []
    for entry in entries:
        rel_str = entry.as_posix()
        stem = entry.stem
        suffix = entry.suffix.lower()
        if entry.name in _RETIRED_MD_OVERRIDES:
            issues.append(
                {
                    "code": "INCOMPATIBLE_TEMPLATE_OVERRIDE",
                    "path": rel_str,
                    "message": f"Legacy Markdown override '{entry.name}' is incompatible with pure-JSON v3 templates.",
                }
            )
            continue
        if stem in _JSON_DATA_TEMPLATES:
            if suffix == ".md":
                issues.append(
                    {
                        "code": "INCOMPATIBLE_TEMPLATE_OVERRIDE",
                        "path": rel_str,
                        "message": f"Legacy Markdown override '{entry.name}' is incompatible with JSON template '{stem}.json'.",
                    }
                )
            elif suffix == ".json":
                expected_art, expected_ver = _JSON_DATA_TEMPLATES[stem]
                try:
                    raw = files.read_bytes(entry)
                    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_json_pairs)
                except (FileHelperError, OSError, UnicodeDecodeError, ValueError) as exc:
                    issues.append(
                        {
                            "code": "INVALID_TEMPLATE_OVERRIDE",
                            "path": rel_str,
                            "message": f"Invalid JSON template override: {exc}",
                        }
                    )
                    continue
                if expected_art is None:
                    valid_identity = (isinstance(doc, dict) and "artifact" not in doc
                                      and re.fullmatch(r"EVD-[0-9]{3,}", str(doc.get("evidence_id", ""))))
                    identity = "an evidence_id and no artifact field"
                else:
                    valid_identity = isinstance(doc, dict) and doc.get("artifact") == expected_art
                    identity = f"artifact={expected_art!r}"
                if not valid_identity or doc.get("schema_version") != expected_ver:
                    issues.append(
                        {
                            "code": "INVALID_TEMPLATE_OVERRIDE",
                            "path": rel_str,
                            "message": (
                                f"Template override '{entry.name}' must declare {identity} "
                                f"and schema_version={expected_ver!r}."
                            ),
                        }
                    )
    return issues


def _collect_compatibility_issues(files: FileHelper) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    issues.extend(_check_template_overrides(files))
    for run in _find_legacy_runs(files):
        if run.get("status") != "completed":
            issues.append(
                {
                    "code": "UNFINISHED_LEGACY_RUN",
                    "path": f".sdd/workflows/runs/{run['run_id']}/state.json",
                    "message": (
                        f"Unfinished legacy run {run['run_id']!r} ({run['status']}): {run['reason']}. "
                        "Finish or archive existing runs on their original verified pin before upgrading."
                    ),
                }
            )
    issues.extend(_scan_mixed_contract_dirs(files))
    return issues


def _install_files(
    files: FileHelper, planned: list[PlannedFile], result: CoreInstallResult, *, force: bool,
) -> None:
    root = files.canonical_root
    previous = _load_manifest(files)
    prior = previous.files if previous is not None else {}
    manifest = previous if previous is not None else CoreManifest.for_project(root)
    manifest.version = result.version

    for item in planned:
        path = Path(item.rel)
        digest = hashlib.sha256(item.content).hexdigest()
        is_entry = _is_shared_entry_skill(item.rel)
        try:
            mode = files.stat(path).st_mode
        except FileNotFoundError:
            mode = None
        except (FileHelperError, NotADirectoryError) as exc:
            if is_entry:
                raise CoreInstallError(f"Shared project Skill conflict at {item.rel!r}: {exc}") from exc
            result.skipped.append(item.rel)
            continue
        if mode is not None:
            if not stat.S_ISREG(mode):
                if is_entry:
                    raise CoreInstallError(
                        f"Shared project Skill conflict at {item.rel!r}: existing path is not a regular file."
                    )
                result.skipped.append(item.rel)
                continue
            try:
                current = _current_hash(files, path)
            except OSError as exc:
                if is_entry:
                    raise CoreInstallError(
                        f"Shared project Skill conflict at {item.rel!r}: cannot read existing file ({exc})"
                    ) from exc
                current = None
            except FileHelperError as exc:
                if is_entry:
                    raise CoreInstallError(f"Shared project Skill conflict at {item.rel!r}: {exc}") from exc
                result.skipped.append(item.rel)
                continue
            tracked = item.rel in prior and manifest.owns_file(item.rel)
            if current == digest and (tracked or not (force and is_entry)):
                manifest.record_installed_file(item.rel, digest, written=False)
                result.unchanged.append(item.rel)
                continue
            if not force and not (tracked and current == prior[item.rel]):
                if is_entry:
                    raise CoreInstallError(
                        f"Shared project Skill conflict at {item.rel!r}: existing file cannot be overwritten without --force."
                    )
                (result.preserved if item.rel in prior else result.skipped).append(item.rel)
                continue
        try:
            files.mkdir(path.parent, parents=True, exist_ok=True)
            if item.mode is not None:
                files.write_bytes(path, item.content, mode=item.mode, respect_umask=True)
            elif mode is None:
                files.write_bytes(path, item.content, mode=0o666, respect_umask=True)
            else:
                files.write_bytes(path, item.content, mode=mode & 0o777)
        except (FileHelperError, IsADirectoryError, NotADirectoryError) as exc:
            if is_entry:
                raise CoreInstallError(f"Shared project Skill conflict at {item.rel!r}: {exc}") from exc
            result.skipped.append(item.rel)
            continue
        if mode is not None and item.rel in prior and current is not None and current != digest:
            manifest.record_previous_hash(item.rel, prior[item.rel])
        manifest.record_installed_file(item.rel, digest, written=True)
        result.written.append(item.rel)

    for rel in sorted(prior.keys() - {item.rel for item in planned}):
        path = Path(rel)
        if path.anchor or ".." in path.parts:
            continue
        try:
            if not stat.S_ISREG(files.stat(path).st_mode) or not manifest.owns_file(rel):
                result.stale_preserved.append(rel)
            elif not force and _current_hash(files, path) != prior[rel]:
                result.stale_preserved.append(rel)
            else:
                if rel.startswith((f"{SHARED_SKILLS_DIR}/", ".sdd/roles/", ".sdd/commands/", ".sdd/templates/")):
                    manifest.record_retired_hash(rel, prior[rel])
                files.delete(path, directory=False)
                result.removed.append(rel)
                _prune_empty_parents(files, path.parent)
        except FileNotFoundError:
            if rel.startswith((f"{SHARED_SKILLS_DIR}/", ".sdd/roles/", ".sdd/commands/", ".sdd/templates/")):
                manifest.record_retired_hash(rel, prior[rel])
        except (OSError, FileHelperError):
            result.stale_preserved.append(rel)
        manifest.remove(rel)

    manifest.save()
    result.legacy_runs = _find_legacy_runs(files)
    result.governance_created = _ensure_governance(files)
    result.constitution_created = result.governance_created
    _write_core_state(
        files,
        {
            "schema_version": CORE_STATE_SCHEMA,
            "data_contract_version": DATA_CONTRACT_VERSION,
            "source": result.source,
            "engine": engine_command(result.source),
            "version": result.version,
            "script": CORE_SCRIPT,
            "installed_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def core_status(project_root: Path) -> CoreStatus:
    """Report Core installation state for *project_root*."""
    with _project_files(project_root) as files:
        root = files.canonical_root
        state = read_core_state(root)
        manifest = _load_manifest(files)
        status = CoreStatus(root, installed=state is not None and manifest is not None)
        if state is not None:
            status.source = _str_or_none(state.get("source"))
            status.version = _str_or_none(state.get("version"))
            status.script_type = _str_or_none(state.get("script"))
            raw_dcv = state.get("data_contract_version")
            if isinstance(raw_dcv, int) and not isinstance(raw_dcv, bool):
                status.data_contract_version = raw_dcv
        if manifest is not None:
            tracked = manifest.files
            status.tracked = len(tracked)
            for rel, expected in sorted(tracked.items()):
                path = Path(rel)
                if path.anchor or ".." in path.parts:
                    continue
                try:
                    if _current_hash(files, path) != expected:
                        status.modified.append(rel)
                except FileNotFoundError:
                    status.missing.append(rel)
                except (OSError, FileHelperError):
                    status.modified.append(rel)
        status.legacy_runs = _find_legacy_runs(files)
        status.compatibility_issues = _collect_compatibility_issues(files)
    return status


def _str_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def core_uninstall(project_root: Path, *, force: bool = False) -> CoreUninstallResult:
    """Remove Core-managed files, keeping user-modified files unless *force*."""
    try:
        with _project_files(project_root) as files:
            root = files.canonical_root
            result = CoreUninstallResult(root)
            files.mkdir(".sdd", exist_ok=True)
            with files.exclusive_lock(LOCK_FILE):
                manifest = _load_manifest(files)
                if manifest is None:
                    raise CoreInstallError("Core is not installed in this project.")
                removed, skipped = manifest.uninstall(
                    root,
                    force=force,
                    stop_dirs=(
                        root / ".sdd",
                        root / ".agents",
                        root / ".agents" / "skills",
                    ),
                )
                result.removed = sorted(p.relative_to(root).as_posix() for p in removed)
                result.preserved = sorted(p.relative_to(root).as_posix() for p in skipped)
                try:
                    files.delete(CORE_STATE_FILE, directory=False)
                except FileNotFoundError:
                    pass
                except (FileHelperError, IsADirectoryError):
                    result.preserved.append(CORE_STATE_FILE)
                else:
                    result.removed.append(CORE_STATE_FILE)
    except (OSError, ValueError) as exc:
        raise CoreInstallError(str(exc)) from exc
    return result
