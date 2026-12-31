"""Core FileHelper-backed API for structured JSON data contract reads and controlled updates.

All filesystem reads, OS locks, and atomic replacements in Core execute strictly
through :class:`sdd_workflow.file_helper.FileHelper`. Pure JSON Schema validation,
by-ID projection, and field-ownership patch logic live in ``scripts/python/data_contracts.py``.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import stat
import sys
import threading
from collections.abc import Mapping, Sequence
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

from ..file_helper import FileHelper, FileHelperError
from ..workflows.step.gate import compute_gate_binding_digest
from .install import locate_core_assets

_LOADER_LOCK = threading.Lock()
_LOADED_DATA_CONTRACTS: tuple[Path, ModuleType] | None = None

_DECISION_GATE_RULES: dict[str, dict[str, Any]] = {}


def _init_gate_rules() -> dict[str, dict[str, Any]]:
    reentry = frozenset({
        "requirement_contract", "finding", "bug_package", "acceptance_batch",
        "experiment", "refactor_proposal", "work_package",
    })
    req_objs = frozenset({
        "requirement_contract", "requirement_summary", "governance", "constitution", "architecture",
    })
    groups: tuple[tuple[tuple[str, ...], dict[str, Any]], ...] = (
        (("confirm-requirements",), {
            "kinds": frozenset({"REQUIREMENT_CONFIRMATION"}),
            "objects": req_objs,
            "exact": {"confirm-requirements": "APPROVE"},
        }),
        (("review-initial-governance", "review-feature-governance"), {
            "kinds": frozenset({"GOVERNANCE_DECISION"}),
            "objects": frozenset({"governance"}),
            "exact": {"approve-governance": "APPROVE"},
        }),
        (("review-governance-summary",), {
            "kinds": frozenset({"GOVERNANCE_DECISION"}),
            "objects": frozenset({"governance"}),
            "exact": {"confirm-spec": "APPROVE"},
        }),
        (("review-prototype", "review-spec-summary"), {
            "kinds": frozenset({"REVIEW_APPROVAL"}),
            "objects": frozenset({"requirement_contract"}),
            "exact": {"confirm-prototype": "APPROVE", "confirm-spec": "APPROVE"},
        }),
        (("reapprove-after-reverify", "upstream-reapprove-spec", "upstream-reapprove-prototype"), {
            "kinds": frozenset({"REVIEW_APPROVAL"}),
            "objects": frozenset({"requirement_contract"}),
            "exact": {"confirm-prototype": "APPROVE", "confirm-spec": "APPROVE"},
        }),
        ((
            "authorize-delivery", "authorize-after-reverify",
            "authorize-post-freeze-delivery", "authorize-upstream-delivery",
        ), {
            "kinds": frozenset({"DELIVERY_AUTHORIZATION"}),
            "objects": frozenset({"requirement_contract"}),
            "exact": {"authorize-delivery": "APPROVE"},
        }),
        ((
            "confirm-deliver-partial-auth", "confirm-reverify-partial-auth",
            "confirm-post-freeze-partial-auth", "confirm-upstream-partial-auth",
            "confirm-partial-auth",
        ), {
            "kinds": frozenset({"DELIVERY_AUTHORIZATION"}),
            "objects": frozenset({"requirement_contract"}),
            "exact": {"authorize-selected-scope": "PARTIAL_APPROVE"},
        }),
        (("confirm-expanded-partial-auth",), {
            "kinds": frozenset({"DELIVERY_AUTHORIZATION", "FIX_AUTHORIZATION"}),
            "objects": reentry,
            "exact": {"authorize-selected-scope": "PARTIAL_APPROVE"},
        }),
        (("upstream-reentry-gate",), {
            "kinds": frozenset({"DELIVERY_AUTHORIZATION", "FIX_AUTHORIZATION"}),
            "objects": reentry,
            "exact": {"authorize-expanded-scope": "APPROVE"},
        }),
        (("authorize-research-delivery",), {
            "kinds": frozenset({"REVIEW_APPROVAL", "DELIVERY_AUTHORIZATION"}),
            "objects": frozenset({"experiment", "work_package"}),
            "ci": {"approve": "APPROVE"},
        }),
        (("review-refactor-plan",), {
            "kinds": frozenset({"REFACTOR_AUTHORIZATION"}),
            "objects": frozenset({"refactor_proposal", "work_package"}),
            "ci": {"approve": "APPROVE"},
        }),
        (("confirm-cleanup-plan",), {
            "kinds": frozenset({"CLEANUP_CONFIRMATION"}),
            "objects": frozenset({"cleanup_plan", "work_package"}),
            "ci": {"confirm-plan": "APPROVE"},
        }),
        (("review-bug-triage",), {
            "kinds": frozenset({"FIX_AUTHORIZATION"}),
            "objects": frozenset({"finding", "bug_package", "acceptance_batch", "work_package"}),
            "prefix": (("approve-all", "APPROVE", None), ("approve-partial", "PARTIAL_APPROVE", None)),
        }),
        (("confirm-signoff",), {
            "kinds": frozenset({"ACCEPTANCE_SIGNOFF"}),
            "objects": frozenset({"product_release", "acceptance_batch"}),
            "prefix": (
                ("signoff-release", "APPROVE", "RELEASE"),
                ("signoff-batch", "DYNAMIC", "BATCH"),
                ("signoff-item", "DYNAMIC", "ITEM"),
            ),
        }),
        (("collect-uat-feedback",), {
            "kinds": frozenset({"ACCEPTANCE_SIGNOFF"}),
            "objects": frozenset({"product_release", "acceptance_batch"}),
            "prefix": (("confirm-and-signoff", "DYNAMIC", None),),
        }),
    )
    return {name: spec for names, spec in groups for name in names}


_DECISION_GATE_RULES.update(_init_gate_rules())


def _load_data_contracts() -> ModuleType:
    global _LOADED_DATA_CONTRACTS
    script_dir = locate_core_assets().scripts / "python"
    script_path = script_dir / "data_contracts.py"
    with _LOADER_LOCK:
        if _LOADED_DATA_CONTRACTS is not None and _LOADED_DATA_CONTRACTS[0] == script_path:
            return _LOADED_DATA_CONTRACTS[1]
        spec = importlib.util.spec_from_file_location("_sdd_core_data_contracts", script_path)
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


def _err(path: str, code: str, field: str, message: str) -> dict[str, Any]:
    return {"valid": False, "path": path, "violations": [{"code": code, "path": field, "message": message}]}


def _norm_step(step_key: str) -> str:
    return re.sub(r":\d+$", "", step_key).split(":")[-1]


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
    expected_art = dc._ARTIFACT_EXPECTED_TYPE.get(artifact_kind)
    if expected_art is None:
        return _err(str(rel_path), "INVALID_ARTIFACT_KIND", "artifact_kind", f"Unknown artifact_kind {artifact_kind!r}.")
    defaults = {"domain-rules": ".sdd/contracts/domain-rules.json", "governance": ".sdd/governance.json"}
    effective_rel = rel_path or defaults.get(artifact_kind, rel_path)
    try:
        norm = dc.validate_rel_path(effective_rel)
        with FileHelper(project_root) as files:
            root = files.canonical_root
            if artifact_kind == "governance" and norm == ".sdd/governance.json":
                from ..workflows.step.validate import _load_contract_check

                return _load_contract_check().check_engineering_governance(
                    root, require_present=True, include_document=True, read_bytes=files.read_bytes,
                )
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
        return _err(str(effective_rel), "ARTIFACT_READ_ERROR", str(effective_rel), str(exc))

    if artifact_kind == "domain-rules":
        return dc.project_domain_rules_document(loaded, project_root=root, domain_ids=domain_ids, requirement_types=requirement_types)
    if artifact_kind == "tasks":
        return dc.project_tasks_document(loaded, project_root=root, task_ids=ids, include_dependencies=include_dependencies, authorized_refs=authorized_refs, excluded_refs=excluded_refs)
    if artifact_kind == "uat":
        return dc.project_uat_document(loaded, project_root=root, uat_ids=ids, requirement_refs=requirement_refs, prototype_refs=prototype_refs)
    if artifact_kind == "contract":
        return dc.project_contract_document(loaded, project_root=root, story_ids=story_ids, req_ids=req_ids, sc_ids=sc_ids, obligation_ids=obligation_ids, anchors=anchors, scope_ids=scope_ids, domain_ids=domain_ids, include_summary=include_summary)
    if (err := dc._schema_guard(root, artifact_kind, expected_art, loaded)) is not None:
        return err
    return {"valid": True, "path": norm, "artifact": expected_art, "digest": loaded.digest, "data": loaded.doc, "violations": []}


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
) -> dict[str, Any]:
    """Perform a locked, schema-validated atomic controlled update via FileHelper."""
    dc = _load_data_contracts()
    try:
        norm = dc.validate_rel_path(rel_path)
    except ValueError as exc:
        return _err(str(rel_path), "INVALID_PATH", str(rel_path), str(exc))
    if not norm.lower().endswith(".json"):
        return _err(norm, "LEGACY_DATA_PROTOCOL", norm, f"Structured JSON path required, got {norm!r}.")

    lock_rel = dc.artifact_lock_relpath(norm)
    try:
        with FileHelper(project_root) as files:
            root = files.canonical_root

            def _list_subdirs(rel_dir: str) -> list[str]:
                try:
                    nd = dc.validate_rel_path(rel_dir)
                except ValueError:
                    return []
                if not files.directory_exists(nd):
                    return []
                return sorted(
                    e.name for e in files.iterdir(nd)
                    if stat.S_ISDIR(files.stat(e).st_mode)
                )

            def _list_json_files(rel_dir: str) -> list[str]:
                try:
                    nd = "." if rel_dir in {"", "."} else dc.validate_rel_path(rel_dir)
                except ValueError:
                    return []
                if nd != "." and not files.directory_exists(nd):
                    return []
                return sorted(
                    e.name if nd == "." else f"{nd}/{e.name}"
                    for e in files.iterdir(nd, select=lambda n: n.lower().endswith(".json"))
                    if stat.S_ISREG(files.stat(e).st_mode)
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
                )
                if not prepared["valid"]:
                    return prepared
                candidate_bytes = prepared.pop("candidate_bytes")
                if prepared["changed"]:
                    files.mkdir(Path(norm).parent, parents=True, exist_ok=True)
                    files.write_bytes(norm, candidate_bytes, mode=0o644)
                return prepared
    except (FileHelperError, OSError, ValueError) as exc:
        return _err(norm, "WRITE_FAILED", norm, str(exc))


def _lookup_authoritative_gate(
    state_doc: Mapping[str, Any], gate_step_or_id: str,
) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, str] | None]:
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

    matched_skey = matched_rec = None
    stale_match = False
    for skey, srec in candidates:
        out = srec.get("output") if isinstance(srec.get("output"), dict) else {}
        active_gid = out.get("gate_id")
        if gate_step_or_id in (skey, _norm_step(skey)) or (isinstance(active_gid, str) and gate_step_or_id == active_gid):
            matched_skey, matched_rec = skey, srec
        elif any(isinstance(h, dict) and h.get("gate_id") == gate_step_or_id for h in (out.get("decisions") or ())):
            stale_match = True

    if matched_rec is None or matched_skey is None:
        code = "STALE_GATE_RECORD" if stale_match else "GATE_NOT_FOUND"
        return None, None, None, {"code": code, "path": "gate", "message": f"No active completed gate matching {gate_step_or_id!r}."}
    out = matched_rec.get("output") if isinstance(matched_rec.get("output"), dict) else {}
    raw_choice = out.get("choice")
    if out.get("aborted") is True or (isinstance(raw_choice, str) and raw_choice.strip().lower() in {"reject", "abort"}):
        return matched_skey, matched_rec, None, {"code": "GATE_DECISION_NOT_APPROVED", "path": "gate_decision.choice", "message": f"Gate {gate_step_or_id!r} was rejected or aborted."}
    if matched_rec.get("status") != "completed":
        return matched_skey, matched_rec, None, {"code": "GATE_NOT_FOUND", "path": "gate", "message": f"Gate {gate_step_or_id!r} is not completed."}
    active_gid = str(out.get("gate_id") or "")
    last_dec = out.get("last_decision")
    if isinstance(last_dec, dict) and (not active_gid or last_dec.get("gate_id") == active_gid):
        dec = dict(last_dec)
    elif active_gid and isinstance(raw_choice, str) and raw_choice.strip():
        dec = {"gate_id": active_gid, "step_id": _norm_step(matched_skey), "question": out.get("message"), "choice": raw_choice, **{k: out[k] for k in ("prompt_digest", "binding", "binding_digest") if k in out}}
    else:
        return matched_skey, matched_rec, None, {"code": "GATE_NOT_FOUND", "path": "gate", "message": f"Gate {gate_step_or_id!r} has no persisted decision."}
    dec.setdefault("step_id", _norm_step(matched_skey))
    return matched_skey, matched_rec, dec, None


def _allocate_decision_target(
    files: FileHelper, *, run_id: str, gate_id: str, decision_kind: str, rel_path: str, decision_id: str,
) -> tuple[str, str]:
    existing: list[tuple[int, str, dict[str, Any]]] = []
    if files.directory_exists("decisions"):
        for entry in sorted(files.iterdir("decisions", select=lambda n: n.lower().endswith(".json"))):
            rel = f"decisions/{entry.name}"
            try:
                doc = json.loads(files.read_bytes(rel).decode("utf-8"))
            except (FileHelperError, OSError, ValueError):
                continue
            if not isinstance(doc, dict):
                continue
            src = doc.get("source") if isinstance(doc.get("source"), dict) else {}
            if run_id and gate_id and src.get("run_id") == run_id and src.get("gate_id") == gate_id and doc.get("decision_kind") == decision_kind:
                if isinstance(doc.get("decision_id"), str):
                    return rel, doc["decision_id"]
            m = re.fullmatch(r"DEC-([0-9]+)", str(doc.get("decision_id") or ""))
            if m:
                existing.append((int(m.group(1)), rel, doc))
    if rel_path and decision_id:
        return rel_path, decision_id
    # A crash may have published only the receipt. Keep all its reserved IDs
    # unavailable to other decisions until the original gate is replayed.
    highest = max((n for n, _, _ in existing), default=0)
    if files.directory_exists("decisions/events"):
        for path in files.iterdir("decisions/events", select=lambda name: name.endswith(".json")):
            receipt = json.loads(files.read_bytes(path))
            for reserved in receipt.get("records", {}):
                if m := re.fullmatch(r"decisions/DEC-([0-9]+)\.json", reserved):
                    highest = max(highest, int(m.group(1)))
    next_num = highest + 1
    did = decision_id or f"DEC-{next_num:03d}"
    return rel_path or f"decisions/{did}.json", did


def _signed_ledger(raw: bytes, entry: dict, feedback: dict, gate_id: str, decision_id: str, selected: set[str]) -> bytes:
    """Prepare the final bytes without exposing acceptance before the decision."""
    ledger = json.loads(raw)
    current = ledger["rounds"][-1]
    if (not isinstance(current, dict) or not isinstance(current.get("uat_progress"), list)
            or current.get("product_version") != entry["product_version"]
            or current.get("contract_revision") != entry["contract_revision"]
            or (current.get("round_id") != feedback.get("round_id") if feedback else current.get("gate_id") != gate_id)
            or current.get("signoff_refs") not in ([], [decision_id])):
        raise ValueError("STALE_GATE_DIGEST: the reviewed round is no longer current.")
    rows = {row.get("uat_id"): row for row in current["uat_progress"] if isinstance(row, dict)}
    for uid in selected:
        if rows.get(uid, {}).get("status") not in {"FEEDBACK_PASSED", "ACCEPTED"}:
            raise ValueError("UNRESOLVED_ACCEPTANCE_ITEMS: sign off only passed scenarios.")
        rows[uid]["status"] = "ACCEPTED"
    current["signoff_refs"] = [decision_id]
    return (json.dumps(ledger, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def record_human_decision(
    project_root: Path,
    *,
    rel_path: str = "",
    decision_id: str = "",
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
    gate_decision: Mapping[str, Any] | None = None,
    contract_id: str | None = None,
    contract_revision: str | None = None,
    signoff_granularity: str | None = None,
    prerequisites: Sequence[str] | None = None,
    rationale: str | None = None,
    actor_id: str = "human-operator",
    actor_role: str = "product_owner",
) -> dict[str, Any]:
    """Deterministically serialize and validate a ``DEC-###.json`` record from a settled Gate."""
    from ..workflows.step.validate import _load_contract_check

    dc = _load_data_contracts()
    cc = _load_contract_check()
    clean_run_id = (run_id or "").strip() if isinstance(run_id, str) else ""
    clean_gate_ref = (gate_step_or_id or "").strip() if isinstance(gate_step_or_id, str) else ""
    if gate_decision is None and (not clean_run_id or not clean_gate_ref or "/" in clean_run_id or "\\" in clean_run_id or ".." in clean_run_id):
        return _err(str(rel_path or "decisions/"), "MISSING_GATE_PROVENANCE", "gate", "Recording a DEC record requires a valid workflow run_id and completed approving gate.")

    try:
        with FileHelper(project_root) as files, ExitStack() as locks:
            root = files.canonical_root
            if gate_decision is not None:
                matched_decision = dict(gate_decision)
                base_step = _norm_step(str(matched_decision.get("step_id") or clean_gate_ref))
            else:
                try:
                    state_doc = json.loads(files.read_bytes(f".sdd/workflows/runs/{clean_run_id}/state.json").decode("utf-8"))
                except FileNotFoundError:
                    return _err(str(rel_path or "decisions/"), "GATE_NOT_FOUND", "run_id", f"Workflow run {clean_run_id!r} does not exist.")
                matched_skey, _rec, found, gate_err = _lookup_authoritative_gate(state_doc, clean_gate_ref)
                if gate_err or found is None or matched_skey is None:
                    return {"valid": False, "path": str(rel_path), "violations": [gate_err or {"code": "GATE_NOT_FOUND", "path": "gate", "message": "Gate not found."}]}
                matched_decision = found
                base_step = _norm_step(matched_skey)

            rule = _DECISION_GATE_RULES.get(base_step)
            if rule is None:
                return _err(str(rel_path), "GATE_KIND_MISMATCH", "gate", f"Gate step {base_step!r} does not authorize DEC records.")
            if decision_kind not in rule["kinds"]:
                return _err(str(rel_path), "DECISION_KIND_MISMATCH", "decision_kind", f"Gate {base_step!r} authorizes {sorted(rule['kinds'])}, not {decision_kind!r}.")
            allowed_objects = rule["objects"]
            if object_kind not in allowed_objects:
                return _err(str(rel_path), "GATE_TARGET_MISMATCH", "target.object_kind", f"Gate {base_step!r} ({decision_kind}) cannot target {object_kind!r}.")

            persisted_choice = str(matched_decision.get("choice") or "").strip()
            incl_list = [x for x in included if isinstance(x, str) and x.strip()]
            excl_list = [x for x in excluded if isinstance(x, str) and x.strip()]
            derived_verdict: str | None = None
            derived_granularity: str | None = None
            if "exact" in rule:
                derived_verdict = rule["exact"].get(persisted_choice)
            elif "ci" in rule:
                derived_verdict = rule["ci"].get(persisted_choice.lower())
            elif "prefix" in rule:
                for pfx, vmode, gran in rule["prefix"]:
                    if re.match(rf"^{re.escape(pfx)}(?:\s|$|[:,;])", persisted_choice, re.IGNORECASE):
                        derived_granularity = gran
                        derived_verdict = ("PARTIAL_APPROVE" if excl_list else "APPROVE") if vmode == "DYNAMIC" else vmode
                        break
            if derived_verdict is None:
                return _err(str(rel_path), "GATE_DECISION_NOT_APPROVED", "gate_decision.choice", f"Gate {base_step!r} choice {persisted_choice!r} is not approving.")
            effective_verdict = derived_verdict if verdict in (None, "") else verdict
            if effective_verdict != derived_verdict:
                return _err(str(rel_path), "GATE_VERDICT_MISMATCH", "verdict", f"Choice {persisted_choice!r} requires verdict={derived_verdict!r}, got {effective_verdict!r}.")
            effective_granularity = signoff_granularity or derived_granularity
            if derived_granularity is not None and effective_granularity != derived_granularity:
                return _err(str(rel_path), "SIGNOFF_GRANULARITY_MISMATCH", "scope.signoff_granularity", f"Choice {persisted_choice!r} requires signoff_granularity={derived_granularity!r}.")

            gid = str(matched_decision.get("gate_id") or "")
            binding = matched_decision.get("binding") if isinstance(matched_decision.get("binding"), dict) else None
            b_digest = matched_decision.get("binding_digest") if isinstance(matched_decision.get("binding_digest"), str) else None
            if binding is not None and b_digest and compute_gate_binding_digest(binding) != b_digest:
                return _err(str(rel_path), "STALE_GATE_DIGEST", "gate_decision.binding_digest", f"Gate {gid!r} binding_digest mismatch.")

            target_rel, eff_dec_id = _allocate_decision_target(
                files, run_id=clean_run_id, gate_id=gid, decision_kind=decision_kind, rel_path=rel_path, decision_id=decision_id,
            )
            norm = dc.validate_rel_path(target_rel)
            if not norm.startswith("decisions/") or not norm.lower().endswith(".json"):
                return _err(norm, "INVALID_DECISION_PATH", norm, "Human decision records must live under decisions/*.json.")

            entry = (binding or {}).get("acceptance") if decision_kind == "ACCEPTANCE_SIGNOFF" else None
            signed = None
            if entry:
                ledger_path = dc.validate_rel_path(entry["acceptance_path"])
                lock = dc.artifact_lock_relpath(ledger_path)
                files.mkdir(Path(lock).parent, parents=True, exist_ok=True)
                locks.enter_context(files.exclusive_lock(lock))
            content_digests: dict[str, str] = {}
            for d in digest_paths:
                nd = dc.validate_rel_path(d)
                content_digests[nd] = "sha256:" + hashlib.sha256(files.read_bytes(nd)).hexdigest()
            if not content_digests and decision_kind == "REQUIREMENT_CONFIRMATION":
                try:
                    gov_raw = files.read_bytes(".sdd/governance.json")
                    content_digests[".sdd/governance.json"] = "sha256:" + hashlib.sha256(gov_raw).hexdigest()
                except FileNotFoundError:
                    pd = matched_decision.get("prompt_digest")
                    if isinstance(pd, str) and pd:
                        content_digests["prompt_digest"] = pd
            elif decision_kind == "GOVERNANCE_DECISION":
                pd = matched_decision.get("prompt_digest")
                if isinstance(pd, str) and pd:
                    content_digests["prompt_digest"] = pd
                if isinstance(b_digest, str) and b_digest:
                    content_digests["binding_digest"] = b_digest
            effective_cid = contract_id
            effective_crev = contract_revision
            effective_prereqs = list(prerequisites) if prerequisites else []

            if "review_context" in (binding or {}):
                if base_step == "review-prototype":
                    return _err(norm, "GATE_KIND_MISMATCH", "binding", "Use the complete review event.")
                if (binding["review_context"] != cc.review_context(root)
                        or list(content_digests.values()) != [binding["target_digest"]]):
                    return _err(norm, "STALE_GATE_DIGEST", "target", "Repeat QA against the current package and policy.")
                if decision_kind == "REFACTOR_AUTHORIZATION":
                    path = next(iter(content_digests))
                    package = dc.load_strict_json_bytes(files.read_bytes(path))
                    if dc.refactor_errors(root, path, package) or (object_id, version) != (package["package_id"], package["revision"]):
                        return _err(norm, "GATE_BINDING_MISMATCH", path, "Use the reviewed package and revision.")
                    for rel, expected in package["content_digests"].items():
                        if dc.sha256_bytes(files.read_bytes(dc.validate_rel_path(rel))) != expected:
                            return _err(norm, "STALE_GATE_DIGEST", rel, "Reviewed package input changed.")
                        content_digests[rel] = expected
            if entry:
                if ((object_id, contract_id, contract_revision, version)
                        != (entry["contract_id"], entry["contract_id"], entry["contract_revision"], entry["product_version"])):
                    return _err(norm, "STALE_GATE_DIGEST", "acceptance", "Signoff target changed.")
                for rel, expected in entry["reviewed_inputs"].items():
                    if dc.sha256_bytes(files.read_bytes(rel)) != expected:
                        return _err(norm, "STALE_GATE_DIGEST", rel, "Repeat acceptance against the current build.")
                    content_digests[rel] = expected
                feedback = binding.get("round", {})
                selected = cc.validate_uat_signoff(
                    root, entry, persisted_choice, incl_list, excl_list, effective_granularity, content_digests,
                )
                raw = files.read_bytes(ledger_path)
                signed = _signed_ledger(raw, entry, feedback, gid, eff_dec_id, selected)
                if feedback and feedback.get("ledger_digest") != dc.sha256_bytes(raw) and raw != signed:
                    return _err(norm, "STALE_GATE_DIGEST", "acceptance", "Feedback changed before signoff.")
            if binding is not None:
                b_contract = binding.get("contract_path") if object_kind != "governance" else None
                if isinstance(b_contract, str) and b_contract.strip():
                    bcp = dc.validate_rel_path(b_contract.strip())
                    if bcp not in content_digests:
                        return _err(norm, "GATE_BINDING_MISMATCH", "target.content_digests", f"Gate-bound {bcp!r} missing from content_digests.")
                    b_doc = json.loads(files.read_bytes(bcp).decode("utf-8"))
                    if isinstance(b_doc, Mapping):
                        bcid, bcrev = b_doc.get("contract_id"), b_doc.get("revision")
                        if isinstance(bcid, str) and bcid:
                            if object_kind == "requirement_contract" and not object_id:
                                object_id = bcid
                            if object_kind == "requirement_contract" and object_id != bcid:
                                return _err(norm, "CONTRACT_MISMATCH", "target.object_id", f"Expected contract_id {bcid!r}, got {object_id!r}.")
                            effective_cid = effective_cid or (bcid if object_kind == "requirement_contract" else None)
                        if isinstance(bcrev, str) and bcrev:
                            if not version and not effective_crev:
                                version = bcrev
                            if (effective_crev or version) != bcrev:
                                return _err(norm, "VERSION_MISMATCH", "target.version", f"Expected revision {bcrev!r}, got {(effective_crev or version)!r}.")
                            effective_crev = effective_crev or (bcrev if object_kind == "requirement_contract" else None)
                if isinstance(binding.get("content_digests"), Mapping):
                    for bp, bsha in binding["content_digests"].items():
                        if isinstance(bp, str) and isinstance(bsha, str) and content_digests.get(dc.validate_rel_path(bp)) != bsha:
                            return _err(norm, "STALE_GATE_DIGEST", f"target.content_digests.{bp}", f"Digest mismatch for {bp!r}.")
                if object_kind != "governance" and isinstance(binding.get("scope_excluded"), list):
                    b_excl = [x.strip() for x in binding["scope_excluded"] if isinstance(x, str) and x.strip()]
                    if set(incl_list) & set(b_excl):
                        return _err(norm, "CONFLICTING_AUTHORIZATION_SCOPE", "scope.included", "Included overlaps gate-bound exclusions.")
                    if not set(b_excl).issubset(set(excl_list)):
                        return _err(norm, "GATE_SCOPE_MISMATCH", "scope.excluded", "Excluded omits gate-bound exclusions.")
                if object_kind != "governance" and isinstance(binding.get("scope_included"), list):
                    b_incl = [x.strip() for x in binding["scope_included"] if isinstance(x, str) and x.strip()]
                    if b_incl and (effective_verdict == "PARTIAL_APPROVE" or "ALL" not in b_incl) and set(incl_list) != set(b_incl):
                        return _err(norm, "GATE_SCOPE_MISMATCH", "scope.included", f"Included {incl_list} != gate-bound scope {b_incl}.")
                b_rev_path = binding.get("review_approval_path")
                rev_doc: Mapping[str, Any] | None = None
                if isinstance(b_rev_path, str) and b_rev_path.strip() and decision_kind == "DELIVERY_AUTHORIZATION":
                    loaded_rev = json.loads(files.read_bytes(dc.validate_rel_path(b_rev_path.strip())).decode("utf-8"))
                    if isinstance(loaded_rev, Mapping):
                        rev_doc = loaded_rev
                elif not effective_prereqs and decision_kind == "DELIVERY_AUTHORIZATION" and object_kind == "requirement_contract" and files.directory_exists("decisions"):
                    for p in reversed(sorted(files.iterdir("decisions", select=lambda n: n.lower().endswith(".json")))):
                        try:
                            cand = json.loads(files.read_bytes(p).decode("utf-8"))
                        except (OSError, ValueError):
                            continue
                        if not isinstance(cand, Mapping) or cand.get("decision_kind") != "REVIEW_APPROVAL" or cand.get("verdict") != "APPROVE":
                            continue
                        ct = cand.get("target") if isinstance(cand.get("target"), Mapping) else {}
                        if (ct.get("contract_id") or ct.get("object_id")) == (effective_cid or object_id) and (ct.get("contract_revision") or ct.get("version")) == (effective_crev or version):
                            rev_doc = cand
                            break
                if rev_doc is not None and decision_kind == "DELIVERY_AUTHORIZATION":
                    rev_id = rev_doc.get("decision_id")
                    if isinstance(rev_id, str) and rev_id and not effective_prereqs:
                        effective_prereqs = [rev_id]
                    rev_target = rev_doc.get("target") if isinstance(rev_doc.get("target"), Mapping) else {}
                    rev_digs = rev_target.get("content_digests")
                    if isinstance(rev_digs, Mapping):
                        for rp in rev_digs:
                            if isinstance(rp, str) and rp.strip():
                                nrp = dc.validate_rel_path(rp.strip())
                                if nrp not in content_digests:
                                    content_digests[nrp] = "sha256:" + hashlib.sha256(files.read_bytes(nrp)).hexdigest()
                    rev_scope = rev_doc.get("scope") if isinstance(rev_doc.get("scope"), Mapping) else {}
                    _id_pat = re.compile(r"^(?:(?:SCOPE|FR|SC|UAT|OBL|F|EXP|REF)-[0-9]+|US[0-9]+|proto:\S+)$")
                    rev_inc = [x.strip() for x in (rev_scope.get("included") or ()) if isinstance(x, str) and x.strip()]
                    if incl_list == ["ALL"] and rev_inc and "ALL" not in rev_inc and all(_id_pat.fullmatch(x) for x in rev_inc):
                        incl_list = rev_inc
                    rev_exc = [x.strip() for x in (rev_scope.get("excluded") or ()) if isinstance(x, str) and x.strip()]
                    excl_list = list(dict.fromkeys([*excl_list, *rev_exc]))

            source: dict[str, Any] = {
                "channel": "workflow_gate",
                "trust_level": "verified_human",
                "reference": f"run:{clean_run_id}:gate:{gid}" if clean_run_id else f"gate:{gid}",
                "run_id": clean_run_id or "in-memory",
                "gate_id": gid,
                "step_id": base_step,
                "choice": persisted_choice,
                **{k: matched_decision[k] for k in ("prompt_digest", "binding_digest") if isinstance(matched_decision.get(k), str)},
            }
            target: dict[str, Any] = {"object_kind": object_kind, "object_id": object_id, "version": version, "content_digests": content_digests}
            if decision_kind == "GOVERNANCE_DECISION":
                proposal = (binding or {}).get("governance_proposal") or (binding or {}).get("proposal")
                if not b_digest or not isinstance(proposal, dict) or proposal.get("outcome") != "PROPOSAL_READY":
                    return _err(norm, "MISSING_GOVERNANCE_PROPOSAL", "binding", "Review a complete governance proposal.")
                candidate = proposal.get("candidate")
                errors = cc.validate_governance_policy(root, candidate)
                if errors:
                    return {"valid": False, "path": norm, "violations": errors}
                live = cc.check_engineering_governance(root)
                if live["status"] not in {"UNRATIFIED", "RATIFIED"} or live["fingerprint"] != binding.get("governance_fingerprint"):
                    return _err(norm, "GOVERNANCE_BASELINE_CHANGED", "binding", "Re-propose against the current governance baseline.")
                if (object_kind != "governance" or object_id != "project-governance" or candidate["version"] != version
                        or proposal.get("target_version") != version or effective_verdict != "APPROVE" or incl_list != ["ALL"] or excl_list):
                    return _err(norm, "GOVERNANCE_PROPOSAL_MISMATCH", "target", "Approval must cover the complete proposed charter.")
                target.update(governance_digest=cc.governance_digest(candidate), baseline_fingerprint=live["fingerprint"])
            if decision_kind == "REFACTOR_AUTHORIZATION":
                target["workspace"] = cc.authorization_workspace(root, next(iter(content_digests)))
            if effective_cid:
                target["contract_id"] = effective_cid
            if effective_crev:
                target["contract_revision"] = effective_crev
            scope_obj: dict[str, Any] = {"included": incl_list, "excluded": excl_list}
            if effective_granularity:
                scope_obj["signoff_granularity"] = effective_granularity

            doc: dict[str, Any] = {
                "schema_version": "1.0",
                "decision_id": eff_dec_id,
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
                root, doc, required_kind=decision_kind, contract_id=effective_cid, contract_revision=effective_crev,
                signoff_granularity=effective_granularity, prerequisites=tuple(prereq_docs), verify_digests=True,
            )
            if not check.get("valid"):
                return {"valid": False, "path": norm, "violations": check.get("violations", [])}

            # Verify against live feedback first. Bind the decision to the bytes
            # published immediately afterwards, under the same ledger lock.
            if signed is not None:
                content_digests[ledger_path] = dc.sha256_bytes(signed)
            encoded = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            lock_rel = dc.artifact_lock_relpath(norm)
            files.mkdir(Path(lock_rel).parent, parents=True, exist_ok=True)
            with files.exclusive_lock(lock_rel):
                files.mkdir(Path(norm).parent, parents=True, exist_ok=True)
                try:
                    original = files.read_bytes(norm)
                except FileNotFoundError:
                    if signed is not None and raw == signed:
                        return _err(norm, "STALE_GATE_DIGEST", "acceptance", "Finalized round lacks its decision.")
                    files.write_bytes(norm, encoded, mode=0o644)
                else:
                    prior = json.loads(original)
                    if not isinstance(prior, dict) or {**prior, "decided_at": doc["decided_at"]} != doc:
                        return _err(norm, "DECISION_CONFLICT", norm, "A different decision already owns this record.")
                    encoded = original
                if signed is not None and signed != raw:
                    files.write_bytes(ledger_path, signed, mode=0o644)
            return {
                **({"ledger_digest": content_digests[ledger_path]} if signed is not None else {}),
                "valid": True, "path": norm, "decision_id": eff_dec_id, "decision_kind": decision_kind,
                "verdict": effective_verdict, "digest": "sha256:" + hashlib.sha256(encoded).hexdigest(), "violations": [],
            }
    except (FileHelperError, OSError, ValueError) as exc:
        return _err(str(rel_path), "WRITE_FAILED", str(rel_path), str(exc))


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
    """Deterministically serialize and validate a ``scenario-state`` JSON record."""
    from ..workflows.step.validate import _load_contract_check

    dc = _load_data_contracts()
    cc = _load_contract_check()
    try:
        norm = dc.validate_rel_path(rel_path)
    except ValueError as exc:
        return _err(str(rel_path), "INVALID_PATH", str(rel_path), str(exc))
    if not norm.lower().endswith(".json"):
        return _err(norm, "INVALID_PATH", norm, "State output path must end with .json.")
    try:
        with FileHelper(project_root) as files:
            root = files.canonical_root
            if payload is not None:
                if not isinstance(payload, Mapping):
                    return _err(norm, "INVALID_STATE_SCHEMA", "state", "State payload must be a JSON object.")
                state_doc = dict(payload)
                eff_outcome = str((state_doc.get("domain_result") or {}).get("outcome") or outcome)
                eff_ver = str(state_doc.get("product_version") or product_version)
            else:
                ev_records = [
                    d for ev_rel in evidence_paths
                    if isinstance(d := json.loads(files.read_bytes(dc.validate_rel_path(ev_rel)).decode("utf-8")), dict)
                ]
                domain_res: dict[str, Any] = {"outcome": outcome, "human_decision_state": human_decision_state}
                if domain_result_extra:
                    for k, v in domain_result_extra.items():
                        if k != "outcome":
                            domain_res[k] = v
                state_doc = {
                    "scenario": scenario, "execution_status": "completed", "product_version": product_version,
                    "human_decision_state": human_decision_state, "domain_result": domain_res,
                }
                if ev_records:
                    state_doc["evidence_records"] = ev_records
                if decision_path:
                    state_doc["human_decision"] = json.loads(files.read_bytes(dc.validate_rel_path(decision_path)).decode("utf-8"))
                if test_reports is not None:
                    state_doc["test_reports"] = list(test_reports)
                if uat_progress is not None:
                    state_doc["uat_progress"] = list(uat_progress)
                eff_outcome, eff_ver = outcome, product_version

            check = cc.check_state(root, state_doc, verify_files=True)
            if not check.get("valid"):
                return {"valid": False, "path": norm, "violations": check.get("violations", [])}
            admission = cc.check_engineering_governance(root, require_ratified=True)
            if not admission["usable"]:
                return {"path": norm, **admission}
            encoded = (json.dumps(state_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            lock_rel = dc.artifact_lock_relpath(norm)
            files.mkdir(Path(lock_rel).parent, parents=True, exist_ok=True)
            with files.exclusive_lock(lock_rel):
                files.mkdir(Path(norm).parent, parents=True, exist_ok=True)
                files.write_bytes(norm, encoded, mode=0o644)
            return {"valid": True, "path": norm, "outcome": eff_outcome, "product_version": eff_ver, "digest": "sha256:" + hashlib.sha256(encoded).hexdigest(), "violations": []}
    except (FileHelperError, OSError, ValueError) as exc:
        return _err(norm, "WRITE_FAILED", norm, str(exc))
