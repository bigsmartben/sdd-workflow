"""Versioned JSON data contract loading, JSON Schema validation, by-ID projection, and controlled updates.

Stdlib-only module so installed project scripts execute cleanly under
``uv run --no-project --python ">=3.11" python -X utf8`` without third-party
dependencies. Core wraps these pure validation, projection, and patch functions
with :class:`sdd_workflow.file_helper.FileHelper` for scoped locking and atomic
replacement.
"""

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

DATA_CONTRACT_VERSION = 2
TASKS_SCHEMA_VERSION = "1.0"
UAT_SCHEMA_VERSION = "1.0"
CONTRACT_SCHEMA_VERSION = "2.0"
DOMAIN_RULES_SCHEMA_VERSION = "1.0"

JSON_DATA_TEMPLATES = frozenset({"spec-template", "uat-template", "tasks-template"})
LEGACY_MARKDOWN_DATA_FILES = frozenset({"spec.md", "uat.md", "tasks.md"})

SCHEMA_FILES: dict[str, str] = {
    "tasks": "tasks.schema.json",
    "uat": "uat-expectation.schema.json",
    "contract": "requirement-contract.schema.json",
    "domain-rules": "domain-rules.schema.json",
}
WRITABLE_ARTIFACT_KINDS = frozenset({"tasks", "uat", "contract"})

TEMPLATE_EXPECTED_ARTIFACTS: dict[str, tuple[str, str]] = {
    "tasks-template": ("tasks", TASKS_SCHEMA_VERSION),
    "uat-template": ("uat-expectation", UAT_SCHEMA_VERSION),
    "spec-template": ("requirement-contract", CONTRACT_SCHEMA_VERSION),
}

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
_FREEZE_FINALIZATION_GATE_RULES: dict[str, dict[str, tuple[str, str, str | None]]] = {
    "finalize-review": {
        "review-prototype": ("confirm-prototype", "prototype_review", "REQUIRED"),
        "review-spec-summary": ("confirm-spec", "spec_review_summary", "NOT_APPLICABLE"),
    },
    "record-reapproval-after-reverify": {
        "reapprove-after-reverify": ("confirm-spec", "review_reapproval", None),
    },
    "record-upstream-reapproval": {
        "upstream-reapprove-prototype": ("confirm-prototype", "upstream_prototype_reapproval", "REQUIRED"),
        "upstream-reapprove-spec": ("confirm-spec", "upstream_spec_reapproval", "NOT_APPLICABLE"),
    },
}
_CONTRACT_CLARIFY_ALLOWED_FIELDS = frozenset(
    {
        "summary",
        "stories",
        "requirements",
        "success_criteria",
        "entities",
        "edge_cases",
        "assumptions",
        "clarifications",
        "open_decisions",
    }
)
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


def _is_symlink_or_reparse_stat(info: os.stat_result) -> bool:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(
        stat.S_ISLNK(info.st_mode)
        or (reparse_flag and (getattr(info, "st_file_attributes", 0) & reparse_flag))
    )


def _is_symlink_or_reparse(path: Path) -> bool:
    return _is_symlink_or_reparse_stat(path.lstat())


def _ensure_in_root_parent(project_root: Path, norm_rel: str) -> tuple[Path, Path]:
    """Validate every ancestor and containment inside *project_root* before creating any directory."""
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


# -- Stdlib Draft 2020-12 JSON Schema Validator ---------------------------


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
        violations.append(
            _violation("FORBIDDEN_FIELD", path, f"Field at {path} is explicitly forbidden by schema.")
        )
        return violations
    if not isinstance(schema, dict):
        return violations

    if "type" in schema:
        expected_types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_matches_type(instance, t) for t in expected_types):
            violations.append(
                _violation(
                    "SCHEMA_TYPE_ERROR",
                    path,
                    f"Expected type {expected_types!r} at {path}, got {type(instance).__name__}.",
                )
            )
            return violations

    if "const" in schema and not _json_equal(instance, schema["const"]):
        code = "UNSUPPORTED_CONTRACT_VERSION" if path.endswith(".schema_version") else "SCHEMA_CONST_ERROR"
        violations.append(
            _violation(
                code,
                path,
                f"Expected constant {schema['const']!r} at {path}, got {instance!r}.",
            )
        )

    if "enum" in schema:
        allowed = schema["enum"]
        if not any(_json_equal(instance, item) for item in allowed):
            violations.append(
                _violation(
                    "SCHEMA_ENUM_ERROR",
                    path,
                    f"Value {instance!r} at {path} is not in allowed enum {allowed!r}.",
                )
            )

    if isinstance(instance, str):
        min_len = schema.get("minLength")
        if isinstance(min_len, int) and len(instance) < min_len:
            violations.append(
                _violation(
                    "SCHEMA_CONSTRAINT_ERROR",
                    path,
                    f"String at {path} must have length >= {min_len}.",
                )
            )
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and re.search(pattern, instance) is None:
            violations.append(
                _violation(
                    "SCHEMA_PATTERN_ERROR",
                    path,
                    f"String {instance!r} at {path} does not match pattern {pattern!r}.",
                )
            )

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        minimum = schema.get("minimum")
        if isinstance(minimum, (int, float)) and instance < minimum:
            violations.append(
                _violation("SCHEMA_CONSTRAINT_ERROR", path, f"Number {instance} at {path} must be >= {minimum}.")
            )
        maximum = schema.get("maximum")
        if isinstance(maximum, (int, float)) and instance > maximum:
            violations.append(
                _violation("SCHEMA_CONSTRAINT_ERROR", path, f"Number {instance} at {path} must be <= {maximum}.")
            )

    if isinstance(instance, list):
        min_items = schema.get("minItems")
        if isinstance(min_items, int) and len(instance) < min_items:
            violations.append(
                _violation(
                    "SCHEMA_CONSTRAINT_ERROR",
                    path,
                    f"Array at {path} must contain at least {min_items} item(s).",
                )
            )
        if schema.get("uniqueItems") is True:
            seen_items: set[str] = set()
            for idx, item in enumerate(instance):
                key = json.dumps(item, sort_keys=True, ensure_ascii=True)
                if key in seen_items:
                    violations.append(
                        _violation(
                            "DUPLICATE_ITEM",
                            f"{path}[{idx}]",
                            f"Duplicate item {item!r} in array at {path}.",
                        )
                    )
                else:
                    seen_items.add(key)
        item_schema = schema.get("items")
        if item_schema is not None:
            for idx, item in enumerate(instance):
                violations.extend(validate_schema(item, item_schema, f"{path}[{idx}]"))

    if isinstance(instance, dict):
        min_props = schema.get("minProperties")
        if isinstance(min_props, int) and len(instance) < min_props:
            violations.append(
                _violation(
                    "SCHEMA_CONSTRAINT_ERROR",
                    path,
                    f"Object at {path} must have at least {min_props} property(ies).",
                )
            )
        for req in schema.get("required", ()):
            if req not in instance:
                violations.append(
                    _violation(
                        "MISSING_REQUIRED_FIELD",
                        f"{path}.{req}",
                        f"Missing required field {req!r} at {path}.",
                    )
                )
        props = schema.get("properties")
        props_map = props if isinstance(props, dict) else {}
        addl = schema.get("additionalProperties", True)
        for key, val in instance.items():
            child_path = f"{path}.{key}"
            if key in props_map:
                violations.extend(validate_schema(val, props_map[key], child_path))
            elif addl is False:
                violations.append(
                    _violation(
                        "UNKNOWN_FIELD",
                        child_path,
                        f"Unknown property {key!r} is not allowed at {path}.",
                    )
                )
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
    if doc.get("artifact") != expected_artifact:
        raise DataContractError(
            f"Template '{template_name}' must declare artifact={expected_artifact!r}, "
            f"got {doc.get('artifact')!r}."
        )
    if doc.get("schema_version") != expected_version:
        raise DataContractError(
            f"Template '{template_name}' must declare schema_version={expected_version!r}, "
            f"got {doc.get('schema_version')!r}."
        )


# -- Derived Contract & Task Indexes --------------------------------------


def derive_contract_ids(
    contract_doc: Mapping[str, Any],
    uat_doc: Mapping[str, Any] | None = None,
) -> dict[str, set[str]]:
    """Derive all stable IDs from canonical contract objects (zero hand-duplicated ID sets)."""
    stories = {
        s["story_id"]
        for s in (contract_doc.get("stories") or ())
        if isinstance(s, dict) and isinstance(s.get("story_id"), str) and s["story_id"]
    }
    requirements = {
        r["req_id"]
        for r in (contract_doc.get("requirements") or ())
        if isinstance(r, dict) and isinstance(r.get("req_id"), str) and r["req_id"]
    }
    retained_behaviors = {
        r["req_id"]
        for r in (contract_doc.get("requirements") or ())
        if isinstance(r, dict) and r.get("retained") is True and isinstance(r.get("req_id"), str) and r["req_id"]
    }
    success_criteria = {
        sc["sc_id"]
        for sc in (contract_doc.get("success_criteria") or ())
        if isinstance(sc, dict) and isinstance(sc.get("sc_id"), str) and sc["sc_id"]
    }
    obligations = {
        ob["obligation_id"]
        for ob in (contract_doc.get("delivery_obligations") or ())
        if isinstance(ob, dict) and isinstance(ob.get("obligation_id"), str) and ob["obligation_id"]
    }
    proto = contract_doc.get("prototype")
    anchors: set[str] = set()
    if isinstance(proto, dict) and proto.get("applicability") == "REQUIRED":
        for item in proto.get("anchors") or ():
            if isinstance(item, dict) and isinstance(item.get("anchor"), str) and item["anchor"]:
                anchors.add(item["anchor"])
            elif isinstance(item, str) and item:
                anchors.add(item)
    uats: set[str] = set()
    if isinstance(uat_doc, Mapping):
        for sc in uat_doc.get("scenarios") or ():
            if isinstance(sc, dict) and isinstance(sc.get("uat_id"), str) and sc["uat_id"]:
                uats.add(sc["uat_id"])
    scope_items = {
        s["scope_id"]
        for s in (contract_doc.get("scope_items") or ())
        if isinstance(s, dict) and isinstance(s.get("scope_id"), str) and s["scope_id"]
    }
    cross_domain_conditions = {
        c["condition_id"]
        for c in (contract_doc.get("cross_domain_conditions") or ())
        if isinstance(c, dict) and isinstance(c.get("condition_id"), str) and c["condition_id"]
    }
    open_decisions = {
        d["decision_id"]
        for d in (contract_doc.get("open_decisions") or ())
        if isinstance(d, dict) and isinstance(d.get("decision_id"), str) and d["decision_id"]
    }
    clarifications = {
        c["clarification_id"]
        for c in (contract_doc.get("clarifications") or ())
        if isinstance(c, dict) and isinstance(c.get("clarification_id"), str) and c["clarification_id"]
    }
    return {
        "stories": stories,
        "requirements": requirements,
        "retained_behaviors": retained_behaviors,
        "success_criteria": success_criteria,
        "obligations": obligations,
        "prototype_anchors": anchors,
        "uats": uats,
        "scope_items": scope_items,
        "cross_domain_conditions": cross_domain_conditions,
        "open_decisions": open_decisions,
        "clarifications": clarifications,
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


# -- By-ID Read Projections -----------------------------------------------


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
    schema = load_contract_schema(project_root, "tasks")
    schema_violations = validate_schema(loaded.doc, schema)
    if schema_violations:
        return {
            "valid": False,
            "artifact": "tasks",
            "path": loaded.rel_path,
            "violations": schema_violations,
        }

    all_tasks: list[dict[str, Any]] = list(loaded.doc.get("tasks") or [])
    by_id: dict[str, dict[str, Any]] = {}
    dup_violations: list[dict[str, str]] = []
    for idx, t in enumerate(all_tasks):
        tid = t["task_id"]
        if tid in by_id:
            dup_violations.append(_violation("DUPLICATE_ID", f"$.tasks[{idx}].task_id", f"Duplicate task_id {tid!r}."))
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
                missing_violations.append(
                    _violation("TASK_NOT_FOUND", f"$.tasks.{tid}", f"Requested task_id {tid!r} not found in {loaded.rel_path}.")
                )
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
            missing_violations.append(
                _violation("OUT_OF_AUTHORIZED_SCOPE", f"$.tasks.{tid}", f"Task {tid!r} intersects excluded_refs.")
            )
        elif enforce_auth and not (refs & auth_set):
            missing_violations.append(
                _violation("OUT_OF_AUTHORIZED_SCOPE", f"$.tasks.{tid}", f"Task {tid!r} is outside authorized_refs.")
            )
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
    projected_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    payload["metrics"] = {
        "total_tasks": len(all_tasks),
        "returned_tasks": len(selected_tasks),
        "returned_dependencies": len(dep_summaries),
        "disk_bytes_read": len(loaded.raw),
        "projected_bytes": projected_bytes,
    }
    return payload


def _task_planning_projection(task: Mapping[str, Any]) -> dict[str, Any]:
    """Extract only planning-owned fields of a task for QA review digest binding."""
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
    """Compute a deterministic SHA-256 over tasks.json planning surface only.

    Explicitly excludes root ``revision``, ``tasks[].status``,
    ``tasks[].verified_evidence_refs``, ``tasks[].research_conclusion``,
    ``tasks[].verified_conditions``, and ``research_evidence[].verified_citation``
    so execution-only status/evidence updates never invalidate a QA TASK_REVIEW.
    """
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
    schema = load_contract_schema(project_root, "uat")
    schema_violations = validate_schema(loaded.doc, schema)
    if schema_violations:
        return {
            "valid": False,
            "artifact": "uat-expectation",
            "path": loaded.rel_path,
            "violations": schema_violations,
        }

    scenarios: list[dict[str, Any]] = list(loaded.doc.get("scenarios") or [])
    by_id: dict[str, dict[str, Any]] = {}
    dup_violations: list[dict[str, str]] = []
    for idx, sc in enumerate(scenarios):
        uid = sc["uat_id"]
        if uid in by_id:
            dup_violations.append(_violation("DUPLICATE_UAT_ID", f"$.scenarios[{idx}].uat_id", f"Duplicate uat_id {uid!r}."))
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
                missing_violations.append(
                    _violation("UAT_NOT_FOUND", f"$.scenarios.{uid}", f"Requested uat_id {uid!r} not found in {loaded.rel_path}.")
                )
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
    projected_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    payload["metrics"] = {
        "total_scenarios": len(scenarios),
        "returned_scenarios": len(selected),
        "disk_bytes_read": len(loaded.raw),
        "projected_bytes": projected_bytes,
    }
    return payload


def project_domain_rules_document(
    loaded: LoadedArtifactBytes,
    *,
    project_root: Path | None = None,
    domain_ids: Sequence[str] | None = None,
    requirement_types: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Return a validated, on-demand projection of ``contracts/domain-rules.json`` by domain/type."""
    schema = load_contract_schema(project_root, "domain-rules")
    schema_violations = validate_schema(loaded.doc, schema)
    if schema_violations:
        return {
            "valid": False,
            "artifact": "domain-rules-catalog",
            "path": loaded.rel_path,
            "violations": schema_violations,
        }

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
                missing.append(
                    _violation("DOMAIN_NOT_FOUND", f"$.domains.{did}", f"Unknown domain_id {did!r} in domain-rules catalog.")
                )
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
                missing.append(
                    _violation("REQUIREMENT_TYPE_NOT_FOUND", f"$.requirement_types.{rt}", f"Unknown requirement_type {rt!r}.")
                )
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
    projected_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    payload["metrics"] = {
        "total_domains": len(all_domains),
        "returned_domains": len(selected_domains),
        "returned_cross_domain_rules": len(selected_xdom),
        "disk_bytes_read": len(loaded.raw),
        "projected_bytes": projected_bytes,
    }
    return payload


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
    schema = load_contract_schema(project_root, "contract")
    schema_violations = validate_schema(loaded.doc, schema)
    if schema_violations:
        return {
            "valid": False,
            "artifact": "requirement-contract",
            "path": loaded.rel_path,
            "violations": schema_violations,
        }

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
                missing.append(_violation("ID_NOT_FOUND", f"$.{section}.{item_id}", f"{item_id!r} not found in {section}."))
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
                missing.append(_violation("ID_NOT_FOUND", f"$.prototype.anchors.{anc}", f"Anchor {anc!r} not found."))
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

    projected_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    payload["metrics"] = {
        "disk_bytes_read": len(loaded.raw),
        "projected_bytes": projected_bytes,
    }
    return payload


# -- Request Binding, Owning Contract Resolution & Controlled Patch Engine --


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


def _safe_list_subdirs(
    project_root: Path,
    rel_dir: str,
    *,
    list_dir_fn=None,
) -> list[str]:
    """Return sorted immediate subdirectory names under *rel_dir* without following symlinks."""
    if list_dir_fn is not None:
        return list(list_dir_fn(rel_dir))
    norm = validate_rel_path(rel_dir)
    current = project_root
    try:
        if _is_symlink_or_reparse(current):
            return []
        resolved_root = project_root.resolve()
        for part in norm.split("/"):
            current = current / part
            st = current.lstat()
            if _is_symlink_or_reparse_stat(st) or not stat.S_ISDIR(st.st_mode):
                return []
            current.resolve().relative_to(resolved_root)
        out: list[str] = []
        with os.scandir(current) as it:
            for entry in it:
                child = current / entry.name
                try:
                    cst = child.lstat()
                except OSError:
                    continue
                if _is_symlink_or_reparse_stat(cst) or not stat.S_ISDIR(cst.st_mode):
                    continue
                try:
                    child.resolve().relative_to(resolved_root)
                except ValueError:
                    continue
                out.append(entry.name)
        return sorted(out)
    except (OSError, ValueError):
        return []


def _safe_list_json_files(
    project_root: Path,
    rel_dir: str,
    *,
    list_files_fn=None,
) -> list[str]:
    """Return sorted project-relative *.json file paths directly inside *rel_dir* without following symlinks."""
    if list_files_fn is not None:
        return list(list_files_fn(rel_dir))
    norm = "" if rel_dir in {"", "."} else validate_rel_path(rel_dir)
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
                if not entry.name.lower().endswith(".json"):
                    continue
                child = current / entry.name
                try:
                    cst = child.lstat()
                except OSError:
                    continue
                if _is_symlink_or_reparse_stat(cst) or not stat.S_ISREG(cst.st_mode):
                    continue
                try:
                    child.resolve().relative_to(resolved_root)
                except ValueError:
                    continue
                out.append(f"{norm}/{entry.name}" if norm else entry.name)
        return sorted(out)
    except (OSError, ValueError):
        return []


def _load_authorization_prerequisites(
    project_root: Path,
    norm_auth_path: str,
    auth_doc: Mapping[str, Any],
    *,
    state: Mapping[str, Any] | None = None,
    read_bytes_fn=None,
    list_files_fn=None,
) -> tuple[dict[str, Any], ...]:
    """Load real prerequisite DEC JSON records declared by *auth_doc* for live verification."""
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
    """Return ``(bytes, None)`` if present, ``(None, None)`` if missing, or ``(None, err)`` if unsafe/unreadable."""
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
    """Return run IDs of any active paused (or unreadable-state) workflow runs in the project."""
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
    """Locate the single active pending step request in a paused run checkpoint."""
    recovery = state.get("recovery")
    if isinstance(recovery, dict) and recovery.get("status") == "verification_required":
        return None
    execution = state.get("execution")
    if isinstance(execution, dict):
        # Depth-first in execution order (matching active_step: first unfinished leaf)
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


def _find_completed_gate_record(
    state: Mapping[str, Any], gate_id: str
) -> tuple[str | None, dict[str, Any] | None]:
    """Return ``(occurrence_step_id, decision_record)`` for a completed gate with *gate_id*."""
    def _extract(rec: Any, fallback_step_id: str | None = None) -> tuple[str | None, dict[str, Any] | None]:
        if not isinstance(rec, dict) or rec.get("type") != "gate" or rec.get("status") != "completed":
            return None, None
        out = rec.get("output")
        if not isinstance(out, dict):
            return None, None
        decisions = out.get("decisions")
        if isinstance(decisions, list):
            for entry in reversed(decisions):
                if isinstance(entry, dict) and entry.get("gate_id") == gate_id:
                    step_id = fallback_step_id or (
                        entry.get("step_id") if isinstance(entry.get("step_id"), str) else None
                    )
                    return step_id, dict(entry)
        if out.get("gate_id") == gate_id:
            synthesized: dict[str, Any] = {
                "gate_id": gate_id,
                "choice": out.get("choice"),
                "question": out.get("message"),
            }
            for key in ("prompt_digest", "binding", "binding_digest", "provenance"):
                if key in out:
                    synthesized[key] = out[key]
            return fallback_step_id, synthesized
        return None, None

    # Prefer step_results first because qualified loop keys carry the exact occurrence step_id
    step_results = state.get("step_results")
    if isinstance(step_results, dict):
        best: tuple[str | None, dict[str, Any] | None] = (None, None)
        for key, rec in step_results.items():
            sid, found = _extract(rec, key if isinstance(key, str) else None)
            if found is not None:
                # Prefer qualified loop key (contains ':') when both alias and qualified exist
                if best[1] is None or (isinstance(sid, str) and ":" in sid):
                    best = (sid, found)
        if best[1] is not None:
            return best

    execution = state.get("execution")
    if isinstance(execution, dict):
        stack: list[Any] = [execution.get("sequence")]
        while stack:
            seq = stack.pop()
            if not isinstance(seq, dict):
                continue
            for node in seq.get("nodes") or ():
                if not isinstance(node, dict):
                    continue
                sid, found = _extract(node.get("result"))
                if found is not None:
                    return sid, found
                children = node.get("children")
                if isinstance(children, list):
                    stack.extend(children)
    return None, None


def _extract_bound_authorization_path(pending_req: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """Extract normalized authorization DEC path from a pending Engine request, if bound."""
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
    project_root: Path,
    *,
    run_id: str | None,
    request_id: str | None,
    actor: str,
    role: str | None,
    mode: str | None,
    target_path: str | None = None,
    create: bool = False,
    is_freeze_transition: bool = False,
    read_bytes_fn=None,
    list_dir_fn=None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Verify read-only that *(run_id, request_id)* binds an active pending Engine request.

    Never silently treats omitted IDs as a valid active-run write when an active paused
    workflow run exists in the project. Preserves non-workflow standalone calls only when
    no active paused workflow run exists (and never for contract freeze transitions).
    """
    if not run_id and not request_id:
        if is_freeze_transition:
            return None, [
                _violation(
                    "MISSING_HUMAN_APPROVAL",
                    "request_binding",
                    "Freezing contract.json to APPROVED requires an active Gate 2 finalization workflow request (--run-id and --request-id).",
                )
            ]
        active_runs = _find_active_paused_runs(
            project_root, read_bytes_fn=read_bytes_fn, list_dir_fn=list_dir_fn
        )
        if active_runs:
            return None, [
                _violation(
                    "MISSING_REQUEST_BINDING",
                    "request_binding",
                    f"Active paused workflow run(s) {active_runs!r} exist; workflow-driven writes must supply both run_id and request_id bound to the pending Engine request.",
                )
            ]
        return None, []

    if not run_id or not request_id:
        return None, [
            _violation(
                "INVALID_REQUEST_BINDING",
                "request_binding",
                "Both run_id and request_id must be supplied together to bind an active workflow request.",
            )
        ]
    if "/" in run_id or "\\" in run_id or ".." in run_id:
        return None, [_violation("INVALID_REQUEST_BINDING", "run_id", f"Invalid run_id: {run_id!r}.")]
    rel = f".sdd/workflows/runs/{run_id}/state.json"
    try:
        if read_bytes_fn is not None:
            raw = read_bytes_fn(rel)
        else:
            raw = checked_regular_file(project_root, rel).read_bytes()
        state = load_strict_json_bytes(raw, rel)
    except (OSError, DataContractError, ValueError) as exc:
        return None, [_violation("INVALID_REQUEST_BINDING", rel, f"Cannot read run state for {run_id!r}: {exc}")]
    if not isinstance(state, dict) or state.get("status") != "paused":
        return None, [
            _violation(
                "INVALID_REQUEST_BINDING",
                rel,
                f"Run {run_id!r} is not currently paused with an active pending request.",
            )
        ]

    pending_req = _find_active_pending_request(state)
    if pending_req is None or pending_req.get("request_id") != request_id:
        return None, [
            _violation(
                "INVALID_REQUEST_BINDING",
                "request_id",
                f"Request {request_id!r} is not the active pending request for run {run_id!r}.",
            )
        ]

    violations: list[dict[str, str]] = []
    req_kind = pending_req.get("kind")
    step_base = _base_step_id(str(pending_req.get("step_id") or ""))

    if is_freeze_transition:
        if req_kind != "prompt" or step_base not in _FREEZE_FINALIZATION_GATE_RULES:
            violations.append(
                _violation(
                    "INVALID_REQUEST_BINDING",
                    "request_id",
                    f"Active request step {pending_req.get('step_id')!r} (kind={req_kind!r}) is not a Gate 2 freeze-finalization step.",
                )
            )
    else:
        if req_kind != "command":
            violations.append(
                _violation(
                    "INVALID_REQUEST_BINDING",
                    "request_id",
                    f"Active request {request_id!r} has kind={req_kind!r}; non-freeze writes require a matching command request.",
                )
            )
        if pending_req.get("operation") != actor:
            violations.append(
                _violation(
                    "INVALID_REQUEST_BINDING",
                    "actor",
                    f"Pending request operation is {pending_req.get('operation')!r}, not {actor!r}.",
                )
            )
        if role and pending_req.get("role") and pending_req.get("role") != role:
            violations.append(
                _violation(
                    "ROLE_MISMATCH",
                    "role",
                    f"Pending request role is {pending_req.get('role')!r}, not {role!r}.",
                )
            )
        if mode and pending_req.get("mode") and pending_req.get("mode") != mode:
            violations.append(
                _violation(
                    "MODE_MISMATCH",
                    "mode",
                    f"Pending request mode is {pending_req.get('mode')!r}, not {mode!r}.",
                )
            )

    # Validate Engine target path binding (`input_versions`)
    raw_inputs = pending_req.get("input_versions")
    bound_inputs: dict[str, str] = {}
    if isinstance(raw_inputs, Mapping):
        for k, v in raw_inputs.items():
            if isinstance(k, str) and isinstance(v, str):
                try:
                    bound_inputs[validate_rel_path(k)] = v
                except DataContractError:
                    continue

    if actor == "sdd.implement" and not is_freeze_transition:
        if not bound_inputs:
            violations.append(
                _violation(
                    "MISSING_TARGET_BINDING",
                    target_path or "input_versions",
                    f"Active sdd.implement request {request_id!r} lacks Engine input_versions target binding.",
                )
            )
        elif target_path and target_path not in bound_inputs:
            violations.append(
                _violation(
                    "TARGET_PATH_MISMATCH",
                    target_path,
                    f"Target artifact {target_path!r} is not bound in active request input_versions {sorted(bound_inputs)!r}.",
                )
            )
    elif bound_inputs and target_path and not create and not is_freeze_transition:
        if target_path not in bound_inputs:
            violations.append(
                _violation(
                    "TARGET_PATH_MISMATCH",
                    target_path,
                    f"Target artifact {target_path!r} is not bound in active request input_versions {sorted(bound_inputs)!r}.",
                )
            )

    if violations:
        return None, violations
    return {
        "state": state,
        "request": pending_req,
        "step_base": step_base,
        "bound_inputs": bound_inputs,
    }, []


def _resolve_owning_contract_for_uat(
    project_root: Path,
    norm_uat_path: str,
    *,
    uat_doc: Mapping[str, Any] | None,
    read_bytes_fn=None,
    list_dir_fn=None,
) -> tuple[dict[str, Any] | None, str | None, list[dict[str, str]]]:
    """Resolve owning contract state for *norm_uat_path* via sibling and peer revision bindings."""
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
                violations.append(
                    _violation(
                        "CONTRACT_BINDING_MISMATCH",
                        norm_uat_path,
                        f"UAT contract_id {uat_cid!r} does not match sibling contract_id {doc.get('contract_id')!r}.",
                    )
                )
            if isinstance(uat_rev, str) and doc.get("revision") and uat_rev != doc.get("revision"):
                violations.append(
                    _violation(
                        "REVISION_MISMATCH",
                        norm_uat_path,
                        f"UAT contract_revision {uat_rev!r} does not match sibling contract revision {doc.get('revision')!r}.",
                    )
                )

    # Also check peer revision directories under the same feature folder (e.g. specs/<feature>/v*/contract.json)
    # so an immutable revision binding this UAT path or (contract_id, revision) cannot be bypassed.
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


def _verify_freeze_gate2_binding(
    project_root: Path,
    cc: Any,
    *,
    run_id: str,
    step_base: str,
    state: Mapping[str, Any],
    gate_id: str | None,
    norm_contract_path: str,
    current_doc: Mapping[str, Any],
    previous_digest: str,
    read_bytes_fn=None,
    verify_gate_attestation_fn=None,
) -> list[dict[str, str]]:
    """Verify signed #87 Gate 2 provenance and draft/revision/digest binding before freezing contract.json."""
    if not isinstance(gate_id, str) or not gate_id.strip():
        return [
            _violation(
                "MISSING_GATE_RECORD",
                "gate_id",
                "Transitioning contract.json to APPROVED requires --gate-id referencing the verified signed Gate 2 decision.",
            )
        ]
    gate_id = gate_id.strip()
    allowed_gates = _FREEZE_FINALIZATION_GATE_RULES.get(step_base) or {}
    if not allowed_gates:
        return [
            _violation(
                "INVALID_REQUEST_BINDING",
                "request_id",
                f"Active step {step_base!r} is not authorized to freeze contract.json.",
            )
        ]

    occ_step_id, gate_record = _find_completed_gate_record(state, gate_id)
    if gate_record is None:
        return [
            _violation(
                "GATE_RECORD_NOT_FOUND",
                "gate_id",
                f"Completed Gate 2 record {gate_id!r} was not found in run {run_id!r} checkpoint.",
            )
        ]

    gate_step_raw = (
        occ_step_id
        or (gate_record.get("step_id") if isinstance(gate_record.get("step_id"), str) else "")
    )
    gate_step_base = _base_step_id(gate_step_raw)
    if gate_step_base not in allowed_gates:
        return [
            _violation(
                "GATE_BINDING_MISMATCH",
                "gate_id",
                f"Gate {gate_id!r} belongs to step {gate_step_raw!r}, which cannot authorize freeze during {step_base!r} (expected one of {sorted(allowed_gates)}).",
            )
        ]

    expected_choice, expected_stage, expected_proto = allowed_gates[gate_step_base]

    # Reuse #87 Engine gate provenance & record validator
    verified_gate, gate_violations = cc._verify_gate_record_binding(
        project_root,
        gate_decision=gate_record,
        run_id=run_id,
        require_provenance=True,
        expected_choices=(expected_choice,),
        contract_path=norm_contract_path,
    )
    if gate_violations or verified_gate is None:
        return list(gate_violations) or [
            _violation("UNVERIFIED_GATE_PROVENANCE", "gate_id", f"Gate {gate_id!r} failed provenance validation.")
        ]

    violations: list[dict[str, str]] = []
    binding = verified_gate.get("binding")
    if not isinstance(binding, dict):
        return [
            _violation(
                "GATE_BINDING_MISMATCH",
                "gate_decision.binding",
                f"Gate 2 record {gate_id!r} is missing its structured contract binding.",
            )
        ]

    if binding.get("stage") != expected_stage:
        violations.append(
            _violation(
                "GATE_BINDING_MISMATCH",
                "gate_decision.binding.stage",
                f"Gate 2 stage {binding.get('stage')!r} does not match expected {expected_stage!r}.",
            )
        )

    bound_contract = binding.get("contract_path")
    if not isinstance(bound_contract, str) or not bound_contract.strip():
        violations.append(
            _violation(
                "GATE_BINDING_MISMATCH",
                "gate_decision.binding.contract_path",
                f"Gate 2 record {gate_id!r} does not bind a contract_path.",
            )
        )
    else:
        try:
            norm_bound_contract = validate_rel_path(bound_contract.strip())
        except DataContractError as exc:
            violations.append(_violation("GATE_BINDING_MISMATCH", "gate_decision.binding.contract_path", str(exc)))
        else:
            if norm_bound_contract != norm_contract_path:
                violations.append(
                    _violation(
                        "GATE_BINDING_MISMATCH",
                        "gate_decision.binding.contract_path",
                        f"Gate 2 bound contract_path {norm_bound_contract!r}, not target {norm_contract_path!r}.",
                    )
                )

    bound_rev = binding.get("contract_revision")
    cur_rev = current_doc.get("revision")
    if not isinstance(bound_rev, str) or not bound_rev.strip() or bound_rev.strip() != cur_rev:
        violations.append(
            _violation(
                "VERSION_MISMATCH",
                "gate_decision.binding.contract_revision",
                f"Gate 2 bound revision {bound_rev!r}, not current contract revision {cur_rev!r}.",
            )
        )

    # Verify binding_digest integrity
    expected_binding_digest = sha256_bytes(_compact_canonical_json_bytes(binding))
    persisted_binding_digest = verified_gate.get("binding_digest")
    prov = verified_gate.get("provenance") if isinstance(verified_gate.get("provenance"), dict) else {}
    if persisted_binding_digest != expected_binding_digest or prov.get("binding_digest") != expected_binding_digest:
        violations.append(
            _violation(
                "STALE_GATE_DIGEST",
                "gate_decision.binding_digest",
                f"Gate 2 binding_digest does not match canonical digest of persisted binding for {gate_id!r}.",
            )
        )

    # Require exact reviewed draft contract_digest and external content_digests on EVERY freeze-capable Gate 2
    bound_contract_digest = binding.get("contract_digest")
    if not isinstance(bound_contract_digest, str) or not bound_contract_digest.strip():
        violations.append(
            _violation(
                "MISSING_GATE_DIGEST_BINDING",
                "gate_decision.binding.contract_digest",
                f"Gate 2 record {gate_id!r} must bind the exact reviewed draft contract_digest before freezing.",
            )
        )
    elif bound_contract_digest.strip() != previous_digest:
        violations.append(
            _violation(
                "STALE_GATE_DIGEST",
                "gate_decision.binding.contract_digest",
                f"Draft contract.json changed after Gate 2 approval: gate bound {bound_contract_digest!r}, live draft is {previous_digest!r}.",
            )
        )
    bound_content_digests = binding.get("content_digests")
    cur_digests = current_doc.get("content_digests")
    if not isinstance(bound_content_digests, dict):
        violations.append(
            _violation(
                "MISSING_GATE_DIGEST_BINDING",
                "gate_decision.binding.content_digests",
                f"Gate 2 record {gate_id!r} must bind the exact reviewed external content_digests map before freezing.",
            )
        )
    elif cur_digests != bound_content_digests:
        violations.append(
            _violation(
                "STALE_GATE_DIGEST",
                "gate_decision.binding.content_digests",
                "External content_digests in contract.json changed after Gate 2 approval.",
            )
        )

    # Check prototype applicability & path match
    cur_proto = current_doc.get("prototype") if isinstance(current_doc.get("prototype"), Mapping) else {}
    cur_proto_app = cur_proto.get("applicability")
    bound_proto_app = expected_proto or binding.get("prototype_applicability")
    if bound_proto_app == "REQUIRED":
        if cur_proto_app != "REQUIRED":
            violations.append(
                _violation(
                    "GATE_BINDING_MISMATCH",
                    "prototype.applicability",
                    f"Gate 2 approved a REQUIRED prototype, but contract prototype.applicability is {cur_proto_app!r}.",
                )
            )
        bound_proto_path = binding.get("prototype_path")
        if isinstance(bound_proto_path, str) and bound_proto_path.strip():
            try:
                norm_proto = validate_rel_path(bound_proto_path.strip())
            except DataContractError as exc:
                violations.append(_violation("GATE_BINDING_MISMATCH", "gate_decision.binding.prototype_path", str(exc)))
            else:
                if cur_proto.get("path") != norm_proto:
                    violations.append(
                        _violation(
                            "GATE_BINDING_MISMATCH",
                            "prototype.path",
                            f"Gate 2 bound prototype_path {norm_proto!r}, not contract prototype.path {cur_proto.get('path')!r}.",
                        )
                    )
                cur_digests = current_doc.get("content_digests") if isinstance(current_doc.get("content_digests"), Mapping) else {}
                if norm_proto not in cur_digests:
                    violations.append(
                        _violation(
                            "MISSING_ARTIFACT_DIGEST",
                            f"content_digests.{norm_proto}",
                            f"Gate 2 prototype {norm_proto!r} is missing from contract content_digests.",
                        )
                    )
    elif bound_proto_app == "NOT_APPLICABLE" and cur_proto_app != "NOT_APPLICABLE":
        violations.append(
            _violation(
                "GATE_BINDING_MISMATCH",
                "prototype.applicability",
                f"Gate 2 approved a NOT_APPLICABLE spec summary, but contract prototype.applicability is {cur_proto_app!r}.",
            )
        )

    if violations:
        return violations

    # Verify live signed attestation file on disk (regular non-symlink, exact SHA-256 & payload match)
    att_rel = prov.get("attestation_path")
    if not isinstance(att_rel, str) or not att_rel.strip():
        return [
            _violation(
                "UNVERIFIED_GATE_PROVENANCE",
                "gate_decision.provenance.attestation_path",
                f"Gate 2 provenance for {gate_id!r} is missing its signed attestation_path.",
            )
        ]
    att_raw, att_err = _read_optional_file(project_root, att_rel.strip(), read_bytes_fn=read_bytes_fn)
    if att_err is not None or att_raw is None:
        return [
            _violation(
                "UNVERIFIED_GATE_PROVENANCE",
                att_rel,
                f"Signed Gate 2 attestation {att_rel!r} is missing or unreadable: {att_err or 'not found'}.",
            )
        ]
    live_att_sha = sha256_bytes(att_raw)
    if live_att_sha != prov.get("attestation_sha256"):
        return [
            _violation(
                "UNVERIFIED_GATE_PROVENANCE",
                att_rel,
                f"Signed Gate 2 attestation {att_rel!r} digest mismatch (expected {prov.get('attestation_sha256')!r}, got {live_att_sha!r}).",
            )
        ]
    try:
        att_doc = load_strict_json_bytes(att_raw, att_rel)
    except DataContractError as exc:
        return [_violation("UNVERIFIED_GATE_PROVENANCE", att_rel, str(exc))]
    if not isinstance(att_doc, dict) or att_doc.get("kind") != "sdd_gate_attestation" or att_doc.get("schema_version") != "1.0":
        return [
            _violation(
                "UNVERIFIED_GATE_PROVENANCE",
                att_rel,
                f"Gate 2 attestation {att_rel!r} is not a valid sdd_gate_attestation v1.0 envelope.",
            )
        ]
    att_payload = att_doc.get("payload")
    att_sig = att_doc.get("signature")
    if not isinstance(att_payload, dict) or not isinstance(att_sig, dict):
        return [_violation("UNVERIFIED_GATE_PROVENANCE", att_rel, "Attestation missing payload or signature object.")]

    att_step_id = att_payload.get("step_id")
    if (
        att_payload.get("run_id") != run_id
        or att_payload.get("gate_id") != gate_id
        or not isinstance(att_step_id, str)
        or _base_step_id(att_step_id) != gate_step_base
        or att_payload.get("choice") != expected_choice
        or att_payload.get("prompt_digest") != verified_gate.get("prompt_digest")
        or att_payload.get("binding_digest") != expected_binding_digest
        or not isinstance(att_payload.get("binding"), dict)
        or _compact_canonical_json_bytes(att_payload["binding"]) != _compact_canonical_json_bytes(binding)
        or att_payload.get("signer") != prov.get("signer")
        or att_payload.get("channel") != prov.get("channel")
        or att_payload.get("harness") != prov.get("harness")
        or att_payload.get("interaction_id") != prov.get("interaction_id")
    ):
        return [
            _violation(
                "UNVERIFIED_GATE_PROVENANCE",
                att_rel,
                f"Signed Gate 2 attestation {att_rel!r} payload does not match persisted Gate 2 record {gate_id!r}.",
            )
        ]
    sig_text = att_sig.get("sig")
    if (
        att_sig.get("format") != "sshsig"
        or att_sig.get("namespace") != "sdd-workflow-gate-v1"
        or att_sig.get("principal") != prov.get("signer")
        or not isinstance(sig_text, str)
        or "-----BEGIN SSH SIGNATURE-----" not in sig_text
        or "-----END SSH SIGNATURE-----" not in sig_text
    ):
        return [
            _violation(
                "UNVERIFIED_GATE_PROVENANCE",
                att_rel,
                f"Signed Gate 2 attestation {att_rel!r} lacks a valid sshsig signature block.",
            )
        ]

    # Cryptographic Gate 2 signature verification via Core is mandatory (never skippable)
    if verify_gate_attestation_fn is None:
        return [
            _violation(
                "CORE_FREEZE_REQUIRED",
                "lifecycle_state",
                "Contract freeze (lifecycle_state='APPROVED') requires cryptographic Gate 2 verification through the pinned Core CLI (`sdd core update --kind contract ... --gate-id <gate2_id>`); standalone script freeze is disabled.",
            )
        ]
    try:
        verify_gate_attestation_fn(
            att_rel.strip(),
            run_id=run_id,
            gate_id=gate_id,
            step_id=att_step_id,
            choice=expected_choice,
            expected_prompt_digest=verified_gate.get("prompt_digest"),
            expected_binding=binding,
            expected_binding_digest=expected_binding_digest,
        )
    except Exception as exc:
        return [
            _violation(
                "UNVERIFIED_GATE_PROVENANCE",
                att_rel,
                f"Cryptographic Gate 2 signature verification failed: {exc}",
            )
        ]

    return []


def _apply_tasks_patch(
    current_doc: dict[str, Any],
    *,
    actor: str,
    mode: str,
    patch: Mapping[str, Any],
    assigned_tasks: Sequence[str] | None,
) -> tuple[dict[str, Any], list[str], list[dict[str, str]]]:
    violations: list[dict[str, str]] = []
    applied_fields: list[str] = []
    candidate = copy.deepcopy(current_doc)

    if not isinstance(patch, Mapping) or not patch:
        return candidate, applied_fields, [_violation("INVALID_PATCH", "patch", "Patch must be a non-empty JSON object.")]

    for forbidden in _TASK_FORBIDDEN_RUNTIME_FIELDS.intersection(patch):
        violations.append(
            _violation("FIELD_OWNERSHIP_VIOLATION", f"patch.{forbidden}", f"Runtime field {forbidden!r} cannot be written into tasks.json.")
        )
    if violations:
        return candidate, applied_fields, violations

    if actor == "sdd.tasks":
        if mode not in {"PLAN", "REMEDIATE", "PREREQUISITES"}:
            return candidate, applied_fields, [
                _violation("INVALID_MODE", "mode", f"sdd.tasks mode {mode!r} cannot update tasks.json.")
            ]
        allowed_ops = {
            "upsert_tasks",
            "set_phases",
            "set_verification_coverage",
            "upsert_research_evidence_planning",
            "update_context",
            "set_planning_metadata",
        }
        unknown = sorted(set(patch.keys()) - allowed_ops)
        if unknown:
            return candidate, applied_fields, [
                _violation("FIELD_OWNERSHIP_VIOLATION", "patch", f"sdd.tasks cannot perform operation(s) {unknown!r}.")
            ]

        if "set_planning_metadata" in patch:
            meta = patch["set_planning_metadata"]
            if not isinstance(meta, dict) or not meta:
                violations.append(
                    _violation("INVALID_PATCH", "patch.set_planning_metadata", "set_planning_metadata must be a non-empty object.")
                )
            else:
                bad_meta = sorted(set(meta.keys()) - _TASK_PLANNING_METADATA_FIELDS)
                if bad_meta:
                    violations.append(
                        _violation(
                            "FIELD_OWNERSHIP_VIOLATION",
                            "patch.set_planning_metadata",
                            f"sdd.tasks cannot set unknown/unauthorized metadata field(s) {bad_meta!r}.",
                        )
                    )
                else:
                    for mkey, mval in meta.items():
                        candidate[mkey] = copy.deepcopy(mval)
                        applied_fields.append(mkey)

        if "update_context" in patch:
            ctx_update = patch["update_context"]
            if not isinstance(ctx_update, dict):
                violations.append(_violation("INVALID_PATCH", "patch.update_context", "update_context must be an object."))
            else:
                if "kind" in ctx_update and ctx_update["kind"] != candidate.get("context", {}).get("kind"):
                    violations.append(
                        _violation("INVALID_PATCH", "patch.update_context.kind", "Cannot change context.kind in place.")
                    )
                else:
                    candidate.setdefault("context", {}).update(copy.deepcopy(ctx_update))
                    applied_fields.append("context")

        if "set_phases" in patch:
            if not isinstance(patch["set_phases"], list):
                violations.append(_violation("INVALID_PATCH", "patch.set_phases", "set_phases must be a list."))
            else:
                candidate["phases"] = copy.deepcopy(patch["set_phases"])
                applied_fields.append("phases")

        if "upsert_tasks" in patch:
            items = patch["upsert_tasks"]
            if not isinstance(items, list) or not items:
                violations.append(_violation("INVALID_PATCH", "patch.upsert_tasks", "upsert_tasks must be a non-empty list."))
            else:
                tasks_list: list[dict[str, Any]] = list(candidate.get("tasks") or [])
                idx_by_id = {t["task_id"]: i for i, t in enumerate(tasks_list) if isinstance(t, dict) and "task_id" in t}
                for idx, entry in enumerate(items):
                    ep = f"patch.upsert_tasks[{idx}]"
                    if not isinstance(entry, dict):
                        violations.append(_violation("INVALID_PATCH", ep, "Task entry must be an object."))
                        continue
                    impl_overlap = sorted(_TASK_IMPLEMENT_FIELDS.intersection(entry))
                    if impl_overlap:
                        violations.append(
                            _violation(
                                "FIELD_OWNERSHIP_VIOLATION",
                                ep,
                                f"Planner (sdd.tasks) cannot set Implementer-owned field(s) {impl_overlap!r}.",
                            )
                        )
                        continue
                    extra_keys = sorted(set(entry.keys()) - _TASK_PLANNING_FIELDS)
                    if extra_keys:
                        violations.append(
                            _violation("UNKNOWN_FIELD", ep, f"Unknown planning field(s) {extra_keys!r}.")
                        )
                        continue
                    tid = entry.get("task_id")
                    if not isinstance(tid, str) or not tid:
                        violations.append(_violation("INVALID_ID", f"{ep}.task_id", "task_id must be a non-empty string."))
                        continue
                    ttype = entry.get("task_type")
                    if ttype == "BUILD":
                        violations.append(
                            _violation("RETIRED_TASK_TYPE", f"{ep}.task_type", "Retired task type BUILD is forbidden.")
                        )
                        continue
                    if tid in idx_by_id:
                        existing = tasks_list[idx_by_id[tid]]
                        if existing.get("status") == "COMPLETED":
                            violations.append(
                                _violation(
                                    "IMMUTABLE_COMPLETED_TASK",
                                    f"{ep}.{tid}",
                                    f"Planner cannot rewrite completed task {tid!r}.",
                                )
                            )
                            continue
                        updated = copy.deepcopy(existing)
                        for k, v in entry.items():
                            updated[k] = copy.deepcopy(v)
                        # Preserve Implementer-owned fields untouched
                        updated["status"] = existing["status"]
                        updated["verified_evidence_refs"] = list(existing.get("verified_evidence_refs") or [])
                        if "research_conclusion" in existing:
                            updated["research_conclusion"] = existing["research_conclusion"]
                        if "verified_conditions" in existing:
                            updated["verified_conditions"] = copy.deepcopy(existing["verified_conditions"])
                        tasks_list[idx_by_id[tid]] = updated
                    else:
                        if ttype == "UAT":
                            violations.append(
                                _violation(
                                    "FORBIDDEN_UAT_TASK",
                                    f"{ep}.task_type",
                                    f"Planner cannot add new UAT task {tid!r}.",
                                )
                            )
                            continue
                        new_task = copy.deepcopy(entry)
                        new_task.setdefault("mode", None)
                        new_task["status"] = "PENDING"
                        new_task["verified_evidence_refs"] = []
                        new_task["research_conclusion"] = None
                        if ttype == "RESEARCH":
                            new_task.setdefault("verified_conditions", {})
                        idx_by_id[tid] = len(tasks_list)
                        tasks_list.append(new_task)
                    applied_fields.append(f"tasks.{tid}")
                candidate["tasks"] = tasks_list

        if "set_verification_coverage" in patch:
            if not isinstance(patch["set_verification_coverage"], list):
                violations.append(
                    _violation("INVALID_PATCH", "patch.set_verification_coverage", "set_verification_coverage must be a list.")
                )
            else:
                candidate["verification_coverage"] = copy.deepcopy(patch["set_verification_coverage"])
                applied_fields.append("verification_coverage")

        if "upsert_research_evidence_planning" in patch:
            re_items = patch["upsert_research_evidence_planning"]
            if not isinstance(re_items, list):
                violations.append(
                    _violation("INVALID_PATCH", "patch.upsert_research_evidence_planning", "Must be a list.")
                )
            else:
                ev_list: list[dict[str, Any]] = list(candidate.get("research_evidence") or [])
                idx_by_eid = {e["entry_id"]: i for i, e in enumerate(ev_list) if isinstance(e, dict) and "entry_id" in e}
                for idx, entry in enumerate(re_items):
                    ep = f"patch.upsert_research_evidence_planning[{idx}]"
                    if not isinstance(entry, dict):
                        violations.append(_violation("INVALID_PATCH", ep, "Entry must be an object."))
                        continue
                    if "verified_citation" in entry:
                        violations.append(
                            _violation(
                                "FIELD_OWNERSHIP_VIOLATION",
                                f"{ep}.verified_citation",
                                "Planner cannot modify Implementer-owned verified_citation.",
                            )
                        )
                        continue
                    eid = entry.get("entry_id")
                    if not isinstance(eid, str) or not eid:
                        violations.append(_violation("INVALID_ID", f"{ep}.entry_id", "Missing entry_id."))
                        continue
                    if eid in idx_by_eid:
                        existing = ev_list[idx_by_eid[eid]]
                        merged = copy.deepcopy(entry)
                        merged["verified_citation"] = existing.get("verified_citation")
                        ev_list[idx_by_eid[eid]] = merged
                    else:
                        new_entry = copy.deepcopy(entry)
                        new_entry.setdefault("verified_citation", None)
                        idx_by_eid[eid] = len(ev_list)
                        ev_list.append(new_entry)
                    applied_fields.append(f"research_evidence.{eid}.planning_citation")
                candidate["research_evidence"] = ev_list

        return candidate, applied_fields, violations

    if actor == "sdd.implement":
        if mode != "EXECUTE":
            return candidate, applied_fields, [
                _violation("INVALID_MODE", "mode", f"sdd.implement mode {mode!r} cannot update tasks.json.")
            ]
        assigned_set = {t.strip() for t in (assigned_tasks or ()) if isinstance(t, str) and t.strip()}
        if not assigned_set:
            return candidate, applied_fields, [
                _violation(
                    "EMPTY_TASK_ASSIGNMENT",
                    "assigned_tasks",
                    "Implementer (sdd.implement) requires explicit non-empty assigned_tasks to update tasks.json.",
                )
            ]
        allowed_ops = {"mark_task_status", "update_research_evidence_verified"}
        unknown = sorted(set(patch.keys()) - allowed_ops)
        if unknown:
            return candidate, applied_fields, [
                _violation(
                    "FIELD_OWNERSHIP_VIOLATION",
                    "patch",
                    f"Implementer (sdd.implement) cannot perform planning operation(s) {unknown!r}.",
                )
            ]

        tasks_list = list(candidate.get("tasks") or [])
        by_id = {t["task_id"]: t for t in tasks_list if isinstance(t, dict) and "task_id" in t}

        if "mark_task_status" in patch:
            updates = patch["mark_task_status"]
            if isinstance(updates, dict):
                updates = [updates]
            if not isinstance(updates, list) or not updates:
                violations.append(_violation("INVALID_PATCH", "patch.mark_task_status", "mark_task_status must be a non-empty list or object."))
            else:
                allowed_item_keys = {
                    "task_id",
                    "status",
                    "append_evidence_refs",
                    "research_conclusion",
                    "verified_conditions",
                }
                for idx, upd in enumerate(updates):
                    up = f"patch.mark_task_status[{idx}]"
                    if not isinstance(upd, dict):
                        violations.append(_violation("INVALID_PATCH", up, "Update entry must be an object."))
                        continue
                    disallowed = sorted(set(upd.keys()) - allowed_item_keys)
                    if disallowed:
                        violations.append(
                            _violation(
                                "FIELD_OWNERSHIP_VIOLATION",
                                up,
                                f"Implementer cannot modify planning/unknown field(s) {disallowed!r}.",
                            )
                        )
                        continue
                    tid = upd.get("task_id")
                    if not isinstance(tid, str) or tid not in by_id:
                        violations.append(_violation("TASK_NOT_FOUND", f"{up}.task_id", f"Task {tid!r} not found."))
                        continue
                    if tid not in assigned_set:
                        violations.append(
                            _violation(
                                "OUT_OF_AUTHORIZED_SCOPE",
                                f"{up}.task_id",
                                f"Task {tid!r} is outside assigned_tasks {sorted(assigned_set)!r}.",
                            )
                        )
                        continue
                    target = by_id[tid]
                    if "status" in upd:
                        if upd["status"] not in {"PENDING", "COMPLETED"}:
                            violations.append(
                                _violation("SCHEMA_ENUM_ERROR", f"{up}.status", f"Invalid status {upd['status']!r}.")
                            )
                        else:
                            target["status"] = upd["status"]
                            applied_fields.append(f"tasks.{tid}.status")
                    if "append_evidence_refs" in upd:
                        refs_to_add = upd["append_evidence_refs"]
                        if not isinstance(refs_to_add, list) or not all(
                            isinstance(r, str) and r.strip() for r in refs_to_add
                        ):
                            violations.append(
                                _violation("INVALID_PATCH", f"{up}.append_evidence_refs", "Must be a list of non-empty strings.")
                            )
                        else:
                            existing_refs = list(target.get("verified_evidence_refs") or [])
                            seen_refs = set(existing_refs)
                            for ref in refs_to_add:
                                if ref not in seen_refs:
                                    existing_refs.append(ref)
                                    seen_refs.add(ref)
                            target["verified_evidence_refs"] = existing_refs
                            applied_fields.append(f"tasks.{tid}.verified_evidence_refs")
                    if "research_conclusion" in upd:
                        if target.get("task_type") != "RESEARCH":
                            violations.append(
                                _violation(
                                    "FIELD_OWNERSHIP_VIOLATION",
                                    f"{up}.research_conclusion",
                                    f"research_conclusion may only be set on RESEARCH tasks (not {target.get('task_type')!r}).",
                                )
                            )
                        else:
                            target["research_conclusion"] = upd["research_conclusion"]
                            applied_fields.append(f"tasks.{tid}.research_conclusion")
                    if "verified_conditions" in upd:
                        if target.get("task_type") != "RESEARCH":
                            violations.append(
                                _violation(
                                    "FIELD_OWNERSHIP_VIOLATION",
                                    f"{up}.verified_conditions",
                                    f"verified_conditions may only be set on RESEARCH tasks (not {target.get('task_type')!r}).",
                                )
                            )
                        elif upd["verified_conditions"] is not None and (
                            not isinstance(upd["verified_conditions"], dict)
                            or not all(isinstance(k, str) and isinstance(v, bool) for k, v in upd["verified_conditions"].items())
                        ):
                            violations.append(
                                _violation(
                                    "INVALID_PATCH",
                                    f"{up}.verified_conditions",
                                    "verified_conditions must map string condition IDs to booleans.",
                                )
                            )
                        else:
                            target["verified_conditions"] = copy.deepcopy(upd["verified_conditions"])
                            applied_fields.append(f"tasks.{tid}.verified_conditions")

        if "update_research_evidence_verified" in patch:
            re_updates = patch["update_research_evidence_verified"]
            if isinstance(re_updates, dict):
                re_updates = [re_updates]
            if not isinstance(re_updates, list) or not re_updates:
                violations.append(
                    _violation("INVALID_PATCH", "patch.update_research_evidence_verified", "Must be a non-empty list or object.")
                )
            else:
                ev_by_id = {
                    e["entry_id"]: e
                    for e in (candidate.get("research_evidence") or ())
                    if isinstance(e, dict) and "entry_id" in e
                }
                for idx, upd in enumerate(re_updates):
                    up = f"patch.update_research_evidence_verified[{idx}]"
                    if not isinstance(upd, dict) or set(upd.keys()) != {"entry_id", "verified_citation"}:
                        violations.append(
                            _violation(
                                "FIELD_OWNERSHIP_VIOLATION",
                                up,
                                "Implementer may only set 'entry_id' and 'verified_citation' on research_evidence.",
                            )
                        )
                        continue
                    eid = upd["entry_id"]
                    if eid not in ev_by_id:
                        violations.append(_violation("ID_NOT_FOUND", f"{up}.entry_id", f"Research evidence {eid!r} not found."))
                        continue
                    entry = ev_by_id[eid]
                    consumers = set(entry.get("consumers") or ())
                    if not (consumers & assigned_set) and entry.get("research_ref") not in assigned_set:
                        violations.append(
                            _violation(
                                "OUT_OF_AUTHORIZED_SCOPE",
                                f"{up}.entry_id",
                                f"Research evidence {eid!r} is unrelated to assigned_tasks.",
                            )
                        )
                        continue
                    entry["verified_citation"] = upd["verified_citation"]
                    applied_fields.append(f"research_evidence.{eid}.verified_citation")

        return candidate, applied_fields, violations

    return candidate, applied_fields, [
        _violation("OWNERSHIP_VIOLATION", "actor", f"Actor {actor!r} cannot update tasks.json.")
    ]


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

    if actor != "sdd.specify" or mode != "AUTHOR":
        return candidate, applied_fields, [
            _violation(
                "UAT_EXPECTATION_WRITE_VIOLATION",
                "actor",
                f"Only sdd.specify (AUTHOR) may write uat.json, not {actor!r} ({mode!r}).",
            )
        ]
    if not isinstance(patch, Mapping) or not patch:
        return candidate, applied_fields, [_violation("INVALID_PATCH", "patch", "Patch must be a non-empty JSON object.")]

    for forbidden in _FORBIDDEN_UAT_FIELDS.intersection(patch):
        violations.append(
            _violation("UAT_CONTAINS_EXECUTION_STATE", f"patch.{forbidden}", f"Forbidden execution/signoff field {forbidden!r}.")
        )
    allowed_ops = {"upsert_scenarios", "remove_scenarios"}
    unknown = sorted(set(patch.keys()) - allowed_ops)
    if unknown:
        violations.append(_violation("UNKNOWN_FIELD", "patch", f"Unsupported UAT patch key(s) {unknown!r}."))
    if violations:
        return candidate, applied_fields, violations

    scenarios = list(candidate.get("scenarios") or [])
    idx_by_id = {s["uat_id"]: i for i, s in enumerate(scenarios) if isinstance(s, dict) and "uat_id" in s}

    if "upsert_scenarios" in patch:
        items = patch["upsert_scenarios"]
        if not isinstance(items, list) or not items:
            violations.append(_violation("INVALID_PATCH", "patch.upsert_scenarios", "upsert_scenarios must be a non-empty list."))
        else:
            for idx, sc in enumerate(items):
                sp = f"patch.upsert_scenarios[{idx}]"
                if not isinstance(sc, dict):
                    violations.append(_violation("INVALID_PATCH", sp, "Scenario must be an object."))
                    continue
                for forbidden in _FORBIDDEN_UAT_FIELDS.intersection(sc):
                    violations.append(
                        _violation("UAT_CONTAINS_EXECUTION_STATE", f"{sp}.{forbidden}", f"Scenario must not declare {forbidden!r}.")
                    )
                uid = sc.get("uat_id")
                if not isinstance(uid, str) or not uid:
                    violations.append(_violation("INVALID_ID", f"{sp}.uat_id", "Missing uat_id."))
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
            violations.append(_violation("INVALID_PATCH", "patch.remove_scenarios", "remove_scenarios must be a list of UAT IDs."))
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

    if actor == "sdd.specify":
        if mode != "AUTHOR":
            return candidate, applied_fields, [
                _violation("MODE_WRITE_VIOLATION", "mode", f"sdd.specify mode {mode!r} cannot write contract.json.")
            ]
        allowed_fields = _CONTRACT_AUTHOR_ALLOWED_FIELDS
    elif actor == "sdd.clarify":
        if mode != "CLARIFY":
            return candidate, applied_fields, [
                _violation("MODE_WRITE_VIOLATION", "mode", f"sdd.clarify mode {mode!r} cannot write contract.json.")
            ]
        allowed_fields = _CONTRACT_CLARIFY_ALLOWED_FIELDS
    else:
        return candidate, applied_fields, [
            _violation("OWNERSHIP_VIOLATION", "actor", f"Actor {actor!r} cannot update contract.json.")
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


def prepare_controlled_update(
    project_root: Path,
    *,
    artifact_kind: str,
    rel_path: str,
    current_raw: bytes | None,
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
    read_bytes_fn=None,
    list_dir_fn=None,
    list_files_fn=None,
    verify_gate_attestation_fn=None,
) -> dict[str, Any]:
    """Validate authority, concurrency token, patch, schema, and domain rules; return candidate bytes.

    Pure computation (never mutates files); callers persist ``candidate_bytes`` atomically
    inside an exclusive lock after invoking this function with freshly re-read bytes.
    """
    try:
        import contract_check as cc
    except ImportError:
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import contract_check as cc

    if artifact_kind not in SCHEMA_FILES:
        return {"valid": False, "violations": [_violation("INVALID_ARTIFACT_KIND", "artifact_kind", f"Unknown artifact_kind {artifact_kind!r}.")]}
    if artifact_kind not in WRITABLE_ARTIFACT_KINDS:
        return {
            "valid": False,
            "path": str(rel_path),
            "violations": [
                _violation(
                    "OWNERSHIP_VIOLATION",
                    str(rel_path),
                    f"Artifact kind {artifact_kind!r} is read-only Core policy and cannot be modified.",
                )
            ],
        }

    try:
        norm = validate_rel_path(rel_path)
    except DataContractError as exc:
        return {"valid": False, "violations": [_violation("INVALID_PATH", str(rel_path), str(exc))]}

    if not norm.lower().endswith(".json"):
        return {
            "valid": False,
            "violations": [
                _violation("LEGACY_DATA_PROTOCOL", norm, f"Structured data contract writes require a .json path, not {norm!r}.")
            ],
        }

    is_freeze_transition = (
        artifact_kind == "contract"
        and not create
        and isinstance(patch, Mapping)
        and patch.get("lifecycle_state") == "APPROVED"
    )
    if is_freeze_transition and verify_gate_attestation_fn is None:
        return {
            "valid": False,
            "path": norm,
            "violations": [
                _violation(
                    "CORE_FREEZE_REQUIRED",
                    "lifecycle_state",
                    "Contract freeze (lifecycle_state='APPROVED') requires cryptographic Gate 2 verification through the pinned Core CLI (`sdd core update --kind contract ... --gate-id <gate2_id>`); standalone script freeze is disabled.",
                )
            ],
        }

    roles_raw = cc.load_roles_raw(project_root) or {}
    effective_mode = mode
    if effective_mode is None:
        cmd_meta = (roles_raw.get("commands") or {}).get(actor) or {}
        effective_mode = cmd_meta.get("default_mode")

    # Verify active workflow request binding (fail closed when an active paused run exists and IDs are omitted)
    req_ctx, req_violations = verify_active_request_binding(
        project_root,
        run_id=run_id,
        request_id=request_id,
        actor=actor,
        role=role,
        mode=effective_mode,
        target_path=norm,
        create=create,
        is_freeze_transition=is_freeze_transition,
        read_bytes_fn=read_bytes_fn,
        list_dir_fn=list_dir_fn,
    )
    if req_violations:
        return {"valid": False, "path": norm, "violations": req_violations}

    # Resolve authoritative Engine assignment and authorization binding when a workflow request is active
    effective_assigned_tasks: list[str] | None = (
        list(assigned_tasks) if assigned_tasks is not None else None
    )
    effective_auth_path: str | None = authorization_path
    bound_scope: tuple[str, ...] = ()

    if req_ctx is not None:
        pending_req = req_ctx["request"]
        if actor == "sdd.implement" and not is_freeze_transition:
            raw_assign = pending_req.get("assignment")
            engine_assigned = (
                [t.strip() for t in raw_assign if isinstance(t, str) and t.strip()]
                if isinstance(raw_assign, list)
                else []
            )
            if not engine_assigned:
                return {
                    "valid": False,
                    "path": norm,
                    "violations": [
                        _violation(
                            "MISSING_ENGINE_ASSIGNMENT",
                            "assignment",
                            f"Active sdd.implement request {request_id!r} has no Engine task assignment.",
                        )
                    ],
                }
            engine_set = set(engine_assigned)
            if assigned_tasks is not None:
                caller_list = [t.strip() for t in assigned_tasks if isinstance(t, str) and t.strip()]
                if not caller_list or not set(caller_list).issubset(engine_set):
                    return {
                        "valid": False,
                        "path": norm,
                        "violations": [
                            _violation(
                                "ASSIGNMENT_MISMATCH",
                                "assigned_tasks",
                                f"Caller assigned_tasks {caller_list!r} does not match Engine request assignment {engine_assigned!r}.",
                            )
                        ],
                    }
                effective_assigned_tasks = caller_list
            else:
                effective_assigned_tasks = engine_assigned

        bound_auth_ref, bound_auth_err = _extract_bound_authorization_path(pending_req)
        if bound_auth_err is not None:
            return {
                "valid": False,
                "path": norm,
                "violations": [_violation("AUTHORIZATION_BINDING_MISMATCH", "authorization", bound_auth_err)],
            }
        if bound_auth_ref is not None:
            if authorization_path is not None:
                try:
                    norm_caller_auth = validate_rel_path(authorization_path)
                except DataContractError as exc:
                    return {
                        "valid": False,
                        "path": norm,
                        "violations": [_violation("AUTHORIZATION_BINDING_MISMATCH", "authorization", str(exc))],
                    }
                if norm_caller_auth != bound_auth_ref:
                    return {
                        "valid": False,
                        "path": norm,
                        "violations": [
                            _violation(
                                "AUTHORIZATION_BINDING_MISMATCH",
                                "authorization",
                                f"Caller authorization_path {norm_caller_auth!r} does not match Engine request authorization {bound_auth_ref!r}.",
                            )
                        ],
                    }
            effective_auth_path = bound_auth_ref
            raw_scope = pending_req.get("scope")
            if isinstance(raw_scope, list):
                bound_scope = tuple(s.strip() for s in raw_scope if isinstance(s, str) and s.strip())

    # Parse existing artifact early so contract_state can be passed to check_ownership
    current_doc: dict[str, Any] | None = None
    previous_digest: str | None = None
    if current_raw is not None:
        previous_digest = sha256_bytes(current_raw)
        if not create:
            try:
                parsed_cur = load_strict_json_bytes(current_raw, norm)
            except DataContractError as exc:
                return {"valid": False, "path": norm, "violations": [_violation("CORRUPT_ARTIFACT", norm, str(exc))]}
            if not isinstance(parsed_cur, dict):
                return {"valid": False, "path": norm, "violations": [_violation("CORRUPT_ARTIFACT", norm, "Artifact must be a JSON object.")]}
            current_doc = parsed_cur

    # Resolve owning contract_state for requirement_contract writes (both contract.json and uat.json)
    owning_contract_state: str | None = None
    if artifact_kind == "contract" and isinstance(current_doc, dict):
        st = current_doc.get("lifecycle_state")
        owning_contract_state = st if isinstance(st, str) else None
    elif artifact_kind == "uat":
        uat_probe_doc = patch if create and isinstance(patch, Mapping) else current_doc
        _, owning_contract_state, own_uat_violations = _resolve_owning_contract_for_uat(
            project_root,
            norm,
            uat_doc=uat_probe_doc,
            read_bytes_fn=read_bytes_fn,
            list_dir_fn=list_dir_fn,
        )
        if own_uat_violations:
            return {"valid": False, "path": norm, "violations": own_uat_violations}

    # Verify role & ownership matrix (including immutable contract_state!) before touching content
    matrix = cc.load_ownership_matrix(project_root)
    artifact_map = {"tasks": "tasks", "uat": "uat_expectation", "contract": "spec"}
    has_assignment = bool(effective_assigned_tasks) if actor == "sdd.implement" else None
    own = cc.check_ownership(
        matrix,
        actor=actor,
        path=norm,
        operation="write",
        artifact_kind=artifact_map[artifact_kind],
        contract_state=owning_contract_state,
        role=role,
        mode=effective_mode,
        has_assignment=has_assignment,
        roles_registry=roles_raw,
    )
    if not own["valid"]:
        return {"valid": False, "path": norm, "violations": list(own["violations"])}

    # Live authorization verification (mandatory whenever Engine request binds authorization or caller passes one)
    if effective_auth_path:
        try:
            norm_auth = validate_rel_path(effective_auth_path)
            auth_raw = (
                read_bytes_fn(norm_auth)
                if read_bytes_fn is not None
                else checked_regular_file(project_root, norm_auth).read_bytes()
            )
            auth_doc = load_strict_json_bytes(auth_raw, norm_auth)
        except (OSError, DataContractError, ValueError) as exc:
            return {
                "valid": False,
                "path": norm,
                "violations": [_violation("MISSING_AUTHORIZATION", effective_auth_path, str(exc))],
            }
        prereqs = _load_authorization_prerequisites(
            project_root,
            norm_auth,
            auth_doc,
            state=req_ctx["state"] if req_ctx is not None else None,
            read_bytes_fn=read_bytes_fn,
            list_files_fn=list_files_fn,
        )
        auth_res = cc.verify_authorization(
            project_root,
            auth_doc,
            prerequisites=prereqs,
            requested_scope=bound_scope,
        )
        if not auth_res["valid"]:
            return {"valid": False, "path": norm, "violations": list(auth_res["violations"])}

    if create:
        if current_raw is not None:
            return {
                "valid": False,
                "path": norm,
                "violations": [_violation("CONFLICT_ALREADY_EXISTS", norm, f"File {norm!r} already exists; use update with expected_digest/expected_revision.")],
            }
        create_violations: list[dict[str, str]] = []
        if artifact_kind == "tasks":
            if actor != "sdd.tasks":
                create_violations.append(
                    _violation("OWNERSHIP_VIOLATION", norm, f"Only sdd.tasks (sdd-planner) may create tasks.json, not {actor!r}.")
                )
            elif isinstance(patch.get("tasks"), list):
                for idx, entry in enumerate(patch["tasks"]):
                    if not isinstance(entry, dict):
                        continue
                    if entry.get("task_type") == "BUILD":
                        create_violations.append(
                            _violation("RETIRED_TASK_TYPE", f"$.tasks[{idx}].task_type", "Retired task type BUILD is forbidden.")
                        )
                    elif entry.get("task_type") == "UAT":
                        create_violations.append(
                            _violation("FORBIDDEN_UAT_TASK", f"$.tasks[{idx}].task_type", "New tasks.json must not create UAT tasks.")
                        )
                    if entry.get("status") not in (None, "PENDING"):
                        create_violations.append(
                            _violation(
                                "FIELD_OWNERSHIP_VIOLATION",
                                f"$.tasks[{idx}].status",
                                "Planner cannot create tasks pre-marked as COMPLETED.",
                            )
                        )
                    if entry.get("verified_evidence_refs"):
                        create_violations.append(
                            _violation(
                                "FIELD_OWNERSHIP_VIOLATION",
                                f"$.tasks[{idx}].verified_evidence_refs",
                                "Planner cannot populate Implementer-owned verified_evidence_refs on creation.",
                            )
                        )
        elif artifact_kind == "uat" and (actor != "sdd.specify" or effective_mode != "AUTHOR"):
            create_violations.append(
                _violation("UAT_EXPECTATION_WRITE_VIOLATION", norm, f"Only sdd.specify (AUTHOR) may create uat.json, not {actor!r}.")
            )
        elif artifact_kind == "contract":
            if actor != "sdd.specify" or effective_mode != "AUTHOR":
                create_violations.append(
                    _violation("OWNERSHIP_VIOLATION", norm, f"Only sdd.specify (AUTHOR) may create contract.json, not {actor!r}.")
                )
            elif patch.get("lifecycle_state") == "APPROVED":
                create_violations.append(
                    _violation(
                        "MISSING_HUMAN_APPROVAL",
                        "lifecycle_state",
                        "Cannot create contract.json directly in APPROVED state; author a DRAFT/IN_REVIEW contract and freeze it after verified Gate 2 approval.",
                    )
                )
        if create_violations:
            return {"valid": False, "path": norm, "violations": create_violations}
        candidate = copy.deepcopy(dict(patch))
        previous_digest = None
        applied_fields = sorted(candidate.keys())
    else:
        if current_raw is None or current_doc is None or previous_digest is None:
            return {
                "valid": False,
                "path": norm,
                "violations": [_violation("MISSING_ARTIFACT", norm, f"Target artifact {norm!r} does not exist.")],
            }
        # Optimistic concurrency checks:
        # Mutable contract.json and uat.json drafts do not increment their contract revision ("v1"),
        # so they ALWAYS require expected_digest to prevent silent stale overwrites.
        if artifact_kind in {"contract", "uat"}:
            if not isinstance(expected_digest, str) or not expected_digest.strip():
                return {
                    "valid": False,
                    "path": norm,
                    "violations": [
                        _violation(
                            "MISSING_CONCURRENCY_TOKEN",
                            norm,
                            f"Mutable {artifact_kind}.json updates require expected_digest because contract revision labels do not increment across draft edits.",
                        )
                    ],
                }
        elif expected_digest is None and expected_revision is None:
            return {
                "valid": False,
                "path": norm,
                "violations": [
                    _violation(
                        "MISSING_CONCURRENCY_TOKEN",
                        norm,
                        "Controlled update requires expected_digest or expected_revision to prevent stale overwrites.",
                    )
                ],
            }

        if expected_digest is not None and expected_digest != previous_digest:
            return {
                "valid": False,
                "path": norm,
                "violations": [
                    _violation(
                        "CONFLICT_STALE_VERSION",
                        norm,
                        f"Stale expected_digest {expected_digest!r}; current live digest is {previous_digest!r}.",
                    )
                ],
            }
        if expected_revision is not None:
            live_rev = (
                current_doc.get("contract_revision")
                if artifact_kind == "uat"
                else current_doc.get("revision")
            )
            if live_rev != expected_revision:
                return {
                    "valid": False,
                    "path": norm,
                    "violations": [
                        _violation(
                            "CONFLICT_STALE_VERSION",
                            norm,
                            f"Stale expected_revision {expected_revision!r}; current live revision is {live_rev!r}.",
                        )
                    ],
                }

        if artifact_kind == "tasks":
            candidate, applied_fields, patch_violations = _apply_tasks_patch(
                current_doc,
                actor=actor,
                mode=str(effective_mode or ""),
                patch=patch,
                assigned_tasks=effective_assigned_tasks,
            )
            if patch_violations:
                return {"valid": False, "path": norm, "violations": patch_violations}
            # Bump revision only if semantic content changed (preserves idempotent retries)
            if candidate != current_doc:
                candidate["revision"] = int(current_doc.get("revision", 1)) + 1
        elif artifact_kind == "uat":
            candidate, applied_fields, patch_violations = _apply_uat_patch(
                current_doc,
                actor=actor,
                mode=str(effective_mode or ""),
                patch=patch,
            )
            if patch_violations:
                return {"valid": False, "path": norm, "violations": patch_violations}
        else:
            freeze_verified = False
            if is_freeze_transition:
                if set(patch.keys()) != {"lifecycle_state"}:
                    extra_freeze_fields = sorted(set(patch.keys()) - {"lifecycle_state"})
                    return {
                        "valid": False,
                        "path": norm,
                        "violations": [
                            _violation(
                                "FIELD_OWNERSHIP_VIOLATION",
                                "patch",
                                f"Contract freeze transition may only set 'lifecycle_state', not mutate reviewed field(s) {extra_freeze_fields!r}.",
                            )
                        ],
                    }
                if req_ctx is None or not run_id:
                    return {
                        "valid": False,
                        "path": norm,
                        "violations": [
                            _violation(
                                "MISSING_HUMAN_APPROVAL",
                                "lifecycle_state",
                                "Freezing contract.json to APPROVED requires an active Gate 2 finalization workflow request.",
                            )
                        ],
                    }
                freeze_violations = _verify_freeze_gate2_binding(
                    project_root,
                    cc,
                    run_id=run_id,
                    step_base=req_ctx["step_base"],
                    state=req_ctx["state"],
                    gate_id=gate_id,
                    norm_contract_path=norm,
                    current_doc=current_doc,
                    previous_digest=previous_digest,
                    read_bytes_fn=read_bytes_fn,
                    verify_gate_attestation_fn=verify_gate_attestation_fn,
                )
                if freeze_violations:
                    return {"valid": False, "path": norm, "violations": freeze_violations}
                freeze_verified = True

            candidate, applied_fields, patch_violations = _apply_contract_patch(
                current_doc,
                actor=actor,
                mode=str(effective_mode or ""),
                patch=patch,
                freeze_verified=freeze_verified,
            )
            if patch_violations:
                return {"valid": False, "path": norm, "violations": patch_violations}

    # Full JSON Schema validation on candidate before any disk write
    schema = load_contract_schema(project_root, artifact_kind)
    schema_violations = validate_schema(candidate, schema)
    if schema_violations:
        return {"valid": False, "path": norm, "violations": schema_violations}

    # Full domain validation on candidate
    domain_violations: list[dict[str, str]] = []
    if artifact_kind == "tasks":
        domain_res = cc.check_tasks_document(project_root, norm, candidate, mode="graph")
        domain_violations.extend(domain_res["violations"])
    elif artifact_kind == "uat":
        # Structural + forbidden execution fields already verified; check duplicate UAT IDs
        seen_uats: set[str] = set()
        for idx, sc in enumerate(candidate.get("scenarios") or ()):
            uid = sc.get("uat_id")
            if uid in seen_uats:
                domain_violations.append(_violation("DUPLICATE_UAT_ID", f"$.scenarios[{idx}].uat_id", f"Duplicate UAT ID {uid!r}."))
            else:
                seen_uats.add(uid)
    elif artifact_kind == "contract":
        verify_digests = candidate.get("lifecycle_state") == "APPROVED"
        domain_res = cc.validate_contract(project_root, candidate, contract_path=norm, verify_digests=verify_digests)
        domain_violations.extend(domain_res["violations"])

    if domain_violations:
        return {"valid": False, "path": norm, "violations": domain_violations}

    candidate_bytes = canonical_json_bytes(candidate)
    new_digest = sha256_bytes(candidate_bytes)
    changed = current_raw is None or candidate_bytes != current_raw
    return {
        "valid": True,
        "artifact": artifact_kind,
        "path": norm,
        "changed": changed,
        "revision": candidate.get("revision"),
        "previous_digest": previous_digest,
        "digest": new_digest,
        "applied_fields": applied_fields,
        "candidate_bytes": candidate_bytes,
        "violations": [],
    }


# -- Standalone Script OS Lock & Atomic Persist (stdlib only) -------------


@contextmanager
def _standalone_exclusive_lock(project_root: Path, lock_rel: str) -> Iterator[None]:
    """Acquire an OS-level exclusive lock on an in-root lock file without FileHelper."""
    norm = validate_rel_path(lock_rel)
    resolved_root, lock_path = _ensure_in_root_parent(project_root, norm)

    with ExitStack() as stack:
        if sys.platform == "win32":
            import msvcrt

            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
            fd = os.open(str(lock_path), flags, 0o600)
            stack.callback(os.close, fd)
            # Re-verify post-open that the lock target remained a regular in-root file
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
    if artifact_kind not in SCHEMA_FILES:
        return {"valid": False, "violations": [_violation("INVALID_ARTIFACT_KIND", "artifact_kind", f"Unknown artifact_kind {artifact_kind!r}.")]}
    try:
        effective_rel = rel_path or (".sdd/contracts/domain-rules.json" if artifact_kind == "domain-rules" else rel_path)
        norm = validate_rel_path(effective_rel)
        expected_art = {
            "tasks": "tasks",
            "uat": "uat-expectation",
            "contract": "requirement-contract",
            "domain-rules": "domain-rules-catalog",
        }[artifact_kind]
        if artifact_kind == "domain-rules" and not (project_root / norm).exists():
            repo_contracts = Path(__file__).resolve().parents[2] / "contracts"
            file_path = checked_regular_file(repo_contracts, "domain-rules.json")
            raw = file_path.read_bytes()
        else:
            file_path = checked_regular_file(project_root, norm)
            raw = file_path.read_bytes()
        loaded = load_artifact_from_bytes(norm, raw, expected_artifact=expected_art)
    except (OSError, DataContractError) as exc:
        return {"valid": False, "path": str(rel_path), "violations": [_violation("ARTIFACT_READ_ERROR", str(rel_path), str(exc))]}

    if artifact_kind == "domain-rules":
        return project_domain_rules_document(
            loaded,
            project_root=project_root,
            domain_ids=domain_ids,
            requirement_types=requirement_types,
        )
    if artifact_kind == "tasks":
        return project_tasks_document(
            loaded,
            project_root=project_root,
            task_ids=ids,
            include_dependencies=include_dependencies,
            authorized_refs=authorized_refs,
            excluded_refs=excluded_refs,
        )
    if artifact_kind == "uat":
        return project_uat_document(
            loaded,
            project_root=project_root,
            uat_ids=ids,
            requirement_refs=requirement_refs,
            prototype_refs=prototype_refs,
        )
    return project_contract_document(
        loaded,
        project_root=project_root,
        story_ids=story_ids,
        req_ids=req_ids,
        sc_ids=sc_ids,
        obligation_ids=obligation_ids,
        anchors=anchors,
        scope_ids=scope_ids,
        domain_ids=domain_ids,
        include_summary=include_summary,
    )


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
    """Perform a locked, validated, atomic field-level update in standalone script mode.

    Freezing ``contract.json`` to ``APPROVED`` is intentionally disabled in standalone
    mode so cryptographic OpenSSH Gate 2 verification runs strictly through pinned Core
    (``sdd core update``).
    """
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
                verify_gate_attestation_fn=None,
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
