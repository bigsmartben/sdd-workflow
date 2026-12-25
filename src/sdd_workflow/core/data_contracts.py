"""Core FileHelper-backed API for structured JSON data contract reads and controlled updates.

All filesystem reads, OS locks, and atomic replacements in Core execute strictly
through :class:`sdd_workflow.file_helper.FileHelper` under the pinned project root.
Pure JSON Schema validation, by-ID projection, and field-ownership patch logic
are shared with the packaged ``scripts/python/data_contracts.py`` module.
"""

from __future__ import annotations

import importlib.util
import stat
import sys
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

from ..file_helper import FileHelper, FileHelperError
from ..workflows.step.gate.attestation import (
    GateAttestationError,
    GateTrustAnchorError,
    compute_gate_binding_digest,
    verify_gate_attestation,
)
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
            "_sdd_core_data_contracts", script_path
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
    rel_path: str = "",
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
    scope_ids: Sequence[str] | None = None,
    domain_ids: Sequence[str] | None = None,
    requirement_types: Sequence[str] | None = None,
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
        "domain-rules": "domain-rules-catalog",
    }[artifact_kind]
    effective_rel = rel_path or (".sdd/contracts/domain-rules.json" if artifact_kind == "domain-rules" else rel_path)
    try:
        norm = dc.validate_rel_path(effective_rel)
        with FileHelper(project_root) as files:
            root = files.canonical_root
            try:
                raw = files.read_bytes(norm)
            except FileNotFoundError:
                if artifact_kind != "domain-rules":
                    raise
                contracts_dir = locate_core_assets().contracts
                if contracts_dir is None:
                    raise
                with FileHelper(contracts_dir) as pkg_files:
                    raw = pkg_files.read_bytes("domain-rules.json")
        loaded = dc.load_artifact_from_bytes(norm, raw, expected_artifact=expected_art)
    except (FileHelperError, OSError, ValueError) as exc:
        return {
            "valid": False,
            "path": str(effective_rel),
            "violations": [
                {"code": "ARTIFACT_READ_ERROR", "path": str(effective_rel), "message": str(exc)}
            ],
        }

    if artifact_kind == "domain-rules":
        return dc.project_domain_rules_document(
            loaded,
            project_root=root,
            domain_ids=domain_ids,
            requirement_types=requirement_types,
        )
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
        scope_ids=scope_ids,
        domain_ids=domain_ids,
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
    gate_id: str | None = None,
    gate_trust_anchor: Path | None = None,
) -> dict[str, Any]:
    """Perform a locked, validated, atomic controlled update via Core's FileHelper.

    Acquires an exclusive lock inside the project root via ``FileHelper.exclusive_lock``,
    re-reads the live artifact inside the lock, checks concurrency token/role/mode/request/
    authorization/field ownership (and signed Gate 2 provenance for contract freeze),
    validates full JSON Schema + domain rules, and atomically replaces the file with
    ``FileHelper.write_bytes``. Any conflict, authorization failure, or validation failure
    preserves the original file bytes untouched.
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

            def _list_subdirs(rel_dir: str) -> list[str]:
                try:
                    norm_dir = dc.validate_rel_path(rel_dir)
                except ValueError:
                    return []
                if not files.directory_exists(norm_dir):
                    return []
                names: list[str] = []
                try:
                    for entry in files.iterdir(norm_dir):
                        try:
                            if stat.S_ISDIR(files.stat(entry).st_mode):
                                names.append(entry.name)
                        except (FileHelperError, OSError):
                            continue
                except (FileHelperError, OSError):
                    return []
                return sorted(names)

            def _list_json_files(rel_dir: str) -> list[str]:
                try:
                    norm_dir = "." if rel_dir in {"", "."} else dc.validate_rel_path(rel_dir)
                except ValueError:
                    return []
                if norm_dir != "." and not files.directory_exists(norm_dir):
                    return []
                out: list[str] = []
                try:
                    for entry in files.iterdir(
                        norm_dir, select=lambda name: name.lower().endswith(".json")
                    ):
                        try:
                            if stat.S_ISREG(files.stat(entry).st_mode):
                                out.append(
                                    entry.name if norm_dir == "." else f"{norm_dir}/{entry.name}"
                                )
                        except (FileHelperError, OSError):
                            continue
                except (FileHelperError, OSError):
                    return []
                return sorted(out)

            def _verify_attestation(
                source: str,
                *,
                run_id: str,
                gate_id: str,
                step_id: str,
                choice: str,
                expected_prompt_digest: str | None,
                expected_binding: dict[str, Any] | None,
                expected_binding_digest: str | None,
            ) -> dict[str, Any]:
                return verify_gate_attestation(
                    source,
                    run_id=run_id,
                    gate_id=gate_id,
                    step_id=step_id,
                    choice=choice,
                    expected_prompt_digest=expected_prompt_digest,
                    expected_binding=expected_binding,
                    expected_binding_digest=expected_binding_digest,
                    project_root=root,
                    trust_anchor=gate_trust_anchor,
                )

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
                    gate_id=gate_id,
                    read_bytes_fn=files.read_bytes,
                    list_dir_fn=_list_subdirs,
                    list_files_fn=_list_json_files,
                    verify_gate_attestation_fn=_verify_attestation,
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


def _fail_decision(path: str, code: str, field: str, message: str) -> dict[str, Any]:
    return {"valid": False, "path": path, "violations": [{"code": code, "path": field, "message": message}]}


def _build_decision_gate_rules() -> dict[str, dict[str, Any]]:
    reentry_objects = frozenset(
        {"requirement_contract", "finding", "bug_package", "acceptance_batch", "experiment", "refactor_proposal"}
    )
    grouped: tuple[tuple[tuple[str, ...], dict[str, Any]], ...] = (
        (
            ("confirm-requirements",),
            {
                "kinds": frozenset({"REQUIREMENT_CONFIRMATION"}),
                "objects": frozenset({"requirement_contract", "requirement_summary", "constitution", "architecture"}),
                "require_provenance": True,
                "exact_choices": {"confirm-requirements": "APPROVE"},
            },
        ),
        (
            ("review-prototype", "upstream-reapprove-prototype"),
            {
                "kinds": frozenset({"REVIEW_APPROVAL"}),
                "objects": frozenset({"requirement_contract"}),
                "require_provenance": True,
                "exact_choices": {"confirm-prototype": "APPROVE"},
            },
        ),
        (
            ("review-spec-summary",),
            {
                "kinds": frozenset({"REVIEW_APPROVAL", "GOVERNANCE_DECISION"}),
                "objects": frozenset(
                    {"requirement_contract", "constitution", "governance", "architecture", "architecture_assets"}
                ),
                "require_provenance": True,
                "exact_choices": {"confirm-spec": "APPROVE"},
            },
        ),
        (
            ("reapprove-after-reverify", "upstream-reapprove-spec"),
            {
                "kinds": frozenset({"REVIEW_APPROVAL"}),
                "objects": frozenset({"requirement_contract"}),
                "require_provenance": True,
                "exact_choices": {"confirm-spec": "APPROVE"},
            },
        ),
        (
            (
                "authorize-delivery",
                "authorize-after-reverify",
                "authorize-post-freeze-delivery",
                "authorize-upstream-delivery",
            ),
            {
                "kinds": frozenset({"DELIVERY_AUTHORIZATION"}),
                "objects": frozenset({"requirement_contract"}),
                "require_provenance": True,
                "exact_choices": {"authorize-delivery": "APPROVE"},
            },
        ),
        (
            (
                "confirm-deliver-partial-auth",
                "confirm-reverify-partial-auth",
                "confirm-post-freeze-partial-auth",
                "confirm-upstream-partial-auth",
            ),
            {
                "kinds": frozenset({"DELIVERY_AUTHORIZATION"}),
                "objects": frozenset({"requirement_contract"}),
                "require_provenance": True,
                "exact_choices": {"authorize-selected-scope": "PARTIAL_APPROVE"},
            },
        ),
        (
            ("confirm-expanded-partial-auth",),
            {
                "kinds": frozenset({"DELIVERY_AUTHORIZATION", "FIX_AUTHORIZATION"}),
                "objects": reentry_objects,
                "require_provenance": True,
                "exact_choices": {"authorize-selected-scope": "PARTIAL_APPROVE"},
            },
        ),
        (
            ("upstream-reentry-gate",),
            {
                "kinds": frozenset({"DELIVERY_AUTHORIZATION", "FIX_AUTHORIZATION"}),
                "objects": reentry_objects,
                "require_provenance": True,
                "exact_choices": {"authorize-expanded-scope": "APPROVE"},
            },
        ),
        (
            ("authorize-research-delivery",),
            {
                "kinds": frozenset({"REVIEW_APPROVAL", "DELIVERY_AUTHORIZATION"}),
                "objects": frozenset({"experiment"}),
                "require_provenance": False,
                "ci_choices": {"approve": "APPROVE"},
            },
        ),
        (
            ("review-refactor-plan",),
            {
                "kinds": frozenset({"REFACTOR_AUTHORIZATION"}),
                "objects": frozenset({"refactor_proposal"}),
                "require_provenance": False,
                "ci_choices": {"approve": "APPROVE"},
            },
        ),
        (
            ("review-bug-triage",),
            {
                "kinds": frozenset({"FIX_AUTHORIZATION"}),
                "objects": frozenset({"finding", "bug_package", "acceptance_batch"}),
                "require_provenance": False,
                "prefix_choices": (("approve-all", "APPROVE", None), ("approve-partial", "PARTIAL_APPROVE", None)),
            },
        ),
        (
            ("confirm-signoff",),
            {
                "kinds": frozenset({"ACCEPTANCE_SIGNOFF"}),
                "objects": frozenset({"product_release", "acceptance_batch"}),
                "require_provenance": False,
                "prefix_choices": (
                    ("signoff-release", "APPROVE", "RELEASE"),
                    ("signoff-batch", "DYNAMIC", "BATCH"),
                    ("signoff-item", "DYNAMIC", "ITEM"),
                ),
            },
        ),
        (
            ("collect-uat-feedback",),
            {
                "kinds": frozenset({"ACCEPTANCE_SIGNOFF"}),
                "objects": frozenset({"product_release", "acceptance_batch"}),
                "require_provenance": False,
                "prefix_choices": (("confirm-and-signoff", "DYNAMIC", None),),
            },
        ),
    )
    return {step_name: spec for names, spec in grouped for step_name in names}


_DECISION_GATE_RULES: dict[str, dict[str, Any]] = _build_decision_gate_rules()


def _normalize_step_base(step_key: str) -> str:
    import re

    return re.sub(r":\d+$", "", step_key).split(":")[-1]


def _lookup_authoritative_gate(
    state_doc: Mapping[str, Any],
    gate_step_or_id: str,
) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, str] | None]:
    """Locate the latest authoritative gate step record matching *gate_step_or_id*."""
    candidates: list[tuple[str, dict[str, Any]]] = []
    sr = state_doc.get("step_results")
    if isinstance(sr, Mapping):
        for skey, srec in sr.items():
            if isinstance(skey, str) and isinstance(srec, dict):
                out = srec.get("output")
                if srec.get("type") == "gate" or (isinstance(out, dict) and "gate_id" in out):
                    candidates.append((skey, srec))

    execution = state_doc.get("execution")
    if isinstance(execution, Mapping):
        stack: list[Any] = [execution.get("sequence")]
        while stack:
            seq = stack.pop()
            if not isinstance(seq, Mapping) or not isinstance(seq.get("nodes"), list):
                continue
            for node in seq["nodes"]:
                if not isinstance(node, Mapping):
                    continue
                res, nid = node.get("result"), node.get("id")
                if isinstance(nid, str) and isinstance(res, dict) and res.get("type") == "gate":
                    candidates.append((nid, res))
                if isinstance(node.get("children"), list):
                    stack.extend(reversed(node["children"]))

    matched_skey: str | None = None
    matched_rec: dict[str, Any] | None = None
    stale_match = False
    for skey, srec in candidates:
        out = srec.get("output") if isinstance(srec.get("output"), dict) else {}
        active_gid = out.get("gate_id")
        if gate_step_or_id in (skey, _normalize_step_base(skey)) or (
            isinstance(active_gid, str) and gate_step_or_id == active_gid
        ):
            matched_skey, matched_rec = skey, srec
        elif any(isinstance(h, dict) and h.get("gate_id") == gate_step_or_id for h in (out.get("decisions") or ())):
            stale_match = True

    if matched_rec is None or matched_skey is None:
        if stale_match:
            return None, None, None, {
                "code": "STALE_GATE_RECORD",
                "path": "gate",
                "message": f"Gate {gate_step_or_id!r} was superseded by a newer gate occurrence.",
            }
        return None, None, None, {
            "code": "GATE_NOT_FOUND",
            "path": "gate",
            "message": f"No settled gate matching {gate_step_or_id!r}.",
        }

    out = matched_rec.get("output") if isinstance(matched_rec.get("output"), dict) else {}
    raw_choice = out.get("choice")
    if out.get("aborted") is True or (isinstance(raw_choice, str) and raw_choice.strip().lower() in {"reject", "abort"}):
        return matched_skey, matched_rec, None, {
            "code": "GATE_DECISION_NOT_APPROVED",
            "path": "gate_decision.choice",
            "message": f"Gate {gate_step_or_id!r} was rejected or aborted (choice={raw_choice!r}).",
        }
    if matched_rec.get("status") != "completed":
        return matched_skey, matched_rec, None, {
            "code": "GATE_NOT_FOUND",
            "path": "gate",
            "message": f"Gate {gate_step_or_id!r} is not completed (status={matched_rec.get('status')!r}).",
        }

    active_gid = str(out.get("gate_id") or "")
    last_dec = out.get("last_decision")
    if isinstance(last_dec, dict) and (not active_gid or last_dec.get("gate_id") == active_gid):
        dec_record = dict(last_dec)
    elif active_gid and isinstance(raw_choice, str) and raw_choice.strip():
        dec_record = {
            "gate_id": active_gid,
            "step_id": _normalize_step_base(matched_skey),
            "question": out.get("message"),
            "choice": raw_choice,
            **{k: out[k] for k in ("prompt_digest", "binding", "binding_digest", "provenance") if k in out},
        }
    else:
        return matched_skey, matched_rec, None, {
            "code": "GATE_NOT_FOUND",
            "path": "gate",
            "message": f"Gate {gate_step_or_id!r} has no persisted human decision.",
        }
    dec_record.setdefault("step_id", _normalize_step_base(matched_skey))
    return matched_skey, matched_rec, dec_record, None


def record_human_decision(
    project_root: Path,
    *,
    rel_path: str,
    decision_id: str,
    decision_kind: str,
    verdict: str | None = None,
    object_kind: str,
    object_id: str,
    version: str,
    digest_paths: Sequence[str],
    included: Sequence[str],
    excluded: Sequence[str] = (),
    run_id: str | None = None,
    gate_step_or_id: str | None = None,
    contract_id: str | None = None,
    contract_revision: str | None = None,
    signoff_granularity: str | None = None,
    prerequisites: Sequence[str] | None = None,
    rationale: str | None = None,
    actor_id: str = "human-operator",
    actor_role: str = "product_owner",
    gate_trust_anchor: Path | None = None,
) -> dict[str, Any]:
    """Deterministically serialize and validate a ``DEC-###`` human decision record from a verified completed Gate."""
    import hashlib
    import json
    import re
    from datetime import datetime, timezone

    from ..workflows.step.validate import _load_contract_check

    dc = _load_data_contracts()
    cc = _load_contract_check()
    try:
        norm = dc.validate_rel_path(rel_path)
    except ValueError as exc:
        return _fail_decision(str(rel_path), "INVALID_PATH", str(rel_path), str(exc))
    if not norm.startswith("decisions/") or not norm.lower().endswith(".json"):
        return _fail_decision(norm, "INVALID_DECISION_PATH", norm, "Human decision records must live under decisions/*.json.")

    clean_run_id = (run_id or "").strip() if isinstance(run_id, str) else ""
    clean_gate_ref = (gate_step_or_id or "").strip() if isinstance(gate_step_or_id, str) else ""
    if not clean_run_id or not clean_gate_ref or "/" in clean_run_id or "\\" in clean_run_id or ".." in clean_run_id:
        return _fail_decision(
            norm,
            "MISSING_GATE_PROVENANCE",
            "gate",
            "Recording a verified_human DEC record requires both a valid workflow --run-id and completed approving --gate.",
        )

    try:
        with FileHelper(project_root) as files:
            root = files.canonical_root
            try:
                state_bytes = files.read_bytes(f".sdd/workflows/runs/{clean_run_id}/state.json")
            except FileNotFoundError:
                return _fail_decision(norm, "GATE_NOT_FOUND", "run_id", f"Workflow run checkpoint {clean_run_id!r} does not exist.")
            state_doc = json.loads(state_bytes.decode("utf-8"))
            if not isinstance(state_doc, Mapping):
                return _fail_decision(norm, "GATE_NOT_FOUND", "run_id", "Invalid run state JSON.")

            matched_skey, matched_rec, matched_decision, gate_err = _lookup_authoritative_gate(state_doc, clean_gate_ref)
            if gate_err is not None or matched_decision is None or matched_skey is None or matched_rec is None:
                err = gate_err or {"code": "GATE_NOT_FOUND", "path": "gate", "message": "Gate not found."}
                return {"valid": False, "path": norm, "violations": [err]}

            base_step = _normalize_step_base(matched_skey)
            rule = _DECISION_GATE_RULES.get(base_step)
            if rule is None:
                return _fail_decision(norm, "GATE_KIND_MISMATCH", "gate", f"Gate step {base_step!r} does not authorize DEC records.")
            if decision_kind not in rule["kinds"]:
                return _fail_decision(
                    norm, "DECISION_KIND_MISMATCH", "decision_kind", f"Gate {base_step!r} authorizes {sorted(rule['kinds'])}, not {decision_kind!r}."
                )

            allowed_objects = (
                frozenset({"requirement_contract"})
                if (base_step == "review-spec-summary" and decision_kind == "REVIEW_APPROVAL")
                else rule["objects"]
            )
            if object_kind not in allowed_objects:
                return _fail_decision(
                    norm, "GATE_TARGET_MISMATCH", "target.object_kind", f"Gate {base_step!r} ({decision_kind}) cannot target {object_kind!r}."
                )

            persisted_choice = str(matched_decision.get("choice") or "").strip()
            excl_list = [x for x in excluded if isinstance(x, str) and x.strip()]
            incl_list = [x for x in included if isinstance(x, str) and x.strip()]
            derived_verdict: str | None = None
            derived_granularity: str | None = None
            if "exact_choices" in rule:
                derived_verdict = rule["exact_choices"].get(persisted_choice)
            elif "ci_choices" in rule:
                derived_verdict = rule["ci_choices"].get(persisted_choice.lower())
            elif "prefix_choices" in rule:
                for prefix, v_mode, gran in rule["prefix_choices"]:
                    if re.match(rf"^{re.escape(prefix)}(?:\s|$|[:,;])", persisted_choice, re.IGNORECASE):
                        derived_granularity = gran
                        derived_verdict = ("PARTIAL_APPROVE" if excl_list else "APPROVE") if v_mode == "DYNAMIC" else v_mode
                        break

            if derived_verdict is None:
                return _fail_decision(
                    norm, "GATE_DECISION_NOT_APPROVED", "gate_decision.choice", f"Gate {base_step!r} choice {persisted_choice!r} is not approving."
                )

            effective_verdict = derived_verdict if verdict in (None, "") else verdict
            if effective_verdict != derived_verdict:
                return _fail_decision(
                    norm, "GATE_VERDICT_MISMATCH", "verdict", f"Gate choice {persisted_choice!r} requires verdict={derived_verdict!r}, got {effective_verdict!r}."
                )

            effective_granularity = signoff_granularity or derived_granularity
            if derived_granularity is not None and effective_granularity != derived_granularity:
                return _fail_decision(
                    norm,
                    "SIGNOFF_GRANULARITY_MISMATCH",
                    "scope.signoff_granularity",
                    f"Gate choice {persisted_choice!r} requires signoff_granularity={derived_granularity!r}, got {effective_granularity!r}.",
                )

            gate_out = matched_rec.get("output") if isinstance(matched_rec.get("output"), dict) else {}
            gid = str(matched_decision.get("gate_id") or "")
            sid = str(matched_decision.get("step_id") or base_step)
            binding = matched_decision.get("binding") if isinstance(matched_decision.get("binding"), dict) else None
            persisted_binding_digest = (
                matched_decision.get("binding_digest") if isinstance(matched_decision.get("binding_digest"), str) else None
            )
            if binding is not None and persisted_binding_digest and compute_gate_binding_digest(binding) != persisted_binding_digest:
                return _fail_decision(norm, "STALE_GATE_DIGEST", "gate_decision.binding_digest", f"Gate {gid!r} binding_digest mismatch.")

            require_prov = bool(
                rule["require_provenance"] or gate_out.get("require_provenance") or isinstance(matched_decision.get("provenance"), dict)
            )
            prov = matched_decision.get("provenance") if isinstance(matched_decision.get("provenance"), dict) else None
            if require_prov:
                if prov is None or not isinstance(prov.get("attestation_path"), str) or not prov["attestation_path"].strip():
                    return _fail_decision(
                        norm, "UNVERIFIED_GATE_PROVENANCE", "gate_decision.provenance", f"Gate {gid!r} lacks signed attestation provenance."
                    )
                norm_att = dc.validate_rel_path(prov["attestation_path"].strip())
                try:
                    att_raw = files.read_bytes(norm_att)
                except FileNotFoundError:
                    return _fail_decision(norm, "UNVERIFIED_GATE_PROVENANCE", norm_att, f"Signed gate attestation {norm_att!r} is missing.")
                if "sha256:" + hashlib.sha256(att_raw).hexdigest() != prov.get("attestation_sha256"):
                    return _fail_decision(norm, "UNVERIFIED_GATE_PROVENANCE", norm_att, f"Signed gate attestation {norm_att!r} digest mismatch.")
                att_doc = json.loads(att_raw.decode("utf-8"))
                att_step_id = (att_doc.get("payload") or {}).get("step_id") if isinstance(att_doc, Mapping) else None
                if not isinstance(att_step_id, str) or _normalize_step_base(att_step_id) != base_step:
                    return _fail_decision(norm, "UNVERIFIED_GATE_PROVENANCE", norm_att, f"Attestation step_id {att_step_id!r} != {base_step!r}.")
                try:
                    verify_gate_attestation(
                        norm_att,
                        run_id=clean_run_id,
                        gate_id=gid,
                        step_id=att_step_id,
                        choice=persisted_choice,
                        expected_prompt_digest=matched_decision.get("prompt_digest"),
                        expected_binding=binding,
                        expected_binding_digest=persisted_binding_digest,
                        project_root=root,
                        trust_anchor=gate_trust_anchor,
                    )
                except (GateAttestationError, GateTrustAnchorError) as exc:
                    return _fail_decision(norm, "UNVERIFIED_GATE_PROVENANCE", norm_att, str(exc))

            content_digests = {
                (norm_d := dc.validate_rel_path(d_rel)): "sha256:" + hashlib.sha256(files.read_bytes(norm_d)).hexdigest()
                for d_rel in digest_paths
            }

            bound_contract_path = ""
            effective_contract_id = contract_id
            effective_contract_revision = contract_revision
            effective_prereqs = list(prerequisites) if prerequisites else []
            bound_incl: list[str] = []
            bound_excl: list[str] = []
            if binding is not None:
                raw_b_contract = binding.get("contract_path")
                if isinstance(raw_b_contract, str) and raw_b_contract.strip():
                    bound_contract_path = dc.validate_rel_path(raw_b_contract.strip())
                    if bound_contract_path not in content_digests:
                        return _fail_decision(
                            norm, "GATE_BINDING_MISMATCH", "target.content_digests", f"Gate-bound {bound_contract_path!r} missing from content_digests."
                        )
                    b_contract_doc = json.loads(files.read_bytes(bound_contract_path).decode("utf-8"))
                    if isinstance(b_contract_doc, Mapping):
                        b_cid, b_crev = b_contract_doc.get("contract_id"), b_contract_doc.get("revision")
                        if isinstance(b_cid, str) and b_cid:
                            if object_kind == "requirement_contract" and object_id != b_cid:
                                return _fail_decision(norm, "CONTRACT_MISMATCH", "target.object_id", f"Expected contract_id {b_cid!r}, got {object_id!r}.")
                            if effective_contract_id and effective_contract_id != b_cid:
                                return _fail_decision(norm, "CONTRACT_MISMATCH", "target.contract_id", f"Expected contract_id {b_cid!r}, got {effective_contract_id!r}.")
                            if object_kind == "requirement_contract" and not effective_contract_id:
                                effective_contract_id = b_cid
                        if isinstance(b_crev, str) and b_crev:
                            if (effective_contract_revision or version) != b_crev:
                                return _fail_decision(norm, "VERSION_MISMATCH", "target.version", f"Expected revision {b_crev!r}, got {(effective_contract_revision or version)!r}.")
                            if object_kind == "requirement_contract" and not effective_contract_revision:
                                effective_contract_revision = b_crev

                b_ext_digests = binding.get("content_digests")
                if isinstance(b_ext_digests, Mapping) and b_ext_digests:
                    for b_path, b_sha in b_ext_digests.items():
                        if isinstance(b_path, str) and isinstance(b_sha, str):
                            norm_bp = dc.validate_rel_path(b_path)
                            if content_digests.get(norm_bp) != b_sha:
                                return _fail_decision(
                                    norm, "STALE_GATE_DIGEST", f"target.content_digests.{norm_bp}", f"Digest mismatch for {norm_bp!r} against gate binding."
                                )

                b_rev = binding.get("contract_revision")
                if isinstance(b_rev, str) and b_rev.strip():
                    if (effective_contract_revision or version) != b_rev.strip():
                        return _fail_decision(norm, "VERSION_MISMATCH", "target.contract_revision", f"Expected gate revision {b_rev.strip()!r}.")
                elif isinstance(binding.get("version_basis"), str) and cc.REVISION_RE.fullmatch(binding["version_basis"].strip()):
                    if (effective_contract_revision or version) != binding["version_basis"].strip():
                        return _fail_decision(norm, "VERSION_MISMATCH", "target.version", f"Expected gate version_basis {binding['version_basis'].strip()!r}.")

                b_rev_path = binding.get("review_approval_path")
                if isinstance(b_rev_path, str) and b_rev_path.strip() and decision_kind == "DELIVERY_AUTHORIZATION":
                    norm_rev_p = dc.validate_rel_path(b_rev_path.strip())
                    try:
                        rev_raw = files.read_bytes(norm_rev_p)
                    except FileNotFoundError:
                        return _fail_decision(norm, "MISSING_REVIEW_APPROVAL", norm_rev_p, f"Gate-bound REVIEW_APPROVAL {norm_rev_p!r} is missing.")
                    rev_doc = json.loads(rev_raw.decode("utf-8"))
                    rev_id = rev_doc.get("decision_id") if isinstance(rev_doc, Mapping) else None
                    if isinstance(rev_id, str) and rev_id:
                        if effective_prereqs and rev_id not in effective_prereqs:
                            return _fail_decision(norm, "GATE_BINDING_MISMATCH", "prerequisites", f"Missing gate-bound REVIEW_APPROVAL {rev_id!r}.")
                        if not effective_prereqs:
                            effective_prereqs = [rev_id]

                if isinstance(binding.get("scope_included"), list):
                    bound_incl = [x.strip() for x in binding["scope_included"] if isinstance(x, str) and x.strip()]
                if isinstance(binding.get("scope_excluded"), list):
                    bound_excl = [x.strip() for x in binding["scope_excluded"] if isinstance(x, str) and x.strip()]
                if bound_excl:
                    if set(incl_list) & set(bound_excl):
                        return _fail_decision(
                            norm, "CONFLICTING_AUTHORIZATION_SCOPE", "scope.included", f"Included overlaps gate-bound exclusions: {sorted(set(incl_list) & set(bound_excl))}."
                        )
                    if not set(bound_excl).issubset(set(excl_list)):
                        return _fail_decision(norm, "GATE_SCOPE_MISMATCH", "scope.excluded", f"Excluded {excl_list} omits gate-bound exclusions {bound_excl}.")
                if bound_incl and (effective_verdict == "PARTIAL_APPROVE" or "ALL" not in bound_incl) and set(incl_list) != set(bound_incl):
                    return _fail_decision(norm, "GATE_SCOPE_MISMATCH", "scope.included", f"Included {incl_list} != gate-bound scope {bound_incl}.")

            source: dict[str, Any] = {
                "channel": "workflow_gate",
                "trust_level": "verified_human",
                "reference": f"run:{clean_run_id}:gate:{gid}",
                "run_id": clean_run_id,
                "gate_id": gid,
                "step_id": sid,
                "choice": persisted_choice,
                **{k: matched_decision[k] for k in ("prompt_digest", "binding_digest") if isinstance(matched_decision.get(k), str)},
            }
            if isinstance(prov, dict):
                if isinstance(prov.get("reference"), str) and prov["reference"]:
                    source["reference"] = prov["reference"]
                sel_ch = prov.get("selection_channel") or prov.get("channel")
                if isinstance(sel_ch, str) and sel_ch:
                    source["selection_channel"] = sel_ch
                for pk in ("verification_method", "signer", "attestation_sha256", "harness", "interaction_id", "prompt_digest", "binding_digest"):
                    if isinstance(prov.get(pk), str) and prov[pk] and pk not in source:
                        source[pk] = prov[pk]

            target: dict[str, Any] = {"object_kind": object_kind, "object_id": object_id, "version": version, "content_digests": content_digests}
            if effective_contract_id:
                target["contract_id"] = effective_contract_id
            if effective_contract_revision:
                target["contract_revision"] = effective_contract_revision

            scope_obj: dict[str, Any] = {"included": incl_list, "excluded": excl_list}
            if effective_granularity:
                scope_obj["signoff_granularity"] = effective_granularity

            doc: dict[str, Any] = {
                "schema_version": "1.0",
                "decision_id": decision_id,
                "decision_kind": decision_kind,
                "verdict": effective_verdict,
                "actor": {"actor_id": actor_id, "actor_kind": "human", "role": actor_role},
                "source": source,
                "target": target,
                "scope": scope_obj,
                "decided_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            if effective_prereqs:
                doc["prerequisites"] = effective_prereqs
            if rationale:
                doc["rationale"] = rationale

            prereq_docs: list[dict[str, Any]] = []
            if effective_prereqs and files.directory_exists("decisions"):
                wanted = set(effective_prereqs)
                for p in sorted(files.iterdir("decisions", select=lambda n: n.endswith(".json"))):
                    try:
                        cand = json.loads(files.read_bytes(p).decode("utf-8"))
                    except (OSError, ValueError):
                        continue
                    if isinstance(cand, dict) and cand.get("decision_id") in wanted:
                        prereq_docs.append(cand)

            check = cc.verify_authorization(
                root,
                doc,
                required_kind=decision_kind,
                contract_id=effective_contract_id,
                contract_revision=effective_contract_revision,
                signoff_granularity=effective_granularity,
                prerequisites=tuple(prereq_docs),
                verify_digests=True,
            )
            if not check.get("valid"):
                return {"valid": False, "path": norm, "violations": check.get("violations", [])}

            _, gate_bind_violations = cc._verify_gate_record_binding(
                root,
                gate_decision=matched_decision,
                run_id=clean_run_id,
                require_provenance=require_prov,
                expected_choices=(persisted_choice,),
                partial_choices=(persisted_choice,) if effective_verdict == "PARTIAL_APPROVE" else (),
                expected_scope=tuple(bound_incl) if (effective_verdict == "PARTIAL_APPROVE" and bound_incl) else None,
                expected_excluded=tuple(bound_excl),
                auth_doc=doc,
                contract_path=bound_contract_path,
            )
            if gate_bind_violations:
                return {"valid": False, "path": norm, "violations": gate_bind_violations}

            encoded = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            lock_rel = dc.artifact_lock_relpath(norm)
            files.mkdir(Path(lock_rel).parent, parents=True, exist_ok=True)
            with files.exclusive_lock(lock_rel):
                files.mkdir(Path(norm).parent, parents=True, exist_ok=True)
                files.write_bytes(norm, encoded, mode=0o644)
            return {
                "valid": True,
                "path": norm,
                "decision_id": decision_id,
                "decision_kind": decision_kind,
                "verdict": effective_verdict,
                "digest": "sha256:" + hashlib.sha256(encoded).hexdigest(),
                "violations": [],
            }
    except (FileHelperError, OSError, ValueError) as exc:
        return _fail_decision(norm, "WRITE_FAILED", norm, str(exc))


def write_scenario_state(
    project_root: Path,
    *,
    rel_path: str,
    scenario: str = "sdd",
    outcome: str = "",
    product_version: str = "",
    human_decision_state: str = "PENDING",
    domain_result_extra: Mapping[str, Any] | None = None,
    evidence_paths: Sequence[str] = (),
    decision_path: str | None = None,
    test_reports: Sequence[Mapping[str, Any]] | None = None,
    uat_progress: Sequence[Mapping[str, Any]] | None = None,
    payload: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically serialize and validate a fixed-format exit/closeout ``scenario-state`` JSON record."""
    import hashlib
    import json

    from ..workflows.step.validate import _load_contract_check

    dc = _load_data_contracts()
    cc = _load_contract_check()
    try:
        norm = dc.validate_rel_path(rel_path)
    except ValueError as exc:
        return {"valid": False, "path": str(rel_path), "violations": [{"code": "INVALID_PATH", "path": str(rel_path), "message": str(exc)}]}
    if not norm.lower().endswith(".json"):
        return {"valid": False, "path": norm, "violations": [{"code": "INVALID_PATH", "path": norm, "message": "State output path must end with .json."}]}

    try:
        with FileHelper(project_root) as files:
            root = files.canonical_root
            if payload is not None:
                if not isinstance(payload, Mapping):
                    return {"valid": False, "path": norm, "violations": [{"code": "INVALID_STATE_SCHEMA", "path": "state", "message": "State payload must be a JSON object."}]}
                state_doc = dict(payload)
                eff_outcome = str((state_doc.get("domain_result") or {}).get("outcome") or outcome)
                eff_ver = str(state_doc.get("product_version") or product_version)
            else:
                ev_records: list[dict[str, Any]] = []
                for ev_rel in evidence_paths:
                    norm_ev = dc.validate_rel_path(ev_rel)
                    ev_doc = json.loads(files.read_bytes(norm_ev).decode("utf-8"))
                    if isinstance(ev_doc, dict):
                        ev_records.append(ev_doc)

                domain_res: dict[str, Any] = {"outcome": outcome, "human_decision_state": human_decision_state}
                if domain_result_extra:
                    for k, v in domain_result_extra.items():
                        if k != "outcome":
                            domain_res[k] = v

                state_doc = {
                    "scenario": scenario,
                    "execution_status": "completed",
                    "product_version": product_version,
                    "human_decision_state": human_decision_state,
                    "domain_result": domain_res,
                }
                if ev_records:
                    state_doc["evidence_records"] = ev_records
                if decision_path:
                    norm_dec = dc.validate_rel_path(decision_path)
                    state_doc["human_decision"] = json.loads(files.read_bytes(norm_dec).decode("utf-8"))
                if test_reports is not None:
                    state_doc["test_reports"] = list(test_reports)
                if uat_progress is not None:
                    state_doc["uat_progress"] = list(uat_progress)
                eff_outcome = outcome
                eff_ver = product_version

            check = cc.check_state(root, state_doc, verify_files=True)
            if not check.get("valid"):
                return {"valid": False, "path": norm, "violations": check.get("violations", [])}

            encoded = (json.dumps(state_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            lock_rel = dc.artifact_lock_relpath(norm)
            files.mkdir(Path(lock_rel).parent, parents=True, exist_ok=True)
            with files.exclusive_lock(lock_rel):
                files.mkdir(Path(norm).parent, parents=True, exist_ok=True)
                files.write_bytes(norm, encoded, mode=0o644)
            return {
                "valid": True,
                "path": norm,
                "outcome": eff_outcome,
                "product_version": eff_ver,
                "digest": "sha256:" + hashlib.sha256(encoded).hexdigest(),
                "violations": [],
            }
    except (FileHelperError, OSError, ValueError) as exc:
        return {"valid": False, "path": norm, "violations": [{"code": "WRITE_FAILED", "path": norm, "message": str(exc)}]}
