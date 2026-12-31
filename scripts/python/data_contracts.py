"""Stdlib-only JSON data contract loading, schema validation, projection, and controlled updates."""

from __future__ import annotations

import copy
import errno
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any, NoReturn

DATA_CONTRACT_VERSION = 3
TASKS_SCHEMA_VERSION = "1.0"
UAT_SCHEMA_VERSION = "1.0"
CONTRACT_SCHEMA_VERSION = "2.0"
DOMAIN_RULES_SCHEMA_VERSION = "1.0"
GOVERNANCE_SCHEMA_VERSION = "1.0"
WORK_PACKAGE_SCHEMA_VERSION = "1.0"
ACCEPTANCE_SCHEMA_VERSION = "1.0"

LEGACY_MARKDOWN_DATA_FILES = frozenset({"spec.md", "uat.md", "tasks.md", "acceptance.md", "bug.md"})

SCHEMA_FILES: dict[str, str] = {
    "evidence": "evidence-record.schema.json",
    "governance": "governance.schema.json",
    "human-decision": "human-decision.schema.json",
    "tasks": "tasks.schema.json",
    "uat": "uat-expectation.schema.json",
    "contract": "requirement-contract.schema.json",
    "domain-rules": "domain-rules.schema.json",
    "acceptance": "acceptance-ledger.schema.json",
    "research": "work-package.schema.json",
    "explore": "work-package.schema.json",
    "refactor": "work-package.schema.json",
    "bug": "work-package.schema.json",
    "cleanup": "work-package.schema.json",
}
WRITABLE_ARTIFACT_KINDS = frozenset({"tasks", "uat", "contract", "governance", "research", "explore", "refactor", "bug", "cleanup", "acceptance"})

TEMPLATE_EXPECTED_ARTIFACTS: dict[str, tuple[str | None, str]] = {
    "governance-template": ("governance", GOVERNANCE_SCHEMA_VERSION),
    "tasks-template": ("tasks", TASKS_SCHEMA_VERSION),
    "uat-template": ("uat-expectation", UAT_SCHEMA_VERSION),
    "spec-template": ("requirement-contract", CONTRACT_SCHEMA_VERSION),
    "research-template": ("research-snapshot", WORK_PACKAGE_SCHEMA_VERSION),
    "explore-template": ("explore-package", WORK_PACKAGE_SCHEMA_VERSION),
    "refactor-template": ("refactor-package", WORK_PACKAGE_SCHEMA_VERSION),
    "bug-template": ("bug-package", WORK_PACKAGE_SCHEMA_VERSION),
    "acceptance-template": ("acceptance-ledger", ACCEPTANCE_SCHEMA_VERSION),
    "retirement-template": ("cleanup-plan", WORK_PACKAGE_SCHEMA_VERSION),
    # Evidence records are identified by evidence_id and have no artifact field.
    "verify-template": (None, "1.0"),
}
JSON_DATA_TEMPLATES = frozenset(TEMPLATE_EXPECTED_ARTIFACTS)

_TASK_PLANNING_FIELDS = frozenset(
    {
        "task_id",
        "task_type",
        "story_id",
        "phase_id",
        "description",
        "mode",
        "refs",
        "context_refs",
        "domain_ids",
        "rule_ids",
        "obligation_refs",
        "required_conditions",
        "depends",
        "done_when",
    }
)
_TASK_IMPLEMENT_FIELDS = frozenset(
    {"status", "verified_evidence_refs", "research_conclusion", "verified_conditions"}
)
_TASK_PLANNING_METADATA_FIELDS = frozenset(
    {"domain_rules_version", "zero_tasks_reason", "satisfied_by_evidence", "planning_scope"}
)
_TASK_FORBIDDEN_RUNTIME_FIELDS = frozenset(
    {"assigned_tasks", "current_batch", "runtime_continuation_pointers", "run_id", "cursor", "resume_from"}
)
_FORBIDDEN_UAT_FIELDS = frozenset(
    {
        "status",
        "execution_status",
        "actual_result",
        "actual_results",
        "evidence",
        "evidence_refs",
        "deviation",
        "signoff",
        "signoff_decision",
        "verdict",
        "executed_at",
        "baseline_status",
    }
)
_CONTRACT_EDITABLE_STATES = frozenset({"DRAFT", "IN_REVIEW"})
_CONTRACT_IMMUTABLE_STATES = frozenset({"APPROVED", "SUPERSEDED", "ABANDONED"})
_ARTIFACT_EXPECTED_TYPE: dict[str, str] = {
    "governance": "governance",
    "tasks": "tasks",
    "uat": "uat-expectation",
    "contract": "requirement-contract",
    "domain-rules": "domain-rules-catalog",
    "acceptance": "acceptance-ledger",
    "research": "research-snapshot",
    "explore": "explore-package",
    "refactor": "refactor-package",
    "bug": "bug-package",
    "cleanup": "cleanup-plan",
}
_OWNERSHIP_ARTIFACT_MAP: dict[str, str] = {
    "tasks": "tasks",
    "uat": "uat_expectation",
    "contract": "spec",
    "governance": "policy",
    "research": "research_evidence",
    "explore": "explore_experiments",
    "refactor": "refactor_packages",
    "bug": "bug_packages",
    "cleanup": "cleanup_plans",
    "acceptance": "acceptance_ledger",
}
_CONTRACT_AUTHOR_ALLOWED_FIELDS = frozenset(
    {
        "title",
        "mode",
        "created_at",
        "supersedes",
        "superseded_by",
        "domain_rules_version",
        "requirement_types",
        "summary",
        "scope_items",
        "delivery_obligations",
        "domain_assessments",
        "cross_domain_conditions",
        "open_decisions",
        "domain_specific",
        "prototype",
        "uat",
        "stories",
        "requirements",
        "success_criteria",
        "entities",
        "edge_cases",
        "assumptions",
        "clarifications",
        "retired_ids",
        "content_digests",
        "producer",
        "lifecycle_state",
    }
)

_SCHEMA_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}
_DOMAIN_RULES_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}


class DataContractError(ValueError):
    """Raised when a data contract path, JSON payload, or lock boundary fails."""


def _violation(code: str, path: str, message: str) -> dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _v(viols: list[dict[str, str]], code: str, path: str, msg: str) -> None:
    viols.append({"code": code, "path": path, "message": msg})


def _is_symlink_or_reparse_stat(info: os.stat_result) -> bool:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(
        stat.S_ISLNK(info.st_mode)
        or (reparse_flag and (getattr(info, "st_file_attributes", 0) & reparse_flag))
    )


def _is_symlink_or_reparse(path: Path) -> bool:
    return _is_symlink_or_reparse_stat(path.lstat())


def _ensure_in_root_parent(project_root: Path, norm_rel: str) -> tuple[Path, Path]:
    try:
        root_stat = project_root.lstat()
    except OSError as exc:
        raise DataContractError(f"Cannot inspect project root {project_root}: {exc}") from exc
    if _is_symlink_or_reparse_stat(root_stat) or not stat.S_ISDIR(root_stat.st_mode):
        raise DataContractError(f"Project root must be a real directory, not a symlink: {project_root}")
    resolved_root = project_root.resolve()

    parts = norm_rel.split("/")
    current = project_root
    for part in parts[:-1]:
        nxt = current / part
        try:
            st = nxt.lstat()
        except FileNotFoundError:
            try:
                current.resolve().relative_to(resolved_root)
            except ValueError as exc:
                raise DataContractError(f"Path escapes project root before creation: {norm_rel}") from exc
            try:
                nxt.mkdir(mode=0o755, exist_ok=False)
            except FileExistsError:
                pass
            st = nxt.lstat()
        if _is_symlink_or_reparse_stat(st):
            raise DataContractError(f"Linked directory ancestor is not allowed: {norm_rel}")
        if not stat.S_ISDIR(st.st_mode):
            raise DataContractError(f"Expected directory ancestor for {norm_rel}")
        try:
            nxt.resolve().relative_to(resolved_root)
        except ValueError as exc:
            raise DataContractError(f"Directory ancestor escapes project root: {norm_rel}") from exc
        current = nxt

    target = current / parts[-1]
    try:
        tst = target.lstat()
    except FileNotFoundError:
        try:
            target.parent.resolve().relative_to(resolved_root)
        except ValueError as exc:
            raise DataContractError(f"Target parent escapes project root: {norm_rel}") from exc
    else:
        if _is_symlink_or_reparse_stat(tst):
            raise DataContractError(f"Linked file is not allowed: {norm_rel}")
        if not stat.S_ISREG(tst.st_mode):
            raise DataContractError(f"Expected regular file: {norm_rel}")
        try:
            target.resolve().relative_to(resolved_root)
        except ValueError as exc:
            raise DataContractError(f"Target escapes project root: {norm_rel}") from exc
    return resolved_root, target


def validate_rel_path(name: Any) -> str:
    if not isinstance(name, str) or not name:
        raise DataContractError(f"Expected a non-empty project-relative path: {name!r}")
    if PureWindowsPath(name).anchor or Path(name).is_absolute():
        raise DataContractError(f"Expected a project-relative path, not absolute: {name!r}")
    if "\\" in name or ":" in name:
        raise DataContractError(f"Unsafe path separators in {name!r}")
    parts = name.split("/")
    if any(part in {"", ".", ".."} or part.rstrip(" .") != part for part in parts):
        raise DataContractError(f"Unsafe path segment in {name!r}")
    return name


def checked_regular_file(root: Path, rel_path: str) -> Path:
    validate_rel_path(rel_path)
    current = root
    if _is_symlink_or_reparse(current):
        raise DataContractError(f"Project root is a symlink: {current}")
    parts = rel_path.split("/")
    for part in parts[:-1]:
        current = current / part
        if _is_symlink_or_reparse(current):
            raise DataContractError(f"Linked directory in path: {rel_path}")
        if not stat.S_ISDIR(current.lstat().st_mode):
            raise DataContractError(f"Expected directory before {rel_path}")
    target = current / parts[-1]
    if _is_symlink_or_reparse(target):
        raise DataContractError(f"Linked file is not allowed: {rel_path}")
    mode = target.lstat().st_mode
    if not stat.S_ISREG(mode):
        raise DataContractError(f"Expected regular file: {rel_path}")
    resolved_root = root.resolve()
    resolved_target = target.resolve()
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise DataContractError(f"Path escapes project root: {rel_path}") from exc
    return target


def _unique_json_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise DataContractError(f"Duplicate JSON key: {key!r}")
        seen[key] = value
    return seen


def _reject_json_constant(value: str) -> NoReturn:
    raise DataContractError(f"Non-standard JSON constant is not allowed: {value}")


def load_strict_json_bytes(raw: bytes, label: str = "<bytes>") -> Any:
    try:
        text = raw.decode("utf-8")
        return json.loads(
            text,
            object_pairs_hook=_unique_json_pairs,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataContractError(f"Cannot parse JSON payload {label}: {exc}") from exc


def load_strict_json(path: Path) -> Any:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DataContractError(f"Cannot read JSON file {path}: {exc}") from exc
    return load_strict_json_bytes(raw, str(path))


def sha256_bytes(raw: bytes) -> str:
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


def canonical_json_bytes(doc: Any) -> bytes:
    """Deterministic UTF-8 JSON representation used for freezing and atomic writes."""
    return (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def artifact_lock_relpath(rel_path: str) -> str:
    norm = validate_rel_path(rel_path)
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]
    return f".sdd/locks/artifact-{digest}.lock"


def _json_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if type(left) is not type(right) and not (
        isinstance(left, (int, float))
        and isinstance(right, (int, float))
        and not isinstance(left, bool)
        and not isinstance(right, bool)
    ):
        return False
    return left == right


def _matches_type(instance: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(instance, dict)
    if expected == "array":
        return isinstance(instance, list)
    if expected == "string":
        return isinstance(instance, str)
    if expected == "boolean":
        return isinstance(instance, bool)
    if expected == "null":
        return instance is None
    if expected == "integer":
        return isinstance(instance, int) and not isinstance(instance, bool)
    if expected == "number":
        return isinstance(instance, (int, float)) and not isinstance(instance, bool)
    return True


def validate_schema(
    instance: Any,
    schema: Any,
    path: str = "$",
) -> list[dict[str, str]]:
    """Validate *instance* against a Draft 2020-12 JSON Schema subset using stdlib only."""
    violations: list[dict[str, str]] = []
    if schema is True:
        return violations
    if schema is False:
        _v(violations, "FORBIDDEN_FIELD", path, f"Field at {path} is explicitly forbidden by schema.")
        return violations
    if not isinstance(schema, dict):
        return violations

    if "type" in schema:
        expected_types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_matches_type(instance, t) for t in expected_types):
            _v(violations, "SCHEMA_TYPE_ERROR", path,
               f"Expected type {expected_types!r} at {path}, got {type(instance).__name__}.")
            return violations

    if "const" in schema and not _json_equal(instance, schema["const"]):
        code = "UNSUPPORTED_CONTRACT_VERSION" if path.endswith(".schema_version") else "SCHEMA_CONST_ERROR"
        _v(violations, code, path, f"Expected constant {schema['const']!r} at {path}, got {instance!r}.")

    if "enum" in schema:
        allowed = schema["enum"]
        if not any(_json_equal(instance, item) for item in allowed):
            _v(violations, "SCHEMA_ENUM_ERROR", path,
               f"Value {instance!r} at {path} is not in allowed enum {allowed!r}.")

    if isinstance(instance, str):
        min_len = schema.get("minLength")
        if isinstance(min_len, int) and len(instance) < min_len:
            _v(violations, "SCHEMA_CONSTRAINT_ERROR", path, f"String at {path} must have length >= {min_len}.")
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and re.search(pattern, instance) is None:
            _v(violations, "SCHEMA_PATTERN_ERROR", path,
               f"String {instance!r} at {path} does not match pattern {pattern!r}.")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        minimum = schema.get("minimum")
        if isinstance(minimum, (int, float)) and instance < minimum:
            _v(violations, "SCHEMA_CONSTRAINT_ERROR", path, f"Number {instance} at {path} must be >= {minimum}.")
        maximum = schema.get("maximum")
        if isinstance(maximum, (int, float)) and instance > maximum:
            _v(violations, "SCHEMA_CONSTRAINT_ERROR", path, f"Number {instance} at {path} must be <= {maximum}.")

    if isinstance(instance, list):
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            _v(violations, "SCHEMA_CONSTRAINT_ERROR", path, f"Too many items at {path}.")
        min_items = schema.get("minItems")
        if isinstance(min_items, int) and len(instance) < min_items:
            _v(violations, "SCHEMA_CONSTRAINT_ERROR", path,
               f"Array at {path} must contain at least {min_items} item(s).")
        if schema.get("uniqueItems") is True:
            seen_items: set[str] = set()
            for idx, item in enumerate(instance):
                key = json.dumps(item, sort_keys=True, ensure_ascii=True)
                if key in seen_items:
                    _v(violations, "DUPLICATE_ITEM", f"{path}[{idx}]", f"Duplicate item {item!r} in array at {path}.")
                else:
                    seen_items.add(key)
        item_schema = schema.get("items")
        if item_schema is not None:
            for idx, item in enumerate(instance):
                violations.extend(validate_schema(item, item_schema, f"{path}[{idx}]"))

    if isinstance(instance, dict):
        min_props = schema.get("minProperties")
        if isinstance(min_props, int) and len(instance) < min_props:
            _v(violations, "SCHEMA_CONSTRAINT_ERROR", path,
               f"Object at {path} must have at least {min_props} property(ies).")
        for req in schema.get("required", ()):
            if req not in instance:
                _v(violations, "MISSING_REQUIRED_FIELD", f"{path}.{req}", f"Missing required field {req!r} at {path}.")
        props = schema.get("properties")
        props_map = props if isinstance(props, dict) else {}
        addl = schema.get("additionalProperties", True)
        for key, val in instance.items():
            child_path = f"{path}.{key}"
            if "propertyNames" in schema:
                violations.extend(validate_schema(key, schema["propertyNames"], child_path))
            if key in props_map:
                violations.extend(validate_schema(val, props_map[key], child_path))
            elif addl is False:
                _v(violations, "UNKNOWN_FIELD", child_path, f"Unknown property {key!r} is not allowed at {path}.")
            elif isinstance(addl, dict):
                violations.extend(validate_schema(val, addl, child_path))

    if "if" in schema:
        if not validate_schema(instance, schema["if"], path):
            if "then" in schema:
                violations.extend(validate_schema(instance, schema["then"], path))
        elif "else" in schema:
            violations.extend(validate_schema(instance, schema["else"], path))

    for sub in schema.get("allOf", ()):
        violations.extend(validate_schema(instance, sub, path))

    return violations


def may_have_approved_governance(decision: Any) -> bool:
    """Only explicit non-approvals are safe to ignore when recovering a missing charter."""
    return (isinstance(decision, dict) and decision.get("decision_kind") == "GOVERNANCE_DECISION"
            and decision.get("verdict") not in ("REJECT", "REQUEST_CHANGES", "DEFER", "ABANDON"))


def load_contract_schema(project_root: Path | None, artifact_kind: str) -> dict[str, Any]:
    """Load the authoritative JSON Schema for *artifact_kind* (``tasks``, ``uat``, ``contract``)."""
    filename = SCHEMA_FILES.get(artifact_kind)
    if filename is None:
        raise DataContractError(f"Unknown schema artifact kind: {artifact_kind!r}")
    candidate: Path | None = None
    if project_root is not None:
        installed = project_root / ".sdd" / "contracts" / filename
        if installed.exists() or installed.is_symlink():
            candidate = checked_regular_file(project_root, f".sdd/contracts/{filename}")
    if candidate is None:
        repo_contracts = Path(__file__).resolve().parents[2] / "contracts"
        candidate = checked_regular_file(repo_contracts, filename)
    st = candidate.stat()
    cache_key = (str(candidate.resolve()), st.st_mtime_ns, st.st_size)
    cached = _SCHEMA_CACHE.get(cache_key)
    if cached is not None:
        return cached
    loaded = load_strict_json(candidate)
    if not isinstance(loaded, dict):
        raise DataContractError(f"Schema file {candidate} must contain a JSON object.")
    _SCHEMA_CACHE[cache_key] = loaded
    return loaded


def load_domain_rules_catalog(project_root: Path | None) -> dict[str, Any]:
    """Load and validate the declarative versioned ``contracts/domain-rules.json`` catalog."""
    candidate: Path | None = None
    if project_root is not None:
        installed = project_root / ".sdd" / "contracts" / "domain-rules.json"
        if installed.exists() or installed.is_symlink():
            candidate = checked_regular_file(project_root, ".sdd/contracts/domain-rules.json")
    if candidate is None:
        repo_contracts = Path(__file__).resolve().parents[2] / "contracts"
        candidate = checked_regular_file(repo_contracts, "domain-rules.json")
    st = candidate.stat()
    cache_key = (str(candidate.resolve()), st.st_mtime_ns, st.st_size)
    cached = _DOMAIN_RULES_CACHE.get(cache_key)
    if cached is not None:
        return cached
    loaded = load_strict_json(candidate)
    if not isinstance(loaded, dict):
        raise DataContractError(f"Domain rules catalog {candidate} must contain a JSON object.")
    schema = load_contract_schema(project_root, "domain-rules")
    schema_violations = validate_schema(loaded, schema)
    if schema_violations:
        first = schema_violations[0]
        raise DataContractError(
            f"Invalid domain-rules.json ({first['code']} at {first['path']}): {first['message']}"
        )
    _DOMAIN_RULES_CACHE[cache_key] = loaded
    return loaded


def validate_json_template_bytes(template_name: str, raw: bytes) -> None:
    """Validate that a JSON data-contract template override is strict JSON matching expected artifact/version."""
    expected = TEMPLATE_EXPECTED_ARTIFACTS.get(template_name)
    if expected is None:
        return
    expected_artifact, expected_version = expected
    doc = load_strict_json_bytes(raw, template_name)
    if not isinstance(doc, dict):
        raise DataContractError(f"Template '{template_name}' must contain a JSON object.")
    if expected_artifact is None:
        if "artifact" in doc or not re.fullmatch(r"EVD-[0-9]{3,}", str(doc.get("evidence_id", ""))):
            raise DataContractError(f"Template '{template_name}' requires an evidence_id and no artifact field.")
    elif doc.get("artifact") != expected_artifact:
        raise DataContractError(
            f"Template '{template_name}' must declare artifact={expected_artifact!r}, "
            f"got {doc.get('artifact')!r}."
        )
    if doc.get("schema_version") != expected_version:
        raise DataContractError(
            f"Template '{template_name}' must declare schema_version={expected_version!r}, "
            f"got {doc.get('schema_version')!r}."
        )


def _ids(items: Sequence[Any] | None, key: str) -> set[str]:
    return {
        x[key] for x in (items or ())
        if isinstance(x, dict) and isinstance(x.get(key), str) and x[key]
    }


def refactor_errors(root, path, doc):
    """One identity and scope for reads, writes, review and planning."""
    errors = validate_schema(doc, load_contract_schema(root, "refactor"))
    if errors:
        return errors
    if doc["artifact"] != "refactor-package":
        _v(errors, "CONTRACT_BINDING_MISMATCH", path, "Expected refactor-package.")
        return errors
    expected = f"refactors/{doc['package_id']}/{doc['revision']}/work-package.json"
    if path != expected:
        _v(errors, "CONTRACT_BINDING_MISMATCH", path, f"Expected refactor package at {expected}.")
        return errors
    scope = doc["scope"]
    included, excluded = set(scope["included"]), set(scope["excluded"])
    if included - doc["targets"].keys() or included & excluded or doc["package_id"] in excluded:
        _v(errors, "OUT_OF_AUTHORIZED_SCOPE", "scope", "Include only declared, non-excluded targets.")
    for target, item in doc["targets"].items():
        for entry in item["paths"]:
            try:
                validate_rel_path(entry)
            except ValueError as exc:
                _v(errors, "INVALID_PATH", target, str(exc))
    return errors


def _schema_guard(project_root: Path | None, kind: str, artifact: str, loaded: LoadedArtifactBytes) -> dict[str, Any] | None:
    viols = (refactor_errors(project_root, loaded.rel_path, loaded.doc) if kind == "refactor"
             else validate_schema(loaded.doc, load_contract_schema(project_root, kind)))
    return {"valid": False, "artifact": artifact, "path": loaded.rel_path, "violations": viols} if viols else None


def _with_metrics(payload: dict[str, Any], raw: bytes, **counts: int) -> dict[str, Any]:
    projected = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    payload["metrics"] = {**counts, "disk_bytes_read": len(raw), "projected_bytes": projected}
    return payload


def derive_contract_ids(
    contract_doc: Mapping[str, Any],
    uat_doc: Mapping[str, Any] | None = None,
) -> dict[str, set[str]]:
    """Derive all stable IDs from canonical contract objects."""
    retained = {
        r["req_id"] for r in (contract_doc.get("requirements") or ())
        if isinstance(r, dict) and r.get("retained") is True and isinstance(r.get("req_id"), str) and r["req_id"]
    }
    proto = contract_doc.get("prototype")
    anchors = {
        (item["anchor"] if isinstance(item, dict) else item)
        for item in ((proto.get("anchors") or ()) if isinstance(proto, dict) and proto.get("applicability") == "REQUIRED" else ())
        if (isinstance(item, dict) and isinstance(item.get("anchor"), str) and item["anchor"]) or (isinstance(item, str) and item)
    }
    return {
        "stories": _ids(contract_doc.get("stories"), "story_id"),
        "requirements": _ids(contract_doc.get("requirements"), "req_id"),
        "retained_behaviors": retained,
        "success_criteria": _ids(contract_doc.get("success_criteria"), "sc_id"),
        "obligations": _ids(contract_doc.get("delivery_obligations"), "obligation_id"),
        "prototype_anchors": anchors,
        "uats": _ids(uat_doc.get("scenarios"), "uat_id") if isinstance(uat_doc, Mapping) else set(),
        "scope_items": _ids(contract_doc.get("scope_items"), "scope_id"),
        "cross_domain_conditions": _ids(contract_doc.get("cross_domain_conditions"), "condition_id"),
        "open_decisions": _ids(contract_doc.get("open_decisions"), "decision_id"),
        "clarifications": _ids(contract_doc.get("clarifications"), "clarification_id"),
    }


def derive_tasks_coverage(tasks: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    """Derive source_ref -> responsible non-RESEARCH task IDs from structured tasks."""
    coverage: dict[str, list[str]] = {}
    for task in tasks:
        if task.get("task_type") == "RESEARCH":
            continue
        tid = task.get("task_id")
        if not isinstance(tid, str):
            continue
        for ref in task.get("refs") or ():
            if isinstance(ref, str) and ref:
                coverage.setdefault(ref, [])
                if tid not in coverage[ref]:
                    coverage[ref].append(tid)
    return coverage


@dataclass(frozen=True)
class LoadedArtifactBytes:
    rel_path: str
    raw: bytes
    digest: str
    doc: dict[str, Any]


def load_artifact_from_bytes(
    rel_path: str,
    raw: bytes,
    *,
    expected_artifact: str | None = None,
) -> LoadedArtifactBytes:
    norm = validate_rel_path(rel_path)
    if norm.lower().endswith(".md"):
        raise DataContractError(
            f"LEGACY_DATA_PROTOCOL: {norm!r} is a legacy Markdown artifact; "
            "structured JSON contracts (.json) are required."
        )
    doc = load_strict_json_bytes(raw, norm)
    if not isinstance(doc, dict):
        raise DataContractError(f"Artifact {norm!r} must contain a JSON object.")
    if expected_artifact is not None and doc.get("artifact") != expected_artifact:
        raise DataContractError(
            f"Artifact {norm!r} declares artifact={doc.get('artifact')!r}, expected {expected_artifact!r}."
        )
    return LoadedArtifactBytes(rel_path=norm, raw=raw, digest=sha256_bytes(raw), doc=doc)


def project_tasks_document(
    loaded: LoadedArtifactBytes,
    *,
    project_root: Path | None = None,
    task_ids: Sequence[str] | None = None,
    include_dependencies: bool = True,
    authorized_refs: Sequence[str] | None = None,
    excluded_refs: Sequence[str] | None = None,
    include_verification_coverage: bool = True,
    include_research_evidence: bool = True,
) -> dict[str, Any]:
    """Return a validated, scoped by-ID projection of ``tasks.json`` from a single read."""
    if (err := _schema_guard(project_root, "tasks", "tasks", loaded)) is not None:
        return err

    all_tasks: list[dict[str, Any]] = list(loaded.doc.get("tasks") or [])
    by_id: dict[str, dict[str, Any]] = {}
    dup_violations: list[dict[str, str]] = []
    for idx, t in enumerate(all_tasks):
        tid = t["task_id"]
        if tid in by_id:
            _v(dup_violations, "DUPLICATE_ID", f"$.tasks[{idx}].task_id", f"Duplicate task_id {tid!r}.")
        else:
            by_id[tid] = t
    if dup_violations:
        return {"valid": False, "artifact": "tasks", "path": loaded.rel_path, "violations": dup_violations}

    auth_set = {r.strip() for r in (authorized_refs or ()) if isinstance(r, str) and r.strip()}
    enforce_auth = bool(auth_set) and "ALL" not in auth_set
    excl_set = {r.strip() for r in (excluded_refs or ()) if isinstance(r, str) and r.strip()}

    selected_ids: list[str] = []
    missing_violations: list[dict[str, str]] = []
    if task_ids is not None:
        seen_req: set[str] = set()
        for tid in task_ids:
            if tid in seen_req:
                continue
            seen_req.add(tid)
            if tid not in by_id:
                _v(missing_violations, "TASK_NOT_FOUND", f"$.tasks.{tid}",
                   f"Requested task_id {tid!r} not found in {loaded.rel_path}.")
                continue
            selected_ids.append(tid)
    else:
        for t in all_tasks:
            refs = set(t.get("refs") or ())
            if excl_set and (refs & excl_set):
                continue
            if enforce_auth and not (refs & auth_set):
                continue
            selected_ids.append(t["task_id"])

    if missing_violations:
        return {"valid": False, "artifact": "tasks", "path": loaded.rel_path, "violations": missing_violations}

    selected_set = set(selected_ids)
    for tid in selected_ids:
        refs = set(by_id[tid].get("refs") or ())
        if excl_set and (refs & excl_set):
            _v(missing_violations, "OUT_OF_AUTHORIZED_SCOPE", f"$.tasks.{tid}",
               f"Task {tid!r} intersects excluded_refs.")
        elif enforce_auth and not (refs & auth_set):
            _v(missing_violations, "OUT_OF_AUTHORIZED_SCOPE", f"$.tasks.{tid}",
               f"Task {tid!r} is outside authorized_refs.")
    if missing_violations:
        return {"valid": False, "artifact": "tasks", "path": loaded.rel_path, "violations": missing_violations}

    selected_tasks = [copy.deepcopy(by_id[tid]) for tid in selected_ids]
    dep_summaries: list[dict[str, Any]] = []
    if include_dependencies:
        seen_deps: set[str] = set()
        stack: list[str] = []
        for t in selected_tasks:
            stack.extend(t.get("depends") or ())
        while stack:
            dep_id = stack.pop()
            if dep_id in selected_set or dep_id in seen_deps or dep_id not in by_id:
                continue
            seen_deps.add(dep_id)
            dep = by_id[dep_id]
            dep_summaries.append(
                {
                    "task_id": dep["task_id"],
                    "task_type": dep["task_type"],
                    "status": dep["status"],
                    "refs": list(dep.get("refs") or []),
                    "depends": list(dep.get("depends") or []),
                    "research_conclusion": dep.get("research_conclusion"),
                    "verified_conditions": copy.deepcopy(dep.get("verified_conditions")),
                }
            )
            stack.extend(dep.get("depends") or ())
        dep_summaries.sort(key=lambda item: item["task_id"])

    selected_refs: set[str] = set()
    for t in selected_tasks:
        selected_refs.update(t.get("refs") or ())

    ver_rows: list[dict[str, Any]] = []
    if include_verification_coverage:
        for row in loaded.doc.get("verification_coverage") or ():
            if (
                row.get("responsible_task") in selected_set
                or row.get("source_id") in selected_refs
                or any(d in selected_set for d in (row.get("depends") or ()))
            ):
                ver_rows.append(copy.deepcopy(row))

    research_rows: list[dict[str, Any]] = []
    if include_research_evidence:
        for entry in loaded.doc.get("research_evidence") or ():
            consumers = set(entry.get("consumers") or ())
            if (consumers & selected_set) or entry.get("research_ref") in selected_set:
                research_rows.append(copy.deepcopy(entry))

    payload: dict[str, Any] = {
        "valid": True,
        "artifact": "tasks",
        "schema_version": loaded.doc["schema_version"],
        "path": loaded.rel_path,
        "revision": loaded.doc["revision"],
        "digest": loaded.digest,
        "tasks_planning_digest": compute_tasks_planning_digest(loaded.doc),
        "context": copy.deepcopy(loaded.doc["context"]),
        "domain_rules_version": loaded.doc.get("domain_rules_version"),
        "zero_tasks_reason": copy.deepcopy(loaded.doc.get("zero_tasks_reason")),
        "satisfied_by_evidence": copy.deepcopy(loaded.doc.get("satisfied_by_evidence") or []),
        "planning_scope": copy.deepcopy(loaded.doc.get("planning_scope")),
        "tasks": selected_tasks,
        "dependencies": dep_summaries,
        "verification_coverage": ver_rows,
        "research_evidence": research_rows,
        "derived_coverage": derive_tasks_coverage(selected_tasks),
        "violations": [],
    }
    return _with_metrics(payload, loaded.raw, total_tasks=len(all_tasks), returned_tasks=len(selected_tasks), returned_dependencies=len(dep_summaries))


def _task_planning_projection(task: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "task_id": task.get("task_id"),
        "task_type": task.get("task_type"),
        "story_id": task.get("story_id"),
        "phase_id": task.get("phase_id"),
        "description": task.get("description"),
        "mode": task.get("mode"),
        "refs": sorted(task.get("refs") or ()),
        "context_refs": sorted(task.get("context_refs") or ()),
        "domain_ids": sorted(task.get("domain_ids") or ()),
        "rule_ids": sorted(task.get("rule_ids") or ()),
        "obligation_refs": sorted(task.get("obligation_refs") or ()),
        "required_conditions": sorted(task.get("required_conditions") or ()),
        "depends": sorted(task.get("depends") or ()),
        "done_when": task.get("done_when"),
    }


def compute_task_planning_digests(doc: Mapping[str, Any]) -> dict[str, str]:
    """Compute per-task SHA-256 digests strictly over Planner-owned planning fields."""
    digests: dict[str, str] = {}
    for task in doc.get("tasks") or ():
        if not isinstance(task, Mapping):
            continue
        tid = task.get("task_id")
        if not isinstance(tid, str) or not tid:
            continue
        raw = json.dumps(_task_planning_projection(task), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        digests[tid] = sha256_bytes(raw)
    return digests


def compute_tasks_planning_digest(doc: Mapping[str, Any]) -> str:
    """Compute deterministic SHA-256 over the tasks.json planning surface only."""
    tasks_proj = sorted(
        (_task_planning_projection(t) for t in (doc.get("tasks") or ()) if isinstance(t, Mapping)),
        key=lambda item: str(item.get("task_id") or ""),
    )
    re_proj = sorted(
        (
            {
                "entry_id": e.get("entry_id"),
                "consumers": sorted(e.get("consumers") or ()),
                "research_ref": e.get("research_ref"),
                "subject": e.get("subject"),
                "source_refs": sorted(e.get("source_refs") or ()),
                "planning_citation": e.get("planning_citation"),
            }
            for e in (doc.get("research_evidence") or ())
            if isinstance(e, Mapping)
        ),
        key=lambda item: str(item.get("entry_id") or ""),
    )
    material = {
        "schema_version": doc.get("schema_version"),
        "artifact": doc.get("artifact"),
        "context": doc.get("context") or {},
        "domain_rules_version": doc.get("domain_rules_version"),
        "zero_tasks_reason": doc.get("zero_tasks_reason"),
        "satisfied_by_evidence": doc.get("satisfied_by_evidence") or [],
        "planning_scope": doc.get("planning_scope"),
        "phases": doc.get("phases") or [],
        "tasks": tasks_proj,
        "verification_coverage": doc.get("verification_coverage") or [],
        "research_evidence": re_proj,
    }
    raw = json.dumps(material, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)


def project_uat_document(
    loaded: LoadedArtifactBytes,
    *,
    project_root: Path | None = None,
    uat_ids: Sequence[str] | None = None,
    requirement_refs: Sequence[str] | None = None,
    prototype_refs: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Return a validated, scoped by-ID projection of ``uat.json`` from a single read."""
    if (err := _schema_guard(project_root, "uat", "uat-expectation", loaded)) is not None:
        return err

    scenarios: list[dict[str, Any]] = list(loaded.doc.get("scenarios") or [])
    by_id: dict[str, dict[str, Any]] = {}
    dup_violations: list[dict[str, str]] = []
    for idx, sc in enumerate(scenarios):
        uid = sc["uat_id"]
        if uid in by_id:
            _v(dup_violations, "DUPLICATE_UAT_ID", f"$.scenarios[{idx}].uat_id", f"Duplicate uat_id {uid!r}.")
        else:
            by_id[uid] = sc
    if dup_violations:
        return {"valid": False, "artifact": "uat-expectation", "path": loaded.rel_path, "violations": dup_violations}

    req_filter = {r.strip() for r in (requirement_refs or ()) if isinstance(r, str) and r.strip()}
    proto_filter = {r.strip() for r in (prototype_refs or ()) if isinstance(r, str) and r.strip()}

    selected: list[dict[str, Any]] = []
    missing_violations: list[dict[str, str]] = []
    if uat_ids is not None:
        seen_req: set[str] = set()
        for uid in uat_ids:
            if uid in seen_req:
                continue
            seen_req.add(uid)
            if uid not in by_id:
                _v(missing_violations, "UAT_NOT_FOUND", f"$.scenarios.{uid}",
                   f"Requested uat_id {uid!r} not found in {loaded.rel_path}.")
            else:
                selected.append(copy.deepcopy(by_id[uid]))
    elif req_filter or proto_filter:
        for sc in scenarios:
            if (req_filter and (set(sc.get("requirement_refs") or ()) & req_filter)) or (
                proto_filter and (set(sc.get("prototype_refs") or ()) & proto_filter)
            ):
                selected.append(copy.deepcopy(sc))
    else:
        selected = [copy.deepcopy(sc) for sc in scenarios]

    if missing_violations:
        return {"valid": False, "artifact": "uat-expectation", "path": loaded.rel_path, "violations": missing_violations}

    req_index: dict[str, list[str]] = {}
    proto_index: dict[str, list[str]] = {}
    for sc in selected:
        uid = sc["uat_id"]
        for ref in sc.get("requirement_refs") or ():
            req_index.setdefault(ref, []).append(uid)
        for pref in sc.get("prototype_refs") or ():
            proto_index.setdefault(pref, []).append(uid)

    payload: dict[str, Any] = {
        "valid": True,
        "artifact": "uat-expectation",
        "schema_version": loaded.doc["schema_version"],
        "contract_id": loaded.doc["contract_id"],
        "contract_revision": loaded.doc["contract_revision"],
        "path": loaded.rel_path,
        "digest": loaded.digest,
        "scenarios": selected,
        "derived_indexes": {
            "by_requirement": req_index,
            "by_prototype_anchor": proto_index,
        },
        "violations": [],
    }
    return _with_metrics(payload, loaded.raw, total_scenarios=len(scenarios), returned_scenarios=len(selected))


def project_domain_rules_document(
    loaded: LoadedArtifactBytes,
    *,
    project_root: Path | None = None,
    domain_ids: Sequence[str] | None = None,
    requirement_types: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Return a validated, on-demand projection of ``contracts/domain-rules.json`` by domain/type."""
    if (err := _schema_guard(project_root, "domain-rules", "domain-rules-catalog", loaded)) is not None:
        return err

    doc = loaded.doc
    all_domains: list[dict[str, Any]] = list(doc.get("domains") or [])
    by_dom_id = {d["domain_id"]: d for d in all_domains if isinstance(d, dict) and "domain_id" in d}
    all_req_types: dict[str, Any] = dict(doc.get("requirement_types") or {})
    missing: list[dict[str, str]] = []

    if domain_ids is not None:
        selected_domains: list[dict[str, Any]] = []
        seen_d: set[str] = set()
        for did in domain_ids:
            if did in seen_d:
                continue
            seen_d.add(did)
            if did.startswith("DOM-CUSTOM-"):
                continue
            if did not in by_dom_id:
                _v(missing, "DOMAIN_NOT_FOUND", f"$.domains.{did}",
                   f"Unknown domain_id {did!r} in domain-rules catalog.")
            else:
                selected_domains.append(copy.deepcopy(by_dom_id[did]))
    else:
        selected_domains = copy.deepcopy(all_domains)

    if requirement_types is not None:
        selected_req_types: dict[str, Any] = {}
        seen_rt: set[str] = set()
        for rt in requirement_types:
            if rt in seen_rt:
                continue
            seen_rt.add(rt)
            if rt not in all_req_types:
                _v(missing, "REQUIREMENT_TYPE_NOT_FOUND", f"$.requirement_types.{rt}",
                   f"Unknown requirement_type {rt!r}.")
            else:
                selected_req_types[rt] = copy.deepcopy(all_req_types[rt])
    else:
        selected_req_types = copy.deepcopy(all_req_types)

    if missing:
        return {
            "valid": False,
            "artifact": "domain-rules-catalog",
            "path": loaded.rel_path,
            "violations": missing,
        }

    active_dom_ids = {d["domain_id"] for d in selected_domains}
    all_xdom = list(doc.get("cross_domain_rules") or [])
    if domain_ids is not None:
        selected_xdom = [
            copy.deepcopy(xr)
            for xr in all_xdom
            if set(xr.get("domain_ids") or ()).issubset(active_dom_ids)
        ]
    else:
        selected_xdom = copy.deepcopy(all_xdom)

    payload: dict[str, Any] = {
        "valid": True,
        "artifact": "domain-rules-catalog",
        "schema_version": doc["schema_version"],
        "rules_version": doc["rules_version"],
        "path": loaded.rel_path,
        "digest": loaded.digest,
        "clarification_budget": copy.deepcopy(doc["clarification_budget"]),
        "custom_domain_policy": copy.deepcopy(doc["custom_domain_policy"]),
        "requirement_types": selected_req_types,
        "domains": selected_domains,
        "cross_domain_rules": selected_xdom,
        "violations": [],
    }
    return _with_metrics(payload, loaded.raw, total_domains=len(all_domains), returned_domains=len(selected_domains),
        returned_cross_domain_rules=len(selected_xdom))


def project_contract_document(
    loaded: LoadedArtifactBytes,
    *,
    project_root: Path | None = None,
    story_ids: Sequence[str] | None = None,
    req_ids: Sequence[str] | None = None,
    sc_ids: Sequence[str] | None = None,
    obligation_ids: Sequence[str] | None = None,
    anchors: Sequence[str] | None = None,
    scope_ids: Sequence[str] | None = None,
    domain_ids: Sequence[str] | None = None,
    include_summary: bool = True,
) -> dict[str, Any]:
    """Return a validated, scoped by-ID projection of ``contract.json`` v2.0 from a single read."""
    if (err := _schema_guard(project_root, "contract", "requirement-contract", loaded)) is not None:
        return err

    doc = loaded.doc
    any_filter = any(
        x is not None for x in (story_ids, req_ids, sc_ids, obligation_ids, anchors, scope_ids, domain_ids)
    )
    missing: list[dict[str, str]] = []

    def _select_by_id(items: list[dict[str, Any]], key: str, wanted: Sequence[str] | None, section: str) -> list[dict[str, Any]]:
        if wanted is None:
            return [] if any_filter else copy.deepcopy(items)
        by_k = {item[key]: item for item in items if isinstance(item, dict) and key in item}
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item_id in wanted:
            if item_id in seen:
                continue
            seen.add(item_id)
            if item_id not in by_k:
                _v(missing, "ID_NOT_FOUND", f"$.{section}.{item_id}", f"{item_id!r} not found in {section}.")
            else:
                out.append(copy.deepcopy(by_k[item_id]))
        return out

    stories = _select_by_id(list(doc.get("stories") or []), "story_id", story_ids, "stories")
    reqs = _select_by_id(list(doc.get("requirements") or []), "req_id", req_ids, "requirements")
    scs = _select_by_id(list(doc.get("success_criteria") or []), "sc_id", sc_ids, "success_criteria")
    obligations = _select_by_id(list(doc.get("delivery_obligations") or []), "obligation_id", obligation_ids, "delivery_obligations")
    scopes = _select_by_id(list(doc.get("scope_items") or []), "scope_id", scope_ids, "scope_items")
    dom_assessments = _select_by_id(list(doc.get("domain_assessments") or []), "domain_id", domain_ids, "domain_assessments")
    if domain_ids is not None:
        wanted_doms = set(domain_ids)
        cross_conds = [
            copy.deepcopy(c)
            for c in (doc.get("cross_domain_conditions") or [])
            if isinstance(c, dict) and (set(c.get("domain_ids") or ()) & wanted_doms)
        ]
    else:
        cross_conds = [] if any_filter else copy.deepcopy(list(doc.get("cross_domain_conditions") or []))

    proto = copy.deepcopy(doc.get("prototype") or {})
    if anchors is not None:
        raw_anchors = list(proto.get("anchors") or [])
        by_a = {
            (a["anchor"] if isinstance(a, dict) else a): a
            for a in raw_anchors
        }
        selected_anchors = []
        seen_a: set[str] = set()
        for anc in anchors:
            if anc in seen_a:
                continue
            seen_a.add(anc)
            if anc not in by_a:
                _v(missing, "ID_NOT_FOUND", f"$.prototype.anchors.{anc}", f"Anchor {anc!r} not found.")
            else:
                selected_anchors.append(copy.deepcopy(by_a[anc]))
        if proto.get("applicability") == "REQUIRED":
            proto["anchors"] = selected_anchors
    elif any_filter and proto.get("applicability") == "REQUIRED":
        proto["anchors"] = []

    if missing:
        return {"valid": False, "artifact": "requirement-contract", "path": loaded.rel_path, "violations": missing}

    derived = derive_contract_ids(doc)
    payload: dict[str, Any] = {
        "valid": True,
        "artifact": "requirement-contract",
        "schema_version": doc["schema_version"],
        "contract_id": doc["contract_id"],
        "title": doc["title"],
        "revision": doc["revision"],
        "lifecycle_state": doc["lifecycle_state"],
        "mode": doc.get("mode"),
        "path": loaded.rel_path,
        "digest": loaded.digest,
        "prototype": proto,
        "uat": copy.deepcopy(doc.get("uat")),
        "content_digests": copy.deepcopy(doc.get("content_digests") or {}),
        "stories": stories,
        "requirements": reqs,
        "success_criteria": scs,
        "delivery_obligations": obligations,
        "retired_ids": list(doc.get("retired_ids") or []),
        "derived_id_counts": {k: len(v) for k, v in derived.items()},
        "violations": [],
    }
    if "domain_rules_version" in doc:
        payload["domain_rules_version"] = doc["domain_rules_version"]
    if scope_ids is not None or ("scope_items" in doc and not any_filter):
        payload["scope_items"] = scopes
    if domain_ids is not None or ("domain_assessments" in doc and not any_filter):
        payload["domain_assessments"] = dom_assessments
    if domain_ids is not None or ("cross_domain_conditions" in doc and not any_filter):
        payload["cross_domain_conditions"] = cross_conds
    if include_summary:
        payload["summary"] = copy.deepcopy(doc.get("summary"))
    if not any_filter:
        for opt in ("domain_specific", "entities", "edge_cases", "assumptions", "clarifications", "open_decisions"):
            if opt in doc:
                payload[opt] = copy.deepcopy(doc[opt])

    return _with_metrics(payload, loaded.raw)


def _base_step_id(step_id: str) -> str:
    parts = step_id.split(":")
    if len(parts) >= 3 and parts[-1].isdigit():
        return parts[-2]
    return step_id


def _compact_canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _safe_list_entries(
    project_root: Path,
    rel_dir: str,
    *,
    want_dir: bool,
    suffix: str = "",
    list_fn=None,
) -> list[str]:
    if list_fn is not None:
        return list(list_fn(rel_dir))
    norm = "" if (not want_dir and rel_dir in {"", "."}) else validate_rel_path(rel_dir)
    current = project_root
    try:
        if _is_symlink_or_reparse(current):
            return []
        resolved_root = project_root.resolve()
        if norm:
            for part in norm.split("/"):
                current = current / part
                st = current.lstat()
                if _is_symlink_or_reparse_stat(st) or not stat.S_ISDIR(st.st_mode):
                    return []
                current.resolve().relative_to(resolved_root)
        out: list[str] = []
        with os.scandir(current) as it:
            for entry in it:
                if suffix and not entry.name.lower().endswith(suffix):
                    continue
                child = current / entry.name
                try:
                    cst = child.lstat()
                except OSError:
                    continue
                if _is_symlink_or_reparse_stat(cst):
                    continue
                if want_dir and not stat.S_ISDIR(cst.st_mode):
                    continue
                if not want_dir and not stat.S_ISREG(cst.st_mode):
                    continue
                try:
                    child.resolve().relative_to(resolved_root)
                except ValueError:
                    continue
                out.append(entry.name if want_dir else (f"{norm}/{entry.name}" if norm else entry.name))
        return sorted(out)
    except (OSError, ValueError):
        return []


def _safe_list_subdirs(project_root: Path, rel_dir: str, *, list_dir_fn=None) -> list[str]:
    return _safe_list_entries(project_root, rel_dir, want_dir=True, list_fn=list_dir_fn)


def _safe_list_json_files(project_root: Path, rel_dir: str, *, list_files_fn=None) -> list[str]:
    return _safe_list_entries(project_root, rel_dir, want_dir=False, suffix=".json", list_fn=list_files_fn)


def _load_authorization_prerequisites(
    project_root: Path,
    norm_auth_path: str,
    auth_doc: Mapping[str, Any],
    *,
    state: Mapping[str, Any] | None = None,
    read_bytes_fn=None,
    list_files_fn=None,
) -> tuple[dict[str, Any], ...]:
    raw_prereqs = auth_doc.get("prerequisites")
    if not isinstance(raw_prereqs, list) or not raw_prereqs:
        return ()
    wanted = {p.strip() for p in raw_prereqs if isinstance(p, str) and p.strip()}
    if not wanted:
        return ()

    candidate_paths: list[str] = []
    if isinstance(state, Mapping) and isinstance(state.get("step_results"), Mapping):
        for rec in state["step_results"].values():
            if not isinstance(rec, Mapping):
                continue
            out = rec.get("output")
            if not isinstance(out, Mapping):
                continue
            res = out.get("result")
            if isinstance(res, Mapping):
                for key in ("review_approval_path", "prerequisite_path"):
                    val = res.get(key)
                    if isinstance(val, str) and val.strip():
                        try:
                            p_norm = validate_rel_path(val.strip())
                            if p_norm not in candidate_paths and p_norm != norm_auth_path:
                                candidate_paths.append(p_norm)
                        except DataContractError:
                            pass

    parent_dir = Path(norm_auth_path).parent.as_posix()
    for sib in _safe_list_json_files(project_root, parent_dir, list_files_fn=list_files_fn):
        if sib != norm_auth_path and sib not in candidate_paths:
            candidate_paths.append(sib)

    loaded: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for cand in candidate_paths:
        if wanted <= seen_ids:
            break
        raw, err = _read_optional_file(project_root, cand, read_bytes_fn=read_bytes_fn)
        if err is not None or raw is None:
            continue
        try:
            doc = load_strict_json_bytes(raw, cand)
        except DataContractError:
            continue
        if isinstance(doc, dict):
            did = doc.get("decision_id")
            if isinstance(did, str) and did in wanted and did not in seen_ids:
                loaded.append(doc)
                seen_ids.add(did)
    return tuple(loaded)


def _read_optional_file(
    project_root: Path,
    rel_path: str,
    *,
    read_bytes_fn=None,
) -> tuple[bytes | None, str | None]:
    try:
        norm = validate_rel_path(rel_path)
    except DataContractError as exc:
        return None, str(exc)
    if read_bytes_fn is not None:
        try:
            return read_bytes_fn(norm), None
        except FileNotFoundError:
            return None, None
        except (OSError, ValueError) as exc:
            return None, str(exc)
    try:
        target = checked_regular_file(project_root, norm)
        return target.read_bytes(), None
    except FileNotFoundError:
        return None, None
    except (OSError, DataContractError, ValueError) as exc:
        return None, str(exc)


def _find_active_paused_runs(
    project_root: Path,
    *,
    read_bytes_fn=None,
    list_dir_fn=None,
) -> list[str]:
    run_ids = _safe_list_subdirs(project_root, ".sdd/workflows/runs", list_dir_fn=list_dir_fn)
    active: list[str] = []
    for rid in run_ids:
        if "/" in rid or "\\" in rid or ".." in rid or rid.startswith("."):
            continue
        state_rel = f".sdd/workflows/runs/{rid}/state.json"
        raw, err = _read_optional_file(project_root, state_rel, read_bytes_fn=read_bytes_fn)
        if err is not None:
            active.append(rid)
            continue
        if raw is None:
            continue
        try:
            st = load_strict_json_bytes(raw, state_rel)
        except DataContractError:
            active.append(rid)
            continue
        if isinstance(st, dict) and st.get("status") == "paused":
            active.append(rid)
    return active


def _find_active_pending_request(state: Mapping[str, Any]) -> dict[str, Any] | None:
    recovery = state.get("recovery")
    if isinstance(recovery, dict) and recovery.get("status") == "verification_required":
        return None
    execution = state.get("execution")
    if isinstance(execution, dict):
        def _walk_seq(seq: Any) -> dict[str, Any] | None:
            if not isinstance(seq, dict):
                return None
            for node in seq.get("nodes") or ():
                if not isinstance(node, dict) or node.get("phase") == "done":
                    continue
                for child in node.get("children") or ():
                    found = _walk_seq(child)
                    if found is not None:
                        return found
                res = node.get("result")
                if isinstance(res, dict) and res.get("status") == "paused":
                    out = res.get("output")
                    if isinstance(out, dict) and isinstance(out.get("request"), dict):
                        return out["request"]
            return None

        found = _walk_seq(execution.get("sequence"))
        if found is not None:
            return found
    if isinstance(state.get("step_results"), dict):
        for rec in state["step_results"].values():
            if isinstance(rec, dict) and rec.get("status") == "paused":
                out = rec.get("output")
                if isinstance(out, dict) and isinstance(out.get("request"), dict):
                    return out["request"]
    return None


def _extract_bound_authorization_path(pending_req: Mapping[str, Any]) -> tuple[str | None, str | None]:
    raw_auth = pending_req.get("authorization")
    candidate: str | None = None
    if isinstance(raw_auth, str) and raw_auth.strip():
        candidate = raw_auth.strip()
    elif isinstance(raw_auth, Mapping):
        auth_ref = raw_auth.get("authorization_ref")
        if isinstance(auth_ref, str) and auth_ref.strip():
            candidate = auth_ref.strip()
    if candidate is None:
        return None, None
    try:
        return validate_rel_path(candidate), None
    except DataContractError as exc:
        return None, str(exc)


def verify_active_request_binding(
    project_root: Path, *, run_id: str | None, request_id: str | None, actor: str,
    role: str | None, mode: str | None, target_path: str | None = None,
    create: bool = False, read_bytes_fn=None, list_dir_fn=None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Verify read-only that *(run_id, request_id)* binds an active pending Engine request."""
    if not run_id and not request_id:
        active = _find_active_paused_runs(project_root, read_bytes_fn=read_bytes_fn, list_dir_fn=list_dir_fn)
        if active:
            return None, [_violation("MISSING_REQUEST_BINDING", "request_binding", f"Active paused run(s) {active!r} require run_id and request_id.")]
        return None, []
    if not run_id or not request_id:
        return None, [_violation("INVALID_REQUEST_BINDING", "request_binding", "Supply run_id and request_id together.")]
    if any(ch in run_id for ch in ("/", "\\")) or ".." in run_id:
        return None, [_violation("INVALID_REQUEST_BINDING", "run_id", f"Invalid run_id: {run_id!r}.")]
    rel = f".sdd/workflows/runs/{run_id}/state.json"
    try:
        raw = read_bytes_fn(rel) if read_bytes_fn is not None else checked_regular_file(project_root, rel).read_bytes()
        state = load_strict_json_bytes(raw, rel)
    except (OSError, DataContractError, ValueError) as exc:
        return None, [_violation("INVALID_REQUEST_BINDING", rel, f"Cannot read run state for {run_id!r}: {exc}")]
    if not isinstance(state, dict) or state.get("status") != "paused":
        return None, [_violation("INVALID_REQUEST_BINDING", rel, f"Run {run_id!r} is not paused with a pending request.")]
    req = _find_active_pending_request(state)
    if req is None or req.get("request_id") != request_id:
        return None, [_violation("INVALID_REQUEST_BINDING", "request_id", f"Request {request_id!r} is not active for run {run_id!r}.")]
    viols: list[dict[str, str]] = []
    if req.get("kind") != "command":
        _v(viols, "INVALID_REQUEST_BINDING", "request_id", f"Active request {request_id!r} must have kind='command'.")
    if req.get("operation") != actor:
        _v(viols, "INVALID_REQUEST_BINDING", "actor", f"Pending request operation is {req.get('operation')!r}, not {actor!r}.")
    if role and req.get("role") and req.get("role") != role:
        _v(viols, "ROLE_MISMATCH", "role", f"Pending request role is {req.get('role')!r}, not {role!r}.")
    if mode and req.get("mode") and req.get("mode") != mode:
        _v(viols, "MODE_MISMATCH", "mode", f"Pending request mode is {req.get('mode')!r}, not {mode!r}.")
    bound: dict[str, str] = {}
    if isinstance(req.get("input_versions"), Mapping):
        for k, v in req["input_versions"].items():
            if isinstance(k, str) and isinstance(v, str):
                try:
                    bound[validate_rel_path(k)] = v
                except DataContractError:
                    continue
    if actor == "sdd.implement":
        if not bound:
            _v(viols, "MISSING_TARGET_BINDING", target_path or "input_versions", f"Request {request_id!r} lacks input_versions.")
        elif target_path and target_path not in bound:
            _v(viols, "TARGET_PATH_MISMATCH", target_path, f"Target {target_path!r} not in input_versions {sorted(bound)!r}.")
    elif bound and target_path and not create and target_path not in bound:
        _v(viols, "TARGET_PATH_MISMATCH", target_path, f"Target {target_path!r} not in input_versions {sorted(bound)!r}.")
    if viols:
        return None, viols
    return {"state": state, "request": req, "step_base": _base_step_id(str(req.get("step_id") or "")), "bound_inputs": bound}, []


def _resolve_owning_contract_for_uat(
    project_root: Path,
    norm_uat_path: str,
    *,
    uat_doc: Mapping[str, Any] | None,
    read_bytes_fn=None,
    list_dir_fn=None,
) -> tuple[dict[str, Any] | None, str | None, list[dict[str, str]]]:
    violations: list[dict[str, str]] = []
    parent_posix = Path(norm_uat_path).parent.as_posix()
    sibling_rel = "contract.json" if parent_posix in {"", "."} else f"{parent_posix}/contract.json"

    owning_doc: dict[str, Any] | None = None
    owning_state: str | None = None

    raw, err = _read_optional_file(project_root, sibling_rel, read_bytes_fn=read_bytes_fn)
    if err is not None:
        return None, None, [
            _violation(
                "CORRUPT_OWNING_CONTRACT",
                sibling_rel,
                f"Cannot inspect owning sibling contract {sibling_rel!r} before writing UAT: {err}",
            )
        ]
    if raw is not None:
        try:
            doc = load_strict_json_bytes(raw, sibling_rel)
        except DataContractError as exc:
            return None, None, [
                _violation(
                    "CORRUPT_OWNING_CONTRACT",
                    sibling_rel,
                    f"Owning sibling contract {sibling_rel!r} is corrupt: {exc}",
                )
            ]
        if not isinstance(doc, dict):
            return None, None, [
                _violation(
                    "CORRUPT_OWNING_CONTRACT",
                    sibling_rel,
                    f"Owning sibling contract {sibling_rel!r} must be a JSON object.",
                )
            ]
        owning_doc = doc
        st = doc.get("lifecycle_state")
        owning_state = st if isinstance(st, str) else None
        if owning_state in _CONTRACT_IMMUTABLE_STATES:
            return owning_doc, owning_state, []
        if isinstance(uat_doc, Mapping):
            uat_cid = uat_doc.get("contract_id")
            uat_rev = uat_doc.get("contract_revision")
            if isinstance(uat_cid, str) and doc.get("contract_id") and uat_cid != doc.get("contract_id"):
                _v(violations, "CONTRACT_BINDING_MISMATCH", norm_uat_path,
                   f"UAT contract_id {uat_cid!r} does not match sibling contract_id {doc.get('contract_id')!r}.")
            if isinstance(uat_rev, str) and doc.get("revision") and uat_rev != doc.get("revision"):
                _v(violations, "REVISION_MISMATCH", norm_uat_path,
                   f"UAT contract_revision {uat_rev!r} does not match sibling contract revision {doc.get('revision')!r}.")

    parts = norm_uat_path.split("/")
    scan_roots: list[str] = []
    if len(parts) >= 3:
        scan_roots.append("/".join(parts[:-2]))
    if len(parts) >= 2:
        p1 = "/".join(parts[:-1])
        if p1 not in scan_roots:
            scan_roots.append(p1)

    uat_cid = uat_doc.get("contract_id") if isinstance(uat_doc, Mapping) else None
    uat_rev = uat_doc.get("contract_revision") if isinstance(uat_doc, Mapping) else None

    for scan_root in scan_roots:
        for sub in _safe_list_subdirs(project_root, scan_root, list_dir_fn=list_dir_fn):
            peer_rel = f"{scan_root}/{sub}/contract.json"
            if peer_rel == sibling_rel:
                continue
            p_raw, p_err = _read_optional_file(project_root, peer_rel, read_bytes_fn=read_bytes_fn)
            if p_err is not None or p_raw is None:
                continue
            try:
                p_doc = load_strict_json_bytes(p_raw, peer_rel)
            except DataContractError:
                continue
            if not isinstance(p_doc, dict):
                continue
            p_state = p_doc.get("lifecycle_state")
            if p_state not in _CONTRACT_IMMUTABLE_STATES:
                continue
            p_uat = p_doc.get("uat") if isinstance(p_doc.get("uat"), Mapping) else {}
            p_uat_path = p_uat.get("path") if isinstance(p_uat.get("path"), str) else None
            p_digests = p_doc.get("content_digests") if isinstance(p_doc.get("content_digests"), Mapping) else {}
            binds_path = (p_uat_path == norm_uat_path) or (norm_uat_path in p_digests)
            binds_rev = (
                isinstance(uat_cid, str)
                and isinstance(uat_rev, str)
                and p_doc.get("contract_id") == uat_cid
                and p_doc.get("revision") == uat_rev
            )
            if binds_path or binds_rev:
                return p_doc, str(p_state), []

    return owning_doc, owning_state, violations


def _apply_tasks_patch(
    current_doc: dict[str, Any], *, actor: str, mode: str,
    patch: Mapping[str, Any], assigned_tasks: Sequence[str] | None,
) -> tuple[dict[str, Any], list[str], list[dict[str, str]]]:
    viols: list[dict[str, str]] = []
    applied: list[str] = []
    cand = copy.deepcopy(current_doc)
    if not isinstance(patch, Mapping) or not patch:
        return cand, applied, [_violation("INVALID_PATCH", "patch", "Patch must be a non-empty JSON object.")]
    for f in _TASK_FORBIDDEN_RUNTIME_FIELDS.intersection(patch):
        _v(viols, "FIELD_OWNERSHIP_VIOLATION", f"patch.{f}", f"Runtime field {f!r} forbidden in tasks.json.")
    if viols:
        return cand, applied, viols

    if actor == "sdd.tasks":
        if mode not in {"PLAN", "REMEDIATE", "PREREQUISITES"}:
            return cand, applied, [_violation("INVALID_MODE", "mode", f"sdd.tasks mode {mode!r} cannot update tasks.json.")]
        allowed_ops = {"upsert_tasks", "set_phases", "set_verification_coverage", "upsert_research_evidence_planning", "update_context",
            "set_planning_metadata"}
        if bad_ops := sorted(set(patch) - allowed_ops):
            return cand, applied, [_violation("FIELD_OWNERSHIP_VIOLATION", "patch", f"sdd.tasks cannot perform {bad_ops!r}; allowed: {sorted(allowed_ops)}.")]
        if "set_planning_metadata" in patch:
            meta = patch["set_planning_metadata"]
            if not isinstance(meta, dict) or not meta:
                _v(viols, "INVALID_PATCH", "patch.set_planning_metadata", "Must be a non-empty object.")
            elif bad_m := sorted(set(meta) - _TASK_PLANNING_METADATA_FIELDS):
                _v(viols, "FIELD_OWNERSHIP_VIOLATION", "patch.set_planning_metadata", f"Unauthorized metadata {bad_m!r}.")
            else:
                for mk, mv in meta.items():
                    cand[mk] = copy.deepcopy(mv)
                    applied.append(mk)
        if "update_context" in patch:
            cu = patch["update_context"]
            if not isinstance(cu, dict):
                _v(viols, "INVALID_PATCH", "patch.update_context", "Must be an object.")
            elif "kind" in cu and cu["kind"] != cand.get("context", {}).get("kind"):
                _v(viols, "INVALID_PATCH", "patch.update_context.kind", "Cannot change context.kind in place.")
            else:
                cand.setdefault("context", {}).update(copy.deepcopy(cu))
                applied.append("context")
        for key in ("set_phases", "set_verification_coverage"):
            if key in patch:
                field = key[4:]
                if not isinstance(patch[key], list):
                    _v(viols, "INVALID_PATCH", f"patch.{key}", "Must be a list.")
                else:
                    cand[field] = copy.deepcopy(patch[key])
                    applied.append(field)
        if "upsert_tasks" in patch:
            items = patch["upsert_tasks"]
            if not isinstance(items, list) or not items:
                _v(viols, "INVALID_PATCH", "patch.upsert_tasks", "Must be a non-empty list.")
            else:
                tlist: list[dict[str, Any]] = list(cand.get("tasks") or [])
                idx_map = {t["task_id"]: i for i, t in enumerate(tlist) if isinstance(t, dict) and "task_id" in t}
                for idx, ent in enumerate(items):
                    ep = f"patch.upsert_tasks[{idx}]"
                    if not isinstance(ent, dict):
                        _v(viols, "INVALID_PATCH", ep, "Task entry must be an object.")
                        continue
                    if overlap := sorted(_TASK_IMPLEMENT_FIELDS.intersection(ent)):
                        _v(viols, "FIELD_OWNERSHIP_VIOLATION", ep, f"Planner cannot set Implementer field(s) {overlap!r}.")
                        continue
                    if extra := sorted(set(ent) - _TASK_PLANNING_FIELDS):
                        _v(viols, "UNKNOWN_FIELD", ep, f"Unknown planning field(s) {extra!r}.")
                        continue
                    tid = ent.get("task_id")
                    if not isinstance(tid, str) or not tid:
                        _v(viols, "INVALID_ID", f"{ep}.task_id", "task_id must be a non-empty string.")
                        continue
                    if ent.get("task_type") == "BUILD":
                        _v(viols, "RETIRED_TASK_TYPE", f"{ep}.task_type", "Retired task type BUILD is forbidden.")
                        continue
                    if tid in idx_map:
                        ex = tlist[idx_map[tid]]
                        if ex.get("status") == "COMPLETED":
                            _v(viols, "IMMUTABLE_COMPLETED_TASK", f"{ep}.{tid}", f"Cannot rewrite completed task {tid!r}.")
                            continue
                        upd = copy.deepcopy(ex)
                        for k, v in ent.items():
                            upd[k] = copy.deepcopy(v)
                        upd["status"] = ex["status"]
                        upd["verified_evidence_refs"] = list(ex.get("verified_evidence_refs") or [])
                        for pk in ("research_conclusion", "verified_conditions"):
                            if pk in ex:
                                upd[pk] = copy.deepcopy(ex[pk])
                        tlist[idx_map[tid]] = upd
                    else:
                        if ent.get("task_type") == "UAT":
                            _v(viols, "FORBIDDEN_UAT_TASK", f"{ep}.task_type", f"Cannot add UAT task {tid!r}.")
                            continue
                        nt = copy.deepcopy(ent)
                        nt.setdefault("mode", None)
                        nt["status"], nt["verified_evidence_refs"], nt["research_conclusion"] = "PENDING", [], None
                        if ent.get("task_type") == "RESEARCH":
                            nt.setdefault("verified_conditions", {})
                        idx_map[tid] = len(tlist)
                        tlist.append(nt)
                    applied.append(f"tasks.{tid}")
                cand["tasks"] = tlist
        if "upsert_research_evidence_planning" in patch:
            re_items = patch["upsert_research_evidence_planning"]
            if not isinstance(re_items, list):
                _v(viols, "INVALID_PATCH", "patch.upsert_research_evidence_planning", "Must be a list.")
            else:
                elist: list[dict[str, Any]] = list(cand.get("research_evidence") or [])
                emap = {e["entry_id"]: i for i, e in enumerate(elist) if isinstance(e, dict) and "entry_id" in e}
                for idx, ent in enumerate(re_items):
                    ep = f"patch.upsert_research_evidence_planning[{idx}]"
                    if not isinstance(ent, dict):
                        _v(viols, "INVALID_PATCH", ep, "Entry must be an object.")
                        continue
                    if "verified_citation" in ent:
                        _v(viols, "FIELD_OWNERSHIP_VIOLATION", f"{ep}.verified_citation", "Planner cannot modify verified_citation.")
                        continue
                    eid = ent.get("entry_id")
                    if not isinstance(eid, str) or not eid:
                        _v(viols, "INVALID_ID", f"{ep}.entry_id", "Missing entry_id.")
                        continue
                    merged = copy.deepcopy(ent)
                    merged["verified_citation"] = elist[emap[eid]].get("verified_citation") if eid in emap else None
                    if eid in emap:
                        elist[emap[eid]] = merged
                    else:
                        emap[eid] = len(elist)
                        elist.append(merged)
                    applied.append(f"research_evidence.{eid}.planning_citation")
                cand["research_evidence"] = elist
        return cand, applied, viols

    if actor == "sdd.implement":
        if mode != "EXECUTE":
            return cand, applied, [_violation("INVALID_MODE", "mode", f"sdd.implement mode {mode!r} cannot update tasks.json.")]
        assigned_set = {t.strip() for t in (assigned_tasks or ()) if isinstance(t, str) and t.strip()}
        if not assigned_set:
            return cand, applied, [_violation("EMPTY_TASK_ASSIGNMENT", "assigned_tasks", "Non-empty assigned_tasks required.")]
        if bad_ops := sorted(set(patch) - {"mark_task_status", "update_research_evidence_verified"}):
            return cand, applied, [_violation("FIELD_OWNERSHIP_VIOLATION", "patch", f"Implementer cannot perform {bad_ops!r}; allowed: ['mark_task_status', 'update_research_evidence_verified'].")]
        by_id = {t["task_id"]: t for t in (cand.get("tasks") or []) if isinstance(t, dict) and "task_id" in t}
        if "mark_task_status" in patch:
            upds = [patch["mark_task_status"]] if isinstance(patch["mark_task_status"], dict) else patch["mark_task_status"]
            if not isinstance(upds, list) or not upds:
                _v(viols, "INVALID_PATCH", "patch.mark_task_status", "Must be a non-empty list or object.")
            else:
                ok_keys = {"task_id", "status", "append_evidence_refs", "research_conclusion", "verified_conditions"}
                for idx, u in enumerate(upds):
                    up = f"patch.mark_task_status[{idx}]"
                    if not isinstance(u, dict):
                        _v(viols, "INVALID_PATCH", up, "Update entry must be an object.")
                        continue
                    if dis := sorted(set(u) - ok_keys):
                        _v(viols, "FIELD_OWNERSHIP_VIOLATION", up, f"Implementer cannot modify {dis!r}.")
                        continue
                    tid = u.get("task_id")
                    if not isinstance(tid, str) or tid not in by_id:
                        _v(viols, "TASK_NOT_FOUND", f"{up}.task_id", f"Task {tid!r} not found.")
                        continue
                    if tid not in assigned_set:
                        _v(viols, "OUT_OF_AUTHORIZED_SCOPE", f"{up}.task_id", f"Task {tid!r} outside assigned_tasks.")
                        continue
                    tgt = by_id[tid]
                    if "status" in u:
                        if u["status"] not in {"PENDING", "COMPLETED"}:
                            _v(viols, "SCHEMA_ENUM_ERROR", f"{up}.status", f"Invalid status {u['status']!r}.")
                        else:
                            tgt["status"] = u["status"]
                            applied.append(f"tasks.{tid}.status")
                    if "append_evidence_refs" in u:
                        ra = u["append_evidence_refs"]
                        if not isinstance(ra, list) or not all(isinstance(r, str) and r.strip() for r in ra):
                            _v(viols, "INVALID_PATCH", f"{up}.append_evidence_refs", "Must be a list of strings.")
                        else:
                            tgt["verified_evidence_refs"] = list(dict.fromkeys([*(tgt.get("verified_evidence_refs") or []), *ra]))
                            applied.append(f"tasks.{tid}.verified_evidence_refs")
                    for rk in ("research_conclusion", "verified_conditions"):
                        if rk in u:
                            if tgt.get("task_type") != "RESEARCH":
                                _v(viols, "FIELD_OWNERSHIP_VIOLATION", f"{up}.{rk}", f"{rk} is RESEARCH-only.")
                            elif rk == "verified_conditions" and u[rk] is not None and (not isinstance(u[rk],
                                dict) or not all(isinstance(k, str) and isinstance(v, bool) for k, v in u[rk].items())):
                                _v(viols, "INVALID_PATCH", f"{up}.{rk}", "Must map strings to booleans.")
                            else:
                                tgt[rk] = copy.deepcopy(u[rk])
                                applied.append(f"tasks.{tid}.{rk}")
        if "update_research_evidence_verified" in patch:
            ru = [patch["update_research_evidence_verified"]] if isinstance(patch["update_research_evidence_verified"],
                dict) else patch["update_research_evidence_verified"]
            if not isinstance(ru, list) or not ru:
                _v(viols, "INVALID_PATCH", "patch.update_research_evidence_verified", "Must be a non-empty list or object.")
            else:
                eby = {e["entry_id"]: e for e in (cand.get("research_evidence") or ()) if isinstance(e, dict) and "entry_id" in e}
                for idx, u in enumerate(ru):
                    up = f"patch.update_research_evidence_verified[{idx}]"
                    if not isinstance(u, dict) or set(u) != {"entry_id", "verified_citation"}:
                        _v(viols, "FIELD_OWNERSHIP_VIOLATION", up, "Only entry_id and verified_citation allowed.")
                        continue
                    eid = u["entry_id"]
                    if eid not in eby:
                        _v(viols, "ID_NOT_FOUND", f"{up}.entry_id", f"Research evidence {eid!r} not found.")
                        continue
                    ent = eby[eid]
                    if not (set(ent.get("consumers") or ()) & assigned_set) and ent.get("research_ref") not in assigned_set:
                        _v(viols, "OUT_OF_AUTHORIZED_SCOPE", f"{up}.entry_id", f"Research evidence {eid!r} unrelated to assigned_tasks.")
                        continue
                    ent["verified_citation"] = u["verified_citation"]
                    applied.append(f"research_evidence.{eid}.verified_citation")
        return cand, applied, viols
    return cand, applied, [_violation("OWNERSHIP_VIOLATION", "actor", f"Actor {actor!r} cannot update tasks.json.")]


def _apply_uat_patch(
    current_doc: dict[str, Any],
    *,
    actor: str,
    mode: str,
    patch: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str], list[dict[str, str]]]:
    violations: list[dict[str, str]] = []
    applied_fields: list[str] = []
    candidate = copy.deepcopy(current_doc)

    if actor != "sdd.specify" or mode not in {"AUTHOR", "CLARIFY"}:
        return candidate, applied_fields, [
            _violation(
                "UAT_EXPECTATION_WRITE_VIOLATION",
                "actor",
                f"Only sdd.specify (AUTHOR/CLARIFY) may write uat.json, not {actor!r} ({mode!r}).",
            )
        ]
    if not isinstance(patch, Mapping) or not patch:
        return candidate, applied_fields, [_violation("INVALID_PATCH", "patch", "Patch must be a non-empty JSON object.")]

    for forbidden in _FORBIDDEN_UAT_FIELDS.intersection(patch):
        _v(violations, "UAT_CONTAINS_EXECUTION_STATE", f"patch.{forbidden}",
           f"Forbidden execution/signoff field {forbidden!r}.")
    allowed_ops = {"upsert_scenarios", "remove_scenarios"}
    unknown = sorted(set(patch.keys()) - allowed_ops)
    if unknown:
        _v(violations, "UNKNOWN_FIELD", "patch", f"Unsupported UAT patch key(s) {unknown!r}.")
    if violations:
        return candidate, applied_fields, violations

    scenarios = list(candidate.get("scenarios") or [])
    idx_by_id = {s["uat_id"]: i for i, s in enumerate(scenarios) if isinstance(s, dict) and "uat_id" in s}

    if "upsert_scenarios" in patch:
        items = patch["upsert_scenarios"]
        if not isinstance(items, list) or not items:
            _v(violations, "INVALID_PATCH", "patch.upsert_scenarios", "upsert_scenarios must be a non-empty list.")
        else:
            for idx, sc in enumerate(items):
                sp = f"patch.upsert_scenarios[{idx}]"
                if not isinstance(sc, dict):
                    _v(violations, "INVALID_PATCH", sp, "Scenario must be an object.")
                    continue
                for forbidden in _FORBIDDEN_UAT_FIELDS.intersection(sc):
                    _v(violations, "UAT_CONTAINS_EXECUTION_STATE", f"{sp}.{forbidden}",
                       f"Scenario must not declare {forbidden!r}.")
                uid = sc.get("uat_id")
                if not isinstance(uid, str) or not uid:
                    _v(violations, "INVALID_ID", f"{sp}.uat_id", "Missing uat_id.")
                    continue
                if uid in idx_by_id:
                    scenarios[idx_by_id[uid]] = copy.deepcopy(sc)
                else:
                    idx_by_id[uid] = len(scenarios)
                    scenarios.append(copy.deepcopy(sc))
                applied_fields.append(f"scenarios.{uid}")

    if "remove_scenarios" in patch:
        to_remove = patch["remove_scenarios"]
        if not isinstance(to_remove, list) or not all(isinstance(x, str) for x in to_remove):
            _v(violations, "INVALID_PATCH", "patch.remove_scenarios", "remove_scenarios must be a list of UAT IDs.")
        else:
            rem_set = set(to_remove)
            scenarios = [s for s in scenarios if s.get("uat_id") not in rem_set]
            for uid in sorted(rem_set):
                applied_fields.append(f"scenarios.-{uid}")

    candidate["scenarios"] = scenarios
    return candidate, applied_fields, violations


def _apply_contract_patch(
    current_doc: dict[str, Any],
    *,
    actor: str,
    mode: str,
    patch: Mapping[str, Any],
    freeze_verified: bool = False,
) -> tuple[dict[str, Any], list[str], list[dict[str, str]]]:
    violations: list[dict[str, str]] = []
    applied_fields: list[str] = []
    candidate = copy.deepcopy(current_doc)

    cur_state = candidate.get("lifecycle_state")
    if cur_state in _CONTRACT_IMMUTABLE_STATES:
        return candidate, applied_fields, [
            _violation(
                "IMMUTABLE_APPROVED_REVISION",
                "lifecycle_state",
                f"Contract in state {cur_state!r} is immutable and cannot be modified in place.",
            )
        ]

    if actor == "sdd.specify" and mode == "AUTHOR":
        allowed_fields = _CONTRACT_AUTHOR_ALLOWED_FIELDS
    elif actor == "sdd.specify" and mode == "CLARIFY":
        allowed_fields = _CONTRACT_AUTHOR_ALLOWED_FIELDS
    else:
        return candidate, applied_fields, [
            _violation("OWNERSHIP_VIOLATION", "actor", f"Actor {actor!r} ({mode!r}) cannot update contract.json.")
        ]

    if not isinstance(patch, Mapping) or not patch:
        return candidate, applied_fields, [_violation("INVALID_PATCH", "patch", "Patch must be a non-empty JSON object.")]

    if "spec_path" in patch or "ids" in patch:
        return candidate, applied_fields, [
            _violation("FORBIDDEN_FIELD", "patch", "Legacy fields 'spec_path' and manual 'ids' are forbidden in contract.json v2.0.")
        ]

    disallowed = sorted(set(patch.keys()) - allowed_fields)
    if disallowed:
        return candidate, applied_fields, [
            _violation(
                "FIELD_OWNERSHIP_VIOLATION",
                "patch",
                f"Actor {actor!r} ({mode!r}) cannot modify contract field(s) {disallowed!r}.",
            )
        ]

    if "lifecycle_state" in patch:
        new_state = patch["lifecycle_state"]
        if new_state == "APPROVED":
            if not freeze_verified:
                return candidate, applied_fields, [
                    _violation(
                        "MISSING_HUMAN_APPROVAL",
                        "lifecycle_state",
                        "Transitioning contract.json to APPROVED requires an active Gate 2 finalization request and verified signed Gate 2 binding.",
                    )
                ]
            if set(patch.keys()) != {"lifecycle_state"}:
                extra_freeze_fields = sorted(set(patch.keys()) - {"lifecycle_state"})
                return candidate, applied_fields, [
                    _violation(
                        "FIELD_OWNERSHIP_VIOLATION",
                        "patch",
                        f"Contract freeze transition may only set 'lifecycle_state', not mutate reviewed field(s) {extra_freeze_fields!r}.",
                    )
                ]

    for key, value in patch.items():
        if key == "clarifications" and isinstance(value, list):
            existing_c = list(candidate.get("clarifications") or [])
            seen_c = {json.dumps(item, sort_keys=True, ensure_ascii=True) for item in existing_c}
            for item in value:
                sig = json.dumps(item, sort_keys=True, ensure_ascii=True)
                if sig not in seen_c:
                    existing_c.append(copy.deepcopy(item))
                    seen_c.add(sig)
            candidate["clarifications"] = existing_c
        else:
            candidate[key] = copy.deepcopy(value)
        applied_fields.append(key)

    return candidate, applied_fields, violations


def _acceptance_field(actor: str, mode: str, patch: Mapping[str, Any]) -> tuple[str | None, str]:
    if not isinstance(patch, Mapping) or not patch:
        return None, "uat_rounds"
    if actor == "sdd.bug" and mode == "TRIAGE":
        if set(patch) <= {"round_id", "findings", "triage_findings"} and ({"findings", "triage_findings"} & set(patch)):
            return "findings", "triage_findings"
        if set(patch) == {"rounds"}:
            return "findings", "triage_findings"
    elif actor == "sdd.implement" and mode == "EXECUTE":
        if set(patch) <= {"round_id", "repair_verifications"} and "repair_verifications" in patch:
            return "repair_verifications", "repair_verifications"
        if set(patch) == {"rounds"}:
            return "repair_verifications", "repair_verifications"
    return None, "uat_rounds"


def _apply_acceptance_patch(
    cur_doc: dict[str, Any], *, actor: str, mode: str, patch: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str], list[dict[str, str]]]:
    target_key, _ = _acceptance_field(actor, mode, patch)
    if target_key is None:
        return cur_doc, [], [_violation("FIELD_OWNERSHIP_VIOLATION", "patch", f"{actor!r} ({mode!r}) cannot modify those acceptance.json fields.")]
    cand = copy.deepcopy(cur_doc)
    rounds = cand.get("rounds")
    if not isinstance(rounds, list) or not rounds:
        return cur_doc, [], [_violation("INVALID_PATCH", "rounds", "acceptance.json has no existing rounds.")]
    if "rounds" in patch:
        nr = patch["rounds"]
        if not isinstance(nr, list) or len(nr) != len(rounds):
            return cur_doc, [], [_violation("FIELD_OWNERSHIP_VIOLATION", "rounds", "Only append to existing round entries is permitted.")]
        changed = False
        for old_r, new_r in zip(rounds, nr, strict=True):
            if not isinstance(new_r, dict) or set(old_r) != set(new_r):
                return cur_doc, [], [_violation("FIELD_OWNERSHIP_VIOLATION", "rounds", "Cannot add, remove, or alter round fields.")]
            for k, old_v in old_r.items():
                if k == target_key:
                    nv = new_r[k]
                    if not isinstance(nv, list) or nv[: len(old_v)] != old_v or not all(isinstance(x, dict) for x in nv[len(old_v) :]):
                        return cur_doc, [], [_violation("FIELD_OWNERSHIP_VIOLATION", k, f"{k} is append-only.")]
                    changed = changed or len(nv) > len(old_v)
                elif new_r[k] != old_v:
                    return cur_doc, [], [_violation("FIELD_OWNERSHIP_VIOLATION", k, f"Engine-owned field {k!r} cannot be modified.")]
        if not changed:
            return cur_doc, [], [_violation("INVALID_PATCH", target_key, f"No new {target_key} entries to append.")]
        cand["rounds"] = copy.deepcopy(nr)
        return cand, [target_key], []
    raw_items = patch.get(target_key) if target_key in patch else patch.get("triage_findings")
    if not isinstance(raw_items, list) or not raw_items or not all(isinstance(x, dict) for x in raw_items):
        return cur_doc, [], [_violation("INVALID_PATCH", target_key, f"{target_key} must be a non-empty list of objects.")]
    rid = patch.get("round_id")
    if rid is None:
        idx = len(rounds) - 1
    else:
        idx = next((i for i, r in enumerate(rounds) if isinstance(r, dict) and r.get("round_id") == rid), -1)
        if idx < 0:
            return cur_doc, [], [_violation("INVALID_PATCH", "round_id", f"Round {rid!r} not found in acceptance.json.")]
    rounds[idx].setdefault(target_key, []).extend(copy.deepcopy(raw_items))
    return cand, [target_key], []


def prepare_controlled_update(
    project_root: Path, *, artifact_kind: str, rel_path: str, current_raw: bytes | None,
    actor: str, role: str | None, mode: str | None, patch: Mapping[str, Any],
    expected_digest: str | None = None, expected_revision: int | str | None = None,
    create: bool = False, assigned_tasks: Sequence[str] | None = None,
    run_id: str | None = None, request_id: str | None = None,
    authorization_path: str | None = None, gate_id: str | None = None,
    read_bytes_fn=None, list_dir_fn=None, list_files_fn=None,
) -> dict[str, Any]:
    """Validate authority, concurrency token, patch, schema, and domain rules; return candidate bytes."""
    del gate_id
    try:
        import contract_check as cc
    except ImportError:
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import contract_check as cc

    def err(code: str, field: str, msg: str, path: str = str(rel_path)) -> dict[str, Any]:
        return {"valid": False, "path": path, "violations": [_violation(code, field, msg)]}

    if artifact_kind not in SCHEMA_FILES:
        return err("INVALID_ARTIFACT_KIND", "artifact_kind", f"Unknown artifact_kind {artifact_kind!r}.")
    if artifact_kind not in WRITABLE_ARTIFACT_KINDS:
        return err("OWNERSHIP_VIOLATION", str(rel_path), f"Artifact kind {artifact_kind!r} is not agent-writable.")
    if artifact_kind == "acceptance" and create:
        return err("OWNERSHIP_VIOLATION", str(rel_path), "Only workflow-engine may create acceptance.json.")
    try:
        norm = validate_rel_path(rel_path)
    except DataContractError as exc:
        return err("INVALID_PATH", str(rel_path), str(exc))
    if not norm.lower().endswith(".json"):
        return err("LEGACY_DATA_PROTOCOL", norm, f"Structured JSON path required, not {norm!r}.", norm)
    if artifact_kind == "contract" and not create and isinstance(patch, Mapping) and patch.get("lifecycle_state") == "APPROVED":
        return err("ENGINE_FREEZE_REQUIRED", "lifecycle_state", "Contract freeze is owned exclusively by Engine Gate.", norm)

    roles_raw = cc.load_roles_raw(project_root) or {}
    eff_mode = mode if mode is not None else ((roles_raw.get("commands") or {}).get(actor) or {}).get("default_mode")
    req_ctx, req_viols = verify_active_request_binding(
        project_root, run_id=run_id, request_id=request_id, actor=actor, role=role, mode=eff_mode,
        target_path=norm, create=create, read_bytes_fn=read_bytes_fn, list_dir_fn=list_dir_fn,
    )
    if req_viols:
        return {"valid": False, "path": norm, "violations": req_viols}

    eff_assigned = list(assigned_tasks) if assigned_tasks is not None else None
    eff_auth, bound_scope = authorization_path, ()
    if req_ctx is not None:
        preq = req_ctx["request"]
        if actor == "sdd.implement":
            eng = [t.strip() for t in (preq.get("assignment") or ()) if isinstance(t, str) and t.strip()] if isinstance(preq.get("assignment"),
                list) else []
            if not eng:
                return err("MISSING_ENGINE_ASSIGNMENT", "assignment", f"Request {request_id!r} lacks Engine assignment.", norm)
            if assigned_tasks is not None:
                cl = [t.strip() for t in assigned_tasks if isinstance(t, str) and t.strip()]
                if not cl or not set(cl).issubset(set(eng)):
                    return err("ASSIGNMENT_MISMATCH", "assigned_tasks", f"assigned_tasks {cl!r} != Engine {eng!r}.", norm)
                eff_assigned = cl
            else:
                eff_assigned = eng
        bref, berr = _extract_bound_authorization_path(preq)
        if berr is not None:
            return err("AUTHORIZATION_BINDING_MISMATCH", "authorization", berr, norm)
        if bref is not None:
            if authorization_path is not None:
                try:
                    if validate_rel_path(authorization_path) != bref:
                        return err("AUTHORIZATION_BINDING_MISMATCH", "authorization", f"Authorization {authorization_path!r} != {bref!r}.", norm)
                except DataContractError as exc:
                    return err("AUTHORIZATION_BINDING_MISMATCH", "authorization", str(exc), norm)
            eff_auth = bref
            if isinstance(preq.get("scope"), list):
                bound_scope = tuple(s.strip() for s in preq["scope"] if isinstance(s, str) and s.strip())

    cur_doc: dict[str, Any] | None = None
    prev_digest = sha256_bytes(current_raw) if current_raw is not None else None
    if current_raw is not None and not create:
        try:
            pc = load_strict_json_bytes(current_raw, norm)
        except DataContractError as exc:
            return err("CORRUPT_ARTIFACT", norm, str(exc), norm)
        if not isinstance(pc, dict):
            return err("CORRUPT_ARTIFACT", norm, "Artifact must be a JSON object.", norm)
        cur_doc = pc

    owning_state: str | None = cur_doc.get("lifecycle_state") if (artifact_kind == "contract" and isinstance(cur_doc,
        dict) and isinstance(cur_doc.get("lifecycle_state"), str)) else None
    if artifact_kind == "uat":
        owning_doc, owning_state, ov = _resolve_owning_contract_for_uat(project_root, norm, uat_doc=(patch if create and isinstance(patch, Mapping) else cur_doc),
            read_bytes_fn=read_bytes_fn, list_dir_fn=list_dir_fn)
        if ov:
            return {"valid": False, "path": norm, "violations": ov}

    governing = artifact_kind == "governance"
    if governing:
        if norm != cc.GOVERNANCE_PATH or actor != "sdd.govern" or eff_mode != "APPLY" or create:
            return err("OWNERSHIP_VIOLATION", norm, "Only sdd.govern APPLY updates the installed charter.", norm)
        if not eff_auth or (req_ctx and not bref):
            return err("MISSING_GOVERNANCE_DECISION", norm, "Use the decision bound to the pending APPLY request.", norm)
    own_op = "append" if artifact_kind == "acceptance" else "write"
    own_field = _acceptance_field(actor, str(eff_mode or ""), patch)[1] if artifact_kind == "acceptance" else None
    own = cc.check_ownership(
        cc.load_ownership_matrix(project_root), actor=actor, path=norm, operation=own_op,
        artifact_kind=_OWNERSHIP_ARTIFACT_MAP[artifact_kind], field=own_field, contract_state=owning_state,
        role=role, mode=eff_mode, has_assignment=bool(eff_assigned) if actor == "sdd.implement" else None,
        roles_registry=roles_raw, human_approved=bool(governing and eff_auth),
    )
    if not own["valid"]:
        return {"valid": False, "path": norm, "violations": list(own["violations"])}

    if eff_auth:
        try:
            na = validate_rel_path(eff_auth)
            araw = read_bytes_fn(na) if read_bytes_fn is not None else checked_regular_file(project_root, na).read_bytes()
            adoc = load_strict_json_bytes(araw, na)
        except (OSError, DataContractError, ValueError) as exc:
            return err("MISSING_AUTHORIZATION", eff_auth, str(exc), norm)
        if governing:
            errors = cc.governance_approval_errors(project_root, adoc, na)
            if errors:
                return {"valid": False, "path": norm, "violations": errors}
        prereqs = _load_authorization_prerequisites(project_root, na, adoc, state=req_ctx["state"] if req_ctx else None, read_bytes_fn=read_bytes_fn,
            list_files_fn=list_files_fn)
        ares = cc.verify_authorization(project_root, adoc, prerequisites=prereqs, requested_scope=bound_scope)
        if not ares["valid"]:
            return {"valid": False, "path": norm, "violations": list(ares["violations"])}

    finalize = False
    if artifact_kind == "tasks" and actor == "sdd.tasks" and "finalize" in patch:
        patch = dict(patch)
        finalize = patch.pop("finalize")
        if not isinstance(finalize, bool):
            return err("INVALID_PATCH", "finalize", "Expected a boolean.", norm)
    if create:
        if current_raw is not None:
            return err("CONFLICT_ALREADY_EXISTS", norm, f"{norm!r} already exists.", norm)
        cv: list[dict[str, str]] = []
        if artifact_kind == "tasks":
            if actor != "sdd.tasks":
                _v(cv, "OWNERSHIP_VIOLATION", norm, f"Only sdd.tasks may create tasks.json, not {actor!r}.")
            elif isinstance(patch.get("tasks"), list):
                for idx, e in enumerate(patch["tasks"]):
                    if isinstance(e, dict):
                        if e.get("task_type") == "BUILD":
                            _v(cv, "RETIRED_TASK_TYPE", f"$.tasks[{idx}].task_type", "Retired task type BUILD forbidden.")
                        elif e.get("task_type") == "UAT":
                            _v(cv, "FORBIDDEN_UAT_TASK", f"$.tasks[{idx}].task_type", "New tasks.json cannot create UAT tasks.")
                        if e.get("status") not in (None, "PENDING"):
                            _v(cv, "FIELD_OWNERSHIP_VIOLATION", f"$.tasks[{idx}].status", "Planner cannot pre-mark COMPLETED.")
                        if e.get("verified_evidence_refs"):
                            _v(cv, "FIELD_OWNERSHIP_VIOLATION", f"$.tasks[{idx}].verified_evidence_refs", "Planner cannot set verified_evidence_refs.")
        elif artifact_kind == "uat" and (actor != "sdd.specify" or eff_mode != "AUTHOR"):
            _v(cv, "UAT_EXPECTATION_WRITE_VIOLATION", norm, f"Only sdd.specify (AUTHOR) may create uat.json, not {actor!r}.")
        elif artifact_kind == "contract":
            if actor != "sdd.specify" or eff_mode != "AUTHOR":
                _v(cv, "OWNERSHIP_VIOLATION", norm, f"Only sdd.specify (AUTHOR) may create contract.json, not {actor!r}.")
            elif patch.get("lifecycle_state") == "APPROVED":
                _v(cv, "MISSING_HUMAN_APPROVAL", "lifecycle_state", "Cannot create contract.json directly in APPROVED state.")
        if cv:
            return {"valid": False, "path": norm, "violations": cv}
        cand, prev_digest, applied = copy.deepcopy(dict(patch)), None, sorted(patch.keys())
    else:
        if current_raw is None or cur_doc is None or prev_digest is None:
            return err("MISSING_ARTIFACT", norm, f"{norm!r} does not exist.", norm)
        if artifact_kind != "tasks":
            if not isinstance(expected_digest, str) or not expected_digest.strip():
                return err("MISSING_CONCURRENCY_TOKEN", norm, f"Mutable {artifact_kind} updates require expected_digest.", norm)
        elif expected_digest is None and expected_revision is None:
            return err("MISSING_CONCURRENCY_TOKEN", norm, "Controlled update requires expected_digest or expected_revision.", norm)
        if expected_digest is not None and expected_digest != prev_digest:
            return err("CONFLICT_STALE_VERSION", norm, f"Stale expected_digest {expected_digest!r}; live is {prev_digest!r}.", norm)
        if expected_revision is not None:
            lrev = cur_doc.get("contract_revision") if artifact_kind == "uat" else cur_doc.get("revision")
            if lrev != expected_revision:
                return err("CONFLICT_STALE_VERSION", norm, f"Stale expected_revision {expected_revision!r}; live is {lrev!r}.", norm)
        if artifact_kind == "tasks":
            cand, applied, pv = _apply_tasks_patch(cur_doc, actor=actor, mode=str(eff_mode or ""), patch=patch, assigned_tasks=eff_assigned)
            if pv:
                return {"valid": False, "path": norm, "violations": pv}
            if cand != cur_doc:
                cand["revision"] = int(cur_doc.get("revision", 1)) + 1
        elif artifact_kind == "uat":
            cand, applied, pv = _apply_uat_patch(cur_doc, actor=actor, mode=str(eff_mode or ""), patch=patch)
            if pv:
                return {"valid": False, "path": norm, "violations": pv}
        elif artifact_kind == "contract":
            cand, applied, pv = _apply_contract_patch(cur_doc, actor=actor, mode=str(eff_mode or ""), patch=patch, freeze_verified=False)
            if pv:
                return {"valid": False, "path": norm, "violations": pv}
        elif governing:
            live = cc.check_engineering_governance(project_root)
            if not live["valid"] or live["status"] not in {"UNRATIFIED", "RATIFIED"}:
                return err("INVALID_GOVERNANCE_BASELINE", norm, f"Repair the current charter: {live['reasons']}", norm)
            target = adoc["target"]
            errors = cc.validate_governance_policy(project_root, patch)
            if errors:
                return {"valid": False, "path": norm, "violations": errors}
            if target["version"] != patch["version"] or target["governance_digest"] != cc.governance_digest(patch):
                return err("GOVERNANCE_CONTENT_MISMATCH", na, "Apply the exact policy reviewed by the human.", norm)
            if live["usable"] and cur_doc["approved_decisions"][-1] == na:
                cand, applied = cur_doc, []
            else:
                if target["baseline_fingerprint"] != live["fingerprint"]:
                    return err("GOVERNANCE_BASELINE_CHANGED", na, "Re-propose against the current baseline.", norm)
                if any(r["decision"] == adoc["decision_id"] for r in live["decisions"]):
                    return err("DUPLICATE_GOVERNANCE_DECISION", na, "This decision is already applied.", norm)
                cand = cc.governance_policy(patch)
                cand["ratified_at"] = cur_doc.get("ratified_at") or adoc["decided_at"]
                cand["updated_at"] = adoc["decided_at"]
                cand["approved_decisions"] = [*cur_doc.get("approved_decisions", []), na]
                cand["delivery_phase"]["decided_by_decision_id"] = adoc["decision_id"]
                applied = sorted(k for k in cand if cand[k] != cur_doc.get(k))
        elif artifact_kind == "acceptance":
            cand, applied, pv = _apply_acceptance_patch(cur_doc, actor=actor, mode=str(eff_mode or ""), patch=patch)
            if pv:
                return {"valid": False, "path": norm, "violations": pv}
        else:
            if not isinstance(patch, Mapping) or not patch:
                return err("INVALID_PATCH", "patch", "Patch must be a non-empty JSON object.", norm)
            if fm := sorted({"schema_version", "artifact"}.intersection(patch)):
                return err("FIELD_OWNERSHIP_VIOLATION", "patch", f"Cannot modify {fm!r} in place.", norm)
            cand = copy.deepcopy(cur_doc)
            cand.update({k: copy.deepcopy(v) for k, v in patch.items()})
            applied = sorted(patch.keys())

    if sv := (refactor_errors(project_root, norm, cand) if artifact_kind == "refactor"
              else validate_schema(cand, load_contract_schema(project_root, artifact_kind))):
        return {"valid": False, "path": norm, "violations": sv}
    dv: list[dict[str, str]] = []
    if artifact_kind == "tasks":
        dv.extend(cc.check_tasks_document(project_root, norm, cand, mode="graph", check_refs=actor == "sdd.tasks",
                                          finalize=finalize, authorization_ref=eff_auth)["violations"])
    elif artifact_kind == "uat" and owning_doc:
        ids = derive_contract_ids(owning_doc)
        cc._check_json_uat(
            cand, path_label=norm, contract_id=owning_doc["contract_id"], revision=owning_doc["revision"],
            contract_ids=ids, proto_anchors=ids["prototype_anchors"],
            proto_applicable=owning_doc.get("prototype", {}).get("applicability") == "REQUIRED",
            violations=dv, project_root=project_root,
        )
    elif artifact_kind == "uat":
        seen: set[str] = set()
        for idx, sc in enumerate(cand.get("scenarios") or ()):
            uid = sc.get("uat_id")
            if uid in seen:
                _v(dv, "DUPLICATE_UAT_ID", f"$.scenarios[{idx}].uat_id", f"Duplicate UAT ID {uid!r}.")
            else:
                seen.add(uid)
    elif artifact_kind == "contract":
        dv.extend(cc.validate_contract(project_root, cand, contract_path=norm, verify_digests=cand.get("lifecycle_state") == "APPROVED")["violations"])
    if dv:
        return {"valid": False, "path": norm, "violations": dv}
    if not governing:
        admission = cc.check_engineering_governance(project_root, require_ratified=True)
        if not admission["usable"]:
            return {"path": norm, **admission}
    cbytes = canonical_json_bytes(cand)
    return {
        "valid": True, "artifact": artifact_kind, "path": norm,
        "changed": current_raw is None or cbytes != current_raw,
        "revision": cand.get("revision"), "previous_digest": prev_digest,
        "digest": sha256_bytes(cbytes), "applied_fields": applied,
        "candidate_bytes": cbytes, "violations": [],
    }


@contextmanager
def _standalone_exclusive_lock(project_root: Path, lock_rel: str) -> Iterator[None]:
    norm = validate_rel_path(lock_rel)
    resolved_root, lock_path = _ensure_in_root_parent(project_root, norm)

    with ExitStack() as stack:
        if sys.platform == "win32":
            import msvcrt

            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
            fd = os.open(str(lock_path), flags, 0o600)
            stack.callback(os.close, fd)
            st_post = lock_path.lstat()
            if _is_symlink_or_reparse_stat(st_post) or not stat.S_ISREG(st_post.st_mode):
                raise DataContractError(f"Linked or non-regular lock file is not allowed: {norm}")
            try:
                lock_path.resolve().relative_to(resolved_root)
            except ValueError as exc:
                raise DataContractError(f"Lock file escapes project root: {norm}") from exc
            while True:
                os.lseek(fd, 0, os.SEEK_SET)
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EDEADLK):
                        raise
                    time.sleep(0.05)

            def _unlock() -> None:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

            stack.callback(_unlock)
        else:
            import fcntl

            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(str(lock_path), flags, 0o600)
            stack.callback(os.close, fd)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise DataContractError(f"Expected regular lock file: {norm}")
            fcntl.flock(fd, fcntl.LOCK_EX)
            stack.callback(fcntl.flock, fd, fcntl.LOCK_UN)
        yield


def _standalone_atomic_write(project_root: Path, rel_path: str, content: bytes) -> None:
    norm = validate_rel_path(rel_path)
    _, target = _ensure_in_root_parent(project_root, norm)

    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
        tmp_path.chmod(0o644)
        os.replace(tmp_path, target)
    finally:
        tmp_path.unlink(missing_ok=True)


def standalone_read_artifact(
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
    """Read and project an artifact by ID in standalone script mode (single file read)."""
    expected_art = _ARTIFACT_EXPECTED_TYPE.get(artifact_kind)
    if expected_art is None:
        return {"valid": False, "violations": [_violation("INVALID_ARTIFACT_KIND", "artifact_kind", f"Unknown artifact_kind {artifact_kind!r}.")]}
    defaults = {"domain-rules": ".sdd/contracts/domain-rules.json", "governance": ".sdd/governance.json"}
    try:
        effective_rel = rel_path or defaults.get(artifact_kind, rel_path)
        norm = validate_rel_path(effective_rel)
        if artifact_kind == "governance" and norm == ".sdd/governance.json":
            from contract_check import check_engineering_governance

            return check_engineering_governance(project_root, require_present=True, include_document=True)
        if artifact_kind == "domain-rules" and not (project_root / norm).exists():
            repo_contracts = Path(__file__).resolve().parents[2] / "contracts"
            raw = checked_regular_file(repo_contracts, "domain-rules.json").read_bytes()
        else:
            raw = checked_regular_file(project_root, norm).read_bytes()
        loaded = load_artifact_from_bytes(norm, raw, expected_artifact=expected_art)
    except (OSError, DataContractError) as exc:
        return {"valid": False, "path": str(rel_path), "violations": [_violation("ARTIFACT_READ_ERROR", str(rel_path), str(exc))]}

    if artifact_kind == "domain-rules":
        return project_domain_rules_document(loaded, project_root=project_root, domain_ids=domain_ids, requirement_types=requirement_types)
    if artifact_kind == "tasks":
        return project_tasks_document(loaded, project_root=project_root, task_ids=ids, include_dependencies=include_dependencies,
            authorized_refs=authorized_refs, excluded_refs=excluded_refs)
    if artifact_kind == "uat":
        return project_uat_document(loaded, project_root=project_root, uat_ids=ids, requirement_refs=requirement_refs, prototype_refs=prototype_refs)
    if artifact_kind == "contract":
        return project_contract_document(loaded, project_root=project_root, story_ids=story_ids, req_ids=req_ids, sc_ids=sc_ids,
            obligation_ids=obligation_ids, anchors=anchors, scope_ids=scope_ids, domain_ids=domain_ids, include_summary=include_summary)
    if (err := _schema_guard(project_root, artifact_kind, expected_art, loaded)) is not None:
        return err
    return {"valid": True, "path": norm, "artifact": expected_art, "digest": loaded.digest, "data": loaded.doc, "violations": []}


def standalone_update_artifact(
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
) -> dict[str, Any]:
    """Perform a locked, validated, atomic field-level update in standalone script mode."""
    try:
        norm = validate_rel_path(rel_path)
    except DataContractError as exc:
        return {"valid": False, "path": str(rel_path), "violations": [_violation("INVALID_PATH", str(rel_path), str(exc))]}

    if not norm.lower().endswith(".json"):
        return {
            "valid": False,
            "path": norm,
            "violations": [_violation("LEGACY_DATA_PROTOCOL", norm, f"Structured JSON path required, got {norm!r}.")],
        }

    lock_rel = artifact_lock_relpath(norm)
    try:
        with _standalone_exclusive_lock(project_root, lock_rel):
            current_raw, read_err = _read_optional_file(project_root, norm)
            if read_err is not None:
                return {"valid": False, "path": norm, "violations": [_violation("ARTIFACT_READ_ERROR", norm, read_err)]}

            prepared = prepare_controlled_update(
                project_root,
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
                gate_id=None,
            )
            if not prepared["valid"]:
                return prepared

            candidate_bytes = prepared.pop("candidate_bytes")
            if prepared["changed"]:
                try:
                    _standalone_atomic_write(project_root, norm, candidate_bytes)
                except (OSError, DataContractError) as exc:
                    return {
                        "valid": False,
                        "path": norm,
                        "violations": [_violation("WRITE_FAILED", norm, str(exc))],
                    }
            return prepared
    except (OSError, DataContractError) as exc:
        return {
            "valid": False,
            "path": norm,
            "violations": [_violation("WRITE_FAILED", lock_rel, str(exc))],
        }
