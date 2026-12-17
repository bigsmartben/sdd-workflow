"""Resolve an approved refactor work package without selecting a Feature."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from contract_check import (
    check_evidence,
    checked_regular_file,
    load_strict_json,
    validate_contract,
    verify_authorization,
)

_PACKAGE_PATH = re.compile(r"refactors/(REF-[0-9]{3,})/(v[1-9][0-9]*)/work-package\.json")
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

    kinds = set()
    evidence_ids = set()
    for baseline in baselines:
        record = _checked_document(root, baseline)
        # Once migration starts, the authorized records describe historical
        # source. Keep verifying their bound bytes and live contract references.
        _require_valid(check_evidence(
            root, record, product_version=baseline_version,
            expected_target_refs=(refactor_id,), verify_source_digests=not in_progress,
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
        _require_valid(validate_contract(root, doc))
        if doc.get("lifecycle_state") != "APPROVED":
            raise ValueError(f"{contract} must describe an approved requirement contract")

    tasks_ref = (directory / "tasks.md").as_posix()
    tasks = root / tasks_ref
    try:
        tasks = checked_regular_file(root, tasks_ref)
        available_docs = ["tasks.md"]
    except FileNotFoundError:
        if require_tasks or in_progress:
            raise ValueError(f"Run sdd-tasks to create {tasks_ref} before proceeding") from None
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
