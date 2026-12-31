#!/usr/bin/env python3
"""Read-only deterministic validator for SDD five-scenario contracts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _import_common():
    sys.dont_write_bytecode = True
    try:
        import common
    except ImportError:  # pragma: no cover - direct import via ValidateStep/unusual cwd
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import common
    return common


def _import_data_contracts():
    sys.dont_write_bytecode = True
    try:
        import data_contracts
    except ImportError:  # pragma: no cover - direct import via ValidateStep/unusual cwd
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import data_contracts
    return data_contracts


CONTRACT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
REVISION_RE = re.compile(r"^v[1-9][0-9]*$")
US_RE = re.compile(r"^US[1-9][0-9]*$")
FR_RE = re.compile(r"^FR-[0-9]{3,}$")
SC_RE = re.compile(r"^SC-[0-9]{3,}$")
UAT_RE = re.compile(r"^UAT-[0-9]{3,}$")
PROTO_ANCHOR_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]*$")
TASK_RE = re.compile(r"^T[0-9]{3,}$")
FINDING_RE = re.compile(r"^F-[0-9]{3,}$")
EXP_RE = re.compile(r"^EXP-[0-9]{3,}$")
TEST_RE = re.compile(r"^(?:EXP|TST)-[0-9]{3,}$")
DECISION_RE = re.compile(r"^DEC-[0-9]{3,}$")
EVIDENCE_RE = re.compile(r"^EVD-[0-9]{3,}$")
REFACTOR_RE = re.compile(r"^REF-[0-9]{3,}$")
SCOPE_ID_RE = re.compile(r"^SCOPE-[0-9]{3,}$")
DOMAIN_ID_RE = re.compile(r"^DOM-[A-Z0-9-]+$")
_EXTERNAL_STABLE_REF_RE = re.compile(r"^(?:F|EXP|REF|DEC|TST|EVD)-[0-9]{3,}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
RFC3339_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})$"
)
DOMAIN_OUTCOME_RE = re.compile(r"^(?!(?:CALL|INVOKE|GOTO|RUN)_)[A-Z][A-Z0-9_]*$")
ROUTING_OUTCOME_PREFIX_RE = re.compile(r"^(?:CALL|INVOKE|GOTO|RUN)_")
FORBIDDEN_ROUTING_KEYS = frozenset({"next_skill", "next_command", "next_step", "dispatch", "invoke", "target_skill"})
CONTRACT_LIFECYCLE_STATES = frozenset({"DRAFT", "IN_REVIEW", "APPROVED", "SUPERSEDED", "ABANDONED"})
DECISION_KINDS = frozenset({
    "REQUIREMENT_CONFIRMATION", "REVIEW_APPROVAL", "DELIVERY_AUTHORIZATION",
    "FIX_AUTHORIZATION", "ACCEPTANCE_SIGNOFF", "REFACTOR_AUTHORIZATION",
    "GOVERNANCE_DECISION", "CLEANUP_CONFIRMATION",
})
DECISION_VERDICTS = frozenset({"APPROVE", "PARTIAL_APPROVE", "REJECT", "REQUEST_CHANGES", "DEFER", "ABANDON"})
SIGNOFF_GRANULARITY_RANK = {"ITEM": 1, "BATCH": 2, "RELEASE": 3}
EVIDENCE_KINDS = frozenset(
    {
        "EXPERIMENT_RUN",
        "UAT_EXECUTION",
        "REGRESSION_CHECK",
        "REPRODUCTION",
        "BEHAVIOR_BASELINE",
        "REFACTOR_TARGET_CHECK",
        "SOURCE_INSPECTION",
    }
)
EVIDENCE_STATUSES = frozenset({"PASSED", "FAILED", "FALSIFIED", "NOT_RUN", "UNVERIFIABLE"})
HUMAN_DECISION_STATES = frozenset(
    {
        "NOT_REQUIRED",
        "PENDING",
        "APPROVED",
        "PARTIAL_APPROVED",
        "REJECTED",
        "REQUEST_CHANGES",
        "DEFERRED",
        "ABANDONED",
        "INVALIDATED",
    }
)
SCENARIO_OUTCOMES: dict[str, frozenset[str]] = {
    "explore": frozenset(
        {"FEASIBLE", "CONDITIONALLY_FEASIBLE", "INFEASIBLE", "INCONCLUSIVE", "BLOCKED", "NEEDS_DECISION", "NEEDS_EVIDENCE"}
    ),
    "specify": frozenset(
        {"CONTRACT_APPROVED", "DRAFT_SAVED", "REVISION_REQUESTED", "ABANDONED", "NEEDS_DECISION", "BLOCKED"}
    ),
    "deliver": frozenset(
        {"READY_FOR_ACCEPTANCE", "COMPLETE", "PARTIAL", "BLOCKED", "CONTRACT_CONFLICT", "NEEDS_PREREQUISITES", "NEEDS_EVIDENCE", "NEEDS_DECISION"}
    ),
    "accept": frozenset(
        {"VERIFIED", "READY_FOR_REACCEPTANCE", "ACCEPTED", "FIX_REQUIRED", "NO_FIX_REQUIRED", "PARTIAL", "PAUSED", "BLOCKED", "NEEDS_CLARIFICATION",
            "NEEDS_PREREQUISITES", "NEEDS_EVIDENCE", "NEEDS_DECISION"}
    ),
    "refactor": frozenset(
        {"REFACTOR_VERIFIED", "PHASE_COMPLETED", "ALREADY_SATISFIED", "REGRESSION_DETECTED", "TARGET_NOT_MET", "BLOCKED", "NEEDS_EVIDENCE",
            "NEEDS_DECISION"}
    ),
    "sdd": frozenset(
        {
            "FEASIBLE", "CONDITIONALLY_FEASIBLE", "INFEASIBLE", "INCONCLUSIVE",
            "CONTRACT_APPROVED", "DRAFT_SAVED", "REVISION_REQUESTED", "ABANDONED",
            "READY_FOR_ACCEPTANCE", "COMPLETE", "PARTIAL", "CONTRACT_CONFLICT",
            "VERIFIED", "READY_FOR_REACCEPTANCE", "ACCEPTED", "FIX_REQUIRED", "NO_FIX_REQUIRED", "PAUSED",
            "REFACTOR_VERIFIED", "PHASE_COMPLETED", "ALREADY_SATISFIED", "REGRESSION_DETECTED", "TARGET_NOT_MET",
            "CONVERGED", "REMEDIATION_SPEC_READY", "REMEDIATION_REQUIRED", "NEEDS_REACCEPTANCE", "READY_FOR_SIGNOFF", "SIGNED_OFF",
            "NEEDS_CLARIFICATION", "NEEDS_PREREQUISITES", "NEEDS_EVIDENCE", "NEEDS_DECISION", "BLOCKED", "DEFERRED",
        }
    ),
}
CONCLUSIVE_OUTCOMES = frozenset(
    {
        "FEASIBLE",
        "CONDITIONALLY_FEASIBLE",
        "INFEASIBLE",
        "COMPLETE",
        "READY_FOR_ACCEPTANCE",
        "READY_FOR_REACCEPTANCE",
        "ACCEPTED",
        "VERIFIED",
        "CONTRACT_APPROVED",
        "REFACTOR_VERIFIED",
        "ALREADY_SATISFIED",
    }
)
FINDING_NATURES = frozenset(
    {"MISSING", "DEFECT", "SPEC_CONFORMING", "UNSPECIFIED", "CONTRACT_CONFLICT", "ENVIRONMENT", "PENDING"}
)
REPRODUCTION_EVIDENCES = frozenset({"REPORTED", "REPRODUCED", "NOT_REPRODUCED", "BLOCKED"})
FINDING_DISPOSITIONS = frozenset(
    {"FIX", "CHANGE_REQUEST", "CLARIFY", "ENVIRONMENT_ACTION", "DEFER", "NO_CHANGE"}
)
TEST_LIFECYCLE_STATES = frozenset(
    {"EXPERIMENTAL", "PROMOTED", "DEPRECATED", "RETIRED", "DISCARDED"}
)
CI_TIERS = frozenset({"routine_ci", "nightly_ci", "manual_release"})
OBJECTIVE_LAYERS = frozenset({"UNIT", "INTEGRATION", "DELIVERABLE"})
VERIFICATION_LAYERS = OBJECTIVE_LAYERS | {"HUMAN_JUDGMENT"}
ACCEPT_UAT_STATUSES = frozenset(
    {"PENDING", "FEEDBACK_PASSED", "DEVIATION", "DEFERRED", "BLOCKED", "PENDING_REACCEPTANCE", "ACCEPTED"}
)
ACCEPT_SIGNOFF_OBJECT_KINDS = frozenset({"product_release", "acceptance_batch"})
JUNIT_MAX_BYTES = 20 * 1024 * 1024
_COVERAGE_REQUIRED_REF_RE = re.compile(r"^(?:FR-[0-9]{3,}|UAT-[0-9]{3,}|proto:\S+)$")

_DATA_SPEC_REF_RE = re.compile(r"""data-spec-ref\s*=\s*["']([^"']+)["']""")
_PLACEHOLDER_REASON_RE = re.compile(r"^(?:N/A|TBD|TODO|\[.*\])$", re.IGNORECASE)


class ContractIOError(ValueError):
    """Raised when an input file, path, or JSON payload cannot be safely read."""


def _violation(code: str, path: str, message: str, *, target_id: str | None = None, missing: str | None = None,
    repair_owner: str | None = None) -> dict[str, str]:
    item: dict[str, str] = {"code": code, "path": path, "message": message}
    if target_id is not None:
        item["target_id"] = target_id
    if missing is not None:
        item["missing"] = missing
    if repair_owner is not None:
        item["repair_owner"] = repair_owner
    return item


def _result(violations: list[dict[str, str]], **extra: Any) -> dict[str, Any]:
    return {"valid": not violations, "violations": violations, **extra}


def _v(
    viols: list[dict[str, str]], code: str, path: str, message: str,
    target: str | None = None, missing: str | None = None, owner: str | None = None,
) -> None:
    viols.append(_violation(code, path, message, target_id=target, missing=missing, repair_owner=owner))


def _load_run_gate_record(project_root: Path, run_id: str, gate_id: str) -> dict[str, Any] | None:
    if not run_id or not gate_id or "/" in run_id or "\\" in run_id or ".." in run_id:
        return None
    try:
        state = load_strict_json(checked_regular_file(project_root, f".sdd/workflows/runs/{run_id}/state.json"))
    except (OSError, ValueError, ContractIOError):
        return None
    if not isinstance(state, dict):
        return None
    sr = state.get("step_results")
    if isinstance(sr, dict):
        for srec in sr.values():
            out = srec.get("output") if isinstance(srec, dict) else None
            if not isinstance(out, dict) or srec.get("status") != "completed":
                continue
            ld = out.get("last_decision")
            if isinstance(ld, dict) and ld.get("gate_id") == gate_id:
                return dict(ld)
            for dec in out.get("decisions") or ():
                if isinstance(dec, dict) and dec.get("gate_id") == gate_id:
                    return dict(dec)
            if out.get("gate_id") == gate_id and isinstance(out.get("choice"), str):
                return {"gate_id": gate_id, "choice": out["choice"], "binding": out.get("binding"), "prompt_digest": out.get("prompt_digest")}
    return None


def _is_symlink_or_reparse(path: Path) -> bool:
    return _import_data_contracts()._is_symlink_or_reparse(path)


def validate_rel_path(name: Any) -> str:
    try:
        return _import_data_contracts().validate_rel_path(name)
    except ValueError as exc:
        raise ContractIOError(str(exc)) from exc


def checked_regular_file(root: Path, rel_path: str) -> Path:
    try:
        return _import_data_contracts().checked_regular_file(root, rel_path)
    except ValueError as exc:
        raise ContractIOError(str(exc)) from exc


def checked_cli_file(project_root: Path, raw_path: str) -> Path:
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        return checked_regular_file(project_root, validate_rel_path(candidate.as_posix()))
    try:
        rel = candidate.relative_to(project_root)
    except ValueError:
        if not candidate.exists() and not candidate.is_symlink():
            raise ContractIOError(f"Input file not found: {raw_path}")
        if _is_symlink_or_reparse(candidate) or not stat.S_ISREG(candidate.lstat().st_mode):
            raise ContractIOError(f"Linked or non-regular file is not allowed: {raw_path}")
        return candidate
    return checked_regular_file(project_root, validate_rel_path(rel.as_posix()))


def load_strict_json(path: Path) -> Any:
    try:
        return _import_data_contracts().load_strict_json(path)
    except ValueError as exc:
        raise ContractIOError(str(exc)) from exc


def sha256_digest(path: Path) -> str:
    return _import_data_contracts().sha256_bytes(path.read_bytes())


def _parse_rfc3339(value: Any) -> datetime | None:
    if not isinstance(value, str) or not RFC3339_RE.fullmatch(value):
        return None
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def resolve_project_root(explicit_root: str | None) -> Path:
    if explicit_root:
        candidate = Path(explicit_root)
        if not candidate.exists() and not candidate.is_symlink():
            raise ContractIOError(f"Project root does not exist: {explicit_root}")
        if _is_symlink_or_reparse(candidate):
            raise ContractIOError(f"Project root must not be a symlink: {explicit_root}")
        if not stat.S_ISDIR(candidate.lstat().st_mode):
            raise ContractIOError(f"Project root is not a directory: {explicit_root}")
        return candidate.resolve()
    root = _import_common().get_repo_root(Path(__file__))
    if _is_symlink_or_reparse(root):
        raise ContractIOError(f"Project root must not be a symlink: {root}")
    return root


def load_ownership_matrix(project_root: Path) -> dict[str, Any]:
    """Load unified ownership and role registry from ``contracts/roles.json``."""
    data = load_roles_raw(project_root)
    if not isinstance(data, dict) or "commands" not in data:
        raise ContractIOError("Invalid unified roles.json registry")
    return data


def _verify_digests_map(
    project_root: Path,
    digests: Any,
    violations: list[dict[str, str]],
    *,
    field_path: str,
    missing_code: str,
    mismatch_code: str,
    allow_empty: bool = False,
    loaded_bytes: dict[str, bytes] | None = None,
) -> None:
    if not isinstance(digests, dict) or (not allow_empty and not digests):
        _v(violations, missing_code, field_path, f"{field_path} must be a non-empty digest map.")
        return
    for rel_path, expected in digests.items():
        if not isinstance(expected, str) or not DIGEST_RE.fullmatch(expected):
            _v(violations, mismatch_code, f"{field_path}.{rel_path}", f"Invalid SHA-256 digest format for {rel_path!r}.")
            continue
        try:
            target = checked_regular_file(project_root, rel_path)
            raw = target.read_bytes()
        except (OSError, ContractIOError) as exc:
            _v(violations, missing_code, rel_path, f"Bound artifact {rel_path!r} missing or unsafe: {exc}")
            continue
        if len(raw) == 0:
            _v(violations, missing_code, rel_path, f"Bound artifact {rel_path!r} is empty.")
            continue
        if loaded_bytes is not None:
            loaded_bytes[rel_path] = raw
        actual = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        if actual != expected:
            _v(violations, mismatch_code, rel_path, f"Content digest mismatch for {rel_path!r}: expected {expected}, got {actual}.")


def _check_json_uat(
    uat_data: Any,
    *,
    path_label: str,
    contract_id: str,
    revision: str,
    contract_ids: dict[str, set[str]],
    proto_anchors: set[str],
    proto_applicable: bool,
    violations: list[dict[str, str]],
    project_root: Path | None = None,
) -> set[str]:
    dc = _import_data_contracts()
    FORBIDDEN_UAT_EXECUTION_FIELDS = _import_common().FORBIDDEN_UAT_EXECUTION_FIELDS

    seen_uats: set[str] = set()
    if not isinstance(uat_data, dict):
        _v(violations, "INVALID_UAT_SCHEMA", path_label, "UAT payload must be a JSON object.")
        return seen_uats
    if uat_data.get("schema_version") != dc.UAT_SCHEMA_VERSION:
        _v(violations, "UNSUPPORTED_CONTRACT_VERSION", f"{path_label}.schema_version",
            f"UAT schema_version must be {dc.UAT_SCHEMA_VERSION!r}, got {uat_data.get('schema_version')!r}.")
    if uat_data.get("artifact") != "uat-expectation":
        _v(violations, "INVALID_UAT_SCHEMA", f"{path_label}.artifact", "UAT artifact must equal 'uat-expectation'.")
    if uat_data.get("contract_id") != contract_id or uat_data.get("contract_revision") != revision:
        _v(violations, "WRONG_VERSION_REFERENCE", path_label,
            f"UAT binding ({uat_data.get('contract_id')}, {uat_data.get('contract_revision')}) does not match contract ({contract_id}, {revision}).")
    for forbidden in sorted(FORBIDDEN_UAT_EXECUTION_FIELDS.intersection(uat_data)):
        _v(violations, "UAT_CONTAINS_EXECUTION_STATE", f"{path_label}.{forbidden}", f"UAT expectation contract must not contain {forbidden!r}.")

    schema = dc.load_contract_schema(project_root, "uat")
    for sv in dc.validate_schema(uat_data, schema):
        spath = sv["path"]
        if spath in {"$.schema_version", "$.artifact"}:
            continue
        if sv["code"] == "FORBIDDEN_FIELD" and any(spath.endswith(f".{f}") for f in FORBIDDEN_UAT_EXECUTION_FIELDS):
            continue
        if sv["code"] in {"SCHEMA_TYPE_ERROR", "SCHEMA_CONSTRAINT_ERROR"} and any(
            spath.endswith(f".{k}") for k in ("scenarios", "actions", "expected_results", "pass_criteria", "requirement_refs", "prototype_refs")
        ):
            continue
        if sv["code"] == "SCHEMA_PATTERN_ERROR" and spath.endswith(".uat_id"):
            continue
        _v(violations, sv["code"], f"{path_label}:{spath}", sv["message"])

    scenarios = uat_data.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        _v(violations, "MISSING_UAT_SCENARIOS", f"{path_label}.scenarios", "UAT must declare at least one scenario.")
        return seen_uats

    known_reqs = contract_ids["stories"] | contract_ids["requirements"] | contract_ids["success_criteria"]
    for idx, scenario in enumerate(scenarios):
        sp = f"{path_label}.scenarios[{idx}]"
        if not isinstance(scenario, dict):
            _v(violations, "INVALID_UAT_SCHEMA", sp, "Scenario must be an object.")
            continue
        for forbidden in sorted(FORBIDDEN_UAT_EXECUTION_FIELDS.intersection(scenario)):
            _v(violations, "UAT_CONTAINS_EXECUTION_STATE", f"{sp}.{forbidden}", f"Scenario must not contain execution/signoff field {forbidden!r}.")
        uat_id = scenario.get("uat_id")
        if not isinstance(uat_id, str) or not UAT_RE.fullmatch(uat_id):
            _v(violations, "INVALID_ID", f"{sp}.uat_id", f"Invalid UAT ID: {uat_id!r}.")
        elif uat_id in seen_uats:
            _v(violations, "DUPLICATE_UAT_ID", f"{sp}.uat_id", f"Duplicate UAT ID {uat_id!r}.")
        else:
            seen_uats.add(uat_id)
        for req_list_key in ("actions", "expected_results", "pass_criteria", "requirement_refs"):
            items = scenario.get(req_list_key)
            if not isinstance(items, list) or not items or not all(isinstance(x, str) and x.strip() for x in items):
                _v(violations, "INVALID_UAT_SCHEMA", f"{sp}.{req_list_key}", f"{req_list_key} must be a non-empty string list.")
        for ref in scenario.get("requirement_refs", []) if isinstance(scenario.get("requirement_refs"), list) else []:
            if ref not in known_reqs:
                _v(violations, "DANGLING_REFERENCE", f"{sp}.requirement_refs", f"{uat_id or sp} references unknown requirement {ref!r}.")
        proto_refs = scenario.get("prototype_refs")
        if not isinstance(proto_refs, list):
            _v(violations, "INVALID_UAT_SCHEMA", f"{sp}.prototype_refs", "prototype_refs must be a list.")
        else:
            if not proto_applicable and proto_refs:
                _v(violations, "PROTOTYPE_REF_ON_NON_UI", f"{sp}.prototype_refs",
                    f"{uat_id or sp} cannot cite prototype_refs when prototype is NOT_APPLICABLE.")
            for ref in proto_refs:
                if ref not in proto_anchors:
                    _v(violations, "DANGLING_REFERENCE", f"{sp}.prototype_refs", f"{uat_id or sp} references unknown prototype anchor {ref!r}.")
    return seen_uats


def validate_contract(
    project_root: Path,
    contract_data: Any,
    *,
    uat_data: Any = None,
    previous_contract: Any = None,
    verify_digests: bool = True,
    contract_path: str | None = None,
) -> dict[str, Any]:
    dc = _import_data_contracts()
    viols: list[dict[str, str]] = []
    owner = "sdd-analyst (sdd.specify)"
    def bad(c, p, m, **kw):
        _v(viols, c, p, m, **kw)
    if not isinstance(contract_data, dict):
        bad("INVALID_CONTRACT_SCHEMA", "contract", "Contract must be a JSON object.")
        return _result(viols)
    if contract_data.get("schema_version") != dc.CONTRACT_SCHEMA_VERSION:
        bad("UNSUPPORTED_CONTRACT_VERSION", "schema_version", f"Expected {dc.CONTRACT_SCHEMA_VERSION!r}.")
        return _result(viols)
    if contract_data.get("artifact") != "requirement-contract":
        bad("INVALID_CONTRACT_SCHEMA", "artifact", "artifact must equal 'requirement-contract'.")
    for lk in ("spec_path", "uat_path", "ids"):
        if lk in contract_data:
            bad("FORBIDDEN_FIELD", lk, f"Legacy field {lk!r} forbidden in contract.json v2.0.")
    skip = {
        "$.schema_version", "$.artifact", "$.spec_path", "$.uat_path", "$.ids",
        "$.contract_id", "$.revision", "$.lifecycle_state", "$.prototype",
        "$.prototype.applicability", "$.prototype.path", "$.prototype.reason",
        "$.prototype.anchors", "$.uat", "$.uat.applicability", "$.uat.path", "$.uat.reason",
    }
    for sv in dc.validate_schema(contract_data, dc.load_contract_schema(project_root, "contract")):
        if sv["path"] not in skip:
            bad(sv["code"], sv["path"], sv["message"])

    cid, rev, state = contract_data.get("contract_id", ""), contract_data.get("revision", ""), contract_data.get("lifecycle_state")
    if not isinstance(cid, str) or not CONTRACT_ID_RE.fullmatch(cid):
        bad("INVALID_ID", "contract_id", f"Invalid contract_id: {cid!r}.")
    if not isinstance(rev, str) or not REVISION_RE.fullmatch(rev):
        bad("INVALID_REVISION", "revision", f"Invalid revision: {rev!r}.")
    if state not in CONTRACT_LIFECYCLE_STATES:
        bad("INVALID_LIFECYCLE_STATE", "lifecycle_state", f"Unknown lifecycle_state: {state!r}.")

    def collect(sec: str, key: str, pat: re.Pattern[str] | None = None, chk: bool = False) -> set[str]:
        out: set[str] = set()
        for i, it in enumerate(contract_data.get(sec) or ()):
            if not isinstance(it, dict):
                continue
            v = it.get(key)
            if chk and (not isinstance(v, str) or (pat and not pat.fullmatch(v))):
                bad("INVALID_ID", f"{sec}[{i}].{key}", f"Invalid {key}: {v!r}.")
            elif isinstance(v, str) and v:
                if v in out:
                    bad("DUPLICATE_ID", f"{sec}[{i}].{key}", f"Duplicate {key}: {v!r}.", target=v, owner=owner)
                out.add(v)
        return out

    pids: dict[str, set[str]] = {
        "stories": collect("stories", "story_id", US_RE, True),
        "requirements": collect("requirements", "req_id", FR_RE, True),
        "success_criteria": collect("success_criteria", "sc_id", SC_RE, True),
        "obligations": collect("delivery_obligations", "obligation_id"),
        "uats": set(),
    }
    for i, req in enumerate(contract_data.get("requirements") or ()):
        if isinstance(req, dict):
            for sr in req.get("story_refs") or ():
                if isinstance(sr, str) and pids["stories"] and sr not in pids["stories"]:
                    bad("DANGLING_REFERENCE", f"requirements[{i}].story_refs", f"{req.get('req_id')} -> unknown {sr!r}.")
    for i, sc in enumerate(contract_data.get("success_criteria") or ()):
        if isinstance(sc, dict):
            for rr in sc.get("requirement_refs") or ():
                if isinstance(rr, str) and rr not in pids["requirements"]:
                    bad("DANGLING_REFERENCE", f"success_criteria[{i}].requirement_refs", f"{sc.get('sc_id')} -> unknown {rr!r}.")

    req_targets = pids["stories"] | pids["requirements"] | pids["success_criteria"]
    proto, proto_ok, proto_anc, proto_p = contract_data.get("prototype"), False, set(), None
    if not isinstance(proto, dict):
        bad("INVALID_CONTRACT_SCHEMA", "prototype", "prototype must be an object.")
    elif proto.get("applicability") == "REQUIRED":
        proto_ok, proto_p = True, proto.get("path")
        try:
            validate_rel_path(proto_p)
        except ContractIOError as exc:
            bad("MISSING_PROTOTYPE", "prototype.path", str(exc))
        raw_anc = proto.get("anchors")
        if not isinstance(raw_anc, list) or not raw_anc:
            bad("MISSING_PROTOTYPE_ANCHOR", "prototype.anchors", "REQUIRED prototype needs >=1 anchor.")
        else:
            for i, e in enumerate(raw_anc):
                if not isinstance(e, dict):
                    bad("INVALID_CONTRACT_SCHEMA", f"prototype.anchors[{i}]", "Anchor must be an object.")
                    continue
                anc = e.get("anchor")
                if not isinstance(anc, str) or not PROTO_ANCHOR_RE.fullmatch(anc):
                    bad("INVALID_ID", f"prototype.anchors[{i}].anchor", f"Invalid anchor: {anc!r}.")
                elif anc in proto_anc:
                    bad("DUPLICATE_ID", f"prototype.anchors[{i}].anchor", f"Duplicate anchor: {anc!r}.")
                else:
                    proto_anc.add(anc)
                for rr in e.get("requirement_refs") or ():
                    if isinstance(rr, str) and rr not in req_targets:
                        bad("DANGLING_REFERENCE", f"prototype.anchors[{i}].requirement_refs", f"{anc!r} -> unknown {rr!r}.")
    elif proto.get("applicability") == "NOT_APPLICABLE":
        if proto.get("path") is not None:
            bad("UNEXPECTED_PROTOTYPE_PATH", "prototype.path", "NOT_APPLICABLE must omit path.")
        if proto.get("anchors") is not None:
            bad("UNEXPECTED_PROTOTYPE_ANCHORS", "prototype.anchors", "NOT_APPLICABLE must omit anchors.")
        rs = proto.get("reason")
        if not isinstance(rs, str) or not rs.strip() or _PLACEHOLDER_REASON_RE.fullmatch(rs.strip()):
            bad("INVALID_PROTOTYPE_EXEMPTION", "prototype.reason", "Concrete reason required.")
    else:
        bad("INVALID_CONTRACT_SCHEMA", "prototype.applicability", f"Invalid applicability: {proto.get('applicability')!r}.")

    uat_b, uat_ok, uat_p = contract_data.get("uat"), False, None
    if not isinstance(uat_b, dict):
        bad("INVALID_CONTRACT_SCHEMA", "uat", "uat must be an object.")
    elif uat_b.get("applicability") == "REQUIRED":
        uat_ok, uat_p = True, uat_b.get("path")
        try:
            if not validate_rel_path(uat_p).lower().endswith(".json"):
                bad("LEGACY_DATA_PROTOCOL", "uat.path", f"uat.path {uat_p!r} must be uat.json.")
        except ContractIOError as exc:
            bad("INVALID_PATH", "uat.path", str(exc))
    elif uat_b.get("applicability") == "NOT_APPLICABLE":
        if uat_b.get("path") is not None:
            bad("INVALID_CONTRACT_SCHEMA", "uat.path", "NOT_APPLICABLE must omit path.")
        rs = uat_b.get("reason")
        if not isinstance(rs, str) or not rs.strip() or _PLACEHOLDER_REASON_RE.fullmatch(rs.strip()):
            bad("INVALID_CONTRACT_SCHEMA", "uat.reason", "Concrete reason required.")
    else:
        bad("INVALID_CONTRACT_SCHEMA", "uat.applicability", f"Invalid applicability: {uat_b.get('applicability')!r}.")

    ret_raw = contract_data.get("retired_ids", [])
    if not isinstance(ret_raw, list) or not all(isinstance(x, str) and x.strip() for x in ret_raw):
        bad("INVALID_CONTRACT_SCHEMA", "retired_ids", "List of non-empty strings required.")
        ret_set: set[str] = set()
    else:
        ret_set = set(ret_raw)

    digests, norm_cp = contract_data.get("content_digests"), contract_path
    if contract_path:
        try:
            norm_cp = validate_rel_path(contract_path)
        except ContractIOError:
            pass
    if isinstance(digests, dict):
        for dk in digests:
            if (norm_cp and dk == norm_cp) or dk == "contract.json" or dk.endswith("/contract.json"):
                bad("SELF_REFERENTIAL_DIGEST", f"content_digests.{dk}", f"Cannot self-hash {dk!r}.")
        for rp in (uat_p if uat_ok else None, proto_p if proto_ok else None):
            if isinstance(rp, str) and rp not in digests:
                bad("MISSING_CONTENT_DIGEST", f"content_digests.{rp}", f"Missing digest for {rp!r}.")

    loaded: dict[str, bytes] = {}
    if verify_digests:
        _verify_digests_map(project_root, digests, viols, field_path="content_digests", missing_code="MISSING_BOUND_ARTIFACT",
            mismatch_code="CONTENT_DIGEST_MISMATCH", allow_empty=not uat_ok and not proto_ok, loaded_bytes=loaded)
        if ref_rel := (norm_cp or (uat_p if isinstance(uat_p, str) else None)):
            try:
                dr = Path(validate_rel_path(ref_rel)).parent.as_posix()
                pfx = "" if dr in {"", "."} else f"{dr}/"
                sibs = []
                if not proto_ok:
                    sibs.append((f"{pfx}prototype.html", "CONFLICTING_PROTOTYPE_FILE", "prototype.html exists despite NOT_APPLICABLE."))
                if norm_cp:
                    sibs.append((f"{pfx}spec.md", "MIXED_LEGACY_ARTIFACTS", "Legacy spec.md coexists with contract.json."))
                if uat_ok and isinstance(uat_p, str):
                    sibs.append((f"{pfx}uat.md", "MIXED_LEGACY_ARTIFACTS", "Legacy uat.md coexists with uat.json."))
                for sib, code, msg in sibs:
                    if (project_root / sib).exists() or (project_root / sib).is_symlink():
                        bad(code, sib, msg)
            except ContractIOError:
                pass
        if proto_ok and isinstance(proto_p, str):
            try:
                raw_p = loaded.get(proto_p) or checked_regular_file(project_root, proto_p).read_bytes()
                found = set(_DATA_SPEC_REF_RE.findall(raw_p.decode("utf-8")))
                for miss in sorted(proto_anc - found):
                    bad("MISSING_PROTOTYPE_ANCHOR", proto_p, f"Anchor {miss!r} missing in prototype.")
            except (OSError, UnicodeDecodeError, ContractIOError):
                pass
    if uat_data is None and uat_ok and isinstance(uat_p, str) and uat_p.lower().endswith(".json"):
        try:
            uat_data = dc.load_strict_json_bytes(loaded.get(uat_p) or checked_regular_file(project_root, uat_p).read_bytes(), uat_p)
        except (OSError, UnicodeDecodeError, ContractIOError, ValueError) as exc:
            if verify_digests:
                bad("INVALID_UAT_SCHEMA", uat_p, str(exc))
    if uat_data is not None:
        pids["uats"] = _check_json_uat(uat_data, path_label=str(uat_p or "uat.json"), contract_id=str(cid), revision=str(rev), contract_ids=pids,
            proto_anchors=proto_anc, proto_applicable=proto_ok, violations=viols, project_root=project_root)

    for sec, key in (("scope_items", "scope_id"), ("cross_domain_conditions", "condition_id"), ("open_decisions", "decision_id"),
        ("clarifications", "clarification_id")):
        pids[sec] = collect(sec, key)
    try:
        cat = dc.load_domain_rules_catalog(project_root)
    except Exception:
        cat = None
    kdom = {d["domain_id"]: d for d in (cat.get("domains") or ()) if isinstance(d, dict) and isinstance(d.get("domain_id"), str)} if isinstance(cat,
        dict) else {}
    kxdom = {r["rule_id"]: r for r in (cat.get("cross_domain_rules") or ()) if isinstance(r, dict) and isinstance(r.get("rule_id"),
        str)} if isinstance(cat, dict) else {}
    rt_rules = dict(cat.get("requirement_types") or {}) if isinstance(cat, dict) and isinstance(cat.get("requirement_types"), dict) else {}

    sum_obj = contract_data.get("summary")
    if isinstance(sum_obj, dict):
        vb = sum_obj.get("version_basis")
        if isinstance(vb, str) and REVISION_RE.fullmatch(vb.strip()):
            valid_vb = {str(rev)} | ({contract_data["supersedes"].strip()} if isinstance(contract_data.get("supersedes"),
                str) and contract_data["supersedes"].strip() else set())
            if vb.strip() not in valid_vb:
                bad("VERSION_BASIS_MISMATCH", "summary.version_basis", f"{vb!r} not in {sorted(valid_vb)}.", target=str(rev), owner=owner)
        for i, oi in enumerate(sum_obj.get("open_items") or ()):
            if isinstance(oi, str) and oi.strip():
                bad("UNRESOLVED_OPEN_ITEM", f"summary.open_items[{i}]", f"Open item: {oi.strip()!r}.", target=f"open_items[{i}]", owner=owner, missing=f"resolve open item: {oi.strip()}")

    for i, od in enumerate(contract_data.get("open_decisions") or ()):
        if not isinstance(od, dict):
            continue
        oid, st = str(od.get("decision_id") or f"open_decisions[{i}]"), od.get("status")
        if st == "OPEN" and od.get("kind") == "CONFLICT":
            bad("UNRESOLVED_DOMAIN_CONFLICT", f"open_decisions[{i}]", f"Conflict {oid!r} open.", target=oid, owner=owner)
        elif st == "OPEN" and od.get("severity") in {"CRITICAL", "HIGH"}:
            bad("UNRESOLVED_CRITICAL_DECISION", f"open_decisions[{i}]", f"{od.get('severity')} {oid!r} open.", target=oid, owner=owner)
        elif st == "DEFERRED" and not all(isinstance(od.get(k), str) and od[k].strip() for k in ("defer_reason", "impact", "revisit_condition")):
            bad("INCOMPLETE_DEFERRED_ITEM", f"open_decisions[{i}]", f"Deferred {oid!r} incomplete.", target=oid, owner=owner)
        elif st == "RESOLVED" and not (isinstance(od.get("resolution"), str) and od["resolution"].strip()):
            bad("INCOMPLETE_DECISION_RESOLUTION", f"open_decisions[{i}].resolution", f"Resolved {oid!r} lacks resolution.", target=oid, owner=owner)

    rtypes = [rt for rt in (contract_data.get("requirement_types") or ()) if isinstance(rt, str)]
    if "PROTOTYPE" in rtypes and not proto_ok:
        bad("PROTOTYPE_APPLICABILITY_CONFLICT", "prototype.applicability", "PROTOTYPE requires REQUIRED.",
            target="PROTOTYPE", owner=owner, missing="prototype.applicability must be REQUIRED")
    if "FEATURE" in rtypes and not uat_ok:
        bad("MISSING_FEATURE_UAT", "uat.applicability", "FEATURE requires uat REQUIRED.", target="FEATURE", owner=owner, missing="uat.applicability must be REQUIRED")
    p_kinds = {ob.get("kind") for ob in (contract_data.get("delivery_obligations") or ()) if isinstance(ob, dict) and isinstance(ob.get("kind"), str)}
    for rt in rtypes:
        ak = set((rt_rules.get(rt) or {}).get("allowed_obligation_kinds") or ())
        if ak and not (p_kinds & ak):
            bad("UNCOVERED_REQUIREMENT_TYPE", "delivery_obligations", f"{rt!r} lacks obligation in {sorted(ak)}.", target=rt, owner=owner)

    all_ids = pids["stories"] | pids["requirements"] | pids["success_criteria"] | pids["obligations"] | pids["uats"] | proto_anc
    known = all_ids | pids["scope_items"] | pids["cross_domain_conditions"] | pids["open_decisions"] | pids["clarifications"]

    def chk_refs(refs: Any, loc: str, lbl: str, extra: bool = False) -> None:
        for t in refs or ():
            if not isinstance(t, str) or (uat_data is None and uat_ok and not verify_digests and UAT_RE.fullmatch(t)):
                continue
            if t not in known and not _EXTERNAL_STABLE_REF_RE.fullmatch(t) and not (extra and DOMAIN_ID_RE.fullmatch(t)):
                bad("DANGLING_REFERENCE", loc, f"{lbl} -> unknown {t!r}.", target=lbl, owner=owner, missing=f"define {t} or remove reference")

    ob_deps: dict[str, list[str]] = {}
    excl_sc = {s["scope_id"] for s in (contract_data.get("scope_items") or ()) if isinstance(s,
        dict) and s.get("status") == "EXCLUDED" and isinstance(s.get("scope_id"), str)}
    cov_sc: set[str] = set()
    for i, ob in enumerate(contract_data.get("delivery_obligations") or ()):
        if not isinstance(ob, dict):
            continue
        oid, st = str(ob.get("obligation_id") or f"delivery_obligations[{i}]"), ob.get("status")
        if st == "CONDITIONAL" and not [p for p in (ob.get("preconditions") or ()) if isinstance(p, str) and p.strip()]:
            bad("EMPTY_CONDITIONAL_PRECONDITIONS", f"delivery_obligations[{i}].preconditions", f"{oid!r} lacks preconditions.", target=oid, owner=owner, missing="non-empty preconditions")
        if st == "DEFERRED" and not all(isinstance(ob.get(k), str) and ob[k].strip() for k in ("defer_reason", "revisit_condition")):
            bad("INCOMPLETE_DEFERRED_ITEM", f"delivery_obligations[{i}]", f"Deferred {oid!r} incomplete.", target=oid, owner=owner)
        chk_refs(ob.get("target_refs"), f"delivery_obligations[{i}].target_refs", oid)
        for sr in ob.get("scope_refs") or ():
            if not isinstance(sr, str):
                continue
            if sr in excl_sc:
                bad("EXCLUDED_SCOPE_VIOLATION", f"delivery_obligations[{i}].scope_refs", f"{oid} references EXCLUDED {sr!r}.", target=oid, owner=owner)
            elif pids["scope_items"] and SCOPE_ID_RE.fullmatch(sr) and sr not in pids["scope_items"]:
                bad("DANGLING_REFERENCE", f"delivery_obligations[{i}].scope_refs", f"{oid} -> unknown {sr!r}.", target=oid, owner=owner, missing=f"define {sr}")
            else:
                cov_sc.add(sr)
        ob_deps[oid] = [d for d in (ob.get("depends_on") or ()) if isinstance(d, str)]
        for d in ob_deps[oid]:
            if d == oid:
                bad("OBLIGATION_DEPENDENCY_CYCLE", f"delivery_obligations[{i}].depends_on", f"{oid} self-depends.", target=oid, owner=owner)
            elif d not in pids["obligations"]:
                bad("DANGLING_OBLIGATION_DEPENDENCY", f"delivery_obligations[{i}].depends_on", f"{oid} -> unknown {d!r}.", target=oid, owner=owner)

    vs: dict[str, int] = {}
    def _dfs(n: str) -> None:
        vs[n] = 1
        for nxt in ob_deps.get(n, ()):
            if nxt in ob_deps and nxt != n:
                if vs.get(nxt) == 1:
                    bad("OBLIGATION_DEPENDENCY_CYCLE", "delivery_obligations.depends_on", f"Cycle at {nxt!r}.", target=nxt, owner=owner)
                elif not vs.get(nxt):
                    _dfs(nxt)
        vs[n] = 2
    for n in sorted(ob_deps):
        if not vs.get(n):
            _dfs(n)

    for i, clr in enumerate(contract_data.get("clarifications") or ()):
        if isinstance(clr, dict):
            clid = str(clr.get("clarification_id") or f"clarifications[{i}]")
            chk_refs(clr.get("target_refs"), f"clarifications[{i}].target_refs", clid, extra=True)
            if clr.get("sync_status") == "PENDING_SPECIFY_SYNC":
                bad("PENDING_SPECIFY_SYNC", f"clarifications[{i}].sync_status", f"{clid!r} needs AUTHOR sync.", target=clid, owner=owner)

    uat_st: set[str] = set()
    if isinstance(uat_data, dict):
        fr_st = {r["req_id"]: {s for s in (r.get("story_refs") or ()) if isinstance(s,
            str)} for r in (contract_data.get("requirements") or ()) if isinstance(r, dict) and isinstance(r.get("req_id"), str)}
        for sc in uat_data.get("scenarios") or ():
            if isinstance(sc, dict):
                for rr in sc.get("requirement_refs") or ():
                    if isinstance(rr, str):
                        uat_st.update({rr} if US_RE.fullmatch(rr) else fr_st.get(rr, set()))
    for i, st_ in enumerate(contract_data.get("stories") or ()):
        if not isinstance(st_, dict) or not isinstance(st_.get("story_id"), str):
            continue
        sid = st_["story_id"]
        if st_.get("user_visible", True) is False:
            nvr = st_.get("non_visible_reason")
            if not isinstance(nvr, str) or not nvr.strip() or _PLACEHOLDER_REASON_RE.fullmatch(nvr.strip()):
                bad("INVALID_STORY_EXEMPTION", f"stories[{i}].non_visible_reason", f"{sid!r} needs non_visible_reason.", target=sid, owner=owner)
        elif not (uat_data is None and uat_ok and not verify_digests) and sid not in uat_st:
            bad("UNCOVERED_USER_STORY", f"stories[{i}]", f"{sid!r} lacks UAT scenario.", target=sid, owner=owner, missing=f"UAT scenario covering {sid}")

    sum_inc = {s.strip().casefold() for s in ((sum_obj or {}).get("scope_included") or ()) if isinstance(s, str) and s.strip()} if isinstance(sum_obj,
        dict) else set()
    for i, si in enumerate(contract_data.get("scope_items") or ()):
        if not isinstance(si, dict):
            continue
        sid, st = str(si.get("scope_id") or f"scope_items[{i}]"), si.get("status")
        if st == "CONDITIONAL" and not (isinstance(si.get("condition"), str) and si["condition"].strip()):
            bad("EMPTY_CONDITIONAL_PRECONDITIONS", f"scope_items[{i}].condition", f"{sid!r} lacks condition.", target=sid, owner=owner, missing="non-empty condition")
        if st == "DEFERRED" and not all(isinstance(si.get(k), str) and si[k].strip() for k in ("defer_reason", "revisit_condition")):
            bad("INCOMPLETE_DEFERRED_ITEM", f"scope_items[{i}]", f"Deferred {sid!r} incomplete.", target=sid, owner=owner)
        if st == "EXCLUDED" and isinstance(si.get("summary"), str) and si["summary"].strip().casefold() in sum_inc:
            bad("EXCLUDED_SCOPE_VIOLATION", f"scope_items[{i}]", f"Excluded {sid!r} in scope_included.", target=sid, owner=owner)
        for oref in si.get("obligation_refs") or ():
            if isinstance(oref, str) and oref not in pids["obligations"]:
                bad("DANGLING_REFERENCE", f"scope_items[{i}].obligation_refs", f"{sid} -> unknown {oref!r}.", target=sid, owner=owner, missing=f"define {oref}")
        chk_refs(si.get("target_refs"), f"scope_items[{i}].target_refs", sid)
        if st in {"INCLUDED", "CONDITIONAL"} and not (si.get("obligation_refs") or si.get("target_refs") or sid in cov_sc):
            bad("UNCOVERED_SCOPE_ITEM", f"scope_items[{i}]", f"{sid!r} uncovered.", target=sid, owner=owner)

    seen_d: set[str] = set()
    for i, da in enumerate(contract_data.get("domain_assessments") or ()):
        if not isinstance(da, dict):
            continue
        did, app, rat = str(da.get("domain_id") or ""), da.get("applicability"), da.get("rationale")
        if did in seen_d:
            bad("DUPLICATE_ID", f"domain_assessments[{i}].domain_id", f"Duplicate {did!r}.", target=did, owner=owner)
        seen_d.add(did)
        if kdom and did and not did.startswith("DOM-CUSTOM-") and did not in kdom:
            bad("UNKNOWN_DOMAIN_ID", f"domain_assessments[{i}].domain_id", f"Unknown {did!r}.", target=did, owner=owner)
        if app == "NEEDS_CLARIFICATION":
            bad("UNRESOLVED_DOMAIN_ASSESSMENT", f"domain_assessments[{i}].applicability", f"{did!r} needs clarification.", target=did, owner=owner)
        elif app == "NOT_APPLICABLE" and (not isinstance(rat, str) or not rat.strip() or _PLACEHOLDER_REASON_RE.fullmatch(rat.strip())):
            bad("INVALID_DOMAIN_EXEMPTION", f"domain_assessments[{i}].rationale", f"{did!r} needs rationale.", target=did, owner=owner)
        for ri, rb in enumerate(da.get("rule_bindings") or ()):
            if not isinstance(rb, dict):
                continue
            rid = str(rb.get("rule_id") or f"rule_bindings[{ri}]")
            if rb.get("applicability") == "NOT_APPLICABLE":
                nar = rb.get("not_applicable_reason")
                if not isinstance(nar, str) or not nar.strip() or _PLACEHOLDER_REASON_RE.fullmatch(nar.strip()):
                    bad("INVALID_RULE_EXEMPTION", f"domain_assessments[{i}].rule_bindings[{ri}].not_applicable_reason", f"{rid!r} needs reason.",
                        target=rid, owner=owner)
            elif rb.get("applicability") == "APPLICABLE":
                tr = rb.get("target_refs") or []
                if rb.get("severity") == "REQUIRED" and not tr:
                    bad("UNCOVERED_DOMAIN_RULE", f"domain_assessments[{i}].rule_bindings[{ri}].target_refs", f"{rid!r} lacks target_refs.", target=rid,
                        owner=owner)
                chk_refs(tr, f"domain_assessments[{i}].rule_bindings[{ri}].target_refs", rid)

    for i, xc in enumerate(contract_data.get("cross_domain_conditions") or ()):
        if not isinstance(xc, dict):
            continue
        xcid, xr = str(xc.get("condition_id") or f"cross_domain_conditions[{i}]"), xc.get("rule_id")
        if kxdom and isinstance(xr, str) and xr not in kxdom:
            bad("UNKNOWN_CROSS_DOMAIN_RULE", f"cross_domain_conditions[{i}].rule_id", f"Unknown {xr!r}.", target=xcid, owner=owner)
        if not (tr := xc.get("target_refs") or []):
            bad("UNCOVERED_CROSS_DOMAIN_CONDITION", f"cross_domain_conditions[{i}].target_refs", f"{xcid!r} needs target_refs.", target=xcid, owner=owner)
        chk_refs(tr, f"cross_domain_conditions[{i}].target_refs", xcid)

    for rec in sorted(all_ids & ret_set):
        bad("RETIRED_ID_RECYCLED", "retired_ids", f"Retired ID {rec!r} reused.")
    if previous_contract is not None:
        if not isinstance(previous_contract, dict):
            bad("INVALID_CONTRACT_SCHEMA", "previous", "Previous contract must be a JSON object.")
        else:
            if previous_contract.get("contract_id") != cid:
                bad("CONTRACT_ID_MISMATCH", "contract_id", "Revised contract_id mismatch.")
            if previous_contract.get("revision") == rev and previous_contract.get("lifecycle_state") == "APPROVED":
                bad("MUTATING_APPROVED_REVISION", "revision", f"Cannot modify APPROVED {rev!r}.")
            for rec in sorted(all_ids & set(previous_contract.get("retired_ids", []) or [])):
                bad("RETIRED_ID_RECYCLED", "retired_ids", f"Prior retired ID {rec!r} recycled.")
            pd = dc.derive_contract_ids(previous_contract)
            for drp in sorted((pd["stories"] | pd["requirements"] | pd["success_criteria"]) - (all_ids | ret_set)):
                bad("UNEXPLAINED_ID_REMOVAL", "requirements", f"Dropped {drp!r} without retired_ids.")
    return _result(viols, contract_id=cid, revision=rev, lifecycle_state=state,
        derived_ids={k: sorted(v) for k, v in {**pids, "prototype_anchors": proto_anc}.items()})


def _review_event_valid(root: Path, decision: dict[str, Any]) -> bool:
    """A v4 decision is usable only with its entire committed review event."""
    source = decision["source"]
    key = source.get("event_id")
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        return False
    try:
        journal = load_strict_json(checked_regular_file(root, f"decisions/events/{key}.json"))
        event, records = journal["event"], journal["records"]
        kinds = {"REVIEW_APPROVAL", "DELIVERY_AUTHORIZATION"} if event["build"] else {"REVIEW_APPROVAL"}
        path = event["contract_path"]
        if event["choice"] == "build-package":
            kinds = {event["kind"]}
        if "review_context" in event:
            current = review_context(root)
            if current != event["review_context"]:
                # A feature may have a separately approved charter proposal.
                # Only that exact change against the reviewed baseline qualifies.
                expected = event["review_context"]
                gov = check_engineering_governance(root)
                last = gov["decisions"][-1]["target"]
                if (not event.get("proposal_digest") or last["governance_digest"] != event["proposal_digest"]
                        or last["baseline_fingerprint"] != expected["governance_fingerprint"]
                        or {**expected, "governance_fingerprint": current["governance_fingerprint"]} != current):
                    return False
        if (journal.get("committed") is not True or event["event_id"] != key or event["run_id"] != source["run_id"]
                or decision["target"]["content_digests"][path] != sha256_digest(checked_regular_file(root, path))
                or decision not in records.values() or len(records) != len(kinds)
                or {r["decision_kind"] for r in records.values()} != kinds
                or event["scope_snapshot_digest"] != source["scope_snapshot_digest"]
                or not all(load_strict_json(checked_regular_file(root, p)) == r for p, r in records.items())):
            return False
        if event["choice"] == "build-package":
            return (source["channel"] == "user_request" and source["choice"] == "build" and bool(event["request"])
                    and (event["kind"], decision["target"]["object_kind"]) in {
                        ("REVIEW_APPROVAL", "work_package"), ("REFACTOR_AUTHORIZATION", "work_package"),
                        ("FIX_AUTHORIZATION", "bug_package")})
        if event["choice"] == "build":
            review = records[event["review_path"]]
            return (source["channel"] == "user_request" and source["choice"] == "build" and bool(event["request"])
                    and review["decision_kind"] == "REVIEW_APPROVAL" and decision["decision_kind"] == "DELIVERY_AUTHORIZATION"
                    and review["target"] == decision["target"] and review["scope"] == decision["scope"]
                    and review["source"].get("event_id") != key and _review_event_valid(root, review)
                    and review["source"]["scope_snapshot_digest"] == event["scope_snapshot_digest"])
        if event["choice"] in {"qa-reviewed", "linted"}:
            channel = "linter" if event["choice"] == "linted" else "independent_qa"
            return (source["channel"] == channel and decision["decision_kind"] == "REVIEW_APPROVAL"
                    or source["channel"] == "user_request" and decision["decision_kind"] == "DELIVERY_AUTHORIZATION"
                    and source["choice"] == "build" and bool(event["request"]))
        return (source["channel"] == "workflow_gate" and source["step_id"] == "review-prototype"
                and source["choice"] == event["choice"] == ("approve-and-build" if event["build"] else "confirm-prototype"))
    except (KeyError, AttributeError, TypeError, OSError, ValueError, ContractIOError):
        return False


def verify_authorization(
    project_root: Path,
    decision_data: Any,
    *,
    required_kind: str | None = None,
    object_id: str | None = None,
    version: str | None = None,
    contract_id: str | None = None,
    contract_revision: str | None = None,
    requested_scope: tuple[str, ...] = (),
    signoff_granularity: str | None = None,
    prerequisites: tuple[Any, ...] = (),
    now: datetime | None = None,
    verify_digests: bool = True,
) -> dict[str, Any]:
    viols: list[dict[str, str]] = []
    def bad(code, path, msg):
        _v(viols, code, path, msg)
    if not isinstance(decision_data, dict):
        bad("INVALID_DECISION_SCHEMA", "decision", "Decision must be a JSON object.")
        return _result(viols, already_authorized=False)

    if decision_data.get("schema_version") != "1.0":
        bad("INVALID_DECISION_SCHEMA", "schema_version", "schema_version must be '1.0'.")
    did = decision_data.get("decision_id", "")
    if not isinstance(did, str) or not DECISION_RE.fullmatch(did):
        bad("INVALID_ID", "decision_id", f"Invalid decision_id: {did!r}.")
    kind = decision_data.get("decision_kind")
    if kind not in DECISION_KINDS:
        bad("INVALID_DECISION_SCHEMA", "decision_kind", f"Unknown decision_kind: {kind!r}.")
    if required_kind is not None and kind != required_kind:
        bad("DECISION_KIND_MISMATCH", "decision_kind", f"Expected {required_kind!r}, got {kind!r}.")

    verdict = decision_data.get("verdict")
    if verdict not in DECISION_VERDICTS:
        bad("INVALID_DECISION_SCHEMA", "verdict", f"Unknown verdict: {verdict!r}.")
    elif verdict not in {"APPROVE", "PARTIAL_APPROVE"}:
        bad("DECISION_NOT_APPROVED", "verdict", f"Verdict {verdict!r} does not authorize.")

    src = decision_data.get("source")
    event = isinstance(src, dict) and ("event_id" in src or src.get("channel") in ("linter", "independent_qa", "user_request")
                                      or src.get("choice") == "approve-and-build")
    automated_review = event and src.get("channel") in {"independent_qa", "linter"} and kind == "REVIEW_APPROVAL"
    if event and not _review_event_valid(project_root, decision_data):
        bad("INVALID_REVIEW_EVENT", "source", "Review event is incomplete or does not match the decisions.")
    actor = decision_data.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("actor_id"), str) or not actor["actor_id"].strip():
        bad("INVALID_DECISION_SCHEMA", "actor", "Actor requires actor_id, actor_kind, role.")
    elif actor.get("actor_kind") != "human" and not automated_review:
        bad("NON_HUMAN_DECISION_ACTOR", "actor.actor_kind", f"Actor {actor.get('actor_kind')!r} cannot approve.")

    if not isinstance(src, dict):
        bad("UNAUTHORIZED_DECISION_SOURCE", "source", "Missing decision source metadata.")
    else:
        trust, ch, ref = src.get("trust_level"), src.get("channel"), src.get("reference")
        if trust != ("automated" if automated_review else "verified_human") or ch in {"agent_claimed", "automation_default", None} or not isinstance(ref, str) or not ref.strip():
            bad("UNAUTHORIZED_DECISION_SOURCE", "source", f"Untrusted source (channel={ch!r}, trust_level={trust!r}).")
        for k in ("run_id", "gate_id", "step_id", "choice", "harness", "interaction_id"):
            if k in src and (not isinstance(src[k], str) or not src[k].strip()):
                bad("INVALID_DECISION_SCHEMA", f"source.{k}", f"source.{k} must be non-empty.")
        if "selection_channel" in src and src["selection_channel"] not in {"native_select", "text_code", "human_cli"}:
            bad("UNAUTHORIZED_DECISION_SOURCE", "source.selection_channel", f"Invalid selection_channel {src['selection_channel']!r}.")
        for dk in ("prompt_digest", "binding_digest"):
            if dk in src and (not isinstance(src[dk], str) or not DIGEST_RE.fullmatch(src[dk])):
                bad("INVALID_DECISION_SCHEMA", f"source.{dk}", f"source.{dk} must be sha256 digest.")

    if decision_data.get("superseded_by"):
        bad("DECISION_SUPERSEDED", "superseded_by", f"Decision {did!r} superseded by {decision_data['superseded_by']!r}.")
    if _parse_rfc3339(decision_data.get("decided_at")) is None:
        bad("INVALID_TIMESTAMP", "decided_at", "Invalid RFC 3339 decided_at.")
    if (exp_raw := decision_data.get("expires_at")) is not None:
        exp_at = _parse_rfc3339(exp_raw)
        if exp_at is None:
            bad("INVALID_TIMESTAMP", "expires_at", "Invalid RFC 3339 expires_at.")
        elif exp_at <= (now or datetime.now(timezone.utc)):
            bad("DECISION_EXPIRED", "expires_at", f"Decision {did!r} expired at {exp_raw}.")

    target = decision_data.get("target")
    t_digests: dict[str, str] = {}
    if not isinstance(target, dict):
        bad("INVALID_DECISION_SCHEMA", "target", "Decision target is required.")
    else:
        if object_id is not None and target.get("object_id") != object_id:
            bad("OBJECT_MISMATCH", "target.object_id", f"Expected {object_id!r}, got {target.get('object_id')!r}.")
        if version is not None and target.get("version") != version:
            bad("VERSION_MISMATCH", "target.version", f"Expected {version!r}, got {target.get('version')!r}.")
        for fn, pat in (("contract_id", CONTRACT_ID_RE), ("contract_revision", REVISION_RE)):
            val = target.get(fn)
            if fn in target and (not isinstance(val, str) or not pat.fullmatch(val)):
                bad("INVALID_DECISION_SCHEMA", f"target.{fn}", f"Invalid {fn}: {val!r}.")
        if contract_id is not None and (target.get("contract_id") or target.get("object_id")) != contract_id:
            bad("CONTRACT_MISMATCH", "target.contract_id", f"Expected contract {contract_id!r}.")
        if contract_revision is not None and target.get("contract_revision") != contract_revision:
            bad("WRONG_VERSION_REFERENCE", "target.contract_revision", f"Expected revision {contract_revision!r}.")
        raw_d = target.get("content_digests")
        if verify_digests:
            disk_d = raw_d
            if kind in {"REQUIREMENT_CONFIRMATION", "GOVERNANCE_DECISION"} and isinstance(raw_d, dict) and ("prompt_digest" in raw_d or "binding_digest" in raw_d):
                disk_d = {k: v for k, v in raw_d.items() if k not in {"prompt_digest", "binding_digest"}}
                for mk in ("prompt_digest", "binding_digest"):
                    if mk in raw_d and (not isinstance(src, dict) or raw_d[mk] != src.get(mk)):
                        bad("CONTENT_DIGEST_MISMATCH", f"target.content_digests.{mk}", f"{mk} mismatch.")
            if disk_d or not isinstance(raw_d, dict) or not raw_d:
                _verify_digests_map(project_root, disk_d, viols, field_path="target.content_digests", missing_code="MISSING_BOUND_ARTIFACT",
                    mismatch_code="CONTENT_DIGEST_MISMATCH")
        elif not isinstance(raw_d, dict) or not raw_d:
            bad("MISSING_BOUND_ARTIFACT", "target.content_digests", "Non-empty digest map required.")
        if isinstance(raw_d, dict):
            t_digests = {str(k): str(v) for k, v in raw_d.items()}

    scope = decision_data.get("scope")
    inc: list[str] = []
    exc: list[str] = []
    if not isinstance(scope, dict):
        bad("INVALID_DECISION_SCHEMA", "scope", "Decision scope must be an object.")
    else:
        if kind == "REFACTOR_AUTHORIZATION" and scope.keys() - {"included", "excluded"}:
            bad("INVALID_DECISION_SCHEMA", "scope", "Use only included and excluded scope references.")
        ri, re_ = scope.get("included"), scope.get("excluded")
        if not isinstance(ri, list) or not ri or not all(isinstance(x, str) and x.strip() for x in ri):
            bad("INVALID_DECISION_SCHEMA", "scope.included", "Non-empty string list required.")
        else:
            inc = list(ri)
        if not isinstance(re_, list) or not all(isinstance(x, str) and x.strip() for x in re_):
            bad("INVALID_DECISION_SCHEMA", "scope.excluded", "String list required.")
        else:
            exc = list(re_)
        if overlap := sorted(set(inc) & set(exc)):
            bad("CONFLICTING_AUTHORIZATION_SCOPE", "scope", f"Scope overlap: {overlap}.")
        if verdict == "PARTIAL_APPROVE" and "ALL" in inc:
            bad("PARTIAL_APPROVE_CANNOT_CLAIM_ALL", "scope.included", "PARTIAL_APPROVE cannot include 'ALL'.")
        for item in requested_scope:
            if item in exc or ("ALL" not in inc and item not in inc):
                bad("OUT_OF_AUTHORIZED_SCOPE", "scope", f"Item {item!r} outside {did!r} scope.")
        if kind == "ACCEPTANCE_SIGNOFF":
            gran = scope.get("signoff_granularity")
            if isinstance(target, dict) and target.get("object_kind") not in ACCEPT_SIGNOFF_OBJECT_KINDS:
                bad("INVALID_DECISION_SCHEMA", "target.object_kind", "Must target product_release or acceptance_batch.")
            if gran not in SIGNOFF_GRANULARITY_RANK:
                bad("MISSING_SIGNOFF_GRANULARITY", "scope.signoff_granularity", "Requires ITEM, BATCH, or RELEASE.")
            elif signoff_granularity is not None:
                if signoff_granularity not in SIGNOFF_GRANULARITY_RANK:
                    bad("INVALID_SIGNOFF_GRANULARITY", "signoff_granularity", f"Unknown granularity: {signoff_granularity!r}.")
                elif SIGNOFF_GRANULARITY_RANK[gran] < SIGNOFF_GRANULARITY_RANK[signoff_granularity]:
                    bad("SIGNOFF_SCOPE_INSUFFICIENT", "scope.signoff_granularity", f"{gran!r} < required {signoff_granularity!r}.")
                elif signoff_granularity == "RELEASE" and ((isinstance(target,
                    dict) and target.get("object_kind") != "product_release") or verdict != "APPROVE" or exc):
                    bad("SIGNOFF_SCOPE_INSUFFICIENT", "scope", "RELEASE requires full APPROVE without exclusions.")

    if kind == "DELIVERY_AUTHORIZATION":
        pids = decision_data.get("prerequisites")
        if not isinstance(pids, list) or not pids or not all(isinstance(x, str) and DECISION_RE.fullmatch(x) for x in pids):
            bad("MISSING_REVIEW_APPROVAL", "prerequisites", "Requires REVIEW_APPROVAL prerequisite IDs.")
        else:
            p_map = {p.get("decision_id"): p for p in prerequisites if isinstance(p, dict) and p.get("decision_id")}
            a_src = src if isinstance(src, dict) else {}
            matched = False
            for pid in pids:
                p_doc = p_map.get(pid)
                if p_doc is None:
                    bad("PREREQUISITE_INVALID", "prerequisites", f"Missing prerequisite {pid!r}.")
                    continue
                p_res = verify_authorization(
                    project_root, p_doc, required_kind="REVIEW_APPROVAL",
                    object_id=target.get("object_id") if isinstance(target, dict) else None,
                    version=target.get("version") if isinstance(target, dict) else None,
                    now=now, verify_digests=verify_digests,
                )
                if not p_res["valid"]:
                    bad("PREREQUISITE_INVALID", f"prerequisites.{pid}", f"Invalid {pid!r}: {p_res['violations'][0]['code']}.")
                    continue
                if p_doc.get("target", {}).get("content_digests") != t_digests:
                    bad("CONTENT_DIGEST_MISMATCH", f"prerequisites.{pid}.target.content_digests", f"Digests differ from {pid!r}.")
                    continue
                p_src = p_doc.get("source") if isinstance(p_doc.get("source"), dict) else {}
                comb_err = False
                for sk, lbl in (("reference", "source.reference"), ("gate_id", "source.gate_id")):
                    av, pv = a_src.get(sk), p_src.get(sk)
                    combined = (event and a_src.get("choice") == "approve-and-build" and a_src == p_src
                                and decision_data.get("scope") == p_doc.get("scope") and did != pid)
                    if isinstance(av, str) and av and av == pv and not combined:
                        bad("COMBINED_DECISION_FORBIDDEN", f"prerequisites.{pid}.{lbl}", f"Cannot share {lbl} with {pid!r}.")
                        comb_err = True
                p_sc = p_doc.get("scope") if isinstance(p_doc.get("scope"), dict) else {}
                r_inc = [x for x in (p_sc.get("included") or []) if isinstance(x, str)]
                r_exc = [x for x in (p_sc.get("excluded") or []) if isinstance(x, str)]
                sc_err = False
                if "ALL" in inc and (lost := sorted(set(r_exc) - set(exc))):
                    bad("OUT_OF_APPROVED_SCOPE", "scope.excluded", f"Missing exclusions from {pid!r}: {lost}.")
                    sc_err = True
                if ov := sorted(set(inc) & set(r_exc)):
                    bad("CONFLICTING_AUTHORIZATION_SCOPE", "scope.included", f"Includes excluded items from {pid!r}: {ov}.")
                    sc_err = True
                if r_inc and "ALL" not in r_inc:
                    if "ALL" in inc:
                        bad("OUT_OF_APPROVED_SCOPE", "scope.included", f"Cannot claim 'ALL' over subset {pid!r}.")
                        sc_err = True
                    elif extra := sorted(set(inc) - set(r_inc)):
                        bad("OUT_OF_APPROVED_SCOPE", "scope.included", f"Not approved in {pid!r}: {extra}.")
                        sc_err = True
                if not comb_err and not sc_err:
                    matched = True
            if not matched:
                bad("MISSING_REVIEW_APPROVAL", "prerequisites", "No valid matching REVIEW_APPROVAL prerequisite.")

    return _result(viols, decision_id=did, decision_kind=kind, already_authorized=not viols)


def load_roles_raw(project_root: Path | None = None) -> dict[str, Any] | None:
    """Load ``contracts/roles.json`` from the project or packaged repository contracts."""
    if project_root is not None:
        installed = project_root / ".sdd" / "contracts" / "roles.json"
        if installed.exists() or installed.is_symlink():
            path = checked_regular_file(project_root, ".sdd/contracts/roles.json")
            data = load_strict_json(path)
            return data if isinstance(data, dict) else None
    repo_contracts = Path(__file__).resolve().parents[2] / "contracts"
    candidate = repo_contracts / "roles.json"
    if candidate.exists() or candidate.is_symlink():
        data = load_strict_json(checked_regular_file(repo_contracts, "roles.json"))
        return data if isinstance(data, dict) else None
    return None


GOVERNANCE_PATH = ".sdd/governance.json"


def governance_policy(doc: dict[str, Any]) -> dict[str, Any]:
    """Projection reviewed by the human, excluding APPLY-generated bookkeeping."""
    policy = {k: v for k, v in doc.items() if k not in {"ratified_at", "updated_at", "approved_decisions"}}
    policy["delivery_phase"] = {k: v for k, v in doc["delivery_phase"].items() if k != "decided_by_decision_id"}
    return policy


def governance_digest(doc: dict[str, Any]) -> str:
    raw = json.dumps(governance_policy(doc), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_governance_policy(project_root: Path, doc: Any) -> list[dict[str, str]]:
    dc = _import_data_contracts()
    violations = dc.validate_schema(doc, dc.load_contract_schema(project_root, "governance"))
    if violations:
        return violations
    phase = doc["delivery_phase"]
    baseline = phase["compatibility_baseline"].strip()
    if not baseline or baseline.startswith("[") or (phase["phase"] == "ONLINE_MAINTENANCE" and baseline.upper() == "N/A"):
        _v(violations, "INVALID_COMPATIBILITY_BASELINE", "delivery_phase.compatibility_baseline",
           "Specify the actual supported baseline for the proposed phase.")
    for code, path, reason in _conditions().governance_errors(doc, project_root):
        _v(violations, code, path, reason)
    return violations


def governance_approval_errors(project_root: Path, decision: Any, ref: str, *, applied: bool = False) -> list[dict[str, str]]:
    dc = _import_data_contracts()
    errors = dc.validate_schema(decision, dc.load_contract_schema(project_root, "human-decision"))
    if errors:
        return errors
    check = verify_authorization(project_root, decision, required_kind="GOVERNANCE_DECISION",
                                 object_id="project-governance", requested_scope=("ALL",))
    errors = check["violations"]
    if errors:
        return errors
    target = decision["target"]
    source = decision["source"]
    approval = {
        "review-initial-governance": "approve-governance",
        "review-feature-governance": "approve-governance",
        "review-governance-summary": "confirm-spec",
        # Previously ratified policy remains readable. No new APPLY may
        # derive governance authority from a product review.
        "review-prototype": "confirm-prototype" if applied else None,
        "review-spec-summary": "confirm-spec" if applied else None,
    }.get(source.get("step_id"))
    if (not ref.startswith("decisions/") or not ref.lower().endswith(".json")
            or source["channel"] != "workflow_gate" or not approval or source.get("choice") != approval
            or not target["content_digests"].get("binding_digest")
            or target.get("object_kind") != "governance" or decision["verdict"] != "APPROVE"
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", str(target.get("version")))
            or decision["scope"].get("excluded") != [] or not DIGEST_RE.fullmatch(str(target.get("baseline_fingerprint")))
            or not DIGEST_RE.fullmatch(str(target.get("governance_digest")))):
        _v(errors, "INVALID_GOVERNANCE_DECISION", ref,
           "Restore a complete project approval bound to the proposed governance and prior baseline.")
    return errors


def _format_governance_summary(proposal: Mapping[str, Any], candidate: Mapping[str, Any]) -> str:
    dp = candidate["delivery_phase"]
    vo = candidate["verification_obligations"]
    parts = [
        f"version {candidate['version']}",
        f"phase {dp['phase']} (baseline {dp['compatibility_baseline']})",
        f"verification layers {', '.join(vo['layers'])}",
    ]
    if summary := str(proposal.get("summary") or "").strip():
        parts.append(summary)
    if principles := candidate.get("principles"):
        parts.append("principles: " + "; ".join(f"{p['id']} {p['statement']}" for p in principles))
    if boundaries := candidate.get("boundaries"):
        parts.append("boundaries: " + "; ".join(f"{b['id']} ({b['kind']}): {b['responsibility']}" for b in boundaries))
    if invariants := candidate.get("invariants"):
        parts.append("invariants: " + "; ".join(f"{inv['id']} {inv['statement']}" for inv in invariants))
    return "; ".join(parts)


def _missing_governance_action(root: Path) -> str:
    folder = root / "decisions"
    try:
        if not folder.exists() and not folder.is_symlink():
            return "INITIALIZE_GOVERNANCE"
        if _is_symlink_or_reparse(folder):
            return "RESTORE_GOVERNANCE"
        for entry in sorted(folder.iterdir(), key=lambda p: p.name):
            if not entry.name.lower().endswith(".json"):
                continue
            decision = load_strict_json(checked_regular_file(root, f"decisions/{entry.name}"))
            if _import_data_contracts().may_have_approved_governance(decision):
                return "RESTORE_GOVERNANCE"
    except (OSError, ValueError):
        return "RESTORE_GOVERNANCE"
    return "INITIALIZE_GOVERNANCE"


def _check_ratification(project_root, doc, snapshot, records, violations):
    refs = doc.get("approved_decisions", [])
    phase_ref = doc["delivery_phase"].get("decided_by_decision_id")
    ratified_at = doc.get("ratified_at")
    if not refs:
        if ratified_at is not None or phase_ref is not None:
            _v(violations, "MISSING_GOVERNANCE_DECISION", "approved_decisions",
               "Restore the decisions for the declared ratification or delivery phase.")
        return "UNRATIFIED"
    if not _parse_rfc3339(ratified_at):
        _v(violations, "INVALID_RATIFICATION_TIME", "ratified_at", "Restore the first approval timestamp.")
    seen = set()
    dc = _import_data_contracts()
    for i, ref in enumerate(refs):
        try:
            norm_ref = validate_rel_path(ref)
            raw = checked_regular_file(project_root, norm_ref).read_bytes()
            snapshot[norm_ref] = dc.sha256_bytes(raw)
            decision = dc.load_strict_json_bytes(raw, norm_ref)
            errors = governance_approval_errors(project_root, decision, norm_ref, applied=True)
            if errors:
                for err in errors:
                    violations.append({**err, "path": f"{norm_ref}:{err['path']}"})
                continue
            did = decision["decision_id"]
            if did in seen:
                raise ValueError(f"Duplicate approval {did}.")
            seen.add(did)
            target = decision["target"]
            records.append({"decision": did, "record": norm_ref, "target": target, "scope": decision["scope"]})
            if i == 0 and decision["decided_at"] != ratified_at:
                _v(violations, "RATIFICATION_TIME_MISMATCH", "ratified_at", f"Restore first approval time from {norm_ref}.")
            if i == len(refs) - 1:
                if target["version"] != doc["version"] or target["governance_digest"] != governance_digest(doc):
                    _v(violations, "GOVERNANCE_CONTENT_MISMATCH", norm_ref,
                       "Restore the approved policy. Propose changes against that baseline.")
                if phase_ref != did:
                    _v(violations, "GOVERNANCE_PHASE_MISMATCH", "delivery_phase.decided_by_decision_id",
                       f"Restore the delivery phase approved by {did}.")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            _v(violations, "INVALID_GOVERNANCE_DECISION", ref, f"Restore and verify {ref}: {exc}")
    return "RATIFIED"


def check_engineering_governance(
    project_root: Path, *, expected: str | None = None, approved_decision_path: str | None = None,
    require_approved_decision: bool = False, require_ratified: bool = False,
    require_present: bool = False, proposal: dict[str, Any] | None = None,
    include_document: bool = False, read_bytes=None,
) -> dict[str, Any]:
    """Inspect the live charter; admission and re-baselining additionally require ratification."""
    dc = _import_data_contracts()
    violations: list[dict[str, str]] = []
    records: list[dict[str, Any]] = []
    snapshot: dict[str, str] = {}
    status = "INVALID"
    doc = None
    try:
        try:
            if read_bytes is None:
                (project_root / GOVERNANCE_PATH).lstat()
                raw = checked_regular_file(project_root, GOVERNANCE_PATH).read_bytes()
            else:
                raw = read_bytes(GOVERNANCE_PATH)
        except FileNotFoundError:
            status = "MISSING"
        else:
            snapshot[GOVERNANCE_PATH] = dc.sha256_bytes(raw)
            doc = dc.load_strict_json_bytes(raw, GOVERNANCE_PATH)
            violations.extend(validate_governance_policy(project_root, doc))
            if not violations:
                status = _check_ratification(project_root, doc, snapshot, records, violations)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        _v(violations, "INVALID_GOVERNANCE_FILE", GOVERNANCE_PATH, f"Repair the governance file: {exc}")
    if violations:
        status = "INVALID"
    action = {"INVALID": "REPAIR_GOVERNANCE", "UNRATIFIED": "PROPOSE_GOVERNANCE", "RATIFIED": "CONTINUE"}.get(status)
    if status == "MISSING":
        action = _missing_governance_action(project_root)
    proposal_summary = ""
    if proposal is not None:
        candidate = proposal.get("candidate")
        proposal_errors = validate_governance_policy(project_root, candidate)
        if not proposal_errors and proposal.get("target_version") != candidate["version"]:
            _v(proposal_errors, "GOVERNANCE_PROPOSAL_MISMATCH", "target_version", "Review the complete candidate version.")
        if proposal_errors and not violations:
            action = "REVISE_PROPOSAL"
        elif not proposal_errors:
            proposal_summary = _format_governance_summary(proposal, candidate)
        violations.extend(proposal_errors)
    if require_present and status == "MISSING":
        hint = ("Restore the original charter and verify its decisions." if action == "RESTORE_GOVERNANCE"
                else "Run sdd-init to install the governance seed.")
        _v(violations, "MISSING_GOVERNANCE_FILE", GOVERNANCE_PATH, f"{action}: {hint}")
    if require_approved_decision and not approved_decision_path:
        _v(violations, "MISSING_GOVERNANCE_DECISION", GOVERNANCE_PATH, "Rebaselining requires the approved decision path.")
    if approved_decision_path:
        try:
            norm_approved = validate_rel_path(approved_decision_path)
        except ValueError:
            norm_approved = None
        if norm_approved is None or not records or records[-1]["record"] != norm_approved:
            if status in {"UNRATIFIED", "RATIFIED"}:
                action = "APPLY_APPROVED_GOVERNANCE"
            _v(violations, "INVALID_GOVERNANCE_DECISION", approved_decision_path, "Apply the exact approved proposal before continuing.")
    if (require_ratified or require_approved_decision) and status in {"MISSING", "UNRATIFIED"}:
        _v(violations, "GOVERNANCE_NOT_RATIFIED", GOVERNANCE_PATH, f"{status}: {action} before continuing.")
    fingerprint = "sha256:" + hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode("utf-8")).hexdigest()
    if expected is not None and fingerprint != expected:
        _v(violations, "GOVERNANCE_BASELINE_CHANGED", GOVERNANCE_PATH, "Governance changed; reauthorize current scope.")
        if status == "RATIFIED":
            action = "REAUTHORIZE"
    reasons = [v["code"] for v in violations]
    if not reasons and status != "RATIFIED":
        reasons.append("MISSING_GOVERNANCE_FILE" if status == "MISSING" else "NO_APPROVED_DECISION")
    result = _result(violations, fingerprint=fingerprint, decisions=records, status=status,
                     usable=status == "RATIFIED" and not violations, reasons=reasons, next_action=action)
    if proposal_summary:
        result["proposal_summary"] = proposal_summary
    if include_document:
        result.update(artifact="governance", path=GOVERNANCE_PATH, digest=snapshot.get(GOVERNANCE_PATH), data=doc)
    return result


def require_governance(project_root: Path) -> dict[str, Any]:
    """Shared guard for formal project-script entry points."""
    result = check_engineering_governance(project_root, require_ratified=True, include_document=True)
    if not result["usable"]:
        violation = result["violations"][0]
        raise ContractIOError(f"{result['status']} {result['next_action']} at {violation['path']}: {violation['message']}")
    return result


def _require_ratified_admission(project_root: Path, result: dict[str, Any]) -> dict[str, Any]:
    """Enforce ratified governance admission at the domain layer rather than CLI only."""
    if not result.get("valid"):
        return result
    admission = check_engineering_governance(project_root, require_ratified=True)
    return result if admission["usable"] else admission


def _mode_allows_write(mode_writes: list[str], targets: tuple[str, ...]) -> bool:
    for target in targets:
        if any(
            entry == target or target.startswith(f"{entry}.") or entry.startswith(f"{target}.")
            for entry in mode_writes
        ):
            return True
    return False


_OWNERSHIP_PREFIX_KINDS = (
    (".sdd/cleanup/", "cleanup_plans"),
    ("tests/research/", "research_evidence"),
    ("tests/explore/", "explore_experiments"),
    ("bugs/", "bug_packages"),
    ("refactors/", "refactor_packages"),
    ("decisions/", "human_decision"),
    ("evidence/qa/", "qa_verification"),
    ("evidence/implement/", "implement_self_check"),
    ("evidence/architect/", "architect_repro_baseline"),
    ("evidence/", "evidence_records"),
)
_OWNERSHIP_SUFFIX_KINDS = (
    ("contract.json", "spec"),
    ("prototype.html", "prototype"),
    ("uat.json", "uat_expectation"),
    ("tasks.json", "tasks"),
    ("acceptance.json", "acceptance_ledger"),
)


def check_ownership(
    matrix: dict[str, Any],
    *,
    actor: str,
    path: str,
    operation: str = "write",
    asset_category: str | None = None,
    artifact_kind: str | None = None,
    field: str | None = None,
    contract_state: str | None = None,
    role: str | None = None,
    mode: str | None = None,
    human_approved: bool | None = None,
    has_assignment: bool | None = None,
    approved_paths: Sequence[str] | None = None,
    roles_registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Enforce unified 5-Role / 9-Command write sovereignty from ``contracts/roles.json``."""
    viols: list[dict[str, str]] = []
    def bad(code, msg):
        _v(viols, code, norm_path, msg)
    if operation not in {"read", "write", "append", "delete"}:
        raise ContractIOError(f"Unsupported operation {operation!r}.")
    norm_path = validate_rel_path(path) if path != "project-layout" else path
    reg = roles_registry if isinstance(roles_registry, dict) else matrix
    commands = reg.get("commands") or {}
    actors = reg.get("actors") or matrix.get("actors") or {}
    if actor not in commands and actor not in actors:
        bad("UNKNOWN_ACTOR", f"Unknown or retired actor {actor!r}.")
        return _result(viols, actor=actor, path=norm_path, operation=operation, role=role, mode=mode)

    is_cmd = actor in commands
    cap = commands[actor] if is_cmd else actors[actor]
    exp_role = cap.get("role") if is_cmd else None
    if role is not None and is_cmd and role != exp_role:
        bad("ROLE_MISMATCH", f"{actor!r} binds to {exp_role!r}, not {role!r}.")

    eff_mode, mode_spec = mode, None
    if is_cmd:
        cmodes = cap.get("modes") or {}
        eff_mode = cap.get("default_mode") if eff_mode is None else eff_mode
        if eff_mode not in cmodes:
            bad("INVALID_MODE", f"Invalid mode {eff_mode!r} for {actor!r}.")
        else:
            mode_spec = cmodes[eff_mode]

    if mode_spec is not None and operation != "read":
        if not (mode_spec.get("writes") or []):
            bad("MODE_WRITE_VIOLATION", f"{actor!r} ({eff_mode!r}) is zero-write.")
        if (rd := mode_spec.get("requires_human_decision")) and human_approved is not True:
            bad("MISSING_HUMAN_APPROVAL", f"{actor!r} ({eff_mode!r}) requires {rd}.")
        if mode_spec.get("requires_non_empty_assignment") and has_assignment is not True:
            bad("EMPTY_TASK_ASSIGNMENT", f"{actor!r} ({eff_mode!r}) requires non-empty assignment.")

    p = norm_path.casefold() if sys.platform == "win32" else norm_path
    if p.startswith(".sdd/contracts/") and operation != "read":
        bad("OWNERSHIP_VIOLATION", ".sdd/contracts/ is read-only.")
    if (p.startswith(".sdd/workflows/runs/") or (p.startswith(".sdd/workflows/") and p.endswith(".lock"))
        or asset_category == "engine_runtime_state") and actor != "workflow-engine":
        bad("ENGINE_STATE_ISOLATION_VIOLATION", f"Actor {actor!r} cannot access Engine state.")
    if actor == "explore-experiment" and operation != "read":
        if not (p.startswith("tests/explore/") or artifact_kind in {"explore_experiments",
            "evidence_records"}) or asset_category in {"product_implementation", "requirement_contract", "governance",
            "engine_runtime_state"} or artifact_kind == "formal_tests":
            bad("EXPERIMENT_ISOLATION_VIOLATION", f"Explore actor cannot write {norm_path!r}.")

    if p.casefold() == "agents.md":
        artifact_kind = "agents_entrypoint"
    elif artifact_kind is None:
        if p == ".sdd/governance.json":
            artifact_kind = "policy"
        elif p in {"spec.md", "uat.md", "tasks.md", "acceptance.md"} or p.endswith(("/spec.md", "/uat.md", "/tasks.md", "/acceptance.md")):
            artifact_kind = (
                "spec" if p.endswith("spec.md")
                else ("uat_expectation" if p.endswith("uat.md")
                      else ("tasks" if p.endswith("tasks.md") else "acceptance_ledger"))
            )
            if operation != "read":
                bad("LEGACY_DATA_PROTOCOL", f"Legacy Markdown {norm_path!r} is retired; use JSON.")
        else:
            artifact_kind = next((k for s, k in _OWNERSHIP_SUFFIX_KINDS if p == s or p.endswith(f"/{s}")), None)
            if artifact_kind is None:
                artifact_kind = next((k for pref, k in _OWNERSHIP_PREFIX_KINDS if p.startswith(pref)), None)
    if artifact_kind == "acceptance_findings":
        artifact_kind = "acceptance_ledger"
        if operation != "read" and (p == "acceptance.md" or p.endswith("/acceptance.md")):
            bad("LEGACY_DATA_PROTOCOL", f"Legacy Markdown {norm_path!r} is retired; use JSON.")

    if operation != "read":
        if asset_category == "requirement_contract" or artifact_kind in {"spec", "prototype", "uat_expectation"}:
            if field in {"status", "execution_status", "actual_result", "actual_results", "evidence", "evidence_refs", "deviation", "signoff",
                "signoff_decision", "verdict", "executed_at", "baseline_status"} or (artifact_kind == "uat_expectation"
                and field == "uat_execution_fields"):
                bad("UAT_EXPECTATION_WRITE_VIOLATION", f"Execution field {field!r} forbidden in uat.json.")
            if field == "lifecycle_state_freeze" and actor != "workflow-engine":
                bad("FIELD_OWNERSHIP_VIOLATION", "Only workflow-engine may freeze lifecycle_state.")
            if contract_state in {"APPROVED", "SUPERSEDED", "ABANDONED"} and actor != "workflow-engine":
                bad("IMMUTABLE_APPROVED_REVISION", f"Contract state {contract_state!r} is immutable.")
            allowed_req = {"sdd.implement"} if (actor == "sdd.implement" and eff_mode == "CLEANUP_APPLY") else ({"sdd.specify",
                "workflow-engine"} if artifact_kind == "spec" else {"sdd.specify"})
            if actor not in allowed_req:
                bad("UAT_EXPECTATION_WRITE_VIOLATION" if artifact_kind == "uat_expectation" else "OWNERSHIP_VIOLATION",
                    f"{actor!r} cannot {operation} {artifact_kind!r}.")

        if artifact_kind == "tasks":
            if field in {"runtime_continuation_pointers", "assigned_tasks", "current_batch", "run_id", "cursor", "resume_from"}:
                bad("FIELD_OWNERSHIP_VIOLATION", f"Runtime field {field!r} forbidden in tasks.json.")
            elif field in {"checkboxes", "status", "verified_evidence_refs", "research_conclusion", "research_evidence_verified",
                "execution_status"} and actor != "sdd.implement":
                bad("FIELD_OWNERSHIP_VIOLATION", f"Only sdd.implement may update {field!r}.")
            elif field in {"task_graph", "phases", "context", "verification_coverage", "research_evidence_planning",
                "planning_fields"} and actor != "sdd.tasks":
                bad("FIELD_OWNERSHIP_VIOLATION", f"Only sdd.tasks may update {field!r}.")
            elif actor not in {"sdd.tasks", "sdd.implement"}:
                bad("OWNERSHIP_VIOLATION", f"{actor!r} cannot modify tasks.json.")

        if artifact_kind == "acceptance_ledger":
            if operation == "delete" or (field is not None and operation != "append"):
                bad("FIELD_OWNERSHIP_VIOLATION", "acceptance.json is append-only.")
            if field == "runtime_continuation_pointers":
                bad("FIELD_OWNERSHIP_VIOLATION", f"Runtime field {field!r} forbidden in acceptance.json.")
            elif field in {"acceptance_signoff", "uat_signoff", "human_signoff", "uat_rounds"} and actor not in {"workflow-engine", "human"}:
                bad("FIELD_OWNERSHIP_VIOLATION", f"Only workflow-engine/human may update {field!r} in acceptance.json.")
            elif field in {"fix_records", "repair_verifications"} and actor != "sdd.implement":
                bad("FIELD_OWNERSHIP_VIOLATION", f"Only sdd.implement may update {field!r} in acceptance.json.")
            elif field in {"finding_classification", "findings", "triage_findings"} and actor not in {"sdd.bug", "workflow-engine"}:
                bad("FIELD_OWNERSHIP_VIOLATION", f"Only sdd.bug/workflow-engine may update {field!r} in acceptance.json.")

        if p.startswith("evidence/qa/") or artifact_kind == "qa_verification" or field == "qa_verification":
            if not (actor == "sdd.converge" and eff_mode == "VERIFY"):
                bad("EVIDENCE_ISOLATION_VIOLATION", "Only sdd.converge (VERIFY) writes evidence/qa/.")
        elif p.startswith("evidence/implement/") or artifact_kind == "implement_self_check" or field == "implement_self_check":
            if actor not in {"sdd.implement", "explore-experiment"}:
                bad("EVIDENCE_ISOLATION_VIOLATION", "Only sdd.implement/explore-experiment writes evidence/implement/.")
        elif p.startswith("evidence/architect/") or artifact_kind == "architect_repro_baseline" or field == "architect_repro_baseline":
            if actor not in {"sdd.bug", "sdd.refactor"}:
                bad("EVIDENCE_ISOLATION_VIOLATION", "Only sdd.bug/sdd.refactor writes evidence/architect/.")
        elif actor == "sdd.converge" and eff_mode == "VERIFY" and p.startswith("evidence/") and not p.startswith("evidence/qa/"):
            bad("EVIDENCE_ISOLATION_VIOLATION", "QA VERIFY writes strictly inside evidence/qa/.")

        if actor == "sdd.implement" and eff_mode == "CLEANUP_APPLY" and approved_paths is not None:
            if norm_path not in {validate_rel_path(ap) for ap in approved_paths if isinstance(ap, str) and ap.strip()}:
                bad("OUT_OF_APPROVED_CLEANUP_PLAN", f"{norm_path!r} outside approved cleanup plan.")

        single_owners = (
            ("policy", {"sdd.govern", "human"}, "Only sdd.govern/human writes .sdd/governance.json."),
            ("bug_packages", {"sdd.bug", "human"}, "Only sdd.bug/human writes bug packages."),
            ("refactor_packages", {"sdd.refactor", "human"}, "Only sdd.refactor/human writes refactor packages."),
            ("cleanup_plans", {"sdd.refactor"}, "Only sdd.refactor writes .sdd/cleanup/."),
            ("acceptance_ledger", {"sdd.bug", "sdd.implement", "workflow-engine", "human"}, "Invalid writer for acceptance.json."),
        )
        for ak, allowed, msg in single_owners:
            if artifact_kind == ak and actor not in allowed:
                bad("OWNERSHIP_VIOLATION", msg)
        if artifact_kind == "agents_entrypoint":
            if actor not in {"sdd-init", "human"}:
                bad("FIELD_OWNERSHIP_VIOLATION" if field else "OWNERSHIP_VIOLATION",
                    f"{actor!r} cannot write AGENTS.md.")
            elif actor == "sdd-init" and (field != "agents_managed_index" or operation == "delete"):
                bad("FIELD_OWNERSHIP_VIOLATION", "sdd-init may only merge the managed AGENTS.md index.")
        if artifact_kind == "research_evidence" and (actor != "sdd.research" or eff_mode == "EVALUATE"):
            bad("OWNERSHIP_VIOLATION", "Only sdd.research (INVESTIGATE) writes tests/research/.")
        if actor == "sdd.research" and not p.startswith(("tests/research/", "tests/explore/")):
            bad("OWNERSHIP_VIOLATION", "sdd.research writes only inside tests/research/ or tests/explore/.")
        if (artifact_kind == "human_decision" or field == "decision_record") and actor not in {"workflow-engine", "human"}:
            bad("OWNERSHIP_VIOLATION", "Only workflow-engine/human writes DEC-###.")
        if actor != "sdd.implement" and actor.startswith("sdd.") and (asset_category == "product_implementation" or artifact_kind in {"source_and_config",
            "formal_tests"}):
            bad("OWNERSHIP_VIOLATION", f"{actor!r} cannot modify product code or formal tests.")

        if not viols and mode_spec is not None and not (actor == "sdd.implement" and eff_mode == "CLEANUP_APPLY"):
            targets: list[str] = []
            if asset_category and artifact_kind:
                targets.append(f"{asset_category}.{artifact_kind}")
            if asset_category:
                targets.append(asset_category)
            if artifact_kind in {"qa_verification", "implement_self_check", "architect_repro_baseline"}:
                targets.append(f"delivery_acceptance_records.evidence_records.{artifact_kind}")
            elif artifact_kind:
                for cn, cb in (reg.get("asset_categories") or {}).items():
                    if artifact_kind in (cb.get("artifacts") or {}):
                        targets.extend([f"{cn}.{artifact_kind}", cn])
            if not targets and p:
                if p.startswith(".sdd/cleanup/"):
                    targets.extend(["delivery_acceptance_records.cleanup_plans", "delivery_acceptance_records"])
                elif p.startswith("evidence/"):
                    targets.append("delivery_acceptance_records.evidence_records")
                elif p.startswith("tests/research/"):
                    targets.append("test_assets.research_evidence")
                elif p.startswith("tests/explore/"):
                    targets.append("test_assets.explore_notes")
                elif p.startswith("tests/"):
                    targets.append("test_assets.formal_tests")
                elif p.startswith("refactors/"):
                    targets.append("delivery_acceptance_records.refactor_packages")
                elif p.startswith("bugs/"):
                    targets.append("delivery_acceptance_records.bug_packages")
                elif p.startswith("decisions/"):
                    targets.append("delivery_acceptance_records.human_decision")
                elif p.startswith("specs/"):
                    targets.append("requirement_contract")
                elif p == ".sdd/governance.json":
                    targets.append("governance.policy")
                else:
                    targets.append("product_implementation")
            if targets and not _mode_allows_write(list(mode_spec.get("writes") or []), tuple(targets)):
                bad("MODE_WRITE_VIOLATION", f"{actor!r} ({eff_mode!r}) lacks write permission for {norm_path!r}.")

    return _result(viols, actor=actor, role=role or exp_role, mode=eff_mode, path=norm_path, operation=operation)


def check_evidence(
    project_root: Path,
    evidence_data: Any,
    *,
    product_version: str | None = None,
    contract_id: str | None = None,
    contract_revision: str | None = None,
    expected_target_refs: tuple[str, ...] = (),
    expected_os: str | None = None,
    expected_runtime: str | None = None,
    require_before_after: bool = False,
    require_runnable_demo: bool = False,
    check_promotion: bool = False,
    verify_files: bool = True,
    verify_source_digests: bool = True,
    historical: bool = False,
) -> dict[str, Any]:
    viols: list[dict[str, str]] = []
    def bad(code, path, msg):
        _v(viols, code, path, msg)
    if not isinstance(evidence_data, dict):
        bad("INVALID_EVIDENCE_SCHEMA", "evidence", "Evidence must be a JSON object.")
        return _result(viols, reusable=False)
    if evidence_data.get("schema_version") != "1.0":
        bad("INVALID_EVIDENCE_SCHEMA", "schema_version", "schema_version must be '1.0'.")
    if historical:
        verify_source_digests = False
    eid = evidence_data.get("evidence_id", "")
    if not isinstance(eid, str) or not EVIDENCE_RE.fullmatch(eid):
        bad("INVALID_ID", "evidence_id", f"Invalid evidence_id: {eid!r}.")
    kind = evidence_data.get("evidence_kind")
    if kind not in EVIDENCE_KINDS:
        bad("INVALID_EVIDENCE_SCHEMA", "evidence_kind", f"Unknown evidence_kind: {kind!r}.")

    subj = evidence_data.get("subject")
    trefs: list[str] = []
    if not isinstance(subj, dict) or not isinstance(subj.get("object_id"), str) or not subj["object_id"].strip():
        bad("INVALID_EVIDENCE_SCHEMA", "subject", "subject.object_id is required.")
    elif not isinstance(rr := subj.get("target_refs"), list) or not rr or not all(isinstance(x, str) and x.strip() for x in rr):
        bad("INVALID_EVIDENCE_SCHEMA", "subject.target_refs", "Non-empty target_refs required.")
    else:
        trefs = rr
    for ref in expected_target_refs:
        if ref not in trefs:
            bad("SCOPE_MISMATCH", "subject.target_refs", f"{eid!r} omits target ref {ref!r}.")

    binding = evidence_data.get("version_binding")
    if not isinstance(binding, dict):
        bad("INVALID_EVIDENCE_SCHEMA", "version_binding", "version_binding is required.")
    else:
        pv, cref = binding.get("product_version"), binding.get("contract_ref")
        if product_version is not None and (not isinstance(pv, dict) or pv.get("version_id") != product_version):
            bad("VERSION_MISMATCH", "version_binding.product_version", f"Expected {product_version!r}.")
        if contract_id is not None and (not isinstance(cref, dict) or cref.get("contract_id") != contract_id):
            bad("CONTRACT_MISMATCH", "version_binding.contract_ref", f"Expected contract {contract_id!r}.")
        if contract_revision is not None and (not isinstance(cref, dict) or cref.get("revision") != contract_revision):
            bad("WRONG_VERSION_REFERENCE", "version_binding.contract_ref.revision", f"Expected revision {contract_revision!r}.")
        if verify_files and not historical:
            if isinstance(cref, dict) and isinstance(cref.get("content_digests"), dict) and cref["content_digests"]:
                _verify_digests_map(project_root, cref["content_digests"], viols, field_path="version_binding.contract_ref.content_digests",
                    missing_code="STALE_EVIDENCE", mismatch_code="STALE_EVIDENCE")
            # Case-bound records re-expand and compare all inputs below (including empty package markers).
            if "verification" not in evidence_data and verify_source_digests and isinstance(sd := binding.get("source_digests"), dict) and sd:
                _verify_digests_map(project_root, sd, viols, field_path="version_binding.source_digests",
                                    missing_code="STALE_EVIDENCE", mismatch_code="STALE_EVIDENCE")

    env = evidence_data.get("environment")
    if not isinstance(env, dict):
        bad("INVALID_EVIDENCE_SCHEMA", "environment", "environment metadata required.")
    else:
        for k in ("os", "runtime", "deployment_target", "data_profile"):
            if not isinstance(env.get(k), str) or not env[k].strip():
                bad("INVALID_EVIDENCE_SCHEMA", f"environment.{k}", f"environment.{k} required.")
        if env.get("contains_sensitive_data") is not False:
            bad("SENSITIVE_DATA_FORBIDDEN", "environment.contains_sensitive_data", "Sensitive data forbidden.")
        if expected_os is not None and env.get("os") != expected_os:
            bad("ENVIRONMENT_MISMATCH", "environment.os", f"Expected OS {expected_os!r}.")
        if expected_runtime is not None and env.get("runtime") != expected_runtime:
            bad("ENVIRONMENT_MISMATCH", "environment.runtime", f"Expected runtime {expected_runtime!r}.")

    inp, method, prod = evidence_data.get("input"), evidence_data.get("method"), evidence_data.get("producer")
    if not isinstance(inp, dict) or not isinstance(inp.get("summary"), str) or not inp["summary"].strip():
        bad("INVALID_EVIDENCE_SCHEMA", "input", "input.summary required.")
    if not isinstance(method, dict) or not isinstance(method.get("command_or_steps"), str) or not method["command_or_steps"].strip():
        bad("INVALID_EVIDENCE_SCHEMA", "method", "method.command_or_steps required.")
    if _parse_rfc3339(evidence_data.get("recorded_at")) is None:
        bad("INVALID_TIMESTAMP", "recorded_at", "Invalid RFC 3339 recorded_at.")
    if not isinstance(prod, dict) or not all(isinstance(prod.get(k), str) and prod[k].strip() for k in ("producer_kind", "producer_id")):
        bad("INVALID_EVIDENCE_SCHEMA", "producer", "producer_kind and producer_id required.")

    st = evidence_data.get("execution_status")
    if st not in EVIDENCE_STATUSES:
        bad("INVALID_EVIDENCE_SCHEMA", "execution_status", f"Invalid status: {st!r}.")
    elif st == "FALSIFIED" and kind != "EXPERIMENT_RUN":
        bad("INVALID_FALSIFIED_STATUS", "execution_status", "FALSIFIED valid only for EXPERIMENT_RUN.")
    elif st in {"NOT_RUN", "UNVERIFIABLE"}:
        bad("EVIDENCE_NOT_EXECUTED", "execution_status", f"{eid!r} status {st!r} cannot verify.")

    actual = evidence_data.get("actual_result")
    if kind in {"BEHAVIOR_BASELINE", "REFACTOR_TARGET_CHECK"} and isinstance(actual, dict) and not isinstance(actual.get("metrics"), dict):
        bad("INVALID_EVIDENCE_SCHEMA", "actual_result.metrics", "Record observations in a metrics object.")
    if not isinstance(actual, dict) or not isinstance(actual.get("summary"), str) or not actual["summary"].strip():
        bad("INVALID_EVIDENCE_SCHEMA", "actual_result", "actual_result.summary required.")
    else:
        if "ui_checks" in actual and st == "PASSED" and not viols:
            _check_ui_artifacts(evidence_data, viols)
        if require_before_after:
            ba = actual.get("before_after")
            if not isinstance(ba,
                dict) or ba.get("before_status") != "FAILED" or ba.get("after_status") != "PASSED" or ba.get("comparable_conditions") is not True:
                bad("INVALID_BEFORE_AFTER_EVIDENCE", "actual_result.before_after", "Requires FAILED->PASSED under comparable_conditions=true.")
            else:
                bv, av = ba.get("before_product_version"), ba.get("after_product_version")
                if bv and av and bv == av:
                    bad("INVALID_BEFORE_AFTER_EVIDENCE", "actual_result.before_after", "Before/after versions must differ.")
                if product_version is not None and av and av != product_version:
                    bad("VERSION_MISMATCH", "actual_result.before_after.after_product_version", f"Expected {product_version!r}, got {av!r}.")
            if kind == "REGRESSION_CHECK" and (not isinstance(method,
                dict) or method.get("reproducible") is not True or method.get("kind") != "automated_test"):
                bad("AGENT_DEPENDENT_VERIFICATION", "method", "Regression requires reproducible automated_test.")
        if require_runnable_demo:
            errs = _validate_demo_artifacts(project_root, actual.get("artifacts"), verify_files=verify_files)
            if errs:
                bad("DEMO_NOT_RUNNABLE", "actual_result.artifacts", " ".join(errs))
            if actual.get("demo_runnable") is not True or st not in {"PASSED", "FALSIFIED"}:
                bad("DEMO_NOT_RUNNABLE", "actual_result.demo_runnable", "Demo requires demo_runnable=true and executed outcome.")

    ta = evidence_data.get("test_asset")
    if check_promotion and not isinstance(ta, dict):
        bad("MISSING_TEST_ASSET_METADATA", "test_asset", "test_asset required for promotion/CI check.")
    elif isinstance(ta, dict):
        tid, lst, ci_d = ta.get("test_id", ""), ta.get("lifecycle_state"), ta.get("ci_discovery")
        if not isinstance(tid, str) or not TEST_RE.fullmatch(tid):
            bad("INVALID_ID", "test_asset.test_id", f"Invalid test_id: {tid!r}.")
        if "scratch" in str(ta.get("asset_path", "")).replace("\\", "/").lower().split("/") and lst == "PROMOTED":
            bad("INVALID_TEST_PROMOTION", "test_asset.asset_path", "Promote a controlled asset, not a scratch script.")
        if lst not in TEST_LIFECYCLE_STATES:
            bad("INVALID_TEST_LIFECYCLE", "test_asset.lifecycle_state", f"Unknown lifecycle_state: {lst!r}.")
        if lst == "EXPERIMENTAL":
            if ta.get("reverse_imports"):
                bad("EXPERIMENT_REVERSE_DEPENDENCY", "test_asset.reverse_imports", "Production code cannot depend on experiments.")
            if ci_d != "excluded":
                bad("EXPERIMENT_NOT_EXCLUDED_FROM_CI", "test_asset.ci_discovery", "Experimental assets must set ci_discovery='excluded'.")
        elif lst == "PROMOTED":
            pr = ta.get("promotion_record")
            if not isinstance(pr, dict) or pr.get("desensitized") is not True or not isinstance(method,
                dict) or method.get("reproducible") is not True or not isinstance(env,
                dict) or env.get("contains_sensitive_data") is not False or pr.get("target_ci_tier") not in CI_TIERS or ci_d != pr.get("target_ci_tier") or not isinstance(pr.get("contract_or_finding_refs"), list) or not pr["contract_or_finding_refs"]:
                bad("INVALID_TEST_PROMOTION", "test_asset.promotion_record", "Promoted test asset metadata incomplete.")
        elif lst == "RETIRED" and not ta.get("retirement_reason") and not ta.get("superseded_by"):
            bad("INVALID_TEST_RETIREMENT", "test_asset.retirement_reason", "Requires retirement_reason or superseded_by.")

    if "verification" in evidence_data and verify_files:
        try:
            evidence_tools().validate(parse_test_report, project_root, evidence_data, live=verify_source_digests,
                                      acceptance_resolver=evidence_acceptance)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            bad("STALE_EVIDENCE", "verification", str(exc))

    return _result(viols, evidence_id=eid, evidence_kind=kind, execution_status=st,
                   reusable=not viols and verify_files and verify_source_digests and st in {"PASSED", "FALSIFIED"})


def find_experiment_evidence(project_root: Path, *, target_refs: tuple[str, ...]) -> dict[str, Any]:
    """Find candidate Explore records; scope/constraints still require consumer evaluation."""
    root = project_root / "tests" / "explore"
    candidates: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    if not root.exists():
        return _result(errors, candidates=candidates)
    for directory in (project_root, root.parent, root):
        if _is_symlink_or_reparse(directory) or not directory.is_dir():
            raise ContractIOError(f"Linked or invalid experiment directory: {directory}")
    for folder in sorted(root.iterdir()):
        if not re.fullmatch(r"EXP-[0-9]{3,}-[a-z0-9-]+", folder.name):
            continue
        if _is_symlink_or_reparse(folder) or not folder.is_dir():
            errors.append(_violation("INVALID_EXPERIMENT_DIRECTORY", folder.name, "Expected a regular experiment directory."))
            continue
        for file in sorted(folder.glob("EVD-*.json")):
            rel = file.relative_to(project_root).as_posix()
            try:
                data = load_strict_json(checked_regular_file(project_root, rel))
                if not isinstance(data, dict):
                    raise ContractIOError("Expected one existing evidence record per EVD file.")
                subject = data.get("subject")
                if not isinstance(subject, dict) or not isinstance(subject.get("object_id"), str):
                    raise ContractIOError("Invalid experiment subject.")
                refs = subject.get("target_refs", [])
                if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
                    raise ContractIOError("Invalid experiment target_refs.")
                if not set(refs + [subject.get("object_id")]).intersection(target_refs):
                    continue
                result = check_evidence(project_root, data, require_runnable_demo=False)
                record_id = data.get("evidence_id")
                binding = data.get("version_binding")
                source_digests = binding.get("source_digests") if isinstance(binding, dict) else None
                if (data.get("evidence_kind") != "EXPERIMENT_RUN"
                    or subject.get("object_kind") != "experiment"
                    or not folder.name.startswith(str(subject.get("object_id")) + "-")
                    or file.stem != record_id
                    or not isinstance(source_digests, dict)
                    or not source_digests):
                    raise ContractIOError("Experiment identity, filename or live source binding missing or inconsistent.")
                candidates.append({"path": rel, "evidence_id": record_id,
                                   "subject": subject, "execution_status": result["execution_status"],
                                   "candidate_valid": result["reusable"],
                                   "violations": result["violations"]})
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append(_violation("INVALID_EXPERIMENT_EVIDENCE", rel, str(exc)))
    counts: dict[str, int] = {}
    for item in candidates:
        ident = item["evidence_id"]
        counts[ident] = counts.get(ident, 0) + 1
    for item in candidates:
        if counts[item["evidence_id"]] > 1:
            item["candidate_valid"] = False
            item["violations"].append(_violation("DUPLICATE_EVIDENCE_ID", item["path"], "Multiple records claim the same evidence ID."))
    return _result(errors, candidates=candidates)


def _check_routing_cleanliness(domain_result: Any, violations: list[dict[str, str]]) -> None:
    if not isinstance(domain_result, dict):
        _v(violations, "INVALID_STATE_SCHEMA", "domain_result", "domain_result must be an object.")
        return
    outcome = domain_result.get("outcome")
    if not isinstance(outcome, str) or not outcome.strip():
        _v(violations, "INVALID_STATE_SCHEMA", "domain_result.outcome", "domain_result.outcome is required.")
    elif ROUTING_OUTCOME_PREFIX_RE.match(outcome) or not DOMAIN_OUTCOME_RE.fullmatch(outcome):
        _v(violations, "ROUTING_DIRECTIVE_FORBIDDEN", "domain_result.outcome", f"Outcome {outcome!r} violates domain outcome rules.")

    stack: list[Any] = [domain_result]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            forbidden = sorted(FORBIDDEN_ROUTING_KEYS.intersection(cur))
            if forbidden:
                _v(violations, "ROUTING_DIRECTIVE_FORBIDDEN", "domain_result", f"Routing key(s) forbidden in domain_result: {forbidden}.")
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)


def _validate_finding_3d(finding: Any, path_prefix: str, violations: list[dict[str, str]]) -> None:
    if not isinstance(finding, dict):
        _v(violations, "INVALID_FINDING_SCHEMA", path_prefix, "Finding must be an object.")
        return
    fid = finding.get("finding_id", "")
    if not isinstance(fid, str) or not FINDING_RE.fullmatch(fid):
        _v(violations, "INVALID_ID", f"{path_prefix}.finding_id", f"Invalid finding_id: {fid!r}.")
    nature = finding.get("finding_nature")
    repro = finding.get("reproduction_evidence")
    disp = finding.get("disposition")
    if nature not in FINDING_NATURES:
        _v(violations, "INVALID_FINDING_NATURE", f"{path_prefix}.finding_nature", f"Invalid finding_nature: {nature!r}.")
    if repro not in REPRODUCTION_EVIDENCES:
        _v(violations, "INVALID_REPRODUCTION_EVIDENCE", f"{path_prefix}.reproduction_evidence", f"Invalid reproduction_evidence: {repro!r}.")
    if disp not in FINDING_DISPOSITIONS:
        _v(violations, "INVALID_FINDING_DISPOSITION", f"{path_prefix}.disposition", f"Invalid disposition: {disp!r}.")
    if nature == "PENDING" and (repro not in {"NOT_REPRODUCED", "BLOCKED"} or disp not in {"CLARIFY", "DEFER"}):
        _v(violations, "INVALID_PENDING_FINDING", path_prefix,
            f"Pending finding {fid!r} requires NOT_REPRODUCED or BLOCKED evidence and a CLARIFY or DEFER disposition.")
    if repro == "NOT_REPRODUCED" and disp == "FIX":
        _v(violations, "FIX_WITHOUT_REPRODUCTION", path_prefix, f"Finding {fid!r} cannot have disposition='FIX' when NOT_REPRODUCED.")
    if nature == "SPEC_CONFORMING" and disp == "FIX":
        _v(violations, "CHANGE_REQUEST_MASKED_AS_FIX", path_prefix,
            f"Finding {fid!r} is SPEC_CONFORMING and must become CHANGE_REQUEST/NO_CHANGE/DEFER, not FIX.")
    if nature in {"UNSPECIFIED", "CONTRACT_CONFLICT"} and disp == "FIX":
        _v(violations, "AMBIGUITY_MASKED_AS_FIX", path_prefix, f"Finding {fid!r} has nature {nature!r} and must route to CLARIFY/DEFER, not FIX.")


def _has_bound_refactor_evidence(
    records_by_id: dict[str, dict[str, Any]],
    evidence_ids: Any,
    refactor_id: Any,
    product_version: Any,
) -> bool:
    if (
        not isinstance(refactor_id, str)
        or not REFACTOR_RE.fullmatch(refactor_id)
        or not isinstance(product_version, str)
        or not product_version.strip()
        or not isinstance(evidence_ids, list)
        or not all(isinstance(eid, str) for eid in evidence_ids)
    ):
        return False

    passed_kinds = set()
    for evidence_id in evidence_ids:
        record = records_by_id.get(evidence_id)
        if record is None or record.get("execution_status") != "PASSED":
            continue
        subject = record.get("subject")
        if (
            not isinstance(subject, dict)
            or subject.get("object_kind") != "refactor_scope"
            or subject.get("object_id") != refactor_id
        ):
            continue
        binding = record.get("version_binding")
        version = binding.get("product_version") if isinstance(binding, dict) else None
        if isinstance(version, dict) and version.get("version_id") == product_version:
            passed_kinds.add(record.get("evidence_kind"))

    return {"BEHAVIOR_BASELINE", "REFACTOR_TARGET_CHECK"} <= passed_kinds


class UnsafeTestReport(ContractIOError):
    """Raised for a test report that must never be parsed (entity declarations, oversize)."""


def _parse_junit_report(raw: bytes) -> dict[str, set[str]]:
    if len(raw) > JUNIT_MAX_BYTES:
        raise UnsafeTestReport(f"Test report exceeds {JUNIT_MAX_BYTES} bytes.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ContractIOError(f"Test report is not UTF-8: {exc}") from exc
    lowered = text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise UnsafeTestReport("Test report must not declare a DOCTYPE or entities.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ContractIOError(f"Test report is not well-formed XML: {exc}") from exc
    if root.tag not in {"testsuite", "testsuites"}:
        raise ContractIOError("Expected a JUnit testsuite or testsuites root.")
    results: dict[str, set[str]] = {}
    for case in root.iter("testcase"):
        name = case.get("name")
        if not name:
            raise ContractIOError("JUnit test case is missing its name.")
        classname = case.get("classname") or ""
        test_id = f"{classname}::{name}" if classname else name
        tags = {child.tag for child in case}
        if tags & {"failure", "error"}:
            status = "FAILED"
        elif "skipped" in tags:
            status = "SKIPPED"
        else:
            status = "PASSED"
        results.setdefault(test_id, set()).add(status)
    return results


def _conditions():
    _import_data_contracts()
    import sdd_conditions
    return sdd_conditions


def evidence_tools():
    _import_data_contracts()
    try:
        import sdd_evidence
    except ImportError:
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import sdd_evidence
    return sdd_evidence


def assess_evidence(project, spec):
    return evidence_tools().assess(project, spec, check_evidence, evidence_acceptance)


def _report_formats():
    _import_data_contracts()
    try:
        import sdd_reports
    except ImportError:
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import sdd_reports
    return sdd_reports


def parse_test_report(raw: bytes, report_format: str) -> dict[str, set[str]]:
    if len(raw) > JUNIT_MAX_BYTES:
        raise UnsafeTestReport(f"Test report exceeds {JUNIT_MAX_BYTES} bytes.")
    return _report_formats().parse(raw, report_format, _parse_junit_report)


def _load_report_set(
    project_root: Path,
    reports: Any,
    product_version: str | None,
    revision: str | None,
    violations: list[dict[str, str]],
    *,
    allow_before: bool,
) -> dict[str, dict[str, Any]]:
    loaded: dict[str, dict[str, Any]] = {}
    if reports is None:
        return loaded
    if not isinstance(reports, list):
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "test_reports", "test_reports must be a list.")
        return loaded
    seen: dict[str, dict[str, Any]] = {}
    for idx, report in enumerate(reports):
        prefix = f"test_reports[{idx}]"
        before = len(violations)
        if not isinstance(report, dict):
            _v(violations, "INVALID_VERIFICATION_SCHEMA", prefix, "Test report entry must be an object.")
            continue
        report_id = report.get("report_id")
        if not isinstance(report_id, str) or not report_id.strip():
            _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.report_id", "report_id must be a non-empty string.")
        elif report_id in seen:
            if seen[report_id] != report:
                _v(violations, "CONFLICTING_VERIFICATION_RESULTS", f"{prefix}.report_id", f"Conflicting report {report_id!r}.")
            continue
        else:
            seen[report_id] = report
        phase = report.get("phase", "AFTER_FIX")
        if phase not in {"BEFORE_FIX", "AFTER_FIX"} or (phase == "BEFORE_FIX" and not allow_before):
            _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.phase",
                "phase must be AFTER_FIX (BEFORE_FIX is valid only for Accept repair verification).")
        if report.get("format") not in _report_formats().FORMATS:
            _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.format", "Unsupported test report format.")
        digest = report.get("digest")
        if not isinstance(digest, str) or not DIGEST_RE.fullmatch(digest):
            _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.digest", "digest must be 'sha256:<64 lowercase hex>'.")
        entrypoint = report.get("entrypoint")
        if not isinstance(entrypoint, str) or not entrypoint.strip():
            _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.entrypoint", "entrypoint must name the project's standard test entry.")
        if phase == "BEFORE_FIX":
            report_version = report.get("product_version")
            if not isinstance(report_version, str) or not report_version.strip():
                _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.product_version", "A BEFORE_FIX report must name the build it ran against.")
        elif product_version is not None and report.get("product_version") != product_version:
            _v(violations, "VERSION_MISMATCH", f"{prefix}.product_version",
                f"Report is bound to {report.get('product_version')!r}, not target build {product_version!r}.")
        if revision is not None and report.get("contract_revision") != revision:
            _v(violations, "WRONG_VERSION_REFERENCE", f"{prefix}.contract_revision",
                f"Report is bound to {report.get('contract_revision')!r}, not contract revision {revision!r}.")
        target_refs = report.get("target_refs")
        validated_target_refs: list[str] | None = None
        if target_refs is not None:
            if (
                not isinstance(target_refs, list)
                or not target_refs
                or not all(isinstance(r, str) and r.strip() for r in target_refs)
            ):
                _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.target_refs",
                    "target_refs must be a non-empty list of non-empty strings when present.")
            else:
                validated_target_refs = list(target_refs)
        target_tests = report.get("target_tests")
        validated_target_tests: dict[str, list[str]] | None = None
        if target_tests is not None:
            if (
                not isinstance(target_tests, dict)
                or not target_tests
                or not all(
                    isinstance(k, str)
                    and k.strip()
                    and isinstance(v, list)
                    and bool(v)
                    and all(isinstance(t, str) and t.strip() for t in v)
                    for k, v in target_tests.items()
                )
            ):
                _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.target_tests",
                    "target_tests must be a non-empty mapping from ref ID to non-empty list of test IDs.")
            else:
                validated_target_tests = {k: list(v) for k, v in target_tests.items()}
        if len(violations) > before:
            continue
        try:
            target = checked_regular_file(project_root, report.get("path"))
            raw = target.read_bytes()
        except (ContractIOError, OSError) as exc:
            _v(violations, "INVALID_TEST_REPORT", f"{prefix}.path", f"Cannot read test report: {exc}")
            continue
        if "sha256:" + hashlib.sha256(raw).hexdigest() != digest:
            _v(violations, "STALE_TEST_REPORT", f"{prefix}.digest", f"Test report {report.get('path')!r} no longer matches its recorded digest.")
            continue
        try:
            parsed = parse_test_report(raw, report["format"])
        except UnsafeTestReport as exc:
            _v(violations, "UNSAFE_TEST_REPORT", f"{prefix}.path", str(exc))
            continue
        except ValueError as exc:
            _v(violations, "INVALID_TEST_REPORT", f"{prefix}.path", str(exc))
            continue
        bindings = report.get("case_bindings")
        layer = report.get("layer")
        if (layer is not None and layer not in ("UNIT", "INTEGRATION", "DELIVERABLE")) or (
            bindings is not None and (not isinstance(bindings, list) or not bindings or not all(
                isinstance(b, dict) and isinstance(b.get("test_id"), str) and b["test_id"] in parsed
                and b.get("layer") in ("UNIT", "INTEGRATION", "DELIVERABLE")
                and isinstance(b.get("condition_refs"), list) and b["condition_refs"]
                and all(isinstance(ref, str) and ref.strip() for ref in b["condition_refs"]) for b in bindings
            ))
        ):
            _v(violations, "INVALID_VERIFICATION_SCHEMA", prefix, "Invalid layer or per-case binding.")
            continue
        if (sources := report.get("source_digests")) is not None:
            if phase == "BEFORE_FIX":
                # The archived report predates the fix. Its original inputs need not be the live build.
                if not isinstance(sources, dict) or not sources or any(
                    not k or not isinstance(v, str) or not DIGEST_RE.fullmatch(v) for k, v in sources.items()
                ):
                    _v(violations, "INVALID_TEST_REPORT", prefix, "Invalid historical source digests.")
            else:
                _verify_digests_map(project_root, sources, violations, field_path=f"{prefix}.source_digests", missing_code="MISSING_SOURCE", mismatch_code="STALE_TEST_REPORT")
        if report.get("environment") is not None:
            try:
                evidence_tools()._validate_env(report["environment"])
            except ValueError as exc:
                _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{prefix}.environment", str(exc))
        loaded[report_id] = {
            "source_digests": report.get("source_digests"),
            "layer": layer,
            "case_bindings": bindings,
            "environment": report.get("environment"),
            "phase": phase,
            "product_version": report.get("product_version"),
            "results": parsed,
            "target_refs": validated_target_refs,
            "target_tests": validated_target_tests,
        }
    return loaded


def _merge_report_results(loaded: dict[str, dict[str, Any]], report_ids: Any = None) -> dict[str, set[str]]:
    results: dict[str, set[str]] = {}
    for report_id, report in loaded.items():
        if report_ids is not None and report_id not in report_ids:
            continue
        for test_id, statuses in report["results"].items():
            results.setdefault(test_id, set()).update(statuses)
    return results


def _load_test_reports(
    project_root: Path,
    reports: Any,
    product_version: str | None,
    revision: str | None,
    violations: list[dict[str, str]],
) -> dict[str, set[str]]:
    loaded = _load_report_set(project_root, reports, product_version, revision, violations, allow_before=False)
    return _merge_report_results(loaded)

def _evidence_matches_scope(
    record: dict[str, Any],
    product_version: str | None,
    contract_id: str | None,
    revision: str | None,
) -> bool:
    binding = record.get("version_binding") if isinstance(record.get("version_binding"), dict) else {}
    pv = binding.get("product_version")
    if product_version is not None and not (isinstance(pv, dict) and pv.get("version_id") == product_version):
        return False
    cref = binding.get("contract_ref")
    if contract_id is not None and not (isinstance(cref, dict) and cref.get("contract_id") == contract_id):
        return False
    if revision is not None and not (isinstance(cref, dict) and cref.get("revision") == revision):
        return False
    return True


def _validate_deliver_baseline(
    baseline: Any, product_version: str | None, contract_id: str | None, revision: str | None,
    included: list[str], passing_exact: dict[str, set[str]], human_exact: set[str],
    not_applicable_exact: set[str], violations: list[dict[str, str]],
) -> None:
    if not isinstance(baseline, dict):
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "deliver_baseline", "deliver_baseline must be a JSON object.")
        return
    bc, br, bv = baseline.get("contract_id"), baseline.get("contract_revision"), baseline.get("product_version")
    bi, be = baseline.get("included"), baseline.get("excluded", [])
    if not isinstance(bc, str) or not bc.strip():
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "deliver_baseline.contract_id", "Baseline requires contract_id.")
    elif contract_id is not None and bc != contract_id:
        _v(violations, "CONTRACT_MISMATCH", "domain_result.scope.object_id", f"State contract {contract_id!r} != {bc!r}.")
    if not isinstance(br, str) or not REVISION_RE.fullmatch(br):
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "deliver_baseline.contract_revision", "Baseline requires contract_revision (vN).")
    elif revision is not None and br != revision:
        _v(violations, "WRONG_VERSION_REFERENCE", "domain_result.scope.contract_revision", f"State revision {revision!r} != {br!r}.")
    if bv is not None:
        if not isinstance(bv, str) or not bv.strip():
            _v(violations, "INVALID_VERIFICATION_SCHEMA", "deliver_baseline.product_version", "Invalid baseline product_version.")
        elif product_version is not None and bv != product_version:
            _v(violations, "VERSION_MISMATCH", "product_version", f"State build {product_version!r} != {bv!r}.")
    if not isinstance(bi, list) or not bi or not all(isinstance(x, str) and x.strip() for x in bi):
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "deliver_baseline.included", "Baseline requires non-empty included list.")
    else:
        for req_ref in bi:
            if req_ref not in included:
                _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Approved item {req_ref!r} missing from scope.")
    if not isinstance(be, list) or not all(isinstance(x, str) and x.strip() for x in be):
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "deliver_baseline.excluded", "Baseline excluded must be a string list.")
    else:
        for exc_ref in be:
            if exc_ref in included:
                _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Excluded item {exc_ref!r} in scope.")
    req_conds = baseline.get("required_conditions")
    if not isinstance(req_conds, list) or not req_conds:
        _v(violations, "MISSING_REQUIRED_VERIFICATION", "deliver_baseline.required_conditions", "Baseline requires non-empty required_conditions.")
        return
    for idx, entry in enumerate(req_conds):
        pfx = f"deliver_baseline.required_conditions[{idx}]"
        if not isinstance(entry, dict):
            _v(violations, "INVALID_VERIFICATION_SCHEMA", pfx, "Required condition must be an object.")
            continue
        cref, layer, na = entry.get("condition_ref"), entry.get("layer"), entry.get("not_applicable", False)
        if not isinstance(cref, str) or not cref.strip() or layer not in VERIFICATION_LAYERS or not isinstance(na,
            bool) or (na and layer != "INTEGRATION"):
            _v(violations, "INVALID_VERIFICATION_SCHEMA", pfx, "Invalid required_conditions entry.")
        elif layer == "HUMAN_JUDGMENT" and cref not in human_exact:
            _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"Missing HUMAN_JUDGMENT for {cref!r}.")
        elif layer == "INTEGRATION" and na and layer not in passing_exact.get(cref, set()) and cref not in not_applicable_exact:
            _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"INTEGRATION {cref!r} lacks verification or not_applicable_reason.")
        elif layer != "HUMAN_JUDGMENT" and not (layer == "INTEGRATION" and na) and layer not in passing_exact.get(cref, set()):
            _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"Missing passing {layer} verification for {cref!r}.")


def _verify_state_verifications(
    project_root: Path, state_data: dict[str, Any], domain_result: Any, human_state: Any,
    records_by_id: dict[str, dict[str, Any]], violations: list[dict[str, str]],
    *, repair_mode: bool = False, deliver_baseline: Any = None,
) -> None:
    if not isinstance(domain_result, dict):
        return
    outcome = domain_result.get("outcome")
    pver = state_data.get("product_version")
    if not isinstance(pver, str) or not pver.strip():
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "product_version", f"{outcome} requires product_version.")
        pver = None
    if repair_mode:
        _, cid, rev, included, _ = _accept_scope(domain_result, violations,
            f"{outcome} requires scope.object_id and non-empty included.", require_contract=(outcome != "VERIFIED"))
        reports = _load_report_set(project_root, state_data.get("test_reports"), pver, rev, violations, allow_before=True)
        after_by_id = {rid: r for rid, r in reports.items() if r["phase"] == "AFTER_FIX"}
        before_by_id = {rid: r for rid, r in reports.items() if r["phase"] == "BEFORE_FIX"}
        all_after = _merge_report_results(after_by_id)
    else:
        scope = domain_result.get("scope")
        cid = rev = None
        included = []
        if (
            isinstance(scope, dict) and isinstance(scope.get("object_id"), str) and scope["object_id"].strip()
            and isinstance(scope.get("contract_revision"), str) and REVISION_RE.fullmatch(scope["contract_revision"])
            and isinstance(scope.get("included"), list) and scope["included"] and all(isinstance(r, str) and r.strip() for r in scope["included"])
        ):
            cid, rev, included = scope["object_id"], scope["contract_revision"], scope["included"]
        else:
            _v(violations, "INVALID_VERIFICATION_SCHEMA", "domain_result.scope",
                "READY_FOR_ACCEPTANCE requires scope.object_id, contract_revision and non-empty included.")
        after_by_id = _load_report_set(project_root, state_data.get("test_reports"), pver, rev, violations, allow_before=False)
        before_by_id = {}
        all_after = _merge_report_results(after_by_id)
    references = {}
    if (deliver_baseline or {}).get("conditions"):
        if plan := deliver_baseline.get("reuse_plan"):
            if not isinstance(plan, dict) or not all(isinstance(plan.get(k), str) for k in ("path", "digest")):
                _v(violations, "STALE_SATISFIED_EVIDENCE", "reuse_plan", "Invalid reference to reviewed plan.")
                return
            snapshot, errors = load_tasks_snapshot(project_root, plan["path"])
            violations.extend(errors)
            if not snapshot or _import_data_contracts().compute_tasks_planning_digest(snapshot.doc) != plan["digest"]:
                _v(violations, "STALE_SATISFIED_EVIDENCE", "reuse_plan", "Reviewed plan changed.")
            elif any(c.get("product_version") != pver for c in snapshot.doc.get("satisfied_by_evidence", [])):
                _v(violations, "STALE_SATISFIED_EVIDENCE", "reuse_plan", "Wrong target build.")
            else:
                _verify_satisfied_by_evidence(project_root, snapshot, rev, violations, contract_id=cid, references=references)
        _check_execution_bindings(after_by_id, [*records_by_id.values(), *references.values()], violations)
    if human_state != "PENDING":
        _v(violations, "HUMAN_DECISION_NOT_PENDING", "human_decision_state", f"{outcome} must leave human_decision_state PENDING.")
    items = domain_result.get("required_verifications")
    if not isinstance(items, list) or not items:
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "domain_result.required_verifications", "required_verifications must be non-empty.")
        return

    pass_exact: dict[str, set[str]] = {}
    pass_base: dict[str, set[str]] = {}
    hum_exact: set[str] = set()
    hum_base: set[str] = set()
    na_exact: set[str] = set()
    reg_findings: set[str] = set()
    for idx, item in enumerate(items):
        pfx = f"domain_result.required_verifications[{idx}]"
        if not isinstance(item, dict):
            _v(violations, "INVALID_VERIFICATION_SCHEMA", pfx, "Verification item must be an object.")
            continue
        ref, layer = item.get("condition_ref"), item.get("layer")
        tests, ev_refs, reason = item.get("tests", []), item.get("evidence_refs", []), item.get("not_applicable_reason")
        frefs = item.get("finding_refs", []) if repair_mode else []
        bfix = item.get("before_fix") if repair_mode else None
        aids = item.get("after_report_ids") if repair_mode else None
        shape_ok = (
            isinstance(ref, str) and ref.strip() and layer in VERIFICATION_LAYERS
            and isinstance(tests, list) and all(isinstance(t, str) and t.strip() for t in tests)
            and isinstance(ev_refs, list) and all(isinstance(e, str) and EVIDENCE_RE.fullmatch(e) for e in ev_refs)
            and (reason is None or (isinstance(reason, str) and reason.strip()))
            and (not repair_mode or (
                isinstance(frefs, list) and all(isinstance(f, str) and FINDING_RE.fullmatch(f) for f in frefs)
                and (bfix is None or isinstance(bfix, dict))
                and (aids is None or (isinstance(aids, list) and aids and all(isinstance(r, str) and r.strip() for r in aids)))
                and (item.get("regression") is None or isinstance(item["regression"], bool))
            ))
        )
        if not shape_ok:
            _v(violations, "INVALID_VERIFICATION_SCHEMA", pfx, "Malformed verification item.")
            continue
        base = ref.split("/", 1)[0]
        covered = set(frefs) | ({base} if repair_mode and FINDING_RE.fullmatch(base) else set())
        if layer == "HUMAN_JUDGMENT":
            if tests or ev_refs or reason is not None or bfix is not None:
                _v(violations, "INVALID_VERIFICATION_SCHEMA", pfx, "HUMAN_JUDGMENT cannot carry automated verification.")
            else:
                hum_exact.add(ref)
                hum_base.add(base)
            continue
        if reason is not None:
            if layer != "INTEGRATION" or tests or ev_refs or bfix is not None:
                _v(violations, "INVALID_VERIFICATION_SCHEMA", pfx, "not_applicable_reason is INTEGRATION-only without tests/evidence.")
            else:
                na_exact.add(ref)
            continue
        if not tests and not ev_refs:
            _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"{layer} for {ref!r} names no test or evidence.")
            continue
        ok = True
        pool = None
        if repair_mode and aids is not None:
            pool = set(aids)
            for rid in aids:
                if rid not in after_by_id:
                    ok = False
                    _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"{rid!r} is not a recorded AFTER_FIX report.")
        res_map = _merge_report_results(after_by_id, pool) if (repair_mode and pool is not None) else all_after
        checked_reports = (
            [after_by_id[rid] for rid in pool if rid in after_by_id]
            if (repair_mode and pool is not None)
            else list(after_by_id.values())
        )
        strict_bindings = bool((deliver_baseline or {}).get("conditions"))
        # Inspect all explicitly mapped cases, including ones omitted by the QA summary.
        if any(statuses != {"PASSED"} for report in after_by_id.values()
               for test, statuses in report["results"].items()
               if _conditions().report_matches(report, ref, layer, test, strict=True)):
            ok = False
            _v(violations, "CONFLICTING_VERIFICATION_RESULTS", pfx, f"Unsuccessful case for {ref}/{layer}.")
        for tid in tests:
            if not any(report["results"].get(tid) == {"PASSED"} and _conditions().report_matches(
                report, ref, layer, tid, strict=strict_bindings
            ) for report in checked_reports):
                ok = False
                _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"Test {tid!r} is not bound to {ref}/{layer}.")
            sts = res_map.get(tid)
            all_sts = all_after.get(tid, set())
            if not sts:
                ok = False
                _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"Test {tid!r} for {ref!r} not executed.")
            elif {"PASSED", "FAILED"} <= sts:
                ok = False
                _v(violations, "CONFLICTING_VERIFICATION_RESULTS", pfx, f"Test {tid!r} both passed and failed.")
            elif "FAILED" in sts:
                ok = False
                _v(violations, "REQUIRED_VERIFICATION_FAILED", pfx, f"Test {tid!r} failed.")
            elif "PASSED" not in sts or any({"PASSED", "SKIPPED"} <= r["results"].get(tid, set()) for r in checked_reports):
                ok = False
                _v(violations, "REQUIRED_VERIFICATION_SKIPPED", pfx, f"Test {tid!r} was skipped.")
            elif pool is not None and "FAILED" in all_sts:
                ok = False
                _v(violations, "CONFLICTING_VERIFICATION_RESULTS" if "PASSED" in all_sts else "REQUIRED_VERIFICATION_FAILED", pfx,
                    f"Test {tid!r} failed in another AFTER_FIX report.")
        item_reg = False
        if repair_mode and bfix is not None:
            brep = before_by_id.get(bfix.get("report_id"))
            ev_ver = bfix.get("product_version")
            names = bfix.get("tests") or tests
            prob = None
            if layer not in {"UNIT", "INTEGRATION"} or not tests:
                prob = "Regression proof requires UNIT/INTEGRATION automated tests."
            elif bfix.get("comparable_conditions") is not True:
                prob = "Before and after runs must use comparable conditions."
            elif brep is None:
                prob = f"{bfix.get('report_id')!r} is not a BEFORE_FIX report."
            elif not isinstance(ev_ver, str) or ev_ver != brep["product_version"] or ev_ver == pver:
                prob = "Failing run must come from an earlier build."
            elif not isinstance(names, list) or not set(names) <= set(tests):
                prob = "before_fix.tests must be a subset of tests."
            else:
                for tid in names:
                    bsts = brep["results"].get(tid, set())
                    if "FAILED" not in bsts or "PASSED" in bsts:
                        prob = f"Test {tid!r} did not fail before fix on {ev_ver!r}."
                        break
            if prob is None:
                item_reg = True
            else:
                ok = False
                _v(violations, "INVALID_BEFORE_AFTER_EVIDENCE", pfx, prob)
        allowed_k = {"automated_test", "live_product_run"} if layer == "DELIVERABLE" else {"automated_test"}
        for eid in ev_refs:
            rec = records_by_id.get(eid)
            original = references.get((eid, ref, layer))
            if original and rec is None:
                continue
            if original and rec != original:
                _v(violations, "CONFLICTING_VERIFICATION_RESULTS", pfx, f"Conflicting evidence ID {eid}.")
            if rec is None:
                ok = False
                _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"Evidence {eid!r} missing.")
                continue
            if rec.get("execution_status") != "PASSED":
                ok = False
                _v(violations, "REQUIRED_VERIFICATION_FAILED", pfx, f"Evidence {eid!r} status {rec.get('execution_status')!r}.")
                continue
            targs = (rec.get("subject") or {}).get("target_refs") or []
            cases = rec.get("verification", {}).get("case_results", [])
            if strict_bindings and not cases and not (
                rec.get("method", {}).get("kind") == "live_product_run" and layer == "DELIVERABLE" and ref in targs
            ):
                ok = False
                _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"Evidence {eid!r} lacks case binding for {ref}/{layer}.")
            if cases and not any(
                c.get("status") == "PASSED" and c["layer"] == layer and ref in c["condition_refs"]
                for c in cases
            ):
                ok = False
                _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"Evidence {eid!r} lacks {ref!r} at {layer}.")
                continue
            if base not in targs or (repair_mode and not set(frefs) <= set(targs)):
                ok = False
                _v(violations, "MISSING_REQUIRED_VERIFICATION", pfx, f"Evidence {eid!r} does not cover {base!r}.")
                continue
            vb = rec.get("version_binding") if isinstance(rec.get("version_binding"), dict) else {}
            pv, cr = vb.get("product_version"), vb.get("contract_ref")
            if pver is not None and not (isinstance(pv, dict) and pv.get("version_id") == pver):
                ok = False
                _v(violations, "VERSION_MISMATCH", pfx, f"Evidence {eid!r} not bound to build {pver!r}.")
            if cid is not None and not (isinstance(cr, dict) and cr.get("contract_id") == cid):
                ok = False
                _v(violations, "CONTRACT_MISMATCH", pfx, f"Evidence {eid!r} not bound to contract {cid!r}.")
            if rev is not None and not (isinstance(cr, dict) and cr.get("revision") == rev):
                ok = False
                _v(violations, "WRONG_VERSION_REFERENCE", pfx, f"Evidence {eid!r} not bound to revision {rev!r}.")
            meth = rec.get("method") if isinstance(rec.get("method"), dict) else {}
            if meth.get("reproducible") is not True or meth.get("kind") not in allowed_k:
                ok = False
                _v(violations, "AGENT_DEPENDENT_VERIFICATION", pfx, f"Evidence {eid!r} is not reproducible {'/'.join(sorted(allowed_k))}.")
                continue
            if repair_mode and rec.get("evidence_kind") == "REGRESSION_CHECK":
                ba = (rec.get("actual_result") or {}).get("before_after")
                if (
                    meth.get("kind") == "automated_test" and isinstance(ba, dict)
                    and ba.get("before_status") == "FAILED" and ba.get("after_status") == "PASSED"
                    and ba.get("comparable_conditions") is True and ba.get("after_product_version") == pver
                    and isinstance(ba.get("before_product_version"), str) and ba["before_product_version"] != pver
                ):
                    item_reg = True
        target_check = (covered | {base}) if repair_mode else {base}
        for rid, rec in records_by_id.items():
            if rid not in ev_refs and rec.get("execution_status") == "FAILED" and (target_check & set((rec.get("subject") or {}).get("target_refs")
                or ())) and _evidence_matches_scope(rec, pver, cid, rev):
                ok = False
                _v(violations, "CONFLICTING_VERIFICATION_RESULTS", pfx, f"Evidence {rid!r} failed for {base!r}.")
        if repair_mode and item.get("regression") is True and not item_reg:
            ok = False
            _v(violations, "INVALID_BEFORE_AFTER_EVIDENCE", pfx, "Item declares regression without failing before-fix proof.")
        if ok:
            pass_exact.setdefault(ref, set()).add(layer)
            pass_base.setdefault(base, set()).add(layer)
            if repair_mode:
                for c in covered:
                    pass_exact.setdefault(c, set()).add(layer)
                    pass_base.setdefault(c, set()).add(layer)
                if item_reg:
                    reg_findings.update(covered)

    for idx, ref in enumerate(included):
        rb, has_d = ref.split("/", 1)[0], "/" in ref
        loc = f"domain_result.scope.included[{idx}]"
        if repair_mode and FINDING_RE.fullmatch(ref):
            if ref not in reg_findings:
                _v(violations, "INVALID_BEFORE_AFTER_EVIDENCE" if ref in pass_exact else "MISSING_REQUIRED_VERIFICATION", loc,
                    f"Finding {ref!r} lacks regression proof." if ref in pass_exact else f"Finding {ref!r} has no passing verification.")
        elif _COVERAGE_REQUIRED_REF_RE.fullmatch(rb):
            if not ((ref in pass_exact) if has_d else (ref in pass_base)):
                _v(violations, "MISSING_REQUIRED_VERIFICATION", loc, f"Scope {ref!r} lacks objective verification.")
        elif SC_RE.fullmatch(rb):
            if not (((ref in pass_exact or ref in hum_exact) if has_d else (ref in pass_base or ref in hum_base))):
                _v(violations, "MISSING_REQUIRED_VERIFICATION", loc, f"Scope {ref!r} lacks verification.")
    if repair_mode:
        for rid, rec in records_by_id.items():
            if rec.get("execution_status") == "FAILED" and (set(included) & set((rec.get("subject") or {}).get("target_refs")
                or ())) and _evidence_matches_scope(rec, pver, cid, rev):
                _v(violations, "CONFLICTING_VERIFICATION_RESULTS", "evidence_records", f"Evidence {rid!r} failed for in-scope item.")
    else:
        if not any("DELIVERABLE" in lys for lys in pass_exact.values()):
            _v(violations, "MISSING_DELIVERABLE_VERIFICATION", "domain_result.required_verifications", "No passing DELIVERABLE verification.")
        if deliver_baseline is not None:
            _validate_deliver_baseline(deliver_baseline, pver, cid, rev, included, pass_exact, hum_exact, na_exact, violations)


def _check_ready_for_acceptance(
    project_root: Path, state_data: dict[str, Any], domain_result: Any, human_state: Any,
    records_by_id: dict[str, dict[str, Any]], violations: list[dict[str, str]], *, deliver_baseline: Any = None,
) -> None:
    _verify_state_verifications(project_root, state_data, domain_result, human_state, records_by_id, violations, repair_mode=False,
        deliver_baseline=deliver_baseline)


def _accept_scope(
    domain_result: dict[str, Any], violations: list[dict[str, str]], message: str, *, require_contract: bool = True,
) -> tuple[str | None, str | None, str | None, list[str], list[str]]:
    scope = domain_result.get("scope")
    no_c = isinstance(scope, dict) and not require_contract and scope.get("contract_id") is None and scope.get("contract_revision") is None
    if (
        isinstance(scope, dict)
        and isinstance(scope.get("object_id"), str) and scope["object_id"].strip()
        and (no_c or (isinstance(scope.get("contract_revision"), str) and REVISION_RE.fullmatch(scope["contract_revision"])))
        and isinstance(scope.get("included"), list) and scope["included"]
        and all(isinstance(ref, str) and ref.strip() for ref in scope["included"])
        and isinstance(scope.get("excluded", []), list)
        and all(isinstance(ref, str) and ref.strip() for ref in scope.get("excluded", []))
        and (scope.get("contract_id") is None or (isinstance(scope["contract_id"], str) and CONTRACT_ID_RE.fullmatch(scope["contract_id"])))
    ):
        included, excluded = list(scope["included"]), list(scope.get("excluded", []))
        if overlap := sorted(set(included) & set(excluded)):
            _v(violations, "CONFLICTING_AUTHORIZATION_SCOPE", "domain_result.scope", f"Scope items appear in both included and excluded: {overlap}.")
        if no_c:
            return scope["object_id"], None, None, included, excluded
        return scope["object_id"], scope.get("contract_id") or scope["object_id"], scope["contract_revision"], included, excluded
    _v(violations, "INVALID_VERIFICATION_SCHEMA", "domain_result.scope", message)
    return None, None, None, [], []


def _check_accept_repair_verification(
    project_root: Path, state_data: dict[str, Any], domain_result: Any, human_state: Any,
    records_by_id: dict[str, dict[str, Any]], violations: list[dict[str, str]],
) -> None:
    _verify_state_verifications(project_root, state_data, domain_result, human_state, records_by_id, violations, repair_mode=True)


def _check_uat_progress(
    state_data: dict[str, Any], domain_result: Any, product_version: Any, violations: list[dict[str, str]],
) -> list[dict[str, Any]]:
    progress = state_data.get("uat_progress")
    if progress is None and isinstance(domain_result, dict):
        progress = domain_result.get("uat_progress")
    if progress is None:
        return []
    if not isinstance(progress, list):
        _v(violations, "INVALID_STATE_SCHEMA", "uat_progress", "uat_progress must be a list.")
        return []
    entries: list[dict[str, Any]] = []
    for idx, entry in enumerate(progress):
        path = f"uat_progress[{idx}]"
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("uat_id"), str) or not UAT_RE.fullmatch(entry["uat_id"])
            or entry.get("status") not in ACCEPT_UAT_STATUSES
        ):
            _v(violations, "INVALID_STATE_SCHEMA", path, "Each UAT progress entry needs a UAT-### id and a known status.")
            continue
        entries.append(entry)
        if (
            entry["status"] == "ACCEPTED"
            and isinstance(product_version, str) and product_version
            and entry.get("product_version") != product_version
        ):
            _v(violations, "VERSION_MISMATCH", path,
                f"{entry['uat_id']} was confirmed on {entry.get('product_version')!r}; a confirmation never carries over to build {product_version!r}.")
    return entries


def _verify_engineering_exit_prerequisite(
    project_root: Path,
    *,
    exit_path: str | None,
    exit_state_inline: Any,
    expected_version: str | None,
    expected_contract_id: str | None,
    expected_revision: str | None,
    requested_included: list[str] | tuple[str, ...] = (),
    verify_files: bool = True,
    violations: list[dict[str, str]],
) -> dict[str, Any] | None:
    exit_data: dict[str, Any] | None = None
    if isinstance(exit_path, str) and exit_path.strip():
        try:
            rel = validate_rel_path(exit_path.strip())
            loaded = load_strict_json(checked_cli_file(project_root, rel))
            if not isinstance(loaded, dict):
                _v(violations, "INVALID_STATE_SCHEMA", "engineering_exit_ref", "Engineering exit state file must contain a JSON object.")
                return None
            exit_data = loaded
        except (OSError, UnicodeDecodeError, ContractIOError, ValueError) as exc:
            _v(violations, "MISSING_ENGINEERING_EXIT", "engineering_exit_ref", f"Cannot load engineering exit state {exit_path!r}: {exc}")
            return None
    elif isinstance(exit_state_inline, dict):
        exit_data = exit_state_inline
    else:
        _v(violations, "MISSING_ENGINEERING_EXIT", "engineering_exit_ref",
            "CONTRACT_UAT and ACCEPTED require a live READY_FOR_ACCEPTANCE engineering exit state.")
        return None

    exit_dr = exit_data.get("domain_result") if isinstance(exit_data.get("domain_result"), dict) else {}
    if exit_data.get("execution_status") != "completed" or exit_dr.get("outcome") != "READY_FOR_ACCEPTANCE":
        _v(violations, "MISSING_ENGINEERING_EXIT", "engineering_exit_ref",
            "Engineering exit prerequisite must have execution_status='completed' and domain_result.outcome='READY_FOR_ACCEPTANCE'.")
        return exit_data

    exit_res = check_state(project_root, exit_data, verify_files=verify_files)
    for v in exit_res["violations"]:
        _v(violations, v["code"], f"engineering_exit.{v['path']}", v["message"])

    exit_version = exit_data.get("product_version")
    if isinstance(expected_version, str) and expected_version.strip() and exit_version != expected_version:
        _v(violations, "VERSION_MISMATCH", "engineering_exit.product_version",
            f"Engineering exit build {exit_version!r} does not match acceptance build {expected_version!r}.")

    exit_scope = exit_dr.get("scope") if isinstance(exit_dr.get("scope"), dict) else {}
    exit_cid = exit_scope.get("contract_id") or exit_scope.get("object_id")
    exit_rev = exit_scope.get("contract_revision")
    if isinstance(expected_contract_id, str) and expected_contract_id.strip() and exit_cid != expected_contract_id:
        _v(violations, "CONTRACT_MISMATCH", "engineering_exit.domain_result.scope.contract_id",
            f"Engineering exit contract {exit_cid!r} does not match {expected_contract_id!r}.")
    if isinstance(expected_revision, str) and expected_revision.strip() and exit_rev != expected_revision:
        _v(violations, "WRONG_VERSION_REFERENCE", "engineering_exit.domain_result.scope.contract_revision",
            f"Engineering exit revision {exit_rev!r} does not match {expected_revision!r}.")

    exit_included = set(exit_scope.get("included") or ())
    exit_excluded = set(exit_scope.get("excluded") or ())
    # A partial authorization may name the requirement, while the human signs
    # a verified scenario derived from it. Never widen a historical exit.
    if isinstance(acceptance := exit_data.get("acceptance"), dict):
        exit_included.update(row["source_id"] for row in acceptance.get("conditions", [])
                             if isinstance(row, dict) and str(row.get("source_id", "")).startswith("UAT-"))
    for item in requested_included:
        if item in exit_excluded or (exit_included and "ALL" not in exit_included and item not in exit_included):
            _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "engineering_exit.domain_result.scope.included",
                f"Accepted item {item!r} is outside the READY_FOR_ACCEPTANCE engineering exit scope.")
    return exit_data


def _resolve_accept_paths(
    project_root: Path, exit_data: dict[str, Any], prep: dict[str, Any], cid: str, crev: str | None,
) -> tuple[str | None, str | None, str | None]:
    cands: list[str] = []
    uat_hints: list[str] = []
    for raw in (prep.get("contract_path"), exit_data.get("contract_path")):
        if isinstance(raw, str) and raw.strip():
            cands.append(raw.strip())
    for ev in exit_data.get("evidence_records") or ():
        dig = ((ev.get("version_binding") or {}).get("contract_ref") or {}).get("content_digests") if isinstance(ev, dict) else None
        if isinstance(dig, dict):
            for k in dig:
                if isinstance(k, str) and k.endswith("/contract.json"):
                    cands.append(k)
                elif isinstance(k, str) and k.endswith("/uat.json"):
                    uat_hints.append(k)
    specs_dir = project_root / "specs"
    if specs_dir.is_dir():
        cands.extend(p.relative_to(project_root).as_posix() for p in sorted(specs_dir.rglob("contract.json")))
    seen: set[str] = set()
    for rel in cands:
        try:
            nrel = validate_rel_path(rel)
        except ContractIOError:
            continue
        if nrel in seen:
            continue
        seen.add(nrel)
        try:
            doc = load_strict_json(checked_cli_file(project_root, nrel))
        except (OSError, ValueError, ContractIOError):
            continue
        if not isinstance(doc, dict) or doc.get("contract_id") != cid:
            continue
        if crev and doc.get("revision") != crev:
            continue
        c_dir = Path(nrel).parent.as_posix()
        uat_obj = doc.get("uat") if isinstance(doc.get("uat"), dict) else {}
        uat_rel = uat_obj.get("path") if isinstance(uat_obj.get("path"), str) and uat_obj["path"].strip() else None
        if not uat_rel:
            uat_rel = next((h for h in uat_hints if Path(h).parent.as_posix() == c_dir), f"{c_dir}/uat.json")
        return nrel, uat_rel, f"{c_dir}/acceptance.json"
    return None, None, None


def check_accept_entry_readiness(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify a live, current-version READY_FOR_ACCEPTANCE exit before contract UAT begins."""
    violations: list[dict[str, str]] = []
    prepare = _load_json_input(inputs, "prepare", "SDD_ACCEPT_PREPARE", dict, violations, optional=True)
    exit_path = _load_text_input(inputs, "engineering_exit_path", "SDD_ENGINEERING_EXIT_PATH").strip() or None
    exit_state_inline = _load_json_input(
        inputs, "engineering_exit_state", "SDD_ENGINEERING_EXIT_STATE", dict, violations, optional=True
    )
    if violations:
        return _result(violations)
    prep_outcome = prepare.get("outcome") if isinstance(prepare, dict) else "CONTRACT_UAT"
    if prep_outcome != "CONTRACT_UAT":
        return _require_ratified_admission(project_root, _result(violations, skipped=True, outcome=prep_outcome))
    if exit_path is None and isinstance(prepare, dict):
        raw = prepare.get("engineering_exit_path") or prepare.get("engineering_exit_ref")
        if isinstance(raw, str) and raw.strip():
            exit_path = raw.strip()
    if exit_state_inline is None and isinstance(prepare, dict):
        raw_state = prepare.get("engineering_exit_state")
        if isinstance(raw_state, dict):
            exit_state_inline = raw_state

    exit_data = _verify_engineering_exit_prerequisite(
        project_root,
        exit_path=exit_path,
        exit_state_inline=exit_state_inline,
        expected_version=prepare.get("product_version") if isinstance(prepare, dict) else None,
        expected_contract_id=prepare.get("contract_id") if isinstance(prepare, dict) else None,
        expected_revision=prepare.get("contract_revision") if isinstance(prepare, dict) else None,
        verify_files=True,
        violations=violations,
    )
    extra: dict[str, Any] = {}
    if isinstance(exit_data, dict):
        dr = exit_data.get("domain_result") if isinstance(exit_data.get("domain_result"), dict) else {}
        sc = dr.get("scope") if isinstance(dr.get("scope"), dict) else {}
        prep = prepare if isinstance(prepare, dict) else {}
        pver = exit_data.get("product_version") or prep.get("product_version")
        cid = exit_data.get("contract_id") or sc.get("object_id") or prep.get("contract_id")
        crev = exit_data.get("contract_revision") or sc.get("contract_revision") or prep.get("contract_revision")
        if pver:
            extra["product_version"] = pver
        if cid:
            extra["contract_id"] = cid
            c_rel, u_rel, a_rel = _resolve_accept_paths(project_root, exit_data, prep, str(cid), str(crev) if crev else None)
            if not c_rel or not u_rel or not a_rel:
                _v(violations, "MISSING_CONTRACT", f"specs/{cid}", f"Cannot resolve feature contract for {cid!r} ({crev or 'any'}).")
            else:
                extra["contract_path"] = c_rel
                extra["uat_path"] = u_rel
                extra["acceptance_path"] = a_rel
                extra["engineering_exit_path"] = exit_path
                try:
                    extra["reviewed_inputs"] = {
                        p: sha256_digest(checked_regular_file(project_root, p))
                        for p in (c_rel, u_rel, exit_path) if p
                    }
                except (OSError, ContractIOError) as exc:
                    _v(violations, "MISSING_BOUND_ARTIFACT", "acceptance", str(exc))
            extra["uat_presentation"] = f"UAT scenarios for {cid} ({crev or 'v1'}, build {pver or 'current'})."
        if crev:
            extra["contract_revision"] = crev
        if isinstance(sc.get("included"), list):
            extra["included"] = list(sc["included"])
        if isinstance(sc.get("excluded"), list):
            extra["excluded"] = list(sc["excluded"])
    return _require_ratified_admission(project_root, _result(violations, outcome=prep_outcome, **extra))


def _check_accepted_state(
    project_root: Path,
    state_data: dict[str, Any],
    domain_result: Any,
    human_state: Any,
    human_decision: Any,
    verify_files: bool,
    violations: list[dict[str, str]],
) -> None:

    def bad(code: str, path: str, message: str) -> None:
        _v(violations, code, path, message)

    if not isinstance(domain_result, dict):
        return
    product_version = state_data.get("product_version")
    if not isinstance(product_version, str) or not product_version.strip():
        bad("INVALID_VERIFICATION_SCHEMA", "product_version", "ACCEPTED requires the accepted build product_version.")
        product_version = None
    object_id, contract_id, revision, included, excluded = _accept_scope(
        domain_result, violations,
        "ACCEPTED requires scope.object_id, scope.contract_revision and a non-empty scope.included list.",
    )
    scope = domain_result.get("scope") if isinstance(domain_result.get("scope"), dict) else {}
    granularity = scope.get("signoff_granularity")
    if granularity not in SIGNOFF_GRANULARITY_RANK:
        bad("INVALID_STATE_SCHEMA", "domain_result.scope.signoff_granularity", "ACCEPTED requires scope.signoff_granularity (ITEM, BATCH, or RELEASE).")
    if human_state not in {"APPROVED", "PARTIAL_APPROVED"} or not isinstance(human_decision, dict):
        bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision",
            "ACCEPTED requires an approving human_decision_state and a verified ACCEPTANCE_SIGNOFF decision record.")
        return
    if object_id is None or granularity not in SIGNOFF_GRANULARITY_RANK:
        bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "The signoff cannot be bound to an exact product, contract revision, scope and granularity.")
        return
    dec_res = verify_authorization(
        project_root,
        human_decision,
        required_kind="ACCEPTANCE_SIGNOFF",
        object_id=object_id,
        version=product_version,
        contract_id=contract_id,
        contract_revision=revision,
        requested_scope=tuple(included),
        signoff_granularity=granularity,
        verify_digests=verify_files,
    )
    if not dec_res["valid"]:
        for v in dec_res["violations"]:
            bad(v["code"], f"human_decision.{v['path']}", v["message"])
        bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision",
            "The ACCEPTANCE_SIGNOFF does not authorize this build, contract revision, scope and granularity.")
    if human_decision.get("verdict") == "APPROVE" and human_state != "APPROVED":
        bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision_state", "An APPROVE signoff must leave human_decision_state APPROVED.")
    if granularity == "RELEASE":
        decided = human_decision.get("scope") if isinstance(human_decision.get("scope"), dict) else {}
        if human_state != "APPROVED" or human_decision.get("verdict") != "APPROVE" or decided.get("excluded") or excluded:
            bad("SIGNOFF_SCOPE_INSUFFICIENT", "human_decision", "RELEASE acceptance requires a full APPROVE without excluded items.")
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "The signoff does not accept the whole release.")
        unresolved = [
            key for key in ("remaining_items", "deferred_items", "blocked_items")
            if isinstance(domain_result.get(key), list) and domain_result[key]
        ]
        findings = state_data.get("findings")
        if isinstance(findings, list) and any(isinstance(f, dict) and f.get("disposition") == "DEFER" for f in findings):
            unresolved.append("findings")
        progress = _check_uat_progress(state_data, domain_result, product_version, [])
        if any(entry["status"] != "ACCEPTED" for entry in progress):
            unresolved.append("uat_progress")
        if unresolved:
            bad("UNRESOLVED_ACCEPTANCE_ITEMS", "domain_result", f"RELEASE acceptance cannot leave unresolved items ({', '.join(unresolved)}).")
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Unresolved, deferred or blocked items remain.")
    _verify_engineering_exit_prerequisite(
        project_root,
        exit_path=state_data.get("engineering_exit_ref") if isinstance(state_data.get("engineering_exit_ref"), str) else None,
        exit_state_inline=state_data.get("engineering_exit_state") if isinstance(state_data.get("engineering_exit_state"), dict) else None,
        expected_version=product_version,
        expected_contract_id=contract_id or object_id,
        expected_revision=revision,
        requested_included=included,
        verify_files=verify_files,
        violations=violations,
    )


def _parse_json_typed(raw: Any, label: str, expected_type: type, violations: list[dict[str, str]], *, optional: bool) -> Any:
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            _v(violations, "INVALID_VERIFICATION_SCHEMA", label, f"{label} is not valid JSON: {exc}")
            return None
    else:
        parsed = raw
    if optional and (parsed is None or parsed == ""):
        return None
    if not isinstance(parsed, expected_type):
        _v(violations, "INVALID_VERIFICATION_SCHEMA", label, f"{label} must be a {expected_type.__name__}.")
        return None
    return parsed


def _load_json_env(env_name: str, expected_type: type, violations: list[dict[str, str]]) -> Any:
    raw = os.getenv(env_name)
    if not raw or not raw.strip():
        _v(violations, "INVALID_VERIFICATION_SCHEMA", env_name, f"Missing required workflow input {env_name}.")
        return None
    return _parse_json_typed(raw, env_name, expected_type, violations, optional=False)


def _load_json_input(
    inputs: Mapping[str, Any] | None, key: str, env_name: str, expected_type: type, violations: list[dict[str, str]], *, optional: bool = False,
) -> Any:
    if inputs is None:
        return _load_optional_json_env(env_name, expected_type, violations) if optional else _load_json_env(env_name, expected_type, violations)
    raw = inputs.get(key)
    if key not in inputs or raw is None or (isinstance(raw, str) and not raw.strip()):
        if not optional:
            _v(violations, "INVALID_VERIFICATION_SCHEMA", key, f"Missing required workflow input {key}.")
        return None
    return _parse_json_typed(raw, key, expected_type, violations, optional=optional)


def _load_text_input(inputs: Mapping[str, Any] | None, key: str, env_name: str) -> str:
    raw = os.getenv(env_name) if inputs is None else inputs.get(key)
    return "" if raw is None else (raw if isinstance(raw, str) else str(raw))


def _check_evidence_state_path(
    project_root: Path, result_obj: dict[str, Any], evidence_list: list[Any], field_name: str, violations: list[dict[str, str]],
) -> dict[str, Any] | None:
    raw_path = result_obj.get("state_path")
    if not isinstance(raw_path, str) or not raw_path.strip():
        _v(violations, "MISSING_REQUIRED_VERIFICATION", f"{field_name}.state_path", f"{field_name} must return project-relative state_path.")
        return None
    try:
        rel = validate_rel_path(raw_path)
    except ContractIOError as exc:
        _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{field_name}.state_path", str(exc))
        return None
    ev_paths = set()
    for item in evidence_list:
        if isinstance(item, str) and item.strip():
            try:
                ev_paths.add(validate_rel_path(item))
            except ContractIOError:
                continue
    if rel not in ev_paths:
        _v(violations, "MISSING_REQUIRED_VERIFICATION", f"{field_name}.state_path", f"state_path {rel!r} must be in step evidence.")
        return None
    try:
        return load_strict_json(checked_cli_file(project_root, rel))
    except (OSError, UnicodeDecodeError, ContractIOError, ValueError) as exc:
        _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{field_name}.state_path", f"Cannot load state file {rel!r}: {exc}")
        return None


def _load_optional_json_env(env_name: str, expected_type: type, violations: list[dict[str, str]]) -> Any:
    raw = os.getenv(env_name)
    return None if (raw is None or not raw.strip()) else _parse_json_typed(raw, env_name, expected_type, violations, optional=True)


def _effective_accept_findings(
    fix_auth: dict[str, Any] | None,
    fix_auth_request_id: str | None,
    expanded_auth: dict[str, Any] | None,
) -> list[str]:
    if not isinstance(fix_auth, dict):
        return []
    if isinstance(expanded_auth, dict) and isinstance(expanded_auth.get("included"), list):
        matches_base = bool(fix_auth_request_id) and expanded_auth.get("base_authorization_request") == fix_auth_request_id
        verified_dec = expanded_auth.get("outcome") == "AUTHORIZED" and bool(expanded_auth.get("authorization_ref"))
        if matches_base or verified_dec:
            return [str(x) for x in expanded_auth["included"] if isinstance(x, str) and FINDING_RE.fullmatch(x)]
    raw_included = fix_auth.get("included")
    if isinstance(raw_included, list):
        return [str(x) for x in raw_included if isinstance(x, str) and FINDING_RE.fullmatch(x)]
    return []


def _bind_accept_contract(
    prepare: dict[str, Any] | None,
    state_data: dict[str, Any],
    violations: list[dict[str, str]],
) -> None:
    if not isinstance(prepare, dict):
        return
    scope = (state_data.get("domain_result") or {}).get("scope")
    if not isinstance(scope, dict):
        return
    prep_cid = prepare.get("contract_id")
    prep_rev = prepare.get("contract_revision")
    state_cid = scope.get("contract_id") or scope.get("object_id")
    state_rev = scope.get("contract_revision")
    if isinstance(prep_cid, str) and prep_cid.strip() and state_cid != prep_cid:
        _v(violations, "CONTRACT_MISMATCH", "domain_result.scope.contract_id",
            f"State contract {state_cid!r} does not match prepared contract {prep_cid!r}.")
    if isinstance(prep_rev, str) and prep_rev.strip() and state_rev != prep_rev:
        _v(violations, "WRONG_VERSION_REFERENCE", "domain_result.scope.contract_revision",
            f"State revision {state_rev!r} does not match prepared contract revision {prep_rev!r}.")


def _normalize_bug_source_doc(doc: Any) -> Any:
    if isinstance(doc, dict) and doc.get("artifact") == "acceptance-ledger":
        rds = [r for r in (doc.get("rounds") or ()) if isinstance(r, dict)]
        ar = rds[-1] if rds else {}
        pv, cr = str(ar.get("product_version") or "").strip(), str(ar.get("contract_revision") or "").strip()
        return {**doc, "bug_id": doc.get("bug_id") or doc.get("contract_id") or "", "product_version": pv, "revision": cr or pv, "findings": list(ar.get("findings") or ())}
    return doc


def _verify_finding_regressions(findings, records, before, after, version, violations):
    """A task-level or neighboring finding's regression cannot cover this finding."""
    for ref in sorted(findings):
        if any(
            _is_valid_before_after_ev(record, version) and ref in _ev_target_refs(record)
            and ref in _str_set(record["actual_result"]["before_after"].get("finding_refs"))
            and (not record.get("verification", {}).get("case_results") or any(
                case["layer"] == "UNIT" and ref in case["condition_refs"] and case["status"] == "PASSED"
                for case in record["verification"]["case_results"]
            )) for record in records
        ):
            continue
        failing = {
            test for report in before.values() if report["product_version"] != version
            for test, statuses in report["results"].items()
            if statuses == {"FAILED"} and _conditions().report_matches(report, ref, "UNIT", test, strict=True)
        }
        if not any(
            report["results"].get(test) == {"PASSED"} and _conditions().report_matches(report, ref, "UNIT", test, strict=True)
            for report in after.values() for test in failing
        ):
            _v(violations, "INVALID_BEFORE_AFTER_EVIDENCE", ref, f"Missing comparable regression for {ref}.")


def _check_observations(rows, records, package_path, package_digest, violations):
    from sdd_impact import _matches

    rid = Path(package_path).parent.parent.name
    for row in rows:
        ref = row["condition_ref"]
        behavior = ref == rid
        if not behavior and not row["source_id"].startswith("T-"):
            continue
        kind = "BEHAVIOR_BASELINE" if behavior else "REFACTOR_TARGET_CHECK"
        matches = [ev for ev in records if ev["evidence_kind"] == kind and ref in _ev_target_refs(ev)
                   and ev["subject"].get("object_id") == rid and ev["subject"].get("object_kind") == "refactor_scope"]
        if not matches:
            _v(violations, "MISSING_REQUIRED_VERIFICATION", ref, f"Missing {kind} observation for {ref}.")
        for ev in matches:
            digests = ev["version_binding"].get("source_digests") or {}
            measured = row.get("measured_paths")
            if (digests.get(package_path) != package_digest or len(digests) < 2
                    or ev["method"].get("reproducible") is not True
                    or measured and not any(_matches(p, pattern) for p in digests if p != package_path for pattern in measured)):
                _v(violations, "STALE_EVIDENCE", ref, "Bind the approved package and measured sources.")
            observed = ev["actual_result"]["metrics"].get(ref)
            if observed is None:
                _v(violations, "MISSING_REQUIRED_VERIFICATION", ref, f"Record the observed value for {ref}.")
            elif behavior and observed is not True:
                _v(violations, "REGRESSION_DETECTED", ref, "The approved behaviors were not preserved.")
            elif not behavior and not _conditions().meets(row["criterion"], observed):
                _v(violations, "TARGET_NOT_MET", ref, f"{ref} observed {observed!r}, expected {row['criterion']}.")


def _verify_specialist_proof(root, inputs, state, qa, auth, violations, *, repair):
    """Persist and recheck all objective assignments, including unchanged or reused cases."""
    pver = state["product_version"]
    rows = _verify_reviewed_plan(root, inputs.get("plan_review"), violations, product_version=pver)
    domain = state["domain_result"]
    scope = domain.get("scope") or {}
    kind = "FIX_AUTHORIZATION" if repair else "REFACTOR_AUTHORIZATION"
    violations.extend(verify_authorization(root, auth, required_kind=kind, object_id=scope.get("object_id"))["violations"])
    if violations:
        return
    summary = inputs["plan_review"]["coverage_summary"]
    decision = f"decisions/{auth['decision_id']}.json"
    if decision not in summary["reviewed_inputs"] or _load_strict_opt(root, decision) != auth:
        _v(violations, "STALE_QA_TASK_REVIEW", decision, "Use the same authorization reviewed at planning.")
        return
    target = auth["target"]
    revision = target.get("contract_revision") or summary["source_revision"]
    reports = _load_report_set(root, state.get("test_reports"), pver, revision, violations, allow_before=repair)
    if violations:
        return
    before = {key: r for key, r in reports.items() if r["phase"] == "BEFORE_FIX"}
    after = {key: r for key, r in reports.items() if r["phase"] == "AFTER_FIX"}
    records = [ev for ev in state.get("evidence_records", []) if ev["execution_status"] == "PASSED"]
    _check_execution_bindings(reports, records, violations)
    for task_id in dict.fromkeys(row.get("responsible_task") for row in rows):
        _verify_task_proof({"task_id": task_id}, rows, after, records, violations)
    domain["required_conditions"] = rows
    domain["governance_reviews"] = _record_governance(root, rows, qa, violations)
    implementation = {"reviewed_inputs": dict(summary["reviewed_inputs"])}
    _check_implementation(root, violations, summary, binding=implementation if not repair else None)
    if repair:
        findings = {ref for ref in scope["included"] if FINDING_RE.fullmatch(ref)}
        reviewed = {row["source_id"] for row in rows if FINDING_RE.fullmatch(row["source_id"])}
        if not findings or reviewed != findings:
            _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "plan_review", "Review every authorized finding and only those findings.")
        _verify_finding_regressions(findings, records, before, after, pver, violations)
        for item in domain.get("required_verifications", []):
            claims = set(item.get("finding_refs", []))
            if FINDING_RE.fullmatch(item["condition_ref"]):
                claims.add(item["condition_ref"])
            if not claims <= findings:
                _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "finding_refs", "Claimed findings exceed authorization.")
            for ref in claims:
                for test in item.get("tests", []):
                    if not any(report["results"].get(test) == {"PASSED"} and _conditions().report_matches(
                        report, ref, item["layer"], test, strict=True
                    ) for key, report in after.items() if key in (item.get("after_report_ids") or after)):
                        _v(violations, "MISSING_REQUIRED_VERIFICATION", ref, f"Test {test} does not prove {ref}.")
                if prior := item.get("before_fix"):
                    report = before[prior["report_id"]]
                    for test in prior.get("tests") or item.get("tests", []):
                        if not _conditions().report_matches(report, ref, item["layer"], test, strict=True):
                            _v(violations, "INVALID_BEFORE_AFTER_EVIDENCE", ref, f"Prior case {test} does not prove {ref}.")
    else:
        rid = target["object_id"]
        if {r["source_id"] for r in rows if REFACTOR_RE.fullmatch(r["source_id"])} != {rid} or (
            scope.get("contract_revision") != target.get("version")
        ):
            _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "scope", "Refactor and reviewed package must match.")
        if any(set(scope.get(k, [])) != set(auth["scope"][k]) for k in ("included", "excluded")):
            _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "scope", "Close out exactly the authorized targets.")
        if any(obj.get("remaining_obligations") or obj.get("remaining_items") for obj in (domain, qa, inputs.get("deliverable") or {})):
            _v(violations, "MISSING_REQUIRED_VERIFICATION", "scope", "Outstanding work remains.")
        path = f"refactors/{rid}/{target['version']}/work-package.json"
        source = _stage05_source_info(root, None, work_kind="REFACTOR", package_path=path)
        expected, _ = _derive_baseline(root, source, auth, violations)
        if {r["condition_id"]: r["dependency_digest"] for r in rows} != {
                r["condition_id"]: r["dependency_digest"] for r in expected}:
            _v(violations, "STALE_QA_TASK_REVIEW", path, "Review the full current set of conditions.")
        linked = [ev for ev in records if ev["evidence_id"] in domain.get("evidence_refs", [])]
        _check_observations(expected, linked, path, source["source_digest"], violations)
        tasks_path = inputs["plan_review"]["tasks_path"]
        implementation["reviewed_inputs"][tasks_path] = sha256_digest(checked_regular_file(root, tasks_path))
        state["acceptance"] = {**implementation, "review_context": summary["review_context"], "authorization": decision,
                               "plan_review": inputs["plan_review"],
                               "conditions": rows, "governance_reviews": domain["governance_reviews"]}


def check_accept_repair_exit(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only engine gate verifying Accept or standalone Bug repair verification."""
    violations: list[dict[str, str]] = []
    if inputs is not None and "verify" not in inputs:
        auth = _load_auth_or_dict(project_root, inputs.get("authorization"), violations, "authorization") if inputs.get("authorization") else None
        deliv = _load_json_input(inputs, "deliverable", "SDD_ACCEPT_DELIVERABLE", dict, violations, optional=True)
        conv = _load_json_input(inputs, "converge", "SDD_ACCEPT_CONVERGE", dict, violations, optional=True)
        deliv, conv = deliv or conv, conv or deliv
        if violations or deliv is None or conv is None:
            if deliv is None and not violations:
                _v(violations, "INVALID_VERIFICATION_SCHEMA", "converge", "Missing QA verification/convergence input.")
            return _result(violations)
        pver = str(deliv.get("product_version") or conv.get("product_version") or "")
        if not pver.strip():
            _v(violations, "INVALID_VERIFICATION_SCHEMA", "deliverable.product_version", "VERIFIED exit must report product_version.")
        if inputs.get("acceptance_version") and conv.get("product_version", pver) != pver:
            _v(violations, "VERSION_MISMATCH", "converge", "Implement and QA must verify the same build.")
        tobj, sobj = (auth or {}).get("target") or {}, (auth or {}).get("scope") or {}
        csc = conv.get("scope") if isinstance(conv.get("scope"), dict) else {}
        obj_id = str(tobj.get("object_id") or csc.get("object_id") or "BUG-001")
        cid = tobj["contract_id"].strip() if isinstance(tobj.get("contract_id"), str) and tobj["contract_id"].strip() else None
        crev = tobj["contract_revision"].strip() if isinstance(tobj.get("contract_revision"), str) and tobj["contract_revision"].strip() else None
        inc, exc = list(sobj.get("included") or csc.get("included") or ()), list(sobj.get("excluded") or csc.get("excluded") or ())
        if "ALL" in inc and isinstance(tobj.get("content_digests"), dict):
            ex_set = set(exc)
            for k in tobj["content_digests"]:
                if isinstance(k, str) and k.endswith(("bug-package.json", "acceptance.json")):
                    bdoc = _normalize_bug_source_doc(_load_strict_opt(project_root, k))
                    if isinstance(bdoc, dict):
                        fids = [f["finding_id"] for f in (bdoc.get("findings") or ()) if isinstance(f, dict) and isinstance(f.get("finding_id"), str) and str(f.get("disposition") or "FIX").upper() == "FIX" and str(f.get("finding_nature") or "").upper() != "SPEC_CONFORMING" and f["finding_id"] not in ex_set]
                        if fids:
                            inc = fids
                            break
        sc_d: dict[str, Any] = {"object_id": obj_id, "included": inc or ["ALL"], "excluded": exc}
        if cid and crev:
            sc_d["contract_id"], sc_d["contract_revision"] = cid, crev
        st_data = _build_engine_state_payload(project_root, scenario="sdd", outcome="VERIFIED", product_version=pver, human_decision_state="PENDING", scope=sc_d, converge=conv, deliverable=deliv)
        if "required_verifications" not in st_data["domain_result"]:
            evs = [e for e in (st_data.get("evidence_records") or ()) if isinstance(e, dict) and isinstance(e.get("evidence_id"), str)]
            synth = [{"condition_ref": f, "layer": "UNIT", "regression": True, "finding_refs": [f], "evidence_refs": [e["evidence_id"] for e in evs if f in _ev_target_refs(e)]} for f in sc_d["included"] if FINDING_RE.fullmatch(f)]
            if synth:
                st_data["domain_result"]["required_verifications"] = synth
        violations.extend(check_state(project_root, st_data, verify_files=True)["violations"])
        if inputs.get("acceptance_version") and not violations:
            _verify_specialist_proof(project_root, inputs, st_data, conv, auth, violations, repair=True)
        return _require_ratified_admission(project_root, _result(violations, outcome="VERIFIED", product_version=pver, state_payload=st_data))
    prepare = _load_json_input(inputs, "prepare", "SDD_ACCEPT_PREPARE", dict, violations, optional=True)
    fix_auth = _load_json_input(inputs, "fix_auth", "SDD_ACCEPT_FIX_AUTH", dict, violations)
    fix_auth_request_id = _load_text_input(inputs, "fix_auth_request_id", "SDD_ACCEPT_FIX_AUTH_REQUEST_ID").strip()
    expanded_auth = _load_json_input(inputs, "expanded_auth", "SDD_ACCEPT_EXPANDED_AUTH", dict, violations, optional=True)
    verify = _load_json_input(inputs, "verify", "SDD_ACCEPT_VERIFY", dict, violations)
    verify_evidence = _load_json_input(inputs, "verify_evidence", "SDD_ACCEPT_VERIFY_EVIDENCE", list, violations)
    verify_request_id = _load_text_input(inputs, "verify_request_id", "SDD_ACCEPT_VERIFY_REQUEST_ID").strip()
    reverify = _load_json_input(inputs, "reverify", "SDD_ACCEPT_REVERIFY", dict, violations, optional=True)
    reverify_evidence = _load_json_input(inputs, "reverify_evidence", "SDD_ACCEPT_REVERIFY_EVIDENCE", list, violations, optional=True)
    reverify_prompt = _load_text_input(inputs, "reverify_prompt", "SDD_ACCEPT_REVERIFY_PROMPT")
    if violations or fix_auth is None or verify is None or verify_evidence is None:
        return _result(violations)

    use_reverify = bool(verify_request_id and verify_request_id in reverify_prompt and isinstance(reverify, dict))
    active = reverify if use_reverify else verify
    active_evidence = reverify_evidence if (use_reverify and isinstance(reverify_evidence, list)) else verify_evidence
    field_name = "reverify" if use_reverify else "verify"
    if active.get("outcome") != "VERIFIED":
        _v(violations, "INVALID_VERIFICATION_SCHEMA", f"{field_name}.outcome", f"Expected VERIFIED, got {active.get('outcome')!r}.")
        return _result(violations)
    state_data = _check_evidence_state_path(project_root, active, active_evidence, field_name, violations)
    if state_data is None:
        return _result(violations)
    dr = state_data.get("domain_result") if isinstance(state_data.get("domain_result"), dict) else {}
    if state_data.get("scenario") not in {"accept", "sdd"} or dr.get("outcome") not in {"VERIFIED", "READY_FOR_ACCEPTANCE"}:
        _v(violations, "INVALID_STATE_SCHEMA", "state",
            "Repair exit state must declare scenario='accept' (or 'sdd') and outcome VERIFIED or READY_FOR_ACCEPTANCE.")
        return _result(violations)
    state_res = check_state(project_root, state_data, verify_files=True)
    violations.extend(state_res["violations"])
    _bind_accept_contract(prepare, state_data, violations)

    effective_findings = _effective_accept_findings(fix_auth, fix_auth_request_id, expanded_auth)
    scope = dr.get("scope") if isinstance(dr.get("scope"), dict) else {}
    state_included = list(scope.get("included") or [])
    state_included_set = set(state_included)
    if effective_findings:
        eff_set = set(effective_findings)
        for ref in state_included:
            if FINDING_RE.fullmatch(ref) and ref not in eff_set:
                _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Finding {ref!r} is outside authorized fix scope.")
    for fid in effective_findings:
        if fid not in state_included_set:
            _v(violations, "MISSING_REQUIRED_VERIFICATION", "domain_result.scope.included", f"Authorized finding {fid!r} is missing from verified scope.")
    return _require_ratified_admission(project_root, _result(violations, verified_by=field_name))


_ACCEPT_SIGNOFF_CHOICE_GRANULARITY = {
    "signoff-item": "ITEM",
    "signoff-batch": "BATCH",
    "signoff-release": "RELEASE",
}

_SCOPE_TOKEN_RE = re.compile(r"\b(?:(?:UAT|FR|SC|F|US)-[0-9]+|US[0-9]+)\b", re.IGNORECASE)
_EXCLUDED_CLAUSE_RE = re.compile(r"\b(?:exclude|excluding|defer|deferred)\b", re.IGNORECASE)
_SINGLE_PASS_GRANULARITY_RE = re.compile(
    r"(?:\[\s*(item|batch|release)\s*\]|\bgranularity\s*=\s*(item|batch|release)\b|\b(item|batch|release)\b)",
    re.IGNORECASE,
)


def _leading_gate_token(choice: str) -> str:
    stripped = choice.strip()
    if not stripped:
        return ""
    return re.split(r"[\s:,;]+", stripped, maxsplit=1)[0].lower()


def _parse_signoff_choice(choice: str, *, single_pass: bool) -> tuple[str | None, list[str], list[str], bool]:
    stripped = choice.strip()
    token = _leading_gate_token(stripped)
    remainder = stripped[len(token):].strip() if token else ""
    parts = _EXCLUDED_CLAUSE_RE.split(remainder, maxsplit=1)
    inc_text = parts[0]
    exc_text = parts[1] if len(parts) > 1 else ""
    included = list(dict.fromkeys(m.upper() for m in _SCOPE_TOKEN_RE.findall(inc_text)))
    excluded = list(dict.fromkeys(m.upper() for m in _SCOPE_TOKEN_RE.findall(exc_text)))
    has_excluded_clause = len(parts) > 1
    if single_pass:
        if token != "confirm-and-signoff":
            return None, included, excluded, bool(included or excluded or has_excluded_clause)
        gran_match = _SINGLE_PASS_GRANULARITY_RE.search(inc_text)
        granularity = next((g.upper() for g in gran_match.groups() if g), None) if gran_match else None
        return granularity, included, excluded, bool(granularity or included or excluded or has_excluded_clause)
    granularity = _ACCEPT_SIGNOFF_CHOICE_GRANULARITY.get(token)
    return granularity, included, excluded, bool(included or excluded or has_excluded_clause)


def uat_response(choice: str) -> tuple[str, list[str], list[str], str | None]:
    """Only a complete action can advance progress. Preserve any other text as feedback."""
    token = _leading_gate_token(choice)
    if choice.strip().lower() == "pause":
        return token, [], [], None
    if token == "report-deviations":
        _, inc, exc, _ = _parse_signoff_choice(choice, single_pass=False)
        return token, [u for u in inc if UAT_RE.fullmatch(u)], [u for u in exc if UAT_RE.fullmatch(u)], None
    positive = token in {"pass-batch", "confirm-and-signoff", *_ACCEPT_SIGNOFF_CHOICE_GRANULARITY}
    suffix = choice.strip()[len(token):]
    # Explicit IDs may be separated by spaces, commas, colons or semicolons.
    ids = r"(?:[\s,:;]+UAT-[0-9]{3,})+"
    label = r"(?:[\s,:;]+(?:\[(?:item|batch|release)\]|(?:granularity\s*=\s*)?(?:item|batch|release)))?"
    grammar = (label if token == "confirm-and-signoff" else "") + rf"(?:{ids})?(?:[\s,:;]+(?:exclude|excluding|defer|deferred){ids})?"
    if not positive or not re.fullmatch(grammar, suffix, re.IGNORECASE):
        return "feedback", [], [], None
    single = token == "confirm-and-signoff"
    gran, inc, exc, _ = _parse_signoff_choice(choice, single_pass=single)
    if single and not gran:
        gran = "BATCH" if inc else "RELEASE"
    if (gran == "ITEM" and len(inc) != 1 or gran == "BATCH" and not inc
            or gran == "RELEASE" and (inc or exc) or set(inc) & set(exc)):
        raise ValueError("SIGNOFF_SCOPE_MISMATCH: specify the exact, non-conflicting signoff scope.")
    return token, inc, exc, gran


def authorized_uats(scenarios: list[dict], included: list[str], excluded: list[str], contract=None) -> set[str]:
    """Resolve the same scenario subset at planning, feedback and signoff."""
    inc, exc = set(included), set(excluded)
    if contract:
        inventory = _build_contract_id_sets(contract, {"scenarios": scenarios}, None)
        inc, exc, _ = _resolve_effective_authorized_closure(inc, exc, inventory)
    return {
        s["uat_id"] for s in scenarios
        if ("ALL" in inc or s["uat_id"] in inc) and s["uat_id"] not in exc
        and not set(s.get("requirement_refs") or []) & exc
    }


def _load_strict_opt(project_root: Path, rel: str | None) -> dict[str, Any] | None:
    if not rel:
        return None
    try:
        d = load_strict_json(checked_cli_file(project_root, rel))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError, ContractIOError):
        return None


def _reconcile_acceptance_ledger(
    project_root: Path, a_rel: str | None, u_rel: str | None, cid: str, pver: str, crev: str,
    di: list[str], de: list[str], exit_doc: Mapping[str, Any] | None, *, accepting: bool, viols: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str], list[str]]:
    def miss(c: str, m: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str], list[str]]:
        if accepting:
            _v(viols, c, a_rel or "acceptance_path", m)
            _v(viols, "UNVERIFIED_HUMAN_ACCEPTANCE", a_rel or "acceptance_path", m)
        return [], [], [], [], []
    ledger = _load_strict_opt(project_root, a_rel) if a_rel else None
    if ledger is None:
        return miss("MISSING_REQUIRED_VERIFICATION", "Acceptance ledger missing or unreadable.")
    if ledger.get("artifact") != "acceptance-ledger" or ledger.get("contract_id") != cid or not isinstance(ledger.get("rounds"), list):
        return miss("INVALID_STATE_SCHEMA", "Invalid acceptance ledger.")
    rounds = [r for r in ledger["rounds"] if isinstance(r, dict)]
    b_rounds = [r for r in rounds if r.get("product_version") == pver and r.get("contract_revision") == crev]
    if accepting and not b_rounds:
        return miss("MISSING_REQUIRED_VERIFICATION", f"No acceptance round for {pver}/{crev}.")
    udoc = _load_strict_opt(project_root, u_rel)
    u_ids = [s["uat_id"] for s in ((udoc or {}).get("scenarios") or ()) if isinstance(s, dict) and isinstance(s.get("uat_id"), str)]
    smap = {u: "PENDING" for u in u_ids}
    for r in b_rounds:
        for row in (r.get("uat_progress") or ()):
            if isinstance(row, dict) and isinstance(row.get("uat_id"), str) and isinstance(row.get("status"), str):
                u = row["uat_id"]
                if u not in smap:
                    u_ids.append(u)
                smap[u] = row["status"]
    inc_u, exc_u = [x.upper() for x in di if UAT_RE.fullmatch(x)], {x.upper() for x in de}
    if accepting:
        if bad_u := [u for u in inc_u if smap.get(u) not in {"FEEDBACK_PASSED", "ACCEPTED"}]:
            _v(viols, "UNRESOLVED_ACCEPTANCE_ITEMS", "uat_progress", f"Unpassed scenarios: {bad_u}.")
            _v(viols, "UNVERIFIED_HUMAN_ACCEPTANCE", "uat_progress", "Cannot sign off unpassed scenarios.")
        for u in (set(inc_u) if inc_u else set(u_ids)) - exc_u:
            if smap.get(u) in {"FEEDBACK_PASSED", "ACCEPTED"}:
                smap[u] = "ACCEPTED"
    prog = [{"uat_id": u, "status": smap[u], "product_version": pver} for u in u_ids]
    e_inc = ((exit_doc or {}).get("domain_result") or {}).get("scope", {}).get("included") or () if isinstance(exit_doc, Mapping) else ()
    vfids = {str(x) for x in e_inc if isinstance(x, str) and FINDING_RE.fullmatch(x)}
    for r in b_rounds:
        for rv in (r.get("repair_verifications") or ()):
            if isinstance(rv, dict) and rv.get("status") in {"VERIFIED", "PASSED"}:
                vfids.update(str(x) for x in (rv.get("finding_ids") or ([rv["finding_id"]] if rv.get("finding_id") else ())))
    af, rem, dfr, blk = [], [], [], []
    for r in rounds:
        for f in (r.get("findings") or ()):
            if not isinstance(f, dict):
                continue
            fid, disp, st = str(f.get("finding_id") or ""), f.get("disposition"), f.get("status")
            if st in {"VERIFIED", "RESOLVED", "CLOSED"} or disp == "NO_CHANGE":
                continue
            if disp == "DEFER" and fid not in vfids:
                af.append(f)
                if fid:
                    dfr.append(fid)
            elif r.get("product_version") == pver:
                af.append(f)
                if fid:
                    (blk if disp == "ENVIRONMENT_ACTION" or st == "BLOCKED" else rem).append(fid)
    for row in prog:
        if row["status"] != "ACCEPTED":
            (dfr if row["status"] == "DEFERRED" else blk if row["status"] == "BLOCKED" else rem).append(row["uat_id"])
    return prog, af, rem, dfr, blk


def validate_uat_signoff(root: Path, entry: dict, choice: str, included: list[str], excluded: list[str],
                         granularity: str, content: dict) -> set[str]:
    """Check the reviewed build, selected IDs and prior progress before publishing a decision."""
    _, selected, omitted, gran = uat_response(choice)
    if not gran or gran != granularity:
        raise ValueError("UNVERIFIED_HUMAN_ACCEPTANCE: select a signoff action.")
    scope = entry["included"]
    exclusions = entry.get("excluded", [])
    if (set(included) != set(selected or scope) or set(excluded) != set(omitted) | set(exclusions)
            or entry["acceptance_path"] not in content):
        raise ValueError("SIGNOFF_SCOPE_MISMATCH: signoff differs from the reviewed selection.")
    uat = load_strict_json(checked_regular_file(root, entry["uat_path"]))
    allowed = authorized_uats(uat["scenarios"], scope, exclusions, _load_strict_opt(root, entry.get("contract_path")))
    if (not allowed or set(selected) - allowed or gran == "RELEASE"
            and (excluded or len(allowed) != len(uat["scenarios"]))):
        raise ValueError("OUT_OF_AUTHORIZED_SCOPE: sign off only verified scenarios.")
    violations = []
    _, _, pending, deferred, blocked = _reconcile_acceptance_ledger(
        root, entry["acceptance_path"], entry["uat_path"], entry["contract_id"],
        entry["product_version"], entry["contract_revision"], selected or sorted(allowed), excluded,
        _load_strict_opt(root, entry.get("engineering_exit_path")), accepting=True, viols=violations,
    )
    if violations or gran == "RELEASE" and (pending or deferred or blocked):
        raise ValueError("UNRESOLVED_ACCEPTANCE_ITEMS: unresolved scenarios or findings prevent signoff.")
    return (set(selected) or allowed) - set(excluded)


def _check_signoff_choice_scope(
    fb_choice: str, so_choice: str, di: list[str], de: list[str], gran: Any, viols: list[dict[str, str]],
    *, sg: Any = None, si: list[str] | None = None, se: list[str] | None = None, check_dec: bool = False, require_pass_batch: bool = False,
) -> tuple[bool, str | None, list[str], list[str], bool]:
    def bad(c: str, p: str, m: str) -> None:
        _v(viols, c, p, m)
    single = not bool(so_choice)
    exp_g, c_inc, c_exc, has_scope = _parse_signoff_choice(fb_choice if single else so_choice, single_pass=single)
    if not single:
        if exp_g is None:
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "confirm-signoff", f"Choice {so_choice!r} does not grant signoff.")
        if require_pass_batch and fb_choice and _leading_gate_token(fb_choice) != "pass-batch":
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "collect-uat-feedback", f"Choice {fb_choice!r} must be pass-batch.")
        if exp_g == "RELEASE" and c_exc:
            bad("SIGNOFF_SCOPE_INSUFFICIENT", "confirm-signoff", f"signoff-release cannot exclude {c_exc!r}.")
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "confirm-signoff", "RELEASE signoff excludes items.")
        elif exp_g == "ITEM" and len(c_inc) != 1:
            bad("SIGNOFF_SCOPE_MISMATCH", "confirm-signoff", f"signoff-item requires 1 target ID, got {c_inc!r}.")
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "confirm-signoff", "ITEM signoff missing single ID.")
        elif exp_g == "BATCH" and not c_inc:
            bad("SIGNOFF_SCOPE_MISMATCH", "confirm-signoff", "signoff-batch requires explicit IDs.")
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "confirm-signoff", "BATCH signoff omits IDs.")
    elif fb_choice and _leading_gate_token(fb_choice) != "confirm-and-signoff":
        bad("UNVERIFIED_HUMAN_ACCEPTANCE", "collect-uat-feedback", f"Choice {fb_choice!r} lacks signoff intent.")
    if check_dec:
        di_u, de_u = {str(x).upper() for x in di}, {str(x).upper() for x in de}
        if sg is not None:
            si_u, se_u = {str(x).upper() for x in (si or ())}, {str(x).upper() for x in (se or ())}
            if gran != sg:
                bad("SIGNOFF_SCOPE_MISMATCH", "human_decision.scope.signoff_granularity", f"Decision {gran!r} != state {sg!r}.")
                bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Decision and state granularity diverge.")
            if di_u != si_u or de_u != se_u:
                bad("SIGNOFF_SCOPE_MISMATCH", "human_decision.scope", "Decision and state scopes diverge.")
                bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Decision and state scopes diverge.")
        if exp_g is not None and (gran != exp_g or (sg is not None and sg != exp_g)):
            bad("SIGNOFF_SCOPE_INSUFFICIENT", "human_decision.scope.signoff_granularity", f"Choice requires {exp_g!r}, got {gran!r}.")
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Signoff granularity mismatch.")
        if single and fb_choice and not has_scope and (gran != "RELEASE" or de_u or (sg is not None and (sg != "RELEASE" or se))):
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "collect-uat-feedback", "Bare confirm-and-signoff is RELEASE-only without exclusions.")
        if c_inc and (set(c_inc) != di_u or (si is not None and set(c_inc) != {str(x).upper() for x in si})):
            bad("SIGNOFF_SCOPE_MISMATCH", "human_decision.scope.included", "Raw choice included != decision.")
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Included IDs mismatch.")
        if c_exc and (set(c_exc) != de_u or (se is not None and set(c_exc) != {str(x).upper() for x in se})):
            bad("SIGNOFF_SCOPE_MISMATCH", "human_decision.scope.excluded", "Raw choice excluded != decision.")
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Excluded IDs mismatch.")
    return single, exp_g, c_inc, c_exc, has_scope


def check_accept_exit(project_root: Path, *, inputs: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Verify Accept closeout against real gate choices, ledger, and state."""
    viols: list[dict[str, str]] = []
    def bad(c: str, path: str, msg: str) -> None:
        _v(viols, c, path, msg)
    prepare = _load_json_input(inputs, "prepare", "SDD_ACCEPT_PREPARE", dict, viols, optional=True)
    fb_choice = _load_text_input(inputs, "feedback_choice", "SDD_ACCEPT_FEEDBACK_CHOICE").strip()
    so_choice = _load_text_input(inputs, "signoff_choice", "SDD_ACCEPT_SIGNOFF_CHOICE").strip()
    fix_auth = _load_json_input(inputs, "fix_auth", "SDD_ACCEPT_FIX_AUTH", dict, viols, optional=True)
    fix_req_id = _load_text_input(inputs, "fix_auth_request_id", "SDD_ACCEPT_FIX_AUTH_REQUEST_ID").strip()
    exp_auth = _load_json_input(inputs, "expanded_auth", "SDD_ACCEPT_EXPANDED_AUTH", dict, viols, optional=True)
    round_res = _load_json_input(inputs, "round", "SDD_ACCEPT_ROUND", dict, viols, optional=True)
    rec_so = _load_json_input(inputs, "record_signoff", "SDD_ACCEPT_RECORD_SIGNOFF", dict, viols, optional=True)
    closeout = _load_json_input(inputs, "closeout", "SDD_ACCEPT_CLOSEOUT", dict, viols, optional=inputs is not None)
    closeout_ev = _load_json_input(inputs, "closeout_evidence", "SDD_ACCEPT_CLOSEOUT_EVIDENCE", list, viols, optional=inputs is not None)
    exit_path = _load_text_input(inputs, "engineering_exit_path", "SDD_ENGINEERING_EXIT_PATH").strip() or None
    exit_state = _load_json_input(inputs, "engineering_exit_state", "SDD_ENGINEERING_EXIT_STATE", dict, viols, optional=True)
    if inputs is not None and closeout is None and not viols:
        exit_doc = exit_state or _load_strict_opt(project_root, exit_path)
        def _rels(cid: str, crev: str, digs: Any = None) -> tuple[str | None, str | None]:
            found = [next((s[k].strip() for s in (round_res, rec_so, prepare) if isinstance(s, dict) and isinstance(s.get(k), str) and s[k].strip()),
                next((x for x in (digs or ()) if isinstance(x, str) and x.endswith(suf)), None)) for suf, k in (("acceptance.json", "acceptance_path"), ("uat.json", "uat_path"))]
            if cid and not all(found):
                _, ru, ra = _resolve_accept_paths(project_root, exit_doc or {}, prepare or {}, cid, crev)
                found = [found[0] or ra, found[1] or ru]
            return found[0], found[1]
        is_paused = _leading_gate_token(so_choice) == "pause" or (not so_choice and _leading_gate_token(fb_choice) == "pause")
        if not so_choice and (round_res or {}).get("choice_token") == "feedback":
            is_paused = True
        if is_paused:
            e_sc = ((exit_doc or {}).get("domain_result") or {}).get("scope") or {} if isinstance(exit_doc, dict) else {}
            cid = str((prepare or {}).get("contract_id") or e_sc.get("contract_id") or e_sc.get("object_id") or "")
            crev = str((prepare or {}).get("contract_revision") or e_sc.get("contract_revision") or "v1")
            pver = str((round_res or {}).get("product_version") or (prepare or {}).get("product_version") or (exit_doc or {}).get("product_version") or "v0.1.0")
            a_rel, u_rel = _rels(cid, crev)
            if (ld := _load_strict_opt(project_root, a_rel)) and (not cid or pver == "v0.1.0"):
                cid = cid or str(ld.get("contract_id") or "")
                if rds := [r for r in (ld.get("rounds") or ()) if isinstance(r, dict)]:
                    pver, crev = str(rds[-1].get("product_version") or pver), str(rds[-1].get("contract_revision") or crev)
            led = _reconcile_acceptance_ledger(project_root, a_rel, u_rel, cid, pver, crev, [], [], exit_doc, accepting=False, viols=viols)
            outcome_k, hds, dec_doc = "PAUSED", "PENDING", None
            scope_d = {"object_id": cid or "feature", "contract_id": cid or "feature", "contract_revision": crev,
                "included": list(e_sc.get("included") or ["ALL"]), "excluded": list(e_sc.get("excluded") or ())}
        else:
            _check_signoff_choice_scope(fb_choice, so_choice, [], [], None, viols, require_pass_batch=True)
            dec_path = (rec_so or {}).get("decision_path") if isinstance(rec_so, dict) else None
            if not dec_path:
                bad("UNVERIFIED_HUMAN_ACCEPTANCE", "record_signoff", "ACCEPTANCE_SIGNOFF decision record is required.")
                return _result(viols)
            try:
                dec_doc = load_strict_json(checked_cli_file(project_root, str(dec_path)))
            except (OSError, ValueError, ContractIOError) as exc:
                bad("UNVERIFIED_HUMAN_ACCEPTANCE", str(dec_path), f"Cannot load decision {dec_path!r}: {exc}")
                return _result(viols)
            dt = dec_doc.get("target") if isinstance(dec_doc.get("target"), dict) else {}
            ds = dec_doc.get("scope") if isinstance(dec_doc.get("scope"), dict) else {}
            pver, cid, crev = str(dt.get("version") or "v0.1.0"), str(dt.get("contract_id") or dt.get("object_id") or "feature"), str(dt.get("contract_revision") or "v1")
            gran, di, de = ds.get("signoff_granularity"), list(ds.get("included") or ()), list(ds.get("excluded") or ())
            _check_signoff_choice_scope(fb_choice, so_choice, di, de, gran, viols, check_dec=True, require_pass_batch=True)
            a_rel, u_rel = _rels(cid, crev, dt.get("content_digests"))
            prior_v = len(viols)
            led = _reconcile_acceptance_ledger(project_root, a_rel, u_rel, cid, pver, crev, di, de, exit_doc, accepting=True, viols=viols)
            if len(viols) > prior_v and not led[0]:
                return _result(viols)
            outcome_k, hds = "ACCEPTED", ("PARTIAL_APPROVED" if dec_doc.get("verdict") == "PARTIAL_APPROVE" else "APPROVED")
            scope_d = {"object_id": cid, "contract_id": cid, "contract_revision": crev, "included": di, "excluded": de, "signoff_granularity": gran}
        st_data = _build_engine_state_payload(
            project_root, scenario="accept", outcome=outcome_k, product_version=pver, human_decision_state=hds,
            scope=scope_d, converge={}, human_decision=dec_doc, engineering_exit_ref=exit_path,
        )
        if exit_state and not st_data.get("engineering_exit_state"):
            st_data["engineering_exit_state"] = exit_state
        prog, af, rem, dfr, blk = led
        if prog:
            st_data["uat_progress"] = prog
        if af:
            st_data["findings"] = af
        for k, vals in (("remaining_items", rem), ("deferred_items", dfr), ("blocked_items", blk)):
            if vals:
                st_data["domain_result"][k] = vals
        viols.extend(check_state(project_root, st_data, verify_files=True)["violations"])
        if not is_paused:
            _bind_accept_contract(prepare, st_data, viols)
        return _result(viols, outcome=outcome_k, human_decision_state=hds, product_version=pver, state_payload=st_data)
    if viols or closeout is None or closeout_ev is None:
        return _result(viols)

    outcome = closeout.get("outcome")
    if outcome == "ACCEPTED":
        single = not bool(so_choice)
        if not single:
            if not isinstance(round_res, dict) or round_res.get("outcome") != "READY_FOR_SIGNOFF":
                bad("UNVERIFIED_HUMAN_ACCEPTANCE", "evaluate-round", "confirm-signoff requires READY_FOR_SIGNOFF.")
            elif not isinstance(rec_so, dict) or rec_so.get("outcome") != "ACCEPTED":
                bad("UNVERIFIED_HUMAN_ACCEPTANCE", "record-signoff", "ACCEPTED closeout requires record-signoff ACCEPTED.")
        elif not isinstance(round_res, dict) or round_res.get("outcome") != "SIGNED_OFF":
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "evaluate-round", "Single-pass ACCEPTED requires SIGNED_OFF.")
        st_data = _check_evidence_state_path(project_root, closeout, closeout_ev, "closeout", viols)
        if st_data is None:
            return _result(viols)
        dr = st_data.get("domain_result") if isinstance(st_data.get("domain_result"), dict) else {}
        if st_data.get("scenario") not in {"accept", "sdd"} or dr.get("outcome") != "ACCEPTED":
            bad("INVALID_STATE_SCHEMA", "state", "Closeout ACCEPTED state must declare scenario accept/sdd and outcome ACCEPTED.")
            return _result(viols)
        if exit_path and not st_data.get("engineering_exit_ref"):
            st_data = {**st_data, "engineering_exit_ref": exit_path}
        if exit_state and not st_data.get("engineering_exit_state"):
            st_data = {**st_data, "engineering_exit_state": exit_state}
        viols.extend(check_state(project_root, st_data, verify_files=True)["violations"])
        _bind_accept_contract(prepare, st_data, viols)
        sc = dr.get("scope") if isinstance(dr.get("scope"), dict) else {}
        dec = st_data.get("human_decision") if isinstance(st_data.get("human_decision"), dict) else {}
        ds = dec.get("scope") if isinstance(dec.get("scope"), dict) else {}
        _check_signoff_choice_scope(
            fb_choice, so_choice, list(ds.get("included") or ()), list(ds.get("excluded") or ()), ds.get("signoff_granularity"),
            viols, sg=sc.get("signoff_granularity"), si=list(sc.get("included") or ()), se=list(sc.get("excluded") or ()), check_dec=True,
        )
        exp_ver = (round_res.get("product_version") if isinstance(round_res, dict) and isinstance(round_res.get("product_version"),
            str) and round_res["product_version"].strip() else (prepare.get("product_version") if isinstance(prepare, dict) else None))
        if isinstance(exp_ver, str) and exp_ver.strip() and st_data.get("product_version") != exp_ver:
            bad("VERSION_MISMATCH", "product_version", f"State build {st_data.get('product_version')!r} != {exp_ver!r}.")
        if isinstance(rec_so, dict) and isinstance(rec_so.get("decision_id"), str) and dec.get("decision_id") != rec_so["decision_id"]:
            bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision.decision_id", f"Expected {rec_so['decision_id']!r}, got {dec.get('decision_id')!r}.")
        return _require_ratified_admission(project_root, _result(viols, outcome=outcome))
    if outcome == "READY_FOR_REACCEPTANCE":
        st_data = _check_evidence_state_path(project_root, closeout, closeout_ev, "closeout", viols)
        if st_data is None:
            return _result(viols)
        dr = st_data.get("domain_result") if isinstance(st_data.get("domain_result"), dict) else {}
        if st_data.get("scenario") not in {"accept", "sdd"} or dr.get("outcome") not in {"VERIFIED", "READY_FOR_REACCEPTANCE"}:
            bad("INVALID_STATE_SCHEMA", "state",
                "READY_FOR_REACCEPTANCE state must declare scenario accept/sdd and outcome VERIFIED/READY_FOR_REACCEPTANCE.")
            return _result(viols)
        viols.extend(check_state(project_root, st_data, verify_files=True)["violations"])
        _bind_accept_contract(prepare, st_data, viols)
        if isinstance(round_res, dict) and isinstance(round_res.get("product_version"),
            str) and round_res["product_version"].strip() and st_data.get("product_version") != round_res["product_version"]:
            bad("VERSION_MISMATCH", "product_version", f"State build {st_data.get('product_version')!r} != {round_res['product_version']!r}.")
        eff_f = _effective_accept_findings(fix_auth, fix_req_id, exp_auth)
        st_inc = list(((dr.get("scope") or {}) if isinstance(dr.get("scope"), dict) else {}).get("included") or ())
        if eff_f:
            eff_set = set(eff_f)
            for ref in st_inc:
                if FINDING_RE.fullmatch(ref) and ref not in eff_set:
                    bad("OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Finding {ref!r} outside authorized fix scope.")
            if not (isinstance(round_res, dict) and round_res.get("outcome") == "PARTIAL"):
                for fid in eff_f:
                    if fid not in st_inc:
                        bad("MISSING_REQUIRED_VERIFICATION", "domain_result.scope.included", f"Authorized finding {fid!r} missing.")
        return _require_ratified_admission(project_root, _result(viols, outcome=outcome))
    if outcome in {"PAUSED", "NO_FIX_REQUIRED", "NEEDS_CLARIFICATION", "PARTIAL"}:
        if isinstance(closeout.get("state_path"), str) and closeout["state_path"].strip():
            st_data = _check_evidence_state_path(project_root, closeout, closeout_ev, "closeout", viols)
            if st_data is not None:
                viols.extend(check_state(project_root, st_data, verify_files=True)["violations"])
        return _require_ratified_admission(project_root, _result(viols, outcome=outcome))
    bad("UNKNOWN_DOMAIN_OUTCOME", "closeout.outcome", f"Unexpected Accept closeout outcome {outcome!r}.")
    return _result(viols, outcome=outcome)


_ACTIVE_TASK_TYPES = frozenset({"FEATURE", "BUGFIX", "RESEARCH", "DEMO", "REFACTOR"})
_RETIRED_TASK_TYPES = frozenset({"BUILD"})
_VALID_TASK_TYPES = _ACTIVE_TASK_TYPES
_VALID_RESEARCH_MODES = frozenset({"SYS", "SUB", "CMP", "MOD", "TECH"})
_RESEARCH_BLOCKING_CONCLUSIONS = frozenset({"INFEASIBLE", "UNRESOLVED", "INCONCLUSIVE"})
_RESEARCH_ALLOWED_CONCLUSIONS = (
    frozenset({"FEASIBLE", "CONDITIONALLY_FEASIBLE", "CONDITIONALLY_FEASIBLE_VERIFIED"}) | _RESEARCH_BLOCKING_CONCLUSIONS
)
_WORK_KIND_ALLOWED_TASK_TYPES: dict[str, frozenset[str]] = {
    "EXPERIMENT": frozenset({"RESEARCH", "DEMO"}),
    "BUG_FIX": frozenset({"BUGFIX", "RESEARCH"}),
    "REFACTOR": frozenset({"REFACTOR", "RESEARCH"}),
    "DELIVER": _ACTIVE_TASK_TYPES,
    "REMEDIATION": _ACTIVE_TASK_TYPES,
}
_EXPLORE_DIR_RE = re.compile(r"tests/explore/EXP-[0-9]{3,}-[a-z0-9-]+")
_PROTECTED_CONTRACT_BASENAMES = frozenset({"contract.json", "prototype.html", "uat.json", "spec.md", "uat.md"})


def _ev_matches_task(ev: dict[str, Any], task: dict[str, Any]) -> bool:
    target_refs = (ev.get("subject") or {}).get("target_refs") or []
    return task["task_id"] in target_refs or bool(set(task["refs"]) & set(target_refs))


def _bugfix_ev_matches_task(ev: dict[str, Any], task: dict[str, Any]) -> bool:
    target_refs = set((ev.get("subject") or {}).get("target_refs") or ())
    task_findings = {r for r in task["refs"] if FINDING_RE.fullmatch(r)}
    return task["task_id"] in target_refs or (bool(task_findings) and task_findings <= target_refs)


def _has_bound_bugfix_junit_pair(
    task: dict[str, Any],
    before_reports: dict[str, dict[str, Any]],
    after_reports: dict[str, dict[str, Any]],
    product_version: str | None,
    after_results: dict[str, set[str]],
    has_failed_report_test: bool,
) -> bool:
    if has_failed_report_test:
        return False
    tid = task["task_id"]
    findings = [r for r in task["refs"] if FINDING_RE.fullmatch(r)]
    if not findings:
        return False

    def _ref_has_junit_pair(ref_key: str) -> bool:
        for after_rep in after_reports.values():
            after_target_tests = after_rep.get("target_tests")
            after_target_refs = after_rep.get("target_refs")
            if after_target_tests is not None:
                if ref_key not in after_target_tests:
                    continue
                after_bound_tests = set(after_target_tests[ref_key])
                used_target_tests = True
            elif after_target_refs is not None:
                if ref_key not in after_target_refs:
                    continue
                after_bound_tests = set(after_rep["results"].keys())
                used_target_tests = False
            else:
                continue
            after_passed = {
                t
                for t in after_bound_tests
                if "PASSED" in after_rep["results"].get(t, set())
                and "FAILED" not in after_rep["results"].get(t, set())
                and "FAILED" not in after_results.get(t, set())
            }
            if not after_passed:
                continue
            for before_rep in before_reports.values():
                if product_version is not None and before_rep.get("product_version") == product_version:
                    continue
                bt, br = before_rep.get("target_tests"), before_rep.get("target_refs")
                if bt is not None:
                    if ref_key not in bt:
                        continue
                    candidates = after_passed & set(bt[ref_key])
                elif br is not None:
                    if ref_key not in br:
                        continue
                    candidates = after_passed
                elif used_target_tests:
                    candidates = after_passed
                else:
                    continue
                if any(
                    "FAILED" in before_rep["results"].get(t, set())
                    and "PASSED" not in before_rep["results"].get(t, set())
                    for t in candidates
                ):
                    return True
        return False

    return _ref_has_junit_pair(tid) or all(_ref_has_junit_pair(fid) for fid in findings)


def _validate_demo_artifacts(
    project_root: Path,
    artifacts: Any,
    *,
    explore_dir: str | None = None,
    verify_files: bool = True,
) -> list[str]:
    if not isinstance(artifacts, list) or not artifacts:
        return ["actual_result.artifacts must be a non-empty list of existing relative file paths."]
    errors: list[str] = []
    prefix = f"{explore_dir.rstrip('/')}/" if explore_dir else None
    for idx, raw in enumerate(artifacts):
        if not isinstance(raw, str) or not raw.strip():
            errors.append(f"actual_result.artifacts[{idx}] must be a non-empty relative file path.")
            continue
        try:
            norm = validate_rel_path(raw)
        except ContractIOError as exc:
            errors.append(f"Demo artifact {raw!r} is invalid: {exc}")
            continue
        if prefix is not None and not norm.startswith(prefix):
            errors.append(f"Demo artifact {norm!r} escapes experiment directory {explore_dir!r}.")
            continue
        if verify_files:
            try:
                checked_regular_file(project_root, norm)
            except (ContractIOError, OSError) as exc:
                errors.append(f"Demo artifact {norm!r} does not exist or is not a safe regular file: {exc}")
    return errors


def _is_valid_demo_evidence(
    project_root: Path,
    ev: dict[str, Any],
    *,
    explore_dir: str | None = None,
    verify_files: bool = True,
) -> bool:
    method = ev.get("method") if isinstance(ev.get("method"), dict) else {}
    actual = ev.get("actual_result") if isinstance(ev.get("actual_result"), dict) else {}
    return (
        ev.get("execution_status") == "PASSED"
        and ev.get("evidence_kind") in {"EXPERIMENT_RUN", "UAT_EXECUTION"}
        and method.get("kind") in {"demo_execution", "live_product_run"}
        and method.get("reproducible") is True
        and actual.get("demo_runnable") is True
        and not _validate_demo_artifacts(
            project_root,
            actual.get("artifacts"),
            explore_dir=explore_dir,
            verify_files=verify_files,
        )
    )


def _is_valid_before_after_ev(ev: dict[str, Any], product_version: str | None) -> bool:
    method = ev.get("method") if isinstance(ev.get("method"), dict) else {}
    actual = ev.get("actual_result") if isinstance(ev.get("actual_result"), dict) else {}
    ba = actual.get("before_after")
    if (
        ev.get("execution_status") != "PASSED"
        or ev.get("evidence_kind") != "REGRESSION_CHECK"
        or method.get("kind") != "automated_test"
        or method.get("reproducible") is not True
        or not isinstance(ba, dict)
    ):
        return False
    before_ver = ba.get("before_product_version")
    after_ver = ba.get("after_product_version")
    return (
        ba.get("before_status") == "FAILED"
        and ba.get("after_status") == "PASSED"
        and ba.get("comparable_conditions") is True
        and isinstance(before_ver, str)
        and bool(before_ver.strip())
        and isinstance(after_ver, str)
        and bool(after_ver.strip())
        and before_ver != after_ver
        and (product_version is None or after_ver == product_version)
    )


def _is_protected_write_path(norm_path: str) -> bool:
    if (
        norm_path.startswith(".sdd/workflows/runs/")
        or norm_path == ".sdd/governance.json"
        or norm_path.startswith("decisions/")
    ):
        return True
    if norm_path.startswith("specs/") and norm_path.rsplit("/", 1)[-1] in _PROTECTED_CONTRACT_BASENAMES:
        return True
    return False


def _collect_direct_research_prereqs(
    tid: str,
    by_id: dict[str, dict[str, Any]],
) -> set[str]:
    prereqs: set[str] = set()
    stack = list(by_id[tid]["depends"])
    seen: set[str] = {tid}
    while stack:
        dep = stack.pop()
        if dep in seen or dep not in by_id:
            continue
        seen.add(dep)
        dep_task = by_id[dep]
        if dep_task["task_type"] == "RESEARCH":
            prereqs.add(dep)
        else:
            stack.extend(dep_task["depends"])
    return prereqs


class TasksSnapshot:
    """Single-read parsed snapshot of a versioned ``tasks.json`` document."""

    __slots__ = ("rel_path", "raw_bytes", "digest", "doc", "tasks", "by_id", "parse_violations")

    def __init__(
        self,
        *,
        rel_path: str,
        raw_bytes: bytes,
        digest: str,
        doc: dict[str, Any],
        tasks: list[dict[str, Any]],
        by_id: dict[str, dict[str, Any]],
        parse_violations: list[dict[str, str]],
    ) -> None:
        self.rel_path = rel_path
        self.raw_bytes = raw_bytes
        self.digest = digest
        self.doc = doc
        self.tasks = tasks
        self.by_id = by_id
        self.parse_violations = parse_violations


def _parse_tasks_document(
    project_root: Path,
    rel: str,
    doc: Any,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, str]]]:
    dc = _import_data_contracts()
    violations: list[dict[str, str]] = []
    if not isinstance(doc, dict):
        return [], {}, [_violation("INVALID_TASKS_SCHEMA", rel, "tasks.json must contain a JSON object.")]

    if doc.get("schema_version") != dc.TASKS_SCHEMA_VERSION:
        _v(violations, "UNSUPPORTED_CONTRACT_VERSION", f"{rel}:$.schema_version",
            f"tasks.json schema_version must be {dc.TASKS_SCHEMA_VERSION!r}, got {doc.get('schema_version')!r}.")
    if doc.get("artifact") != "tasks":
        _v(violations, "INVALID_TASKS_SCHEMA", f"{rel}:$.artifact", f"tasks.json artifact must be 'tasks', got {doc.get('artifact')!r}.")

    schema = dc.load_contract_schema(project_root, "tasks")
    raw_schema_violations = dc.validate_schema(doc, schema)
    _domain_field_suffixes = (".task_type", ".mode", ".refs", ".depends")
    for sv in raw_schema_violations:
        spath = sv["path"]
        if spath == "$.schema_version" or spath == "$.artifact":
            continue
        if sv["code"] in {"SCHEMA_ENUM_ERROR", "SCHEMA_TYPE_ERROR", "SCHEMA_PATTERN_ERROR", "SCHEMA_CONSTRAINT_ERROR"} and any(
            spath.endswith(suf) or re.search(r"\.depends\[\d+\]$", spath) for suf in _domain_field_suffixes
        ):
            continue
        if sv["code"] == "MISSING_REQUIRED_FIELD" and (spath.endswith(".task_type") or spath.endswith(".mode")):
            continue
        _v(violations, sv["code"], f"{rel}:{spath}", sv["message"])

    raw_tasks = doc.get("tasks")
    zero_reason = doc.get("zero_tasks_reason")
    has_valid_zero_reason = (
        isinstance(zero_reason, dict)
        and zero_reason.get("category")
        in {"PURE_GOVERNANCE", "PURE_DOCUMENTATION", "NON_ENGINEERING_RESEARCH", "ALREADY_SATISFIED_BY_EVIDENCE"}
        and isinstance(zero_reason.get("reason"), str)
        and bool(zero_reason.get("reason").strip())
    )
    if not isinstance(raw_tasks, list):
        _v(violations, "EMPTY_TASKS_FILE", f"{rel}:$.tasks", "tasks.json defines no valid tasks.")
        return [], {}, violations
    if not raw_tasks:
        if has_valid_zero_reason:
            return [], {}, violations
        _v(violations, "EMPTY_TASKS_FILE", f"{rel}:$.tasks", "tasks.json defines no valid tasks.")
        return [], {}, violations

    tasks: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(raw_tasks):
        loc = f"{rel}:$.tasks[{idx}]"
        if not isinstance(item, dict):
            _v(violations, "INVALID_TASK_FORMAT", loc, "Each task entry must be a JSON object.")
            continue
        tid = item.get("task_id")
        if not isinstance(tid, str) or not TASK_RE.fullmatch(tid):
            _v(violations, "INVALID_ID", f"{loc}.task_id", f"Invalid task_id: {tid!r}.")
            continue
        status = item.get("status")
        if status not in {"PENDING", "COMPLETED"}:
            _v(violations, "INVALID_TASK_FORMAT", f"{loc}.status", f"Invalid task status {status!r} on {tid!r}.")
        def _slist(k: str) -> list[str]:
            raw = item.get(k)
            return [x.strip() for x in raw if isinstance(x, str) and x.strip()] if isinstance(raw, list) else []
        refs, deps, ev_refs, ctx_refs = _slist("refs"), _slist("depends"), _slist("verified_evidence_refs"), _slist("context_refs")
        dom_ids, rule_ids, ob_refs, req_conds = _slist("domain_ids"), _slist("rule_ids"), _slist("obligation_refs"), _slist("required_conditions")
        raw_ver_conds = item.get("verified_conditions")
        ver_conds = (
            {str(k): bool(v) for k, v in raw_ver_conds.items() if isinstance(k, str) and isinstance(v, bool)}
            if isinstance(raw_ver_conds, dict)
            else None
        )
        task_obj = {
            "task_id": tid,
            "checked": status == "COMPLETED",
            "status": status,
            "task_type": item.get("task_type"),
            "story_id": item.get("story_id"),
            "phase_id": item.get("phase_id"),
            "description": item.get("description").strip() if isinstance(item.get("description"), str) else "",
            "mode": item.get("mode"),
            "refs": refs,
            "context_refs": ctx_refs,
            "domain_ids": dom_ids,
            "rule_ids": rule_ids,
            "obligation_refs": ob_refs,
            "required_conditions": req_conds,
            "depends": deps,
            "done_when": item.get("done_when").strip() if isinstance(item.get("done_when"), str) else "",
            "verified_evidence_refs": ev_refs,
            "research_conclusion": item.get("research_conclusion"),
            "verified_conditions": ver_conds,
            "loc": loc,
        }
        tasks.append(task_obj)
        if tid in by_id:
            _v(violations, "DUPLICATE_ID", loc, f"Duplicate task ID {tid!r}.")
        else:
            by_id[tid] = task_obj

    seen_conditions: set[str] = set()
    for idx, row in enumerate(doc.get("verification_coverage") or ()):
        if not isinstance(row, dict):
            continue
        rloc = f"{rel}:$.verification_coverage[{idx}]"
        cid = row.get("condition_id")
        if isinstance(cid, str):
            if cid in seen_conditions:
                _v(violations, "DUPLICATE_ID", f"{rloc}.condition_id", f"Duplicate condition_id {cid!r}.")
            seen_conditions.add(cid)
        resp = row.get("responsible_task")
        if isinstance(resp, str) and resp not in by_id:
            _v(violations, "DANGLING_REFERENCE", f"{rloc}.responsible_task", f"Verification row {cid!r} references missing task {resp!r}.")
        elif isinstance(resp, str) and by_id[resp]["task_type"] == "RESEARCH":
            _v(violations, "INVALID_TASK_DEPENDENCY", f"{rloc}.responsible_task",
                f"Verification row {cid!r} cannot assign RESEARCH task {resp!r} as responsible delivery task.")
        for dep in row.get("depends") or ():
            if isinstance(dep, str):
                if dep not in by_id:
                    _v(violations, "DANGLING_REFERENCE", f"{rloc}.depends", f"Verification row {cid!r} depends on missing task {dep!r}.")
                elif by_id[dep]["task_type"] == "RESEARCH":
                    _v(violations, "INVALID_TASK_DEPENDENCY", f"{rloc}.depends",
                        f"Verification row {cid!r} cannot depend directly on RESEARCH task {dep!r}.")

    seen_re_ids: set[str] = set()
    for idx, entry in enumerate(doc.get("research_evidence") or ()):
        if not isinstance(entry, dict):
            continue
        eloc = f"{rel}:$.research_evidence[{idx}]"
        eid = entry.get("entry_id")
        if isinstance(eid, str):
            if eid in seen_re_ids:
                _v(violations, "DUPLICATE_ID", f"{eloc}.entry_id", f"Duplicate research_evidence entry_id {eid!r}.")
            seen_re_ids.add(eid)
        for consumer in entry.get("consumers") or ():
            if isinstance(consumer, str) and consumer not in by_id:
                _v(violations, "DANGLING_REFERENCE", f"{eloc}.consumers", f"Research evidence {eid!r} cites missing consumer task {consumer!r}.")

    return tasks, by_id, violations


def load_tasks_snapshot(
    project_root: Path,
    tasks_path: str,
) -> tuple[TasksSnapshot | None, list[dict[str, str]]]:
    """Read and parse ``tasks.json`` exactly once into an immutable-use snapshot."""
    dc = _import_data_contracts()
    try:
        rel = validate_rel_path(tasks_path)
    except ContractIOError as exc:
        return None, [_violation("MISSING_TASKS_FILE", str(tasks_path), str(exc))]

    if rel.lower().endswith(".md"):
        return None, [
            _violation(
                "LEGACY_DATA_PROTOCOL",
                rel,
                f"Legacy Markdown task file {rel!r} is not supported by the structured JSON protocol; use tasks.json.",
            )
        ]

    try:
        file_path = checked_regular_file(project_root, rel)
        raw = file_path.read_bytes()
    except (OSError, ContractIOError) as exc:
        return None, [_violation("MISSING_TASKS_FILE", rel, str(exc))]

    sibling_md = file_path.parent / "tasks.md"
    if sibling_md.exists() or sibling_md.is_symlink():
        return None, [
            _violation(
                "MIXED_LEGACY_ARTIFACTS",
                rel,
                f"Mixed legacy tasks.md found alongside {rel!r}; keep only one authoritative format per directory.",
            )
        ]

    try:
        doc = dc.load_strict_json_bytes(raw, rel)
    except dc.DataContractError as exc:
        return None, [_violation("INVALID_TASKS_SCHEMA", rel, str(exc))]

    tasks, by_id, parse_violations = _parse_tasks_document(project_root, rel, doc)
    snapshot = TasksSnapshot(
        rel_path=rel,
        raw_bytes=raw,
        digest=dc.sha256_bytes(raw),
        doc=doc if isinstance(doc, dict) else {},
        tasks=tasks,
        by_id=by_id,
        parse_violations=parse_violations,
    )
    return snapshot, []


def _norm_work_kind(work_kind: str | None) -> str:
    w = (work_kind or "").strip().upper()
    return {"BUG": "BUG_FIX", "BUGFIX": "BUG_FIX", "FEATURE": "DELIVER", "SPECIFY": "DELIVER", "RESEARCH": "EXPERIMENT"}.get(w, w)


def _str_set(val: Any) -> set[str]:
    return {x.strip() for x in val if isinstance(x, str) and x.strip()} if isinstance(val, list) else set()


def _ev_target_refs(ev: dict[str, Any]) -> set[str]:
    subj = ev.get("subject")
    return _str_set(subj.get("target_refs") if isinstance(subj, dict) else None)


def _linked_before_refs(records: list[Any], product_version: str | None = None) -> list[tuple[set[str], str, str, set[str]]]:
    bindings: list[tuple[set[str], str, str, set[str]]] = []
    pv_req = product_version.strip() if isinstance(product_version, str) and product_version.strip() else None
    for ev in records:
        if not isinstance(ev, dict) or ev.get("execution_status") != "PASSED" or ev.get("evidence_kind") != "REGRESSION_CHECK":
            continue
        ba = (ev.get("actual_result") or {}).get("before_after") if isinstance(ev.get("actual_result"), dict) else None
        if not isinstance(ba, dict) or ba.get("before_status") != "FAILED" or ba.get("after_status") != "PASSED" or ba.get("comparable_conditions") is not True:
            continue
        bref, bver, aver = ba.get("before_evidence_ref"), ba.get("before_product_version"), ba.get("after_product_version")
        if not all(isinstance(x, str) and x.strip() for x in (bref, bver, aver)) or bver.strip() == aver.strip():
            continue
        vb = ev.get("version_binding")
        ev_pv = (vb.get("product_version") or {}).get("version_id") if isinstance(vb, dict) and isinstance(vb.get("product_version"), dict) else None
        if not isinstance(ev_pv, str) or ev_pv.strip() != aver.strip() or (pv_req is not None and aver.strip() != pv_req):
            continue
        bn = bref.strip().replace("\\", "/")
        frefs = _str_set(ba.get("finding_refs"))
        if not frefs:
            trefs = _ev_target_refs(ev)
            frefs = {x for x in trefs if FINDING_RE.fullmatch(x)} or trefs
        if frefs:
            bindings.append(({bn, Path(bn).stem}, bver.strip(), aver.strip(), frefs))
    return bindings


def _is_linked_before_ev(ev: Any, raw_ref: str | None, bindings: list[tuple[set[str], str, str, set[str]]]) -> bool:
    if not bindings or not isinstance(ev, dict) or ev.get("evidence_kind") != "REGRESSION_CHECK" or ev.get("execution_status") != "FAILED":
        return False
    vb = ev.get("version_binding")
    pv = (vb.get("product_version") or {}).get("version_id") if isinstance(vb, dict) and isinstance(vb.get("product_version"), dict) else None
    ev_ver = pv.strip() if isinstance(pv, str) else ""
    ev_trefs = _ev_target_refs(ev)
    eid = ev.get("evidence_id") if isinstance(ev.get("evidence_id"), str) else None
    return any(
        ((isinstance(raw_ref, str) and raw_ref in rkeys) or (eid is not None and eid in rkeys))
        and ev_ver == bver and ev_ver != aver and req_refs <= ev_trefs
        for rkeys, bver, aver, req_refs in bindings
    )


def check_tasks_document(project_root: Path, rel_path: str, doc: Any, *, check_refs=False,
                         finalize=False, authorization_ref=None, **kwargs: Any) -> dict[str, Any]:
    """Validate an already-parsed ``tasks.json`` dict in memory without re-reading disk."""
    tasks, by_id, parse_violations = _parse_tasks_document(project_root, rel_path, doc)
    snap = TasksSnapshot(rel_path=rel_path, raw_bytes=b"", digest="", doc=doc if isinstance(doc, dict) else {}, tasks=tasks, by_id=by_id,
        parse_violations=parse_violations)
    result = _validate_tasks_snapshot(project_root, snap, **kwargs)
    if result["valid"] and check_refs:
        issues = _plan_reference_errors(project_root, snap, finalize, authorization_ref)
        if issues:
            return _result(issues)
    return result


def _plan_reference_errors(root, snapshot, finalize, authorization):
    """Validate resolvable IDs now. Only complete submissions need exhaustive coverage."""
    errors = []
    doc = snapshot.doc
    ctx = doc.get("context") if isinstance(doc.get("context"), dict) else {}
    ctx_kind = str(ctx.get("kind") or "").strip().lower()
    work_kind = {"experiment": "EXPERIMENT", "bug": "BUG_FIX", "refactor": "REFACTOR"}.get(ctx_kind, "DELIVER")
    source = _stage05_source_info(root, snapshot, work_kind=work_kind)
    inv = _build_contract_id_sets(source["contract_doc"], source["uat_doc"], source["package_doc"])
    known = set(inv["all_known"])
    for gov_doc in (source["contract_doc"], source["package_doc"]):
        if isinstance(gov_doc, dict):
            for da in gov_doc.get("domain_assessments") or ():
                if isinstance(da, dict):
                    for rb in da.get("rule_bindings") or ():
                        if isinstance(rb, dict) and isinstance(rb.get("rule_id"), str) and rb["rule_id"].strip():
                            known.add(rb["rule_id"].strip())
    catalog = _import_data_contracts().load_domain_rules_catalog(root)
    known.update(rule["rule_id"] for domain in catalog["domains"] for rule in domain["rules"])
    known.update(rule["rule_id"] for rule in catalog["cross_domain_rules"])
    known.update(domain["domain_id"] for domain in catalog["domains"])
    prefixes = ("DOM-", "XDOM-")
    if source["contract_doc"]:
        prefixes += ("FR-", "SC-", "proto:")
    if source["uat_doc"]:
        prefixes += ("UAT-",)
    refs = [(t["loc"], r) for t in snapshot.by_id.values() for r in t["refs"]]
    for field in ("verification_coverage", "satisfied_by_evidence"):
        refs.extend((f"{field}[{i}]", r["source_id"]) for i, r in enumerate(doc.get(field, [])))
    for field in ("tasks", "verification_coverage"):
        for index, row in enumerate(doc.get(field, [])):
            for key in ("rule_ids", "domain_ids"):
                refs.extend((f"{field}[{index}].{key}", r) for r in row.get(key, []))
    for loc, ref in refs:
        base_ref = ref.split("/", 1)[0] if not ref.startswith("proto:") else ref
        if ref.startswith(prefixes) and ref not in known and base_ref not in known:
            _v(errors, "DANGLING_REFERENCE", loc, f"Unknown verification reference {ref!r}.")
    if finalize:
        if (source["source_kind"] != "experiment" and not source["source_doc"]) or (source["uat_path"] and not source["uat_doc"]):
            _v(errors, "MISSING_GOVERNING_SOURCE", snapshot.rel_path, "Cannot finalize without the governing source.")
            return errors
        scope = doc.get("planning_scope") or {}
        _evaluate_stage05_plan_gates(
            root, snapshot, work_kind=work_kind, contract_path=None, uat_path=None, package_path=None,
            authorization_ref=authorization, authorized_refs=None if authorization else scope.get("included") or ["ALL"],
            excluded_refs=None if authorization else scope.get("excluded"),
            expected_review_snapshot={"acceptance_version": 1} if source["source_doc"] else None,
            qa_review_result=None, qa_review_evidence=None, governance_fingerprint=None,
            check_snapshot=False, require_rows=True, run_coverage=True, violations=errors,
        )
    return errors


def check_tasks(project_root: Path, tasks_path: str, *, mode: str = "graph", **kwargs: Any) -> dict[str, Any]:
    """Validate typed task DAG integrity, deduplication, authorization, and completion evidence."""
    if mode not in {"graph", "assignment", "completion"}:
        raise ContractIOError(f"Unsupported check-tasks mode {mode!r}.")
    snapshot, load_violations = load_tasks_snapshot(project_root, tasks_path)
    if snapshot is None:
        return _result(load_violations, mode=mode)
    res = _validate_tasks_snapshot(project_root, snapshot, mode=mode, **kwargs)
    return _require_ratified_admission(project_root, res) if mode in {"assignment", "completion"} else res


def _verify_reviewed_inputs(root, binding, violations):
    _verify_digests_map(root, binding.get("reviewed_inputs"), violations, field_path="reviewed_inputs",
                        missing_code="MISSING_GOVERNING_SOURCE", mismatch_code="STALE_QA_TASK_REVIEW")
    try:
        if prefix := binding.get("reviewed_rounds"):
            ledger = load_strict_json(checked_regular_file(root, prefix["path"]))
            if scope_digest({**ledger, "rounds": ledger["rounds"][:prefix["count"]]}) != prefix["digest"]:
                _v(violations, "STALE_QA_TASK_REVIEW", prefix["path"], "Reviewed acceptance history changed.")
        if review_context(root) != binding.get("review_context"):
            _v(violations, "STALE_QA_TASK_REVIEW", "review_context", "Governance or rules changed after review.")
    except (ValueError, OSError, TypeError, KeyError) as exc:
        _v(violations, "MISSING_GOVERNING_SOURCE", "review_context", str(exc))


def _remaining_tasks(snapshot, summary):
    active = set(summary.get("active_tasks", snapshot.by_id))
    return [t["task_id"] for t in snapshot.tasks if t["task_id"] in active and not t["checked"]]


def _verify_reviewed_plan(root, review, violations, *, product_version=None, completion=False):
    if not isinstance(review, dict) or review.get("outcome") != "VALID":
        _v(violations, "MISSING_QA_TASK_REVIEW", "plan_review", "Use this cycle's validated Stage 05 plan.")
        return []
    snapshot, errors = load_tasks_snapshot(root, review.get("tasks_path") or "")
    violations.extend(errors)
    if not snapshot or _import_data_contracts().compute_tasks_planning_digest(snapshot.doc) != review.get("tasks_planning_digest"):
        _v(violations, "STALE_QA_TASK_REVIEW", "plan_review", "The implementation changed the reviewed task plan.")
        return []
    summary = review.get("coverage_summary") or {}
    _verify_reviewed_inputs(root, summary, violations)
    if snapshot.doc.get("context", {}).get("kind") == "refactor" and not violations:
        ctx = snapshot.doc["context"]
        auth = _load_auth_or_dict(root, summary.get("authorization"), violations, "authorization")
        if auth:
            violations.extend(verify_authorization(root, auth, required_kind="REFACTOR_AUTHORIZATION",
                              object_id=ctx["refactor_id"], version=ctx["refactor_revision"])["violations"])
            try:
                _import_common().resolve_work_package_context(
                    root, refactor_package=Path(snapshot.rel_path).with_name("work-package.json").as_posix(),
                    authorization_path=summary["authorization"],
                )
            except (OSError, ValueError, KeyError) as exc:
                code = "OUT_OF_AUTHORIZED_SCOPE" if str(exc).startswith("OUT_OF_AUTHORIZED_SCOPE") else "STALE_EVIDENCE"
                _v(violations, code, "authorization", str(exc))
            if not summary.get("workspace") or summary["workspace"] != auth["target"].get("workspace"):
                _v(violations, "STALE_QA_TASK_REVIEW", "workspace", "Missing or changed authorization baseline.")
    if summary.get("missing") or not summary.get("conditions"):
        _v(violations, "MISSING_REQUIRED_VERIFICATION", "plan_review", f"Missing {summary.get('missing') or 'reviewed conditions'}.")
    if not completion and (pending := _remaining_tasks(snapshot, summary)):
        _v(violations, "MISSING_COMPLETED_TASKS", "plan_review", f"Pending tasks: {pending}.")
    if claims := snapshot.doc.get("satisfied_by_evidence"):
        _verify_satisfied_by_evidence(root, snapshot, summary["source_revision"], violations, contract_id=summary.get("contract_id"))
        if any(claim.get("product_version") != product_version for claim in claims):
            _v(violations, "STALE_SATISFIED_EVIDENCE", "product_version", "Reused proof targets another build.")
    return summary.get("conditions", [])


def _record_governance(root, rows, converge, violations):
    observations = []
    required = {ref for row in rows for ref in row.get("governance_refs", [])}
    required.update(row["source_id"] for row in rows if row["source_id"].startswith(("PRN-", "INV-")))
    for ref in sorted(required):
        matches = [item for item in converge.get("governance_reviews", []) if isinstance(item, dict)
                   and item.get("condition_ref") == ref]
        if len(matches) != 1 or not str(matches[0].get("basis") or "").strip() or matches[0].get("conclusion") != "PASS":
            _v(violations, "UNVERIFIED_GOVERNANCE", ref, "Independent QA must explain the governing constraint and cite source.")
            continue
        item = dict(matches[0])
        if "source_refs" in item:
            paths = item.pop("source_refs")
            try:
                if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
                    raise ValueError("Provide source paths for independent QA.")
                computed = {p: sha256_digest(checked_regular_file(root, p)) for p in sorted(set(paths))}
                if item.setdefault("source_digests", computed) != computed:
                    raise ValueError("Source digests disagree with the selected paths.")
            except (OSError, ValueError, ContractIOError) as exc:
                _v(violations, "UNVERIFIED_GOVERNANCE", ref, str(exc))
                continue
        _verify_digests_map(root, item.get("source_digests"), violations, field_path=ref,
                            missing_code="MISSING_SOURCE", mismatch_code="STALE_EVIDENCE")
        observations.append(item)
    return observations


def _within_target_paths(path, summary, tasks):
    def under(prefix):
        prefix = prefix.rstrip("/")
        return path == prefix or path.startswith(prefix + "/")

    return (any(under(p) for tid in tasks for p in summary["writable_paths"].get(tid, []))
            and not any(under(p) for p in summary["excluded_paths"]))


def _check_implementation(root, violations, summary=None, written=(), *, binding=None):
    try:
        project = evidence_tools().ProjectInputs(root)
        paths = None
        if summary is not None:
            before = summary.get("owned_sources", {})
            now = _conditions().owned_snapshot(project)
            from sdd_impact import differences, workspace_changes

            changed = differences(before, now)
            if "workspace" in summary:
                changed.update(workspace_changes(summary["workspace"], project.workspace()))
            paths = changed | set(written or []) | set(summary.get("affected_paths", []))
            # The snapshot spans the entire reviewed plan, including earlier batches.
            if "writable_paths" in summary:
                for path in sorted(changed):
                    if not _within_target_paths(path, summary, summary["writable_paths"]):
                        _v(violations, "OUT_OF_AUTHORIZED_SCOPE", path, "Changed file outside reviewed task paths.")
        interfaces = (summary or {}).get("interface_refs", [])
        edges = _conditions().implementation_edges(project, paths, interfaces)
        if summary is not None and project.nodes:
            rows = summary.get("conditions", [])
            policy = _conditions().scoped_policy(project, paths, {r["source_id"] for r in rows}, edges, interfaces)
            declared = {ref for row in rows for ref in row.get("governance_refs", [])}
            actual = {r["id"] for name in ("boundaries", "principles", "invariants") for r in policy[name]}
            if missing := actual - declared:
                _v(violations, "UNVERIFIED_GOVERNANCE", GOVERNANCE_PATH,
                   f"Review affected dependencies and constraints: {sorted(missing)}.")
            if binding is not None:
                binding["dependencies"] = edges
                binding["interface_refs"] = interfaces
                binding["affected_paths"] = sorted(paths)
                binding["reviewed_inputs"].update({p: now[p] for p in paths if p in now})
    except (OSError, ValueError, SyntaxError, KeyError) as exc:
        _v(violations, "UNVERIFIED_DEPENDENCY", GOVERNANCE_PATH, f"Cannot inspect implementation: {exc}")
        return []
    for edge in edges:
        if not edge["allowed"]:
            _v(violations, "PROHIBITED_DEPENDENCY", edge["path"],
               f"{edge['source']} imports {edge['target']} at line {edge['line']}.")
    return edges


def _check_execution_bindings(reports, records, violations):
    environments = []
    for key, report in reports.items():
        if not report.get("source_digests") or not report.get("environment"):
            _v(violations, "UNBOUND_TEST_REPORT", key, "Collect this report with input digests and execution environment.")
        environments.append(report.get("environment"))
    environments.extend(record.get("environment") for record in records if record.get("verification", {}).get("case_results"))
    if environments and any(env != environments[0] for env in environments):
        _v(violations, "ENVIRONMENT_MISMATCH", "test_reports", "The results target different execution environments.")


def _verify_task_proof(task, conditions, reports, records, violations):
    tid = task["task_id"]
    for item in conditions:
        if item["layer"] == "HUMAN_JUDGMENT" or item.get("reused") and tid is not None:
            continue
        if item.get("responsible_task") != tid and not (
            task.get("task_type") == "FEATURE" and item["source_id"] in task["refs"] and item["source_id"].startswith("FR-")
        ):
            continue
        ref, layer = item["condition_ref"], item["layer"]
        native = [statuses for report in reports.values() for test, statuses in report["results"].items()
                  if _conditions().report_matches(report, ref, layer, test, strict=True)]
        bound = [case["status"] for record in records for case in record.get("verification", {}).get("case_results", [])
                 if case["layer"] == layer and ref in case["condition_refs"]]
        if any(statuses != {"PASSED"} for statuses in native) or any(status != "PASSED" for status in bound):
            _v(violations, "CONFLICTING_VERIFICATION_RESULTS", tid, f"Unsuccessful case for {ref}/{layer}.")
        elif not native and not bound:
            _v(violations, "MISSING_REQUIRED_VERIFICATION", tid, f"{tid} lacks exact proof for {ref}/{layer}.")


def _validate_tasks_snapshot(
    project_root: Path, snapshot: TasksSnapshot, *, mode: str = "graph",
    assigned_tasks: list[str] | None = None, excluded_tasks: list[str] | None = None,
    completed_tasks: list[str] | None = None, work_kind: str | None = None,
    explore_dir: str | None = None, product_version: str | None = None,
    evidence_records: list[Any] | None = None, test_reports: list[Any] | None = None,
    contract_id: str | None = None, contract_revision: str | None = None,
    written_paths: list[str] | None = None,
    research_conclusions: Mapping[str, str] | None = None,
    authorized_refs: list[str] | None = None, excluded_refs: list[str] | None = None,
    acceptance_version: int | None = None, plan_review: dict | None = None,
    **_: Any,
) -> dict[str, Any]:
    viols: list[dict[str, str]] = list(snapshot.parse_violations)
    rel, parsed, by_id = snapshot.rel_path, snapshot.tasks, snapshot.by_id
    def bad(c, loc, msg):
        _v(viols, c, loc, msg)
    zr = snapshot.doc.get("zero_tasks_reason") if isinstance(snapshot.doc, dict) else None
    valid_zr = (
        isinstance(zr, dict)
        and zr.get("category") in {"PURE_GOVERNANCE", "PURE_DOCUMENTATION", "NON_ENGINEERING_RESEARCH", "ALREADY_SATISFIED_BY_EVIDENCE"}
        and isinstance(zr.get("reason"), str) and bool(zr["reason"].strip())
    )
    if not parsed:
        if acceptance_version and mode == "completion":
            _verify_reviewed_plan(project_root, plan_review, viols, product_version=product_version)
        if valid_zr and not viols:
            return _result([], mode=mode, tasks_checked=0, checked_tasks=[], task_types_checked={}, zero_tasks_reason=zr)
        if not any(v["code"] == "EMPTY_TASKS_FILE" for v in viols):
            bad("EMPTY_TASKS_FILE", rel, "tasks.json defines no valid tasks.")
        return _result(viols, mode=mode)

    seen_tids: set[str] = set()
    seen_gaps: dict[tuple[str, frozenset[str], str], str] = {}
    for task in parsed:
        tid, loc, ttype = task["task_id"], task["loc"], task["task_type"]
        if tid in seen_tids:
            continue
        seen_tids.add(tid)
        if not ttype:
            bad("MISSING_TASK_TYPE", loc, f"Task {tid!r} missing task_type ({', '.join(sorted(_ACTIVE_TASK_TYPES))}).")
        elif ttype in _RETIRED_TASK_TYPES:
            bad("RETIRED_TASK_TYPE", loc, f"Retired task type [{ttype}] on {tid!r}.")
        elif ttype == "UAT":
            bad("FORBIDDEN_UAT_TASK", loc, f"Task graph must not contain [UAT] task {tid!r}.")
        elif ttype not in _VALID_TASK_TYPES:
            bad("INVALID_TASK_TYPE", loc, f"Unknown task type {ttype!r} on {tid!r}.")
        if ttype == "RESEARCH" and task["mode"] not in _VALID_RESEARCH_MODES:
            bad("INVALID_RESEARCH_MODE", loc, f"RESEARCH {tid!r} requires Mode in {sorted(_VALID_RESEARCH_MODES)}.")
        if ttype != "RESEARCH" and task["mode"] is not None:
            bad("INVALID_TASK_FORMAT", loc, f"Only RESEARCH tasks may declare Mode ({tid!r}).")
        if not task["refs"]:
            bad("MISSING_TASK_REFS", loc, f"Task {tid!r} must declare at least one Ref.")
        elif ttype == "BUGFIX" and not any(FINDING_RE.fullmatch(r) for r in task["refs"]):
            bad("MISSING_FINDING_REF", loc, f"BUGFIX {tid!r} must cite at least one F-### finding.")
        gk = (ttype or "", frozenset(task["refs"]), " ".join(task["done_when"].lower().split()))
        if not task["checked"]:
            if gk in seen_gaps:
                bad("DUPLICATE_TASK_GAP", loc, f"Task {tid!r} duplicates active task {seen_gaps[gk]!r}.")
            else:
                seen_gaps[gk] = tid

    for tid, task in by_id.items():
        for dep in task["depends"]:
            if not TASK_RE.fullmatch(dep):
                bad("INVALID_TASK_DEPENDENCY", task["loc"], f"{tid!r} Depends entry {dep!r} is not a task ID.")
            elif dep == tid:
                bad("TASK_DEPENDENCY_CYCLE", task["loc"], f"Task {tid!r} cannot depend on itself.")
            elif dep not in by_id:
                bad("DANGLING_REFERENCE", task["loc"], f"Task {tid!r} depends on missing task {dep!r}.")
            elif task["task_type"] == "RESEARCH" and by_id[dep]["task_type"] != "RESEARCH":
                bad("INVALID_TASK_DEPENDENCY", task["loc"], f"RESEARCH {tid!r} may depend only on RESEARCH ({dep!r}).")

    visiting, visited = set(), set()
    def _cycle(n: str) -> bool:
        if n in visiting:
            return True
        if n in visited:
            return False
        visiting.add(n)
        hit = any(d in by_id and _cycle(d) for d in by_id[n]["depends"])
        visiting.remove(n)
        visited.add(n)
        return hit
    for tid in by_id:
        if _cycle(tid):
            bad("TASK_DEPENDENCY_CYCLE", rel, f"Dependency cycle involving {tid!r}.")
            break

    inferred_exp = "/".join(rel.split("/")[:3]) if rel.startswith("tests/explore/") and len(rel.split("/")) >= 3 else None
    if inferred_exp and not _EXPLORE_DIR_RE.fullmatch(inferred_exp):
        bad("EXPERIMENT_ISOLATION_VIOLATION", rel, f"Experiment tasks path {rel!r} must live under tests/explore/<EXP-###>-<slug>/.")
    norm_exp = explore_dir.rstrip("/") if isinstance(explore_dir, str) and explore_dir.strip() else None
    if inferred_exp and norm_exp and inferred_exp != norm_exp:
        bad("EXPERIMENT_ISOLATION_VIOLATION", "explore_dir", f"explore_dir {norm_exp!r} != {inferred_exp!r}.")
    eff_exp = norm_exp or inferred_exp
    is_exp = (work_kind == "EXPERIMENT") or bool(explore_dir) or rel.startswith("tests/explore/")

    conc_map: dict[str, str] = {}
    if research_conclusions is not None:
        if not isinstance(research_conclusions, Mapping):
            bad("INVALID_VERIFICATION_SCHEMA", "research_conclusions", "research_conclusions must be a mapping.")
        else:
            for rk, rv in research_conclusions.items():
                if not isinstance(rk, str) or not isinstance(rv, str) or rv not in _RESEARCH_ALLOWED_CONCLUSIONS:
                    bad("INVALID_VERIFICATION_SCHEMA", f"research_conclusions.{rk}", f"Invalid conclusion {rv!r}.")
                else:
                    conc_map[rk] = rv

    passed_ev, falsified_ev, unexec_ev = {}, {}, {}
    if mode == "completion" or (mode == "assignment" and evidence_records):
        loaded_evs: list[tuple[int, str | None, Any]] = []
        for idx, raw_ev in enumerate(evidence_records or ()):
            if isinstance(raw_ev, str):
                try:
                    loaded_evs.append((idx, raw_ev.strip().replace("\\", "/"), load_strict_json(checked_cli_file(project_root, raw_ev))))
                except (OSError, ValueError, ContractIOError) as exc:
                    bad("INVALID_EVIDENCE_SCHEMA", f"evidence_records[{idx}]", str(exc))
            else:
                loaded_evs.append((idx, None, raw_ev))
        bf_ctx = mode == "completion" and any(t in by_id and by_id[t]["task_type"] == "BUGFIX" for t in (completed_tasks or assigned_tasks or ()))
        before_refs = _linked_before_refs([ev for _, _, ev in loaded_evs], product_version) if bf_ctx else []
        for idx, raw_ref, ev in loaded_evs:
            is_bf_before = _is_linked_before_ev(ev, raw_ref, before_refs)
            er = check_evidence(project_root, ev, product_version=None if is_bf_before else product_version, contract_id=contract_id, contract_revision=contract_revision,
                verify_files=True, verify_source_digests=not is_bf_before)
            if not er["valid"]:
                for v in er["violations"]:
                    bad(v["code"], f"evidence_records[{idx}].{v['path']}", v["message"])
                if isinstance(ev, dict) and ev.get("execution_status") in {"NOT_RUN", "UNVERIFIABLE"} and isinstance(ev.get("evidence_id"), str):
                    unexec_ev[ev["evidence_id"]] = ev
            elif isinstance(ev, dict):
                st, eid = ev.get("execution_status"), ev["evidence_id"]
                if eid in passed_ev and passed_ev[eid] != ev:
                    bad("CONFLICTING_VERIFICATION_RESULTS", f"evidence_records[{idx}]", f"Conflicting evidence {eid}.")
                if st == "FAILED":
                    if not is_bf_before:
                        bad("CONFLICTING_VERIFICATION_RESULTS", f"evidence_records[{idx}]", f"Evidence {eid!r} failed.")
                elif st == "PASSED":
                    passed_ev[eid] = ev
                elif st == "FALSIFIED":
                    falsified_ev[eid] = ev
                elif st in {"NOT_RUN", "UNVERIFIABLE"}:
                    unexec_ev[eid] = ev

    blocked_r: set[str] = set()
    for rtid, rt in by_id.items():
        if rt["task_type"] != "RESEARCH":
            continue
        has_f = any(e.get("evidence_kind") == "EXPERIMENT_RUN" and _ev_matches_task(e, rt) for e in falsified_ev.values())
        has_p = any(e.get("evidence_kind") in {"EXPERIMENT_RUN", "SOURCE_INSPECTION"} and _ev_matches_task(e, rt) for e in passed_ev.values())
        decl = conc_map.get(rtid)
        if decl in {"FEASIBLE", "CONDITIONALLY_FEASIBLE"} and has_f and not has_p:
            bad("CONFLICTING_VERIFICATION_RESULTS", f"research_conclusions.{rtid}", f"RESEARCH {rtid!r} claims {decl!r} with only FALSIFIED evidence.")
            blocked_r.add(rtid)
        elif decl in _RESEARCH_BLOCKING_CONCLUSIONS or (has_f and not has_p):
            blocked_r.add(rtid)

    excl_set = set(excluded_tasks or ())
    auth_set = {r.strip() for r in (authorized_refs or ()) if isinstance(r, str) and r.strip()}
    excl_refs_s = {r.strip() for r in (excluded_refs or ()) if isinstance(r, str) and r.strip()}

    def _scope_check(tid: str, lp: str) -> None:
        if tid not in by_id:
            return
        t, tt = by_id[tid], by_id[tid]["task_type"]
        wk = _norm_work_kind(work_kind)
        if wk in _WORK_KIND_ALLOWED_TASK_TYPES and tt in _VALID_TASK_TYPES and tt not in _WORK_KIND_ALLOWED_TASK_TYPES[wk]:
            bad("OUT_OF_AUTHORIZED_SCOPE", f"{lp}.{tid}", f"Task {tid!r} type [{tt}] disallowed for {wk!r}.")
        if is_exp and tt in _VALID_TASK_TYPES and tt not in {"RESEARCH", "DEMO"}:
            bad("OUT_OF_AUTHORIZED_SCOPE", f"{lp}.{tid}", f"Experiment allows only RESEARCH/DEMO, got [{tt}].")
        if excl_refs_s and (hit := sorted(set(t["refs"]) & excl_refs_s)):
            bad("OUT_OF_AUTHORIZED_SCOPE", f"{lp}.{tid}", f"Task {tid!r} touches excluded refs {hit!r}.")
        if auth_set:
            if tt == "BUGFIX" and (uf := sorted(r for r in t["refs"] if FINDING_RE.fullmatch(r) and r not in auth_set)):
                bad("OUT_OF_AUTHORIZED_SCOPE", f"{lp}.{tid}", f"BUGFIX {tid!r} cites unauthorized findings {uf!r}.")
            if not (set(t["refs"]) & auth_set):
                bad("OUT_OF_AUTHORIZED_SCOPE", f"{lp}.{tid}", f"Task {tid!r} outside authorized_refs.")
        if tt != "RESEARCH":
            rdeps = _collect_direct_research_prereqs(tid, by_id)
            if bp := sorted(rdeps & blocked_r):
                bad("INFEASIBLE_RESEARCH_DEPENDENCY", f"{lp}.{tid}", f"Task {tid!r} blocked by RESEARCH {bp!r}.")
            if mode == "assignment" and (pr := sorted(r for r in rdeps if r in by_id and not by_id[r]["checked"])):
                bad("RESEARCH_PENDING", f"{lp}.{tid}", f"Task {tid!r} awaits pending RESEARCH {pr!r}.")

    if mode in {"assignment", "completion"}:
        if not isinstance(assigned_tasks, list) or not assigned_tasks or not all(isinstance(t, str) and t.strip() for t in assigned_tasks):
            bad("EMPTY_TASK_SELECTION", "assigned_tasks", "Explicit non-empty assigned_tasks is required.")
            assigned_list: list[str] = []
        else:
            assigned_list = list(assigned_tasks)
        assigned_set = set(assigned_list)
        if len(assigned_set) != len(assigned_list):
            bad("DUPLICATE_ID", "assigned_tasks", "assigned_tasks contains duplicates.")
        seen_a: set[str] = set()
        for tid in assigned_list:
            if tid not in by_id:
                bad("DANGLING_REFERENCE", "assigned_tasks", f"Assigned {tid!r} missing in {rel}.")
            elif tid in excl_set:
                bad("OUT_OF_AUTHORIZED_SCOPE", "assigned_tasks", f"Assigned {tid!r} is excluded.")
            else:
                _scope_check(tid, "assigned_tasks")
                if mode == "assignment":
                    for dep in by_id[tid]["depends"]:
                        if dep in by_id and not by_id[dep]["checked"] and dep not in seen_a:
                            bad("UNSATISFIED_TASK_DEPENDENCY", f"assigned_tasks.{tid}", f"Task {tid!r} depends on incomplete {dep!r}.")
            seen_a.add(tid)

    if mode == "completion":
        assigned_set = set(assigned_tasks or ())
        comp_list = list(completed_tasks or ())
        if not comp_list:
            bad("MISSING_COMPLETED_TASKS", "completed_tasks", "completed_tasks must list completed task IDs.")
        conditions = []
        if acceptance_version:
            conditions = _verify_reviewed_plan(project_root, plan_review, viols, product_version=product_version, completion=True)
            _check_implementation(project_root, viols, (plan_review or {}).get("coverage_summary", {}), written_paths)
            if not product_version:
                bad("VERSION_MISMATCH", "product_version", "Completion requires the verified build.")
        has_bf = any(t in by_id and by_id[t]["task_type"] == "BUGFIX" for t in comp_list)
        report_revision = snapshot.doc["context"].get("refactor_revision") if acceptance_version and snapshot.doc["context"]["kind"] == "refactor" else contract_revision
        reps = _load_report_set(project_root, test_reports, product_version, report_revision, viols, allow_before=has_bf)
        before_reps = {rid: r for rid, r in reps.items() if r["phase"] == "BEFORE_FIX"}
        after_reps = {rid: r for rid, r in reps.items() if r["phase"] == "AFTER_FIX"}
        if acceptance_version:
            _check_execution_bindings(after_reps, passed_ev.values(), viols)
        after_res = _merge_report_results(after_reps)
        has_fail = False
        for test_id, sts in after_res.items():
            if "FAILED" in sts:
                has_fail = True
                bad("CONFLICTING_VERIFICATION_RESULTS" if "PASSED" in sts else "REQUIRED_VERIFICATION_FAILED", "test_reports", f"Test {test_id!r} failed.")
        pass_tests = {t for t, s in after_res.items() if s == {"PASSED"}}
        if after_res and not pass_tests and not has_fail:
            bad("REQUIRED_VERIFICATION_SKIPPED", "test_reports", "All recorded tests were skipped.")
        any_ev, any_rep = bool(evidence_records), bool(after_reps) or bool(after_res)
        all_ev = {**passed_ev, **falsified_ev}

        for tid in comp_list:
            loc = f"completed_tasks.{tid}"
            if tid not in assigned_set:
                bad("UNASSIGNED_TASK_COMPLETED", loc, f"Cannot complete unassigned task {tid!r}.")
                continue
            if tid not in by_id:
                bad("DANGLING_REFERENCE", loc, f"Completed {tid!r} missing in {rel}.")
                continue
            task, tt = by_id[tid], by_id[tid]["task_type"]
            if not task["checked"]:
                bad("TASK_NOT_CHECKED", loc, f"Task {tid!r} is not COMPLETED in {rel}.")
            for dep in task["depends"]:
                if dep in by_id and not by_id[dep]["checked"]:
                    bad("UNSATISFIED_TASK_DEPENDENCY", loc, f"Task {tid!r} completed before dependency {dep!r}.")
            mp = [e for e in passed_ev.values() if _ev_matches_task(e, task)]
            if tt in {"FEATURE", "DEMO"} and any(r.startswith("proto:") for r in task["refs"]):
                source = _stage05_source_info(project_root, snapshot)
                if source["contract_doc"] is None:
                    bad("MISSING_UI_BASELINE", loc, "UI task requires the approved contract.")
                else:
                    _check_ui_evidence(source, mp, product_version, viols, task=task)
            mf = [e for e in falsified_ev.values() if _ev_matches_task(e, task)]
            mu = [e for e in unexec_ev.values() if _ev_matches_task(e, task)]
            if tt == "FEATURE":
                if acceptance_version:
                    _verify_task_proof(task, conditions, after_reps, mp, viols)
                ok_ev = any(e.get("evidence_kind") in {"UAT_EXECUTION", "REGRESSION_CHECK"} and (e.get("method") or {}).get("kind") in {"automated_test",
                    "live_product_run"} and (e.get("method") or {}).get("reproducible") is True for e in mp)
                linked = any(
                    _conditions().report_matches(report, ref, layer, test)
                    for report in after_reps.values() for test in pass_tests & report["results"].keys()
                    for ref in task["refs"] for layer in ("UNIT", "INTEGRATION", "DELIVERABLE")
                )
                if not linked and not ok_ev:
                    code = "UNEXECUTED_EVIDENCE" if (mu and not mp and not mf) else ("WRONG_EVIDENCE_TYPE" if any_ev else "MISSING_REQUIRED_VERIFICATION")
                    bad(code, loc, f"FEATURE {tid!r} lacks passing tests or UAT_EXECUTION/REGRESSION_CHECK evidence.")
            elif tt == "BUGFIX":
                if acceptance_version:
                    _verify_task_proof(task, conditions, after_reps, mp, viols)
                    _check_execution_bindings(reps, mp, viols)
                    _verify_finding_regressions({r for r in task["refs"] if FINDING_RE.fullmatch(r)},
                                                mp, before_reps, after_reps, product_version, viols)
                    continue
                bp = [e for e in passed_ev.values() if _bugfix_ev_matches_task(e, task)]
                bf = [e for e in falsified_ev.values() if _bugfix_ev_matches_task(e, task)]
                bu = [e for e in unexec_ev.values() if _bugfix_ev_matches_task(e, task)]
                ok_ba = any(_is_valid_before_after_ev(e, product_version) for e in bp)
                ok_jp = _has_bound_bugfix_junit_pair(task, before_reps, after_reps, product_version, after_res, has_fail)
                if not ok_ba and not ok_jp:
                    if any(e.get("evidence_kind") == "REGRESSION_CHECK" for e in bp + bf) or any_rep:
                        bad("INVALID_BEFORE_AFTER_EVIDENCE", loc, f"BUGFIX {tid!r} needs before-fix FAILED / after-fix PASSED proof.")
                    elif bp or bf or any_ev:
                        bad("WRONG_EVIDENCE_TYPE", loc, f"BUGFIX {tid!r} requires regression evidence.")
                        bad("INVALID_BEFORE_AFTER_EVIDENCE", loc, f"BUGFIX {tid!r} lacks before/after regression proof.")
                    elif bu:
                        bad("UNEXECUTED_EVIDENCE", loc, f"BUGFIX {tid!r} has only NOT_RUN/UNVERIFIABLE evidence.")
                    else:
                        bad("MISSING_REQUIRED_VERIFICATION", loc, f"BUGFIX {tid!r} lacks before/after regression evidence.")
            elif tt == "RESEARCH":
                ok_r = any(e.get("evidence_kind") == "EXPERIMENT_RUN"
                    and (e.get("method") or {}).get("reproducible") is True for e in mp + mf) or (not is_exp
                    and any(e.get("evidence_kind") == "SOURCE_INSPECTION" for e in mp))
                if not ok_r:
                    code = "UNEXECUTED_EVIDENCE" if mu else ("WRONG_EVIDENCE_TYPE" if (any_ev or any_rep) else "MISSING_REQUIRED_VERIFICATION")
                    bad(code, loc, f"RESEARCH {tid!r} lacks valid EXPERIMENT_RUN or SOURCE_INSPECTION evidence.")
            elif tt == "DEMO":
                if acceptance_version:
                    _verify_task_proof(task, conditions, after_reps, mp, viols)
                d_exp = eff_exp if is_exp else None
                if not any(_is_valid_demo_evidence(project_root, e, explore_dir=d_exp, verify_files=True) for e in mp):
                    if mu and not mp and not mf:
                        bad("UNEXECUTED_EVIDENCE", loc, f"DEMO {tid!r} has only NOT_RUN/UNVERIFIABLE evidence.")
                    elif like := [e for e in mp + mf if e.get("evidence_kind") == "EXPERIMENT_RUN"
                        or (e.get("method") or {}).get("kind") in {"demo_execution", "live_product_run"}]:
                        if any((e.get("method") or {}).get("kind") not in {"demo_execution", "live_product_run"} for e in like):
                            bad("WRONG_EVIDENCE_TYPE", loc, f"DEMO {tid!r} requires method.kind demo_execution/live_product_run.")
                    elif any_ev or any_rep:
                        bad("WRONG_EVIDENCE_TYPE", loc, f"DEMO {tid!r} requires runnable demo evidence.")
                    else:
                        bad("MISSING_REQUIRED_VERIFICATION", loc, f"DEMO {tid!r} lacks runnable demo evidence.")
                    bad("DEMO_NOT_RUNNABLE", loc, f"DEMO {tid!r} lacks a runnable demo verification.")
            elif tt == "REFACTOR":
                if acceptance_version:
                    _verify_task_proof(task, conditions, after_reps, mp, viols)
                    package_path = rel.removesuffix("tasks.json") + "work-package.json"
                    if conditions and snapshot.doc["context"]["kind"] == "refactor":
                        summary = plan_review["coverage_summary"]
                        _check_observations([r for r in conditions if r.get("responsible_task") == tid],
                                            mp, package_path, summary["reviewed_inputs"].get(package_path), viols)
                    by_eid = {e["evidence_id"]: e for e in mp}
                    for ref in task["refs"]:
                        if REFACTOR_RE.fullmatch(ref) and not _has_bound_refactor_evidence(by_eid, list(by_eid), ref, product_version):
                            bad("INCOMPLETE_REFACTOR_EVIDENCE", loc, f"Both baselines must identify {ref}.")
                pks = {e.get("evidence_kind") for e in mp if (e.get("method") or {}).get("reproducible") is True}
                if not ({"BEHAVIOR_BASELINE", "REFACTOR_TARGET_CHECK"} <= pks):
                    if not (pks & {"BEHAVIOR_BASELINE", "REFACTOR_TARGET_CHECK"}):
                        code = "UNEXECUTED_EVIDENCE" if (mu and not mp
                            and not mf) else ("WRONG_EVIDENCE_TYPE" if (any_ev or any_rep) else "MISSING_REQUIRED_VERIFICATION")
                        bad(code, loc, f"REFACTOR {tid!r} requires BEHAVIOR_BASELINE and REFACTOR_TARGET_CHECK.")
                    bad("INCOMPLETE_REFACTOR_EVIDENCE", loc, f"REFACTOR {tid!r} requires dual passing baselines.")

        for wp in written_paths or ():
            try:
                nw = validate_rel_path(wp)
            except ContractIOError as exc:
                bad("OWNERSHIP_VIOLATION", str(wp), str(exc))
                continue
            if acceptance_version and conditions and "writable_paths" in plan_review["coverage_summary"]:
                summary = plan_review["coverage_summary"]
                if not _within_target_paths(nw, summary, assigned_set):
                    bad("OUT_OF_AUTHORIZED_SCOPE", nw, "Write outside assigned target paths.")
            if _is_protected_write_path(nw):
                bad("OWNERSHIP_VIOLATION", nw, f"Implement write {nw!r} touches protected path.")
        if is_exp:
            if not isinstance(eff_exp, str) or not _EXPLORE_DIR_RE.fullmatch(eff_exp):
                bad("EXPERIMENT_ISOLATION_VIOLATION", "explore_dir", "EXPERIMENT requires tests/explore/<EXP-###>-<slug>.")
            else:
                pfx = eff_exp + "/"
                for wp in written_paths or ():
                    try:
                        nw = validate_rel_path(wp)
                        if not nw.startswith(pfx):
                            bad("EXPERIMENT_ISOLATION_VIOLATION", nw, f"Write {nw!r} escapes {pfx!r}.")
                    except ContractIOError as exc:
                        bad("EXPERIMENT_ISOLATION_VIOLATION", str(wp), str(exc))
                for ev in all_ev.values():
                    if isinstance(ev.get("environment"), dict) and ev["environment"].get("contains_sensitive_data") is not False:
                        bad("EXPERIMENT_ISOLATION_VIOLATION", ev["evidence_id"], "contains_sensitive_data must be false.")
                    ta = ev.get("test_asset")
                    if isinstance(ta, dict):
                        if ta.get("ci_discovery") != "excluded":
                            bad("EXPERIMENT_NOT_EXCLUDED_FROM_CI", ev["evidence_id"], "Experiment asset must set ci_discovery='excluded'.")
                        if ta.get("reverse_imports"):
                            bad("EXPERIMENT_REVERSE_DEPENDENCY", ev["evidence_id"], "Experiment asset must have empty reverse_imports.")

    return _result(viols, mode=mode, tasks_checked=len(by_id), checked_tasks=sorted(tid for tid, t in by_id.items() if t["checked"]),
        task_types_checked={tid: t["task_type"] for tid, t in sorted(by_id.items())})


def check_experiment_exit(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify an isolated Explore experiment archive stays isolated and excluded from routine CI."""
    violations: list[dict[str, str]] = []
    explore_dir = _load_text_input(inputs, "explore_dir", "SDD_EXPLORE_DIR").strip().rstrip("/")
    written_paths = _load_json_input(inputs, "written_paths", "SDD_EXPLORE_WRITTEN_PATHS", list, violations, optional=True) or []
    evidence_paths = _load_json_input(inputs, "evidence_paths", "SDD_EXPLORE_EVIDENCE_PATHS", list, violations, optional=True) or []
    tasks_path_raw = (inputs or {}).get("tasks_path")
    require_demo = bool((inputs or {}).get("require_runnable_demo", False))
    if not _EXPLORE_DIR_RE.fullmatch(explore_dir):
        _v(violations, "EXPERIMENT_ISOLATION_VIOLATION", "explore_dir", f"Invalid explore_dir: {explore_dir!r}.")
        return _result(violations)
    prefix = explore_dir + "/"
    for wpath in written_paths:
        try:
            norm = validate_rel_path(wpath)
        except ContractIOError as exc:
            _v(violations, "EXPERIMENT_ISOLATION_VIOLATION", str(wpath), str(exc))
            continue
        if not norm.startswith(prefix):
            _v(violations, "EXPERIMENT_ISOLATION_VIOLATION", norm, f"Experiment write {norm!r} escapes {prefix!r}.")
    explicit_tasks_path = isinstance(tasks_path_raw, str) and bool(tasks_path_raw.strip())
    candidate_tasks_rel = tasks_path_raw.strip() if explicit_tasks_path else f"{explore_dir}/tasks.json"
    if explicit_tasks_path:
        snap, load_v = load_tasks_snapshot(project_root, candidate_tasks_rel)
        if snap is None:
            violations.extend(load_v)
        else:
            graph_v = _validate_tasks_snapshot(project_root, snap, mode="graph")
            if not graph_v["valid"]:
                violations.extend(graph_v["violations"])
            elif not require_demo and any(t["task_type"] == "DEMO" and t["checked"] for t in snap.tasks):
                require_demo = True
    else:
        default_tasks_file = project_root / candidate_tasks_rel
        legacy_tasks_md = project_root / f"{explore_dir}/tasks.md"
        if default_tasks_file.exists() or default_tasks_file.is_symlink():
            snap, load_v = load_tasks_snapshot(project_root, candidate_tasks_rel)
            if snap is None:
                violations.extend(load_v)
            else:
                graph_v = _validate_tasks_snapshot(project_root, snap, mode="graph")
                if not graph_v["valid"]:
                    violations.extend(graph_v["violations"])
                elif not require_demo and any(t["task_type"] == "DEMO" and t["checked"] for t in snap.tasks):
                    require_demo = True
        elif legacy_tasks_md.exists() or legacy_tasks_md.is_symlink():
            _v(violations, "LEGACY_DATA_PROTOCOL", f"{explore_dir}/tasks.md",
                "Legacy tasks.md found in experiment directory; structured tasks.json is required.")
    valid_records: list[dict[str, Any]] = []
    for epath in evidence_paths:
        try:
            ev = load_strict_json(checked_cli_file(project_root, epath))
        except (OSError, ValueError, ContractIOError) as exc:
            _v(violations, "INVALID_EVIDENCE_SCHEMA", str(epath), str(exc))
            continue
        res = check_evidence(project_root, ev, require_runnable_demo=False, check_promotion=True, verify_files=True)
        violations.extend(res["violations"])
        if res["valid"] and isinstance(ev, dict):
            valid_records.append(ev)
    if require_demo and not any(
        _is_valid_demo_evidence(project_root, ev, explore_dir=explore_dir, verify_files=True)
        for ev in valid_records
    ):
        _v(violations, "DEMO_NOT_RUNNABLE", "evidence_paths",
            "Experiment contains a completed DEMO task (or requires runnable demo), but no valid PASSED runnable demo evidence record with existing artifacts inside explore_dir was supplied.")
    return _result(violations, explore_dir=explore_dir, require_runnable_demo=require_demo,
                   verification_request=(inputs or {}).get("verification_request"),
                   run_id=(inputs or {}).get("run_id"), tasks_path=candidate_tasks_rel,
                   tasks_digest=snap.digest if explicit_tasks_path and snap else None)


def _load_auth_or_dict(project_root: Path, raw: Any, violations: list[dict[str, str]], label: str) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        if text.startswith("{"):
            try:
                parsed = json.loads(text)
                return parsed if isinstance(parsed, dict) else None
            except ValueError as exc:
                _v(violations, "INVALID_VERIFICATION_SCHEMA", label, f"{label} is not valid JSON: {exc}")
                return None
        try:
            doc = load_strict_json(checked_cli_file(project_root, text))
            return doc if isinstance(doc, dict) else None
        except (OSError, ValueError, ContractIOError) as exc:
            _v(violations, "MISSING_AUTHORIZATION", label, f"Cannot load {label} {text!r}: {exc}")
            return None
    _v(violations, "INVALID_VERIFICATION_SCHEMA", label, f"Missing required {label}.")
    return None


def _build_engine_state_payload(
    project_root: Path,
    *,
    scenario: str,
    outcome: str,
    product_version: str,
    human_decision_state: str,
    scope: dict[str, Any] | None,
    converge: Mapping[str, Any],
    deliverable: Mapping[str, Any] | None = None,
    human_decision: dict[str, Any] | None = None,
    engineering_exit_ref: str | None = None,
) -> dict[str, Any]:
    raw_ev: list[Any] = []
    for producer in (converge, deliverable or {}):
        records = producer.get("evidence_records", [])
        raw_ev.extend(records if isinstance(records, list) else [{"invalid_evidence_records": True}])
    explicit_records = bool(raw_ev)
    if not raw_ev:
        raw_ev = [*(converge.get("evidence_refs") or ()), *((deliverable or {}).get("evidence_refs") or ())]
    loaded_pairs: list[tuple[str | None, Any]] = []
    seen_by_id: dict[str, dict[str, Any]] = {}
    conflict_ids: set[str] = set()
    for er in raw_ev:
        raw_ref, rec = (None, er) if isinstance(er, dict) else (er.strip().replace("\\", "/"), None) if isinstance(er, str) and er.strip().endswith(".json") else (None, None)
        if raw_ref is not None:
            try:
                rec = load_strict_json(checked_cli_file(project_root, raw_ref))
            except (OSError, ValueError, ContractIOError):
                # The validator must see an explicitly supplied but unreadable record.
                rec = {"invalid_evidence_path": raw_ref}
        if explicit_records and not isinstance(rec, dict):
            rec = {"invalid_evidence_record": True}
        if isinstance(rec, dict):
            eid = rec.get("evidence_id")
            if isinstance(eid, str):
                if eid in seen_by_id:
                    if seen_by_id[eid] == rec:
                        continue
                    conflict_ids.add(eid)
                else:
                    seen_by_id[eid] = rec
            loaded_pairs.append((raw_ref, rec))
    brefs = _linked_before_refs([rec for _, rec in loaded_pairs], product_version)
    ev_records: list[Any] = [
        rec for ref, rec in loaded_pairs
        if not (
            (not isinstance(rec.get("evidence_id"), str) or rec["evidence_id"] not in conflict_ids)
            and _is_linked_before_ev(rec, ref, brefs)
            and check_evidence(project_root, rec, product_version=None, verify_files=True, verify_source_digests=False)["valid"]
        )
    ]
    dr: dict[str, Any] = {"outcome": outcome, "human_decision_state": human_decision_state}
    if scope:
        dr["scope"] = scope
    for k in ("required_verifications", "evidence_refs", "required_conditions", "remaining_items", "deferred_items", "blocked_items"):
        val = converge.get(k)
        if val is None and deliverable is not None:
            val = deliverable.get(k)
        if val is not None:
            dr[k] = val
    state: dict[str, Any] = {
        "scenario": scenario,
        "execution_status": "completed",
        "product_version": product_version,
        "human_decision_state": human_decision_state,
        "domain_result": dr,
    }
    if ev_records:
        state["evidence_records"] = ev_records
    # Combine independent supplements. Keep conflicting IDs for _load_report_set to reject.
    merged: list[Any] = []
    for producer in (deliverable or {}, converge):
        reports = producer.get("test_reports", [])
        if not isinstance(reports, list):
            state["test_reports"] = [reports]
            break
        for report in reports:
            if report not in merged:
                merged.append(report)
    else:
        if merged:
            state["test_reports"] = merged
    if human_decision is not None:
        state["human_decision"] = human_decision
    if engineering_exit_ref:
        state["engineering_exit_ref"] = engineering_exit_ref
    return state


def check_refactor_exit(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify refactor closeout carries both passing baselines for the target build."""
    violations: list[dict[str, str]] = []
    closeout = _load_json_input(inputs, "closeout", "SDD_REFACTOR_CLOSEOUT", dict, violations)
    deliverable = _load_json_input(inputs, "deliverable", "SDD_REFACTOR_DELIVERABLE", dict, violations, optional=True)
    closeout_evidence = _load_json_input(inputs, "closeout_evidence", "SDD_REFACTOR_CLOSEOUT_EVIDENCE", list, violations, optional=inputs is not None)
    if violations or closeout is None:
        return _result(violations)
    outcome = closeout.get("outcome")
    if outcome == "ALREADY_SATISFIED":
        outcome = "REFACTOR_VERIFIED"
        closeout = {**closeout, "outcome": outcome}
    if outcome not in {"REFACTOR_VERIFIED", "PHASE_COMPLETED"}:
        _v(violations, "INCOMPLETE_REFACTOR_EVIDENCE", "closeout.outcome", f"Unexpected refactor closeout outcome {outcome!r}.")
        return _result(violations)
    if closeout.get("state_path") and closeout_evidence is not None:
        state_data = _check_evidence_state_path(project_root, closeout, closeout_evidence, "closeout", violations)
        if state_data is None:
            return _result(violations)
        if (state_data.get("scenario") != "refactor" or (state_data.get("domain_result") or {}).get("outcome") != outcome
                or not state_data.get("product_version")
                or any(result.get("product_version") and result["product_version"] != state_data.get("product_version")
                       for result in (deliverable or {}, closeout))):
            _v(violations, "INCOMPLETE_REFACTOR_EVIDENCE", "closeout", "Verify both baselines on this refactor build.")
        pver = str(state_data.get("product_version") or "")
        if inputs and inputs.get("acceptance_version"):
            # A saved closeout may supplement the execution, never hide conflicting inputs.
            for producer in (closeout, deliverable or {}):
                merged = _build_engine_state_payload(
                    project_root, scenario="refactor", outcome=outcome, product_version=pver,
                    human_decision_state="NOT_REQUIRED", scope=None, converge=state_data, deliverable=producer,
                )
                for key in ("test_reports", "evidence_records"):
                    if key in merged:
                        state_data[key] = merged[key]
    else:
        pver = str(closeout.get("product_version") or "")
        if not pver or ((deliverable or {}).get("product_version") and deliverable["product_version"] != pver):
            _v(violations, "VERSION_MISMATCH", "closeout", "Require the actual refactor build.")
        state_data = _build_engine_state_payload(
            project_root, scenario="refactor", outcome=outcome, product_version=pver,
            human_decision_state="NOT_REQUIRED", scope=closeout.get("scope") if isinstance(closeout.get("scope"), dict) else None,
            converge=closeout, deliverable=deliverable,
        )
    violations.extend(check_state(project_root, state_data, verify_files=True)["violations"])
    if inputs and inputs.get("acceptance_version") and not violations:
        auth = _load_auth_or_dict(project_root, inputs.get("authorization"), violations, "authorization")
        _verify_specialist_proof(project_root, dict(inputs, deliverable=deliverable), state_data, closeout, auth, violations, repair=False)
    return _result(violations, outcome=outcome, product_version=pver, state_payload=state_data)


_UiMatrix = dict[tuple[str, str], tuple[str, str, set[str]]]


def _ui_matrix(
    contract: dict[str, Any], uat: dict[str, Any] | None, violations: list[dict[str, str]], *, required: bool = False,
) -> _UiMatrix:
    """Derive the denominator from frozen UI journeys, never from the reported runs."""
    proto = contract.get("prototype")
    if not isinstance(proto, dict) or proto.get("applicability") != "REQUIRED":
        return {}
    if "comparison" not in proto and not required:
        return {}  # Previously frozen revisions have no viewport contract.
    basis = proto.get("comparison")
    views = basis.get("viewports") if isinstance(basis, dict) else None
    if (not isinstance(views, list) or not views
            or not all(isinstance(v, str) and re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]*", v) for v in views)
            or len(set(views)) != len(views)
            or not all(isinstance(basis.get(k), str) and basis[k].strip() for k in ("locale", "allowed_variation"))):
        _v(violations, "INVALID_UI_BASELINE", "prototype.comparison",
           "Declare locale, distinct WIDTHxHEIGHT viewports and allowed_variation before review.")
        return {}
    if not isinstance(proto.get("anchors"), list) or not uat or not isinstance(uat.get("scenarios"), list):
        _v(violations, "INVALID_UI_TRACE", "uat.scenarios", "UI comparison requires anchors and UAT scenarios.")
        return {}
    anchors = {a["anchor"]: a["requirement_refs"] for a in proto["anchors"] if isinstance(a, dict)
               and isinstance(a.get("anchor"), str) and isinstance(a.get("requirement_refs"), list)}
    covered = set()
    matrix = {}
    for scenario in uat["scenarios"]:
        if not isinstance(scenario, dict) or not scenario.get("prototype_refs"):
            continue
        uid = scenario.get("uat_id")
        refs = scenario["prototype_refs"]
        if (not isinstance(uid, str) or not isinstance(scenario.get("role"), str)
                or not isinstance(refs, list) or not all(isinstance(a, str) for a in refs)
                or not isinstance(scenario.get("requirement_refs"), list)):
            _v(violations, "INVALID_UI_TRACE", "uat.scenarios", "Malformed UI scenario.")
            continue
        for anchor in refs:
            if not any(r in scenario["requirement_refs"] for r in anchors.get(anchor, [])):
                _v(violations, "INVALID_UI_TRACE", "uat.scenarios", f"{uid} and {anchor} need a common requirement.")
        covered.update(refs)
        for view in views:
            matrix[uid, view] = (basis["locale"], scenario.get("role"), {"proto:" + a for a in refs})
    if not matrix or anchors.keys() - covered:
        _v(violations, "INVALID_UI_TRACE", "uat.scenarios",
           f"UI journeys must exercise all anchors. Missing {sorted(anchors.keys() - covered)}.")
    return matrix


def _check_ui_artifacts(record: dict[str, Any], violations: list[dict[str, str]]) -> None:
    """Check individual results even when assessing reuse outside a delivery run."""
    actual = record["actual_result"]
    rows = actual["ui_checks"]
    if not isinstance(rows, list) or not rows:
        _v(violations, "INVALID_UI_EVIDENCE", "actual_result.ui_checks", "Expected browser comparison results.")
        return
    artifacts = actual.get("artifacts")
    sources = record["version_binding"].get("source_digests")
    for i, row in enumerate(rows):
        loc = f"actual_result.ui_checks[{i}]"
        if not isinstance(row, dict) or row.get("visual") != "PASSED" or row.get("behavior") != "PASSED":
            _v(violations, "FAILED_UI_CHECK", loc, "Passing evidence requires passing visual and behavioral checks.")
            continue
        files = [row.get(k) for k in ("prototype_render", "product_render", "assertion_report")]
        if (not isinstance(artifacts, list) or not isinstance(sources, dict)
                or not all(isinstance(p, str) and p in artifacts and p in sources for p in files)
                or len(set(files)) != 3):
            _v(violations, "INVALID_UI_EVIDENCE", loc, "Bind paired renders and an assertion report to artifact digests.")


def _check_ui_rows(
    matrix: _UiMatrix, rows: Any, violations: list[dict[str, str]], *, record: dict[str, Any] | None = None,
) -> set[tuple[str, str]]:
    seen = set()
    if not isinstance(rows, list):
        _v(violations, "INVALID_UI_CHECK", "ui_checks", "Expected a list of browser observations.")
        return seen
    for i, row in enumerate(rows):
        loc = f"ui_checks[{i}]"
        key = (str(row.get("uat_id")), str(row.get("viewport"))) if isinstance(row, dict) else None
        if key not in matrix:
            _v(violations, "INVALID_UI_CHECK", loc, f"Unknown UI scenario or viewport {key}.")
            continue
        locale, role, anchors = matrix[key]
        if (row.get("locale") != locale or row.get("role") != role
                or row.get("visual") != "PASSED" or row.get("behavior") != "PASSED"
                or not isinstance(row.get("observed"), str) or not row["observed"].strip()):
            _v(violations, "FAILED_UI_CHECK", loc, f"{key} needs matching conditions and passing visual and behavioral observations.")
        if record is not None:
            refs = record["subject"]["target_refs"]
            if key[0] not in refs or not anchors.issubset(refs):
                _v(violations, "INVALID_UI_EVIDENCE", loc, f"{key} needs UAT and anchor refs.")
        seen.add(key)
    return seen


def _check_ui_evidence(
    source: dict[str, Any], records: list[dict[str, Any]], product_version: str | None, violations: list[dict[str, str]],
    *, task: dict[str, Any] | None = None, scope: dict[str, Any] | None = None,
) -> None:
    contract = source["contract_doc"]
    matrix = _ui_matrix(contract, source["uat_doc"], violations)
    if not matrix:
        return
    external = contract.get("content_digests")
    if (contract.get("lifecycle_state") != "APPROVED" or not isinstance(external, dict)
            or contract["prototype"].get("path") not in external or source["uat_path"] not in external
            or source["uat_digest"] != external[source["uat_path"]]):
        _v(violations, "STALE_UI_BASELINE", source["contract_path"], "UI delivery requires the frozen prototype and UAT.")
        return
    if task is not None:
        required = {k for k, (_, _, anchors) in matrix.items() if k[0] in task["refs"] and anchors.intersection(task["refs"])}
        if not required:
            _v(violations, "MISSING_UI_OWNER", task["task_id"], "A UI task needs a linked UAT journey.")
    elif scope is not None:
        inv = _build_contract_id_sets(contract, source["uat_doc"], None)
        included, excluded, _ = _resolve_effective_authorized_closure(
            set(scope.get("included") or []), set(scope.get("excluded") or []), inv,
        )
        required = {k for k, (_, _, anchors) in matrix.items() if k[0] in included and anchors.intersection(included - excluded)}
        covered = {anchor for k in required for anchor in matrix[k][2]}
        missing = inv["anchors"].intersection(included) - excluded - covered
        if missing:
            _v(violations, "INVALID_UI_TRACE", "uat.scenarios", f"No authorized UI journey for {sorted(missing)}.")
    else:
        raise ValueError("UI comparison requires a task or delivery scope.")
    if not required:
        return
    seen = set()
    for ev in records:
        result = ev.get("actual_result")
        if not isinstance(result, dict) or "ui_checks" not in result:
            continue
        binding = ev.get("version_binding") or {}
        cref = binding.get("contract_ref")
        digests = cref.get("content_digests") if isinstance(cref, dict) else None
        build = binding.get("product_version")
        if (ev.get("execution_status") != "PASSED" or ev.get("evidence_kind") not in ("UAT_EXECUTION", "REGRESSION_CHECK")
                or (ev.get("method") or {}).get("reproducible") is not True
                or not isinstance(digests, dict) or not isinstance(build, dict)
                or not product_version or build.get("version_id") != product_version
                or cref.get("contract_id") != contract["contract_id"] or cref.get("revision") != contract["revision"]
                or digests.get(source["contract_path"]) != source["source_digest"]
                or any(digests.get(path) != digest for path, digest in contract["content_digests"].items())
                or source["uat_path"] != contract["uat"]["path"]):
            _v(violations, "STALE_UI_EVIDENCE", "version_binding", "UI comparison must bind the approved contract, prototype, UAT and current build.")
            continue
        seen.update(_check_ui_rows(matrix, result["ui_checks"], violations, record=ev))
    if required - seen:
        _v(violations, "MISSING_UI_EVIDENCE", "ui_checks", f"Missing scenario and viewport comparisons: {sorted(required - seen)}.")


def _check_ui_exit(
    project_root: Path, auth: dict[str, Any], converge: dict[str, Any], baseline: dict[str, Any], violations: list[dict[str, str]],
) -> None:
    target = auth.get("target") if isinstance(auth.get("target"), dict) else {}
    digests = target.get("content_digests") if isinstance(target.get("content_digests"), dict) else {}
    path = next((p for p in digests if Path(p).name == "contract.json"), auth.get("contract_path"))
    if not isinstance(path, str) or not path:
        if target.get("object_kind") == "requirement_contract":
            _v(violations, "MISSING_UI_BASELINE", "authorization.target", "Authorization must bind contract.json.")
        return
    source = _stage05_source_info(project_root, None, contract_path=path)
    if not source["contract_doc"] or (path in digests and source["source_digest"] != digests[path]):
        _v(violations, "STALE_UI_BASELINE", path, "Missing or changed authorized contract.")
        return
    contract = source["contract_doc"]
    if "comparison" not in (contract.get("prototype") or {}):
        return
    if contract.get("contract_id") != baseline["contract_id"] or contract.get("revision") != baseline["contract_revision"]:
        _v(violations, "STALE_UI_BASELINE", path, "Authorization and UI baseline must identify the same revision.")
        return
    version = baseline["product_version"]
    if converge.get("product_version") != version:
        _v(violations, "VERSION_MISMATCH", "converge.product_version", "QA must verify the delivered build.")
    records = []
    for raw in converge.get("evidence_records") or []:
        try:
            ev = load_strict_json(checked_cli_file(project_root, raw)) if isinstance(raw, str) else raw
        except (OSError, ValueError, ContractIOError) as exc:
            _v(violations, "INVALID_UI_EVIDENCE", "converge.evidence_records", str(exc))
            continue
        if isinstance(ev, dict) and isinstance(ev.get("actual_result"), dict) and "ui_checks" in ev["actual_result"]:
            checked = check_evidence(project_root, ev)
            if checked["valid"]:
                records.append(ev)
            else:
                violations.extend(checked["violations"])
    _check_ui_evidence(source, records, version, violations, scope=baseline)


def _review_prerequisites(root, authorization):
    # Older projects use descriptive suffixes after the stable decision ID.
    for did in authorization.get("prerequisites", []):
        if not isinstance(did, str) or not DECISION_RE.fullmatch(did):
            continue
        matches = []
        for path in (root / "decisions").glob(f"{did}*.json"):
            record = _load_strict_opt(root, path.relative_to(root).as_posix())
            if record and record.get("decision_id") == did:
                matches.append(record)
        if len(matches) == 1:
            yield matches[0]


def _approved_rules(root, authorization, violations):
    """Read only decisions associated with this exact review or its prerequisite."""
    src = authorization.get("source") or {}
    if event_id := src.get("event_id"):
        if not _review_event_valid(root, authorization):
            _v(violations, "CONTRACT_BINDING_MISMATCH", "authorization", "The reviewed event is incomplete or stale.")
            return []
        receipt = load_strict_json(checked_regular_file(root, f"decisions/events/{event_id}.json"))
        event = receipt["event"]
        if event["choice"] == "build":
            return _approved_rules(root, receipt["records"][event["review_path"]], violations)
        return event.get("rule_decisions", [])
    if authorization.get("decision_kind") == "DELIVERY_AUTHORIZATION":
        for prior in _review_prerequisites(root, authorization):
            if (prior.get("decision_kind") == "REVIEW_APPROVAL"
                    and prior.get("target", {}).get("content_digests") == authorization.get("target", {}).get("content_digests")):
                return _approved_rules(root, prior, violations)
    if src.get("channel") == "workflow_gate" and src.get("step_id") in {
            "review-bug-triage", "review-refactor-plan", "authorize-research-delivery"}:
        gate = _load_run_gate_record(root, src.get("run_id"), src.get("gate_id")) or {}
        binding = gate.get("binding") or {}
        if src.get("binding_digest") and (
                src["binding_digest"] != scope_digest(binding) or gate.get("choice") != src.get("choice")
                or binding.get("review_context") != review_context(root)
                or binding.get("target_digest") not in authorization["target"]["content_digests"].values()):
            _v(violations, "CONTRACT_BINDING_MISMATCH", "authorization", "Review the current package and policy.")
            return []
        if src.get("binding_digest"):
            return binding.get("rule_decisions", [])
    return []


def _derive_baseline(root, source, authorization, violations, *, prior_rules=None):
    """Use live frozen inputs and the authorization journal. Never accept QA's inventory."""
    doc = source.get("source_doc")
    if not doc:
        _v(violations, "MISSING_GOVERNING_SOURCE", "source", "Load the authorized contract or package.")
        return [], []
    scope = authorization.get("scope") or authorization
    inc, exc = _str_set(scope.get("included")), _str_set(scope.get("excluded"))
    inv = _build_contract_id_sets(source["contract_doc"], source["uat_doc"], source["package_doc"])
    if doc.get("artifact") == "explore-package":
        exp = (doc.get("experiment_spec") or {}).get("experiment_id") or doc["package_id"]
        inv["experiments"].add(exp)
        inv["all_known"].add(exp)
    # A quoted exclusion may be original scope prose. It cannot add deliverables.
    unknown = (inc | exc) - inv["all_known"] - {"ALL"} - (exc & set(doc.get("summary", {}).get("scope_excluded", []) if isinstance(doc.get("summary"), dict) else ()))
    if source.get("source_kind") == "refactor":
        path = source["source_path"]
        errors = _import_data_contracts().refactor_errors(root, path, doc)
        if errors:
            violations.extend(errors)
            return [], []
        result = verify_authorization(root, authorization, required_kind="REFACTOR_AUTHORIZATION",
                                      object_id=doc["package_id"], version=doc["revision"])
        violations.extend(result["violations"])
        allowed = set(doc["scope"]["included"])
        unknown -= exc & set(doc["scope"]["excluded"])
        if (not inc <= allowed or not set(doc["scope"]["excluded"]) <= exc
                or not {path, *doc["contracts"], *doc["baseline_records"]} <=
                    authorization.get("target", {}).get("content_digests", {}).keys()
                or not set(doc["contracts"] + doc["baseline_records"]) <= doc["content_digests"].keys()):
            _v(violations, "CONTRACT_BINDING_MISMATCH", path, "Bind reviewed scope, baselines and contracts.")
    if not inc or unknown or inc & exc or "ALL" in exc:
        _v(violations, "OUT_OF_AUTHORIZED_SCOPE", "scope", f"Empty, conflicting or unresolved scope: {sorted(unknown | (inc & exc))}")
    active, excluded, _ = _resolve_effective_authorized_closure(inc, exc, inv)
    path = source["source_path"]
    digests = (authorization.get("target") or {}).get("content_digests") or {}
    if digests and digests.get(path) != source["source_digest"]:
        _v(violations, "CONTRACT_BINDING_MISMATCH", path, "The approved snapshot no longer matches the source.")
    if (doc.get("uat") or {}).get("applicability") == "REQUIRED" and not source["uat_doc"]:
        _v(violations, "MISSING_GOVERNING_SOURCE", path, "Required UAT is missing.")
    for rel, expected in (doc.get("content_digests") or {}).items():
        if sha256_digest(checked_regular_file(root, rel)) != expected:
            _v(violations, "CONTRACT_BINDING_MISMATCH", rel, "Frozen external input changed.")
    approved = _approved_rules(root, authorization, violations) if prior_rules is None else prior_rules
    decisions = []
    if inv["domains"]:
        catalog = _import_data_contracts().load_domain_rules_catalog(root)
        decisions = _conditions().applicable_rules(doc, catalog, inv["domains"], [], approved=approved, active=active)
    gov = check_engineering_governance(root, require_ratified=True, include_document=True)
    violations.extend(gov["violations"])
    policy = gov.get("data")
    if policy:
        project = evidence_tools().ProjectInputs(root)
        try:
            policy = _conditions().planning_policy(project, source, active)
        except (OSError, ValueError, SyntaxError) as exc:
            _v(violations, "UNVERIFIED_DEPENDENCY", path, str(exc))
            return [], decisions
        source["policy_inputs"] = {p: d for bindings in policy["policy_inputs"].values() for p, d in bindings.items()}
    rows, errors = _conditions().derive(source, inv, active, excluded, governance=policy, decisions=decisions)
    for error in errors:
        _v(violations, "MISSING_VERIFICATION_COVERAGE", path, error)
    if not rows:
        _v(violations, "MISSING_VERIFICATION_COVERAGE", path, "No authorized conditions resolved.")
    return rows, decisions


def evidence_acceptance(root, spec):
    """Bind a case collection to the same authorized conditions used by planning and QA."""
    if not spec.get("authorization_path"):
        return None
    paths = {k: validate_rel_path(spec[k]) for k in ("contract_path", "authorization_path", "review_approval_path")}
    check = verify_authorization_check(root, inputs=paths)
    if check.get("outcome") != "AUTHORIZED":
        raise ValueError(f"Renew review and authorization before reusing evidence: {check.get('summary')}")
    source = _stage05_source_info(root, None, contract_path=paths["contract_path"])
    authority = load_strict_json(checked_regular_file(root, paths["authorization_path"]))
    violations = []
    conditions, _ = _derive_baseline(root, source, authority, violations)
    if violations:
        raise ValueError(f"Revalidate acceptance conditions: {violations[0]['message']}")
    return {
        **paths, "authorization_digest": scope_digest(authority), "scope": authority["scope"],
        "execution_policy_digest": scope_digest(load_strict_json(checked_regular_file(root, GOVERNANCE_PATH))["verification_obligations"]),
        "conditions": [{k: row[k] for k in ("condition_id", "dependency_digest", "layer", "revision")}
                       for row in conditions],
    }


def planning_conditions(root, path, authorization, work_kind):
    """Expose the expected set to the planner before any tasks exist."""
    key = "contract_path" if work_kind == "DELIVER" else "package_path"
    source = _stage05_source_info(root, None, work_kind=work_kind, **{key: path})
    decision = load_strict_json(checked_regular_file(root, authorization))
    errors = []
    rows, decisions = _derive_baseline(root, source, decision, errors)
    return {"conditions": rows, "rule_decisions": decisions, "issues": errors}


def _acceptance_inputs(root, source, auth_info, violations):
    ref = auth_info.get("authorization_ref")
    auth = (load_strict_json(checked_regular_file(root, ref)) if ref else
            {"included": auth_info["authorized_refs"], "excluded": auth_info["excluded_refs"]})
    return _derive_baseline(root, source, auth, violations)


def _repair_conditions(root, auth, entry, baseline, violations):
    """Review the authorized fixes and recheck the prior product scope on the new build."""
    if not isinstance(entry, dict) or entry.get("outcome") != "CONTRACT_UAT":
        raise ValueError("Missing verified acceptance entry for repair.")
    if (entry["contract_id"], entry["contract_revision"]) != (baseline["contract_id"], baseline["contract_revision"]):
        raise ValueError("Repair authorization targets a different product.")
    if entry["product_version"] == baseline["product_version"]:
        raise ValueError("Repair requires a fresh product build.")
    paths = entry["reviewed_inputs"]
    for key in ("contract_path", "uat_path", "engineering_exit_path"):
        rel = entry[key]
        if paths[rel] != sha256_digest(checked_regular_file(root, rel)):
            raise ValueError("Acceptance input changed during repair: " + rel)
    previous = load_strict_json(checked_regular_file(root, entry["engineering_exit_path"]))
    scope = previous["domain_result"]["scope"]
    if (previous["domain_result"]["outcome"] != "READY_FOR_ACCEPTANCE"
            or previous["product_version"] != entry["product_version"]
            or (scope["included"], scope.get("excluded", [])) != (entry["included"], entry.get("excluded", []))):
        raise ValueError("Product scope differs from the previous engineering exit.")
    violations.extend(verify_authorization(root, auth, required_kind="FIX_AUTHORIZATION")["violations"])
    package, = auth["target"]["content_digests"]
    fix = _stage05_source_info(root, None, package_path=package, work_kind="BUG_FIX")
    planned, rules = _derive_baseline(root, fix, auth, violations)
    source = _stage05_source_info(root, None, contract_path=entry["contract_path"])
    if (source["source_id"], source["source_revision"]) != (entry["contract_id"], entry["contract_revision"]):
        raise ValueError("Repair requires the original product contract.")
    product, prior = _derive_baseline(root, source, scope, violations,
                                     prior_rules=(previous.get("acceptance") or {}).get("rule_decisions", []))
    baseline.update(conditions=planned, rule_decisions=prior + rules, included=scope["included"],
                    excluded=scope.get("excluded", []))
    return product + planned


def _check_conditions_at_exit(root, auth, baseline, converge, violations, *, current, repair_entry=None):
    if current and auth.get("decision_kind") == "FIX_AUTHORIZATION":
        rows = _repair_conditions(root, auth, repair_entry, baseline, violations)
        _require_submitted_conditions(rows, baseline, converge, violations)
        return
    paths = (auth.get("target") or {}).get("content_digests") or {}
    path = next((p for p in paths if Path(p).name == "contract.json"), auth.get("contract_path"))
    if not path:
        if current:
            _v(violations, "MISSING_GOVERNING_SOURCE", "authorization", "The exit must identify its frozen contract.")
        return
    source = _stage05_source_info(root, None, contract_path=path)
    if not source["contract_doc"]:
        _v(violations, "MISSING_GOVERNING_SOURCE", path, "Cannot derive the delivery conditions.")
        return
    if (source["source_id"], source["source_revision"]) != (baseline["contract_id"], baseline["contract_revision"]):
        _v(violations, "CONTRACT_BINDING_MISMATCH", path, "Delivery and authorization identify different revisions.")
    if current:
        violations.extend(verify_authorization(root, auth, required_kind="DELIVERY_AUTHORIZATION",
                                               prerequisites=tuple(_review_prerequisites(root, auth)))["violations"])
        rows, decisions = _derive_baseline(root, source, auth, violations)
        baseline.update(conditions=rows, rule_decisions=decisions)
    else:
        # Archived plans lack per-criterion assignments. Preserve their layer conventions.
        inv = _build_contract_id_sets(source["contract_doc"], source["uat_doc"], None)
        active, _, _ = _resolve_effective_authorized_closure(_str_set(baseline["included"]), _str_set(baseline["excluded"]), inv)
        rows = [{"condition_ref": r["req_id"], "layer": layer}
                for r in source["contract_doc"].get("requirements", []) if r["req_id"] in active
                for layer in r.get("verification_layers") or ["UNIT"]]
    _require_submitted_conditions(rows, baseline, converge, violations)


def _require_submitted_conditions(rows, baseline, converge, violations):
    submitted = {(str(r.get("condition_ref")), str(r.get("layer"))) for r in converge.get("required_conditions") or [] if isinstance(r, dict)}
    for row in rows:
        key = row["condition_ref"], row["layer"]
        if key not in submitted:
            _v(violations, "MISSING_REQUIRED_VERIFICATION", "required_conditions", f"Missing {key[0]}/{key[1]}.")
    baseline["required_conditions"] = rows + list(converge.get("required_conditions") or [])


def check_deliver_exit(project_root: Path, *, inputs: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Verify Deliver's READY_FOR_ACCEPTANCE against authorization, deliverable, and Converge."""
    violations: list[dict[str, str]] = []
    engine_mode = inputs is not None and "handoff" not in inputs
    auth = (_load_auth_or_dict(project_root, inputs.get("authorization"), violations, "authorization")
        if engine_mode else _load_json_input(inputs, "authorization", "SDD_DELIVER_AUTHORIZATION", dict, violations))
    deliverable = _load_json_input(inputs, "deliverable", "SDD_DELIVER_DELIVERABLE", dict, violations, optional=True)
    converge = _load_json_input(inputs, "converge", "SDD_DELIVER_CONVERGE", dict, violations, optional=True)
    deliverable, converge = deliverable or converge, converge or deliverable
    handoff = None if engine_mode else _load_json_input(inputs, "handoff", "SDD_DELIVER_HANDOFF", dict, violations)
    handoff_ev = None if engine_mode else _load_json_input(inputs, "handoff_evidence", "SDD_DELIVER_HANDOFF_EVIDENCE", list, violations)
    if violations or auth is None or deliverable is None or converge is None or (not engine_mode and (handoff is None or handoff_ev is None)):
        if deliverable is None and not violations:
            _v(violations, "INVALID_VERIFICATION_SCHEMA", "converge", "Missing QA verification/convergence input.")
        return _result(violations)
    if not engine_mode and handoff.get("outcome") != "READY_FOR_ACCEPTANCE":
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "handoff.outcome", f"Expected READY_FOR_ACCEPTANCE, got {handoff.get('outcome')!r}.")
        return _result(violations)
    scope_obj = auth.get("scope") if isinstance(auth.get("scope"), dict) else {}
    target_obj = auth.get("target") if isinstance(auth.get("target"), dict) else {}
    cid = (target_obj.get("contract_id") or target_obj.get("object_id") or scope_obj.get("object_id") or auth.get("contract_id")) if engine_mode else (scope_obj.get("object_id") or auth.get("contract_id"))
    rev = (target_obj.get("contract_revision") or target_obj.get("version") or scope_obj.get("contract_revision") or auth.get("contract_revision")) if engine_mode else (scope_obj.get("contract_revision") or auth.get("contract_revision"))
    inc = scope_obj.get("included") if "included" in scope_obj else auth.get("included")
    exc = scope_obj.get("excluded") if "excluded" in scope_obj else auth.get("excluded", [])
    pver = deliverable.get("product_version") or converge.get("product_version") or ("" if engine_mode else None)
    baseline = {"contract_id": cid, "contract_revision": rev, "product_version": pver, "included": inc, "excluded": exc, "required_conditions": converge.get("required_conditions")}
    current = bool((inputs or {}).get("acceptance_version"))
    try:
        _check_conditions_at_exit(project_root, auth, baseline, converge, violations, current=current,
                                  repair_entry=(inputs or {}).get("repair_entry"))
        if current and auth.get("decision_kind") == "FIX_AUTHORIZATION":
            inc, exc = baseline["included"], baseline["excluded"]
            auth = {**auth, "contract_path": inputs["repair_entry"]["contract_path"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        _v(violations, "MISSING_GOVERNING_SOURCE", "authorization", f"Cannot resolve baseline: {exc}")
    if converge.get("product_version") and converge["product_version"] != pver:
        _v(violations, "VERSION_MISMATCH", "converge", "The QA build differs from the delivered build.")
    if any(converge.get(field) for field in ("remaining_items", "remaining_obligations", "blocked_items")):
        _v(violations, "MISSING_REQUIRED_VERIFICATION", "converge", "Outstanding work prevents delivery.")
    _check_ui_exit(project_root, auth, converge, baseline, violations)
    if not isinstance(pver, str) or not pver.strip():
        _v(violations, "INVALID_VERIFICATION_SCHEMA", "deliverable.product_version", "DELIVERABLE_READY must report product_version.")
    if engine_mode:
        state_data = _build_engine_state_payload(
            project_root, scenario="sdd", outcome="READY_FOR_ACCEPTANCE", product_version=str(pver),
            human_decision_state="PENDING", scope={"object_id": cid, "contract_id": cid, "contract_revision": rev, "included": list(inc or ()), "excluded": list(exc or ())},
            converge=converge, deliverable=deliverable,
        )
        if current:
            reviewed = _verify_reviewed_plan(project_root, inputs.get("plan_review"), violations, product_version=pver)
            if {row["condition_id"]: row["dependency_digest"] for row in reviewed} != {
                    row["condition_id"]: row["dependency_digest"] for row in baseline.get("conditions", [])}:
                _v(violations, "STALE_QA_TASK_REVIEW", "plan_review", "Authorized conditions changed after planning.")
            summary = (inputs.get("plan_review") or {}).get("coverage_summary", {})
            baseline["reviewed_inputs"] = dict(summary.get("reviewed_inputs", {}))
            if auth.get("decision_kind") == "FIX_AUTHORIZATION":
                entry = inputs.get("repair_entry") or {}
                # Subsequent UAT rounds append to the ledger. Preserve the exact reviewed prefix.
                ledger_path = entry.get("acceptance_path")
                if ledger_path in baseline["reviewed_inputs"]:
                    ledger = load_strict_json(checked_regular_file(project_root, ledger_path))
                    baseline["reviewed_rounds"] = {"path": ledger_path, "count": len(ledger["rounds"]), "digest": scope_digest(ledger)}
                    del baseline["reviewed_inputs"][ledger_path]
                for key in ("contract_path", "uat_path"):
                    if entry.get(key):
                        baseline["reviewed_inputs"][entry[key]] = entry["reviewed_inputs"][entry[key]]
            baseline["review_context"] = summary.get("review_context")
            if any(row.get("reused") for row in reviewed):
                review = inputs["plan_review"]
                baseline["reuse_plan"] = {"path": review["tasks_path"], "digest": review["tasks_planning_digest"]}
            baseline["conditions"] = reviewed
            baseline["governance_reviews"] = _record_governance(project_root, reviewed, converge, violations)
            _check_implementation(project_root, violations, summary, binding=baseline)
            state_data["acceptance"] = baseline
        violations.extend(check_state(project_root, state_data, verify_files=True, deliver_baseline=baseline)["violations"])
        return _require_ratified_admission(
            project_root,
            _result(violations, outcome="READY_FOR_ACCEPTANCE", contract_id=cid, contract_revision=rev, product_version=pver, state_payload=state_data),
        )
    state_data = _check_evidence_state_path(project_root, handoff, handoff_ev, "handoff", violations)
    if state_data is None:
        return _result(violations)
    if state_data.get("scenario") not in {"deliver", "sdd"} or (state_data.get("domain_result") or {}).get("outcome") != "READY_FOR_ACCEPTANCE":
        _v(violations, "INVALID_STATE_SCHEMA", "state", "Deliver exit state must declare scenario deliver/sdd and outcome READY_FOR_ACCEPTANCE.")
        return _result(violations)
    violations.extend(check_state(project_root, state_data, verify_files=True, deliver_baseline=baseline)["violations"])
    return _require_ratified_admission(project_root, _result(violations, contract_id=cid, contract_revision=rev, product_version=pver))


def check_state(
    project_root: Path,
    state_data: Any,
    *,
    verify_files: bool = True,
    deliver_baseline: Any = None,
) -> dict[str, Any]:
    violations: list[dict[str, str]] = []
    if not isinstance(state_data, dict):
        _v(violations, "INVALID_STATE_SCHEMA", "state", "State payload must be a JSON object.")
        return _result(violations)

    exec_status = state_data.get("execution_status")
    if exec_status not in {"completed", "failed"}:
        _v(violations, "INVALID_STATE_SCHEMA", "execution_status", f"Invalid execution_status: {exec_status!r}.")

    domain_result = state_data.get("domain_result")
    _check_routing_cleanliness(domain_result, violations)
    outcome = domain_result.get("outcome") if isinstance(domain_result, dict) else None

    if outcome in {"READY_FOR_ACCEPTANCE", "REFACTOR_VERIFIED", "PHASE_COMPLETED"} and "acceptance" in state_data:
        stored = state_data["acceptance"]
        if not isinstance(stored, dict) or not stored.get("conditions"):
            _v(violations, "MISSING_REQUIRED_VERIFICATION", "acceptance", "Missing verified conditions.")
        else:
            if verify_files:
                _verify_reviewed_inputs(project_root, stored, violations)
                if "dependencies" in stored:
                    try:
                        project = evidence_tools().ProjectInputs(project_root)
                        live = _conditions().implementation_edges(project, stored.get("affected_paths"), stored.get("interface_refs", []))
                        if stored["dependencies"] != live:
                            _v(violations, "STALE_EVIDENCE", "dependencies", "Affected implementation changed.")
                    except (ValueError, OSError, SyntaxError) as exc:
                        _v(violations, "UNVERIFIED_DEPENDENCY", "dependencies", str(exc))
                for observation in stored.get("governance_reviews", []):
                    _verify_digests_map(project_root, observation["source_digests"], violations, field_path="governance_reviews",
                                        missing_code="MISSING_SOURCE", mismatch_code="STALE_EVIDENCE")
            if outcome != "READY_FOR_ACCEPTANCE" and verify_files and not violations:
                auth = _load_auth_or_dict(project_root, stored.get("authorization"), violations, "authorization")
                if auth:
                    _verify_specialist_proof(project_root, {"plan_review": stored.get("plan_review")}, dict(state_data, domain_result=dict(domain_result)),
                                             domain_result, auth, violations, repair=False)
            if deliver_baseline is None:
                deliver_baseline = stored
    scenario = state_data.get("scenario")
    if scenario is not None:
        allowed = SCENARIO_OUTCOMES.get(scenario)
        if allowed is None:
            _v(violations, "UNKNOWN_SCENARIO", "scenario", f"Unknown scenario: {scenario!r}.")
        elif isinstance(outcome, str) and outcome not in allowed:
            _v(violations, "UNKNOWN_DOMAIN_OUTCOME", "domain_result.outcome", f"Outcome {outcome!r} is not valid for scenario {scenario!r}.")

    human_state = state_data.get("human_decision_state")
    if human_state is None and isinstance(domain_result, dict):
        human_state = domain_result.get("human_decision_state")
    if human_state is not None and human_state not in HUMAN_DECISION_STATES:
        _v(violations, "INVALID_HUMAN_DECISION_STATE", "human_decision_state", f"Unknown human_decision_state: {human_state!r}.")

    if exec_status == "failed" and outcome in CONCLUSIVE_OUTCOMES:
        _v(violations, "EXECUTION_FAILURE_MASKED_AS_CONCLUSION", "execution_status",
            f"execution_status='failed' cannot be reported with conclusive domain outcome {outcome!r}.")

    evidence_records = state_data.get("evidence_records", [])
    if not isinstance(evidence_records, list):
        _v(violations, "INVALID_STATE_SCHEMA", "evidence_records", "evidence_records must be a list.")
        evidence_records = []

    falsified_experiments = 0
    passed_by_id: dict[str, dict[str, Any]] = {}
    valid_by_id: dict[str, dict[str, Any]] = {}
    for idx, ev in enumerate(evidence_records):
        ev_res = check_evidence(project_root, ev, verify_files=verify_files)
        ev_status = ev.get("execution_status") if isinstance(ev, dict) else None
        ev_kind = ev.get("evidence_kind") if isinstance(ev, dict) else None
        if not ev_res["valid"]:
            for v in ev_res["violations"]:
                _v(violations, v["code"], f"evidence_records[{idx}].{v['path']}", v["message"])
        else:
            eid = ev["evidence_id"]
            if eid in valid_by_id and valid_by_id[eid] != ev:
                _v(violations, "CONFLICTING_VERIFICATION_RESULTS", f"evidence_records[{idx}]", f"Conflicting duplicate evidence_id {eid!r}.")
                continue
            valid_by_id[eid] = ev
            if ev_status == "PASSED":
                passed_by_id[ev["evidence_id"]] = ev
            elif ev_status == "FALSIFIED" and ev_kind == "EXPERIMENT_RUN":
                falsified_experiments += 1

    if outcome == "INFEASIBLE" and falsified_experiments == 0 and not passed_by_id:
        _v(violations, "UNEXECUTED_MASKED_AS_FALSIFIED", "domain_result.outcome",
            "INFEASIBLE requires executed falsification or verified constraint evidence, not NOT_RUN/UNVERIFIABLE.")

    if outcome in {"VERIFIED", "READY_FOR_REACCEPTANCE"}:
        if not passed_by_id and not state_data.get("test_reports"):
            _v(violations, "INSUFFICIENT_VERIFICATION_EVIDENCE", "domain_result.outcome",
                f"{outcome!r} requires at least one passing, non-stale native test report or evidence record.")
        _check_accept_repair_verification(project_root, state_data, domain_result, human_state, valid_by_id, violations)

    if outcome == "READY_FOR_ACCEPTANCE":
        if deliver_baseline is None and "acceptance" in state_data:
            deliver_baseline = state_data["acceptance"]
        _check_ready_for_acceptance(
            project_root, state_data, domain_result, human_state, valid_by_id, violations,
            deliver_baseline=deliver_baseline,
        )

    human_decision = state_data.get("human_decision")
    if outcome == "ACCEPTED":
        _check_accepted_state(project_root, state_data, domain_result, human_state, human_decision, verify_files, violations)
    if scenario == "accept" or "uat_progress" in state_data:
        _check_uat_progress(state_data, domain_result, state_data.get("product_version"), violations)
    if (
        scenario in {"accept", "sdd"}
        and isinstance(domain_result, dict)
        and domain_result.get("deliver_exit_satisfied") is True
    ):
        _v(violations, "HUMAN_SIGNOFF_CANNOT_CLAIM_DELIVER_EXIT", "domain_result.deliver_exit_satisfied",
            "Acceptance never establishes the Deliver exit; engineering verification stays as recorded.")

    if outcome == "CONTRACT_APPROVED":
        if human_state != "APPROVED" or not isinstance(human_decision, dict):
            _v(violations, "UNVERIFIED_CONTRACT_APPROVAL", "human_decision",
                "CONTRACT_APPROVED requires human_decision_state='APPROVED' and a verified REVIEW_APPROVAL record.")
        else:
            dec_res = verify_authorization(project_root, human_decision, required_kind="REVIEW_APPROVAL", verify_digests=verify_files)
            if not dec_res["valid"]:
                for v in dec_res["violations"]:
                    _v(violations, "UNVERIFIED_CONTRACT_APPROVAL", f"human_decision.{v['path']}", v["message"])

    if outcome in {"REFACTOR_VERIFIED", "PHASE_COMPLETED"}:
        scope = domain_result.get("scope")
        refactor_id = scope.get("object_id") if isinstance(scope, dict) else None
        if not _has_bound_refactor_evidence(
            passed_by_id, domain_result.get("evidence_refs"), refactor_id, state_data.get("product_version"),
        ):
            _v(violations, "INCOMPLETE_REFACTOR_EVIDENCE", "evidence_records",
                f"{outcome} requires linked passing behavior and target evidence for scope.object_id and product_version.")

    side_effects = state_data.get("side_effects")
    if side_effects is None and isinstance(domain_result, dict):
        side_effects = domain_result.get("side_effects")
    requires_side_effect_verification = False
    if isinstance(side_effects, list):
        for idx, se in enumerate(side_effects):
            if isinstance(se, dict) and se.get("status") == "unknown":
                requires_side_effect_verification = True
                _v(violations, "UNVERIFIED_SIDE_EFFECT", f"side_effects[{idx}]",
                    f"Side effect {se.get('idempotency_key')!r} has status='unknown'; verify external state before replaying or completing.")

    findings = state_data.get("findings")
    if isinstance(findings, list):
        for idx, finding in enumerate(findings):
            _validate_finding_3d(finding, f"findings[{idx}]", violations)

    res = _result(
        violations,
        execution_status=exec_status,
        outcome=outcome,
        human_decision_state=human_state,
        requires_side_effect_verification=requires_side_effect_verification,
    )
    if (
        res["valid"]
        and verify_files
        and outcome in {"READY_FOR_ACCEPTANCE", "VERIFIED", "READY_FOR_REACCEPTANCE", "ACCEPTED", "REFACTOR_VERIFIED"}
        and ((project_root / ".sdd").exists() or (project_root / GOVERNANCE_PATH).is_symlink())
    ):
        return _require_ratified_admission(project_root, res)
    return res


def check_traceability(project_root: Path, bundle_data: Any, *, verify_digests: bool = True) -> dict[str, Any]:
    viols: list[dict[str, str]] = []
    def bad(c, p, m):
        _v(viols, c, p, m)
    if not isinstance(bundle_data, dict):
        bad("INVALID_BUNDLE_SCHEMA", "bundle", "Bundle must be a JSON object.")
        return _result(viols)
    uats_k = {(u["contract_id"], u["contract_revision"]): u for u in (bundle_data.get("uats") or []) if isinstance(u,
        dict) and u.get("contract_id") and u.get("contract_revision")}
    ckeys: dict[tuple[str, str], dict[str, Any]] = {}
    app_by: dict[str, list[str]] = {}
    k_ids: dict[tuple[str, str], set[str]] = {}
    g_ids: set[str] = set()
    dc = _import_data_contracts()
    sorted_c = sorted((c for c in (bundle_data.get("contracts") or []) if isinstance(c, dict)),
        key=lambda c: (str(c.get("contract_id", "")), int(str(c.get("revision", "v0"))[1:]) if REVISION_RE.fullmatch(str(c.get("revision", ""))) else 0))
    prev_by: dict[str, dict[str, Any]] = {}
    for c in sorted_c:
        cid, rev = str(c.get("contract_id", "")), str(c.get("revision", ""))
        key = (cid, rev)
        if key in ckeys:
            bad("DUPLICATE_CONTRACT_REVISION", f"{cid}.{rev}", f"Duplicate revision {key}.")
            continue
        ckeys[key] = c
        res = validate_contract(project_root, c, uat_data=uats_k.get(key), previous_contract=prev_by.get(cid), verify_digests=verify_digests)
        prev_by[cid] = c
        for v in res["violations"]:
            bad(v["code"], f"contracts[{cid}@{rev}].{v['path']}", v["message"])
        if c.get("lifecycle_state") == "APPROVED":
            app_by.setdefault(cid, []).append(rev)
        d_ids = dc.derive_contract_ids(c, uats_k.get(key))
        v_ids = res.get("derived_ids") if isinstance(res.get("derived_ids"), dict) else {}
        id_s = set().union(*(d_ids[k] for k in ("stories", "requirements", "success_criteria", "obligations", "prototype_anchors", "uats")),
            *(set(v_ids.get(k) or ()) for k in ("stories", "requirements", "success_criteria", "obligations", "prototype_anchors", "uats")))
        k_ids[key] = id_s
        g_ids.update(id_s)
    for cid, revs in app_by.items():
        if len(revs) > 1:
            bad("MULTIPLE_ACTIVE_APPROVED_REVISIONS", f"contracts.{cid}", f"Multiple APPROVED revisions: {revs}.")

    decs: dict[str, dict[str, Any]] = {}
    for dec in bundle_data.get("decisions") or []:
        if not isinstance(dec, dict):
            continue
        did = dec.get("decision_id")
        if not isinstance(did, str) or not DECISION_RE.fullmatch(did):
            bad("INVALID_ID", "decisions", f"Invalid decision_id: {did!r}.")
        elif did in decs:
            bad("DUPLICATE_ID", f"decisions.{did}", f"Duplicate {did!r}.")
        else:
            decs[did] = dec
            g_ids.add(did)
    for did, dec in decs.items():
        pr = tuple(decs[p] for p in (dec.get("prerequisites") or []) if p in decs)
        dr = verify_authorization(project_root, dec, prerequisites=pr, verify_digests=verify_digests)
        if not dr["valid"] and dec.get("verdict") in {"APPROVE", "PARTIAL_APPROVE"}:
            for v in dr["violations"]:
                bad(v["code"], f"decisions.{did}.{v['path']}", v["message"])

    for i, dl in enumerate(bundle_data.get("deliveries") or []):
        if not isinstance(dl, dict):
            continue
        dp, cid, rev = f"deliveries[{i}]", dl.get("contract_id", ""), dl.get("contract_revision", "")
        c = ckeys.get((cid, rev))
        if c is None:
            bad("DANGLING_REFERENCE", dp, f"Missing contract ({cid}, {rev}).")
        elif c.get("lifecycle_state") == "SUPERSEDED":
            bad("SUPERSEDED_CONTRACT_FOR_NEW_DELIVERY", dp, f"SUPERSEDED {cid}@{rev}.")
        elif c.get("lifecycle_state") != "APPROVED":
            bad("INVALID_CONTRACT_STATE", dp, f"State {c.get('lifecycle_state')!r} != APPROVED.")
        did = dl.get("decision_id")
        if not isinstance(did, str) or did not in decs:
            bad("UNAUTHORIZED_DELIVERY", f"{dp}.decision_id", f"Unknown decision {did!r}.")
        else:
            pr = tuple(decs[p] for p in (decs[did].get("prerequisites") or []) if p in decs)
            ar = verify_authorization(project_root, decs[did], required_kind="DELIVERY_AUTHORIZATION", object_id=cid, version=rev, prerequisites=pr,
                verify_digests=verify_digests)
            for v in ar["violations"]:
                bad(v["code"], f"{dp}.{v['path']}", v["message"])

    prods: dict[str, dict[str, Any]] = {}
    for pv in bundle_data.get("product_versions") or []:
        if not isinstance(pv, dict) or not isinstance(pv.get("version_id"), str) or not pv["version_id"].strip():
            bad("INVALID_BUNDLE_SCHEMA", "product_versions", "version_id required.")
            continue
        vid, cid, rev, ddid = pv["version_id"], pv.get("contract_id"), pv.get("contract_revision"), pv.get("delivery_decision_id")
        prods[vid] = pv
        if cid and rev and (cid, rev) not in ckeys:
            bad("DANGLING_REFERENCE", f"product_versions.{vid}", f"Missing contract ({cid}, {rev}).")
        if ddid and ddid not in decs:
            bad("DANGLING_REFERENCE", f"product_versions.{vid}.delivery_decision_id", f"Missing {ddid!r}.")

    tdeps: dict[str, list[str]] = {}
    for t in bundle_data.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        tid = t.get("task_id", "")
        if not isinstance(tid, str) or not TASK_RE.fullmatch(tid):
            bad("INVALID_ID", "tasks", f"Invalid task_id: {tid!r}.")
            continue
        if tid in tdeps:
            bad("DUPLICATE_ID", f"tasks.{tid}", f"Duplicate {tid!r}.")
            continue
        tt = t.get("task_type")
        if tt is not None:
            if not isinstance(tt, str) or not tt.strip():
                bad("MISSING_TASK_TYPE", f"tasks.{tid}.task_type", f"{tid!r} task_type empty.")
            elif tt in _RETIRED_TASK_TYPES:
                bad("RETIRED_TASK_TYPE", f"tasks.{tid}.task_type", f"Retired task_type {tt!r}.")
            elif tt not in _VALID_TASK_TYPES:
                bad("INVALID_TASK_TYPE", f"tasks.{tid}.task_type", f"Unknown task_type {tt!r}.")
        g_ids.add(tid)
        cid, rev = t.get("contract_id") or "", t.get("contract_revision") or ""
        if cid or rev:
            vids = k_ids.get((cid, rev))
            if vids is None:
                bad("DANGLING_REFERENCE", f"tasks.{tid}", f"Missing contract ({cid}, {rev}).")
            else:
                for ref in [*(t.get("refs") or []), *(t.get("uat_refs") or [])]:
                    if ref not in vids:
                        bad("DANGLING_REFERENCE", f"tasks.{tid}.refs", f"Unknown ID {ref!r}.")
        elif not (t.get("experiment_id") or t.get("bug_id") or t.get("refactor_id")):
            bad("DANGLING_REFERENCE", f"tasks.{tid}", f"{tid!r} needs contract or specialist binding.")
        deps = list(t.get("depends") or [])
        if tid in deps:
            bad("TASK_DEPENDENCY_CYCLE", f"tasks.{tid}.depends", f"{tid!r} self-depends.")
        tdeps[tid] = deps
    for tid, deps in tdeps.items():
        for d in deps:
            if d not in tdeps:
                bad("DANGLING_REFERENCE", f"tasks.{tid}.depends", f"Missing task {d!r}.")
    ving, ved = set(), set()
    def _cyc(n: str) -> bool:
        if n in ving:
            return True
        if n in ved:
            return False
        ving.add(n)
        if any(_cyc(d) for d in tdeps.get(n, []) if d in tdeps):
            return True
        ving.remove(n)
        ved.add(n)
        return False
    if (ct := next((tid for tid in tdeps if _cyc(tid)), None)):
        bad("TASK_DEPENDENCY_CYCLE", f"tasks.{ct}", f"Cycle involving {ct!r}.")

    seen_f: set[str] = set()
    for f in bundle_data.get("findings") or []:
        if not isinstance(f, dict):
            continue
        fid = str(f.get("finding_id", ""))
        if fid in seen_f:
            bad("DUPLICATE_ID", f"findings.{fid}", f"Duplicate {fid!r}.")
        seen_f.add(fid)
        g_ids.add(fid)
        _validate_finding_3d(f, f"findings.{fid}", viols)
        pver, cid, rev = f.get("product_version"), f.get("contract_id"), f.get("contract_revision")
        pvd = prods.get(pver) if isinstance(pver, str) else None
        if pver and pvd is None:
            bad("DANGLING_REFERENCE", f"findings.{fid}.product_version", f"Unknown {pver!r}.")
        if pvd and cid and rev and (cid != pvd.get("contract_id") or rev != pvd.get("contract_revision")):
            bad("WRONG_VERSION_REFERENCE", f"findings.{fid}.contract_revision", f"{fid!r} wrong contract {cid}@{rev}.")
        if cid and rev:
            vids = k_ids.get((cid, rev))
            if vids is None:
                bad("DANGLING_REFERENCE", f"findings.{fid}", f"Missing contract ({cid}, {rev}).")
            else:
                for ref in f.get("contract_refs") or []:
                    if ref not in vids:
                        bad("DANGLING_REFERENCE", f"findings.{fid}.contract_refs", f"Unknown {ref!r}.")

    for exp in bundle_data.get("experiments") or []:
        if isinstance(exp, dict) and isinstance(eid := exp.get("experiment_id"), str):
            if not EXP_RE.fullmatch(eid):
                bad("INVALID_ID", "experiments", f"Invalid {eid!r}.")
            g_ids.add(eid)
    for ta in bundle_data.get("test_assets") or []:
        if isinstance(ta, dict) and isinstance(tid := ta.get("test_id"), str):
            g_ids.add(tid)
            if ta.get("lifecycle_state") == "EXPERIMENTAL":
                if ta.get("reverse_imports"):
                    bad("EXPERIMENT_REVERSE_DEPENDENCY", f"test_assets.{tid}.reverse_imports", "Experiment imported by product.")
                if ta.get("ci_discovery") != "excluded":
                    bad("EXPERIMENT_NOT_EXCLUDED_FROM_CI", f"test_assets.{tid}.ci_discovery", "Must set ci_discovery='excluded'.")
    for rd in bundle_data.get("refactors") or []:
        if isinstance(rd, dict) and isinstance(rid := rd.get("refactor_id"), str):
            if not REFACTOR_RE.fullmatch(rid):
                bad("INVALID_ID", "refactors", f"Invalid {rid!r}.")
            g_ids.add(rid)

    ev_by: dict[str, dict[str, Any]] = {}
    for ev in bundle_data.get("evidence_records") or []:
        if not isinstance(ev, dict):
            continue
        eid = str(ev.get("evidence_id", ""))
        ev_by[eid] = ev
        for v in check_evidence(project_root, ev, verify_files=verify_digests)["violations"]:
            bad(v["code"], f"evidence_records.{eid}.{v['path']}", v["message"])
        vb = ev.get("version_binding") or {}
        pvr, cref = vb.get("product_version"), vb.get("contract_ref")
        if isinstance(pvr, dict) and isinstance(pvr.get("version_id"), str) and (pvd := prods.get(pvr["version_id"])) and isinstance(cref, dict):
            if (cref.get("contract_id"), cref.get("revision")) != (pvd.get("contract_id"), pvd.get("contract_revision")):
                bad("WRONG_VERSION_REFERENCE", f"evidence_records.{eid}.version_binding", f"Wrong contract for {pvr['version_id']!r}.")
        if isinstance(cref, dict):
            ck = (cref.get("contract_id"), cref.get("revision"))
            if ck not in ckeys:
                bad("DANGLING_REFERENCE", f"evidence_records.{eid}.contract_ref", f"Missing contract {ck}.")
            else:
                scope = k_ids[ck] | g_ids
                for tr in (ev.get("subject") or {}).get("target_refs") or []:
                    if tr not in scope:
                        bad("DANGLING_REFERENCE", f"evidence_records.{eid}.subject.target_refs", f"Unknown {tr!r}.")

    for rd in bundle_data.get("refactors") or []:
        if not isinstance(rd, dict):
            continue
        rid = str(rd.get("refactor_id", ""))
        for cid, rev in rd.get("affected_contracts") or []:
            if (cid, rev) not in ckeys:
                bad("DANGLING_REFERENCE", f"refactors.{rid}.affected_contracts", f"Missing contract ({cid}, {rev}).")
        did = rd.get("decision_id")
        if not isinstance(did, str) or did not in decs:
            bad("UNAUTHORIZED_REFACTOR", f"refactors.{rid}.decision_id", "REFACTOR_AUTHORIZATION required.")
        else:
            for v in verify_authorization(project_root, decs[did], required_kind="REFACTOR_AUTHORIZATION", object_id=rid,
                verify_digests=verify_digests)["violations"]:
                bad(v["code"], f"refactors.{rid}.{v['path']}", v["message"])
        if rd.get("outcome") == "REFACTOR_VERIFIED" and not _has_bound_refactor_evidence(ev_by, rd.get("evidence_ids"), rid, rd.get("product_version")):
            bad("INCOMPLETE_REFACTOR_EVIDENCE", f"refactors.{rid}.evidence_ids", "Incomplete refactor evidence.")
    return _result(viols, contracts_checked=len(ckeys), decisions_checked=len(decs), tasks_checked=len(tdeps), findings_checked=len(seen_f),
        evidence_checked=len(ev_by))


def _coerce_str_list(value: Any, field: str) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        raise ValueError(f"{field!r} must be a list of strings, not a bare string.")
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{field!r} must be a list of strings.")
    return [str(item).strip() for item in value if isinstance(item, str) and item.strip()]


def _coerce_bool_strict(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "1", "yes"}:
            return True
        if low in {"false", "0", "no", ""}:
            return False
        raise ValueError(f"Invalid boolean string: {value!r}")
    return bool(value)


_TASK_ID_SPLIT_RE = re.compile(r"^([A-Za-z_-]+?)(\d+)(.*)$")


def _task_sort_key(tid: str) -> tuple[str, int, str]:
    match = _TASK_ID_SPLIT_RE.match(tid)
    if match:
        return (match.group(1), int(match.group(2)), match.group(3))
    return (tid, 0, "")


def _canonical_findings_fingerprint(findings: Any) -> str:
    if not isinstance(findings, list) or not findings:
        return ""
    rows: list[dict[str, Any]] = []
    for item in findings:
        if not isinstance(item, dict):
            continue
        raw_sources = item.get("source_refs") or item.get("refs") or []
        sources = (
            sorted({s.strip() for s in raw_sources if isinstance(s, str) and s.strip()})
            if isinstance(raw_sources, list)
            else ([str(raw_sources).strip()] if isinstance(raw_sources, str) and raw_sources.strip() else [])
        )
        rows.append(
            {
                "gap_type": str(item.get("gap_type") or "").strip().lower(),
                "severity": str(item.get("severity") or "").strip().upper(),
                "source_refs": sources,
                "correction_target": str(item.get("correction_target") or "").strip(),
                "impact_scope": str(item.get("impact_scope") or "").strip(),
            }
        )
    if not rows:
        return ""
    unique = {json.dumps(row, sort_keys=True, ensure_ascii=True): row for row in rows}
    rows = [unique[key] for key in sorted(unique)]
    return "sha256:" + hashlib.sha256(
        json.dumps(rows, sort_keys=True, ensure_ascii=True).encode("utf-8")
    ).hexdigest()


_ASSIGNMENT_ALLOWED_TYPES: dict[str, frozenset[str]] = {
    "EXPERIMENT": frozenset({"RESEARCH", "DEMO"}),
    "BUG_FIX": frozenset({"BUGFIX", "RESEARCH"}),
    "REFACTOR": frozenset({"REFACTOR", "RESEARCH"}),
    "DELIVER": frozenset({"FEATURE", "BUGFIX", "RESEARCH", "DEMO", "REFACTOR"}),
    "REMEDIATION": frozenset({"FEATURE", "BUGFIX", "RESEARCH", "DEMO", "REFACTOR"}),
}
_FEASIBILITY_BLOCKING_CONCLUSIONS = frozenset(
    {
        "INFEASIBLE",
        "FALSIFIED",
        "INCONCLUSIVE",
        "UNRESOLVED",
        "CONDITIONALLY_FEASIBLE",
        "CONDITIONALLY_FEASIBLE_UNVERIFIED",
    }
)


def _stage05_source_info(
    project_root: Path,
    snapshot: TasksSnapshot | None,
    *,
    contract_path: str | None = None,
    uat_path: str | None = None,
    package_path: str | None = None,
    work_kind: str = "DELIVER",
) -> dict[str, Any]:
    ctx = snapshot.doc.get("context") if (snapshot is not None and isinstance(snapshot.doc, dict) and isinstance(snapshot.doc.get("context"),
        dict)) else {}
    ctx_kind = str(ctx.get("kind") or "").strip().lower()
    norm_work_kind = _norm_work_kind(work_kind)
    if norm_work_kind == "REFACTOR":
        source_kind = "refactor"
    elif ctx_kind == "experiment" or norm_work_kind == "EXPERIMENT":
        source_kind = "experiment"
    elif ctx_kind == "bug" or norm_work_kind == "BUG_FIX":
        source_kind = "bug"
    elif ctx_kind == "refactor" or norm_work_kind == "REFACTOR":
        source_kind = "refactor"
    else:
        source_kind = "contract"

    c_rel = (contract_path
        or "").strip() or (str(ctx.get("contract_path") or "").strip() if source_kind == "contract" else str(ctx.get("contract_path") or "").strip())
    u_rel = (uat_path or "").strip() or str(ctx.get("uat_path") or "").strip()
    p_rel = (package_path or "").strip()
    if not p_rel:
        if source_kind == "bug":
            p_rel = str(ctx.get("bug_package_path") or "").strip()
        elif source_kind == "refactor":
            p_rel = str(ctx.get("refactor_package_path") or "").strip()

    if source_kind == "refactor":
        c_rel = u_rel = ""
        if not p_rel and snapshot:
            p_rel = snapshot.rel_path.removesuffix("tasks.json") + "work-package.json"
    primary_rel = p_rel if (source_kind in {"bug", "refactor", "experiment"} and p_rel) else c_rel
    source_doc: dict[str, Any] | None = None
    source_digest = ""
    source_revision = ""
    source_id = ""
    if primary_rel:
        try:
            norm_p = validate_rel_path(primary_rel)
            fp = checked_regular_file(project_root, norm_p)
            raw = fp.read_bytes()
            source_digest = f"sha256:{hashlib.sha256(raw).hexdigest()}"
            if norm_p.lower().endswith(".json"):
                parsed = load_strict_json(fp)
                if isinstance(parsed, dict):
                    if source_kind == "bug":
                        parsed = _normalize_bug_source_doc(parsed)
                    source_doc = parsed
                    rev = parsed.get("revision") or parsed.get("product_version") or parsed.get("version") or ""
                    source_revision = str(rev).strip() if rev else ""
                    source_id = str(
                        parsed.get("contract_id")
                        or parsed.get("bug_id")
                        or parsed.get("experiment_id")
                        or parsed.get("package_id")
                        or ""
                    ).strip()
            primary_rel = norm_p
        except (OSError, ValueError, ContractIOError):
            source_doc = None

    contract_doc: dict[str, Any] | None = source_doc if (source_kind == "contract" or (primary_rel == c_rel and c_rel)) else None
    if contract_doc is None and c_rel:
        try:
            norm_c = validate_rel_path(c_rel)
            cfp = checked_regular_file(project_root, norm_c)
            parsed_c = load_strict_json(cfp)
            if isinstance(parsed_c, dict):
                contract_doc = parsed_c
                c_rel = norm_c
        except (OSError, ValueError, ContractIOError):
            contract_doc = None

    uat_doc: dict[str, Any] | None = None
    uat_digest = ""
    if not u_rel and isinstance(contract_doc, dict):
        u_cfg = contract_doc.get("uat")
        if isinstance(u_cfg, dict) and str(u_cfg.get("applicability") or "").upper() != "NOT_APPLICABLE":
            raw_up = u_cfg.get("path")
            if isinstance(raw_up, str) and raw_up.strip():
                u_rel = raw_up.strip()
    if u_rel and u_rel.lower().endswith(".json"):
        try:
            norm_u = validate_rel_path(u_rel)
            ufp = checked_regular_file(project_root, norm_u)
            uat_raw = ufp.read_bytes()
            uat_digest = f"sha256:{hashlib.sha256(uat_raw).hexdigest()}"
            parsed_u = load_strict_json(ufp)
            if isinstance(parsed_u, dict):
                uat_doc = parsed_u
                u_rel = norm_u
        except (OSError, ValueError, ContractIOError):
            uat_doc = None
            uat_digest = ""

    return {
        "source_kind": source_kind,
        "source_path": primary_rel,
        "source_digest": source_digest,
        "source_revision": source_revision,
        "source_id": source_id,
        "source_doc": source_doc,
        "contract_path": c_rel,
        "contract_doc": contract_doc,
        "uat_path": u_rel,
        "uat_doc": uat_doc,
        "uat_digest": uat_digest,
        "package_path": p_rel,
        "package_doc": source_doc if source_kind in {"bug", "refactor", "experiment"} else None,
        "context": ctx,
    }


def _stage05_auth_info(
    project_root: Path,
    *,
    authorization_ref: str | None = None,
    authorized_refs: list[str] | None = None,
    excluded_refs: list[str] | None = None,
) -> dict[str, Any]:
    auth_rel = (authorization_ref or "").strip()
    auth_digest = ""
    auth_rev = ""
    inc = list(_coerce_str_list(authorized_refs, "authorized_refs"))
    exc = list(_coerce_str_list(excluded_refs, "excluded_refs"))
    if auth_rel:
        try:
            norm_a = validate_rel_path(auth_rel)
            afp = checked_regular_file(project_root, norm_a)
            raw = afp.read_bytes()
            auth_digest = f"sha256:{hashlib.sha256(raw).hexdigest()}"
            doc = load_strict_json(afp)
            if isinstance(doc, dict):
                target = doc.get("target") or {}
                if isinstance(target, dict):
                    rev = target.get("contract_revision") or target.get("version") or ""
                    auth_rev = str(rev).strip() if rev else ""
                scope = doc.get("scope") or {}
                if isinstance(scope, dict):
                    if not inc or doc.get("decision_kind") == "REFACTOR_AUTHORIZATION":
                        inc = _coerce_str_list(scope.get("included"), "scope.included")
                    if not exc or doc.get("decision_kind") == "REFACTOR_AUTHORIZATION":
                        exc = _coerce_str_list(scope.get("excluded"), "scope.excluded")
            auth_rel = norm_a
        except (OSError, ValueError, ContractIOError):
            pass
    return {
        "authorization_ref": auth_rel,
        "authorization_digest": auth_digest,
        "authorized_revision": auth_rev,
        "authorized_refs": sorted(set(inc)),
        "excluded_refs": sorted(set(exc)),
    }


def _is_ref_id_token(ref: str) -> bool:
    return bool(
        re.match(
            r"^(?:FR|SC|US|UAT|OBL|F|EXP|REF|SCOPE|DOM|XDOM|COND|TGT)[-_0-9]",
            ref,
        )
        or ref.startswith("proto:")
    )


def _build_contract_id_sets(
    contract_doc: dict[str, Any] | None,
    uat_doc: dict[str, Any] | None,
    pkg_doc: dict[str, Any] | None,
) -> dict[str, Any]:
    frs: set[str] = set()
    scs: set[str] = set()
    stories: set[str] = set()
    anchors: set[str] = set()
    uats: set[str] = set()
    obligations: set[str] = set()
    findings: set[str] = set()
    refactors: set[str] = set()
    targets: set[str] = set()
    experiments: set[str] = set()
    cross_conds: set[str] = set()
    domains: set[str] = set()
    proto_to_frs: dict[str, set[str]] = {}
    sc_to_frs: dict[str, set[str]] = {}
    fr_to_stories: dict[str, set[str]] = {}
    uat_to_reqs: dict[str, set[str]] = {}
    uat_to_protos: dict[str, set[str]] = {}
    uat_pass_criteria: dict[str, list[str]] = {}
    uat_subjective: dict[str, list[str]] = {}
    story_to_frs: dict[str, set[str]] = {}
    obl_to_targets: dict[str, set[str]] = {}

    if isinstance(contract_doc, dict):
        for s in contract_doc.get("stories") or ():
            if isinstance(s, dict) and isinstance(s.get("story_id"), str):
                stories.add(s["story_id"])
        for r in contract_doc.get("requirements") or ():
            if isinstance(r, dict) and isinstance(r.get("req_id"), str):
                rid = r["req_id"]
                frs.add(rid)
                for sid in r.get("story_refs") or ():
                    if isinstance(sid, str):
                        fr_to_stories.setdefault(rid, set()).add(sid)
                        story_to_frs.setdefault(sid, set()).add(rid)
                for did in r.get("domain_ids") or ():
                    if isinstance(did, str) and did.strip():
                        domains.add(did.strip())
        for sc in contract_doc.get("success_criteria") or ():
            if isinstance(sc, dict) and isinstance(sc.get("sc_id"), str):
                scid = sc["sc_id"]
                scs.add(scid)
                sc_to_frs[scid] = {
                    x for x in (sc.get("requirement_refs") or ()) if isinstance(x, str)
                }
        for ob in contract_doc.get("delivery_obligations") or ():
            if isinstance(ob, dict) and isinstance(ob.get("obligation_id"), str):
                oid = ob["obligation_id"]
                obligations.add(oid)
                obl_to_targets[oid] = {
                    x for x in (ob.get("target_refs") or ()) if isinstance(x, str)
                }
                for did in ob.get("domain_ids") or ():
                    if isinstance(did, str) and did.strip():
                        domains.add(did.strip())
        for da in contract_doc.get("domain_assessments") or ():
            if isinstance(da, dict) and da.get("applicability") == "APPLICABLE" and isinstance(da.get("domain_id"), str):
                domains.add(da["domain_id"])
        for xc in contract_doc.get("cross_domain_conditions") or ():
            if isinstance(xc, dict) and isinstance(xc.get("condition_id"), str):
                cross_conds.add(xc["condition_id"])
        proto = contract_doc.get("prototype")
        if isinstance(proto, dict) and str(proto.get("applicability") or "").upper() == "REQUIRED":
            for a in proto.get("anchors") or ():
                if isinstance(a, dict) and isinstance(a.get("anchor"), str) and a["anchor"]:
                    anc = f"proto:{a['anchor']}"
                    anchors.add(anc)
                    proto_to_frs[anc] = {
                        x for x in (a.get("requirement_refs") or ()) if isinstance(x, str)
                    }
                elif isinstance(a, str) and a:
                    anc = f"proto:{a}"
                    anchors.add(anc)

    if isinstance(uat_doc, dict):
        for sc in uat_doc.get("scenarios") or ():
            if isinstance(sc, dict) and isinstance(sc.get("uat_id"), str):
                uid = sc["uat_id"]
                uats.add(uid)
                uat_to_reqs[uid] = {
                    x for x in (sc.get("requirement_refs") or ()) if isinstance(x, str)
                }
                uat_to_protos[uid] = {
                    f"proto:{x}" if not x.startswith("proto:") else x
                    for x in (sc.get("prototype_refs") or ())
                    if isinstance(x, str) and x.strip()
                }
                uat_pass_criteria[uid] = [
                    x.strip() for x in (sc.get("pass_criteria") or ()) if isinstance(x, str) and x.strip()
                ]
                uat_subjective[uid] = [
                    x.strip() for x in (sc.get("subjective_judgments") or ()) if isinstance(x, str) and x.strip()
                ]

    if isinstance(pkg_doc, dict):
        pkg_sc = pkg_doc.get("scope") if isinstance(pkg_doc.get("scope"), dict) else {}
        if isinstance(pkg_doc.get("experiment_id"), str) and pkg_doc["experiment_id"]:
            experiments.add(pkg_doc["experiment_id"])
        pkg_id = pkg_doc.get("package_id")
        if isinstance(pkg_id, str) and pkg_id.strip() and pkg_doc.get("artifact") == "refactor-package":
            refactors.add(pkg_id.strip())
            if isinstance(pkg_doc.get("targets"), dict):
                targets.update(pkg_doc["targets"])
        for ob in (*(pkg_doc.get("delivery_obligations") or ()), *(pkg_sc.get("delivery_obligations") or ())):
            if isinstance(ob, dict):
                oid = ob.get("obligation_id") or ob.get("id")
                if isinstance(oid, str) and oid.strip():
                    oid_s = oid.strip()
                    obligations.add(oid_s)
                    obl_to_targets.setdefault(oid_s, {x for x in (ob.get("target_refs") or ()) if isinstance(x, str)})
                    for did in ob.get("domain_ids") or ():
                        if isinstance(did, str) and did.strip():
                            domains.add(did.strip())
        for da in pkg_doc.get("domain_assessments") or ():
            if isinstance(da, dict) and da.get("applicability") == "APPLICABLE" and isinstance(da.get("domain_id"), str):
                domains.add(da["domain_id"])
        for xc in pkg_doc.get("cross_domain_conditions") or ():
            if isinstance(xc, dict) and isinstance(xc.get("condition_id"), str):
                cross_conds.add(xc["condition_id"])
        for f in (() if refactors else pkg_doc.get("findings") or ()):
            if isinstance(f, dict):
                fid = f.get("finding_id")
                disp = str(f.get("disposition") or "FIX").upper()
                nature = str(f.get("finding_nature") or "").upper()
                if isinstance(fid, str) and fid and disp == "FIX" and nature != "SPEC_CONFORMING":
                    findings.add(fid)
            elif isinstance(f, str) and f.strip():
                findings.add(f.strip())

    for refs in (() if refactors else obl_to_targets.values()):
        findings.update(ref for ref in refs if FINDING_RE.fullmatch(ref))
    scopes = {row["scope_id"]: set(row.get("target_refs", [])) | set(row.get("obligation_refs", []))
              for row in (contract_doc or {}).get("scope_items", [])}
    cross_targets = {row["condition_id"]: set(row.get("target_refs", []))
                     for row in (contract_doc or pkg_doc or {}).get("cross_domain_conditions", [])}
    all_known = (
        set(scopes) | targets | frs | scs | stories | anchors | uats | obligations | findings | refactors | experiments | cross_conds | domains
    )
    return {
        "scopes": scopes, "cross_targets": cross_targets,
        "frs": frs,
        "scs": scs,
        "stories": stories,
        "anchors": anchors,
        "uats": uats,
        "obligations": obligations,
        "findings": findings,
        "refactors": refactors, "targets": targets,
        "experiments": experiments,
        "cross_conds": cross_conds,
        "domains": domains,
        "all_known": all_known,
        "proto_to_frs": proto_to_frs,
        "sc_to_frs": sc_to_frs,
        "fr_to_stories": fr_to_stories,
        "story_to_frs": story_to_frs,
        "uat_to_reqs": uat_to_reqs,
        "uat_to_protos": uat_to_protos,
        "uat_pass_criteria": uat_pass_criteria,
        "uat_subjective": uat_subjective,
        "obl_to_targets": obl_to_targets,
    }


def _resolve_effective_authorized_closure(
    auth_refs: set[str],
    excl_refs: set[str],
    inv: dict[str, Any],
) -> tuple[set[str], set[str], bool]:
    is_all = "ALL" in auth_refs
    def expand(refs):
        pending = list(refs)
        expanded = set(refs)
        while pending:
            key = pending.pop()
            for ref in inv.get("scopes", {}).get(key, ()):
                if ref not in expanded:
                    expanded.add(ref)
                    pending.append(ref)
        return expanded

    auth_refs = expand(auth_refs)
    eff_excl = expand(excl_refs)
    for s_id in list(eff_excl):
        if s_id in inv["story_to_frs"]:
            eff_excl.update(inv["story_to_frs"][s_id])

    for key, refs in inv.get("cross_targets", {}).items():
        if refs and refs <= eff_excl:
            eff_excl.add(key)
    if is_all:
        if eff_excl:
            for anc, reqs in inv["proto_to_frs"].items():
                if reqs and reqs & eff_excl:
                    eff_excl.add(anc)
            for scid, reqs in inv["sc_to_frs"].items():
                if reqs and reqs & eff_excl:
                    eff_excl.add(scid)
            for uid, reqs in inv["uat_to_reqs"].items():
                if reqs and reqs & eff_excl:
                    eff_excl.add(uid)
            for oid, targets in inv["obl_to_targets"].items():
                target_frs = {t for t in targets if t in inv["frs"]}
                if target_frs and target_frs.issubset(eff_excl):
                    eff_excl.add(oid)
        eff_auth = set(inv["all_known"]) - eff_excl
        eff_auth.add("ALL")
        full_contract_scope = bool(inv["frs"]) and not (inv["frs"] & eff_excl)
        return eff_auth, eff_excl, full_contract_scope

    eff_auth = set(auth_refs) - eff_excl
    if eff_auth & inv.get("targets", set()):
        eff_auth.update(inv["refactors"] - eff_excl)
        for oid, refs in inv["obl_to_targets"].items():
            if oid not in eff_excl and refs & eff_auth:
                eff_auth.add(oid)
    for sid in list(eff_auth):
        if sid in inv["story_to_frs"]:
            for fid in inv["story_to_frs"][sid]:
                if fid not in eff_excl:
                    eff_auth.add(fid)

    for fid in list(eff_auth):
        if fid in inv["fr_to_stories"]:
            for sid in inv["fr_to_stories"][fid]:
                if sid not in eff_excl:
                    eff_auth.add(sid)

    auth_frs = {r for r in eff_auth if r in inv["frs"]}
    if auth_frs:
        for anc, reqs in inv["proto_to_frs"].items():
            if anc not in eff_excl and reqs and reqs.issubset(auth_frs):
                eff_auth.add(anc)
        for scid, reqs in inv["sc_to_frs"].items():
            if scid not in eff_excl and reqs and reqs.issubset(auth_frs):
                eff_auth.add(scid)
        for uid, reqs in inv["uat_to_reqs"].items():
            if uid in eff_excl:
                continue
            req_frs = {r for r in reqs if r in inv["frs"]}
            if req_frs and req_frs.issubset(auth_frs) and not (reqs & eff_excl):
                eff_auth.add(uid)
        for oid, targets in inv["obl_to_targets"].items():
            if oid in eff_excl:
                continue
            target_frs = {t for t in targets if t in inv["frs"]}
            if target_frs and target_frs.issubset(auth_frs) and not (targets & eff_excl):
                eff_auth.add(oid)

    for key, refs in inv.get("cross_targets", {}).items():
        if key not in eff_excl and refs & eff_auth:
            eff_auth.add(key)
    full_contract_scope = bool(inv["frs"]) and inv["frs"].issubset(eff_auth) and not (inv["frs"] & eff_excl)
    return eff_auth, eff_excl, full_contract_scope


def _validate_authorization_boundaries(
    snapshot: TasksSnapshot,
    *,
    auth_refs: set[str],
    excl_refs: set[str],
    inv: dict[str, Any],
    work_kind: str,
    violations: list[dict[str, str]],
) -> tuple[set[str], set[str], bool]:
    eff_auth, eff_excl, full_scope = _resolve_effective_authorized_closure(auth_refs, excl_refs, inv)
    eff_auth.update(inv.get("auxiliary", ()))
    if not auth_refs:
        return eff_auth, eff_excl, full_scope
    is_all = "ALL" in eff_auth
    rel = snapshot.rel_path

    for tid, task in sorted(snapshot.by_id.items()):
        t_refs = set(task["refs"])
        loc = task["loc"]
        if inv.get("targets"):
            t_refs.update(task.get("obligation_refs", []))
        if inv.get("targets") and (not set(task["refs"]) & eff_auth & inv["targets"] or t_refs - eff_auth):
            _v(violations, "CONTRACT_BINDING_MISMATCH", loc,
               f"Task {tid!r} needs an authorized target and only in-scope refs: {sorted(t_refs)}.")
        hit_excl = sorted(t_refs & eff_excl)
        non_excl_refs = t_refs - eff_excl
        has_auth_ref = bool(non_excl_refs) if is_all else bool(non_excl_refs & eff_auth)
        if hit_excl:
            if has_auth_ref:
                _v(violations, "UNAUTHORIZED_COMPOSITE_TASK", loc,
                    f"Task {tid!r} combines authorized reference(s) with explicitly excluded reference(s) {hit_excl!r}; explicit exclusions override inclusions.")
            continue
        if is_all:
            continue
        unauthorized: list[str] = []
        for ref in sorted(t_refs):
            if ref in eff_auth:
                continue
            if ref.startswith(("DOM-", "XDOM-", "COND-")) and (t_refs & eff_auth):
                continue
            if _is_ref_id_token(ref):
                unauthorized.append(ref)
        if unauthorized:
            if has_auth_ref:
                _v(violations, "UNAUTHORIZED_COMPOSITE_TASK", loc,
                    f"Task {tid!r} implements unauthorized reference(s) {unauthorized!r} alongside authorized scope {sorted(auth_refs)!r}.")

    for idx, row in enumerate(snapshot.doc.get("verification_coverage") or ()):
        if not isinstance(row, dict):
            continue
        rloc = f"{rel}:$.verification_coverage[{idx}]"
        src = str(row.get("source_id") or "").strip()
        if not src:
            continue
        if src in eff_excl:
            _v(violations, "EXCLUDED_VERIFICATION_SOURCE", f"{rloc}.source_id",
                f"Verification row {row.get('condition_id')!r} targets explicitly excluded source_id {src!r}.")
            continue
        if is_all:
            continue
        if src not in eff_auth and not src.startswith(("DOM-", "XDOM-", "COND-")):
            if _is_ref_id_token(src) or inv["all_known"]:
                _v(violations, "UNAUTHORIZED_VERIFICATION_SOURCE", f"{rloc}.source_id",
                    f"Verification row {row.get('condition_id')!r} targets unauthorized source_id {src!r} outside authorized scope {sorted(auth_refs)!r}.")

    return eff_auth, eff_excl, full_scope


def _validate_verification_coverage_rows(
    snapshot: TasksSnapshot,
    *,
    inv: dict[str, Any],
    require_rows: bool,
    violations: list[dict[str, str]],
) -> None:
    rel = snapshot.rel_path
    rows = snapshot.doc.get("verification_coverage") or []
    by_id = snapshot.by_id
    all_task_refs: set[str] = set()
    for t in by_id.values():
        all_task_refs.update(t["refs"])
    has_delivery_tasks = any(t["task_type"] != "RESEARCH" for t in by_id.values())
    objective_count = 0

    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        rloc = f"{rel}:$.verification_coverage[{idx}]"
        cid = str(row.get("condition_id") or "").strip()
        src = str(row.get("source_id") or "").strip()
        kind = str(row.get("kind") or "").strip().upper()
        layer = str(row.get("layer") or "").strip().upper()
        resp = row.get("responsible_task")

        src_valid = False
        if inv["all_known"]:
            if src in inv["all_known"] or src.startswith(("DOM-", "XDOM-", "COND-")):
                src_valid = True
        else:
            if src in all_task_refs or src.startswith(("DOM-", "XDOM-", "COND-")):
                src_valid = True
        if not src_valid:
            _v(violations, "INVALID_VERIFICATION_SOURCE", f"{rloc}.source_id", f"Verification row {cid!r} references unknown source_id {src!r}.")

        if kind == "HUMAN":
            is_obj_source = src.startswith(("FR-", "SC-", "proto:", "F-", "REF-", "OBL-", "DOM-", "XDOM-", "COND-"))
            if is_obj_source:
                _v(violations, "OBJECTIVE_MARKED_AS_HUMAN", f"{rloc}.kind",
                    f"Verification row {cid!r} marks objective source {src!r} as HUMAN; HUMAN is reserved strictly for subjective judgments.")
            elif src in inv["uat_subjective"] and not inv["uat_subjective"][src] and src in inv["uat_pass_criteria"]:
                _v(violations, "OBJECTIVE_MARKED_AS_HUMAN", f"{rloc}.kind",
                    f"Verification row {cid!r} marks {src!r} as HUMAN even though {src!r} declares no subjective judgments.")
        elif kind == "OBJECTIVE":
            objective_count += 1
            if layer not in {"UNIT", "INTEGRATION", "DELIVERABLE"}:
                _v(violations, "INVALID_VERIFICATION_LAYER", f"{rloc}.layer",
                    f"Objective verification row {cid!r} requires layer in UNIT/INTEGRATION/DELIVERABLE, got {layer!r}.")
            if layer == "INTEGRATION":
                row_deps = {d for d in (row.get("depends") or ()) if isinstance(d, str)}
                part_tasks = {d for d in (row.get("participating_tasks") or ()) if isinstance(d, str)}
                if not row_deps:
                    _v(violations, "INCOMPLETE_INTEGRATION_DEPENDS", f"{rloc}.depends",
                        f"INTEGRATION verification row {cid!r} must list participating task(s) in depends.")
                elif part_tasks and not part_tasks.issubset(row_deps):
                    missing_p = sorted(part_tasks - row_deps)
                    _v(violations, "INCOMPLETE_INTEGRATION_DEPENDS", f"{rloc}.participating_tasks",
                        f"INTEGRATION verification row {cid!r} depends is missing participating task(s) {missing_p!r}.")
                elif isinstance(resp, str) and resp in by_id and resp not in row_deps:
                    missing_resp_dep = any(
                        by_id[resp]["depends"] and d not in row_deps for d in by_id[resp]["depends"] if d in by_id and by_id[d]["task_type"] != "RESEARCH"
                    )
                    if missing_resp_dep:
                        _v(violations, "INCOMPLETE_INTEGRATION_DEPENDS", f"{rloc}.depends",
                            f"INTEGRATION verification row {cid!r} should include responsible task {resp!r} and its participating chain in depends.")

    if has_delivery_tasks:
        if rows and objective_count == 0:
            _v(violations, "OBJECTIVE_MARKED_AS_HUMAN", f"{rel}:$.verification_coverage",
                "Task graph contains delivery tasks but zero OBJECTIVE verification_coverage rows (only HUMAN rows).")
        elif require_rows and not rows:
            _v(violations, "MISSING_VERIFICATION_COVERAGE", f"{rel}:$.verification_coverage",
                "Authorized delivery tasks require non-empty OBJECTIVE verification_coverage rows.")


def _format_stage05_metric(passed: int, total: int, *, na_reason: str | None = None) -> dict[str, Any]:
    if total == 0:
        return {
            "covered": 0,
            "total": 0,
            "rate": None,
            "status": "N/A",
            "not_applicable_reason": na_reason or "Not applicable for current scope",
        }
    return {
        "covered": passed,
        "total": total,
        "rate": round(passed / total, 4),
        "status": "PASS" if passed == total else "FAIL",
        "not_applicable_reason": None,
    }


def _verify_satisfied_by_evidence(
    project_root: Path,
    snapshot: TasksSnapshot,
    live_src_rev: str,
    violations: list[dict[str, str]],
    *,
    contract_id: str | None = None, reused: set | None = None, reuse_records: dict | None = None,
    references: dict | None = None,
) -> tuple[set[str], set[str]]:
    rel = snapshot.rel_path
    verified: dict[str, dict] = {}
    identities: dict[str, dict] = {}
    target = None
    satisfied_ids: set[str] = set()
    satisfied_layers: set[str] = set()
    for idx, entry in enumerate(snapshot.doc.get("satisfied_by_evidence") or ()):
        if not isinstance(entry, dict):
            continue
        sid = str(entry.get("source_id") or "").strip()
        ev_refs = [e for e in (entry.get("evidence_refs") or ()) if isinstance(e, str) and e.strip()]
        crev = str(entry.get("contract_revision") or "").strip()
        if crev and live_src_rev and crev != live_src_rev:
            _v(violations, "STALE_SATISFIED_EVIDENCE", f"{rel}:$.satisfied_by_evidence[{idx}]",
                f"satisfied_by_evidence for {sid!r} targets stale revision {crev!r}, live is {live_src_rev!r}.")
            continue
        try:
            if not ev_refs or not entry.get("product_version") or not entry.get("environment"):
                raise ValueError("Reuse requires evidence, target build and environment.")
            binding = (entry["product_version"], entry["environment"])
            if target is not None and binding != target:
                raise ValueError("All reuse claims must target the same build and environment.")
            target = binding
            layers = set()
            for er in ev_refs:
                key = (er, entry.get("authorization_path"), entry.get("review_approval_path"))
                if key not in verified:
                    tools = evidence_tools()
                    ev = load_strict_json(checked_regular_file(project_root, er))
                    block = ev["verification"]
                    if identities.setdefault(ev["evidence_id"], ev) != ev:
                        raise ValueError(f"Conflicting evidence ID in {er!r}.")
                    request = {"cases": block["case_results"], "evidence_records": [er],
                               "environment": binding[1], "product_version": binding[0]}
                    if contract_id:
                        path = snapshot.doc["context"]["contract_path"]
                        current = load_strict_json(checked_regular_file(project_root, path))
                        if (current["contract_id"], current["revision"]) != (contract_id, live_src_rev):
                            raise ValueError("Wrong target contract or revision.")
                        request["contract_path"] = path
                        if previous := block.get("acceptance"):
                            for field in ("authorization_path", "review_approval_path"):
                                request[field] = entry.get(field, previous[field])
                    decision = assess_evidence(tools.ProjectInputs(project_root), request)
                    verified[key] = ev, decision
                ev, decision = verified[key]
                selected = set(entry.get("test_ids", decision["reusable"]))
                if not selected <= set(decision["reusable"]):
                    raise ValueError(f"Unusable tests for {er!r}: {sorted(selected - set(decision['reusable']))}.")
                matching = set()
                for row in ev["verification"]["case_results"]:
                    if row["test_id"] not in selected:
                        continue
                    for ref in row["condition_refs"]:
                        if ref.split("/", 1)[0] != sid:
                            continue
                        layer = row["layer"]
                        matching.add(layer)
                        if layer not in entry.get("verification_layers", []):
                            continue
                        if reused is not None:
                            reused.add((ref, layer))
                        if references is not None:
                            references[(ev["evidence_id"], ref, layer)] = ev
                if not matching:
                    raise ValueError(f"No applicable case for {sid!r} in {er!r}.")
                if reuse_records is not None:
                    reuse_records[er] = ev
                layers.update(matching)
            if not set(entry.get("verification_layers") or ()) <= layers:
                raise ValueError(f"Evidence does not prove all claimed layers for {sid!r}.")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            _v(violations, "STALE_SATISFIED_EVIDENCE", f"{rel}:$.satisfied_by_evidence[{idx}]", str(exc))
            continue
        if sid:
            satisfied_ids.add(sid)
        for ly in entry.get("verification_layers") or ():
            if isinstance(ly, str):
                ly_u = ly.strip().upper()
                if ly_u in {"UNIT", "INTEGRATION", "DELIVERABLE"}:
                    satisfied_layers.add(ly_u)
    return satisfied_ids, satisfied_layers


def _validate_zero_tasks_exemption(
    snapshot: TasksSnapshot,
    source_info: dict[str, Any],
    *,
    eff_auth: set[str],
    eff_excl: set[str],
    inv: dict[str, Any],
    satisfied_ids: set[str],
    violations: list[dict[str, str]],
) -> str:
    rel = snapshot.rel_path
    zero_reason = snapshot.doc.get("zero_tasks_reason") or {}
    cat = str(zero_reason.get("category") or "")
    is_all = "ALL" in eff_auth

    def _in_auth(item_id: str) -> bool:
        if item_id in eff_excl:
            return False
        return is_all or (item_id in eff_auth)

    req_frs = sorted(fid for fid in inv["frs"] if _in_auth(fid))
    req_scs = sorted(scid for scid in inv["scs"] if _in_auth(scid))
    req_anchors = sorted(anc for anc in inv["anchors"] if _in_auth(anc))
    req_uats = sorted(uid for uid in inv["uats"] if _in_auth(uid))
    req_findings = sorted(fid for fid in inv["findings"] if _in_auth(fid)) if source_info["source_kind"] == "bug" else []
    required_items = req_frs + req_scs + req_anchors + req_uats + req_findings

    contract_doc = source_info.get("contract_doc")
    active_eng_obligations: list[str] = []
    has_eng_req_types = False
    if isinstance(contract_doc, dict):
        for ob in contract_doc.get("delivery_obligations") or ():
            if not isinstance(ob, dict):
                continue
            ob_kind = str(ob.get("kind") or "").strip().upper()
            ob_status = str(ob.get("status") or "").strip().upper()
            if ob_kind not in {"FEATURE", "BUGFIX", "REFACTOR", "DEMO"} or ob_status == "EXCLUDED":
                continue
            ob_targets = {str(t).strip() for t in (ob.get("target_refs") or ()) if isinstance(t, str) and t.strip()}
            if is_all or not ob_targets or any(_in_auth(t) for t in ob_targets):
                active_eng_obligations.append(str(ob.get("obligation_id") or ob_kind))
        req_types = {
            str(rt).strip().upper()
            for rt in (contract_doc.get("requirement_types") or ())
            if isinstance(rt, str)
        }
        has_eng_req_types = bool(req_types & {"FEATURE", "BUGFIX", "REFACTOR", "DEMO", "PROTOTYPE"})

    if cat == "ALREADY_SATISFIED_BY_EVIDENCE":
        if not required_items and not satisfied_ids:
            _v(violations, "MISSING_PLANNED_COVERAGE", f"{rel}:$.zero_tasks_reason",
                "ALREADY_SATISFIED_BY_EVIDENCE requires at least one verified satisfied_by_evidence entry.")
        for sid in required_items:
            if sid not in satisfied_ids:
                _v(violations, "MISSING_PLANNED_COVERAGE", f"{rel}:$.zero_tasks_reason",
                    f"Zero-task plan claims ALREADY_SATISFIED_BY_EVIDENCE but {sid!r} lacks verified satisfied_by_evidence.")
    else:
        eng_reasons: list[str] = []
        if required_items:
            eng_reasons.append(f"authorized items {required_items!r}")
        if active_eng_obligations:
            eng_reasons.append(f"engineering obligations {active_eng_obligations!r}")
        if has_eng_req_types and not eng_reasons:
            eng_reasons.append("contract declares engineering requirement_types")
        if eng_reasons:
            _v(violations, "INVALID_ZERO_TASKS_EXEMPTION", f"{rel}:$.zero_tasks_reason",
                f"Zero-task exemption {cat!r} is invalid because the authorized source contains {', '.join(eng_reasons)}. Plan tasks or provide ALREADY_SATISFIED_BY_EVIDENCE.")
    return cat


def _validate_authorized_plan_coverage(
    project_root: Path,
    snapshot: TasksSnapshot,
    source_info: dict[str, Any],
    auth_info: dict[str, Any],
    *,
    eff_auth: set[str],
    eff_excl: set[str],
    inv: dict[str, Any],
    work_kind: str,
    qa_independent_domains: set[str],
    violations: list[dict[str, str]],
) -> dict[str, Any]:
    dc = _import_data_contracts()
    ctx = source_info["context"]
    contract_doc = source_info["contract_doc"]
    pkg_doc = source_info["package_doc"]
    source_kind = source_info["source_kind"]
    rel = snapshot.rel_path

    if isinstance(contract_doc, dict):
        live_rev = str(contract_doc.get("revision") or "").strip()
        live_cid = str(contract_doc.get("contract_id") or "").strip()
        ctx_rev = str(ctx.get("contract_revision") or "").strip()
        ctx_cid = str(ctx.get("contract_id") or "").strip()
        auth_rev = auth_info.get("authorized_revision") or ""
        if ctx_cid and live_cid and ctx_cid != live_cid:
            _v(violations, "CONTRACT_BINDING_MISMATCH", f"{rel}:$.context.contract_id",
                f"tasks.json context.contract_id {ctx_cid!r} does not match contract {live_cid!r}.")
        if ctx_rev and live_rev and ctx_rev != live_rev:
            _v(violations, "CONTRACT_VERSION_MISMATCH", f"{rel}:$.context.contract_revision",
                f"tasks.json targets contract revision {ctx_rev!r}, but live approved contract is {live_rev!r}.")
        if ctx_rev and auth_rev and ctx_rev != auth_rev:
            _v(violations, "CONTRACT_VERSION_MISMATCH", f"{rel}:$.context.contract_revision",
                f"tasks.json targets contract revision {ctx_rev!r}, but authorization covers {auth_rev!r}.")
    if isinstance(pkg_doc, dict):
        live_prev = str(pkg_doc.get("revision") or pkg_doc.get("product_version") or "").strip()
        ctx_prev = str(ctx.get("refactor_revision") or "").strip()
        if source_kind == "refactor" and (ctx.get("kind") != "refactor"
                or ctx.get("refactor_package_path", source_info["source_path"]) != source_info["source_path"]
                or ctx.get("refactor_id") != pkg_doc.get("package_id")
                or snapshot.rel_path != source_info["source_path"].removesuffix("work-package.json") + "tasks.json"):
            _v(violations, "CONTRACT_BINDING_MISMATCH", rel, "Use the reviewed package directory and ID.")
        if source_kind == "refactor" and ctx_prev != live_prev:
            _v(violations, "CONTRACT_VERSION_MISMATCH", f"{rel}:$.context.refactor_revision",
                f"tasks.json targets refactor revision {ctx_prev!r}, but package is {live_prev!r}.")

    live_src_rev = source_info.get("source_revision") or ""
    reused = set()
    reuse_records = {}
    satisfied_ids, satisfied_layers = _verify_satisfied_by_evidence(
        project_root, snapshot, live_src_rev, violations, reused=reused, reuse_records=reuse_records,
        contract_id=(contract_doc or {}).get("contract_id")
    )

    for sid in satisfied_ids:
        if sid in eff_excl or (eff_auth and sid not in eff_auth and not sid.startswith(("DOM-", "XDOM-", "COND-"))):
            _v(violations, "UNAUTHORIZED_VERIFICATION_SOURCE", f"{rel}:$.satisfied_by_evidence", f"Unauthorized evidence claim {sid!r}.")
    delivery_tasks = [t for t in snapshot.by_id.values() if t["task_type"] != "RESEARCH"]
    covered_task_refs: set[str] = set(satisfied_ids)
    covered_domains_in_tasks: set[str] = set()
    covered_rules_in_tasks: set[str] = set()
    for t in delivery_tasks:
        covered_task_refs.update(t["refs"])
        covered_task_refs.update(t.get("obligation_refs") or ())
        covered_domains_in_tasks.update(t.get("domain_ids") or ())
        covered_rules_in_tasks.update(t.get("rule_ids") or ())

    ver_rows = [r for r in (snapshot.doc.get("verification_coverage") or ()) if isinstance(r, dict)]
    obj_rows = [r for r in ver_rows if str(r.get("kind") or "").upper() == "OBJECTIVE"]
    obj_sources = {str(r.get("source_id") or "").strip() for r in obj_rows}
    covered_rules_in_ver: set[str] = set()
    for r in obj_rows:
        covered_rules_in_ver.update(r.get("rule_ids") or ())
        sid = str(r.get("source_id") or "").strip()
        if sid.startswith(("DOM-", "XDOM-")):
            covered_rules_in_ver.add(sid)
    all_covered_rules = covered_rules_in_tasks | covered_rules_in_ver | satisfied_ids
    layers_present = {str(r.get("layer") or "").upper() for r in obj_rows} | satisfied_layers

    is_all = "ALL" in eff_auth
    def _in_auth(item_id: str) -> bool:
        if item_id in eff_excl:
            return False
        return is_all or (item_id in eff_auth)

    zero_reason = snapshot.doc.get("zero_tasks_reason")
    zero_reason_cat = (
        str(zero_reason.get("category") or "")
        if (not snapshot.tasks and isinstance(zero_reason, dict))
        else None
    )
    if source_kind == "refactor" and zero_reason_cat and zero_reason_cat != "ALREADY_SATISFIED_BY_EVIDENCE":
        _v(violations, "INVALID_ZERO_TASKS_EXEMPTION", rel, "Refactor targets require verified reuse.")
    if zero_reason_cat is not None and zero_reason_cat != "ALREADY_SATISFIED_BY_EVIDENCE":
        cat = _validate_zero_tasks_exemption(
            snapshot,
            source_info,
            eff_auth=eff_auth,
            eff_excl=eff_excl,
            inv=inv,
            satisfied_ids=satisfied_ids,
            violations=violations,
        )
        return {
            "domain_coverage_status": "N/A",
            "zero_tasks_reason": cat,
            "authorized_obligations": _format_stage05_metric(len(satisfied_ids), len(satisfied_ids), na_reason=cat),
            "requirements": _format_stage05_metric(0, 0, na_reason=cat),
            "success_criteria": _format_stage05_metric(0, 0, na_reason=cat),
            "prototype_anchors": _format_stage05_metric(0, 0, na_reason=cat),
            "uat_objective": _format_stage05_metric(0, 0, na_reason=cat),
            "verification_layers": _format_stage05_metric(0, 0, na_reason=cat),
            "cross_domain": _format_stage05_metric(0, 0, na_reason=cat),
            "domains": {},
        }

    req_frs = sorted(fid for fid in inv["frs"] if _in_auth(fid))
    miss_frs = [fid for fid in req_frs if fid not in covered_task_refs]
    for fid in miss_frs:
        _v(violations, "MISSING_PLANNED_COVERAGE", f"{rel}:$.tasks",
            f"Authorized requirement {fid!r} has no responsible delivery task (RESEARCH does not count) and no satisfied_by_evidence.")

    req_scs = sorted(scid for scid in inv["scs"] if _in_auth(scid))
    miss_scs = [scid for scid in req_scs if scid not in covered_task_refs]
    for scid in miss_scs:
        _v(violations, "MISSING_PLANNED_COVERAGE", f"{rel}:$.tasks", f"Authorized success criterion {scid!r} has no responsible delivery task.")

    req_anchors = sorted(anc for anc in inv["anchors"] if _in_auth(anc))
    ui_tasks = [t for t in delivery_tasks if t["task_type"] in {"FEATURE", "DEMO"}]
    ui_refs = {ref for t in ui_tasks for ref in t["refs"]} | satisfied_ids
    miss_anchors = [anc for anc in req_anchors if anc not in ui_refs]
    for anc in miss_anchors:
        _v(violations, "MISSING_PLANNED_COVERAGE", f"{rel}:$.tasks", f"Authorized prototype anchor {anc!r} has no responsible UI FEATURE/DEMO task.")

    req_uats = sorted(uid for uid in inv["uats"] if _in_auth(uid))
    if contract_doc and "comparison" in (contract_doc.get("prototype") or {}):
        _ui_matrix(contract_doc, source_info["uat_doc"], violations)
        linked = set()
        for uid in req_uats:
            refs = inv["uat_to_protos"].get(uid, set()).intersection(req_anchors)
            if not refs:
                continue
            linked.update(refs)
            owners = {t["task_id"] for t in ui_tasks if uid in t["refs"] and refs.issubset(t["refs"])}
            if uid not in satisfied_ids and not any(r.get("source_id") == uid and r.get("layer") == "DELIVERABLE"
                       and r.get("responsible_task") in owners and r.get("done_when") for r in obj_rows):
                _v(violations, "MISSING_UI_OWNER", rel, f"{uid} needs a DELIVERABLE criterion owned by a UI task with {sorted(refs)}.")
        if unlinked := sorted(set(req_anchors) - linked):
            _v(violations, "INVALID_UI_TRACE", rel, f"No authorized UI journey for {unlinked}.")
    miss_uats = []
    for uid in req_uats:
        if inv["uat_pass_criteria"].get(uid) and uid not in obj_sources and uid not in satisfied_ids:
            miss_uats.append(uid)
            _v(violations, "MISSING_VERIFICATION_COVERAGE", f"{rel}:$.verification_coverage",
                f"Authorized UAT {uid!r} has objective pass criteria without any OBJECTIVE verification_coverage row.")
        elif uid not in covered_task_refs:
            miss_uats.append(uid)
            _v(violations, "MISSING_PLANNED_COVERAGE", f"{rel}:$.tasks", f"Authorized UAT {uid!r} has no responsible delivery task.")

    req_findings = sorted(fid for fid in inv["findings"] if _in_auth(fid)) if source_kind == "bug" else []
    for fid in req_findings:
        if fid not in covered_task_refs:
            _v(violations, "MISSING_PLANNED_COVERAGE", f"{rel}:$.tasks", f"Authorized bug finding {fid!r} has no responsible BUGFIX task.")

    target_has_domain_fields = isinstance(contract_doc, dict) and any(
        k in contract_doc for k in ("domain_rules_version", "domain_assessments", "cross_domain_conditions", "scope_items")
    )
    is_legacy_contract = (
        source_kind == "contract"
        and isinstance(contract_doc, dict)
        and str(contract_doc.get("lifecycle_state") or "").upper() == "APPROVED"
        and not target_has_domain_fields
        and not qa_independent_domains
    )

    domain_metrics: dict[str, Any] = {}
    xdom_passed = 0
    xdom_total = 0
    domain_coverage_status = "UNVERIFIED_LEGACY" if is_legacy_contract else "VERIFIED"

    coverage = {}
    if "conditions" in source_info:
        coverage = _conditions().assign(source_info["conditions"], snapshot.doc, reused)
        coverage["active_tasks"] = sorted(
            t["task_id"] for t in snapshot.tasks
            if not set(t["refs"]) & eff_excl and ("ALL" in eff_auth or set(t["refs"]) & eff_auth)
        )
        if source_kind == "refactor":
            _check_observations([r for r in coverage["conditions"] if r.get("reused")],
                                reuse_records.values(), source_info["source_path"], source_info["source_digest"], violations)
            coverage["authorization"] = auth_info["authorization_ref"]
            try:
                _import_common().resolve_work_package_context(
                    project_root, refactor_package=source_info["source_path"],
                    authorization_path=coverage["authorization"],
                )
                decision = load_strict_json(checked_regular_file(project_root, coverage["authorization"]))
                coverage["workspace"] = decision["target"]["workspace"]
            except (ValueError, OSError, KeyError, ContractIOError) as exc:
                _v(violations, "OUT_OF_AUTHORIZED_SCOPE", rel, str(exc))
            coverage["writable_paths"] = {
                t["task_id"]: sorted({path for ref in t["refs"] if ref in eff_auth & inv["targets"]
                                      for path in pkg_doc["targets"][ref]["paths"]}) for t in snapshot.tasks
            }
            coverage["excluded_paths"] = sorted(eff_excl)
        coverage["source_revision"] = live_src_rev
        coverage["contract_id"] = (contract_doc or {}).get("contract_id")
        reviewed = {source_info["source_path"]: source_info["source_digest"]}
        for rel, sha in [(source_info["uat_path"], source_info["uat_digest"]),
                         (auth_info["authorization_ref"], auth_info["authorization_digest"])]:
            if rel:
                reviewed[rel] = sha
        reviewed.update((source_info["source_doc"].get("content_digests") or {}))
        reviewed.update(source_info.get("policy_inputs", {}))
        coverage["affected_paths"] = source_info.get("affected_paths", [])
        coverage["interface_refs"] = source_info.get("interface_refs", [])
        coverage["owned_sources"] = _conditions().owned_snapshot(evidence_tools().ProjectInputs(project_root))
        try:
            coverage["review_context"] = review_context(project_root)
            for claim in snapshot.doc.get("satisfied_by_evidence", []):
                for rel in claim["evidence_refs"]:
                    reviewed[rel] = sha256_digest(checked_regular_file(project_root, rel))
        except (ValueError, OSError, KeyError) as exc:
            _v(violations, "MISSING_GOVERNING_SOURCE", "plan_review", str(exc))
        coverage["reviewed_inputs"] = reviewed
        coverage["rule_decisions"] = source_info["rule_decisions"]
        coverage["exemptions"] = [r for r in source_info["rule_decisions"] if r["status"] == "EXEMPT"]
        for key in coverage["missing"]:
            _v(violations, "MISSING_VERIFICATION_COVERAGE", rel, f"Missing responsible task or exact reuse for {key}.")
        for did in sorted(qa_independent_domains - inv["domains"]):
            _v(violations, "OMITTED_DOMAIN_DETECTED", rel, f"QA identified missing domain {did}.")
    elif not is_legacy_contract and (inv["domains"] or qa_independent_domains):
        try:
            catalog = dc.load_domain_rules_catalog(project_root)
        except Exception as exc:
            _v(violations, "DOMAIN_RULES_LOAD_ERROR", ".sdd/contracts/domain-rules.json", str(exc))
            catalog = None
        if isinstance(catalog, dict):
            dom_catalog = {d["domain_id"]: d for d in catalog.get("domains") or () if isinstance(d, dict)}
            author_domains = set(inv["domains"])
            full_fr_scope = bool(inv["frs"]) and inv["frs"].issubset(eff_auth) and not (inv["frs"] & eff_excl)
            if isinstance(contract_doc, dict) and not full_fr_scope and req_frs:
                scoped_fr_domains: set[str] = set()
                for req_entry in contract_doc.get("requirements") or ():
                    if isinstance(req_entry, dict) and req_entry.get("req_id") in req_frs:
                        for did in req_entry.get("domain_ids") or ():
                            if isinstance(did, str) and did.strip():
                                scoped_fr_domains.add(did.strip())
                if scoped_fr_domains:
                    author_domains = scoped_fr_domains
            omitted_domains = sorted(qa_independent_domains - author_domains) if isinstance(contract_doc, dict) else []
            for dom_id in omitted_domains:
                _v(violations, "OMITTED_DOMAIN_DETECTED", "domain_assessments",
                    f"Independent QA TASK_REVIEW identified applicable domain {dom_id!r} missing from approved contract.")
            union_domains = sorted(author_domains | qa_independent_domains)
            for dom_id in union_domains:
                d_def = dom_catalog.get(dom_id)
                if not d_def:
                    continue
                req_rules = [r["rule_id"] for r in (d_def.get("rules") or ()) if r.get("severity") == "REQUIRED"]
                if not req_rules:
                    domain_metrics[dom_id] = _format_stage05_metric(0, 0, na_reason="No REQUIRED rules in catalog")
                    continue
                passed_r = 0
                for rid in req_rules:
                    if rid in all_covered_rules:
                        passed_r += 1
                    else:
                        _v(violations, "MISSING_DOMAIN_RULE_PLAN", f"{rel}:$.tasks",
                            f"Required rule {rid!r} for applicable domain {dom_id!r} is not mapped to any task rule_ids or OBJECTIVE verification_coverage row.")
                domain_metrics[dom_id] = _format_stage05_metric(passed_r, len(req_rules))
                if passed_r < len(req_rules):
                    domain_coverage_status = "FAILED"

            union_set = set(union_domains)
            for xr in catalog.get("cross_domain_rules") or ():
                if xr.get("severity") != "REQUIRED":
                    continue
                xr_doms = set(xr.get("domain_ids") or ())
                if xr_doms and xr_doms.issubset(union_set):
                    xrid = xr["rule_id"]
                    xdom_total += 1
                    if xrid in all_covered_rules:
                        xdom_passed += 1
                    else:
                        _v(violations, "MISSING_CROSS_DOMAIN_RULE_PLAN", f"{rel}:$.verification_coverage",
                            f"Required cross-domain rule {xrid!r} ({xr['title']}) for {sorted(xr_doms)} is missing from tasks/verification_coverage.")
            if xdom_passed < xdom_total:
                domain_coverage_status = "FAILED"
    elif is_legacy_contract:
        domain_coverage_status = "UNVERIFIED_LEGACY"

    req_layers: set[str] = set()
    if isinstance(contract_doc, dict):
        for ob in contract_doc.get("delivery_obligations") or ():
            if isinstance(ob, dict):
                ob_targets = {t for t in (ob.get("target_refs") or ()) if isinstance(t, str)}
                ob_frs = {t for t in ob_targets if t in inv["frs"]}
                if not ob_frs or (ob_frs & set(req_frs)):
                    for ly in ob.get("verification_layers") or ():
                        if isinstance(ly, str) and ly.upper() in {"UNIT", "INTEGRATION", "DELIVERABLE"}:
                            req_layers.add(ly.upper())
    miss_layers = sorted(req_layers - layers_present)
    for ly in miss_layers:
        _v(violations, "MISSING_VERIFICATION_LAYER", f"{rel}:$.verification_coverage",
            f"Authorized delivery obligations require verification layer {ly!r}, but no OBJECTIVE {ly!r} row exists.")

    total_ob = len(req_frs) + len(req_findings)
    passed_ob = (len(req_frs) - len(miss_frs)) + (len(req_findings) - sum(1 for fid in req_findings if fid not in covered_task_refs))
    if source_kind == "refactor" and coverage:
        total_ob, passed_ob = coverage["denominator"], coverage["numerator"]
    if (
        zero_reason_cat == "ALREADY_SATISFIED_BY_EVIDENCE"
        and total_ob == 0
        and len(req_scs) == 0
        and len(req_anchors) == 0
        and len(req_uats) == 0
        and len(domain_metrics) == 0
        and xdom_total == 0
        and len(req_layers) == 0
        and not satisfied_ids
    ):
        _v(violations, "MISSING_PLANNED_COVERAGE", f"{rel}:$.zero_tasks_reason",
            "ALREADY_SATISFIED_BY_EVIDENCE requires at least one verified satisfied_by_evidence entry.")
    summary_out: dict[str, Any] = {
        **coverage,
        "domain_coverage_status": domain_coverage_status,
        "authorized_obligations": _format_stage05_metric(passed_ob, total_ob, na_reason="No FR/finding obligations in source"),
        "requirements": _format_stage05_metric(len(req_frs) - len(miss_frs), len(req_frs), na_reason="No authorized FRs"),
        "success_criteria": _format_stage05_metric(len(req_scs) - len(miss_scs), len(req_scs), na_reason="No authorized SCs"),
        "prototype_anchors": _format_stage05_metric(len(req_anchors) - len(miss_anchors), len(req_anchors),
            na_reason="No REQUIRED prototype anchors in scope"),
        "uat_objective": _format_stage05_metric(len(req_uats) - len(miss_uats), len(req_uats), na_reason="No authorized UAT scenarios"),
        "verification_layers": _format_stage05_metric(len(req_layers) - len(miss_layers), len(req_layers), na_reason="No required layers declared"),
        "cross_domain": _format_stage05_metric(xdom_passed, xdom_total, na_reason="No applicable cross-domain rules"),
        "domains": domain_metrics,
    }
    if zero_reason_cat is not None:
        summary_out["zero_tasks_reason"] = zero_reason_cat
    return summary_out


def _collect_affected_downstream_tasks(changed_ids: set[str], by_id: dict[str, dict[str, Any]]) -> list[str]:
    dependents: dict[str, list[str]] = {tid: [] for tid in by_id}
    for tid, task in by_id.items():
        for dep in task["depends"]:
            if dep in dependents:
                dependents[dep].append(tid)
    affected = set(changed_ids)
    stack = list(changed_ids)
    while stack:
        cur = stack.pop()
        for nxt in dependents.get(cur, ()):
            if nxt not in affected:
                affected.add(nxt)
                stack.append(nxt)
    return sorted(affected, key=_task_sort_key)


def _validate_plan_snapshot(
    project_root: Path,
    snapshot: TasksSnapshot,
    source_info: dict[str, Any],
    auth_info: dict[str, Any],
    *,
    expected_review_snapshot: Mapping[str, Any] | None,
    qa_review_result: Mapping[str, Any] | None,
    qa_review_evidence: list[str] | None,
    governance_fingerprint: str | None,
    violations: list[dict[str, str]],
) -> tuple[bool, list[str], list[str], set[str]]:
    dc = _import_data_contracts()
    live_planning_digest = dc.compute_tasks_planning_digest(snapshot.doc)
    live_task_digests = dc.compute_task_planning_digests(snapshot.doc)
    stale = False
    changed_tasks: list[str] = []
    affected_tasks: list[str] = []
    qa_indep_domains: set[str] = set()

    # Only legacy review requests carry a separate QA verdict.
    if qa_review_result is not None:
        if not isinstance(qa_review_result, Mapping) or not qa_review_result:
            _v(violations, "MISSING_QA_TASK_REVIEW", "qa_review_result", "Independent QA TASK_REVIEW result is required before Stage 06 dispatch.")
            return False, [], [], qa_indep_domains

        outcome = str(qa_review_result.get("outcome") or "").strip().upper()
        if outcome not in {"PASS", "ISSUES_FOUND"}:
            _v(violations, "QA_REVIEW_NOT_PASSED", "qa_review_result.outcome",
                f"Independent QA TASK_REVIEW must settle with PASS or non-blocking ISSUES_FOUND, got {outcome!r}.")

        for ev_rel in qa_review_evidence or ():
            try:
                raw_ev = checked_regular_file(project_root, validate_rel_path(ev_rel)).read_bytes()
                if not raw_ev.strip():
                    _v(violations, "EMPTY_QA_EVIDENCE", ev_rel, f"QA TASK_REVIEW evidence {ev_rel!r} is empty.")
            except (OSError, ContractIOError) as exc:
                _v(violations, "MISSING_QA_EVIDENCE", ev_rel, f"QA TASK_REVIEW evidence {ev_rel!r} unreadable: {exc}")

        raw_indep = qa_review_result.get("independent_domains")
        if isinstance(raw_indep, list):
            for entry in raw_indep:
                if isinstance(entry, str) and entry.strip():
                    qa_indep_domains.add(entry.strip())
                elif isinstance(entry, dict) and entry.get("applicability", "APPLICABLE") == "APPLICABLE":
                    did = entry.get("domain_id")
                    if isinstance(did, str) and did.strip():
                        qa_indep_domains.add(did.strip())

        findings = qa_review_result.get("findings")
        if isinstance(findings, list):
            for idx, item in enumerate(findings):
                if not isinstance(item, dict):
                    _v(violations, "QA_RESULT_CONTRADICTION", f"qa_review_result.findings[{idx}]", "QA finding entry must be an object declaring severity.")
                    continue
                sev = str(item.get("severity") or "").strip().upper()
                resolved = bool(item.get("resolved", False))
                blocking = bool(item.get("blocking", False))
                if sev not in {"CRITICAL", "HIGH", "MEDIUM", "LOW"}:
                    _v(violations, "QA_RESULT_CONTRADICTION", f"qa_review_result.findings[{idx}].severity",
                        f"Invalid QA finding severity {sev!r}; expected CRITICAL/HIGH/MEDIUM/LOW.")
                    continue
                if not resolved and (sev in {"CRITICAL", "HIGH"} or blocking):
                    _v(violations, "QA_RESULT_CONTRADICTION", f"qa_review_result.findings[{idx}]",
                        f"QA outcome {outcome!r} contradicts unresolved {sev} finding ({item.get('summary') or item.get('condition_id') or 'blocking issue'}).")
        crit_open = qa_review_result.get("critical_open_count")
        if isinstance(crit_open, int) and not isinstance(crit_open, bool) and crit_open > 0:
            _v(violations, "QA_RESULT_CONTRADICTION", "qa_review_result.critical_open_count",
                f"QA outcome {outcome!r} contradicts critical_open_count={crit_open}.")
        conflicts = qa_review_result.get("unresolved_conflicts")
        if isinstance(conflicts, list) and conflicts:
            _v(violations, "QA_RESULT_CONTRADICTION", "qa_review_result.unresolved_conflicts",
                f"QA outcome {outcome!r} contradicts unresolved_conflicts={conflicts!r}.")
        missing_req = qa_review_result.get("missing_required_conditions")
        if isinstance(missing_req, list) and missing_req:
            _v(violations, "QA_RESULT_CONTRADICTION", "qa_review_result.missing_required_conditions",
                f"QA outcome {outcome!r} contradicts missing_required_conditions={missing_req!r}.")

    if isinstance(expected_review_snapshot, Mapping) and expected_review_snapshot:
        exp_plan_digest = str(expected_review_snapshot.get("tasks_planning_digest") or "").strip()
        if exp_plan_digest and exp_plan_digest != live_planning_digest:
            stale = True
            prev_per_task = expected_review_snapshot.get("task_planning_digests")
            if isinstance(prev_per_task, Mapping):
                changed_set = {
                    tid
                    for tid in (set(prev_per_task.keys()) | set(live_task_digests.keys()))
                    if prev_per_task.get(tid) != live_task_digests.get(tid)
                }
                changed_tasks = sorted(changed_set, key=_task_sort_key)
                affected_tasks = _collect_affected_downstream_tasks(changed_set, snapshot.by_id)
            _v(violations, "STALE_QA_TASK_REVIEW", "tasks_planning_digest",
                f"tasks.json planning content changed during plan validation (reviewed {exp_plan_digest!r}, live {live_planning_digest!r}; changed={changed_tasks}, affected={affected_tasks}).")
        exp_src_digest = str(expected_review_snapshot.get("source_digest") or "").strip()
        live_src_digest = str(source_info.get("source_digest") or "").strip()
        if exp_src_digest and not live_src_digest:
            src_path = str(expected_review_snapshot.get("source_path") or source_info.get("source_path") or "source_digest")
            _v(violations, "MISSING_GOVERNING_SOURCE", src_path,
                f"Governing source {src_path!r} bound to planning snapshot ({exp_src_digest!r}) is missing or unreadable.")
        elif exp_src_digest and exp_src_digest != live_src_digest:
            stale = True
            _v(violations, "STALE_QA_TASK_REVIEW", "source_digest",
                f"Governing source digest drifted during plan validation (reviewed {exp_src_digest!r}, live {live_src_digest!r}).")
        exp_uat_digest = str(expected_review_snapshot.get("uat_digest") or "").strip()
        live_uat_digest = str(source_info.get("uat_digest") or "").strip()
        if exp_uat_digest and not live_uat_digest:
            uat_path = str(expected_review_snapshot.get("uat_path") or source_info.get("uat_path") or "uat_digest")
            _v(violations, "MISSING_GOVERNING_SOURCE", uat_path,
                f"UAT expectation file {uat_path!r} bound to planning snapshot ({exp_uat_digest!r}) is missing or unreadable.")
        elif exp_uat_digest and exp_uat_digest != live_uat_digest:
            stale = True
            _v(violations, "STALE_QA_TASK_REVIEW", "uat_digest",
                f"UAT expectation digest drifted during plan validation (reviewed {exp_uat_digest!r}, live {live_uat_digest!r}).")
        exp_auth_digest = str(expected_review_snapshot.get("authorization_digest") or "").strip()
        live_auth_digest = str(auth_info.get("authorization_digest") or "").strip()
        if exp_auth_digest and not live_auth_digest:
            auth_path = str(expected_review_snapshot.get("authorization_ref") or auth_info.get("authorization_ref") or "authorization_digest")
            _v(violations, "MISSING_AUTHORIZATION_RECORD", auth_path,
                f"Authorization record {auth_path!r} bound to planning snapshot ({exp_auth_digest!r}) is missing or unreadable.")
        elif exp_auth_digest and exp_auth_digest != live_auth_digest:
            stale = True
            _v(violations, "STALE_QA_TASK_REVIEW", "authorization_digest",
                f"Authorization digest drifted during plan validation (reviewed {exp_auth_digest!r}, live {live_auth_digest!r}).")
        exp_gov = str(expected_review_snapshot.get("governance_fingerprint") or "").strip()
        live_gov = (governance_fingerprint or "").strip()
        if exp_gov and live_gov and exp_gov != live_gov:
            stale = True
            _v(violations, "STALE_QA_TASK_REVIEW", "governance_fingerprint", "Governance baseline fingerprint drifted during plan validation.")

    expected_gov_fp = str((expected_review_snapshot or {}).get("governance_fingerprint") or governance_fingerprint or "").strip()
    if expected_gov_fp:
        live_gov_res = check_engineering_governance(project_root, expected=expected_gov_fp, require_ratified=True)
        if not live_gov_res["valid"]:
            _v(violations, "GOVERNANCE_DRIFT", ".sdd/governance.json",
                "Engineering governance baseline changed during Stage 05; reauthorize current scope.")

    if qa_review_result is None:
        return stale, changed_tasks, affected_tasks, qa_indep_domains
    cited_plan_digest = str(qa_review_result.get("reviewed_tasks_planning_digest") or "").strip()
    if cited_plan_digest and cited_plan_digest != live_planning_digest:
        stale = True
        _v(violations, "STALE_QA_TASK_REVIEW", "qa_review_result.reviewed_tasks_planning_digest",
            f"QA reviewed tasks planning digest {cited_plan_digest!r} != live {live_planning_digest!r}.")
    cited_rev = qa_review_result.get("reviewed_tasks_revision")
    if cited_rev is not None and isinstance(snapshot.doc.get("revision"), int):
        try:
            cited_rev_int = int(cited_rev)
        except (TypeError, ValueError):
            cited_rev_int = -1
        if cited_rev_int != snapshot.doc["revision"] and cited_plan_digest != live_planning_digest:
            stale = True
            _v(violations, "STALE_QA_TASK_REVIEW", "qa_review_result.reviewed_tasks_revision",
                f"QA reviewed tasks revision {cited_rev!r} does not match live revision {snapshot.doc['revision']!r}.")

    return stale, changed_tasks, affected_tasks, qa_indep_domains


def stage05_review_snapshot(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
) -> dict[str, Any]:
    """Capture an immutable pre-QA Stage 05 planning/source/auth/governance snapshot digest."""
    dc = _import_data_contracts()
    tasks_path = str(inputs.get("tasks_path") or "").strip()
    work_kind = str(inputs.get("work_kind") or "DELIVER").strip().upper()
    snapshot, load_violations = load_tasks_snapshot(project_root, tasks_path)
    if snapshot is None:
        return _result(load_violations, outcome="BLOCKED", tasks_path=tasks_path)

    source_info = _stage05_source_info(
        project_root,
        snapshot,
        contract_path=str(inputs.get("contract_path") or "").strip() or None,
        uat_path=str(inputs.get("uat_path") or "").strip() or None,
        package_path=str(inputs.get("package_path") or "").strip() or None,
        work_kind=work_kind,
    )
    auth_info = _stage05_auth_info(
        project_root,
        authorization_ref=str(inputs.get("authorization_ref") or "").strip() or None,
        authorized_refs=_coerce_str_list(inputs.get("authorized_refs"), "authorized_refs"),
        excluded_refs=_coerce_str_list(inputs.get("excluded_refs"), "excluded_refs"),
    )
    gov_fp = str(inputs.get("governance_fingerprint") or "").strip()
    if not gov_fp:
        gov_res = check_engineering_governance(project_root, require_ratified=True)
        if not gov_res["usable"]:
            return _result(list(gov_res["violations"]), outcome="BLOCKED", tasks_path=tasks_path)
        gov_fp = str(gov_res.get("fingerprint") or "")
    rules_ver = ""
    if isinstance(source_info["contract_doc"], dict) and isinstance(source_info["contract_doc"].get("domain_rules_version"), str):
        rules_ver = source_info["contract_doc"]["domain_rules_version"]
    elif isinstance(snapshot.doc.get("domain_rules_version"), str):
        rules_ver = snapshot.doc["domain_rules_version"]
    else:
        try:
            rules_ver = str(dc.load_domain_rules_catalog(project_root)["rules_version"])
        except Exception:
            rules_ver = ""

    expected = {}
    if inputs.get("acceptance_version") and source_info.get("source_doc"):
        issues = []
        try:
            conditions, decisions = _acceptance_inputs(project_root, source_info, auth_info, issues)
            expected = {"conditions": conditions, "rule_decisions": decisions, "details": issues}
        except (ValueError, OSError, KeyError, TypeError) as exc:
            expected = {"details": [_violation("MISSING_GOVERNING_SOURCE", "source", str(exc))]}
    plan_digest = dc.compute_tasks_planning_digest(snapshot.doc)
    task_digests = dc.compute_task_planning_digests(snapshot.doc)
    binding_material = {
        "tasks_path": snapshot.rel_path,
        "tasks_planning_digest": plan_digest,
        "source_path": source_info["source_path"],
        "source_digest": source_info["source_digest"],
        "source_revision": source_info["source_revision"],
        "uat_path": source_info["uat_path"],
        "uat_digest": source_info["uat_digest"],
        "authorization_ref": auth_info["authorization_ref"],
        "authorization_digest": auth_info["authorization_digest"],
        "authorized_refs": auth_info["authorized_refs"],
        "excluded_refs": auth_info["excluded_refs"],
        "governance_fingerprint": gov_fp,
        "rules_version": rules_ver,
    }
    binding_digest = "sha256:" + hashlib.sha256(
        json.dumps(binding_material, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return _result(
        [],
        outcome="SNAPSHOT_READY",
        tasks_path=snapshot.rel_path,
        tasks_revision=snapshot.doc.get("revision", 1),
        tasks_file_digest=snapshot.digest,
        tasks_planning_digest=plan_digest,
        task_ids=sorted(snapshot.by_id.keys(), key=_task_sort_key),
        task_planning_digests=task_digests,
        source_kind=source_info["source_kind"],
        source_path=source_info["source_path"],
        contract_path=source_info["contract_path"],
        package_path=source_info["package_path"],
        source_digest=source_info["source_digest"],
        source_revision=source_info["source_revision"],
        uat_path=source_info["uat_path"],
        uat_digest=source_info["uat_digest"],
        authorization_ref=auth_info["authorization_ref"],
        authorization_digest=auth_info["authorization_digest"],
        authorized_refs=auth_info["authorized_refs"],
        excluded_refs=auth_info["excluded_refs"],
        authorized_revision=auth_info["authorized_revision"],
        governance_fingerprint=gov_fp,
        rules_version=rules_ver,
        acceptance_version=inputs.get("acceptance_version"),
        expected_coverage=expected,
        review_binding_digest=binding_digest,
    )


def _evaluate_stage05_plan_gates(
    project_root: Path, snapshot: TasksSnapshot, *, work_kind: str,
    contract_path: str | None, uat_path: str | None, package_path: str | None,
    authorization_ref: str | None, authorized_refs: list[str] | None, excluded_refs: list[str] | None,
    expected_review_snapshot: Mapping[str, Any] | None, qa_review_result: Mapping[str, Any] | None,
    qa_review_evidence: list[str] | None, governance_fingerprint: str | None,
    check_snapshot: bool, require_rows: bool, run_coverage: bool, violations: list[dict[str, str]],
) -> tuple[dict[str, Any], set[str], set[str], bool, list[str], list[str], dict[str, Any]]:
    src_info = _stage05_source_info(project_root, snapshot, contract_path=contract_path, uat_path=uat_path, package_path=package_path, work_kind=work_kind)
    if (contract_path or package_path) and src_info["source_doc"] is None:
        ms = src_info["source_path"] or package_path or contract_path or ""
        _v(violations, "MISSING_GOVERNING_SOURCE", ms, f"Bound source {ms!r} missing or unreadable.")
    auth_info = _stage05_auth_info(project_root, authorization_ref=authorization_ref, authorized_refs=authorized_refs, excluded_refs=excluded_refs)
    if src_info["source_kind"] == "refactor" and (doc := src_info["source_doc"]):
        if errors := _import_data_contracts().refactor_errors(project_root, src_info["source_path"], doc):
            violations.extend(errors)
            _v(violations, "CONTRACT_BINDING_MISMATCH", snapshot.rel_path, "Invalid reviewed package.")
            return auth_info, set(), set(), False, [], [], {}
    inv = _build_contract_id_sets(src_info["contract_doc"], src_info["uat_doc"], src_info["package_doc"])
    stale, changed, affected, qa_doms = (False, [], [], set())
    if check_snapshot:
        stale, changed, affected, qa_doms = _validate_plan_snapshot(
            project_root, snapshot, src_info, auth_info,
            expected_review_snapshot=expected_review_snapshot, qa_review_result=qa_review_result,
            qa_review_evidence=qa_review_evidence, governance_fingerprint=governance_fingerprint, violations=violations,
        )
    if src_info["source_kind"] == "refactor" and (not src_info["source_doc"] or not auth_info["authorization_digest"]):
        _v(violations, "MISSING_AUTHORIZATION_RECORD", snapshot.rel_path, "Review and authorize the actual work package.")
    if ((expected_review_snapshot or {}).get("acceptance_version") or src_info["source_kind"] == "refactor") and src_info["source_doc"]:
        try:
            rows, decisions = _acceptance_inputs(project_root, src_info, auth_info, violations)
            expected = (expected_review_snapshot or {}).get("expected_coverage") or {}
            if check_snapshot and expected.get("conditions") and expected["conditions"] != rows:
                _v(violations, "STALE_QA_TASK_REVIEW", "expected_coverage", "Condition inputs changed during review.")
            src_info.update(conditions=rows, rule_decisions=decisions)
            auxiliary = {r["source_id"] for r in rows} - inv["all_known"]
            inv["all_known"].update(auxiliary)
            inv["auxiliary"] = auxiliary
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            _v(violations, "MISSING_GOVERNING_SOURCE", "source", f"Cannot resolve conditions: {exc}")
    eff_auth, eff_excl, _ = _validate_authorization_boundaries(
        snapshot, auth_refs=set(auth_info["authorized_refs"]), excl_refs=set(auth_info["excluded_refs"]), inv=inv, work_kind=work_kind, violations=violations,
    )
    _validate_verification_coverage_rows(snapshot, inv=inv, require_rows=require_rows and bool(src_info["contract_doc"] or src_info["package_doc"]), violations=violations)
    cov_sum = (_validate_authorized_plan_coverage(
        project_root, snapshot, src_info, auth_info, eff_auth=eff_auth, eff_excl=eff_excl,
        inv=inv, work_kind=work_kind, qa_independent_domains=qa_doms, violations=violations,
    ) if run_coverage else {})
    return auth_info, eff_auth, eff_excl, stale, changed, affected, cov_sum


def validate_stage05_review(project_root: Path, *, inputs: Mapping[str, Any], lint: bool = False) -> dict[str, Any]:
    """Deterministic Stage 05 admission gate verifying coverage, auth, versions, QA & freshness."""
    dc = _import_data_contracts()
    strict = _coerce_bool_strict(inputs.get("strict"), False)
    tasks_path = str(inputs.get("tasks_path") or "").strip()
    work_kind = str(inputs.get("work_kind") or "DELIVER").strip().upper()
    snapshot, load_violations = load_tasks_snapshot(project_root, tasks_path)
    if snapshot is None:
        return _result(load_violations if strict else [], outcome="BLOCKED", details=load_violations, tasks_path=tasks_path,
            changed_tasks=[], affected_tasks=[], gap_fingerprint="", tasks_planning_digest="")
    violations: list[dict[str, str]] = []
    if not (gc := _validate_tasks_snapshot(project_root, snapshot, mode="graph"))["valid"]:
        violations.extend(gc["violations"])
    exp_snap = inputs.get("expected_review_snapshot") if isinstance(inputs.get("expected_review_snapshot"), Mapping) else None
    if lint and (not exp_snap or not exp_snap.get("tasks_planning_digest") or not exp_snap.get("acceptance_version")):
        _v(violations, "MISSING_PLAN_SNAPSHOT", "expected_review_snapshot", "Bind the current task plan and coverage baseline.")
    _, _, _, stale, changed_tasks, affected_tasks, coverage_summary = _evaluate_stage05_plan_gates(
        project_root, snapshot, work_kind=work_kind,
        contract_path=str(inputs.get("contract_path") or "").strip() or None,
        uat_path=str(inputs.get("uat_path") or "").strip() or None,
        package_path=str(inputs.get("package_path") or "").strip() or None,
        authorization_ref=str(inputs.get("authorization_ref") or "").strip() or None,
        authorized_refs=_coerce_str_list(inputs.get("authorized_refs"), "authorized_refs"),
        excluded_refs=_coerce_str_list(inputs.get("excluded_refs"), "excluded_refs"),
        expected_review_snapshot=exp_snap,
        qa_review_result=None if lint else (inputs.get("qa_review_result") or {}),
        qa_review_evidence=_coerce_str_list(inputs.get("qa_review_evidence"), "qa_review_evidence") if inputs.get("qa_review_evidence") is not None else None,
        governance_fingerprint=str(inputs.get("governance_fingerprint") or "").strip() or None,
        check_snapshot=True, require_rows=True, run_coverage=True, violations=violations,
    )
    plan_digest = dc.compute_tasks_planning_digest(snapshot.doc)
    vcodes = {v["code"] for v in violations}
    gap_mat = sorted(f"{v['code']}:{v['path']}:{v['message']}" for v in violations)
    gap_fp = "sha256:" + hashlib.sha256(json.dumps(gap_mat, ensure_ascii=False).encode("utf-8")).hexdigest() if gap_mat else ""
    if not violations:
        outcome = "VALID"
    elif "OMITTED_DOMAIN_DETECTED" in vcodes or "GOVERNANCE_DRIFT" in vcodes:
        outcome = "UPSTREAM_REQUIRED"
    elif vcodes & {"MISSING_GOVERNING_SOURCE", "MISSING_AUTHORIZATION_RECORD"}:
        outcome = "BLOCKED"
    elif vcodes == {"STALE_QA_TASK_REVIEW"} or (stale and vcodes <= {"STALE_QA_TASK_REVIEW"}):
        outcome = "STALE_REVIEW"
    elif vcodes & {
        "MISSING_PLANNED_COVERAGE", "MISSING_VERIFICATION_COVERAGE", "MISSING_VERIFICATION_LAYER", "MISSING_DOMAIN_RULE_PLAN",
        "MISSING_CROSS_DOMAIN_RULE_PLAN", "INVALID_VERIFICATION_SOURCE", "INVALID_VERIFICATION_LAYER", "OBJECTIVE_MARKED_AS_HUMAN",
        "INCOMPLETE_INTEGRATION_DEPENDS", "CONTRACT_VERSION_MISMATCH", "CONTRACT_BINDING_MISMATCH", "OUT_OF_AUTHORIZED_SCOPE",
        "UNAUTHORIZED_COMPOSITE_TASK", "EXCLUDED_VERIFICATION_SOURCE", "UNAUTHORIZED_VERIFICATION_SOURCE", "STALE_SATISFIED_EVIDENCE",
        "INVALID_ZERO_TASKS_EXEMPTION", "QA_RESULT_CONTRADICTION", "DUPLICATE_TASK_GAP", "TASK_DEPENDENCY_CYCLE", "DANGLING_REFERENCE",
    }:
        outcome = "PLANNING_FIX_REQUIRED"
    else:
        outcome = "BLOCKED"
    return _result(violations if strict else [], outcome=outcome, details=violations, tasks_path=snapshot.rel_path, tasks_planning_digest=plan_digest,
        review_binding_digest=str((exp_snap or {}).get("review_binding_digest") or ""), changed_tasks=changed_tasks, affected_tasks=affected_tasks,
        gap_fingerprint=gap_fp, coverage_summary=coverage_summary)


_ASSIGNMENT_HARD_BLOCK_CODES = frozenset({
    "INVALID_VERIFICATION_SOURCE", "OBJECTIVE_MARKED_AS_HUMAN", "INVALID_VERIFICATION_LAYER",
    "EXCLUDED_VERIFICATION_SOURCE", "UNAUTHORIZED_VERIFICATION_SOURCE", "UNAUTHORIZED_COMPOSITE_TASK",
    "CONTRACT_VERSION_MISMATCH", "CONTRACT_BINDING_MISMATCH", "MISSING_GOVERNING_SOURCE",
    "MISSING_AUTHORIZATION_RECORD", "STALE_QA_TASK_REVIEW", "GOVERNANCE_DRIFT",
    "QA_RESULT_CONTRADICTION", "QA_REVIEW_NOT_PASSED", "MISSING_QA_TASK_REVIEW",
    "EMPTY_QA_EVIDENCE", "MISSING_QA_EVIDENCE", "MISSING_PLANNED_COVERAGE",
    "MISSING_VERIFICATION_COVERAGE", "MISSING_VERIFICATION_LAYER", "MISSING_DOMAIN_RULE_PLAN",
    "MISSING_CROSS_DOMAIN_RULE_PLAN", "OMITTED_DOMAIN_DETECTED", "STALE_SATISFIED_EVIDENCE",
    "INVALID_ZERO_TASKS_EXEMPTION",
})


def compute_task_assignment(
    project_root: Path,
    *,
    tasks_path: str,
    work_kind: str = "DELIVER",
    authorized_refs: list[str] | None = None,
    excluded_refs: list[str] | None = None,
    excluded_tasks: list[str] | None = None,
    research_conclusions: Mapping[str, str] | None = None,
    verified_research_conditions: Mapping[str, Any] | None = None,
    explore_dir: str | None = None,
    max_batch: int | None = None,
    contract_path: str | None = None,
    uat_path: str | None = None,
    package_path: str | None = None,
    authorization_ref: str | None = None,
    governance_fingerprint: str | None = None,
    expected_review_snapshot: Mapping[str, Any] | None = None,
    qa_review_result: Mapping[str, Any] | None = None,
    qa_review_evidence: list[str] | None = None,
    require_qa_review: bool = False,
    require_coverage_check: bool = False,
) -> dict[str, Any]:
    """Deterministically compute the next dependency-ordered task batch."""
    norm_wk = _norm_work_kind(work_kind)
    def _ret(viols: list[dict[str, str]], outcome: str, tp: str, **kw: Any) -> dict[str, Any]:
        return _result(viols, outcome=outcome, tasks_path=tp, work_kind=norm_wk, **kw)

    snapshot, load_v = load_tasks_snapshot(project_root, tasks_path)
    if snapshot is None:
        return _ret(load_v, "BLOCKED", tasks_path, assigned_tasks=[], excluded_tasks=[], exclusion_reasons=[])
    rel, by_id = snapshot.rel_path, snapshot.by_id
    if not (gc := _validate_tasks_snapshot(project_root, snapshot, mode="graph"))["valid"]:
        return _ret(list(gc["violations"]), "BLOCKED", rel, assigned_tasks=[], excluded_tasks=[], exclusion_reasons=[])
    if norm_wk not in _ASSIGNMENT_ALLOWED_TYPES:
        return _ret([_violation("UNKNOWN_WORK_KIND", rel, f"Unknown work_kind {work_kind!r}.")], "BLOCKED", rel, assigned_tasks=[], excluded_tasks=[],
            exclusion_reasons=[])

    gv: list[dict[str, str]] = []
    excl_task_set = set(_coerce_str_list(excluded_tasks, "excluded_tasks"))
    auth_info, eff_auth, eff_excl, _, _, _, _ = _evaluate_stage05_plan_gates(
        project_root, snapshot, work_kind=norm_wk,
        contract_path=(contract_path or "").strip() or None, uat_path=uat_path,
        package_path=(package_path or "").strip() or None, authorization_ref=authorization_ref,
        authorized_refs=authorized_refs, excluded_refs=excluded_refs,
        expected_review_snapshot=expected_review_snapshot, qa_review_result=(qa_review_result or {}) if require_qa_review else qa_review_result,
        qa_review_evidence=qa_review_evidence, governance_fingerprint=governance_fingerprint,
        check_snapshot=bool(require_qa_review or expected_review_snapshot or qa_review_result),
        require_rows=require_coverage_check,
        run_coverage=bool(require_coverage_check or snapshot.doc.get("satisfied_by_evidence") or (not snapshot.tasks and isinstance(snapshot.doc.get("zero_tasks_reason"), dict))),
        violations=gv,
    )
    auth_set, excl_set = set(auth_info["authorized_refs"]), set(auth_info["excluded_refs"])
    enforce_auth = "ALL" not in auth_set
    if blocking_v := [v for v in gv if norm_wk == "REFACTOR" or v["code"] in _ASSIGNMENT_HARD_BLOCK_CODES]:
        return _ret(blocking_v, "BLOCKED", rel, assigned_tasks=[], excluded_tasks=[], exclusion_reasons=[], authorized_refs=sorted(auth_set),
            excluded_refs=sorted(excl_set))

    auth_blocked: dict[str, str] = {}
    for v in gv:
        if v["code"] in {"UNAUTHORIZED_COMPOSITE_TASK", "OUT_OF_AUTHORIZED_SCOPE"} and "$.tasks[" in v["path"]:
            if m := re.search(r"Task '(T\d+)'", v["message"]):
                auth_blocked[m.group(1)] = v["code"]

    base_kw = dict(explore_dir=explore_dir or "", authorized_refs=sorted(auth_set), excluded_refs=sorted(excl_set))
    if not snapshot.tasks and isinstance(snapshot.doc.get("zero_tasks_reason"), dict):
        return _ret([], "ALREADY_SATISFIED", rel, zero_tasks_verified=True, zero_tasks_reason=snapshot.doc["zero_tasks_reason"], assigned_tasks=[],
            excluded_tasks=[], exclusion_reasons=[], assigned_task_types=[], required_guides=[], completed_tasks=[], remaining_unchecked_count=0, research_conclusions={}, **base_kw)

    in_deg = {tid: 0 for tid in by_id}
    deps_of: dict[str, list[str]] = {tid: [] for tid in by_id}
    for tid, t in by_id.items():
        for d in t["depends"]:
            if d in by_id:
                in_deg[tid] += 1
                deps_of[d].append(tid)
    ready = sorted((tid for tid, deg in in_deg.items() if deg == 0), key=_task_sort_key)
    topo: list[str] = []
    while ready:
        cur = ready.pop(0)
        topo.append(cur)
        for nxt in deps_of[cur]:
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                ready.append(nxt)
                ready.sort(key=_task_sort_key)

    completed = [tid for tid in topo if by_id[tid]["checked"]]
    unchecked = [tid for tid in topo if not by_id[tid]["checked"]]
    if not unchecked:
        return _ret([], "ALREADY_SATISFIED", rel, assigned_tasks=[], excluded_tasks=[], exclusion_reasons=[], assigned_task_types=[], required_guides=[],
            completed_tasks=completed, remaining_unchecked_count=0, research_conclusions={tid: by_id[tid]["research_conclusion"] for tid in by_id if by_id[tid]["task_type"] == "RESEARCH" and by_id[tid].get("research_conclusion")}, **base_kw)
    if not auth_set:
        return _ret([], "NO_ASSIGNABLE_TASKS", rel, assigned_tasks=[], excluded_tasks=list(unchecked),
            exclusion_reasons=[{"task_id": tid,
            "reason": "MISSING_AUTHORIZATION_SCOPE"} for tid in unchecked], assigned_task_types=[], required_guides=[], completed_tasks=completed, remaining_unchecked_count=len(unchecked), research_conclusions={}, explore_dir=explore_dir or "", authorized_refs=[], excluded_refs=sorted(excl_set))

    ext_conc = {str(k): str(v).strip().upper() for k, v in (research_conclusions or {}).items() if isinstance(k, str) and isinstance(v, str)}
    raw_vc = verified_research_conditions or {}
    eff_conc: dict[str, str] = {}
    conflict_res: set[str] = set()
    for tid, t in by_id.items():
        if t["task_type"] != "RESEARCH":
            continue
        pers, ext = str(t.get("research_conclusion") or "").strip().upper(), ext_conc.get(tid, "")
        if not t["checked"]:
            if pers:
                eff_conc[tid] = pers
        elif pers in _FEASIBILITY_BLOCKING_CONCLUSIONS and pers != "CONDITIONALLY_FEASIBLE":
            if ext == "FEASIBLE":
                conflict_res.add(tid)
            eff_conc[tid] = pers
        elif pers:
            eff_conc[tid] = ext if (ext and ext != pers and ext in _FEASIBILITY_BLOCKING_CONCLUSIONS) else pers
        elif ext:
            eff_conc[tid] = ext

    def _conds_ok(dep_id: str) -> bool:
        req_c = list(by_id[dep_id].get("required_conditions") or ())
        pmap = by_id[dep_id].get("verified_conditions") if isinstance(by_id[dep_id].get("verified_conditions"), dict) else {}
        ee = raw_vc.get(dep_id)
        if isinstance(ee, Mapping):
            merged = {**pmap, **{ck: _coerce_bool_strict(cv, False) for ck, cv in ee.items() if isinstance(ck, str)}}
            return all(merged.get(c) is True for c in req_c) if req_c else (bool(merged) and all(v is True for v in merged.values()))
        if isinstance(ee, (bool, str)):
            flag = _coerce_bool_strict(ee, False)
            return flag and (all(pmap.get(c) is True for c in req_c) if (req_c and pmap) else True)
        return all(pmap.get(c) is True for c in req_c) if req_c else False

    def _res_reason(dep_id: str) -> str | None:
        if not by_id[dep_id]["checked"]:
            return f"RESEARCH_PENDING:{dep_id}"
        if dep_id in conflict_res:
            return f"RESEARCH_CONCLUSION_CONFLICT:{dep_id}"
        dc_ = eff_conc.get(dep_id)
        if not dc_:
            return f"AWAITING_RESEARCH_CONCLUSION:{dep_id}"
        if dc_ == "CONDITIONALLY_FEASIBLE":
            return None if _conds_ok(dep_id) else f"RESEARCH_CONDITION_UNVERIFIED:{dep_id}"
        return f"RESEARCH_BLOCKED:{dep_id}:{dc_}" if (dc_ != "CONDITIONALLY_FEASIBLE_VERIFIED" and dc_ in _FEASIBILITY_BLOCKING_CONCLUSIONS) else None

    allowed_t = _ASSIGNMENT_ALLOWED_TYPES[norm_wk]
    assigned: list[str] = []
    assigned_set: set[str] = set()
    excl_reasons: list[dict[str, str]] = []
    excl_ids: set[str] = set()
    deferred: set[str] = set()
    for tid in unchecked:
        t = by_id[tid]
        ttype, refs, reason = t["task_type"], set(t["refs"]), None
        if tid in excl_task_set:
            reason = "EXPLICITLY_EXCLUDED"
        elif tid in auth_blocked:
            reason = auth_blocked[tid]
        elif ttype not in allowed_t:
            reason = f"DISALLOWED_TYPE_FOR_{norm_wk}"
        elif eff_excl and (refs & eff_excl):
            reason = "EXCLUDED_REF"
        elif enforce_auth and not (refs & eff_auth):
            reason = "OUT_OF_AUTHORIZED_SCOPE"
        else:
            for dep in t["depends"]:
                if dep not in by_id:
                    reason = "MISSING_PREREQUISITE"
                elif by_id[dep]["task_type"] == "RESEARCH" and ttype != "RESEARCH" and (rr := _res_reason(dep)):
                    reason = rr
                elif dep in deferred:
                    reason = "DEFERRED_BY_BATCH_PREREQUISITE"
                elif dep in excl_ids:
                    reason = "EXCLUDED_OR_UNAUTHORIZED_PREREQUISITE"
                elif not by_id[dep]["checked"] and dep not in assigned_set:
                    reason = "UNSATISFIED_PREREQUISITE"
                if reason:
                    break
            if reason is None and ttype != "RESEARCH":
                for rd in sorted(_collect_direct_research_prereqs(tid, by_id), key=_task_sort_key):
                    if reason := _res_reason(rd):
                        break
        if reason is not None:
            (deferred if reason == "DEFERRED_BY_BATCH_PREREQUISITE" else excl_ids).add(tid)
            excl_reasons.append({"task_id": tid, "reason": reason})
        elif max_batch is not None and max_batch >= 1 and len(assigned) >= max_batch:
            deferred.add(tid)
            excl_reasons.append({"task_id": tid, "reason": "DEFERRED_TO_NEXT_BATCH"})
        else:
            assigned.append(tid)
            assigned_set.add(tid)

    excl_list = [i["task_id"] for i in excl_reasons]
    if not assigned:
        return _ret([], "NO_ASSIGNABLE_TASKS", rel, assigned_tasks=[], excluded_tasks=excl_list, exclusion_reasons=excl_reasons, assigned_task_types=[],
            required_guides=[], completed_tasks=completed, remaining_unchecked_count=len(unchecked), research_conclusions=eff_conc, **base_kw)
    ac = _validate_tasks_snapshot(project_root, snapshot, mode="assignment", assigned_tasks=assigned, excluded_tasks=excl_list, work_kind=norm_wk,
        explore_dir=explore_dir or None, research_conclusions=eff_conc or None, authorized_refs=sorted(eff_auth) if enforce_auth else None, excluded_refs=sorted(eff_excl) if eff_excl else None)
    if not ac["valid"]:
        return _ret(list(ac["violations"]), "BLOCKED", rel, assigned_tasks=[], excluded_tasks=excl_list, exclusion_reasons=excl_reasons)
    atypes = sorted({by_id[tid]["task_type"] for tid in assigned})
    return _ret([], "TASKS_ASSIGNED", rel, assigned_tasks=assigned, excluded_tasks=excl_list, exclusion_reasons=excl_reasons, assigned_task_types=atypes,
        required_guides=[f".sdd/commands/implement/guides/{tt.lower()}.md" for tt in atypes], completed_tasks=completed, remaining_unchecked_count=len(unchecked), research_conclusions=eff_conc, **base_kw)


def verify_authorization_check(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
    run_id: str | None = None,
) -> dict[str, Any]:
    """Deterministic Stage 01/04/05 authorization and baseline check."""
    required_kind = str(inputs.get("required_kind") or "DELIVERY_AUTHORIZATION").strip()
    require_contract = _coerce_bool_strict(inputs.get("require_contract"), True)
    expected_gov = inputs.get("expected_governance_fingerprint")
    if isinstance(expected_gov, str) and expected_gov.strip():
        gov = check_engineering_governance(project_root, expected=expected_gov.strip(), require_ratified=True)
        if not gov["valid"]:
            return _result([], outcome="GOVERNANCE_DRIFT", details=gov["violations"],
                summary="Governance baseline drifted; re-verify authority before delivery.")
    elif required_kind in {"DELIVERY_AUTHORIZATION", "FIX_AUTHORIZATION", "REFACTOR_AUTHORIZATION"} and (
        (project_root / ".sdd").exists() or (project_root / GOVERNANCE_PATH).is_symlink()
    ):
        gov = check_engineering_governance(project_root, require_ratified=True)
        if not gov["usable"]:
            return _result([], outcome="GOVERNANCE_DRIFT", details=gov["violations"],
                summary="Governance is not ratified; ratify or repair governance before delivery.")

    contract_path = str(inputs.get("contract_path") or "").strip()
    review_path = str(inputs.get("review_approval_path") or "").strip()
    auth_path = str(inputs.get("authorization_path") or "").strip()
    requested_scope = tuple(_coerce_str_list(inputs.get("requested_scope"), "requested_scope"))

    contract_doc: dict[str, Any] | None = None
    if contract_path:
        try:
            contract_doc = load_strict_json(checked_regular_file(project_root, validate_rel_path(contract_path)))
        except (OSError, ValueError, ContractIOError) as exc:
            return _result([], outcome="NEEDS_SPEC", details=[_violation("MISSING_CONTRACT", contract_path, str(exc))],
                summary=f"Requirement contract {contract_path!r} is missing or unreadable.")
        vc = validate_contract(project_root, contract_doc, contract_path=contract_path)
        if not vc["valid"]:
            return _result([], outcome="NEEDS_SPEC", details=vc["violations"], summary=f"Requirement contract {contract_path!r} failed validation.")
        if contract_doc.get("lifecycle_state") != "APPROVED":
            return _result([], outcome="NEEDS_SPEC_REVIEW",
                details=[_violation("CONTRACT_NOT_APPROVED", contract_path,
                f"Contract state is {contract_doc.get('lifecycle_state')!r}, not APPROVED.")], summary=f"Requirement contract {contract_path!r} is not APPROVED.")

    prereqs: list[dict[str, Any]] = []
    if review_path and required_kind != "REVIEW_APPROVAL":
        try:
            review_doc = load_strict_json(checked_regular_file(project_root, validate_rel_path(review_path)))
        except (OSError, ValueError, ContractIOError) as exc:
            return _result([], outcome="NEEDS_SPEC_REVIEW", details=[_violation("MISSING_REVIEW_APPROVAL", review_path, str(exc))],
                summary=f"Review approval {review_path!r} is missing or unreadable.")
        rc = verify_authorization(project_root, review_doc, required_kind="REVIEW_APPROVAL")
        if not rc["valid"]:
            return _result([], outcome="NEEDS_SPEC_REVIEW", details=rc["violations"], summary="REVIEW_APPROVAL is invalid or stale.")
        prereqs.append(review_doc)

    if required_kind == "DELIVERY_AUTHORIZATION" and require_contract and not contract_path:
        return _result([], outcome="NEEDS_SPEC", details=[_violation("MISSING_CONTRACT", "contract_path",
            "Requirement contract path is required.")], summary="Requirement contract path is required.")
    if not auth_path:
        return _result([], outcome="NEEDS_AUTHORIZATION", contract_path=contract_path,
            summary=f"No {required_kind} record supplied; human authorization is required.")
    try:
        auth_doc = load_strict_json(checked_regular_file(project_root, validate_rel_path(auth_path)))
    except (OSError, ValueError, ContractIOError) as exc:
        return _result([], outcome="NEEDS_AUTHORIZATION", details=[_violation("MISSING_AUTHORIZATION", auth_path, str(exc))],
            summary=f"Authorization record {auth_path!r} is missing or unreadable.")

    target_obj = auth_doc.get("target") or {}
    if required_kind == "DELIVERY_AUTHORIZATION" and require_contract and not contract_path and isinstance(target_obj,
        dict) and target_obj.get("object_kind") == "requirement_contract":
        return _result([], outcome="NEEDS_SPEC",
            details=[_violation("MISSING_CONTRACT", auth_path,
            "DELIVERY_AUTHORIZATION targeting requirement_contract requires contract_path binding.")], summary="Requirement contract path is required.")

    ac = verify_authorization(
        project_root, auth_doc, required_kind=required_kind,
        contract_id=contract_doc.get("contract_id") if isinstance(contract_doc, dict) else None,
        contract_revision=contract_doc.get("revision") if isinstance(contract_doc, dict) else None,
        requested_scope=requested_scope, prerequisites=tuple(prereqs),
    )
    if not ac["valid"]:
        return _result([], outcome="NEEDS_AUTHORIZATION", details=ac["violations"],
            summary=f"{required_kind} failed verification; re-authorization is required.")

    scope_obj = auth_doc.get("scope") or {}
    return _result(
        [], outcome="AUTHORIZED", decision_id=auth_doc.get("decision_id"), authorization_ref=auth_path,
        scope={"object_id": target_obj.get("object_id") or "",
            "contract_revision": target_obj.get("contract_revision") or target_obj.get("version") or "v1", "included": list(scope_obj.get("included")
            or []), "excluded": list(scope_obj.get("excluded") or [])},
        included=list(scope_obj.get("included") or []), excluded=list(scope_obj.get("excluded") or []),
        summary=f"Verified {required_kind} ({auth_doc.get('decision_id')}).",
    )


def _verified_cycle_exit(root, inputs, expected, version):
    proof = inputs.get("verified_exit")
    if not isinstance(proof, dict) or not inputs.get("verification_request") or not inputs.get("run_id"):
        return False
    try:
        raw = checked_regular_file(root, proof["state_path"]).read_bytes()
        data = _import_data_contracts()
        if data.sha256_bytes(raw) != proof.get("state_digest"):
            return False
        state = data.load_strict_json_bytes(raw)
        return (state.get("run_id") == inputs["run_id"]
                and state.get("verification_request") == inputs["verification_request"]
                and (expected != "REFACTOR_VERIFIED" or state.get("acceptance", {}).get("plan_review"))
                and state["domain_result"]["outcome"] == expected
                and state["product_version"] == version
                and check_state(root, state, verify_files=True)["valid"])
    except (ValueError, KeyError, TypeError, OSError):
        return False


def evaluate_cycle_state(project_root: Path, *, inputs: Mapping[str, Any]) -> dict[str, Any]:
    """Deterministic workflow cycle transition & canonical progress fingerprint."""
    primary = str(inputs.get("primary_outcome") or "").strip()
    work_kind = str(inputs.get("work_kind") or "").strip().upper()
    eng_ran = _coerce_bool_strict(inputs.get("engineering_ran"), True)
    s6_ran = _coerce_bool_strict(inputs.get("stage06_ran"), True)
    s7_ran = _coerce_bool_strict(inputs.get("stage07_ran"), True)
    acc_ran = _coerce_bool_strict(inputs.get("accept_ran"), True)
    bug_ran = _coerce_bool_strict(inputs.get("bug_ran"), True)
    def d(k):
        return inputs.get(k) if isinstance(inputs.get(k), Mapping) else {}
    t_res, qa_res, im_res, cv_res = d("tasks_result"), d("qa_task_review_result"), d("implement_result"), d("converge_result")
    s5_data = d("stage05_review_data")
    tasks_out = str(inputs.get("tasks_outcome") or t_res.get("outcome") or "").strip() if eng_ran else ""
    qa_out = str(inputs.get("qa_task_review_outcome") or qa_res.get("outcome") or "").strip() if eng_ran else ""
    qa_ds = str(inputs.get("qa_task_review_defect_source") or qa_res.get("defect_source") or "").strip().upper() if eng_ran else ""
    s5_out = str(s5_data.get("outcome") or "").strip().upper() if eng_ran else ""
    plan_out = tasks_out if tasks_out in {"NEEDS_CLARIFICATION", "ALREADY_SATISFIED", "CONTRACT_CONFLICT",
        "SCOPE_EXPANSION_REQUIRED"} else (qa_out or (str(inputs.get("planning_outcome") or "").strip() if eng_ran else ""))
    assign_out = str(inputs.get("assignment_outcome") or "").strip() if eng_ran else ""
    raw_impl = str(inputs.get("implement_outcome") or im_res.get("outcome") or "").strip()
    impl_rid, res_impl, res_pid = str(inputs.get("implement_request_id") or "").strip(), str(inputs.get("resumed_implement_outcome")
        or "").strip(), str(inputs.get("resumed_implement_parent_request_id") or "").strip()
    use_res = bool(raw_impl in {"NEEDS_PREREQUISITES", "NEEDS_EVIDENCE"} and impl_rid and res_pid == impl_rid and res_impl)
    impl_out = (res_impl if use_res else raw_impl) if (eng_ran and s6_ran) else ""
    ver_out = str(inputs.get("verify_outcome") or "").strip() if (eng_ran and s7_ran) else ""
    conv_out = str(inputs.get("converge_outcome") or cv_res.get("outcome") or "").strip() if (eng_ran and s7_ran) else ""
    hand_out = str(inputs.get("handoff_outcome") or "").strip() if (eng_ran and s7_ran) else ""
    gap_fp = ""
    if eng_ran and s7_ran:
        findings = inputs.get("converge_findings") or cv_res.get("findings") or cv_res.get("remediation_items")
        gap_fp = _canonical_findings_fingerprint(findings) or str(
            inputs.get("converge_gap_fingerprint") or cv_res.get("gap_fingerprint") or ""
        ).strip()
    res_out, ref_out = str(inputs.get("research_outcome") or "").strip(), str(inputs.get("refactor_outcome") or "").strip()
    acc_prep = str(inputs.get("accept_prepare_outcome") or "").strip() if acc_ran else ""
    acc_pres = str(inputs.get("accept_present_outcome") or "").strip() if acc_ran else ""
    acc_fb = str(inputs.get("accept_feedback_outcome") or "").strip() if acc_ran else ""
    acc_so = str(inputs.get("accept_signoff_outcome") or "").strip() if acc_ran else ""
    prev_pv = str(inputs.get("previous_product_version") or "").strip()
    pver = prev_pv if (acc_ran and not eng_ran and prev_pv) else str(inputs.get("product_version") or "").strip()
    new_exit_p = str(inputs.get("new_version_exit_path") or "").strip() if (eng_ran and s7_ran) else ""
    rc, ct, ro = inputs.get("resumed_completed_tasks"), inputs.get("completed_tasks"), inputs.get("remaining_obligations")
    if ct is None and eng_ran and s6_ran:
        ct = im_res.get("completed_tasks")
    if ro is None:
        ro = cv_res.get("remaining_obligations") if eng_ran and s7_ran else im_res.get("remaining_obligations") if eng_ran and s6_ran else None
    comp_tasks = sorted(_coerce_str_list(rc if use_res and rc is not None else ct, "completed_tasks"), key=_task_sort_key)
    rem_ob = sorted(_coerce_str_list(ro, "remaining_obligations"))
    if primary == "REFACTOR" or work_kind == "REFACTOR":
        for result in (im_res, cv_res):
            rem_ob = sorted(set(rem_ob) | set(_coerce_str_list(result.get("remaining_obligations"), "remaining_obligations")))
    snap = None
    rem_cnt: int | None = None
    tasks_path = str(inputs.get("tasks_path") or "").strip()
    if tasks_path and tasks_out not in {"CONTRACT_CONFLICT", "SCOPE_EXPANSION_REQUIRED", "NEEDS_CLARIFICATION", "BLOCKED"}:
        snap, lv = load_tasks_snapshot(project_root, tasks_path)
        if snap is None:
            return _result(lv, outcome="BLOCKED", work_kind=work_kind, tasks_path=tasks_path, product_version=pver, completed_tasks=[],
                remaining_obligations=rem_ob, gap_fingerprint=gap_fp, progress_fingerprint="")
        gc = _validate_tasks_snapshot(project_root, snap, mode="graph")
        if not gc["valid"]:
            return _result(list(gc["violations"]), outcome="BLOCKED", work_kind=work_kind, tasks_path=snap.rel_path, product_version=pver,
                completed_tasks=[], remaining_obligations=rem_ob, gap_fingerprint=gap_fp, progress_fingerprint="")
        comp_tasks = sorted((t["task_id"] for t in snap.tasks if t["checked"]), key=_task_sort_key)
        rem_cnt = len(_remaining_tasks(snap, s5_data.get("coverage_summary") or {}))
    gov_ok = _coerce_bool_strict(inputs.get("governance_valid"), True)
    gov_viols: list[dict[str, str]] = []
    if exp_gov := str(inputs.get("expected_governance_fingerprint") or "").strip():
        gr = check_engineering_governance(project_root, expected=exp_gov, require_ratified=True)
        if not gr["valid"]:
            gov_ok, gov_viols = False, list(gr["violations"])
    if isinstance(s5_data.get("details"), list) and any(isinstance(i, Mapping) and i.get("code") == "GOVERNANCE_DRIFT" for i in s5_data["details"]):
        gov_ok = False
    gov_app = _coerce_bool_strict(inputs.get("governance_applied"), False) if eng_ran else False
    req_eng = _coerce_bool_strict(inputs.get("requires_engineering"), True)
    has_new_exit = _coerce_bool_strict(inputs.get("has_new_version_exit"), False) if (eng_ran and s7_ran) else False
    bug_out = str(inputs.get("bug_outcome") or "").strip() if bug_ran else ""
    bug_auth = str(inputs.get("bug_auth_outcome") or "").strip() if bug_ran else ""

    pc = "PHASE_COMPLETED" in {hand_out, impl_out, ver_out, conv_out}
    if not gov_ok:
        outcome = "GOVERNANCE_DRIFT"
    elif (
        plan_out in {"NEEDS_CLARIFICATION", "SPEC_ISSUES", "CONTRACT_CONFLICT", "SCOPE_EXPANSION_REQUIRED"}
        or (qa_out == "CRITICAL_ISSUES" and qa_ds in {"SPEC", "ARCHITECTURE"})
        or s5_out == "UPSTREAM_REQUIRED" or impl_out in {"NEEDS_DECISION", "SCOPE_EXCEEDED", "CONTRACT_CONFLICT"}
        or conv_out in {"CONTRACT_CONFLICT", "SCOPE_EXPANSION_REQUIRED"} or ver_out == "CONTRACT_CONFLICT" or res_out == "NEEDS_DECISION"
    ):
        outcome = "EXIT_TO_UPSTREAM"
    elif s5_out in {"PLANNING_FIX_REQUIRED", "STALE_REVIEW", "BLOCKED"} or hand_out == "BLOCKED":
        outcome = "BLOCKED"
    elif gov_app and not req_eng:
        outcome = "GOVERNANCE_APPLIED"
    elif assign_out == "NO_ASSIGNABLE_TASKS":
        outcome = "PARTIAL" if comp_tasks else "NO_ASSIGNABLE_TASKS"
    elif conv_out in {"REMEDIATION_SPEC_READY", "DEVIATIONS_FOUND", "REGRESSION_DETECTED",
        "TARGET_NOT_MET"} or (ver_out in {"DEVIATIONS_FOUND", "REGRESSION_DETECTED", "TARGET_NOT_MET"} and conv_out not in {"CONVERGED",
        "DELIVERABLE_READY", "REFACTOR_VERIFIED"}):
        outcome = "REMEDIATION_REQUIRED"
    elif primary == "ACCEPT":
        if acc_so == "ACCEPTED" or acc_fb == "SIGNED_OFF":
            outcome = "SIGNED_OFF"
        elif acc_fb == "PAUSED":
            outcome = "PAUSED"
        elif acc_fb == "NO_DEVIATIONS" or acc_pres == "ALL_COMPLETED":
            outcome = "READY_FOR_SIGNOFF"
        elif acc_prep == "NEEDS_CLARIFICATION" or (bug_out == "NEEDS_CLARIFICATION" and bug_auth not in {"FIX_AUTHORIZED", "AUTHORIZED"}):
            outcome = "NEEDS_CLARIFICATION"
        elif bug_out == "NO_FIX_REQUIRED":
            outcome = "NO_FIX_REQUIRED"
        elif bug_auth == "NO_FIX_AUTHORIZED":
            outcome = "PAUSED"
        elif conv_out in {"CONVERGED", "DELIVERABLE_READY"} or hand_out in {"VERIFIED", "READY_FOR_ACCEPTANCE"}:
            if rem_ob:
                outcome = "MORE_TASKS_REMAINING"
            else:
                vf = not prev_pv or (bool(pver) and pver != prev_pv)
                ex_ok = (bool(check_accept_entry_readiness(project_root,
                    inputs={"prepare": {"outcome": "CONTRACT_UAT", "product_version": pver},
                    "engineering_exit_path": new_exit_p})["valid"]) and vf) if new_exit_p else (has_new_exit and vf)
                outcome = "NEEDS_REACCEPTANCE" if (conv_out in {"CONVERGED", "DELIVERABLE_READY"} and ex_ok) else "REPAIR_VERIFIED_NEEDS_EXIT"
        elif pc:
            outcome = "MORE_TASKS_REMAINING" if rem_ob else "PHASE_COMPLETED"
        elif impl_out == "PARTIAL":
            outcome = "MORE_TASKS_REMAINING" if ((rem_cnt is not None and rem_cnt > 0) or rem_ob) else "PARTIAL"
        else:
            outcome = "PAUSED"
    elif work_kind == "EXPERIMENT" and res_out in {"FEASIBLE", "CONDITIONALLY_FEASIBLE", "INFEASIBLE", "INCONCLUSIVE"}:
        proof = d("experiment_exit")
        if eng_ran and inputs.get("acceptance_version") and (
                not s7_ran or s5_out != "VALID" or conv_out not in {"CONVERGED", "DELIVERABLE_READY"}
                or not inputs.get("verification_request") or not inputs.get("run_id")
                or proof.get("valid") is not True or proof.get("run_id") != inputs["run_id"]
                or proof.get("verification_request") != inputs["verification_request"]
                or not tasks_path or snap is None or proof.get("tasks_path") != tasks_path or proof.get("tasks_digest") != snap.digest):
            outcome = "BLOCKED"
        elif rem_ob or rem_cnt:
            outcome = "MORE_TASKS_REMAINING"
        else:
            outcome = res_out
    elif primary == "RESEARCH" and str(inputs.get("confirm_explore_choice") or "").strip() == "defer":
        outcome = "DEFERRED"
    elif (work_kind == "REFACTOR" or primary == "REFACTOR") and conv_out in {"CONVERGED", "REFACTOR_VERIFIED", "PHASE_COMPLETED"}:
        if pc:
            outcome = "MORE_TASKS_REMAINING" if rem_ob or rem_cnt else "PHASE_COMPLETED"
        elif hand_out != "REFACTOR_VERIFIED" or rem_ob or rem_cnt:
            outcome = "BLOCKED"
        elif "ALREADY_SATISFIED" in {ref_out, plan_out, assign_out}:
            outcome = "ALREADY_SATISFIED"
        else:
            outcome = "REFACTOR_VERIFIED"
    elif conv_out in {"CONVERGED", "DELIVERABLE_READY"}:
        if rem_ob:
            outcome = "MORE_TASKS_REMAINING"
        elif "ALREADY_SATISFIED" in {plan_out, assign_out}:
            outcome = "BLOCKED" if (primary in {"DELIVER", "SPECIFY", "BUG", "AUDIT"} and hand_out not in {"READY_FOR_ACCEPTANCE",
                "VERIFIED"}) else "ALREADY_SATISFIED"
        else:
            outcome = "VERIFIED" if hand_out == "VERIFIED" else ("READY_FOR_ACCEPTANCE" if (hand_out == "READY_FOR_ACCEPTANCE" or primary in {"DELIVER", "SPECIFY"}) else "CONVERGED")
    elif pc:
        outcome = "MORE_TASKS_REMAINING" if rem_ob or rem_cnt else "PHASE_COMPLETED"
    elif impl_out == "PARTIAL":
        outcome = "MORE_TASKS_REMAINING" if ((rem_cnt is not None and rem_cnt > 0) or rem_ob) else "PARTIAL"
    elif res_out in {"FEASIBLE", "CONDITIONALLY_FEASIBLE", "INFEASIBLE", "INCONCLUSIVE"}:
        outcome = res_out
    elif bug_out == "NO_FIX_REQUIRED":
        outcome = "NO_FIX_REQUIRED"
    elif bug_auth == "NO_FIX_AUTHORIZED":
        outcome = "PAUSED"
    else:
        outcome = "BLOCKED"

    if inputs.get("acceptance_version") and outcome in {
        "READY_FOR_ACCEPTANCE", "VERIFIED", "REFACTOR_VERIFIED", "ALREADY_SATISFIED", "CONVERGED", "NEEDS_REACCEPTANCE",
    }:
        expected = ("READY_FOR_ACCEPTANCE" if primary == "ACCEPT" else
                    "REFACTOR_VERIFIED" if primary == "REFACTOR" or work_kind == "REFACTOR" else
                    "VERIFIED" if primary == "BUG" or work_kind == "BUG_FIX" else "READY_FOR_ACCEPTANCE")
        if (rem_ob or rem_cnt or hand_out != expected or s5_out != "VALID"
                or not _verified_cycle_exit(project_root, inputs, expected, pver)):
            outcome = "BLOCKED"
    extra: dict[str, Any] = {}
    if gov_viols:
        extra["governance_violations"] = gov_viols
    if rem_cnt is not None:
        extra["remaining_unchecked_count"] = rem_cnt
    if outcome in {"EXIT_TO_UPSTREAM", "GOVERNANCE_DRIFT"}:
        cands = (
            ("sdd-planner", "tasks", t_res), ("sdd-qa", "qa-prereq-review", d("qa_prereq_review_result")),
            ("sdd-qa", "qa-task-review", qa_res), ("engine", "validate-task-review", s5_data),
            ("sdd-qa", "inventory-gaps", d("inventory_result")), ("sdd-implementer", "implement", im_res),
            ("sdd-qa", "converge", cv_res),
        )
        c_role = c_step = ""
        c_pay: Mapping[str, Any] = {}
        for cr, cs, cp in cands:
            if cp and (str(cp.get("outcome") or "").upper() in {"NEEDS_CLARIFICATION", "SPEC_ISSUES", "CONTRACT_CONFLICT", "SCOPE_EXPANSION_REQUIRED",
                "NEEDS_DECISION", "SCOPE_EXCEEDED", "UPSTREAM_REQUIRED", "CRITICAL_ISSUES"} or cp.get("question") or cp.get("questions")):
                c_role, c_step, c_pay = cr, cs, cp
                break
        if outcome == "GOVERNANCE_DRIFT" and not c_pay:
            c_role, c_step = "engine", "engineering_governance"
        qs = ([c_pay["question"].strip()] if isinstance(c_pay.get("question"), str) and c_pay["question"].strip() else [])
        for q in (c_pay.get("questions") if isinstance(c_pay.get("questions"), list) else ()):
            qt = q.strip() if isinstance(q, str) else (str(q.get("question") or q.get("summary") or "").strip() if isinstance(q, dict) else "")
            if qt and qt not in qs:
                qs.append(qt)
        aff = _coerce_str_list(c_pay.get("affected_scope"), "affected_scope")
        kf = _coerce_str_list(c_pay.get("known_facts"), "known_facts")
        di = str(c_pay.get("decision_impact") or "").strip()
        ds = str(c_pay.get("defect_source") or qa_ds or "").strip().upper()
        owner = "sdd-architect" if (outcome == "GOVERNANCE_DRIFT"
            or ds == "ARCHITECTURE") else ("sdd-architect (sdd.research)" if ds == "RESEARCH" else ("sdd-planner" if ds == "PLANNING" else "sdd-analyst"))
        parts = []
        if qs:
            parts.append(f"Question: {' | '.join(qs)}")
        elif isinstance(c_pay.get("summary"), str) and c_pay["summary"].strip():
            parts.append(c_pay["summary"].strip())
        elif s5_data.get("details") and isinstance(s5_data["details"][0], dict) and s5_data["details"][0].get("message"):
            parts.append(str(s5_data["details"][0]["message"]))
        if aff:
            parts.append(f"Affected scope: {', '.join(aff)}")
        if di:
            parts.append(f"Decision impact: {di}")
        if kf:
            parts.append(f"Known facts: {'; '.join(kf)}")
        if c_role:
            parts.append(f"Source: {c_role} ({c_step})")
        summary_t = " | ".join(parts) if parts else "Review scope expansion, contract conflict, or governance drift."
        esc = {"source_role": c_role, "source_step": c_step, "reason": str(c_pay.get("outcome") or outcome), "defect_source": ds, "routing_owner": owner,
            "questions": qs, "question": qs[0] if qs else "", "affected_scope": aff, "decision_impact": di, "known_facts": kf, "summary": summary_t}
        extra.update(summary=summary_t, escalation=esc, escalation_source=f"{c_role} ({c_step})" if c_role else "", escalation_question=esc["question"],
            escalation_affected_scope=aff, escalation_decision_impact=di, escalation_known_facts=kf, escalation_owner=owner)

    mat = {"outcome": outcome, "work_kind": work_kind, "product_version": pver, "completed_tasks": comp_tasks, "gap_fingerprint": gap_fp,
        "remaining_obligations": rem_ob, "planning_outcome": plan_out, "research_outcome": res_out, "accept_feedback": acc_fb, "accept_signoff": acc_so, "governance_applied": gov_app, "governance_valid": gov_ok}
    pfp = "sha256:" + hashlib.sha256(json.dumps(mat, sort_keys=True, ensure_ascii=True).encode("utf-8")).hexdigest()
    return _result([], outcome=outcome, work_kind=work_kind, product_version=pver, completed_tasks=comp_tasks, remaining_obligations=rem_ob,
        gap_fingerprint=gap_fp, progress_fingerprint=pfp, **extra)


def _select_active_author_result(inputs: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    base = inputs.get("author_result") if isinstance(inputs.get("author_result"), dict) else {}
    prev = inputs.get("previous_author_result") if isinstance(inputs.get("previous_author_result"), dict) and inputs.get("previous_author_result") else {}
    same = _coerce_bool_strict(inputs.get("same_confirm_gate"), False)
    prior = prev or base
    carry = ("contract_id", "contract_path", "uat_path", "previous_contract_path", "prototype_applicability", "prototype_path", "prototype_reason", "contract_revision",
        "requires_engineering", "scope_included", "scope_excluded")
    if same:
        for flag, key in (("repair_active", "repair_result"), ("revise_active", "revise_result")):
            res = inputs.get(key)
            if _coerce_bool_strict(inputs.get(flag), False) and isinstance(res, dict) and res:
                sel = dict(res)
                for ck in carry:
                    if ck not in sel and ck in prior:
                        sel[ck] = prior[ck]
                return sel, True
        if prev:
            return dict(prev), True
    return dict(base), False


_OBLIGATION_KIND_ALIASES: dict[str, str] = {
    "SPEC": "FEATURE",
    "SPECIFICATION": "FEATURE",
    "CONTRACT": "FEATURE",
    "UAT": "FEATURE",
    "UI_PROTOTYPE": "PROTOTYPE",
    "HTML_PROTOTYPE": "PROTOTYPE",
    "ARCHITECTURE": "GOVERNANCE",
    "ARCHITECTURE/GOVERNANCE": "GOVERNANCE",
    "PROPOSAL": "GOVERNANCE",
    "DECISION": "GOVERNANCE",
    "CONSTITUTION": "GOVERNANCE",
    "BUG": "BUGFIX",
    "FIX": "BUGFIX",
    "INVESTIGATION": "RESEARCH",
    "EXPERIMENT": "RESEARCH",
    "RUNNABLE_DEMO": "DEMO",
}


def _canonical_obligation_kind(kind: str) -> str:
    upper = kind.strip().upper()
    return _OBLIGATION_KIND_ALIASES.get(upper, upper)


def _normalize_confirmed_obligations(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        oid = item.get("obligation_id") or item.get("id")
        kind = item.get("kind")
        summary = item.get("summary")
        status = item.get("status")
        if isinstance(kind, str) and kind.strip():
            out.append(
                {
                    "obligation_id": str(oid).strip() if isinstance(oid, str) and oid.strip() else "",
                    "kind": _canonical_obligation_kind(kind),
                    "summary": str(summary).strip() if isinstance(summary, str) else "",
                    "status": str(status).strip() if isinstance(status, str) else "",
                }
            )
    return out


def validate_contract_check(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
    run_id: str | None = None,
) -> dict[str, Any]:
    """Deterministic read-only Stage 03 contract structure, bidirectional confirmed-scope & digest check."""
    strict = bool(inputs.get("strict", False))
    require_confirmed = _coerce_bool_strict(inputs.get("require_confirmed_requirements"), False)
    confirmed_gate = inputs.get("confirmed_requirements_gate")
    clarify_result = inputs.get("clarify_result") if isinstance(inputs.get("clarify_result"), dict) else {}
    repair_active = _coerce_bool_strict(inputs.get("repair_active"), False)
    repair_result = inputs.get("repair_result") if isinstance(inputs.get("repair_result"), dict) else {}
    revise_active = _coerce_bool_strict(inputs.get("revise_active"), False)
    revise_result = inputs.get("revise_result") if isinstance(inputs.get("revise_result"), dict) else {}
    author_result, used_updated_author = _select_active_author_result(inputs)
    if used_updated_author:
        contract_path = str(author_result.get("contract_path") or inputs.get("contract_path") or "").strip()
        uat_path = str(author_result.get("uat_path") or inputs.get("uat_path") or "").strip()
        prev_path = str(
            author_result.get("previous_contract_path") or inputs.get("previous_contract_path") or ""
        ).strip()
    else:
        contract_path = str(inputs.get("contract_path") or author_result.get("contract_path") or "").strip()
        uat_path = str(inputs.get("uat_path") or author_result.get("uat_path") or "").strip()
        prev_path = str(
            inputs.get("previous_contract_path") or author_result.get("previous_contract_path") or ""
        ).strip()

    req_violations: list[dict[str, str]] = []
    confirmed_included: list[str] = []
    confirmed_excluded: set[str] = set()
    confirmed_scope_items: list[dict[str, Any]] = []
    confirmed_req_types: list[str] = []
    confirmed_obligations: list[dict[str, Any]] = []
    confirmed_gate_id = ""

    if clarify_result:
        needs_sync = bool(clarify_result.get("requires_specify_sync")) or bool(clarify_result.get("sync_targets"))
        synced = (
            (repair_active and repair_result.get("outcome") == "DRAFT_READY")
            or (revise_active and revise_result.get("outcome") == "DRAFT_READY")
        )
        if needs_sync and not synced:
            _v(req_violations, "PENDING_SPECIFY_SYNC", "clarify_result.sync_targets",
                "Clarify flagged downstream artifact synchronization (requires_specify_sync/sync_targets), but sdd.specify(AUTHOR) sync did not complete with DRAFT_READY.",
               target="sync-after-clarify", missing=f"sdd.specify(AUTHOR) sync for {clarify_result.get('sync_targets') or ['contract artifacts']}", owner="sdd-analyst (sdd.specify)")

    snapshot = inputs.get("scope_snapshot")
    binding = None
    if snapshot is not None:
        if not isinstance(snapshot, dict) or snapshot.get("version") != 1 or not snapshot.get("goal"):
            raise ValueError("Invalid scope snapshot.")
        binding = snapshot["context"]
        baseline = snapshot.get("baseline", {}).get("context", {})
        original_ids = {
            item["summary"].strip().casefold(): item["scope_id"]
            for item in baseline.get("scope_items") or []
            if isinstance(item, dict) and item.get("scope_id") and isinstance(item.get("summary"), str)
        }
        for item in binding.get("scope_items") or []:
            if not isinstance(item, dict):
                continue
            prior = original_ids.get(str(item.get("summary", "")).strip().casefold())
            if prior and item.get("scope_id") != prior:
                _v(req_violations, "UNSTABLE_SCOPE_ID", "scope_items", f"Preserve {prior} for unchanged scope.")
    elif require_confirmed or confirmed_gate not in (None, ""):
        gate_obj = dict(confirmed_gate) if isinstance(confirmed_gate, dict) else {}
        gid = str(gate_obj.get("gate_id") or "").strip()
        if not gid:
            gv = [_violation("MISSING_CONFIRMED_GATE", "confirmed_requirements_gate.gate_id", "Confirmed requirement gate_id is required.")]
            return _result(gv, outcome="GAPS_FOUND", details=gv, confirmed_requirements_gate_id="", active_author_result=author_result)
        verified_gate = (_load_run_gate_record(project_root, run_id, gid) if run_id else None) or gate_obj
        if run_id and _load_run_gate_record(project_root, run_id, gid) is None:
            gv = [_violation("STALE_REQUIREMENT_CONFIRMATION", "confirmed_requirements_gate.gate_id", f"Gate {gid!r} not found in run {run_id!r}.")]
            return _result(gv, outcome="GAPS_FOUND", details=gv, confirmed_requirements_gate_id="", active_author_result=author_result)
        sup_pd = str(gate_obj.get("prompt_digest") or "").strip()
        ver_pd = str(verified_gate.get("prompt_digest") or "").strip()
        if sup_pd and ver_pd and sup_pd != ver_pd:
            gv = [_violation("STALE_GATE_DIGEST", "confirmed_requirements_gate.prompt_digest", "Gate prompt_digest mismatch.")]
            return _result(gv, outcome="GAPS_FOUND", details=gv, confirmed_requirements_gate_id="", active_author_result=author_result)
        if str(verified_gate.get("choice") or "").strip() != "confirm-requirements":
            gv = [_violation("GATE_DECISION_NOT_APPROVED", "confirmed_requirements_gate.choice",
                f"Expected 'confirm-requirements', got {verified_gate.get('choice')!r}.")]
            return _result(gv, outcome="GAPS_FOUND", details=gv, confirmed_requirements_gate_id="", active_author_result=author_result)
        gate_id = str(verified_gate.get("gate_id") or gid)
        confirmed_gate_id = gate_id
        prompt_digest = str(verified_gate.get("prompt_digest") or "")
        if isinstance(author_result.get("confirmed_gate_id"), str) and author_result["confirmed_gate_id"].strip():
            if author_result["confirmed_gate_id"].strip() != gate_id:
                _v(req_violations, "STALE_REQUIREMENT_CONFIRMATION", "author_result.confirmed_gate_id",
                    f"Author draft cites gate {author_result['confirmed_gate_id']!r}, expected current confirmed gate {gate_id!r}.",
                   target=gate_id, missing="draft aligned with current Requirement Confirmation gate", owner="sdd-analyst (sdd.specify)")
        if isinstance(author_result.get("confirmed_prompt_digest"), str) and author_result["confirmed_prompt_digest"].strip():
            if prompt_digest and author_result["confirmed_prompt_digest"].strip() != prompt_digest:
                _v(req_violations, "STALE_REQUIREMENT_CONFIRMATION", "author_result.confirmed_prompt_digest",
                    "Author draft cites a stale confirmed requirement prompt_digest.",
                   target=gate_id, missing="draft aligned with current Requirement Confirmation prompt_digest", owner="sdd-analyst (sdd.specify)")
        binding = verified_gate.get("binding") if isinstance(verified_gate.get("binding"), dict) else {}
    if binding is not None:
        req_sum = binding.get("requirement_summary") if isinstance(binding.get("requirement_summary"), dict) else {}

        def _bs(k: str) -> list[str]:
            raw = binding.get(k) if isinstance(binding.get(k), list) else req_sum.get(k)
            return [x.strip() for x in raw if isinstance(x, str) and x.strip()] if isinstance(raw, list) else []
        confirmed_included = _bs("scope_included")
        confirmed_excluded = set(_bs("scope_excluded"))
        confirmed_scope_items = [x for x in (binding.get("scope_items") or ()) if isinstance(x, dict)] if isinstance(binding.get("scope_items"), list) else []
        confirmed_req_types = _bs("requirement_types")
        raw_obs = next((src[k] for src, k in ((binding, "delivery_obligations"), (binding, "obligations"), (req_sum, "delivery_obligations")) if isinstance(src.get(k), list)), None)
        confirmed_obligations = _normalize_confirmed_obligations(raw_obs)

        raw_author_inc = author_result.get("scope_included") if isinstance(author_result.get("scope_included"), list) else author_result.get("included_scope")
        if isinstance(raw_author_inc, list):
            author_inc_clean = [x.strip() for x in raw_author_inc if isinstance(x, str) and x.strip()]
            if confirmed_excluded:
                overlap = sorted(set(author_inc_clean) & confirmed_excluded)
                if overlap:
                    _v(req_violations, "EXCLUDED_SCOPE_VIOLATION", "author_result.scope_included",
                        f"Author draft includes items explicitly excluded at requirement confirmation: {overlap}.",
                       target=overlap[0], missing=f"removal of excluded scope {overlap}", owner="sdd-analyst (sdd.specify)")
            if not contract_path and confirmed_included:
                author_inc_norm = {x.casefold() for x in author_inc_clean}
                for inc in confirmed_included:
                    if inc.casefold() not in author_inc_norm:
                        _v(req_violations, "MISSING_CONFIRMED_SCOPE", "author_result.scope_included",
                            f"Confirmed scope item {inc!r} is omitted from author_result.scope_included.",
                           target=inc, missing=inc, owner="sdd-analyst (sdd.specify)")

    if not contract_path:
        if req_violations:
            return _result(
                req_violations if strict else [],
                outcome="GAPS_FOUND",
                details=req_violations,
                confirmed_requirements_gate_id=confirmed_gate_id,
                active_author_result=author_result,
                summary="Author draft violates confirmed requirement scope or confirmation binding.",
            )
        return _result(
            [],
            outcome="NO_CONTRACT_JSON",
            confirmed_requirements_gate_id=confirmed_gate_id,
            active_author_result=author_result,
            summary="No Feature contract.json required for this context.",
        )
    try:
        contract_doc = load_strict_json(checked_regular_file(project_root, validate_rel_path(contract_path)))
        uat_data = None
        if uat_path:
            norm_uat = validate_rel_path(uat_path)
            if not norm_uat.lower().endswith(".json"):
                raise ContractIOError(f"LEGACY_DATA_PROTOCOL: uat_path {norm_uat!r} must be a .json file (uat.json).")
            uat_data = load_strict_json(checked_regular_file(project_root, norm_uat))
        prev_doc = (
            load_strict_json(checked_regular_file(project_root, validate_rel_path(prev_path)))
            if prev_path
            else None
        )
    except (OSError, ValueError, ContractIOError) as exc:
        v = [*req_violations, _violation("CONTRACT_READ_ERROR", contract_path, str(exc))]
        return _result(
            v if strict else [],
            outcome="GAPS_FOUND",
            details=v,
            confirmed_requirements_gate_id=confirmed_gate_id,
            active_author_result=author_result,
        )

    checked = validate_contract(
        project_root,
        contract_doc,
        uat_data=uat_data,
        previous_contract=prev_doc,
        verify_digests=True,
        contract_path=contract_path,
    )
    all_violations = [*req_violations, *list(checked["violations"])]
    if isinstance(contract_doc, dict):
        dc = _import_data_contracts()
        derived = dc.derive_contract_ids(contract_doc, uat_data)
        checked_derived = checked.get("derived_ids") if isinstance(checked.get("derived_ids"), dict) else {}
        contract_ids: set[str] = (
            derived["stories"]
            | derived["requirements"]
            | derived["success_criteria"]
            | derived["uats"]
            | derived["obligations"]
            | derived["prototype_anchors"]
            | derived["scope_items"]
            | {
                str(item)
                for vals in checked_derived.values()
                if isinstance(vals, list)
                for item in vals
                if isinstance(item, str)
            }
        )
        summary_block = contract_doc.get("summary")
        summary_included_list = (
            [x.strip() for x in summary_block["scope_included"] if isinstance(x, str) and x.strip()]
            if isinstance(summary_block, dict) and isinstance(summary_block.get("scope_included"), list)
            else []
        )
        if confirmed_excluded:
            contract_ids_and_summary = contract_ids | set(summary_included_list)
            for sc_item in contract_doc.get("scope_items") or ():
                if isinstance(sc_item, dict) and sc_item.get("status") in {"INCLUDED", "CONDITIONAL"}:
                    for key in ("scope_id", "summary"):
                        val = sc_item.get(key)
                        if isinstance(val, str) and val.strip():
                            contract_ids_and_summary.add(val.strip())
            overlap = sorted(contract_ids_and_summary & confirmed_excluded)
            if overlap:
                _v(all_violations, "EXCLUDED_SCOPE_VIOLATION", "summary.scope_included",
                    f"Contract includes items/IDs explicitly excluded at requirement confirmation: {overlap}.",
                   target=overlap[0], missing=f"removal of excluded scope {overlap}", owner="sdd-analyst (sdd.specify)")

        summary_inc_norm = {s.casefold() for s in summary_included_list}
        scope_item_ids_active = {
            s["scope_id"]
            for s in (contract_doc.get("scope_items") or ())
            if isinstance(s, dict) and s.get("status") in {"INCLUDED", "CONDITIONAL"} and isinstance(s.get("scope_id"), str)
        }
        scope_item_sum_norm = {
            s["summary"].strip().casefold()
            for s in (contract_doc.get("scope_items") or ())
            if isinstance(s, dict) and s.get("status") in {"INCLUDED", "CONDITIONAL"} and isinstance(s.get("summary"), str)
        }
        contract_obs = [ob for ob in (contract_doc.get("delivery_obligations") or ()) if isinstance(ob, dict)]
        ob_scope_refs_norm = {
            r.strip().casefold()
            for ob in contract_obs
            for r in (ob.get("scope_refs") or ())
            if isinstance(r, str) and r.strip()
        }
        ob_summaries_norm = {
            ob["summary"].strip().casefold()
            for ob in contract_obs
            if isinstance(ob.get("summary"), str) and ob["summary"].strip()
        }
        ob_by_id = {
            ob["obligation_id"]: ob
            for ob in contract_obs
            if isinstance(ob.get("obligation_id"), str)
        }
        ob_kinds_counts: dict[str, int] = {}
        for ob in contract_obs:
            k = ob.get("kind")
            if isinstance(k, str):
                ob_kinds_counts[k] = ob_kinds_counts.get(k, 0) + 1

        for inc in confirmed_included:
            inc_cf = inc.casefold()
            covered = (
                inc in contract_ids
                or inc_cf in summary_inc_norm
                or inc_cf in scope_item_sum_norm
                or inc_cf in ob_scope_refs_norm
                or inc_cf in ob_summaries_norm
            )
            if not covered:
                _v(all_violations, "MISSING_CONFIRMED_SCOPE", "summary.scope_included",
                    f"Confirmed included scope item {inc!r} is missing from contract.json deliverables and scope.",
                   target=inc, missing=inc, owner="sdd-analyst (sdd.specify)")

        for csi in confirmed_scope_items:
            if csi.get("status") not in {"INCLUDED", "CONDITIONAL"}:
                continue
            csid = str(csi.get("scope_id") or "")
            csum = str(csi.get("summary") or "").strip()
            covered = (csid and csid in scope_item_ids_active) or (not (snapshot and csid) and
                csum and (csum.casefold() in summary_inc_norm or csum.casefold() in scope_item_sum_norm)
            )
            if not covered:
                label = csid or csum
                _v(all_violations, "MISSING_CONFIRMED_SCOPE", "scope_items", f"Confirmed scope item {label!r} ({csum!r}) is omitted from contract.json.",
                   target=label, missing=csum or csid, owner="sdd-analyst (sdd.specify)")

        contract_req_types = set(contract_doc.get("requirement_types") or ())
        for rt in confirmed_req_types:
            if rt not in contract_req_types:
                _v(all_violations, "MISSING_CONFIRMED_REQUIREMENT_TYPE", "requirement_types",
                    f"Confirmed requirement_type {rt!r} is missing from contract.json requirement_types.",
                   target=rt, missing=f"requirement_type {rt}", owner="sdd-analyst (sdd.specify)")

        matched_kind_used: dict[str, int] = {}
        for cob in confirmed_obligations:
            coid = cob["obligation_id"]
            ckind = cob["kind"]
            csum = cob["summary"]
            matched = False
            if coid and coid in ob_by_id and ob_by_id[coid].get("kind") == ckind:
                matched = True
            elif snapshot and coid:
                matched = False
            elif csum and csum.casefold() in ob_summaries_norm and ob_kinds_counts.get(ckind, 0) > matched_kind_used.get(ckind, 0):
                matched = True
            elif ob_kinds_counts.get(ckind, 0) > matched_kind_used.get(ckind, 0):
                matched = True
            if matched:
                matched_kind_used[ckind] = matched_kind_used.get(ckind, 0) + 1
            else:
                _v(all_violations, "MISSING_CONFIRMED_OBLIGATION", "delivery_obligations",
                    f"Confirmed {ckind} delivery obligation {coid or csum!r} is omitted from contract.json.",
                   target=coid or ckind, missing=csum or f"{ckind} delivery obligation", owner="sdd-analyst (sdd.specify)")

    if not all_violations:
        contract_digest = sha256_digest(checked_regular_file(project_root, validate_rel_path(contract_path)))
        ext_digests = (
            dict(contract_doc.get("content_digests") or {})
            if isinstance(contract_doc, dict) and isinstance(contract_doc.get("content_digests"), dict)
            else {}
        )
        contract_rev = (
            str(contract_doc.get("revision") or "")
            if isinstance(contract_doc, dict)
            else ""
        )
        return _result(
            [],
            outcome="VALID",
            contract_path=contract_path,
            contract_revision=contract_rev,
            contract_digest=contract_digest,
            prototype_applicability=contract_doc["prototype"]["applicability"],
            prototype_path=contract_doc["prototype"].get("path", ""),
            content_digests=ext_digests,
            confirmed_requirements_gate_id=confirmed_gate_id,
            active_author_result=author_result,
        )
    return _result(
        all_violations if strict else [],
        outcome="GAPS_FOUND",
        contract_path=contract_path,
        details=all_violations,
        confirmed_requirements_gate_id=confirmed_gate_id,
        active_author_result=author_result,
    )


def _format_coverage_metric(passed: int, total: int, *, na_reason: str | None = None) -> dict[str, Any]:
    if total == 0:
        return {
            "passed": 0,
            "total": 0,
            "ratio": "N/A",
            "pct": None,
            "status": "N/A",
            "na_reason": na_reason or "No applicable required items in this dimension.",
        }
    pct = round((passed / total) * 100.0, 2)
    return {
        "passed": passed,
        "total": total,
        "ratio": f"{passed}/{total}",
        "pct": pct,
        "status": "PASS" if passed == total else "FAIL",
    }


def _validate_specialist_package_essentials(
    root: Path, target_kind: str, package_doc: Mapping[str, Any], package_path: str, violations: list[dict[str, str]],
) -> None:
    owner = f"sdd-architect (sdd.{target_kind})"
    if target_kind == "refactor":
        errors = _import_data_contracts().refactor_errors(root, package_path, package_doc)
        violations.extend(errors)
        if not errors:
            try:
                _import_common().resolve_work_package_context(root, refactor_package=package_path, require_authorization=False)
            except (ValueError, OSError, ContractIOError) as exc:
                _v(violations, "INVALID_BASELINE", package_path, str(exc), owner=owner)
    elif target_kind == "bug":
        bid = str(package_doc.get("bug_id") or package_doc.get("package_id") or package_path)
        if not isinstance(package_doc.get("findings"), list) or not package_doc["findings"]:
            _v(violations, "MISSING_BUG_FINDINGS", f"{package_path}.findings", "Bug package requires F-### findings.", target=bid, owner=owner)
        if not (isinstance(package_doc.get("product_version"), str) and package_doc["product_version"].strip()):
            _v(violations, "MISSING_PRODUCT_VERSION", f"{package_path}.product_version", "Bug package must bind product_version.", target=bid, owner=owner)
        raw_inc = package_doc.get("included") if isinstance(package_doc.get("included"), list) else ((package_doc.get("scope") or {}).get("included") if isinstance(package_doc.get("scope"), Mapping) else ())
        inc = set(raw_inc) if isinstance(raw_inc, list) else set()
        for key in ("finding_details", "findings"):
            for idx, item in enumerate(package_doc.get(key) or ()):
                if isinstance(item, dict):
                    fid = str(item.get("finding_id") or f"{package_path}.{key}[{idx}]")
                    if item.get("finding_nature") == "SPEC_CONFORMING" and (item.get("disposition") == "FIX" or fid in inc):
                        _v(violations, "SPEC_CHANGE_IN_FIX_SCOPE", f"{package_path}.{key}[{idx}]",
                            f"SPEC_CONFORMING {fid!r} cannot be authorized as FIX.", target=fid, owner=owner)
    elif target_kind == "research":
        eid = str(package_doc.get("experiment_id") or package_doc.get("package_id") or package_path)
        rtypes = set(package_doc.get("requirement_types") or ()) if isinstance(package_doc.get("requirement_types"), list) else set()
        for flag, spec_key, rtype, code, fields in (
            ("requires_experiment", "experiment_spec", "RESEARCH", "INCOMPLETE_RESEARCH_SPEC",
                ("hypothesis", "variables", "controls", "safe_samples", "measurement_method", "budget", "stop_conditions", "judgment_criteria")),
            ("requires_demo", "demo_spec", "DEMO", "INCOMPLETE_DEMO_SPEC",
                ("experience_goal", "runnable_entry", "core_path", "safe_samples", "mock_boundaries", "known_limits", "pass_conditions")),
        ):
            spec = package_doc.get(spec_key) if isinstance(package_doc.get(spec_key), dict) else None
            if package_doc.get(flag) is True or spec is not None or rtype in rtypes:
                src_obj = spec or package_doc
                for rk in fields:
                    if not src_obj.get(rk):
                        _v(violations, code, f"{package_path}.{rk}", f"{rtype} spec missing required field {rk!r}.", target=eid, owner=owner)


_QA_TOKEN_ID_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")


def scope_digest(snapshot: dict[str, Any]) -> str:
    raw = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def authorization_workspace(root: Path, package_path: str) -> dict:
    workspace = evidence_tools().ProjectInputs(root).workspace()
    _import_common().resolve_work_package_context(root, refactor_package=package_path, require_authorization=False)
    return workspace


def review_context(root: Path) -> dict[str, str]:
    """Identify the ratified policy and rule catalog seen by independent QA."""
    gov = check_engineering_governance(root, require_ratified=True)
    if not gov["usable"]:
        raise ValueError("Cannot approve against invalid governance.")
    catalog = _import_data_contracts().load_domain_rules_catalog(root)
    return {"governance_fingerprint": gov["fingerprint"], "rules_version": catalog["rules_version"],
            "catalog_digest": scope_digest(catalog)}


def _compute_effective_context_digest(
    effective_context: Mapping[str, Any],
    *,
    user_goal: str = "",
    clarification_decisions: list[Any] | None = None,
) -> str:
    req_sum = (
        effective_context.get("requirement_summary")
        if isinstance(effective_context, Mapping) and isinstance(effective_context.get("requirement_summary"), Mapping)
        else {}
    )
    ctx = effective_context if isinstance(effective_context, Mapping) else {}
    norm_goal = user_goal.strip() if isinstance(user_goal, str) else ""
    norm_decisions = clarification_decisions if isinstance(clarification_decisions, list) else []
    snapshot = {
        "user_goal": norm_goal,
        "clarification_decisions": norm_decisions,
        "outcome": ctx.get("outcome"),
        "work_kind": ctx.get("work_kind"),
        "summary": ctx.get("summary"),
        "version_basis": ctx.get("version_basis") or req_sum.get("version_basis"),
        "requirement_summary": {
            "goal": req_sum.get("goal"),
            "background": req_sum.get("background"),
            "current_problem": req_sum.get("current_problem"),
            "scope_included": req_sum.get("scope_included") or ctx.get("scope_included") or [],
            "scope_excluded": req_sum.get("scope_excluded") or ctx.get("scope_excluded") or [],
            "constraints": req_sum.get("constraints") or ctx.get("constraints") or [],
            "expected_outcome": req_sum.get("expected_outcome"),
            "open_items": req_sum.get("open_items") or [],
            "version_basis": req_sum.get("version_basis"),
        },
        "requirement_types": ctx.get("requirement_types") or [],
        "matched_domains": ctx.get("matched_domains") or [],
        "domain_rules_version": ctx.get("domain_rules_version"),
        "scope_items": ctx.get("scope_items") or [],
        "delivery_obligations": ctx.get("delivery_obligations") or [],
    }
    has_content = bool(
        norm_goal
        or norm_decisions
        or snapshot["outcome"]
        or snapshot["work_kind"]
        or snapshot["summary"]
        or snapshot["version_basis"]
        or snapshot["requirement_types"]
        or snapshot["matched_domains"]
        or snapshot["domain_rules_version"]
        or snapshot["scope_items"]
        or snapshot["delivery_obligations"]
        or any(snapshot["requirement_summary"].values())
    )
    if not has_content:
        return ""
    raw = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


def _collect_valid_target_refs(
    target_kind: str, target_rel: str, target_doc: Mapping[str, Any] | None,
    uat_rel: str, uat_doc: Mapping[str, Any] | None, gate_binding: Mapping[str, Any],
    effective_context: Mapping[str, Any], author_evidence: list[str],
) -> set[str]:
    refs = {r.strip() for r in (target_rel, uat_rel, *author_evidence) if isinstance(r, str) and r.strip()}
    if isinstance(target_doc, Mapping):
        pkg_sc = target_doc.get("scope") if isinstance(target_doc.get("scope"), Mapping) else {}
        for k in ("contract_id", "bug_id", "refactor_id", "experiment_id", "demo_id", "package_id", "id"):
            if isinstance(target_doc.get(k), str) and target_doc[k].strip():
                refs.add(target_doc[k].strip())
        for sec, id_k in (
            ("stories", "story_id"), ("requirements", "req_id"), ("success_criteria", "sc_id"),
            ("delivery_obligations", "obligation_id"), ("scope_items", "scope_id"),
            ("cross_domain_conditions", "condition_id"), ("open_decisions", "decision_id"),
            ("clarifications", "clarification_id"),
        ):
            for it in (*(target_doc.get(sec) or ()), *((pkg_sc.get(sec) or ()) if sec in {"delivery_obligations", "scope_items"} else ())):
                if isinstance(it, Mapping):
                    val = it.get(id_k) or (it.get("id") if sec == "delivery_obligations" else None)
                    if isinstance(val, str) and val.strip():
                        refs.add(val.strip())
        for da in target_doc.get("domain_assessments") or ():
            if isinstance(da, Mapping):
                if isinstance(da.get("domain_id"), str) and da["domain_id"].strip():
                    refs.add(da["domain_id"].strip())
                for rb in da.get("rule_bindings") or ():
                    if isinstance(rb, Mapping) and isinstance(rb.get("rule_id"), str) and rb["rule_id"].strip():
                        refs.add(rb["rule_id"].strip())
        for blk, anc_key in (("prototype", "anchors"), ("uat", None)):
            obj = target_doc.get(blk)
            if isinstance(obj, Mapping):
                refs.add(blk)
                if isinstance(obj.get("path"), str) and obj["path"].strip():
                    refs.add(obj["path"].strip())
                if anc_key:
                    for anc in obj.get(anc_key) or ():
                        if isinstance(anc, Mapping) and isinstance(anc.get("anchor"), str) and anc["anchor"].strip():
                            refs.add(anc["anchor"].strip())
        if isinstance(target_doc.get("summary"), Mapping):
            refs.update({"summary", "summary.scope_included", "summary.scope_excluded"})
        if target_kind in {"research", "refactor", "bug"}:
            for f in target_doc.get("findings") or ():
                val = (f.get("finding_id") or f.get("id")) if isinstance(f, Mapping) else f
                if isinstance(val, str) and val.strip():
                    refs.add(val.strip())
            refs.update(ref for _, ref, _ in _conditions().target_criteria(target_doc))
            raw_t = target_doc.get("targets")
            t_seq = [*raw_t.keys(), *(x for v in raw_t.values() for x in (v if isinstance(v, list) else (v,)))] if isinstance(raw_t, Mapping) else (raw_t or ())
            for t in t_seq:
                val = (t.get("target_id") or t.get("id") or t.get("metric")) if isinstance(t, Mapping) else t
                if isinstance(val, str) and val.strip():
                    refs.add(val.strip())
            refs.update(x.strip() for x in (*(target_doc.get("included") or ()), *(pkg_sc.get("included") or ())) if isinstance(x, str) and x.strip())
            if pkg_sc:
                refs.add("scope")
                for k in ("included", "excluded", "scope_items", "delivery_obligations"):
                    if pkg_sc.get(k):
                        refs.update({k, f"scope.{k}"})
            for sk in (
                "question", "sources", "hypothesis", "variables", "controls", "safe_samples",
                "measurement_method", "budget", "stop_conditions", "judgment_criteria",
                "experience_goal", "runnable_entry", "core_path", "mock_boundaries", "known_limits",
                "pass_conditions", "experiment_spec", "demo_spec", "behavior_baseline",
                "target_baseline", "component_types", "targets", "findings", "included", "excluded",
                "evidence", "rollback_conditions", "reproduction_evidence", "regression_criteria", "rounds",
            ):
                if target_doc.get(sk):
                    refs.add(sk)
            for sub_k in ("experiment_spec", "demo_spec"):
                sub = target_doc.get(sub_k)
                if isinstance(sub, Mapping):
                    for k, v in sub.items():
                        if v:
                            refs.update({k, f"{sub_k}.{k}"})
    if isinstance(uat_doc, Mapping):
        for sc in uat_doc.get("scenarios") or ():
            if isinstance(sc, Mapping) and isinstance(sc.get("uat_id"), str) and sc["uat_id"].strip():
                refs.add(sc["uat_id"].strip())
    for src_obj in (gate_binding, effective_context):
        if isinstance(src_obj, Mapping):
            for sec, id_k in (("scope_items", "scope_id"), ("delivery_obligations", "obligation_id")):
                for it in src_obj.get(sec) or ():
                    val = (it.get(id_k) or it.get("id")) if isinstance(it, Mapping) else None
                    if isinstance(val, str) and val.strip():
                        refs.add(val.strip())
    return refs


def _collect_expected_coverage_targets(
    target_kind: str, target_doc: Mapping[str, Any] | None, uat_doc: Mapping[str, Any] | None,
    gate_binding: Mapping[str, Any], effective_context: Mapping[str, Any],
) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, set[str]]]:
    tdoc = target_doc if isinstance(target_doc, Mapping) else {}
    pkg_sc = tdoc.get("scope") if isinstance(tdoc.get("scope"), Mapping) else {}
    deferred = {
        sr.strip() for od in (tdoc.get("open_decisions") or ())
        if isinstance(od, Mapping) and str(od.get("status") or "").upper() == "DEFERRED"
        and str(od.get("severity") or "").upper() != "CRITICAL"
        and str(od.get("defer_reason") or "").strip() and str(od.get("revisit_condition") or "").strip()
        for sr in (od.get("affected_scope_refs") or ()) if isinstance(sr, str) and sr.strip()
    }
    exp_scope: dict[str, set[str]] = {}
    for s_list in (tdoc.get("scope_items"), pkg_sc.get("scope_items"), gate_binding.get("scope_items"), effective_context.get("scope_items")):
        for si in s_list if isinstance(s_list, list) else ():
            if isinstance(si, Mapping):
                sid = str(si.get("scope_id") or "").strip()
                if sid and str(si.get("status") or "INCLUDED").upper() not in {"EXCLUDED", "DEFERRED"} and sid not in deferred:
                    toks = exp_scope.setdefault(sid, {sid})
                    if str(si.get("summary") or "").strip():
                        toks.add(str(si["summary"]).strip())
    if not exp_scope:
        sum_obj = tdoc.get("summary") if isinstance(tdoc.get("summary"), Mapping) else {}
        ctx_sum = effective_context.get("requirement_summary") if isinstance(effective_context.get("requirement_summary"), Mapping) else {}
        for cand in (gate_binding.get("scope_included"), sum_obj.get("scope_included"), ctx_sum.get("scope_included"),
            (tdoc.get("included") or pkg_sc.get("included")) if target_kind in {"research", "refactor", "bug"} else None):
            if isinstance(cand, list) and cand:
                for inc in cand:
                    if isinstance(inc, str) and inc.strip():
                        exp_scope.setdefault(inc.strip(), {inc.strip()})
                break
    if not exp_scope and target_kind in {"research", "refactor", "bug"} and tdoc:
        if target_kind == "bug":
            for f in tdoc.get("findings") or ():
                if isinstance(f, Mapping) and str(f.get("disposition") or "FIX").upper() == "FIX":
                    fid = str(f.get("finding_id") or "").strip()
                    if fid:
                        exp_scope[fid] = {fid}
        if not exp_scope:
            for sc in ("bug_id", "refactor_id", "experiment_id", "demo_id", "package_id"):
                if isinstance(tdoc.get(sc), str) and tdoc[sc].strip():
                    exp_scope[tdoc[sc].strip()] = {tdoc[sc].strip()}
                    break
    exp_ob: dict[str, set[str]] = {}
    for ob_list in (tdoc.get("delivery_obligations"), pkg_sc.get("delivery_obligations"), gate_binding.get("delivery_obligations"), effective_context.get("delivery_obligations")):
        for ob in ob_list if isinstance(ob_list, list) else ():
            if isinstance(ob, Mapping):
                oid = str(ob.get("obligation_id") or ob.get("id") or "").strip()
                if oid and str(ob.get("status") or "UNCONDITIONAL").upper() not in {"UNAUTHORIZED", "DEFERRED"}:
                    exp_ob.setdefault(oid, {oid})
    if not exp_ob and target_kind in {"research", "refactor", "bug"} and tdoc:
        for sc in ("bug_id", "refactor_id", "experiment_id", "demo_id", "package_id"):
            if isinstance(tdoc.get(sc), str) and tdoc[sc].strip():
                exp_ob[tdoc[sc].strip()] = {tdoc[sc].strip()}
                break
    exp_acc: dict[str, set[str]] = {}
    if target_kind == "contract" and tdoc:
        uat_cfg = tdoc.get("uat") if isinstance(tdoc.get("uat"), Mapping) else {}
        if str(uat_cfg.get("applicability") or "").upper() != "NOT_APPLICABLE" and isinstance(uat_doc, Mapping):
            for sc in uat_doc.get("scenarios") or ():
                uid = str(sc.get("uat_id") or "").strip() if isinstance(sc, Mapping) else ""
                if uid:
                    exp_acc[uid] = {uid}
        for sec, ik in (("success_criteria", "sc_id"), ("requirements", "req_id")):
            if not exp_acc:
                for it in tdoc.get(sec) or ():
                    val = str(it.get(ik) or "").strip() if isinstance(it, Mapping) else ""
                    if val:
                        exp_acc[val] = {val}
    elif target_kind == "bug" and tdoc:
        for f in tdoc.get("findings") or ():
            if isinstance(f, Mapping) and str(f.get("disposition") or "FIX").upper() == "FIX":
                fid = str(f.get("finding_id") or "").strip()
                if fid:
                    exp_acc[fid] = {fid}
    elif target_kind == "refactor" and tdoc:
        exp_acc = {ref: {ref} for _, ref, _ in _conditions().target_criteria(tdoc)}
    elif target_kind == "research" and tdoc:
        es = tdoc.get("experiment_spec") if isinstance(tdoc.get("experiment_spec"), Mapping) else tdoc
        ds = tdoc.get("demo_spec") if isinstance(tdoc.get("demo_spec"), Mapping) else tdoc
        if es.get("judgment_criteria"):
            exp_acc["judgment_criteria"] = {"judgment_criteria", "experiment_spec.judgment_criteria"}
        if ds.get("pass_conditions"):
            exp_acc["pass_conditions"] = {"pass_conditions", "demo_spec.pass_conditions"}
        if not exp_acc and tdoc.get("sources"):
            exp_acc["sources"] = {"sources"}
    return exp_scope, exp_ob, exp_acc


def _match_expected_keys(
    expected_map: Mapping[str, set[str]],
    *,
    scope_ref: str,
    rule_id: str,
    item_id: str,
    target_refs: list[str],
) -> set[str]:
    if not expected_map:
        return set()
    candidates_cf: set[str] = set()
    for raw in (scope_ref, rule_id, item_id, *target_refs):
        if isinstance(raw, str) and raw.strip():
            s = raw.strip()
            candidates_cf.add(s.casefold())
            for tok in _QA_TOKEN_ID_RE.findall(s):
                candidates_cf.add(tok.casefold())
            for prefix in ("CHK-", "COV-", "scope-", "obligation-", "accept-"):
                if s.startswith(prefix) and len(s) > len(prefix):
                    candidates_cf.add(s[len(prefix):].casefold())
    matched: set[str] = set()
    for canon_key, tokens in expected_map.items():
        if any(t.casefold() in candidates_cf for t in tokens):
            matched.add(canon_key)
    return matched


def _lint_rule_bindings(doc, catalog, context, target_kind, bad):
    """Check declared coverage against catalog ownership and carry obligations to planning."""
    domains = {row["domain_id"] for row in doc.get("domain_assessments", [])
               if row.get("applicability") == "APPLICABLE"}
    required = set()
    for match in context.get("matched_domains") or []:
        if isinstance(match, str):
            required.add(match)
        elif isinstance(match, dict) and match.get("applicability", "APPLICABLE") == "APPLICABLE" and match.get("domain_id"):
            required.add(match["domain_id"])
    required.update(d for req in doc.get("requirements", []) for d in req.get("domain_ids", []))
    if target_kind == "contract":
        for domain in sorted(required - domains):
            bad("OMITTED_DOMAIN_DETECTED", "domain_assessments", f"Missing applicable domain {domain}.")
        catalog_domains = {d["domain_id"]: d for d in catalog["domains"]}
        for assessment in doc.get("domain_assessments", []):
            did = assessment["domain_id"]
            if did not in domains or did not in catalog_domains:
                continue
            rules = {r["rule_id"]: r for r in catalog_domains[did]["rules"]}
            bound = set()
            for binding in assessment.get("rule_bindings", []):
                rid = binding["rule_id"]
                if rid not in rules:
                    bad("WRONG_DOMAIN_ATTRIBUTION", did, f"{rid} does not belong to {did}.")
                elif binding.get("severity", rules[rid]["severity"]) != rules[rid]["severity"]:
                    bad("RULE_SEVERITY_MISMATCH", rid, "Use the severity in the active domain catalog.")
                bound.add(rid)
            for rid, rule in rules.items():
                if rule["severity"] == "REQUIRED" and rid not in bound:
                    bad("MISSING_DOMAIN_RULE_CHECK", did, f"Bind required rule {rid} or explain its exclusion.")
        conditions = {c["rule_id"]: c for c in doc.get("cross_domain_conditions", [])}
        for rule in catalog["cross_domain_rules"]:
            condition = conditions.get(rule["rule_id"])
            if condition and set(condition.get("domain_ids", [])) != set(rule["domain_ids"]):
                bad("WRONG_DOMAIN_ATTRIBUTION", rule["rule_id"], "Use the domain pair in the active catalog.")
            if (rule["severity"] == "REQUIRED" and set(rule["domain_ids"]) <= domains
                    and rule["rule_id"] not in conditions):
                bad("MISSING_CROSS_DOMAIN_RULE_CHECK", rule["rule_id"], "Bind the required cross-domain condition.")
    decisions = _conditions().applicable_rules(doc, catalog, domains | required, [], lint=True)
    for decision in decisions:
        if decision["status"] == "UNRESOLVED":
            bad("UNRESOLVED_APPLICABILITY", decision["rule_id"], "Resolve conflicting or unsupported rule exemptions.")
    return decisions


def validate_qa_coverage(
    project_root: Path, *, inputs: Mapping[str, Any], run_id: str | None = None, lint: bool = False,
) -> dict[str, Any]:
    """Check live scope and artifacts. Legacy workflows also bind an independent report."""
    dc = _import_data_contracts()
    strict = _coerce_bool_strict(inputs.get("strict"), False)
    require_cov = _coerce_bool_strict(inputs.get("require_coverage_report"), True)
    require_gate = _coerce_bool_strict(inputs.get("require_confirmed_gate"), False)
    target_kind = str(inputs.get("target_kind") or "contract").strip().lower()
    contract_path = str(inputs.get("contract_path") or "").strip()
    uat_path = str(inputs.get("uat_path") or "").strip()
    package_path = str(inputs.get("package_path") or "").strip()
    author_ev = _coerce_str_list(inputs.get("author_evidence"), "author_evidence") if inputs.get("author_evidence") is not None else []
    vc_data = inputs.get("validate_contract_data") if isinstance(inputs.get("validate_contract_data"), dict) else {}
    confirmed_gate = inputs.get("confirmed_requirements_gate") if isinstance(inputs.get("confirmed_requirements_gate"), dict) else {}
    eff_ctx = inputs.get("effective_context") if isinstance(inputs.get("effective_context"), dict) else {}
    qa_review = inputs.get("qa_review_result") if isinstance(inputs.get("qa_review_result"), dict) else {}
    qa_ev = _coerce_str_list(inputs.get("qa_review_evidence"), "qa_review_evidence") if inputs.get("qa_review_evidence") is not None else []
    viols: list[dict[str, str]] = []
    qa_owner = ("sdd-analyst" if target_kind == "contract" else "sdd-architect") if lint else "sdd-qa"
    def bad(code: str, path: str, msg: str, target: str | None = None, owner: str | None = qa_owner) -> None:
        _v(viols, code, path, msg, target=target, owner=owner)

    def _gap_fp(extra_keys: Sequence[str] = ()) -> str:
        mat = sorted({*(f"{v.get('code','')}:{v.get('path','')}:{v.get('target','')}:{v.get('message','')}" for v in viols), *extra_keys})
        return "sha256:" + hashlib.sha256(json.dumps(mat, ensure_ascii=False).encode("utf-8")).hexdigest() if mat else ""

    try:
        catalog = dc.load_domain_rules_catalog(project_root)
    except Exception as exc:
        bad("DOMAIN_RULES_LOAD_ERROR", ".sdd/contracts/domain-rules.json", str(exc))
        return _result(viols, outcome="GAPS_FOUND", domain_coverage_status="FAILED", gap_fingerprint=_gap_fp())
    cur_rv = str(catalog["rules_version"])
    cat_doms = {d["domain_id"]: d for d in catalog["domains"]}
    cat_xdom = list(catalog["cross_domain_rules"])
    cat_r2d = {r["rule_id"]: (did, r) for did,
        dd in cat_doms.items() for r in (dd.get("rules") or ()) if isinstance(r, dict) and isinstance(r.get("rule_id"), str)}
    cat_xdom_by_id = {xr["rule_id"]: xr for xr in cat_xdom if isinstance(xr, dict) and isinstance(xr.get("rule_id"), str)}

    if vc_data.get("outcome") == "GAPS_FOUND":
        prior = vc_data.get("details") or vc_data.get("violations") or []
        if isinstance(prior, list) and prior:
            viols.extend(prior)
        else:
            bad("STRUCTURAL_GAPS_PRESENT", contract_path or "validate_contract_data", "Structural validation reported GAPS_FOUND.",
                target=contract_path or target_kind, owner="sdd-analyst (sdd.specify)")

    if not lint and qa_review.get("outcome") not in {"PASS", "ISSUES_FOUND"}:
        bad("QA_REVIEW_NOT_PASSED", "qa_review_result.outcome", f"Independent QA must settle PASS/ISSUES_FOUND, got {qa_review.get('outcome')!r}.",
            target="qa-spec-review")

    for ev_rel in qa_ev:
        try:
            nev = validate_rel_path(ev_rel)
            if not checked_regular_file(project_root, nev).read_bytes().strip():
                bad("EMPTY_QA_EVIDENCE", nev, f"QA evidence file {nev!r} is empty.")
        except (OSError, ContractIOError) as exc:
            bad("MISSING_QA_EVIDENCE", f"qa_review_evidence:{ev_rel}", f"QA evidence {ev_rel!r} invalid: {exc}")

    is_pure_gov = target_kind == "contract" and not contract_path and (
        str(eff_ctx.get("outcome") or "").upper() == "ARCHITECTURE" or "ARCHITECTURE/GOVERNANCE" in (eff_ctx.get("requirement_types") or ())
    )
    target_rel = contract_path if target_kind == "contract" else (package_path or contract_path)
    if not target_rel and author_ev and (is_pure_gov or target_kind in {"research", "refactor", "bug"}):
        for cand in author_ev:
            try:
                nc = validate_rel_path(cand)
                checked_regular_file(project_root, nc)
                target_rel = nc
                break
            except (OSError, ContractIOError):
                continue

    target_doc: dict[str, Any] | None = None
    live_digest = live_rev = None
    if target_rel:
        try:
            tf = checked_regular_file(project_root, validate_rel_path(target_rel))
            raw_t = tf.read_bytes()
            live_digest = f"sha256:{hashlib.sha256(raw_t).hexdigest()}"
            if target_rel.lower().endswith(".json"):
                pt = load_strict_json(tf)
                if isinstance(pt, dict):
                    if target_kind == "bug":
                        pt = _normalize_bug_source_doc(pt)
                    target_doc = pt
                    rv = pt.get("revision") or pt.get("product_version") or pt.get("version")
                    live_rev = rv.strip() if isinstance(rv, str) and rv.strip() else None
        except (OSError, ValueError, ContractIOError) as exc:
            bad("TARGET_ARTIFACT_READ_ERROR", target_rel, f"Cannot read {target_rel!r}: {exc}", target=target_rel, owner="sdd-analyst")
    elif require_cov and not is_pure_gov:
        bad("MISSING_TARGET_ARTIFACT", "contract_path" if target_kind == "contract" else "package_path", f"Missing target artifact for {target_kind!r}.",
            target=target_kind, owner="sdd-analyst")

    uat_rel = uat_path
    if not uat_rel and isinstance(target_doc, dict) and isinstance(target_doc.get("uat"), dict):
        if str(target_doc["uat"].get("applicability") or "").upper() != "NOT_APPLICABLE" and isinstance(target_doc["uat"].get("path"), str):
            uat_rel = target_doc["uat"]["path"].strip()
    uat_doc: dict[str, Any] | None = None
    if uat_rel and uat_rel.lower().endswith(".json"):
        try:
            pu = load_strict_json(checked_regular_file(project_root, validate_rel_path(uat_rel)))
            uat_doc = pu if isinstance(pu, dict) else None
        except (OSError, ValueError, ContractIOError):
            uat_doc = None
    if target_doc is not None and target_kind in {"research", "refactor", "bug"}:
        _validate_specialist_package_essentials(project_root, target_kind, target_doc, target_rel, viols)

    report = dict(qa_review["qa_coverage_report"]) if isinstance(qa_review.get("qa_coverage_report"), dict) else (
        dict(qa_review) if any(k in qa_review for k in ("independent_domains", "coverage_items")) else {}
    )
    if target_kind == "contract" and target_doc:
        matrix = _ui_matrix(target_doc, uat_doc, viols, required=target_doc.get("lifecycle_state") != "APPROVED")
        if matrix:
            _verify_digests_map(project_root, target_doc.get("content_digests"), viols, field_path="content_digests",
                                missing_code="STALE_QA_REVIEW", mismatch_code="STALE_QA_REVIEW")
            expected = target_doc.get("content_digests") or {}
            if ((not lint and report.get("target_digest") != live_digest) or uat_rel != (target_doc.get("uat") or {}).get("path")
                    or target_doc["prototype"].get("path") not in expected or uat_rel not in expected):
                bad("STALE_QA_REVIEW", "ui_checks", "Browser observations must match the current draft and UAT.")
        if matrix and not lint:
            seen = _check_ui_rows(matrix, report.get("ui_checks", []), viols)
            if matrix.keys() - seen:
                bad("MISSING_UI_REVIEW", "ui_checks", f"Exercise these journeys in a browser: {sorted(matrix.keys() - seen)}.")
    auth_gate = dict(confirmed_gate)
    gate_id = str(confirmed_gate.get("gate_id") or "").strip()
    if run_id and gate_id:
        pg = _load_run_gate_record(project_root, run_id, gate_id)
        if pg is None:
            bad("STALE_QA_REVIEW", "confirmed_requirements_gate.gate_id", f"Gate 1 ID {gate_id!r} not persisted in run {run_id!r}.", target=gate_id,
                owner="sdd-analyst")
        else:
            auth_gate = pg
            gate_id = str(pg.get("gate_id") or gate_id).strip()
    if require_gate and not gate_id:
        bad("MISSING_CONFIRMED_GATE", "confirmed_requirements_gate.gate_id", "Stage 03 requires persisted Gate 1 gate_id.", target="confirm-requirements",
            owner="sdd-analyst")

    exp_rv = str(target_doc["domain_rules_version"]) if isinstance(target_doc, dict) and isinstance(target_doc.get("domain_rules_version"),
        str) else cur_rv
    live_ctx = _compute_effective_context_digest(eff_ctx, user_goal=str(inputs.get("user_goal") or "").strip(),
        clarification_decisions=inputs.get("clarification_decisions") if isinstance(inputs.get("clarification_decisions"), list) else [])

    if "scope_snapshot" in inputs:
        snapshot = inputs["scope_snapshot"]
        live_ctx = scope_digest(snapshot)
        if "review_context" in vc_data and vc_data["review_context"] != review_context(project_root):
            bad("STALE_QA_REVIEW", "review_context", "Review the current governance and rule catalog.")
        if vc_data.get("scope_snapshot_digest") != live_ctx or vc_data.get("contract_digest") != live_digest:
            bad("STALE_QA_REVIEW", "scope_snapshot", "Review the latest scope and draft together.")
        if not lint and report.get("scope_snapshot_digest") != live_ctx:
            bad("MISSING_QA_CONTEXT_BINDING", "scope_snapshot_digest", "Independent QA must cite the current snapshot.")
        eff_ctx = snapshot["context"]

    if lint:
        doc = target_doc or {}
        if not doc:
            bad("MISSING_TARGET_ARTIFACT", target_rel, "Provide a readable contract or work package.")
        if target_kind == "contract":
            if not inputs.get("scope_snapshot") or vc_data.get("outcome") != "VALID":
                bad("INVALID_DRAFT", contract_path, "Bind the structurally validated draft and its scope.")
            if uat_rel and not uat_doc:
                bad("MISSING_UAT", uat_rel, "The bound UAT must be readable.")
        if exp_rv != cur_rv:
            bad("STALE_DOMAIN_RULES_VERSION", "domain_rules_version", "Use the current rule catalog.")
        decisions = []
        if not viols:
            decisions = _lint_rule_bindings(doc, catalog, eff_ctx, target_kind, bad)
        extra = dict(target_digest=live_digest or "", rules_version=cur_rv, rule_decisions=decisions,
                     gap_fingerprint=_gap_fp(), details=viols)
        if viols:
            return _result(viols if strict else [], outcome="GAPS_FOUND", domain_coverage_status="FAILED", **extra)
        if target_kind == "refactor":
            extra.update(package_id=doc["package_id"], revision=doc["revision"], package_path=target_rel, scope=doc["scope"])
        return _result([], outcome="VALID", domain_coverage_status="VERIFIED", **extra)

    for sname, sobj in (("qa_review_result", qa_review), ("qa_coverage_report", report)):
        if not sobj:
            continue
        for field, keys, expected, code in (
            ("target_digest", ("target_digest", "contract_digest", "package_digest"), live_digest, "STALE_QA_REVIEW"),
            ("target_revision", ("target_revision", "contract_revision"), live_rev, "STALE_QA_REVIEW"),
            ("confirmed_gate_id", ("confirmed_gate_id",), gate_id, "STALE_QA_REVIEW"),
            ("scope_snapshot_digest", ("scope_snapshot_digest", "context_digest"), live_ctx, "STALE_QA_REVIEW"),
        ):
            val = next((sobj[k].strip() for k in keys if isinstance(sobj.get(k), str) and sobj[k].strip()), "")
            if val and expected and val != expected:
                bad(code, f"{sname}.{field}", f"QA {field} {val!r} != live {expected!r}.", target=str(expected))
        cr = sobj.get("rules_version")
        if isinstance(cr, str) and cr.strip() and (cr.strip() != cur_rv or cr.strip() != exp_rv):
            bad("STALE_DOMAIN_RULES_VERSION", f"{sname}.rules_version", f"QA rules_version {cr!r} != active {exp_rv!r} (catalog {cur_rv!r}).",
                target=exp_rv)

    gate_binding = auth_gate.get("binding") if isinstance(auth_gate.get("binding"), dict) else {}
    if "scope_snapshot" in inputs:
        gate_binding = eff_ctx
    has_dom = isinstance(target_doc, dict) and (
        any(k in target_doc for k in ("domain_rules_version", "domain_assessments", "cross_domain_conditions", "scope_items"))
        or (isinstance(target_doc.get("scope"), Mapping) and bool(target_doc["scope"].get("scope_items")))
    )
    is_legacy = target_kind == "contract" and isinstance(target_doc,
        dict) and str(target_doc.get("lifecycle_state") or "").upper() == "APPROVED" and not has_dom
    if not report:
        bad("MISSING_DOMAIN_COVERAGE_EVIDENCE", "qa_review_result.qa_coverage_report", "Missing independent QA coverage report.",
            target=target_rel or target_kind)
        return _result(viols if strict else [], outcome="GAPS_FOUND", details=viols,
            domain_coverage_status="UNVERIFIED_LEGACY" if is_legacy else "FAILED", legacy_unverified=is_legacy, rules_version=cur_rv,
            target_digest=live_digest or "", gap_fingerprint=_gap_fp())
    if not qa_ev and inputs.get("qa_review_evidence") is not None:
        bad("EMPTY_QA_EVIDENCE", "qa_review_evidence", "Independent QA review must supply non-empty evidence.", target="qa-spec-review")

    for need, keys, code, field, label in (
        (bool(live_digest), ("target_digest", "contract_digest", "package_digest"), "MISSING_QA_DIGEST_BINDING", "target_digest", target_rel),
        (bool(live_rev), ("target_revision", "contract_revision"), "MISSING_QA_REVISION_BINDING", "target_revision", live_rev),
        (True, ("rules_version",), "MISSING_DOMAIN_RULES_VERSION", "rules_version", cur_rv),
        (bool(gate_id), ("confirmed_gate_id",), "MISSING_QA_GATE_BINDING", "confirmed_gate_id", gate_id),
        (bool(not gate_id and live_ctx), ("scope_snapshot_digest", "context_digest"), "MISSING_QA_CONTEXT_BINDING", "scope_snapshot_digest", live_ctx),
    ):
        if need and not any(isinstance(src.get(k), str) and src[k].strip() for src in (report, qa_review) for k in keys):
            bad(code, f"qa_coverage_report.{field}", f"QA coverage report must bind {field} ({label!r}).", target=str(label))

    def _ext_doms(entries: Any) -> set[str]:
        return {
            (e.strip() if isinstance(e, str) else e["domain_id"].strip())
            for e in (entries if isinstance(entries, list) else ())
            if (isinstance(e, str) and e.strip()) or (isinstance(e, dict) and e.get("applicability", "APPLICABLE") == "APPLICABLE" and isinstance(e.get("domain_id"), str) and e["domain_id"].strip())
        }
    author_declared = isinstance(target_doc, dict) and isinstance(target_doc.get("domain_assessments"), list)
    author_doms = (_ext_doms(target_doc["domain_assessments"]) if author_declared else set()) | _ext_doms(gate_binding.get("matched_domains")) | _ext_doms(eff_ctx.get("matched_domains"))
    raw_indep = report.get("independent_domains")
    qa_doms = _ext_doms(raw_indep) if isinstance(raw_indep, list) else set()
    if not isinstance(raw_indep, list):
        bad("MISSING_INDEPENDENT_DOMAINS", "qa_coverage_report.independent_domains", "Missing independent_domains list.", target="independent_domains")

    omitted = sorted(qa_doms - author_doms) if (author_declared or target_kind == "contract") else []
    for dom_id in omitted:
        bad("OMITTED_DOMAIN_DETECTED", "domain_assessments", f"QA found applicable domain {dom_id!r} omitted by Analyst.", target=dom_id,
            owner="sdd-analyst (sdd.specify)")

    union_doms = author_doms | qa_doms
    valid_refs = _collect_valid_target_refs(target_kind, target_rel, target_doc, uat_rel, uat_doc, gate_binding, eff_ctx, author_ev)
    exp_scope, exp_ob, exp_acc = _collect_expected_coverage_targets(target_kind, target_doc, uat_doc, gate_binding, eff_ctx)
    def _resolves(ref: str) -> bool:
        if ref in valid_refs:
            return True
        try:
            checked_regular_file(project_root, validate_rel_path(ref))
            return True
        except (OSError, ContractIOError):
            return False

    raw_items = report.get("coverage_items")
    if not isinstance(raw_items, list):
        bad("MISSING_COVERAGE_ITEMS", "qa_coverage_report.coverage_items", "QA coverage report must include coverage_items.", target="coverage_items")
        raw_items = []

    dims = ("confirmed_scope", "delivery_obligations", "cross_domain", "acceptance_mapping")
    dim_tot = {k: set() for k in dims}
    dim_pass = {k: set() for k in dims}
    dim_fail = {k: set() for k in dims}
    dom_tot = {d: set() for d in sorted(union_doms)}
    dom_pass = {d: set() for d in sorted(union_doms)}
    dom_fail = {d: set() for d in sorted(union_doms)}
    valid_dom_rules = {d: set() for d in union_doms}
    fail_dom_rules = {d: set() for d in union_doms}
    valid_xdom: set[str] = set()
    fail_xdom: set[str] = set()
    cov_keys = {"confirmed_scope": set(), "delivery_obligations": set(), "acceptance_mapping": set()}
    exp_maps = {"confirmed_scope": exp_scope, "delivery_obligations": exp_ob, "acceptance_mapping": exp_acc}
    opt_gaps: list[dict[str, Any]] = []
    deferred_it: list[dict[str, Any]] = []
    unauth_ob: list[dict[str, Any]] = []
    cond_ob: list[dict[str, Any]] = []

    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("item_id") or item.get("rule_id") or f"item-{idx}")
        rule_id = str(item.get("rule_id") or "").strip()
        scope_ref = str(item.get("scope_ref") or "").strip()
        dim = str(item.get("dimension") or "domain").strip()
        rep_sev = str(item.get("severity") or "REQUIRED").strip().upper()
        app = str(item.get("applicability") or "APPLICABLE").strip().upper()
        conc = str(item.get("conclusion") or "").strip().upper()
        trefs = [str(r).strip() for r in item["target_refs"] if isinstance(r, str) and r.strip()] if isinstance(item.get("target_refs"), list) else []
        basis = str(item.get("basis") or "").strip()
        na_reason = str(item.get("not_applicable_reason") or basis).strip()
        qa_ex = bool(item.get("qa_approved_exemption", False))
        item_doms = [str(d).strip() for d in (item.get("domain_ids") or ()) if isinstance(d, str) and d.strip()] if isinstance(item.get("domain_ids"),
            list) else []
        if isinstance(item.get("domain_id"), str) and item["domain_id"].strip() and item["domain_id"].strip() not in item_doms:
            item_doms.append(item["domain_id"].strip())

        cd_ent = cat_r2d.get(rule_id) if rule_id else None
        cx_ent = cat_xdom_by_id.get(rule_id) if rule_id else None
        is_req_d = bool(cd_ent and cd_ent[1].get("severity") == "REQUIRED" and cd_ent[0] in union_doms)
        is_req_x = bool(cx_ent and cx_ent.get("severity") == "REQUIRED" and set(cx_ent.get("domain_ids") or ()).issubset(union_doms))
        is_cat_req = is_req_d or is_req_x
        sev = "REQUIRED" if is_cat_req else rep_sev
        downgraded = is_cat_req and rep_sev != "REQUIRED"
        if downgraded:
            bad("SEVERITY_DOWNGRADE_REJECTED", f"qa_coverage_report.coverage_items[{idx}].severity",
                f"Catalog-REQUIRED {rule_id!r} cannot be downgraded to {rep_sev!r}.", target=rule_id)

        attr_ok = True
        if cd_ent and cd_ent[0] not in item_doms:
            attr_ok = False
            od = cd_ent[0]
            bad("WRONG_DOMAIN_ATTRIBUTION", f"qa_coverage_report.coverage_items[{idx}].domain_ids",
                f"Rule {rule_id!r} belongs to {od!r}, got {item_doms!r}.", target=rule_id)
            dom_tot.setdefault(od, set()).add(rule_id)
            dom_fail.setdefault(od, set()).add(rule_id)
            fail_dom_rules.setdefault(od, set()).add(rule_id)
        if cx_ent:
            ex_d = set(cx_ent.get("domain_ids") or ())
            if dim != "cross_domain" or (item_doms and not ex_d.issubset(set(item_doms))):
                attr_ok = False
                bad("WRONG_DIMENSION_ATTRIBUTION", f"qa_coverage_report.coverage_items[{idx}].dimension",
                    f"Cross-domain {rule_id!r} requires dimension='cross_domain' for {sorted(ex_d)}.", target=rule_id)
                dim_tot["cross_domain"].add(rule_id)
                dim_fail["cross_domain"].add(rule_id)
                fail_xdom.add(rule_id)

        if conc in {"DEFERRED", "UNAUTHORIZED", "CONDITIONAL_PENDING"} and not is_cat_req:
            bucket = deferred_it if conc == "DEFERRED" else (unauth_ob if conc == "UNAUTHORIZED" else cond_ob)
            bucket.append({"item_id": item_id, "rule_id": rule_id, "scope_ref": item.get("scope_ref"), "basis": basis})
            continue
        if sev == "OPTIONAL":
            if conc != "PASS":
                opt_gaps.append({"item_id": item_id, "rule_id": rule_id, "dimension": dim, "conclusion": conc, "basis": basis})
            continue

        if app == "NOT_APPLICABLE":
            ex_ok = qa_ex and bool(na_reason) and not _PLACEHOLDER_REASON_RE.fullmatch(na_reason)
            if ex_ok and attr_ok and not downgraded:
                if is_req_d and cd_ent:
                    valid_dom_rules.setdefault(cd_ent[0], set()).add(rule_id)
                if is_req_x:
                    valid_xdom.add(rule_id)
                if dim in cov_keys:
                    cov_keys[dim].update(_match_expected_keys(exp_maps[dim], scope_ref=scope_ref, rule_id=rule_id, item_id=item_id, target_refs=trefs))
                continue
            if not ex_ok:
                bad("UNVERIFIED_EXEMPTION", f"qa_coverage_report.coverage_items[{idx}]",
                    f"{item_id!r} NOT_APPLICABLE lacks basis and qa_approved_exemption=true.", target=rule_id or item_id)
            item_passed = False
        elif conc == "DISPUTED":
            bad("DISPUTED_COVERAGE_ITEM", f"qa_coverage_report.coverage_items[{idx}]", f"{item_id!r} remains DISPUTED.", target=rule_id or item_id,
                owner="sdd-analyst (sdd.specify)")
            item_passed = False
        elif conc == "PASS":
            if not trefs or not basis:
                bad("EMPTY_COVERAGE_EVIDENCE", f"qa_coverage_report.coverage_items[{idx}]", f"{item_id!r} claimed PASS without target_refs and basis.",
                    target=rule_id or item_id)
                item_passed = False
            elif unresolved := [r for r in trefs if not _resolves(r)]:
                bad("UNRESOLVED_COVERAGE_TARGET_REF", f"qa_coverage_report.coverage_items[{idx}].target_refs",
                    f"{item_id!r} unresolved target_refs: {unresolved}.", target=unresolved[0])
                item_passed = False
            else:
                item_passed = attr_ok and not downgraded
        else:
            bad("COVERAGE_GAP", f"qa_coverage_report.coverage_items[{idx}]", f"Required {item_id!r} failed: conclusion={conc!r} ({basis or 'missing'}).",
                target=rule_id or item_id, owner="sdd-analyst (sdd.specify)")
            item_passed = False

        if dim in dim_tot:
            dim_tot[dim].add(item_id)
            (dim_pass if item_passed else dim_fail)[dim].add(item_id)
        if dim == "domain" or item_doms:
            for d_id in (item_doms or ([cd_ent[0]] if cd_ent else [])):
                dom_tot.setdefault(d_id, set()).add(item_id)
                (dom_pass if item_passed else dom_fail).setdefault(d_id, set()).add(item_id)
        if item_passed:
            if is_req_d and cd_ent:
                valid_dom_rules.setdefault(cd_ent[0], set()).add(rule_id)
            if is_req_x:
                valid_xdom.add(rule_id)
            if dim in cov_keys:
                cov_keys[dim].update(_match_expected_keys(exp_maps[dim], scope_ref=scope_ref, rule_id=rule_id, item_id=item_id, target_refs=trefs))
        else:
            if is_req_d and cd_ent:
                fail_dom_rules.setdefault(cd_ent[0], set()).add(rule_id)
            if is_req_x:
                fail_xdom.add(rule_id)

    for d_id in sorted(union_doms):
        for rule in ((cat_doms.get(d_id) or {}).get("rules") or ()):
            rid = rule["rule_id"]
            if rule.get("severity") == "REQUIRED" and rid not in valid_dom_rules.get(d_id, set()) and rid not in fail_dom_rules.get(d_id, set()):
                dom_tot.setdefault(d_id, set()).add(rid)
                dom_fail.setdefault(d_id, set()).add(rid)
                bad("MISSING_DOMAIN_RULE_CHECK", f"qa_coverage_report.domains.{d_id}",
                    f"Required rule {rid!r} ({rule['title']}) not evaluated for {d_id!r}.", target=rid)
    for xr in cat_xdom:
        xr_d = set(xr.get("domain_ids") or ())
        if xr.get("severity") == "REQUIRED" and xr_d and xr_d.issubset(union_doms):
            xrid = xr["rule_id"]
            if xrid not in valid_xdom and xrid not in fail_xdom:
                dim_tot["cross_domain"].add(xrid)
                dim_fail["cross_domain"].add(xrid)
                bad("MISSING_CROSS_DOMAIN_RULE_CHECK", f"qa_coverage_report.cross_domain.{xrid}",
                    f"Required cross-domain rule {xrid!r} not evaluated for {sorted(xr_d)}.", target=xrid)

    for dim_k, code, pfx in (
        ("confirmed_scope", "MISSING_SCOPE_COVERAGE_CHECK", "MISSING_SCOPE"),
        ("delivery_obligations", "MISSING_OBLIGATION_COVERAGE_CHECK", "MISSING_OBLIGATION"),
        ("acceptance_mapping", "MISSING_ACCEPTANCE_COVERAGE_CHECK", "MISSING_ACCEPTANCE"),
    ):
        for key in sorted(exp_maps[dim_k]):
            if key not in cov_keys[dim_k]:
                mid = f"{pfx}:{key}"
                dim_tot[dim_k].add(mid)
                dim_fail[dim_k].add(mid)
                bad(code, f"qa_coverage_report.{dim_k}", f"Expected {dim_k} item {key!r} missing passing QA coverage check.", target=key)

    if isinstance(report.get("critical_open_count"), int) and report["critical_open_count"] > 0:
        bad("UNRESOLVED_CRITICAL_DECISION", "qa_coverage_report.critical_open_count", f"{report['critical_open_count']} unresolved critical item(s).",
            target="critical_open_count", owner="sdd-analyst (sdd.specify)")
    if isinstance(report.get("unresolved_conflicts"), list) and report["unresolved_conflicts"]:
        bad("UNRESOLVED_DOMAIN_CONFLICT", "qa_coverage_report.unresolved_conflicts", f"Unresolved conflicts: {report['unresolved_conflicts']}.",
            target="unresolved_conflicts", owner="sdd-analyst (sdd.specify)")

    summary: dict[str, Any] = {d: _format_coverage_metric(len(dim_pass[d] - dim_fail[d]), len(dim_tot[d])) for d in dims}
    summary["domains"] = {d: _format_coverage_metric(len(dom_pass.get(d, set()) - dom_fail.get(d, set())),
        len(dom_tot.get(d, set()))) for d in sorted(dom_tot)}
    fail_dims = [k for k, m in (*((d, summary[d]) for d in dims), *summary["domains"].items()) if m["status"] == "FAIL"]
    is_gap = bool(viols or fail_dims)
    decisions = _conditions().applicable_rules(target_doc or {}, {"domains": list(cat_doms.values()),
        "cross_domain_rules": cat_xdom, "rules_version": cur_rv}, union_doms, raw_items)
    if inputs.get("acceptance_version"):
        for decision in decisions:
            if decision["status"] in {"FAILED", "UNRESOLVED"}:
                bad("UNRESOLVED_APPLICABILITY", decision["rule_id"], "Evaluate the rule or justify its scoped exemption.")
                is_gap = True
    extra = dict(rule_decisions=decisions, rules_version=cur_rv, target_digest=live_digest or "", coverage_summary=summary, optional_gaps=opt_gaps, deferred_items=deferred_it,
        unauthorized_obligations=unauth_ob, conditional_obligations=cond_ob, gap_fingerprint=_gap_fp(fail_dims) if is_gap else "")
    if is_gap:
        return _result(viols if strict else [], outcome="GAPS_FOUND", details=viols, domain_coverage_status="FAILED", omitted_domains=omitted, **extra)
    if target_kind == "refactor":
        extra.update(package_id=target_doc["package_id"], revision=target_doc["revision"], package_path=target_rel,
                     scope=target_doc["scope"])
    return _result([], outcome="VALID", domain_coverage_status="VERIFIED", omitted_domains=[], **extra)


_CLEANUP_PROTECTED_PREFIXES = (
    ".sdd/contracts/",
    ".sdd/governance.json",
    ".sdd/workflows/runs/",
)


def _is_cleanup_protected(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").removeprefix("./").casefold()
    return any(norm == p.rstrip("/") or norm.startswith(p) for p in _CLEANUP_PROTECTED_PREFIXES)


def _git_status_paths(project_root: Path) -> tuple[bool, list[str], str]:
    import subprocess

    status = subprocess.run(
        ["git", "-C", str(project_root), "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        capture_output=True,
        check=False,
    )
    if status.returncode != 0:
        return False, [], "Git working tree status check failed."
    _import_data_contracts()
    from cleanup_check import dirty_paths

    raw = status.stdout.decode("utf-8", errors="replace")
    return True, dirty_paths(raw, ignore_decisions=True), ""


def cleanup_plan_check(project_root: Path, *, inputs: Mapping[str, Any]) -> dict[str, Any]:
    """Check Cleanup pre_apply drift or post_apply scope."""
    import subprocess
    phase = str(inputs.get("phase") or "pre_apply").strip().lower()
    if phase not in {"pre_apply", "post_apply"}:
        return _result([_violation("INVALID_CLEANUP_PHASE", "phase", f"Unknown phase {phase!r}.")], outcome="PLAN_DRIFTED",
            reason=f"Unknown phase {phase!r}.")
    def drift(**details):
        errors = [_violation("CLEANUP_PLAN_DRIFT", "expected_base_commit", details["reason"])] if phase == "post_apply" else []
        return _result(errors, outcome="PLAN_DRIFTED", **details)

    exp_commit = str(inputs.get("expected_base_commit") or "").strip()
    if not exp_commit:
        return drift(reason="Missing expected_base_commit.")
    planned = [validate_rel_path(p) for p in _coerce_str_list(inputs.get("planned_paths"), "planned_paths")]
    if prot := sorted(p for p in planned if _is_cleanup_protected(p)):
        return _result([_violation("CLEANUP_PROTECTED_PATH", p, f"Protected path {p!r}.") for p in prot], outcome="PLAN_DRIFTED",
            expected_base_commit=exp_commit, protected_paths=prot, reason=f"Protected: {', '.join(prot)}.")
    try:
        head = subprocess.run(["git", "-C", str(project_root), "rev-parse", "--verify", "--quiet", "HEAD"], capture_output=True, check=False)
        if head.returncode != 0:
            return drift(reason="Repository lacks committed HEAD.")
        cur_commit = head.stdout.decode("ascii", errors="replace").strip()
        if cur_commit != exp_commit:
            return drift(expected_base_commit=exp_commit, current_base_commit=cur_commit,
                reason=f"HEAD moved {exp_commit} -> {cur_commit}.")
        ok, dirty, err = _git_status_paths(project_root)
        if not ok:
            return drift(expected_base_commit=exp_commit, current_base_commit=cur_commit, reason=err)
        if phase == "pre_apply":
            return drift(expected_base_commit=exp_commit, current_base_commit=cur_commit, dirty=dirty,
                reason="Working tree dirty.") if dirty else _result([], outcome="PLAN_VALID", expected_base_commit=exp_commit,
                current_base_commit=cur_commit, planned_paths=planned)
        if not planned:
            return _result([_violation("MISSING_PLANNED_PATHS", "planned_paths", "post_apply requires planned_paths.")], outcome="SCOPE_VIOLATION",
                expected_base_commit=exp_commit, current_base_commit=cur_commit, unexpected_paths=dirty, reason="Missing planned_paths.")
        pset = set(planned)
        if unexp := sorted(p for p in dirty if p not in pset or _is_cleanup_protected(p)):
            return _result([_violation("CLEANUP_SCOPE_VIOLATION", p, f"Out-of-plan path {p!r}.") for p in unexp], outcome="SCOPE_VIOLATION",
                expected_base_commit=exp_commit, current_base_commit=cur_commit, planned_paths=planned, unexpected_paths=unexp, reason=f"Out-of-plan: {', '.join(unexp)}.")
        if untouched := sorted(pset - set(dirty)):
            return _result([_violation("CLEANUP_INCOMPLETE", p, "Planned cleanup has no observable change.") for p in untouched],
                           outcome="SCOPE_VIOLATION", planned_paths=planned, touched_paths=dirty)
        return _result([], outcome="CLEAN_SCOPE_VERIFIED", expected_base_commit=exp_commit, current_base_commit=cur_commit, planned_paths=planned,
            touched_paths=dirty)
    except OSError as exc:
        return drift(reason=f"Git check failed: {exc}")


def _emit_json(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)

    def add(name: str, hlp: str, *opts: tuple[tuple[str, ...], dict[str, Any]]) -> None:
        sp = subs.add_parser(name, help=hlp)
        sp.add_argument("--project-root", help="Project root directory")
        sp.add_argument("--json", action="store_true", required=True, help="Emit JSON output")
        for flags, kw in opts:
            sp.add_argument(*flags, **kw)

    rep = {"action": "append", "default": []}
    rep_n = {"action": "append", "default": None}
    flag = {"action": "store_true"}
    kinds_r = ["governance", "tasks", "uat", "contract", "domain-rules", "acceptance", "research", "explore", "refactor", "bug", "cleanup"]
    kinds_u = ["governance", "tasks", "uat", "contract", "research", "explore", "refactor", "bug", "cleanup"]

    add("validate-contract", "Validate contract.json and uat.json.",
        (("--contract",), {"required": True}), (("--uat",), {}), (("--previous",), {}), (("--no-verify-digests",), flag))
    add("verify-authorization", "Verify human decision authority and digests.",
        (("--decision",), {"required": True}), (("--required-kind",), {"choices": sorted(DECISION_KINDS)}),
        (("--object-id",), {}), (("--version",), {}), (("--contract-id",), {}), (("--contract-revision",), {}),
        (("--scope",), rep), (("--signoff-granularity",), {"choices": sorted(SIGNOFF_GRANULARITY_RANK)}),
        (("--prerequisite",), rep), (("--now",), {}), (("--no-verify-digests",), flag))
    add("check-engineering-governance", "Validate .sdd/governance.json and decisions.",
        (("--compare",), flag), (("--require-ratified",), flag), (("--approved-decision",), {}), (("--require-approved-decision",), flag))
    add("find-experiment-evidence", "Find Explore candidates in tests/explore.",
        (("--target-ref",), {"action": "append", "required": True}))
    add("check-ownership", "Check ownership against roles.json.",
        (("--actor",), {"required": True}), (("--role",), {}), (("--mode",), {}), (("--path",), {"required": True}),
        (("--operation",), {"default": "write", "choices": ["read", "write", "append", "delete"]}),
        (("--asset-category",), {}), (("--artifact-kind",), {}), (("--field",), {}), (("--contract-state",), {}),
        (("--human-approved",), {"dest": "human_approved", "action": "store_true", "default": None}),
        (("--no-human-approved",), {"dest": "human_approved", "action": "store_false"}),
        (("--has-assignment",), {"dest": "has_assignment", "action": "store_true", "default": None}),
        (("--no-assignment",), {"dest": "has_assignment", "action": "store_false"}),
        (("--approved-path",), rep_n))
    add("check-evidence", "Validate evidence freshness and binding.",
        (("--evidence",), {"required": True}), (("--product-version",), {}), (("--contract-id",), {}),
        (("--contract-revision",), {}), (("--target-ref",), rep), (("--expected-os",), {}), (("--expected-runtime",), {}),
        (("--require-before-after",), flag), (("--require-runnable-demo",), flag), (("--check-promotion",), flag),
        (("--no-verify-files",), flag))
    add("check-state", "Validate 3D state and READY_FOR_ACCEPTANCE exit.",
        (("--state",), {"required": True}), (("--baseline",), {}), (("--verify-files",), {"action": "store_true", "default": True}))
    add("check-deliver-exit", "Read-only Deliver exit check.")
    add("check-accept-repair-exit", "Read-only Accept repair verification check.")
    add("check-accept-entry-readiness", "Read-only Accept entry check.", (("--prepare",), {}), (("--engineering-exit-path",), {}))
    add("check-accept-exit", "Read-only Accept closeout check.")
    add("check-tasks", "Validate tasks.json DAG, assignment, completion.",
        (("--tasks",), {"required": True}), (("--mode",), {"default": "graph", "choices": ["graph", "assignment", "completion"]}),
        (("--assign",), rep), (("--exclude",), rep), (("--completed",), rep), (("--work-kind",), {}),
        (("--explore-dir",), {}), (("--product-version",), {}), (("--contract-id",), {}), (("--contract-revision",), {}),
        (("--evidence",), rep), (("--written-path",), rep), (("--research-conclusion",), rep),
        (("--authorized-ref",), rep), (("--excluded-ref",), rep), (("--disallow-uat-tasks",), flag))
    add("check-traceability", "Validate cross-version IDs and traceability.",
        (("--bundle",), {"required": True}), (("--no-verify-digests",), flag))
    add("read-artifact", "Read and project JSON data contract.",
        (("--kind",), {"required": True, "choices": kinds_r}), (("--path",), {"default": ""}),
        (("--id",), rep_n), (("--story-id",), rep_n), (("--req-id",), rep_n), (("--sc-id",), rep_n),
        (("--obligation-id",), rep_n), (("--anchor",), rep_n), (("--scope-id",), rep_n), (("--domain-id",), rep_n),
        (("--requirement-type",), rep_n), (("--authorized-ref",), rep_n), (("--excluded-ref",), rep_n),
        (("--requirement-ref",), rep_n), (("--prototype-ref",), rep_n), (("--no-deps",), flag), (("--no-summary",), flag))
    add("check-qa-coverage", "Validate independent QA domain coverage.",
        (("--target-kind",), {"default": "contract", "choices": ["contract", "research", "refactor", "bug", "architecture"]}),
        (("--contract",), {"default": ""}), (("--package",), {"default": ""}), (("--qa-report",), {"default": None}),
        (("--effective-context",), {}), (("--evidence",), rep))
    add("update-artifact", "Apply controlled atomic JSON artifact update.",
        (("--kind",), {"required": True, "choices": kinds_u}), (("--path",), {"required": True}),
        (("--actor",), {"required": True}), (("--role",), {}), (("--mode",), {}), (("--patch",), {}),
        (("--patch-file",), {}), (("--expected-digest",), {}), (("--expected-revision",), {}),
        (("--create",), flag), (("--assigned-task",), rep_n), (("--run-id",), {}), (("--request-id",), {}), (("--authorization",), {}))
    return parser


def main(argv: list[str] | None = None) -> int:
    sys.dont_write_bytecode = True
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return 0 if code == 0 else 2

    try:
        root = resolve_project_root(args.project_root)
        if args.command == "validate-contract":
            contract_file = checked_cli_file(root, args.contract)
            contract_data = load_strict_json(contract_file)
            try:
                contract_rel = contract_file.relative_to(root).as_posix()
            except ValueError:
                contract_rel = args.contract
            uat_data = None
            if args.uat:
                uat_file = checked_cli_file(root, args.uat)
                if uat_file.suffix.lower() != ".json":
                    raise ContractIOError(
                        f"LEGACY_DATA_PROTOCOL: --uat {args.uat!r} must be a structured .json file (uat.json)."
                    )
                uat_data = load_strict_json(uat_file)
            prev = load_strict_json(checked_cli_file(root, args.previous)) if args.previous else None
            payload = validate_contract(
                root,
                contract_data,
                uat_data=uat_data,
                previous_contract=prev,
                verify_digests=not args.no_verify_digests,
                contract_path=contract_rel,
            )
        elif args.command == "verify-authorization":
            decision_data = load_strict_json(checked_cli_file(root, args.decision))
            prereqs = tuple(
                load_strict_json(checked_cli_file(root, p)) for p in args.prerequisite
            )
            now_dt = None
            if args.now:
                now_dt = _parse_rfc3339(args.now)
                if now_dt is None:
                    raise ContractIOError(f"Invalid --now RFC 3339 timestamp: {args.now!r}")
            payload = verify_authorization(
                root,
                decision_data,
                required_kind=args.required_kind,
                object_id=args.object_id,
                version=args.version,
                contract_id=args.contract_id,
                contract_revision=args.contract_revision,
                requested_scope=tuple(args.scope),
                signoff_granularity=args.signoff_granularity,
                prerequisites=prereqs,
                now=now_dt,
                verify_digests=not args.no_verify_digests,
            )
        elif args.command == "check-engineering-governance":
            expected = os.getenv("SDD_EXPECTED_ENGINEERING_GOVERNANCE") if args.compare else None
            if args.compare and not (expected and DIGEST_RE.fullmatch(expected)):
                raise ContractIOError("Missing or invalid initial engineering governance fingerprint.")
            approved_rel = Path(args.approved_decision).as_posix() if args.approved_decision else None
            payload = check_engineering_governance(
                root,
                expected=expected,
                approved_decision_path=approved_rel,
                require_approved_decision=args.require_approved_decision, require_ratified=args.require_ratified,
            )
        elif args.command == "find-experiment-evidence":
            payload = find_experiment_evidence(root, target_refs=tuple(args.target_ref))
        elif args.command == "check-ownership":
            matrix = load_ownership_matrix(root)
            payload = check_ownership(
                matrix,
                actor=args.actor,
                path=args.path,
                operation=args.operation,
                asset_category=args.asset_category,
                artifact_kind=args.artifact_kind,
                field=args.field,
                contract_state=args.contract_state,
                role=args.role,
                mode=args.mode,
                human_approved=args.human_approved,
                has_assignment=args.has_assignment,
                approved_paths=args.approved_path,
                roles_registry=load_roles_raw(root),
            )
        elif args.command == "check-evidence":
            evidence_data = load_strict_json(checked_cli_file(root, args.evidence))
            payload = check_evidence(
                root,
                evidence_data,
                product_version=args.product_version,
                contract_id=args.contract_id,
                contract_revision=args.contract_revision,
                expected_target_refs=tuple(args.target_ref),
                expected_os=args.expected_os,
                expected_runtime=args.expected_runtime,
                require_before_after=args.require_before_after,
                require_runnable_demo=args.require_runnable_demo,
                check_promotion=args.check_promotion,
                verify_files=not args.no_verify_files,
            )
        elif args.command == "check-state":
            state_data = load_strict_json(checked_cli_file(root, args.state))
            baseline = load_strict_json(checked_cli_file(root, args.baseline)) if args.baseline else None
            payload = check_state(root, state_data, verify_files=args.verify_files, deliver_baseline=baseline)
        elif args.command == "check-deliver-exit":
            payload = check_deliver_exit(root)
        elif args.command == "check-accept-repair-exit":
            payload = check_accept_repair_exit(root)
        elif args.command == "check-accept-entry-readiness":
            entry_inputs: dict[str, Any] = {}
            if args.prepare:
                entry_inputs["prepare"] = load_strict_json(checked_cli_file(root, args.prepare))
            if args.engineering_exit_path:
                entry_inputs["engineering_exit_path"] = args.engineering_exit_path
            payload = check_accept_entry_readiness(root, inputs=entry_inputs or None)
        elif args.command == "check-accept-exit":
            payload = check_accept_exit(root)
        elif args.command == "check-tasks":
            conclusions_arg: dict[str, str] | None = None
            if args.research_conclusion:
                conclusions_arg = {}
                for entry in args.research_conclusion:
                    if "=" not in entry:
                        raise ContractIOError(f"Invalid --research-conclusion {entry!r}; expected TID=CONCLUSION.")
                    k, v = entry.split("=", 1)
                    conclusions_arg[k.strip()] = v.strip()
            payload = check_tasks(
                root,
                args.tasks,
                mode=args.mode,
                assigned_tasks=list(args.assign) if args.assign else None,
                excluded_tasks=list(args.exclude),
                completed_tasks=list(args.completed),
                work_kind=args.work_kind,
                explore_dir=args.explore_dir,
                product_version=args.product_version,
                contract_id=args.contract_id,
                contract_revision=args.contract_revision,
                evidence_records=list(args.evidence),
                written_paths=list(args.written_path),
                research_conclusions=conclusions_arg,
                authorized_refs=list(args.authorized_ref) if args.authorized_ref else None,
                excluded_refs=list(args.excluded_ref) if args.excluded_ref else None,
            )
        elif args.command == "check-traceability":
            bundle_data = load_strict_json(checked_cli_file(root, args.bundle))
            payload = check_traceability(root, bundle_data, verify_digests=not args.no_verify_digests)
        elif args.command == "read-artifact":
            dc = _import_data_contracts()
            payload = dc.standalone_read_artifact(
                root,
                artifact_kind=args.kind,
                rel_path=args.path,
                ids=args.id,
                include_dependencies=not args.no_deps,
                authorized_refs=args.authorized_ref,
                excluded_refs=args.excluded_ref,
                requirement_refs=args.requirement_ref,
                prototype_refs=args.prototype_ref,
                story_ids=args.story_id,
                req_ids=args.req_id,
                sc_ids=args.sc_id,
                obligation_ids=args.obligation_id,
                anchors=args.anchor,
                scope_ids=args.scope_id,
                domain_ids=args.domain_id,
                requirement_types=args.requirement_type,
                include_summary=not args.no_summary,
            )
        elif args.command == "check-qa-coverage":
            qa_review_obj = load_strict_json(checked_cli_file(root, args.qa_report)) if args.qa_report else {"outcome": "PASS"}
            ec_obj = load_strict_json(checked_cli_file(root, args.effective_context)) if args.effective_context else {}
            payload = validate_qa_coverage(
                root,
                inputs={
                    "target_kind": args.target_kind,
                    "contract_path": args.contract,
                    "package_path": args.package,
                    "qa_review_result": qa_review_obj,
                    "qa_review_evidence": list(args.evidence) if args.evidence else None,
                    "effective_context": ec_obj,
                    "require_coverage_report": True,
                    "strict": True,
                },
            )
        elif args.command == "update-artifact":
            dc = _import_data_contracts()
            if bool(args.patch) == bool(args.patch_file):
                raise ContractIOError("Provide exactly one of --patch or --patch-file.")
            if args.patch_file:
                patch_obj = load_strict_json(checked_cli_file(root, args.patch_file))
            else:
                patch_obj = dc.load_strict_json_bytes(args.patch.encode("utf-8"), "--patch")
            if not isinstance(patch_obj, dict):
                raise ContractIOError("Patch payload must be a JSON object.")
            exp_rev: int | str | None = args.expected_revision
            if exp_rev is not None and args.kind == "tasks":
                try:
                    exp_rev = int(exp_rev)
                except ValueError as exc:
                    raise ContractIOError(f"--expected-revision for tasks must be an integer: {exp_rev!r}") from exc
            payload = dc.standalone_update_artifact(
                root,
                artifact_kind=args.kind,
                rel_path=args.path,
                actor=args.actor,
                role=args.role,
                mode=args.mode,
                patch=patch_obj,
                expected_digest=args.expected_digest,
                expected_revision=exp_rev,
                create=args.create,
                assigned_tasks=args.assigned_task,
                run_id=args.run_id,
                request_id=args.request_id,
                authorization_path=args.authorization,
            )
        else:  # pragma: no cover
            raise ContractIOError(f"Unsupported command: {args.command}")
    except (OSError, UnicodeDecodeError, ContractIOError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    _emit_json(payload)
    return 0 if payload["valid"] else 1


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
