"""End-to-end positive and negative tests for Issue #87 human-interaction minimization on Engine v4.

Verifies the three separate, independent mandatory strict-choice gates:
1. Requirement Confirmation (``confirm-requirements``) before AUTHOR (``specify``).
2. Prototype / Non-UI Spec Review (``review-prototype`` / ``review-spec-summary``)
   which freezes the specification via Engine Gate persistence ONLY and NEVER produces DELIVERY_AUTHORIZATION.
3. Independent Delivery Authorization (``authorize-delivery``, plus two-step partial-scope confirmation).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install
from tests.governance import apply_proposal, proposal, ratify
from sdd_workflow.workflows.handoff import HandoffError
from sdd_workflow.workflows.step.gate import GateResponse
from tests.workflows._exit_fixtures import stage_deliver_exit
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver, _write_task_evidence


@pytest.fixture
def project(tmp_path: Path) -> Path:
    core_install(tmp_path, source="issue87-pin")
    ratify(tmp_path)
    return tmp_path


def _req_summary(*, scope_excluded: list[str] | None = None) -> dict:
    return {
        "background": "Users want to retry characters they got wrong.",
        "goal": "Add wrong-char retry queue",
        "current_problem": "Mistakes cannot be retried in isolation.",
        "scope_included": ["Retry wrong characters", "Show accuracy summary"],
        "scope_excluded": scope_excluded if scope_excluded is not None else ["Cloud sync"],
        "constraints": ["Offline only"],
        "expected_outcome": "Wrong characters are collected and retried cleanly.",
        "open_items": [],
        "version_basis": "v1",
    }


def _assert_rejected_without_state_change(
    driver: UnifiedDriver,
    *,
    gate_id: str,
    choice: str,
) -> None:
    before = driver.state_path.read_bytes()
    with pytest.raises((ValueError, HandoffError)):
        driver.engine().resume(driver.run, gate_response=GateResponse(gate_id, choice))
    assert driver.state_path.read_bytes() == before


def test_issue87_ui_feature_three_independent_gates_full_delivery(project: Path) -> None:
    """UI feature passes through 3 distinct strict-choice gates with Engine-native persistence."""
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project)
    cpath = project / fx["contract_path"]
    draft_doc = json.loads(cpath.read_text(encoding="utf-8"))
    draft_doc["lifecycle_state"] = "DRAFT"
    cpath.write_text(json.dumps(draft_doc, indent=2) + "\n", encoding="utf-8")

    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(description="Build retry flow"), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Build wrong-char retry UI feature")

    g1 = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": True,
            "scope_included": ["FR-001", "FR-002"],
            "scope_excluded": ["Cloud sync"],
            "requirement_summary": _req_summary(),
        },
    )
    assert g1["type"] == "gate" and g1["gate"]["step_id"] == "confirm-requirements"
    assert g1["gate"]["strict_choice"] is True
    assert "require_provenance" not in g1["gate"]
    g1_id = g1["gate"]["gate_id"]

    # Negative checks on Gate 1: natural language, silence, cross-stage choice
    for bad in ("没问题", "同意", "按这个做", "", "   ", "CONFIRM-REQUIREMENTS", "1", "confirm-prototype"):
        _assert_rejected_without_state_change(driver, gate_id=g1_id, choice=bad)

    gov_req = driver.answer("confirm-requirements")["request"]
    assert gov_req["role"] == "sdd-architect" and gov_req["operation"] == "sdd.govern"
    author_req = driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})["request"]
    assert author_req["role"] == "sdd-analyst" and author_req["mode"] == "AUTHOR"

    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": fx["contract_path"],
            "contract_id": draft_doc["contract_id"],
            "contract_revision": "v1",
            "uat_path": "specs/001-wrong-char-retry/v1/uat.json",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001-wrong-char-retry/v1/prototype.html",
            "scope_included": ["FR-001", "FR-002"],
            "scope_excluded": ["Cloud sync"],
        },
    )
    g2 = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "review-prototype"
    assert g2["gate"]["strict_choice"] is True
    assert "approve-and-authorize" not in g2["gate"]["options"]
    assert "authorize-delivery" not in g2["gate"]["options"]
    g2_id = g2["gate"]["gate_id"]
    assert g2_id != g1_id

    _assert_rejected_without_state_change(driver, gate_id=g1_id, choice="confirm-prototype")
    for bad in ("没问题", "同意", "", "authorize-delivery", "confirm-spec"):
        _assert_rejected_without_state_change(driver, gate_id=g2_id, choice=bad)

    g3 = driver.answer("confirm-prototype")
    assert json.loads(cpath.read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()

    assert g3["type"] == "gate" and g3["gate"]["step_id"] == "authorize-delivery"
    assert g3["gate"]["strict_choice"] is True
    g3_id = g3["gate"]["gate_id"]
    assert len({g1_id, g2_id, g3_id}) == 3

    _assert_rejected_without_state_change(driver, gate_id=g2_id, choice="authorize-delivery")
    for bad in ("可以开始开发了", "同意", "", "approve", "confirm-prototype"):
        _assert_rejected_without_state_change(driver, gate_id=g3_id, choice=bad)

    plan_req = driver.answer("authorize-delivery")["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(status="COMPLETED", description="Build retry flow"), indent=2) + "\n", encoding="utf-8")
    ev_rel = _write_task_evidence(project, "specs/001-wrong-char-retry/v1/EVD-871.json", evidence_id="EVD-871", evidence_kind="REGRESSION_CHECK", target_refs=["FR-001", "T001"], product_version="1.0.0", contract_ref={"contract_id": "wrong-char-retry", "revision": "v1"})
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ev_rel]})
    done = driver.reply("converge", result=fx["converge"])
    assert done["type"] == "done" and done["status"] == "completed"
    decs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((project / "decisions").glob("DEC-*.json"))]
    assert {d["decision_kind"] for d in decs} == {"GOVERNANCE_DECISION", "REQUIREMENT_CONFIRMATION", "REVIEW_APPROVAL", "DELIVERY_AUTHORIZATION"}


def test_issue87_requirement_revision_pause_and_prototype_revision_loops(project: Path) -> None:
    """Tests requirement feedback loop, pause at Gate 1, and prototype feedback loop with stale gate_id rejection."""
    paused = UnifiedDriver(project, "Pause before authoring")
    g1 = paused.reply("classify-goal", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    assert g1["gate"]["step_id"] == "confirm-requirements"
    done_pause = paused.answer("pause")
    assert done_pause["type"] == "done" and done_pause["status"] == "completed"
    assert all(r.get("mode") != "AUTHOR" for r in paused.dispatched_requests())

    driver = UnifiedDriver(project, "Iterative requirement and prototype feedback")
    g1_r0 = driver.reply("classify-goal", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    g1_r0_id = g1_r0["gate"]["gate_id"]

    fb_gate = driver.answer("revise-requirements")
    assert fb_gate["type"] == "gate" and fb_gate["gate"]["step_id"] == "collect-requirement-feedback"
    rev_req = driver.answer("请去掉积分排行榜，只保留错题复习")["request"]
    assert rev_req["step_id"].endswith("revise-requirements-summary")
    g1_r1 = driver.reply(
        "revise-requirements-summary",
        result={"outcome": "SPECIFY", "requirement_summary": _req_summary(scope_excluded=["Cloud sync", "Leaderboard"])},
    )
    assert g1_r1["type"] == "gate" and g1_r1["gate"]["step_id"].split(":")[1] == "confirm-requirements"
    assert g1_r1["gate"]["gate_id"] != g1_r0_id
    _assert_rejected_without_state_change(driver, gate_id=g1_r0_id, choice="confirm-requirements")

    driver.answer("confirm-requirements")
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001-fixture/v1/prototype.html",
            "contract_revision": "v1",
        },
    )
    g2_r0 = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert g2_r0["gate"]["step_id"] == "review-prototype"
    g2_r0_id = g2_r0["gate"]["gate_id"]

    rev_fb = driver.answer("revise-prototype")
    assert rev_fb["gate"]["step_id"] == "collect-review-feedback"
    rev_draft = driver.answer("把重练按钮放到顶部")["request"]
    assert rev_draft["step_id"].endswith("revise-draft") and rev_draft["mode"] == "AUTHOR"
    driver.reply(
        "revise-draft",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001-fixture/v1/prototype.html",
            "contract_revision": "v1",
        },
    )
    g2_r1 = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert g2_r1["gate"]["step_id"] == "review-prototype"
    assert g2_r1["gate"]["gate_id"] != g2_r0_id
    _assert_rejected_without_state_change(driver, gate_id=g2_r0_id, choice="confirm-prototype")


def test_issue87_convergent_entry_paths_all_require_confirm_requirements(project: Path) -> None:
    """Clarified, version-resolved, and DELIVER NEEDS_SPEC paths must all pass confirm-requirements before AUTHOR."""
    d1 = UnifiedDriver(project, "Ambiguous feature goal")
    d1.reply("classify-goal", result={"outcome": "NEEDS_CLARIFICATION"})
    d1.reply("clarify-goal-questions", result={"outcome": "NEEDS_CLARIFICATION"})
    d1.answer("Only retry wrong characters")
    g1 = d1.reply("reclassify-goal", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    assert g1["type"] == "gate" and g1["gate"]["step_id"] == "confirm-requirements"

    d2 = UnifiedDriver(project, "Update ambiguous spec version")
    d2.reply("classify-goal", result={"outcome": "VERSION_MISMATCH"})
    d2.answer("provide-matching-baseline")
    g2 = d2.reply("reclassify-version-mismatch", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "confirm-requirements"

    d3 = UnifiedDriver(project, "Deliver a brand new unauthored feature")
    g3 = d3.reply("classify-goal", result={"outcome": "DELIVER", "contract_path": "specs/missing/v1/contract.json"})
    assert g3["type"] == "gate" and g3["gate"]["step_id"] == "confirm-requirements"


def test_issue87_partial_delivery_two_step_authorization_persists_scope(project: Path) -> None:
    """select-partial-scope uses Engine parse_scope_selection without authorizing, then requires separate strict confirmation."""
    fx = stage_deliver_exit(project)
    driver = UnifiedDriver(project, "Deliver only FR-001 from approved contract")
    g_auth = driver.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "context_kind": "feature",
            "contract_path": fx["contract_path"],
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "scope_included": ["FR-001", "FR-002"],
            "scope_excluded": [],
        },
    )
    assert g_auth["gate"]["step_id"] == "authorize-delivery"

    g_collect = driver.answer("select-partial-scope")
    assert g_collect["gate"]["step_id"] == "collect-partial-scope"
    g_confirm = driver.answer("FR-001 excluding FR-002")
    assert g_confirm["type"] == "gate" and g_confirm["gate"]["step_id"] == "confirm-partial-auth"
    assert g_confirm["gate"]["strict_choice"] is True
    assert "FR-001" in g_confirm["gate"]["message"] and "FR-002" in g_confirm["gate"]["message"]

    _assert_rejected_without_state_change(driver, gate_id=g_confirm["gate"]["gate_id"], choice="好的就做这个")
    plan_req = driver.answer("authorize-selected-scope")["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"
    decs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((project / "decisions").glob("DEC-*.json"))]
    assert any(d["decision_kind"] == "DELIVERY_AUTHORIZATION" and d["verdict"] == "PARTIAL_APPROVE" for d in decs)


def test_issue87_governance_decision_cannot_unlock_feature_engineering_without_delivery_auth(project: Path) -> None:
    """Pure ARCHITECTURE approval unlocks sdd.govern APPLY only, with zero Planner/Implementer calls."""
    driver = UnifiedDriver(project, "Update governance without feature engineering")
    driver.reply("classify-goal", result={"outcome": "ARCHITECTURE", "requires_engineering": False})
    driver.answer("confirm-requirements")
    g2 = driver.reply("govern-propose", result=proposal(project))
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "review-governance-summary"
    apply_req = driver.answer("confirm-spec")["request"]
    assert apply_req["role"] == "sdd-architect" and apply_req["operation"] == "sdd.govern" and apply_req["mode"] == "APPLY"
    apply_proposal(driver, apply_req)
    done = driver.reply("apply-governance-arch-cmd", result={"outcome": "APPLIED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()
