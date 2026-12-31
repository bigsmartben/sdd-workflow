"""Helpers to stage valid, digest-verified Deliver exit artifacts in tests."""

from __future__ import annotations

import atexit
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from typing import Any

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"


def _write_junit(project: Path, filename: str, cases: list[tuple[str, str, str]]) -> str:
    child = {"PASSED": "", "FAILED": '<failure message="assert"/>', "SKIPPED": "<skipped/>"}
    rows = "".join(
        f'<testcase classname="{cls}" name="{name}">{child[status]}</testcase>'
        for cls, name, status in cases
    )
    raw = (
        f'<?xml version="1.0" encoding="utf-8"?>\n'
        f'<testsuites><testsuite name="pytest">{rows}</testsuite></testsuites>\n'
    ).encode("utf-8")
    path = project / "test-results" / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def make_tasks_json(
    tasks: list[dict[str, Any]],
    *,
    kind: str = "feature",
    contract_id: str | None = "wrong-char-retry",
    contract_revision: str | None = "v1",
    contract_path: str | None = "specs/001-wrong-char-retry/v1/contract.json",
    uat_path: str | None = "specs/001-wrong-char-retry/v1/uat.json",
    prototype_path: str | None = "specs/001-wrong-char-retry/v1/prototype.html",
    explore_dir: str | None = None,
    experiment_id: str | None = None,
    bug_id: str | None = None,
    refactor_id: str | None = None,
    refactor_revision: str | None = None,
    phases: list[dict[str, Any]] | None = None,
    verification_coverage: list[dict[str, Any]] | None = None,
    research_evidence: list[dict[str, Any]] | None = None,
    revision: int = 1,
) -> dict[str, Any]:
    """Build a schema-valid tasks.json v1.0 document for workflow and script tests."""
    if kind == "explore":
        kind = "experiment"
    normalized_tasks: list[dict[str, Any]] = []
    for raw in tasks:
        item = dict(raw)
        item.setdefault("story_id", "US1" if kind == "feature" else None)
        item.setdefault("phase_id", "P1")
        item.setdefault("mode", None)
        item.setdefault("depends", [])
        item.setdefault("done_when", "tests pass")
        item.setdefault("status", "PENDING")
        item.setdefault("verified_evidence_refs", [])
        item.setdefault("research_conclusion", None)
        normalized_tasks.append(item)
    context: dict[str, Any] = {"kind": kind}
    if kind == "feature":
        if contract_id is not None:
            context["contract_id"] = contract_id
        if contract_revision is not None:
            context["contract_revision"] = contract_revision
        if contract_path is not None:
            context["contract_path"] = contract_path
        context["uat_path"] = uat_path
        context["prototype_path"] = prototype_path
    elif kind == "experiment":
        context["explore_dir"] = explore_dir or "tests/explore/EXP-001-demo"
        context["experiment_id"] = experiment_id or "EXP-001"
    elif kind == "bug":
        context["bug_id"] = bug_id or "BUG-001"
    elif kind == "refactor":
        context["refactor_id"] = refactor_id or "REF-001"
        context["refactor_revision"] = refactor_revision or "v1"
    return {
        "schema_version": "1.0",
        "artifact": "tasks",
        "revision": revision,
        "context": context,
        "phases": phases if phases is not None else [
            {
                "phase_id": "P1",
                "title": "Phase 1",
                "story_id": "US1" if kind == "feature" else None,
                "priority": "P1",
                "goal": "Deliver scoped tasks",
                "independent_outcome": "Scoped tasks verified",
                "checkpoint": "Phase 1 complete",
            }
        ],
        "tasks": normalized_tasks,
        "verification_coverage": verification_coverage if verification_coverage is not None else [],
        "research_evidence": research_evidence if research_evidence is not None else [],
    }


def make_deliver_exit_tasks_json(
    *,
    status: str = "PENDING",
    partial_fr001_only: bool = False,
    extra_tasks: list[dict[str, Any]] | None = None,
    revision: int = 1,
    verified_evidence_refs: list[str] | None = None,
    description: str = "Implement retry",
    done_when: str = "test passes",
) -> dict[str, Any]:
    """Build a valid tasks.json v1.0 covering the reference wrong-char-retry/v1 contract."""
    if partial_fr001_only:
        refs = ["US1", "FR-001", "proto:retry-entry", "UAT-002"]
        vc = [
            {"condition_id": "FR-001/UNIT", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": done_when},
            {"condition_id": "FR-001/INTEGRATION", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T001", "depends": ["T001"], "done_when": done_when},
            {"condition_id": "UAT-002/DELIVERABLE", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T001", "depends": ["T001"], "done_when": done_when},
        ]
    else:
        refs = ["US1", "FR-001", "FR-002", "SC-001", "proto:retry-entry", "proto:retry-list", "proto:score-keep", "UAT-001", "UAT-002"]
        vc = [
            {"condition_id": "FR-001/UNIT", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": done_when},
            {"condition_id": "FR-002/UNIT", "source_id": "FR-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": done_when},
            {"condition_id": "SC-001/INTEGRATION", "source_id": "SC-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T001", "depends": ["T001"], "done_when": done_when},
            {"condition_id": "UAT-001/DELIVERABLE", "source_id": "UAT-001", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T001", "depends": ["T001"], "done_when": done_when},
            {"condition_id": "UAT-002/DELIVERABLE", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T001", "depends": [], "done_when": done_when},
        ]
    tasks: list[dict[str, Any]] = [
        {
            "task_id": "T001",
            "task_type": "FEATURE",
            "description": description,
            "refs": refs,
            "done_when": done_when,
            "status": status,
            "verified_evidence_refs": list(verified_evidence_refs or []),
        }
    ]
    if extra_tasks:
        tasks.extend(dict(t) for t in extra_tasks)
    return make_tasks_json(tasks, verification_coverage=vc, revision=revision)


def stage_accept_exit(
    project: Path,
    *,
    findings: tuple[str, ...] = ("F-001", "F-002"),
    product_version: str = "1.0.1",
    signoff_key: str = "release_signoff",
    prefix: str = "accept",
) -> dict:
    """Copy reference contract + phased JUnit reports + valid Accept repair/signoff states."""
    ref_root = FIXTURES_DIR / "reference_product"
    for rel in (
        "specs/001-wrong-char-retry/v1/contract.json",
        "specs/001-wrong-char-retry/v1/prototype.html",
        "specs/001-wrong-char-retry/v1/uat.json",
        "src/hanzi_practice/retry.py",
    ):
        src = ref_root / rel
        dst = project / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    before_cases = [
        ("tests.unit.test_retry", f"test_{f.lower().replace('-', '_')}_reg", "FAILED")
        for f in findings
    ]
    after_cases = [
        ("tests.unit.test_retry", f"test_{f.lower().replace('-', '_')}_reg", "PASSED")
        for f in findings
    ]
    before_file = f"{prefix}-before-1.0.0.xml"
    after_file = f"{prefix}-after-{product_version}.xml"
    before_digest = _write_junit(project, before_file, before_cases)
    after_digest = _write_junit(project, after_file, after_cases)

    def make_repair_state(outcome: str, name: str) -> str:
        state = {
            "scenario": "accept",
            "execution_status": "completed",
            "product_version": product_version,
            "human_decision_state": "PENDING",
            "test_reports": [
                {
                    "report_id": "RUN-B1",
                    "path": f"test-results/{before_file}",
                    "format": "junit-xml",
                    "digest": before_digest,
                    "product_version": "1.0.0",
                    "contract_revision": "v1",
                    "entrypoint": f"python -m pytest tests -q --junitxml=test-results/{before_file}",
                    "phase": "BEFORE_FIX",
                },
                {
                    "report_id": "RUN-A1",
                    "path": f"test-results/{after_file}",
                    "format": "junit-xml",
                    "digest": after_digest,
                    "product_version": product_version,
                    "contract_revision": "v1",
                    "entrypoint": f"python -m pytest tests -q --junitxml=test-results/{after_file}",
                    "phase": "AFTER_FIX",
                },
            ],
            "evidence_records": [],
            "domain_result": {
                "outcome": outcome,
                "scope": {
                    "object_id": "wrong-char-retry",
                    "contract_revision": "v1",
                    "included": list(findings),
                    "excluded": [],
                },
                "required_verifications": [
                    {
                        "condition_ref": fid,
                        "layer": "UNIT",
                        "finding_refs": [fid],
                        "tests": [f"tests.unit.test_retry::test_{fid.lower().replace('-', '_')}_reg"],
                        "before_fix": {
                            "report_id": "RUN-B1",
                            "product_version": "1.0.0",
                            "comparable_conditions": True,
                        },
                    }
                    for fid in findings
                ],
                "human_decision_state": "PENDING",
            },
        }
        (project / name).write_text(json.dumps(state), encoding="utf-8")
        return name

    verified_path = make_repair_state("VERIFIED", f"{prefix}-verified.json")
    reaccept_path = make_repair_state("READY_FOR_REACCEPTANCE", f"{prefix}-reaccept.json")

    dec = deepcopy(json.loads((FIXTURES_DIR / "accept_valid.json").read_text(encoding="utf-8"))[signoff_key])
    scope = dec["scope"]
    human_state = "APPROVED" if dec["verdict"] == "APPROVE" else "PARTIAL_APPROVED"
    # Stage a live READY_FOR_ACCEPTANCE engineering exit state matching the accepted build/scope.
    eng_exit_path = f"{prefix}-engineering-exit-{dec['target']['version']}.json"
    eng_template = deepcopy(
        json.loads((FIXTURES_DIR / "deliver_valid.json").read_text(encoding="utf-8"))[
            "state_ready_for_acceptance"
        ]
    )
    eng_ver = dec["target"]["version"]
    eng_exit_state = eng_template
    eng_exit_state["product_version"] = eng_ver
    eng_exit_state["test_reports"] = [
        {
            "report_id": "RUN-A1",
            "path": f"test-results/{after_file}",
            "format": "junit-xml",
            "digest": after_digest,
            "product_version": eng_ver,
            "contract_revision": dec["target"]["contract_revision"],
            "entrypoint": f"python -m pytest tests -q --junitxml=test-results/{after_file}",
        }
    ]
    eng_exit_state["evidence_records"][0]["version_binding"]["product_version"]["version_id"] = eng_ver
    eng_exit_state["domain_result"]["scope"] = {
        "object_id": dec["target"]["object_id"],
        "contract_revision": dec["target"]["contract_revision"],
        "included": list(scope["included"]),
        "excluded": list(scope["excluded"]),
    }
    test_names = [
        f"tests.unit.test_retry::test_{f.lower().replace('-', '_')}_reg" for f in findings
    ]
    deliv_ref = next((r for r in scope["included"] if r.startswith("UAT-")), scope["included"][0])
    eng_exit_state["domain_result"]["required_verifications"] = [
        {"condition_ref": ref, "layer": "UNIT", "tests": test_names}
        for ref in scope["included"]
        if ref.startswith(("FR-", "SC-", "UAT-"))
    ] + [
        {"condition_ref": deliv_ref, "layer": "DELIVERABLE", "evidence_refs": ["EVD-010"]}
    ]
    (project / eng_exit_path).write_text(json.dumps(eng_exit_state), encoding="utf-8")

    accepted_state = {
        "scenario": "accept",
        "execution_status": "completed",
        "product_version": dec["target"]["version"],
        "human_decision_state": human_state,
        "human_decision": dec,
        "engineering_exit_ref": eng_exit_path,
        "uat_progress": [
            {
                "uat_id": ref,
                "status": "ACCEPTED",
                "product_version": dec["target"]["version"],
                "decision_id": dec["decision_id"],
            }
            for ref in scope["included"]
            if ref.startswith("UAT-")
        ],
        "domain_result": {
            "outcome": "ACCEPTED",
            "scope": {
                "object_id": dec["target"]["object_id"],
                "contract_revision": dec["target"]["contract_revision"],
                "included": list(scope["included"]),
                "excluded": list(scope["excluded"]),
                "signoff_granularity": scope["signoff_granularity"],
            },
            "engineering_verification_status": "INCOMPLETE",
            "deliver_exit_satisfied": False,
        },
    }
    accepted_path = f"{prefix}-accepted-{signoff_key}.json"
    (project / accepted_path).write_text(json.dumps(accepted_state), encoding="utf-8")

    return {
        "prepare": {
            "outcome": "CONTRACT_UAT",
            "product_version": product_version,
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "engineering_exit_path": eng_exit_path,
        },
        "engineering_exit_path": eng_exit_path,
        "verified": {"outcome": "VERIFIED", "state_path": verified_path},
        "verified_path": verified_path,
        "reaccept": {"outcome": "READY_FOR_REACCEPTANCE", "human_decision_state": "PENDING", "state_path": reaccept_path},
        "reaccept_path": reaccept_path,
        "record_signoff": {"outcome": "ACCEPTED", "decision_id": dec["decision_id"]},
        "accepted": {"outcome": "ACCEPTED", "human_decision_state": human_state, "state_path": accepted_path},
        "accepted_path": accepted_path,
        "signoff_version": dec["target"]["version"],
        "decision_id": dec["decision_id"],
    }


def _sha256_path(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class GateTestAuthority:
    """Real OpenSSH Ed25519 keypair + external allowed_signers trust anchor for tests."""

    root: Path
    signer: str
    private_key: Path
    public_key: Path
    trust_anchor: Path

    def attest(
        self,
        project: Path,
        run_id: str,
        gate: dict[str, Any],
        choice: str,
        *,
        rel_path: str | None = None,
        channel: str = "native_select",
        harness: str = "test-harness",
        interaction_id: str | None = None,
    ) -> dict[str, Any]:
        """Sign a real OpenSSH sshsig ``sdd_gate_attestation`` JSON file for *gate*."""
        from sdd_workflow.workflows.step.gate import create_gate_attestation

        gid = gate["gate_id"]
        out_rel = rel_path or f".sdd/attestations/gate-{gid}.json"
        return create_gate_attestation(
            project_root=project,
            run_id=run_id,
            gate_id=gid,
            choice=choice,
            signer=self.signer,
            key_path=self.private_key,
            output_rel_path=out_rel,
            channel=channel,
            harness=harness,
            interaction_id=interaction_id or f"int-{gid[:8]}",
            trust_anchor=self.trust_anchor,
        )


def create_gate_test_authority(
    directory: Path,
    *,
    signer: str = "human-reviewer@example.test",
) -> GateTestAuthority:
    """Generate a real Ed25519 keypair and mode-0600 allowed_signers file in *directory*."""
    directory.mkdir(parents=True, exist_ok=True)
    private_key = directory / "id_ed25519"
    public_key = directory / "id_ed25519.pub"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(private_key)],
        check=True,
        capture_output=True,
    )
    pub_text = public_key.read_text(encoding="utf-8").strip()
    trust_anchor = directory / "gate-allowed-signers"
    trust_anchor.write_text(f"{signer} {pub_text}\n", encoding="utf-8")
    if os.name != "nt":
        os.chmod(private_key, 0o600)
        os.chmod(trust_anchor, 0o600)
    return GateTestAuthority(
        root=directory,
        signer=signer,
        private_key=private_key,
        public_key=public_key,
        trust_anchor=trust_anchor,
    )


@lru_cache(maxsize=1)
def get_test_gate_authority() -> GateTestAuthority:
    """Session-cached external Ed25519 test authority kept outside any pytest project root."""
    temp_root = Path(tempfile.mkdtemp(prefix="sdd-test-gate-authority-"))
    atexit.register(shutil.rmtree, temp_root, ignore_errors=True)
    return create_gate_test_authority(temp_root)


def sign_gate_attestation(
    project: Path,
    run_id: str,
    gate: dict[str, Any],
    choice: str,
    *,
    authority: GateTestAuthority | None = None,
    rel_path: str | None = None,
    client: str = "codex",
    channel: str = "native_select",
    interaction_id: str | None = None,
) -> dict[str, Any]:
    """Create a real signed ``sdd_gate_attestation`` JSON file for a paused gate."""
    auth = authority or get_test_gate_authority()
    return auth.attest(
        project,
        run_id,
        gate,
        choice,
        rel_path=rel_path,
        channel=channel,
        harness=client,
        interaction_id=interaction_id,
    )


def _find_persisted_gate_decision(project: Path, run_id: str, gate_id: str) -> dict[str, Any] | None:
    state_path = project / ".sdd" / "workflows" / "runs" / run_id / "state.json"
    if not state_path.is_file():
        return None
    data = json.loads(state_path.read_text(encoding="utf-8"))
    for entry in (data.get("step_results") or {}).values():
        if not isinstance(entry, dict):
            continue
        output = entry.get("output") or {}
        if not isinstance(output, dict):
            continue
        last_dec = output.get("last_decision")
        if isinstance(last_dec, dict) and last_dec.get("gate_id") == gate_id:
            return last_dec
        for dec in output.get("decisions") or []:
            if isinstance(dec, dict) and dec.get("gate_id") == gate_id:
                return dec
    return None


def bind_decision_to_gate(
    project: Path,
    decision_rel_path: str,
    gate: dict[str, Any],
    choice: str,
    *,
    run_id: str | None = None,
    attestation: dict[str, Any] | None = None,
    client: str = "codex",
    channel: str = "native_select",
    interaction_id: str | None = None,
    verdict: str | None = None,
    included: list[str] | tuple[str, ...] | None = None,
    excluded: list[str] | tuple[str, ...] | None = None,
    prerequisites: list[str] | tuple[str, ...] | None = None,
    decision_id: str | None = None,
) -> str:
    """Bind an on-disk DEC-### JSON record to a real persisted cryptographically attested gate."""
    path = project / decision_rel_path
    doc = json.loads(path.read_text(encoding="utf-8"))
    gid = gate["gate_id"]
    persisted = _find_persisted_gate_decision(project, run_id, gid) if run_id else None
    prov = (persisted or {}).get("provenance") if isinstance(persisted, dict) else None

    if isinstance(prov, dict):
        source: dict[str, Any] = {
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": prov["reference"],
            "gate_id": gid,
            "step_id": persisted.get("step_id") or gate.get("step_id", ""),
            "choice": persisted.get("choice") or choice,
            "selection_channel": prov["channel"],
            "verification_method": prov["verification_method"],
            "signer": prov["signer"],
            "attestation_sha256": prov["attestation_sha256"],
            "harness": prov["harness"],
            "interaction_id": prov["interaction_id"],
        }
        prompt_digest = persisted.get("prompt_digest") or prov.get("prompt_digest") or gate.get("prompt_digest")
        if prompt_digest:
            source["prompt_digest"] = prompt_digest
        binding_digest = persisted.get("binding_digest") or prov.get("binding_digest") or gate.get("binding_digest")
        if binding_digest:
            source["binding_digest"] = binding_digest
    elif isinstance(attestation, dict):
        att_path = attestation["attestation_path"]
        source = {
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": f"sshsig:{gid}:{att_path}",
            "gate_id": gid,
            "step_id": attestation.get("step_id") or gate.get("step_id", ""),
            "choice": attestation.get("choice") or choice,
            "selection_channel": attestation.get("channel", channel),
            "verification_method": "sshsig_allowed_signers",
            "signer": attestation["signer"],
            "attestation_sha256": attestation["attestation_sha256"],
            "harness": attestation.get("harness", client),
            "interaction_id": attestation.get("interaction_id", interaction_id or f"int-{gid[:8]}"),
        }
        if attestation.get("prompt_digest") or gate.get("prompt_digest"):
            source["prompt_digest"] = attestation.get("prompt_digest") or gate["prompt_digest"]
        if attestation.get("binding_digest") or gate.get("binding_digest"):
            source["binding_digest"] = attestation.get("binding_digest") or gate["binding_digest"]
    else:
        iid = interaction_id or f"int-{gid[:8]}"
        source = {
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": f"sshsig:{gid}:.sdd/attestations/gate-{gid}.json",
            "gate_id": gid,
            "step_id": gate.get("step_id", ""),
            "choice": choice,
            "selection_channel": channel,
            "verification_method": "sshsig_allowed_signers",
            "signer": "human-reviewer@example.test",
            "attestation_sha256": "sha256:" + hashlib.sha256(f"{gid}:{choice}".encode("utf-8")).hexdigest(),
            "harness": client,
            "interaction_id": iid,
        }
        if gate.get("prompt_digest"):
            source["prompt_digest"] = gate["prompt_digest"]
        if gate.get("binding_digest"):
            source["binding_digest"] = gate["binding_digest"]
    if run_id:
        source["run_id"] = run_id
    doc["source"] = source
    if verdict is not None:
        doc["verdict"] = verdict
    if included is not None:
        doc.setdefault("scope", {})["included"] = list(included)
    if excluded is not None:
        doc.setdefault("scope", {})["excluded"] = list(excluded)
    if prerequisites is not None:
        doc["prerequisites"] = list(prerequisites)
    if decision_id is not None:
        doc["decision_id"] = decision_id
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return decision_rel_path


def stage_human_decision(
    project: Path,
    *,
    decision_id: str,
    decision_kind: str,
    object_kind: str,
    object_id: str,
    version: str,
    target_files: list[str] | tuple[str, ...],
    included: list[str] | tuple[str, ...],
    excluded: list[str] | tuple[str, ...] = (),
    prerequisites: list[str] | tuple[str, ...] = (),
    contract_id: str | None = None,
    contract_revision: str | None = None,
    rel_path: str | None = None,
    create_missing: bool = False,
    verdict: str = "APPROVE",
    source_override: dict | None = None,
) -> str:
    """Write a schema-valid, live-digest-bound human DEC-### JSON record and return its relative path."""
    digests: dict[str, str] = {}
    for rel in target_files:
        fp = project / rel
        if not fp.exists() and create_missing:
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(f"# Placeholder for {rel}\n", encoding="utf-8")
        digests[rel] = _sha256_path(fp)
    target: dict = {
        "object_kind": object_kind,
        "object_id": object_id,
        "version": version,
        "content_digests": digests,
    }
    if contract_id is not None:
        target["contract_id"] = contract_id
    if contract_revision is not None:
        target["contract_revision"] = contract_revision
    source = dict(source_override) if source_override is not None else {
        "channel": "workflow_gate",
        "trust_level": "verified_human",
        "reference": f"fixture:{decision_id}:{decision_kind}",
    }
    record: dict = {
        "schema_version": "1.0",
        "decision_id": decision_id,
        "decision_kind": decision_kind,
        "verdict": verdict,
        "actor": {"actor_id": "owner-fixture", "actor_kind": "human", "role": "owner"},
        "source": source,
        "target": target,
        "scope": {"included": list(included), "excluded": list(excluded)},
        "decided_at": "2026-12-23T00:00:00Z",
    }
    if prerequisites:
        record["prerequisites"] = list(prerequisites)
    out_rel = rel_path or f"decisions/{decision_id}-{decision_kind.lower()}.json"
    out_path = project / out_rel
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return out_rel


def stage_research_auth_pair(
    project: Path,
    *,
    review_id: str,
    auth_id: str,
    object_id: str,
    version: str = "v1",
    target_files: list[str] | tuple[str, ...],
    included: list[str] | tuple[str, ...],
    excluded: list[str] | tuple[str, ...] = (),
    object_kind: str = "acceptance_batch",
    review_rel_path: str | None = None,
    auth_rel_path: str | None = None,
) -> tuple[str, str]:
    """Stage matching REVIEW_APPROVAL and DELIVERY_AUTHORIZATION records for research/experiment auth."""
    review_rel = stage_human_decision(
        project,
        decision_id=review_id,
        decision_kind="REVIEW_APPROVAL",
        object_kind=object_kind,
        object_id=object_id,
        version=version,
        target_files=target_files,
        included=included,
        excluded=excluded,
        rel_path=review_rel_path,
    )
    auth_rel = stage_human_decision(
        project,
        decision_id=auth_id,
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind=object_kind,
        object_id=object_id,
        version=version,
        target_files=target_files,
        included=included,
        excluded=excluded,
        prerequisites=[review_id],
        rel_path=auth_rel_path,
    )
    return review_rel, auth_rel


def add_ui_evidence(project: Path, contract_rel: str, record: dict) -> None:
    """Attach browser observations to a workflow fixture after the contract freezes."""
    contract_path = project / contract_rel
    contract = json.loads(contract_path.read_bytes())
    basis = contract["prototype"]["comparison"]
    record["version_binding"]["contract_ref"]["content_digests"][contract_rel] = "sha256:" + hashlib.sha256(contract_path.read_bytes()).hexdigest()
    checks = record["actual_result"]["ui_checks"] = []
    for scenario in json.loads((project / contract["uat"]["path"]).read_bytes())["scenarios"]:
        uid = scenario["uat_id"]
        for anchor in scenario["prototype_refs"]:
            record["subject"]["target_refs"].append("proto:" + anchor)
        for view in basis["viewports"]:
            row = dict(uat_id=uid, viewport=view, locale=basis["locale"], role=scenario["role"],
                       visual="PASSED", behavior="PASSED", observed="Only the timestamp differs.")
            for field in ("prototype_render", "product_render", "assertion_report"):
                path = f"{uid}-{view}-{field}"
                (project / path).write_bytes(path.encode())
                record["actual_result"]["artifacts"].append(path)
                record["version_binding"]["source_digests"][path] = "sha256:" + hashlib.sha256((project / path).read_bytes()).hexdigest()
                row[field] = path
            checks.append(row)


def split_reports(tmp_path: Path, base: dict) -> list[dict]:
    """Preserve the same case results across independent implement and QA reports."""
    reports = []
    for layer in ("unit", "integration"):
        tree = ET.parse(tmp_path / base["path"])
        suite = tree.find("testsuite")
        for case in list(suite):
            if not case.get("classname").startswith(f"tests.{layer}."):
                suite.remove(case)
        suite.set("tests", str(len(suite)))
        raw = ET.tostring(tree.getroot())
        path = f"test-results/{layer}.xml"
        (tmp_path / path).write_bytes(raw)
        reports.append(
            {**base, "report_id": layer, "path": path, "digest": "sha256:" + hashlib.sha256(raw).hexdigest()}
        )
        if "case_bindings" in base:
            reports[-1]["case_bindings"] = [row for row in base["case_bindings"] if row["layer"] == layer.upper()]
    return reports


def stage_deliver_exit(project: Path, *, state_name: str = "deliver-state.json") -> dict:
    """Copy reference contract + passing JUnit report into *project* and write a valid exit state.

    Also writes live-digest-bound ``contract.json`` v2.0, ``REVIEW_APPROVAL``, and
    ``DELIVERY_AUTHORIZATION`` DEC records so deterministic ``verify_authorization``
    checks pass against real files on disk.
    """
    ref_root = FIXTURES_DIR / "reference_product"
    for rel in (
        "specs/001-wrong-char-retry/v1/contract.json",
        "specs/001-wrong-char-retry/v1/prototype.html",
        "specs/001-wrong-char-retry/v1/uat.json",
        "src/hanzi_practice/retry.py",
        "test-results/junit-1.0.0.xml",
    ):
        src = ref_root / rel
        dst = project / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    state = deepcopy(
        json.loads((FIXTURES_DIR / "deliver_valid.json").read_text(encoding="utf-8"))[
            "state_ready_for_acceptance"
        ]
    )
    (project / state_name).write_text(json.dumps(state), encoding="utf-8")

    contract_rel = "specs/001-wrong-char-retry/v1/contract.json"
    proto_rel = "specs/001-wrong-char-retry/v1/prototype.html"
    uat_rel = "specs/001-wrong-char-retry/v1/uat.json"

    scope = state["domain_result"]["scope"]
    dec_dir = project / "decisions"
    used_nums = [
        int(m.group(1))
        for p in (dec_dir.glob("DEC-*.json") if dec_dir.is_dir() else ())
        if (m := re.match(r"^DEC-(\d+)", p.name))
    ]
    next_num = max(used_nums, default=0) + 1
    rev_id = f"DEC-{next_num:03d}"
    auth_id = f"DEC-{next_num + 1:03d}"
    review_rel = stage_human_decision(
        project,
        decision_id=rev_id,
        decision_kind="REVIEW_APPROVAL",
        object_kind="requirement_contract",
        object_id=scope["object_id"],
        version=scope["contract_revision"],
        contract_id=scope["object_id"],
        contract_revision=scope["contract_revision"],
        target_files=[contract_rel, proto_rel, uat_rel],
        included=scope["included"],
        excluded=scope["excluded"],
        rel_path=f"decisions/{rev_id}-review.json",
    )
    auth_rel = stage_human_decision(
        project,
        decision_id=auth_id,
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id=scope["object_id"],
        version=scope["contract_revision"],
        contract_id=scope["object_id"],
        contract_revision=scope["contract_revision"],
        target_files=[contract_rel, proto_rel, uat_rel],
        included=scope["included"],
        excluded=scope["excluded"],
        prerequisites=[rev_id],
        rel_path=f"decisions/{auth_id}-delivery.json",
    )

    required_conditions = [
        {"condition_ref": item["condition_ref"], "layer": item["layer"]}
        for item in state["domain_result"]["required_verifications"]
    ]
    return {
        "auth": {
            "outcome": "AUTHORIZED",
            "scope": deepcopy(scope),
            "contract_path": contract_rel,
            "review_approval_path": review_rel,
            "authorization_path": auth_rel,
        },
        "contract_path": contract_rel,
        "review_approval_path": review_rel,
        "authorization_path": auth_rel,
        "deliverable": {"outcome": "DELIVERABLE_READY", "product_version": state["product_version"]},
        "converge": {
            "outcome": "CONVERGED",
            "product_version": state["product_version"],
            "required_conditions": required_conditions,
            "required_verifications": deepcopy(state["domain_result"]["required_verifications"]),
            "test_reports": deepcopy(state["test_reports"]),
            "evidence_records": deepcopy(state["evidence_records"]),
        },
        "handoff": {
            "outcome": "READY_FOR_ACCEPTANCE",
            "human_decision_state": "PENDING",
            "state_path": state_name,
        },
        "state_path": state_name,
    }

# Explicit expectations for the version 5 reference product, independent of the
# production resolver. Earlier fixtures remain usable by historical state tests.
REFERENCE_CONDITIONS = {
    "UNIT": ["FR-001", "FR-002", "OBL-001/AC1"],
    "INTEGRATION": ["SC-001", "OBL-001/AC1"],
    "DELIVERABLE": ["proto:retry-entry", "proto:retry-list", "proto:score-keep", "UAT-001/PC1",
                    "UAT-002/PC1", "OBL-001/AC1", "GOV-PHASE"],
    "HUMAN": ["UAT-001/SJ1"],
}


def plan_reference_conditions(plan):
    rows = plan["verification_coverage"]
    tasks = [t for t in plan["tasks"] if t["task_type"] == "FEATURE"]
    for layer, refs in REFERENCE_CONDITIONS.items():
        for ref in refs:
            source = ref.split("/")[0]
            task = next((t for t in tasks if source in t["refs"]), None)
            if not task and source in ("GOV-PHASE", "OBL-001") and tasks:
                task = tasks[0]
                task["refs"].append(source)
            if not task:
                continue
            key = f"{ref}/{layer}"
            if not any(r["condition_id"] == key for r in rows):
                rows.append({"condition_id": key, "source_id": source, "layer": layer,
                             "kind": "HUMAN" if layer == "HUMAN" else "OBJECTIVE",
                             "responsible_task": None if layer == "HUMAN" else task["task_id"],
                             "depends": [task["task_id"]] if layer == "INTEGRATION" else [],
                             "done_when": f"Reference product meets {ref} at {layer}."})
    return plan


def reference_plan(**kwargs):
    return plan_reference_conditions(make_deliver_exit_tasks_json(**kwargs))


def reference_report(root, *, revision="v1", version="1.0.0"):
    """Synthetic native report for routing tests. No browser or human execution implied."""
    bindings = [{"test_id": f"reference-{layer}", "condition_refs": refs, "layer": layer}
                for layer, refs in REFERENCE_CONDITIONS.items() if layer != "HUMAN"]
    path = "test-results/reference.json"
    payload = json.dumps({"cases": [{"test_id": b["test_id"], "status": "PASSED"} for b in bindings]}).encode()
    (root / path).parent.mkdir(exist_ok=True)
    (root / path).write_bytes(payload)
    source = "src/hanzi_practice/retry.py"
    return {"environment": {"os": "Windows", "runtime": "python", "deployment_target": "local",
                            "data_profile": "sample", "contains_sensitive_data": False},
            "source_digests": {source: _sha256_path(root / source)},
            "report_id": "reference", "format": "test-json", "path": path, "entrypoint": "fixture-suite",
            "digest": "sha256:" + hashlib.sha256(payload).hexdigest(), "contract_revision": revision,
            "product_version": version, "case_bindings": bindings}


def reference_delivery(root, **kwargs):
    fx = stage_deliver_exit(root, **kwargs)
    qa = fx["converge"]
    report = qa["test_reports"][0]
    report["case_bindings"] = [
        {"test_id": test, "layer": row["layer"], "condition_refs": [row["condition_ref"]]}
        for row in qa["required_verifications"] for test in row.get("tests", [])
    ]
    native = reference_report(root)
    report.update({key: native[key] for key in ("source_digests", "environment")})
    qa["test_reports"].append(native)
    for layer, refs in REFERENCE_CONDITIONS.items():
        for ref in refs:
            if layer == "HUMAN":
                continue
            item = {"condition_ref": ref, "layer": layer}
            if item not in qa["required_conditions"]:
                qa["required_conditions"].append(item)
                qa["required_verifications"].append({**item, "tests": [f"reference-{layer}"]})
    return fx

def reuse_reference_plan(root, fx):
    """Supply verifiable prior cases for the no-work path without inventing tasks."""
    from sdd_workflow.workflows.step.validate import _load_contract_check

    cc = _load_contract_check()
    tools = cc.evidence_tools()
    report = reference_report(root)
    (root / "fixture-suite.py").write_text("# synthetic case inputs")
    env = {"os": "Windows", "runtime": "python", "deployment_target": "local",
           "data_profile": "sample", "contains_sensitive_data": False}
    spec = {"cases": [{**case, "asset_path": "fixture-suite.py", "inputs": [fx["contract_path"]]}
                      for case in report["case_bindings"]], "format": "test-json", "report_path": report["path"],
            "entrypoint": "fixture-suite", "product_version": "1.0.0", "environment": env, "contract_path": fx["contract_path"]}
    spec["execution_inputs"] = tools._union(tools.prepare(tools.ProjectInputs(root), spec)[0])
    ev = tools.collect(cc, tools.ProjectInputs(root), spec, "EVD-401", {})
    (root / "prior.json").write_text(json.dumps(ev))
    plan = make_tasks_json([])
    plan["zero_tasks_reason"] = {"category": "ALREADY_SATISFIED_BY_EVIDENCE", "reason": "Unchanged build."}
    sources = {}
    for row in report["case_bindings"]:
        for ref in row["condition_refs"]:
            sources.setdefault(ref.split("/")[0], set()).add(row["layer"])
    plan["satisfied_by_evidence"] = [{"source_id": source, "evidence_refs": ["prior.json"],
                                      "contract_revision": "v1", "product_version": "1.0.0", "environment": env,
                                      "verification_layers": sorted(layers), "basis": "Unchanged inputs."}
                                     for source, layers in sources.items()]
    path = "specs/001-wrong-char-retry/v1/tasks.json"
    (root / path).write_text(json.dumps(plan))
    return path


def specialist_report(root, target, layer, *, version="1.0.0", source=None, env=None):
    """Synthetic native case bindings in addition to role-specific evidence."""
    if not source:
        source = "src/specialist.py"
        (root / source).parent.mkdir(exist_ok=True)
        (root / source).write_text("VALUE = 1", encoding="utf-8")
    bindings = [
        {"test_id": "scope", "layer": layer, "condition_refs": [target]},
        {"test_id": "phase", "layer": "DELIVERABLE", "condition_refs": ["GOV-PHASE"]},
    ]
    if target.startswith("REF-"):
        bindings.append({"test_id": "metric", "layer": "INTEGRATION", "condition_refs": ["T-001/AC-001"]})
    (root / "evidence").mkdir(exist_ok=True)
    path = (root / source).with_suffix(".results.json")
    if target.startswith("REF-"):
        path = root / "evidence" / path.name
    path.write_text(json.dumps({"cases": [{"test_id": b["test_id"], "status": "PASSED"} for b in bindings]}))
    return {
        "report_id": "specialist", "format": "test-json", "path": path.relative_to(root).as_posix(),
        "digest": _sha256_path(path), "product_version": version, "contract_revision": "v1",
        "entrypoint": "specialist-suite", "case_bindings": bindings, "source_digests": {source: _sha256_path(root / source)},
        "environment": env or {"os": "Ubuntu 24.04", "runtime": "Python 3.12", "deployment_target": "local",
                               "data_profile": "synthetic", "contains_sensitive_data": False},
    }


def refactor_package(root, rid="REF-001", revision="v1", source="src/app.py"):
    """Start with the same template and pre-change records installed for the Architect."""
    repo = Path(__file__).resolve().parents[2]
    doc = json.loads((repo / "templates/refactor-template.json").read_bytes())
    sample = json.loads((repo / "tests/fixtures/contracts/refactor_valid.json").read_bytes())
    doc.update(package_id=rid, revision=revision, baseline_product_version="before")
    doc["targets"]["T-001"]["paths"] = [source]
    (root / source).parent.mkdir(parents=True, exist_ok=True)
    if not (root / source).exists():
        (root / source).write_text("VALUE = 1")
    for path, record in zip(doc["baseline_records"], sample["state_dual_verified"]["evidence_records"], strict=True):
        record["subject"].update(object_id=rid, target_refs=[rid, "T-001/AC-001"])
        record["version_binding"].update(product_version={"version_id": "before"}, source_digests={source: _sha256_path(root / source)})
        record["actual_result"]["metrics"] = {"T-001/AC-001": 23}
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(json.dumps(record))
        doc["content_digests"][path] = _sha256_path(root / path)
    return doc


def bind_refactor_result(root, state_path, evidence_paths):
    state = json.loads((root / state_path).read_bytes())
    package = Path(state_path).with_name("work-package.json").as_posix()
    state["domain_result"]["scope"]["included"] = ["T-001"]
    for record, path in zip(state["evidence_records"], evidence_paths, strict=True):
        rid = record["subject"]["object_id"]
        behavior = record["evidence_kind"] == "BEHAVIOR_BASELINE"
        record["version_binding"]["source_digests"][package] = _sha256_path(root / package)
        record["subject"]["target_refs"].append("T-001/AC-001")
        record["actual_result"]["metrics"] = {rid: True} if behavior else {"T-001/AC-001": 0}
        (root / path).write_text(json.dumps(record))
    (root / state_path).write_text(json.dumps(state))
