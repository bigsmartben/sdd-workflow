"""Versioned JSON data contract loading, JSON Schema validation, by-ID projection, and controlled updates.

Stdlib-only module so installed project scripts execute cleanly under
``uv run --no-project --python ">=3.11" python -X utf8`` without third-party
dependencies. Core wraps these pure validation, projection, and patch functions
with :class:`specify_cli.file_helper.FileHelper` for scoped locking and atomic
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

JSON_DATA_TEMPLATES = frozenset({"spec-template", "uat-template", "tasks-template"})
LEGACY_MARKDOWN_DATA_FILES = frozenset({"spec.md", "uat.md", "tasks.md"})

SCHEMA_FILES: dict[str, str] = {
    "tasks": "tasks.schema.json",
    "uat": "uat-expectation.schema.json",
    "contract": "requirement-contract.schema.json",
}

TEMPLATE_EXPECTED_ARTIFACTS: dict[str, tuple[str, str]] = {
    "tasks-template": ("tasks", TASKS_SCHEMA_VERSION),
    "uat-template": ("uat-expectation", UAT_SCHEMA_VERSION),
    "spec-template": ("requirement-contract", CONTRACT_SCHEMA_VERSION),
}

_TASK_PLANNING_FIELDS = frozenset(
    {"task_id", "task_type", "story_id", "phase_id", "description", "mode", "refs", "depends", "done_when"}
)
_TASK_IMPLEMENT_FIELDS = frozenset({"status", "verified_evidence_refs", "research_conclusion"})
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
_CONTRACT_CLARIFY_ALLOWED_FIELDS = frozenset(
    {"summary", "stories", "requirements", "success_criteria", "entities", "edge_cases", "assumptions", "clarifications"}
)
_CONTRACT_AUTHOR_ALLOWED_FIELDS = frozenset(
    {
        "title",
        "mode",
        "created_at",
        "supersedes",
        "superseded_by",
        "requirement_types",
        "summary",
        "delivery_obligations",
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


class DataContractError(ValueError):
    """Raised when a data contract path, JSON payload, or lock boundary fails."""


def _violation(code: str, path: str, message: str) -> dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _is_symlink_or_reparse(path: Path) -> bool:
    info = path.lstat()
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(
        stat.S_ISLNK(info.st_mode)
        or (reparse_flag and (getattr(info, "st_file_attributes", 0) & reparse_flag))
    )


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
    return {
        "stories": stories,
        "requirements": requirements,
        "retained_behaviors": retained_behaviors,
        "success_criteria": success_criteria,
        "obligations": obligations,
        "prototype_anchors": anchors,
        "uats": uats,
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
        "context": copy.deepcopy(loaded.doc["context"]),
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


def project_contract_document(
    loaded: LoadedArtifactBytes,
    *,
    project_root: Path | None = None,
    story_ids: Sequence[str] | None = None,
    req_ids: Sequence[str] | None = None,
    sc_ids: Sequence[str] | None = None,
    obligation_ids: Sequence[str] | None = None,
    anchors: Sequence[str] | None = None,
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
    any_filter = any(x is not None for x in (story_ids, req_ids, sc_ids, obligation_ids, anchors))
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
    if include_summary:
        payload["summary"] = copy.deepcopy(doc.get("summary"))
    if not any_filter:
        for opt in ("domain_specific", "entities", "edge_cases", "assumptions", "clarifications"):
            if opt in doc:
                payload[opt] = copy.deepcopy(doc[opt])

    projected_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    payload["metrics"] = {
        "disk_bytes_read": len(loaded.raw),
        "projected_bytes": projected_bytes,
    }
    return payload


# -- Request Binding & Controlled Field-Level Patch Engine ----------------


def verify_active_request_binding(
    project_root: Path,
    *,
    run_id: str | None,
    request_id: str | None,
    actor: str,
    role: str | None,
    mode: str | None,
    read_bytes_fn=None,
) -> list[dict[str, str]]:
    """Verify read-only that *(run_id, request_id)* names the active pending step request."""
    if not run_id and not request_id:
        return []
    if not run_id or not request_id:
        return [
            _violation(
                "INVALID_REQUEST_BINDING",
                "request_binding",
                "Both run_id and request_id must be supplied together to bind an active workflow request.",
            )
        ]
    if "/" in run_id or "\\" in run_id or ".." in run_id:
        return [_violation("INVALID_REQUEST_BINDING", "run_id", f"Invalid run_id: {run_id!r}.")]
    rel = f".sdd/workflows/runs/{run_id}/state.json"
    try:
        if read_bytes_fn is not None:
            raw = read_bytes_fn(rel)
        else:
            raw = checked_regular_file(project_root, rel).read_bytes()
        state = load_strict_json_bytes(raw, rel)
    except (OSError, DataContractError, ValueError) as exc:
        return [_violation("INVALID_REQUEST_BINDING", rel, f"Cannot read run state for {run_id!r}: {exc}")]
    if not isinstance(state, dict) or state.get("status") != "paused":
        return [
            _violation(
                "INVALID_REQUEST_BINDING",
                rel,
                f"Run {run_id!r} is not currently paused with an active pending request.",
            )
        ]

    # Locate the active pending request in execution tree or step_results
    pending_req: dict[str, Any] | None = None
    execution = state.get("execution")
    if isinstance(execution, dict):
        stack: list[Any] = [execution.get("sequence")]
        while stack and pending_req is None:
            seq = stack.pop()
            if not isinstance(seq, dict):
                continue
            for node in seq.get("nodes") or ():
                if not isinstance(node, dict):
                    continue
                res = node.get("result")
                if isinstance(res, dict) and res.get("status") == "paused":
                    out = res.get("output")
                    if isinstance(out, dict) and isinstance(out.get("request"), dict):
                        pending_req = out["request"]
                        break
                children = node.get("children")
                if isinstance(children, list):
                    stack.extend(children)
    if pending_req is None and isinstance(state.get("step_results"), dict):
        for rec in state["step_results"].values():
            if isinstance(rec, dict) and rec.get("status") == "paused":
                out = rec.get("output")
                if isinstance(out, dict) and isinstance(out.get("request"), dict):
                    pending_req = out["request"]
                    break

    if pending_req is None or pending_req.get("request_id") != request_id:
        return [
            _violation(
                "INVALID_REQUEST_BINDING",
                "request_id",
                f"Request {request_id!r} is not the active pending request for run {run_id!r}.",
            )
        ]
    violations: list[dict[str, str]] = []
    if pending_req.get("operation") and pending_req.get("operation") != actor:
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
    return violations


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

    if actor == "speckit.tasks":
        if mode not in {"PLAN", "REMEDIATE", "PREREQUISITES"}:
            return candidate, applied_fields, [
                _violation("INVALID_MODE", "mode", f"speckit.tasks mode {mode!r} cannot update tasks.json.")
            ]
        allowed_ops = {"upsert_tasks", "set_phases", "set_verification_coverage", "upsert_research_evidence_planning", "update_context"}
        unknown = sorted(set(patch.keys()) - allowed_ops)
        if unknown:
            return candidate, applied_fields, [
                _violation("FIELD_OWNERSHIP_VIOLATION", "patch", f"speckit.tasks cannot perform operation(s) {unknown!r}.")
            ]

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
                                f"Planner (speckit.tasks) cannot set Implementer-owned field(s) {impl_overlap!r}.",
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

    if actor == "speckit.implement":
        if mode != "EXECUTE":
            return candidate, applied_fields, [
                _violation("INVALID_MODE", "mode", f"speckit.implement mode {mode!r} cannot update tasks.json.")
            ]
        assigned_set = {t.strip() for t in (assigned_tasks or ()) if isinstance(t, str) and t.strip()}
        if not assigned_set:
            return candidate, applied_fields, [
                _violation(
                    "EMPTY_TASK_ASSIGNMENT",
                    "assigned_tasks",
                    "Implementer (speckit.implement) requires explicit non-empty assigned_tasks to update tasks.json.",
                )
            ]
        allowed_ops = {"mark_task_status", "update_research_evidence_verified"}
        unknown = sorted(set(patch.keys()) - allowed_ops)
        if unknown:
            return candidate, applied_fields, [
                _violation(
                    "FIELD_OWNERSHIP_VIOLATION",
                    "patch",
                    f"Implementer (speckit.implement) cannot perform planning operation(s) {unknown!r}.",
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
                allowed_item_keys = {"task_id", "status", "append_evidence_refs", "research_conclusion"}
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

    if actor != "speckit.specify" or mode != "AUTHOR":
        return candidate, applied_fields, [
            _violation(
                "UAT_EXPECTATION_WRITE_VIOLATION",
                "actor",
                f"Only speckit.specify (AUTHOR) may write uat.json, not {actor!r} ({mode!r}).",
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
    allow_freeze_transition: bool = False,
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

    if actor == "speckit.specify":
        if mode != "AUTHOR":
            return candidate, applied_fields, [
                _violation("MODE_WRITE_VIOLATION", "mode", f"speckit.specify mode {mode!r} cannot write contract.json.")
            ]
        allowed_fields = _CONTRACT_AUTHOR_ALLOWED_FIELDS
    elif actor == "speckit.clarify":
        if mode != "CLARIFY":
            return candidate, applied_fields, [
                _violation("MODE_WRITE_VIOLATION", "mode", f"speckit.clarify mode {mode!r} cannot write contract.json.")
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
        if new_state == "APPROVED" and not allow_freeze_transition:
            return candidate, applied_fields, [
                _violation(
                    "MISSING_HUMAN_APPROVAL",
                    "lifecycle_state",
                    "Transitioning contract.json to APPROVED requires verified human approval.",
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
    allow_freeze_transition: bool = False,
    read_bytes_fn=None,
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

    # Verify active workflow request binding if supplied
    req_violations = verify_active_request_binding(
        project_root,
        run_id=run_id,
        request_id=request_id,
        actor=actor,
        role=role,
        mode=mode,
        read_bytes_fn=read_bytes_fn,
    )
    if req_violations:
        return {"valid": False, "path": norm, "violations": req_violations}

    # Verify role & ownership matrix before touching content
    matrix = cc.load_ownership_matrix(project_root)
    artifact_map = {"tasks": "tasks", "uat": "uat_expectation", "contract": "spec"}
    effective_mode = mode
    if effective_mode is None:
        roles_raw = cc.load_roles_raw(project_root) or {}
        cmd_meta = (roles_raw.get("commands") or {}).get(actor) or {}
        effective_mode = cmd_meta.get("default_mode")

    has_assignment = bool(assigned_tasks) if actor == "speckit.implement" else None
    own = cc.check_ownership(
        matrix,
        actor=actor,
        path=norm,
        operation="write",
        artifact_kind=artifact_map[artifact_kind],
        role=role,
        mode=effective_mode,
        has_assignment=has_assignment,
        roles_registry=cc.load_roles_raw(project_root),
    )
    if not own["valid"]:
        return {"valid": False, "path": norm, "violations": list(own["violations"])}

    # Optional live authorization check
    if authorization_path:
        try:
            auth_raw = (
                read_bytes_fn(authorization_path)
                if read_bytes_fn is not None
                else checked_regular_file(project_root, validate_rel_path(authorization_path)).read_bytes()
            )
            auth_doc = load_strict_json_bytes(auth_raw, authorization_path)
        except (OSError, DataContractError, ValueError) as exc:
            return {
                "valid": False,
                "path": norm,
                "violations": [_violation("MISSING_AUTHORIZATION", authorization_path, str(exc))],
            }
        auth_res = cc.verify_authorization(project_root, auth_doc)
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
            if actor != "speckit.tasks":
                create_violations.append(
                    _violation("OWNERSHIP_VIOLATION", norm, f"Only speckit.tasks (sdd-planner) may create tasks.json, not {actor!r}.")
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
        elif artifact_kind == "uat" and (actor != "speckit.specify" or effective_mode != "AUTHOR"):
            create_violations.append(
                _violation("UAT_EXPECTATION_WRITE_VIOLATION", norm, f"Only speckit.specify (AUTHOR) may create uat.json, not {actor!r}.")
            )
        elif artifact_kind == "contract":
            if actor != "speckit.specify" or effective_mode != "AUTHOR":
                create_violations.append(
                    _violation("OWNERSHIP_VIOLATION", norm, f"Only speckit.specify (AUTHOR) may create contract.json, not {actor!r}.")
                )
            elif patch.get("lifecycle_state") == "APPROVED" and not allow_freeze_transition:
                create_violations.append(
                    _violation("MISSING_HUMAN_APPROVAL", "lifecycle_state", "Cannot create contract.json directly in APPROVED state without human approval.")
                )
        if create_violations:
            return {"valid": False, "path": norm, "violations": create_violations}
        candidate = copy.deepcopy(dict(patch))
        previous_digest = None
        applied_fields = sorted(candidate.keys())
    else:
        if current_raw is None:
            return {
                "valid": False,
                "path": norm,
                "violations": [_violation("MISSING_ARTIFACT", norm, f"Target artifact {norm!r} does not exist.")],
            }
        if expected_digest is None and expected_revision is None:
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
        previous_digest = sha256_bytes(current_raw)
        try:
            current_doc = load_strict_json_bytes(current_raw, norm)
        except DataContractError as exc:
            return {"valid": False, "path": norm, "violations": [_violation("CORRUPT_ARTIFACT", norm, str(exc))]}
        if not isinstance(current_doc, dict):
            return {"valid": False, "path": norm, "violations": [_violation("CORRUPT_ARTIFACT", norm, "Artifact must be a JSON object.")]}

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
        if expected_revision is not None and current_doc.get("revision") != expected_revision:
            return {
                "valid": False,
                "path": norm,
                "violations": [
                    _violation(
                        "CONFLICT_STALE_VERSION",
                        norm,
                        f"Stale expected_revision {expected_revision!r}; current live revision is {current_doc.get('revision')!r}.",
                    )
                ],
            }

        if artifact_kind == "tasks":
            candidate, applied_fields, patch_violations = _apply_tasks_patch(
                current_doc,
                actor=actor,
                mode=str(effective_mode or ""),
                patch=patch,
                assigned_tasks=assigned_tasks,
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
            candidate, applied_fields, patch_violations = _apply_contract_patch(
                current_doc,
                actor=actor,
                mode=str(effective_mode or ""),
                patch=patch,
                allow_freeze_transition=allow_freeze_transition,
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
        domain_res = cc.validate_contract(project_root, candidate, contract_path=norm, verify_digests=False)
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
    lock_path = project_root / norm
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if _is_symlink_or_reparse(lock_path.parent):
        raise DataContractError(f"Linked lock directory is not allowed: {norm}")
    if lock_path.exists() and _is_symlink_or_reparse(lock_path):
        raise DataContractError(f"Linked lock file is not allowed: {norm}")

    with ExitStack() as stack:
        if sys.platform == "win32":
            import msvcrt

            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
            fd = os.open(str(lock_path), flags, 0o600)
            stack.callback(os.close, fd)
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
            fcntl.flock(fd, fcntl.LOCK_EX)
            stack.callback(fcntl.flock, fd, fcntl.LOCK_UN)
        yield


def _standalone_atomic_write(project_root: Path, rel_path: str, content: bytes) -> None:
    norm = validate_rel_path(rel_path)
    target = project_root / norm
    target.parent.mkdir(parents=True, exist_ok=True)
    if _is_symlink_or_reparse(target.parent):
        raise DataContractError(f"Linked parent directory is not allowed: {norm}")
    if target.exists() and _is_symlink_or_reparse(target):
        raise DataContractError(f"Linked target file is not allowed: {norm}")
    resolved_root = project_root.resolve()
    try:
        target.parent.resolve().relative_to(resolved_root)
    except ValueError as exc:
        raise DataContractError(f"Target escapes project root: {norm}") from exc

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
    """Read and project an artifact by ID in standalone script mode (single file read)."""
    if artifact_kind not in SCHEMA_FILES:
        return {"valid": False, "violations": [_violation("INVALID_ARTIFACT_KIND", "artifact_kind", f"Unknown artifact_kind {artifact_kind!r}.")]}
    try:
        norm = validate_rel_path(rel_path)
        file_path = checked_regular_file(project_root, norm)
        raw = file_path.read_bytes()
        expected_art = {"tasks": "tasks", "uat": "uat-expectation", "contract": "requirement-contract"}[artifact_kind]
        loaded = load_artifact_from_bytes(norm, raw, expected_artifact=expected_art)
    except (OSError, DataContractError) as exc:
        return {"valid": False, "path": str(rel_path), "violations": [_violation("ARTIFACT_READ_ERROR", str(rel_path), str(exc))]}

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
    allow_freeze_transition: bool = False,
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
    with _standalone_exclusive_lock(project_root, lock_rel):
        current_raw: bytes | None = None
        target = project_root / norm
        if target.exists() or target.is_symlink():
            try:
                current_raw = checked_regular_file(project_root, norm).read_bytes()
            except (OSError, DataContractError) as exc:
                return {"valid": False, "path": norm, "violations": [_violation("ARTIFACT_READ_ERROR", norm, str(exc))]}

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
            allow_freeze_transition=allow_freeze_transition,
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
