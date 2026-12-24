"""Resolve an approved refactor work package without selecting a Feature."""

from __future__ import annotations

import re
import sys
from pathlib import Path, PurePosixPath

from contract_check import (
    DIGEST_RE,
    check_evidence,
    checked_regular_file,
    load_strict_json,
    sha256_digest,
    validate_contract,
    verify_authorization,
)

_PACKAGE_PATH = re.compile(r"refactors/(REF-[0-9]{3,})/(v[1-9][0-9]*)/work-package\.json")
_EXPLORE_DIR_PATH = re.compile(r"tests/explore/(EXP-[0-9]{3,})-[a-z0-9-]+")
_BUG_PACKAGE_PATH = re.compile(
    r"(?:bugs/([A-Za-z0-9][A-Za-z0-9_-]*)|specs/[a-z0-9][a-z0-9-]*(?:/v[1-9][0-9]*)?)/bug-package\.json"
)
_FINDING_ID_RE = re.compile(r"^F-[0-9]{3,}$")
_BASELINE_KINDS = {"BEHAVIOR_BASELINE", "REFACTOR_TARGET_CHECK"}


def _checked_document(root: Path, reference: str) -> dict:
    document = load_strict_json(checked_regular_file(root, reference))
    if not isinstance(document, dict):
        raise ValueError(f"{reference} must contain a JSON object")
    return document


def _require_valid(result: dict) -> None:
    if not result["valid"]:
        violation = result["violations"][0]
        raise ValueError(f"{violation['code']}: {violation['message']}")


def _references(value: object, field: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{field} must be a list of project-relative file references")
    if len(set(value)) != len(value):
        raise ValueError(f"{field} must contain distinct file references")
    return value


def _in_scope(path: str, scope: list[str]) -> bool:
    if sys.platform == "win32":
        path = path.casefold()
        scope = [entry.casefold() if entry != "ALL" else entry for entry in scope]
    return any(
        entry == "ALL" or path == entry.rstrip("/") or path.startswith(entry.rstrip("/") + "/")
        for entry in scope
    )


def _confirmed_writes(
    root: Path,
    reference: str,
    authorization_ref: str,
    source_maps: list[dict],
    included: list[str],
    excluded: list[str],
) -> dict[str, str]:
    """Return the approved baseline digests replaced by confirmed writes."""
    try:
        record = _checked_document(root, reference)
    except FileNotFoundError:
        return {}

    if record.get("authorization_digest") != sha256_digest(checked_regular_file(root, authorization_ref)):
        raise ValueError(f"STALE_EVIDENCE: {reference} does not bind the current authorization")
    writes = record.get("writes")
    if not isinstance(writes, dict) or not writes:
        raise ValueError(f"INVALID_MIGRATION_WRITES: {reference} requires a non-empty writes map")

    confirmed = {}
    for path, transition in writes.items():
        if not isinstance(transition, dict) or transition.keys() != {"before", "after"}:
            raise ValueError(f"INVALID_MIGRATION_WRITES: {path!r} requires before and after digests")
        before, after = transition["before"], transition["after"]
        if (not isinstance(before, str) or not DIGEST_RE.fullmatch(before)
                or (after is not None and (not isinstance(after, str) or not DIGEST_RE.fullmatch(after)))
                or before == after):
            raise ValueError(f"INVALID_MIGRATION_WRITES: invalid digest transition for {path!r}")
        if not any(digests.get(path) == before for digests in source_maps):
            raise ValueError(f"INVALID_MIGRATION_WRITES: {path!r} does not match an approved source baseline")
        if not _in_scope(path, included) or _in_scope(path, excluded):
            raise ValueError(f"OUT_OF_AUTHORIZED_SCOPE: migration write to {path!r}")
        try:
            live = sha256_digest(checked_regular_file(root, path))
        except FileNotFoundError:
            live = None
        if after != live:
            raise ValueError(f"STALE_EVIDENCE: {path!r} does not match its recorded migration write")
        confirmed[path] = before
    return confirmed


def refactor_context(
    root: Path, reference: str, *, require_tasks: bool = False, in_progress: bool = False,
) -> dict[str, object]:
    """Validate frozen inputs and resolve the owned task file for this revision."""
    match = _PACKAGE_PATH.fullmatch(reference)
    if not match:
        raise ValueError("Expected refactors/<REF-###>/<vN>/work-package.json")
    refactor_id, revision = match.groups()
    package = _checked_document(root, reference)
    if package.get("refactor_id") != refactor_id or package.get("revision") != revision:
        raise ValueError("Work package identity must match its refactor and revision directory")
    baseline_version = package.get("baseline_product_version")
    if not isinstance(baseline_version, str) or not baseline_version.strip():
        raise ValueError("baseline_product_version must be a non-empty version ID")
    included = _references(package.get("included"), "included")
    excluded = _references(package.get("excluded"), "excluded")
    baselines = _references(package.get("baseline_records"), "baseline_records")
    contracts = _references(package.get("contracts"), "contracts")
    if len(baselines) != len(_BASELINE_KINDS):
        raise ValueError("Work package requires one record for each of its two baselines")

    directory = PurePosixPath(reference).parent
    authorization_ref = (directory / "authorization.json").as_posix()
    authorization = _checked_document(root, authorization_ref)
    _require_valid(verify_authorization(
        root, authorization, required_kind="REFACTOR_AUTHORIZATION",
        object_id=refactor_id, version=revision,
    ))
    scope = authorization["scope"]
    if set(scope["included"]) != set(included) or set(scope["excluded"]) != set(excluded):
        raise ValueError("REFACTOR_AUTHORIZATION scope must match the reviewed work package scope")
    target = authorization["target"]
    if target.get("object_kind") != "refactor_proposal":
        raise ValueError("REFACTOR_AUTHORIZATION must target the refactor proposal")
    if not {reference, *baselines, *contracts} <= target["content_digests"].keys():
        raise ValueError("REFACTOR_AUTHORIZATION must bind the package, both baselines, and contract records")

    records = [_checked_document(root, baseline) for baseline in baselines]
    source_maps = []
    for record in records:
        binding = record.get("version_binding")
        digests = binding.get("source_digests") if isinstance(binding, dict) else None
        source_maps.append(digests if isinstance(digests, dict) else {})

    confirmed = _confirmed_writes(
        root, (directory / "migration-writes.json").as_posix(),
        authorization_ref, source_maps, included, excluded,
    )
    kinds = set()
    evidence_ids = set()
    for baseline, record, digests in zip(baselines, records, source_maps, strict=True):
        # Only the exact before digests of confirmed writes are historical.
        if confirmed and digests:
            live_digests = {
                path: digest for path, digest in digests.items()
                if path not in confirmed or confirmed[path] != digest
            }
            record = {
                **record,
                "version_binding": {**record["version_binding"], "source_digests": live_digests},
            }
        _require_valid(check_evidence(
            root, record, product_version=baseline_version, expected_target_refs=(refactor_id,),
        ))
        subject = record["subject"]
        if (record["execution_status"] != "PASSED"
                or subject.get("object_kind") != "refactor_scope"
                or subject["object_id"] != refactor_id):
            raise ValueError(f"{baseline} must be passing baseline evidence for {refactor_id}")
        kinds.add(record["evidence_kind"])
        evidence_ids.add(record["evidence_id"])
    if kinds != _BASELINE_KINDS or len(evidence_ids) != len(_BASELINE_KINDS):
        raise ValueError("Expected distinct BEHAVIOR_BASELINE and REFACTOR_TARGET_CHECK evidence")

    for contract in contracts:
        doc = _checked_document(root, contract)
        _require_valid(validate_contract(root, doc, contract_path=contract))
        if doc.get("lifecycle_state") != "APPROVED":
            raise ValueError(f"{contract} must describe an approved requirement contract")

    tasks_ref = (directory / "tasks.json").as_posix()
    legacy_tasks_md = root / (directory / "tasks.md").as_posix()
    tasks = root / tasks_ref
    try:
        tasks = checked_regular_file(root, tasks_ref)
        if legacy_tasks_md.exists() or legacy_tasks_md.is_symlink():
            raise ValueError(
                f"MIXED_LEGACY_ARTIFACTS: both {tasks_ref} and {(directory / 'tasks.md').as_posix()} exist"
            )
        available_docs = ["tasks.json"]
    except FileNotFoundError:
        if require_tasks or in_progress:
            if legacy_tasks_md.exists() or legacy_tasks_md.is_symlink():
                raise ValueError(
                    f"LEGACY_DATA_PROTOCOL: legacy tasks.md found in {directory.as_posix()}; tasks.json is required"
                ) from None
            raise ValueError(f"Run speckit.tasks (sdd-planner) to create {tasks_ref} before proceeding") from None
        available_docs = []

    return {
        "REFACTOR_ID": refactor_id,
        "REFACTOR_PACKAGE": str(root / reference),
        "AUTHORIZATION": str(root / authorization_ref),
        "BASELINES": [str(root / path) for path in baselines],
        "CONTRACTS": [str(root / path) for path in contracts],
        "TASKS": str(tasks),
        "AVAILABLE_DOCS": available_docs,
    }


def _check_safe_directory(root: Path, rel_dir: str) -> Path:
    from contract_check import _is_symlink_or_reparse, validate_rel_path

    validate_rel_path(rel_dir)
    current = root
    if _is_symlink_or_reparse(current):
        raise ValueError(f"Project root is a symlink: {current}")
    for part in rel_dir.split("/"):
        current = current / part
        if not current.exists() and not current.is_symlink():
            raise ValueError(f"Directory not found: {rel_dir}")
        if _is_symlink_or_reparse(current):
            raise ValueError(f"Linked directory is not allowed: {rel_dir}")
        if not current.is_dir():
            raise ValueError(f"Expected directory: {rel_dir}")
    resolved_root = root.resolve()
    try:
        current.resolve().relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"Path escapes project root: {rel_dir}") from exc
    return current


def explore_context(
    root: Path,
    explore_dir: str,
    *,
    require_tasks: bool = False,
) -> dict[str, object]:
    """Resolve an isolated experiment directory without reading or writing .sdd/feature.json."""
    normalized = explore_dir.rstrip("/")
    match = _EXPLORE_DIR_PATH.fullmatch(normalized)
    if not match:
        raise ValueError("Expected tests/explore/<EXP-###>-<slug>")
    experiment_id = match.group(1)
    directory = _check_safe_directory(root, normalized)
    tasks_ref = f"{normalized}/tasks.json"
    legacy_tasks_md = root / f"{normalized}/tasks.md"
    tasks_path = root / tasks_ref
    try:
        tasks_path = checked_regular_file(root, tasks_ref)
        if legacy_tasks_md.exists() or legacy_tasks_md.is_symlink():
            raise ValueError(
                f"MIXED_LEGACY_ARTIFACTS: both {tasks_ref} and {normalized}/tasks.md exist"
            )
        available_docs = ["tasks.json"]
    except FileNotFoundError:
        if require_tasks:
            if legacy_tasks_md.exists() or legacy_tasks_md.is_symlink():
                raise ValueError(
                    f"LEGACY_DATA_PROTOCOL: legacy tasks.md found in {normalized}; tasks.json is required"
                ) from None
            raise ValueError(f"Run speckit.tasks (sdd-planner) to create {tasks_ref} before proceeding") from None
        available_docs = []
    return {
        "CONTEXT_KIND": "explore",
        "EXPERIMENT_ID": experiment_id,
        "EXPLORE_DIR": str(directory),
        "TASKS": str(tasks_path),
        "AVAILABLE_DOCS": available_docs,
    }


def bug_context(
    root: Path,
    reference: str,
    *,
    require_tasks: bool = False,
) -> dict[str, object]:
    """Resolve a bug repair package without touching .sdd/feature.json or inventing a Feature."""
    match = _BUG_PACKAGE_PATH.fullmatch(reference)
    if not match:
        raise ValueError("Expected bugs/<BUG-or-batch-id>/bug-package.json or specs/<feature>/[vN/]bug-package.json")
    package = _checked_document(root, reference)
    bug_id = package.get("bug_id") or package.get("batch_id")
    if not isinstance(bug_id, str) or not bug_id.strip():
        raise ValueError("bug-package.json requires a non-empty bug_id or batch_id")
    dir_bug_id = match.group(1)
    if dir_bug_id is not None and bug_id != dir_bug_id:
        raise ValueError("bug-package.json identity must match its bugs/<id> directory")
    findings = package.get("findings")
    if (
        not isinstance(findings, list)
        or not findings
        or not all(isinstance(f, str) and _FINDING_ID_RE.fullmatch(f) for f in findings)
        or len(set(findings)) != len(findings)
    ):
        raise ValueError("bug-package.json requires a non-empty distinct list of F-### findings")
    product_version = package.get("product_version")
    if not isinstance(product_version, str) or not product_version.strip():
        raise ValueError("bug-package.json requires a non-empty product_version")
    included = _references(package.get("included"), "included")
    excluded = _references(package.get("excluded"), "excluded")
    if set(included) & set(excluded):
        raise ValueError("CONFLICTING_AUTHORIZATION_SCOPE: included and excluded overlap")

    auth_ref = package.get("authorization")
    if not isinstance(auth_ref, str) or not auth_ref.strip():
        raise ValueError("bug-package.json requires an authorization JSON path (FIX_AUTHORIZATION)")
    authorization = _checked_document(root, auth_ref)
    _require_valid(
        verify_authorization(
            root,
            authorization,
            required_kind="FIX_AUTHORIZATION",
            requested_scope=tuple(findings),
        )
    )
    auth_scope = authorization["scope"]
    if any(item in auth_scope["excluded"] for item in findings):
        raise ValueError("OUT_OF_AUTHORIZED_SCOPE: finding is excluded by FIX_AUTHORIZATION")

    contracts_out: list[str] = []
    raw_contract = package.get("contract")
    if raw_contract is not None:
        if not isinstance(raw_contract, str) or not raw_contract.strip():
            raise ValueError("bug-package.json 'contract' must be a project-relative JSON path or null")
        doc = _checked_document(root, raw_contract)
        _require_valid(validate_contract(root, doc, contract_path=raw_contract))
        if doc.get("lifecycle_state") != "APPROVED":
            raise ValueError(f"{raw_contract} must describe an approved requirement contract")
        contracts_out.append(str(root / raw_contract))

    directory = PurePosixPath(reference).parent
    tasks_ref = (directory / "tasks.json").as_posix()
    legacy_tasks_md = root / (directory / "tasks.md").as_posix()
    tasks_path = root / tasks_ref
    try:
        tasks_path = checked_regular_file(root, tasks_ref)
        if legacy_tasks_md.exists() or legacy_tasks_md.is_symlink():
            raise ValueError(
                f"MIXED_LEGACY_ARTIFACTS: both {tasks_ref} and {(directory / 'tasks.md').as_posix()} exist"
            )
        available_docs = ["tasks.json"]
    except FileNotFoundError:
        if require_tasks:
            if legacy_tasks_md.exists() or legacy_tasks_md.is_symlink():
                raise ValueError(
                    f"LEGACY_DATA_PROTOCOL: legacy tasks.md found in {directory.as_posix()}; tasks.json is required"
                ) from None
            raise ValueError(f"Run speckit.tasks (sdd-planner) to create {tasks_ref} before proceeding") from None
        available_docs = []

    return {
        "CONTEXT_KIND": "bug",
        "BUG_ID": bug_id,
        "FINDINGS": list(findings),
        "PRODUCT_VERSION": product_version,
        "BUG_PACKAGE": str(root / reference),
        "AUTHORIZATION": str(root / auth_ref),
        "CONTRACTS": contracts_out,
        "TASKS": str(tasks_path),
        "AVAILABLE_DOCS": available_docs,
    }
