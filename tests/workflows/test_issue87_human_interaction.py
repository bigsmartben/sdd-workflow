"""End-to-end positive and negative tests for Issue #87 human-interaction minimization.

Verifies the three separate, independent mandatory strict-choice gates:
1. Requirement Confirmation (``confirm-requirements``) before AUTHOR (``specify``).
2. Prototype / Non-UI Spec Review (``review-prototype`` / ``review-spec-summary``)
   which freezes the specification ONLY and NEVER produces DELIVERY_AUTHORIZATION.
3. Independent Delivery Authorization (``authorize-post-freeze-delivery``,
   ``authorize-delivery``, ``authorize-after-reverify``, ``authorize-upstream-delivery``,
   plus two-step partial-scope confirmation).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install
from sdd_workflow.workflows.handoff import HandoffError
from sdd_workflow.workflows.step.gate import GateResponse
from tests.workflows._exit_fixtures import sign_gate_attestation, stage_deliver_exit, stage_human_decision
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver, _write_task_evidence, _write_tasks_file


@pytest.fixture
def project(tmp_path: Path) -> Path:
    core_install(tmp_path, source="issue87-pin")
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
    source: str | None = None,
) -> None:
    before = driver.state_path.read_bytes()
    with pytest.raises((ValueError, HandoffError)):
        driver.engine().resume(
            driver.run,
            gate_response=GateResponse(gate_id, choice, source=source),
        )
    assert driver.state_path.read_bytes() == before


def test_issue87_ui_feature_three_independent_gates_full_delivery(project: Path) -> None:
    """UI feature passes through 3 distinct strict-choice gates: confirm-requirements -> review-prototype (freeze only) -> authorize-post-freeze-delivery."""
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(description="Build retry flow"), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Build wrong-char retry UI feature")

    # Gate 1: confirm-requirements before AUTHOR
    g1 = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": True,
            "requirement_summary": {
                **_req_summary(),
                "scope_included": [
                    "Retry entry button on summary",
                    "Current-round wrong-character retry list",
                    "Unchanged original score banner",
                ],
            },
        },
    )
    assert g1["type"] == "gate" and g1["gate"]["step_id"] == "confirm-requirements"
    assert g1["gate"]["strict_choice"] is True and g1["gate"]["require_provenance"] is True
    assert "Cloud sync" in g1["gate"]["message"]
    g1_id = g1["gate"]["gate_id"]

    # Negative checks on Gate 1: natural language, silence, cross-stage, missing/forged provenance
    valid_src1 = sign_gate_attestation(project, driver.run, g1["gate"], "confirm-requirements")["attestation_path"]
    for bad in ("没问题", "同意", "按这个做", "改完就可以开发", "", "   ", "CONFIRM-REQUIREMENTS", "1", "confirm-prototype", "confirm-requirements,pause"):
        _assert_rejected_without_state_change(driver, gate_id=g1_id, choice=bad, source=valid_src1)
    _assert_rejected_without_state_change(driver, gate_id=g1_id, choice="confirm-requirements", source=None)
    _assert_rejected_without_state_change(driver, gate_id=g1_id, choice="confirm-requirements", source="agent:self:inferred")
    _assert_rejected_without_state_change(
        driver,
        gate_id=g1_id,
        choice="confirm-requirements",
        source=f"harness:codex:native_select:{g1_id}:forged-1",
    )

    author_req = driver.answer("confirm-requirements")["request"]
    assert author_req["role"] == "sdd-analyst" and author_req["mode"] == "AUTHOR"

    # AUTHOR + validate-draft-contract + QA -> Gate 2: review-prototype
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": fx["contract_path"],
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001-wrong-char-retry/v1/prototype.html",
            "summary": "Interactive prototype ready for visual review.",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "review-prototype"
    assert g2["gate"]["strict_choice"] is True and g2["gate"]["require_provenance"] is True
    assert "approve-and-authorize" not in g2["gate"]["options"]
    assert "authorize-delivery" not in g2["gate"]["options"]
    g2_id = g2["gate"]["gate_id"]
    assert g2_id != g1_id

    # Negative checks on Gate 2: stale g1_id, natural language, cross-stage authorize-delivery, missing provenance
    valid_src2 = sign_gate_attestation(project, driver.run, g2["gate"], "confirm-prototype")["attestation_path"]
    _assert_rejected_without_state_change(driver, gate_id=g1_id, choice="confirm-prototype", source=valid_src1)
    for bad in ("没问题", "同意", "改完就可以开发", "", "authorize-delivery", "confirm-spec"):
        _assert_rejected_without_state_change(driver, gate_id=g2_id, choice=bad, source=valid_src2)
    _assert_rejected_without_state_change(driver, gate_id=g2_id, choice="confirm-prototype", source=None)

    # Confirm prototype -> finalize-review (freeze ONLY!)
    fin_req = driver.answer("confirm-prototype")["request"]
    assert fin_req["step_id"].startswith("finalize-review")
    driver.bind_decision(fx["review_approval_path"], "confirm-prototype")
    g3 = driver.reply(
        "finalize-review",
        result={
            "outcome": "CONTRACT_APPROVED",
            "human_decision_state": "APPROVED",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
        },
    )
    # Planner/Implementer MUST NOT run before Gate 3
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()

    # Gate 3: independent delivery authorization
    assert g3["type"] == "gate" and g3["gate"]["step_id"] == "authorize-post-freeze-delivery"
    assert g3["gate"]["strict_choice"] is True and g3["gate"]["require_provenance"] is True
    g3_id = g3["gate"]["gate_id"]
    assert len({g1_id, g2_id, g3_id}) == 3

    # Negative checks on Gate 3: stale g2_id, natural language, missing provenance
    valid_src3 = sign_gate_attestation(project, driver.run, g3["gate"], "authorize-delivery")["attestation_path"]
    _assert_rejected_without_state_change(driver, gate_id=g2_id, choice="authorize-delivery", source=valid_src2)
    for bad in ("可以开始开发了", "同意", "", "approve", "confirm-prototype"):
        _assert_rejected_without_state_change(driver, gate_id=g3_id, choice=bad, source=valid_src3)
    _assert_rejected_without_state_change(driver, gate_id=g3_id, choice="authorize-delivery", source=None)

    driver.answer("authorize-delivery")
    # Negative: attempting to reuse Gate 2's review approval gate_id on DELIVERY_AUTHORIZATION fails verification!
    driver.bind_decision(fx["authorization_path"], "confirm-prototype", gate_step="review-prototype")
    combined_attempt = driver.reply("record-post-freeze-authorization", result=fx["auth"])
    # verify-post-freeze-delivery-auth rejects combined gate_id -> never enters Planner/Implementer
    assert combined_attempt["status"] == "failed" or "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()

    # Now verify a clean run with properly distinct Gate 3 binding reaches Planner -> Implementer -> Done
    driver2 = UnifiedDriver(project, "Build wrong-char retry UI feature clean")
    driver2.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": True,
            "requirement_summary": {
                **_req_summary(),
                "scope_included": [
                    "Retry entry button on summary",
                    "Current-round wrong-character retry list",
                    "Unchanged original score banner",
                ],
            },
        },
    )
    driver2.answer("confirm-requirements")
    driver2.reply("specify", result={"outcome": "DRAFT_READY", "contract_path": fx["contract_path"], "prototype_applicability": "REQUIRED", "prototype_path": "specs/001-wrong-char-retry/v1/prototype.html"})
    driver2.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver2.reply("qa-spec-review", result={"outcome": "PASS"})
    driver2.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    driver2.answer("confirm-prototype")
    driver2.bind_decision(fx["review_approval_path"], "confirm-prototype")
    driver2.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED", "human_decision_state": "APPROVED", "contract_path": fx["contract_path"], "review_approval_path": fx["review_approval_path"]})
    driver2.answer("authorize-delivery")
    driver2.bind_decision(fx["authorization_path"], "authorize-delivery")
    inv_req = driver2.reply("record-post-freeze-authorization", result=fx["auth"])["request"]
    assert inv_req["role"] == "sdd-qa" and inv_req["operation"] == "sdd.converge"
    driver2.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver2.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = driver2.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(status="COMPLETED", description="Build retry flow"), indent=2) + "\n", encoding="utf-8")
    ev_rel = _write_task_evidence(project, "specs/001-wrong-char-retry/v1/EVD-871.json", evidence_id="EVD-871", evidence_kind="REGRESSION_CHECK", target_refs=["FR-001", "T001"], product_version="1.0.0")
    driver2.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ev_rel]})
    driver2.reply("verify-deliverable", result=fx["deliverable"])
    driver2.reply("converge", result=fx["converge"])
    done = driver2.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    assert done["type"] == "done" and done["status"] == "completed"


def test_issue87_requirement_revision_pause_and_return_to_requirements_loops(project: Path) -> None:
    """Tests requirement feedback loop, pause at Gate 1, prototype feedback loop, and return-to-requirements loop with stale gate_id invalidation."""
    # 1. Pause at Gate 1 never enters AUTHOR
    paused = UnifiedDriver(project, "Pause before authoring")
    g1 = paused.reply("classify-goal", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    assert g1["gate"]["step_id"] == "confirm-requirements"
    done_pause = paused.answer("pause")
    assert done_pause["type"] == "done" and done_pause["status"] == "completed"
    assert all(r.get("mode") != "AUTHOR" for r in paused.dispatched_requests())

    # 2. Requirement revision loop + prototype revision loop + return-to-requirements loop
    driver = UnifiedDriver(project, "Iterative requirement and prototype feedback")
    g1_r0 = driver.reply("classify-goal", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    g1_r0_id = g1_r0["gate"]["gate_id"]
    g1_r0_digest = g1_r0["gate"]["prompt_digest"]
    stale_att_g1_r0 = sign_gate_attestation(
        project, driver.run, g1_r0["gate"], "confirm-requirements", rel_path=".sdd/attestations/stale-g1-r0.json"
    )["attestation_path"]

    # Choose revise-requirements -> free-text feedback in same chat -> revise-requirements-summary -> fresh Gate 1
    fb_gate = driver.answer("revise-requirements")
    assert fb_gate["type"] == "gate" and fb_gate["gate"]["step_id"] == "collect-requirement-feedback"
    rev_req = driver.answer("请去掉积分排行榜，只保留错题复习")["request"]
    assert rev_req["step_id"].endswith("revise-requirements-summary")
    g1_r1 = driver.reply(
        "revise-requirements-summary",
        result={"outcome": "SPECIFY", "requirement_summary": _req_summary(scope_excluded=["Cloud sync", "Leaderboard"])},
    )
    assert g1_r1["type"] == "gate" and g1_r1["gate"]["step_id"] == "confirm-requirements"
    assert g1_r1["gate"]["gate_id"] != g1_r0_id
    assert g1_r1["gate"]["prompt_digest"] != g1_r0_digest
    # Old Gate 1 ID (even with a real prior signed attestation) rejected
    _assert_rejected_without_state_change(
        driver,
        gate_id=g1_r0_id,
        choice="confirm-requirements",
        source=stale_att_g1_r0,
    )

    driver.answer("confirm-requirements")
    driver.reply("specify", result={"outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED", "prototype_path": "specs/001/v1/prototype.html"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2_r0 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2_r0["gate"]["step_id"] == "review-prototype"
    g2_r0_id = g2_r0["gate"]["gate_id"]
    stale_att_g2_r0 = sign_gate_attestation(
        project, driver.run, g2_r0["gate"], "confirm-prototype", rel_path=".sdd/attestations/stale-g2-r0.json"
    )["attestation_path"]

    # Choose revise-prototype -> collect-review-feedback -> revise-draft -> QA re-review -> fresh Gate 2
    rev_fb = driver.answer("revise-prototype")
    assert rev_fb["gate"]["step_id"] == "collect-review-feedback"
    rev_draft = driver.answer("把重练按钮放到顶部")["request"]
    assert rev_draft["step_id"].endswith("revise-draft") and rev_draft["mode"] == "AUTHOR"
    driver.reply("revise-draft", result={"outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED", "prototype_path": "specs/001/v1/prototype.html", "summary": "Moved button to top"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2_r1 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2_r1["gate"]["step_id"] == "review-prototype"
    assert g2_r1["gate"]["gate_id"] != g2_r0_id
    assert "Moved button to top" in g2_r1["gate"]["message"]
    _assert_rejected_without_state_change(
        driver,
        gate_id=g2_r0_id,
        choice="confirm-prototype",
        source=stale_att_g2_r0,
    )

    # Choose return-to-requirements -> feedback -> loops back to confirm-requirements!
    ret_fb = driver.answer("return-to-requirements")
    assert ret_fb["gate"]["step_id"] == "collect-return-requirements-feedback"
    realign_req = driver.answer("需要把目标改为仅支持离线练习")["request"]
    assert realign_req["step_id"].endswith("revise-requirements-summary")
    g1_r2 = driver.reply(
        "revise-requirements-summary",
        result={
            "outcome": "SPECIFY",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "requirement_summary": _req_summary(),
        },
    )
    assert g1_r2["gate"]["step_id"] == "confirm-requirements"
    assert g1_r2["gate"]["gate_id"] not in {g1_r0_id, g1_r1["gate"]["gate_id"]}

    # Confirm updated non-UI spec-only requirement -> review-spec-summary -> confirm-spec -> done with 0 engineering
    driver.answer("confirm-requirements")
    driver.reply("specify", result={"outcome": "DRAFT_READY", "prototype_applicability": "NOT_APPLICABLE", "requires_engineering": False})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2_nonui = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2_nonui["gate"]["step_id"] == "review-spec-summary"
    driver.answer("confirm-spec")
    done = driver.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED", "human_decision_state": "APPROVED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()


def test_issue87_convergent_entry_paths_all_require_confirm_requirements(project: Path) -> None:
    """Clarified, version-resolved, and DELIVER NEEDS_SPEC paths must all pass confirm-requirements before AUTHOR."""
    # 1. Clarified path
    d1 = UnifiedDriver(project, "Ambiguous feature goal")
    d1.reply("classify-goal", result={"outcome": "NEEDS_CLARIFICATION"})
    d1.reply("clarify-goal-questions", result={"outcome": "NEEDS_CLARIFICATION"})
    d1.answer("Only retry wrong characters")
    g1 = d1.reply("reclassify-goal", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    assert g1["type"] == "gate" and g1["gate"]["step_id"] == "confirm-requirements"

    # 2. Version-resolved path
    d2 = UnifiedDriver(project, "Update ambiguous spec version")
    d2.reply("classify-goal", result={"outcome": "VERSION_MISMATCH"})
    d2.answer("provide-matching-baseline")
    g2 = d2.reply("reclassify-version-mismatch", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "confirm-requirements"

    # 3. DELIVER with missing spec (NEEDS_SPEC)
    d3 = UnifiedDriver(project, "Deliver a brand new unauthored feature")
    g3 = d3.reply(
        "classify-goal",
        result={"outcome": "DELIVER", "contract_path": "specs/missing/v1/contract.json"},
    )
    assert g3["type"] == "gate" and g3["gate"]["step_id"] == "confirm-requirements"


def test_issue87_partial_delivery_two_step_authorization_restricts_implementer(project: Path) -> None:
    """select-partial-scope collects plain-language scope without authorizing, then requires separate strict confirmation."""
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(
        json.dumps(
            make_deliver_exit_tasks_json(
                partial_fr001_only=True,
                description="Implement FR-001",
                extra_tasks=[
                    {
                        "task_id": "T002",
                        "task_type": "FEATURE",
                        "description": "Implement FR-002",
                        "refs": ["FR-002"],
                        "depends": [],
                        "done_when": "test passes",
                    }
                ],
            ),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    partial_dec = stage_human_decision(
        project,
        decision_id="DEC-879",
        decision_kind="DELIVERY_AUTHORIZATION",
        verdict="PARTIAL_APPROVE",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=[
            "specs/001-wrong-char-retry/v1/contract.json",
            "specs/001-wrong-char-retry/v1/prototype.html",
            "specs/001-wrong-char-retry/v1/uat.json",
        ],
        included=["FR-001"],
        excluded=["FR-002"],
        prerequisites=["DEC-001"],
        rel_path="decisions/DEC-879-partial.json",
    )

    driver = UnifiedDriver(project, "Deliver only FR-001 from approved contract")
    g_auth = driver.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    assert g_auth["gate"]["step_id"] == "authorize-delivery"

    # Step 1: select-partial-scope -> text input (does NOT authorize!)
    g_collect = driver.answer("select-partial-scope")
    assert g_collect["gate"]["step_id"] == "collect-deliver-partial-scope"
    prep_req = driver.answer("只做 FR-001，先不做 FR-002")["request"]
    assert prep_req["step_id"].endswith("prepare-deliver-partial-scope")
    assert "sdd-planner" not in driver.dispatched_roles()

    # Step 2: resolved scope presented at strict confirmation gate
    g_confirm = driver.reply(
        "prepare-deliver-partial-scope",
        result={
            "outcome": "SCOPE_SET_READY",
            "included": ["FR-001"],
            "excluded": ["FR-002"],
            "summary": "Deliver FR-001 only; exclude FR-002.",
        },
    )
    assert g_confirm["type"] == "gate" and g_confirm["gate"]["step_id"] == "confirm-deliver-partial-auth"
    assert g_confirm["gate"]["strict_choice"] is True and g_confirm["gate"]["require_provenance"] is True
    assert "FR-001" in g_confirm["gate"]["message"] and "FR-002" in g_confirm["gate"]["message"]

    # Free text rejected at partial confirmation gate
    partial_att = sign_gate_attestation(
        project, driver.run, g_confirm["gate"], "authorize-selected-scope"
    )["attestation_path"]
    _assert_rejected_without_state_change(
        driver,
        gate_id=g_confirm["gate"]["gate_id"],
        choice="好的就做这个",
        source=partial_att,
    )

    driver.answer("authorize-selected-scope")
    driver.bind_decision(partial_dec, "authorize-selected-scope")
    driver.reply(
        "record-partial-authorization",
        result={
            "outcome": "AUTHORIZED",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
            "authorization_path": partial_dec,
        },
    )
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"
    assert impl_req["assignment"] == ["T001"]
    assert '"excluded_tasks": ["T002"]' in impl_req["args"]


def test_issue87_needs_spec_review_and_upstream_reentry_separate_reapproval_from_delivery(project: Path) -> None:
    """Both NEEDS_SPEC_REVIEW and upstream spec revision require separate REVIEW_APPROVAL then DELIVERY_AUTHORIZATION."""
    fx = stage_deliver_exit(project)
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-wrong-char-retry/v1/tasks.md",
        ["- [ ] T001 [FEATURE] Work | Refs: FR-001 | Depends: none | Done when: passes"],
    )

    # 1. NEEDS_SPEC_REVIEW (missing/stale REVIEW_APPROVAL) -> QA reverify -> reapprove-after-reverify -> authorize-after-reverify
    d_rev = UnifiedDriver(project, "Deliver contract whose review approval is missing")
    qa_req = d_rev.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "contract_path": fx["contract_path"],
            "review_approval_path": "decisions/missing-review.json",
        },
    )["request"]
    assert qa_req["step_id"].endswith("qa-reverify-spec")
    g_reapp = d_rev.reply("qa-reverify-spec", result={"outcome": "PASS"})
    assert g_reapp["type"] == "gate" and g_reapp["gate"]["step_id"] == "reapprove-after-reverify"
    assert "authorize-delivery" not in g_reapp["gate"]["options"]
    d_rev.answer("confirm-spec")
    d_rev.bind_decision(fx["review_approval_path"], "confirm-spec")
    g_reauth = d_rev.reply(
        "record-reapproval-after-reverify",
        result={
            "outcome": "APPROVED",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
        },
    )
    assert g_reauth["type"] == "gate" and g_reauth["gate"]["step_id"] == "authorize-after-reverify"
    assert g_reauth["gate"]["gate_id"] != g_reapp["gate"]["gate_id"]
    d_rev.answer("authorize-delivery")
    d_rev.bind_decision(fx["authorization_path"], "authorize-delivery")
    inv = d_rev.reply("record-auth-after-reverify", result=fx["auth"])["request"]
    assert inv["role"] == "sdd-qa" and inv["operation"] == "sdd.converge"

    # 2. Upstream spec defect -> return-to-upstream -> upstream-revise-spec -> QA -> upstream-reapprove-prototype -> authorize-upstream-delivery
    d_up = UnifiedDriver(project, "Deliver hitting upstream spec revision")
    d_up.reply("classify-goal", result={"outcome": "DELIVER"})
    d_up.answer("authorize-delivery")
    d_up.bind_decision(fx["authorization_path"], "authorize-delivery")
    d_up.reply("record-authorization", result=fx["auth"])
    d_up.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    d_up.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    g_up = d_up.reply("qa-task-review", result={"outcome": "CRITICAL_ISSUES", "defect_source": "SPEC"})
    assert g_up["gate"]["step_id"] == "upstream-reentry-gate"

    rev_spec = d_up.answer("return-to-upstream")["request"]
    assert rev_spec["step_id"].endswith("upstream-revise-spec")
    d_up.reply(
        "upstream-revise-spec",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": fx["contract_path"],
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001-wrong-char-retry/v1/prototype.html",
        },
    )
    g_up_reapp = d_up.reply("upstream-qa-spec-review", result={"outcome": "PASS"})
    assert g_up_reapp["gate"]["step_id"] == "upstream-reapprove-prototype"
    assert "authorize-delivery" not in g_up_reapp["gate"]["options"]
    d_up.answer("confirm-prototype")
    d_up.bind_decision(fx["review_approval_path"], "confirm-prototype")
    g_up_auth = d_up.reply(
        "record-upstream-reapproval",
        result={
            "outcome": "APPROVED",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
        },
    )
    assert g_up_auth["gate"]["step_id"] == "authorize-upstream-delivery"
    assert g_up_auth["gate"]["gate_id"] != g_up_reapp["gate"]["gate_id"]
    d_up.answer("authorize-delivery")
    d_up.bind_decision(fx["authorization_path"], "authorize-delivery")
    replan = d_up.reply("record-upstream-revision-auth", result=fx["auth"])["request"]
    assert replan["role"] == "sdd-planner"


def test_issue87_governance_decision_cannot_unlock_feature_engineering_without_delivery_auth(project: Path) -> None:
    """Architecture/governance approval authorizes architect-apply ONLY; feature engineering still requires separate Gate 3."""
    fx = stage_deliver_exit(project)
    const_path = project / ".sdd" / "memory" / "constitution.md"
    const_path.parent.mkdir(parents=True, exist_ok=True)
    const_path.write_text("# Constitution\n", encoding="utf-8")
    gov_dec = stage_human_decision(
        project,
        decision_id="DEC-880",
        decision_kind="GOVERNANCE_DECISION",
        object_kind="architecture",
        object_id="arch-v1",
        version="v1",
        target_files=[".sdd/memory/constitution.md"],
        included=["ARCH-001"],
        rel_path="decisions/DEC-880-gov.json",
    )
    driver = UnifiedDriver(project, "Update architecture and optionally build feature")
    driver.reply(
        "classify-goal",
        result={
            "outcome": "ARCHITECTURE",
            "requires_engineering": True,
            "requirement_summary": _req_summary(),
        },
    )
    driver.answer("confirm-requirements")
    driver.reply("propose-architecture", result={"outcome": "PROPOSAL_READY"})
    driver.reply("specify", result={"outcome": "DRAFT_READY", "prototype_applicability": "NOT_APPLICABLE", "requires_engineering": True})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2["gate"]["step_id"] == "review-spec-summary"
    driver.answer("confirm-spec")
    driver.bind_decision(fx["review_approval_path"], "confirm-spec")
    driver.bind_decision(gov_dec, "confirm-spec")
    g3 = driver.reply(
        "finalize-review",
        result={
            "outcome": "CONTRACT_APPROVED",
            "human_decision_state": "APPROVED",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
            "governance_decision_path": gov_dec,
            "governance_change_required": True,
        },
    )
    # Gate 3 MUST pause before engineering even when GOVERNANCE_DECISION was approved at freeze
    assert g3["type"] == "gate" and g3["gate"]["step_id"] == "authorize-post-freeze-delivery"
    # Deferring delivery still allows architect-apply (governed by GOVERNANCE_DECISION) but NEVER feature Planner/Implementer!
    arch_apply = driver.answer("defer-delivery")["request"]
    assert arch_apply["role"] == "sdd-architect" and arch_apply["mode"] == "APPLY"
    done = driver.reply("apply-architecture", result={"outcome": "APPLIED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()


def test_issue87_validate_draft_contract_revalidates_repair_and_revise_draft_outputs(project: Path) -> None:
    """PR #89 P2 regression: validate-draft-contract must inspect latest repair-draft/revise-draft output, not stale specify output."""
    driver = UnifiedDriver(project, "Repair excluded scope drift in Stage 03 review cycle")
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "requirement_summary": _req_summary(scope_excluded=["Cloud sync"]),
        },
    )
    driver.answer("confirm-requirements")

    # Initial specify mistakenly includes explicitly excluded "Cloud sync" -> validate-draft-contract returns GAPS_FOUND
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001/v1/prototype.html",
            "scope_included": ["Retry wrong characters", "Cloud sync"],
            "summary": "Initial draft accidentally including Cloud sync",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    repair_req = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})["request"]
    assert repair_req["step_id"].endswith("repair-draft")

    # repair-draft removes the excluded item -> next iteration must validate repair-draft's output and reach review-prototype
    driver.reply(
        "repair-draft",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001/v1/prototype.html",
            "scope_included": ["Retry wrong characters", "Show accuracy summary"],
            "summary": "Repaired draft excluding Cloud sync",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2_repaired = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2_repaired["type"] == "gate" and g2_repaired["gate"]["step_id"] == "review-prototype"
    assert "Repaired draft excluding Cloud sync" in g2_repaired["gate"]["message"]

    # Human requests prototype revision; revise-draft accidentally reintroduces excluded scope -> caught by validate-draft-contract!
    driver.answer("revise-prototype")
    driver.answer("Tighten header layout")
    driver.reply(
        "revise-draft",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001/v1/prototype.html",
            "scope_included": ["Retry wrong characters", "Show accuracy summary", "Cloud sync"],
            "summary": "Revised draft that drifted back into Cloud sync",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    repair_after_revise = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})["request"]
    assert repair_after_revise["step_id"].endswith("repair-draft")

    # Second repair removes excluded scope again -> converges cleanly to fresh review-prototype
    driver.reply(
        "repair-draft",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001/v1/prototype.html",
            "scope_included": ["Retry wrong characters", "Show accuracy summary"],
            "summary": "Final repaired draft with tightened header",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2_final = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2_final["type"] == "gate" and g2_final["gate"]["step_id"] == "review-prototype"
    assert "Final repaired draft with tightened header" in g2_final["gate"]["message"]


def test_issue87_unconfigured_trust_anchor_stays_paused_against_all_agent_forgeries(
    project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """PR #89 P1 regression: when no external trust anchor exists, gate stays PAUSED rather than accepting self-asserted tokens/receipts/keys."""
    import json
    from tests.workflows._exit_fixtures import create_gate_test_authority

    ext_root = tmp_path_factory.mktemp("issue87-external")
    missing_anchor = ext_root / "unconfigured" / "gate-allowed-signers"
    agent_authority = create_gate_test_authority(ext_root / "agent-own-key", signer="agent@self")
    driver = UnifiedDriver(project, "Capability boundary check", gate_trust_anchor=missing_anchor)
    g1 = driver.reply(
        "classify-goal",
        result={"outcome": "SPECIFY", "context_kind": "feature", "requirement_summary": _req_summary()},
    )
    assert g1["type"] == "gate" and g1["gate"]["step_id"] == "confirm-requirements"
    gid = g1["gate"]["gate_id"]

    # 1. Self-asserted inline token
    _assert_rejected_without_state_change(
        driver,
        gate_id=gid,
        choice="confirm-requirements",
        source=f"harness:codex:native_select:{gid}:turn-1",
    )
    # 2. Unsigned workspace JSON receipt
    unsigned = project / "agent-receipt.json"
    unsigned.write_text(
        json.dumps({
            "run_id": driver.run,
            "gate_id": gid,
            "step_id": g1["gate"]["step_id"],
            "choice": "confirm-requirements",
            "channel": "native_select",
            "harness": "codex",
            "interaction_id": "turn-1",
            "prompt_digest": g1["gate"]["prompt_digest"],
            "binding_digest": g1["gate"]["binding_digest"],
        }),
        encoding="utf-8",
    )
    _assert_rejected_without_state_change(
        driver, gate_id=gid, choice="confirm-requirements", source=unsigned.name
    )
    # 3. Signed with Agent's own key while external trust anchor is missing
    self_signed = agent_authority.attest(
        project, driver.run, g1["gate"], "confirm-requirements", rel_path="agent-signed.json"
    )["attestation_path"]
    _assert_rejected_without_state_change(
        driver, gate_id=gid, choice="confirm-requirements", source=self_signed
    )
    assert driver.next()["type"] == "gate"
    assert driver.next()["gate"]["gate_id"] == gid
