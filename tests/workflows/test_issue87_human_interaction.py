"""Strict human interaction and revision boundaries for prototype-only review."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install
from tests.governance import apply_proposal, proposal, ratify
from sdd_workflow.workflows.handoff import HandoffError
from sdd_workflow.workflows.step.gate import GateResponse
from tests.workflows._exit_fixtures import reference_delivery
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver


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


def test_ui_feature_single_review_full_delivery(project: Path) -> None:
    """One strict choice persists separate decisions before delivery."""
    from tests.workflows._exit_fixtures import add_ui_evidence, reference_plan

    fx = reference_delivery(project)
    cpath = project / fx["contract_path"]
    draft_doc = json.loads(cpath.read_text(encoding="utf-8"))
    draft_doc["lifecycle_state"] = "DRAFT"
    draft_doc["prototype"]["comparison"] = {"locale": "en", "viewports": ["1280x800"], "allowed_variation": "None"}
    cpath.write_text(json.dumps(draft_doc, indent=2) + "\n", encoding="utf-8")

    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(reference_plan(description="Build retry flow"), indent=2) + "\n", encoding="utf-8")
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
    gov_req = g1["request"]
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
    _assert_rejected_without_state_change(driver, gate_id="stale", choice="approve-and-build")
    for bad in ("没问题", "同意", "", "authorize-delivery", "confirm-spec"):
        _assert_rejected_without_state_change(driver, gate_id=g2_id, choice=bad)

    plan_req = driver.answer("approve-and-build")["request"]
    assert json.loads(cpath.read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"
    from sdd_workflow.workflows.step.validate import _load_contract_check

    cc = _load_contract_check()
    approval = max(p for p in (project / "decisions").glob("DEC-*.json")
                   if json.loads(p.read_bytes())["decision_kind"] == "DELIVERY_AUTHORIZATION")
    plan = json.loads(tpath.read_bytes())
    finalized = cc.check_tasks_document(project, tasks_rel, plan, check_refs=True, finalize=True,
                                        authorization_ref=approval.relative_to(project).as_posix())
    assert finalized["valid"], finalized["violations"]
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"
    tpath.write_text(json.dumps(reference_plan(status="COMPLETED", description="Build retry flow"), indent=2) + "\n", encoding="utf-8")
    record = fx["converge"]["evidence_records"][0]
    add_ui_evidence(project, fx["contract_path"], record)
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "test_reports": [fx["converge"]["test_reports"][1]], "evidence_records": [record]})
    done = driver.reply("converge", result=fx["converge"])
    assert done["type"] == "done" and done["status"] == "completed"
    decs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((project / "decisions").glob("DEC-*.json"))]
    assert {d["decision_kind"] for d in decs} == {"GOVERNANCE_DECISION", "REVIEW_APPROVAL", "DELIVERY_AUTHORIZATION"}
    assert decs[-1]["source"]["gate_id"] == decs[-2]["source"]["gate_id"] == g2_id
    assert decs[-1]["prerequisites"] == [decs[-2]["decision_id"]]

    # Follow this exact engine-generated state into acceptance. A completed
    # workflow alone is not an engineering or human verdict.
    steps = json.loads(driver.state_path.read_bytes())["step_results"]
    assert steps["evaluate-cycle"]["output"]["data"]["outcome"] == "READY_FOR_ACCEPTANCE"
    persisted = steps["persist-deliver-exit"]["output"]["persisted"]
    state = json.loads((project / persisted["state_path"]).read_bytes())
    assert state["human_decision_state"] == "PENDING"
    expected = {row["condition_id"]: row for row in state["acceptance"]["conditions"]}
    assert expected["FR-002/UNIT"]["responsible_task"] == "T001"
    assert expected["UAT-001/SJ1/HUMAN_JUDGMENT"]["responsible_task"] is None
    assert expected["GOV-PHASE/DELIVERABLE"]["dependency_digest"].startswith("sha256:")
    assert state["verification_request"] == steps["converge"]["output"]["request"]["request_id"]

    proof = {"run_id": state["run_id"], "verification_request": state["verification_request"], "verified_exit": persisted}
    assert cc._verified_cycle_exit(project, proof, "READY_FOR_ACCEPTANCE", state["product_version"])
    for key in ("run_id", "verification_request"):
        assert not cc._verified_cycle_exit(project, {**proof, key: "previous"}, "READY_FOR_ACCEPTANCE", state["product_version"])
    # A partial requirement grant covers the verified child scenario only.
    subset = json.loads((project / persisted["state_path"]).read_bytes())
    subset["domain_result"]["scope"]["included"] = ["FR-001"]
    baseline = subset["acceptance"]
    baseline["included"] = ["FR-001"]
    baseline["conditions"] = [item for item in baseline["conditions"] if item["source_id"] in {"FR-001", "UAT-002"}]
    for selected, permitted in [("UAT-002", True), ("UAT-001", False)]:
        errors = []
        cc._verify_engineering_exit_prerequisite(
            project, exit_path=None, exit_state_inline=subset, requested_included=[selected], violations=errors,
            expected_version=state["product_version"], expected_contract_id=baseline["contract_id"],
            expected_revision=baseline["contract_revision"],
        )
        assert (not errors) is permitted, errors
    uat = project / "specs/001-wrong-char-retry/v1/uat.json"
    original = uat.read_bytes()
    modified = json.loads(original)
    modified["scenarios"][0]["pass_criteria"].append("Retry must expire.")
    uat.write_text(json.dumps(modified))
    assert not cc.check_state(project, state)["valid"]
    uat.write_bytes(original)

    accept = UnifiedDriver(project, "Accept the inspected retry build")
    gate = accept.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature",
                                                 "engineering_exit_path": persisted["state_path"]})
    assert gate["gate"]["step_id"] == "collect-uat-feedback"
    assert accept.answer("pass-batch")["gate"]["step_id"] == "confirm-signoff"
    result = accept.answer("signoff-batch UAT-001 UAT-002")
    assert result["status"] == "completed", result
    signed = json.loads(accept.state_path.read_bytes())["step_results"]
    assert any(step.get("output", {}).get("data", {}).get("outcome") == "ACCEPTED" for step in signed.values())


def test_prototype_revision_rejects_stale_gate(project: Path) -> None:
    driver = UnifiedDriver(project, "Iterative requirement and prototype feedback")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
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
    assert g2_r0.get("gate", {}).get("step_id") == "review-prototype", g2_r0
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


def test_convergent_entry_paths_skip_summary_gates(project: Path) -> None:
    """Each resolved entry path proceeds directly to architecture analysis."""
    d1 = UnifiedDriver(project, "Ambiguous feature goal")
    d1.reply("classify-goal", result={"outcome": "NEEDS_CLARIFICATION"})
    d1.reply("clarify-goal-questions", result={"outcome": "NEEDS_CLARIFICATION"})
    d1.answer("Only retry wrong characters")
    g1 = d1.reply("reclassify-goal", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    assert g1["request"]["step_id"].endswith("govern-propose")

    d2 = UnifiedDriver(project, "Update ambiguous spec version")
    d2.reply("classify-goal", result={"outcome": "VERSION_MISMATCH"})
    d2.answer("provide-matching-baseline")
    g2 = d2.reply("reclassify-version-mismatch", result={"outcome": "SPECIFY", "requirement_summary": _req_summary()})
    assert g2["request"]["step_id"].endswith("govern-propose")

    d3 = UnifiedDriver(project, "Deliver a brand new unauthored feature")
    g3 = d3.reply("classify-goal", result={"outcome": "DELIVER", "contract_path": "specs/missing/v1/contract.json"})
    assert g3["request"]["step_id"].endswith("govern-propose")


def test_issue87_partial_delivery_two_step_authorization_persists_scope(project: Path) -> None:
    """select-partial-scope uses Engine parse_scope_selection without authorizing, then requires separate strict confirmation."""
    fx = reference_delivery(project)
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
    g2 = driver.reply("govern-propose", result=proposal(project))
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "review-governance-summary"
    apply_req = driver.answer("confirm-spec")["request"]
    assert apply_req["role"] == "sdd-architect" and apply_req["operation"] == "sdd.govern" and apply_req["mode"] == "APPLY"
    apply_proposal(driver, apply_req)
    done = driver.reply("apply-governance-arch-cmd", result={"outcome": "APPLIED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()
