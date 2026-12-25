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
from ..workflows.step.gate.attestation import verify_gate_attestation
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


def record_human_decision(
    project_root: Path,
    *,
    rel_path: str,
    decision_id: str,
    decision_kind: str,
    verdict: str,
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
) -> dict[str, Any]:
    """Deterministically serialize and validate a ``DEC-###`` human decision record from live digests and run gate provenance."""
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
        return {"valid": False, "path": str(rel_path), "violations": [{"code": "INVALID_PATH", "path": str(rel_path), "message": str(exc)}]}
    if not norm.startswith("decisions/") or not norm.lower().endswith(".json"):
        return {
            "valid": False,
            "path": norm,
            "violations": [{"code": "INVALID_DECISION_PATH", "path": norm, "message": "Human decision records must live under decisions/*.json."}],
        }

    try:
        with FileHelper(project_root) as files:
            root = files.canonical_root
            content_digests: dict[str, str] = {}
            for d_rel in digest_paths:
                norm_d = dc.validate_rel_path(d_rel)
                raw_bytes = files.read_bytes(norm_d)
                content_digests[norm_d] = "sha256:" + hashlib.sha256(raw_bytes).hexdigest()

            source: dict[str, Any] = {
                "channel": "workflow_gate",
                "trust_level": "verified_human",
                "reference": f"gate:{gate_step_or_id or decision_id}",
            }
            if run_id:
                state_raw = files.read_bytes(f".sdd/workflows/runs/{run_id}/state.json")
                state_doc = json.loads(state_raw.decode("utf-8"))
                sr = state_doc.get("step_results") or {}
                matched_decision: dict[str, Any] | None = None
                for skey, srec in sr.items():
                    out = (srec or {}).get("output") or {}
                    last_dec = out.get("last_decision")
                    if not isinstance(last_dec, dict):
                        continue
                    base_step = re.sub(r":\d+$", "", skey).split(":")[-1]
                    if gate_step_or_id in (None, "", skey, base_step, last_dec.get("gate_id")):
                        matched_decision = last_dec
                        if gate_step_or_id:
                            break
                if matched_decision is None:
                    return {
                        "valid": False,
                        "path": norm,
                        "violations": [{"code": "GATE_NOT_FOUND", "path": "gate", "message": f"No settled gate matching {gate_step_or_id!r} in run {run_id!r}."}],
                    }
                gid = str(matched_decision.get("gate_id") or "")
                sid = str(matched_decision.get("step_id") or gate_step_or_id or "")
                source.update(
                    reference=f"run:{run_id}:gate:{gid}",
                    run_id=run_id,
                    gate_id=gid,
                    step_id=sid,
                    choice=str(matched_decision.get("choice") or ""),
                )
                for opt_k in ("prompt_digest", "binding_digest"):
                    if isinstance(matched_decision.get(opt_k), str):
                        source[opt_k] = matched_decision[opt_k]
                prov = matched_decision.get("provenance")
                if isinstance(prov, dict):
                    if isinstance(prov.get("reference"), str) and prov["reference"]:
                        source["reference"] = prov["reference"]
                    sel_ch = prov.get("selection_channel") or prov.get("channel")
                    if isinstance(sel_ch, str) and sel_ch:
                        source["selection_channel"] = sel_ch
                    for pk in ("verification_method", "signer", "attestation_sha256", "harness", "interaction_id", "prompt_digest", "binding_digest"):
                        if isinstance(prov.get(pk), str) and prov[pk] and pk not in source:
                            source[pk] = prov[pk]

            target: dict[str, Any] = {
                "object_kind": object_kind,
                "object_id": object_id,
                "version": version,
                "content_digests": content_digests,
            }
            if contract_id:
                target["contract_id"] = contract_id
            if contract_revision:
                target["contract_revision"] = contract_revision

            scope_obj: dict[str, Any] = {
                "included": list(included),
                "excluded": list(excluded),
            }
            if signoff_granularity:
                scope_obj["signoff_granularity"] = signoff_granularity

            doc: dict[str, Any] = {
                "schema_version": "1.0",
                "decision_id": decision_id,
                "decision_kind": decision_kind,
                "verdict": verdict,
                "actor": {"actor_id": actor_id, "actor_kind": "human", "role": actor_role},
                "source": source,
                "target": target,
                "scope": scope_obj,
                "decided_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            if prerequisites:
                doc["prerequisites"] = list(prerequisites)
            if rationale:
                doc["rationale"] = rationale

            prereq_docs: list[dict[str, Any]] = []
            if prerequisites and files.directory_exists("decisions"):
                wanted = set(prerequisites)
                for p in sorted(files.iterdir("decisions", select=lambda n: n.endswith(".json"))):
                    try:
                        cand = json.loads(files.read_bytes(p).decode("utf-8"))
                    except (OSError, ValueError):
                        continue
                    if isinstance(cand, dict) and cand.get("decision_id") in wanted:
                        prereq_docs.append(cand)

            if verdict not in cc.DECISION_VERDICTS:
                return {
                    "valid": False,
                    "path": norm,
                    "violations": [{"code": "INVALID_DECISION_SCHEMA", "path": "verdict", "message": f"Unknown verdict: {verdict!r}."}],
                }
            probe_doc = doc if verdict in {"APPROVE", "PARTIAL_APPROVE"} else {**doc, "verdict": "APPROVE"}
            check = cc.verify_authorization(root, probe_doc, prerequisites=tuple(prereq_docs), verify_digests=True)
            if not check.get("valid"):
                return {"valid": False, "path": norm, "violations": check.get("violations", [])}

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
                "digest": "sha256:" + hashlib.sha256(encoded).hexdigest(),
                "violations": [],
            }
    except (FileHelperError, OSError, ValueError) as exc:
        return {"valid": False, "path": norm, "violations": [{"code": "WRITE_FAILED", "path": norm, "message": str(exc)}]}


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
