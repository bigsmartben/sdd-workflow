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
from pathlib import Path, PureWindowsPath
from typing import Any, NoReturn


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


def _load_get_repo_root():
    return _import_common().get_repo_root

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
OBLIGATION_ID_RE = re.compile(r"^OBL-[0-9]{3,}$")
DOMAIN_ID_RE = re.compile(r"^DOM-[A-Z0-9-]+$")
XCOND_ID_RE = re.compile(r"^(?:XCOND|XDOM)-[0-9]{3,}$")
OPEN_DEC_ID_RE = re.compile(r"^OPEN-[0-9]{3,}$")
CLR_ID_RE = re.compile(r"^CLR-[0-9]{3,}$")
_EXTERNAL_STABLE_REF_RE = re.compile(r"^(?:F|EXP|REF|DEC|TST|EVD)-[0-9]{3,}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
RFC3339_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})$"
)
DOMAIN_OUTCOME_RE = re.compile(r"^(?!(?:CALL|INVOKE|GOTO|RUN)_)[A-Z][A-Z0-9_]*$")
ROUTING_OUTCOME_PREFIX_RE = re.compile(r"^(?:CALL|INVOKE|GOTO|RUN)_")
FORBIDDEN_ROUTING_KEYS = frozenset(
    {"next_skill", "next_command", "next_step", "dispatch", "invoke", "target_skill"}
)
CONTRACT_LIFECYCLE_STATES = frozenset(
    {"DRAFT", "IN_REVIEW", "APPROVED", "SUPERSEDED", "ABANDONED"}
)
DECISION_KINDS = frozenset(
    {
        "REQUIREMENT_CONFIRMATION",
        "REVIEW_APPROVAL",
        "DELIVERY_AUTHORIZATION",
        "FIX_AUTHORIZATION",
        "ACCEPTANCE_SIGNOFF",
        "REFACTOR_AUTHORIZATION",
        "GOVERNANCE_DECISION",
    }
)
VERIFIED_GATE_SELECTION_CHANNELS = frozenset({"native_select", "text_code", "human_cli"})
GATE_ATTESTATION_METHOD = "sshsig_allowed_signers"
GATE_ATTESTATION_NAMESPACE = "sdd-workflow-gate-v1"
DECISION_VERDICTS = frozenset(
    {"APPROVE", "PARTIAL_APPROVE", "REJECT", "REQUEST_CHANGES", "DEFER", "ABANDON"}
)
ACTOR_KINDS = frozenset({"human", "agent", "script", "ci", "automation"})
TRUST_LEVELS = frozenset({"verified_human", "unverified", "automated", "silent_default"})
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
        {"VERIFIED", "READY_FOR_REACCEPTANCE", "ACCEPTED", "FIX_REQUIRED", "NO_FIX_REQUIRED", "PARTIAL", "PAUSED", "BLOCKED", "NEEDS_CLARIFICATION", "NEEDS_PREREQUISITES", "NEEDS_EVIDENCE", "NEEDS_DECISION"}
    ),
    "refactor": frozenset(
        {"REFACTOR_VERIFIED", "PHASE_COMPLETED", "ALREADY_SATISFIED", "REGRESSION_DETECTED", "TARGET_NOT_MET", "BLOCKED", "NEEDS_EVIDENCE", "NEEDS_DECISION"}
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


def _violation(
    code: str,
    path: str,
    message: str,
    *,
    target_id: str | None = None,
    missing: str | None = None,
    repair_owner: str | None = None,
) -> dict[str, str]:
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


def _is_symlink_or_reparse(path: Path) -> bool:
    info = path.lstat()
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(
        stat.S_ISLNK(info.st_mode)
        or (reparse_flag and (getattr(info, "st_file_attributes", 0) & reparse_flag))
    )


def validate_rel_path(name: Any) -> str:
    if not isinstance(name, str) or not name:
        raise ContractIOError(f"Expected a non-empty project-relative path: {name!r}")
    if PureWindowsPath(name).anchor or Path(name).is_absolute():
        raise ContractIOError(f"Expected a project-relative path, not absolute: {name!r}")
    if "\\" in name or ":" in name:
        raise ContractIOError(f"Unsafe path separators in {name!r}")
    parts = name.split("/")
    if any(part in {"", ".", ".."} or part.rstrip(" .") != part for part in parts):
        raise ContractIOError(f"Unsafe path segment in {name!r}")
    return name


def checked_regular_file(root: Path, rel_path: str) -> Path:
    validate_rel_path(rel_path)
    current = root
    if _is_symlink_or_reparse(current):
        raise ContractIOError(f"Project root is a symlink: {current}")
    parts = rel_path.split("/")
    for part in parts[:-1]:
        current = current / part
        if _is_symlink_or_reparse(current):
            raise ContractIOError(f"Linked directory in path: {rel_path}")
        if not stat.S_ISDIR(current.lstat().st_mode):
            raise ContractIOError(f"Expected directory before {rel_path}")
    target = current / parts[-1]
    if _is_symlink_or_reparse(target):
        raise ContractIOError(f"Linked file is not allowed: {rel_path}")
    mode = target.lstat().st_mode
    if not stat.S_ISREG(mode):
        raise ContractIOError(f"Expected regular file: {rel_path}")
    resolved_root = root.resolve()
    resolved_target = target.resolve()
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise ContractIOError(f"Path escapes project root: {rel_path}") from exc
    return target


def checked_cli_file(project_root: Path, raw_path: str) -> Path:
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        return checked_regular_file(project_root, validate_rel_path(candidate.as_posix()))
    try:
        rel = candidate.relative_to(project_root)
    except ValueError:
        if not candidate.exists() and not candidate.is_symlink():
            raise ContractIOError(f"Input file not found: {raw_path}")
        if _is_symlink_or_reparse(candidate):
            raise ContractIOError(f"Linked file is not allowed: {raw_path}")
        if not stat.S_ISREG(candidate.lstat().st_mode):
            raise ContractIOError(f"Expected regular file: {raw_path}")
        return candidate
    return checked_regular_file(project_root, validate_rel_path(rel.as_posix()))


def _unique_json_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise ContractIOError(f"Duplicate JSON key: {key!r}")
        seen[key] = value
    return seen


def _reject_json_constant(value: str) -> NoReturn:
    raise ContractIOError(f"Non-standard JSON constant is not allowed: {value}")


def load_strict_json(path: Path) -> Any:
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        return json.loads(
            text,
            object_pairs_hook=_unique_json_pairs,
            parse_constant=_reject_json_constant,
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractIOError(f"Cannot parse JSON file {path}: {exc}") from exc


def sha256_digest(path: Path) -> str:
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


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
    root = _load_get_repo_root()(Path(__file__))
    if _is_symlink_or_reparse(root):
        raise ContractIOError(f"Project root must not be a symlink: {root}")
    return root


def load_ownership_matrix(project_root: Path) -> dict[str, Any]:
    installed = project_root / ".sdd" / "contracts" / "asset-ownership.json"
    if installed.exists() or installed.is_symlink():
        path = checked_regular_file(project_root, ".sdd/contracts/asset-ownership.json")
        data = load_strict_json(path)
    else:
        repo_contracts = Path(__file__).resolve().parents[2] / "contracts"
        path = checked_regular_file(repo_contracts, "asset-ownership.json")
        data = load_strict_json(path)
    if not isinstance(data, dict) or "capabilities" not in data:
        raise ContractIOError("Invalid asset-ownership.json structure")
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
        violations.append(_violation(missing_code, field_path, f"{field_path} must be a non-empty digest map."))
        return
    for rel_path, expected in digests.items():
        if not isinstance(expected, str) or not DIGEST_RE.fullmatch(expected):
            violations.append(
                _violation(mismatch_code, f"{field_path}.{rel_path}", f"Invalid SHA-256 digest format for {rel_path!r}.")
            )
            continue
        try:
            target = checked_regular_file(project_root, rel_path)
            raw = target.read_bytes()
        except (OSError, ContractIOError) as exc:
            violations.append(
                _violation(missing_code, rel_path, f"Bound artifact {rel_path!r} missing or unsafe: {exc}")
            )
            continue
        if len(raw) == 0:
            violations.append(
                _violation(missing_code, rel_path, f"Bound artifact {rel_path!r} is empty.")
            )
            continue
        if loaded_bytes is not None:
            loaded_bytes[rel_path] = raw
        actual = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        if actual != expected:
            violations.append(
                _violation(
                    mismatch_code,
                    rel_path,
                    f"Content digest mismatch for {rel_path!r}: expected {expected}, got {actual}.",
                )
            )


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
        violations.append(_violation("INVALID_UAT_SCHEMA", path_label, "UAT payload must be a JSON object."))
        return seen_uats
    if uat_data.get("schema_version") != dc.UAT_SCHEMA_VERSION:
        violations.append(
            _violation(
                "UNSUPPORTED_CONTRACT_VERSION",
                f"{path_label}.schema_version",
                f"UAT schema_version must be {dc.UAT_SCHEMA_VERSION!r}, got {uat_data.get('schema_version')!r}.",
            )
        )
    if uat_data.get("artifact") != "uat-expectation":
        violations.append(_violation("INVALID_UAT_SCHEMA", f"{path_label}.artifact", "UAT artifact must equal 'uat-expectation'."))
    if uat_data.get("contract_id") != contract_id or uat_data.get("contract_revision") != revision:
        violations.append(
            _violation(
                "WRONG_VERSION_REFERENCE",
                path_label,
                f"UAT binding ({uat_data.get('contract_id')}, {uat_data.get('contract_revision')}) does not match contract ({contract_id}, {revision}).",
            )
        )
    for forbidden in sorted(FORBIDDEN_UAT_EXECUTION_FIELDS.intersection(uat_data)):
        violations.append(
            _violation("UAT_CONTAINS_EXECUTION_STATE", f"{path_label}.{forbidden}", f"UAT expectation contract must not contain {forbidden!r}.")
        )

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
        violations.append(_violation(sv["code"], f"{path_label}:{spath}", sv["message"]))

    scenarios = uat_data.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        violations.append(_violation("MISSING_UAT_SCENARIOS", f"{path_label}.scenarios", "UAT must declare at least one scenario."))
        return seen_uats

    known_reqs = contract_ids["stories"] | contract_ids["requirements"] | contract_ids["success_criteria"]
    for idx, scenario in enumerate(scenarios):
        sp = f"{path_label}.scenarios[{idx}]"
        if not isinstance(scenario, dict):
            violations.append(_violation("INVALID_UAT_SCHEMA", sp, "Scenario must be an object."))
            continue
        for forbidden in sorted(FORBIDDEN_UAT_EXECUTION_FIELDS.intersection(scenario)):
            violations.append(
                _violation("UAT_CONTAINS_EXECUTION_STATE", f"{sp}.{forbidden}", f"Scenario must not contain execution/signoff field {forbidden!r}.")
            )
        uat_id = scenario.get("uat_id")
        if not isinstance(uat_id, str) or not UAT_RE.fullmatch(uat_id):
            violations.append(_violation("INVALID_ID", f"{sp}.uat_id", f"Invalid UAT ID: {uat_id!r}."))
        elif uat_id in seen_uats:
            violations.append(_violation("DUPLICATE_UAT_ID", f"{sp}.uat_id", f"Duplicate UAT ID {uat_id!r}."))
        else:
            seen_uats.add(uat_id)
        for req_list_key in ("actions", "expected_results", "pass_criteria", "requirement_refs"):
            items = scenario.get(req_list_key)
            if not isinstance(items, list) or not items or not all(isinstance(x, str) and x.strip() for x in items):
                violations.append(_violation("INVALID_UAT_SCHEMA", f"{sp}.{req_list_key}", f"{req_list_key} must be a non-empty string list."))
        for ref in scenario.get("requirement_refs", []) if isinstance(scenario.get("requirement_refs"), list) else []:
            if ref not in known_reqs:
                violations.append(_violation("DANGLING_REFERENCE", f"{sp}.requirement_refs", f"{uat_id or sp} references unknown requirement {ref!r}."))
        proto_refs = scenario.get("prototype_refs")
        if not isinstance(proto_refs, list):
            violations.append(_violation("INVALID_UAT_SCHEMA", f"{sp}.prototype_refs", "prototype_refs must be a list."))
        else:
            if not proto_applicable and proto_refs:
                violations.append(
                    _violation("PROTOTYPE_REF_ON_NON_UI", f"{sp}.prototype_refs", f"{uat_id or sp} cannot cite prototype_refs when prototype is NOT_APPLICABLE.")
                )
            for ref in proto_refs:
                if ref not in proto_anchors:
                    violations.append(_violation("DANGLING_REFERENCE", f"{sp}.prototype_refs", f"{uat_id or sp} references unknown prototype anchor {ref!r}."))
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
    violations: list[dict[str, str]] = []
    if not isinstance(contract_data, dict):
        violations.append(_violation("INVALID_CONTRACT_SCHEMA", "contract", "Contract must be a JSON object."))
        return _result(violations)

    if contract_data.get("schema_version") != dc.CONTRACT_SCHEMA_VERSION:
        violations.append(
            _violation(
                "UNSUPPORTED_CONTRACT_VERSION",
                "schema_version",
                f"contract.json schema_version must be {dc.CONTRACT_SCHEMA_VERSION!r}, got {contract_data.get('schema_version')!r}.",
            )
        )
        return _result(violations)

    if contract_data.get("artifact") != "requirement-contract":
        violations.append(_violation("INVALID_CONTRACT_SCHEMA", "artifact", "artifact must equal 'requirement-contract'."))

    for legacy_key in ("spec_path", "uat_path", "ids"):
        if legacy_key in contract_data:
            violations.append(
                _violation("FORBIDDEN_FIELD", legacy_key, f"Legacy field {legacy_key!r} is forbidden in contract.json v2.0.")
            )

    schema = dc.load_contract_schema(project_root, "contract")
    for sv in dc.validate_schema(contract_data, schema):
        spath = sv["path"]
        if spath in {"$.schema_version", "$.artifact", "$.spec_path", "$.uat_path", "$.ids"}:
            continue
        # Preserve semantic domain error codes for contract_id, revision, lifecycle_state, prototype, uat
        if spath in {"$.contract_id", "$.revision", "$.lifecycle_state", "$.prototype", "$.prototype.applicability", "$.prototype.path", "$.prototype.reason", "$.prototype.anchors", "$.uat", "$.uat.applicability", "$.uat.path", "$.uat.reason"}:
            continue
        violations.append(_violation(sv["code"], spath, sv["message"]))

    contract_id = contract_data.get("contract_id", "")
    if not isinstance(contract_id, str) or not CONTRACT_ID_RE.fullmatch(contract_id):
        violations.append(_violation("INVALID_ID", "contract_id", f"Invalid contract_id: {contract_id!r}."))
    revision = contract_data.get("revision", "")
    if not isinstance(revision, str) or not REVISION_RE.fullmatch(revision):
        violations.append(_violation("INVALID_REVISION", "revision", f"Invalid revision: {revision!r}."))
    state = contract_data.get("lifecycle_state")
    if state not in CONTRACT_LIFECYCLE_STATES:
        violations.append(_violation("INVALID_LIFECYCLE_STATE", "lifecycle_state", f"Unknown lifecycle_state: {state!r}."))

    # Derive and validate unique IDs directly from canonical objects (no manual ids block)
    parsed_ids: dict[str, set[str]] = {
        "stories": set(),
        "requirements": set(),
        "success_criteria": set(),
        "obligations": set(),
        "uats": set(),
    }
    for idx, story in enumerate(contract_data.get("stories") or ()):
        if isinstance(story, dict):
            sid = story.get("story_id")
            if not isinstance(sid, str) or not US_RE.fullmatch(sid):
                violations.append(_violation("INVALID_ID", f"stories[{idx}].story_id", f"Invalid story_id: {sid!r}."))
            elif sid in parsed_ids["stories"]:
                violations.append(_violation("DUPLICATE_ID", f"stories[{idx}].story_id", f"Duplicate story_id: {sid!r}."))
            else:
                parsed_ids["stories"].add(sid)

    for idx, req in enumerate(contract_data.get("requirements") or ()):
        if isinstance(req, dict):
            rid = req.get("req_id")
            if not isinstance(rid, str) or not FR_RE.fullmatch(rid):
                violations.append(_violation("INVALID_ID", f"requirements[{idx}].req_id", f"Invalid req_id: {rid!r}."))
            elif rid in parsed_ids["requirements"]:
                violations.append(_violation("DUPLICATE_ID", f"requirements[{idx}].req_id", f"Duplicate req_id: {rid!r}."))
            else:
                parsed_ids["requirements"].add(rid)
            for sref in req.get("story_refs") or ():
                if isinstance(sref, str) and parsed_ids["stories"] and sref not in parsed_ids["stories"]:
                    violations.append(_violation("DANGLING_REFERENCE", f"requirements[{idx}].story_refs", f"{rid} references unknown story {sref!r}."))

    for idx, sc in enumerate(contract_data.get("success_criteria") or ()):
        if isinstance(sc, dict):
            scid = sc.get("sc_id")
            if not isinstance(scid, str) or not SC_RE.fullmatch(scid):
                violations.append(_violation("INVALID_ID", f"success_criteria[{idx}].sc_id", f"Invalid sc_id: {scid!r}."))
            elif scid in parsed_ids["success_criteria"]:
                violations.append(_violation("DUPLICATE_ID", f"success_criteria[{idx}].sc_id", f"Duplicate sc_id: {scid!r}."))
            else:
                parsed_ids["success_criteria"].add(scid)
            for rref in sc.get("requirement_refs") or ():
                if isinstance(rref, str) and rref not in parsed_ids["requirements"]:
                    violations.append(_violation("DANGLING_REFERENCE", f"success_criteria[{idx}].requirement_refs", f"{scid} references unknown requirement {rref!r}."))

    for idx, ob in enumerate(contract_data.get("delivery_obligations") or ()):
        if isinstance(ob, dict):
            oid = ob.get("obligation_id")
            if isinstance(oid, str):
                if oid in parsed_ids["obligations"]:
                    violations.append(_violation("DUPLICATE_ID", f"delivery_obligations[{idx}].obligation_id", f"Duplicate obligation_id: {oid!r}."))
                else:
                    parsed_ids["obligations"].add(oid)

    known_req_targets = parsed_ids["stories"] | parsed_ids["requirements"] | parsed_ids["success_criteria"]

    proto = contract_data.get("prototype")
    proto_applicable = False
    proto_anchors: set[str] = set()
    proto_path: str | None = None
    if not isinstance(proto, dict):
        violations.append(_violation("INVALID_CONTRACT_SCHEMA", "prototype", "prototype must be an object."))
    else:
        app = proto.get("applicability")
        if app == "REQUIRED":
            proto_applicable = True
            proto_path = proto.get("path")
            try:
                validate_rel_path(proto_path)
            except ContractIOError as exc:
                violations.append(_violation("MISSING_PROTOTYPE", "prototype.path", str(exc)))
            raw_anchors = proto.get("anchors")
            if not isinstance(raw_anchors, list) or not raw_anchors:
                violations.append(_violation("MISSING_PROTOTYPE_ANCHOR", "prototype.anchors", "REQUIRED prototype must declare at least one anchor."))
            else:
                for idx, entry in enumerate(raw_anchors):
                    if not isinstance(entry, dict):
                        violations.append(_violation("INVALID_CONTRACT_SCHEMA", f"prototype.anchors[{idx}]", "Prototype anchor entry must be an object with anchor, requirement_refs, and behavior."))
                        continue
                    anchor = entry.get("anchor")
                    if not isinstance(anchor, str) or not PROTO_ANCHOR_RE.fullmatch(anchor):
                        violations.append(_violation("INVALID_ID", f"prototype.anchors[{idx}].anchor", f"Invalid prototype anchor: {anchor!r}."))
                    elif anchor in proto_anchors:
                        violations.append(_violation("DUPLICATE_ID", f"prototype.anchors[{idx}].anchor", f"Duplicate prototype anchor: {anchor!r}."))
                    else:
                        proto_anchors.add(anchor)
                    for rref in entry.get("requirement_refs") or ():
                        if isinstance(rref, str) and rref not in known_req_targets:
                            violations.append(
                                _violation("DANGLING_REFERENCE", f"prototype.anchors[{idx}].requirement_refs", f"Anchor {anchor!r} references unknown requirement {rref!r}.")
                            )
        elif app == "NOT_APPLICABLE":
            if "path" in proto and proto["path"] is not None:
                violations.append(_violation("UNEXPECTED_PROTOTYPE_PATH", "prototype.path", "NOT_APPLICABLE prototype must not define 'path'."))
            if "anchors" in proto and proto["anchors"] is not None:
                violations.append(_violation("UNEXPECTED_PROTOTYPE_ANCHORS", "prototype.anchors", "NOT_APPLICABLE prototype must not define 'anchors'."))
            reason = proto.get("reason")
            if not isinstance(reason, str) or not reason.strip() or _PLACEHOLDER_REASON_RE.fullmatch(reason.strip()):
                violations.append(_violation("INVALID_PROTOTYPE_EXEMPTION", "prototype.reason", "NOT_APPLICABLE prototype requires a concrete non-placeholder reason."))
        else:
            violations.append(_violation("INVALID_CONTRACT_SCHEMA", "prototype.applicability", f"Invalid applicability: {app!r}."))

    uat_block = contract_data.get("uat")
    uat_applicable = False
    uat_path: str | None = None
    if not isinstance(uat_block, dict):
        violations.append(_violation("INVALID_CONTRACT_SCHEMA", "uat", "uat must be an object."))
    else:
        uapp = uat_block.get("applicability")
        if uapp == "REQUIRED":
            uat_applicable = True
            uat_path = uat_block.get("path")
            try:
                norm_uat = validate_rel_path(uat_path)
                if norm_uat.lower().endswith(".md") or not norm_uat.lower().endswith(".json"):
                    violations.append(
                        _violation("LEGACY_DATA_PROTOCOL", "uat.path", f"uat.path {norm_uat!r} must point to a structured uat.json file.")
                    )
            except ContractIOError as exc:
                violations.append(_violation("INVALID_PATH", "uat.path", str(exc)))
        elif uapp == "NOT_APPLICABLE":
            if "path" in uat_block and uat_block["path"] is not None:
                violations.append(_violation("INVALID_CONTRACT_SCHEMA", "uat.path", "NOT_APPLICABLE uat must not define 'path'."))
            reason = uat_block.get("reason")
            if not isinstance(reason, str) or not reason.strip() or _PLACEHOLDER_REASON_RE.fullmatch(reason.strip()):
                violations.append(_violation("INVALID_CONTRACT_SCHEMA", "uat.reason", "NOT_APPLICABLE uat requires a concrete non-placeholder reason."))
        else:
            violations.append(_violation("INVALID_CONTRACT_SCHEMA", "uat.applicability", f"Invalid uat.applicability: {uapp!r}."))

    retired_raw = contract_data.get("retired_ids", [])
    retired_set: set[str] = set()
    if not isinstance(retired_raw, list) or not all(isinstance(x, str) and x.strip() for x in retired_raw):
        violations.append(_violation("INVALID_CONTRACT_SCHEMA", "retired_ids", "retired_ids must be a list of non-empty strings."))
    else:
        retired_set = set(retired_raw)

    digests = contract_data.get("content_digests")
    norm_contract_path: str | None = None
    if contract_path:
        try:
            norm_contract_path = validate_rel_path(contract_path)
        except ContractIOError:
            norm_contract_path = contract_path

    # Enforce strict non-self-referential digest boundary inside contract.json
    if isinstance(digests, dict):
        for dkey in digests:
            if (norm_contract_path and dkey == norm_contract_path) or dkey == "contract.json" or dkey.endswith("/contract.json"):
                violations.append(
                    _violation(
                        "SELF_REFERENTIAL_DIGEST",
                        f"content_digests.{dkey}",
                        f"contract.json content_digests must bind external artifacts only and must never hash {dkey!r} itself.",
                    )
                )
        for required_path in (uat_path if uat_applicable else None, proto_path if proto_applicable else None):
            if isinstance(required_path, str) and required_path not in digests:
                violations.append(_violation("MISSING_CONTENT_DIGEST", f"content_digests.{required_path}", f"content_digests must bind {required_path!r}."))

    loaded_external_bytes: dict[str, bytes] = {}
    if verify_digests:
        allow_empty_digests = not uat_applicable and not proto_applicable
        _verify_digests_map(
            project_root,
            digests,
            violations,
            field_path="content_digests",
            missing_code="MISSING_BOUND_ARTIFACT",
            mismatch_code="CONTENT_DIGEST_MISMATCH",
            allow_empty=allow_empty_digests,
            loaded_bytes=loaded_external_bytes,
        )
        # Check conflicting sibling files when contract_path or uat_path reveals the contract directory
        ref_rel_for_dir = norm_contract_path or (uat_path if isinstance(uat_path, str) else None)
        if ref_rel_for_dir:
            try:
                dir_rel = Path(validate_rel_path(ref_rel_for_dir)).parent.as_posix()
                prefix = "" if dir_rel in {"", "."} else dir_rel + "/"
                if not proto_applicable:
                    sibling_proto = prefix + "prototype.html"
                    if (project_root / sibling_proto).exists() or (project_root / sibling_proto).is_symlink():
                        violations.append(
                            _violation("CONFLICTING_PROTOTYPE_FILE", sibling_proto, "prototype.html exists despite NOT_APPLICABLE prototype contract.")
                        )
                if norm_contract_path:
                    sibling_spec_md = prefix + "spec.md"
                    if (project_root / sibling_spec_md).exists() or (project_root / sibling_spec_md).is_symlink():
                        violations.append(
                            _violation("MIXED_LEGACY_ARTIFACTS", sibling_spec_md, "Legacy spec.md coexists with contract.json v2.0 in the same directory.")
                        )
                if uat_applicable and isinstance(uat_path, str):
                    sibling_uat_md = prefix + "uat.md"
                    if (project_root / sibling_uat_md).exists() or (project_root / sibling_uat_md).is_symlink():
                        violations.append(
                            _violation("MIXED_LEGACY_ARTIFACTS", sibling_uat_md, "Legacy uat.md coexists with uat.json in the same directory.")
                        )
            except ContractIOError:
                pass
        if proto_applicable and isinstance(proto_path, str):
            try:
                raw_proto = loaded_external_bytes.get(proto_path)
                if raw_proto is None:
                    raw_proto = checked_regular_file(project_root, proto_path).read_bytes()
                html = raw_proto.decode("utf-8")
                found_anchors = set(_DATA_SPEC_REF_RE.findall(html))
                for missing_anchor in sorted(proto_anchors - found_anchors):
                    violations.append(
                        _violation("MISSING_PROTOTYPE_ANCHOR", proto_path, f"Declared anchor {missing_anchor!r} missing from prototype HTML data-spec-ref attributes.")
                    )
            except (OSError, UnicodeDecodeError, ContractIOError):
                pass
        if uat_data is None and uat_applicable and isinstance(uat_path, str) and uat_path.lower().endswith(".json"):
            try:
                raw_uat = loaded_external_bytes.get(uat_path)
                if raw_uat is None:
                    raw_uat = checked_regular_file(project_root, uat_path).read_bytes()
                uat_data = dc.load_strict_json_bytes(raw_uat, uat_path)
            except (OSError, UnicodeDecodeError, ContractIOError, ValueError) as exc:
                violations.append(_violation("INVALID_UAT_SCHEMA", uat_path, str(exc)))
    elif uat_data is None and uat_applicable and isinstance(uat_path, str) and uat_path.lower().endswith(".json"):
        try:
            raw_uat = checked_regular_file(project_root, uat_path).read_bytes()
            uat_data = dc.load_strict_json_bytes(raw_uat, uat_path)
        except (OSError, UnicodeDecodeError, ContractIOError, ValueError):
            pass

    if uat_data is not None:
        seen_uats = _check_json_uat(
            uat_data,
            path_label=str(uat_path or "uat.json"),
            contract_id=str(contract_id),
            revision=str(revision),
            contract_ids=parsed_ids,
            proto_anchors=proto_anchors,
            proto_applicable=proto_applicable,
            violations=violations,
            project_root=project_root,
        )
        parsed_ids["uats"] = seen_uats

    # Collect extended IDs for scope items, cross-domain conditions, open decisions, clarifications
    parsed_ids["scope_items"] = set()
    parsed_ids["cross_domain_conditions"] = set()
    parsed_ids["open_decisions"] = set()
    parsed_ids["clarifications"] = set()

    for idx, sc_item in enumerate(contract_data.get("scope_items") or ()):
        if isinstance(sc_item, dict):
            sid = sc_item.get("scope_id")
            if isinstance(sid, str) and sid:
                if sid in parsed_ids["scope_items"]:
                    violations.append(
                        _violation(
                            "DUPLICATE_ID",
                            f"scope_items[{idx}].scope_id",
                            f"Duplicate scope_id: {sid!r}.",
                            target_id=sid,
                            missing="unique scope_id",
                            repair_owner="sdd-analyst (sdd.specify)",
                        )
                    )
                else:
                    parsed_ids["scope_items"].add(sid)

    for idx, xcond in enumerate(contract_data.get("cross_domain_conditions") or ()):
        if isinstance(xcond, dict):
            xcid = xcond.get("condition_id")
            if isinstance(xcid, str) and xcid:
                if xcid in parsed_ids["cross_domain_conditions"]:
                    violations.append(
                        _violation(
                            "DUPLICATE_ID",
                            f"cross_domain_conditions[{idx}].condition_id",
                            f"Duplicate cross-domain condition_id: {xcid!r}.",
                            target_id=xcid,
                            missing="unique condition_id",
                            repair_owner="sdd-analyst (sdd.specify)",
                        )
                    )
                else:
                    parsed_ids["cross_domain_conditions"].add(xcid)

    for idx, od in enumerate(contract_data.get("open_decisions") or ()):
        if isinstance(od, dict):
            odid = od.get("decision_id")
            if isinstance(odid, str) and odid:
                if odid in parsed_ids["open_decisions"]:
                    violations.append(
                        _violation(
                            "DUPLICATE_ID",
                            f"open_decisions[{idx}].decision_id",
                            f"Duplicate open decision_id: {odid!r}.",
                            target_id=odid,
                            missing="unique decision_id",
                            repair_owner="sdd-analyst (sdd.clarify)",
                        )
                    )
                else:
                    parsed_ids["open_decisions"].add(odid)

    for idx, clr in enumerate(contract_data.get("clarifications") or ()):
        if isinstance(clr, dict):
            cid = clr.get("clarification_id")
            if isinstance(cid, str) and cid:
                if cid in parsed_ids["clarifications"]:
                    violations.append(
                        _violation(
                            "DUPLICATE_ID",
                            f"clarifications[{idx}].clarification_id",
                            f"Duplicate clarification_id: {cid!r}.",
                            target_id=cid,
                            missing="unique clarification_id",
                            repair_owner="sdd-analyst (sdd.clarify)",
                        )
                    )
                else:
                    parsed_ids["clarifications"].add(cid)

    # Load declarative domain rules catalog for requirement-type and domain-rule checks
    try:
        domain_catalog = dc.load_domain_rules_catalog(project_root)
    except Exception:
        domain_catalog = None

    known_domains: dict[str, dict[str, Any]] = {}
    known_xdom_rules: dict[str, dict[str, Any]] = {}
    req_type_rules: dict[str, dict[str, Any]] = {}
    if isinstance(domain_catalog, dict):
        for dom in domain_catalog.get("domains") or ():
            if isinstance(dom, dict) and isinstance(dom.get("domain_id"), str):
                known_domains[dom["domain_id"]] = dom
        for xr in domain_catalog.get("cross_domain_rules") or ():
            if isinstance(xr, dict) and isinstance(xr.get("rule_id"), str):
                known_xdom_rules[xr["rule_id"]] = xr
        if isinstance(domain_catalog.get("requirement_types"), dict):
            req_type_rules = domain_catalog["requirement_types"]

    # 1. Version basis mapping check (summary.version_basis vs revision/supersedes)
    summary_obj = contract_data.get("summary")
    if isinstance(summary_obj, dict):
        vb = summary_obj.get("version_basis")
        if isinstance(vb, str) and REVISION_RE.fullmatch(vb.strip()):
            valid_vbs = {str(revision)}
            sup = contract_data.get("supersedes")
            if isinstance(sup, str) and sup.strip():
                valid_vbs.add(sup.strip())
            if vb.strip() not in valid_vbs:
                violations.append(
                    _violation(
                        "VERSION_BASIS_MISMATCH",
                        "summary.version_basis",
                        f"summary.version_basis {vb!r} does not align with contract revision {revision!r} (or supersedes {sup!r}).",
                        target_id=str(revision),
                        missing=f"version_basis matching one of {sorted(valid_vbs)}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

        # 2. Unresolved summary.open_items check
        for idx, open_item in enumerate(summary_obj.get("open_items") or ()):
            if isinstance(open_item, str) and open_item.strip():
                violations.append(
                    _violation(
                        "UNRESOLVED_OPEN_ITEM",
                        f"summary.open_items[{idx}]",
                        f"Unresolved open item remains in contract summary: {open_item.strip()!r}.",
                        target_id=f"open_items[{idx}]",
                        missing=open_item.strip(),
                        repair_owner="sdd-analyst (sdd.clarify)",
                    )
                )

    # 3. Structured open_decisions check (critical/high open items, unresolved conflicts, incomplete deferrals)
    for idx, od in enumerate(contract_data.get("open_decisions") or ()):
        if not isinstance(od, dict):
            continue
        odid = str(od.get("decision_id") or f"open_decisions[{idx}]")
        od_status = od.get("status")
        od_sev = od.get("severity")
        od_kind = od.get("kind")
        if od_status == "OPEN" and od_kind == "CONFLICT":
            violations.append(
                _violation(
                    "UNRESOLVED_DOMAIN_CONFLICT",
                    f"open_decisions[{idx}]",
                    f"Unresolved cross-domain conflict {odid!r}: {od.get('question')!r}.",
                    target_id=odid,
                    missing=str(od.get("question") or "conflict resolution"),
                    repair_owner="sdd-analyst (sdd.clarify)",
                )
            )
        elif od_status == "OPEN" and od_sev in {"CRITICAL", "HIGH"}:
            violations.append(
                _violation(
                    "UNRESOLVED_CRITICAL_DECISION",
                    f"open_decisions[{idx}]",
                    f"Unresolved {od_sev} decision {odid!r}: {od.get('question')!r}.",
                    target_id=odid,
                    missing=str(od.get("question") or "human decision"),
                    repair_owner="sdd-analyst (sdd.clarify)",
                )
            )
        elif od_status == "DEFERRED":
            if not (
                isinstance(od.get("defer_reason"), str)
                and od["defer_reason"].strip()
                and isinstance(od.get("impact"), str)
                and od["impact"].strip()
                and isinstance(od.get("revisit_condition"), str)
                and od["revisit_condition"].strip()
            ):
                violations.append(
                    _violation(
                        "INCOMPLETE_DEFERRED_ITEM",
                        f"open_decisions[{idx}]",
                        f"Deferred decision {odid!r} must declare defer_reason, impact, and revisit_condition.",
                        target_id=odid,
                        missing="defer_reason, impact, and revisit_condition",
                        repair_owner="sdd-analyst (sdd.clarify)",
                    )
                )
        elif od_status == "RESOLVED":
            if not (isinstance(od.get("resolution"), str) and od["resolution"].strip()):
                violations.append(
                    _violation(
                        "INCOMPLETE_DECISION_RESOLUTION",
                        f"open_decisions[{idx}].resolution",
                        f"Resolved decision {odid!r} must record a concrete non-empty resolution.",
                        target_id=odid,
                        missing="resolution",
                        repair_owner="sdd-analyst (sdd.clarify)",
                    )
                )

    # 4. Requirement types compatibility with prototype, UAT, and delivery obligations
    req_types_list = [rt for rt in (contract_data.get("requirement_types") or ()) if isinstance(rt, str)]
    req_types_set = set(req_types_list)
    if "PROTOTYPE" in req_types_set and not proto_applicable:
        violations.append(
            _violation(
                "PROTOTYPE_APPLICABILITY_CONFLICT",
                "prototype.applicability",
                "requirement_types declares 'PROTOTYPE' but prototype.applicability is NOT_APPLICABLE.",
                target_id="PROTOTYPE",
                missing="prototype.applicability='REQUIRED' with valid prototype.html and anchors",
                repair_owner="sdd-analyst (sdd.specify)",
            )
        )
    if "FEATURE" in req_types_set and not uat_applicable:
        violations.append(
            _violation(
                "MISSING_FEATURE_UAT",
                "uat.applicability",
                "requirement_types declares 'FEATURE' but uat.applicability is NOT_APPLICABLE; Feature contracts require expectation-only uat.json.",
                target_id="FEATURE",
                missing="uat.applicability='REQUIRED' with valid expectation-only uat.json",
                repair_owner="sdd-analyst (sdd.specify)",
            )
        )

    present_ob_kinds = {
        ob.get("kind")
        for ob in (contract_data.get("delivery_obligations") or ())
        if isinstance(ob, dict) and isinstance(ob.get("kind"), str)
    }
    for rt in req_types_list:
        allowed_kinds = set((req_type_rules.get(rt) or {}).get("allowed_obligation_kinds") or ())
        if allowed_kinds and not (present_ob_kinds & allowed_kinds):
            violations.append(
                _violation(
                    "UNCOVERED_REQUIREMENT_TYPE",
                    "delivery_obligations",
                    f"Declared requirement_type {rt!r} has no compatible delivery obligation (expected kind in {sorted(allowed_kinds)}).",
                    target_id=rt,
                    missing=f"delivery obligation with kind in {sorted(allowed_kinds)}",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )

    all_active_ids = (
        parsed_ids["stories"]
        | parsed_ids["requirements"]
        | parsed_ids["success_criteria"]
        | parsed_ids["obligations"]
        | parsed_ids["uats"]
        | proto_anchors
    )
    known_ref_targets = (
        all_active_ids
        | parsed_ids["scope_items"]
        | parsed_ids["cross_domain_conditions"]
        | parsed_ids["open_decisions"]
        | parsed_ids["clarifications"]
    )

    # 5. Delivery obligation preconditions, references, dependency DAG, and deferred metadata
    ob_deps: dict[str, list[str]] = {}
    excluded_scope_ids = {
        s["scope_id"]
        for s in (contract_data.get("scope_items") or ())
        if isinstance(s, dict) and s.get("status") == "EXCLUDED" and isinstance(s.get("scope_id"), str)
    }
    covered_scope_ids_from_obs: set[str] = set()
    for idx, ob in enumerate(contract_data.get("delivery_obligations") or ()):
        if not isinstance(ob, dict):
            continue
        oid = str(ob.get("obligation_id") or f"delivery_obligations[{idx}]")
        ob_status = ob.get("status")
        if ob_status == "CONDITIONAL":
            preconds = ob.get("preconditions")
            if not isinstance(preconds, list) or not [p for p in preconds if isinstance(p, str) and p.strip()]:
                violations.append(
                    _violation(
                        "EMPTY_CONDITIONAL_PRECONDITIONS",
                        f"delivery_obligations[{idx}].preconditions",
                        f"Conditional obligation {oid!r} must declare at least one concrete precondition.",
                        target_id=oid,
                        missing="non-empty preconditions for CONDITIONAL obligation",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
        if ob_status == "DEFERRED":
            if not (
                isinstance(ob.get("defer_reason"), str)
                and ob["defer_reason"].strip()
                and isinstance(ob.get("revisit_condition"), str)
                and ob["revisit_condition"].strip()
            ):
                violations.append(
                    _violation(
                        "INCOMPLETE_DEFERRED_ITEM",
                        f"delivery_obligations[{idx}]",
                        f"Deferred obligation {oid!r} must declare defer_reason and revisit_condition.",
                        target_id=oid,
                        missing="defer_reason and revisit_condition",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
        for tref in ob.get("target_refs") or ():
            if not isinstance(tref, str):
                continue
            if uat_data is None and uat_applicable and not verify_digests and UAT_RE.fullmatch(tref):
                continue
            if tref not in known_ref_targets and not _EXTERNAL_STABLE_REF_RE.fullmatch(tref):
                violations.append(
                    _violation(
                        "DANGLING_REFERENCE",
                        f"delivery_obligations[{idx}].target_refs",
                        f"Obligation {oid!r} references unknown target {tref!r}.",
                        target_id=oid,
                        missing=f"target reference {tref!r}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
        for sref in ob.get("scope_refs") or ():
            if not isinstance(sref, str):
                continue
            if sref in excluded_scope_ids:
                violations.append(
                    _violation(
                        "EXCLUDED_SCOPE_VIOLATION",
                        f"delivery_obligations[{idx}].scope_refs",
                        f"Obligation {oid!r} references EXCLUDED scope item {sref!r}.",
                        target_id=oid,
                        missing=f"removal of excluded scope {sref!r}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
            elif parsed_ids["scope_items"] and SCOPE_ID_RE.fullmatch(sref) and sref not in parsed_ids["scope_items"]:
                violations.append(
                    _violation(
                        "DANGLING_REFERENCE",
                        f"delivery_obligations[{idx}].scope_refs",
                        f"Obligation {oid!r} references unknown scope item {sref!r}.",
                        target_id=oid,
                        missing=f"scope reference {sref!r}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
            else:
                covered_scope_ids_from_obs.add(sref)

        deps = [d for d in (ob.get("depends_on") or ()) if isinstance(d, str)]
        ob_deps[oid] = deps
        for dep in deps:
            if dep == oid:
                violations.append(
                    _violation(
                        "OBLIGATION_DEPENDENCY_CYCLE",
                        f"delivery_obligations[{idx}].depends_on",
                        f"Obligation {oid!r} cannot depend on itself.",
                        target_id=oid,
                        missing="acyclic obligation dependencies",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
            elif dep not in parsed_ids["obligations"]:
                violations.append(
                    _violation(
                        "DANGLING_OBLIGATION_DEPENDENCY",
                        f"delivery_obligations[{idx}].depends_on",
                        f"Obligation {oid!r} depends on unknown obligation {dep!r}.",
                        target_id=oid,
                        missing=f"dependency obligation {dep!r}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

    # Detect cycles across delivery_obligations[].depends_on
    visit_state: dict[str, int] = {}
    cycle_reported: set[str] = set()

    def _dfs_ob_cycle(node: str, trail: list[str]) -> None:
        visit_state[node] = 1
        for nxt in ob_deps.get(node, ()):
            if nxt not in ob_deps or nxt == node:
                continue
            st = visit_state.get(nxt, 0)
            if st == 1 and nxt not in cycle_reported:
                cycle_reported.add(nxt)
                cycle_nodes = trail[trail.index(nxt):] + [nxt] if nxt in trail else [node, nxt]
                violations.append(
                    _violation(
                        "OBLIGATION_DEPENDENCY_CYCLE",
                        "delivery_obligations.depends_on",
                        f"Cyclic obligation dependency detected: {' -> '.join(cycle_nodes)}.",
                        target_id=nxt,
                        missing="acyclic delivery obligation graph",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
            elif st == 0:
                _dfs_ob_cycle(nxt, [*trail, nxt])
        visit_state[node] = 2

    for oid_node in sorted(ob_deps):
        if visit_state.get(oid_node, 0) == 0:
            _dfs_ob_cycle(oid_node, [oid_node])

    # 6. Clarifications reference integrity & pending Specify sync guard
    for idx, clr in enumerate(contract_data.get("clarifications") or ()):
        if not isinstance(clr, dict):
            continue
        cid = str(clr.get("clarification_id") or f"clarifications[{idx}]")
        for tref in clr.get("target_refs") or ():
            if not isinstance(tref, str):
                continue
            if (
                tref not in known_ref_targets
                and not DOMAIN_ID_RE.fullmatch(tref)
                and not _EXTERNAL_STABLE_REF_RE.fullmatch(tref)
            ):
                violations.append(
                    _violation(
                        "DANGLING_REFERENCE",
                        f"clarifications[{idx}].target_refs",
                        f"Clarification {cid!r} references unknown target {tref!r}.",
                        target_id=cid,
                        missing=f"target reference {tref!r}",
                        repair_owner="sdd-analyst (sdd.clarify)",
                    )
                )
        if clr.get("sync_status") == "PENDING_SPECIFY_SYNC":
            violations.append(
                _violation(
                    "PENDING_SPECIFY_SYNC",
                    f"clarifications[{idx}].sync_status",
                    f"Clarification {cid!r} still requires sdd.specify(AUTHOR) synchronization for affected artifacts.",
                    target_id=cid,
                    missing="sdd.specify(AUTHOR) artifact synchronization",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )

    # 7. User-visible stories MUST be covered by UAT (direct US# ref or FR linked to US#)
    uat_covered_stories: set[str] = set()
    if isinstance(uat_data, dict):
        fr_to_stories: dict[str, set[str]] = {}
        for req in contract_data.get("requirements") or ():
            if isinstance(req, dict) and isinstance(req.get("req_id"), str):
                srefs = {s for s in (req.get("story_refs") or ()) if isinstance(s, str)}
                if srefs:
                    fr_to_stories[req["req_id"]] = srefs
        for sc in uat_data.get("scenarios") or ():
            if not isinstance(sc, dict):
                continue
            for rref in sc.get("requirement_refs") or ():
                if not isinstance(rref, str):
                    continue
                if US_RE.fullmatch(rref):
                    uat_covered_stories.add(rref)
                elif rref in fr_to_stories:
                    uat_covered_stories.update(fr_to_stories[rref])

    for idx, story in enumerate(contract_data.get("stories") or ()):
        if not isinstance(story, dict):
            continue
        sid = story.get("story_id")
        if not isinstance(sid, str) or not sid:
            continue
        if story.get("user_visible", True) is False:
            nvr = story.get("non_visible_reason")
            if not isinstance(nvr, str) or not nvr.strip() or _PLACEHOLDER_REASON_RE.fullmatch(nvr.strip()):
                violations.append(
                    _violation(
                        "INVALID_STORY_EXEMPTION",
                        f"stories[{idx}].non_visible_reason",
                        f"Story {sid!r} declares user_visible=false without a concrete non_visible_reason.",
                        target_id=sid,
                        missing="concrete non_visible_reason",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
            continue
        if not (uat_data is None and uat_applicable and not verify_digests) and sid not in uat_covered_stories:
            violations.append(
                _violation(
                    "UNCOVERED_USER_STORY",
                    f"stories[{idx}]",
                    f"User-visible story {sid!r} has no covering UAT scenario in uat.json.",
                    target_id=sid,
                    missing=f"UAT scenario covering user-visible story {sid}",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )

    # 8. Traceable scope_items validation (when declared)
    summary_included_norm = {
        s.strip().casefold()
        for s in (summary_obj.get("scope_included") or ())
        if isinstance(summary_obj, dict) and isinstance(s, str) and s.strip()
    }
    for idx, sc_item in enumerate(contract_data.get("scope_items") or ()):
        if not isinstance(sc_item, dict):
            continue
        sid = str(sc_item.get("scope_id") or f"scope_items[{idx}]")
        st = sc_item.get("status")
        if st == "CONDITIONAL" and not (isinstance(sc_item.get("condition"), str) and sc_item["condition"].strip()):
            violations.append(
                _violation(
                    "EMPTY_CONDITIONAL_PRECONDITIONS",
                    f"scope_items[{idx}].condition",
                    f"Conditional scope item {sid!r} requires a non-empty condition.",
                    target_id=sid,
                    missing="condition for CONDITIONAL scope item",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )
        if st == "DEFERRED" and not (
            isinstance(sc_item.get("defer_reason"), str)
            and sc_item["defer_reason"].strip()
            and isinstance(sc_item.get("revisit_condition"), str)
            and sc_item["revisit_condition"].strip()
        ):
            violations.append(
                _violation(
                    "INCOMPLETE_DEFERRED_ITEM",
                    f"scope_items[{idx}]",
                    f"Deferred scope item {sid!r} requires defer_reason and revisit_condition.",
                    target_id=sid,
                    missing="defer_reason and revisit_condition",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )
        if st == "EXCLUDED":
            sc_sum = sc_item.get("summary")
            if isinstance(sc_sum, str) and sc_sum.strip().casefold() in summary_included_norm:
                violations.append(
                    _violation(
                        "EXCLUDED_SCOPE_VIOLATION",
                        f"scope_items[{idx}]",
                        f"Excluded scope item {sid!r} ({sc_sum!r}) also appears in summary.scope_included.",
                        target_id=sid,
                        missing="consistent exclusion without mixing into scope_included",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
        for oref in sc_item.get("obligation_refs") or ():
            if isinstance(oref, str) and oref not in parsed_ids["obligations"]:
                violations.append(
                    _violation(
                        "DANGLING_REFERENCE",
                        f"scope_items[{idx}].obligation_refs",
                        f"Scope item {sid!r} references unknown obligation {oref!r}.",
                        target_id=sid,
                        missing=f"obligation {oref!r}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
        for tref in sc_item.get("target_refs") or ():
            if isinstance(tref, str) and tref not in known_ref_targets and not _EXTERNAL_STABLE_REF_RE.fullmatch(tref):
                violations.append(
                    _violation(
                        "DANGLING_REFERENCE",
                        f"scope_items[{idx}].target_refs",
                        f"Scope item {sid!r} references unknown target {tref!r}.",
                        target_id=sid,
                        missing=f"target reference {tref!r}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
        if st in {"INCLUDED", "CONDITIONAL"}:
            has_carrier = bool(sc_item.get("obligation_refs")) or bool(sc_item.get("target_refs")) or (sid in covered_scope_ids_from_obs)
            if not has_carrier:
                violations.append(
                    _violation(
                        "UNCOVERED_SCOPE_ITEM",
                        f"scope_items[{idx}]",
                        f"Included scope item {sid!r} has no covering delivery obligation or target reference.",
                        target_id=sid,
                        missing="obligation_refs or target_refs covering scope item",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

    # 9. Domain assessments & cross-domain conditions structural integrity (when declared)
    seen_dom_assessments: set[str] = set()
    for idx, da in enumerate(contract_data.get("domain_assessments") or ()):
        if not isinstance(da, dict):
            continue
        dom_id = str(da.get("domain_id") or "")
        if dom_id in seen_dom_assessments:
            violations.append(
                _violation(
                    "DUPLICATE_ID",
                    f"domain_assessments[{idx}].domain_id",
                    f"Duplicate domain assessment for {dom_id!r}.",
                    target_id=dom_id,
                    missing="unique domain_id per assessment",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )
        else:
            seen_dom_assessments.add(dom_id)
        if known_domains and dom_id and not dom_id.startswith("DOM-CUSTOM-") and dom_id not in known_domains:
            violations.append(
                _violation(
                    "UNKNOWN_DOMAIN_ID",
                    f"domain_assessments[{idx}].domain_id",
                    f"Domain {dom_id!r} is not in contracts/domain-rules.json and does not use custom prefix 'DOM-CUSTOM-'.",
                    target_id=dom_id,
                    missing="registered domain_id or DOM-CUSTOM-<SLUG>",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )
        app = da.get("applicability")
        rationale = da.get("rationale")
        if app == "NEEDS_CLARIFICATION":
            violations.append(
                _violation(
                    "UNRESOLVED_DOMAIN_ASSESSMENT",
                    f"domain_assessments[{idx}].applicability",
                    f"Domain {dom_id!r} applicability is still NEEDS_CLARIFICATION.",
                    target_id=dom_id,
                    missing="resolved APPLICABLE or NOT_APPLICABLE domain decision",
                    repair_owner="sdd-analyst (sdd.clarify)",
                )
            )
        elif app == "NOT_APPLICABLE" and (
            not isinstance(rationale, str) or not rationale.strip() or _PLACEHOLDER_REASON_RE.fullmatch(rationale.strip())
        ):
            violations.append(
                _violation(
                    "INVALID_DOMAIN_EXEMPTION",
                    f"domain_assessments[{idx}].rationale",
                    f"NOT_APPLICABLE domain {dom_id!r} requires a concrete non-placeholder rationale.",
                    target_id=dom_id,
                    missing="concrete exclusion rationale",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )
        for ridx, rb in enumerate(da.get("rule_bindings") or ()):
            if not isinstance(rb, dict):
                continue
            rid = str(rb.get("rule_id") or f"rule_bindings[{ridx}]")
            rb_app = rb.get("applicability")
            rb_sev = rb.get("severity")
            if rb_app == "NOT_APPLICABLE":
                nar = rb.get("not_applicable_reason")
                if not isinstance(nar, str) or not nar.strip() or _PLACEHOLDER_REASON_RE.fullmatch(nar.strip()):
                    violations.append(
                        _violation(
                            "INVALID_RULE_EXEMPTION",
                            f"domain_assessments[{idx}].rule_bindings[{ridx}].not_applicable_reason",
                            f"Rule {rid!r} exemption requires a concrete non-placeholder not_applicable_reason.",
                            target_id=rid,
                            missing="concrete not_applicable_reason",
                            repair_owner="sdd-analyst (sdd.specify)",
                        )
                    )
            elif rb_app == "APPLICABLE":
                trefs = rb.get("target_refs") or []
                if rb_sev == "REQUIRED" and not trefs:
                    violations.append(
                        _violation(
                            "UNCOVERED_DOMAIN_RULE",
                            f"domain_assessments[{idx}].rule_bindings[{ridx}].target_refs",
                            f"Required domain rule {rid!r} has no target_refs binding it to contract/UAT items.",
                            target_id=rid,
                            missing=f"target_refs satisfying {rid}",
                            repair_owner="sdd-analyst (sdd.specify)",
                        )
                    )
                for tref in trefs:
                    if isinstance(tref, str) and tref not in known_ref_targets and not _EXTERNAL_STABLE_REF_RE.fullmatch(tref):
                        violations.append(
                            _violation(
                                "DANGLING_REFERENCE",
                                f"domain_assessments[{idx}].rule_bindings[{ridx}].target_refs",
                                f"Domain rule binding {rid!r} references unknown target {tref!r}.",
                                target_id=rid,
                                missing=f"target reference {tref!r}",
                                repair_owner="sdd-analyst (sdd.specify)",
                            )
                        )

    for idx, xcond in enumerate(contract_data.get("cross_domain_conditions") or ()):
        if not isinstance(xcond, dict):
            continue
        xcid = str(xcond.get("condition_id") or f"cross_domain_conditions[{idx}]")
        xrule = xcond.get("rule_id")
        if known_xdom_rules and isinstance(xrule, str) and xrule not in known_xdom_rules:
            violations.append(
                _violation(
                    "UNKNOWN_CROSS_DOMAIN_RULE",
                    f"cross_domain_conditions[{idx}].rule_id",
                    f"Cross-domain rule_id {xrule!r} is not defined in contracts/domain-rules.json.",
                    target_id=xcid,
                    missing=f"valid cross-domain rule_id instead of {xrule!r}",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )
        trefs = xcond.get("target_refs") or []
        if not trefs:
            violations.append(
                _violation(
                    "UNCOVERED_CROSS_DOMAIN_CONDITION",
                    f"cross_domain_conditions[{idx}].target_refs",
                    f"Cross-domain condition {xcid!r} must bind at least one target reference.",
                    target_id=xcid,
                    missing="target_refs for cross-domain condition",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )
        for tref in trefs:
            if isinstance(tref, str) and tref not in known_ref_targets and not _EXTERNAL_STABLE_REF_RE.fullmatch(tref):
                violations.append(
                    _violation(
                        "DANGLING_REFERENCE",
                        f"cross_domain_conditions[{idx}].target_refs",
                        f"Cross-domain condition {xcid!r} references unknown target {tref!r}.",
                        target_id=xcid,
                        missing=f"target reference {tref!r}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

    for recycled in sorted(all_active_ids & retired_set):
        violations.append(_violation("RETIRED_ID_RECYCLED", "retired_ids", f"Retired ID {recycled!r} cannot be reused in active contract IDs."))

    if previous_contract is not None:
        if not isinstance(previous_contract, dict):
            violations.append(_violation("INVALID_CONTRACT_SCHEMA", "previous", "Previous contract must be a JSON object."))
        else:
            if previous_contract.get("contract_id") != contract_id:
                violations.append(_violation("CONTRACT_ID_MISMATCH", "contract_id", "Revised contract_id must match previous contract."))
            if previous_contract.get("revision") == revision and previous_contract.get("lifecycle_state") == "APPROVED":
                violations.append(
                    _violation("MUTATING_APPROVED_REVISION", "revision", f"Cannot modify APPROVED revision {revision!r} in place; create a new revision.")
                )
            prev_retired = set(previous_contract.get("retired_ids", []) or [])
            for recycled in sorted(all_active_ids & prev_retired):
                violations.append(
                    _violation("RETIRED_ID_RECYCLED", "retired_ids", f"ID {recycled!r} retired in previous revision cannot be recycled.")
                )
            prev_derived = dc.derive_contract_ids(previous_contract)
            prev_all: set[str] = (
                prev_derived["stories"]
                | prev_derived["requirements"]
                | prev_derived["success_criteria"]
            )
            for dropped in sorted(prev_all - (all_active_ids | retired_set)):
                violations.append(
                    _violation(
                        "UNEXPLAINED_ID_REMOVAL",
                        "requirements",
                        f"Previous ID {dropped!r} was dropped without keeping its stable ID or declaring it in retired_ids.",
                    )
                )

    return _result(
        violations,
        contract_id=contract_id,
        revision=revision,
        lifecycle_state=state,
        derived_ids={k: sorted(v) for k, v in {**parsed_ids, "prototype_anchors": proto_anchors}.items()},
    )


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
    violations: list[dict[str, str]] = []
    if not isinstance(decision_data, dict):
        violations.append(_violation("INVALID_DECISION_SCHEMA", "decision", "Decision record must be a JSON object."))
        return _result(violations, already_authorized=False)

    if decision_data.get("schema_version") != "1.0":
        violations.append(_violation("INVALID_DECISION_SCHEMA", "schema_version", "schema_version must be '1.0'."))
    decision_id = decision_data.get("decision_id", "")
    if not isinstance(decision_id, str) or not DECISION_RE.fullmatch(decision_id):
        violations.append(_violation("INVALID_ID", "decision_id", f"Invalid decision_id: {decision_id!r}."))
    kind = decision_data.get("decision_kind")
    if kind not in DECISION_KINDS:
        violations.append(_violation("INVALID_DECISION_SCHEMA", "decision_kind", f"Unknown decision_kind: {kind!r}."))
    if required_kind is not None and kind != required_kind:
        violations.append(_violation("DECISION_KIND_MISMATCH", "decision_kind", f"Expected {required_kind!r}, got {kind!r}."))

    verdict = decision_data.get("verdict")
    if verdict not in DECISION_VERDICTS:
        violations.append(_violation("INVALID_DECISION_SCHEMA", "verdict", f"Unknown verdict: {verdict!r}."))
    elif verdict not in {"APPROVE", "PARTIAL_APPROVE"}:
        violations.append(_violation("DECISION_NOT_APPROVED", "verdict", f"Decision verdict {verdict!r} does not grant authorization."))

    actor = decision_data.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("actor_id"), str) or not actor["actor_id"].strip():
        violations.append(_violation("INVALID_DECISION_SCHEMA", "actor", "Decision actor must identify actor_id, actor_kind, and role."))
    elif actor.get("actor_kind") != "human":
        violations.append(
            _violation(
                "NON_HUMAN_DECISION_ACTOR",
                "actor.actor_kind",
                f"Actor kind {actor.get('actor_kind')!r} cannot approve or sign off; only a human actor may decide.",
            )
        )

    source = decision_data.get("source")
    if not isinstance(source, dict):
        violations.append(_violation("UNAUTHORIZED_DECISION_SOURCE", "source", "Decision source metadata is missing."))
    else:
        trust = source.get("trust_level")
        channel = source.get("channel")
        ref = source.get("reference")
        if (
            trust != "verified_human"
            or channel in {"agent_claimed", "automation_default", None}
            or not isinstance(ref, str)
            or not ref.strip()
        ):
            violations.append(
                _violation(
                    "UNAUTHORIZED_DECISION_SOURCE",
                    "source",
                    f"Decision source (channel={channel!r}, trust_level={trust!r}) is not a verified human authority.",
                )
            )
        for str_key in ("run_id", "gate_id", "step_id", "choice", "harness", "interaction_id", "signer"):
            if str_key in source and (not isinstance(source[str_key], str) or not source[str_key].strip()):
                violations.append(
                    _violation("INVALID_DECISION_SCHEMA", f"source.{str_key}", f"source.{str_key} must be a non-empty string.")
                )
        if "selection_channel" in source and source["selection_channel"] not in VERIFIED_GATE_SELECTION_CHANNELS:
            violations.append(
                _violation(
                    "UNAUTHORIZED_DECISION_SOURCE",
                    "source.selection_channel",
                    f"Invalid selection_channel {source['selection_channel']!r}; expected one of {sorted(VERIFIED_GATE_SELECTION_CHANNELS)}.",
                )
            )
        if "verification_method" in source and source["verification_method"] != GATE_ATTESTATION_METHOD:
            violations.append(
                _violation(
                    "UNAUTHORIZED_DECISION_SOURCE",
                    "source.verification_method",
                    f"Invalid verification_method {source['verification_method']!r}; expected {GATE_ATTESTATION_METHOD!r}.",
                )
            )
        for digest_key in ("prompt_digest", "binding_digest", "attestation_sha256"):
            if digest_key in source and (
                not isinstance(source[digest_key], str) or not DIGEST_RE.fullmatch(source[digest_key])
            ):
                violations.append(
                    _violation("INVALID_DECISION_SCHEMA", f"source.{digest_key}", f"source.{digest_key} must be a sha256 digest.")
                )

    if decision_data.get("superseded_by"):
        violations.append(
            _violation("DECISION_SUPERSEDED", "superseded_by", f"Decision {decision_id!r} was superseded by {decision_data['superseded_by']!r}.")
        )

    decided_at = _parse_rfc3339(decision_data.get("decided_at"))
    if decided_at is None:
        violations.append(_violation("INVALID_TIMESTAMP", "decided_at", "decided_at must be a valid RFC 3339 timestamp."))
    expires_raw = decision_data.get("expires_at")
    if expires_raw is not None:
        expires_at = _parse_rfc3339(expires_raw)
        if expires_at is None:
            violations.append(_violation("INVALID_TIMESTAMP", "expires_at", "expires_at must be a valid RFC 3339 timestamp."))
        else:
            ref_now = now or datetime.now(timezone.utc)
            if expires_at <= ref_now:
                violations.append(_violation("DECISION_EXPIRED", "expires_at", f"Decision {decision_id!r} expired at {expires_raw}."))

    target = decision_data.get("target")
    target_digests: dict[str, str] = {}
    if not isinstance(target, dict):
        violations.append(_violation("INVALID_DECISION_SCHEMA", "target", "Decision target is required."))
    else:
        if object_id is not None and target.get("object_id") != object_id:
            violations.append(_violation("OBJECT_MISMATCH", "target.object_id", f"Expected object_id {object_id!r}, got {target.get('object_id')!r}."))
        if version is not None and target.get("version") != version:
            violations.append(_violation("VERSION_MISMATCH", "target.version", f"Expected version {version!r}, got {target.get('version')!r}."))
        for field_name, pattern in (("contract_id", CONTRACT_ID_RE), ("contract_revision", REVISION_RE)):
            value = target.get(field_name)
            if field_name in target and (not isinstance(value, str) or not pattern.fullmatch(value)):
                violations.append(_violation("INVALID_DECISION_SCHEMA", f"target.{field_name}", f"Invalid target {field_name}: {value!r}."))
        if contract_id is not None and (target.get("contract_id") or target.get("object_id")) != contract_id:
            violations.append(
                _violation("CONTRACT_MISMATCH", "target.contract_id", f"Expected contract {contract_id!r}, got {(target.get('contract_id') or target.get('object_id'))!r}.")
            )
        if contract_revision is not None and target.get("contract_revision") != contract_revision:
            violations.append(
                _violation("WRONG_VERSION_REFERENCE", "target.contract_revision", f"Expected contract revision {contract_revision!r}, got {target.get('contract_revision')!r}.")
            )
        raw_digests = target.get("content_digests")
        if verify_digests:
            _verify_digests_map(
                project_root,
                raw_digests,
                violations,
                field_path="target.content_digests",
                missing_code="MISSING_BOUND_ARTIFACT",
                mismatch_code="CONTENT_DIGEST_MISMATCH",
            )
        elif not isinstance(raw_digests, dict) or not raw_digests:
            violations.append(_violation("MISSING_BOUND_ARTIFACT", "target.content_digests", "target.content_digests must be a non-empty digest map."))
        if isinstance(raw_digests, dict):
            target_digests = {str(k): str(v) for k, v in raw_digests.items()}

    scope = decision_data.get("scope")
    included: list[str] = []
    excluded: list[str] = []
    if not isinstance(scope, dict):
        violations.append(_violation("INVALID_DECISION_SCHEMA", "scope", "Decision scope must be an object."))
    else:
        raw_included = scope.get("included")
        raw_excluded = scope.get("excluded")
        if not isinstance(raw_included, list) or not raw_included or not all(isinstance(x, str) and x.strip() for x in raw_included):
            violations.append(_violation("INVALID_DECISION_SCHEMA", "scope.included", "scope.included must be a non-empty list of strings."))
        else:
            included = list(raw_included)
        if not isinstance(raw_excluded, list) or not all(isinstance(x, str) and x.strip() for x in raw_excluded):
            violations.append(_violation("INVALID_DECISION_SCHEMA", "scope.excluded", "scope.excluded must be a list of strings."))
        else:
            excluded = list(raw_excluded)
        overlap = sorted(set(included) & set(excluded))
        if overlap:
            violations.append(_violation("CONFLICTING_AUTHORIZATION_SCOPE", "scope", f"Scope items appear in both included and excluded: {overlap}."))
        if verdict == "PARTIAL_APPROVE" and "ALL" in included:
            violations.append(_violation("PARTIAL_APPROVE_CANNOT_CLAIM_ALL", "scope.included", "PARTIAL_APPROVE cannot include 'ALL'."))
        for item in requested_scope:
            if item in excluded or ("ALL" not in included and item not in included):
                violations.append(
                    _violation("OUT_OF_AUTHORIZED_SCOPE", "scope", f"Requested item {item!r} is outside decision {decision_id!r} scope.")
                )
        if kind == "ACCEPTANCE_SIGNOFF":
            granularity = scope.get("signoff_granularity")
            if isinstance(target, dict) and target.get("object_kind") not in ACCEPT_SIGNOFF_OBJECT_KINDS:
                violations.append(
                    _violation("INVALID_DECISION_SCHEMA", "target.object_kind", "ACCEPTANCE_SIGNOFF must target a product_release or acceptance_batch.")
                )
            if granularity not in SIGNOFF_GRANULARITY_RANK:
                violations.append(_violation("MISSING_SIGNOFF_GRANULARITY", "scope.signoff_granularity", "ACCEPTANCE_SIGNOFF requires scope.signoff_granularity (ITEM, BATCH, or RELEASE)."))
            elif signoff_granularity is not None:
                if signoff_granularity not in SIGNOFF_GRANULARITY_RANK:
                    violations.append(_violation("INVALID_SIGNOFF_GRANULARITY", "signoff_granularity", f"Unknown required signoff granularity: {signoff_granularity!r}."))
                elif SIGNOFF_GRANULARITY_RANK[granularity] < SIGNOFF_GRANULARITY_RANK[signoff_granularity]:
                    violations.append(
                        _violation(
                            "SIGNOFF_SCOPE_INSUFFICIENT",
                            "scope.signoff_granularity",
                            f"Signoff granularity {granularity!r} does not grant {signoff_granularity!r} acceptance.",
                        )
                    )
                elif signoff_granularity == "RELEASE" and (
                    (isinstance(target, dict) and target.get("object_kind") != "product_release")
                    or verdict != "APPROVE"
                    or excluded
                ):
                    violations.append(
                        _violation(
                            "SIGNOFF_SCOPE_INSUFFICIENT",
                            "scope",
                            "RELEASE acceptance requires a full APPROVE of a product_release without excluded items.",
                        )
                    )

    if kind == "DELIVERY_AUTHORIZATION":
        prereq_ids = decision_data.get("prerequisites")
        if not isinstance(prereq_ids, list) or not prereq_ids or not all(isinstance(x, str) and DECISION_RE.fullmatch(x) for x in prereq_ids):
            violations.append(
                _violation("MISSING_REVIEW_APPROVAL", "prerequisites", "DELIVERY_AUTHORIZATION requires prerequisite REVIEW_APPROVAL decision IDs.")
            )
        else:
            prereq_by_id = {
                p.get("decision_id"): p for p in prerequisites if isinstance(p, dict) and p.get("decision_id")
            }
            matched_review = False
            auth_source = source if isinstance(source, dict) else {}
            auth_ref = auth_source.get("reference")
            auth_gate_id = auth_source.get("gate_id")
            for pid in prereq_ids:
                p_doc = prereq_by_id.get(pid)
                if p_doc is None:
                    violations.append(_violation("PREREQUISITE_INVALID", "prerequisites", f"Missing prerequisite decision {pid!r}."))
                    continue
                p_res = verify_authorization(
                    project_root,
                    p_doc,
                    required_kind="REVIEW_APPROVAL",
                    object_id=target.get("object_id") if isinstance(target, dict) else None,
                    version=target.get("version") if isinstance(target, dict) else None,
                    now=now,
                    verify_digests=verify_digests,
                )
                if not p_res["valid"]:
                    violations.append(
                        _violation(
                            "PREREQUISITE_INVALID",
                            f"prerequisites.{pid}",
                            f"Prerequisite REVIEW_APPROVAL {pid!r} is invalid: {p_res['violations'][0]['code']}.",
                        )
                    )
                elif p_doc.get("target", {}).get("content_digests") != target_digests:
                    violations.append(
                        _violation(
                            "CONTENT_DIGEST_MISMATCH",
                            f"prerequisites.{pid}.target.content_digests",
                            f"DELIVERY_AUTHORIZATION {decision_id!r} digests do not match REVIEW_APPROVAL {pid!r}.",
                        )
                    )
                else:
                    p_source = p_doc.get("source") if isinstance(p_doc.get("source"), dict) else {}
                    p_ref = p_source.get("reference")
                    p_gate_id = p_source.get("gate_id")
                    combined_violation = False
                    if isinstance(auth_ref, str) and auth_ref and auth_ref == p_ref:
                        violations.append(
                            _violation(
                                "COMBINED_DECISION_FORBIDDEN",
                                f"prerequisites.{pid}.source.reference",
                                f"DELIVERY_AUTHORIZATION {decision_id!r} cannot share source.reference with REVIEW_APPROVAL {pid!r}; separate human choices are required.",
                            )
                        )
                        combined_violation = True
                    if isinstance(auth_gate_id, str) and auth_gate_id and auth_gate_id == p_gate_id:
                        violations.append(
                            _violation(
                                "COMBINED_DECISION_FORBIDDEN",
                                f"prerequisites.{pid}.source.gate_id",
                                f"DELIVERY_AUTHORIZATION {decision_id!r} cannot share source.gate_id {auth_gate_id!r} with REVIEW_APPROVAL {pid!r}; separate human choices are required.",
                            )
                        )
                        combined_violation = True
                    p_scope = p_doc.get("scope") if isinstance(p_doc.get("scope"), dict) else {}
                    rev_included = [x for x in (p_scope.get("included") or []) if isinstance(x, str)]
                    rev_excluded = [x for x in (p_scope.get("excluded") or []) if isinstance(x, str)]
                    scope_violation = False
                    excluded_overlap = sorted(set(included) & set(rev_excluded))
                    if excluded_overlap:
                        violations.append(
                            _violation(
                                "CONFLICTING_AUTHORIZATION_SCOPE",
                                "scope.included",
                                f"DELIVERY_AUTHORIZATION {decision_id!r} includes items excluded by REVIEW_APPROVAL {pid!r}: {excluded_overlap}.",
                            )
                        )
                        scope_violation = True
                    if rev_included and "ALL" not in rev_included:
                        if "ALL" in included:
                            violations.append(
                                _violation(
                                    "OUT_OF_APPROVED_SCOPE",
                                    "scope.included",
                                    f"DELIVERY_AUTHORIZATION {decision_id!r} cannot claim 'ALL' when REVIEW_APPROVAL {pid!r} approved a subset.",
                                )
                            )
                            scope_violation = True
                        else:
                            extra_items = sorted(set(included) - set(rev_included))
                            if extra_items:
                                violations.append(
                                    _violation(
                                        "OUT_OF_APPROVED_SCOPE",
                                        "scope.included",
                                        f"DELIVERY_AUTHORIZATION {decision_id!r} includes items not approved in REVIEW_APPROVAL {pid!r}: {extra_items}.",
                                    )
                                )
                                scope_violation = True
                    if not combined_violation and not scope_violation:
                        matched_review = True
            if not matched_review:
                violations.append(
                    _violation("MISSING_REVIEW_APPROVAL", "prerequisites", "No valid REVIEW_APPROVAL prerequisite matches target version and digests.")
                )

    return _result(
        violations,
        decision_id=decision_id,
        decision_kind=kind,
        already_authorized=not violations,
    )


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


def check_engineering_governance(
    project_root: Path,
    *,
    expected: str | None = None,
    approved_decision_path: str | None = None,
    require_approved_decision: bool = False,
) -> dict[str, Any]:
    """Validate explicit Constitution-governed engineering decisions."""
    violations: list[dict[str, str]] = []
    constitution = ".sdd/memory/constitution.md"
    path = project_root / constitution
    records: list[dict[str, Any]] = []
    snapshot: dict[str, Any] = {}
    if path.exists() or path.is_symlink():
        text = checked_regular_file(project_root, constitution).read_text(encoding="utf-8")
        headings = list(re.finditer(r"^## Approved Engineering Decisions[ \t]*$", text, re.MULTILINE))
        if len(headings) > 1:
            violations.append(_violation("DUPLICATE_GOVERNANCE_SECTION", constitution, "Declare one engineering decision section."))
        elif headings:
            tail = text[headings[0].end():]
            section = re.split(r"^##\s", tail, maxsplit=1, flags=re.MULTILINE)[0]
            paths = []
            for line in section.splitlines():
                if not line.strip():
                    continue
                match = re.fullmatch(r"- Decision: `([^`]+\.json)`", line.strip())
                if not match:
                    violations.append(_violation("INVALID_GOVERNANCE_REFERENCE", constitution, f"Invalid decision reference: {line!r}."))
                else:
                    paths.append(match[1])
            if not paths or len(paths) != len(set(paths)):
                violations.append(_violation("INVALID_GOVERNANCE_REFERENCES", constitution, "Declare non-empty unique decision references."))
            snapshot[constitution] = sha256_digest(path)
            seen = set()
            for ref in sorted(set(paths)):
                try:
                    file = checked_regular_file(project_root, ref)
                    decision = load_strict_json(file)
                    check = verify_authorization(project_root, decision, required_kind="GOVERNANCE_DECISION")
                    if not check["valid"]:
                        violations.extend(check["violations"])
                        continue
                    if decision["decision_id"] in seen:
                        raise ContractIOError("Duplicate engineering decision ID.")
                    seen.add(decision["decision_id"])
                    target = decision["target"]
                    if target.get("object_kind") != "constitution" or not target.get("object_id") or not target.get("version"):
                        raise ContractIOError("Engineering decision must identify its Constitution-governed object and version.")
                    bound = target["content_digests"]
                    if not any(name != constitution for name in bound):
                        raise ContractIOError("Engineering decision must bind at least one owning engineering artifact.")
                    snapshot[ref] = sha256_digest(file)
                    records.append({"decision": decision["decision_id"], "record": ref, "target": target, "scope": decision["scope"]})
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    violations.append(_violation("INVALID_GOVERNANCE_DECISION", ref, str(exc)))
    if require_approved_decision and not (isinstance(approved_decision_path, str) and approved_decision_path.strip()):
        violations.append(
            _violation(
                "MISSING_GOVERNANCE_DECISION",
                constitution,
                "Rebaselining governance requires an explicit verified GOVERNANCE_DECISION record.",
            )
        )
    elif approved_decision_path:
        try:
            dec_rel = validate_rel_path(approved_decision_path)
            dec_file = checked_regular_file(project_root, dec_rel)
            dec_doc = load_strict_json(dec_file)
            dec_check = verify_authorization(project_root, dec_doc, required_kind="GOVERNANCE_DECISION")
            if not dec_check["valid"]:
                violations.extend(dec_check["violations"])
            else:
                target = dec_doc.get("target") or {}
                obj_kind = target.get("object_kind") if isinstance(target, dict) else None
                allowed_kinds = {
                    "constitution",
                    "governance",
                    "architecture",
                    "architecture_assets",
                    "requirement_contract",
                }
                if obj_kind not in allowed_kinds:
                    violations.append(
                        _violation(
                            "INVALID_GOVERNANCE_DECISION",
                            dec_rel,
                            f"GOVERNANCE_DECISION target.object_kind {obj_kind!r} must be one of {sorted(allowed_kinds)}.",
                        )
                    )
        except (OSError, ValueError, KeyError, TypeError, ContractIOError) as exc:
            violations.append(_violation("INVALID_GOVERNANCE_DECISION", str(approved_decision_path), str(exc)))
    # Snapshot formula must stay identical across start, rebaseline, and compare calls.
    fingerprint = "sha256:" + hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode("utf-8")).hexdigest()
    if expected is not None and fingerprint != expected:
        violations.append(_violation("GOVERNANCE_BASELINE_CHANGED", constitution, "Engineering authority changed since Deliver started; reauthorize current scope."))
    return _result(violations, fingerprint=fingerprint, decisions=records)


def _mode_allows_write(mode_writes: list[str], targets: tuple[str, ...]) -> bool:
    for target in targets:
        if any(
            entry == target or target.startswith(f"{entry}.") or entry.startswith(f"{target}.")
            for entry in mode_writes
        ):
            return True
    return False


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
    violations: list[dict[str, str]] = []
    if operation not in {"read", "write", "append", "delete"}:
        raise ContractIOError(f"Unsupported operation {operation!r}; expected read, write, append, or delete.")
    norm_path = validate_rel_path(path) if path != "project-layout" else path
    capabilities = matrix.get("capabilities", {})
    if roles_registry is None and actor.startswith("sdd."):
        roles_registry = load_roles_raw()
    role_cmds = (roles_registry or {}).get("commands") if isinstance(roles_registry, dict) else None
    reg_cmd = role_cmds.get(actor) if isinstance(role_cmds, dict) else None

    if actor not in capabilities and reg_cmd is None:
        violations.append(_violation("UNKNOWN_ACTOR", norm_path, f"Unknown or retired actor {actor!r} not in asset-ownership capabilities."))
        return _result(violations, actor=actor, path=norm_path, operation=operation, role=role, mode=mode)

    cap = dict(capabilities.get(actor) or {})
    if isinstance(reg_cmd, dict):
        # Authoritative single source of truth from contracts/roles.json for sdd.* commands
        cap["role"] = reg_cmd.get("role")
        cap["default_mode"] = reg_cmd.get("default_mode")
        cap["modes"] = reg_cmd.get("modes")
        mode_reads: list[str] = []
        mode_writes_union: list[str] = []
        for m_val in (reg_cmd.get("modes") or {}).values():
            if isinstance(m_val, dict):
                for item in m_val.get("reads") or []:
                    if item not in mode_reads:
                        mode_reads.append(item)
                for item in m_val.get("writes") or []:
                    if item not in mode_writes_union:
                        mode_writes_union.append(item)
        cap["reads"] = mode_reads
        cap["writes"] = mode_writes_union

    expected_role = cap.get("role")
    if role is not None and role != expected_role:
        violations.append(
            _violation(
                "ROLE_MISMATCH",
                norm_path,
                f"Operation {actor!r} binds exclusively to Role {expected_role!r}, not {role!r}.",
            )
        )

    effective_mode = mode
    cap_modes = cap.get("modes")
    mode_spec: dict[str, Any] | None = None
    if isinstance(cap_modes, dict) and cap_modes:
        if effective_mode is None:
            default_mode = cap.get("default_mode")
            if isinstance(default_mode, str) and default_mode in cap_modes:
                effective_mode = default_mode
            elif len(cap_modes) == 1:
                effective_mode = next(iter(cap_modes))
        if effective_mode is not None:
            if effective_mode not in cap_modes:
                violations.append(
                    _violation(
                        "INVALID_MODE",
                        norm_path,
                        f"Mode {effective_mode!r} is not valid for {actor!r}; allowed: {', '.join(sorted(cap_modes))}.",
                    )
                )
            else:
                mode_spec = cap_modes[effective_mode]

    if mode_spec is not None and operation != "read":
        mode_writes = list(mode_spec.get("writes") or [])
        if not mode_writes:
            violations.append(
                _violation(
                    "MODE_WRITE_VIOLATION",
                    norm_path,
                    f"Operation {actor!r} in mode {effective_mode!r} is strictly read-only and cannot {operation} {norm_path!r}.",
                )
            )
        required_decision = mode_spec.get("requires_human_decision")
        if required_decision and human_approved is not True:
            violations.append(
                _violation(
                    "MISSING_HUMAN_APPROVAL",
                    norm_path,
                    f"Operation {actor!r} in mode {effective_mode!r} requires verified {required_decision} before {operation} on {norm_path!r}.",
                )
            )
        if mode_spec.get("requires_non_empty_assignment") and has_assignment is not True:
            violations.append(
                _violation(
                    "EMPTY_TASK_ASSIGNMENT",
                    norm_path,
                    f"Operation {actor!r} requires an explicit non-empty Engine task assignment before {operation} on {norm_path!r}.",
                )
            )

    isolation = matrix.get("isolation_rules", {})
    asset_categories = matrix.get("asset_categories", {})
    policy_path = norm_path.casefold() if sys.platform == "win32" else norm_path
    core_contracts = asset_categories.get("governance", {}).get("artifacts", {}).get("core_contracts", {})
    is_core_contract_path = any(
        policy_path == prefix.rstrip("/") or policy_path.startswith(prefix)
        for prefix in core_contracts.get("paths", [])
    )
    if is_core_contract_path and operation != "read" and actor not in core_contracts.get("writers", []):
        violations.append(
            _violation("OWNERSHIP_VIOLATION", norm_path, f"Actor {actor!r} cannot {operation} read-only Core contract {norm_path!r}.")
        )

    engine_rule = isolation.get("engine_runtime_state", {})
    is_engine_path = (
        any(
            policy_path == prefix.rstrip("/") or policy_path.startswith(prefix)
            for prefix in engine_rule.get("path_prefixes", [])
        )
        or (policy_path.startswith(".sdd/workflows/") and policy_path.endswith(".lock"))
        or asset_category == "engine_runtime_state"
    )
    if is_engine_path:
        checkpoints = asset_categories.get("engine_runtime_state", {}).get("artifacts", {}).get("run_checkpoints", {})
        allowed = checkpoints.get("readers", []) if operation == "read" else engine_rule.get("allowed_writers", [])
        if actor not in allowed:
            violations.append(
                _violation("ENGINE_STATE_ISOLATION_VIOLATION", norm_path, f"Actor {actor!r} cannot {operation} Engine runtime state {norm_path!r}.")
            )

    explore_rule = isolation.get("explore_experiment", {})
    if actor == "explore-experiment" and operation != "read":
        allowed_prefixes = tuple(explore_rule.get("allowed_write_prefixes", []))
        is_allowed_explore = (
            norm_path.startswith(allowed_prefixes)
            or artifact_kind in {"explore_experiments", "evidence_records"}
        )
        if not is_allowed_explore or asset_category in set(explore_rule.get("forbidden_categories", [])) or artifact_kind == "formal_tests":
            violations.append(
                _violation(
                    "EXPERIMENT_ISOLATION_VIOLATION",
                    norm_path,
                    f"Explore experiment cannot {operation} non-experimental asset {norm_path!r} ({asset_category or artifact_kind or 'unspecified'}).",
                )
            )

    research_path = policy_path.startswith("tests/research/")
    if research_path:
        # Path ownership takes precedence over a caller-supplied category or kind.
        asset_category = "test_assets"
        artifact_kind = "research_evidence"
        if operation != "read" and actor != "sdd.research":
            violations.append(_violation("OWNERSHIP_VIOLATION", norm_path, "Research assets are written only by sdd.research."))
        elif operation != "read" and effective_mode == "EVALUATE":
            violations.append(_violation("MODE_WRITE_VIOLATION", norm_path, f"sdd.research in mode {effective_mode!r} writes only inside tests/explore/."))
    if operation != "read" and actor == "sdd.research" and not research_path and not policy_path.startswith("tests/explore/"):
        violations.append(_violation("OWNERSHIP_VIOLATION", norm_path, "Research writes are restricted to tests/research/ or declared tests/explore/."))

    if artifact_kind is None:
        base_name = Path(norm_path).name
        if norm_path.endswith("/contract.json") or norm_path == "contract.json":
            artifact_kind = "spec"
        elif norm_path.endswith("/spec.md") or norm_path == "spec.md":
            artifact_kind = "spec"
            if operation != "read":
                violations.append(
                    _violation(
                        "LEGACY_DATA_PROTOCOL",
                        norm_path,
                        "Legacy spec.md is retired for writes; use structured contract.json v2.0.",
                    )
                )
        elif norm_path.endswith("/prototype.html") or norm_path == "prototype.html":
            artifact_kind = "prototype"
        elif norm_path.endswith("/uat.json") or norm_path == "uat.json":
            artifact_kind = "uat_expectation"
        elif norm_path.endswith("/uat.md") or norm_path == "uat.md":
            artifact_kind = "uat_expectation"
            if operation != "read":
                violations.append(
                    _violation(
                        "LEGACY_DATA_PROTOCOL",
                        norm_path,
                        "Legacy uat.md is retired for writes; use structured uat.json.",
                    )
                )
        elif "/checklists/" in f"/{norm_path}":
            artifact_kind = "checklists"
        elif norm_path.endswith("/tasks.json") or norm_path == "tasks.json":
            artifact_kind = "tasks"
        elif norm_path.endswith("/tasks.md") or norm_path == "tasks.md":
            artifact_kind = "tasks"
            if operation != "read":
                violations.append(
                    _violation(
                        "LEGACY_DATA_PROTOCOL",
                        norm_path,
                        "Legacy tasks.md is retired for writes; use structured tasks.json.",
                    )
                )
        elif norm_path.endswith("/acceptance.md") or norm_path == "acceptance.md" or (norm_path.startswith("bugs/") and norm_path.endswith("/bug.md")):
            artifact_kind = "acceptance_findings"
        elif norm_path.startswith("bugs/"):
            artifact_kind = "bug_packages"
        elif norm_path.startswith("refactors/"):
            artifact_kind = "refactor_packages"
        elif norm_path == ".sdd/memory/constitution.md":
            artifact_kind = "constitution"
        elif norm_path == "AGENTS.md":
            artifact_kind = "agents_entrypoint"
        elif base_name in {"user-case.md", "blueprint.md"}:
            artifact_kind = "architecture_assets"
        elif norm_path.startswith("tests/explore/"):
            artifact_kind = "explore_experiments"
        elif norm_path.startswith("evidence/qa/"):
            artifact_kind = "qa_verification"
        elif norm_path.startswith("evidence/implement/"):
            artifact_kind = "implement_self_check"
        elif norm_path.startswith("evidence/analyst/"):
            artifact_kind = "analyst_repro_baseline"
        elif norm_path.startswith("evidence/"):
            artifact_kind = "evidence_records"

    is_req_contract = asset_category == "requirement_contract" or artifact_kind in {
        "spec",
        "prototype",
        "uat_expectation",
        "checklists",
    }
    if is_req_contract and operation != "read":
        req_rules = matrix.get("field_ownership", {}).get("requirement_contract", {})
        forbidden_uat_fields = set(req_rules.get("fields", {}).get("uat_execution_fields", {}).get("forbidden_fields", []))
        if field in forbidden_uat_fields or (artifact_kind == "uat_expectation" and field == "uat_execution_fields"):
            violations.append(
                _violation(
                    "UAT_EXPECTATION_WRITE_VIOLATION",
                    norm_path,
                    f"Execution/signoff field {field!r} cannot be written into UAT expectation contract by any actor.",
                )
            )
        if contract_state in set(req_rules.get("immutable_states", [])):
            violations.append(
                _violation(
                    "IMMUTABLE_APPROVED_REVISION",
                    norm_path,
                    f"Contract revision in state {contract_state!r} is immutable; {actor!r} cannot {operation} {norm_path!r}.",
                )
            )
        allowed_req_writers = {
            "spec": {"sdd.specify", "sdd.clarify"},
            "prototype": {"sdd.specify"},
            "uat_expectation": {"sdd.specify"},
            "checklists": {"sdd.specify", "sdd.clarify", "sdd.checklist"},
        }
        kind_key = artifact_kind if artifact_kind in allowed_req_writers else "spec"
        if actor not in allowed_req_writers[kind_key]:
            code = "UAT_EXPECTATION_WRITE_VIOLATION" if kind_key == "uat_expectation" else "OWNERSHIP_VIOLATION"
            violations.append(
                _violation(code, norm_path, f"Actor {actor!r} cannot {operation} requirement contract artifact {kind_key!r} ({norm_path!r}).")
            )
        elif kind_key == "checklists":
            is_author_self_check = field == "author_self_check" or norm_path.endswith("/checklists/requirements.md") or norm_path == "checklists/requirements.md"
            is_qa_review = field == "qa_review_checklist" or (not is_author_self_check and "/checklists/" in f"/{norm_path}")
            if is_author_self_check and actor == "sdd.checklist":
                violations.append(
                    _violation(
                        "FIELD_OWNERSHIP_VIOLATION",
                        norm_path,
                        "QA sdd.checklist maintains independent QA review checklists, not Analyst's built-in checklists/requirements.md.",
                    )
                )
            if is_qa_review and actor in {"sdd.specify", "sdd.clarify"}:
                violations.append(
                    _violation(
                        "FIELD_OWNERSHIP_VIOLATION",
                        norm_path,
                        f"Analyst operation {actor!r} cannot write QA review checklist {norm_path!r}.",
                    )
                )

    if artifact_kind == "tasks" and operation != "read":
        if field in {"runtime_continuation_pointers", "assigned_tasks", "current_batch", "run_id", "cursor", "resume_from"}:
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Runtime field {field!r} must live in Engine checkpoints, never tasks.json.")
            )
        elif field in {"checkboxes", "status", "verified_evidence_refs", "research_conclusion"} and actor != "sdd.implement":
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Only 'sdd.implement' (sdd-implementer) may update {field!r} in tasks.json, not {actor!r}.")
            )
        elif field in {"task_graph", "phases", "context", "verification_coverage"}:
            if actor != "sdd.tasks":
                violations.append(
                    _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Only 'sdd.tasks' (sdd-planner) may edit {field!r} in tasks.json, not {actor!r}.")
                )
        elif field == "convergence_phase":
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Actor {actor!r} cannot write convergence_phase; sdd.converge never writes tasks.json and sdd.tasks owns the task graph.")
            )
        elif field == "research_evidence_planning" and actor != "sdd.tasks":
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Only 'sdd.tasks' (sdd-planner) may write research_evidence_planning in tasks.json, not {actor!r}.")
            )
        elif field == "research_evidence_verified" and actor != "sdd.implement":
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Only 'sdd.implement' (sdd-implementer) may write research_evidence_verified in tasks.json, not {actor!r}.")
            )
        elif field == "research_evidence_table" and actor not in {"sdd.tasks", "sdd.implement"}:
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Actor {actor!r} cannot write research_evidence in tasks.json.")
            )
        elif field is None and actor not in {"sdd.tasks", "sdd.implement"}:
            violations.append(
                _violation("OWNERSHIP_VIOLATION", norm_path, f"Actor {actor!r} cannot modify tasks.json.")
            )

    if operation != "read":
        is_qa_evd = (
            policy_path.startswith("evidence/qa/")
            or field == "qa_verification"
            or artifact_kind == "qa_verification"
        )
        is_impl_evd = (
            policy_path.startswith("evidence/implement/")
            or field == "implement_self_check"
            or artifact_kind == "implement_self_check"
        )
        is_analyst_evd = (
            policy_path.startswith("evidence/analyst/")
            or field == "analyst_repro_baseline"
            or artifact_kind == "analyst_repro_baseline"
        )
        if is_qa_evd and not (actor == "sdd.converge" and effective_mode == "VERIFY"):
            violations.append(
                _violation(
                    "EVIDENCE_ISOLATION_VIOLATION",
                    norm_path,
                    f"Only 'sdd.converge' in VERIFY mode may write isolated QA evidence ({norm_path!r}), not {actor!r}.",
                )
            )
        elif is_impl_evd and actor not in {"sdd.implement", "explore-experiment"}:
            violations.append(
                _violation(
                    "EVIDENCE_ISOLATION_VIOLATION",
                    norm_path,
                    f"Only 'sdd.implement' or 'explore-experiment' may write implement self-check evidence ({norm_path!r}), not {actor!r}.",
                )
            )
        elif is_analyst_evd and actor not in {"sdd.bug", "sdd.refactor"}:
            violations.append(
                _violation(
                    "EVIDENCE_ISOLATION_VIOLATION",
                    norm_path,
                    f"Only 'sdd.bug' or 'sdd.refactor' may write analyst repro/baseline evidence ({norm_path!r}), not {actor!r}.",
                )
            )
        elif (
            actor == "sdd.converge"
            and effective_mode == "VERIFY"
            and policy_path.startswith("evidence/")
            and not policy_path.startswith("evidence/qa/")
        ):
            violations.append(
                _violation(
                    "EVIDENCE_ISOLATION_VIOLATION",
                    norm_path,
                    f"QA VERIFY must write strictly inside isolated 'evidence/qa/', not {norm_path!r}.",
                )
            )
        elif actor == "sdd.cleanup" and approved_paths is not None:
            norm_approved = {
                validate_rel_path(p) for p in approved_paths if isinstance(p, str) and p.strip()
            }
            if norm_path not in norm_approved:
                violations.append(
                    _violation(
                        "OUT_OF_APPROVED_CLEANUP_PLAN",
                        norm_path,
                        f"Cleanup target {norm_path!r} is outside the human-confirmed approved_paths plan.",
                    )
                )

    if artifact_kind == "acceptance_findings" and operation != "read":
        if operation == "delete":
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, "acceptance.md history is append-only and cannot be deleted.")
            )
        elif field == "runtime_continuation_pointers":
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, "Runtime continuation pointers must live in Engine checkpoints, never acceptance.md.")
            )
        elif field in {"fix_authorization", "acceptance_signoff"} and actor != "human":
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Only a verified human may record {field!r}, not {actor!r}.")
            )
        elif field == "verification_results":
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, "Verification execution results belong in version-bound evidence records, not expectation contracts.")
            )
        elif field == "repair_verification_links" and (
            actor not in {"sdd.implement", "sdd.bug"} or operation != "append"
        ):
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Only sdd.implement or sdd.bug may append repair_verification_links, not {actor!r} via {operation!r}.")
            )
        elif field == "scenario_progress" and (
            actor not in {"sdd.bug", "human"} or operation != "append"
        ):
            violations.append(
                _violation("FIELD_OWNERSHIP_VIOLATION", norm_path, f"Only sdd.bug or a human may append scenario_progress, not {actor!r} via {operation!r}.")
            )
        elif field not in {"repair_verification_links", "scenario_progress"} and actor not in {"sdd.bug", "human"}:
            violations.append(
                _violation("OWNERSHIP_VIOLATION", norm_path, f"Actor {actor!r} cannot modify acceptance.md.")
            )

    if artifact_kind == "bug_packages" and operation != "read" and actor not in {"sdd.bug", "human"}:
        violations.append(
            _violation("OWNERSHIP_VIOLATION", norm_path, f"Only 'sdd.bug' or a verified human may write bug packages, not {actor!r}.")
        )

    if artifact_kind == "refactor_packages" and operation != "read" and actor not in {"sdd.refactor", "human"}:
        violations.append(
            _violation("OWNERSHIP_VIOLATION", norm_path, f"Only 'sdd.refactor' or a verified human may write refactor packages, not {actor!r}.")
        )

    if (
        operation != "read"
        and actor in {
            "sdd.specify",
            "sdd.clarify",
            "sdd.research",
            "sdd.refactor",
            "sdd.bug",
            "sdd.architect",
            "sdd.constitution",
            "sdd.tasks",
            "sdd.checklist",
            "sdd.analyze",
            "sdd.converge",
        }
        and (asset_category == "product_implementation" or artifact_kind in {"source_and_config", "formal_tests"})
    ):
        violations.append(
            _violation("OWNERSHIP_VIOLATION", norm_path, f"Actor {actor!r} cannot modify product implementation or formal tests.")
        )

    if artifact_kind == "constitution" and operation != "read" and actor != "sdd.constitution":
        violations.append(
            _violation("OWNERSHIP_VIOLATION", norm_path, f"Only 'sdd.constitution' (sdd-architect) may update constitution.md, not {actor!r}.")
        )

    if artifact_kind in {"agents_entrypoint", "architecture_assets"} and operation != "read":
        if artifact_kind == "agents_entrypoint" and field == "agents_managed_index" and actor != "human":
            violations.append(
                _violation(
                    "FIELD_OWNERSHIP_VIOLATION",
                    norm_path,
                    f"AGENTS.md managed entry/index sections belong to mechanical onboarding, not {actor!r}.",
                )
            )
        elif actor not in {"sdd.architect", "human"}:
            violations.append(
                _violation(
                    "OWNERSHIP_VIOLATION",
                    norm_path,
                    f"Only 'sdd.architect' (APPLY with approval) or a human may update upper-tier asset {norm_path!r}, not {actor!r}.",
                )
            )

    if (artifact_kind == "human_decision" or field == "decision_record") and operation != "read" and actor != "human":
        violations.append(
            _violation("OWNERSHIP_VIOLATION", norm_path, f"Only a verified human actor may write human decision records, not {actor!r}.")
        )

    if operation != "read" and not violations:
        if mode_spec is not None:
            mode_writes = list(mode_spec.get("writes") or [])
            candidate_targets: list[str] = []
            if asset_category and artifact_kind:
                candidate_targets.append(f"{asset_category}.{artifact_kind}")
            if asset_category:
                candidate_targets.append(asset_category)
            if artifact_kind in {"qa_verification", "implement_self_check", "analyst_repro_baseline"}:
                candidate_targets.append(f"delivery_acceptance_records.evidence_records.{artifact_kind}")
            elif artifact_kind:
                for cat_name, cat_body in asset_categories.items():
                    if artifact_kind in (cat_body.get("artifacts") or {}):
                        candidate_targets.append(f"{cat_name}.{artifact_kind}")
                        candidate_targets.append(cat_name)
            if candidate_targets and not _mode_allows_write(mode_writes, tuple(candidate_targets)):
                violations.append(
                    _violation(
                        "MODE_WRITE_VIOLATION",
                        norm_path,
                        f"Actor {actor!r} in mode {effective_mode!r} lacks write permission for {norm_path!r}.",
                    )
                )

    if operation != "read" and asset_category and not violations:
        cat_spec = asset_categories.get(asset_category, {})
        artifacts_spec = cat_spec.get("artifacts", {})
        if artifact_kind and artifact_kind in artifacts_spec:
            allowed_writers = set(artifacts_spec[artifact_kind].get("writers", []))
            if actor not in allowed_writers:
                violations.append(
                    _violation(
                        "OWNERSHIP_VIOLATION",
                        norm_path,
                        f"Actor {actor!r} lacks write ownership for {asset_category}.{artifact_kind}.",
                    )
                )
        else:
            cap_writes = set(cap.get("writes", []))
            cat_match = any(
                entry == asset_category or entry.startswith(f"{asset_category}.")
                for entry in cap_writes
            )
            if not cat_match:
                violations.append(
                    _violation("OWNERSHIP_VIOLATION", norm_path, f"Actor {actor!r} lacks write ownership for asset category {asset_category!r}.")
                )

    return _result(
        violations,
        actor=actor,
        role=role or expected_role,
        mode=effective_mode,
        path=norm_path,
        operation=operation,
    )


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
) -> dict[str, Any]:
    """Validate and evaluate evidence reusability without inspecting producer identity."""
    violations: list[dict[str, str]] = []
    if not isinstance(evidence_data, dict):
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "evidence", "Evidence record must be a JSON object."))
        return _result(violations, reusable=False)

    if evidence_data.get("schema_version") != "1.0":
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "schema_version", "schema_version must be '1.0'."))
    evidence_id = evidence_data.get("evidence_id", "")
    if not isinstance(evidence_id, str) or not EVIDENCE_RE.fullmatch(evidence_id):
        violations.append(_violation("INVALID_ID", "evidence_id", f"Invalid evidence_id: {evidence_id!r}."))
    kind = evidence_data.get("evidence_kind")
    if kind not in EVIDENCE_KINDS:
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "evidence_kind", f"Unknown evidence_kind: {kind!r}."))

    subject = evidence_data.get("subject")
    target_refs: list[str] = []
    if not isinstance(subject, dict) or not isinstance(subject.get("object_id"), str) or not subject["object_id"].strip():
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "subject", "subject.object_id is required."))
    else:
        raw_refs = subject.get("target_refs")
        if not isinstance(raw_refs, list) or not raw_refs or not all(isinstance(x, str) and x.strip() for x in raw_refs):
            violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "subject.target_refs", "subject.target_refs must be a non-empty list."))
        else:
            target_refs = raw_refs

    for ref in expected_target_refs:
        if ref not in target_refs:
            violations.append(_violation("SCOPE_MISMATCH", "subject.target_refs", f"Evidence {evidence_id!r} does not cover target ref {ref!r}."))

    binding = evidence_data.get("version_binding")
    if not isinstance(binding, dict):
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "version_binding", "version_binding is required."))
    else:
        pv = binding.get("product_version")
        if product_version is not None:
            if not isinstance(pv, dict) or pv.get("version_id") != product_version:
                actual_pv = pv.get("version_id") if isinstance(pv, dict) else None
                violations.append(
                    _violation("VERSION_MISMATCH", "version_binding.product_version", f"Expected product_version {product_version!r}, got {actual_pv!r}.")
                )
        cref = binding.get("contract_ref")
        if contract_id is not None:
            if not isinstance(cref, dict) or cref.get("contract_id") != contract_id:
                violations.append(
                    _violation("CONTRACT_MISMATCH", "version_binding.contract_ref", f"Evidence contract_id does not match {contract_id!r}.")
                )
        if contract_revision is not None:
            if not isinstance(cref, dict) or cref.get("revision") != contract_revision:
                violations.append(
                    _violation(
                        "WRONG_VERSION_REFERENCE",
                        "version_binding.contract_ref.revision",
                        f"Expected contract revision {contract_revision!r}, got {cref.get('revision') if isinstance(cref, dict) else None!r}.",
                    )
                )
        if verify_files:
            if isinstance(cref, dict) and isinstance(cref.get("content_digests"), dict) and cref["content_digests"]:
                _verify_digests_map(
                    project_root,
                    cref["content_digests"],
                    violations,
                    field_path="version_binding.contract_ref.content_digests",
                    missing_code="STALE_EVIDENCE",
                    mismatch_code="STALE_EVIDENCE",
                )
            src_digests = binding.get("source_digests")
            if verify_source_digests and isinstance(src_digests, dict) and src_digests:
                _verify_digests_map(
                    project_root,
                    src_digests,
                    violations,
                    field_path="version_binding.source_digests",
                    missing_code="STALE_EVIDENCE",
                    mismatch_code="STALE_EVIDENCE",
                )

    env = evidence_data.get("environment")
    if not isinstance(env, dict):
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "environment", "environment metadata is required."))
    else:
        for req_key in ("os", "runtime", "deployment_target", "data_profile"):
            if not isinstance(env.get(req_key), str) or not env[req_key].strip():
                violations.append(_violation("INVALID_EVIDENCE_SCHEMA", f"environment.{req_key}", f"environment.{req_key} is required."))
        if env.get("contains_sensitive_data") is not False:
            violations.append(_violation("SENSITIVE_DATA_FORBIDDEN", "environment.contains_sensitive_data", "Evidence and test assets must never store sensitive data."))
        if expected_os is not None and env.get("os") != expected_os:
            violations.append(_violation("ENVIRONMENT_MISMATCH", "environment.os", f"Expected OS {expected_os!r}, got {env.get('os')!r}."))
        if expected_runtime is not None and env.get("runtime") != expected_runtime:
            violations.append(_violation("ENVIRONMENT_MISMATCH", "environment.runtime", f"Expected runtime {expected_runtime!r}, got {env.get('runtime')!r}."))

    inp = evidence_data.get("input")
    if not isinstance(inp, dict) or not isinstance(inp.get("summary"), str) or not inp["summary"].strip():
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "input", "input.summary is required."))
    method = evidence_data.get("method")
    if not isinstance(method, dict) or not isinstance(method.get("command_or_steps"), str) or not method["command_or_steps"].strip():
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "method", "method.command_or_steps is required."))
    if _parse_rfc3339(evidence_data.get("recorded_at")) is None:
        violations.append(_violation("INVALID_TIMESTAMP", "recorded_at", "recorded_at must be a valid RFC 3339 timestamp."))

    producer = evidence_data.get("producer")
    if (
        not isinstance(producer, dict)
        or not isinstance(producer.get("producer_kind"), str)
        or not producer["producer_kind"].strip()
        or not isinstance(producer.get("producer_id"), str)
        or not producer["producer_id"].strip()
    ):
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "producer", "producer metadata requires producer_kind and producer_id."))

    exec_status = evidence_data.get("execution_status")
    if exec_status not in EVIDENCE_STATUSES:
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "execution_status", f"Invalid execution_status: {exec_status!r}."))
    elif exec_status == "FALSIFIED" and kind != "EXPERIMENT_RUN":
        violations.append(_violation("INVALID_FALSIFIED_STATUS", "execution_status", "FALSIFIED status is valid only for EXPERIMENT_RUN evidence."))
    elif exec_status in {"NOT_RUN", "UNVERIFIABLE"}:
        violations.append(_violation("EVIDENCE_NOT_EXECUTED", "execution_status", f"Evidence {evidence_id!r} has status {exec_status!r} and cannot verify an outcome."))

    actual = evidence_data.get("actual_result")
    if not isinstance(actual, dict) or not isinstance(actual.get("summary"), str) or not actual["summary"].strip():
        violations.append(_violation("INVALID_EVIDENCE_SCHEMA", "actual_result", "actual_result.summary is required."))
    else:
        if require_before_after:
            ba = actual.get("before_after")
            if (
                not isinstance(ba, dict)
                or ba.get("before_status") != "FAILED"
                or ba.get("after_status") != "PASSED"
                or ba.get("comparable_conditions") is not True
            ):
                violations.append(
                    _violation(
                        "INVALID_BEFORE_AFTER_EVIDENCE",
                        "actual_result.before_after",
                        "Fix regression evidence must prove before_status='FAILED', after_status='PASSED', and comparable_conditions=true.",
                    )
                )
            else:
                before_version = ba.get("before_product_version")
                after_version = ba.get("after_product_version")
                if before_version and after_version and before_version == after_version:
                    violations.append(
                        _violation(
                            "INVALID_BEFORE_AFTER_EVIDENCE",
                            "actual_result.before_after",
                            "Before and after results must come from different product versions.",
                        )
                    )
                if product_version is not None and after_version and after_version != product_version:
                    violations.append(
                        _violation(
                            "VERSION_MISMATCH",
                            "actual_result.before_after.after_product_version",
                            f"After-fix result is bound to {after_version!r}, not target build {product_version!r}.",
                        )
                    )
            if kind == "REGRESSION_CHECK" and (
                not isinstance(method, dict)
                or method.get("reproducible") is not True
                or method.get("kind") != "automated_test"
            ):
                violations.append(
                    _violation(
                        "AGENT_DEPENDENT_VERIFICATION",
                        "method",
                        "Regression evidence must come from a reproducible automated_test; manual reproduction cannot replace it.",
                    )
                )
        if require_runnable_demo:
            artifacts = actual.get("artifacts")
            artifact_errors = _validate_demo_artifacts(
                project_root, artifacts, verify_files=verify_files
            )
            if (
                actual.get("demo_runnable") is not True
                or exec_status not in {"PASSED", "FALSIFIED"}
                or artifact_errors
            ):
                if artifact_errors:
                    violations.append(
                        _violation(
                            "DEMO_NOT_RUNNABLE",
                            "actual_result.artifacts",
                            " ".join(artifact_errors),
                        )
                    )
                if actual.get("demo_runnable") is not True or exec_status not in {"PASSED", "FALSIFIED"}:
                    violations.append(
                        _violation(
                            "DEMO_NOT_RUNNABLE",
                            "actual_result.demo_runnable",
                            "Requested Demo cannot be marked complete without runnable demo_runnable=true, existing artifacts, and executed outcome.",
                        )
                    )

    test_asset = evidence_data.get("test_asset")
    if check_promotion and not isinstance(test_asset, dict):
        violations.append(_violation("MISSING_TEST_ASSET_METADATA", "test_asset", "test_asset metadata is required for promotion/CI check."))
    elif isinstance(test_asset, dict):
        tid = test_asset.get("test_id", "")
        if not isinstance(tid, str) or not TEST_RE.fullmatch(tid):
            violations.append(_violation("INVALID_ID", "test_asset.test_id", f"Invalid test_id: {tid!r}."))
        lstate = test_asset.get("lifecycle_state")
        if lstate not in TEST_LIFECYCLE_STATES:
            violations.append(_violation("INVALID_TEST_LIFECYCLE", "test_asset.lifecycle_state", f"Unknown lifecycle_state: {lstate!r}."))
        ci_disc = test_asset.get("ci_discovery")
        reverse_imports = test_asset.get("reverse_imports", [])
        if reverse_imports and lstate == "EXPERIMENTAL":
            violations.append(
                _violation("EXPERIMENT_REVERSE_DEPENDENCY", "test_asset.reverse_imports", "Production code must never depend on experimental test assets.")
            )
        if lstate == "EXPERIMENTAL" and ci_disc != "excluded":
            violations.append(
                _violation("EXPERIMENT_NOT_EXCLUDED_FROM_CI", "test_asset.ci_discovery", "Experimental assets must declare ci_discovery='excluded'.")
            )
        if lstate == "PROMOTED":
            promo = test_asset.get("promotion_record")
            if (
                not isinstance(promo, dict)
                or promo.get("desensitized") is not True
                or not isinstance(method, dict)
                or method.get("reproducible") is not True
                or not isinstance(env, dict)
                or env.get("contains_sensitive_data") is not False
                or promo.get("target_ci_tier") not in CI_TIERS
                or ci_disc != promo.get("target_ci_tier")
                or not isinstance(promo.get("contract_or_finding_refs"), list)
                or not promo["contract_or_finding_refs"]
            ):
                violations.append(
                    _violation("INVALID_TEST_PROMOTION", "test_asset.promotion_record", "Promoted test asset requires explicit promotion_record, desensitized data, reproducible method, CI tier, and contract/finding refs.")
                )
        if lstate == "RETIRED" and not test_asset.get("retirement_reason") and not test_asset.get("superseded_by"):
            violations.append(
                _violation("INVALID_TEST_RETIREMENT", "test_asset.retirement_reason", "Retiring a test asset requires retirement_reason or superseded_by.")
            )

    reusable = (not violations) and exec_status in {"PASSED", "FALSIFIED"}
    return _result(
        violations,
        evidence_id=evidence_id,
        evidence_kind=kind,
        execution_status=exec_status,
        reusable=reusable,
    )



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
        violations.append(_violation("INVALID_STATE_SCHEMA", "domain_result", "domain_result must be an object."))
        return
    outcome = domain_result.get("outcome")
    if not isinstance(outcome, str) or not outcome.strip():
        violations.append(_violation("INVALID_STATE_SCHEMA", "domain_result.outcome", "domain_result.outcome is required."))
    elif ROUTING_OUTCOME_PREFIX_RE.match(outcome) or not DOMAIN_OUTCOME_RE.fullmatch(outcome):
        violations.append(_violation("ROUTING_DIRECTIVE_FORBIDDEN", "domain_result.outcome", f"Outcome {outcome!r} violates domain outcome rules."))

    stack: list[Any] = [domain_result]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            forbidden = sorted(FORBIDDEN_ROUTING_KEYS.intersection(cur))
            if forbidden:
                violations.append(
                    _violation("ROUTING_DIRECTIVE_FORBIDDEN", "domain_result", f"Routing key(s) forbidden in domain_result: {forbidden}.")
                )
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)


def _validate_finding_3d(finding: Any, path_prefix: str, violations: list[dict[str, str]]) -> None:
    if not isinstance(finding, dict):
        violations.append(_violation("INVALID_FINDING_SCHEMA", path_prefix, "Finding must be an object."))
        return
    fid = finding.get("finding_id", "")
    if not isinstance(fid, str) or not FINDING_RE.fullmatch(fid):
        violations.append(_violation("INVALID_ID", f"{path_prefix}.finding_id", f"Invalid finding_id: {fid!r}."))
    nature = finding.get("finding_nature")
    repro = finding.get("reproduction_evidence")
    disp = finding.get("disposition")
    if nature not in FINDING_NATURES:
        violations.append(_violation("INVALID_FINDING_NATURE", f"{path_prefix}.finding_nature", f"Invalid finding_nature: {nature!r}."))
    if repro not in REPRODUCTION_EVIDENCES:
        violations.append(_violation("INVALID_REPRODUCTION_EVIDENCE", f"{path_prefix}.reproduction_evidence", f"Invalid reproduction_evidence: {repro!r}."))
    if disp not in FINDING_DISPOSITIONS:
        violations.append(_violation("INVALID_FINDING_DISPOSITION", f"{path_prefix}.disposition", f"Invalid disposition: {disp!r}."))
    if nature == "PENDING" and (repro not in {"NOT_REPRODUCED", "BLOCKED"} or disp not in {"CLARIFY", "DEFER"}):
        violations.append(
            _violation(
                "INVALID_PENDING_FINDING",
                path_prefix,
                f"Pending finding {fid!r} requires NOT_REPRODUCED or BLOCKED evidence and a CLARIFY or DEFER disposition.",
            )
        )
    if repro == "NOT_REPRODUCED" and disp == "FIX":
        violations.append(_violation("FIX_WITHOUT_REPRODUCTION", path_prefix, f"Finding {fid!r} cannot have disposition='FIX' when NOT_REPRODUCED."))
    if nature == "SPEC_CONFORMING" and disp == "FIX":
        violations.append(_violation("CHANGE_REQUEST_MASKED_AS_FIX", path_prefix, f"Finding {fid!r} is SPEC_CONFORMING and must become CHANGE_REQUEST/NO_CHANGE/DEFER, not FIX."))
    if nature in {"UNSPECIFIED", "CONTRACT_CONFLICT"} and disp == "FIX":
        violations.append(_violation("AMBIGUITY_MASKED_AS_FIX", path_prefix, f"Finding {fid!r} has nature {nature!r} and must route to CLARIFY/DEFER, not FIX."))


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
    """Return the statuses (PASSED/FAILED/SKIPPED) found per test id in a JUnit XML report."""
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
    results: dict[str, set[str]] = {}
    for case in root.iter("testcase"):
        name = case.get("name")
        if not name:
            continue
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


def _load_report_set(
    project_root: Path,
    reports: Any,
    product_version: str | None,
    revision: str | None,
    violations: list[dict[str, str]],
    *,
    allow_before: bool,
) -> dict[str, dict[str, Any]]:
    """Validate recorded standard-entry test reports and parse each one by ``report_id``.

    An ``AFTER_FIX`` report (the default) must be bound to the target build. A
    ``BEFORE_FIX`` report (Accept only) records the failing run on the earlier build.
    """
    loaded: dict[str, dict[str, Any]] = {}
    if reports is None:
        return loaded
    if not isinstance(reports, list):
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "test_reports", "test_reports must be a list."))
        return loaded
    seen: set[str] = set()
    for idx, report in enumerate(reports):
        prefix = f"test_reports[{idx}]"
        before = len(violations)
        if not isinstance(report, dict):
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", prefix, "Test report entry must be an object."))
            continue
        report_id = report.get("report_id")
        if not isinstance(report_id, str) or not report_id.strip() or report_id in seen:
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", f"{prefix}.report_id", "report_id must be a unique non-empty string."))
        else:
            seen.add(report_id)
        phase = report.get("phase", "AFTER_FIX")
        if phase not in {"BEFORE_FIX", "AFTER_FIX"} or (phase == "BEFORE_FIX" and not allow_before):
            violations.append(
                _violation("INVALID_VERIFICATION_SCHEMA", f"{prefix}.phase", "phase must be AFTER_FIX (BEFORE_FIX is valid only for Accept repair verification).")
            )
        if report.get("format") != "junit-xml":
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", f"{prefix}.format", "format must be 'junit-xml'."))
        digest = report.get("digest")
        if not isinstance(digest, str) or not DIGEST_RE.fullmatch(digest):
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", f"{prefix}.digest", "digest must be 'sha256:<64 lowercase hex>'."))
        entrypoint = report.get("entrypoint")
        if not isinstance(entrypoint, str) or not entrypoint.strip():
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", f"{prefix}.entrypoint", "entrypoint must name the project's standard test entry."))
        if phase == "BEFORE_FIX":
            report_version = report.get("product_version")
            if not isinstance(report_version, str) or not report_version.strip():
                violations.append(
                    _violation("INVALID_VERIFICATION_SCHEMA", f"{prefix}.product_version", "A BEFORE_FIX report must name the build it ran against.")
                )
        elif product_version is not None and report.get("product_version") != product_version:
            violations.append(
                _violation("VERSION_MISMATCH", f"{prefix}.product_version", f"Report is bound to {report.get('product_version')!r}, not target build {product_version!r}.")
            )
        if revision is not None and report.get("contract_revision") != revision:
            violations.append(
                _violation("WRONG_VERSION_REFERENCE", f"{prefix}.contract_revision", f"Report is bound to {report.get('contract_revision')!r}, not contract revision {revision!r}.")
            )
        target_refs = report.get("target_refs")
        validated_target_refs: list[str] | None = None
        if target_refs is not None:
            if (
                not isinstance(target_refs, list)
                or not target_refs
                or not all(isinstance(r, str) and r.strip() for r in target_refs)
            ):
                violations.append(
                    _violation(
                        "INVALID_VERIFICATION_SCHEMA",
                        f"{prefix}.target_refs",
                        "target_refs must be a non-empty list of non-empty strings when present.",
                    )
                )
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
                violations.append(
                    _violation(
                        "INVALID_VERIFICATION_SCHEMA",
                        f"{prefix}.target_tests",
                        "target_tests must be a non-empty mapping from ref ID to non-empty list of test IDs.",
                    )
                )
            else:
                validated_target_tests = {k: list(v) for k, v in target_tests.items()}
        if len(violations) > before:
            continue
        try:
            target = checked_regular_file(project_root, report.get("path"))
            raw = target.read_bytes()
        except (ContractIOError, OSError) as exc:
            violations.append(_violation("INVALID_TEST_REPORT", f"{prefix}.path", f"Cannot read test report: {exc}"))
            continue
        if "sha256:" + hashlib.sha256(raw).hexdigest() != digest:
            violations.append(_violation("STALE_TEST_REPORT", f"{prefix}.digest", f"Test report {report.get('path')!r} no longer matches its recorded digest."))
            continue
        try:
            parsed = _parse_junit_report(raw)
        except UnsafeTestReport as exc:
            violations.append(_violation("UNSAFE_TEST_REPORT", f"{prefix}.path", str(exc)))
            continue
        except ContractIOError as exc:
            violations.append(_violation("INVALID_TEST_REPORT", f"{prefix}.path", str(exc)))
            continue
        loaded[report_id] = {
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
    """Validate recorded standard-entry test reports and merge their per-test statuses."""
    loaded = _load_report_set(project_root, reports, product_version, revision, violations, allow_before=False)
    return _merge_report_results(loaded)

def _evidence_matches_scope(
    record: dict[str, Any],
    product_version: str | None,
    contract_id: str | None,
    revision: str | None,
) -> bool:
    """Return True when *record* belongs to the same build, contract, and revision."""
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
    baseline: Any,
    product_version: str | None,
    contract_id: str | None,
    revision: str | None,
    included: list[str],
    passing_exact: dict[str, set[str]],
    human_exact: set[str],
    not_applicable_exact: set[str],
    violations: list[dict[str, str]],
) -> None:
    """Check READY_FOR_ACCEPTANCE against the independent authorization and Converge baseline."""

    def bad(code: str, path: str, message: str) -> None:
        violations.append(_violation(code, path, message))

    if not isinstance(baseline, dict):
        bad("INVALID_VERIFICATION_SCHEMA", "deliver_baseline", "deliver_baseline must be a JSON object.")
        return

    b_contract = baseline.get("contract_id")
    b_rev = baseline.get("contract_revision")
    b_version = baseline.get("product_version")
    b_included = baseline.get("included")
    b_excluded = baseline.get("excluded", [])
    if not isinstance(b_contract, str) or not b_contract.strip():
        bad("INVALID_VERIFICATION_SCHEMA", "deliver_baseline.contract_id", "Baseline requires contract_id.")
    elif contract_id is not None and b_contract != contract_id:
        bad("CONTRACT_MISMATCH", "domain_result.scope.object_id", f"State contract {contract_id!r} does not match approved contract {b_contract!r}.")
    if not isinstance(b_rev, str) or not REVISION_RE.fullmatch(b_rev):
        bad("INVALID_VERIFICATION_SCHEMA", "deliver_baseline.contract_revision", "Baseline requires contract_revision (vN).")
    elif revision is not None and b_rev != revision:
        bad("WRONG_VERSION_REFERENCE", "domain_result.scope.contract_revision", f"State revision {revision!r} does not match approved revision {b_rev!r}.")
    if b_version is not None:
        if not isinstance(b_version, str) or not b_version.strip():
            bad("INVALID_VERIFICATION_SCHEMA", "deliver_baseline.product_version", "Baseline product_version must be a non-empty string.")
        elif product_version is not None and b_version != product_version:
            bad("VERSION_MISMATCH", "product_version", f"State build {product_version!r} does not match verified deliverable build {b_version!r}.")
    if not isinstance(b_included, list) or not b_included or not all(isinstance(x, str) and x.strip() for x in b_included):
        bad("INVALID_VERIFICATION_SCHEMA", "deliver_baseline.included", "Baseline requires a non-empty included scope list.")
    else:
        for req_ref in b_included:
            if req_ref not in included:
                bad("OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Approved scope item {req_ref!r} is missing from READY_FOR_ACCEPTANCE scope.")
    if not isinstance(b_excluded, list) or not all(isinstance(x, str) and x.strip() for x in b_excluded):
        bad("INVALID_VERIFICATION_SCHEMA", "deliver_baseline.excluded", "Baseline excluded must be a list of strings.")
    else:
        for exc_ref in b_excluded:
            if exc_ref in included:
                bad("OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Excluded scope item {exc_ref!r} cannot appear in READY_FOR_ACCEPTANCE scope.")

    required_conditions = baseline.get("required_conditions")
    if not isinstance(required_conditions, list) or not required_conditions:
        bad("MISSING_REQUIRED_VERIFICATION", "deliver_baseline.required_conditions", "Baseline must supply Converge's non-empty required_conditions list.")
        return
    for idx, entry in enumerate(required_conditions):
        prefix = f"deliver_baseline.required_conditions[{idx}]"
        if not isinstance(entry, dict):
            bad("INVALID_VERIFICATION_SCHEMA", prefix, "Required condition entry must be an object.")
            continue
        cond_ref = entry.get("condition_ref")
        layer = entry.get("layer")
        not_applicable = entry.get("not_applicable", False)
        if (
            not isinstance(cond_ref, str) or not cond_ref.strip()
            or layer not in VERIFICATION_LAYERS
            or not isinstance(not_applicable, bool)
            or (not_applicable and layer != "INTEGRATION")
        ):
            bad("INVALID_VERIFICATION_SCHEMA", prefix, "Required condition entry needs condition_ref and a valid layer (not_applicable is INTEGRATION only).")
            continue
        if layer == "HUMAN_JUDGMENT":
            if cond_ref not in human_exact:
                bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Audited HUMAN_JUDGMENT condition {cond_ref!r} is missing from required_verifications.")
        elif layer == "INTEGRATION" and not_applicable:
            if layer not in passing_exact.get(cond_ref, set()) and cond_ref not in not_applicable_exact:
                bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Audited INTEGRATION condition {cond_ref!r} has neither a passing verification nor a valid not_applicable_reason.")
        elif layer not in passing_exact.get(cond_ref, set()):
            bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Audited {layer} verification for {cond_ref!r} is missing or failed.")


def _check_ready_for_acceptance(
    project_root: Path,
    state_data: dict[str, Any],
    domain_result: Any,
    human_state: Any,
    records_by_id: dict[str, dict[str, Any]],
    violations: list[dict[str, str]],
    *,
    deliver_baseline: Any = None,
) -> None:
    """Require every objective condition in scope to be verified by a passing result for this build."""

    def bad(code: str, path: str, message: str) -> None:
        violations.append(_violation(code, path, message))

    if not isinstance(domain_result, dict):
        return
    product_version = state_data.get("product_version")
    if not isinstance(product_version, str) or not product_version.strip():
        bad("INVALID_VERIFICATION_SCHEMA", "product_version", "READY_FOR_ACCEPTANCE requires the target build product_version.")
        product_version = None
    scope = domain_result.get("scope")
    contract_id = revision = None
    included: list[str] = []
    if (
        isinstance(scope, dict)
        and isinstance(scope.get("object_id"), str) and scope["object_id"].strip()
        and isinstance(scope.get("contract_revision"), str) and REVISION_RE.fullmatch(scope["contract_revision"])
        and isinstance(scope.get("included"), list) and scope["included"]
        and all(isinstance(ref, str) and ref.strip() for ref in scope["included"])
    ):
        contract_id, revision, included = scope["object_id"], scope["contract_revision"], scope["included"]
    else:
        bad(
            "INVALID_VERIFICATION_SCHEMA",
            "domain_result.scope",
            "READY_FOR_ACCEPTANCE requires scope.object_id, scope.contract_revision and a non-empty scope.included list.",
        )
    if human_state != "PENDING":
        bad("HUMAN_DECISION_NOT_PENDING", "human_decision_state", "Deliver must leave the human decision PENDING.")

    results = _load_test_reports(project_root, state_data.get("test_reports"), product_version, revision, violations)

    items = domain_result.get("required_verifications")
    if not isinstance(items, list) or not items:
        bad("INVALID_VERIFICATION_SCHEMA", "domain_result.required_verifications", "required_verifications must be a non-empty list.")
        return

    passing_exact: dict[str, set[str]] = {}
    passing_base: dict[str, set[str]] = {}
    human_exact: set[str] = set()
    human_base: set[str] = set()
    not_applicable_exact: set[str] = set()
    for idx, item in enumerate(items):
        prefix = f"domain_result.required_verifications[{idx}]"
        if not isinstance(item, dict):
            bad("INVALID_VERIFICATION_SCHEMA", prefix, "Verification item must be an object.")
            continue
        ref, layer = item.get("condition_ref"), item.get("layer")
        tests, evidence_refs = item.get("tests", []), item.get("evidence_refs", [])
        reason = item.get("not_applicable_reason")
        shape_ok = (
            isinstance(ref, str) and ref.strip()
            and layer in VERIFICATION_LAYERS
            and isinstance(tests, list) and all(isinstance(t, str) and t.strip() for t in tests)
            and isinstance(evidence_refs, list) and all(isinstance(e, str) and EVIDENCE_RE.fullmatch(e) for e in evidence_refs)
            and (reason is None or (isinstance(reason, str) and reason.strip()))
        )
        if not shape_ok:
            bad("INVALID_VERIFICATION_SCHEMA", prefix, "Verification item needs condition_ref, a known layer, and well-formed tests/evidence_refs.")
            continue
        base = ref.split("/", 1)[0]
        if layer == "HUMAN_JUDGMENT":
            if tests or evidence_refs or reason is not None:
                bad("INVALID_VERIFICATION_SCHEMA", prefix, "HUMAN_JUDGMENT items cannot carry automated verification.")
            else:
                human_exact.add(ref)
                human_base.add(base)
            continue
        if reason is not None:
            if layer != "INTEGRATION" or tests or evidence_refs:
                bad("INVALID_VERIFICATION_SCHEMA", prefix, "not_applicable_reason is allowed only for an INTEGRATION item without tests or evidence.")
            else:
                not_applicable_exact.add(ref)
            continue
        if not tests and not evidence_refs:
            bad("MISSING_REQUIRED_VERIFICATION", prefix, f"{layer} verification for {ref!r} names no test or result.")
            continue

        item_ok = True
        for test_id in tests:
            statuses = results.get(test_id)
            if not statuses:
                item_ok = False
                bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Test {test_id!r} for {ref!r} was not discovered or executed by the standard entry.")
            elif {"PASSED", "FAILED"} <= statuses:
                item_ok = False
                bad("CONFLICTING_VERIFICATION_RESULTS", prefix, f"Test {test_id!r} both passed and failed in the recorded runs.")
            elif "FAILED" in statuses:
                item_ok = False
                bad("REQUIRED_VERIFICATION_FAILED", prefix, f"Test {test_id!r} for {ref!r} failed.")
            elif "PASSED" not in statuses:
                item_ok = False
                bad("REQUIRED_VERIFICATION_SKIPPED", prefix, f"Test {test_id!r} for {ref!r} was skipped and has no passing result.")
        allowed_kinds = {"automated_test", "live_product_run"} if layer == "DELIVERABLE" else {"automated_test"}
        for evidence_id in evidence_refs:
            record = records_by_id.get(evidence_id)
            if record is None:
                item_ok = False
                bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Evidence {evidence_id!r} is not a valid record in this state.")
                continue
            if record.get("execution_status") != "PASSED":
                item_ok = False
                bad("REQUIRED_VERIFICATION_FAILED", prefix, f"Evidence {evidence_id!r} has status {record.get('execution_status')!r}.")
                continue
            subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
            if base not in (subject.get("target_refs") or []):
                item_ok = False
                bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Evidence {evidence_id!r} does not cover condition {base!r}.")
                continue
            binding = record.get("version_binding") if isinstance(record.get("version_binding"), dict) else {}
            pv = binding.get("product_version")
            cref = binding.get("contract_ref")
            if product_version is not None and not (isinstance(pv, dict) and pv.get("version_id") == product_version):
                item_ok = False
                bad("VERSION_MISMATCH", prefix, f"Evidence {evidence_id!r} is not bound to target build {product_version!r}.")
            if contract_id is not None and not (isinstance(cref, dict) and cref.get("contract_id") == contract_id):
                item_ok = False
                bad("CONTRACT_MISMATCH", prefix, f"Evidence {evidence_id!r} is not bound to contract {contract_id!r}.")
            if revision is not None and not (isinstance(cref, dict) and cref.get("revision") == revision):
                item_ok = False
                bad("WRONG_VERSION_REFERENCE", prefix, f"Evidence {evidence_id!r} is not bound to contract revision {revision!r}.")
            method = record.get("method") if isinstance(record.get("method"), dict) else {}
            if method.get("reproducible") is not True or method.get("kind") not in allowed_kinds:
                item_ok = False
                bad(
                    "AGENT_DEPENDENT_VERIFICATION",
                    prefix,
                    f"Evidence {evidence_id!r} is not an independently reproducible {'/'.join(sorted(allowed_kinds))} result.",
                )
        for record_id, record in records_by_id.items():
            if record_id in evidence_refs or record.get("execution_status") != "FAILED":
                continue
            subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
            if base in (subject.get("target_refs") or []) and _evidence_matches_scope(
                record, product_version, contract_id, revision,
            ):
                item_ok = False
                bad("CONFLICTING_VERIFICATION_RESULTS", prefix, f"Evidence {record_id!r} failed for {base!r} on the same build.")
        if item_ok:
            passing_exact.setdefault(ref, set()).add(layer)
            passing_base.setdefault(base, set()).add(layer)

    for idx, ref in enumerate(included):
        ref_base = ref.split("/", 1)[0]
        has_detail = "/" in ref
        if _COVERAGE_REQUIRED_REF_RE.fullmatch(ref_base):
            needs_objective = True
            covered = (ref in passing_exact) if has_detail else (ref in passing_base)
        elif SC_RE.fullmatch(ref_base):
            needs_objective = False
            covered = (
                (ref in passing_exact or ref in human_exact)
                if has_detail
                else (ref in passing_base or ref in human_base)
            )
        else:
            continue
        if not covered:
            kind = "objective verification" if needs_objective else "verification"
            bad("MISSING_REQUIRED_VERIFICATION", f"domain_result.scope.included[{idx}]", f"Scope item {ref!r} has no passing {kind}.")
    if not any("DELIVERABLE" in layers for layers in passing_exact.values()):
        bad("MISSING_DELIVERABLE_VERIFICATION", "domain_result.required_verifications", "No passing DELIVERABLE verification shows the actual build runs in the acceptance environment.")
    if deliver_baseline is not None:
        _validate_deliver_baseline(
            deliver_baseline,
            product_version,
            contract_id,
            revision,
            included,
            passing_exact,
            human_exact,
            not_applicable_exact,
            violations,
        )


def _accept_scope(
    domain_result: dict[str, Any], violations: list[dict[str, str]], message: str,
) -> tuple[str | None, str | None, str | None, list[str], list[str]]:
    """Return (object_id, contract_id, revision, included, excluded) of an Accept scope, or Nones."""
    scope = domain_result.get("scope")
    if (
        isinstance(scope, dict)
        and isinstance(scope.get("object_id"), str) and scope["object_id"].strip()
        and isinstance(scope.get("contract_revision"), str) and REVISION_RE.fullmatch(scope["contract_revision"])
        and isinstance(scope.get("included"), list) and scope["included"]
        and all(isinstance(ref, str) and ref.strip() for ref in scope["included"])
        and isinstance(scope.get("excluded", []), list)
        and all(isinstance(ref, str) and ref.strip() for ref in scope.get("excluded", []))
        and (scope.get("contract_id") is None or (isinstance(scope["contract_id"], str) and CONTRACT_ID_RE.fullmatch(scope["contract_id"])))
    ):
        included = list(scope["included"])
        excluded = list(scope.get("excluded", []))
        overlap = sorted(set(included) & set(excluded))
        if overlap:
            violations.append(
                _violation("CONFLICTING_AUTHORIZATION_SCOPE", "domain_result.scope", f"Scope items appear in both included and excluded: {overlap}.")
            )
        return scope["object_id"], scope.get("contract_id") or scope["object_id"], scope["contract_revision"], included, excluded
    violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "domain_result.scope", message))
    return None, None, None, [], []


def _check_accept_repair_verification(
    project_root: Path,
    state_data: dict[str, Any],
    domain_result: Any,
    human_state: Any,
    records_by_id: dict[str, dict[str, Any]],
    violations: list[dict[str, str]],
) -> None:
    """Require every repaired finding and scoped condition to pass on the fixed build.

    One standard-entry run may cover several findings; each finding links to the tests that
    failed before the fix (earlier build) and pass now (this build). Manual reproduction,
    skipped, failed, stale, conflicting or wrong-build results never qualify.
    """

    def bad(code: str, path: str, message: str) -> None:
        violations.append(_violation(code, path, message))

    if not isinstance(domain_result, dict):
        return
    outcome = domain_result.get("outcome")
    product_version = state_data.get("product_version")
    if not isinstance(product_version, str) or not product_version.strip():
        bad("INVALID_VERIFICATION_SCHEMA", "product_version", f"{outcome} requires the fixed build product_version.")
        product_version = None
    _, contract_id, revision, included, _excluded = _accept_scope(
        domain_result, violations,
        f"{outcome} requires scope.object_id, scope.contract_revision and a non-empty scope.included list.",
    )
    if human_state != "PENDING":
        bad("HUMAN_DECISION_NOT_PENDING", "human_decision_state", f"{outcome} must leave the human decision PENDING.")

    reports = _load_report_set(
        project_root, state_data.get("test_reports"), product_version, revision, violations, allow_before=True,
    )
    after_by_id = {rid: rep for rid, rep in reports.items() if rep["phase"] == "AFTER_FIX"}
    before_by_id = {rid: rep for rid, rep in reports.items() if rep["phase"] == "BEFORE_FIX"}

    items = domain_result.get("required_verifications")
    if not isinstance(items, list) or not items:
        bad("INVALID_VERIFICATION_SCHEMA", "domain_result.required_verifications", "required_verifications must be a non-empty list.")
        return

    passing_exact: set[str] = set()
    passing_base: set[str] = set()
    human_exact: set[str] = set()
    human_base: set[str] = set()
    regression_findings: set[str] = set()
    all_after_results = _merge_report_results(after_by_id)
    for idx, item in enumerate(items):
        prefix = f"domain_result.required_verifications[{idx}]"
        if not isinstance(item, dict):
            bad("INVALID_VERIFICATION_SCHEMA", prefix, "Verification item must be an object.")
            continue
        ref, layer = item.get("condition_ref"), item.get("layer")
        tests, evidence_refs = item.get("tests", []), item.get("evidence_refs", [])
        reason, finding_refs = item.get("not_applicable_reason"), item.get("finding_refs", [])
        before_fix, after_ids = item.get("before_fix"), item.get("after_report_ids")
        shape_ok = (
            isinstance(ref, str) and ref.strip()
            and layer in VERIFICATION_LAYERS
            and isinstance(tests, list) and all(isinstance(t, str) and t.strip() for t in tests)
            and isinstance(evidence_refs, list) and all(isinstance(e, str) and EVIDENCE_RE.fullmatch(e) for e in evidence_refs)
            and isinstance(finding_refs, list) and all(isinstance(f, str) and FINDING_RE.fullmatch(f) for f in finding_refs)
            and (reason is None or (isinstance(reason, str) and reason.strip()))
            and (before_fix is None or isinstance(before_fix, dict))
            and (after_ids is None or (isinstance(after_ids, list) and after_ids and all(isinstance(r, str) and r.strip() for r in after_ids)))
            and (item.get("regression") is None or isinstance(item["regression"], bool))
        )
        if not shape_ok:
            bad("INVALID_VERIFICATION_SCHEMA", prefix, "Verification item needs condition_ref, a known layer, and well-formed tests, evidence, finding and report references.")
            continue
        base = ref.split("/", 1)[0]
        covered = set(finding_refs) | ({base} if FINDING_RE.fullmatch(base) else set())
        if layer == "HUMAN_JUDGMENT":
            if tests or evidence_refs or reason is not None or before_fix is not None:
                bad("INVALID_VERIFICATION_SCHEMA", prefix, "HUMAN_JUDGMENT items cannot carry automated verification.")
            else:
                human_exact.add(ref)
                human_base.add(base)
            continue
        if reason is not None:
            if layer != "INTEGRATION" or tests or evidence_refs or before_fix is not None:
                bad("INVALID_VERIFICATION_SCHEMA", prefix, "not_applicable_reason is allowed only for an INTEGRATION item without tests, evidence or before-fix results.")
            continue
        if not tests and not evidence_refs:
            bad("MISSING_REQUIRED_VERIFICATION", prefix, f"{layer} verification for {ref!r} names no test or result.")
            continue

        item_ok = True
        pool_ids = None
        if after_ids is not None:
            pool_ids = set(after_ids)
            for report_id in after_ids:
                if report_id not in after_by_id:
                    item_ok = False
                    bad("MISSING_REQUIRED_VERIFICATION", prefix, f"{report_id!r} is not a recorded AFTER_FIX report.")
        results = _merge_report_results(after_by_id, pool_ids)
        for test_id in tests:
            statuses = results.get(test_id)
            all_statuses = all_after_results.get(test_id, set())
            if not statuses:
                item_ok = False
                bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Test {test_id!r} for {ref!r} was not discovered or executed by the standard entry on the fixed build.")
            elif {"PASSED", "FAILED"} <= statuses:
                item_ok = False
                bad("CONFLICTING_VERIFICATION_RESULTS", prefix, f"Test {test_id!r} both passed and failed in the recorded runs.")
            elif "FAILED" in statuses:
                item_ok = False
                bad("REQUIRED_VERIFICATION_FAILED", prefix, f"Test {test_id!r} for {ref!r} failed.")
            elif "PASSED" not in statuses:
                item_ok = False
                bad("REQUIRED_VERIFICATION_SKIPPED", prefix, f"Test {test_id!r} for {ref!r} was skipped and has no passing result.")
            elif pool_ids is not None and "FAILED" in all_statuses:
                item_ok = False
                if "PASSED" in all_statuses:
                    bad("CONFLICTING_VERIFICATION_RESULTS", prefix, f"Test {test_id!r} passed in selected reports but failed in another AFTER_FIX report on the fixed build.")
                else:
                    bad("REQUIRED_VERIFICATION_FAILED", prefix, f"Test {test_id!r} failed in another AFTER_FIX report on the fixed build.")

        item_regression = False
        if before_fix is not None:
            before_report = before_by_id.get(before_fix.get("report_id"))
            earlier_version = before_fix.get("product_version")
            names = before_fix.get("tests") or tests
            problem = None
            if layer not in {"UNIT", "INTEGRATION"} or not tests:
                problem = "Regression proof needs automated tests at the UNIT or INTEGRATION layer."
            elif before_fix.get("comparable_conditions") is not True:
                problem = "Before and after runs must use comparable conditions."
            elif before_report is None:
                problem = f"{before_fix.get('report_id')!r} is not a recorded BEFORE_FIX report."
            elif not isinstance(earlier_version, str) or earlier_version != before_report["product_version"] or earlier_version == product_version:
                problem = "The failing run must come from an earlier build than the fixed build."
            elif not isinstance(names, list) or not set(names) <= set(tests):
                problem = "before_fix.tests must be a subset of the post-fix tests."
            else:
                for test_id in names:
                    statuses = before_report["results"].get(test_id, set())
                    if "FAILED" not in statuses or "PASSED" in statuses:
                        problem = f"Test {test_id!r} did not fail before the fix on {earlier_version!r}."
                        break
            if problem is None:
                item_regression = True
            else:
                item_ok = False
                bad("INVALID_BEFORE_AFTER_EVIDENCE", prefix, problem)

        allowed_kinds = {"automated_test", "live_product_run"} if layer == "DELIVERABLE" else {"automated_test"}
        for evidence_id in evidence_refs:
            record = records_by_id.get(evidence_id)
            if record is None:
                item_ok = False
                bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Evidence {evidence_id!r} is not a valid record in this state.")
                continue
            if record.get("execution_status") != "PASSED":
                item_ok = False
                bad("REQUIRED_VERIFICATION_FAILED", prefix, f"Evidence {evidence_id!r} has status {record.get('execution_status')!r}.")
                continue
            subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
            targets = subject.get("target_refs") or []
            if base not in targets or not set(finding_refs) <= set(targets):
                item_ok = False
                bad("MISSING_REQUIRED_VERIFICATION", prefix, f"Evidence {evidence_id!r} does not cover {sorted({base, *finding_refs})}.")
                continue
            binding = record.get("version_binding") if isinstance(record.get("version_binding"), dict) else {}
            pv, cref = binding.get("product_version"), binding.get("contract_ref")
            if product_version is not None and not (isinstance(pv, dict) and pv.get("version_id") == product_version):
                item_ok = False
                bad("VERSION_MISMATCH", prefix, f"Evidence {evidence_id!r} is not bound to target build {product_version!r}.")
            if contract_id is not None and not (isinstance(cref, dict) and cref.get("contract_id") == contract_id):
                item_ok = False
                bad("CONTRACT_MISMATCH", prefix, f"Evidence {evidence_id!r} is not bound to contract {contract_id!r}.")
            if revision is not None and not (isinstance(cref, dict) and cref.get("revision") == revision):
                item_ok = False
                bad("WRONG_VERSION_REFERENCE", prefix, f"Evidence {evidence_id!r} is not bound to contract revision {revision!r}.")
            method = record.get("method") if isinstance(record.get("method"), dict) else {}
            if method.get("reproducible") is not True or method.get("kind") not in allowed_kinds:
                item_ok = False
                bad(
                    "AGENT_DEPENDENT_VERIFICATION", prefix,
                    f"Evidence {evidence_id!r} is not an independently reproducible {'/'.join(sorted(allowed_kinds))} result.",
                )
                continue
            if record.get("evidence_kind") == "REGRESSION_CHECK":
                ba = (record.get("actual_result") or {}).get("before_after")
                if (
                    method.get("kind") == "automated_test"
                    and isinstance(ba, dict)
                    and ba.get("before_status") == "FAILED" and ba.get("after_status") == "PASSED"
                    and ba.get("comparable_conditions") is True
                    and ba.get("after_product_version") == product_version
                    and isinstance(ba.get("before_product_version"), str)
                    and ba["before_product_version"] != product_version
                ):
                    item_regression = True
        for record_id, record in records_by_id.items():
            if record_id in evidence_refs or record.get("execution_status") != "FAILED":
                continue
            subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
            if (covered | {base}) & set(subject.get("target_refs") or []) and _evidence_matches_scope(
                record, product_version, contract_id, revision,
            ):
                item_ok = False
                bad("CONFLICTING_VERIFICATION_RESULTS", prefix, f"Evidence {record_id!r} failed for {base!r} on the same build.")
        if item.get("regression") is True and not item_regression:
            item_ok = False
            bad("INVALID_BEFORE_AFTER_EVIDENCE", prefix, "Item declares a regression but proves no failure before the fix.")
        if item_ok:
            passing_exact.add(ref)
            passing_exact.update(covered)
            passing_base.add(base)
            passing_base.update(covered)
            if item_regression:
                regression_findings.update(covered)

    for idx, ref in enumerate(included):
        path = f"domain_result.scope.included[{idx}]"
        ref_base = ref.split("/", 1)[0]
        has_detail = "/" in ref
        if FINDING_RE.fullmatch(ref):
            if ref not in regression_findings:
                if ref in passing_exact:
                    bad("INVALID_BEFORE_AFTER_EVIDENCE", path, f"Finding {ref!r} has no automated regression that failed before the fix and passes now.")
                else:
                    bad("MISSING_REQUIRED_VERIFICATION", path, f"Finding {ref!r} has no passing verification on the fixed build.")
        elif _COVERAGE_REQUIRED_REF_RE.fullmatch(ref_base):
            ok = (ref in passing_exact) if has_detail else (ref in passing_base)
            if not ok:
                bad("MISSING_REQUIRED_VERIFICATION", path, f"Scope item {ref!r} has no passing objective verification.")
        elif SC_RE.fullmatch(ref_base):
            ok = (ref in passing_exact or ref in human_exact) if has_detail else (ref in passing_base or ref in human_base)
            if not ok:
                bad("MISSING_REQUIRED_VERIFICATION", path, f"Scope item {ref!r} has no passing verification.")
    for record_id, record in records_by_id.items():
        if record.get("execution_status") != "FAILED":
            continue
        subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
        if set(included) & set(subject.get("target_refs") or []) and _evidence_matches_scope(
            record, product_version, contract_id, revision,
        ):
            bad("CONFLICTING_VERIFICATION_RESULTS", "evidence_records", f"Evidence {record_id!r} failed for an in-scope item on the same build.")


def _check_uat_progress(
    state_data: dict[str, Any], domain_result: Any, product_version: Any, violations: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Validate per-scenario Accept progress; a confirmation never carries over to another build."""
    progress = state_data.get("uat_progress")
    if progress is None and isinstance(domain_result, dict):
        progress = domain_result.get("uat_progress")
    if progress is None:
        return []
    if not isinstance(progress, list):
        violations.append(_violation("INVALID_STATE_SCHEMA", "uat_progress", "uat_progress must be a list."))
        return []
    entries: list[dict[str, Any]] = []
    for idx, entry in enumerate(progress):
        path = f"uat_progress[{idx}]"
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("uat_id"), str) or not UAT_RE.fullmatch(entry["uat_id"])
            or entry.get("status") not in ACCEPT_UAT_STATUSES
        ):
            violations.append(_violation("INVALID_STATE_SCHEMA", path, "Each UAT progress entry needs a UAT-### id and a known status."))
            continue
        entries.append(entry)
        if (
            entry["status"] == "ACCEPTED"
            and isinstance(product_version, str) and product_version
            and entry.get("product_version") != product_version
        ):
            violations.append(
                _violation("VERSION_MISMATCH", path, f"{entry['uat_id']} was confirmed on {entry.get('product_version')!r}; a confirmation never carries over to build {product_version!r}.")
            )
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
    """Require a live, current-version, scope-matched READY_FOR_ACCEPTANCE engineering exit."""
    exit_data: dict[str, Any] | None = None
    if isinstance(exit_path, str) and exit_path.strip():
        try:
            rel = validate_rel_path(exit_path.strip())
            loaded = load_strict_json(checked_cli_file(project_root, rel))
            if not isinstance(loaded, dict):
                violations.append(
                    _violation("INVALID_STATE_SCHEMA", "engineering_exit_ref", "Engineering exit state file must contain a JSON object.")
                )
                return None
            exit_data = loaded
        except (OSError, UnicodeDecodeError, ContractIOError, ValueError) as exc:
            violations.append(
                _violation("MISSING_ENGINEERING_EXIT", "engineering_exit_ref", f"Cannot load engineering exit state {exit_path!r}: {exc}")
            )
            return None
    elif isinstance(exit_state_inline, dict):
        exit_data = exit_state_inline
    else:
        violations.append(
            _violation(
                "MISSING_ENGINEERING_EXIT",
                "engineering_exit_ref",
                "CONTRACT_UAT and ACCEPTED require a live READY_FOR_ACCEPTANCE engineering exit state.",
            )
        )
        return None

    exit_dr = exit_data.get("domain_result") if isinstance(exit_data.get("domain_result"), dict) else {}
    if exit_data.get("execution_status") != "completed" or exit_dr.get("outcome") != "READY_FOR_ACCEPTANCE":
        violations.append(
            _violation(
                "MISSING_ENGINEERING_EXIT",
                "engineering_exit_ref",
                "Engineering exit prerequisite must have execution_status='completed' and domain_result.outcome='READY_FOR_ACCEPTANCE'.",
            )
        )
        return exit_data

    exit_res = check_state(project_root, exit_data, verify_files=verify_files)
    for v in exit_res["violations"]:
        violations.append(_violation(v["code"], f"engineering_exit.{v['path']}", v["message"]))

    exit_version = exit_data.get("product_version")
    if isinstance(expected_version, str) and expected_version.strip() and exit_version != expected_version:
        violations.append(
            _violation(
                "VERSION_MISMATCH",
                "engineering_exit.product_version",
                f"Engineering exit build {exit_version!r} does not match acceptance build {expected_version!r}.",
            )
        )

    exit_scope = exit_dr.get("scope") if isinstance(exit_dr.get("scope"), dict) else {}
    exit_cid = exit_scope.get("contract_id") or exit_scope.get("object_id")
    exit_rev = exit_scope.get("contract_revision")
    if isinstance(expected_contract_id, str) and expected_contract_id.strip() and exit_cid != expected_contract_id:
        violations.append(
            _violation(
                "CONTRACT_MISMATCH",
                "engineering_exit.domain_result.scope.contract_id",
                f"Engineering exit contract {exit_cid!r} does not match {expected_contract_id!r}.",
            )
        )
    if isinstance(expected_revision, str) and expected_revision.strip() and exit_rev != expected_revision:
        violations.append(
            _violation(
                "WRONG_VERSION_REFERENCE",
                "engineering_exit.domain_result.scope.contract_revision",
                f"Engineering exit revision {exit_rev!r} does not match {expected_revision!r}.",
            )
        )

    exit_included = set(exit_scope.get("included") or ())
    exit_excluded = set(exit_scope.get("excluded") or ())
    for item in requested_included:
        if item in exit_excluded or (exit_included and item not in exit_included):
            violations.append(
                _violation(
                    "OUT_OF_AUTHORIZED_SCOPE",
                    "engineering_exit.domain_result.scope.included",
                    f"Accepted item {item!r} is outside the READY_FOR_ACCEPTANCE engineering exit scope.",
                )
            )
    return exit_data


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
        return _result(violations, skipped=True, outcome=prep_outcome)
    if exit_path is None and isinstance(prepare, dict):
        raw = prepare.get("engineering_exit_path") or prepare.get("engineering_exit_ref")
        if isinstance(raw, str) and raw.strip():
            exit_path = raw.strip()
    if exit_state_inline is None and isinstance(prepare, dict):
        raw_state = prepare.get("engineering_exit_state")
        if isinstance(raw_state, dict):
            exit_state_inline = raw_state

    _verify_engineering_exit_prerequisite(
        project_root,
        exit_path=exit_path,
        exit_state_inline=exit_state_inline,
        expected_version=prepare.get("product_version") if isinstance(prepare, dict) else None,
        expected_contract_id=prepare.get("contract_id") if isinstance(prepare, dict) else None,
        expected_revision=prepare.get("contract_revision") if isinstance(prepare, dict) else None,
        verify_files=True,
        violations=violations,
    )
    return _result(violations, outcome=prep_outcome)


def _check_accepted_state(
    project_root: Path,
    state_data: dict[str, Any],
    domain_result: Any,
    human_state: Any,
    human_decision: Any,
    verify_files: bool,
    violations: list[dict[str, str]],
) -> None:
    """Accept ACCEPTED only for a verified human signoff bound to this build, contract and scope."""

    def bad(code: str, path: str, message: str) -> None:
        violations.append(_violation(code, path, message))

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
        bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "ACCEPTED requires an approving human_decision_state and a verified ACCEPTANCE_SIGNOFF decision record.")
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
        bad("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "The ACCEPTANCE_SIGNOFF does not authorize this build, contract revision, scope and granularity.")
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



def _load_json_env(env_name: str, expected_type: type, violations: list[dict[str, str]]) -> Any:
    raw = os.getenv(env_name)
    if not raw or not raw.strip():
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", env_name, f"Missing required workflow input {env_name}."))
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", env_name, f"{env_name} is not valid JSON: {exc}"))
        return None
    if not isinstance(parsed, expected_type):
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", env_name, f"{env_name} must be a {expected_type.__name__}."))
        return None
    return parsed


def _load_json_input(
    inputs: Mapping[str, Any] | None,
    key: str,
    env_name: str,
    expected_type: type,
    violations: list[dict[str, str]],
    *,
    optional: bool = False,
) -> Any:
    """Read a structured validation input from an in-process mapping or env var."""
    if inputs is None:
        return _load_optional_json_env(env_name, expected_type, violations) if optional else _load_json_env(env_name, expected_type, violations)
    label = key
    if key not in inputs:
        if optional:
            return None
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", label, f"Missing required workflow input {label}."))
        return None
    raw = inputs[key]
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if optional:
            return None
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", label, f"Missing required workflow input {label}."))
        return None
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", label, f"{label} is not valid JSON: {exc}"))
            return None
    else:
        parsed = raw
    if optional and (parsed is None or parsed == ""):
        return None
    if not isinstance(parsed, expected_type):
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", label, f"{label} must be a {expected_type.__name__}."))
        return None
    return parsed


def _load_text_input(
    inputs: Mapping[str, Any] | None,
    key: str,
    env_name: str,
) -> str:
    if inputs is None:
        return os.getenv(env_name) or ""
    raw = inputs.get(key)
    if raw is None:
        return ""
    return raw if isinstance(raw, str) else str(raw)


def _check_evidence_state_path(
    project_root: Path,
    result_obj: dict[str, Any],
    evidence_list: list[Any],
    field_name: str,
    violations: list[dict[str, str]],
) -> dict[str, Any] | None:
    raw_path = result_obj.get("state_path")
    if not isinstance(raw_path, str) or not raw_path.strip():
        violations.append(_violation("MISSING_REQUIRED_VERIFICATION", f"{field_name}.state_path", f"{field_name} must return project-relative state_path in its domain result."))
        return None
    try:
        rel = validate_rel_path(raw_path)
    except ContractIOError as exc:
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", f"{field_name}.state_path", str(exc)))
        return None
    ev_paths: set[str] = set()
    for item in evidence_list:
        if isinstance(item, str) and item.strip():
            try:
                ev_paths.add(validate_rel_path(item))
            except ContractIOError:
                continue
    if rel not in ev_paths:
        violations.append(_violation("MISSING_REQUIRED_VERIFICATION", f"{field_name}.state_path", f"state_path {rel!r} must be recorded in step evidence."))
        return None
    try:
        return load_strict_json(checked_cli_file(project_root, rel))
    except (OSError, UnicodeDecodeError, ContractIOError, ValueError) as exc:
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", f"{field_name}.state_path", f"Cannot load state file {rel!r}: {exc}"))
        return None


def _load_optional_json_env(env_name: str, expected_type: type, violations: list[dict[str, str]]) -> Any:
    raw = os.getenv(env_name)
    if raw is None or not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", env_name, f"{env_name} is not valid JSON: {exc}"))
        return None
    if parsed is None or parsed == "":
        return None
    if not isinstance(parsed, expected_type):
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", env_name, f"{env_name} must be a {expected_type.__name__}."))
        return None
    return parsed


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
        violations.append(
            _violation("CONTRACT_MISMATCH", "domain_result.scope.contract_id", f"State contract {state_cid!r} does not match prepared contract {prep_cid!r}.")
        )
    if isinstance(prep_rev, str) and prep_rev.strip() and state_rev != prep_rev:
        violations.append(
            _violation("WRONG_VERSION_REFERENCE", "domain_result.scope.contract_revision", f"State revision {state_rev!r} does not match prepared contract revision {prep_rev!r}.")
        )


def check_accept_repair_exit(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only engine gate verifying Accept repair verification before leaving the repair phase."""
    violations: list[dict[str, str]] = []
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
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", f"{field_name}.outcome", f"Expected VERIFIED, got {active.get('outcome')!r}."))
        return _result(violations)
    state_data = _check_evidence_state_path(project_root, active, active_evidence, field_name, violations)
    if state_data is None:
        return _result(violations)
    dr = state_data.get("domain_result") if isinstance(state_data.get("domain_result"), dict) else {}
    if state_data.get("scenario") not in {"accept", "sdd"} or dr.get("outcome") not in {"VERIFIED", "READY_FOR_ACCEPTANCE"}:
        violations.append(_violation("INVALID_STATE_SCHEMA", "state", "Repair exit state must declare scenario='accept' (or 'sdd') and outcome VERIFIED or READY_FOR_ACCEPTANCE."))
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
                violations.append(
                    _violation("OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Finding {ref!r} is outside authorized fix scope.")
                )
    for fid in effective_findings:
        if fid not in state_included_set:
            violations.append(
                _violation("MISSING_REQUIRED_VERIFICATION", "domain_result.scope.included", f"Authorized finding {fid!r} is missing from verified scope.")
            )
    return _result(violations, verified_by=field_name)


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
    """Parse raw human signoff choice into (granularity, included, excluded, has_explicit_scope)."""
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


def check_accept_exit(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only engine gate verifying Accept closeout against real gate choices and state."""
    violations: list[dict[str, str]] = []
    prepare = _load_json_input(inputs, "prepare", "SDD_ACCEPT_PREPARE", dict, violations, optional=True)
    feedback_choice = _load_text_input(inputs, "feedback_choice", "SDD_ACCEPT_FEEDBACK_CHOICE").strip()
    signoff_choice = _load_text_input(inputs, "signoff_choice", "SDD_ACCEPT_SIGNOFF_CHOICE").strip()
    fix_auth = _load_json_input(inputs, "fix_auth", "SDD_ACCEPT_FIX_AUTH", dict, violations, optional=True)
    fix_auth_request_id = _load_text_input(inputs, "fix_auth_request_id", "SDD_ACCEPT_FIX_AUTH_REQUEST_ID").strip()
    expanded_auth = _load_json_input(inputs, "expanded_auth", "SDD_ACCEPT_EXPANDED_AUTH", dict, violations, optional=True)
    round_result = _load_json_input(inputs, "round", "SDD_ACCEPT_ROUND", dict, violations, optional=True)
    record_signoff = _load_json_input(inputs, "record_signoff", "SDD_ACCEPT_RECORD_SIGNOFF", dict, violations, optional=True)
    closeout = _load_json_input(inputs, "closeout", "SDD_ACCEPT_CLOSEOUT", dict, violations)
    closeout_evidence = _load_json_input(inputs, "closeout_evidence", "SDD_ACCEPT_CLOSEOUT_EVIDENCE", list, violations)
    exit_path_input = _load_text_input(inputs, "engineering_exit_path", "SDD_ENGINEERING_EXIT_PATH").strip() or None
    exit_state_input = _load_json_input(
        inputs, "engineering_exit_state", "SDD_ENGINEERING_EXIT_STATE", dict, violations, optional=True
    )
    if violations or closeout is None or closeout_evidence is None:
        return _result(violations)

    outcome = closeout.get("outcome")
    if outcome == "ACCEPTED":
        single_pass = not bool(signoff_choice)
        raw_choice = feedback_choice if single_pass else signoff_choice
        expected_granularity, choice_included, choice_excluded, has_explicit_scope = _parse_signoff_choice(
            raw_choice, single_pass=single_pass
        )
        if not single_pass:
            if expected_granularity is None:
                violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "confirm-signoff", f"Gate choice {signoff_choice!r} does not grant explicit acceptance signoff."))
            elif not isinstance(round_result, dict) or round_result.get("outcome") != "READY_FOR_SIGNOFF":
                violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "evaluate-round", "confirm-signoff requires evaluate-round outcome READY_FOR_SIGNOFF."))
            elif not isinstance(record_signoff, dict) or record_signoff.get("outcome") != "ACCEPTED":
                violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "record-signoff", "ACCEPTED closeout requires record-signoff outcome ACCEPTED."))
        else:
            if not isinstance(round_result, dict) or round_result.get("outcome") != "SIGNED_OFF":
                violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "evaluate-round", "Single-pass ACCEPTED requires evaluate-round outcome SIGNED_OFF."))
            if _leading_gate_token(feedback_choice) != "confirm-and-signoff":
                violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "collect-uat-feedback", f"Feedback choice {feedback_choice!r} cannot produce ACCEPTED without explicit signoff intent."))
        state_data = _check_evidence_state_path(project_root, closeout, closeout_evidence, "closeout", violations)
        if state_data is None:
            return _result(violations)
        dr = state_data.get("domain_result") if isinstance(state_data.get("domain_result"), dict) else {}
        if state_data.get("scenario") not in {"accept", "sdd"} or dr.get("outcome") != "ACCEPTED":
            violations.append(_violation("INVALID_STATE_SCHEMA", "state", "Closeout ACCEPTED state must declare scenario='accept' (or 'sdd') and domain_result.outcome='ACCEPTED'."))
            return _result(violations)
        if exit_path_input and not state_data.get("engineering_exit_ref"):
            state_data = {**state_data, "engineering_exit_ref": exit_path_input}
        if exit_state_input and not state_data.get("engineering_exit_state"):
            state_data = {**state_data, "engineering_exit_state": exit_state_input}
        state_res = check_state(project_root, state_data, verify_files=True)
        violations.extend(state_res["violations"])
        _bind_accept_contract(prepare, state_data, violations)

        scope = dr.get("scope") if isinstance(dr.get("scope"), dict) else {}
        dec = state_data.get("human_decision") if isinstance(state_data.get("human_decision"), dict) else {}
        dec_scope = dec.get("scope") if isinstance(dec.get("scope"), dict) else {}
        state_gran = scope.get("signoff_granularity")
        dec_gran = dec_scope.get("signoff_granularity")
        state_inc = [str(x).upper() for x in (scope.get("included") or ())]
        state_exc = [str(x).upper() for x in (scope.get("excluded") or ())]
        dec_inc = [str(x).upper() for x in (dec_scope.get("included") or ())]
        dec_exc = [str(x).upper() for x in (dec_scope.get("excluded") or ())]

        if dec_gran != state_gran:
            violations.append(
                _violation("SIGNOFF_SCOPE_MISMATCH", "human_decision.scope.signoff_granularity", f"Decision granularity {dec_gran!r} does not match state granularity {state_gran!r}.")
            )
            violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Decision and state granularity diverge."))
        if set(dec_inc) != set(state_inc) or set(dec_exc) != set(state_exc):
            violations.append(
                _violation("SIGNOFF_SCOPE_MISMATCH", "human_decision.scope", f"Decision scope ({dec_inc} / excl {dec_exc}) does not match state scope ({state_inc} / excl {state_exc}).")
            )
            violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Decision and state scopes diverge."))

        if expected_granularity is not None and (state_gran != expected_granularity or dec_gran != expected_granularity):
            violations.append(
                _violation(
                    "SIGNOFF_SCOPE_INSUFFICIENT",
                    "domain_result.scope.signoff_granularity",
                    f"Gate choice {raw_choice!r} requires granularity {expected_granularity!r}, got state={state_gran!r} decision={dec_gran!r}.",
                )
            )
            violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Claimed signoff granularity does not match the human gate choice."))

        if not single_pass:
            if expected_granularity == "RELEASE" and choice_excluded:
                violations.append(
                    _violation("SIGNOFF_SCOPE_INSUFFICIENT", "confirm-signoff", f"signoff-release cannot contain excluded items {choice_excluded!r}.")
                )
                violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "confirm-signoff", "RELEASE signoff choice excludes items."))
            elif expected_granularity == "ITEM" and len(choice_included) != 1:
                violations.append(
                    _violation("SIGNOFF_SCOPE_MISMATCH", "confirm-signoff", f"signoff-item requires exactly one explicit target ID in the choice, got {choice_included!r}.")
                )
                violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "confirm-signoff", "ITEM signoff choice does not name a single item."))
            elif expected_granularity == "BATCH" and len(choice_included) < 1:
                violations.append(
                    _violation("SIGNOFF_SCOPE_MISMATCH", "confirm-signoff", "signoff-batch requires explicit target IDs in the human choice.")
                )
                violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "confirm-signoff", "BATCH signoff choice omits target IDs."))
        else:
            if not has_explicit_scope and (state_gran != "RELEASE" or state_exc or dec_exc):
                violations.append(
                    _violation("UNVERIFIED_HUMAN_ACCEPTANCE", "collect-uat-feedback", "Bare confirm-and-signoff is only valid for RELEASE signoff with no exclusions; specify [item]/[batch] and exact IDs otherwise.")
                )

        if choice_included and (set(choice_included) != set(dec_inc) or set(choice_included) != set(state_inc)):
            violations.append(
                _violation(
                    "SIGNOFF_SCOPE_MISMATCH",
                    "domain_result.scope.included",
                    f"Raw choice included {choice_included!r} must match both decision ({dec_inc!r}) and state ({state_inc!r}).",
                )
            )
            violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Signoff target IDs do not match the human choice."))
        if choice_excluded and (set(choice_excluded) != set(dec_exc) or set(choice_excluded) != set(state_exc)):
            violations.append(
                _violation(
                    "SIGNOFF_SCOPE_MISMATCH",
                    "domain_result.scope.excluded",
                    f"Raw choice excluded {choice_excluded!r} must match both decision ({dec_exc!r}) and state ({state_exc!r}).",
                )
            )
            violations.append(_violation("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision", "Signoff exclusions do not match the human choice."))

        expected_version = (
            round_result.get("product_version")
            if isinstance(round_result, dict) and isinstance(round_result.get("product_version"), str) and round_result["product_version"].strip()
            else (prepare.get("product_version") if isinstance(prepare, dict) else None)
        )
        if isinstance(expected_version, str) and expected_version.strip() and state_data.get("product_version") != expected_version:
            violations.append(
                _violation("VERSION_MISMATCH", "product_version", f"State build {state_data.get('product_version')!r} does not match round build {expected_version!r}.")
            )
        if isinstance(record_signoff, dict) and isinstance(record_signoff.get("decision_id"), str):
            if dec.get("decision_id") != record_signoff["decision_id"]:
                violations.append(
                    _violation("UNVERIFIED_HUMAN_ACCEPTANCE", "human_decision.decision_id", f"Expected decision {record_signoff['decision_id']!r}, got {dec.get('decision_id')!r}.")
                )
        return _result(violations, outcome=outcome)

    if outcome == "READY_FOR_REACCEPTANCE":
        state_data = _check_evidence_state_path(project_root, closeout, closeout_evidence, "closeout", violations)
        if state_data is None:
            return _result(violations)
        dr = state_data.get("domain_result") if isinstance(state_data.get("domain_result"), dict) else {}
        if state_data.get("scenario") not in {"accept", "sdd"} or dr.get("outcome") not in {"VERIFIED", "READY_FOR_REACCEPTANCE"}:
            violations.append(
                _violation("INVALID_STATE_SCHEMA", "state", "Closeout READY_FOR_REACCEPTANCE state must declare scenario='accept' and outcome VERIFIED or READY_FOR_REACCEPTANCE.")
            )
            return _result(violations)
        state_res = check_state(project_root, state_data, verify_files=True)
        violations.extend(state_res["violations"])
        _bind_accept_contract(prepare, state_data, violations)
        if isinstance(round_result, dict) and isinstance(round_result.get("product_version"), str) and round_result["product_version"].strip():
            if state_data.get("product_version") != round_result["product_version"]:
                violations.append(
                    _violation("VERSION_MISMATCH", "product_version", f"State build {state_data.get('product_version')!r} does not match round build {round_result['product_version']!r}.")
                )
        effective_findings = _effective_accept_findings(fix_auth, fix_auth_request_id, expanded_auth)
        scope = dr.get("scope") if isinstance(dr.get("scope"), dict) else {}
        state_included = list(scope.get("included") or [])
        if effective_findings:
            eff_set = set(effective_findings)
            for ref in state_included:
                if FINDING_RE.fullmatch(ref) and ref not in eff_set:
                    violations.append(_violation("OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Finding {ref!r} is outside authorized fix scope."))
            if not (isinstance(round_result, dict) and round_result.get("outcome") == "PARTIAL"):
                for fid in effective_findings:
                    if fid not in state_included:
                        violations.append(_violation("MISSING_REQUIRED_VERIFICATION", "domain_result.scope.included", f"Authorized finding {fid!r} is missing from re-acceptance scope."))
        return _result(violations, outcome=outcome)

    if outcome in {"PAUSED", "NO_FIX_REQUIRED", "NEEDS_CLARIFICATION", "PARTIAL"}:
        if isinstance(closeout.get("state_path"), str) and closeout["state_path"].strip():
            state_data = _check_evidence_state_path(project_root, closeout, closeout_evidence, "closeout", violations)
            if state_data is not None:
                state_res = check_state(project_root, state_data, verify_files=True)
                violations.extend(state_res["violations"])
        return _result(violations, outcome=outcome)

    violations.append(_violation("UNKNOWN_DOMAIN_OUTCOME", "closeout.outcome", f"Unexpected Accept closeout outcome {outcome!r}."))
    return _result(violations, outcome=outcome)


_ACTIVE_TASK_TYPES = frozenset({"FEATURE", "BUGFIX", "RESEARCH", "DEMO", "REFACTOR"})
_LEGACY_TASK_TYPES = frozenset({"UAT"})
_RETIRED_TASK_TYPES = frozenset({"BUILD"})
_VALID_TASK_TYPES = _ACTIVE_TASK_TYPES | _LEGACY_TASK_TYPES
_VALID_RESEARCH_MODES = frozenset({"SYS", "SUB", "CMP", "MOD", "TECH"})
_RESEARCH_BLOCKING_CONCLUSIONS = frozenset({"INFEASIBLE", "UNRESOLVED", "INCONCLUSIVE"})
_RESEARCH_ALLOWED_CONCLUSIONS = (
    frozenset({"FEASIBLE", "CONDITIONALLY_FEASIBLE", "CONDITIONALLY_FEASIBLE_VERIFIED"}) | _RESEARCH_BLOCKING_CONCLUSIONS
)
_WORK_KIND_ALLOWED_TASK_TYPES: dict[str, frozenset[str]] = {
    "EXPERIMENT": frozenset({"RESEARCH", "DEMO"}),
    "BUG_FIX": frozenset({"BUGFIX", "RESEARCH"}),
    "REFACTOR": frozenset({"REFACTOR", "RESEARCH"}),
    "DELIVER": _ACTIVE_TASK_TYPES | _LEGACY_TASK_TYPES,
    "REMEDIATION": _ACTIVE_TASK_TYPES,
}
_EXPLORE_DIR_RE = re.compile(r"tests/explore/EXP-[0-9]{3,}-[a-z0-9-]+")
_PROTECTED_CONTRACT_BASENAMES = frozenset({"contract.json", "prototype.html", "uat.json", "spec.md", "uat.md"})


def _ev_matches_task(ev: dict[str, Any], task: dict[str, Any]) -> bool:
    target_refs = (ev.get("subject") or {}).get("target_refs") or []
    return task["task_id"] in target_refs or bool(set(task["refs"]) & set(target_refs))


def _bugfix_ev_matches_task(ev: dict[str, Any], task: dict[str, Any]) -> bool:
    """Match BUGFIX evidence strictly by task ID or all cited F-### findings (never shared FR-###)."""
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
    """Return True only when a task or every cited F-### finding has a bound BEFORE_FIX->AFTER_FIX JUnit pair."""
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
                before_target_tests = before_rep.get("target_tests")
                before_target_refs = before_rep.get("target_refs")
                if used_target_tests:
                    if before_target_tests is not None:
                        if ref_key not in before_target_tests:
                            continue
                        candidates = after_passed & set(before_target_tests[ref_key])
                    elif before_target_refs is not None:
                        if ref_key not in before_target_refs:
                            continue
                        candidates = after_passed
                    else:
                        candidates = after_passed
                else:
                    if before_target_tests is not None:
                        if ref_key not in before_target_tests:
                            continue
                        candidates = after_passed & set(before_target_tests[ref_key])
                    elif before_target_refs is not None:
                        if ref_key not in before_target_refs:
                            continue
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
    """Validate DEMO actual_result.artifacts entries are safe, scoped, existing regular files."""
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
        or norm_path == ".sdd/memory/constitution.md"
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
    """Walk non-RESEARCH dependencies of *tid* to collect direct RESEARCH prerequisites.

    Does not traverse past a RESEARCH node so a newer FEASIBLE alternative
    evaluation (e.g. Mode: TECH) can unblock downstream work.
    """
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
    """Validate structural ``tasks.schema.json`` rules and build normalized task objects."""
    dc = _import_data_contracts()
    violations: list[dict[str, str]] = []
    if not isinstance(doc, dict):
        return [], {}, [_violation("INVALID_TASKS_SCHEMA", rel, "tasks.json must contain a JSON object.")]

    if doc.get("schema_version") != dc.TASKS_SCHEMA_VERSION:
        violations.append(
            _violation(
                "UNSUPPORTED_CONTRACT_VERSION",
                f"{rel}:$.schema_version",
                f"tasks.json schema_version must be {dc.TASKS_SCHEMA_VERSION!r}, got {doc.get('schema_version')!r}.",
            )
        )
    if doc.get("artifact") != "tasks":
        violations.append(
            _violation(
                "INVALID_TASKS_SCHEMA",
                f"{rel}:$.artifact",
                f"tasks.json artifact must be 'tasks', got {doc.get('artifact')!r}.",
            )
        )

    schema = dc.load_contract_schema(project_root, "tasks")
    raw_schema_violations = dc.validate_schema(doc, schema)
    # Suppress only duplicate generic enum/type messages for task fields that the domain loop
    # reports with richer semantic codes (RETIRED_TASK_TYPE, INVALID_TASK_TYPE, MISSING_TASK_TYPE,
    # INVALID_RESEARCH_MODE, MISSING_TASK_REFS, INVALID_TASK_DEPENDENCY).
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
        violations.append(_violation(sv["code"], f"{rel}:{spath}", sv["message"]))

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
        violations.append(_violation("EMPTY_TASKS_FILE", f"{rel}:$.tasks", "tasks.json defines no valid tasks."))
        return [], {}, violations
    if not raw_tasks:
        if has_valid_zero_reason:
            return [], {}, violations
        violations.append(_violation("EMPTY_TASKS_FILE", f"{rel}:$.tasks", "tasks.json defines no valid tasks."))
        return [], {}, violations

    tasks: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(raw_tasks):
        loc = f"{rel}:$.tasks[{idx}]"
        if not isinstance(item, dict):
            violations.append(_violation("INVALID_TASK_FORMAT", loc, "Each task entry must be a JSON object."))
            continue
        tid = item.get("task_id")
        if not isinstance(tid, str) or not TASK_RE.fullmatch(tid):
            violations.append(_violation("INVALID_ID", f"{loc}.task_id", f"Invalid task_id: {tid!r}."))
            continue
        status = item.get("status")
        if status not in {"PENDING", "COMPLETED"}:
            violations.append(_violation("INVALID_TASK_FORMAT", f"{loc}.status", f"Invalid task status {status!r} on {tid!r}."))
        raw_refs = item.get("refs")
        refs = [r.strip() for r in raw_refs if isinstance(r, str) and r.strip()] if isinstance(raw_refs, list) else []
        raw_deps = item.get("depends")
        deps = [d.strip() for d in raw_deps if isinstance(d, str) and d.strip()] if isinstance(raw_deps, list) else []
        raw_ev_refs = item.get("verified_evidence_refs")
        ev_refs = [e.strip() for e in raw_ev_refs if isinstance(e, str) and e.strip()] if isinstance(raw_ev_refs, list) else []
        raw_ctx_refs = item.get("context_refs")
        ctx_refs = [r.strip() for r in raw_ctx_refs if isinstance(r, str) and r.strip()] if isinstance(raw_ctx_refs, list) else []
        raw_dom_ids = item.get("domain_ids")
        dom_ids = [r.strip() for r in raw_dom_ids if isinstance(r, str) and r.strip()] if isinstance(raw_dom_ids, list) else []
        raw_rule_ids = item.get("rule_ids")
        rule_ids = [r.strip() for r in raw_rule_ids if isinstance(r, str) and r.strip()] if isinstance(raw_rule_ids, list) else []
        raw_ob_refs = item.get("obligation_refs")
        ob_refs = [r.strip() for r in raw_ob_refs if isinstance(r, str) and r.strip()] if isinstance(raw_ob_refs, list) else []
        raw_req_conds = item.get("required_conditions")
        req_conds = [r.strip() for r in raw_req_conds if isinstance(r, str) and r.strip()] if isinstance(raw_req_conds, list) else []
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
            violations.append(_violation("DUPLICATE_ID", loc, f"Duplicate task ID {tid!r}."))
        else:
            by_id[tid] = task_obj

    # Validate verification_coverage and research_evidence cross-references against by_id
    seen_conditions: set[str] = set()
    for idx, row in enumerate(doc.get("verification_coverage") or ()):
        if not isinstance(row, dict):
            continue
        rloc = f"{rel}:$.verification_coverage[{idx}]"
        cid = row.get("condition_id")
        if isinstance(cid, str):
            if cid in seen_conditions:
                violations.append(_violation("DUPLICATE_ID", f"{rloc}.condition_id", f"Duplicate condition_id {cid!r}."))
            seen_conditions.add(cid)
        resp = row.get("responsible_task")
        if isinstance(resp, str) and resp not in by_id:
            violations.append(_violation("DANGLING_REFERENCE", f"{rloc}.responsible_task", f"Verification row {cid!r} references missing task {resp!r}."))
        elif isinstance(resp, str) and by_id[resp]["task_type"] == "RESEARCH":
            violations.append(_violation("INVALID_TASK_DEPENDENCY", f"{rloc}.responsible_task", f"Verification row {cid!r} cannot assign RESEARCH task {resp!r} as responsible delivery task."))
        for dep in row.get("depends") or ():
            if isinstance(dep, str):
                if dep not in by_id:
                    violations.append(_violation("DANGLING_REFERENCE", f"{rloc}.depends", f"Verification row {cid!r} depends on missing task {dep!r}."))
                elif by_id[dep]["task_type"] == "RESEARCH":
                    violations.append(_violation("INVALID_TASK_DEPENDENCY", f"{rloc}.depends", f"Verification row {cid!r} cannot depend directly on RESEARCH task {dep!r}."))

    seen_re_ids: set[str] = set()
    for idx, entry in enumerate(doc.get("research_evidence") or ()):
        if not isinstance(entry, dict):
            continue
        eloc = f"{rel}:$.research_evidence[{idx}]"
        eid = entry.get("entry_id")
        if isinstance(eid, str):
            if eid in seen_re_ids:
                violations.append(_violation("DUPLICATE_ID", f"{eloc}.entry_id", f"Duplicate research_evidence entry_id {eid!r}."))
            seen_re_ids.add(eid)
        for consumer in entry.get("consumers") or ():
            if isinstance(consumer, str) and consumer not in by_id:
                violations.append(_violation("DANGLING_REFERENCE", f"{eloc}.consumers", f"Research evidence {eid!r} cites missing consumer task {consumer!r}."))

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


def check_tasks_document(
    project_root: Path,
    rel_path: str,
    doc: Any,
    *,
    mode: str = "graph",
    assigned_tasks: list[str] | None = None,
    excluded_tasks: list[str] | None = None,
    completed_tasks: list[str] | None = None,
    work_kind: str | None = None,
    explore_dir: str | None = None,
    product_version: str | None = None,
    evidence_records: list[Any] | None = None,
    test_reports: list[Any] | None = None,
    contract_id: str | None = None,
    contract_revision: str | None = None,
    written_paths: list[str] | None = None,
    allow_legacy_uat: bool = False,
    allowed_legacy_uat_ids: list[str] | None = None,
    research_conclusions: Mapping[str, str] | None = None,
    authorized_refs: list[str] | None = None,
    excluded_refs: list[str] | None = None,
) -> dict[str, Any]:
    """Validate an already-parsed ``tasks.json`` dict in memory without re-reading disk."""
    tasks, by_id, parse_violations = _parse_tasks_document(project_root, rel_path, doc)
    snapshot = TasksSnapshot(
        rel_path=rel_path,
        raw_bytes=b"",
        digest="",
        doc=doc if isinstance(doc, dict) else {},
        tasks=tasks,
        by_id=by_id,
        parse_violations=parse_violations,
    )
    return _validate_tasks_snapshot(
        project_root,
        snapshot,
        mode=mode,
        assigned_tasks=assigned_tasks,
        excluded_tasks=excluded_tasks,
        completed_tasks=completed_tasks,
        work_kind=work_kind,
        explore_dir=explore_dir,
        product_version=product_version,
        evidence_records=evidence_records,
        test_reports=test_reports,
        contract_id=contract_id,
        contract_revision=contract_revision,
        written_paths=written_paths,
        allow_legacy_uat=allow_legacy_uat,
        allowed_legacy_uat_ids=allowed_legacy_uat_ids,
        research_conclusions=research_conclusions,
        authorized_refs=authorized_refs,
        excluded_refs=excluded_refs,
    )


def check_tasks(
    project_root: Path,
    tasks_path: str,
    *,
    mode: str = "graph",
    assigned_tasks: list[str] | None = None,
    excluded_tasks: list[str] | None = None,
    completed_tasks: list[str] | None = None,
    work_kind: str | None = None,
    explore_dir: str | None = None,
    product_version: str | None = None,
    evidence_records: list[Any] | None = None,
    test_reports: list[Any] | None = None,
    contract_id: str | None = None,
    contract_revision: str | None = None,
    written_paths: list[str] | None = None,
    allow_legacy_uat: bool = False,
    allowed_legacy_uat_ids: list[str] | None = None,
    research_conclusions: Mapping[str, str] | None = None,
    authorized_refs: list[str] | None = None,
    excluded_refs: list[str] | None = None,
) -> dict[str, Any]:
    """Validate typed task DAG integrity, deduplication, authorization, and completion evidence."""
    if mode not in {"graph", "assignment", "completion"}:
        raise ContractIOError(f"Unsupported check-tasks mode {mode!r}.")
    snapshot, load_violations = load_tasks_snapshot(project_root, tasks_path)
    if snapshot is None:
        return _result(load_violations, mode=mode)
    return _validate_tasks_snapshot(
        project_root,
        snapshot,
        mode=mode,
        assigned_tasks=assigned_tasks,
        excluded_tasks=excluded_tasks,
        completed_tasks=completed_tasks,
        work_kind=work_kind,
        explore_dir=explore_dir,
        product_version=product_version,
        evidence_records=evidence_records,
        test_reports=test_reports,
        contract_id=contract_id,
        contract_revision=contract_revision,
        written_paths=written_paths,
        allow_legacy_uat=allow_legacy_uat,
        allowed_legacy_uat_ids=allowed_legacy_uat_ids,
        research_conclusions=research_conclusions,
        authorized_refs=authorized_refs,
        excluded_refs=excluded_refs,
    )


def _validate_tasks_snapshot(
    project_root: Path,
    snapshot: TasksSnapshot,
    *,
    mode: str = "graph",
    assigned_tasks: list[str] | None = None,
    excluded_tasks: list[str] | None = None,
    completed_tasks: list[str] | None = None,
    work_kind: str | None = None,
    explore_dir: str | None = None,
    product_version: str | None = None,
    evidence_records: list[Any] | None = None,
    test_reports: list[Any] | None = None,
    contract_id: str | None = None,
    contract_revision: str | None = None,
    written_paths: list[str] | None = None,
    allow_legacy_uat: bool = False,
    allowed_legacy_uat_ids: list[str] | None = None,
    research_conclusions: Mapping[str, str] | None = None,
    authorized_refs: list[str] | None = None,
    excluded_refs: list[str] | None = None,
) -> dict[str, Any]:
    """Validate a pre-loaded ``TasksSnapshot`` without re-reading disk."""
    violations: list[dict[str, str]] = list(snapshot.parse_violations)
    rel = snapshot.rel_path
    parsed = snapshot.tasks
    zero_reason = snapshot.doc.get("zero_tasks_reason") if isinstance(snapshot.doc, dict) else None
    has_valid_zero_reason = (
        isinstance(zero_reason, dict)
        and zero_reason.get("category")
        in {"PURE_GOVERNANCE", "PURE_DOCUMENTATION", "NON_ENGINEERING_RESEARCH", "ALREADY_SATISFIED_BY_EVIDENCE"}
        and isinstance(zero_reason.get("reason"), str)
        and bool(zero_reason.get("reason").strip())
    )
    if not parsed:
        if has_valid_zero_reason and not violations:
            return _result(
                [],
                mode=mode,
                tasks_checked=0,
                checked_tasks=[],
                task_types_checked={},
                zero_tasks_reason=zero_reason,
            )
        if not any(v["code"] == "EMPTY_TASKS_FILE" for v in violations):
            violations.append(_violation("EMPTY_TASKS_FILE", rel, "tasks.json defines no valid tasks."))
        return _result(violations, mode=mode)

    allowed_uat_set = set(allowed_legacy_uat_ids) if allowed_legacy_uat_ids is not None else None
    by_id: dict[str, dict[str, Any]] = snapshot.by_id
    seen_tids: set[str] = set()
    seen_gaps: dict[tuple[str, frozenset[str], str], str] = {}
    for task in parsed:
        tid = task["task_id"]
        loc = task["loc"]
        if tid in seen_tids:
            continue
        seen_tids.add(tid)
        ttype = task["task_type"]
        if ttype is None or ttype == "":
            violations.append(
                _violation(
                    "MISSING_TASK_TYPE",
                    loc,
                    f"Task {tid!r} is missing a required task type ({', '.join(sorted(_ACTIVE_TASK_TYPES))}); never default to FEATURE.",
                )
            )
        elif ttype in _RETIRED_TASK_TYPES:
            violations.append(
                _violation(
                    "RETIRED_TASK_TYPE",
                    loc,
                    f"Retired task type [{ttype}] on {tid!r}; reclassify explicitly via sdd-tasks to FEATURE, BUGFIX, RESEARCH, DEMO, or REFACTOR (never default to FEATURE).",
                )
            )
        elif ttype not in _VALID_TASK_TYPES:
            violations.append(_violation("INVALID_TASK_TYPE", loc, f"Unknown task type {ttype!r} on {tid!r}."))
        elif ttype == "UAT":
            if not allow_legacy_uat:
                violations.append(_violation("FORBIDDEN_UAT_TASK", loc, f"New task graphs must not contain [UAT] task {tid!r}."))
            elif allowed_uat_set is not None and tid not in allowed_uat_set:
                violations.append(_violation("FORBIDDEN_UAT_TASK", loc, f"Newly added [UAT] task {tid!r} is forbidden; only preserved legacy [UAT] entries are allowed."))
        if ttype == "RESEARCH" and task["mode"] not in _VALID_RESEARCH_MODES:
            violations.append(_violation("INVALID_RESEARCH_MODE", loc, f"RESEARCH task {tid!r} requires Mode in {sorted(_VALID_RESEARCH_MODES)}."))
        if ttype != "RESEARCH" and task["mode"] is not None:
            violations.append(_violation("INVALID_TASK_FORMAT", loc, f"Only RESEARCH tasks may declare Mode (found on {tid!r})."))
        if not task["refs"]:
            violations.append(_violation("MISSING_TASK_REFS", loc, f"Task {tid!r} must declare at least one Ref."))
        elif ttype == "BUGFIX" and not any(FINDING_RE.fullmatch(ref) for ref in task["refs"]):
            violations.append(
                _violation("MISSING_FINDING_REF", loc, f"BUGFIX task {tid!r} must cite at least one F-### finding in Refs.")
            )
        norm_done = " ".join(task["done_when"].lower().split())
        gap_key = (ttype or "", frozenset(task["refs"]), norm_done)
        if not task["checked"]:
            prior_id = seen_gaps.get(gap_key)
            if prior_id is not None:
                violations.append(
                    _violation("DUPLICATE_TASK_GAP", loc, f"Task {tid!r} duplicates active task {prior_id!r} with identical type, refs, and Done when.")
                )
            else:
                seen_gaps[gap_key] = tid

    # Validate Depends strictly contains existing T### IDs (never UAT/F/finding refs) and DAG is acyclic.
    for tid, task in by_id.items():
        loc = task["loc"]
        for dep in task["depends"]:
            if not TASK_RE.fullmatch(dep):
                violations.append(
                    _violation("INVALID_TASK_DEPENDENCY", loc, f"Task {tid!r} Depends entry {dep!r} is not a task ID (put UAT-###/F-###/finding IDs in Refs).")
                )
            elif dep == tid:
                violations.append(_violation("TASK_DEPENDENCY_CYCLE", loc, f"Task {tid!r} cannot depend on itself."))
            elif dep not in by_id:
                violations.append(_violation("DANGLING_REFERENCE", loc, f"Task {tid!r} depends on missing task {dep!r}."))
            elif task["task_type"] == "RESEARCH" and by_id[dep]["task_type"] != "RESEARCH":
                violations.append(
                    _violation(
                        "INVALID_TASK_DEPENDENCY",
                        loc,
                        f"RESEARCH task {tid!r} may depend only on RESEARCH tasks (found {by_id[dep]['task_type']!r} on {dep!r}).",
                    )
                )
            elif task["task_type"] == "UAT" and by_id[dep]["task_type"] == "RESEARCH":
                violations.append(
                    _violation(
                        "INVALID_TASK_DEPENDENCY",
                        loc,
                        f"Legacy UAT task {tid!r} cannot depend directly on RESEARCH task {dep!r}.",
                    )
                )

    visiting: set[str] = set()
    visited: set[str] = set()

    def _cycle(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for dep in by_id[node]["depends"]:
            if dep in by_id and _cycle(dep):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    for tid in by_id:
        if _cycle(tid):
            violations.append(_violation("TASK_DEPENDENCY_CYCLE", rel, f"Dependency cycle detected involving task {tid!r}."))
            break

    # Detect experiment context from work_kind, explore_dir, or tasks.md location.
    inferred_explore_dir: str | None = None
    if rel.startswith("tests/explore/"):
        parts = rel.split("/")
        if len(parts) >= 3:
            inferred_explore_dir = "/".join(parts[:3])
            if not _EXPLORE_DIR_RE.fullmatch(inferred_explore_dir):
                violations.append(
                    _violation(
                        "EXPERIMENT_ISOLATION_VIOLATION",
                        rel,
                        f"Experiment tasks path {rel!r} must live under tests/explore/<EXP-###>-<slug>/.",
                    )
                )
    norm_explore_arg = explore_dir.rstrip("/") if isinstance(explore_dir, str) and explore_dir.strip() else None
    if inferred_explore_dir and norm_explore_arg and inferred_explore_dir != norm_explore_arg:
        violations.append(
            _violation(
                "EXPERIMENT_ISOLATION_VIOLATION",
                "explore_dir",
                f"explore_dir {norm_explore_arg!r} does not match tasks.md directory {inferred_explore_dir!r}.",
            )
        )
    effective_explore_dir = norm_explore_arg or inferred_explore_dir
    is_experiment = (work_kind == "EXPERIMENT") or bool(explore_dir) or rel.startswith("tests/explore/")

    # Validate research_conclusions map if provided.
    conclusions_map: dict[str, str] = {}
    if research_conclusions is not None:
        if not isinstance(research_conclusions, Mapping):
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "research_conclusions", "research_conclusions must be a mapping."))
        else:
            for r_tid, r_val in research_conclusions.items():
                if not isinstance(r_tid, str) or not isinstance(r_val, str) or r_val not in _RESEARCH_ALLOWED_CONCLUSIONS:
                    violations.append(
                        _violation(
                            "INVALID_VERIFICATION_SCHEMA",
                            f"research_conclusions.{r_tid}",
                            f"Invalid research conclusion {r_val!r} for {r_tid!r}; expected one of {sorted(_RESEARCH_ALLOWED_CONCLUSIONS)}.",
                        )
                    )
                else:
                    conclusions_map[r_tid] = r_val

    passed_ev: dict[str, dict[str, Any]] = {}
    falsified_ev: dict[str, dict[str, Any]] = {}
    unexecuted_ev: dict[str, dict[str, Any]] = {}
    if mode == "completion" or (mode == "assignment" and evidence_records):
        for idx, raw_ev in enumerate(evidence_records or ()):
            ev_data = raw_ev
            if isinstance(raw_ev, str):
                try:
                    ev_data = load_strict_json(checked_cli_file(project_root, raw_ev))
                except (OSError, ValueError, ContractIOError) as exc:
                    violations.append(_violation("INVALID_EVIDENCE_SCHEMA", f"evidence_records[{idx}]", str(exc)))
                    continue
            ev_res = check_evidence(
                project_root,
                ev_data,
                product_version=product_version,
                contract_id=contract_id,
                contract_revision=contract_revision,
                verify_files=True,
            )
            if not ev_res["valid"]:
                for v in ev_res["violations"]:
                    violations.append(_violation(v["code"], f"evidence_records[{idx}].{v['path']}", v["message"]))
                if (
                    isinstance(ev_data, dict)
                    and ev_data.get("execution_status") in {"NOT_RUN", "UNVERIFIABLE"}
                    and isinstance(ev_data.get("evidence_id"), str)
                ):
                    unexecuted_ev[ev_data["evidence_id"]] = ev_data
            elif isinstance(ev_data, dict):
                status = ev_data.get("execution_status")
                eid = ev_data["evidence_id"]
                if status == "FAILED":
                    violations.append(
                        _violation("CONFLICTING_VERIFICATION_RESULTS", f"evidence_records[{idx}]", f"Evidence {eid!r} failed.")
                    )
                elif status == "PASSED":
                    passed_ev[eid] = ev_data
                elif status == "FALSIFIED":
                    falsified_ev[eid] = ev_data
                elif status in {"NOT_RUN", "UNVERIFIABLE"}:
                    unexecuted_ev[eid] = ev_data

    # Determine which RESEARCH tasks are feasibility-blocked.
    feasibility_blocked_research: set[str] = set()
    for r_tid, r_task in by_id.items():
        if r_task["task_type"] != "RESEARCH":
            continue
        has_falsified = any(
            ev.get("evidence_kind") == "EXPERIMENT_RUN" and _ev_matches_task(ev, r_task)
            for ev in falsified_ev.values()
        )
        has_passed = any(
            ev.get("evidence_kind") in {"EXPERIMENT_RUN", "SOURCE_INSPECTION"} and _ev_matches_task(ev, r_task)
            for ev in passed_ev.values()
        )
        declared = conclusions_map.get(r_tid)
        if declared in {"FEASIBLE", "CONDITIONALLY_FEASIBLE"} and has_falsified and not has_passed:
            violations.append(
                _violation(
                    "CONFLICTING_VERIFICATION_RESULTS",
                    f"research_conclusions.{r_tid}",
                    f"RESEARCH task {r_tid!r} claims {declared!r} while only FALSIFIED evidence exists.",
                )
            )
            feasibility_blocked_research.add(r_tid)
        elif declared in _RESEARCH_BLOCKING_CONCLUSIONS or (has_falsified and not has_passed):
            feasibility_blocked_research.add(r_tid)

    excluded_set = set(excluded_tasks or ())
    auth_refs_set = {r.strip() for r in (authorized_refs or ()) if isinstance(r, str) and r.strip()}
    excl_refs_set = {r.strip() for r in (excluded_refs or ()) if isinstance(r, str) and r.strip()}

    def _check_scope_and_feasibility(tid: str, loc_prefix: str) -> None:
        if tid not in by_id:
            return
        task = by_id[tid]
        ttype = task["task_type"]
        if work_kind in _WORK_KIND_ALLOWED_TASK_TYPES and ttype in _VALID_TASK_TYPES:
            if ttype not in _WORK_KIND_ALLOWED_TASK_TYPES[work_kind]:
                violations.append(
                    _violation(
                        "OUT_OF_AUTHORIZED_SCOPE",
                        f"{loc_prefix}.{tid}",
                        f"Task {tid!r} type [{ttype}] is not permitted under work_kind {work_kind!r}; task types never expand permissions.",
                    )
                )
        if is_experiment and ttype in _VALID_TASK_TYPES and ttype not in {"RESEARCH", "DEMO"}:
            violations.append(
                _violation(
                    "OUT_OF_AUTHORIZED_SCOPE",
                    f"{loc_prefix}.{tid}",
                    f"Experiment context permits only [RESEARCH] and [DEMO] tasks (found [{ttype}] on {tid!r}).",
                )
            )
        if excl_refs_set:
            hit_excl = sorted(set(task["refs"]) & excl_refs_set)
            if hit_excl:
                violations.append(
                    _violation(
                        "OUT_OF_AUTHORIZED_SCOPE",
                        f"{loc_prefix}.{tid}",
                        f"Task {tid!r} touches excluded reference(s) {hit_excl!r}.",
                    )
                )
        if auth_refs_set:
            if ttype == "BUGFIX":
                unauth_f = sorted(r for r in task["refs"] if FINDING_RE.fullmatch(r) and r not in auth_refs_set)
                if unauth_f:
                    violations.append(
                        _violation(
                            "OUT_OF_AUTHORIZED_SCOPE",
                            f"{loc_prefix}.{tid}",
                            f"BUGFIX task {tid!r} references unauthorized finding(s) {unauth_f!r}.",
                        )
                    )
            if not (set(task["refs"]) & auth_refs_set):
                violations.append(
                    _violation(
                        "OUT_OF_AUTHORIZED_SCOPE",
                        f"{loc_prefix}.{tid}",
                        f"Task {tid!r} has no reference within authorized_refs {sorted(auth_refs_set)!r}.",
                    )
                )
        if ttype != "RESEARCH":
            direct_rdeps = _collect_direct_research_prereqs(tid, by_id)
            blocked_prereqs = sorted(direct_rdeps & feasibility_blocked_research)
            if blocked_prereqs:
                violations.append(
                    _violation(
                        "INFEASIBLE_RESEARCH_DEPENDENCY",
                        f"{loc_prefix}.{tid}",
                        f"Task {tid!r} depends on infeasible/unresolved RESEARCH prerequisite(s) {blocked_prereqs!r}.",
                    )
                )
            if mode == "assignment":
                pending_rdeps = sorted(r for r in direct_rdeps if r in by_id and not by_id[r]["checked"])
                if pending_rdeps:
                    violations.append(
                        _violation(
                            "RESEARCH_PENDING",
                            f"{loc_prefix}.{tid}",
                            f"Task {tid!r} cannot be assigned while RESEARCH prerequisite(s) {pending_rdeps!r} are still PENDING.",
                        )
                    )

    if mode in {"assignment", "completion"}:
        if not isinstance(assigned_tasks, list) or not assigned_tasks or not all(isinstance(t, str) and t.strip() for t in assigned_tasks):
            violations.append(
                _violation("EMPTY_TASK_SELECTION", "assigned_tasks", "Explicit non-empty assigned_tasks is required; empty selection never defaults to all tasks.")
            )
            assigned_list: list[str] = []
        else:
            assigned_list = list(assigned_tasks)
        assigned_set = set(assigned_list)
        if len(assigned_set) != len(assigned_list):
            violations.append(_violation("DUPLICATE_ID", "assigned_tasks", "assigned_tasks contains duplicate task IDs."))
        for tid in assigned_list:
            if tid not in by_id:
                violations.append(_violation("DANGLING_REFERENCE", "assigned_tasks", f"Assigned task {tid!r} does not exist in {rel}."))
            elif tid in excluded_set:
                violations.append(_violation("OUT_OF_AUTHORIZED_SCOPE", "assigned_tasks", f"Assigned task {tid!r} is explicitly excluded."))
            else:
                _check_scope_and_feasibility(tid, "assigned_tasks")
        if mode == "assignment":
            seen_assigned: set[str] = set()
            for tid in assigned_list:
                if tid in by_id:
                    for dep in by_id[tid]["depends"]:
                        if dep in by_id and not by_id[dep]["checked"] and dep not in seen_assigned:
                            violations.append(
                                _violation("UNSATISFIED_TASK_DEPENDENCY", f"assigned_tasks.{tid}", f"Task {tid!r} depends on incomplete unassigned/later task {dep!r}.")
                            )
                seen_assigned.add(tid)

    if mode == "completion":
        assigned_set = set(assigned_tasks or ())
        completed_list = list(completed_tasks or ())
        if not completed_list:
            violations.append(_violation("MISSING_COMPLETED_TASKS", "completed_tasks", "completed_tasks must list the completed assigned task IDs."))
        has_bugfix_completed = any(
            tid in by_id and by_id[tid]["task_type"] == "BUGFIX" for tid in completed_list
        )
        loaded_reports = _load_report_set(
            project_root,
            test_reports,
            product_version,
            contract_revision,
            violations,
            allow_before=has_bugfix_completed,
        )
        before_reports = {rid: r for rid, r in loaded_reports.items() if r["phase"] == "BEFORE_FIX"}
        after_reports = {rid: r for rid, r in loaded_reports.items() if r["phase"] == "AFTER_FIX"}
        after_results = _merge_report_results(after_reports)
        has_failed_report_test = False
        for test_id, statuses in after_results.items():
            if "FAILED" in statuses:
                has_failed_report_test = True
                violations.append(
                    _violation(
                        "CONFLICTING_VERIFICATION_RESULTS" if "PASSED" in statuses else "REQUIRED_VERIFICATION_FAILED",
                        "test_reports",
                        f"Test {test_id!r} failed on the target build.",
                    )
                )
        passing_after_tests = {
            test_id
            for test_id, statuses in after_results.items()
            if "PASSED" in statuses and "FAILED" not in statuses
        }
        if after_results and not passing_after_tests and not has_failed_report_test:
            violations.append(
                _violation("REQUIRED_VERIFICATION_SKIPPED", "test_reports", "Recorded test_reports contain no passing test cases (all tests were skipped).")
            )
        any_ev_supplied = bool(evidence_records)
        any_after_report_supplied = bool(after_reports) or bool(after_results)
        all_valid_ev = {**passed_ev, **falsified_ev}

        for tid in completed_list:
            if tid not in assigned_set:
                violations.append(_violation("UNASSIGNED_TASK_COMPLETED", f"completed_tasks.{tid}", f"Cannot complete unassigned task {tid!r}."))
                continue
            if tid not in by_id:
                violations.append(_violation("DANGLING_REFERENCE", f"completed_tasks.{tid}", f"Completed task {tid!r} does not exist in {rel}."))
                continue
            task = by_id[tid]
            ttype = task["task_type"]
            if not task["checked"]:
                violations.append(_violation("TASK_NOT_CHECKED", f"completed_tasks.{tid}", f"Task {tid!r} is not checked [X] in {rel}."))
            for dep in task["depends"]:
                if dep in by_id and not by_id[dep]["checked"]:
                    violations.append(
                        _violation("UNSATISFIED_TASK_DEPENDENCY", f"completed_tasks.{tid}", f"Task {tid!r} cannot be completed before dependency {dep!r}.")
                    )

            matching_passed = [ev for ev in passed_ev.values() if _ev_matches_task(ev, task)]
            matching_falsified = [ev for ev in falsified_ev.values() if _ev_matches_task(ev, task)]
            matching_unexecuted = [ev for ev in unexecuted_ev.values() if _ev_matches_task(ev, task)]
            loc_comp = f"completed_tasks.{tid}"

            if ttype in {"FEATURE", "UAT"}:
                has_valid_ev = any(
                    ev.get("evidence_kind") in {"UAT_EXECUTION", "REGRESSION_CHECK"}
                    and (ev.get("method") or {}).get("kind") in {"automated_test", "live_product_run"}
                    and (ev.get("method") or {}).get("reproducible") is True
                    for ev in matching_passed
                )
                if not passing_after_tests and not has_valid_ev:
                    if matching_unexecuted and not matching_passed and not matching_falsified:
                        violations.append(
                            _violation("UNEXECUTED_EVIDENCE", loc_comp, f"{ttype} task {tid!r} has only NOT_RUN/UNVERIFIABLE evidence.")
                        )
                    elif any_ev_supplied:
                        violations.append(
                            _violation("WRONG_EVIDENCE_TYPE", loc_comp, f"{ttype} task {tid!r} requires passing automated test_reports or UAT_EXECUTION/REGRESSION_CHECK evidence.")
                        )
                    else:
                        violations.append(
                            _violation("MISSING_REQUIRED_VERIFICATION", loc_comp, f"{ttype} task {tid!r} completion lacks matching verified evidence or passing test_reports.")
                        )

            elif ttype == "BUGFIX":
                bug_matching_passed = [ev for ev in passed_ev.values() if _bugfix_ev_matches_task(ev, task)]
                bug_matching_falsified = [ev for ev in falsified_ev.values() if _bugfix_ev_matches_task(ev, task)]
                bug_matching_unexecuted = [ev for ev in unexecuted_ev.values() if _bugfix_ev_matches_task(ev, task)]
                has_valid_ba_ev = any(_is_valid_before_after_ev(ev, product_version) for ev in bug_matching_passed)
                has_task_junit_pair = _has_bound_bugfix_junit_pair(
                    task,
                    before_reports,
                    after_reports,
                    product_version,
                    after_results,
                    has_failed_report_test,
                )
                if not has_valid_ba_ev and not has_task_junit_pair:
                    has_reg_ev = any(
                        ev.get("evidence_kind") == "REGRESSION_CHECK"
                        for ev in bug_matching_passed + bug_matching_falsified
                    )
                    if has_reg_ev or any_after_report_supplied:
                        violations.append(
                            _violation(
                                "INVALID_BEFORE_AFTER_EVIDENCE",
                                loc_comp,
                                f"BUGFIX task {tid!r} requires a reproducible before-fix FAILED / after-fix PASSED regression proof bound to {tid!r} or its cited F-### finding(s) on the target build.",
                            )
                        )
                    elif bug_matching_passed or bug_matching_falsified or any_ev_supplied:
                        violations.append(
                            _violation(
                                "WRONG_EVIDENCE_TYPE",
                                loc_comp,
                                f"BUGFIX task {tid!r} cannot be satisfied by non-regression evidence (e.g. REPRODUCTION, EXPERIMENT_RUN, or SOURCE_INSPECTION).",
                            )
                        )
                        violations.append(
                            _violation(
                                "INVALID_BEFORE_AFTER_EVIDENCE",
                                loc_comp,
                                f"BUGFIX task {tid!r} requires a reproducible before-fix FAILED / after-fix PASSED regression proof bound to {tid!r} or its cited F-### finding(s).",
                            )
                        )
                    elif bug_matching_unexecuted:
                        violations.append(
                            _violation("UNEXECUTED_EVIDENCE", loc_comp, f"BUGFIX task {tid!r} has only NOT_RUN/UNVERIFIABLE evidence.")
                        )
                    else:
                        violations.append(
                            _violation("MISSING_REQUIRED_VERIFICATION", loc_comp, f"BUGFIX task {tid!r} completion lacks before/after regression evidence.")
                        )

            elif ttype == "RESEARCH":
                if is_experiment:
                    has_valid_research = any(
                        ev.get("evidence_kind") == "EXPERIMENT_RUN"
                        and (ev.get("method") or {}).get("reproducible") is True
                        for ev in matching_passed + matching_falsified
                    )
                else:
                    has_valid_research = any(
                        (
                            ev.get("evidence_kind") == "EXPERIMENT_RUN"
                            and (ev.get("method") or {}).get("reproducible") is True
                        )
                        for ev in matching_passed + matching_falsified
                    ) or any(ev.get("evidence_kind") == "SOURCE_INSPECTION" for ev in matching_passed)
                if not has_valid_research:
                    if matching_unexecuted:
                        violations.append(
                            _violation("UNEXECUTED_EVIDENCE", loc_comp, f"RESEARCH task {tid!r} cannot complete on NOT_RUN/UNVERIFIABLE evidence.")
                        )
                    elif any_ev_supplied or any_after_report_supplied:
                        violations.append(
                            _violation(
                                "WRONG_EVIDENCE_TYPE",
                                loc_comp,
                                f"RESEARCH task {tid!r} requires reproducible EXPERIMENT_RUN (PASSED or FALSIFIED) or non-experiment SOURCE_INSPECTION (PASSED) evidence.",
                            )
                        )
                    else:
                        violations.append(
                            _violation("MISSING_REQUIRED_VERIFICATION", loc_comp, f"RESEARCH task {tid!r} completion lacks matching verified research evidence.")
                        )

            elif ttype == "DEMO":
                demo_explore_dir = effective_explore_dir if is_experiment else None
                has_valid_demo = any(
                    _is_valid_demo_evidence(project_root, ev, explore_dir=demo_explore_dir, verify_files=True)
                    for ev in matching_passed
                )
                if not has_valid_demo:
                    if matching_unexecuted and not matching_passed and not matching_falsified:
                        violations.append(
                            _violation("UNEXECUTED_EVIDENCE", loc_comp, f"DEMO task {tid!r} has only NOT_RUN/UNVERIFIABLE evidence.")
                        )
                        violations.append(
                            _violation("DEMO_NOT_RUNNABLE", loc_comp, f"DEMO task {tid!r} lacks a runnable demo verification.")
                        )
                    else:
                        matching_demo_like = [
                            ev
                            for ev in matching_passed + matching_falsified
                            if ev.get("evidence_kind") == "EXPERIMENT_RUN"
                            or (ev.get("method") or {}).get("kind") in {"demo_execution", "live_product_run"}
                        ]
                        if matching_demo_like:
                            if any(
                                (ev.get("method") or {}).get("kind") not in {"demo_execution", "live_product_run"}
                                for ev in matching_demo_like
                            ):
                                violations.append(
                                    _violation(
                                        "WRONG_EVIDENCE_TYPE",
                                        loc_comp,
                                        f"DEMO task {tid!r} requires method.kind in ('demo_execution', 'live_product_run'); a research report or benchmark cannot complete a Demo.",
                                    )
                                )
                            artifact_errs: list[str] = []
                            for ev in matching_demo_like:
                                if (
                                    ev.get("execution_status") == "PASSED"
                                    and (ev.get("method") or {}).get("kind") in {"demo_execution", "live_product_run"}
                                    and (ev.get("actual_result") or {}).get("demo_runnable") is True
                                ):
                                    artifact_errs.extend(
                                        _validate_demo_artifacts(
                                            project_root,
                                            (ev.get("actual_result") or {}).get("artifacts"),
                                            explore_dir=demo_explore_dir,
                                            verify_files=True,
                                        )
                                    )
                            msg = (
                                f"DEMO task {tid!r} artifact check failed: {' '.join(artifact_errs)}"
                                if artifact_errs
                                else f"DEMO task {tid!r} requires PASSED demo_runnable=true evidence with existing runnable artifacts."
                            )
                            violations.append(_violation("DEMO_NOT_RUNNABLE", loc_comp, msg))
                        elif any_ev_supplied or any_after_report_supplied:
                            violations.append(
                                _violation(
                                    "WRONG_EVIDENCE_TYPE",
                                    loc_comp,
                                    f"DEMO task {tid!r} cannot be satisfied by research reports, regression checks, baselines, or test_reports alone.",
                                )
                            )
                            violations.append(
                                _violation(
                                    "DEMO_NOT_RUNNABLE",
                                    loc_comp,
                                    f"DEMO task {tid!r} lacks a runnable demo verification.",
                                )
                            )
                        else:
                            violations.append(
                                _violation("MISSING_REQUIRED_VERIFICATION", loc_comp, f"DEMO task {tid!r} completion lacks runnable demo evidence.")
                            )
                            violations.append(
                                _violation("DEMO_NOT_RUNNABLE", loc_comp, f"DEMO task {tid!r} lacks a runnable demo verification.")
                            )

            elif ttype == "REFACTOR":
                passed_kinds = {
                    ev.get("evidence_kind")
                    for ev in matching_passed
                    if (ev.get("method") or {}).get("reproducible") is True
                }
                has_behavior = "BEHAVIOR_BASELINE" in passed_kinds
                has_target = "REFACTOR_TARGET_CHECK" in passed_kinds
                if not (has_behavior and has_target):
                    if not has_behavior and not has_target:
                        if matching_unexecuted and not matching_passed and not matching_falsified:
                            violations.append(
                                _violation("UNEXECUTED_EVIDENCE", loc_comp, f"REFACTOR task {tid!r} has only NOT_RUN/UNVERIFIABLE evidence.")
                            )
                        elif any_ev_supplied or any_after_report_supplied:
                            violations.append(
                                _violation(
                                    "WRONG_EVIDENCE_TYPE",
                                    loc_comp,
                                    f"REFACTOR task {tid!r} requires both BEHAVIOR_BASELINE and REFACTOR_TARGET_CHECK passing reproducible evidence.",
                                )
                            )
                        else:
                            violations.append(
                                _violation(
                                    "MISSING_REQUIRED_VERIFICATION",
                                    loc_comp,
                                    f"REFACTOR task {tid!r} completion lacks dual-baseline evidence.",
                                )
                            )
                    violations.append(
                        _violation(
                            "INCOMPLETE_REFACTOR_EVIDENCE",
                            loc_comp,
                            f"REFACTOR task {tid!r} requires both passing reproducible BEHAVIOR_BASELINE and REFACTOR_TARGET_CHECK records.",
                        )
                    )

        # Enforce write-ownership protection across all task types.
        for wpath in written_paths or ():
            try:
                norm_w = validate_rel_path(wpath)
            except ContractIOError as exc:
                violations.append(_violation("OWNERSHIP_VIOLATION", str(wpath), str(exc)))
                continue
            if _is_protected_write_path(norm_w):
                violations.append(
                    _violation(
                        "OWNERSHIP_VIOLATION",
                        norm_w,
                        f"Implement write {norm_w!r} touches a protected governance, contract, decision, or engine-state path.",
                    )
                )

        if is_experiment:
            if not isinstance(effective_explore_dir, str) or not _EXPLORE_DIR_RE.fullmatch(effective_explore_dir):
                violations.append(_violation("EXPERIMENT_ISOLATION_VIOLATION", "explore_dir", "EXPERIMENT tasks require explore_dir matching tests/explore/<EXP-###>-<slug>."))
            else:
                prefix = effective_explore_dir + "/"
                for wpath in written_paths or ():
                    try:
                        norm_w = validate_rel_path(wpath)
                    except ContractIOError as exc:
                        violations.append(_violation("EXPERIMENT_ISOLATION_VIOLATION", str(wpath), str(exc)))
                        continue
                    if not norm_w.startswith(prefix):
                        violations.append(
                            _violation("EXPERIMENT_ISOLATION_VIOLATION", norm_w, f"Experiment write {norm_w!r} escapes isolated directory {prefix!r}.")
                        )
                for ev in all_valid_ev.values():
                    env = ev.get("environment")
                    if isinstance(env, dict) and env.get("contains_sensitive_data") is not False:
                        violations.append(
                            _violation("EXPERIMENT_ISOLATION_VIOLATION", ev["evidence_id"], "Experiment evidence must declare environment.contains_sensitive_data=false.")
                        )
                    ta = ev.get("test_asset")
                    if isinstance(ta, dict):
                        if ta.get("ci_discovery") != "excluded":
                            violations.append(_violation("EXPERIMENT_NOT_EXCLUDED_FROM_CI", ev["evidence_id"], "Experiment asset must keep ci_discovery='excluded'."))
                        if ta.get("reverse_imports"):
                            violations.append(_violation("EXPERIMENT_REVERSE_DEPENDENCY", ev["evidence_id"], "Experiment asset must have empty reverse_imports."))

    return _result(
        violations,
        mode=mode,
        tasks_checked=len(by_id),
        checked_tasks=sorted(tid for tid, t in by_id.items() if t["checked"]),
        task_types_checked={tid: t["task_type"] for tid, t in sorted(by_id.items())},
    )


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
        violations.append(_violation("EXPERIMENT_ISOLATION_VIOLATION", "explore_dir", f"Invalid explore_dir: {explore_dir!r}."))
        return _result(violations)
    prefix = explore_dir + "/"
    for wpath in written_paths:
        try:
            norm = validate_rel_path(wpath)
        except ContractIOError as exc:
            violations.append(_violation("EXPERIMENT_ISOLATION_VIOLATION", str(wpath), str(exc)))
            continue
        if not norm.startswith(prefix):
            violations.append(_violation("EXPERIMENT_ISOLATION_VIOLATION", norm, f"Experiment write {norm!r} escapes {prefix!r}."))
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
            violations.append(
                _violation(
                    "LEGACY_DATA_PROTOCOL",
                    f"{explore_dir}/tasks.md",
                    "Legacy tasks.md found in experiment directory; structured tasks.json is required.",
                )
            )
    valid_records: list[dict[str, Any]] = []
    for epath in evidence_paths:
        try:
            ev = load_strict_json(checked_cli_file(project_root, epath))
        except (OSError, ValueError, ContractIOError) as exc:
            violations.append(_violation("INVALID_EVIDENCE_SCHEMA", str(epath), str(exc)))
            continue
        res = check_evidence(project_root, ev, require_runnable_demo=False, check_promotion=True, verify_files=True)
        violations.extend(res["violations"])
        if res["valid"] and isinstance(ev, dict):
            valid_records.append(ev)
    if require_demo and not any(
        _is_valid_demo_evidence(project_root, ev, explore_dir=explore_dir, verify_files=True)
        for ev in valid_records
    ):
        violations.append(
            _violation(
                "DEMO_NOT_RUNNABLE",
                "evidence_paths",
                "Experiment contains a completed DEMO task (or requires runnable demo), but no valid PASSED runnable demo evidence record with existing artifacts inside explore_dir was supplied.",
            )
        )
    return _result(violations, explore_dir=explore_dir, require_runnable_demo=require_demo)


def check_refactor_exit(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify refactor closeout carries both passing baselines for the target build."""
    violations: list[dict[str, str]] = []
    closeout = _load_json_input(inputs, "closeout", "SDD_REFACTOR_CLOSEOUT", dict, violations)
    closeout_evidence = _load_json_input(inputs, "closeout_evidence", "SDD_REFACTOR_CLOSEOUT_EVIDENCE", list, violations)
    if violations or closeout is None or closeout_evidence is None:
        return _result(violations)
    outcome = closeout.get("outcome")
    if outcome == "ALREADY_SATISFIED":
        return _result(violations, outcome=outcome)
    if outcome not in {"REFACTOR_VERIFIED", "PHASE_COMPLETED"}:
        violations.append(_violation("INCOMPLETE_REFACTOR_EVIDENCE", "closeout.outcome", f"Unexpected refactor closeout outcome {outcome!r}."))
        return _result(violations)
    state_data = _check_evidence_state_path(project_root, closeout, closeout_evidence, "closeout", violations)
    if state_data is None:
        return _result(violations)
    state_res = check_state(project_root, state_data, verify_files=True)
    violations.extend(state_res["violations"])
    return _result(violations, outcome=outcome)


def check_deliver_exit(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only engine gate verifying Deliver's READY_FOR_ACCEPTANCE against authorization, deliverable, and Converge."""
    violations: list[dict[str, str]] = []
    auth = _load_json_input(inputs, "authorization", "SDD_DELIVER_AUTHORIZATION", dict, violations)
    deliverable = _load_json_input(inputs, "deliverable", "SDD_DELIVER_DELIVERABLE", dict, violations, optional=True)
    converge = _load_json_input(inputs, "converge", "SDD_DELIVER_CONVERGE", dict, violations, optional=True)
    if deliverable is None and converge is not None:
        deliverable = converge
    elif converge is None and deliverable is not None:
        converge = deliverable
    handoff = _load_json_input(inputs, "handoff", "SDD_DELIVER_HANDOFF", dict, violations)
    handoff_evidence = _load_json_input(inputs, "handoff_evidence", "SDD_DELIVER_HANDOFF_EVIDENCE", list, violations)
    if violations or auth is None or deliverable is None or converge is None or handoff is None or handoff_evidence is None:
        if deliverable is None and converge is None and not violations:
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "converge", "Missing QA verification/convergence input."))
        return _result(violations)

    if handoff.get("outcome") != "READY_FOR_ACCEPTANCE":
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "handoff.outcome", f"Expected READY_FOR_ACCEPTANCE, got {handoff.get('outcome')!r}."))
        return _result(violations)

    scope_obj = auth.get("scope") if isinstance(auth.get("scope"), dict) else {}
    contract_id = scope_obj.get("object_id") or auth.get("contract_id")
    revision = scope_obj.get("contract_revision") or auth.get("contract_revision")
    included = scope_obj.get("included") if "included" in scope_obj else auth.get("included")
    excluded = scope_obj.get("excluded") if "excluded" in scope_obj else auth.get("excluded", [])
    baseline = {
        "contract_id": contract_id,
        "contract_revision": revision,
        "product_version": deliverable.get("product_version") or converge.get("product_version"),
        "included": included,
        "excluded": excluded,
        "required_conditions": converge.get("required_conditions"),
    }
    if not isinstance(baseline["product_version"], str) or not baseline["product_version"].strip():
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "deliverable.product_version", "DELIVERABLE_READY must report the verified build product_version."))
    state_data = _check_evidence_state_path(project_root, handoff, handoff_evidence, "handoff", violations)
    if state_data is None:
        return _result(violations)
    if state_data.get("scenario") not in {"deliver", "sdd"} or (state_data.get("domain_result") or {}).get("outcome") != "READY_FOR_ACCEPTANCE":
        violations.append(_violation("INVALID_STATE_SCHEMA", "state", "Deliver exit state must declare scenario='deliver' (or 'sdd') and domain_result.outcome='READY_FOR_ACCEPTANCE'."))
        return _result(violations)

    state_res = check_state(project_root, state_data, verify_files=True, deliver_baseline=baseline)
    violations.extend(state_res["violations"])
    return _result(violations, contract_id=contract_id, contract_revision=revision, product_version=baseline["product_version"])


def _has_valid_before_after_regression(
    project_root: Path,
    state_data: dict[str, Any],
    finding_id: str,
    product_version: str | None,
) -> bool:
    dr = state_data.get("domain_result") if isinstance(state_data.get("domain_result"), dict) else {}
    referenced_ids: set[str] = set()
    for item in dr.get("required_verifications") or ():
        if isinstance(item, dict) and isinstance(item.get("evidence_refs"), list):
            for eid in item["evidence_refs"]:
                if isinstance(eid, str) and EVIDENCE_RE.fullmatch(eid):
                    referenced_ids.add(eid)
    for ev in state_data.get("evidence_records") or ():
        if not isinstance(ev, dict):
            continue
        eid = ev.get("evidence_id")
        if eid not in referenced_ids or ev.get("evidence_kind") != "REGRESSION_CHECK" or ev.get("execution_status") != "PASSED":
            continue
        subject = ev.get("subject") if isinstance(ev.get("subject"), dict) else {}
        if finding_id not in (subject.get("target_refs") or ()):
            continue
        method = ev.get("method") if isinstance(ev.get("method"), dict) else {}
        if method.get("kind") != "automated_test" or method.get("reproducible") is not True:
            continue
        ba = (ev.get("actual_result") or {}).get("before_after") if isinstance(ev.get("actual_result"), dict) else None
        if not isinstance(ba, dict):
            continue
        before_ver = ba.get("before_product_version")
        after_ver = ba.get("after_product_version")
        if (
            ba.get("before_status") != "FAILED"
            or ba.get("after_status") != "PASSED"
            or ba.get("comparable_conditions") is not True
            or not isinstance(before_ver, str) or not before_ver.strip()
            or not isinstance(after_ver, str) or not after_ver.strip()
            or before_ver == after_ver
            or (product_version is not None and after_ver != product_version)
        ):
            continue
        if check_evidence(project_root, ev, product_version=product_version, verify_files=True)["valid"]:
            return True
    return False


def check_remediation_exit(
    project_root: Path,
    *,
    inputs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only engine gate verifying standalone BUG and CONVERGE remediation exits."""
    violations: list[dict[str, str]] = []
    primary_outcome = _load_text_input(inputs, "primary_outcome", "SDD_REMEDIATION_PRIMARY_OUTCOME").strip()
    fix_auth = _load_json_input(inputs, "fix_auth", "SDD_REMEDIATION_FIX_AUTH", dict, violations, optional=True)
    fix_auth_request_id = _load_text_input(inputs, "fix_auth_request_id", "SDD_REMEDIATION_FIX_AUTH_REQUEST_ID").strip()
    expanded_auth = _load_json_input(inputs, "expanded_auth", "SDD_REMEDIATION_EXPANDED_AUTH", dict, violations, optional=True)
    deliverable = _load_json_input(inputs, "deliverable", "SDD_REMEDIATION_DELIVERABLE", dict, violations, optional=True)
    converge = _load_json_input(inputs, "converge", "SDD_REMEDIATION_CONVERGE", dict, violations, optional=True)
    if deliverable is None and converge is not None:
        deliverable = converge
    elif converge is None and deliverable is not None:
        converge = deliverable
    handoff = _load_json_input(inputs, "handoff", "SDD_REMEDIATION_HANDOFF", dict, violations)
    handoff_evidence = _load_json_input(inputs, "handoff_evidence", "SDD_REMEDIATION_HANDOFF_EVIDENCE", list, violations)
    if violations or deliverable is None or converge is None or handoff is None or handoff_evidence is None:
        if deliverable is None and converge is None and not violations:
            violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "converge", "Missing QA verification/convergence input."))
        return _result(violations)

    handoff_outcome = handoff.get("outcome")
    if handoff_outcome not in {"READY_FOR_ACCEPTANCE", "VERIFIED"}:
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "handoff.outcome", f"Expected READY_FOR_ACCEPTANCE or VERIFIED, got {handoff_outcome!r}."))
        return _result(violations)

    product_version = deliverable.get("product_version") or converge.get("product_version")
    if not isinstance(product_version, str) or not product_version.strip():
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "deliverable.product_version", "QA verification must report the verified build product_version."))
        product_version = None

    if converge.get("outcome") not in {"CONVERGED", "DELIVERABLE_READY"}:
        violations.append(_violation("INVALID_VERIFICATION_SCHEMA", "converge.outcome", f"Expected CONVERGED or DELIVERABLE_READY, got {converge.get('outcome')!r}."))
        return _result(violations)

    state_data = _check_evidence_state_path(project_root, handoff, handoff_evidence, "handoff", violations)
    if state_data is None:
        return _result(violations)

    dr = state_data.get("domain_result") if isinstance(state_data.get("domain_result"), dict) else {}
    if state_data.get("scenario") not in {"deliver", "accept", "sdd"} or dr.get("outcome") != handoff_outcome:
        violations.append(
            _violation("INVALID_STATE_SCHEMA", "state", f"Remediation exit state must declare scenario in ('deliver', 'accept', 'sdd') and domain_result.outcome={handoff_outcome!r}.")
        )
        return _result(violations)

    if product_version is not None and state_data.get("product_version") != product_version:
        violations.append(
            _violation("VERSION_MISMATCH", "product_version", f"State build {state_data.get('product_version')!r} does not match verified deliverable build {product_version!r}.")
        )

    state_res = check_state(project_root, state_data, verify_files=True)
    violations.extend(state_res["violations"])

    if primary_outcome == "BUG":
        if not isinstance(fix_auth, dict) or fix_auth.get("outcome") not in {"FIX_AUTHORIZED", "AUTHORIZED"}:
            violations.append(_violation("UNAUTHORIZED_FIX", "fix_auth", "Standalone BUG exit requires FIX_AUTHORIZED human scope."))

    effective_findings = _effective_accept_findings(fix_auth, fix_auth_request_id, expanded_auth)
    active_expanded = (
        isinstance(expanded_auth, dict)
        and isinstance(expanded_auth.get("excluded"), list)
        and (
            (bool(fix_auth_request_id) and expanded_auth.get("base_authorization_request") == fix_auth_request_id)
            or (expanded_auth.get("outcome") == "AUTHORIZED" and bool(expanded_auth.get("authorization_ref")))
        )
    )
    raw_excluded = expanded_auth.get("excluded") if active_expanded else (fix_auth.get("excluded") if isinstance(fix_auth, dict) else None)
    excluded_findings = [str(x) for x in raw_excluded if isinstance(x, str) and x.strip()] if isinstance(raw_excluded, list) else []

    if primary_outcome == "BUG" and isinstance(fix_auth, dict) and fix_auth.get("outcome") in {"FIX_AUTHORIZED", "AUTHORIZED"} and not effective_findings:
        violations.append(_violation("MISSING_REQUIRED_VERIFICATION", "fix_auth.included", "FIX_AUTHORIZED must name at least one authorized F-### finding."))

    scope = dr.get("scope") if isinstance(dr.get("scope"), dict) else {}
    state_included = list(scope.get("included") or [])
    state_included_set = set(state_included)
    if effective_findings:
        eff_set = set(effective_findings)
        for ref in state_included:
            if FINDING_RE.fullmatch(ref) and ref not in eff_set:
                violations.append(_violation("OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Finding {ref!r} is outside authorized fix scope."))
    for exc_ref in excluded_findings:
        if exc_ref in state_included_set:
            violations.append(_violation("OUT_OF_AUTHORIZED_SCOPE", "domain_result.scope.included", f"Excluded scope item {exc_ref!r} cannot appear in verified exit scope."))
    for fid in effective_findings:
        if fid not in state_included_set:
            violations.append(_violation("MISSING_REQUIRED_VERIFICATION", "domain_result.scope.included", f"Authorized finding {fid!r} is missing from verified exit scope."))
        elif dr.get("outcome") == "READY_FOR_ACCEPTANCE" and not _has_valid_before_after_regression(project_root, state_data, fid, product_version):
            violations.append(
                _violation("INVALID_BEFORE_AFTER_EVIDENCE", f"domain_result.scope.included.{fid}", f"Finding {fid!r} requires a reproducible before-fix FAILED / after-fix PASSED REGRESSION_CHECK bound to build {product_version!r}.")
            )

    req_ver_items = dr.get("required_verifications") if isinstance(dr.get("required_verifications"), list) else []
    covered_exact: dict[str, set[str]] = {}
    human_exact: set[str] = set()
    not_applicable_exact: set[str] = set()
    for item in req_ver_items:
        if not isinstance(item, dict):
            continue
        cond_ref, layer = item.get("condition_ref"), item.get("layer")
        if not isinstance(cond_ref, str) or not cond_ref.strip() or layer not in VERIFICATION_LAYERS:
            continue
        tests, ev_refs, reason = item.get("tests", []), item.get("evidence_refs", []), item.get("not_applicable_reason")
        if layer == "HUMAN_JUDGMENT":
            if not tests and not ev_refs and reason is None:
                human_exact.add(cond_ref)
        elif layer == "INTEGRATION" and reason is not None and not tests and not ev_refs:
            not_applicable_exact.add(cond_ref)
        elif tests or ev_refs:
            covered_exact.setdefault(cond_ref, set()).add(layer)

    required_conditions = converge.get("required_conditions")
    if not isinstance(required_conditions, list) or not required_conditions:
        violations.append(_violation("MISSING_REQUIRED_VERIFICATION", "converge.required_conditions", "Converge must supply a non-empty required_conditions list."))
    else:
        for idx, entry in enumerate(required_conditions):
            prefix = f"converge.required_conditions[{idx}]"
            if not isinstance(entry, dict):
                violations.append(_violation("INVALID_VERIFICATION_SCHEMA", prefix, "Required condition entry must be an object."))
                continue
            cond_ref = entry.get("condition_ref")
            layer = entry.get("layer")
            not_applicable = entry.get("not_applicable", False)
            if (
                not isinstance(cond_ref, str) or not cond_ref.strip()
                or layer not in VERIFICATION_LAYERS
                or not isinstance(not_applicable, bool)
                or (not_applicable and layer != "INTEGRATION")
            ):
                violations.append(_violation("INVALID_VERIFICATION_SCHEMA", prefix, "Required condition entry needs condition_ref and a valid layer (not_applicable is INTEGRATION only)."))
                continue
            if layer == "HUMAN_JUDGMENT":
                if cond_ref not in human_exact:
                    violations.append(_violation("MISSING_REQUIRED_VERIFICATION", prefix, f"Audited HUMAN_JUDGMENT condition {cond_ref!r} is missing from required_verifications."))
            elif layer == "INTEGRATION" and not_applicable:
                if layer not in covered_exact.get(cond_ref, set()) and cond_ref not in not_applicable_exact:
                    violations.append(_violation("MISSING_REQUIRED_VERIFICATION", prefix, f"Audited INTEGRATION condition {cond_ref!r} has neither a passing verification nor a valid not_applicable_reason."))
            elif layer not in covered_exact.get(cond_ref, set()):
                violations.append(_violation("MISSING_REQUIRED_VERIFICATION", prefix, f"Audited {layer} verification for {cond_ref!r} is missing or failed."))

    return _result(violations, primary_outcome=primary_outcome, outcome=handoff_outcome, product_version=product_version)


def check_state(
    project_root: Path,
    state_data: Any,
    *,
    verify_files: bool = True,
    deliver_baseline: Any = None,
) -> dict[str, Any]:
    violations: list[dict[str, str]] = []
    if not isinstance(state_data, dict):
        violations.append(_violation("INVALID_STATE_SCHEMA", "state", "State payload must be a JSON object."))
        return _result(violations)

    exec_status = state_data.get("execution_status")
    if exec_status not in {"completed", "failed"}:
        violations.append(_violation("INVALID_STATE_SCHEMA", "execution_status", f"Invalid execution_status: {exec_status!r}."))

    domain_result = state_data.get("domain_result")
    _check_routing_cleanliness(domain_result, violations)
    outcome = domain_result.get("outcome") if isinstance(domain_result, dict) else None

    scenario = state_data.get("scenario")
    if scenario is not None:
        allowed = SCENARIO_OUTCOMES.get(scenario)
        if allowed is None:
            violations.append(_violation("UNKNOWN_SCENARIO", "scenario", f"Unknown scenario: {scenario!r}."))
        elif isinstance(outcome, str) and outcome not in allowed:
            violations.append(_violation("UNKNOWN_DOMAIN_OUTCOME", "domain_result.outcome", f"Outcome {outcome!r} is not valid for scenario {scenario!r}."))

    human_state = state_data.get("human_decision_state")
    if human_state is None and isinstance(domain_result, dict):
        human_state = domain_result.get("human_decision_state")
    if human_state is not None and human_state not in HUMAN_DECISION_STATES:
        violations.append(_violation("INVALID_HUMAN_DECISION_STATE", "human_decision_state", f"Unknown human_decision_state: {human_state!r}."))

    if exec_status == "failed" and outcome in CONCLUSIVE_OUTCOMES:
        violations.append(
            _violation(
                "EXECUTION_FAILURE_MASKED_AS_CONCLUSION",
                "execution_status",
                f"execution_status='failed' cannot be reported with conclusive domain outcome {outcome!r}.",
            )
        )

    evidence_records = state_data.get("evidence_records", [])
    if not isinstance(evidence_records, list):
        violations.append(_violation("INVALID_STATE_SCHEMA", "evidence_records", "evidence_records must be a list."))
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
                violations.append(_violation(v["code"], f"evidence_records[{idx}].{v['path']}", v["message"]))
        else:
            valid_by_id[ev["evidence_id"]] = ev
            if ev_status == "PASSED":
                passed_by_id[ev["evidence_id"]] = ev
            elif ev_status == "FALSIFIED" and ev_kind == "EXPERIMENT_RUN":
                falsified_experiments += 1

    if outcome == "INFEASIBLE" and falsified_experiments == 0 and not passed_by_id:
        violations.append(
            _violation("UNEXECUTED_MASKED_AS_FALSIFIED", "domain_result.outcome", "INFEASIBLE requires executed falsification or verified constraint evidence, not NOT_RUN/UNVERIFIABLE.")
        )

    if outcome in {"VERIFIED", "READY_FOR_REACCEPTANCE"}:
        if not passed_by_id and not state_data.get("test_reports"):
            violations.append(
                _violation("INSUFFICIENT_VERIFICATION_EVIDENCE", "domain_result.outcome", f"{outcome!r} requires at least one passing, non-stale native test report or evidence record.")
            )
        _check_accept_repair_verification(project_root, state_data, domain_result, human_state, valid_by_id, violations)

    if outcome == "READY_FOR_ACCEPTANCE":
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
        violations.append(
            _violation(
                "HUMAN_SIGNOFF_CANNOT_CLAIM_DELIVER_EXIT",
                "domain_result.deliver_exit_satisfied",
                "Acceptance never establishes the Deliver exit; engineering verification stays as recorded.",
            )
        )

    if outcome == "CONTRACT_APPROVED":
        if human_state != "APPROVED" or not isinstance(human_decision, dict):
            violations.append(
                _violation("UNVERIFIED_CONTRACT_APPROVAL", "human_decision", "CONTRACT_APPROVED requires human_decision_state='APPROVED' and a verified REVIEW_APPROVAL record.")
            )
        else:
            dec_res = verify_authorization(project_root, human_decision, required_kind="REVIEW_APPROVAL", verify_digests=verify_files)
            if not dec_res["valid"]:
                for v in dec_res["violations"]:
                    violations.append(_violation("UNVERIFIED_CONTRACT_APPROVAL", f"human_decision.{v['path']}", v["message"]))

    if outcome in {"REFACTOR_VERIFIED", "PHASE_COMPLETED"}:
        scope = domain_result.get("scope")
        refactor_id = scope.get("object_id") if isinstance(scope, dict) else None
        if not _has_bound_refactor_evidence(
            passed_by_id, domain_result.get("evidence_refs"), refactor_id, state_data.get("product_version"),
        ):
            violations.append(
                _violation(
                    "INCOMPLETE_REFACTOR_EVIDENCE",
                    "evidence_records",
                    f"{outcome} requires linked passing behavior and target evidence for scope.object_id and product_version.",
                )
            )

    side_effects = state_data.get("side_effects")
    if side_effects is None and isinstance(domain_result, dict):
        side_effects = domain_result.get("side_effects")
    requires_side_effect_verification = False
    if isinstance(side_effects, list):
        for idx, se in enumerate(side_effects):
            if isinstance(se, dict) and se.get("status") == "unknown":
                requires_side_effect_verification = True
                violations.append(
                    _violation(
                        "UNVERIFIED_SIDE_EFFECT",
                        f"side_effects[{idx}]",
                        f"Side effect {se.get('idempotency_key')!r} has status='unknown'; verify external state before replaying or completing.",
                    )
                )

    findings = state_data.get("findings")
    if isinstance(findings, list):
        for idx, finding in enumerate(findings):
            _validate_finding_3d(finding, f"findings[{idx}]", violations)

    return _result(
        violations,
        execution_status=exec_status,
        outcome=outcome,
        human_decision_state=human_state,
        requires_side_effect_verification=requires_side_effect_verification,
    )


def check_traceability(
    project_root: Path,
    bundle_data: Any,
    *,
    verify_digests: bool = True,
) -> dict[str, Any]:
    violations: list[dict[str, str]] = []
    if not isinstance(bundle_data, dict):
        violations.append(_violation("INVALID_BUNDLE_SCHEMA", "bundle", "Traceability bundle must be a JSON object."))
        return _result(violations)

    uats_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for uat in bundle_data.get("uats", []) or []:
        if isinstance(uat, dict) and uat.get("contract_id") and uat.get("contract_revision"):
            uats_by_key[(uat["contract_id"], uat["contract_revision"])] = uat

    contracts_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    approved_by_contract: dict[str, list[str]] = {}
    known_ids_by_key: dict[tuple[str, str], set[str]] = {}
    global_ids: set[str] = set()

    contracts = bundle_data.get("contracts", []) or []
    sorted_contracts = sorted(
        (c for c in contracts if isinstance(c, dict)),
        key=lambda c: (str(c.get("contract_id", "")), int(str(c.get("revision", "v0"))[1:]) if REVISION_RE.fullmatch(str(c.get("revision", ""))) else 0),
    )
    previous_by_id: dict[str, dict[str, Any]] = {}
    for contract in sorted_contracts:
        cid = str(contract.get("contract_id", ""))
        rev = str(contract.get("revision", ""))
        key = (cid, rev)
        if key in contracts_by_key:
            violations.append(_violation("DUPLICATE_CONTRACT_REVISION", f"{cid}.{rev}", f"Duplicate contract revision {key}."))
            continue
        contracts_by_key[key] = contract
        res = validate_contract(
            project_root,
            contract,
            uat_data=uats_by_key.get(key),
            previous_contract=previous_by_id.get(cid),
            verify_digests=verify_digests,
        )
        previous_by_id[cid] = contract
        for v in res["violations"]:
            violations.append(_violation(v["code"], f"contracts[{cid}@{rev}].{v['path']}", v["message"]))
        if contract.get("lifecycle_state") == "APPROVED":
            approved_by_contract.setdefault(cid, []).append(rev)
        dc = _import_data_contracts()
        derived_ids = dc.derive_contract_ids(contract, uats_by_key.get(key))
        validated_ids = res.get("derived_ids") if isinstance(res.get("derived_ids"), dict) else {}
        ids_set: set[str] = (
            derived_ids["stories"]
            | derived_ids["requirements"]
            | derived_ids["success_criteria"]
            | derived_ids["obligations"]
            | derived_ids["prototype_anchors"]
            | derived_ids["uats"]
            | set(validated_ids.get("stories") or ())
            | set(validated_ids.get("requirements") or ())
            | set(validated_ids.get("success_criteria") or ())
            | set(validated_ids.get("obligations") or ())
            | set(validated_ids.get("prototype_anchors") or ())
            | set(validated_ids.get("uats") or ())
        )
        known_ids_by_key[key] = ids_set
        global_ids.update(ids_set)

    for cid, revs in approved_by_contract.items():
        if len(revs) > 1:
            violations.append(
                _violation("MULTIPLE_ACTIVE_APPROVED_REVISIONS", f"contracts.{cid}", f"Contract {cid!r} has multiple APPROVED revisions {revs}; mark prior revision SUPERSEDED.")
            )

    decisions_by_id: dict[str, dict[str, Any]] = {}
    for dec in bundle_data.get("decisions", []) or []:
        if not isinstance(dec, dict):
            continue
        did = dec.get("decision_id")
        if not isinstance(did, str) or not DECISION_RE.fullmatch(did):
            violations.append(_violation("INVALID_ID", "decisions", f"Invalid decision_id: {did!r}."))
            continue
        if did in decisions_by_id:
            violations.append(_violation("DUPLICATE_ID", f"decisions.{did}", f"Duplicate decision_id {did!r}."))
            continue
        decisions_by_id[did] = dec
        global_ids.add(did)

    for did, dec in decisions_by_id.items():
        prereqs = tuple(decisions_by_id[pid] for pid in dec.get("prerequisites", []) or [] if pid in decisions_by_id)
        d_res = verify_authorization(project_root, dec, prerequisites=prereqs, verify_digests=verify_digests)
        if not d_res["valid"] and dec.get("verdict") in {"APPROVE", "PARTIAL_APPROVE"}:
            for v in d_res["violations"]:
                violations.append(_violation(v["code"], f"decisions.{did}.{v['path']}", v["message"]))

    for idx, delivery in enumerate(bundle_data.get("deliveries", []) or []):
        if not isinstance(delivery, dict):
            continue
        dp = f"deliveries[{idx}]"
        cid = delivery.get("contract_id", "")
        rev = delivery.get("contract_revision", "")
        contract = contracts_by_key.get((cid, rev))
        if contract is None:
            violations.append(_violation("DANGLING_REFERENCE", dp, f"Delivery references missing contract ({cid}, {rev})."))
        else:
            lstate = contract.get("lifecycle_state")
            if lstate == "SUPERSEDED":
                violations.append(_violation("SUPERSEDED_CONTRACT_FOR_NEW_DELIVERY", dp, f"Cannot start new delivery on SUPERSEDED revision {cid}@{rev}."))
            elif lstate != "APPROVED":
                violations.append(_violation("INVALID_CONTRACT_STATE", dp, f"Cannot start delivery on contract in state {lstate!r}; APPROVED required."))
        did = delivery.get("decision_id")
        dec = decisions_by_id.get(did) if isinstance(did, str) else None
        if dec is None:
            violations.append(_violation("UNAUTHORIZED_DELIVERY", f"{dp}.decision_id", f"Delivery references unknown decision {did!r}."))
        else:
            prereqs = tuple(decisions_by_id[pid] for pid in dec.get("prerequisites", []) or [] if pid in decisions_by_id)
            auth = verify_authorization(
                project_root,
                dec,
                required_kind="DELIVERY_AUTHORIZATION",
                object_id=cid,
                version=rev,
                prerequisites=prereqs,
                verify_digests=verify_digests,
            )
            if not auth["valid"]:
                for v in auth["violations"]:
                    violations.append(_violation(v["code"], f"{dp}.{v['path']}", v["message"]))

    products_by_id: dict[str, dict[str, Any]] = {}
    for pv in bundle_data.get("product_versions", []) or []:
        if not isinstance(pv, dict) or not isinstance(pv.get("version_id"), str) or not pv["version_id"].strip():
            violations.append(_violation("INVALID_BUNDLE_SCHEMA", "product_versions", "Product version requires version_id."))
            continue
        vid = pv["version_id"]
        products_by_id[vid] = pv
        cid = pv.get("contract_id")
        rev = pv.get("contract_revision")
        if cid and rev and (cid, rev) not in contracts_by_key:
            violations.append(_violation("DANGLING_REFERENCE", f"product_versions.{vid}", f"Product {vid!r} references missing contract ({cid}, {rev})."))
        ddid = pv.get("delivery_decision_id")
        if ddid and ddid not in decisions_by_id:
            violations.append(_violation("DANGLING_REFERENCE", f"product_versions.{vid}.delivery_decision_id", f"Missing delivery decision {ddid!r}."))

    task_deps: dict[str, list[str]] = {}
    for task in bundle_data.get("tasks", []) or []:
        if not isinstance(task, dict):
            continue
        tid = task.get("task_id", "")
        if not isinstance(tid, str) or not TASK_RE.fullmatch(tid):
            violations.append(_violation("INVALID_ID", "tasks", f"Invalid task_id: {tid!r}."))
            continue
        if tid in task_deps:
            violations.append(_violation("DUPLICATE_ID", f"tasks.{tid}", f"Duplicate task_id {tid!r}."))
            continue
        task_type = task.get("task_type")
        if task_type is not None:
            if not isinstance(task_type, str) or not task_type.strip():
                violations.append(_violation("MISSING_TASK_TYPE", f"tasks.{tid}.task_type", f"Task {tid!r} task_type must be a non-empty string."))
            elif task_type in _RETIRED_TASK_TYPES:
                violations.append(
                    _violation(
                        "RETIRED_TASK_TYPE",
                        f"tasks.{tid}.task_type",
                        f"Task {tid!r} uses retired task_type {task_type!r}; reclassify explicitly to FEATURE, BUGFIX, RESEARCH, DEMO, or REFACTOR.",
                    )
                )
            elif task_type not in _VALID_TASK_TYPES:
                violations.append(_violation("INVALID_TASK_TYPE", f"tasks.{tid}.task_type", f"Unknown task_type {task_type!r} on {tid!r}."))
        global_ids.add(tid)
        cid = task.get("contract_id") or ""
        rev = task.get("contract_revision") or ""
        if cid or rev:
            valid_ids = known_ids_by_key.get((cid, rev))
            if valid_ids is None:
                violations.append(_violation("DANGLING_REFERENCE", f"tasks.{tid}", f"Task {tid!r} references missing contract ({cid}, {rev})."))
            else:
                for ref in [*(task.get("refs") or []), *(task.get("uat_refs") or [])]:
                    if ref not in valid_ids:
                        violations.append(_violation("DANGLING_REFERENCE", f"tasks.{tid}.refs", f"Task {tid!r} references unknown ID {ref!r} in ({cid}, {rev})."))
        elif not (task.get("experiment_id") or task.get("bug_id") or task.get("refactor_id")):
            violations.append(_violation("DANGLING_REFERENCE", f"tasks.{tid}", f"Task {tid!r} must bind a contract or non-Feature context (experiment_id, bug_id, or refactor_id)."))
        deps = list(task.get("depends") or [])
        if tid in deps:
            violations.append(_violation("TASK_DEPENDENCY_CYCLE", f"tasks.{tid}.depends", f"Task {tid!r} cannot depend on itself."))
        task_deps[tid] = deps

    for tid, deps in task_deps.items():
        for dep in deps:
            if dep not in task_deps:
                violations.append(_violation("DANGLING_REFERENCE", f"tasks.{tid}.depends", f"Task {tid!r} depends on missing task {dep!r}."))
    visiting: set[str] = set()
    visited: set[str] = set()

    def _has_cycle(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for dep in task_deps.get(node, []):
            if dep in task_deps and _has_cycle(dep):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    for tid in task_deps:
        if _has_cycle(tid):
            violations.append(_violation("TASK_DEPENDENCY_CYCLE", f"tasks.{tid}", f"Cycle detected involving task {tid!r}."))
            break

    seen_findings: set[str] = set()
    for finding in bundle_data.get("findings", []) or []:
        if not isinstance(finding, dict):
            continue
        fid = str(finding.get("finding_id", ""))
        if fid in seen_findings:
            violations.append(_violation("DUPLICATE_ID", f"findings.{fid}", f"Duplicate finding_id {fid!r}."))
        seen_findings.add(fid)
        global_ids.add(fid)
        _validate_finding_3d(finding, f"findings.{fid}", violations)
        pver = finding.get("product_version")
        pv_doc = products_by_id.get(pver) if isinstance(pver, str) else None
        if pver and pv_doc is None:
            violations.append(_violation("DANGLING_REFERENCE", f"findings.{fid}.product_version", f"Finding {fid!r} references unknown product_version {pver!r}."))
        cid = finding.get("contract_id")
        rev = finding.get("contract_revision")
        if pv_doc and cid and rev and (cid != pv_doc.get("contract_id") or rev != pv_doc.get("contract_revision")):
            violations.append(
                _violation(
                    "WRONG_VERSION_REFERENCE",
                    f"findings.{fid}.contract_revision",
                    f"Finding {fid!r} compares product {pver!r} (built for {pv_doc.get('contract_id')}@{pv_doc.get('contract_revision')}) against wrong contract {cid}@{rev}.",
                )
            )
        if cid and rev:
            valid_ids = known_ids_by_key.get((cid, rev))
            if valid_ids is None:
                violations.append(_violation("DANGLING_REFERENCE", f"findings.{fid}", f"Finding {fid!r} references missing contract ({cid}, {rev})."))
            else:
                for ref in finding.get("contract_refs", []) or []:
                    if ref not in valid_ids:
                        violations.append(_violation("DANGLING_REFERENCE", f"findings.{fid}.contract_refs", f"Finding {fid!r} references unknown contract ID {ref!r}."))

    for exp in bundle_data.get("experiments", []) or []:
        if isinstance(exp, dict) and isinstance(exp.get("experiment_id"), str):
            eid = exp["experiment_id"]
            if not EXP_RE.fullmatch(eid):
                violations.append(_violation("INVALID_ID", "experiments", f"Invalid experiment_id: {eid!r}."))
            global_ids.add(eid)

    for ta in bundle_data.get("test_assets", []) or []:
        if not isinstance(ta, dict) or not isinstance(ta.get("test_id"), str):
            continue
        tid = ta["test_id"]
        global_ids.add(tid)
        if ta.get("lifecycle_state") == "EXPERIMENTAL":
            if ta.get("reverse_imports"):
                violations.append(
                    _violation("EXPERIMENT_REVERSE_DEPENDENCY", f"test_assets.{tid}.reverse_imports", f"Experimental test asset {tid!r} must not be imported by product code.")
                )
            if ta.get("ci_discovery") != "excluded":
                violations.append(
                    _violation("EXPERIMENT_NOT_EXCLUDED_FROM_CI", f"test_assets.{tid}.ci_discovery", f"Experimental test asset {tid!r} must declare ci_discovery='excluded'.")
                )

    for ref_doc in bundle_data.get("refactors", []) or []:
        if isinstance(ref_doc, dict) and isinstance(ref_doc.get("refactor_id"), str):
            rid = ref_doc["refactor_id"]
            if not REFACTOR_RE.fullmatch(rid):
                violations.append(_violation("INVALID_ID", "refactors", f"Invalid refactor_id: {rid!r}."))
            global_ids.add(rid)

    ev_by_id: dict[str, dict[str, Any]] = {}
    for ev in bundle_data.get("evidence_records", []) or []:
        if not isinstance(ev, dict):
            continue
        eid = str(ev.get("evidence_id", ""))
        ev_by_id[eid] = ev
        ev_res = check_evidence(project_root, ev, verify_files=verify_digests)
        if not ev_res["valid"]:
            for v in ev_res["violations"]:
                violations.append(_violation(v["code"], f"evidence_records.{eid}.{v['path']}", v["message"]))
        vb = ev.get("version_binding") or {}
        pv_ref = vb.get("product_version")
        cref = vb.get("contract_ref")
        if isinstance(pv_ref, dict) and isinstance(pv_ref.get("version_id"), str):
            pv_doc = products_by_id.get(pv_ref["version_id"])
            if pv_doc and isinstance(cref, dict):
                if (cref.get("contract_id"), cref.get("revision")) != (pv_doc.get("contract_id"), pv_doc.get("contract_revision")):
                    violations.append(
                        _violation(
                            "WRONG_VERSION_REFERENCE",
                            f"evidence_records.{eid}.version_binding",
                            f"Evidence {eid!r} mixes product {pv_ref['version_id']!r} with wrong contract {cref.get('contract_id')}@{cref.get('revision')}.",
                        )
                    )
        if isinstance(cref, dict):
            c_key = (cref.get("contract_id"), cref.get("revision"))
            if c_key not in contracts_by_key:
                violations.append(_violation("DANGLING_REFERENCE", f"evidence_records.{eid}.contract_ref", f"Evidence {eid!r} references missing contract {c_key}."))
            else:
                known_scope = known_ids_by_key[c_key] | global_ids
                for tref in (ev.get("subject") or {}).get("target_refs", []) or []:
                    if tref not in known_scope:
                        violations.append(_violation("DANGLING_REFERENCE", f"evidence_records.{eid}.subject.target_refs", f"Evidence {eid!r} references unknown target {tref!r}."))

    for ref_doc in bundle_data.get("refactors", []) or []:
        if not isinstance(ref_doc, dict):
            continue
        rid = str(ref_doc.get("refactor_id", ""))
        for cid, rev in ref_doc.get("affected_contracts", []) or []:
            if (cid, rev) not in contracts_by_key:
                violations.append(_violation("DANGLING_REFERENCE", f"refactors.{rid}.affected_contracts", f"Refactor {rid!r} references missing contract ({cid}, {rev})."))
        did = ref_doc.get("decision_id")
        if not isinstance(did, str) or did not in decisions_by_id:
            violations.append(_violation("UNAUTHORIZED_REFACTOR", f"refactors.{rid}.decision_id", f"Refactor {rid!r} requires a valid REFACTOR_AUTHORIZATION decision."))
        else:
            auth = verify_authorization(
                project_root,
                decisions_by_id[did],
                required_kind="REFACTOR_AUTHORIZATION",
                object_id=rid,
                verify_digests=verify_digests,
            )
            if not auth["valid"]:
                for v in auth["violations"]:
                    violations.append(_violation(v["code"], f"refactors.{rid}.{v['path']}", v["message"]))
        if ref_doc.get("outcome") == "REFACTOR_VERIFIED" and not _has_bound_refactor_evidence(
            ev_by_id, ref_doc.get("evidence_ids"), rid, ref_doc.get("product_version"),
        ):
            violations.append(
                _violation("INCOMPLETE_REFACTOR_EVIDENCE", f"refactors.{rid}.evidence_ids", f"Refactor {rid!r} must link passing behavior and target evidence for its product_version.")
            )

    return _result(
        violations,
        contracts_checked=len(contracts_by_key),
        decisions_checked=len(decisions_by_id),
        tasks_checked=len(task_deps),
        findings_checked=len(seen_findings),
        evidence_checked=len(ev_by_id),
    )


def _coerce_str_list(value: Any, field: str) -> list[str]:
    """Validate and normalize a list of strings (never iterates a bare string)."""
    if value is None or value == "":
        return []
    if isinstance(value, str):
        raise ValueError(f"{field!r} must be a list of strings, not a bare string.")
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{field!r} must be a list of strings.")
    return [str(item).strip() for item in value if isinstance(item, str) and item.strip()]


def _coerce_bool_strict(value: Any, default: bool = False) -> bool:
    """Strictly coerce boolean values, treating 'false'/'0'/'no'/'' as False."""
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
    """Compute a deterministic fingerprint over structured QA findings, ignoring mutable IDs."""
    if not isinstance(findings, list) or not findings:
        return ""
    rows: list[dict[str, Any]] = []
    for item in findings:
        if not isinstance(item, dict):
            continue
        raw_sources = item.get("source_refs") or item.get("refs") or []
        sources = (
            sorted(str(s).strip() for s in raw_sources if isinstance(s, str) and s.strip())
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
    rows.sort(key=lambda r: json.dumps(r, sort_keys=True, ensure_ascii=True))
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
    """Load live contract/uat/package metadata referenced by a Stage 05 tasks.json (read-only)."""
    ctx = snapshot.doc.get("context") if (snapshot is not None and isinstance(snapshot.doc, dict) and isinstance(snapshot.doc.get("context"), dict)) else {}
    ctx_kind = str(ctx.get("kind") or "").strip().lower()
    norm_work_kind = (work_kind or "").strip().upper()
    if ctx_kind == "experiment" or norm_work_kind == "EXPERIMENT":
        source_kind = "experiment"
    elif ctx_kind == "bug" or norm_work_kind == "BUG_FIX":
        source_kind = "bug"
    elif ctx_kind == "refactor" or norm_work_kind == "REFACTOR":
        source_kind = "refactor"
    else:
        source_kind = "contract"

    c_rel = (contract_path or "").strip() or (str(ctx.get("contract_path") or "").strip() if source_kind == "contract" else str(ctx.get("contract_path") or "").strip())
    u_rel = (uat_path or "").strip() or str(ctx.get("uat_path") or "").strip()
    p_rel = (package_path or "").strip()
    if not p_rel:
        if source_kind == "bug":
            p_rel = str(ctx.get("bug_package_path") or "").strip()
        elif source_kind == "refactor":
            p_rel = str(ctx.get("refactor_package_path") or "").strip()

    primary_rel = p_rel if (source_kind in {"bug", "refactor"} and p_rel) else c_rel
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
                    source_doc = parsed
                    rev = parsed.get("revision") or parsed.get("product_version") or parsed.get("version") or ""
                    source_revision = str(rev).strip() if rev else ""
                    source_id = str(
                        parsed.get("contract_id")
                        or parsed.get("bug_id")
                        or parsed.get("refactor_id")
                        or parsed.get("experiment_id")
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
        "package_doc": source_doc if source_kind in {"bug", "refactor"} else None,
        "context": ctx,
    }


def _stage05_auth_info(
    project_root: Path,
    *,
    authorization_ref: str | None = None,
    authorized_refs: list[str] | None = None,
    excluded_refs: list[str] | None = None,
) -> dict[str, Any]:
    """Load authorization DEC-### digest and effective authorized/excluded refs."""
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
                    if not inc:
                        inc = _coerce_str_list(scope.get("included"), "scope.included")
                    if not exc:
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
    """Derive exact source ID inventories and parent->child ownership maps."""
    frs: set[str] = set()
    scs: set[str] = set()
    stories: set[str] = set()
    anchors: set[str] = set()
    uats: set[str] = set()
    obligations: set[str] = set()
    findings: set[str] = set()
    refactors: set[str] = set()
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
        if isinstance(pkg_doc.get("refactor_id"), str) and pkg_doc["refactor_id"]:
            refactors.add(pkg_doc["refactor_id"])
        if isinstance(pkg_doc.get("experiment_id"), str) and pkg_doc["experiment_id"]:
            experiments.add(pkg_doc["experiment_id"])
        for f in pkg_doc.get("findings") or ():
            if isinstance(f, dict):
                fid = f.get("finding_id")
                disp = str(f.get("disposition") or "FIX").upper()
                nature = str(f.get("finding_nature") or "").upper()
                if isinstance(fid, str) and fid and disp == "FIX" and nature != "SPEC_CONFORMING":
                    findings.add(fid)
            elif isinstance(f, str) and f.strip():
                findings.add(f.strip())

    all_known = (
        frs | scs | stories | anchors | uats | obligations | findings | refactors | experiments | cross_conds | domains
    )
    return {
        "frs": frs,
        "scs": scs,
        "stories": stories,
        "anchors": anchors,
        "uats": uats,
        "obligations": obligations,
        "findings": findings,
        "refactors": refactors,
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
    """Compute (effective_authorized_refs, effective_excluded_refs, full_contract_scope).

    Explicit exclusions ALWAYS take precedence over inclusions.
    Derived refs (stories/anchors/SCs/UATs) enter the authorized closure ONLY when
    they do NOT carry an excluded or unauthorized sibling FR requirement!
    """
    is_all = "ALL" in auth_refs
    eff_excl = set(excl_refs)
    # Expand excluded stories to their FRs
    for s_id in list(eff_excl):
        if s_id in inv["story_to_frs"]:
            eff_excl.update(inv["story_to_frs"][s_id])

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
    # If an authorized item is the contract_id/slug/story, expand its non-excluded children
    for sid in list(eff_auth):
        if sid in inv["story_to_frs"]:
            for fid in inv["story_to_frs"][sid]:
                if fid not in eff_excl:
                    eff_auth.add(fid)

    # Allow parent story label ONLY if at least one of its FRs is authorized (never expands peer FRs!)
    for fid in list(eff_auth):
        if fid in inv["fr_to_stories"]:
            for sid in inv["fr_to_stories"][fid]:
                if sid not in eff_excl:
                    eff_auth.add(sid)

    # Allow contract-scoped anchors / SCs / UATs ONLY when all of their requirement_refs lie inside eff_auth (and none excluded)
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
    """Validate EVERY task ref and verification_coverage row against authorized/excluded scope."""
    eff_auth, eff_excl, full_scope = _resolve_effective_authorized_closure(auth_refs, excl_refs, inv)
    if not auth_refs:
        return eff_auth, eff_excl, full_scope
    is_all = "ALL" in eff_auth
    rel = snapshot.rel_path

    for tid, task in sorted(snapshot.by_id.items()):
        t_refs = set(task["refs"])
        loc = task["loc"]
        hit_excl = sorted(t_refs & eff_excl)
        non_excl_refs = t_refs - eff_excl
        has_auth_ref = bool(non_excl_refs) if is_all else bool(non_excl_refs & eff_auth)
        if hit_excl:
            # Separate, non-composite tasks referencing solely excluded refs are left
            # to compute_task_assignment to deterministically exclude (EXCLUDED_REF).
            # Only composite tasks mixing authorized + excluded refs fail review.
            if has_auth_ref:
                violations.append(
                    _violation(
                        "UNAUTHORIZED_COMPOSITE_TASK",
                        loc,
                        f"Task {tid!r} combines authorized reference(s) with explicitly excluded reference(s) {hit_excl!r}; explicit exclusions override inclusions.",
                    )
                )
            continue
        if is_all:
            continue
        # Every implementation ref on an authorized task MUST be authorized (never any-hit!)
        unauthorized: list[str] = []
        for ref in sorted(t_refs):
            if ref in eff_auth:
                continue
            # Domain/rule IDs belong to the authorized requirement they protect if the task carries an authorized FR/F/REF/EXP
            if ref.startswith(("DOM-", "XDOM-", "COND-")) and (t_refs & eff_auth):
                continue
            # Only non-ID descriptive labels pass when paired with an authorized ref; any FR/SC/UAT/F/proto/REF/EXP/OBL must be authorized
            if _is_ref_id_token(ref):
                unauthorized.append(ref)
        if unauthorized:
            # Cleanly separated unauthorized-only tasks are deterministically excluded at
            # assignment time (OUT_OF_AUTHORIZED_SCOPE); composite tasks fail review.
            if has_auth_ref:
                violations.append(
                    _violation(
                        "UNAUTHORIZED_COMPOSITE_TASK",
                        loc,
                        f"Task {tid!r} implements unauthorized reference(s) {unauthorized!r} alongside authorized scope {sorted(auth_refs)!r}.",
                    )
                )

    for idx, row in enumerate(snapshot.doc.get("verification_coverage") or ()):
        if not isinstance(row, dict):
            continue
        rloc = f"{rel}:$.verification_coverage[{idx}]"
        src = str(row.get("source_id") or "").strip()
        if not src:
            continue
        if src in eff_excl:
            violations.append(
                _violation(
                    "EXCLUDED_VERIFICATION_SOURCE",
                    f"{rloc}.source_id",
                    f"Verification row {row.get('condition_id')!r} targets explicitly excluded source_id {src!r}.",
                )
            )
            continue
        if is_all:
            continue
        # Legitimate NEGATIVE_GUARD rows cite an authorized requirement/rule; unauthorized sources are always blocked.
        if src not in eff_auth and not src.startswith(("DOM-", "XDOM-", "COND-")):
            if _is_ref_id_token(src) or inv["all_known"]:
                violations.append(
                    _violation(
                        "UNAUTHORIZED_VERIFICATION_SOURCE",
                        f"{rloc}.source_id",
                        f"Verification row {row.get('condition_id')!r} targets unauthorized source_id {src!r} outside authorized scope {sorted(auth_refs)!r}.",
                    )
                )

    return eff_auth, eff_excl, full_scope


def _validate_verification_coverage_rows(
    snapshot: TasksSnapshot,
    *,
    inv: dict[str, Any],
    require_rows: bool,
    violations: list[dict[str, str]],
) -> None:
    """Validate every verification_coverage row's source, nature (OBJECTIVE vs HUMAN), task, layer, and integration deps."""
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

        # 1. source_id resolution (check live inventory first, else task refs)
        src_valid = False
        if inv["all_known"]:
            if src in inv["all_known"] or src.startswith(("DOM-", "XDOM-", "COND-")):
                src_valid = True
        else:
            if src in all_task_refs or src.startswith(("DOM-", "XDOM-", "COND-")):
                src_valid = True
        if not src_valid:
            violations.append(
                _violation(
                    "INVALID_VERIFICATION_SOURCE",
                    f"{rloc}.source_id",
                    f"Verification row {cid!r} references unknown source_id {src!r}.",
                )
            )

        # 2. Prevent objective conditions from being disguised as HUMAN
        if kind == "HUMAN":
            is_obj_source = src.startswith(("FR-", "SC-", "proto:", "F-", "REF-", "OBL-", "DOM-", "XDOM-", "COND-"))
            if is_obj_source:
                violations.append(
                    _violation(
                        "OBJECTIVE_MARKED_AS_HUMAN",
                        f"{rloc}.kind",
                        f"Verification row {cid!r} marks objective source {src!r} as HUMAN; HUMAN is reserved strictly for subjective judgments.",
                    )
                )
            elif src in inv["uat_subjective"] and not inv["uat_subjective"][src] and src in inv["uat_pass_criteria"]:
                violations.append(
                    _violation(
                        "OBJECTIVE_MARKED_AS_HUMAN",
                        f"{rloc}.kind",
                        f"Verification row {cid!r} marks {src!r} as HUMAN even though {src!r} declares no subjective judgments.",
                    )
                )
        elif kind == "OBJECTIVE":
            objective_count += 1
            if layer not in {"UNIT", "INTEGRATION", "DELIVERABLE"}:
                violations.append(
                    _violation(
                        "INVALID_VERIFICATION_LAYER",
                        f"{rloc}.layer",
                        f"Objective verification row {cid!r} requires layer in UNIT/INTEGRATION/DELIVERABLE, got {layer!r}.",
                    )
                )
            # 3. INTEGRATION rows must list participating tasks in depends (or participating_tasks subset of depends)
            if layer == "INTEGRATION":
                row_deps = {d for d in (row.get("depends") or ()) if isinstance(d, str)}
                part_tasks = {d for d in (row.get("participating_tasks") or ()) if isinstance(d, str)}
                if not row_deps:
                    violations.append(
                        _violation(
                            "INCOMPLETE_INTEGRATION_DEPENDS",
                            f"{rloc}.depends",
                            f"INTEGRATION verification row {cid!r} must list participating task(s) in depends.",
                        )
                    )
                elif part_tasks and not part_tasks.issubset(row_deps):
                    missing_p = sorted(part_tasks - row_deps)
                    violations.append(
                        _violation(
                            "INCOMPLETE_INTEGRATION_DEPENDS",
                            f"{rloc}.participating_tasks",
                            f"INTEGRATION verification row {cid!r} depends is missing participating task(s) {missing_p!r}.",
                        )
                    )
                elif isinstance(resp, str) and resp in by_id and resp not in row_deps:
                    missing_resp_dep = any(
                        by_id[resp]["depends"] and d not in row_deps for d in by_id[resp]["depends"] if d in by_id and by_id[d]["task_type"] != "RESEARCH"
                    )
                    if missing_resp_dep:
                        violations.append(
                            _violation(
                                "INCOMPLETE_INTEGRATION_DEPENDS",
                                f"{rloc}.depends",
                                f"INTEGRATION verification row {cid!r} should include responsible task {resp!r} and its participating chain in depends.",
                            )
                        )

    if has_delivery_tasks:
        if rows and objective_count == 0:
            violations.append(
                _violation(
                    "OBJECTIVE_MARKED_AS_HUMAN",
                    f"{rel}:$.verification_coverage",
                    "Task graph contains delivery tasks but zero OBJECTIVE verification_coverage rows (only HUMAN rows).",
                )
            )
        elif require_rows and not rows:
            violations.append(
                _violation(
                    "MISSING_VERIFICATION_COVERAGE",
                    f"{rel}:$.verification_coverage",
                    "Authorized delivery tasks require non-empty OBJECTIVE verification_coverage rows.",
                )
            )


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
) -> tuple[set[str], set[str]]:
    """Verify live, non-empty, revision-matched satisfied_by_evidence entries.

    Returns ``(satisfied_ids, satisfied_layers)``.
    """
    rel = snapshot.rel_path
    satisfied_ids: set[str] = set()
    satisfied_layers: set[str] = set()
    for idx, entry in enumerate(snapshot.doc.get("satisfied_by_evidence") or ()):
        if not isinstance(entry, dict):
            continue
        sid = str(entry.get("source_id") or "").strip()
        ev_refs = [e for e in (entry.get("evidence_refs") or ()) if isinstance(e, str) and e.strip()]
        crev = str(entry.get("contract_revision") or "").strip()
        if crev and live_src_rev and crev != live_src_rev:
            violations.append(
                _violation(
                    "STALE_SATISFIED_EVIDENCE",
                    f"{rel}:$.satisfied_by_evidence[{idx}]",
                    f"satisfied_by_evidence for {sid!r} targets stale revision {crev!r}, live is {live_src_rev!r}.",
                )
            )
            continue
        ev_ok = bool(ev_refs)
        for er in ev_refs:
            try:
                norm_er = validate_rel_path(er)
                raw_er = checked_regular_file(project_root, norm_er).read_bytes()
                if not raw_er.strip():
                    ev_ok = False
                    break
            except (OSError, ContractIOError):
                ev_ok = False
                break
        if not ev_ok:
            violations.append(
                _violation(
                    "STALE_SATISFIED_EVIDENCE",
                    f"{rel}:$.satisfied_by_evidence[{idx}]",
                    f"satisfied_by_evidence for {sid!r} lacks existing non-empty evidence file(s): {ev_refs!r}.",
                )
            )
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
    """Validate zero_tasks_reason exemptions against live authorized obligations."""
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
            violations.append(
                _violation(
                    "MISSING_PLANNED_COVERAGE",
                    f"{rel}:$.zero_tasks_reason",
                    "ALREADY_SATISFIED_BY_EVIDENCE requires at least one verified satisfied_by_evidence entry.",
                )
            )
        for sid in required_items:
            if sid not in satisfied_ids:
                violations.append(
                    _violation(
                        "MISSING_PLANNED_COVERAGE",
                        f"{rel}:$.zero_tasks_reason",
                        f"Zero-task plan claims ALREADY_SATISFIED_BY_EVIDENCE but {sid!r} lacks verified satisfied_by_evidence.",
                    )
                )
    else:
        eng_reasons: list[str] = []
        if required_items:
            eng_reasons.append(f"authorized items {required_items!r}")
        if active_eng_obligations:
            eng_reasons.append(f"engineering obligations {active_eng_obligations!r}")
        if has_eng_req_types and not eng_reasons:
            eng_reasons.append("contract declares engineering requirement_types")
        if eng_reasons:
            violations.append(
                _violation(
                    "INVALID_ZERO_TASKS_EXEMPTION",
                    f"{rel}:$.zero_tasks_reason",
                    f"Zero-task exemption {cat!r} is invalid because the authorized source contains {', '.join(eng_reasons)}. Plan tasks or provide ALREADY_SATISFIED_BY_EVIDENCE.",
                )
            )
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
    """Reverse-check approved contract/package obligations, versions, domains, cross-domain rules, and layers."""
    dc = _import_data_contracts()
    ctx = source_info["context"]
    contract_doc = source_info["contract_doc"]
    pkg_doc = source_info["package_doc"]
    source_kind = source_info["source_kind"]
    rel = snapshot.rel_path

    # 1. Version / ID alignment between tasks.json context, live source, and authorization
    if isinstance(contract_doc, dict):
        live_rev = str(contract_doc.get("revision") or "").strip()
        live_cid = str(contract_doc.get("contract_id") or "").strip()
        ctx_rev = str(ctx.get("contract_revision") or "").strip()
        ctx_cid = str(ctx.get("contract_id") or "").strip()
        auth_rev = auth_info.get("authorized_revision") or ""
        if ctx_cid and live_cid and ctx_cid != live_cid:
            violations.append(
                _violation(
                    "CONTRACT_BINDING_MISMATCH",
                    f"{rel}:$.context.contract_id",
                    f"tasks.json context.contract_id {ctx_cid!r} does not match contract {live_cid!r}.",
                )
            )
        if ctx_rev and live_rev and ctx_rev != live_rev:
            violations.append(
                _violation(
                    "CONTRACT_VERSION_MISMATCH",
                    f"{rel}:$.context.contract_revision",
                    f"tasks.json targets contract revision {ctx_rev!r}, but live approved contract is {live_rev!r}.",
                )
            )
        if ctx_rev and auth_rev and ctx_rev != auth_rev:
            violations.append(
                _violation(
                    "CONTRACT_VERSION_MISMATCH",
                    f"{rel}:$.context.contract_revision",
                    f"tasks.json targets contract revision {ctx_rev!r}, but authorization covers {auth_rev!r}.",
                )
            )
    if isinstance(pkg_doc, dict):
        live_prev = str(pkg_doc.get("revision") or pkg_doc.get("product_version") or "").strip()
        ctx_prev = str(ctx.get("refactor_revision") or "").strip()
        if source_kind == "refactor" and ctx_prev and live_prev and ctx_prev != live_prev:
            violations.append(
                _violation(
                    "CONTRACT_VERSION_MISMATCH",
                    f"{rel}:$.context.refactor_revision",
                    f"tasks.json targets refactor revision {ctx_prev!r}, but package is {live_prev!r}.",
                )
            )

    # 2. Verify any satisfied_by_evidence declarations (live file exists, version matches)
    live_src_rev = source_info.get("source_revision") or ""
    satisfied_ids, satisfied_layers = _verify_satisfied_by_evidence(
        project_root, snapshot, live_src_rev, violations
    )

    # Delivery tasks (RESEARCH NEVER counts as delivery coverage!)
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

    # Zero-tasks plan check
    zero_reason = snapshot.doc.get("zero_tasks_reason")
    zero_reason_cat = (
        str(zero_reason.get("category") or "")
        if (not snapshot.tasks and isinstance(zero_reason, dict))
        else None
    )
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

    # 3. Reverse-check FRs, SCs, Anchors, UAT objective pass criteria
    req_frs = sorted(fid for fid in inv["frs"] if _in_auth(fid))
    miss_frs = [fid for fid in req_frs if fid not in covered_task_refs]
    for fid in miss_frs:
        violations.append(
            _violation(
                "MISSING_PLANNED_COVERAGE",
                f"{rel}:$.tasks",
                f"Authorized requirement {fid!r} has no responsible delivery task (RESEARCH does not count) and no satisfied_by_evidence.",
            )
        )

    req_scs = sorted(scid for scid in inv["scs"] if _in_auth(scid))
    miss_scs = [scid for scid in req_scs if scid not in covered_task_refs]
    for scid in miss_scs:
        violations.append(
            _violation(
                "MISSING_PLANNED_COVERAGE",
                f"{rel}:$.tasks",
                f"Authorized success criterion {scid!r} has no responsible delivery task.",
            )
        )

    req_anchors = sorted(anc for anc in inv["anchors"] if _in_auth(anc))
    ui_tasks = [t for t in delivery_tasks if t["task_type"] in {"FEATURE", "DEMO"}]
    ui_refs = {ref for t in ui_tasks for ref in t["refs"]} | satisfied_ids
    miss_anchors = [anc for anc in req_anchors if anc not in ui_refs]
    for anc in miss_anchors:
        violations.append(
            _violation(
                "MISSING_PLANNED_COVERAGE",
                f"{rel}:$.tasks",
                f"Authorized prototype anchor {anc!r} has no responsible UI FEATURE/DEMO task.",
            )
        )

    req_uats = sorted(uid for uid in inv["uats"] if _in_auth(uid))
    miss_uats = []
    for uid in req_uats:
        if inv["uat_pass_criteria"].get(uid) and uid not in obj_sources and uid not in satisfied_ids:
            miss_uats.append(uid)
            violations.append(
                _violation(
                    "MISSING_VERIFICATION_COVERAGE",
                    f"{rel}:$.verification_coverage",
                    f"Authorized UAT {uid!r} has objective pass criteria without any OBJECTIVE verification_coverage row.",
                )
            )
        elif uid not in covered_task_refs:
            miss_uats.append(uid)
            violations.append(
                _violation(
                    "MISSING_PLANNED_COVERAGE",
                    f"{rel}:$.tasks",
                    f"Authorized UAT {uid!r} has no responsible delivery task.",
                )
            )

    # Specialist findings (BUG_FIX)
    req_findings = sorted(fid for fid in inv["findings"] if _in_auth(fid)) if source_kind == "bug" else []
    for fid in req_findings:
        if fid not in covered_task_refs:
            violations.append(
                _violation(
                    "MISSING_PLANNED_COVERAGE",
                    f"{rel}:$.tasks",
                    f"Authorized bug finding {fid!r} has no responsible BUGFIX task.",
                )
            )

    # 4. Domain & cross-domain rules (pre-#91 frozen APPROVED contracts stay UNVERIFIED_LEGACY)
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

    if not is_legacy_contract and (inv["domains"] or qa_independent_domains):
        try:
            catalog = dc.load_domain_rules_catalog(project_root)
        except Exception as exc:
            violations.append(_violation("DOMAIN_RULES_LOAD_ERROR", ".sdd/contracts/domain-rules.json", str(exc)))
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
                violations.append(
                    _violation(
                        "OMITTED_DOMAIN_DETECTED",
                        "domain_assessments",
                        f"Independent QA TASK_REVIEW identified applicable domain {dom_id!r} missing from approved contract.",
                    )
                )
            union_domains = sorted(author_domains | qa_independent_domains)
            # Only enforce catalog REQUIRED rules when contract/tasks declare domain_ids or rule_ids or QA reports independent_domains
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
                        violations.append(
                            _violation(
                                "MISSING_DOMAIN_RULE_PLAN",
                                f"{rel}:$.tasks",
                                f"Required rule {rid!r} for applicable domain {dom_id!r} is not mapped to any task rule_ids or OBJECTIVE verification_coverage row.",
                            )
                        )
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
                        violations.append(
                            _violation(
                                "MISSING_CROSS_DOMAIN_RULE_PLAN",
                                f"{rel}:$.verification_coverage",
                                f"Required cross-domain rule {xrid!r} ({xr['title']}) for {sorted(xr_doms)} is missing from tasks/verification_coverage.",
                            )
                        )
            if xdom_passed < xdom_total:
                domain_coverage_status = "FAILED"
    elif is_legacy_contract:
        domain_coverage_status = "UNVERIFIED_LEGACY"

    # 5. Required verification layers check when contract/obligations require them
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
        violations.append(
            _violation(
                "MISSING_VERIFICATION_LAYER",
                f"{rel}:$.verification_coverage",
                f"Authorized delivery obligations require verification layer {ly!r}, but no OBJECTIVE {ly!r} row exists.",
            )
        )

    total_ob = len(req_frs) + len(req_findings)
    passed_ob = (len(req_frs) - len(miss_frs)) + (len(req_findings) - sum(1 for fid in req_findings if fid not in covered_task_refs))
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
        violations.append(
            _violation(
                "MISSING_PLANNED_COVERAGE",
                f"{rel}:$.zero_tasks_reason",
                "ALREADY_SATISFIED_BY_EVIDENCE requires at least one verified satisfied_by_evidence entry.",
            )
        )
    summary_out: dict[str, Any] = {
        "domain_coverage_status": domain_coverage_status,
        "authorized_obligations": _format_stage05_metric(passed_ob, total_ob, na_reason="No FR/finding obligations in source"),
        "requirements": _format_stage05_metric(len(req_frs) - len(miss_frs), len(req_frs), na_reason="No authorized FRs"),
        "success_criteria": _format_stage05_metric(len(req_scs) - len(miss_scs), len(req_scs), na_reason="No authorized SCs"),
        "prototype_anchors": _format_stage05_metric(len(req_anchors) - len(miss_anchors), len(req_anchors), na_reason="No REQUIRED prototype anchors in scope"),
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


def _validate_qa_task_review_result(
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
    """Validate QA TASK_REVIEW outcome, severity consistency, evidence, and snapshot freshness.

    Returns ``(stale_detected, changed_tasks, affected_tasks, qa_independent_domains)``.
    """
    dc = _import_data_contracts()
    live_planning_digest = dc.compute_tasks_planning_digest(snapshot.doc)
    live_task_digests = dc.compute_task_planning_digests(snapshot.doc)
    stale = False
    changed_tasks: list[str] = []
    affected_tasks: list[str] = []
    qa_indep_domains: set[str] = set()

    if not isinstance(qa_review_result, Mapping) or not qa_review_result:
        violations.append(
            _violation(
                "MISSING_QA_TASK_REVIEW",
                "qa_review_result",
                "Independent QA TASK_REVIEW result is required before Stage 06 dispatch.",
            )
        )
        return False, [], [], qa_indep_domains

    outcome = str(qa_review_result.get("outcome") or "").strip().upper()
    if outcome not in {"PASS", "ISSUES_FOUND"}:
        violations.append(
            _violation(
                "QA_REVIEW_NOT_PASSED",
                "qa_review_result.outcome",
                f"Independent QA TASK_REVIEW must settle with PASS or non-blocking ISSUES_FOUND, got {outcome!r}.",
            )
        )

    for ev_rel in qa_review_evidence or ():
        try:
            raw_ev = checked_regular_file(project_root, validate_rel_path(ev_rel)).read_bytes()
            if not raw_ev.strip():
                violations.append(
                    _violation("EMPTY_QA_EVIDENCE", ev_rel, f"QA TASK_REVIEW evidence {ev_rel!r} is empty.")
                )
        except (OSError, ContractIOError) as exc:
            violations.append(
                _violation("MISSING_QA_EVIDENCE", ev_rel, f"QA TASK_REVIEW evidence {ev_rel!r} unreadable: {exc}")
            )

    raw_indep = qa_review_result.get("independent_domains")
    if isinstance(raw_indep, list):
        for entry in raw_indep:
            if isinstance(entry, str) and entry.strip():
                qa_indep_domains.add(entry.strip())
            elif isinstance(entry, dict) and entry.get("applicability", "APPLICABLE") == "APPLICABLE":
                did = entry.get("domain_id")
                if isinstance(did, str) and did.strip():
                    qa_indep_domains.add(did.strip())

    # Severity / outcome consistency check (P1-7!)
    findings = qa_review_result.get("findings")
    if isinstance(findings, list):
        for idx, item in enumerate(findings):
            if not isinstance(item, dict):
                violations.append(
                    _violation(
                        "QA_RESULT_CONTRADICTION",
                        f"qa_review_result.findings[{idx}]",
                        "QA finding entry must be an object declaring severity.",
                    )
                )
                continue
            sev = str(item.get("severity") or "").strip().upper()
            resolved = bool(item.get("resolved", False))
            blocking = bool(item.get("blocking", False))
            if sev not in {"CRITICAL", "HIGH", "MEDIUM", "LOW"}:
                violations.append(
                    _violation(
                        "QA_RESULT_CONTRADICTION",
                        f"qa_review_result.findings[{idx}].severity",
                        f"Invalid QA finding severity {sev!r}; expected CRITICAL/HIGH/MEDIUM/LOW.",
                    )
                )
                continue
            if not resolved and (sev in {"CRITICAL", "HIGH"} or blocking):
                violations.append(
                    _violation(
                        "QA_RESULT_CONTRADICTION",
                        f"qa_review_result.findings[{idx}]",
                        f"QA outcome {outcome!r} contradicts unresolved {sev} finding ({item.get('summary') or item.get('condition_id') or 'blocking issue'}).",
                    )
                )
    crit_open = qa_review_result.get("critical_open_count")
    if isinstance(crit_open, int) and not isinstance(crit_open, bool) and crit_open > 0:
        violations.append(
            _violation(
                "QA_RESULT_CONTRADICTION",
                "qa_review_result.critical_open_count",
                f"QA outcome {outcome!r} contradicts critical_open_count={crit_open}.",
            )
        )
    conflicts = qa_review_result.get("unresolved_conflicts")
    if isinstance(conflicts, list) and conflicts:
        violations.append(
            _violation(
                "QA_RESULT_CONTRADICTION",
                "qa_review_result.unresolved_conflicts",
                f"QA outcome {outcome!r} contradicts unresolved_conflicts={conflicts!r}.",
            )
        )
    missing_req = qa_review_result.get("missing_required_conditions")
    if isinstance(missing_req, list) and missing_req:
        violations.append(
            _violation(
                "QA_RESULT_CONTRADICTION",
                "qa_review_result.missing_required_conditions",
                f"QA outcome {outcome!r} contradicts missing_required_conditions={missing_req!r}.",
            )
        )

    # Freshness / digest binding against pre-QA snapshot (P1-4!)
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
            violations.append(
                _violation(
                    "STALE_QA_TASK_REVIEW",
                    "tasks_planning_digest",
                    f"tasks.json planning content changed during QA review (reviewed {exp_plan_digest!r}, live {live_planning_digest!r}; changed={changed_tasks}, affected={affected_tasks}).",
                )
            )
        exp_src_digest = str(expected_review_snapshot.get("source_digest") or "").strip()
        live_src_digest = str(source_info.get("source_digest") or "").strip()
        if exp_src_digest and not live_src_digest:
            src_path = str(expected_review_snapshot.get("source_path") or source_info.get("source_path") or "source_digest")
            violations.append(
                _violation(
                    "MISSING_GOVERNING_SOURCE",
                    src_path,
                    f"Governing source {src_path!r} bound to pre-QA snapshot ({exp_src_digest!r}) is missing or unreadable.",
                )
            )
        elif exp_src_digest and exp_src_digest != live_src_digest:
            stale = True
            violations.append(
                _violation(
                    "STALE_QA_TASK_REVIEW",
                    "source_digest",
                    f"Governing source digest drifted during QA review (reviewed {exp_src_digest!r}, live {live_src_digest!r}).",
                )
            )
        exp_uat_digest = str(expected_review_snapshot.get("uat_digest") or "").strip()
        live_uat_digest = str(source_info.get("uat_digest") or "").strip()
        if exp_uat_digest and not live_uat_digest:
            uat_path = str(expected_review_snapshot.get("uat_path") or source_info.get("uat_path") or "uat_digest")
            violations.append(
                _violation(
                    "MISSING_GOVERNING_SOURCE",
                    uat_path,
                    f"UAT expectation file {uat_path!r} bound to pre-QA snapshot ({exp_uat_digest!r}) is missing or unreadable.",
                )
            )
        elif exp_uat_digest and exp_uat_digest != live_uat_digest:
            stale = True
            violations.append(
                _violation(
                    "STALE_QA_TASK_REVIEW",
                    "uat_digest",
                    f"UAT expectation digest drifted during QA review (reviewed {exp_uat_digest!r}, live {live_uat_digest!r}).",
                )
            )
        exp_auth_digest = str(expected_review_snapshot.get("authorization_digest") or "").strip()
        live_auth_digest = str(auth_info.get("authorization_digest") or "").strip()
        if exp_auth_digest and not live_auth_digest:
            auth_path = str(expected_review_snapshot.get("authorization_ref") or auth_info.get("authorization_ref") or "authorization_digest")
            violations.append(
                _violation(
                    "MISSING_AUTHORIZATION_RECORD",
                    auth_path,
                    f"Authorization record {auth_path!r} bound to pre-QA snapshot ({exp_auth_digest!r}) is missing or unreadable.",
                )
            )
        elif exp_auth_digest and exp_auth_digest != live_auth_digest:
            stale = True
            violations.append(
                _violation(
                    "STALE_QA_TASK_REVIEW",
                    "authorization_digest",
                    f"Authorization digest drifted during QA review (reviewed {exp_auth_digest!r}, live {live_auth_digest!r}).",
                )
            )
        exp_gov = str(expected_review_snapshot.get("governance_fingerprint") or "").strip()
        live_gov = (governance_fingerprint or "").strip()
        if exp_gov and live_gov and exp_gov != live_gov:
            stale = True
            violations.append(
                _violation(
                    "STALE_QA_TASK_REVIEW",
                    "governance_fingerprint",
                    "Governance baseline fingerprint drifted during QA review.",
                )
            )

    expected_gov_fp = str((expected_review_snapshot or {}).get("governance_fingerprint") or governance_fingerprint or "").strip()
    if expected_gov_fp:
        live_gov_res = check_engineering_governance(project_root, expected=expected_gov_fp)
        if not live_gov_res["valid"]:
            violations.append(
                _violation(
                    "GOVERNANCE_DRIFT",
                    ".sdd/memory/constitution.md",
                    "Engineering governance baseline changed during Stage 05; reauthorize current scope.",
                )
            )

    # Also honor self-cited digests/revisions emitted by QA if present
    cited_plan_digest = str(qa_review_result.get("reviewed_tasks_planning_digest") or "").strip()
    if cited_plan_digest and cited_plan_digest != live_planning_digest:
        stale = True
        violations.append(
            _violation(
                "STALE_QA_TASK_REVIEW",
                "qa_review_result.reviewed_tasks_planning_digest",
                f"QA reviewed tasks planning digest {cited_plan_digest!r} != live {live_planning_digest!r}.",
            )
        )
    cited_rev = qa_review_result.get("reviewed_tasks_revision")
    if cited_rev is not None and isinstance(snapshot.doc.get("revision"), int):
        try:
            cited_rev_int = int(cited_rev)
        except (TypeError, ValueError):
            cited_rev_int = -1
        if cited_rev_int != snapshot.doc["revision"] and cited_plan_digest != live_planning_digest:
            stale = True
            violations.append(
                _violation(
                    "STALE_QA_TASK_REVIEW",
                    "qa_review_result.reviewed_tasks_revision",
                    f"QA reviewed tasks revision {cited_rev!r} does not match live revision {snapshot.doc['revision']!r}.",
                )
            )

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
        gov_res = check_engineering_governance(project_root)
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
        review_binding_digest=binding_digest,
    )


def validate_stage05_review(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
) -> dict[str, Any]:
    """Deterministic Stage 05 admission gate verifying coverage, auth, versions, QA consistency & freshness."""
    dc = _import_data_contracts()
    strict = _coerce_bool_strict(inputs.get("strict"), False)
    tasks_path = str(inputs.get("tasks_path") or "").strip()
    work_kind = str(inputs.get("work_kind") or "DELIVER").strip().upper()
    snapshot, load_violations = load_tasks_snapshot(project_root, tasks_path)
    if snapshot is None:
        return _result(
            load_violations if strict else [],
            outcome="BLOCKED",
            details=load_violations,
            tasks_path=tasks_path,
            changed_tasks=[],
            affected_tasks=[],
            gap_fingerprint="",
            tasks_planning_digest="",
        )

    violations: list[dict[str, str]] = []
    graph_check = _validate_tasks_snapshot(project_root, snapshot, mode="graph")
    if not graph_check["valid"]:
        violations.extend(graph_check["violations"])

    explicit_contract_path = str(inputs.get("contract_path") or "").strip() or None
    explicit_package_path = str(inputs.get("package_path") or "").strip() or None
    source_info = _stage05_source_info(
        project_root,
        snapshot,
        contract_path=explicit_contract_path,
        uat_path=str(inputs.get("uat_path") or "").strip() or None,
        package_path=explicit_package_path,
        work_kind=work_kind,
    )
    if (explicit_contract_path or explicit_package_path) and source_info["source_doc"] is None:
        missing_src = source_info["source_path"] or explicit_package_path or explicit_contract_path or ""
        violations.append(
            _violation(
                "MISSING_GOVERNING_SOURCE",
                missing_src,
                f"Explicitly bound governing source {missing_src!r} is missing or unreadable.",
            )
        )
    auth_info = _stage05_auth_info(
        project_root,
        authorization_ref=str(inputs.get("authorization_ref") or "").strip() or None,
        authorized_refs=_coerce_str_list(inputs.get("authorized_refs"), "authorized_refs"),
        excluded_refs=_coerce_str_list(inputs.get("excluded_refs"), "excluded_refs"),
    )
    inv = _build_contract_id_sets(
        source_info["contract_doc"],
        source_info["uat_doc"],
        source_info["package_doc"],
    )
    expected_snap = inputs.get("expected_review_snapshot") if isinstance(inputs.get("expected_review_snapshot"), Mapping) else None
    qa_review_result = inputs.get("qa_review_result") if isinstance(inputs.get("qa_review_result"), Mapping) else None
    qa_review_evidence = _coerce_str_list(inputs.get("qa_review_evidence"), "qa_review_evidence") if inputs.get("qa_review_evidence") is not None else None
    gov_fp = str(inputs.get("governance_fingerprint") or "").strip() or None

    stale, changed_tasks, affected_tasks, qa_indep_domains = _validate_qa_task_review_result(
        project_root,
        snapshot,
        source_info,
        auth_info,
        expected_review_snapshot=expected_snap,
        qa_review_result=qa_review_result,
        qa_review_evidence=qa_review_evidence,
        governance_fingerprint=gov_fp,
        violations=violations,
    )

    auth_set = set(auth_info["authorized_refs"])
    excl_set = set(auth_info["excluded_refs"])
    eff_auth, eff_excl, _ = _validate_authorization_boundaries(
        snapshot,
        auth_refs=auth_set,
        excl_refs=excl_set,
        inv=inv,
        work_kind=work_kind,
        violations=violations,
    )

    require_rows = bool(source_info["contract_doc"] or source_info["package_doc"])
    _validate_verification_coverage_rows(
        snapshot,
        inv=inv,
        require_rows=require_rows,
        violations=violations,
    )

    coverage_summary = _validate_authorized_plan_coverage(
        project_root,
        snapshot,
        source_info,
        auth_info,
        eff_auth=eff_auth,
        eff_excl=eff_excl,
        inv=inv,
        work_kind=work_kind,
        qa_independent_domains=qa_indep_domains,
        violations=violations,
    )

    plan_digest = dc.compute_tasks_planning_digest(snapshot.doc)
    violation_codes = {v["code"] for v in violations}
    gap_material = sorted(
        f"{v['code']}:{v['path']}:{v['message']}" for v in violations
    )
    gap_fp = (
        "sha256:" + hashlib.sha256(json.dumps(gap_material, ensure_ascii=False).encode("utf-8")).hexdigest()
        if gap_material
        else ""
    )
    binding_digest = str((expected_snap or {}).get("review_binding_digest") or "")

    if not violations:
        outcome = "VALID"
    elif "OMITTED_DOMAIN_DETECTED" in violation_codes or "GOVERNANCE_DRIFT" in violation_codes:
        outcome = "UPSTREAM_REQUIRED"
    elif violation_codes & {"MISSING_GOVERNING_SOURCE", "MISSING_AUTHORIZATION_RECORD"}:
        outcome = "BLOCKED"
    elif stale and violation_codes <= {"STALE_QA_TASK_REVIEW"}:
        outcome = "STALE_REVIEW"
    elif "STALE_QA_TASK_REVIEW" in violation_codes and not (
        violation_codes - {"STALE_QA_TASK_REVIEW"}
    ):
        outcome = "STALE_REVIEW"
    elif violation_codes & {
        "MISSING_PLANNED_COVERAGE",
        "MISSING_VERIFICATION_COVERAGE",
        "MISSING_VERIFICATION_LAYER",
        "MISSING_DOMAIN_RULE_PLAN",
        "MISSING_CROSS_DOMAIN_RULE_PLAN",
        "INVALID_VERIFICATION_SOURCE",
        "INVALID_VERIFICATION_LAYER",
        "OBJECTIVE_MARKED_AS_HUMAN",
        "INCOMPLETE_INTEGRATION_DEPENDS",
        "CONTRACT_VERSION_MISMATCH",
        "CONTRACT_BINDING_MISMATCH",
        "OUT_OF_AUTHORIZED_SCOPE",
        "UNAUTHORIZED_COMPOSITE_TASK",
        "EXCLUDED_VERIFICATION_SOURCE",
        "UNAUTHORIZED_VERIFICATION_SOURCE",
        "STALE_SATISFIED_EVIDENCE",
        "INVALID_ZERO_TASKS_EXEMPTION",
        "QA_RESULT_CONTRADICTION",
        "DUPLICATE_TASK_GAP",
        "TASK_DEPENDENCY_CYCLE",
        "DANGLING_REFERENCE",
    }:
        outcome = "PLANNING_FIX_REQUIRED"
    else:
        outcome = "BLOCKED"

    # Surface details cleanly for workflow switch (strict=False returns valid=True so switch handles outcome; strict=True fails)
    return _result(
        violations if strict else [],
        outcome=outcome,
        details=violations,
        tasks_path=snapshot.rel_path,
        tasks_planning_digest=plan_digest,
        review_binding_digest=binding_digest,
        changed_tasks=changed_tasks,
        affected_tasks=affected_tasks,
        gap_fingerprint=gap_fp,
        coverage_summary=coverage_summary,
    )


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
    """Deterministically compute the next non-empty, dependency-ordered task batch.

    Replaces model-owned task selection: reads and parses ``tasks.json`` exactly
    once, verifies task DAG integrity, verification_coverage validity,
    authorization boundaries, persisted-truth research feasibility gating, and
    (when requested) Stage 05 coverage and QA TASK_REVIEW snapshot binding.
    Never mutates any file and never returns an empty ``TASKS_ASSIGNED``.
    """
    snapshot, load_violations = load_tasks_snapshot(project_root, tasks_path)
    if snapshot is None:
        return _result(
            load_violations,
            outcome="BLOCKED",
            tasks_path=tasks_path,
            work_kind=work_kind,
            assigned_tasks=[],
            excluded_tasks=[],
            exclusion_reasons=[],
        )

    graph_check = _validate_tasks_snapshot(project_root, snapshot, mode="graph")
    if not graph_check["valid"]:
        return _result(
            list(graph_check["violations"]),
            outcome="BLOCKED",
            tasks_path=snapshot.rel_path,
            work_kind=work_kind,
            assigned_tasks=[],
            excluded_tasks=[],
            exclusion_reasons=[],
        )

    rel = snapshot.rel_path
    by_id: dict[str, dict[str, Any]] = snapshot.by_id
    norm_work_kind = (work_kind or "").strip().upper()
    if norm_work_kind not in _ASSIGNMENT_ALLOWED_TYPES:
        return _result(
            [
                _violation(
                    "UNKNOWN_WORK_KIND",
                    rel,
                    f"Unknown work_kind {work_kind!r}; allowed: {', '.join(sorted(_ASSIGNMENT_ALLOWED_TYPES))}.",
                )
            ],
            outcome="BLOCKED",
            tasks_path=rel,
            work_kind=norm_work_kind,
            assigned_tasks=[],
            excluded_tasks=[],
            exclusion_reasons=[],
        )

    explicit_contract_path = (contract_path or "").strip() or None
    explicit_package_path = (package_path or "").strip() or None
    source_info = _stage05_source_info(
        project_root,
        snapshot,
        contract_path=explicit_contract_path,
        uat_path=uat_path,
        package_path=explicit_package_path,
        work_kind=norm_work_kind,
    )
    auth_info = _stage05_auth_info(
        project_root,
        authorization_ref=authorization_ref,
        authorized_refs=authorized_refs,
        excluded_refs=excluded_refs,
    )
    inv = _build_contract_id_sets(
        source_info["contract_doc"],
        source_info["uat_doc"],
        source_info["package_doc"],
    )
    auth_ref_set = set(auth_info["authorized_refs"])
    excl_ref_set = set(auth_info["excluded_refs"])
    enforce_auth_refs = "ALL" not in auth_ref_set
    excl_task_set = set(_coerce_str_list(excluded_tasks, "excluded_tasks"))

    gate_violations: list[dict[str, str]] = []
    if (explicit_contract_path or explicit_package_path) and source_info["source_doc"] is None:
        missing_src = source_info["source_path"] or explicit_package_path or explicit_contract_path or ""
        gate_violations.append(
            _violation(
                "MISSING_GOVERNING_SOURCE",
                missing_src,
                f"Explicitly bound governing source {missing_src!r} is missing or unreadable.",
            )
        )
    qa_indep_domains: set[str] = set()
    if require_qa_review or expected_review_snapshot or qa_review_result:
        _, _, _, qa_indep_domains = _validate_qa_task_review_result(
            project_root,
            snapshot,
            source_info,
            auth_info,
            expected_review_snapshot=expected_review_snapshot,
            qa_review_result=qa_review_result,
            qa_review_evidence=qa_review_evidence,
            governance_fingerprint=governance_fingerprint,
            violations=gate_violations,
        )

    eff_auth, eff_excl, _ = _validate_authorization_boundaries(
        snapshot,
        auth_refs=auth_ref_set,
        excl_refs=excl_ref_set,
        inv=inv,
        work_kind=norm_work_kind,
        violations=gate_violations,
    )

    _validate_verification_coverage_rows(
        snapshot,
        inv=inv,
        require_rows=require_coverage_check and bool(source_info["contract_doc"] or source_info["package_doc"]),
        violations=gate_violations,
    )

    if require_coverage_check or (
        not snapshot.tasks and isinstance(snapshot.doc.get("zero_tasks_reason"), dict)
    ):
        _validate_authorized_plan_coverage(
            project_root,
            snapshot,
            source_info,
            auth_info,
            eff_auth=eff_auth,
            eff_excl=eff_excl,
            inv=inv,
            work_kind=norm_work_kind,
            qa_independent_domains=qa_indep_domains,
            violations=gate_violations,
        )

    # Hard-block assignment on verification row errors, excluded verification sources,
    # version mismatch, QA contradiction/staleness, or required coverage failure.
    hard_block_codes = {
        "INVALID_VERIFICATION_SOURCE",
        "OBJECTIVE_MARKED_AS_HUMAN",
        "INVALID_VERIFICATION_LAYER",
        "EXCLUDED_VERIFICATION_SOURCE",
        "UNAUTHORIZED_VERIFICATION_SOURCE",
        "UNAUTHORIZED_COMPOSITE_TASK",
        "CONTRACT_VERSION_MISMATCH",
        "CONTRACT_BINDING_MISMATCH",
        "MISSING_GOVERNING_SOURCE",
        "MISSING_AUTHORIZATION_RECORD",
        "STALE_QA_TASK_REVIEW",
        "GOVERNANCE_DRIFT",
        "QA_RESULT_CONTRADICTION",
        "QA_REVIEW_NOT_PASSED",
        "MISSING_QA_TASK_REVIEW",
        "EMPTY_QA_EVIDENCE",
        "MISSING_QA_EVIDENCE",
        "MISSING_PLANNED_COVERAGE",
        "MISSING_VERIFICATION_COVERAGE",
        "MISSING_VERIFICATION_LAYER",
        "MISSING_DOMAIN_RULE_PLAN",
        "MISSING_CROSS_DOMAIN_RULE_PLAN",
        "OMITTED_DOMAIN_DETECTED",
        "STALE_SATISFIED_EVIDENCE",
        "INVALID_ZERO_TASKS_EXEMPTION",
    }
    blocking_v = [v for v in gate_violations if v["code"] in hard_block_codes]
    if blocking_v:
        return _result(
            blocking_v,
            outcome="BLOCKED",
            tasks_path=rel,
            work_kind=norm_work_kind,
            assigned_tasks=[],
            excluded_tasks=[],
            exclusion_reasons=[],
            authorized_refs=sorted(auth_ref_set),
            excluded_refs=sorted(excl_ref_set),
        )

    # Collect per-task authorization violation IDs so unauthorized composite tasks are excluded (and block if nothing valid remains)
    auth_blocked_tasks: dict[str, str] = {}
    for v in gate_violations:
        if v["code"] in {"UNAUTHORIZED_COMPOSITE_TASK", "OUT_OF_AUTHORIZED_SCOPE"} and "$.tasks[" in v["path"]:
            # Map violation back to task_id via message
            m = re.search(r"Task '(T\d+)'", v["message"])
            if m:
                auth_blocked_tasks[m.group(1)] = v["code"]

    # Verified zero-task plan
    if not snapshot.tasks and isinstance(snapshot.doc.get("zero_tasks_reason"), dict):
        return _result(
            [],
            outcome="ALREADY_SATISFIED",
            zero_tasks_verified=True,
            zero_tasks_reason=snapshot.doc["zero_tasks_reason"],
            tasks_path=rel,
            work_kind=norm_work_kind,
            explore_dir=explore_dir or "",
            assigned_tasks=[],
            excluded_tasks=[],
            exclusion_reasons=[],
            assigned_task_types=[],
            required_guides=[],
            completed_tasks=[],
            remaining_unchecked_count=0,
            authorized_refs=sorted(auth_ref_set),
            excluded_refs=sorted(excl_ref_set),
            research_conclusions={},
        )

    # Deterministic topological order (Kahn's algorithm, natural numeric tie-break)
    in_degree: dict[str, int] = {tid: 0 for tid in by_id}
    dependents: dict[str, list[str]] = {tid: [] for tid in by_id}
    for tid, task in by_id.items():
        for dep in task["depends"]:
            if dep in by_id:
                in_degree[tid] += 1
                dependents[dep].append(tid)
    ready = sorted((tid for tid, deg in in_degree.items() if deg == 0), key=_task_sort_key)
    topo_order: list[str] = []
    while ready:
        cur = ready.pop(0)
        topo_order.append(cur)
        for nxt in dependents[cur]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                ready.append(nxt)
                ready.sort(key=_task_sort_key)

    allowed_types = _ASSIGNMENT_ALLOWED_TYPES[norm_work_kind]
    ext_conclusions = {
        str(k): str(v).strip().upper()
        for k, v in (research_conclusions or {}).items()
        if isinstance(k, str) and isinstance(v, str)
    }
    raw_verified_conds = verified_research_conditions or {}

    completed_tasks = [tid for tid in topo_order if by_id[tid]["checked"]]
    unchecked_ids = [tid for tid in topo_order if not by_id[tid]["checked"]]
    if not unchecked_ids:
        return _result(
            [],
            outcome="ALREADY_SATISFIED",
            tasks_path=rel,
            work_kind=norm_work_kind,
            explore_dir=explore_dir or "",
            assigned_tasks=[],
            excluded_tasks=[],
            exclusion_reasons=[],
            assigned_task_types=[],
            required_guides=[],
            completed_tasks=completed_tasks,
            remaining_unchecked_count=0,
            authorized_refs=sorted(auth_ref_set),
            excluded_refs=sorted(excl_ref_set),
            research_conclusions={
                tid: by_id[tid]["research_conclusion"]
                for tid in by_id
                if by_id[tid]["task_type"] == "RESEARCH" and by_id[tid].get("research_conclusion")
            },
        )

    # Fail closed: empty authorized_refs MUST never fall back to select-all.
    if not auth_ref_set:
        missing_auth_reasons = [
            {"task_id": tid, "reason": "MISSING_AUTHORIZATION_SCOPE"}
            for tid in unchecked_ids
        ]
        return _result(
            [],
            outcome="NO_ASSIGNABLE_TASKS",
            tasks_path=rel,
            work_kind=norm_work_kind,
            explore_dir=explore_dir or "",
            assigned_tasks=[],
            excluded_tasks=list(unchecked_ids),
            exclusion_reasons=missing_auth_reasons,
            assigned_task_types=[],
            required_guides=[],
            completed_tasks=completed_tasks,
            remaining_unchecked_count=len(unchecked_ids),
            authorized_refs=[],
            excluded_refs=sorted(excl_ref_set),
            research_conclusions={},
        )

    # Reconcile persisted RESEARCH truth with verified external conclusions (NEVER let external FEASIBLE override PENDING or INFEASIBLE!)
    effective_conclusions: dict[str, str] = {}
    conflict_research: set[str] = set()
    for tid, task in by_id.items():
        if task["task_type"] != "RESEARCH":
            continue
        persisted = str(task.get("research_conclusion") or "").strip().upper()
        external = ext_conclusions.get(tid, "")
        if not task["checked"]:
            # PENDING RESEARCH can never be marked feasible to unlock downstream tasks
            if persisted:
                effective_conclusions[tid] = persisted
            continue
        if persisted in _FEASIBILITY_BLOCKING_CONCLUSIONS and persisted != "CONDITIONALLY_FEASIBLE":
            if external == "FEASIBLE":
                conflict_research.add(tid)
            effective_conclusions[tid] = persisted
        elif persisted:
            if external and external != persisted and external in _FEASIBILITY_BLOCKING_CONCLUSIONS:
                effective_conclusions[tid] = external
            else:
                effective_conclusions[tid] = persisted
        elif external:
            effective_conclusions[tid] = external

    def _conditions_all_verified(dep_id: str) -> bool:
        dep_task = by_id[dep_id]
        req_conds = list(dep_task.get("required_conditions") or ())
        persisted_map = dep_task.get("verified_conditions") if isinstance(dep_task.get("verified_conditions"), dict) else {}
        ext_entry = raw_verified_conds.get(dep_id)
        if isinstance(ext_entry, Mapping):
            merged = dict(persisted_map)
            for ck, cv in ext_entry.items():
                if isinstance(ck, str):
                    merged[ck] = _coerce_bool_strict(cv, False)
            if req_conds:
                return all(merged.get(c) is True for c in req_conds)
            return bool(merged) and all(v is True for v in merged.values())
        if isinstance(ext_entry, bool) or isinstance(ext_entry, str):
            flag = _coerce_bool_strict(ext_entry, False)
            if req_conds and persisted_map:
                return flag and all(persisted_map.get(c) is True for c in req_conds)
            return flag
        if req_conds:
            return all(persisted_map.get(c) is True for c in req_conds)
        return False

    def _research_block_reason(dep_id: str) -> str | None:
        dep_task = by_id[dep_id]
        if not dep_task["checked"]:
            return f"RESEARCH_PENDING:{dep_id}"
        if dep_id in conflict_research:
            return f"RESEARCH_CONCLUSION_CONFLICT:{dep_id}"
        dep_conc = effective_conclusions.get(dep_id)
        if not dep_conc:
            return f"AWAITING_RESEARCH_CONCLUSION:{dep_id}"
        if dep_conc == "CONDITIONALLY_FEASIBLE":
            if _conditions_all_verified(dep_id):
                return None
            return f"RESEARCH_CONDITION_UNVERIFIED:{dep_id}"
        if dep_conc == "CONDITIONALLY_FEASIBLE_VERIFIED":
            return None
        if dep_conc in _FEASIBILITY_BLOCKING_CONCLUSIONS:
            return f"RESEARCH_BLOCKED:{dep_id}:{dep_conc}"
        return None

    assigned: list[str] = []
    assigned_set: set[str] = set()
    exclusion_reasons: list[dict[str, str]] = []
    excluded_ids: set[str] = set()
    deferred_ids: set[str] = set()

    for tid in unchecked_ids:
        task = by_id[tid]
        ttype = task["task_type"]
        refs = set(task["refs"])
        reason: str | None = None

        if tid in excl_task_set:
            reason = "EXPLICITLY_EXCLUDED"
        elif tid in auth_blocked_tasks:
            reason = auth_blocked_tasks[tid]
        elif ttype not in allowed_types:
            reason = f"DISALLOWED_TYPE_FOR_{norm_work_kind}"
        elif eff_excl and (refs & eff_excl):
            reason = "EXCLUDED_REF"
        elif enforce_auth_refs and not (refs & eff_auth):
            reason = "OUT_OF_AUTHORIZED_SCOPE"
        else:
            for dep in task["depends"]:
                if dep not in by_id:
                    reason = "MISSING_PREREQUISITE"
                    break
                dep_task = by_id[dep]
                if dep_task["task_type"] == "RESEARCH" and ttype != "RESEARCH":
                    reason = _research_block_reason(dep)
                    if reason is not None:
                        break
                if dep in deferred_ids:
                    reason = "DEFERRED_BY_BATCH_PREREQUISITE"
                    break
                if dep in excluded_ids:
                    reason = "EXCLUDED_OR_UNAUTHORIZED_PREREQUISITE"
                    break
                if not dep_task["checked"] and dep not in assigned_set:
                    reason = "UNSATISFIED_PREREQUISITE"
                    break
            if reason is None and ttype != "RESEARCH":
                for rdep in sorted(_collect_direct_research_prereqs(tid, by_id), key=_task_sort_key):
                    reason = _research_block_reason(rdep)
                    if reason is not None:
                        break

        if reason is not None:
            if reason == "DEFERRED_BY_BATCH_PREREQUISITE":
                deferred_ids.add(tid)
            else:
                excluded_ids.add(tid)
            exclusion_reasons.append({"task_id": tid, "reason": reason})
            continue
        if max_batch is not None and max_batch >= 1 and len(assigned) >= max_batch:
            deferred_ids.add(tid)
            exclusion_reasons.append({"task_id": tid, "reason": "DEFERRED_TO_NEXT_BATCH"})
            continue
        assigned.append(tid)
        assigned_set.add(tid)

    if not assigned:
        return _result(
            [],
            outcome="NO_ASSIGNABLE_TASKS",
            tasks_path=rel,
            work_kind=norm_work_kind,
            explore_dir=explore_dir or "",
            assigned_tasks=[],
            excluded_tasks=[item["task_id"] for item in exclusion_reasons],
            exclusion_reasons=exclusion_reasons,
            assigned_task_types=[],
            required_guides=[],
            completed_tasks=completed_tasks,
            remaining_unchecked_count=len(unchecked_ids),
            authorized_refs=sorted(auth_ref_set),
            excluded_refs=sorted(excl_ref_set),
            research_conclusions=effective_conclusions,
        )

    excl_id_list = [item["task_id"] for item in exclusion_reasons]
    assign_check = _validate_tasks_snapshot(
        project_root,
        snapshot,
        mode="assignment",
        assigned_tasks=assigned,
        excluded_tasks=excl_id_list,
        work_kind=norm_work_kind,
        explore_dir=explore_dir or None,
        research_conclusions=effective_conclusions or None,
        authorized_refs=sorted(eff_auth) if enforce_auth_refs else None,
        excluded_refs=sorted(eff_excl) if eff_excl else None,
    )
    if not assign_check["valid"]:
        return _result(
            list(assign_check["violations"]),
            outcome="BLOCKED",
            tasks_path=rel,
            work_kind=norm_work_kind,
            assigned_tasks=[],
            excluded_tasks=excl_id_list,
            exclusion_reasons=exclusion_reasons,
        )

    assigned_types = sorted({by_id[tid]["task_type"] for tid in assigned})
    required_guides = [
        f".sdd/commands/implement/guides/{ttype.lower()}.md"
        for ttype in assigned_types
    ]
    return _result(
        [],
        outcome="TASKS_ASSIGNED",
        tasks_path=rel,
        work_kind=norm_work_kind,
        explore_dir=explore_dir or "",
        assigned_tasks=assigned,
        excluded_tasks=excl_id_list,
        exclusion_reasons=exclusion_reasons,
        assigned_task_types=assigned_types,
        required_guides=required_guides,
        completed_tasks=completed_tasks,
        remaining_unchecked_count=len(unchecked_ids),
        authorized_refs=sorted(auth_ref_set),
        excluded_refs=sorted(excl_ref_set),
        research_conclusions=effective_conclusions,
    )


def _load_run_gate_record(
    project_root: Path,
    run_id: str,
    gate_id: str,
) -> dict[str, Any] | None:
    """Read-only lookup of an Engine-persisted completed gate decision by *gate_id*."""
    if not run_id or not gate_id or "/" in run_id or "\\" in run_id or ".." in run_id:
        return None
    rel = f".sdd/workflows/runs/{run_id}/state.json"
    try:
        state_file = checked_regular_file(project_root, validate_rel_path(rel))
        state = load_strict_json(state_file)
    except (OSError, ValueError, ContractIOError):
        return None
    if not isinstance(state, dict):
        return None

    def _match_output(rec: Any) -> dict[str, Any] | None:
        if not isinstance(rec, dict) or rec.get("type") != "gate" or rec.get("status") != "completed":
            return None
        out = rec.get("output")
        if not isinstance(out, dict):
            return None
        decisions = out.get("decisions")
        if isinstance(decisions, list):
            for entry in reversed(decisions):
                if isinstance(entry, dict) and entry.get("gate_id") == gate_id:
                    return dict(entry)
        if out.get("gate_id") == gate_id:
            synthesized: dict[str, Any] = {
                "gate_id": gate_id,
                "choice": out.get("choice"),
                "question": out.get("message"),
            }
            for key in ("prompt_digest", "binding", "provenance"):
                if key in out:
                    synthesized[key] = out[key]
            return synthesized
        return None

    execution = state.get("execution")
    if isinstance(execution, dict):
        stack: list[Any] = [execution.get("sequence")]
        while stack:
            seq = stack.pop()
            if not isinstance(seq, dict):
                continue
            nodes = seq.get("nodes")
            if not isinstance(nodes, list):
                continue
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                found = _match_output(node.get("result"))
                if found is not None:
                    return found
                children = node.get("children")
                if isinstance(children, list):
                    stack.extend(children)

    step_results = state.get("step_results")
    if isinstance(step_results, dict):
        for rec in step_results.values():
            found = _match_output(rec)
            if found is not None:
                return found
    return None


def _verify_gate_record_binding(
    project_root: Path,
    *,
    gate_decision: Any,
    run_id: str | None,
    require_provenance: bool,
    expected_choices: tuple[str, ...] = (),
    partial_choices: tuple[str, ...] = (),
    expected_scope: tuple[str, ...] | None = None,
    expected_excluded: tuple[str, ...] = (),
    auth_doc: dict[str, Any] | None = None,
    contract_path: str = "",
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Validate a gate decision record against Engine persistence and optional DEC document."""
    violations: list[dict[str, str]] = []
    if not isinstance(gate_decision, dict):
        violations.append(
            _violation("MISSING_GATE_RECORD", "gate_decision", "Persisted human gate decision record is required.")
        )
        return None, violations
    gate_id = gate_decision.get("gate_id")
    choice = gate_decision.get("choice")
    if not isinstance(gate_id, str) or not gate_id.strip():
        violations.append(
            _violation("MISSING_GATE_RECORD", "gate_decision.gate_id", "Gate decision record is missing 'gate_id'.")
        )
        return None, violations
    if not isinstance(choice, str) or not choice.strip():
        violations.append(
            _violation("MISSING_GATE_RECORD", "gate_decision.choice", "Gate decision record is missing 'choice'.")
        )
        return None, violations

    authoritative: dict[str, Any] = dict(gate_decision)
    if run_id:
        persisted = _load_run_gate_record(project_root, run_id, gate_id)
        if persisted is None:
            violations.append(
                _violation(
                    "GATE_RECORD_NOT_FOUND",
                    "gate_decision.gate_id",
                    f"Gate ID {gate_id!r} was not found as a completed gate in run {run_id!r} checkpoint.",
                )
            )
            return None, violations
        if persisted.get("choice") != choice:
            violations.append(
                _violation(
                    "GATE_BINDING_MISMATCH",
                    "gate_decision.choice",
                    f"Supplied gate choice {choice!r} does not match persisted choice {persisted.get('choice')!r}.",
                )
            )
        if (
            persisted.get("prompt_digest") is not None
            and gate_decision.get("prompt_digest") is not None
            and persisted.get("prompt_digest") != gate_decision.get("prompt_digest")
        ):
            violations.append(
                _violation(
                    "STALE_GATE_DIGEST",
                    "gate_decision.prompt_digest",
                    "Supplied gate prompt_digest does not match persisted checkpoint.",
                )
            )
        authoritative = persisted

    prov = authoritative.get("provenance")
    if require_provenance:
        persisted_prompt_digest = authoritative.get("prompt_digest")
        persisted_binding_digest = authoritative.get("binding_digest")
        if (
            not isinstance(prov, dict)
            or prov.get("trust_level") != "verified_human"
            or prov.get("channel") not in VERIFIED_GATE_SELECTION_CHANNELS
            or prov.get("verification_method") != GATE_ATTESTATION_METHOD
            or prov.get("namespace") != GATE_ATTESTATION_NAMESPACE
            or prov.get("gate_id") != gate_id
            or not isinstance(prov.get("signer"), str)
            or not prov["signer"].strip()
            or not isinstance(prov.get("reference"), str)
            or not prov["reference"].strip()
            or not isinstance(prov.get("harness"), str)
            or not prov["harness"].strip()
            or not isinstance(prov.get("interaction_id"), str)
            or not prov["interaction_id"].strip()
            or not isinstance(prov.get("attestation_sha256"), str)
            or not DIGEST_RE.fullmatch(prov["attestation_sha256"])
            or (
                isinstance(persisted_prompt_digest, str)
                and persisted_prompt_digest
                and prov.get("prompt_digest") != persisted_prompt_digest
            )
            or (
                isinstance(persisted_binding_digest, str)
                and persisted_binding_digest
                and prov.get("binding_digest") != persisted_binding_digest
            )
        ):
            violations.append(
                _violation(
                    "UNVERIFIED_GATE_PROVENANCE",
                    "gate_decision.provenance",
                    f"Gate {gate_id!r} lacks cryptographically verified human selection provenance.",
                )
            )

    persisted_choice = str(authoritative.get("choice") or "")
    if expected_choices and persisted_choice not in expected_choices:
        violations.append(
            _violation(
                "INVALID_GATE_CHOICE",
                "gate_decision.choice",
                f"Gate choice {persisted_choice!r} does not authorize this transition (expected one of {list(expected_choices)}).",
            )
        )

    if auth_doc is not None:
        dec_source = auth_doc.get("source") if isinstance(auth_doc.get("source"), dict) else {}
        dec_gate_id = dec_source.get("gate_id")
        dec_ref = str(dec_source.get("reference") or "")
        if dec_gate_id != gate_id:
            violations.append(
                _violation(
                    "GATE_BINDING_MISMATCH",
                    "source.gate_id",
                    f"Decision source.gate_id {dec_gate_id!r} does not match persisted gate_id {gate_id!r}.",
                )
            )
        if gate_id not in dec_ref:
            violations.append(
                _violation(
                    "GATE_BINDING_MISMATCH",
                    "source.reference",
                    f"Decision source.reference {dec_ref!r} must bind persisted gate_id {gate_id!r}.",
                )
            )
        persisted_digest = authoritative.get("prompt_digest")
        if isinstance(persisted_digest, str) and persisted_digest:
            if dec_source.get("prompt_digest") != persisted_digest:
                violations.append(
                    _violation(
                        "STALE_GATE_DIGEST",
                        "source.prompt_digest",
                        f"Decision source.prompt_digest {dec_source.get('prompt_digest')!r} does not match persisted gate prompt_digest {persisted_digest!r}.",
                    )
                )
        persisted_binding_digest = authoritative.get("binding_digest")
        if isinstance(persisted_binding_digest, str) and persisted_binding_digest:
            if dec_source.get("binding_digest") is not None and dec_source.get("binding_digest") != persisted_binding_digest:
                violations.append(
                    _violation(
                        "STALE_GATE_DIGEST",
                        "source.binding_digest",
                        f"Decision source.binding_digest {dec_source.get('binding_digest')!r} does not match persisted gate binding_digest {persisted_binding_digest!r}.",
                    )
                )
        if dec_source.get("choice") is not None or require_provenance:
            if dec_source.get("choice") != persisted_choice:
                violations.append(
                    _violation(
                        "GATE_CHOICE_MISMATCH",
                        "source.choice",
                        f"Decision source.choice {dec_source.get('choice')!r} does not match persisted gate choice {persisted_choice!r}.",
                    )
                )
        if isinstance(prov, dict):
            if dec_source.get("selection_channel") is not None:
                if dec_source.get("selection_channel") != prov.get("channel"):
                    violations.append(
                        _violation(
                            "GATE_BINDING_MISMATCH",
                            "source.selection_channel",
                            f"Decision selection_channel {dec_source.get('selection_channel')!r} does not match persisted channel {prov.get('channel')!r}.",
                        )
                    )
            if dec_source.get("verification_method") is not None or require_provenance:
                if dec_source.get("verification_method") != prov.get("verification_method"):
                    violations.append(
                        _violation(
                            "UNVERIFIED_GATE_PROVENANCE",
                            "source.verification_method",
                            f"Decision verification_method {dec_source.get('verification_method')!r} does not match persisted method {prov.get('verification_method')!r}.",
                        )
                    )
            if dec_source.get("signer") is not None or require_provenance:
                if dec_source.get("signer") != prov.get("signer"):
                    violations.append(
                        _violation(
                            "GATE_BINDING_MISMATCH",
                            "source.signer",
                            f"Decision signer {dec_source.get('signer')!r} does not match persisted signer {prov.get('signer')!r}.",
                        )
                    )
            if dec_source.get("attestation_sha256") is not None or require_provenance:
                if dec_source.get("attestation_sha256") != prov.get("attestation_sha256"):
                    violations.append(
                        _violation(
                            "GATE_BINDING_MISMATCH",
                            "source.attestation_sha256",
                            f"Decision attestation_sha256 {dec_source.get('attestation_sha256')!r} does not match persisted attestation_sha256 {prov.get('attestation_sha256')!r}.",
                        )
                    )

        scope_obj = auth_doc.get("scope") if isinstance(auth_doc.get("scope"), dict) else {}
        dec_included = [x for x in (scope_obj.get("included") or []) if isinstance(x, str)]
        dec_excluded = [x for x in (scope_obj.get("excluded") or []) if isinstance(x, str)]
        verdict = auth_doc.get("verdict")
        if partial_choices and persisted_choice in partial_choices:
            if verdict != "PARTIAL_APPROVE":
                violations.append(
                    _violation(
                        "PARTIAL_VERDICT_REQUIRED",
                        "verdict",
                        f"Partial gate choice {persisted_choice!r} requires verdict='PARTIAL_APPROVE', got {verdict!r}.",
                    )
                )
            if expected_scope is not None:
                if not expected_scope:
                    violations.append(
                        _violation(
                            "EMPTY_PARTIAL_SCOPE",
                            "scope.included",
                            "Partial authorization requires a non-empty displayed scope set.",
                        )
                    )
                elif set(dec_included) != set(expected_scope):
                    violations.append(
                        _violation(
                            "PARTIAL_SCOPE_MISMATCH",
                            "scope.included",
                            f"Decision scope.included {dec_included} does not match displayed partial scope {list(expected_scope)}.",
                        )
                    )
            if expected_excluded:
                conflict = sorted(set(dec_included) & set(expected_excluded))
                if conflict:
                    violations.append(
                        _violation(
                            "CONFLICTING_AUTHORIZATION_SCOPE",
                            "scope.included",
                            f"Decision includes explicitly excluded items: {conflict}.",
                        )
                    )
        elif partial_choices and expected_choices and persisted_choice in expected_choices:
            if verdict != "APPROVE":
                violations.append(
                    _violation(
                        "FULL_VERDICT_REQUIRED",
                        "verdict",
                        f"Full gate choice {persisted_choice!r} requires verdict='APPROVE', got {verdict!r}.",
                    )
                )

        binding = authoritative.get("binding") if isinstance(authoritative.get("binding"), dict) else {}
        bound_rev = binding.get("contract_revision")
        target_obj = auth_doc.get("target") if isinstance(auth_doc.get("target"), dict) else {}
        if isinstance(bound_rev, str) and bound_rev.strip():
            actual_rev = target_obj.get("contract_revision") or target_obj.get("version")
            if actual_rev != bound_rev.strip():
                violations.append(
                    _violation(
                        "VERSION_MISMATCH",
                        "target.contract_revision",
                        f"Decision targets {actual_rev!r}, but gate displayed revision {bound_rev.strip()!r}.",
                    )
                )
        bound_contract = binding.get("contract_path")
        if isinstance(bound_contract, str) and bound_contract.strip() and contract_path:
            if bound_contract.strip() != contract_path:
                violations.append(
                    _violation(
                        "GATE_BINDING_MISMATCH",
                        "contract_path",
                        f"Decision binds contract {contract_path!r}, but gate displayed {bound_contract.strip()!r}.",
                    )
                )
        bound_excluded = binding.get("scope_excluded")
        if isinstance(bound_excluded, list):
            excluded_items = {x for x in bound_excluded if isinstance(x, str) and x.strip()}
            overlap = sorted(set(dec_included) & excluded_items)
            if overlap:
                violations.append(
                    _violation(
                        "CONFLICTING_AUTHORIZATION_SCOPE",
                        "scope.included",
                        f"Decision includes items excluded in the gate binding: {overlap}.",
                    )
                )
        if dec_excluded and expected_scope is not None:
            conflict = sorted(set(dec_excluded) & set(expected_scope))
            if conflict:
                violations.append(
                    _violation(
                        "CONFLICTING_AUTHORIZATION_SCOPE",
                        "scope.excluded",
                        f"Decision excludes items selected in the displayed scope: {conflict}.",
                    )
                )

    return authoritative, violations


def verify_authorization_check(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
    run_id: str | None = None,
) -> dict[str, Any]:
    """Deterministic Stage 01/04/05 authorization and baseline check.

    Replaces the baseline model prompt ``verify-authorization`` and validates
    every Main-Agent-recorded ``DEC-###`` file on disk. Returns ``valid=True``
    with a deterministic routing ``outcome`` (``AUTHORIZED``,
    ``NEEDS_AUTHORIZATION``, ``NEEDS_SPEC_REVIEW``, ``NEEDS_SPEC``, or
    ``GOVERNANCE_DRIFT``) so the workflow switches deterministically. When
    ``require_gate_binding`` is enabled on post-gate checks, tampered,
    unprovenanced, combined, or out-of-scope records fail closed with
    ``valid=False`` and exact violation codes.
    """
    required_kind = str(inputs.get("required_kind") or "DELIVERY_AUTHORIZATION").strip()
    require_contract = _coerce_bool_strict(inputs.get("require_contract"), True)
    require_gate_binding = _coerce_bool_strict(inputs.get("require_gate_binding"), False)
    require_gate_provenance = _coerce_bool_strict(inputs.get("require_gate_provenance"), require_gate_binding)
    expected_gov = inputs.get("expected_governance_fingerprint")
    if isinstance(expected_gov, str) and expected_gov.strip():
        gov = check_engineering_governance(project_root, expected=expected_gov.strip())
        if not gov["valid"]:
            return _result(
                [],
                outcome="GOVERNANCE_DRIFT",
                details=gov["violations"],
                summary="Governance baseline drifted; re-verify authority before delivery.",
            )

    contract_path = str(inputs.get("contract_path") or "").strip()
    review_path = str(inputs.get("review_approval_path") or "").strip()
    auth_path = str(inputs.get("authorization_path") or "").strip()
    requested_scope = tuple(_coerce_str_list(inputs.get("requested_scope"), "requested_scope"))
    expected_choices = tuple(_coerce_str_list(inputs.get("expected_choices"), "expected_choices"))
    partial_choices = tuple(_coerce_str_list(inputs.get("partial_choices"), "partial_choices"))
    expected_scope = (
        tuple(_coerce_str_list(inputs.get("expected_scope"), "expected_scope"))
        if "expected_scope" in inputs and inputs.get("expected_scope") not in (None, "")
        else None
    )
    expected_excluded = tuple(_coerce_str_list(inputs.get("expected_excluded"), "expected_excluded"))
    gate_decision = inputs.get("gate_decision")

    contract_doc: dict[str, Any] | None = None
    if contract_path:
        try:
            contract_doc = load_strict_json(checked_regular_file(project_root, validate_rel_path(contract_path)))
        except (OSError, ValueError, ContractIOError) as exc:
            return _result(
                [],
                outcome="NEEDS_SPEC",
                details=[_violation("MISSING_CONTRACT", contract_path, str(exc))],
                summary=f"Requirement contract {contract_path!r} is missing or unreadable.",
            )
        vc = validate_contract(project_root, contract_doc, contract_path=contract_path)
        if not vc["valid"]:
            return _result(
                [],
                outcome="NEEDS_SPEC",
                details=vc["violations"],
                summary=f"Requirement contract {contract_path!r} failed validation.",
            )
        if contract_doc.get("lifecycle_state") != "APPROVED":
            return _result(
                [],
                outcome="NEEDS_SPEC_REVIEW",
                details=[_violation("CONTRACT_NOT_APPROVED", contract_path, f"Contract state is {contract_doc.get('lifecycle_state')!r}, not APPROVED.")],
                summary=f"Requirement contract {contract_path!r} is not APPROVED.",
            )

    prereqs: list[dict[str, Any]] = []
    if review_path and required_kind != "REVIEW_APPROVAL":
        try:
            review_doc = load_strict_json(checked_regular_file(project_root, validate_rel_path(review_path)))
        except (OSError, ValueError, ContractIOError) as exc:
            return _result(
                [],
                outcome="NEEDS_SPEC_REVIEW",
                details=[_violation("MISSING_REVIEW_APPROVAL", review_path, str(exc))],
                summary=f"Review approval {review_path!r} is missing or unreadable.",
            )
        rc = verify_authorization(project_root, review_doc, required_kind="REVIEW_APPROVAL")
        if not rc["valid"]:
            return _result(
                [],
                outcome="NEEDS_SPEC_REVIEW",
                details=rc["violations"],
                summary="REVIEW_APPROVAL is invalid or stale against live contract digests.",
            )
        prereqs.append(review_doc)

    if not auth_path:
        if require_gate_binding:
            return _result(
                [_violation("MISSING_AUTHORIZATION", "authorization_path", f"No {required_kind} record supplied after human gate.")],
                outcome="NEEDS_AUTHORIZATION",
                contract_path=contract_path,
                summary=f"No {required_kind} record supplied; human authorization is required.",
            )
        return _result(
            [],
            outcome="NEEDS_AUTHORIZATION",
            contract_path=contract_path,
            summary=f"No {required_kind} record supplied; human authorization is required.",
        )

    try:
        auth_doc = load_strict_json(checked_regular_file(project_root, validate_rel_path(auth_path)))
    except (OSError, ValueError, ContractIOError) as exc:
        v = [_violation("MISSING_AUTHORIZATION", auth_path, str(exc))]
        return _result(
            v if require_gate_binding else [],
            outcome="NEEDS_AUTHORIZATION",
            details=v,
            summary=f"Authorization record {auth_path!r} is missing or unreadable.",
        )

    target_obj = auth_doc.get("target") or {}
    if (
        required_kind == "DELIVERY_AUTHORIZATION"
        and require_contract
        and not contract_path
        and isinstance(target_obj, dict)
        and target_obj.get("object_kind") == "requirement_contract"
    ):
        return _result(
            [],
            outcome="NEEDS_SPEC",
            details=[_violation("MISSING_CONTRACT", auth_path, "DELIVERY_AUTHORIZATION targeting requirement_contract requires contract_path binding.")],
            summary="Requirement contract path is required to bind DELIVERY_AUTHORIZATION.",
        )

    ac = verify_authorization(
        project_root,
        auth_doc,
        required_kind=required_kind,
        contract_id=contract_doc.get("contract_id") if isinstance(contract_doc, dict) else None,
        contract_revision=contract_doc.get("revision") if isinstance(contract_doc, dict) else None,
        requested_scope=requested_scope,
        prerequisites=tuple(prereqs),
    )
    if not ac["valid"]:
        return _result(
            list(ac["violations"]) if require_gate_binding else [],
            outcome="NEEDS_AUTHORIZATION",
            details=ac["violations"],
            summary=f"{required_kind} record failed verification; re-authorization is required.",
        )

    gate_record_verified: dict[str, Any] | None = None
    if require_gate_binding or gate_decision not in (None, ""):
        gate_record_verified, gate_violations = _verify_gate_record_binding(
            project_root,
            gate_decision=gate_decision,
            run_id=run_id,
            require_provenance=require_gate_provenance,
            expected_choices=expected_choices,
            partial_choices=partial_choices,
            expected_scope=expected_scope,
            expected_excluded=expected_excluded,
            auth_doc=auth_doc,
            contract_path=contract_path,
        )
        if gate_violations:
            return _result(
                gate_violations,
                outcome="NEEDS_AUTHORIZATION",
                details=gate_violations,
                summary=f"{required_kind} failed Engine gate binding verification.",
            )

    scope_obj = auth_doc.get("scope") or {}
    extra: dict[str, Any] = {}
    if gate_record_verified is not None:
        extra["gate_id"] = gate_record_verified.get("gate_id")
        extra["gate_choice"] = gate_record_verified.get("choice")
        if gate_record_verified.get("prompt_digest"):
            extra["prompt_digest"] = gate_record_verified["prompt_digest"]
    return _result(
        [],
        outcome="AUTHORIZED",
        decision_id=auth_doc.get("decision_id"),
        authorization_ref=auth_path,
        scope={
            "object_id": target_obj.get("object_id") or "",
            "contract_revision": target_obj.get("contract_revision") or target_obj.get("version") or "v1",
            "included": list(scope_obj.get("included") or []),
            "excluded": list(scope_obj.get("excluded") or []),
        },
        included=list(scope_obj.get("included") or []),
        excluded=list(scope_obj.get("excluded") or []),
        summary=f"Verified {required_kind} ({auth_doc.get('decision_id')}).",
        **extra,
    )


def evaluate_cycle_state(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
) -> dict[str, Any]:
    """Deterministic workflow cycle transition & canonical progress fingerprint.

    Replaces the baseline model prompt ``evaluate-cycle``. Computes the exact
    next cycle outcome and a progress fingerprint derived strictly from factual
    completed tasks (parsed from ``tasks.md`` when present), canonical finding
    fingerprints (ignoring mutable IDs/timestamps/round counters/prose), live
    governance drift checks, remaining obligations, versions, and settled outcomes.
    """
    primary = str(inputs.get("primary_outcome") or "").strip()
    work_kind = str(inputs.get("work_kind") or "").strip().upper()
    engineering_ran = _coerce_bool_strict(inputs.get("engineering_ran"), True)
    stage06_ran = _coerce_bool_strict(inputs.get("stage06_ran"), True)
    stage07_ran = _coerce_bool_strict(inputs.get("stage07_ran"), True)
    accept_ran = _coerce_bool_strict(inputs.get("accept_ran"), True)
    bug_ran = _coerce_bool_strict(inputs.get("bug_ran"), True)

    tasks_outcome = str(inputs.get("tasks_outcome") or "").strip() if engineering_ran else ""
    qa_task_review_outcome = str(inputs.get("qa_task_review_outcome") or "").strip() if engineering_ran else ""
    qa_defect_source = str(inputs.get("qa_task_review_defect_source") or "").strip().upper() if engineering_ran else ""
    stage05_review_data = inputs.get("stage05_review_data") if isinstance(inputs.get("stage05_review_data"), Mapping) else {}
    stage05_review_outcome = str(stage05_review_data.get("outcome") or "").strip().upper() if engineering_ran else ""
    raw_planning_outcome = str(inputs.get("planning_outcome") or "").strip() if engineering_ran else ""
    if tasks_outcome == "NEEDS_CLARIFICATION":
        planning_outcome = "NEEDS_CLARIFICATION"
    elif tasks_outcome == "ALREADY_SATISFIED":
        planning_outcome = "ALREADY_SATISFIED"
    elif qa_task_review_outcome:
        planning_outcome = qa_task_review_outcome
    else:
        planning_outcome = raw_planning_outcome

    assignment_outcome = str(inputs.get("assignment_outcome") or "").strip() if engineering_ran else ""

    # Stale loop-output protection: accept resumed implement ONLY when current implement entered gap-loop (NEEDS_PREREQUISITES/NEEDS_EVIDENCE) and parent_request_id matches current implement request_id
    raw_impl = str(inputs.get("implement_outcome") or "").strip()
    impl_req_id = str(inputs.get("implement_request_id") or "").strip()
    resumed_impl_outcome = str(inputs.get("resumed_implement_outcome") or "").strip()
    resumed_parent_id = str(inputs.get("resumed_implement_parent_request_id") or "").strip()
    use_resumed_impl = bool(
        raw_impl in {"NEEDS_PREREQUISITES", "NEEDS_EVIDENCE"}
        and impl_req_id
        and resumed_parent_id
        and resumed_parent_id == impl_req_id
        and resumed_impl_outcome
    )
    if engineering_ran and stage06_ran:
        implement_outcome = resumed_impl_outcome if use_resumed_impl else raw_impl
    else:
        implement_outcome = ""

    verify_outcome = str(inputs.get("verify_outcome") or "").strip() if (engineering_ran and stage07_ran) else ""
    converge_outcome = str(inputs.get("converge_outcome") or "").strip() if (engineering_ran and stage07_ran) else ""
    handoff_outcome = str(inputs.get("handoff_outcome") or "").strip() if (engineering_ran and stage07_ran) else ""

    # Compute deterministic gap fingerprint from structured findings (strips mutable IDs/prose);
    # fall back to caller-supplied fingerprint only when structured findings are absent.
    canonical_fp = _canonical_findings_fingerprint(inputs.get("converge_findings"))
    gap_fp = (
        (canonical_fp or str(inputs.get("converge_gap_fingerprint") or "").strip())
        if (engineering_ran and stage07_ran)
        else ""
    )

    research_outcome = str(inputs.get("research_outcome") or "").strip()
    refactor_outcome = str(inputs.get("refactor_outcome") or "").strip()
    accept_prepare = str(inputs.get("accept_prepare_outcome") or "").strip() if accept_ran else ""
    accept_present = str(inputs.get("accept_present_outcome") or "").strip() if accept_ran else ""
    accept_feedback = str(inputs.get("accept_feedback_outcome") or "").strip() if accept_ran else ""
    accept_signoff = str(inputs.get("accept_signoff_outcome") or "").strip() if accept_ran else ""
    confirm_explore_choice = str(inputs.get("confirm_explore_choice") or "").strip()
    previous_product_version = str(inputs.get("previous_product_version") or "").strip()
    product_version = (
        previous_product_version
        if (accept_ran and not engineering_ran and previous_product_version)
        else str(inputs.get("product_version") or "").strip()
    )
    new_version_exit_path = str(inputs.get("new_version_exit_path") or "").strip() if (engineering_ran and stage07_ran) else ""

    completed_input = (
        inputs.get("resumed_completed_tasks")
        if use_resumed_impl and inputs.get("resumed_completed_tasks") is not None
        else inputs.get("completed_tasks")
    )
    completed_tasks = sorted(_coerce_str_list(completed_input, "completed_tasks"), key=_task_sort_key)
    remaining_unchecked_count: int | None = None
    tasks_path_raw = str(inputs.get("tasks_path") or "").strip()
    if tasks_path_raw:
        snap, load_violations = load_tasks_snapshot(project_root, tasks_path_raw)
        if snap is None:
            return _result(
                load_violations,
                outcome="BLOCKED",
                work_kind=work_kind,
                tasks_path=tasks_path_raw,
                product_version=product_version,
                completed_tasks=[],
                remaining_obligations=sorted(_coerce_str_list(inputs.get("remaining_obligations"), "remaining_obligations")),
                gap_fingerprint=gap_fp,
                progress_fingerprint="",
            )
        graph_check = _validate_tasks_snapshot(project_root, snap, mode="graph")
        if not graph_check["valid"]:
            return _result(
                list(graph_check["violations"]),
                outcome="BLOCKED",
                work_kind=work_kind,
                tasks_path=snap.rel_path,
                product_version=product_version,
                completed_tasks=[],
                remaining_obligations=sorted(_coerce_str_list(inputs.get("remaining_obligations"), "remaining_obligations")),
                gap_fingerprint=gap_fp,
                progress_fingerprint="",
            )
        completed_tasks = sorted(
            (t["task_id"] for t in snap.tasks if t["checked"]),
            key=_task_sort_key,
        )
        remaining_unchecked_count = sum(1 for t in snap.tasks if not t["checked"])

    remaining_obligations = sorted(_coerce_str_list(inputs.get("remaining_obligations"), "remaining_obligations"))

    # Live governance baseline check (never rely solely on hardcoded governance_valid=true)
    governance_valid = _coerce_bool_strict(inputs.get("governance_valid"), True)
    gov_violations: list[dict[str, str]] = []
    expected_gov = str(inputs.get("expected_governance_fingerprint") or "").strip()
    if expected_gov:
        gov_check = check_engineering_governance(project_root, expected=expected_gov)
        if not gov_check["valid"]:
            governance_valid = False
            gov_violations = list(gov_check["violations"])
    stage05_details = stage05_review_data.get("details")
    if isinstance(stage05_details, list) and any(
        isinstance(item, Mapping) and item.get("code") == "GOVERNANCE_DRIFT"
        for item in stage05_details
    ):
        governance_valid = False

    governance_applied = _coerce_bool_strict(inputs.get("governance_applied"), False) if engineering_ran else False
    requires_engineering = _coerce_bool_strict(inputs.get("requires_engineering"), True)
    has_new_version_exit = _coerce_bool_strict(inputs.get("has_new_version_exit"), False) if (engineering_ran and stage07_ran) else False
    bug_outcome = str(inputs.get("bug_outcome") or "").strip() if bug_ran else ""
    bug_auth_outcome = str(inputs.get("bug_auth_outcome") or "").strip() if bug_ran else ""

    if not governance_valid:
        outcome = "GOVERNANCE_DRIFT"
    elif (
        planning_outcome in {"NEEDS_CLARIFICATION", "SPEC_ISSUES", "CONTRACT_CONFLICT", "SCOPE_EXPANSION_REQUIRED"}
        or (qa_task_review_outcome == "CRITICAL_ISSUES" and qa_defect_source in {"SPEC", "ARCHITECTURE"})
        or stage05_review_outcome == "UPSTREAM_REQUIRED"
        or implement_outcome in {"NEEDS_DECISION", "SCOPE_EXCEEDED", "CONTRACT_CONFLICT"}
        or converge_outcome in {"CONTRACT_CONFLICT", "SCOPE_EXPANSION_REQUIRED"}
        or verify_outcome == "CONTRACT_CONFLICT"
        or research_outcome == "NEEDS_DECISION"
    ):
        outcome = "EXIT_TO_UPSTREAM"
    elif stage05_review_outcome in {"PLANNING_FIX_REQUIRED", "STALE_REVIEW", "BLOCKED"}:
        outcome = "BLOCKED"
    elif governance_applied and not requires_engineering:
        outcome = "GOVERNANCE_APPLIED"
    elif assignment_outcome == "NO_ASSIGNABLE_TASKS":
        outcome = "PARTIAL" if completed_tasks else "NO_ASSIGNABLE_TASKS"
    elif converge_outcome in {"REMEDIATION_SPEC_READY", "DEVIATIONS_FOUND", "REGRESSION_DETECTED", "TARGET_NOT_MET"}:
        outcome = "REMEDIATION_REQUIRED"
    elif verify_outcome in {"DEVIATIONS_FOUND", "REGRESSION_DETECTED", "TARGET_NOT_MET"} and converge_outcome not in {"CONVERGED", "DELIVERABLE_READY", "REFACTOR_VERIFIED"}:
        outcome = "REMEDIATION_REQUIRED"
    elif handoff_outcome == "BLOCKED":
        outcome = "BLOCKED"
    elif primary == "ACCEPT":
        if accept_signoff == "ACCEPTED" or accept_feedback == "SIGNED_OFF":
            outcome = "SIGNED_OFF"
        elif accept_feedback == "PAUSED":
            outcome = "PAUSED"
        elif accept_feedback == "NO_DEVIATIONS" or accept_present == "ALL_COMPLETED":
            outcome = "READY_FOR_SIGNOFF"
        elif accept_prepare == "NEEDS_CLARIFICATION":
            outcome = "NEEDS_CLARIFICATION"
        elif bug_outcome == "NO_FIX_REQUIRED":
            outcome = "NO_FIX_REQUIRED"
        elif bug_auth_outcome == "NO_FIX_AUTHORIZED":
            outcome = "PAUSED"
        elif bug_outcome == "NEEDS_CLARIFICATION" and bug_auth_outcome not in {"FIX_AUTHORIZED", "AUTHORIZED"}:
            outcome = "NEEDS_CLARIFICATION"
        elif converge_outcome in {"CONVERGED", "DELIVERABLE_READY"} or handoff_outcome in {"VERIFIED", "READY_FOR_ACCEPTANCE"}:
            version_fresh = (
                not previous_product_version
                or (bool(product_version) and product_version != previous_product_version)
            )
            exit_ready = False
            if new_version_exit_path:
                readiness = check_accept_entry_readiness(
                    project_root,
                    inputs={
                        "prepare": {"product_version": product_version} if product_version else {},
                        "engineering_exit_path": new_version_exit_path,
                    },
                )
                exit_ready = bool(readiness["valid"]) and version_fresh
            elif has_new_version_exit and version_fresh:
                exit_ready = True
            if converge_outcome in {"CONVERGED", "DELIVERABLE_READY"} and exit_ready:
                outcome = "NEEDS_REACCEPTANCE"
            else:
                outcome = "REPAIR_VERIFIED_NEEDS_EXIT"
        elif implement_outcome == "PARTIAL":
            has_more = (remaining_unchecked_count is not None and remaining_unchecked_count > 0) or bool(remaining_obligations)
            outcome = "MORE_TASKS_REMAINING" if has_more else "PARTIAL"
        else:
            outcome = "PAUSED"
    elif work_kind == "EXPERIMENT" and research_outcome in {
        "FEASIBLE",
        "CONDITIONALLY_FEASIBLE",
        "INFEASIBLE",
        "INCONCLUSIVE",
    }:
        if research_outcome == "FEASIBLE" and remaining_obligations:
            outcome = "MORE_TASKS_REMAINING"
        else:
            outcome = research_outcome
    elif primary == "RESEARCH" and confirm_explore_choice == "defer":
        outcome = "DEFERRED"
    elif (work_kind == "REFACTOR" or primary == "REFACTOR") and converge_outcome in {"CONVERGED", "REFACTOR_VERIFIED", "PHASE_COMPLETED"}:
        if (
            handoff_outcome == "PHASE_COMPLETED"
            or implement_outcome == "PHASE_COMPLETED"
            or verify_outcome == "PHASE_COMPLETED"
            or converge_outcome == "PHASE_COMPLETED"
        ):
            outcome = "MORE_TASKS_REMAINING" if remaining_obligations else "PHASE_COMPLETED"
        elif (
            refactor_outcome == "ALREADY_SATISFIED"
            or planning_outcome == "ALREADY_SATISFIED"
            or assignment_outcome == "ALREADY_SATISFIED"
        ):
            outcome = "ALREADY_SATISFIED"
        else:
            outcome = "REFACTOR_VERIFIED"
    elif converge_outcome in {"CONVERGED", "DELIVERABLE_READY"}:
        if remaining_obligations:
            outcome = "MORE_TASKS_REMAINING"
        elif planning_outcome == "ALREADY_SATISFIED" or assignment_outcome == "ALREADY_SATISFIED":
            if primary in {"DELIVER", "SPECIFY", "BUG", "AUDIT"} and handoff_outcome not in {"READY_FOR_ACCEPTANCE", "VERIFIED"}:
                outcome = "BLOCKED"
            else:
                outcome = "ALREADY_SATISFIED"
        elif handoff_outcome == "READY_FOR_ACCEPTANCE" or primary in {"DELIVER", "SPECIFY", "BUG", "AUDIT"}:
            outcome = "READY_FOR_ACCEPTANCE"
        else:
            outcome = "CONVERGED"
    elif implement_outcome == "PHASE_COMPLETED":
        outcome = "MORE_TASKS_REMAINING" if remaining_obligations else "PHASE_COMPLETED"
    elif implement_outcome == "PARTIAL":
        has_more = (remaining_unchecked_count is not None and remaining_unchecked_count > 0) or bool(remaining_obligations)
        outcome = "MORE_TASKS_REMAINING" if has_more else "PARTIAL"
    elif research_outcome in {"FEASIBLE", "CONDITIONALLY_FEASIBLE", "INFEASIBLE", "INCONCLUSIVE"}:
        outcome = research_outcome
    elif bug_outcome == "NO_FIX_REQUIRED":
        outcome = "NO_FIX_REQUIRED"
    elif bug_auth_outcome == "NO_FIX_AUTHORIZED":
        outcome = "PAUSED"
    else:
        outcome = "BLOCKED"

    # Build structured escalation context so specific clarification questions survive outside Stages 05-07!
    escalation: dict[str, Any] = {}
    if outcome in {"EXIT_TO_UPSTREAM", "GOVERNANCE_DRIFT"}:
        candidates = (
            ("sdd-planner", "tasks", inputs.get("tasks_result")),
            ("sdd-qa", "qa-prereq-review", inputs.get("qa_prereq_review_result")),
            ("sdd-qa", "qa-task-review", inputs.get("qa_task_review_result")),
            ("engine", "validate-task-review", stage05_review_data),
            ("sdd-qa", "inventory-gaps", inputs.get("inventory_result")),
            ("sdd-implementer", "implement", inputs.get("implement_result")),
            ("sdd-qa", "converge", inputs.get("converge_result")),
        )
        chosen_role = ""
        chosen_step = ""
        chosen_payload: Mapping[str, Any] = {}
        for c_role, c_step, c_raw in candidates:
            if not isinstance(c_raw, Mapping) or not c_raw:
                continue
            c_out = str(c_raw.get("outcome") or "").strip().upper()
            if c_out in {
                "NEEDS_CLARIFICATION",
                "SPEC_ISSUES",
                "CONTRACT_CONFLICT",
                "SCOPE_EXPANSION_REQUIRED",
                "NEEDS_DECISION",
                "SCOPE_EXCEEDED",
                "UPSTREAM_REQUIRED",
                "CRITICAL_ISSUES",
            } or c_raw.get("question") or c_raw.get("questions"):
                chosen_role = c_role
                chosen_step = c_step
                chosen_payload = c_raw
                break
        if outcome == "GOVERNANCE_DRIFT" and not chosen_payload:
            chosen_role = "engine"
            chosen_step = "engineering_governance"
        raw_q = chosen_payload.get("question")
        raw_qs = chosen_payload.get("questions")
        questions: list[str] = []
        if isinstance(raw_q, str) and raw_q.strip():
            questions.append(raw_q.strip())
        if isinstance(raw_qs, list):
            for q in raw_qs:
                qs = q.strip() if isinstance(q, str) else (str(q.get("question") or q.get("summary") or "").strip() if isinstance(q, dict) else "")
                if qs and qs not in questions:
                    questions.append(qs)
        affected_scope = _coerce_str_list(chosen_payload.get("affected_scope"), "affected_scope")
        known_facts = _coerce_str_list(chosen_payload.get("known_facts"), "known_facts")
        decision_impact = str(chosen_payload.get("decision_impact") or "").strip()
        ds = str(chosen_payload.get("defect_source") or qa_defect_source or "").strip().upper()
        if outcome == "GOVERNANCE_DRIFT" or ds == "ARCHITECTURE":
            owner = "sdd-architect"
        elif ds == "RESEARCH":
            owner = "sdd-analyst (sdd.research)"
        elif ds == "PLANNING":
            owner = "sdd-planner"
        else:
            owner = "sdd-analyst"
        summary_parts: list[str] = []
        if questions:
            summary_parts.append(f"Question: {' | '.join(questions)}")
        elif isinstance(chosen_payload.get("summary"), str) and chosen_payload["summary"].strip():
            summary_parts.append(chosen_payload["summary"].strip())
        elif stage05_review_data.get("details"):
            first_d = stage05_review_data["details"][0]
            if isinstance(first_d, dict) and first_d.get("message"):
                summary_parts.append(str(first_d["message"]))
        if affected_scope:
            summary_parts.append(f"Affected scope: {', '.join(affected_scope)}")
        if decision_impact:
            summary_parts.append(f"Decision impact: {decision_impact}")
        if known_facts:
            summary_parts.append(f"Known facts: {'; '.join(known_facts)}")
        if chosen_role:
            summary_parts.append(f"Source: {chosen_role} ({chosen_step})")
        summary_text = " | ".join(summary_parts) if summary_parts else "Review scope expansion, contract conflict, governance drift, or missing fresh-version exit."
        escalation = {
            "source_role": chosen_role,
            "source_step": chosen_step,
            "reason": str(chosen_payload.get("outcome") or outcome),
            "defect_source": ds,
            "routing_owner": owner,
            "questions": questions,
            "question": questions[0] if questions else "",
            "affected_scope": affected_scope,
            "decision_impact": decision_impact,
            "known_facts": known_facts,
            "summary": summary_text,
        }

    # Canonical progress fingerprint: strictly excludes round, timestamp, request_id, or prose
    progress_material = {
        "outcome": outcome,
        "work_kind": work_kind,
        "product_version": product_version,
        "completed_tasks": completed_tasks,
        "gap_fingerprint": gap_fp,
        "remaining_obligations": remaining_obligations,
        "planning_outcome": planning_outcome,
        "research_outcome": research_outcome,
        "accept_feedback": accept_feedback,
        "accept_signoff": accept_signoff,
        "governance_applied": governance_applied,
        "governance_valid": governance_valid,
    }
    progress_fingerprint = (
        "sha256:"
        + hashlib.sha256(
            json.dumps(progress_material, sort_keys=True, ensure_ascii=True).encode("utf-8")
        ).hexdigest()
    )
    extra: dict[str, Any] = {}
    if gov_violations:
        extra["governance_violations"] = gov_violations
    if remaining_unchecked_count is not None:
        extra["remaining_unchecked_count"] = remaining_unchecked_count
    if escalation:
        extra["summary"] = escalation["summary"]
        extra["escalation"] = escalation
        extra["escalation_source"] = f"{escalation['source_role']} ({escalation['source_step']})" if escalation["source_role"] else ""
        extra["escalation_question"] = escalation["question"]
        extra["escalation_affected_scope"] = escalation["affected_scope"]
        extra["escalation_decision_impact"] = escalation["decision_impact"]
        extra["escalation_known_facts"] = escalation["known_facts"]
        extra["escalation_owner"] = escalation["routing_owner"]
    return _result(
        [],
        outcome=outcome,
        work_kind=work_kind,
        product_version=product_version,
        completed_tasks=completed_tasks,
        remaining_obligations=remaining_obligations,
        gap_fingerprint=gap_fp,
        progress_fingerprint=progress_fingerprint,
        **extra,
    )


def _select_active_author_result(inputs: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    """Select the most recent AUTHOR output for the current review cycle."""
    base_author = inputs.get("author_result") if isinstance(inputs.get("author_result"), dict) else {}
    previous_author = (
        inputs.get("previous_author_result")
        if isinstance(inputs.get("previous_author_result"), dict) and inputs.get("previous_author_result")
        else {}
    )
    sync_result = inputs.get("sync_result") if isinstance(inputs.get("sync_result"), dict) else {}
    repair_result = inputs.get("repair_result") if isinstance(inputs.get("repair_result"), dict) else {}
    revise_result = inputs.get("revise_result") if isinstance(inputs.get("revise_result"), dict) else {}
    same_confirm_gate = _coerce_bool_strict(inputs.get("same_confirm_gate"), False)
    sync_active = _coerce_bool_strict(inputs.get("sync_active"), False)
    repair_active = _coerce_bool_strict(inputs.get("repair_active"), False)
    revise_active = _coerce_bool_strict(inputs.get("revise_active"), False)

    prior_context = previous_author or base_author
    carry_keys = (
        "contract_path",
        "uat_path",
        "previous_contract_path",
        "prototype_applicability",
        "prototype_path",
        "prototype_reason",
        "contract_revision",
        "requires_engineering",
    )
    if sync_active and sync_result:
        selected = dict(sync_result)
        for key in carry_keys:
            if key not in selected and key in prior_context:
                selected[key] = prior_context[key]
        return selected, True
    if same_confirm_gate and repair_active and repair_result:
        selected = dict(repair_result)
        for key in carry_keys:
            if key not in selected and key in prior_context:
                selected[key] = prior_context[key]
        return selected, True
    if same_confirm_gate and revise_active and revise_result:
        selected = dict(revise_result)
        for key in carry_keys:
            if key not in selected and key in prior_context:
                selected[key] = prior_context[key]
        return selected, True
    if same_confirm_gate and previous_author:
        return dict(previous_author), True
    return dict(base_author), False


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
    sync_active = _coerce_bool_strict(inputs.get("sync_active"), False)
    sync_result = inputs.get("sync_result") if isinstance(inputs.get("sync_result"), dict) else {}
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

    # Guard against partial/failed Clarify -> Specify sync
    if clarify_result:
        needs_sync = bool(clarify_result.get("requires_specify_sync")) or bool(clarify_result.get("sync_targets"))
        synced = (
            (sync_active and sync_result.get("outcome") == "DRAFT_READY")
            or (repair_active and repair_result.get("outcome") == "DRAFT_READY")
            or (revise_active and revise_result.get("outcome") == "DRAFT_READY")
        )
        if needs_sync and not synced:
            req_violations.append(
                _violation(
                    "PENDING_SPECIFY_SYNC",
                    "clarify_result.sync_targets",
                    "Clarify flagged downstream artifact synchronization (requires_specify_sync/sync_targets), but sdd.specify(AUTHOR) sync did not complete with DRAFT_READY.",
                    target_id="sync-after-clarify",
                    missing=f"sdd.specify(AUTHOR) sync for {clarify_result.get('sync_targets') or ['contract artifacts']}",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )

    if require_confirmed or confirmed_gate not in (None, ""):
        verified_gate, gate_violations = _verify_gate_record_binding(
            project_root,
            gate_decision=confirmed_gate,
            run_id=run_id,
            require_provenance=True,
            expected_choices=("confirm-requirements",),
        )
        if gate_violations:
            return _result(
                gate_violations,
                outcome="GAPS_FOUND",
                details=gate_violations,
                confirmed_requirements_gate_id="",
                active_author_result=author_result,
                summary="Confirmed requirement gate verification failed.",
            )
        assert verified_gate is not None
        gate_id = str(verified_gate.get("gate_id") or "")
        confirmed_gate_id = gate_id
        prompt_digest = str(verified_gate.get("prompt_digest") or "")
        if isinstance(author_result.get("confirmed_gate_id"), str) and author_result["confirmed_gate_id"].strip():
            if author_result["confirmed_gate_id"].strip() != gate_id:
                req_violations.append(
                    _violation(
                        "STALE_REQUIREMENT_CONFIRMATION",
                        "author_result.confirmed_gate_id",
                        f"Author draft cites gate {author_result['confirmed_gate_id']!r}, expected current confirmed gate {gate_id!r}.",
                        target_id=gate_id,
                        missing="draft aligned with current Requirement Confirmation gate",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
        if isinstance(author_result.get("confirmed_prompt_digest"), str) and author_result["confirmed_prompt_digest"].strip():
            if prompt_digest and author_result["confirmed_prompt_digest"].strip() != prompt_digest:
                req_violations.append(
                    _violation(
                        "STALE_REQUIREMENT_CONFIRMATION",
                        "author_result.confirmed_prompt_digest",
                        "Author draft cites a stale confirmed requirement prompt_digest.",
                        target_id=gate_id,
                        missing="draft aligned with current Requirement Confirmation prompt_digest",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )
        binding = verified_gate.get("binding") if isinstance(verified_gate.get("binding"), dict) else {}
        req_sum = binding.get("requirement_summary") if isinstance(binding.get("requirement_summary"), dict) else {}

        raw_included = binding.get("scope_included")
        if not isinstance(raw_included, list):
            raw_included = req_sum.get("scope_included")
        if isinstance(raw_included, list):
            confirmed_included = [x.strip() for x in raw_included if isinstance(x, str) and x.strip()]

        raw_excluded = binding.get("scope_excluded")
        if not isinstance(raw_excluded, list):
            raw_excluded = req_sum.get("scope_excluded")
        if isinstance(raw_excluded, list):
            confirmed_excluded = {x.strip() for x in raw_excluded if isinstance(x, str) and x.strip()}

        raw_scope_items = binding.get("scope_items")
        if isinstance(raw_scope_items, list):
            confirmed_scope_items = [x for x in raw_scope_items if isinstance(x, dict)]

        raw_req_types = binding.get("requirement_types")
        if not isinstance(raw_req_types, list):
            raw_req_types = req_sum.get("requirement_types")
        if isinstance(raw_req_types, list):
            confirmed_req_types = [x.strip() for x in raw_req_types if isinstance(x, str) and x.strip()]

        raw_obs = binding.get("delivery_obligations")
        if not isinstance(raw_obs, list):
            raw_obs = binding.get("obligations")
        if not isinstance(raw_obs, list):
            raw_obs = req_sum.get("delivery_obligations")
        confirmed_obligations = _normalize_confirmed_obligations(raw_obs)

        raw_author_inc = author_result.get("scope_included")
        if not isinstance(raw_author_inc, list):
            raw_author_inc = author_result.get("included_scope")
        if isinstance(raw_author_inc, list):
            author_inc_clean = [x.strip() for x in raw_author_inc if isinstance(x, str) and x.strip()]
            if confirmed_excluded:
                overlap = sorted(set(author_inc_clean) & confirmed_excluded)
                if overlap:
                    req_violations.append(
                        _violation(
                            "EXCLUDED_SCOPE_VIOLATION",
                            "author_result.scope_included",
                            f"Author draft includes items explicitly excluded at requirement confirmation: {overlap}.",
                            target_id=overlap[0],
                            missing=f"removal of excluded scope {overlap}",
                            repair_owner="sdd-analyst (sdd.specify)",
                        )
                    )
            if not contract_path and confirmed_included:
                author_inc_norm = {x.casefold() for x in author_inc_clean}
                for inc in confirmed_included:
                    if inc.casefold() not in author_inc_norm:
                        req_violations.append(
                            _violation(
                                "MISSING_CONFIRMED_SCOPE",
                                "author_result.scope_included",
                                f"Confirmed scope item {inc!r} is omitted from author_result.scope_included.",
                                target_id=inc,
                                missing=inc,
                                repair_owner="sdd-analyst (sdd.specify)",
                            )
                        )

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
                all_violations.append(
                    _violation(
                        "EXCLUDED_SCOPE_VIOLATION",
                        "summary.scope_included",
                        f"Contract includes items/IDs explicitly excluded at requirement confirmation: {overlap}.",
                        target_id=overlap[0],
                        missing=f"removal of excluded scope {overlap}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

        # Bidirectional inclusion check: every confirmed included item, requirement type, and obligation MUST be carried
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
                all_violations.append(
                    _violation(
                        "MISSING_CONFIRMED_SCOPE",
                        "summary.scope_included",
                        f"Confirmed included scope item {inc!r} is missing from contract.json deliverables and scope.",
                        target_id=inc,
                        missing=inc,
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

        for csi in confirmed_scope_items:
            if csi.get("status") not in {"INCLUDED", "CONDITIONAL"}:
                continue
            csid = str(csi.get("scope_id") or "")
            csum = str(csi.get("summary") or "").strip()
            covered = (csid and csid in scope_item_ids_active) or (
                csum and (csum.casefold() in summary_inc_norm or csum.casefold() in scope_item_sum_norm)
            )
            if not covered:
                label = csid or csum
                all_violations.append(
                    _violation(
                        "MISSING_CONFIRMED_SCOPE",
                        "scope_items",
                        f"Confirmed scope item {label!r} ({csum!r}) is omitted from contract.json.",
                        target_id=label,
                        missing=csum or csid,
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

        contract_req_types = set(contract_doc.get("requirement_types") or ())
        for rt in confirmed_req_types:
            if rt not in contract_req_types:
                all_violations.append(
                    _violation(
                        "MISSING_CONFIRMED_REQUIREMENT_TYPE",
                        "requirement_types",
                        f"Confirmed requirement_type {rt!r} is missing from contract.json requirement_types.",
                        target_id=rt,
                        missing=f"requirement_type {rt}",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

        matched_kind_used: dict[str, int] = {}
        for cob in confirmed_obligations:
            coid = cob["obligation_id"]
            ckind = cob["kind"]
            csum = cob["summary"]
            matched = False
            if coid and coid in ob_by_id and ob_by_id[coid].get("kind") == ckind:
                matched = True
            elif csum and csum.casefold() in ob_summaries_norm and ob_kinds_counts.get(ckind, 0) > matched_kind_used.get(ckind, 0):
                matched = True
            elif ob_kinds_counts.get(ckind, 0) > matched_kind_used.get(ckind, 0):
                matched = True
            if matched:
                matched_kind_used[ckind] = matched_kind_used.get(ckind, 0) + 1
            else:
                all_violations.append(
                    _violation(
                        "MISSING_CONFIRMED_OBLIGATION",
                        "delivery_obligations",
                        f"Confirmed {ckind} delivery obligation {coid or csum!r} is omitted from contract.json.",
                        target_id=coid or ckind,
                        missing=csum or f"{ckind} delivery obligation",
                        repair_owner="sdd-analyst (sdd.specify)",
                    )
                )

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
    target_kind: str,
    package_doc: Mapping[str, Any],
    package_path: str,
    violations: list[dict[str, str]],
) -> None:
    """Validate minimum pre-authorization requirements for Refactor, Bug, and Research/Demo packages."""
    if target_kind == "refactor":
        rtype = package_doc.get("refactor_type")
        if not isinstance(rtype, str) or not rtype.strip():
            violations.append(
                _violation(
                    "MISSING_REFACTOR_TYPE",
                    f"{package_path}.refactor_type",
                    "Refactor work package must declare refactor_type.",
                    target_id=str(package_doc.get("refactor_id") or package_path),
                    missing="refactor_type",
                    repair_owner="sdd-analyst (sdd.refactor)",
                )
            )
        baselines = package_doc.get("baseline_records")
        if not isinstance(baselines, list) or len(baselines) < 2:
            violations.append(
                _violation(
                    "MISSING_DUAL_BASELINES",
                    f"{package_path}.baseline_records",
                    "Refactor work package requires both BEHAVIOR_BASELINE and REFACTOR_TARGET_CHECK records.",
                    target_id=str(package_doc.get("refactor_id") or package_path),
                    missing="two distinct dual baseline records",
                    repair_owner="sdd-analyst (sdd.refactor)",
                )
            )
        if not package_doc.get("targets"):
            violations.append(
                _violation(
                    "MISSING_REFACTOR_TARGETS",
                    f"{package_path}.targets",
                    "Refactor work package must declare verifiable target criteria.",
                    target_id=str(package_doc.get("refactor_id") or package_path),
                    missing="verifiable targets",
                    repair_owner="sdd-analyst (sdd.refactor)",
                )
            )
        if rtype == "COMPOSITE":
            comp_types = package_doc.get("composite_types")
            if not isinstance(comp_types, list) or len(comp_types) < 2:
                violations.append(
                    _violation(
                        "INCOMPLETE_COMPOSITE_REFACTOR",
                        f"{package_path}.composite_types",
                        "COMPOSITE refactor must declare at least two concrete composite_types.",
                        target_id=str(package_doc.get("refactor_id") or package_path),
                        missing="composite_types (>=2)",
                        repair_owner="sdd-analyst (sdd.refactor)",
                    )
                )
            else:
                targets = package_doc.get("targets")
                if isinstance(targets, dict):
                    for ct in comp_types:
                        if ct not in targets or not targets[ct]:
                            violations.append(
                                _violation(
                                    "INCOMPLETE_COMPOSITE_REFACTOR",
                                    f"{package_path}.targets.{ct}",
                                    f"COMPOSITE refactor is missing verifiable target criteria for component type {ct!r}.",
                                    target_id=str(ct),
                                    missing=f"target criteria for {ct}",
                                    repair_owner="sdd-analyst (sdd.refactor)",
                                )
                            )
    elif target_kind == "bug":
        findings = package_doc.get("findings")
        if not isinstance(findings, list) or not findings:
            violations.append(
                _violation(
                    "MISSING_BUG_FINDINGS",
                    f"{package_path}.findings",
                    "Bug package must declare at least one F-### finding.",
                    target_id=str(package_doc.get("bug_id") or package_path),
                    missing="F-### findings",
                    repair_owner="sdd-analyst (sdd.bug)",
                )
            )
        if not (isinstance(package_doc.get("product_version"), str) and package_doc["product_version"].strip()):
            violations.append(
                _violation(
                    "MISSING_PRODUCT_VERSION",
                    f"{package_path}.product_version",
                    "Bug package must bind tested product_version.",
                    target_id=str(package_doc.get("bug_id") or package_path),
                    missing="product_version",
                    repair_owner="sdd-analyst (sdd.bug)",
                )
            )
        # Reject SPEC_CONFORMING / new behavior change mixed into FIX scope
        included_set = set(package_doc.get("included") or ()) if isinstance(package_doc.get("included"), list) else set()
        finding_entries: list[tuple[str, dict[str, Any]]] = []
        for idx, item in enumerate(package_doc.get("finding_details") or ()):
            if isinstance(item, dict):
                finding_entries.append((f"{package_path}.finding_details[{idx}]", item))
        for idx, item in enumerate(package_doc.get("findings") or ()):
            if isinstance(item, dict):
                finding_entries.append((f"{package_path}.findings[{idx}]", item))
        for fpath, item in finding_entries:
            fid = str(item.get("finding_id") or fpath)
            if item.get("finding_nature") == "SPEC_CONFORMING" and (
                item.get("disposition") == "FIX" or (included_set and fid in included_set)
            ):
                violations.append(
                    _violation(
                        "SPEC_CHANGE_IN_FIX_SCOPE",
                        fpath,
                        f"Finding {fid!r} is SPEC_CONFORMING (new behavior expectation) and must be separated into Specify CHANGE_REQUEST, never authorized as FIX.",
                        target_id=fid,
                        missing="separation of SPEC_CONFORMING rule change from FIX scope",
                        repair_owner="sdd-analyst (sdd.bug)",
                    )
                )
    elif target_kind == "research":
        req_types_pkg = set(package_doc.get("requirement_types") or ()) if isinstance(package_doc.get("requirement_types"), list) else set()
        exp_spec = package_doc.get("experiment_spec") if isinstance(package_doc.get("experiment_spec"), dict) else None
        if package_doc.get("requires_experiment") is True or exp_spec is not None or "RESEARCH" in req_types_pkg:
            src = exp_spec or package_doc
            for req_key in ("hypothesis", "variables", "controls", "safe_samples", "measurement_method", "budget", "stop_conditions", "judgment_criteria"):
                if not src.get(req_key):
                    violations.append(
                        _violation(
                            "INCOMPLETE_RESEARCH_SPEC",
                            f"{package_path}.{req_key}",
                            f"Experimental research specification is missing required field {req_key!r}.",
                            target_id=str(package_doc.get("experiment_id") or package_path),
                            missing=req_key,
                            repair_owner="sdd-analyst (sdd.research)",
                        )
                    )
        demo_spec = package_doc.get("demo_spec") if isinstance(package_doc.get("demo_spec"), dict) else None
        if package_doc.get("requires_demo") is True or demo_spec is not None or "DEMO" in req_types_pkg:
            src = demo_spec or package_doc
            for req_key in ("experience_goal", "runnable_entry", "core_path", "safe_samples", "mock_boundaries", "known_limits", "pass_conditions"):
                if not src.get(req_key):
                    violations.append(
                        _violation(
                            "INCOMPLETE_DEMO_SPEC",
                            f"{package_path}.{req_key}",
                            f"Runnable Demo specification is missing required field {req_key!r}.",
                            target_id=str(package_doc.get("experiment_id") or package_path),
                            missing=req_key,
                            repair_owner="sdd-analyst (sdd.research)",
                        )
                    )


_QA_TOKEN_ID_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")


def _compute_effective_context_digest(
    effective_context: Mapping[str, Any],
    *,
    user_goal: str = "",
    clarification_decisions: list[Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 digest of the latest effective requirement/scope snapshot,
    including actual user goal, constraints, clarified decisions, and full scope/obligation text."""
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


def compute_context_snapshot_digest_check(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
) -> dict[str, Any]:
    """Read-only deterministic helper exposing live scope_snapshot_digest to specialist/upstream QA."""
    del project_root
    effective_context = inputs.get("effective_context") if isinstance(inputs.get("effective_context"), Mapping) else {}
    user_goal = str(inputs.get("user_goal") or "").strip()
    raw_dec = inputs.get("clarification_decisions")
    clarification_decisions = raw_dec if isinstance(raw_dec, list) else []
    digest = _compute_effective_context_digest(
        effective_context,
        user_goal=user_goal,
        clarification_decisions=clarification_decisions,
    )
    return _result([], outcome="VALID", scope_snapshot_digest=digest)


def _collect_valid_target_refs(
    target_kind: str,
    target_rel: str,
    target_doc: Mapping[str, Any] | None,
    uat_rel: str,
    uat_doc: Mapping[str, Any] | None,
    gate_binding: Mapping[str, Any],
    effective_context: Mapping[str, Any],
    author_evidence: list[str],
) -> set[str]:
    """Build the authoritative set of resolvable IDs, anchors, sections, and paths for the reviewed artifact."""
    refs: set[str] = set()
    if target_rel:
        refs.add(target_rel)
    if uat_rel:
        refs.add(uat_rel)
    for ev in author_evidence:
        if isinstance(ev, str) and ev.strip():
            refs.add(ev.strip())

    if isinstance(target_doc, Mapping):
        for scalar_key in (
            "contract_id",
            "bug_id",
            "refactor_id",
            "experiment_id",
            "demo_id",
            "package_id",
            "id",
        ):
            val = target_doc.get(scalar_key)
            if isinstance(val, str) and val.strip():
                refs.add(val.strip())

        # Contract sections & canonical identifiers
        for s in target_doc.get("stories") or ():
            if isinstance(s, Mapping) and isinstance(s.get("story_id"), str) and s["story_id"].strip():
                refs.add(s["story_id"].strip())
        for r in target_doc.get("requirements") or ():
            if isinstance(r, Mapping) and isinstance(r.get("req_id"), str) and r["req_id"].strip():
                refs.add(r["req_id"].strip())
        for sc in target_doc.get("success_criteria") or ():
            if isinstance(sc, Mapping) and isinstance(sc.get("sc_id"), str) and sc["sc_id"].strip():
                refs.add(sc["sc_id"].strip())
        for ob in target_doc.get("delivery_obligations") or ():
            if isinstance(ob, Mapping):
                oid = ob.get("obligation_id") or ob.get("id")
                if isinstance(oid, str) and oid.strip():
                    refs.add(oid.strip())
        for si in target_doc.get("scope_items") or ():
            if isinstance(si, Mapping) and isinstance(si.get("scope_id"), str) and si["scope_id"].strip():
                refs.add(si["scope_id"].strip())
        for xc in target_doc.get("cross_domain_conditions") or ():
            if isinstance(xc, Mapping) and isinstance(xc.get("condition_id"), str) and xc["condition_id"].strip():
                refs.add(xc["condition_id"].strip())
        for od in target_doc.get("open_decisions") or ():
            if isinstance(od, Mapping) and isinstance(od.get("decision_id"), str) and od["decision_id"].strip():
                refs.add(od["decision_id"].strip())
        for cl in target_doc.get("clarifications") or ():
            if isinstance(cl, Mapping) and isinstance(cl.get("clarification_id"), str) and cl["clarification_id"].strip():
                refs.add(cl["clarification_id"].strip())
        for da in target_doc.get("domain_assessments") or ():
            if isinstance(da, Mapping):
                did = da.get("domain_id")
                if isinstance(did, str) and did.strip():
                    refs.add(did.strip())
                for rb in da.get("rule_bindings") or ():
                    if isinstance(rb, Mapping) and isinstance(rb.get("rule_id"), str) and rb["rule_id"].strip():
                        refs.add(rb["rule_id"].strip())
        proto = target_doc.get("prototype")
        if isinstance(proto, Mapping):
            refs.add("prototype")
            ppath = proto.get("path")
            if isinstance(ppath, str) and ppath.strip():
                refs.add(ppath.strip())
            for anc in proto.get("anchors") or ():
                if isinstance(anc, Mapping) and isinstance(anc.get("anchor"), str) and anc["anchor"].strip():
                    refs.add(anc["anchor"].strip())
        uat_cfg = target_doc.get("uat")
        if isinstance(uat_cfg, Mapping):
            refs.add("uat")
            upath = uat_cfg.get("path")
            if isinstance(upath, str) and upath.strip():
                refs.add(upath.strip())
        if isinstance(target_doc.get("summary"), Mapping):
            refs.update({"summary", "summary.scope_included", "summary.scope_excluded"})

        # Specialist package fields (research/demo, refactor, bug)
        if target_kind in {"research", "refactor", "bug"}:
            for f in target_doc.get("findings") or ():
                if isinstance(f, Mapping):
                    fid = f.get("finding_id") or f.get("id")
                    if isinstance(fid, str) and fid.strip():
                        refs.add(fid.strip())
                elif isinstance(f, str) and f.strip():
                    refs.add(f.strip())
            for t in target_doc.get("targets") or ():
                if isinstance(t, Mapping):
                    tid = t.get("target_id") or t.get("id") or t.get("metric")
                    if isinstance(tid, str) and tid.strip():
                        refs.add(tid.strip())
                elif isinstance(t, str) and t.strip():
                    refs.add(t.strip())
            for inc in target_doc.get("included") or ():
                if isinstance(inc, str) and inc.strip():
                    refs.add(inc.strip())
            for sec_key in (
                "question",
                "sources",
                "hypothesis",
                "variables",
                "controls",
                "safe_samples",
                "measurement_method",
                "budget",
                "stop_conditions",
                "judgment_criteria",
                "experience_goal",
                "runnable_entry",
                "core_path",
                "mock_boundaries",
                "known_limits",
                "pass_conditions",
                "experiment_spec",
                "demo_spec",
                "behavior_baseline",
                "target_baseline",
                "component_types",
                "targets",
                "findings",
                "included",
                "excluded",
                "evidence",
                "rollback_conditions",
                "reproduction_evidence",
                "regression_criteria",
            ):
                if target_doc.get(sec_key):
                    refs.add(sec_key)
            for sub_key in ("experiment_spec", "demo_spec"):
                sub = target_doc.get(sub_key)
                if isinstance(sub, Mapping):
                    for k, v in sub.items():
                        if v:
                            refs.add(k)
                            refs.add(f"{sub_key}.{k}")

    if isinstance(uat_doc, Mapping):
        for sc in uat_doc.get("scenarios") or ():
            if isinstance(sc, Mapping) and isinstance(sc.get("uat_id"), str) and sc["uat_id"].strip():
                refs.add(sc["uat_id"].strip())

    for src in (gate_binding, effective_context):
        if not isinstance(src, Mapping):
            continue
        for si in src.get("scope_items") or ():
            if isinstance(si, Mapping) and isinstance(si.get("scope_id"), str) and si["scope_id"].strip():
                refs.add(si["scope_id"].strip())
        for ob in src.get("delivery_obligations") or ():
            if isinstance(ob, Mapping):
                oid = ob.get("obligation_id") or ob.get("id")
                if isinstance(oid, str) and oid.strip():
                    refs.add(oid.strip())
    return refs


def _collect_expected_coverage_targets(
    target_kind: str,
    target_doc: Mapping[str, Any] | None,
    uat_doc: Mapping[str, Any] | None,
    gate_binding: Mapping[str, Any],
    effective_context: Mapping[str, Any],
) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, set[str]]]:
    """Derive authoritative expected keys for confirmed_scope, delivery_obligations, and acceptance_mapping."""
    deferred_scope_refs: set[str] = set()
    if isinstance(target_doc, Mapping):
        for od in target_doc.get("open_decisions") or ():
            if (
                isinstance(od, Mapping)
                and str(od.get("status") or "").strip().upper() == "DEFERRED"
                and str(od.get("severity") or "").strip().upper() != "CRITICAL"
                and str(od.get("defer_reason") or "").strip()
                and str(od.get("revisit_condition") or "").strip()
            ):
                for sref in od.get("affected_scope_refs") or ():
                    if isinstance(sref, str) and sref.strip():
                        deferred_scope_refs.add(sref.strip())

    # 1. Expected confirmed_scope keys
    expected_scope: dict[str, set[str]] = {}
    scope_sources = [
        target_doc.get("scope_items") if isinstance(target_doc, Mapping) else None,
        gate_binding.get("scope_items") if isinstance(gate_binding, Mapping) else None,
        effective_context.get("scope_items") if isinstance(effective_context, Mapping) else None,
    ]
    for s_list in scope_sources:
        if not isinstance(s_list, list):
            continue
        for si in s_list:
            if not isinstance(si, Mapping):
                continue
            sid = str(si.get("scope_id") or "").strip()
            st = str(si.get("status") or "INCLUDED").strip().upper()
            if not sid or st in {"EXCLUDED", "DEFERRED"} or sid in deferred_scope_refs:
                continue
            toks = expected_scope.setdefault(sid, {sid})
            ssum = str(si.get("summary") or "").strip()
            if ssum:
                toks.add(ssum)

    if not expected_scope:
        # Fall back to confirmed scope_included prose or specialist package included/findings
        raw_included: list[str] = []
        for candidate in (
            gate_binding.get("scope_included") if isinstance(gate_binding, Mapping) else None,
            (target_doc.get("summary") or {}).get("scope_included")
            if isinstance(target_doc, Mapping) and isinstance(target_doc.get("summary"), Mapping)
            else None,
            (effective_context.get("requirement_summary") or {}).get("scope_included")
            if isinstance(effective_context, Mapping) and isinstance(effective_context.get("requirement_summary"), Mapping)
            else None,
            target_doc.get("included") if isinstance(target_doc, Mapping) and target_kind in {"research", "refactor", "bug"} else None,
        ):
            if isinstance(candidate, list) and candidate:
                for item in candidate:
                    if isinstance(item, str) and item.strip():
                        raw_included.append(item.strip())
                break
        for inc in raw_included:
            expected_scope.setdefault(inc, {inc})

    if not expected_scope and isinstance(target_doc, Mapping) and target_kind in {"research", "refactor", "bug"}:
        if target_kind == "bug":
            for f in target_doc.get("findings") or ():
                if isinstance(f, Mapping):
                    fid = str(f.get("finding_id") or "").strip()
                    disp = str(f.get("disposition") or "FIX").strip().upper()
                    if fid and disp == "FIX":
                        expected_scope[fid] = {fid}
        for scalar in ("bug_id", "refactor_id", "experiment_id", "demo_id", "package_id"):
            if expected_scope:
                break
            val = target_doc.get(scalar)
            if isinstance(val, str) and val.strip():
                expected_scope[val.strip()] = {val.strip()}

    # 2. Expected delivery_obligations keys
    expected_obligations: dict[str, set[str]] = {}
    ob_sources = [
        target_doc.get("delivery_obligations") if isinstance(target_doc, Mapping) else None,
        gate_binding.get("delivery_obligations") if isinstance(gate_binding, Mapping) else None,
        effective_context.get("delivery_obligations") if isinstance(effective_context, Mapping) else None,
    ]
    for ob_list in ob_sources:
        if not isinstance(ob_list, list):
            continue
        for ob in ob_list:
            if not isinstance(ob, Mapping):
                continue
            oid = str(ob.get("obligation_id") or ob.get("id") or "").strip()
            st = str(ob.get("status") or "UNCONDITIONAL").strip().upper()
            if not oid or st in {"UNAUTHORIZED", "DEFERRED"}:
                continue
            expected_obligations.setdefault(oid, {oid})

    if not expected_obligations and isinstance(target_doc, Mapping) and target_kind in {"research", "refactor", "bug"}:
        for scalar in ("bug_id", "refactor_id", "experiment_id", "demo_id", "package_id"):
            val = target_doc.get(scalar)
            if isinstance(val, str) and val.strip():
                expected_obligations[val.strip()] = {val.strip()}
                break

    # 3. Expected acceptance_mapping keys
    expected_acceptance: dict[str, set[str]] = {}
    if target_kind == "contract" and isinstance(target_doc, Mapping):
        uat_cfg = target_doc.get("uat") if isinstance(target_doc.get("uat"), Mapping) else {}
        uat_not_applicable = str(uat_cfg.get("applicability") or "").strip().upper() == "NOT_APPLICABLE"
        if not uat_not_applicable and isinstance(uat_doc, Mapping):
            for sc in uat_doc.get("scenarios") or ():
                if isinstance(sc, Mapping):
                    uid = str(sc.get("uat_id") or "").strip()
                    if uid:
                        expected_acceptance[uid] = {uid}
        if not expected_acceptance:
            for sc in target_doc.get("success_criteria") or ():
                if isinstance(sc, Mapping):
                    sc_id = str(sc.get("sc_id") or "").strip()
                    if sc_id:
                        expected_acceptance[sc_id] = {sc_id}
        if not expected_acceptance:
            for req in target_doc.get("requirements") or ():
                if isinstance(req, Mapping):
                    rid = str(req.get("req_id") or "").strip()
                    if rid:
                        expected_acceptance[rid] = {rid}
    elif target_kind in {"research", "refactor", "bug"} and isinstance(target_doc, Mapping):
        if target_kind == "bug":
            for f in target_doc.get("findings") or ():
                if isinstance(f, Mapping):
                    fid = str(f.get("finding_id") or "").strip()
                    disp = str(f.get("disposition") or "FIX").strip().upper()
                    if fid and disp == "FIX":
                        expected_acceptance[fid] = {fid}
        elif target_kind == "refactor":
            for t in target_doc.get("targets") or ():
                if isinstance(t, Mapping):
                    tid = str(t.get("target_id") or t.get("id") or t.get("metric") or "").strip()
                    if tid:
                        expected_acceptance[tid] = {tid}
                elif isinstance(t, str) and t.strip():
                    expected_acceptance[t.strip()] = {t.strip()}
            if not expected_acceptance and target_doc.get("behavior_baseline") and target_doc.get("target_baseline"):
                expected_acceptance["behavior_baseline"] = {"behavior_baseline"}
                expected_acceptance["target_baseline"] = {"target_baseline"}
        elif target_kind == "research":
            exp_spec = target_doc.get("experiment_spec") if isinstance(target_doc.get("experiment_spec"), Mapping) else target_doc
            demo_spec = target_doc.get("demo_spec") if isinstance(target_doc.get("demo_spec"), Mapping) else target_doc
            if exp_spec.get("judgment_criteria"):
                expected_acceptance["judgment_criteria"] = {"judgment_criteria", "experiment_spec.judgment_criteria"}
            if demo_spec.get("pass_conditions"):
                expected_acceptance["pass_conditions"] = {"pass_conditions", "demo_spec.pass_conditions"}
            if not expected_acceptance and target_doc.get("sources"):
                expected_acceptance["sources"] = {"sources"}

    return expected_scope, expected_obligations, expected_acceptance


def _match_expected_keys(
    expected_map: Mapping[str, set[str]],
    *,
    scope_ref: str,
    rule_id: str,
    item_id: str,
    target_refs: list[str],
) -> set[str]:
    """Return canonical expected keys explicitly matched by structured fields of a QA coverage item."""
    if not expected_map:
        return set()
    candidates_cf: set[str] = set()
    for raw in (scope_ref, rule_id, item_id, *target_refs):
        if isinstance(raw, str) and raw.strip():
            s = raw.strip()
            candidates_cf.add(s.casefold())
            for tok in _QA_TOKEN_ID_RE.findall(s):
                candidates_cf.add(tok.casefold())
            # Strip common QA item prefixes like CHK-, COV-, scope-, obligation-, accept-
            for prefix in ("CHK-", "COV-", "scope-", "obligation-", "accept-"):
                if s.startswith(prefix) and len(s) > len(prefix):
                    candidates_cf.add(s[len(prefix):].casefold())
    matched: set[str] = set()
    for canon_key, tokens in expected_map.items():
        if any(t.casefold() in candidates_cf for t in tokens):
            matched.add(canon_key)
    return matched


def validate_qa_coverage(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
    run_id: str | None = None,
) -> dict[str, Any]:
    """Deterministic pre-gate independent QA coverage, freshness, and admission check.

    Enforces:
    - Layer 1/2 structural gaps can never be overridden by QA PASS.
    - Checklist design/record blocking, missing review, or empty evidence block admission.
    - New/revised drafts and specialist work packages cannot bypass coverage by omitting
      domain metadata or qa_coverage_report; historical read-only compatibility applies
      exclusively to already-frozen APPROVED contracts without domain metadata when
      explicitly invoked with allow_legacy_readonly=True and require_coverage_report=False.
    - Stale or omitted revision, digest, rules_version, or confirmed Gate 1 ID block admission.
    - Independent QA domain union catches entire domains omitted by Analyst.
    - Catalog-REQUIRED rules cannot be downgraded to OPTIONAL, deferred, or misattributed.
    - Required denominators for confirmed_scope, delivery_obligations, and acceptance_mapping
      are derived from confirmed gate, live artifacts, and UAT (not self-reported by QA),
      and PASS target_refs must resolve to real artifact IDs or existing project files.
    - Every required dimension must independently reach 100% with zero critical open items
      and zero unresolved conflicts (no global-average masking).
    """
    dc = _import_data_contracts()
    strict = _coerce_bool_strict(inputs.get("strict"), False)
    require_checklist = _coerce_bool_strict(inputs.get("require_checklist"), False)
    require_coverage_report = _coerce_bool_strict(inputs.get("require_coverage_report"), True)
    allow_legacy_readonly = _coerce_bool_strict(inputs.get("allow_legacy_readonly"), False)
    require_confirmed_gate = _coerce_bool_strict(inputs.get("require_confirmed_gate"), False)
    target_kind = str(inputs.get("target_kind") or "contract").strip().lower()
    contract_path = str(inputs.get("contract_path") or "").strip()
    uat_path = str(inputs.get("uat_path") or "").strip()
    package_path = str(inputs.get("package_path") or "").strip()
    author_evidence = (
        _coerce_str_list(inputs.get("author_evidence"), "author_evidence")
        if inputs.get("author_evidence") is not None
        else []
    )

    validate_contract_data = inputs.get("validate_contract_data") if isinstance(inputs.get("validate_contract_data"), dict) else {}
    confirmed_gate = inputs.get("confirmed_requirements_gate") if isinstance(inputs.get("confirmed_requirements_gate"), dict) else {}
    effective_context = inputs.get("effective_context") if isinstance(inputs.get("effective_context"), dict) else {}
    user_goal = str(inputs.get("user_goal") or "").strip()
    raw_clar_dec = inputs.get("clarification_decisions")
    clarification_decisions = raw_clar_dec if isinstance(raw_clar_dec, list) else []
    checklist_design = inputs.get("qa_checklist_design_result") if isinstance(inputs.get("qa_checklist_design_result"), dict) else {}
    qa_review = inputs.get("qa_review_result") if isinstance(inputs.get("qa_review_result"), dict) else {}
    checklist_record = inputs.get("qa_checklist_record_result") if isinstance(inputs.get("qa_checklist_record_result"), dict) else {}
    qa_review_evidence = _coerce_str_list(inputs.get("qa_review_evidence"), "qa_review_evidence") if inputs.get("qa_review_evidence") is not None else []
    qa_record_evidence = _coerce_str_list(inputs.get("qa_checklist_record_evidence"), "qa_checklist_record_evidence") if inputs.get("qa_checklist_record_evidence") is not None else []

    violations: list[dict[str, str]] = []
    try:
        catalog = dc.load_domain_rules_catalog(project_root)
    except Exception as exc:
        return _result(
            [_violation("DOMAIN_RULES_LOAD_ERROR", ".sdd/contracts/domain-rules.json", str(exc))],
            outcome="GAPS_FOUND",
            domain_coverage_status="FAILED",
        )
    current_rules_version = str(catalog["rules_version"])
    catalog_domains = {d["domain_id"]: d for d in catalog["domains"]}
    catalog_xdom = list(catalog["cross_domain_rules"])
    catalog_rule_to_domain: dict[str, tuple[str, dict[str, Any]]] = {}
    for d_id, d_def in catalog_domains.items():
        for r in d_def.get("rules") or ():
            if isinstance(r, dict) and isinstance(r.get("rule_id"), str):
                catalog_rule_to_domain[r["rule_id"]] = (d_id, r)
    catalog_xdom_by_id: dict[str, dict[str, Any]] = {
        xr["rule_id"]: xr for xr in catalog_xdom if isinstance(xr, dict) and isinstance(xr.get("rule_id"), str)
    }

    # 1. Layer 1/2 structural gaps cannot be overridden by QA PASS
    if validate_contract_data.get("outcome") == "GAPS_FOUND":
        prior_details = validate_contract_data.get("details") or validate_contract_data.get("violations") or []
        if isinstance(prior_details, list) and prior_details:
            violations.extend(prior_details)
        else:
            violations.append(
                _violation(
                    "STRUCTURAL_GAPS_PRESENT",
                    contract_path or "validate_contract_data",
                    "Deterministic Layer 1/2 contract validation reported GAPS_FOUND; QA PASS cannot override it.",
                    target_id=contract_path or target_kind,
                    missing="passing deterministic structural validation",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )

    # 2. QA checklist design, review, and record status gates
    if require_checklist:
        if checklist_design.get("outcome") != "CHECKLIST_READY":
            violations.append(
                _violation(
                    "QA_CHECKLIST_BLOCKED",
                    "qa_checklist_design_result.outcome",
                    f"QA checklist design must complete with CHECKLIST_READY before gate admission, got {checklist_design.get('outcome')!r}.",
                    target_id="qa-checklist-design",
                    missing="CHECKLIST_READY from sdd.checklist(DESIGN)",
                    repair_owner="sdd-qa (sdd.checklist)",
                )
            )
    review_outcome = qa_review.get("outcome")
    if review_outcome not in {"PASS", "ISSUES_FOUND"}:
        violations.append(
            _violation(
                "QA_REVIEW_NOT_PASSED",
                "qa_review_result.outcome",
                f"Independent QA review must settle with PASS or ISSUES_FOUND, got {review_outcome!r}.",
                target_id="qa-spec-review",
                missing="PASS or non-blocking ISSUES_FOUND from sdd.analyze(SPEC_REVIEW)",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )
    if require_checklist:
        if checklist_record.get("outcome") != "REVIEW_RECORDED":
            violations.append(
                _violation(
                    "QA_RECORD_BLOCKED",
                    "qa_checklist_record_result.outcome",
                    f"QA checklist review record must complete with REVIEW_RECORDED before gate admission, got {checklist_record.get('outcome')!r}.",
                    target_id="qa-checklist-record",
                    missing="REVIEW_RECORDED from sdd.checklist(RECORD_REVIEW)",
                    repair_owner="sdd-qa (sdd.checklist)",
                )
            )
    rec_out = checklist_record.get("review_outcome")
    if isinstance(rec_out, str) and rec_out.strip() and review_outcome and rec_out.strip() != review_outcome:
        violations.append(
            _violation(
                "QA_OUTCOME_MISMATCH",
                "qa_checklist_record_result.review_outcome",
                f"Checklist recorded review_outcome {rec_out!r} does not match QA review outcome {review_outcome!r}.",
                target_id="qa-checklist-record",
                missing=f"review_outcome matching {review_outcome!r}",
                repair_owner="sdd-qa (sdd.checklist)",
            )
        )

    # 3. Verify any supplied QA evidence files exist and are non-empty (reject 0-byte empty evidence)
    for label, ev_list in (("qa_review_evidence", qa_review_evidence), ("qa_checklist_record_evidence", qa_record_evidence)):
        for ev_rel in ev_list:
            try:
                norm_ev = validate_rel_path(ev_rel)
                raw_ev = checked_regular_file(project_root, norm_ev).read_bytes()
                if len(raw_ev.strip()) == 0:
                    violations.append(
                        _violation(
                            "EMPTY_QA_EVIDENCE",
                            norm_ev,
                            f"QA evidence file {norm_ev!r} is empty (0 non-whitespace bytes).",
                            target_id=norm_ev,
                            missing="non-empty QA evidence content",
                            repair_owner="sdd-qa (sdd.analyze / sdd.checklist)",
                        )
                    )
            except (OSError, ContractIOError) as exc:
                violations.append(
                    _violation(
                        "MISSING_QA_EVIDENCE",
                        f"{label}:{ev_rel}",
                        f"QA evidence file {ev_rel!r} is missing or invalid: {exc}",
                        target_id=ev_rel,
                        missing="existing non-empty QA evidence file",
                        repair_owner="sdd-qa (sdd.analyze / sdd.checklist)",
                    )
                )

    # 4. Inspect live target artifact (contract.json, governance proposal, or specialist work package) + uat.json
    is_pure_governance = (
        target_kind == "contract"
        and not contract_path
        and (
            str(effective_context.get("outcome") or "").strip().upper() == "ARCHITECTURE"
            or "ARCHITECTURE/GOVERNANCE" in (effective_context.get("requirement_types") or ())
        )
    )
    target_rel = contract_path if target_kind == "contract" else (package_path or contract_path)
    if not target_rel and author_evidence:
        for ev_cand in author_evidence:
            try:
                norm_c = validate_rel_path(ev_cand)
                checked_regular_file(project_root, norm_c)
                if is_pure_governance or target_kind in {"research", "refactor", "bug"}:
                    target_rel = norm_c
                    break
            except (OSError, ContractIOError):
                continue

    target_doc: dict[str, Any] | None = None
    live_digest: str | None = None
    live_revision: str | None = None
    if target_rel:
        try:
            norm_target = validate_rel_path(target_rel)
            tfile = checked_regular_file(project_root, norm_target)
            raw_t = tfile.read_bytes()
            live_digest = f"sha256:{hashlib.sha256(raw_t).hexdigest()}"
            if target_rel.lower().endswith(".json"):
                parsed_t = load_strict_json(tfile)
                if isinstance(parsed_t, dict):
                    target_doc = parsed_t
                    rev_val = parsed_t.get("revision") or parsed_t.get("product_version") or parsed_t.get("version")
                    if isinstance(rev_val, str) and rev_val.strip():
                        live_revision = rev_val.strip()
        except (OSError, ValueError, ContractIOError) as exc:
            violations.append(
                _violation(
                    "TARGET_ARTIFACT_READ_ERROR",
                    target_rel,
                    f"Cannot read target artifact {target_rel!r}: {exc}",
                    target_id=target_rel,
                    missing="readable target artifact",
                    repair_owner="sdd-analyst",
                )
            )
    elif require_coverage_report and not is_pure_governance:
        violations.append(
            _violation(
                "MISSING_TARGET_ARTIFACT",
                "contract_path" if target_kind == "contract" else "package_path",
                f"Missing target artifact path for {target_kind!r}; admission cannot proceed without a verifiable target artifact.",
                target_id=target_kind,
                missing="existing contract.json or specialist work-package artifact path",
                repair_owner="sdd-analyst",
            )
        )

    # Auto-load live uat.json when reviewing a Feature contract
    uat_rel = uat_path
    if not uat_rel and isinstance(target_doc, dict):
        uat_cfg = target_doc.get("uat")
        if isinstance(uat_cfg, dict) and str(uat_cfg.get("applicability") or "").upper() != "NOT_APPLICABLE":
            raw_up = uat_cfg.get("path")
            if isinstance(raw_up, str) and raw_up.strip():
                uat_rel = raw_up.strip()
    uat_doc: dict[str, Any] | None = None
    if uat_rel and uat_rel.lower().endswith(".json"):
        try:
            ufile = checked_regular_file(project_root, validate_rel_path(uat_rel))
            parsed_u = load_strict_json(ufile)
            if isinstance(parsed_u, dict):
                uat_doc = parsed_u
        except (OSError, ValueError, ContractIOError):
            uat_doc = None

    if target_doc is not None and target_kind in {"research", "refactor", "bug"}:
        _validate_specialist_package_essentials(target_kind, target_doc, target_rel, violations)

    # 5. Extract QA coverage report & resolve authoritative persisted Gate 1 ID + effective context snapshot
    report: dict[str, Any] = {}
    if isinstance(qa_review.get("qa_coverage_report"), dict):
        report = dict(qa_review["qa_coverage_report"])
    elif any(k in qa_review for k in ("independent_domains", "coverage_items")):
        report = dict(qa_review)

    authoritative_gate: dict[str, Any] = dict(confirmed_gate)
    gate_id = str(confirmed_gate.get("gate_id") or "").strip()
    if run_id and gate_id:
        persisted_gate = _load_run_gate_record(project_root, run_id, gate_id)
        if persisted_gate is None:
            violations.append(
                _violation(
                    "STALE_QA_REVIEW",
                    "confirmed_requirements_gate.gate_id",
                    f"Gate 1 ID {gate_id!r} does not match any persisted completed gate in run {run_id!r}.",
                    target_id=gate_id,
                    missing="persisted Gate 1 decision",
                    repair_owner="sdd-analyst",
                )
            )
        else:
            authoritative_gate = persisted_gate
            if isinstance(persisted_gate.get("gate_id"), str) and persisted_gate["gate_id"].strip():
                gate_id = persisted_gate["gate_id"].strip()

    if require_confirmed_gate and not gate_id:
        violations.append(
            _violation(
                "MISSING_CONFIRMED_GATE",
                "confirmed_requirements_gate.gate_id",
                "Stage 03 QA coverage admission requires a persisted Gate 1 confirm-requirements gate_id.",
                target_id="confirm-requirements",
                missing="confirmed_requirements_gate.gate_id",
                repair_owner="sdd-analyst",
            )
        )

    expected_rules_ver = (
        str(target_doc.get("domain_rules_version"))
        if isinstance(target_doc, dict) and isinstance(target_doc.get("domain_rules_version"), str)
        else current_rules_version
    )
    live_context_digest = _compute_effective_context_digest(
        effective_context,
        user_goal=user_goal,
        clarification_decisions=clarification_decisions,
    )

    for src_name, src_obj in (
        ("qa_review_result", qa_review),
        ("qa_coverage_report", report),
        ("qa_checklist_record_result", checklist_record),
    ):
        if not src_obj:
            continue
        cited_digest = (
            src_obj.get("target_digest")
            or src_obj.get("contract_digest")
            or src_obj.get("package_digest")
        )
        if isinstance(cited_digest, str) and cited_digest.strip() and live_digest:
            if cited_digest.strip() != live_digest:
                violations.append(
                    _violation(
                        "STALE_QA_REVIEW",
                        f"{src_name}.target_digest",
                        f"QA review digest {cited_digest!r} does not match live artifact digest {live_digest!r}; re-review affected items.",
                        target_id=target_rel or target_kind,
                        missing="fresh QA review bound to current artifact digest",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )
        cited_rev = src_obj.get("target_revision") or src_obj.get("contract_revision")
        if isinstance(cited_rev, str) and cited_rev.strip() and live_revision:
            if cited_rev.strip() != live_revision:
                violations.append(
                    _violation(
                        "STALE_QA_REVIEW",
                        f"{src_name}.target_revision",
                        f"QA review revision {cited_rev!r} does not match live revision {live_revision!r}.",
                        target_id=live_revision,
                        missing=f"fresh QA review for revision {live_revision!r}",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )
        cited_rules = src_obj.get("rules_version")
        if isinstance(cited_rules, str) and cited_rules.strip():
            if cited_rules.strip() != current_rules_version or cited_rules.strip() != expected_rules_ver:
                violations.append(
                    _violation(
                        "STALE_DOMAIN_RULES_VERSION",
                        f"{src_name}.rules_version",
                        f"QA review rules_version {cited_rules!r} does not match active domain rules {expected_rules_ver!r} (catalog {current_rules_version!r}).",
                        target_id=expected_rules_ver,
                        missing=f"QA review against domain rules version {current_rules_version!r}",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )
        cited_gate = src_obj.get("confirmed_gate_id")
        if isinstance(cited_gate, str) and cited_gate.strip() and gate_id:
            if cited_gate.strip() != gate_id:
                violations.append(
                    _violation(
                        "STALE_QA_REVIEW",
                        f"{src_name}.confirmed_gate_id",
                        f"QA review binds stale confirmed_gate_id {cited_gate!r}; current Gate 1 is {gate_id!r}.",
                        target_id=gate_id,
                        missing=f"fresh QA review bound to Gate 1 {gate_id!r}",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )
        cited_ctx_digest = src_obj.get("scope_snapshot_digest") or src_obj.get("context_digest")
        if isinstance(cited_ctx_digest, str) and cited_ctx_digest.strip() and live_context_digest:
            if cited_ctx_digest.strip() != live_context_digest:
                violations.append(
                    _violation(
                        "STALE_QA_REVIEW",
                        f"{src_name}.scope_snapshot_digest",
                        f"QA review scope_snapshot_digest {cited_ctx_digest!r} does not match latest effective context snapshot {live_context_digest!r}.",
                        target_id=live_context_digest,
                        missing="fresh QA review bound to latest effective scope/context snapshot",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )

    # 6. Historical read-only boundary vs mandatory coverage enforcement (NO legacy bypass for new drafts or specialist packages!)
    gate_binding = authoritative_gate.get("binding") if isinstance(authoritative_gate.get("binding"), dict) else {}
    target_has_domain_fields = isinstance(target_doc, dict) and any(
        k in target_doc for k in ("domain_rules_version", "domain_assessments", "cross_domain_conditions", "scope_items")
    )
    is_frozen_historical_legacy = (
        target_kind == "contract"
        and isinstance(target_doc, dict)
        and str(target_doc.get("lifecycle_state") or "").strip().upper() == "APPROVED"
        and not target_has_domain_fields
    )

    if allow_legacy_readonly and not require_coverage_report and is_frozen_historical_legacy and not report:
        if violations:
            return _result(
                violations if strict else [],
                outcome="GAPS_FOUND",
                details=violations,
                domain_coverage_status="FAILED",
                rules_version=current_rules_version,
                target_digest=live_digest or "",
            )
        return _result(
            [],
            outcome="VALID_LEGACY_UNVERIFIED",
            domain_coverage_status="UNVERIFIED_LEGACY",
            legacy_unverified=True,
            rules_version=current_rules_version,
            target_digest=live_digest or "",
            summary="Frozen pre-domain-rules historical artifact validated read-only without domain coverage evidence (never marked passed on new domain coverage checks).",
        )

    # 7. Full strict independent QA coverage verification
    if not report:
        violations.append(
            _violation(
                "MISSING_DOMAIN_COVERAGE_EVIDENCE",
                "qa_review_result.qa_coverage_report",
                "Missing independent QA coverage report; new/revised drafts and specialist work packages cannot pass admission without independent coverage evidence.",
                target_id=target_rel or target_kind,
                missing="qa_coverage_report with independent_domains, coverage_items, rules_version, target_digest, target_revision, and confirmed_gate_id",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )
        return _result(
            violations if strict else [],
            outcome="GAPS_FOUND",
            details=violations,
            domain_coverage_status="UNVERIFIED_LEGACY" if is_frozen_historical_legacy else "FAILED",
            legacy_unverified=is_frozen_historical_legacy,
            rules_version=current_rules_version,
            target_digest=live_digest or "",
        )

    if not qa_review_evidence and inputs.get("qa_review_evidence") is not None:
        violations.append(
            _violation(
                "EMPTY_QA_EVIDENCE",
                "qa_review_evidence",
                "Independent QA review must supply non-empty evidence artifact(s).",
                target_id="qa-spec-review",
                missing="non-empty QA evidence path",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )

    # Require ALL applicable freshness bindings inside strict coverage report (digest, revision, rules_version, Gate 1 ID)
    report_digest = (
        report.get("target_digest")
        or report.get("contract_digest")
        or report.get("package_digest")
        or qa_review.get("target_digest")
    )
    if live_digest and not (isinstance(report_digest, str) and report_digest.strip()):
        violations.append(
            _violation(
                "MISSING_QA_DIGEST_BINDING",
                "qa_coverage_report.target_digest",
                "QA coverage report must bind live target_digest of the reviewed artifact.",
                target_id=target_rel,
                missing=f"target_digest={live_digest}",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )
    report_rev = (
        report.get("target_revision")
        or report.get("contract_revision")
        or qa_review.get("target_revision")
        or qa_review.get("contract_revision")
    )
    if live_revision and not (isinstance(report_rev, str) and report_rev.strip()):
        violations.append(
            _violation(
                "MISSING_QA_REVISION_BINDING",
                "qa_coverage_report.target_revision",
                f"QA coverage report must bind live target_revision ({live_revision!r}) of the reviewed artifact.",
                target_id=live_revision,
                missing=f"target_revision={live_revision}",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )
    report_rules_ver = report.get("rules_version") or qa_review.get("rules_version")
    if not (isinstance(report_rules_ver, str) and report_rules_ver.strip()):
        violations.append(
            _violation(
                "MISSING_DOMAIN_RULES_VERSION",
                "qa_coverage_report.rules_version",
                "QA coverage report must bind rules_version from contracts/domain-rules.json.",
                target_id=current_rules_version,
                missing=f"rules_version={current_rules_version}",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )
    report_gate = report.get("confirmed_gate_id") or qa_review.get("confirmed_gate_id")
    if gate_id and not (isinstance(report_gate, str) and report_gate.strip()):
        violations.append(
            _violation(
                "MISSING_QA_GATE_BINDING",
                "qa_coverage_report.confirmed_gate_id",
                f"QA coverage report must bind active confirmed_gate_id ({gate_id!r}); omitted Gate 1 bindings cannot pass.",
                target_id=gate_id,
                missing=f"confirmed_gate_id={gate_id}",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )
    report_ctx_digest = (
        report.get("scope_snapshot_digest")
        or report.get("context_digest")
        or qa_review.get("scope_snapshot_digest")
        or qa_review.get("context_digest")
    )
    if not gate_id and live_context_digest and not (isinstance(report_ctx_digest, str) and report_ctx_digest.strip()):
        violations.append(
            _violation(
                "MISSING_QA_CONTEXT_BINDING",
                "qa_coverage_report.scope_snapshot_digest",
                f"QA coverage report must bind latest scope_snapshot_digest ({live_context_digest!r}) when no Gate 1 applies.",
                target_id=live_context_digest,
                missing=f"scope_snapshot_digest={live_context_digest}",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )

    # Author applicable domains vs Independent QA applicable domains
    author_applicable: set[str] = set()
    author_declared_any_domains = False
    if isinstance(target_doc, dict) and isinstance(target_doc.get("domain_assessments"), list):
        author_declared_any_domains = True
        for da in target_doc["domain_assessments"]:
            if isinstance(da, dict) and da.get("applicability") == "APPLICABLE" and isinstance(da.get("domain_id"), str):
                author_applicable.add(da["domain_id"])
    for dom_src in (gate_binding, effective_context):
        if isinstance(dom_src.get("matched_domains"), list):
            for entry in dom_src["matched_domains"]:
                if isinstance(entry, str) and entry.strip():
                    author_applicable.add(entry.strip())
                elif isinstance(entry, dict) and entry.get("applicability", "APPLICABLE") == "APPLICABLE":
                    did = entry.get("domain_id")
                    if isinstance(did, str) and did.strip():
                        author_applicable.add(did.strip())

    qa_applicable: set[str] = set()
    raw_indep = report.get("independent_domains")
    if not isinstance(raw_indep, list):
        violations.append(
            _violation(
                "MISSING_INDEPENDENT_DOMAINS",
                "qa_coverage_report.independent_domains",
                "QA coverage report must declare independent_domains identified independently from user intent and evidence.",
                target_id="independent_domains",
                missing="independent_domains list",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )
    else:
        for entry in raw_indep:
            if isinstance(entry, str) and entry.strip():
                qa_applicable.add(entry.strip())
            elif isinstance(entry, dict):
                did = entry.get("domain_id")
                if isinstance(did, str) and did.strip() and entry.get("applicability", "APPLICABLE") == "APPLICABLE":
                    qa_applicable.add(did.strip())

    # Catch entire domains omitted by Analyst!
    omitted_domains = sorted(qa_applicable - author_applicable) if (author_declared_any_domains or target_kind == "contract") else []
    for dom_id in omitted_domains:
        violations.append(
            _violation(
                "OMITTED_DOMAIN_DETECTED",
                "domain_assessments",
                f"Independent QA identified applicable domain {dom_id!r} that was omitted by Analyst.",
                target_id=dom_id,
                missing=f"domain assessment, rules, and deliverables for omitted domain {dom_id}",
                repair_owner="sdd-analyst (sdd.specify)",
            )
        )

    union_domains = author_applicable | qa_applicable

    # Build authoritative resolvable target_refs and derived artifact/gate denominators
    valid_target_refs = _collect_valid_target_refs(
        target_kind,
        target_rel,
        target_doc,
        uat_rel,
        uat_doc,
        gate_binding,
        effective_context,
        author_evidence,
    )
    expected_scope, expected_obligations, expected_acceptance = _collect_expected_coverage_targets(
        target_kind,
        target_doc,
        uat_doc,
        gate_binding,
        effective_context,
    )

    def _ref_resolves(ref: str) -> bool:
        if ref in valid_target_refs:
            return True
        try:
            checked_regular_file(project_root, validate_rel_path(ref))
            return True
        except (OSError, ContractIOError):
            return False

    # Parse and validate QA coverage_items (catalog-first severity, attribution, resolvable target_refs, shared-ID dedup)
    raw_items = report.get("coverage_items")
    if not isinstance(raw_items, list):
        violations.append(
            _violation(
                "MISSING_COVERAGE_ITEMS",
                "qa_coverage_report.coverage_items",
                "QA coverage report must include coverage_items.",
                target_id="coverage_items",
                missing="coverage_items list",
                repair_owner="sdd-qa (sdd.analyze)",
            )
        )
        raw_items = []

    dim_totals: dict[str, set[str]] = {
        "confirmed_scope": set(),
        "delivery_obligations": set(),
        "cross_domain": set(),
        "acceptance_mapping": set(),
    }
    dim_passed: dict[str, set[str]] = {k: set() for k in dim_totals}
    dim_failed: dict[str, set[str]] = {k: set() for k in dim_totals}
    dom_totals: dict[str, set[str]] = {d: set() for d in sorted(union_domains)}
    dom_passed: dict[str, set[str]] = {d: set() for d in sorted(union_domains)}
    dom_failed: dict[str, set[str]] = {d: set() for d in sorted(union_domains)}

    valid_domain_rule_ids: dict[str, set[str]] = {d: set() for d in union_domains}
    failed_domain_rule_ids: dict[str, set[str]] = {d: set() for d in union_domains}
    valid_xdom_rule_ids: set[str] = set()
    failed_xdom_rule_ids: set[str] = set()
    covered_scope_keys: set[str] = set()
    covered_obligation_keys: set[str] = set()
    covered_acceptance_keys: set[str] = set()

    optional_gaps: list[dict[str, Any]] = []
    deferred_items: list[dict[str, Any]] = []
    unauthorized_obligations: list[dict[str, Any]] = []
    conditional_obligations: list[dict[str, Any]] = []

    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("item_id") or item.get("rule_id") or f"item-{idx}")
        rule_id = str(item.get("rule_id") or "").strip()
        scope_ref = str(item.get("scope_ref") or "").strip()
        dim = str(item.get("dimension") or "domain").strip()
        reported_severity = str(item.get("severity") or "REQUIRED").strip().upper()
        app = str(item.get("applicability") or "APPLICABLE").strip().upper()
        conclusion = str(item.get("conclusion") or "").strip().upper()
        trefs = [str(r).strip() for r in item.get("target_refs") if isinstance(r, str) and r.strip()] if isinstance(item.get("target_refs"), list) else []
        basis = str(item.get("basis") or "").strip()
        na_reason = str(item.get("not_applicable_reason") or basis).strip()
        qa_approved_ex = bool(item.get("qa_approved_exemption", False))

        item_domains: list[str] = []
        if isinstance(item.get("domain_ids"), list):
            item_domains.extend(str(d).strip() for d in item["domain_ids"] if isinstance(d, str) and d.strip())
        if isinstance(item.get("domain_id"), str) and item["domain_id"].strip():
            if item["domain_id"].strip() not in item_domains:
                item_domains.append(item["domain_id"].strip())

        # Resolve authoritative catalog severity and domain/dimension attribution BEFORE any optional/deferred skip!
        cat_dom_entry = catalog_rule_to_domain.get(rule_id) if rule_id else None
        cat_xdom_entry = catalog_xdom_by_id.get(rule_id) if rule_id else None
        is_req_dom_rule = bool(
            cat_dom_entry and cat_dom_entry[1].get("severity") == "REQUIRED" and cat_dom_entry[0] in union_domains
        )
        is_req_xdom_rule = bool(
            cat_xdom_entry
            and cat_xdom_entry.get("severity") == "REQUIRED"
            and set(cat_xdom_entry.get("domain_ids") or ()).issubset(union_domains)
        )
        is_catalog_required = is_req_dom_rule or is_req_xdom_rule
        severity = "REQUIRED" if is_catalog_required else reported_severity
        severity_downgraded = is_catalog_required and reported_severity != "REQUIRED"
        if severity_downgraded:
            violations.append(
                _violation(
                    "SEVERITY_DOWNGRADE_REJECTED",
                    f"qa_coverage_report.coverage_items[{idx}].severity",
                    f"Catalog-REQUIRED rule {rule_id!r} cannot be downgraded to severity {reported_severity!r}.",
                    target_id=rule_id,
                    missing="severity='REQUIRED' matching domain-rules catalog",
                    repair_owner="sdd-qa (sdd.analyze)",
                )
            )

        attribution_ok = True
        if cat_dom_entry:
            owner_domain = cat_dom_entry[0]
            if owner_domain not in item_domains:
                attribution_ok = False
                violations.append(
                    _violation(
                        "WRONG_DOMAIN_ATTRIBUTION",
                        f"qa_coverage_report.coverage_items[{idx}].domain_ids",
                        f"Catalog rule {rule_id!r} belongs to domain {owner_domain!r}, but coverage item attributed {item_domains!r}.",
                        target_id=rule_id,
                        missing=f"domain_ids including {owner_domain!r}",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )
                dom_totals.setdefault(owner_domain, set()).add(rule_id)
                dom_failed.setdefault(owner_domain, set()).add(rule_id)
                failed_domain_rule_ids.setdefault(owner_domain, set()).add(rule_id)
        if cat_xdom_entry:
            expected_xdoms = set(cat_xdom_entry.get("domain_ids") or ())
            if dim != "cross_domain" or (item_domains and not expected_xdoms.issubset(set(item_domains))):
                attribution_ok = False
                violations.append(
                    _violation(
                        "WRONG_DIMENSION_ATTRIBUTION",
                        f"qa_coverage_report.coverage_items[{idx}].dimension",
                        f"Cross-domain catalog rule {rule_id!r} must be evaluated in dimension='cross_domain' for {sorted(expected_xdoms)}, got dimension={dim!r}, domains={item_domains!r}.",
                        target_id=rule_id,
                        missing=f"dimension='cross_domain' covering {sorted(expected_xdoms)}",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )
                dim_totals["cross_domain"].add(rule_id)
                dim_failed["cross_domain"].add(rule_id)
                failed_xdom_rule_ids.add(rule_id)

        # Non-catalog deferred / unauthorized / conditional / optional items
        if conclusion in {"DEFERRED", "UNAUTHORIZED", "CONDITIONAL_PENDING"} and not is_catalog_required:
            if conclusion == "DEFERRED":
                deferred_items.append({"item_id": item_id, "rule_id": rule_id, "scope_ref": item.get("scope_ref"), "basis": basis})
            elif conclusion == "UNAUTHORIZED":
                unauthorized_obligations.append({"item_id": item_id, "rule_id": rule_id, "scope_ref": item.get("scope_ref"), "basis": basis})
            else:
                conditional_obligations.append({"item_id": item_id, "rule_id": rule_id, "scope_ref": item.get("scope_ref"), "basis": basis})
            continue

        if severity == "OPTIONAL":
            if conclusion != "PASS":
                optional_gaps.append({"item_id": item_id, "rule_id": rule_id, "dimension": dim, "conclusion": conclusion, "basis": basis})
            continue

        # Handle NOT_APPLICABLE exemption: excluded from denominator ONLY when reasoned, QA-approved, properly attributed, and not downgraded
        if app == "NOT_APPLICABLE":
            if qa_approved_ex and na_reason and not _PLACEHOLDER_REASON_RE.fullmatch(na_reason) and attribution_ok and not severity_downgraded:
                if is_req_dom_rule and cat_dom_entry:
                    valid_domain_rule_ids.setdefault(cat_dom_entry[0], set()).add(rule_id)
                if is_req_xdom_rule:
                    valid_xdom_rule_ids.add(rule_id)
                if dim == "confirmed_scope":
                    covered_scope_keys.update(_match_expected_keys(expected_scope, scope_ref=scope_ref, rule_id=rule_id, item_id=item_id, target_refs=trefs))
                elif dim == "delivery_obligations":
                    covered_obligation_keys.update(_match_expected_keys(expected_obligations, scope_ref=scope_ref, rule_id=rule_id, item_id=item_id, target_refs=trefs))
                elif dim == "acceptance_mapping":
                    covered_acceptance_keys.update(_match_expected_keys(expected_acceptance, scope_ref=scope_ref, rule_id=rule_id, item_id=item_id, target_refs=trefs))
                continue
            if not (qa_approved_ex and na_reason and not _PLACEHOLDER_REASON_RE.fullmatch(na_reason)):
                violations.append(
                    _violation(
                        "UNVERIFIED_EXEMPTION",
                        f"qa_coverage_report.coverage_items[{idx}]",
                        f"Coverage item {item_id!r} marked NOT_APPLICABLE without concrete basis and QA approval (qa_approved_exemption=true).",
                        target_id=rule_id or item_id,
                        missing="concrete not_applicable_reason and qa_approved_exemption=true",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )
            item_passed = False
        elif conclusion == "DISPUTED":
            violations.append(
                _violation(
                    "DISPUTED_COVERAGE_ITEM",
                    f"qa_coverage_report.coverage_items[{idx}]",
                    f"Coverage item {item_id!r} remains DISPUTED and cannot be dropped from denominator.",
                    target_id=rule_id or item_id,
                    missing="resolution of disputed coverage item",
                    repair_owner="sdd-analyst (sdd.clarify)",
                )
            )
            item_passed = False
        elif conclusion == "PASS":
            if not trefs or not basis:
                violations.append(
                    _violation(
                        "EMPTY_COVERAGE_EVIDENCE",
                        f"qa_coverage_report.coverage_items[{idx}]",
                        f"Coverage item {item_id!r} claimed PASS without concrete target_refs and basis.",
                        target_id=rule_id or item_id,
                        missing="non-empty target_refs and judgment basis",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )
                item_passed = False
            else:
                unresolved = [r for r in trefs if not _ref_resolves(r)]
                if unresolved:
                    violations.append(
                        _violation(
                            "UNRESOLVED_COVERAGE_TARGET_REF",
                            f"qa_coverage_report.coverage_items[{idx}].target_refs",
                            f"Coverage item {item_id!r} claimed PASS with unresolved target_refs: {unresolved}.",
                            target_id=unresolved[0],
                            missing=f"valid contract/UAT/prototype/package target reference(s) for {unresolved}",
                            repair_owner="sdd-qa (sdd.analyze)",
                        )
                    )
                    item_passed = False
                else:
                    item_passed = attribution_ok and not severity_downgraded
        else:
            violations.append(
                _violation(
                    "COVERAGE_GAP",
                    f"qa_coverage_report.coverage_items[{idx}]",
                    f"Required coverage item {item_id!r} ({rule_id or dim}) did not pass: conclusion={conclusion!r} ({basis or 'missing coverage'}).",
                    target_id=rule_id or item_id,
                    missing=basis or f"coverage for {rule_id or item_id}",
                    repair_owner="sdd-analyst (sdd.specify)",
                )
            )
            item_passed = False

        # Register into appropriate dimension(s) (deduplicated by item_id; failed never overwritten by pass)
        if dim in dim_totals:
            dim_totals[dim].add(item_id)
            if item_passed:
                dim_passed[dim].add(item_id)
            else:
                dim_failed[dim].add(item_id)
        if dim == "domain" or item_domains:
            target_dom_list = item_domains if item_domains else ([cat_dom_entry[0]] if cat_dom_entry else [])
            for d_id in target_dom_list:
                dom_totals.setdefault(d_id, set()).add(item_id)
                if item_passed:
                    dom_passed.setdefault(d_id, set()).add(item_id)
                else:
                    dom_failed.setdefault(d_id, set()).add(item_id)

        if item_passed:
            if is_req_dom_rule and cat_dom_entry:
                valid_domain_rule_ids.setdefault(cat_dom_entry[0], set()).add(rule_id)
            if is_req_xdom_rule:
                valid_xdom_rule_ids.add(rule_id)
            if dim == "confirmed_scope":
                covered_scope_keys.update(_match_expected_keys(expected_scope, scope_ref=scope_ref, rule_id=rule_id, item_id=item_id, target_refs=trefs))
            elif dim == "delivery_obligations":
                covered_obligation_keys.update(_match_expected_keys(expected_obligations, scope_ref=scope_ref, rule_id=rule_id, item_id=item_id, target_refs=trefs))
            elif dim == "acceptance_mapping":
                covered_acceptance_keys.update(_match_expected_keys(expected_acceptance, scope_ref=scope_ref, rule_id=rule_id, item_id=item_id, target_refs=trefs))
        else:
            if is_req_dom_rule and cat_dom_entry:
                failed_domain_rule_ids.setdefault(cat_dom_entry[0], set()).add(rule_id)
            if is_req_xdom_rule:
                failed_xdom_rule_ids.add(rule_id)

    # Enforce that every REQUIRED rule from catalog for every union domain (and cross-domain pairs) was validly evaluated!
    for d_id in sorted(union_domains):
        dom_def = catalog_domains.get(d_id)
        if not dom_def:
            continue
        for rule in dom_def.get("rules") or ():
            if rule.get("severity") != "REQUIRED":
                continue
            rid = rule["rule_id"]
            if rid not in valid_domain_rule_ids.get(d_id, set()) and rid not in failed_domain_rule_ids.get(d_id, set()):
                dom_totals.setdefault(d_id, set()).add(rid)
                dom_failed.setdefault(d_id, set()).add(rid)
                violations.append(
                    _violation(
                        "MISSING_DOMAIN_RULE_CHECK",
                        f"qa_coverage_report.domains.{d_id}",
                        f"Required catalog rule {rid!r} ({rule['title']}) for applicable domain {d_id!r} was not validly evaluated by QA.",
                        target_id=rid,
                        missing=f"QA evaluation of {rid}: {rule['title']}",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )

    for xr in catalog_xdom:
        if xr.get("severity") != "REQUIRED":
            continue
        xr_doms = set(xr.get("domain_ids") or ())
        if xr_doms and xr_doms.issubset(union_domains):
            xrid = xr["rule_id"]
            if xrid not in valid_xdom_rule_ids and xrid not in failed_xdom_rule_ids:
                dim_totals["cross_domain"].add(xrid)
                dim_failed["cross_domain"].add(xrid)
                violations.append(
                    _violation(
                        "MISSING_CROSS_DOMAIN_RULE_CHECK",
                        f"qa_coverage_report.cross_domain.{xrid}",
                        f"Required cross-domain rule {xrid!r} ({xr['title']}) for {sorted(xr_doms)} was not validly evaluated by QA.",
                        target_id=xrid,
                        missing=f"QA evaluation of {xrid}: {xr['title']}",
                        repair_owner="sdd-qa (sdd.analyze)",
                    )
                )

    # Enforce artifact- & gate-derived denominators for confirmed_scope, delivery_obligations, acceptance_mapping!
    for skey in sorted(expected_scope):
        if skey not in covered_scope_keys:
            missing_id = f"MISSING_SCOPE:{skey}"
            dim_totals["confirmed_scope"].add(missing_id)
            dim_failed["confirmed_scope"].add(missing_id)
            violations.append(
                _violation(
                    "MISSING_SCOPE_COVERAGE_CHECK",
                    "qa_coverage_report.confirmed_scope",
                    f"Confirmed scope item {skey!r} is missing a passing QA coverage check in dimension='confirmed_scope'.",
                    target_id=skey,
                    missing=f"QA coverage item in confirmed_scope for {skey!r}",
                    repair_owner="sdd-qa (sdd.analyze)",
                )
            )
    for okey in sorted(expected_obligations):
        if okey not in covered_obligation_keys:
            missing_id = f"MISSING_OBLIGATION:{okey}"
            dim_totals["delivery_obligations"].add(missing_id)
            dim_failed["delivery_obligations"].add(missing_id)
            violations.append(
                _violation(
                    "MISSING_OBLIGATION_COVERAGE_CHECK",
                    "qa_coverage_report.delivery_obligations",
                    f"Active delivery obligation {okey!r} is missing a passing QA coverage check in dimension='delivery_obligations'.",
                    target_id=okey,
                    missing=f"QA coverage item in delivery_obligations for {okey!r}",
                    repair_owner="sdd-qa (sdd.analyze)",
                )
            )
    for akey in sorted(expected_acceptance):
        if akey not in covered_acceptance_keys:
            missing_id = f"MISSING_ACCEPTANCE:{akey}"
            dim_totals["acceptance_mapping"].add(missing_id)
            dim_failed["acceptance_mapping"].add(missing_id)
            violations.append(
                _violation(
                    "MISSING_ACCEPTANCE_COVERAGE_CHECK",
                    "qa_coverage_report.acceptance_mapping",
                    f"Applicable acceptance target {akey!r} is missing a passing QA coverage check in dimension='acceptance_mapping'.",
                    target_id=akey,
                    missing=f"QA coverage item in acceptance_mapping for {akey!r}",
                    repair_owner="sdd-qa (sdd.analyze)",
                )
            )

    # Check unresolved critical items / conflicts reported in QA coverage report
    crit_open = report.get("critical_open_count")
    if isinstance(crit_open, int) and crit_open > 0:
        violations.append(
            _violation(
                "UNRESOLVED_CRITICAL_DECISION",
                "qa_coverage_report.critical_open_count",
                f"QA coverage report still has {crit_open} unresolved critical open item(s).",
                target_id="critical_open_count",
                missing="zero unresolved critical open items",
                repair_owner="sdd-analyst (sdd.clarify)",
            )
        )
    unresolved_conflicts = report.get("unresolved_conflicts")
    if isinstance(unresolved_conflicts, list) and unresolved_conflicts:
        violations.append(
            _violation(
                "UNRESOLVED_DOMAIN_CONFLICT",
                "qa_coverage_report.unresolved_conflicts",
                f"QA coverage report lists unresolved cross-domain conflict(s): {unresolved_conflicts}.",
                target_id="unresolved_conflicts",
                missing="resolution of cross-domain conflicts",
                repair_owner="sdd-analyst (sdd.clarify)",
            )
        )

    # Build per-dimension coverage summary (zero global-average masking!)
    coverage_summary: dict[str, Any] = {
        dim: _format_coverage_metric(len(dim_passed[dim] - dim_failed[dim]), len(dim_totals[dim]))
        for dim in ("confirmed_scope", "delivery_obligations", "cross_domain", "acceptance_mapping")
    }
    coverage_summary["domains"] = {
        d_id: _format_coverage_metric(
            len(dom_passed.get(d_id, set()) - dom_failed.get(d_id, set())),
            len(dom_totals.get(d_id, set())),
        )
        for d_id in sorted(dom_totals)
    }

    # Check 100% required coverage in EVERY dimension independently
    all_100 = True
    for dim in ("confirmed_scope", "delivery_obligations", "cross_domain", "acceptance_mapping"):
        if coverage_summary[dim]["status"] == "FAIL":
            all_100 = False
    for d_id, m in coverage_summary["domains"].items():
        if m["status"] == "FAIL":
            all_100 = False

    if violations or not all_100:
        return _result(
            violations if strict else [],
            outcome="GAPS_FOUND",
            details=violations,
            domain_coverage_status="FAILED",
            rules_version=current_rules_version,
            target_digest=live_digest or "",
            omitted_domains=omitted_domains,
            coverage_summary=coverage_summary,
            optional_gaps=optional_gaps,
            deferred_items=deferred_items,
            unauthorized_obligations=unauthorized_obligations,
            conditional_obligations=conditional_obligations,
        )

    return _result(
        [],
        outcome="VALID",
        domain_coverage_status="VERIFIED",
        rules_version=current_rules_version,
        target_digest=live_digest or "",
        omitted_domains=[],
        coverage_summary=coverage_summary,
        optional_gaps=optional_gaps,
        deferred_items=deferred_items,
        unauthorized_obligations=unauthorized_obligations,
        conditional_obligations=conditional_obligations,
    )


_CLEANUP_PROTECTED_PREFIXES = (
    ".sdd/contracts/",
    ".sdd/workflows/runs/",
)


def _is_cleanup_protected(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("./")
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
    dirty: list[str] = []
    raw_entries = iter(status.stdout.decode("utf-8", errors="replace").split("\0"))
    for entry in raw_entries:
        if len(entry) < 4:
            continue
        code = entry[:2]
        rel_path = entry[3:]
        if code[0] in "RC" or code[1] in "RC":
            next(raw_entries, "")
        # Ignore only untracked workflow-engine runtime checkpoints created by this run.
        if code == "??" and rel_path.startswith(".sdd/workflows/runs/"):
            continue
        dirty.append(rel_path.replace("\\", "/"))
    return True, sorted(set(dirty)), ""


def cleanup_plan_check(
    project_root: Path,
    *,
    inputs: Mapping[str, Any],
) -> dict[str, Any]:
    """Deterministic read-only check for Cleanup pre_apply drift and post_apply scope."""
    import subprocess

    phase = str(inputs.get("phase") or "pre_apply").strip().lower()
    if phase not in {"pre_apply", "post_apply"}:
        return _result(
            [_violation("INVALID_CLEANUP_PHASE", "phase", f"Unknown cleanup check phase {phase!r}.")],
            outcome="PLAN_DRIFTED",
            reason=f"Unknown cleanup check phase {phase!r}.",
        )

    expected_commit = str(inputs.get("expected_base_commit") or "").strip()
    if not expected_commit:
        return _result(
            [],
            outcome="PLAN_DRIFTED",
            reason="Missing expected_base_commit from Cleanup PLAN.",
        )

    planned_list = [
        validate_rel_path(p)
        for p in _coerce_str_list(inputs.get("planned_paths"), "planned_paths")
    ]
    protected_in_plan = sorted(p for p in planned_list if _is_cleanup_protected(p))
    if protected_in_plan:
        return _result(
            [
                _violation(
                    "CLEANUP_PROTECTED_PATH",
                    p,
                    f"Cleanup plan cannot target protected path {p!r}.",
                )
                for p in protected_in_plan
            ],
            outcome="PLAN_DRIFTED",
            expected_base_commit=expected_commit,
            protected_paths=protected_in_plan,
            reason=f"Cleanup plan targets protected path(s): {', '.join(protected_in_plan)}.",
        )

    try:
        head = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "--verify", "--quiet", "HEAD"],
            capture_output=True,
            check=False,
        )
        if head.returncode != 0:
            return _result([], outcome="PLAN_DRIFTED", reason="Repository lacks a committed HEAD.")
        current_commit = head.stdout.decode("ascii", errors="replace").strip()
        if current_commit != expected_commit:
            return _result(
                [],
                outcome="PLAN_DRIFTED",
                expected_base_commit=expected_commit,
                current_base_commit=current_commit,
                reason=f"HEAD moved from {expected_commit} to {current_commit}; confirmation invalidated.",
            )
        ok, dirty, err_msg = _git_status_paths(project_root)
        if not ok:
            return _result(
                [],
                outcome="PLAN_DRIFTED",
                expected_base_commit=expected_commit,
                current_base_commit=current_commit,
                reason=err_msg,
            )
        if phase == "pre_apply":
            if dirty:
                return _result(
                    [],
                    outcome="PLAN_DRIFTED",
                    expected_base_commit=expected_commit,
                    current_base_commit=current_commit,
                    dirty=dirty,
                    reason="Git working tree is no longer clean; re-run Cleanup PLAN.",
                )
            return _result(
                [],
                outcome="PLAN_VALID",
                expected_base_commit=expected_commit,
                current_base_commit=expected_commit,
                planned_paths=planned_list,
            )

        # post_apply: verify every modified/deleted path is inside the confirmed planned_paths
        if not planned_list:
            return _result(
                [_violation("MISSING_PLANNED_PATHS", "planned_paths", "Cleanup post_apply requires non-empty planned_paths.")],
                outcome="SCOPE_VIOLATION",
                expected_base_commit=expected_commit,
                current_base_commit=current_commit,
                unexpected_paths=dirty,
                reason="Missing planned_paths for post-apply Cleanup verification.",
            )
        planned_set = set(planned_list)
        unexpected = sorted(p for p in dirty if p not in planned_set or _is_cleanup_protected(p))
        if unexpected:
            return _result(
                [
                    _violation(
                        "CLEANUP_SCOPE_VIOLATION",
                        p,
                        f"Modified/deleted path {p!r} is outside the approved Cleanup plan or protected.",
                    )
                    for p in unexpected
                ],
                outcome="SCOPE_VIOLATION",
                expected_base_commit=expected_commit,
                current_base_commit=current_commit,
                planned_paths=planned_list,
                unexpected_paths=unexpected,
                reason=f"Cleanup modified out-of-plan path(s): {', '.join(unexpected)}.",
            )
        return _result(
            [],
            outcome="CLEAN_SCOPE_VERIFIED",
            expected_base_commit=expected_commit,
            current_base_commit=current_commit,
            planned_paths=planned_list,
            touched_paths=dirty,
        )
    except OSError as exc:
        return _result([], outcome="PLAN_DRIFTED", reason=f"Git check failed: {exc}")


def _emit_json(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--project-root", help="Explicit project root directory")
        sub.add_argument("--json", action="store_true", required=True, help="Emit single-line JSON output")

    p_contract = subparsers.add_parser("validate-contract", help="Validate requirement contract (v2.0) and single UAT expectation JSON.")
    add_common(p_contract)
    p_contract.add_argument("--contract", required=True, help="Requirement contract JSON path (contract.json)")
    p_contract.add_argument("--uat", help="Optional UAT expectation JSON path (uat.json)")
    p_contract.add_argument("--previous", help="Optional prior revision JSON path")
    p_contract.add_argument("--no-verify-digests", action="store_true", help="Skip live disk digest checks")

    p_auth = subparsers.add_parser("verify-authorization", help="Verify human decision authority, scope, and content digests.")
    add_common(p_auth)
    p_auth.add_argument("--decision", required=True, help="Human decision JSON path")
    p_auth.add_argument("--required-kind", choices=sorted(DECISION_KINDS))
    p_auth.add_argument("--object-id")
    p_auth.add_argument("--version")
    p_auth.add_argument("--contract-id", help="Contract the decision must be bound to")
    p_auth.add_argument("--contract-revision", help="Contract revision (vN) the decision must be bound to")
    p_auth.add_argument("--scope", action="append", default=[], help="Requested scope item (repeatable)")
    p_auth.add_argument("--signoff-granularity", choices=sorted(SIGNOFF_GRANULARITY_RANK))
    p_auth.add_argument("--prerequisite", action="append", default=[], help="Prerequisite decision JSON path (repeatable)")
    p_auth.add_argument("--now", help="Reference RFC 3339 timestamp for expiry checks")
    p_auth.add_argument("--no-verify-digests", action="store_true")

    p_governance = subparsers.add_parser("check-engineering-governance", help="Validate Constitution-governed locked engineering decisions.")
    add_common(p_governance)
    p_governance.add_argument("--compare", action="store_true", help="Require SDD_EXPECTED_ENGINEERING_GOVERNANCE to match the initial run fingerprint")
    p_governance.add_argument("--approved-decision", help="Path to verified GOVERNANCE_DECISION JSON to bind when rebaselining after Architect APPLY")
    p_governance.add_argument("--require-approved-decision", action="store_true", help="Fail if --approved-decision is not supplied")

    p_find = subparsers.add_parser("find-experiment-evidence", help="Find scoped Explore evidence candidates in tests/explore.")
    add_common(p_find)
    p_find.add_argument("--target-ref", action="append", required=True, help="Relevant experiment or requirement reference (repeatable)")

    p_own = subparsers.add_parser("check-ownership", help="Check read/write/append/delete ownership against asset-ownership.json.")
    add_common(p_own)
    p_own.add_argument("--actor", required=True)
    p_own.add_argument("--role")
    p_own.add_argument("--mode")
    p_own.add_argument("--path", required=True)
    p_own.add_argument("--operation", default="write", choices=["read", "write", "append", "delete"])
    p_own.add_argument("--asset-category")
    p_own.add_argument("--artifact-kind")
    p_own.add_argument("--field")
    p_own.add_argument("--contract-state")
    p_own.add_argument("--human-approved", dest="human_approved", action="store_true", default=None)
    p_own.add_argument("--no-human-approved", dest="human_approved", action="store_false")
    p_own.add_argument("--has-assignment", dest="has_assignment", action="store_true", default=None)
    p_own.add_argument("--no-assignment", dest="has_assignment", action="store_false")
    p_own.add_argument("--approved-path", action="append", default=None, help="Approved Cleanup target path (repeatable)")

    p_ev = subparsers.add_parser("check-evidence", help="Validate evidence freshness, binding, promotion, and producer neutrality.")
    add_common(p_ev)
    p_ev.add_argument("--evidence", required=True, help="Evidence record JSON path")
    p_ev.add_argument("--product-version")
    p_ev.add_argument("--contract-id")
    p_ev.add_argument("--contract-revision")
    p_ev.add_argument("--target-ref", action="append", default=[])
    p_ev.add_argument("--expected-os")
    p_ev.add_argument("--expected-runtime")
    p_ev.add_argument("--require-before-after", action="store_true")
    p_ev.add_argument("--require-runnable-demo", action="store_true")
    p_ev.add_argument("--check-promotion", action="store_true")
    p_ev.add_argument("--no-verify-files", action="store_true")

    p_state = subparsers.add_parser("check-state", help="Validate 3D state combinations, findings, unknown side effects, and the READY_FOR_ACCEPTANCE verification exit.")
    add_common(p_state)
    p_state.add_argument("--state", required=True, help="State payload JSON path")
    p_state.add_argument("--baseline", help="Optional independent Deliver baseline JSON path (authorization scope, build version, and Converge required_conditions)")
    p_state.add_argument("--verify-files", action="store_true", default=True, help="Verify live evidence and decision digests (enabled by default)")

    p_deliver_exit = subparsers.add_parser("check-deliver-exit", help="Read-only Deliver exit check bound to authorization, deliverable, Converge, and handoff state.")
    add_common(p_deliver_exit)

    p_remediation_exit = subparsers.add_parser("check-remediation-exit", help="Read-only remediation exit check for standalone BUG and CONVERGE routes.")
    add_common(p_remediation_exit)

    p_accept_repair_exit = subparsers.add_parser("check-accept-repair-exit", help="Read-only Accept repair verification check bound to authorized findings and target build.")
    add_common(p_accept_repair_exit)

    p_accept_entry = subparsers.add_parser("check-accept-entry-readiness", help="Read-only check verifying a live, current-version READY_FOR_ACCEPTANCE engineering exit before UAT.")
    add_common(p_accept_entry)
    p_accept_entry.add_argument("--prepare", help="Optional prepare JSON path")
    p_accept_entry.add_argument("--engineering-exit-path", help="Project-relative READY_FOR_ACCEPTANCE state JSON path")

    p_accept_exit = subparsers.add_parser("check-accept-exit", help="Read-only Accept closeout check bound to real human gate choices, build, contract, and state.")
    add_common(p_accept_exit)

    p_tasks = subparsers.add_parser("check-tasks", help="Validate task DAG integrity, deduplication, explicit assignment, and completion evidence.")
    add_common(p_tasks)
    p_tasks.add_argument("--tasks", required=True, help="Project-relative tasks.json path")
    p_tasks.add_argument("--mode", default="graph", choices=["graph", "assignment", "completion"])
    p_tasks.add_argument("--assign", action="append", default=[], help="Explicit assigned task ID (repeatable)")
    p_tasks.add_argument("--exclude", action="append", default=[], help="Explicit excluded task ID (repeatable)")
    p_tasks.add_argument("--completed", action="append", default=[], help="Completed task ID (repeatable)")
    p_tasks.add_argument("--work-kind")
    p_tasks.add_argument("--explore-dir")
    p_tasks.add_argument("--product-version")
    p_tasks.add_argument("--contract-id")
    p_tasks.add_argument("--contract-revision")
    p_tasks.add_argument("--evidence", action="append", default=[], help="Evidence JSON path (repeatable)")
    p_tasks.add_argument("--written-path", action="append", default=[], help="Written file path for isolation check (repeatable)")
    p_tasks.add_argument("--research-conclusion", action="append", default=[], help="Research conclusion mapping TID=CONCLUSION (repeatable)")
    p_tasks.add_argument("--authorized-ref", action="append", default=[], help="Authorized scope reference (repeatable)")
    p_tasks.add_argument("--excluded-ref", action="append", default=[], help="Excluded scope reference (repeatable)")
    p_tasks.add_argument("--disallow-uat-tasks", action="store_true")

    p_trace = subparsers.add_parser("check-traceability", help="Validate cross-version IDs, approvals, and traceability.")
    add_common(p_trace)
    p_trace.add_argument("--bundle", required=True, help="Traceability bundle JSON path")
    p_trace.add_argument("--no-verify-digests", action="store_true")

    p_read = subparsers.add_parser("read-artifact", help="Read and project a versioned JSON data contract or domain-rules catalog by ID.")
    add_common(p_read)
    p_read.add_argument("--kind", required=True, choices=["tasks", "uat", "contract", "domain-rules"])
    p_read.add_argument("--path", default="", help="Project-relative JSON artifact path (optional for domain-rules)")
    p_read.add_argument("--id", action="append", default=None, help="Target task_id or uat_id (repeatable)")
    p_read.add_argument("--story-id", action="append", default=None, help="Target story_id for contract")
    p_read.add_argument("--req-id", action="append", default=None, help="Target req_id for contract")
    p_read.add_argument("--sc-id", action="append", default=None, help="Target sc_id for contract")
    p_read.add_argument("--obligation-id", action="append", default=None, help="Target obligation_id for contract")
    p_read.add_argument("--anchor", action="append", default=None, help="Target prototype anchor for contract")
    p_read.add_argument("--scope-id", action="append", default=None, help="Target scope_id for contract")
    p_read.add_argument("--domain-id", action="append", default=None, help="Target domain_id for contract or domain-rules")
    p_read.add_argument("--requirement-type", action="append", default=None, help="Target requirement_type for domain-rules")
    p_read.add_argument("--authorized-ref", action="append", default=None, help="Authorized ref scope filter")
    p_read.add_argument("--excluded-ref", action="append", default=None, help="Excluded ref scope filter")
    p_read.add_argument("--requirement-ref", action="append", default=None, help="Filter UAT scenarios by requirement ref")
    p_read.add_argument("--prototype-ref", action="append", default=None, help="Filter UAT scenarios by prototype anchor")
    p_read.add_argument("--no-deps", action="store_true", help="Omit dependency summaries for tasks")
    p_read.add_argument("--no-summary", action="store_true", help="Omit summary section for contract")

    p_qa_cov = subparsers.add_parser("check-qa-coverage", help="Validate independent QA domain coverage, freshness, and admission criteria.")
    add_common(p_qa_cov)
    p_qa_cov.add_argument("--target-kind", default="contract", choices=["contract", "research", "refactor", "bug", "architecture"])
    p_qa_cov.add_argument("--contract", default="", help="Project-relative contract.json path")
    p_qa_cov.add_argument("--package", default="", help="Project-relative specialist work-package/bug-package JSON path")
    p_qa_cov.add_argument("--qa-report", default=None, help="JSON file with QA SPEC_REVIEW result and qa_coverage_report (defaults to bare PASS if omitted)")
    p_qa_cov.add_argument("--checklist-design", help="Optional JSON file with checklist DESIGN result")
    p_qa_cov.add_argument("--checklist-record", help="Optional JSON file with checklist RECORD_REVIEW result")
    p_qa_cov.add_argument("--effective-context", help="Optional JSON file with effective requirement context")
    p_qa_cov.add_argument("--no-require-checklist", action="store_true", help="Do not require checklist DESIGN/RECORD_REVIEW (e.g. single-finding bug)")
    p_qa_cov.add_argument("--evidence", action="append", default=[], help="QA evidence file path (repeatable)")

    p_update = subparsers.add_parser(
        "update-artifact",
        help="Apply a locked, validated, field-level atomic update to a versioned JSON contract (APPROVED contract freezes require pinned Core `sdd core update --gate-id`).",
    )
    add_common(p_update)
    p_update.add_argument("--kind", required=True, choices=["tasks", "uat", "contract"])
    p_update.add_argument("--path", required=True, help="Project-relative JSON artifact path")
    p_update.add_argument("--actor", required=True, help="Canonical operation ID (e.g. sdd.tasks, sdd.implement)")
    p_update.add_argument("--role", help="Native Role name")
    p_update.add_argument("--mode", help="Controlled operation mode")
    p_update.add_argument("--patch", help="Inline JSON patch object")
    p_update.add_argument("--patch-file", help="JSON patch file path")
    p_update.add_argument("--expected-digest", help="Expected live SHA-256 digest")
    p_update.add_argument("--expected-revision", help="Expected live revision")
    p_update.add_argument("--create", action="store_true", help="Create a new artifact file")
    p_update.add_argument("--assigned-task", action="append", default=None, help="Assigned task ID (repeatable)")
    p_update.add_argument("--run-id", help="Active workflow run ID for request verification")
    p_update.add_argument("--request-id", help="Active pending request ID")
    p_update.add_argument("--authorization", help="Project-relative DEC JSON path")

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
            payload = check_engineering_governance(
                root,
                expected=expected,
                approved_decision_path=args.approved_decision,
                require_approved_decision=args.require_approved_decision,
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
        elif args.command == "check-remediation-exit":
            payload = check_remediation_exit(root)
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
                allow_legacy_uat=not args.disallow_uat_tasks,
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
            cd_obj = load_strict_json(checked_cli_file(root, args.checklist_design)) if args.checklist_design else {"outcome": "CHECKLIST_READY"}
            cr_obj = load_strict_json(checked_cli_file(root, args.checklist_record)) if args.checklist_record else {"outcome": "REVIEW_RECORDED"}
            ec_obj = load_strict_json(checked_cli_file(root, args.effective_context)) if args.effective_context else {}
            payload = validate_qa_coverage(
                root,
                inputs={
                    "target_kind": args.target_kind,
                    "contract_path": args.contract,
                    "package_path": args.package,
                    "qa_review_result": qa_review_obj,
                    "qa_review_evidence": list(args.evidence) if args.evidence else None,
                    "qa_checklist_design_result": cd_obj,
                    "qa_checklist_record_result": cr_obj,
                    "effective_context": ec_obj,
                    "require_checklist": not args.no_require_checklist,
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
