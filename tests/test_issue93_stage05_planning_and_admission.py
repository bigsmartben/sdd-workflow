"""Deterministic Issue #93 Stage 05 planning, coverage, auth, research-truth, and QA-review tests.

Red-first P1 regressions covering every §1 defect from Issue #93 plus positive/control
cases. Built on the Issue #92 Clean Cutover naming (`sdd_workflow`, `sdd.*`, `sdd-implementer`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.workflows._exit_fixtures import make_tasks_json, stage_deliver_exit

REPO_ROOT = Path(__file__).resolve().parents[1]
RULES_VERSION = json.loads((REPO_ROOT / "contracts/domain-rules.json").read_text(encoding="utf-8"))["rules_version"]
SCRIPTS_PY = REPO_ROOT / "scripts" / "python"
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

import contract_check as cc  # noqa: E402
import data_contracts as dc  # noqa: E402


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _stage_valid_full_coverage_tasks(
    project: Path,
    *,
    contract_revision: str = "v1",
    tasks: list[dict[str, Any]] | None = None,
    verification_coverage: list[dict[str, Any]] | None = None,
    tasks_rel: str = "specs/001-wrong-char-retry/v1/tasks.json",
) -> str:
    fx = stage_deliver_exit(project)
    if not (project / ".sdd" / "governance.json").exists():
        from tests.governance import ratify

        ratify(project)
    default_tasks = [
        {
            "task_id": "T001",
            "task_type": "FEATURE",
            "description": "Display retry entry when wrong characters exist",
            "refs": ["US1", "FR-001", "proto:retry-entry", "UAT-002"],
            "depends": [],
            "done_when": "Retry entry appears iff wrong count > 0 and unit tests pass from standard entry",
        },
        {
            "task_id": "T002",
            "task_type": "FEATURE",
            "description": "Run retry session on missed characters preserving original score",
            "refs": ["US1", "FR-002", "SC-001", "proto:retry-list", "proto:score-keep", "UAT-001"],
            "depends": ["T001"],
            "done_when": "Retry uses only wrong chars, keeps original score, and integration/deliverable checks pass",
        },
    ]
    default_vc = [
        {
            "condition_id": "FR-001/UNIT",
            "source_id": "FR-001",
            "kind": "OBJECTIVE",
            "layer": "UNIT",
            "responsible_task": "T001",
            "depends": [],
            "done_when": "Retry entry visibility matches wrong count > 0",
        },
        {
            "condition_id": "FR-002/UNIT",
            "source_id": "FR-002",
            "kind": "OBJECTIVE",
            "layer": "UNIT",
            "responsible_task": "T002",
            "depends": [],
            "done_when": "Retry runs missed items without mutating score",
        },
        {
            "condition_id": "SC-001/INTEGRATION",
            "source_id": "SC-001",
            "kind": "OBJECTIVE",
            "layer": "INTEGRATION",
            "responsible_task": "T002",
            "depends": ["T001", "T002"],
            "done_when": "Given 3 wrong out of 10, retry shows only 3 and keeps 7/10",
        },
        {
            "condition_id": "UAT-001/PC1",
            "source_id": "UAT-001",
            "kind": "OBJECTIVE",
            "layer": "DELIVERABLE",
            "responsible_task": "T002",
            "depends": ["T001", "T002"],
            "done_when": "Actual build runs retry list with items 3,5,8 and score 7/10",
        },
        {
            "condition_id": "UAT-001/SUBJ1",
            "source_id": "UAT-001",
            "kind": "HUMAN",
            "layer": "HUMAN",
            "responsible_task": None,
            "depends": [],
            "done_when": "Retry entry is visually discoverable on the summary screen",
        },
        {
            "condition_id": "UAT-002/PC1",
            "source_id": "UAT-002",
            "kind": "OBJECTIVE",
            "layer": "UNIT",
            "responsible_task": "T001",
            "depends": [],
            "done_when": "No retry button is visible when all 10 answers are correct",
        },
    ]
    doc = make_tasks_json(
        tasks if tasks is not None else default_tasks,
        contract_id="wrong-char-retry",
        contract_revision=contract_revision,
        contract_path=fx["contract_path"],
        uat_path="specs/001-wrong-char-retry/v1/uat.json",
        prototype_path="specs/001-wrong-char-retry/v1/prototype.html",
        verification_coverage=verification_coverage if verification_coverage is not None else default_vc,
    )
    _write_json(project / tasks_rel, doc)
    return tasks_rel


def _stage_ev(project: Path, rel: str = ".evd-qa-task-review.txt", content: str = "QA reviewed") -> list[str]:
    p = project / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return [rel]


# ---------------------------------------------------------------------------
# P1-1: Missing planned coverage & contract version mismatch
# ---------------------------------------------------------------------------


def test_p1_1a_missing_authorized_fr_and_empty_verification_coverage_blocked(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        tasks=[
            {
                "task_id": "T001",
                "task_type": "FEATURE",
                "description": "Implement FR-001 only",
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "FR-001 passes unit tests",
            }
        ],
        verification_coverage=[],
    )
    ev = _stage_ev(tmp_path)
    snap = cc.stage05_review_snapshot(
        tmp_path,
        inputs={
            "tasks_path": tasks_rel,
            "contract_path": "specs/001-wrong-char-retry/v1/contract.json",
            "authorized_refs": ["FR-001", "FR-002"],
            "excluded_refs": [],
        },
    )
    res = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "strict": True,
            "tasks_path": tasks_rel,
            "contract_path": "specs/001-wrong-char-retry/v1/contract.json",
            "authorized_refs": ["FR-001", "FR-002"],
            "excluded_refs": [],
            "expected_review_snapshot": snap,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev,
        },
    )
    assert res["valid"] is False
    assert res["outcome"] != "VALID"
    codes = {v["code"] for v in res["violations"]}
    assert codes & {"MISSING_PLANNED_COVERAGE", "MISSING_VERIFICATION_COVERAGE"}


def test_p1_1b_contract_version_mismatch_blocked_even_on_qa_pass(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(tmp_path, contract_revision="v99")
    ev = _stage_ev(tmp_path)
    snap = cc.stage05_review_snapshot(
        tmp_path,
        inputs={
            "tasks_path": tasks_rel,
            "contract_path": "specs/001-wrong-char-retry/v1/contract.json",
            "authorized_refs": ["FR-001", "FR-002"],
            "excluded_refs": [],
        },
    )
    res = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "strict": True,
            "tasks_path": tasks_rel,
            "contract_path": "specs/001-wrong-char-retry/v1/contract.json",
            "authorized_refs": ["FR-001", "FR-002"],
            "excluded_refs": [],
            "expected_review_snapshot": snap,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev,
        },
    )
    assert res["valid"] is False
    codes = {v["code"] for v in res["violations"]}
    assert "CONTRACT_VERSION_MISMATCH" in codes


# ---------------------------------------------------------------------------
# P1-2: Invalid verification_coverage rows (dangling source / objective HUMAN)
# ---------------------------------------------------------------------------


def test_p1_2a_dangling_verification_source_id_blocked_in_assignment(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        verification_coverage=[
            {
                "condition_id": "BAD-SRC",
                "source_id": "FR-999",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": "T001",
                "depends": [],
                "done_when": "Nonexistent requirement check",
            }
        ],
    )
    res = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001", "FR-002"],
        excluded_refs=[],
    )
    assert res["valid"] is False
    assert res["outcome"] == "BLOCKED"
    assert res["assigned_tasks"] == []
    assert any(v["code"] == "INVALID_VERIFICATION_SOURCE" for v in res["violations"])


def test_p1_2b_objective_conditions_marked_as_human_blocked(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        verification_coverage=[
            {
                "condition_id": "FR-001/H",
                "source_id": "FR-001",
                "kind": "HUMAN",
                "layer": "HUMAN",
                "responsible_task": None,
                "depends": [],
                "done_when": "Ask human to check FR-001",
            },
            {
                "condition_id": "FR-002/H",
                "source_id": "FR-002",
                "kind": "HUMAN",
                "layer": "HUMAN",
                "responsible_task": None,
                "depends": [],
                "done_when": "Ask human to check FR-002",
            },
        ],
    )
    res = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001", "FR-002"],
        excluded_refs=[],
    )
    assert res["valid"] is False
    assert res["outcome"] == "BLOCKED"
    assert res["assigned_tasks"] == []
    assert any(v["code"] == "OBJECTIVE_MARKED_AS_HUMAN" for v in res["violations"])


def test_p1_2c_control_missing_responsible_task_blocked_and_valid_plan_passes(tmp_path: Path) -> None:
    bad_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        verification_coverage=[
            {
                "condition_id": "FR-001/UNIT",
                "source_id": "FR-001",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": "T999",
                "depends": [],
                "done_when": "Bad task ref",
            }
        ],
    )
    bad = cc.compute_task_assignment(
        tmp_path,
        tasks_path=bad_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001", "FR-002"],
    )
    assert bad["valid"] is False
    assert any(v["code"] == "DANGLING_REFERENCE" for v in bad["violations"])

    good_rel = _stage_valid_full_coverage_tasks(tmp_path, tasks_rel="specs/001-wrong-char-retry/v1/tasks-good.json")
    good = cc.compute_task_assignment(
        tmp_path,
        tasks_path=good_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001", "FR-002"],
    )
    assert good["valid"] is True
    assert good["outcome"] == "TASKS_ASSIGNED"
    assert good["assigned_tasks"] == ["T001", "T002"]


# ---------------------------------------------------------------------------
# P1-3: Partial authorization expanded by composite task or verification row
# ---------------------------------------------------------------------------


def test_p1_3a_partial_auth_composite_task_blocked(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        tasks=[
            {
                "task_id": "T001",
                "task_type": "FEATURE",
                "description": "Combined FR-001 and unauthorized FR-002 implementation",
                "refs": ["FR-001", "FR-002"],
                "depends": [],
                "done_when": "Both FR-001 and FR-002 implemented",
            }
        ],
        verification_coverage=[
            {
                "condition_id": "FR-001/UNIT",
                "source_id": "FR-001",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": "T001",
                "depends": [],
                "done_when": "FR-001 passes",
            }
        ],
    )
    res = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001"],
        excluded_refs=[],
    )
    assert res["assigned_tasks"] == []
    assert any(
        v["code"] in {"OUT_OF_AUTHORIZED_SCOPE", "UNAUTHORIZED_COMPOSITE_TASK"}
        for v in res["violations"]
    ) or res["outcome"] in {"NO_ASSIGNABLE_TASKS", "BLOCKED"}


def test_p1_3b_excluded_ref_in_verification_coverage_blocked(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        tasks=[
            {
                "task_id": "T001",
                "task_type": "FEATURE",
                "description": "Implement FR-001 only",
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "FR-001 passes",
            }
        ],
        verification_coverage=[
            {
                "condition_id": "FR-002/EXCL",
                "source_id": "FR-002",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": "T001",
                "depends": [],
                "done_when": "Sneak excluded FR-002 verification",
            }
        ],
    )
    res = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001"],
        excluded_refs=["FR-002"],
    )
    assert res["valid"] is False
    assert res["assigned_tasks"] == []
    codes = {v["code"] for v in res["violations"]}
    assert codes & {"EXCLUDED_VERIFICATION_SOURCE", "OUT_OF_AUTHORIZED_SCOPE"}


def test_p1_3c_control_context_refs_and_negative_guard_allowed(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        tasks=[
            {
                "task_id": "T001",
                "task_type": "FEATURE",
                "description": "Implement FR-001 retry entry honoring read-only context FR-002",
                "refs": ["FR-001"],
                "context_refs": ["FR-002"],
                "depends": [],
                "done_when": "FR-001 entry works without altering FR-002",
            }
        ],
        verification_coverage=[
            {
                "condition_id": "FR-001/UNIT",
                "source_id": "FR-001",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": "T001",
                "verification_kind": "POSITIVE",
                "depends": [],
                "done_when": "FR-001 retry entry shown when wrong > 0",
            },
            {
                "condition_id": "FR-001/NEG",
                "source_id": "FR-001",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": "T001",
                "verification_kind": "NEGATIVE_GUARD",
                "depends": [],
                "done_when": "Unauthorized user cannot trigger retry entry",
            },
        ],
    )
    res = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001"],
        excluded_refs=["FR-002"],
    )
    assert res["valid"] is True
    assert res["assigned_tasks"] == ["T001"]


# ---------------------------------------------------------------------------
# P1-4b: Control — execution-only update keeps planning digest unchanged
# ---------------------------------------------------------------------------


def test_p1_4b_execution_only_update_preserves_planning_digest() -> None:
    base_doc = make_tasks_json(
        [
            {
                "task_id": "T001",
                "task_type": "FEATURE",
                "description": "Implement retry entry",
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "passes",
            }
        ],
        revision=1,
    )
    exec_updated = make_tasks_json(
        [
            {
                "task_id": "T001",
                "task_type": "FEATURE",
                "description": "Implement retry entry",
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "passes",
                "status": "COMPLETED",
                "verified_evidence_refs": ["EVD-001"],
            }
        ],
        revision=2,
    )
    assert dc.compute_tasks_planning_digest(base_doc) == dc.compute_tasks_planning_digest(exec_updated)


# ---------------------------------------------------------------------------
# P1-5: Research prerequisite truth (persisted INFEASIBLE vs external FEASIBLE)
# ---------------------------------------------------------------------------


def test_p1_5b_persisted_infeasible_not_overridden_by_external_feasible(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        tasks=[
            {
                "task_id": "T001",
                "task_type": "RESEARCH",
                "mode": "TECH",
                "description": "Probe offline sync engine",
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "Feasibility evidence recorded",
                "status": "COMPLETED",
                "verified_evidence_refs": ["EVD-R1"],
                "research_conclusion": "INFEASIBLE",
            },
            {
                "task_id": "T002",
                "task_type": "FEATURE",
                "description": "Product integration depending on T001",
                "refs": ["FR-001"],
                "depends": ["T001"],
                "done_when": "Integrated with sync engine",
            },
            {
                "task_id": "T003",
                "task_type": "DEMO",
                "description": "Independent runnable Demo",
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "Demo runs with mock boundary",
            },
        ],
        verification_coverage=[
            {
                "condition_id": "FR-001/UNIT",
                "source_id": "FR-001",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": "T002",
                "depends": [],
                "done_when": "Integration checked after feasibility",
            }
        ],
    )
    res = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001", "FR-002"],
        research_conclusions={"T001": "FEASIBLE"},
    )
    assert "T002" not in res["assigned_tasks"]
    assert "T003" in res["assigned_tasks"]
    reasons = {item["task_id"]: item["reason"] for item in res["exclusion_reasons"]}
    assert "T002" in reasons
    assert "CONFLICT" in reasons["T002"] or "INFEASIBLE" in reasons["T002"]


def test_p1_5c_conditional_research_requires_every_required_condition(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(
        tmp_path,
        tasks=[
            {
                "task_id": "T001",
                "task_type": "RESEARCH",
                "mode": "TECH",
                "description": "Conditional probe",
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "Conditions checked",
                "status": "COMPLETED",
                "verified_evidence_refs": ["EVD-R1"],
                "research_conclusion": "CONDITIONALLY_FEASIBLE",
                "required_conditions": ["C1", "C2"],
                "verified_conditions": {"C1": True, "C2": False},
            },
            {
                "task_id": "T002",
                "task_type": "FEATURE",
                "description": "Dependent integration",
                "refs": ["FR-001"],
                "depends": ["T001"],
                "done_when": "Integrated",
            },
            {
                "task_id": "T003",
                "task_type": "DEMO",
                "description": "Independent Demo",
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "Demo runs",
            },
        ],
        verification_coverage=[
            {
                "condition_id": "FR-001/UNIT",
                "source_id": "FR-001",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": "T002",
                "depends": [],
                "done_when": "Integration checked after conditional feasibility",
            }
        ],
    )
    partial = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001", "FR-002"],
        verified_research_conditions={"T001": {"C1": True, "C2": False}},
    )
    assert "T002" not in partial["assigned_tasks"]
    assert "T003" in partial["assigned_tasks"]

    full = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001", "FR-002"],
        verified_research_conditions={"T001": {"C1": True, "C2": True}},
    )
    assert "T002" in full["assigned_tasks"]
    assert "T003" in full["assigned_tasks"]


# ---------------------------------------------------------------------------
# P1-7: QA severity vs outcome contradiction
# ---------------------------------------------------------------------------


def test_p1_7_qa_issues_found_with_high_missing_coverage_blocked(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(tmp_path)
    ev = _stage_ev(tmp_path)
    snap = cc.stage05_review_snapshot(
        tmp_path,
        inputs={
            "tasks_path": tasks_rel,
            "contract_path": "specs/001-wrong-char-retry/v1/contract.json",
            "authorized_refs": ["FR-001", "FR-002"],
        },
    )
    bad = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "strict": True,
            "tasks_path": tasks_rel,
            "contract_path": "specs/001-wrong-char-retry/v1/contract.json",
            "authorized_refs": ["FR-001", "FR-002"],
            "expected_review_snapshot": snap,
            "qa_review_result": {
                "outcome": "ISSUES_FOUND",
                "findings": [
                    {
                        "severity": "HIGH",
                        "condition_id": "FR-002",
                        "source_refs": ["FR-002"],
                        "summary": "Missing required coverage for FR-002",
                        "owner": "sdd-planner",
                    }
                ],
            },
            "qa_review_evidence": ev,
        },
    )
    assert bad["valid"] is False
    assert any(v["code"] == "QA_RESULT_CONTRADICTION" for v in bad["violations"])

    low_ok = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "tasks_path": tasks_rel,
            "contract_path": "specs/001-wrong-char-retry/v1/contract.json",
            "authorized_refs": ["FR-001", "FR-002"],
            "expected_review_snapshot": snap,
            "qa_review_result": {
                "outcome": "ISSUES_FOUND",
                "findings": [
                    {
                        "severity": "LOW",
                        "condition_id": "T001",
                        "source_refs": ["FR-001"],
                        "summary": "Minor wording improvement on task description",
                        "owner": "sdd-planner",
                    }
                ],
            },
            "qa_review_evidence": ev,
        },
    )
    assert low_ok["valid"] is True
    assert low_ok["outcome"] == "VALID"


# ---------------------------------------------------------------------------
# §4 Compositional Scenario: Mobile Offline Refund + Async Payment Callback
# ---------------------------------------------------------------------------


def _build_offline_refund_contract(
    project: Path,
    *,
    rel: str = "specs/010-offline-refund/v1/contract.json",
    uat_rel: str = "specs/010-offline-refund/v1/uat.json",
) -> tuple[str, str, list[str], list[str]]:
    import hashlib

    domains = [
        "DOM-MOBILE-OFFLINE",
        "DOM-AUTH-PRIVACY",
        "DOM-WORKFLOW-STATE",
        "DOM-PAYMENT",
        "DOM-EXTERNAL-INT",
    ]
    cat = json.loads((REPO_ROOT / "contracts" / "domain-rules.json").read_text(encoding="utf-8"))
    dom_map = {d["domain_id"]: d for d in cat["domains"]}
    req_rules: list[str] = []
    dom_assessments = []
    for did in domains:
        bindings = []
        for r in dom_map[did]["rules"]:
            if r["severity"] == "REQUIRED":
                req_rules.append(r["rule_id"])
                bindings.append(
                    {
                        "rule_id": r["rule_id"],
                        "severity": "REQUIRED",
                        "applicability": "APPLICABLE",
                        "basis": f"Covered for offline refund ({r['title']}).",
                        "target_refs": ["FR-001", "UAT-001"],
                    }
                )
        dom_assessments.append(
            {
                "domain_id": did,
                "rules_version": RULES_VERSION,
                "scope_refs": ["SCOPE-001"],
                "applicability": "APPLICABLE",
                "rationale": f"Offline refund requires {did}.",
                "evidence_basis": ["explicit_request"],
                "rule_bindings": bindings,
            }
        )
    req_xdom = [
        xr["rule_id"]
        for xr in cat["cross_domain_rules"]
        if xr["severity"] == "REQUIRED" and set(xr["domain_ids"]).issubset(set(domains))
    ]
    uat_doc = {
        "schema_version": "1.0",
        "artifact": "uat-expectation",
        "contract_id": "offline-refund",
        "contract_revision": "v1",
        "scenarios": [
            {
                "uat_id": "UAT-001",
                "title": "Offline refund reconnect and async payment callback",
                "role": "Merchant",
                "preconditions": ["Offline draft created"],
                "actions": ["Reconnect", "Receive payment callback"],
                "expected_results": ["Refund executes once or rejects if revoked"],
                "pass_criteria": [
                    "Revoked permission during offline blocks refund on reconnect",
                    "Duplicate payment callback never double-refunds",
                ],
                "requirement_refs": ["FR-001", "FR-002", "SC-001"],
                "prototype_refs": [],
            }
        ],
    }
    _write_json(project / uat_rel, uat_doc)
    uat_digest = "sha256:" + hashlib.sha256((project / uat_rel).read_bytes()).hexdigest()
    contract_doc = {
        "schema_version": "2.0",
        "artifact": "requirement-contract",
        "contract_id": "offline-refund",
        "title": "Mobile Offline Refund with Async Payment Callback",
        "revision": "v1",
        "lifecycle_state": "APPROVED",
        "mode": "CREATE",
        "domain_rules_version": RULES_VERSION,
        "requirement_types": ["FEATURE"],
        "summary": {
            "background": "Merchants initiate refunds while mobile is offline.",
            "goal": "Stage refunds offline, re-verify permissions on reconnect, and handle async payment callbacks idempotently.",
            "current_problem": "Offline retries risk revoked execution or duplicate refunds.",
            "scope_included": ["Offline refund staging", "Reconnect auth check", "Async payment callback"],
            "scope_excluded": [],
            "constraints": ["Decimal precision preserved"],
            "expected_outcome": "Exact-once ledger refund honoring live permissions.",
            "open_items": [],
            "version_basis": "v1",
        },
        "scope_items": [
            {
                "scope_id": "SCOPE-001",
                "summary": "Mobile offline refund and payment callback",
                "status": "INCLUDED",
                "source": "user_goal",
                "domain_ids": domains,
            }
        ],
        "delivery_obligations": [
            {
                "obligation_id": "OBL-001",
                "kind": "FEATURE",
                "summary": "Deliver offline refund flow with reconnect auth and callback idempotency",
                "preconditions": [],
                "acceptance_criteria": ["Revoked permission denied", "Duplicate callback idempotent"],
                "verification_layers": ["UNIT", "INTEGRATION", "DELIVERABLE"],
                "scope_refs": ["SCOPE-001"],
                "domain_ids": domains,
                "target_refs": ["US1", "FR-001", "FR-002", "SC-001", "UAT-001"],
                "status": "UNCONDITIONAL",
            }
        ],
        "domain_assessments": dom_assessments,
        "cross_domain_conditions": [
            {
                "condition_id": xr_id,
                "domain_ids": list(next(x["domain_ids"] for x in cat["cross_domain_rules"] if x["rule_id"] == xr_id)),
                "summary": next(x["title"] for x in cat["cross_domain_rules"] if x["rule_id"] == xr_id),
                "required_checks": [xr_id],
            }
            for xr_id in req_xdom
        ],
        "open_decisions": [],
        "prototype": {"applicability": "NOT_APPLICABLE", "reason": "API/state-machine integration focus"},
        "uat": {"applicability": "REQUIRED", "path": uat_rel},
        "stories": [
            {
                "story_id": "US1",
                "title": "Offline refund",
                "priority": "P1",
                "narrative": "As a merchant I stage a refund offline and settle on reconnect.",
                "why_priority": "Core money safety",
                "independent_test": "Verify UAT-001",
                "user_visible": True,
                "acceptance_scenarios": [{"given": "offline", "when": "reconnect", "then": "auth and idempotency enforced"}],
            }
        ],
        "requirements": [
            {"req_id": "FR-001", "statement": "Stage refund offline and recheck permission on reconnect.", "story_refs": ["US1"], "domain_ids": ["DOM-MOBILE-OFFLINE", "DOM-AUTH-PRIVACY", "DOM-WORKFLOW-STATE"]},
            {"req_id": "FR-002", "statement": "Process async payment callbacks with decimal accuracy and idempotency.", "story_refs": ["US1"], "domain_ids": ["DOM-PAYMENT", "DOM-EXTERNAL-INT", "DOM-WORKFLOW-STATE"]},
        ],
        "success_criteria": [
            {"sc_id": "SC-001", "statement": "Zero revoked or duplicate refunds across reconnect/callback retries.", "requirement_refs": ["FR-001", "FR-002"]},
        ],
        "entities": [],
        "edge_cases": [],
        "assumptions": [],
        "clarifications": [],
        "retired_ids": [],
        "content_digests": {uat_rel: uat_digest},
    }
    _write_json(project / rel, contract_doc)
    return rel, uat_rel, req_rules, req_xdom


def test_compositional_offline_refund_blocks_missing_xdom001_or_xdom002(tmp_path: Path) -> None:
    c_rel, u_rel, req_rules, req_xdom = _build_offline_refund_contract(tmp_path)
    assert "XDOM-001" in req_xdom
    assert "XDOM-002" in req_xdom
    ev = _stage_ev(tmp_path, ".evd-offline-qa.txt", "verified offline refund")

    def _run_case(omit_rule: str | None) -> dict[str, Any]:
        active_xdom = [r for r in req_xdom if r != omit_rule]
        all_rules = list(req_rules) + active_xdom
        tasks_rel = f"specs/010-offline-refund/v1/tasks-{omit_rule or 'full'}.json"
        doc = make_tasks_json(
            [
                {
                    "task_id": "T001",
                    "task_type": "FEATURE",
                    "description": "Stage offline refund and re-check live auth on reconnect",
                    "refs": ["US1", "FR-001"],
                    "domain_ids": ["DOM-MOBILE-OFFLINE", "DOM-AUTH-PRIVACY", "DOM-WORKFLOW-STATE"],
                    "rule_ids": [r for r in all_rules if r.startswith(("DOM-MOBILE", "DOM-AUTH", "DOM-WORKFLOW", "XDOM-002", "XDOM-003"))],
                    "depends": [],
                    "done_when": "Offline staging and reconnect permission check pass",
                },
                {
                    "task_id": "T002",
                    "task_type": "FEATURE",
                    "description": "Handle async payment callback with exact ledger arithmetic",
                    "refs": ["US1", "FR-002", "SC-001", "UAT-001"],
                    "domain_ids": ["DOM-PAYMENT", "DOM-EXTERNAL-INT", "DOM-WORKFLOW-STATE"],
                    "rule_ids": [r for r in all_rules if r.startswith(("DOM-PAYMENT", "DOM-EXTERNAL", "XDOM-001", "XDOM-006"))],
                    "depends": ["T001"],
                    "done_when": "Callback reconciliation passes",
                },
            ],
            contract_id="offline-refund",
            contract_revision="v1",
            contract_path=c_rel,
            uat_path=u_rel,
            prototype_path=None,
            verification_coverage=[
                {
                    "condition_id": "FR-001/U",
                    "source_id": "FR-001",
                    "kind": "OBJECTIVE",
                    "layer": "UNIT",
                    "responsible_task": "T001",
                    "depends": [],
                    "done_when": "Unit rules verified",
                },
                {
                    "condition_id": "FR-002/I",
                    "source_id": "FR-002",
                    "kind": "OBJECTIVE",
                    "layer": "INTEGRATION",
                    "responsible_task": "T002",
                    "participating_tasks": ["T001", "T002"],
                    "depends": ["T001", "T002"],
                    "done_when": "End-to-end callback & ledger consistency verified",
                },
                {
                    "condition_id": "UAT-001/D",
                    "source_id": "UAT-001",
                    "kind": "OBJECTIVE",
                    "layer": "DELIVERABLE",
                    "responsible_task": "T002",
                    "depends": ["T001", "T002"],
                    "done_when": "Actual build verifies UAT-001",
                },
            ],
        )
        _write_json(tmp_path / tasks_rel, doc)
        snap = cc.stage05_review_snapshot(
            tmp_path,
            inputs={"tasks_path": tasks_rel, "contract_path": c_rel, "authorized_refs": ["FR-001", "FR-002"]},
        )
        return cc.validate_stage05_review(
            tmp_path,
            inputs={
                "strict": True,
                "tasks_path": tasks_rel,
                "contract_path": c_rel,
                "authorized_refs": ["FR-001", "FR-002"],
                "expected_review_snapshot": snap,
                "qa_review_result": {"outcome": "PASS"},
                "qa_review_evidence": ev,
            },
        )

    full = _run_case(None)
    assert full["valid"] is True and full["outcome"] == "VALID"
    assert full["coverage_summary"]["cross_domain"]["status"] == "PASS"

    miss_x2 = _run_case("XDOM-002")
    assert miss_x2["valid"] is False
    assert any(v["code"] == "MISSING_CROSS_DOMAIN_RULE_PLAN" and "XDOM-002" in v["message"] for v in miss_x2["violations"])

    miss_x1 = _run_case("XDOM-001")
    assert miss_x1["valid"] is False
    assert any(v["code"] == "MISSING_CROSS_DOMAIN_RULE_PLAN" and "XDOM-001" in v["message"] for v in miss_x1["violations"])


# ---------------------------------------------------------------------------
# P1: Bugfix boundary, zero-task pure-doc/governance, satisfied_by_evidence, legacy read-only
# ---------------------------------------------------------------------------


def test_bugfix_work_kind_rejects_feature_and_refactor_smuggling(tmp_path: Path) -> None:
    tasks_rel = "bugs/BUG-042/tasks.json"
    _write_json(
        tmp_path / tasks_rel,
        make_tasks_json(
            [
                {"task_id": "T001", "task_type": "BUGFIX", "description": "Fix F-001", "refs": ["F-001"], "done_when": "before/after regression"},
                {"task_id": "T002", "task_type": "FEATURE", "description": "Unapproved new rule", "refs": ["F-001"], "done_when": "new feature"},
                {"task_id": "T003", "task_type": "REFACTOR", "description": "Unapproved refactor", "refs": ["F-001"], "done_when": "refactored"},
            ],
            kind="bug",
            bug_id="BUG-042",
        ),
    )
    res = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="BUG_FIX",
        authorized_refs=["F-001"],
    )
    assert res["assigned_tasks"] == ["T001"]
    reasons = {r["task_id"]: r["reason"] for r in res["exclusion_reasons"]}
    assert reasons["T002"] == "DISALLOWED_TYPE_FOR_BUG_FIX"
    assert reasons["T003"] == "DISALLOWED_TYPE_FOR_BUG_FIX"


def test_zero_tasks_pure_doc_and_satisfied_by_evidence_reuse(tmp_path: Path) -> None:
    zero_rel = "specs/020-pure-doc/v1/tasks.json"
    zero_doc = make_tasks_json([], kind="feature", contract_id="pure-doc", contract_revision="v1")
    zero_doc["zero_tasks_reason"] = {"category": "PURE_DOCUMENTATION", "reason": "Documentation-only update."}
    _write_json(tmp_path / zero_rel, zero_doc)
    z_res = cc.compute_task_assignment(
        tmp_path, tasks_path=zero_rel, work_kind="DELIVER", authorized_refs=["ALL"]
    )
    assert z_res["valid"] is True
    assert z_res["outcome"] == "ALREADY_SATISFIED"
    assert z_res["zero_tasks_verified"] is True

    # Empty tasks WITHOUT zero_tasks_reason stays rejected
    bad_rel = "specs/020-pure-doc/v1/tasks-bad.json"
    _write_json(tmp_path / bad_rel, make_tasks_json([], kind="feature", contract_id="pure-doc"))
    b_res = cc.compute_task_assignment(tmp_path, tasks_path=bad_rel, authorized_refs=["ALL"])
    assert b_res["valid"] is False
    assert any(v["code"] == "EMPTY_TASKS_FILE" for v in b_res["violations"])

    # Stale/missing satisfied_by_evidence rejected
    fx = stage_deliver_exit(tmp_path)
    stale_rel = "specs/001-wrong-char-retry/v1/tasks-stale-evd.json"
    stale_doc = make_tasks_json(
        [{"task_id": "T001", "task_type": "FEATURE", "description": "FR-001", "refs": ["US1", "FR-001", "SC-001", "proto:retry-entry", "proto:retry-list", "proto:score-keep", "UAT-001", "UAT-002"], "done_when": "ok"}],
        contract_path=fx["contract_path"],
        verification_coverage=[
            {"condition_id": "FR-001/U", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
            {"condition_id": "SC-001/I", "source_id": "SC-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T001", "depends": ["T001"], "done_when": "ok"},
            {"condition_id": "UAT-001/D", "source_id": "UAT-001", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T001", "depends": ["T001"], "done_when": "ok"},
            {"condition_id": "UAT-002/U", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
        ],
    )
    stale_doc["satisfied_by_evidence"] = [
        {"source_id": "FR-002", "evidence_refs": ["missing/evidence.json"], "contract_revision": "v1", "basis": "claimed reused"}
    ]
    _write_json(tmp_path / stale_rel, stale_doc)
    s_res = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "strict": True,
            "tasks_path": stale_rel,
            "contract_path": fx["contract_path"],
            "authorized_refs": ["FR-001", "FR-002"],
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": _stage_ev(tmp_path),
        },
    )
    assert s_res["valid"] is False
    assert any(v["code"] == "STALE_SATISFIED_EVIDENCE" for v in s_res["violations"])


def test_p2_legacy_pre91_contract_stays_unverified_legacy_and_checks_structure(tmp_path: Path) -> None:
    tasks_rel = _stage_valid_full_coverage_tasks(tmp_path)
    ev = _stage_ev(tmp_path)
    snap = cc.stage05_review_snapshot(
        tmp_path,
        inputs={"tasks_path": tasks_rel, "contract_path": "specs/001-wrong-char-retry/v1/contract.json", "authorized_refs": ["FR-001", "FR-002"]},
    )
    res = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "strict": True,
            "tasks_path": tasks_rel,
            "contract_path": "specs/001-wrong-char-retry/v1/contract.json",
            "authorized_refs": ["FR-001", "FR-002"],
            "expected_review_snapshot": snap,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev,
        },
    )
    assert res["valid"] is True
    assert res["coverage_summary"]["domain_coverage_status"] == "UNVERIFIED_LEGACY"


# ---------------------------------------------------------------------------
# P2: All 12 vertical domains — hit, exclusion, and missing required rule
# ---------------------------------------------------------------------------


_ALL_12_DOMAINS = [
    d["domain_id"]
    for d in json.loads((REPO_ROOT / "contracts" / "domain-rules.json").read_text(encoding="utf-8"))["domains"]
]


@pytest.mark.parametrize("domain_id", _ALL_12_DOMAINS)
def test_p2_each_vertical_domain_hit_and_missing_rule_counterexample(tmp_path: Path, domain_id: str) -> None:
    cat = json.loads((REPO_ROOT / "contracts" / "domain-rules.json").read_text(encoding="utf-8"))
    dom_def = next(d for d in cat["domains"] if d["domain_id"] == domain_id)
    req_rules = [r["rule_id"] for r in dom_def["rules"] if r["severity"] == "REQUIRED"]
    assert req_rules

    ev = _stage_ev(tmp_path, ".evd-dom.txt", f"verified {domain_id}")
    fx = stage_deliver_exit(tmp_path)
    # Copy contract and inject domain_assessments for this single domain
    c_doc = json.loads((tmp_path / fx["contract_path"]).read_text(encoding="utf-8"))
    c_doc["domain_rules_version"] = RULES_VERSION
    c_doc["domain_assessments"] = [
        {
            "domain_id": domain_id,
            "rules_version": RULES_VERSION,
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": f"Test hit for {domain_id}",
            "evidence_basis": ["explicit_request"],
            "rule_bindings": [
                {
                    "rule_id": rid,
                    "severity": "REQUIRED",
                    "applicability": "APPLICABLE",
                    "basis": f"Mapped {rid}",
                    "target_refs": ["FR-001", "UAT-001"],
                }
                for rid in req_rules
            ],
        }
    ]
    c_rel = f"specs/dom-{domain_id.lower()}/contract.json"
    _write_json(tmp_path / c_rel, c_doc)

    def _run(rule_ids: list[str]) -> dict[str, Any]:
        t_rel = f"specs/dom-{domain_id.lower()}/tasks-{len(rule_ids)}.json"
        doc = make_tasks_json(
            [
                {
                    "task_id": "T001",
                    "task_type": "FEATURE",
                    "description": f"Deliver {domain_id} requirements",
                    "refs": ["US1", "FR-001", "FR-002", "SC-001", "proto:retry-entry", "proto:retry-list", "proto:score-keep", "UAT-001", "UAT-002"],
                    "domain_ids": [domain_id],
                    "rule_ids": rule_ids,
                    "depends": [],
                    "done_when": "domain rules pass",
                }
            ],
            contract_id="wrong-char-retry",
            contract_revision="v1",
            contract_path=c_rel,
            uat_path="specs/001-wrong-char-retry/v1/uat.json",
            prototype_path="specs/001-wrong-char-retry/v1/prototype.html",
            verification_coverage=[
                {"condition_id": "FR-001/U", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
                {"condition_id": "SC-001/I", "source_id": "SC-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T001", "depends": ["T001"], "done_when": "ok"},
                {"condition_id": "UAT-001/D", "source_id": "UAT-001", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T001", "depends": ["T001"], "done_when": "ok"},
                {"condition_id": "UAT-002/U", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
            ],
        )
        _write_json(tmp_path / t_rel, doc)
        snap = cc.stage05_review_snapshot(
            tmp_path,
            inputs={"tasks_path": t_rel, "contract_path": c_rel, "authorized_refs": ["FR-001", "FR-002"]},
        )
        return cc.validate_stage05_review(
            tmp_path,
            inputs={
                "strict": True,
                "tasks_path": t_rel,
                "contract_path": c_rel,
                "authorized_refs": ["FR-001", "FR-002"],
                "expected_review_snapshot": snap,
                "qa_review_result": {"outcome": "PASS"},
                "qa_review_evidence": ev,
            },
        )

    hit = _run(req_rules)
    assert hit["valid"] is True
    assert hit["coverage_summary"]["domains"][domain_id]["status"] == "PASS"

    miss = _run(req_rules[:-1])
    assert miss["valid"] is False
    assert any(v["code"] == "MISSING_DOMAIN_RULE_PLAN" and req_rules[-1] in v["message"] for v in miss["violations"])


# ---------------------------------------------------------------------------
# PR #95 Codex Review P1 Regressions
# ---------------------------------------------------------------------------


def test_codex_p1_missing_governing_source_after_snapshot_blocked(tmp_path: Path) -> None:
    """Deleting a bound contract, uat.json, or DEC authorization file after snapshot must fail closed."""
    contract_rel = "specs/001-wrong-char-retry/v1/contract.json"
    uat_rel = "specs/001-wrong-char-retry/v1/uat.json"
    auth_rel = "decisions/DEC-002-delivery.json"

    def _prepare(sub: str) -> tuple[Path, str, dict[str, Any], list[str]]:
        root = tmp_path / sub
        root.mkdir(parents=True, exist_ok=True)
        tasks_rel = _stage_valid_full_coverage_tasks(root)
        ev = _stage_ev(root, ".evd-codex-src.txt", "QA reviewed")
        snap = cc.stage05_review_snapshot(
            root,
            inputs={
                "tasks_path": tasks_rel,
                "contract_path": contract_rel,
                "uat_path": uat_rel,
                "authorization_ref": auth_rel,
                "authorized_refs": ["FR-001", "FR-002"],
                "excluded_refs": [],
            },
        )
        return root, tasks_rel, snap, ev

    # Subcase A: delete both contract.json and uat.json after snapshotting
    root_a, tasks_a, snap_a, ev_a = _prepare("del_contract_and_uat")
    (root_a / contract_rel).unlink()
    (root_a / uat_rel).unlink()
    rev_a = cc.validate_stage05_review(
        root_a,
        inputs={
            "strict": True,
            "tasks_path": tasks_a,
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "authorization_ref": auth_rel,
            "authorized_refs": ["FR-001", "FR-002"],
            "excluded_refs": [],
            "expected_review_snapshot": snap_a,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev_a,
        },
    )
    assert rev_a["valid"] is False
    assert rev_a["outcome"] == "BLOCKED"
    assert any(v["code"] == "MISSING_GOVERNING_SOURCE" for v in rev_a["violations"])
    asg_a = cc.compute_task_assignment(
        root_a,
        tasks_path=tasks_a,
        work_kind="DELIVER",
        contract_path=contract_rel,
        uat_path=uat_rel,
        authorization_ref=auth_rel,
        authorized_refs=["FR-001", "FR-002"],
        excluded_refs=[],
        expected_review_snapshot=snap_a,
        qa_review_result={"outcome": "PASS"},
        qa_review_evidence=ev_a,
        require_qa_review=True,
        require_coverage_check=True,
    )
    assert asg_a["valid"] is False
    assert asg_a["outcome"] == "BLOCKED"
    assert asg_a["assigned_tasks"] == []
    assert any(v["code"] == "MISSING_GOVERNING_SOURCE" for v in asg_a["violations"])

    # Subcase B: delete only uat.json after snapshotting
    root_b, tasks_b, snap_b, ev_b = _prepare("del_uat_only")
    (root_b / uat_rel).unlink()
    rev_b = cc.validate_stage05_review(
        root_b,
        inputs={
            "strict": True,
            "tasks_path": tasks_b,
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "authorization_ref": auth_rel,
            "authorized_refs": ["FR-001", "FR-002"],
            "excluded_refs": [],
            "expected_review_snapshot": snap_b,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev_b,
        },
    )
    assert rev_b["valid"] is False
    assert rev_b["outcome"] == "BLOCKED"
    assert any(v["code"] == "MISSING_GOVERNING_SOURCE" for v in rev_b["violations"])
    asg_b = cc.compute_task_assignment(
        root_b,
        tasks_path=tasks_b,
        work_kind="DELIVER",
        contract_path=contract_rel,
        uat_path=uat_rel,
        authorization_ref=auth_rel,
        authorized_refs=["FR-001", "FR-002"],
        excluded_refs=[],
        expected_review_snapshot=snap_b,
        qa_review_result={"outcome": "PASS"},
        qa_review_evidence=ev_b,
        require_qa_review=True,
        require_coverage_check=True,
    )
    assert asg_b["valid"] is False
    assert asg_b["outcome"] == "BLOCKED"
    assert asg_b["assigned_tasks"] == []
    assert any(v["code"] == "MISSING_GOVERNING_SOURCE" for v in asg_b["violations"])

    # Subcase C: delete only bound DEC-002-delivery.json authorization file after snapshotting
    root_c, tasks_c, snap_c, ev_c = _prepare("del_auth_only")
    (root_c / auth_rel).unlink()
    rev_c = cc.validate_stage05_review(
        root_c,
        inputs={
            "strict": True,
            "tasks_path": tasks_c,
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "authorization_ref": auth_rel,
            "authorized_refs": ["FR-001", "FR-002"],
            "excluded_refs": [],
            "expected_review_snapshot": snap_c,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev_c,
        },
    )
    assert rev_c["valid"] is False
    assert rev_c["outcome"] == "BLOCKED"
    assert any(v["code"] == "MISSING_AUTHORIZATION_RECORD" for v in rev_c["violations"])
    asg_c = cc.compute_task_assignment(
        root_c,
        tasks_path=tasks_c,
        work_kind="DELIVER",
        contract_path=contract_rel,
        uat_path=uat_rel,
        authorization_ref=auth_rel,
        authorized_refs=["FR-001", "FR-002"],
        excluded_refs=[],
        expected_review_snapshot=snap_c,
        qa_review_result={"outcome": "PASS"},
        qa_review_evidence=ev_c,
        require_qa_review=True,
        require_coverage_check=True,
    )
    assert asg_c["valid"] is False
    assert asg_c["outcome"] == "BLOCKED"
    assert asg_c["assigned_tasks"] == []
    assert any(v["code"] == "MISSING_AUTHORIZATION_RECORD" for v in asg_c["violations"])


_ENVIRONMENT = {"os": "linux", "runtime": "python", "deployment_target": "local",
                "data_profile": "sample", "contains_sensitive_data": False}


def _write_satisfied(project, path, contract_path, refs):
    # An empty marker cannot establish condition or layer coverage.
    layers = ["UNIT", "INTEGRATION", "DELIVERABLE"]
    _write_json(project / "cases.json", {"cases": [{"test_id": layer, "status": "PASSED"} for layer in layers]})
    (project / "test_asset.py").write_text("# sample asset")
    spec = {"cases": [{"test_id": layer, "layer": layer, "asset_path": "test_asset.py",
                       "inputs": [contract_path], "condition_refs": refs} for layer in layers],
            "format": "test-json", "report_path": "cases.json", "entrypoint": "project-test",
            "product_version": "build-1", "environment": _ENVIRONMENT, "contract_path": contract_path}
    tools = cc.evidence_tools()
    spec["execution_inputs"] = tools._union(tools.prepare(tools.ProjectInputs(project), spec)[0])
    _write_json(project / path, tools.collect(cc, tools.ProjectInputs(project), spec, "EVD-401", {}))


def test_codex_p1_zero_task_exemptions_validated_against_authorized_source(tmp_path: Path) -> None:
    """Engineering contracts cannot evade reverse coverage via self-declared zero_tasks_reason exemptions."""
    fx = stage_deliver_exit(tmp_path)
    ev = _stage_ev(tmp_path, ".evd-codex-zero.txt", "QA reviewed")
    ev_satisfied = "specs/001-wrong-char-retry/v1/EVD-SAT-ALL.json"
    _write_satisfied(tmp_path, ev_satisfied, fx["contract_path"], [
        "FR-001", "FR-002", "SC-001", "proto:retry-entry", "proto:retry-list", "proto:score-keep", "UAT-001", "UAT-002",
    ])

    for cat in ("PURE_DOCUMENTATION", "PURE_GOVERNANCE", "NON_ENGINEERING_RESEARCH"):
        tasks_rel = f"specs/001-wrong-char-retry/v1/tasks-zero-{cat.lower()}.json"
        doc = make_tasks_json(
            [],
            contract_id="wrong-char-retry",
            contract_revision="v1",
            contract_path=fx["contract_path"],
            uat_path="specs/001-wrong-char-retry/v1/uat.json",
            prototype_path="specs/001-wrong-char-retry/v1/prototype.html",
            verification_coverage=[],
        )
        doc["zero_tasks_reason"] = {"category": cat, "reason": "claimed exempt"}
        _write_json(tmp_path / tasks_rel, doc)
        snap = cc.stage05_review_snapshot(
            tmp_path,
            inputs={
                "tasks_path": tasks_rel,
                "contract_path": fx["contract_path"],
                "authorized_refs": ["FR-001", "FR-002"],
                "excluded_refs": [],
            },
        )
        rev = cc.validate_stage05_review(
            tmp_path,
            inputs={
                "strict": True,
                "tasks_path": tasks_rel,
                "contract_path": fx["contract_path"],
                "authorized_refs": ["FR-001", "FR-002"],
                "excluded_refs": [],
                "expected_review_snapshot": snap,
                "qa_review_result": {"outcome": "PASS"},
                "qa_review_evidence": ev,
            },
        )
        assert rev["valid"] is False, f"{cat} must be rejected by validate_stage05_review"
        assert any(v["code"] == "INVALID_ZERO_TASKS_EXEMPTION" for v in rev["violations"])

        asg_full = cc.compute_task_assignment(
            tmp_path,
            tasks_path=tasks_rel,
            work_kind="DELIVER",
            contract_path=fx["contract_path"],
            authorized_refs=["FR-001", "FR-002"],
            excluded_refs=[],
            expected_review_snapshot=snap,
            qa_review_result={"outcome": "PASS"},
            qa_review_evidence=ev,
            require_qa_review=True,
            require_coverage_check=True,
        )
        assert asg_full["valid"] is False and asg_full["outcome"] == "BLOCKED"
        assert any(v["code"] == "INVALID_ZERO_TASKS_EXEMPTION" for v in asg_full["violations"])

        asg_direct = cc.compute_task_assignment(
            tmp_path,
            tasks_path=tasks_rel,
            work_kind="DELIVER",
            authorized_refs=["FR-001", "FR-002"],
        )
        assert asg_direct["valid"] is False and asg_direct["outcome"] == "BLOCKED"
        assert any(v["code"] == "INVALID_ZERO_TASKS_EXEMPTION" for v in asg_direct["violations"])

    # ALREADY_SATISFIED_BY_EVIDENCE missing coverage for SC/proto/UAT must fail
    partial_rel = "specs/001-wrong-char-retry/v1/tasks-zero-sat-partial.json"
    partial_doc = make_tasks_json(
        [],
        contract_id="wrong-char-retry",
        contract_revision="v1",
        contract_path=fx["contract_path"],
        uat_path="specs/001-wrong-char-retry/v1/uat.json",
        prototype_path="specs/001-wrong-char-retry/v1/prototype.html",
        verification_coverage=[],
    )
    partial_doc["zero_tasks_reason"] = {"category": "ALREADY_SATISFIED_BY_EVIDENCE", "reason": "partial reuse"}
    partial_doc["satisfied_by_evidence"] = [
        {"source_id": sid, "evidence_refs": [ev_satisfied], "product_version": "build-1", "environment": _ENVIRONMENT, "contract_revision": "v1", "basis": "reused"}
        for sid in ("FR-001", "FR-002")
    ]
    _write_json(tmp_path / partial_rel, partial_doc)
    partial_snap = cc.stage05_review_snapshot(
        tmp_path,
        inputs={"tasks_path": partial_rel, "contract_path": fx["contract_path"], "authorized_refs": ["FR-001", "FR-002"]},
    )
    partial_rev = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "strict": True,
            "tasks_path": partial_rel,
            "contract_path": fx["contract_path"],
            "authorized_refs": ["FR-001", "FR-002"],
            "expected_review_snapshot": partial_snap,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev,
        },
    )
    assert partial_rev["valid"] is False
    assert any(v["code"] == "MISSING_PLANNED_COVERAGE" for v in partial_rev["violations"])
    partial_asg = cc.compute_task_assignment(
        tmp_path,
        tasks_path=partial_rel,
        work_kind="DELIVER",
        authorized_refs=["FR-001", "FR-002"],
    )
    assert partial_asg["valid"] is False and partial_asg["outcome"] == "BLOCKED"
    assert any(v["code"] == "MISSING_PLANNED_COVERAGE" for v in partial_asg["violations"])

    # ALREADY_SATISFIED_BY_EVIDENCE omitting required DELIVERABLE layer must fail
    no_deliv_rel = "specs/001-wrong-char-retry/v1/tasks-zero-sat-no-deliv.json"
    no_deliv_doc = make_tasks_json(
        [],
        contract_id="wrong-char-retry",
        contract_revision="v1",
        contract_path=fx["contract_path"],
        uat_path="specs/001-wrong-char-retry/v1/uat.json",
        prototype_path="specs/001-wrong-char-retry/v1/prototype.html",
        verification_coverage=[],
    )
    no_deliv_doc["zero_tasks_reason"] = {"category": "ALREADY_SATISFIED_BY_EVIDENCE", "reason": "missing deliverable layer"}
    no_deliv_doc["satisfied_by_evidence"] = [
        {
            "source_id": sid,
            "evidence_refs": [ev_satisfied], "product_version": "build-1", "environment": _ENVIRONMENT,
            "contract_revision": "v1",
            "verification_layers": ["UNIT", "INTEGRATION"],
            "basis": "reused",
        }
        for sid in (
            "FR-001",
            "FR-002",
            "SC-001",
            "proto:retry-entry",
            "proto:retry-list",
            "proto:score-keep",
            "UAT-001",
            "UAT-002",
        )
    ]
    _write_json(tmp_path / no_deliv_rel, no_deliv_doc)
    no_deliv_snap = cc.stage05_review_snapshot(
        tmp_path,
        inputs={"tasks_path": no_deliv_rel, "contract_path": fx["contract_path"], "authorized_refs": ["FR-001", "FR-002"]},
    )
    no_deliv_rev = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "strict": True,
            "tasks_path": no_deliv_rel,
            "contract_path": fx["contract_path"],
            "authorized_refs": ["FR-001", "FR-002"],
            "expected_review_snapshot": no_deliv_snap,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev,
        },
    )
    assert no_deliv_rev["valid"] is False
    assert any(v["code"] == "MISSING_VERIFICATION_LAYER" and "DELIVERABLE" in v["message"] for v in no_deliv_rev["violations"])

    # ALREADY_SATISFIED_BY_EVIDENCE with full live v1-matched evidence & layers for every authorized obligation passes
    full_rel = "specs/001-wrong-char-retry/v1/tasks-zero-sat-full.json"
    full_doc = make_tasks_json(
        [],
        contract_id="wrong-char-retry",
        contract_revision="v1",
        contract_path=fx["contract_path"],
        uat_path="specs/001-wrong-char-retry/v1/uat.json",
        prototype_path="specs/001-wrong-char-retry/v1/prototype.html",
        verification_coverage=[],
    )
    full_doc["zero_tasks_reason"] = {"category": "ALREADY_SATISFIED_BY_EVIDENCE", "reason": "all obligations satisfied"}
    full_doc["satisfied_by_evidence"] = [
        {
            "source_id": sid,
            "evidence_refs": [ev_satisfied], "product_version": "build-1", "environment": _ENVIRONMENT,
            "contract_revision": "v1",
            "verification_layers": ["UNIT", "INTEGRATION", "DELIVERABLE"],
            "basis": "reused",
        }
        for sid in (
            "FR-001",
            "FR-002",
            "SC-001",
            "proto:retry-entry",
            "proto:retry-list",
            "proto:score-keep",
            "UAT-001",
            "UAT-002",
        )
    ]
    _write_json(tmp_path / full_rel, full_doc)
    full_snap = cc.stage05_review_snapshot(
        tmp_path,
        inputs={"tasks_path": full_rel, "contract_path": fx["contract_path"], "authorized_refs": ["FR-001", "FR-002"]},
    )
    full_rev = cc.validate_stage05_review(
        tmp_path,
        inputs={
            "strict": True,
            "tasks_path": full_rel,
            "contract_path": fx["contract_path"],
            "authorized_refs": ["FR-001", "FR-002"],
            "expected_review_snapshot": full_snap,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": ev,
        },
    )
    assert full_rev["valid"] is True and full_rev["outcome"] == "VALID"
    full_asg = cc.compute_task_assignment(
        tmp_path,
        tasks_path=full_rel,
        work_kind="DELIVER",
        contract_path=fx["contract_path"],
        authorized_refs=["FR-001", "FR-002"],
        expected_review_snapshot=full_snap,
        qa_review_result={"outcome": "PASS"},
        qa_review_evidence=ev,
        require_qa_review=True,
        require_coverage_check=True,
    )
    assert full_asg["valid"] is True
    assert full_asg["outcome"] == "ALREADY_SATISFIED"
    assert full_asg["zero_tasks_verified"] is True


def test_zero_task_already_satisfied_enforces_domain_xdom_layers_and_all_minus_exclusions(tmp_path: Path) -> None:
    """Zero-task ALREADY_SATISFIED_BY_EVIDENCE must enforce REQUIRED DOM/XDOM rules, verification layers, and ALL-minus-exclusions."""
    c_rel, u_rel, req_rules, req_xdom = _build_offline_refund_contract(tmp_path)
    assert "XDOM-001" in req_xdom and "XDOM-002" in req_xdom
    ev_qa = _stage_ev(tmp_path, ".evd-zero-xdom-qa.txt", "QA reviewed")
    ev_sat = "specs/010-offline-refund/v1/EVD-ZERO-SAT.json"
    _write_satisfied(tmp_path, ev_sat, c_rel, ["FR-001", "FR-002", "SC-001", "UAT-001"] + req_rules + req_xdom)

    def _make_doc(name: str, source_ids: list[str], layers: list[str]) -> str:
        t_rel = f"specs/010-offline-refund/v1/{name}.json"
        doc = make_tasks_json(
            [],
            contract_id="offline-refund",
            contract_revision="v1",
            contract_path=c_rel,
            uat_path=u_rel,
            prototype_path=None,
            verification_coverage=[],
        )
        doc["zero_tasks_reason"] = {"category": "ALREADY_SATISFIED_BY_EVIDENCE", "reason": name}
        doc["satisfied_by_evidence"] = [
            {
                "source_id": sid,
                "evidence_refs": [ev_sat], "product_version": "build-1", "environment": _ENVIRONMENT,
                "contract_revision": "v1",
                "verification_layers": list(layers),
                "basis": "verified live v1 evidence",
            }
            for sid in source_ids
        ]
        _write_json(tmp_path / t_rel, doc)
        return t_rel

    def _review_and_assign(
        t_rel: str,
        *,
        authorized_refs: list[str],
        excluded_refs: list[str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        excl = list(excluded_refs or [])
        snap = cc.stage05_review_snapshot(
            tmp_path,
            inputs={
                "tasks_path": t_rel,
                "contract_path": c_rel,
                "authorized_refs": authorized_refs,
                "excluded_refs": excl,
            },
        )
        rev = cc.validate_stage05_review(
            tmp_path,
            inputs={
                "strict": True,
                "tasks_path": t_rel,
                "contract_path": c_rel,
                "authorized_refs": authorized_refs,
                "excluded_refs": excl,
                "expected_review_snapshot": snap,
                "qa_review_result": {"outcome": "PASS"},
                "qa_review_evidence": ev_qa,
            },
        )
        asg_full = cc.compute_task_assignment(
            tmp_path,
            tasks_path=t_rel,
            work_kind="DELIVER",
            contract_path=c_rel,
            authorized_refs=authorized_refs,
            excluded_refs=excl,
            expected_review_snapshot=snap,
            qa_review_result={"outcome": "PASS"},
            qa_review_evidence=ev_qa,
            require_qa_review=True,
            require_coverage_check=True,
        )
        asg_direct = cc.compute_task_assignment(
            tmp_path,
            tasks_path=t_rel,
            work_kind="DELIVER",
            authorized_refs=authorized_refs,
            excluded_refs=excl,
        )
        return rev, asg_full, asg_direct

    base_ids = ["FR-001", "FR-002", "SC-001", "UAT-001"]
    all_layers = ["UNIT", "INTEGRATION", "DELIVERABLE"]

    # Counterexample 1: FR/SC/UAT have evidence, but XDOM-001/XDOM-002 and DOM-* rules are missing
    t_no_rules = _make_doc("tasks-zero-no-rules", base_ids, all_layers)
    rev1, asg1_full, asg1_direct = _review_and_assign(t_no_rules, authorized_refs=["FR-001", "FR-002"])
    for res in (rev1, asg1_full, asg1_direct):
        assert res["valid"] is False
        codes = {v["code"] for v in res["violations"]}
        assert "MISSING_CROSS_DOMAIN_RULE_PLAN" in codes
        assert "MISSING_DOMAIN_RULE_PLAN" in codes

    # Counterexample 2: All FR/SC/UAT + DOM-* + XDOM-* covered, but DELIVERABLE layer missing
    t_no_deliv = _make_doc("tasks-zero-no-deliv", base_ids + req_rules + req_xdom, ["UNIT", "INTEGRATION"])
    rev2, asg2_full, asg2_direct = _review_and_assign(t_no_deliv, authorized_refs=["FR-001", "FR-002"])
    for res in (rev2, asg2_full, asg2_direct):
        assert res["valid"] is False
        assert any(v["code"] == "MISSING_VERIFICATION_LAYER" and "DELIVERABLE" in v["message"] for v in res["violations"])

    # Positive control: Full evidence covering FR/SC/UAT + DOM-* + XDOM-* + all 3 required layers
    t_full = _make_doc("tasks-zero-full", base_ids + req_rules + req_xdom, all_layers)
    rev3, asg3_full, asg3_direct = _review_and_assign(t_full, authorized_refs=["FR-001", "FR-002"])
    assert rev3["valid"] is True and rev3["outcome"] == "VALID"
    assert rev3["coverage_summary"]["cross_domain"]["status"] == "PASS"
    assert rev3["coverage_summary"]["verification_layers"]["status"] == "PASS"
    assert rev3["coverage_summary"]["zero_tasks_reason"] == "ALREADY_SATISFIED_BY_EVIDENCE"
    assert asg3_full["valid"] is True and asg3_full["outcome"] == "ALREADY_SATISFIED"
    assert asg3_full["zero_tasks_verified"] is True
    assert asg3_direct["valid"] is True and asg3_direct["outcome"] == "ALREADY_SATISFIED"
    assert asg3_direct["zero_tasks_verified"] is True

    # ALL-minus-exclusions control: exclude FR-002 (drops FR-002, SC-001, UAT-001, DOM-PAYMENT, DOM-EXTERNAL-INT, XDOM-001)
    cat = json.loads((REPO_ROOT / "contracts" / "domain-rules.json").read_text(encoding="utf-8"))
    fr1_domains = {"DOM-MOBILE-OFFLINE", "DOM-AUTH-PRIVACY", "DOM-WORKFLOW-STATE"}
    fr1_rules = [
        r["rule_id"]
        for d in cat["domains"]
        if d["domain_id"] in fr1_domains
        for r in d["rules"]
        if r["severity"] == "REQUIRED"
    ]
    fr1_xdom = [
        xr["rule_id"]
        for xr in cat["cross_domain_rules"]
        if xr["severity"] == "REQUIRED" and set(xr["domain_ids"]).issubset(fr1_domains)
    ]
    assert "XDOM-002" in fr1_xdom and "XDOM-001" not in fr1_xdom

    # Missing XDOM-002 under ALL-minus-FR-002 must fail closed
    t_excl_miss_x2 = _make_doc(
        "tasks-zero-excl-miss-x2",
        ["FR-001"] + fr1_rules + [r for r in fr1_xdom if r != "XDOM-002"],
        all_layers,
    )
    rev4, asg4_full, asg4_direct = _review_and_assign(
        t_excl_miss_x2, authorized_refs=["ALL"], excluded_refs=["FR-002"]
    )
    for res in (rev4, asg4_full, asg4_direct):
        assert res["valid"] is False
        assert any(v["code"] == "MISSING_CROSS_DOMAIN_RULE_PLAN" and "XDOM-002" in v["message"] for v in res["violations"])

    # Missing DELIVERABLE under ALL-minus-FR-002 must fail closed
    t_excl_miss_deliv = _make_doc(
        "tasks-zero-excl-miss-deliv",
        ["FR-001"] + fr1_rules + fr1_xdom,
        ["UNIT", "INTEGRATION"],
    )
    rev5, asg5_full, asg5_direct = _review_and_assign(
        t_excl_miss_deliv, authorized_refs=["ALL"], excluded_refs=["FR-002"]
    )
    for res in (rev5, asg5_full, asg5_direct):
        assert res["valid"] is False
        assert any(v["code"] == "MISSING_VERIFICATION_LAYER" and "DELIVERABLE" in v["message"] for v in res["violations"])

    # Complete FR-001 scope evidence (without excluded FR-002 / XDOM-001) passes under ALL-minus-FR-002
    t_excl_ok = _make_doc("tasks-zero-excl-ok", ["FR-001"] + fr1_rules + fr1_xdom, all_layers)
    rev6, asg6_full, asg6_direct = _review_and_assign(
        t_excl_ok, authorized_refs=["ALL"], excluded_refs=["FR-002"]
    )
    assert rev6["valid"] is True and rev6["outcome"] == "VALID"
    assert rev6["coverage_summary"]["cross_domain"]["status"] == "PASS"
    assert asg6_full["valid"] is True and asg6_full["outcome"] == "ALREADY_SATISFIED"
    assert asg6_full["zero_tasks_verified"] is True
    assert asg6_direct["valid"] is True and asg6_direct["outcome"] == "ALREADY_SATISFIED"
    assert asg6_direct["zero_tasks_verified"] is True
