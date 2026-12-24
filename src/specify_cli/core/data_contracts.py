"""Core FileHelper-backed API for structured JSON data contract reads and controlled updates.

All filesystem reads, OS locks, and atomic replacements in Core execute strictly
through :class:`specify_cli.file_helper.FileHelper` under the pinned project root.
Pure JSON Schema validation, by-ID projection, and field-ownership patch logic
are shared with the packaged ``scripts/python/data_contracts.py`` module.
"""

from __future__ import annotations

import importlib.util
import sys
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

from ..file_helper import FileHelper, FileHelperError
from .install import locate_core_assets

_LOADER_LOCK = threading.Lock()
_LOADED_DATA_CONTRACTS: tuple[Path, ModuleType] | None = None


def _load_data_contracts() -> ModuleType:
    """Load packaged ``scripts/python/data_contracts.py`` once per asset root."""
    global _LOADED_DATA_CONTRACTS
    script_dir = locate_core_assets().scripts / "python"
    script_path = script_dir / "data_contracts.py"
    with _LOADER_LOCK:
        if _LOADED_DATA_CONTRACTS is not None and _LOADED_DATA_CONTRACTS[0] == script_path:
            return _LOADED_DATA_CONTRACTS[1]
        spec = importlib.util.spec_from_file_location(
            "_speckit_core_data_contracts", script_path
        )
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load packaged data_contracts.py from {script_path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        added_path = str(script_dir)
        inserted = added_path not in sys.path
        if inserted:
            sys.path.insert(0, added_path)
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(spec.name, None)
            raise
        finally:
            if inserted and added_path in sys.path:
                sys.path.remove(added_path)
        _LOADED_DATA_CONTRACTS = (script_path, module)
        return module


def read_artifact(
    project_root: Path,
    *,
    artifact_kind: str,
    rel_path: str,
    ids: Sequence[str] | None = None,
    include_dependencies: bool = True,
    authorized_refs: Sequence[str] | None = None,
    excluded_refs: Sequence[str] | None = None,
    requirement_refs: Sequence[str] | None = None,
    prototype_refs: Sequence[str] | None = None,
    story_ids: Sequence[str] | None = None,
    req_ids: Sequence[str] | None = None,
    sc_ids: Sequence[str] | None = None,
    obligation_ids: Sequence[str] | None = None,
    anchors: Sequence[str] | None = None,
    include_summary: bool = True,
) -> dict[str, Any]:
    """Read and project a structured JSON artifact by ID through Core's FileHelper."""
    dc = _load_data_contracts()
    if artifact_kind not in dc.SCHEMA_FILES:
        return {
            "valid": False,
            "path": str(rel_path),
            "violations": [
                {
                    "code": "INVALID_ARTIFACT_KIND",
                    "path": "artifact_kind",
                    "message": f"Unknown artifact_kind {artifact_kind!r}.",
                }
            ],
        }
    expected_art = {
        "tasks": "tasks",
        "uat": "uat-expectation",
        "contract": "requirement-contract",
    }[artifact_kind]
    try:
        norm = dc.validate_rel_path(rel_path)
        with FileHelper(project_root) as files:
            root = files.canonical_root
            raw = files.read_bytes(norm)
        loaded = dc.load_artifact_from_bytes(norm, raw, expected_artifact=expected_art)
    except (FileHelperError, OSError, ValueError) as exc:
        return {
            "valid": False,
            "path": str(rel_path),
            "violations": [
                {"code": "ARTIFACT_READ_ERROR", "path": str(rel_path), "message": str(exc)}
            ],
        }

    if artifact_kind == "tasks":
        return dc.project_tasks_document(
            loaded,
            project_root=root,
            task_ids=ids,
            include_dependencies=include_dependencies,
            authorized_refs=authorized_refs,
            excluded_refs=excluded_refs,
        )
    if artifact_kind == "uat":
        return dc.project_uat_document(
            loaded,
            project_root=root,
            uat_ids=ids,
            requirement_refs=requirement_refs,
            prototype_refs=prototype_refs,
        )
    return dc.project_contract_document(
        loaded,
        project_root=root,
        story_ids=story_ids,
        req_ids=req_ids,
        sc_ids=sc_ids,
        obligation_ids=obligation_ids,
        anchors=anchors,
        include_summary=include_summary,
    )


def update_artifact(
    project_root: Path,
    *,
    artifact_kind: str,
    rel_path: str,
    actor: str,
    role: str | None,
    mode: str | None,
    patch: Mapping[str, Any],
    expected_digest: str | None = None,
    expected_revision: int | str | None = None,
    create: bool = False,
    assigned_tasks: Sequence[str] | None = None,
    run_id: str | None = None,
    request_id: str | None = None,
    authorization_path: str | None = None,
    allow_freeze_transition: bool = False,
) -> dict[str, Any]:
    """Perform a locked, validated, atomic controlled update via Core's FileHelper.

    Acquires an exclusive lock inside the project root via ``FileHelper.exclusive_lock``,
    re-reads the live artifact inside the lock, checks concurrency token/role/mode/request/
    authorization/field ownership, validates full JSON Schema + domain rules, and atomically
    replaces the file with ``FileHelper.write_bytes``. Any conflict, authorization failure,
    or validation failure preserves the original file bytes untouched.
    """
    dc = _load_data_contracts()
    try:
        norm = dc.validate_rel_path(rel_path)
    except ValueError as exc:
        return {
            "valid": False,
            "path": str(rel_path),
            "violations": [
                {"code": "INVALID_PATH", "path": str(rel_path), "message": str(exc)}
            ],
        }
    if not norm.lower().endswith(".json"):
        return {
            "valid": False,
            "path": norm,
            "violations": [
                {
                    "code": "LEGACY_DATA_PROTOCOL",
                    "path": norm,
                    "message": f"Structured JSON path required, got {norm!r}.",
                }
            ],
        }

    lock_rel = dc.artifact_lock_relpath(norm)
    try:
        with FileHelper(project_root) as files:
            root = files.canonical_root
            files.mkdir(Path(lock_rel).parent, parents=True, exist_ok=True)
            with files.exclusive_lock(lock_rel):
                try:
                    current_raw: bytes | None = files.read_bytes(norm)
                except FileNotFoundError:
                    current_raw = None

                prepared = dc.prepare_controlled_update(
                    root,
                    artifact_kind=artifact_kind,
                    rel_path=norm,
                    current_raw=current_raw,
                    actor=actor,
                    role=role,
                    mode=mode,
                    patch=patch,
                    expected_digest=expected_digest,
                    expected_revision=expected_revision,
                    create=create,
                    assigned_tasks=assigned_tasks,
                    run_id=run_id,
                    request_id=request_id,
                    authorization_path=authorization_path,
                    allow_freeze_transition=allow_freeze_transition,
                    read_bytes_fn=files.read_bytes,
                )
                if not prepared["valid"]:
                    return prepared

                candidate_bytes = prepared.pop("candidate_bytes")
                if prepared["changed"]:
                    files.mkdir(Path(norm).parent, parents=True, exist_ok=True)
                    files.write_bytes(norm, candidate_bytes, mode=0o644)
                return prepared
    except (FileHelperError, OSError, ValueError) as exc:
        return {
            "valid": False,
            "path": norm,
            "violations": [
                {"code": "WRITE_FAILED", "path": norm, "message": str(exc)}
            ],
        }
