"""CLI adapters for Core FileHelper-backed structured data contract read/update."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer

from ..file_helper import FileHelper, FileHelperError
from ._commands import core_app, emit_json, fail, project_directory
from .data_contracts import (
    read_artifact,
    record_human_decision,
    update_artifact,
    write_scenario_state,
)


def _parse_json_option(raw: str | None, file_rel: str | None, root: Path, label: str) -> dict[str, Any]:
    if raw and file_rel:
        raise ValueError(f"Pass only one of --{label} or --{label}-file.")
    if not raw and not file_rel:
        raise ValueError(f"One of --{label} or --{label}-file is required.")
    if file_rel:
        with FileHelper(root) as files:
            text = files.read_text(file_rel)
    else:
        text = raw or ""
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError(f"--{label} must be a JSON object.")
    return parsed


@core_app.command("read")
def core_read(
    kind: str = typer.Option(..., "--kind", help="Artifact kind: governance, tasks, uat, contract, domain-rules, acceptance, research, explore, refactor, bug, or cleanup."),
    artifact_path: str = typer.Option("", "--path", help="Project-relative path to JSON artifact (optional for domain-rules)."),
    item_id: list[str] | None = typer.Option(None, "--id", help="Target task_id or uat_id (repeatable)."),
    story_id: list[str] | None = typer.Option(None, "--story-id", help="Target story_id for contract."),
    req_id: list[str] | None = typer.Option(None, "--req-id", help="Target req_id for contract."),
    sc_id: list[str] | None = typer.Option(None, "--sc-id", help="Target sc_id for contract."),
    obligation_id: list[str] | None = typer.Option(None, "--obligation-id", help="Target obligation_id for contract."),
    anchor: list[str] | None = typer.Option(None, "--anchor", help="Target prototype anchor for contract."),
    scope_id: list[str] | None = typer.Option(None, "--scope-id", help="Target scope_id for contract."),
    domain_id: list[str] | None = typer.Option(None, "--domain-id", help="Target domain_id for contract or domain-rules."),
    requirement_type: list[str] | None = typer.Option(None, "--requirement-type", help="Target requirement_type for domain-rules."),
    authorized_ref: list[str] | None = typer.Option(None, "--authorized-ref", help="Authorized ref scope filter."),
    excluded_ref: list[str] | None = typer.Option(None, "--excluded-ref", help="Excluded ref scope filter."),
    no_deps: bool = typer.Option(False, "--no-deps", help="Omit dependency summaries for tasks."),
    project_path: Path | None = typer.Option(None, "--project-root", help="Explicit project root."),
    json_output: bool = typer.Option(True, "--json/--no-json", help="Emit JSON result."),
) -> None:
    """Read and project a structured JSON data contract by ID via Core FileHelper."""
    root = project_directory(project_path)
    result = read_artifact(
        root,
        artifact_kind=kind,
        rel_path=artifact_path,
        ids=list(item_id) if item_id else None,
        include_dependencies=not no_deps,
        authorized_refs=list(authorized_ref) if authorized_ref else None,
        excluded_refs=list(excluded_ref) if excluded_ref else None,
        story_ids=list(story_id) if story_id else None,
        req_ids=list(req_id) if req_id else None,
        sc_ids=list(sc_id) if sc_id else None,
        obligation_ids=list(obligation_id) if obligation_id else None,
        anchors=list(anchor) if anchor else None,
        scope_ids=list(scope_id) if scope_id else None,
        domain_ids=list(domain_id) if domain_id else None,
        requirement_types=list(requirement_type) if requirement_type else None,
    )
    emit_json(result)
    if not result.get("valid"):
        raise typer.Exit(1)


@core_app.command("update")
def core_update(
    kind: str = typer.Option(..., "--kind", help="Artifact kind: governance, tasks, uat, contract, research, explore, refactor, bug, or cleanup."),
    artifact_path: str = typer.Option(..., "--path", help="Project-relative path to JSON artifact."),
    actor: str = typer.Option(..., "--actor", help="Canonical operation ID (e.g. sdd.tasks, sdd.implement)."),
    role: str | None = typer.Option(None, "--role", help="Native Role name (e.g. sdd-planner, sdd-implementer)."),
    mode: str | None = typer.Option(None, "--mode", help="Controlled operation mode (e.g. PLAN, EXECUTE)."),
    patch_json: str | None = typer.Option(None, "--patch", help="Inline JSON patch object."),
    patch_file: str | None = typer.Option(None, "--patch-file", help="Project-relative path to JSON patch file."),
    expected_digest: str | None = typer.Option(None, "--expected-digest", help="Expected live SHA-256 digest."),
    expected_revision: str | None = typer.Option(None, "--expected-revision", help="Expected live revision."),
    create: bool = typer.Option(False, "--create", help="Create a new artifact file (fails if already exists)."),
    assigned_task: list[str] | None = typer.Option(None, "--assigned-task", help="Assigned task ID (repeatable)."),
    run_id: str | None = typer.Option(None, "--run-id", help="Active workflow run ID for request binding."),
    request_id: str | None = typer.Option(None, "--request-id", help="Active pending request ID."),
    authorization_path: str | None = typer.Option(None, "--authorization", help="Project-relative DEC JSON path."),
    gate_id: str | None = typer.Option(None, "--gate-id", help="Deprecated no-op; APPROVED contract freezes are executed exclusively by the Workflow Engine Gate."),
    project_path: Path | None = typer.Option(None, "--project-root", help="Explicit project root."),
    json_output: bool = typer.Option(True, "--json/--no-json", help="Emit JSON result."),
) -> None:
    """Apply a locked, field-level, schema-validated atomic update via Core FileHelper."""
    root = project_directory(project_path)
    try:
        patch = _parse_json_option(patch_json, patch_file, root, "patch")
    except (FileHelperError, OSError, ValueError) as exc:
        fail(str(exc), json_output=json_output)

    parsed_rev: int | str | None = expected_revision
    if expected_revision is not None and kind == "tasks":
        try:
            parsed_rev = int(expected_revision)
        except ValueError:
            fail(f"--expected-revision for tasks must be an integer, got {expected_revision!r}", json_output=json_output)

    result = update_artifact(
        root,
        artifact_kind=kind,
        rel_path=artifact_path,
        actor=actor,
        role=role,
        mode=mode,
        patch=patch,
        expected_digest=expected_digest,
        expected_revision=parsed_rev,
        create=create,
        assigned_tasks=list(assigned_task) if assigned_task else None,
        run_id=run_id,
        request_id=request_id,
        authorization_path=authorization_path,
        gate_id=gate_id,
    )
    emit_json(result)
    if not result.get("valid"):
        raise typer.Exit(1)


@core_app.command("record-decision")
def core_record_decision(
    decision_path: str = typer.Option(..., "--path", help="Project-relative decisions/DEC-###.json output path."),
    decision_id: str = typer.Option(..., "--decision-id", help="Decision ID (DEC-###)."),
    decision_kind: str = typer.Option(..., "--kind", help="Decision kind (e.g. REVIEW_APPROVAL, DELIVERY_AUTHORIZATION, ACCEPTANCE_SIGNOFF)."),
    run_id: str = typer.Option(..., "--run-id", help="Active workflow run ID containing the completed approving human gate."),
    gate: str = typer.Option(..., "--gate", help="Completed approving gate step ID or gate_id inside the workflow run."),
    verdict: str | None = typer.Option(None, "--verdict", help="Optional verdict cross-checked against the bound gate choice (APPROVE or PARTIAL_APPROVE)."),
    object_kind: str = typer.Option(..., "--object-kind", help="Target object kind (requirement_contract, product_release, etc.)."),
    object_id: str = typer.Option(..., "--object-id", help="Target object identifier."),
    version: str = typer.Option(..., "--version", help="Target version or revision."),
    digest_file: list[str] = typer.Option(..., "--digest-file", help="Project-relative file to hash into content_digests (repeatable)."),
    include: list[str] = typer.Option(..., "--include", help="Included scope item/ref (repeatable)."),
    exclude: list[str] | None = typer.Option(None, "--exclude", help="Excluded scope item/ref (repeatable)."),
    contract_id: str | None = typer.Option(None, "--contract-id", help="Optional target contract_id."),
    contract_revision: str | None = typer.Option(None, "--contract-revision", help="Optional target contract_revision (vN)."),
    signoff_granularity: str | None = typer.Option(None, "--signoff-granularity", help="Optional ITEM, BATCH, or RELEASE for ACCEPTANCE_SIGNOFF."),
    prerequisite: list[str] | None = typer.Option(None, "--prerequisite", help="Prerequisite DEC-### ID (repeatable)."),
    rationale: str | None = typer.Option(None, "--rationale", help="Optional decision rationale."),
    project_path: Path | None = typer.Option(None, "--project-root", help="Explicit project root."),
    json_output: bool = typer.Option(True, "--json/--no-json", help="Emit JSON result."),
) -> None:
    """Deterministically serialize and validate a DEC-### human decision record from workflow gate state."""
    root = project_directory(project_path)
    result = record_human_decision(
        root,
        rel_path=decision_path,
        decision_id=decision_id,
        decision_kind=decision_kind,
        verdict=verdict,
        object_kind=object_kind,
        object_id=object_id,
        version=version,
        digest_paths=list(digest_file),
        included=list(include),
        excluded=list(exclude) if exclude else (),
        run_id=run_id,
        gate_step_or_id=gate,
        contract_id=contract_id,
        contract_revision=contract_revision,
        signoff_granularity=signoff_granularity,
        prerequisites=list(prerequisite) if prerequisite else None,
        rationale=rationale,
    )
    emit_json(result)
    if not result.get("valid"):
        raise typer.Exit(1)


@core_app.command("write-state")
def core_write_state(
    state_path: str = typer.Option(..., "--path", help="Project-relative scenario-state JSON output path."),
    scenario: str = typer.Option("sdd", "--scenario", help="Scenario identifier (sdd, deliver, refactor, accept)."),
    outcome: str = typer.Option("", "--outcome", help="Domain outcome (READY_FOR_ACCEPTANCE, REFACTOR_VERIFIED, VERIFIED, ACCEPTED, etc.)."),
    product_version: str = typer.Option("", "--product-version", help="Verified build product_version."),
    human_decision_state: str = typer.Option("PENDING", "--human-decision-state", help="Human decision state (PENDING, APPROVED, PARTIAL_APPROVED, etc.)."),
    domain_json: str | None = typer.Option(None, "--domain", help="Extra JSON fields merged into domain_result (scope, required_verifications, evidence_refs)."),
    domain_file: str | None = typer.Option(None, "--domain-file", help="Project-relative JSON file merged into domain_result."),
    payload_json: str | None = typer.Option(None, "--payload", help="Complete scenario-state JSON payload object."),
    payload_file: str | None = typer.Option(None, "--payload-file", help="Project-relative JSON file containing complete scenario-state payload."),
    evidence_file: list[str] | None = typer.Option(None, "--evidence-file", help="Project-relative EVD-### JSON file to embed (repeatable)."),
    decision_file: str | None = typer.Option(None, "--decision-file", help="Optional DEC-### JSON file to embed as human_decision."),
    project_path: Path | None = typer.Option(None, "--project-root", help="Explicit project root."),
    json_output: bool = typer.Option(True, "--json/--no-json", help="Emit JSON result."),
) -> None:
    """Deterministically serialize and validate an engineering exit or closeout scenario-state JSON file."""
    root = project_directory(project_path)
    full_payload: dict[str, Any] | None = None
    extra: dict[str, Any] = {}
    if payload_json or payload_file:
        try:
            full_payload = _parse_json_option(payload_json, payload_file, root, "payload")
        except (FileHelperError, OSError, ValueError) as exc:
            fail(str(exc), json_output=json_output)
    else:
        if not outcome or not product_version:
            fail("--outcome and --product-version are required unless --payload or --payload-file is passed.", json_output=json_output)
        if domain_json or domain_file:
            try:
                extra = _parse_json_option(domain_json, domain_file, root, "domain")
            except (FileHelperError, OSError, ValueError) as exc:
                fail(str(exc), json_output=json_output)
    result = write_scenario_state(
        root,
        rel_path=state_path,
        scenario=scenario,
        outcome=outcome,
        product_version=product_version,
        human_decision_state=human_decision_state,
        domain_result_extra=extra,
        evidence_paths=list(evidence_file) if evidence_file else (),
        decision_path=decision_file,
        payload=full_payload,
    )
    emit_json(result)
    if not result.get("valid"):
        raise typer.Exit(1)
