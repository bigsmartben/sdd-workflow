"""Tests for #44 unified five-scenario artifact, authorization, state, and evidence contracts."""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACTS_DIR = REPO_ROOT / "contracts"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "contracts"
REF_PRODUCT_DIR = FIXTURES_DIR / "reference_product"
VALIDATOR_SCRIPT = REPO_ROOT / "scripts" / "python" / "contract_check.py"

sys.path.insert(0, str(VALIDATOR_SCRIPT.parent))
_PREV_DONT_WRITE_BYTECODE = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    import contract_check  # noqa: E402
finally:
    sys.dont_write_bytecode = _PREV_DONT_WRITE_BYTECODE


def _load_fixture(name: str) -> dict:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def _mixed_accept_state() -> dict:
    state = _load_fixture("accept_valid.json")["state_verified_pending_human"]
    state["findings"] = state["findings"][:3]
    state["findings"][1]["disposition"] = "DEFER"
    state["findings"][2].update(
        finding_nature="PENDING", reproduction_evidence="NOT_REPRODUCED", disposition="DEFER",
    )
    return state


def _copy_ref_product(tmp_path: Path) -> Path:
    dest = tmp_path / "project"
    shutil.copytree(REF_PRODUCT_DIR, dest)
    return dest


def _run_validator(project_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VALIDATOR_SCRIPT), *args, "--project-root", str(project_root), "--json"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )


def _violation_codes(result: dict) -> set[str]:
    return {item["code"] for item in result["violations"]}


def test_all_contract_definitions_are_valid_json_and_matrix_is_complete() -> None:
    expected = {
        "asset-ownership.json",
        "domain-rules.json",
        "domain-rules.schema.json",
        "evidence-record.schema.json",
        "human-decision.schema.json",
        "requirement-contract.schema.json",
        "roles.json",
        "scenario-state.schema.json",
        "step-outcome.schema.json",
        "step-request.schema.json",
        "tasks.schema.json",
        "uat-expectation.schema.json",
    }
    assert {p.name for p in CONTRACTS_DIR.glob("*.json")} == expected
    for path in CONTRACTS_DIR.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict)

    ownership = json.loads((CONTRACTS_DIR / "asset-ownership.json").read_text(encoding="utf-8"))
    assert ownership["schema_version"] == "2.0"
    assert set(ownership["asset_categories"]) == {
        "governance",
        "requirement_contract",
        "product_implementation",
        "test_assets",
        "delivery_acceptance_records",
        "engine_runtime_state",
    }
    assert set(ownership["roles"]) == {
        "sdd-analyst",
        "sdd-architect",
        "sdd-planner",
        "sdd-implement",
        "sdd-qa",
        "sdd-cleanup",
    }
    expected_commands = {
        "speckit.constitution",
        "speckit.architect",
        "speckit.align",
        "speckit.research",
        "speckit.specify",
        "speckit.clarify",
        "speckit.checklist",
        "speckit.tasks",
        "speckit.analyze",
        "speckit.implement",
        "speckit.converge",
        "speckit.bug",
        "speckit.refactor",
        "speckit.cleanup",
    }
    assert expected_commands <= set(ownership["capabilities"])
    for retired in ("sdd-triage", "sdd-tasks", "sdd-specify", "sdd-converge"):
        assert retired not in ownership["capabilities"]
    assert ownership["capabilities"]["speckit.converge"]["modes"]["AUDIT"]["writes"] == []
    assert ownership["capabilities"]["speckit.converge"]["modes"]["VERIFY"]["writes"] == [
        "delivery_acceptance_records.evidence_records.qa_verification"
    ]
    assert ownership["isolation_rules"]["align_corpus"]["allowed_readers"] == ["speckit.align"]
    assert ownership["isolation_rules"]["align_corpus"]["allowed_writers"] == ["speckit.align"]
    assert ownership["isolation_rules"]["engine_runtime_state"]["allowed_writers"] == ["workflow-engine"]


def test_fixtures_validate_with_optional_jsonschema() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    req_schema = json.loads((CONTRACTS_DIR / "requirement-contract.schema.json").read_text(encoding="utf-8"))
    dec_schema = json.loads((CONTRACTS_DIR / "human-decision.schema.json").read_text(encoding="utf-8"))
    ev_schema = json.loads((CONTRACTS_DIR / "evidence-record.schema.json").read_text(encoding="utf-8"))
    state_schema = json.loads((CONTRACTS_DIR / "scenario-state.schema.json").read_text(encoding="utf-8"))
    minimal = _load_fixture("minimal_cross_session.json")
    jsonschema.validate(minimal["contract_v1"], req_schema)
    jsonschema.validate(minimal["review_approval"], dec_schema)
    jsonschema.validate(minimal["delivery_authorization"], dec_schema)
    jsonschema.validate(_load_fixture("explore_valid.json")["evidence"], ev_schema)
    jsonschema.validate(_load_fixture("refactor_valid.json")["state_dual_verified"], state_schema)
    accept_state = _mixed_accept_state()
    jsonschema.validate(accept_state, state_schema)
    pending = accept_state["findings"][2]
    pending.update(reproduction_evidence="BLOCKED", disposition="CLARIFY")
    jsonschema.validate(accept_state, state_schema)
    pending["disposition"] = "FIX"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(accept_state, state_schema)

    # Optional testReport binding fields used by per-BUGFIX regression verification.
    pending["disposition"] = "CLARIFY"
    accept_state["test_reports"] = [
        {
            "report_id": "R-1",
            "path": "reports/after.xml",
            "format": "junit-xml",
            "digest": "sha256:" + "a" * 64,
            "product_version": "1.0.1",
            "contract_revision": "v1",
            "entrypoint": "pytest",
            "phase": "AFTER_FIX",
            "target_refs": ["F-001"],
            "target_tests": {"F-001": ["suite::test_login"]},
        }
    ]
    jsonschema.validate(accept_state, state_schema)


def test_minimal_cross_session_approval_authorization_and_invalidation(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    minimal = _load_fixture("minimal_cross_session.json")

    contract_res = contract_check.validate_contract(project, minimal["contract_v1"])
    assert contract_res["valid"], contract_res

    review_res = contract_check.verify_authorization(
        project,
        minimal["review_approval"],
        required_kind="REVIEW_APPROVAL",
        object_id="wrong-char-retry",
        version="v1",
        requested_scope=("US1", "FR-001"),
    )
    assert review_res["valid"] and review_res["already_authorized"]

    # Spec approval alone never grants delivery authorization.
    wrong_kind = contract_check.verify_authorization(
        project,
        minimal["review_approval"],
        required_kind="DELIVERY_AUTHORIZATION",
        object_id="wrong-char-retry",
        version="v1",
    )
    assert not wrong_kind["valid"]
    assert "DECISION_KIND_MISMATCH" in _violation_codes(wrong_kind)

    # Separate session authorizes delivery for v1 using DEC-001 as prerequisite.
    deliver_res = contract_check.verify_authorization(
        project,
        minimal["delivery_authorization"],
        required_kind="DELIVERY_AUTHORIZATION",
        object_id="wrong-char-retry",
        version="v1",
        requested_scope=("FR-001", "UAT-001"),
        prerequisites=(minimal["review_approval"],),
    )
    assert deliver_res["valid"] and deliver_res["already_authorized"]

    # Agent-claimed approval with matching SHA-256 digests is still rejected.
    forged_res = contract_check.verify_authorization(
        project,
        minimal["forged_agent_approval_with_matching_digests"],
        required_kind="REVIEW_APPROVAL",
    )
    assert not forged_res["valid"]
    assert {"NON_HUMAN_DECISION_ACTOR", "UNAUTHORIZED_DECISION_SOURCE"} <= _violation_codes(forged_res)

    # Changing 1 byte in contract.json immediately invalidates both approvals.
    spec_file = project / "specs/001-wrong-char-retry/v1/contract.json"
    spec_file.write_text(spec_file.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    tampered_review = contract_check.verify_authorization(
        project,
        minimal["review_approval"],
        required_kind="REVIEW_APPROVAL",
        object_id="wrong-char-retry",
        version="v1",
    )
    assert not tampered_review["valid"]
    assert "CONTENT_DIGEST_MISMATCH" in _violation_codes(tampered_review)

    tampered_deliver = contract_check.verify_authorization(
        project,
        minimal["delivery_authorization"],
        required_kind="DELIVERY_AUTHORIZATION",
        object_id="wrong-char-retry",
        version="v1",
        prerequisites=(minimal["review_approval"],),
    )
    assert not tampered_deliver["valid"]
    assert "CONTENT_DIGEST_MISMATCH" in _violation_codes(tampered_deliver)


def test_v1_approved_v2_draft_v1_acceptance_coexist_and_repeated_uat_preserves_expectations(
    tmp_path: Path,
) -> None:
    project = _copy_ref_product(tmp_path)
    minimal = _load_fixture("minimal_cross_session.json")
    spec_fix = _load_fixture("specify_valid.json")
    accept_fix = _load_fixture("accept_valid.json")

    v1_uat_before = (project / "specs/001-wrong-char-retry/v1/uat.json").read_bytes()

    bundle = {
        "contracts": [spec_fix["contract_v1_approved"], spec_fix["contract_v2_draft"]],
        "decisions": [minimal["review_approval"], minimal["delivery_authorization"]],
        "deliveries": [
            {
                "delivery_id": "DEL-001",
                "contract_id": "wrong-char-retry",
                "contract_revision": "v1",
                "decision_id": "DEC-002",
                "product_version": "1.0.0",
            }
        ],
        "product_versions": [
            {
                "version_id": "1.0.0",
                "contract_id": "wrong-char-retry",
                "contract_revision": "v1",
                "delivery_decision_id": "DEC-002",
            },
            {
                "version_id": "1.0.1",
                "contract_id": "wrong-char-retry",
                "contract_revision": "v1",
                "delivery_decision_id": "DEC-002",
            },
        ],
        "tasks": [
            {
                "task_id": "T001",
                "contract_id": "wrong-char-retry",
                "contract_revision": "v1",
                "refs": ["US1", "FR-001", "FR-002", "SC-001", "retry-entry", "retry-list", "score-keep"],
                "uat_refs": ["UAT-001", "UAT-002"],
                "depends": [],
            }
        ],
        "findings": [
            {
                "finding_id": "F-001",
                "product_version": "1.0.0",
                "contract_id": "wrong-char-retry",
                "contract_revision": "v1",
                "finding_nature": "DEFECT",
                "reproduction_evidence": "REPRODUCED",
                "disposition": "FIX",
                "contract_refs": ["FR-002", "UAT-001"],
            }
        ],
        "evidence_records": [
            _load_fixture("deliver_valid.json")["state_ready_for_acceptance"]["evidence_records"][0],
            accept_fix["regression_evidence"],
        ],
    }

    res = contract_check.check_traceability(project, bundle)
    assert res["valid"], res
    assert (project / "specs/001-wrong-char-retry/v1/uat.json").read_bytes() == v1_uat_before

    # Starting delivery on v2 DRAFT fails; checking v1 product against v2 draft fails.
    bad_bundle = deepcopy(bundle)
    bad_bundle["deliveries"].append(
        {
            "delivery_id": "DEL-002",
            "contract_id": "wrong-char-retry",
            "contract_revision": "v2",
            "decision_id": "DEC-002",
        }
    )
    bad_bundle["findings"][0]["contract_revision"] = "v2"
    bad_bundle["findings"][0]["contract_refs"] = ["FR-003"]
    bad_res = contract_check.check_traceability(project, bad_bundle)
    assert not bad_res["valid"]
    assert {"INVALID_CONTRACT_STATE", "WRONG_VERSION_REFERENCE"} <= _violation_codes(bad_res)


def test_producer_agnostic_evidence_equivalence(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    base_ev = _load_fixture("deliver_valid.json")["state_ready_for_acceptance"]["evidence_records"][0]
    outputs = []
    for kind, pid, sess in (
        ("vertical_skill", "sdd-implement", "s1"),
        ("vertical_skill", "sdd-research", "s2"),
        ("human_authority", "owner-alice", "s3"),
        ("external_verified_producer", "ci-runner-9", "s4"),
    ):
        ev = deepcopy(base_ev)
        ev["producer"] = {"producer_kind": kind, "producer_id": pid, "session_id": sess}
        res = contract_check.check_evidence(
            project,
            ev,
            product_version="1.0.0",
            contract_id="wrong-char-retry",
            contract_revision="v1",
            expected_target_refs=("UAT-001", "FR-001"),
            expected_os="Ubuntu 24.04",
            expected_runtime="Python 3.12",
        )
        assert res["valid"] and res["reusable"]
        outputs.append(res)
    assert all(item == outputs[0] for item in outputs)


def test_five_scenario_positive_and_negative_examples(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    matrix = contract_check.load_ownership_matrix(project)

    # 1. Explore positive & negative
    exp_ok = _load_fixture("explore_valid.json")
    assert contract_check.check_ownership(matrix, **exp_ok["ownership_check"])["valid"]
    assert contract_check.check_evidence(project, exp_ok["evidence"], require_runnable_demo=True, check_promotion=True)["valid"]
    assert contract_check.check_state(project, exp_ok["state"])["valid"]
    assert contract_check.check_evidence(project, exp_ok["promoted_evidence"], check_promotion=True)["valid"]

    exp_bad = _load_fixture("explore_invalid.json")
    assert "EXPERIMENT_ISOLATION_VIOLATION" in _violation_codes(
        contract_check.check_ownership(matrix, **exp_bad["out_of_bounds_write_to_product"])
    )
    ci_bad = contract_check.check_evidence(
        project, exp_bad["routine_ci_discovery_on_experiment"], require_runnable_demo=True, check_promotion=True, verify_files=False
    )
    assert {"EXPERIMENT_NOT_EXCLUDED_FROM_CI", "EXPERIMENT_REVERSE_DEPENDENCY", "DEMO_NOT_RUNNABLE"} <= _violation_codes(ci_bad)
    assert "UNEXECUTED_MASKED_AS_FALSIFIED" in _violation_codes(
        contract_check.check_state(project, exp_bad["unexecuted_masked_as_infeasible"])
    )

    # 2. Specify positive & negative (including non-UI NOT_APPLICABLE)
    spec_ok = _load_fixture("specify_valid.json")
    assert contract_check.validate_contract(project, spec_ok["contract_v1_approved"])["valid"]
    assert contract_check.validate_contract(
        project, spec_ok["contract_v2_draft"], previous_contract=spec_ok["contract_v1_approved"]
    )["valid"]
    assert contract_check.validate_contract(project, spec_ok["non_ui_contract"])["valid"]

    spec_bad = _load_fixture("specify_invalid.json")
    uat_bad = contract_check.validate_contract(
        project, spec_ok["contract_v1_approved"], uat_data=spec_bad["uat_with_execution_fields"]
    )
    assert "UAT_CONTAINS_EXECUTION_STATE" in _violation_codes(uat_bad)
    assert "RETIRED_ID_RECYCLED" in _violation_codes(
        contract_check.validate_contract(project, spec_bad["recycled_retired_id_contract"])
    )
    assert "IMMUTABLE_APPROVED_REVISION" in _violation_codes(
        contract_check.check_ownership(matrix, **spec_bad["mutate_approved_v1_ownership"])
    )

    # 3. Deliver positive & negative
    del_ok = _load_fixture("deliver_valid.json")
    for check in del_ok["ownership_checks"]:
        assert contract_check.check_ownership(matrix, **check)["valid"], check
    assert contract_check.check_state(project, del_ok["state_ready_for_acceptance"], verify_files=True)["valid"]

    del_bad = _load_fixture("deliver_invalid.json")
    expected_codes = [
        "OWNERSHIP_VIOLATION",
        "UAT_EXPECTATION_WRITE_VIOLATION",
        "FIELD_OWNERSHIP_VIOLATION",
        "FIELD_OWNERSHIP_VIOLATION",
        "ENGINE_STATE_ISOLATION_VIOLATION",
    ]
    for check, code in zip(del_bad["out_of_bounds_checks"], expected_codes):
        res = contract_check.check_ownership(matrix, **check)
        assert not res["valid"] and code in _violation_codes(res), (check, res)
    assert "INVALID_VERIFICATION_SCHEMA" in _violation_codes(
        contract_check.check_state(project, del_bad["missing_evidence_for_ready"])
    )
    unknown_se = contract_check.check_state(project, del_bad["unknown_side_effect_state"])
    assert unknown_se["requires_side_effect_verification"] is True
    assert "UNVERIFIED_SIDE_EFFECT" in _violation_codes(unknown_se)

    # 4. Accept positive & negative
    acc_ok = _load_fixture("accept_valid.json")
    assert contract_check.verify_authorization(
        project,
        acc_ok["fix_authorization"],
        required_kind="FIX_AUTHORIZATION",
        requested_scope=("F-001", "F-002"),
    )["valid"]
    # Excluded finding F-003 cannot be fixed under partial authorization.
    assert "OUT_OF_AUTHORIZED_SCOPE" in _violation_codes(
        contract_check.verify_authorization(
            project,
            acc_ok["fix_authorization"],
            required_kind="FIX_AUTHORIZATION",
            requested_scope=("F-003",),
        )
    )
    # ITEM signoff cannot pass for RELEASE signoff.
    assert "SIGNOFF_SCOPE_INSUFFICIENT" in _violation_codes(
        contract_check.verify_authorization(
            project,
            acc_ok["item_signoff"],
            required_kind="ACCEPTANCE_SIGNOFF",
            signoff_granularity="RELEASE",
        )
    )
    assert contract_check.check_evidence(
        project, acc_ok["regression_evidence"], require_before_after=True
    )["valid"]
    assert contract_check.check_state(project, acc_ok["state_verified_pending_human"])["valid"]

    acc_bad = _load_fixture("accept_invalid.json")
    assert "OWNERSHIP_VIOLATION" in _violation_codes(
        contract_check.check_ownership(matrix, **acc_bad["triage_writing_product_code"])
    )
    assert "FIELD_OWNERSHIP_VIOLATION" in _violation_codes(
        contract_check.check_ownership(matrix, **acc_bad["agent_signing_acceptance"])
    )
    assert "UNVERIFIED_HUMAN_ACCEPTANCE" in _violation_codes(
        contract_check.check_state(project, acc_bad["accepted_without_human_signoff"])
    )
    bad_findings = contract_check.check_state(project, acc_bad["invalid_3d_findings"])
    assert {"CHANGE_REQUEST_MASKED_AS_FIX", "FIX_WITHOUT_REPRODUCTION"} <= _violation_codes(bad_findings)
    assert "WRONG_VERSION_REFERENCE" in _violation_codes(
        contract_check.check_traceability(project, acc_bad["wrong_version_bundle"])
    )

    # 5. Refactor positive & negative (including cross-module REF-001 without fake feature and Align isolation)
    ref_ok = _load_fixture("refactor_valid.json")
    assert contract_check.verify_authorization(
        project, ref_ok["refactor_authorization"], required_kind="REFACTOR_AUTHORIZATION", object_id="REF-001"
    )["valid"]
    assert contract_check.check_state(project, ref_ok["state_dual_verified"])["valid"]
    cross_module_bundle = {
        "contracts": [],
        "decisions": [ref_ok["refactor_authorization"]],
        "evidence_records": ref_ok["state_dual_verified"]["evidence_records"],
        "refactors": [
            {
                "refactor_id": "REF-001",
                "decision_id": "DEC-030",
                "refactor_type": "RESPONSIBILITY_ALIGNMENT",
                "outcome": "REFACTOR_VERIFIED",
                "product_version": "refactor-after-1",
                "affected_contracts": [],
                "evidence_ids": ["EVD-030", "EVD-031"],
            }
        ],
    }
    assert contract_check.check_traceability(project, cross_module_bundle)["valid"]

    ref_bad = _load_fixture("refactor_invalid.json")
    assert "INCOMPLETE_REFACTOR_EVIDENCE" in _violation_codes(
        contract_check.check_state(project, ref_bad["behavior_only_missing_target_check"])
    )
    assert "ALIGN_CORPUS_ISOLATION_VIOLATION" in _violation_codes(
        contract_check.check_ownership(matrix, **ref_bad["align_corpus_read_by_research"])
    )
    # Explicit speckit.align invocation is permitted to read/write .sdd/memory/domain.md.
    assert contract_check.check_ownership(
        matrix,
        actor="speckit.align",
        role="sdd-analyst",
        mode="ALIGN",
        path=".sdd/memory/domain.md",
        operation="write",
        asset_category="governance",
        artifact_kind="domain_corpus",
    )["valid"]


def test_execution_failure_routing_directives_and_stale_evidence_are_rejected(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    failed_conclusion = contract_check.check_state(
        project,
        {
            "scenario": "explore",
            "execution_status": "failed",
            "domain_result": {"outcome": "INFEASIBLE"},
        },
    )
    assert "EXECUTION_FAILURE_MASKED_AS_CONCLUSION" in _violation_codes(failed_conclusion)

    routing_bad = contract_check.check_state(
        project,
        {
            "scenario": "deliver",
            "execution_status": "completed",
            "domain_result": {"outcome": "CALL_RESEARCH", "next_skill": "sdd-research"},
        },
    )
    assert "ROUTING_DIRECTIVE_FORBIDDEN" in _violation_codes(routing_bad)

    # Stale source_digests fails check_evidence when source file mutates.
    source_file = project / "src/hanzi_practice/retry.py"
    source_file.write_text("def changed(): pass\n", encoding="utf-8")
    ev = _load_fixture("deliver_valid.json")["state_ready_for_acceptance"]["evidence_records"][0]
    stale = contract_check.check_evidence(project, ev)
    assert not stale["valid"] and not stale["reusable"]
    assert "STALE_EVIDENCE" in _violation_codes(stale)

    # Expired decision fails verify_authorization.
    dec = deepcopy(_load_fixture("minimal_cross_session.json")["review_approval"])
    dec["expires_at"] = "2026-12-16T08:00:00Z"
    expired = contract_check.verify_authorization(
        project,
        dec,
        required_kind="REVIEW_APPROVAL",
        now=datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc),
    )
    assert not expired["valid"]
    assert "DECISION_EXPIRED" in _violation_codes(expired)



def test_delivery_requires_the_review_record(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    minimal = _load_fixture("minimal_cross_session.json")
    (project / "decision.json").write_text(json.dumps(minimal["delivery_authorization"]), encoding="utf-8")
    (project / "review.json").write_text(json.dumps(minimal["review_approval"]), encoding="utf-8")
    args = ("verify-authorization", "--decision", "decision.json")

    verified = _run_validator(project, *args, "--prerequisite", "review.json")
    assert verified.returncode == 0, verified.stdout
    assert json.loads(verified.stdout)["already_authorized"]

    missing = _run_validator(project, *args)
    assert missing.returncode == 1, missing.stdout
    payload = json.loads(missing.stdout)
    assert not payload["already_authorized"]
    assert "MISSING_REVIEW_APPROVAL" in _violation_codes(payload)


@pytest.mark.parametrize(
    ("path", "operation", "allowed_actor", "violation"),
    [
        (".sdd/contracts/scenario-state.schema.json", "write", None, "OWNERSHIP_VIOLATION"),
        (".sdd/contracts/scenario-state.schema.json", "append", None, "OWNERSHIP_VIOLATION"),
        (".sdd/contracts/scenario-state.schema.json", "delete", None, "OWNERSHIP_VIOLATION"),
        (".sdd/workflows/runs/example/state.json", "read", "workflow-engine", "ENGINE_STATE_ISOLATION_VIOLATION"),
        (".sdd/workflows/.example.lock", "read", "workflow-engine", "ENGINE_STATE_ISOLATION_VIOLATION"),
    ],
)
def test_check_ownership_protects_core_paths_without_category_hints(
    path: str, operation: str, allowed_actor: str | None, violation: str,
) -> None:
    if sys.platform == "win32":
        path = path.upper()

    args = ("check-ownership", "--path", path, "--operation", operation)
    denied = _run_validator(REPO_ROOT, *args, "--actor", "speckit.implement", "--role", "sdd-implement")
    assert denied.returncode == 1, denied.stdout
    assert violation in _violation_codes(json.loads(denied.stdout))

    if allowed_actor is None:
        assert _run_validator(
            REPO_ROOT, "check-ownership", "--path", path, "--operation", "read", "--actor", "speckit.implement", "--role", "sdd-implement",
        ).returncode == 0
    else:
        assert _run_validator(REPO_ROOT, *args, "--actor", allowed_actor).returncode == 0


def test_check_state_verifies_evidence_files_by_default(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _load_fixture("deliver_valid.json")["state_ready_for_acceptance"]
    (project / "state.json").write_text(json.dumps(state), encoding="utf-8")
    args = ("check-state", "--state", "state.json")
    assert _run_validator(project, *args).returncode == 0
    assert _run_validator(project, *args, "--verify-files").returncode == 0

    source_file = project / "src/hanzi_practice/retry.py"
    source_file.write_bytes(source_file.read_bytes() + b"\n")
    stale = _run_validator(project, *args)
    assert stale.returncode == 1, stale.stdout
    assert "STALE_EVIDENCE" in _violation_codes(json.loads(stale.stdout))
    assert "STALE_EVIDENCE" in _violation_codes(contract_check.check_state(project, state))


@pytest.mark.parametrize("mismatch", ["subject", "version", "both-records-version", "unlinked"])
@pytest.mark.parametrize("command", ["check-state", "check-traceability"])
def test_refactor_verification_requires_evidence_bound_to_this_refactor_and_build(
    tmp_path: Path, mismatch: str, command: str,
) -> None:
    project = _copy_ref_product(tmp_path)
    fixture = _load_fixture("refactor_valid.json")
    state = fixture["state_dual_verified"]
    refactor = {
        "refactor_id": "REF-001",
        "decision_id": "DEC-030",
        "outcome": "REFACTOR_VERIFIED",
        "product_version": "refactor-after-1",
        "evidence_ids": state["domain_result"]["evidence_refs"],
    }
    records = state["evidence_records"]
    if command == "check-state":
        payload = state
        path_flag = "--state"
    else:
        payload = {
            "contracts": [],
            "decisions": [fixture["refactor_authorization"]],
            "refactors": [refactor],
            "evidence_records": records,
        }
        path_flag = "--bundle"
    candidate = project / "candidate.json"
    args = (command, path_flag, candidate.name)
    candidate.write_text(json.dumps(payload), encoding="utf-8")
    assert _run_validator(project, *args).returncode == 0

    if mismatch == "subject":
        records[1]["subject"]["object_id"] = "REF-999"
    elif mismatch == "version":
        records[1]["version_binding"]["product_version"]["version_id"] = "another-build"
    elif mismatch == "both-records-version":
        for record in records:
            record["version_binding"]["product_version"]["version_id"] = "another-build"
    else:
        refactor["evidence_ids"].remove("EVD-031")

    candidate.write_text(json.dumps(payload), encoding="utf-8")
    rejected = _run_validator(project, *args)
    assert rejected.returncode == 1, rejected.stdout
    assert "INCOMPLETE_REFACTOR_EVIDENCE" in _violation_codes(json.loads(rejected.stdout))


def test_validator_cli_exit_codes_security_and_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _copy_ref_product(tmp_path)
    minimal = _load_fixture("minimal_cross_session.json")

    contract_file = project / "contract.json"
    decision_file = project / "decision.json"
    prereq_file = project / "review.json"
    state_file = project / "state.json"
    bundle_file = project / "bundle.json"

    contract_file.write_text(json.dumps(minimal["contract_v1"]), encoding="utf-8")
    decision_file.write_text(json.dumps(minimal["delivery_authorization"]), encoding="utf-8")
    prereq_file.write_text(json.dumps(minimal["review_approval"]), encoding="utf-8")
    state_file.write_text(
        json.dumps(_load_fixture("deliver_valid.json")["state_ready_for_acceptance"]),
        encoding="utf-8",
    )
    bundle_file.write_text(
        json.dumps({"contracts": [minimal["contract_v1"]], "decisions": [minimal["review_approval"]]}),
        encoding="utf-8",
    )

    assert _run_validator(project, "validate-contract", "--contract", "contract.json").returncode == 0
    assert _run_validator(
        project,
        "verify-authorization",
        "--decision",
        "decision.json",
        "--required-kind",
        "DELIVERY_AUTHORIZATION",
        "--object-id",
        "wrong-char-retry",
        "--version",
        "v1",
        "--prerequisite",
        "review.json",
    ).returncode == 0
    assert _run_validator(
        project,
        "check-ownership",
        "--actor",
        "speckit.specify",
        "--role",
        "sdd-analyst",
        "--mode",
        "AUTHOR",
        "--path",
        "specs/001-wrong-char-retry/v2/uat.json",
        "--operation",
        "write",
    ).returncode == 0
    assert _run_validator(project, "check-state", "--state", "state.json").returncode == 0
    assert _run_validator(project, "check-traceability", "--bundle", "bundle.json").returncode == 0

    # Violation returns exit code 1 with JSON payload on stdout.
    bad_own = _run_validator(
        project,
        "check-ownership",
        "--actor",
        "speckit.implement",
        "--role",
        "sdd-implement",
        "--path",
        "specs/001-wrong-char-retry/v1/uat.json",
        "--operation",
        "write",
        "--has-assignment",
    )
    assert bad_own.returncode == 1
    assert json.loads(bad_own.stdout)["violations"][0]["code"] == "UAT_EXPECTATION_WRITE_VIOLATION"

    # Unreadable, duplicate-key JSON, or traversal returns exit code 2 with ERROR: on stderr.
    dup_json = project / "dup.json"
    dup_json.write_text('{"a": 1, "a": 2}', encoding="utf-8")
    dup_proc = _run_validator(project, "check-state", "--state", "dup.json")
    assert dup_proc.returncode == 2 and not dup_proc.stdout and "ERROR:" in dup_proc.stderr

    esc_proc = _run_validator(project, "check-state", "--state", "../outside.json")
    assert esc_proc.returncode == 2 and not esc_proc.stdout and "ERROR:" in esc_proc.stderr

    # Symlink rejection test.
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    link = project / "link.json"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pass
    else:
        sym_proc = _run_validator(project, "check-state", "--state", "link.json")
        assert sym_proc.returncode == 2 and not sym_proc.stdout and "ERROR:" in sym_proc.stderr

    # Read-only guarantee: no __pycache__ created next to installed scripts when importing common.
    isolated = tmp_path / "isolated_ro"
    installed_dir = isolated / ".sdd" / "scripts" / "python"
    contracts_dir = isolated / ".sdd" / "contracts"
    installed_dir.mkdir(parents=True)
    contracts_dir.mkdir(parents=True)
    installed_script = installed_dir / VALIDATOR_SCRIPT.name
    shutil.copyfile(VALIDATOR_SCRIPT, installed_script)
    shutil.copyfile(VALIDATOR_SCRIPT.with_name("common.py"), installed_dir / "common.py")
    shutil.copyfile(VALIDATOR_SCRIPT.with_name("data_contracts.py"), installed_dir / "data_contracts.py")
    for schema in CONTRACTS_DIR.glob("*.json"):
        shutil.copyfile(schema, contracts_dir / schema.name)
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)
    ro_proc = subprocess.run(
        [
            sys.executable,
            str(installed_script),
            "check-ownership",
            "--actor",
            "speckit.specify",
            "--role",
            "sdd-analyst",
            "--mode",
            "AUTHOR",
            "--path",
            "specs/001-wrong-char-retry/v2/uat.json",
            "--operation",
            "write",
            "--json",
        ],
        cwd=isolated,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ro_proc.returncode == 0, ro_proc.stderr
    assert not (installed_dir / "__pycache__").exists()


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not available")
def test_installed_contract_check_runs_via_uv_in_project(tmp_path: Path) -> None:
    from specify_cli.core.install import core_install

    project = _copy_ref_product(tmp_path)
    core_install(project, source="git+https://github.com/bigsmartben/sdd-workflow@0123456789abcdef")

    res = subprocess.run(
        shlex.split(
            'uv run --no-project --python ">=3.11" python -X utf8 '
            ".sdd/scripts/python/contract_check.py check-ownership "
            "--actor speckit.tasks --role sdd-planner --path .sdd/memory/domain.md --operation read --json"
        ),
        cwd=project,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert res.returncode == 1, res.stderr
    payload = json.loads(res.stdout)
    assert payload["violations"][0]["code"] == "ALIGN_CORPUS_ISOLATION_VIOLATION"


def test_json_uat_execution_fields_are_rejected_consistently(tmp_path: Path) -> None:
    from specify_cli.core.install import core_install
    from tests.script_helpers import clean_env, py_cmd, run

    project = _copy_ref_product(tmp_path)
    core_install(project, source="test-pin")
    contract = _load_fixture("specify_valid.json")["contract_v1_approved"]
    uat_rel = contract["uat"]["path"]
    uat = project / uat_rel
    original_doc = json.loads(uat.read_text(encoding="utf-8"))
    env = {**clean_env(), "SPECIFY_FEATURE_DIRECTORY": str(uat.parent), "SPECIFY_FEATURE_NO_PERSIST": "1"}

    for bad_field in (None, {"status": "PASSED"}, {"actual_result": "PASSED"}):
        doc = deepcopy(original_doc)
        if bad_field is not None:
            doc["scenarios"][0].update(bad_field)
        raw = (json.dumps(doc, indent=2) + "\n").encode("utf-8")
        uat.write_bytes(raw)
        contract["content_digests"][uat_rel] = contract_check.sha256_digest(uat)
        contract_result = contract_check.validate_contract(project, contract)
        setup = run(py_cmd(project, "setup-tasks", "--json"), project, env)
        if bad_field is not None:
            assert "UAT_CONTAINS_EXECUTION_STATE" in _violation_codes(contract_result)
            assert setup.returncode == 1 and ("expectation-only" in setup.stderr or "UAT" in setup.stderr)
        else:
            assert contract_result["valid"], contract_result
            assert setup.returncode == 0, setup.stderr
        assert uat.read_bytes() == raw


def test_pending_accept_finding_preserves_partial_fix_authorization(tmp_path: Path) -> None:
    from specify_cli.core.install import core_install
    from tests.script_helpers import json_stdout, py_cmd, run

    project = _copy_ref_product(tmp_path)
    core_install(project, source="test-pin")
    state = _mixed_accept_state()
    state_path = project / "acceptance-state.json"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    decision = _load_fixture("accept_valid.json")["fix_authorization"]
    decision["scope"] = {"included": ["F-001"], "excluded": ["F-002", "F-003"]}
    decision_path = project / "DEC-010.json"
    decision_path.write_text(json.dumps(decision), encoding="utf-8")
    before = {path: path.read_bytes() for path in (state_path, decision_path)}

    result = run(py_cmd(project, "contract-check", "check-state", "--state", state_path.name, "--json"), project)
    assert result.returncode == 0, result.stdout + result.stderr
    verified = json_stdout(result)
    assert verified["valid"]
    assert verified["human_decision_state"] == "PENDING"

    command = py_cmd(
        project, "contract-check", "verify-authorization", "--json",
        "--decision", decision_path.name, "--required-kind", "FIX_AUTHORIZATION", "--scope", "F-001",
    )
    approved = run(command, project)
    assert approved.returncode == 0, approved.stdout + approved.stderr
    assert json_stdout(approved)["already_authorized"]
    for deferred in ("F-002", "F-003"):
        denied = run([*command, "--scope", deferred], project)
        assert denied.returncode == 1 and not denied.stderr
        report = json_stdout(denied)
        assert not report["already_authorized"]
        assert _violation_codes(report) == {"OUT_OF_AUTHORIZED_SCOPE"}
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize(("reproduction", "disposition", "valid"), [
    ("BLOCKED", "CLARIFY", True),
    ("REPRODUCED", "DEFER", False),
    ("NOT_REPRODUCED", "FIX", False),
    ("BLOCKED", "FIX", False),
    ("BLOCKED", "NO_CHANGE", False),
])
def test_pending_accept_finding_requires_unresolved_evidence_and_disposition(
    tmp_path: Path, reproduction: str, disposition: str, valid: bool,
) -> None:
    project = _copy_ref_product(tmp_path)
    state = _mixed_accept_state()
    state["findings"][2].update(reproduction_evidence=reproduction, disposition=disposition)
    result = contract_check.check_state(project, state)
    assert result["valid"] is valid, result
    if not valid:
        assert "INVALID_PENDING_FINDING" in _violation_codes(result)
        assert any(v["path"] == "findings[2]" for v in result["violations"])


def test_already_satisfied_refactor_passes_the_installed_closeout_validator(tmp_path: Path) -> None:
    from specify_cli.core.install import core_install
    from tests.script_helpers import json_stdout, py_cmd, run

    project = _copy_ref_product(tmp_path)
    core_install(project, source="test-pin")
    state = project / "refactor-state.json"
    state.write_text(json.dumps({
        "execution_status": "completed",
        "scenario": "refactor",
        "domain_result": {"outcome": "ALREADY_SATISFIED"},
        "human_decision_state": "PENDING",
    }), encoding="utf-8")
    result = run(py_cmd(project, "contract-check", "check-state", "--state", state.name, "--json"), project)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json_stdout(result)["outcome"] == "ALREADY_SATISFIED"


def test_completed_refactor_phase_requires_both_evidence_kinds(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _load_fixture("refactor_valid.json")["state_dual_verified"]
    state["domain_result"]["outcome"] = "PHASE_COMPLETED"
    valid = contract_check.check_state(project, state)
    assert valid["valid"], valid
    state["evidence_records"].pop()
    invalid = contract_check.check_state(project, state)
    assert "INCOMPLETE_REFACTOR_EVIDENCE" in _violation_codes(invalid)


def test_historical_source_evidence_still_checks_live_contract_digests(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    evidence = _load_fixture("refactor_valid.json")["state_dual_verified"]["evidence_records"][0]
    source = project / "prechange.py"
    contract = project / "scope.md"
    source.write_bytes(b"before")
    contract.write_bytes(b"approved scope")
    binding = evidence["version_binding"]
    binding["source_digests"] = {source.name: contract_check.sha256_digest(source)}
    binding["contract_ref"] = {"content_digests": {contract.name: contract_check.sha256_digest(contract)}}
    source.write_bytes(b"after")
    assert contract_check.check_evidence(project, evidence, verify_source_digests=False)["valid"]
    contract.write_bytes(b"changed scope")
    result = contract_check.check_evidence(project, evidence, verify_source_digests=False)
    assert _violation_codes(result) == {"STALE_EVIDENCE"}
    assert {violation["path"] for violation in result["violations"]} == {contract.name}


def test_engineering_governance_optional_and_digest_bound(tmp_path: Path):
    root = tmp_path
    constitution = root / ".sdd/memory/constitution.md"
    constitution.parent.mkdir(parents=True)
    constitution.write_text("# Constitution\n", encoding="utf-8")
    old = contract_check.check_engineering_governance(root)
    assert old["valid"] and not old["decisions"]

    baseline = root / "engineering-baseline.md"
    baseline.write_text("Terminal engine A", encoding="utf-8")
    locked = {
        "schema_version": "1.0",
        "decision_id": "DEC-001",
        "decision_kind": "GOVERNANCE_DECISION",
        "verdict": "APPROVE",
        "actor": {"actor_id": "owner", "actor_kind": "human", "role": "owner"},
        "source": {"channel": "interactive_session", "trust_level": "verified_human", "reference": "owner-choice"},
        "target": {"object_kind": "constitution", "object_id": "terminal-engine", "version": "1",
                   "content_digests": {"engineering-baseline.md": contract_check.sha256_digest(baseline)}},
        "scope": {"included": ["terminal"], "excluded": []},
        "decided_at": "2026-01-01T00:00:00Z",
    }
    record = root / "DEC-001.json"
    record.write_text(json.dumps(locked), encoding="utf-8")
    constitution.write_text("# Constitution\n## Approved Engineering Decisions\n- Decision: `DEC-001.json`\n", encoding="utf-8")
    current = contract_check.check_engineering_governance(root)
    assert current["valid"] and current["decisions"][0]["decision"] == "DEC-001"
    assert not contract_check.check_engineering_governance(root, expected=old["fingerprint"])["valid"]
    assert contract_check.check_engineering_governance(root, expected=current["fingerprint"])["valid"]
    baseline.write_text("Terminal engine B", encoding="utf-8")
    assert not contract_check.check_engineering_governance(root, expected=current["fingerprint"])["valid"]
    locked["target"]["content_digests"]["engineering-baseline.md"] = contract_check.sha256_digest(baseline)
    locked["target"]["version"] = "2"
    locked["verdict"] = "REJECT"
    record.write_text(json.dumps(locked), encoding="utf-8")
    assert not contract_check.check_engineering_governance(root)["valid"]
    locked["verdict"] = "APPROVE"
    record.write_text(json.dumps(locked), encoding="utf-8")
    assert contract_check.check_engineering_governance(root)["valid"]
    assert not contract_check.check_engineering_governance(root, expected=current["fingerprint"])["valid"]
    constitution.write_text("# Constitution\n", encoding="utf-8")
    assert not contract_check.check_engineering_governance(root, expected=current["fingerprint"])["valid"]


def test_explore_reuse_matches_refs_and_revalidates_live_sources(tmp_path: Path):
    root = _copy_ref_product(tmp_path)
    experiment = root / "tests/explore/EXP-001-speech-offline"
    record = _load_fixture("explore_valid.json")["evidence"]
    # Existing negative result is evidence for the old constraint, never UAT.
    file = experiment / "EVD-001.json"
    file.write_text(json.dumps(record), encoding="utf-8")
    result = contract_check.find_experiment_evidence(root, target_refs=("FR-001",))
    assert result["valid"] and len(result["candidates"]) == 1
    candidate = result["candidates"][0]
    assert candidate["candidate_valid"] and candidate["execution_status"] == "FALSIFIED"
    assert candidate["path"].endswith("/EVD-001.json")
    assert not contract_check.find_experiment_evidence(root, target_refs=("FR-999",))["candidates"]
    # A separately verified positive candidate does not erase the negative result.
    alternative = root / "tests/explore/EXP-002-speech-light"
    alternative.mkdir()
    alt_demo = alternative / "demo.py"
    alt_demo.write_text("print('ok')", encoding="utf-8")
    valid = deepcopy(record)
    valid["evidence_id"] = "EVD-002"
    valid["subject"] = {"object_kind": "experiment", "object_id": "EXP-002", "target_refs": ["EXP-002", "FR-001"]}
    rel = alt_demo.relative_to(root).as_posix()
    valid["version_binding"]["source_digests"] = {rel: contract_check.sha256_digest(alt_demo)}
    valid["execution_status"] = "PASSED"
    valid["test_asset"].update(test_id="EXP-002", asset_path=rel)
    valid["actual_result"].update(summary="Light alternative fits under the bound", artifacts=[rel])
    (alternative / "EVD-002.json").write_text(json.dumps(valid), encoding="utf-8")
    combined = contract_check.find_experiment_evidence(root, target_refs=("FR-001",))
    assert [item["execution_status"] for item in combined["candidates"]] == ["FALSIFIED", "PASSED"]
    assert all(item["candidate_valid"] for item in combined["candidates"])

    # A fresh process reopens the canonical file rather than relying on session state.
    again = _run_validator(root, "find-experiment-evidence", "--target-ref", "FR-001")
    assert again.returncode == 0 and json.loads(again.stdout)["candidates"] == combined["candidates"]
    (experiment / "demo.py").write_text("changed source", encoding="utf-8")
    stale = contract_check.find_experiment_evidence(root, target_refs=("FR-001",))["candidates"][0]
    assert not stale["candidate_valid"]
    assert "STALE_EVIDENCE" in {v["code"] for v in stale["violations"]}


def test_research_asset_owner_and_retired_locations():
    matrix = json.loads((CONTRACTS_DIR / "asset-ownership.json").read_text(encoding="utf-8"))
    def check(actor, path):
        return contract_check.check_ownership(matrix, actor=actor, path=path, operation="write")
    assert check("speckit.research", "tests/research/tech-terminal.md")["valid"]
    assert not check("speckit.implement", "tests/research/tech-terminal.md")["valid"]
    assert not check("speckit.research", ".sdd/memory/research/tech-terminal.md")["valid"]
    assert not check("speckit.research", "specs/001/research/a.md")["valid"]
    assert check("speckit.research", "tests/explore/EXP-001-demo/README.md")["valid"]


@pytest.mark.parametrize("bad_digests", [["pretend"], "pretend", {}, {"missing.py": "sha256:" + "a" * 64}, {"missing.py": "bad"}])
def test_experiment_candidate_requires_verified_digest_map(tmp_path: Path, bad_digests):
    root = _copy_ref_product(tmp_path)
    record = _load_fixture("explore_valid.json")["evidence"]
    record["version_binding"]["source_digests"] = bad_digests
    path = root / "tests/explore/EXP-001-speech-offline/EVD-001.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    result = contract_check.find_experiment_evidence(root, target_refs=("FR-001",))
    assert not any(candidate["candidate_valid"] for candidate in result["candidates"])
    assert result["violations"] or result["candidates"][0]["violations"]


# --- #75 layered verification and the READY_FOR_ACCEPTANCE exit ---------------------------------

_UNIT = "tests.unit.test_retry"
_INTEG = "tests.integration.test_retry_flow"
_READY_CASES = [
    (_UNIT, "test_retry_presents_only_wrong_items", "PASSED"),
    (_UNIT, "test_original_score_unchanged", "PASSED"),
    (_UNIT, "test_retry_entry_hidden_when_all_correct", "PASSED"),
    (_INTEG, "test_retry_flow_end_to_end", "PASSED"),
    (_INTEG, "test_retry_resubmit_after_lost_response_is_idempotent", "PASSED"),
]
_JUNIT_CHILD = {"PASSED": "", "FAILED": '<failure message="assert"/>', "SKIPPED": "<skipped/>", "ERROR": "<error/>"}


def _junit_xml(cases: list[tuple[str, str, str]]) -> str:
    rows = "".join(
        f'<testcase classname="{cls}" name="{name}">{_JUNIT_CHILD[status]}</testcase>'
        for cls, name, status in cases
    )
    return f'<?xml version="1.0" encoding="utf-8"?>\n<testsuites><testsuite name="pytest">{rows}</testsuite></testsuites>\n'


def _install_report(
    project: Path,
    cases: list[tuple[str, str, str]] | None = None,
    *,
    filename: str = "run.xml",
    report_id: str = "RUN-001",
    raw: str | None = None,
) -> dict:
    import hashlib

    path = project / "test-results" / filename
    path.parent.mkdir(exist_ok=True)
    data = (raw if raw is not None else _junit_xml(cases if cases is not None else _READY_CASES)).encode("utf-8")
    path.write_bytes(data)
    return {
        "report_id": report_id,
        "path": f"test-results/{filename}",
        "format": "junit-xml",
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "product_version": "1.0.0",
        "contract_revision": "v1",
        "entrypoint": "python -m pytest tests -q --junitxml=test-results/" + filename,
    }


def _ready_state() -> dict:
    return deepcopy(_load_fixture("deliver_valid.json")["state_ready_for_acceptance"])


def _verifications(state: dict) -> list[dict]:
    return state["domain_result"]["required_verifications"]


def test_ready_for_acceptance_accepts_complete_native_results(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _ready_state()
    assert contract_check.check_state(project, state)["valid"]

    # Native test output alone is enough: no EVD, screenshot or report is required.
    native_only = deepcopy(state)
    native_only["evidence_records"] = []
    native_only["test_reports"] = [_install_report(project)]
    for item in _verifications(native_only):
        if item["layer"] == "DELIVERABLE":
            item.pop("evidence_refs")
            item["tests"] = [f"{_INTEG}::test_retry_flow_end_to_end"]
    assert contract_check.check_state(project, native_only)["valid"]

    # Suites may run separately; the union must cover the scope.
    unit_cases = [case for case in _READY_CASES if case[0] == _UNIT]
    integration_cases = [case for case in _READY_CASES if case[0] == _INTEG]
    split = deepcopy(state)
    split["test_reports"] = [
        _install_report(project, unit_cases, filename="unit.xml", report_id="RUN-001"),
        _install_report(project, integration_cases, filename="integration.xml", report_id="RUN-002"),
    ]
    assert contract_check.check_state(project, split)["valid"]

    # A failing run is rejected; after the fix the same state is accepted again.
    broken_cases = [
        (cls, name, "FAILED" if name == "test_original_score_unchanged" else status)
        for cls, name, status in _READY_CASES
    ]
    state["test_reports"] = [_install_report(project, broken_cases)]
    assert "REQUIRED_VERIFICATION_FAILED" in _violation_codes(contract_check.check_state(project, state))
    state["test_reports"] = [_install_report(project)]
    assert contract_check.check_state(project, state)["valid"]


def _drop_required_item(project: Path, state: dict) -> None:
    state["domain_result"]["required_verifications"] = [
        item for item in _verifications(state) if item["condition_ref"] != "FR-002"
    ]


def _unrelated_results(project: Path, state: dict) -> None:
    # Passing results exist, but none of them is the test the required item names.
    for item in _verifications(state):
        if item["layer"] == "UNIT":
            item["tests"] = ["tests.unit.test_other::test_unrelated"]


def _unrelated_evidence(project: Path, state: dict) -> None:
    state["evidence_records"][0]["subject"]["target_refs"] = ["FR-009"]


def _wrong_report_version(project: Path, state: dict) -> None:
    state["test_reports"] = [{**_install_report(project), "product_version": "0.9.0"}]


def _wrong_report_revision(project: Path, state: dict) -> None:
    state["test_reports"] = [{**_install_report(project), "contract_revision": "v2"}]


def _wrong_evidence_revision(project: Path, state: dict) -> None:
    state["evidence_records"][0]["version_binding"]["contract_ref"]["revision"] = "v2"


def _wrong_evidence_version(project: Path, state: dict) -> None:
    state["evidence_records"][0]["version_binding"]["product_version"]["version_id"] = "0.9.0"


def _skipped_only(project: Path, state: dict) -> None:
    cases = [
        (cls, name, "SKIPPED" if name == "test_original_score_unchanged" else status)
        for cls, name, status in _READY_CASES
    ]
    state["test_reports"] = [_install_report(project, cases)]


def _conflicting_status(project: Path, state: dict) -> None:
    cases = [*_READY_CASES, (_UNIT, "test_original_score_unchanged", "FAILED")]
    state["test_reports"] = [_install_report(project, cases)]


def _empty_suite(project: Path, state: dict) -> None:
    state["test_reports"] = [_install_report(project, [])]


def _tampered_report(project: Path, state: dict) -> None:
    report = _install_report(project)
    (project / report["path"]).write_text(_junit_xml(_READY_CASES[:2]), encoding="utf-8")
    state["test_reports"] = [report]


def _doctype_report(project: Path, state: dict) -> None:
    raw = '<?xml version="1.0"?>\n<!DOCTYPE r [<!ENTITY x "y">]>\n<testsuites/>\n'
    state["test_reports"] = [_install_report(project, raw=raw)]


def _manual_unit_evidence(project: Path, state: dict) -> None:
    state["evidence_records"][0]["method"]["kind"] = "manual_observation"
    for item in _verifications(state):
        if item["condition_ref"] == "UAT-002/PC1":
            item.pop("tests")
            item["evidence_refs"] = ["EVD-010"]


def _no_deliverable(project: Path, state: dict) -> None:
    state["domain_result"]["required_verifications"] = [
        item for item in _verifications(state) if item["layer"] != "DELIVERABLE"
    ]


def _human_approved(project: Path, state: dict) -> None:
    state["human_decision_state"] = "APPROVED"
    state["domain_result"]["human_decision_state"] = "APPROVED"


def _missing_product_version(project: Path, state: dict) -> None:
    del state["product_version"]


def _failed_evidence(project: Path, state: dict) -> None:
    state["evidence_records"][0]["execution_status"] = "FAILED"


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (_drop_required_item, "MISSING_REQUIRED_VERIFICATION"),
        (_unrelated_results, "MISSING_REQUIRED_VERIFICATION"),
        (_unrelated_evidence, "MISSING_REQUIRED_VERIFICATION"),
        (_wrong_report_version, "VERSION_MISMATCH"),
        (_wrong_report_revision, "WRONG_VERSION_REFERENCE"),
        (_wrong_evidence_version, "VERSION_MISMATCH"),
        (_wrong_evidence_revision, "WRONG_VERSION_REFERENCE"),
        (_skipped_only, "REQUIRED_VERIFICATION_SKIPPED"),
        (_conflicting_status, "CONFLICTING_VERIFICATION_RESULTS"),
        (_empty_suite, "MISSING_REQUIRED_VERIFICATION"),
        (_tampered_report, "STALE_TEST_REPORT"),
        (_doctype_report, "UNSAFE_TEST_REPORT"),
        (_manual_unit_evidence, "AGENT_DEPENDENT_VERIFICATION"),
        (_no_deliverable, "MISSING_DELIVERABLE_VERIFICATION"),
        (_human_approved, "HUMAN_DECISION_NOT_PENDING"),
        (_missing_product_version, "INVALID_VERIFICATION_SCHEMA"),
        (_failed_evidence, "REQUIRED_VERIFICATION_FAILED"),
    ],
)
def test_ready_for_acceptance_rejects_incomplete_or_mismatched_verification(
    tmp_path: Path, mutate, code: str,
) -> None:
    project = _copy_ref_product(tmp_path)
    state = _ready_state()
    state["test_reports"] = [_install_report(project)]
    assert contract_check.check_state(project, state)["valid"]
    mutate(project, state)
    result = contract_check.check_state(project, state)
    assert not result["valid"], result
    assert code in _violation_codes(result), result


def test_ready_for_acceptance_rejects_one_required_pass_and_one_fail_through_the_cli(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _ready_state()
    state["test_reports"] = [_install_report(project)]
    (project / "state.json").write_text(json.dumps(state), encoding="utf-8")
    assert _run_validator(project, "check-state", "--state", "state.json").returncode == 0

    state["test_reports"] = [_install_report(project, [
        (cls, name, "FAILED" if name == "test_retry_flow_end_to_end" else status)
        for cls, name, status in _READY_CASES
    ])]
    (project / "state.json").write_text(json.dumps(state), encoding="utf-8")
    rejected = _run_validator(project, "check-state", "--state", "state.json")
    assert rejected.returncode == 1, rejected.stdout
    assert "REQUIRED_VERIFICATION_FAILED" in _violation_codes(json.loads(rejected.stdout))


def test_ready_state_matches_the_scenario_state_schema() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((CONTRACTS_DIR / "scenario-state.schema.json").read_text(encoding="utf-8"))
    state = _ready_state()
    jsonschema.validate(state, schema)
    incomplete = deepcopy(state)
    del incomplete["product_version"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(incomplete, schema)
    approved = deepcopy(state)
    approved["human_decision_state"] = "APPROVED"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(approved, schema)


# --- #76 Accept: structured UAT, shared repair verification and strict signoff -------------------

_ACC_UNIT = "tests.unit.test_retry"
_ACC_INTEG = "tests.integration.test_retry_flow"
_ACC_F1 = f"{_ACC_UNIT}::test_f001_retry_lists_only_wrong_items"
_ACC_F2 = f"{_ACC_UNIT}::test_f002_all_correct_hides_retry_entry"
_ACC_FLOW = f"{_ACC_INTEG}::test_retry_flow_end_to_end"
_ACC_AFTER = [
    (_ACC_UNIT, "test_f001_retry_lists_only_wrong_items", "PASSED"),
    (_ACC_UNIT, "test_f002_all_correct_hides_retry_entry", "PASSED"),
    (_ACC_INTEG, "test_retry_flow_end_to_end", "PASSED"),
]
_ACC_BEFORE = [
    (_ACC_UNIT, "test_f001_retry_lists_only_wrong_items", "FAILED"),
    (_ACC_UNIT, "test_f002_all_correct_hides_retry_entry", "FAILED"),
    (_ACC_INTEG, "test_retry_flow_end_to_end", "PASSED"),
]
_ACC_UAT = "specs/001-wrong-char-retry/v1/uat.json"


def _install_accept_report(
    project: Path,
    cases: list[tuple[str, str, str]],
    *,
    filename: str,
    report_id: str,
    product_version: str,
    phase: str = "AFTER_FIX",
    raw: str | None = None,
    revision: str = "v1",
) -> dict:
    import hashlib

    path = project / "test-results" / filename
    path.parent.mkdir(exist_ok=True)
    data = (raw if raw is not None else _junit_xml(cases)).encode("utf-8")
    path.write_bytes(data)
    return {
        "report_id": report_id,
        "path": f"test-results/{filename}",
        "format": "junit-xml",
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "product_version": product_version,
        "contract_revision": revision,
        "entrypoint": "python -m pytest tests -q --junitxml=test-results/" + filename,
        "phase": phase,
    }


def _before_fix(report_id: str = "RUN-B1", version: str = "1.0.0") -> dict:
    return {"report_id": report_id, "product_version": version, "comparable_conditions": True}


def _repair_state(project: Path, outcome: str = "VERIFIED") -> dict:
    """Two findings fixed on 1.0.1; ONE post-fix run and ONE pre-fix run cover both, with no EVD records."""
    reports = [
        _install_accept_report(project, _ACC_BEFORE, filename="before-1.0.0.xml", report_id="RUN-B1",
                               product_version="1.0.0", phase="BEFORE_FIX"),
        _install_accept_report(project, _ACC_AFTER, filename="after-1.0.1.xml", report_id="RUN-A1",
                               product_version="1.0.1"),
    ]
    return {
        "scenario": "accept",
        "execution_status": "completed",
        "product_version": "1.0.1",
        "human_decision_state": "PENDING",
        "test_reports": reports,
        "evidence_records": [],
        "domain_result": {
            "outcome": outcome,
            "scope": {
                "object_id": "wrong-char-retry",
                "contract_revision": "v1",
                "included": ["F-001", "F-002"],
                "excluded": ["F-003"],
            },
            "required_verifications": [
                {"condition_ref": "F-001", "layer": "UNIT", "finding_refs": ["F-001"],
                 "tests": [_ACC_F1], "before_fix": _before_fix()},
                {"condition_ref": "F-002", "layer": "UNIT", "finding_refs": ["F-002"],
                 "tests": [_ACC_F2], "before_fix": _before_fix()},
            ],
            "human_decision_state": "PENDING",
        },
    }


def _items(state: dict) -> list[dict]:
    return state["domain_result"]["required_verifications"]


def _live_evidence(version: str = "1.0.1", **updates) -> dict:
    record = deepcopy(_ready_state()["evidence_records"][0])
    record["version_binding"]["product_version"] = {"version_id": version}
    record["subject"]["target_refs"] = ["UAT-001"]
    record.update(updates)
    return record


@pytest.mark.parametrize("outcome", ["VERIFIED", "READY_FOR_REACCEPTANCE"])
def test_accept_repair_accepts_one_shared_native_run_for_several_findings(tmp_path: Path, outcome: str) -> None:
    project = _copy_ref_product(tmp_path)
    uat_before = (project / _ACC_UAT).read_bytes()
    state = _repair_state(project, outcome)
    # No EVD, screenshot or separate report: the native output of one run covers both findings.
    assert contract_check.check_state(project, state)["valid"]

    # A real-boundary check may add an affected integration test and a live deliverable check.
    state["domain_result"]["scope"]["included"].append("UAT-001")
    _items(state).append({"condition_ref": "UAT-001", "layer": "INTEGRATION", "tests": [_ACC_FLOW]})
    _items(state).append({"condition_ref": "UAT-001", "layer": "DELIVERABLE", "evidence_refs": ["EVD-010"]})
    state["evidence_records"] = [_live_evidence()]
    result = contract_check.check_state(project, state)
    assert result["valid"], result
    assert (project / _ACC_UAT).read_bytes() == uat_before


def test_accept_repair_accepts_a_reproducible_automated_regression_record(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _load_fixture("accept_valid.json")["state_verified_pending_human"]
    assert contract_check.check_state(project, state)["valid"]
    state["domain_result"]["outcome"] = "READY_FOR_REACCEPTANCE"
    assert contract_check.check_state(project, state)["valid"]


def _no_reports(project: Path, state: dict) -> None:
    state["test_reports"] = []


def _no_required(project: Path, state: dict) -> None:
    del state["domain_result"]["required_verifications"]


def _no_version(project: Path, state: dict) -> None:
    del state["product_version"]


def _human_decided(project: Path, state: dict) -> None:
    state["human_decision_state"] = "APPROVED"


def _manual_only(project: Path, state: dict) -> None:
    record = deepcopy(_load_fixture("accept_valid.json")["state_verified_pending_human"]["evidence_records"][0])
    record["method"] = {"kind": "manual_observation", "command_or_steps": "looked at the screen", "reproducible": False}
    state["evidence_records"] = [record]
    _items(state)[0] = {"condition_ref": "F-001", "layer": "UNIT", "finding_refs": ["F-001"], "evidence_refs": ["EVD-020"]}


def _no_before_fix(project: Path, state: dict) -> None:
    del _items(state)[0]["before_fix"]


def _before_passed(project: Path, state: dict) -> None:
    cases = [(c, n, "PASSED") for c, n, _ in _ACC_BEFORE]
    state["test_reports"][0] = _install_accept_report(
        project, cases, filename="before-1.0.0.xml", report_id="RUN-B1", product_version="1.0.0", phase="BEFORE_FIX")


def _not_comparable(project: Path, state: dict) -> None:
    _items(state)[0]["before_fix"]["comparable_conditions"] = False


def _before_is_fixed_build(project: Path, state: dict) -> None:
    _items(state)[0]["before_fix"]["product_version"] = "1.0.1"
    state["test_reports"][0]["product_version"] = "1.0.1"


def _one_fails(project: Path, state: dict) -> None:
    cases = [(c, n, "FAILED" if n == "test_f002_all_correct_hides_retry_entry" else s) for c, n, s in _ACC_AFTER]
    state["test_reports"][1] = _install_accept_report(
        project, cases, filename="after-1.0.1.xml", report_id="RUN-A1", product_version="1.0.1")


def _one_unverified(project: Path, state: dict) -> None:
    del _items(state)[1]


def _unrelated_test(project: Path, state: dict) -> None:
    _items(state)[1]["tests"] = [f"{_ACC_UNIT}::test_unrelated"]
    del _items(state)[1]["before_fix"]


def _skipped(project: Path, state: dict) -> None:
    cases = [(c, n, "SKIPPED" if n == "test_f001_retry_lists_only_wrong_items" else s) for c, n, s in _ACC_AFTER]
    state["test_reports"][1] = _install_accept_report(
        project, cases, filename="after-1.0.1.xml", report_id="RUN-A1", product_version="1.0.1")


def _conflicting(project: Path, state: dict) -> None:
    cases = [*_ACC_AFTER, (_ACC_UNIT, "test_f001_retry_lists_only_wrong_items", "FAILED")]
    state["test_reports"][1] = _install_accept_report(
        project, cases, filename="after-1.0.1.xml", report_id="RUN-A1", product_version="1.0.1")


def _wrong_build_report(project: Path, state: dict) -> None:
    state["test_reports"][1]["product_version"] = "1.0.0"


def _wrong_revision_report(project: Path, state: dict) -> None:
    state["test_reports"][1]["contract_revision"] = "v2"


def _stale_report(project: Path, state: dict) -> None:
    (project / state["test_reports"][1]["path"]).write_text(_junit_xml(_ACC_AFTER[:1]), encoding="utf-8")


def _unsafe_report(project: Path, state: dict) -> None:
    raw = '<?xml version="1.0"?>\n<!DOCTYPE r [<!ENTITY x "y">]>\n<testsuites/>\n'
    state["test_reports"][1] = _install_accept_report(
        project, [], filename="after-1.0.1.xml", report_id="RUN-A1", product_version="1.0.1", raw=raw)


def _failed_evidence(project: Path, state: dict) -> None:
    state["evidence_records"] = [_live_evidence(
        evidence_id="EVD-050", execution_status="FAILED",
        subject={"object_kind": "finding", "object_id": "F-002", "target_refs": ["F-002"]})]


def _execution_failed(project: Path, state: dict) -> None:
    state["execution_status"] = "failed"


def _before_report_hidden_as_after(project: Path, state: dict) -> None:
    state["test_reports"][0]["phase"] = "AFTER_FIX"


@pytest.mark.parametrize("outcome", ["VERIFIED", "READY_FOR_REACCEPTANCE"])
@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (_no_reports, "MISSING_REQUIRED_VERIFICATION"),
        (_no_required, "INVALID_VERIFICATION_SCHEMA"),
        (_no_version, "INVALID_VERIFICATION_SCHEMA"),
        (_human_decided, "HUMAN_DECISION_NOT_PENDING"),
        (_manual_only, "AGENT_DEPENDENT_VERIFICATION"),
        (_no_before_fix, "INVALID_BEFORE_AFTER_EVIDENCE"),
        (_before_passed, "INVALID_BEFORE_AFTER_EVIDENCE"),
        (_not_comparable, "INVALID_BEFORE_AFTER_EVIDENCE"),
        (_before_is_fixed_build, "INVALID_BEFORE_AFTER_EVIDENCE"),
        (_one_fails, "REQUIRED_VERIFICATION_FAILED"),
        (_one_unverified, "MISSING_REQUIRED_VERIFICATION"),
        (_unrelated_test, "MISSING_REQUIRED_VERIFICATION"),
        (_skipped, "REQUIRED_VERIFICATION_SKIPPED"),
        (_conflicting, "CONFLICTING_VERIFICATION_RESULTS"),
        (_wrong_build_report, "VERSION_MISMATCH"),
        (_wrong_revision_report, "WRONG_VERSION_REFERENCE"),
        (_stale_report, "STALE_TEST_REPORT"),
        (_unsafe_report, "UNSAFE_TEST_REPORT"),
        (_failed_evidence, "CONFLICTING_VERIFICATION_RESULTS"),
        (_execution_failed, "EXECUTION_FAILURE_MASKED_AS_CONCLUSION"),
        (_before_report_hidden_as_after, "VERSION_MISMATCH"),
    ],
)
def test_accept_repair_rejects_unproven_or_mismatched_verification(
    tmp_path: Path, outcome: str, mutate, code: str,
) -> None:
    project = _copy_ref_product(tmp_path)
    uat_before = (project / _ACC_UAT).read_bytes()
    state = _repair_state(project, outcome)
    assert contract_check.check_state(project, state)["valid"]
    mutate(project, state)
    result = contract_check.check_state(project, state)
    assert not result["valid"], result
    assert code in _violation_codes(result), result
    assert (project / _ACC_UAT).read_bytes() == uat_before


def test_accept_repair_rejects_empty_evidence_through_the_cli(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _repair_state(project, "READY_FOR_REACCEPTANCE")
    (project / "state.json").write_text(json.dumps(state), encoding="utf-8")
    assert _run_validator(project, "check-state", "--state", "state.json").returncode == 0
    state["test_reports"] = []
    state["evidence_records"] = []
    (project / "state.json").write_text(json.dumps(state), encoding="utf-8")
    rejected = _run_validator(project, "check-state", "--state", "state.json")
    assert rejected.returncode == 1, rejected.stdout
    assert "MISSING_REQUIRED_VERIFICATION" in _violation_codes(json.loads(rejected.stdout))

def test_ready_for_acceptance_checks_condition_level_scope_and_contract_scoped_conflicts(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _ready_state()
    state["test_reports"] = [_install_report(project)]
    assert contract_check.check_state(project, state)["valid"]

    # Condition-level scope entry without its own passing verification must fail.
    detailed = deepcopy(state)
    detailed["domain_result"]["scope"]["included"].append("UAT-001/PC2")
    res_detail = contract_check.check_state(project, detailed)
    assert not res_detail["valid"]
    assert "MISSING_REQUIRED_VERIFICATION" in _violation_codes(res_detail)

    # Failed evidence from another contract/revision on the same build must NOT conflict.
    other_contract = deepcopy(state)
    unrelated = deepcopy(other_contract["evidence_records"][0])
    unrelated["evidence_id"] = "EVD-099"
    unrelated["execution_status"] = "FAILED"
    unrelated["subject"] = {"object_kind": "requirement", "object_id": "FR-001", "target_refs": ["FR-001"]}
    unrelated["version_binding"]["contract_ref"] = {
        "contract_id": "unrelated-feature",
        "revision": "v2",
        "content_digests": unrelated["version_binding"]["contract_ref"]["content_digests"],
    }
    other_contract["evidence_records"].append(unrelated)
    assert contract_check.check_state(project, other_contract)["valid"]

    # Failed evidence from the SAME contract/revision/build MUST still conflict.
    same_contract = deepcopy(other_contract)
    same_contract["evidence_records"][-1]["version_binding"]["contract_ref"] = deepcopy(
        same_contract["evidence_records"][0]["version_binding"]["contract_ref"]
    )
    res_conflict = contract_check.check_state(project, same_contract)
    assert not res_conflict["valid"]
    assert "CONFLICTING_VERIFICATION_RESULTS" in _violation_codes(res_conflict)


def test_ready_for_acceptance_enforces_independent_converge_baseline_layers(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _ready_state()
    baseline = {
        "contract_id": "wrong-char-retry",
        "contract_revision": "v1",
        "product_version": "1.0.0",
        "included": list(state["domain_result"]["scope"]["included"]),
        "excluded": [],
        "required_conditions": [
            {"condition_ref": item["condition_ref"], "layer": item["layer"]}
            for item in state["domain_result"]["required_verifications"]
        ],
    }
    (project / "state.json").write_text(json.dumps(state), encoding="utf-8")
    (project / "baseline.json").write_text(json.dumps(baseline), encoding="utf-8")
    assert _run_validator(project, "check-state", "--state", "state.json", "--baseline", "baseline.json").returncode == 0

    dropped = deepcopy(state)
    dropped["domain_result"]["required_verifications"] = [
        item for item in dropped["domain_result"]["required_verifications"]
        if not (item["layer"] == "INTEGRATION" and item["condition_ref"] in {"FR-001", "UAT-001/PC1"})
    ]
    (project / "dropped.json").write_text(json.dumps(dropped), encoding="utf-8")
    rejected = _run_validator(project, "check-state", "--state", "dropped.json", "--baseline", "baseline.json")
    assert rejected.returncode == 1, rejected.stdout
    assert "MISSING_REQUIRED_VERIFICATION" in _violation_codes(json.loads(rejected.stdout))


def test_before_fix_reports_are_never_valid_for_deliver(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _ready_state()
    state["test_reports"] = [
        _install_report(project),
        _install_accept_report(project, _ACC_BEFORE, filename="early.xml", report_id="RUN-B", product_version="0.9.0", phase="BEFORE_FIX"),
    ]
    result = contract_check.check_state(project, state)
    assert "INVALID_VERIFICATION_SCHEMA" in _violation_codes(result)


@pytest.mark.parametrize(
    ("decision", "state_value"),
    [("item_signoff", "PARTIAL_APPROVED"), ("batch_signoff", "APPROVED"), ("release_signoff", "APPROVED")],
)
def test_accepted_requires_and_accepts_a_matching_verified_signoff(
    tmp_path: Path, decision: str, state_value: str,
) -> None:
    project = _copy_ref_product(tmp_path)
    uat_before = (project / _ACC_UAT).read_bytes()
    state = _accepted_state(decision, state_value)
    # No deviation: no F-###, fix authorization or regression record, and no Deliver exit claimed.
    assert "findings" not in state and "evidence_records" not in state
    result = contract_check.check_state(project, state)
    assert result["valid"], result
    (project / "state.json").write_text(json.dumps(state), encoding="utf-8")
    assert _run_validator(project, "check-state", "--state", "state.json").returncode == 0
    assert (project / _ACC_UAT).read_bytes() == uat_before


def _accepted_state(decision: str, human_state: str, *, progress: bool = True) -> dict:
    dec = deepcopy(_load_fixture("accept_valid.json")[decision])
    scope = dec["scope"]
    eng_exit = deepcopy(_load_fixture("deliver_valid.json")["state_ready_for_acceptance"])
    eng_exit["product_version"] = "1.0.1"
    eng_exit["test_reports"][0]["product_version"] = "1.0.1"
    eng_exit["evidence_records"][0]["version_binding"]["product_version"]["version_id"] = "1.0.1"
    eng_exit["domain_result"]["scope"] = {
        "object_id": "wrong-char-retry",
        "contract_revision": "v1",
        "included": list(scope["included"]),
        "excluded": list(scope["excluded"]),
    }
    deliv_ref = next((r for r in scope["included"] if r.startswith("UAT-")), scope["included"][0])
    eng_exit["domain_result"]["required_verifications"] = [
        {
            "condition_ref": ref,
            "layer": "UNIT",
            "tests": ["tests.unit.test_retry::test_retry_presents_only_wrong_items"],
        }
        for ref in scope["included"]
        if ref.startswith(("FR-", "SC-", "UAT-"))
    ] + [
        {"condition_ref": deliv_ref, "layer": "DELIVERABLE", "evidence_refs": ["EVD-010"]}
    ]
    state = {
        "scenario": "accept",
        "execution_status": "completed",
        "product_version": "1.0.1",
        "human_decision_state": human_state,
        "human_decision": dec,
        "engineering_exit_state": eng_exit,
        "domain_result": {
            "outcome": "ACCEPTED",
            "scope": {
                "object_id": "wrong-char-retry",
                "contract_revision": "v1",
                "included": list(scope["included"]),
                "excluded": list(scope["excluded"]),
                "signoff_granularity": scope["signoff_granularity"],
            },
            "engineering_verification_status": "INCOMPLETE",
            "deliver_exit_satisfied": False,
        },
    }
    if progress:
        state["uat_progress"] = [
            {"uat_id": ref, "status": "ACCEPTED", "product_version": "1.0.1", "decision_id": dec["decision_id"]}
            for ref in scope["included"] if ref.startswith("UAT-")
        ]
    return state


def _old_state_build(state: dict) -> None:
    state["product_version"] = "1.0.2"


def _old_decision_build(state: dict) -> None:
    state["human_decision"]["target"]["version"] = "1.0.0"


def _wrong_state_revision(state: dict) -> None:
    state["domain_result"]["scope"]["contract_revision"] = "v2"


def _no_decision_revision(state: dict) -> None:
    del state["human_decision"]["target"]["contract_revision"]


def _wrong_product(state: dict) -> None:
    state["domain_result"]["scope"]["object_id"] = "other-product"


def _excluded_item(state: dict) -> None:
    state["domain_result"]["scope"]["included"].append("UAT-002")
    state["domain_result"]["scope"]["excluded"].remove("UAT-002")


def _unlisted_item(state: dict) -> None:
    state["domain_result"]["scope"]["included"].append("UAT-009")


def _as_release(state: dict) -> None:
    state["domain_result"]["scope"]["signoff_granularity"] = "RELEASE"


def _partial_release(state: dict) -> None:
    state["human_decision"]["verdict"] = "PARTIAL_APPROVE"
    state["human_decision_state"] = "PARTIAL_APPROVED"


def _release_with_exclusion(state: dict) -> None:
    state["human_decision"]["scope"]["excluded"] = ["UAT-009"]


def _deferred_remaining(state: dict) -> None:
    state["domain_result"]["deferred_items"] = ["UAT-002"]


def _deferred_finding(state: dict) -> None:
    state["findings"] = [
        {"finding_id": "F-003", "finding_nature": "DEFECT", "reproduction_evidence": "REPRODUCED", "disposition": "DEFER"}]


def _pending_scenario(state: dict) -> None:
    state["uat_progress"][-1]["status"] = "PENDING"


def _copied_confirmation(state: dict) -> None:
    state["uat_progress"][0]["product_version"] = "1.0.0"


def _agent_actor(state: dict) -> None:
    state["human_decision"]["actor"]["actor_kind"] = "agent"


def _unverified_source(state: dict) -> None:
    state["human_decision"]["source"]["trust_level"] = "silent_default"


def _silence(state: dict) -> None:
    state["human_decision"] = None
    state["human_decision_state"] = "PENDING"


def _claims_deliver_exit(state: dict) -> None:
    state["domain_result"]["deliver_exit_satisfied"] = True


def _no_granularity(state: dict) -> None:
    del state["domain_result"]["scope"]["signoff_granularity"]


def _wrong_object_kind(state: dict) -> None:
    state["human_decision"]["target"]["object_kind"] = "refactor_proposal"


@pytest.mark.parametrize(
    ("decision", "state_value", "mutate", "codes"),
    [
        ("release_signoff", "APPROVED", _old_state_build, {"VERSION_MISMATCH"}),
        ("release_signoff", "APPROVED", _old_decision_build, {"VERSION_MISMATCH"}),
        ("release_signoff", "APPROVED", _wrong_state_revision, {"WRONG_VERSION_REFERENCE"}),
        ("release_signoff", "APPROVED", _no_decision_revision, {"WRONG_VERSION_REFERENCE"}),
        ("release_signoff", "APPROVED", _wrong_product, {"OBJECT_MISMATCH", "CONTRACT_MISMATCH"}),
        ("item_signoff", "PARTIAL_APPROVED", _excluded_item, {"OUT_OF_AUTHORIZED_SCOPE"}),
        ("item_signoff", "PARTIAL_APPROVED", _unlisted_item, {"OUT_OF_AUTHORIZED_SCOPE"}),
        ("item_signoff", "PARTIAL_APPROVED", _as_release, {"SIGNOFF_SCOPE_INSUFFICIENT"}),
        ("batch_signoff", "APPROVED", _as_release, {"SIGNOFF_SCOPE_INSUFFICIENT"}),
        ("release_signoff", "APPROVED", _partial_release, {"SIGNOFF_SCOPE_INSUFFICIENT"}),
        ("release_signoff", "APPROVED", _release_with_exclusion, {"SIGNOFF_SCOPE_INSUFFICIENT"}),
        ("release_signoff", "APPROVED", _deferred_remaining, {"UNRESOLVED_ACCEPTANCE_ITEMS"}),
        ("release_signoff", "APPROVED", _deferred_finding, {"UNRESOLVED_ACCEPTANCE_ITEMS"}),
        ("release_signoff", "APPROVED", _pending_scenario, {"UNRESOLVED_ACCEPTANCE_ITEMS"}),
        ("batch_signoff", "APPROVED", _copied_confirmation, {"VERSION_MISMATCH"}),
        ("release_signoff", "APPROVED", _agent_actor, {"NON_HUMAN_DECISION_ACTOR"}),
        ("release_signoff", "APPROVED", _unverified_source, {"UNAUTHORIZED_DECISION_SOURCE"}),
        ("release_signoff", "APPROVED", _silence, {"UNVERIFIED_HUMAN_ACCEPTANCE"}),
        ("release_signoff", "APPROVED", _claims_deliver_exit, {"HUMAN_SIGNOFF_CANNOT_CLAIM_DELIVER_EXIT"}),
        ("release_signoff", "APPROVED", _no_granularity, {"INVALID_STATE_SCHEMA"}),
        ("release_signoff", "APPROVED", _wrong_object_kind, {"INVALID_DECISION_SCHEMA"}),
    ],
)
def test_accepted_rejects_unauthorized_or_mismatched_signoff(
    tmp_path: Path, decision: str, state_value: str, mutate, codes: set[str],
) -> None:
    project = _copy_ref_product(tmp_path)
    uat_before = (project / _ACC_UAT).read_bytes()
    state = _accepted_state(decision, state_value)
    assert contract_check.check_state(project, state)["valid"]
    mutate(state)
    result = contract_check.check_state(project, state)
    assert not result["valid"], result
    assert codes <= _violation_codes(result), result
    (project / "state.json").write_text(json.dumps(state), encoding="utf-8")
    cli = _run_validator(project, "check-state", "--state", "state.json")
    assert cli.returncode == 1 and codes <= _violation_codes(json.loads(cli.stdout))
    assert (project / _ACC_UAT).read_bytes() == uat_before


def test_accepted_rejects_a_signoff_whose_bound_contract_changed(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _accepted_state("release_signoff", "APPROVED")
    assert contract_check.check_state(project, state)["valid"]
    spec = project / "specs/001-wrong-char-retry/v1/contract.json"
    spec.write_text(spec.read_text(encoding="utf-8") + "\n- changed after signoff\n", encoding="utf-8")
    result = contract_check.check_state(project, state)
    assert "CONTENT_DIGEST_MISMATCH" in _violation_codes(result)
    assert "UNVERIFIED_HUMAN_ACCEPTANCE" in _violation_codes(result)


def test_verify_authorization_cli_binds_contract_and_revision(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    decision = _load_fixture("accept_valid.json")["release_signoff"]
    (project / "dec-013.json").write_text(json.dumps(decision), encoding="utf-8")
    args = (
        "verify-authorization", "--decision", "dec-013.json", "--required-kind", "ACCEPTANCE_SIGNOFF",
        "--object-id", "wrong-char-retry", "--version", "1.0.1", "--signoff-granularity", "RELEASE",
    )
    good = _run_validator(project, *args, "--contract-id", "wrong-char-retry", "--contract-revision", "v1")
    assert good.returncode == 0, good.stdout
    for flag, value, code in (
        ("--contract-revision", "v2", "WRONG_VERSION_REFERENCE"),
        ("--contract-id", "other-contract", "CONTRACT_MISMATCH"),
    ):
        bad = _run_validator(project, *args, flag, value)
        assert bad.returncode == 1 and code in _violation_codes(json.loads(bad.stdout)), bad.stdout


@pytest.mark.parametrize(
    ("actor", "operation", "field", "valid", "code"),
    [
        ("speckit.bug", "append", "scenario_progress", True, None),
        ("human", "append", "scenario_progress", True, None),
        ("speckit.bug", "append", "repair_verification_links", True, None),
        ("speckit.implement", "append", "repair_verification_links", True, None),
        ("speckit.implement", "append", "scenario_progress", False, "FIELD_OWNERSHIP_VIOLATION"),
        ("speckit.bug", "write", "scenario_progress", False, "FIELD_OWNERSHIP_VIOLATION"),
        ("speckit.converge", "append", "repair_verification_links", False, "FIELD_OWNERSHIP_VIOLATION"),
        ("speckit.bug", "append", "runtime_continuation_pointers", False, "FIELD_OWNERSHIP_VIOLATION"),
        ("speckit.bug", "delete", None, False, "FIELD_OWNERSHIP_VIOLATION"),
        ("speckit.implement", "append", "acceptance_signoff", False, "FIELD_OWNERSHIP_VIOLATION"),
        ("speckit.bug", "append", "acceptance_signoff", False, "FIELD_OWNERSHIP_VIOLATION"),
        ("speckit.implement", "append", "finding_registration", False, "OWNERSHIP_VIOLATION"),
        ("sdd-triage", "append", "scenario_progress", False, "UNKNOWN_ACTOR"),
        ("sdd-tasks", "write", "task_graph", False, "UNKNOWN_ACTOR"),
    ],
)
def test_acceptance_record_is_append_only_with_field_level_owners(
    actor: str, operation: str, field: str | None, valid: bool, code: str | None,
) -> None:
    matrix = json.loads((CONTRACTS_DIR / "asset-ownership.json").read_text(encoding="utf-8"))
    result = contract_check.check_ownership(
        matrix, actor=actor, path="specs/001/acceptance.md", operation=operation, field=field,
        asset_category="delivery_acceptance_records", artifact_kind="acceptance_findings",
        has_assignment=(actor == "speckit.implement"),
    )
    assert result["valid"] is valid, result
    if code:
        assert code in _violation_codes(result)
    # The expectation baseline stays read-only for every actor.
    for any_actor in ("speckit.bug", "speckit.refactor", "speckit.implement", "human", "workflow-engine"):
        assert not contract_check.check_ownership(
            matrix, actor=any_actor, path=_ACC_UAT, operation="append", contract_state="APPROVED")["valid"]


def test_five_upstream_skills_cannot_edit_tasks_or_product_code() -> None:
    matrix = json.loads((CONTRACTS_DIR / "asset-ownership.json").read_text(encoding="utf-8"))
    for actor in ("speckit.specify", "speckit.research", "speckit.refactor", "speckit.bug", "speckit.converge"):
        for op in ("write", "append", "delete"):
            res_tasks = contract_check.check_ownership(
                matrix, actor=actor, path="specs/001/tasks.json", operation=op,
                asset_category="delivery_acceptance_records", artifact_kind="tasks",
            )
            assert not res_tasks["valid"], (actor, op, res_tasks)
        res_conv = contract_check.check_ownership(
            matrix, actor=actor, path="specs/001/tasks.json", operation="append",
            field="convergence_phase", asset_category="delivery_acceptance_records", artifact_kind="tasks",
        )
        assert not res_conv["valid"], (actor, res_conv)
        res_code = contract_check.check_ownership(
            matrix, actor=actor, path="src/app.py", operation="write",
            asset_category="product_implementation",
        )
        assert not res_code["valid"], (actor, res_code)
    # Only speckit.tasks (sdd-planner) writes task_graph; only speckit.implement toggles checkboxes.
    assert contract_check.check_ownership(
        matrix, actor="speckit.tasks", role="sdd-planner", path="bugs/BUG-001/tasks.json", operation="write",
        field="task_graph", asset_category="delivery_acceptance_records", artifact_kind="tasks",
    )["valid"]
    assert not contract_check.check_ownership(
        matrix, actor="speckit.converge", role="sdd-qa", path="bugs/BUG-001/tasks.json", operation="append",
        field="task_graph", asset_category="delivery_acceptance_records", artifact_kind="tasks",
    )["valid"]
    assert contract_check.check_ownership(
        matrix, actor="speckit.bug", role="sdd-analyst", path="bugs/BUG-001/bug-package.json", operation="write",
    )["valid"]
    assert contract_check.check_ownership(
        matrix, actor="speckit.refactor", role="sdd-analyst", path="refactors/REF-001/v1/work-package.json", operation="write",
    )["valid"]


@pytest.mark.parametrize("flag", ["manual_observation", "unreproducible", "same_build", "incomparable"])
def test_regression_evidence_must_be_automated_comparable_and_cross_build(tmp_path: Path, flag: str) -> None:
    project = _copy_ref_product(tmp_path)
    record = deepcopy(_load_fixture("accept_valid.json")["regression_evidence"])
    assert contract_check.check_evidence(
        project, record, product_version="1.0.1", require_before_after=True)["valid"]
    if flag == "manual_observation":
        record["method"]["kind"] = "manual_observation"
        code = "AGENT_DEPENDENT_VERIFICATION"
    elif flag == "unreproducible":
        record["method"]["reproducible"] = False
        code = "AGENT_DEPENDENT_VERIFICATION"
    elif flag == "same_build":
        record["actual_result"]["before_after"]["before_product_version"] = "1.0.1"
        code = "INVALID_BEFORE_AFTER_EVIDENCE"
    else:
        record["actual_result"]["before_after"]["comparable_conditions"] = False
        code = "INVALID_BEFORE_AFTER_EVIDENCE"
    result = contract_check.check_evidence(project, record, product_version="1.0.1", require_before_after=True)
    assert code in _violation_codes(result), result
    wrong_build = contract_check.check_evidence(
        project, _load_fixture("accept_valid.json")["regression_evidence"], product_version="1.0.2", require_before_after=True)
    assert "VERSION_MISMATCH" in _violation_codes(wrong_build)


def test_accept_state_schema_requires_the_same_bindings() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((CONTRACTS_DIR / "scenario-state.schema.json").read_text(encoding="utf-8"))
    verified = _load_fixture("accept_valid.json")["state_verified_pending_human"]
    jsonschema.validate(verified, schema)
    for mutate in (
        lambda s: s.pop("product_version"),
        lambda s: s.__setitem__("human_decision_state", "APPROVED"),
        lambda s: s["domain_result"].pop("required_verifications"),
        lambda s: s["domain_result"].__setitem__("scope", ["F-001"]),
    ):
        broken = deepcopy(verified)
        mutate(broken)
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(broken, schema)

    accepted = _accepted_state("release_signoff", "APPROVED")
    jsonschema.validate(accepted, schema)
    for mutate in (
        lambda s: s.pop("human_decision"),
        lambda s: s.__setitem__("human_decision_state", "PENDING"),
        lambda s: s["domain_result"]["scope"].pop("signoff_granularity"),
        lambda s: s["domain_result"].__setitem__("deliver_exit_satisfied", True),
        lambda s: s["uat_progress"].append({"uat_id": "UAT-009", "status": "SIGNED"}),
    ):
        broken = deepcopy(accepted)
        mutate(broken)
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(broken, schema)

def test_check_deliver_exit_cli_binds_auth_deliverable_converge_and_handoff(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    project = _copy_ref_product(tmp_path)
    state = _ready_state()
    (project / "deliver-state.json").write_text(json.dumps(state), encoding="utf-8")
    validator = Path(__file__).resolve().parents[1] / "scripts" / "python" / "contract_check.py"

    def run_exit(auth, deliverable, converge, handoff, evidence):
        env = {
            **os.environ,
            "SDD_DELIVER_AUTHORIZATION": json.dumps(auth),
            "SDD_DELIVER_DELIVERABLE": json.dumps(deliverable),
            "SDD_DELIVER_CONVERGE": json.dumps(converge),
            "SDD_DELIVER_HANDOFF": json.dumps(handoff),
            "SDD_DELIVER_HANDOFF_EVIDENCE": json.dumps(evidence),
        }
        return subprocess.run(
            [sys.executable, str(validator), "check-deliver-exit", "--project-root", str(project), "--json"],
            env=env, capture_output=True, text=True, check=False,
        )

    auth = {"outcome": "AUTHORIZED", "scope": state["domain_result"]["scope"]}
    deliverable = {"outcome": "DELIVERABLE_READY", "product_version": "1.0.0"}
    converge = {
        "outcome": "CONVERGED",
        "required_conditions": [
            {"condition_ref": i["condition_ref"], "layer": i["layer"]}
            for i in state["domain_result"]["required_verifications"]
        ],
    }
    handoff = {"outcome": "READY_FOR_ACCEPTANCE", "human_decision_state": "PENDING", "state_path": "deliver-state.json"}

    assert run_exit(auth, deliverable, converge, handoff, ["deliver-state.json"]).returncode == 0
    assert run_exit(auth, deliverable, converge, {"outcome": "READY_FOR_ACCEPTANCE"}, ["deliver-state.json"]).returncode == 1
    assert run_exit(auth, deliverable, converge, handoff, ["other.txt"]).returncode == 1
    assert run_exit(auth, {"outcome": "DELIVERABLE_READY", "product_version": "2.0.0"}, converge, handoff, ["deliver-state.json"]).returncode == 1
    assert run_exit(auth, deliverable, {"outcome": "CONVERGED", "required_conditions": []}, handoff, ["deliver-state.json"]).returncode == 1


def test_accept_repair_rejects_failing_report_outside_after_report_ids_and_scopes_evd_conflicts(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _repair_state(project, "VERIFIED")
    failing_cases = [(c, n, "FAILED" if n == "test_f001_retry_lists_only_wrong_items" else s) for c, n, s in _ACC_AFTER]
    state["test_reports"].append(
        _install_accept_report(project, failing_cases, filename="after-fail-1.0.1.xml", report_id="RUN-A2", product_version="1.0.1")
    )
    state["domain_result"]["required_verifications"][0]["after_report_ids"] = ["RUN-A1"]
    res = contract_check.check_state(project, state)
    assert not res["valid"]
    assert "CONFLICTING_VERIFICATION_RESULTS" in _violation_codes(res)

    # Unrelated contract/revision failed EVD on the same build must not conflict.
    clean = _repair_state(project, "VERIFIED")
    other = _live_evidence("1.0.1", evidence_id="EVD-099", execution_status="FAILED")
    other["subject"] = {"object_kind": "finding", "object_id": "F-001", "target_refs": ["F-001"]}
    other["version_binding"]["contract_ref"] = {
        "contract_id": "unrelated-feature",
        "revision": "v2",
        "content_digests": other["version_binding"]["contract_ref"]["content_digests"],
    }
    clean["evidence_records"] = [other]
    assert contract_check.check_state(project, clean)["valid"]


def test_release_accepted_rejects_state_scope_exclusions_and_overlapping_scope(tmp_path: Path) -> None:
    project = _copy_ref_product(tmp_path)
    state = _accepted_state("release_signoff", "APPROVED")
    state["domain_result"]["scope"]["excluded"] = ["UAT-009"]
    res = contract_check.check_state(project, state)
    assert not res["valid"]
    assert {"SIGNOFF_SCOPE_INSUFFICIENT", "UNVERIFIED_HUMAN_ACCEPTANCE"} <= _violation_codes(res)

    overlap = _accepted_state("batch_signoff", "APPROVED")
    overlap["domain_result"]["scope"]["excluded"] = ["UAT-001"]
    res_overlap = contract_check.check_state(project, overlap)
    assert not res_overlap["valid"]
    assert "CONFLICTING_AUTHORIZATION_SCOPE" in _violation_codes(res_overlap)


def test_check_accept_repair_exit_and_accept_exit_cli(tmp_path: Path) -> None:
    import os
    from tests.workflows._exit_fixtures import stage_accept_exit

    project = _copy_ref_product(tmp_path)
    fx_rel = stage_accept_exit(project, findings=("F-001",), signoff_key="release_signoff", prefix="rel")
    fx_item = stage_accept_exit(project, findings=("F-001",), signoff_key="item_signoff", prefix="itm")
    fx_batch = stage_accept_exit(project, findings=("F-001",), signoff_key="batch_signoff", prefix="bat")
    validator = Path(__file__).resolve().parents[1] / "scripts" / "python" / "contract_check.py"

    def run_cli(cmd: str, extra_env: dict[str, str]):
        return subprocess.run(
            [sys.executable, str(validator), cmd, "--project-root", str(project), "--json"],
            env={**os.environ, **extra_env}, capture_output=True, text=True, check=False,
        )

    # Repair exit positive & bare negative
    base_repair = {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_FIX_AUTH": json.dumps({"outcome": "FIX_AUTHORIZED", "included": ["F-001"]}),
        "SDD_ACCEPT_FIX_AUTH_REQUEST_ID": "req-auth-1",
        "SDD_ACCEPT_VERIFY": json.dumps(fx_rel["verified"]),
        "SDD_ACCEPT_VERIFY_EVIDENCE": json.dumps([fx_rel["verified_path"]]),
        "SDD_ACCEPT_VERIFY_REQUEST_ID": "req-ver-1",
    }
    assert run_cli("check-accept-repair-exit", base_repair).returncode == 0
    assert run_cli("check-accept-repair-exit", {**base_repair, "SDD_ACCEPT_VERIFY": json.dumps({"outcome": "VERIFIED"})}).returncode == 1

    # Accept exit positive for RELEASE, BATCH, ITEM, READY_FOR_REACCEPTANCE, PAUSED
    for choice, fx in (
        ("signoff-release", fx_rel),
        ("signoff-batch UAT-001, UAT-002", fx_batch),
        ("signoff-item UAT-001 exclude UAT-002", fx_item),
    ):
        env = {
            "SDD_ACCEPT_PREPARE": json.dumps(fx["prepare"]),
            "SDD_ACCEPT_SIGNOFF_CHOICE": choice,
            "SDD_ACCEPT_ROUND": json.dumps({"outcome": "READY_FOR_SIGNOFF", "product_version": fx["signoff_version"]}),
            "SDD_ACCEPT_RECORD_SIGNOFF": json.dumps(fx["record_signoff"]),
            "SDD_ACCEPT_CLOSEOUT": json.dumps(fx["accepted"]),
            "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx["accepted_path"]]),
        }
        assert run_cli("check-accept-exit", env).returncode == 0, choice

    # Forged signoff-item UAT-001 recorded as UAT-002 is rejected
    bad_item = json.loads((project / fx_item["accepted_path"]).read_text(encoding="utf-8"))
    bad_item["domain_result"]["scope"]["included"] = ["UAT-002"]
    bad_item["human_decision"]["scope"]["included"] = ["UAT-002"]
    (project / "bad-item.json").write_text(json.dumps(bad_item), encoding="utf-8")
    bad_item_res = run_cli("check-accept-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_item["prepare"]),
        "SDD_ACCEPT_SIGNOFF_CHOICE": "signoff-item UAT-001",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "READY_FOR_SIGNOFF", "product_version": fx_item["signoff_version"]}),
        "SDD_ACCEPT_RECORD_SIGNOFF": json.dumps(fx_item["record_signoff"]),
        "SDD_ACCEPT_CLOSEOUT": json.dumps({"outcome": "ACCEPTED", "state_path": "bad-item.json"}),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps(["bad-item.json"]),
    })
    assert bad_item_res.returncode == 1
    assert {"SIGNOFF_SCOPE_MISMATCH", "UNVERIFIED_HUMAN_ACCEPTANCE"} <= _violation_codes(json.loads(bad_item_res.stdout))

    # Single-pass confirm-and-signoff [item] UAT-001 recorded as UAT-002 or RELEASE is rejected
    bad_sp_target = run_cli("check-accept-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_item["prepare"]),
        "SDD_ACCEPT_FEEDBACK_CHOICE": "confirm-and-signoff [item] UAT-001",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "SIGNED_OFF", "product_version": fx_item["signoff_version"]}),
        "SDD_ACCEPT_CLOSEOUT": json.dumps({"outcome": "ACCEPTED", "state_path": "bad-item.json"}),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps(["bad-item.json"]),
    })
    assert bad_sp_target.returncode == 1
    assert {"SIGNOFF_SCOPE_MISMATCH", "UNVERIFIED_HUMAN_ACCEPTANCE"} <= _violation_codes(json.loads(bad_sp_target.stdout))

    bad_sp_rel = run_cli("check-accept-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_FEEDBACK_CHOICE": "confirm-and-signoff [item] UAT-001",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "SIGNED_OFF", "product_version": fx_rel["signoff_version"]}),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_rel["accepted"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_rel["accepted_path"]]),
    })
    assert bad_sp_rel.returncode == 1
    assert {"SIGNOFF_SCOPE_INSUFFICIENT", "UNVERIFIED_HUMAN_ACCEPTANCE"} <= _violation_codes(json.loads(bad_sp_rel.stdout))

    # Engineering exit readiness prerequisite rejects missing, stale, old-version, and out-of-scope exits
    assert run_cli("check-accept-entry-readiness", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
    }).returncode == 0
    missing_eng = run_cli("check-accept-entry-readiness", {
        "SDD_ACCEPT_PREPARE": json.dumps({"outcome": "CONTRACT_UAT", "product_version": "1.0.1", "contract_id": "wrong-char-retry", "contract_revision": "v1"}),
    })
    assert missing_eng.returncode == 1
    assert "MISSING_ENGINEERING_EXIT" in _violation_codes(json.loads(missing_eng.stdout))
    old_eng = run_cli("check-accept-entry-readiness", {
        "SDD_ACCEPT_PREPARE": json.dumps({**fx_rel["prepare"], "product_version": "2.0.0"}),
    })
    assert old_eng.returncode == 1
    assert "VERSION_MISMATCH" in _violation_codes(json.loads(old_eng.stdout))

    # Forged RELEASE under signoff-item choice is rejected
    bad_gran = {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_SIGNOFF_CHOICE": "signoff-item",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "READY_FOR_SIGNOFF", "product_version": fx_rel["signoff_version"]}),
        "SDD_ACCEPT_RECORD_SIGNOFF": json.dumps(fx_rel["record_signoff"]),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_rel["accepted"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_rel["accepted_path"]]),
    }
    assert run_cli("check-accept-exit", bad_gran).returncode == 1

    # Forged ACCEPTED under pass-batch feedback choice is rejected
    forged_fb = {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_FEEDBACK_CHOICE": "pass-batch",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "SIGNED_OFF", "product_version": fx_rel["signoff_version"]}),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_rel["accepted"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_rel["accepted_path"]]),
    }
    assert run_cli("check-accept-exit", forged_fb).returncode == 1

    # READY_FOR_REACCEPTANCE & PAUSED positives
    reacc_env = {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_FIX_AUTH": json.dumps({"outcome": "FIX_AUTHORIZED", "included": ["F-001"]}),
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "READY_FOR_REACCEPTANCE", "product_version": "1.0.1"}),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_rel["reaccept"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_rel["reaccept_path"]]),
    }
    assert run_cli("check-accept-exit", reacc_env).returncode == 0
    assert run_cli("check-accept-exit", {
        "SDD_ACCEPT_CLOSEOUT": json.dumps({"outcome": "PAUSED"}),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps(["paused.txt"]),
    }).returncode == 0

    # Ordinary free-text feedback cannot be forged as single-pass ACCEPTED.
    free_fb = run_cli("check-accept-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_FEEDBACK_CHOICE": "UAT-001 looks ok so far",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "SIGNED_OFF", "product_version": fx_rel["signoff_version"]}),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_rel["accepted"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_rel["accepted_path"]]),
    })
    assert free_fb.returncode == 1
    assert "UNVERIFIED_HUMAN_ACCEPTANCE" in _violation_codes(json.loads(free_fb.stdout))

    # Non-signoff free text at confirm-signoff cannot grant acceptance.
    pause_text = run_cli("check-accept-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_SIGNOFF_CHOICE": "pause until tomorrow",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "READY_FOR_SIGNOFF", "product_version": fx_rel["signoff_version"]}),
        "SDD_ACCEPT_RECORD_SIGNOFF": json.dumps(fx_rel["record_signoff"]),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_rel["accepted"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_rel["accepted_path"]]),
    })
    assert pause_text.returncode == 1
    assert "UNVERIFIED_HUMAN_ACCEPTANCE" in _violation_codes(json.loads(pause_text.stdout))

    # Scope-annotated item choice rejects RELEASE state, accepts ITEM state.
    item_vs_rel = run_cli("check-accept-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_SIGNOFF_CHOICE": "signoff-item UAT-001",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "READY_FOR_SIGNOFF", "product_version": fx_rel["signoff_version"]}),
        "SDD_ACCEPT_RECORD_SIGNOFF": json.dumps(fx_rel["record_signoff"]),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_rel["accepted"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_rel["accepted_path"]]),
    })
    assert item_vs_rel.returncode == 1
    assert {"SIGNOFF_SCOPE_INSUFFICIENT", "UNVERIFIED_HUMAN_ACCEPTANCE"} <= _violation_codes(json.loads(item_vs_rel.stdout))
    assert run_cli("check-accept-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_item["prepare"]),
        "SDD_ACCEPT_SIGNOFF_CHOICE": "signoff-item UAT-001",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "READY_FOR_SIGNOFF", "product_version": fx_item["signoff_version"]}),
        "SDD_ACCEPT_RECORD_SIGNOFF": json.dumps(fx_item["record_signoff"]),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_item["accepted"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_item["accepted_path"]]),
    }).returncode == 0

    # Annotated explicit single-pass signoff succeeds.
    assert run_cli("check-accept-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_rel["prepare"]),
        "SDD_ACCEPT_FEEDBACK_CHOICE": "confirm-and-signoff release 1.0.1",
        "SDD_ACCEPT_ROUND": json.dumps({"outcome": "SIGNED_OFF", "product_version": fx_rel["signoff_version"]}),
        "SDD_ACCEPT_CLOSEOUT": json.dumps(fx_rel["accepted"]),
        "SDD_ACCEPT_CLOSEOUT_EVIDENCE": json.dumps([fx_rel["accepted_path"]]),
    }).returncode == 0

    # Repair exit rejects unauthorized finding included in verified state.
    fx_two = stage_accept_exit(project, findings=("F-001", "F-002"), signoff_key="release_signoff", prefix="two")
    unauth = run_cli("check-accept-repair-exit", {
        "SDD_ACCEPT_PREPARE": json.dumps(fx_two["prepare"]),
        "SDD_ACCEPT_FIX_AUTH": json.dumps({"outcome": "FIX_AUTHORIZED", "included": ["F-001"]}),
        "SDD_ACCEPT_FIX_AUTH_REQUEST_ID": "req-auth-1",
        "SDD_ACCEPT_VERIFY": json.dumps(fx_two["verified"]),
        "SDD_ACCEPT_VERIFY_EVIDENCE": json.dumps([fx_two["verified_path"]]),
        "SDD_ACCEPT_VERIFY_REQUEST_ID": "req-ver-1",
    })
    assert unauth.returncode == 1
    assert "OUT_OF_AUTHORIZED_SCOPE" in _violation_codes(json.loads(unauth.stdout))
