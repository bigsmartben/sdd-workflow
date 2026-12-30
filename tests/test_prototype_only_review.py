"""v4 review publication, permission and recovery regressions."""

import json
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install
from sdd_workflow.core.review import settle_review
from sdd_workflow.file_helper import FileHelper
from sdd_workflow.workflows.step.validate import _load_contract_check
from tests.governance import apply_proposal, proposal, ratify
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver

CONTRACT = "specs/001-fixture/v1/contract.json"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    core_install(tmp_path, source="test-review")
    ratify(tmp_path)
    return tmp_path


def _draft(project, intent="ask", *, ui=True):
    goal = "设计订单导出" if ui else "Implement JSON output" if intent == "build" else "Design JSON output"
    driver = UnifiedDriver(project, goal, delivery_intent=intent)
    proposal = driver.reply("classify-goal", result={"outcome": "SPECIFY", "scope_included": ["Deliver feature"]})
    assert proposal["request"]["step_id"] == "govern-propose"
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    qa = driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED" if ui else "NOT_APPLICABLE",
            "contract_id": "fixture",
            "contract_revision": "v1",
            "scope_included": ["Deliver feature"],
        },
    )
    args = json.loads(qa["request"]["args"])
    assert args["scope_snapshot"]["goal"] == goal
    assert args["scope_snapshot_digest"].startswith("sha256:")
    assert qa["request"]["role"] == "sdd-qa"
    return driver


def _decisions(project):
    return {
        doc["decision_kind"]: doc
        for path in (project / "decisions").glob("DEC-*.json")
        if (doc := json.loads(path.read_bytes()))["decision_kind"] != "GOVERNANCE_DECISION"
    }


@pytest.mark.parametrize("stop_before", ["decisions/DEC-003.json", CONTRACT, "commit"])
def test_combined_review_interruption_requires_complete_event(project, monkeypatch, stop_before):
    driver = _draft(project)
    gate = driver.reply("qa-spec-review", result={"outcome": "PASS"})["gate"]
    assert gate["binding"]["qa_coverage_status"] == "VERIFIED"
    assert "contract.json" not in gate["message"] and "uat.json" not in gate["message"]
    assert _decisions(project) == {}
    original = FileHelper.write_bytes

    class Interrupted(BaseException):
        pass

    def interrupt(self, path, *args, **kwargs):
        if str(path) == stop_before or (
            stop_before == "commit"
            and str(path).startswith("decisions/events/")
            and json.loads(args[0]).get("committed")
        ):
            raise Interrupted()
        return original(self, path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(FileHelper, "write_bytes", interrupt)
        with pytest.raises(Interrupted):
            driver.answer("approve-and-build")
    expected_state = "APPROVED" if stop_before == "commit" else "DRAFT"
    assert json.loads((project / CONTRACT).read_bytes())["lifecycle_state"] == expected_state
    cc = _load_contract_check()
    partial = _decisions(project)
    assert "REVIEW_APPROVAL" in partial
    for record in partial.values():
        assert not cc.verify_authorization(
            project, record, prerequisites=tuple(partial.values()), verify_digests=False
        )["valid"]
    assert driver.next()["gate"]["gate_id"] == gate["gate_id"]
    assert driver.answer("approve-and-build")["request"]["step_id"] == "tasks"
    records = _decisions(project)
    review = records["REVIEW_APPROVAL"]
    auth = records["DELIVERY_AUTHORIZATION"]
    assert cc.verify_authorization(project, auth, prerequisites=(review,))["valid"]
    assert review["source"] == auth["source"]
    assert review["decision_id"] == partial["REVIEW_APPROVAL"]["decision_id"]
    assert auth["prerequisites"] == [review["decision_id"]]
    checkpoint = json.loads(driver.state_path.read_bytes())
    choice = checkpoint["step_results"]["review-prototype"]["output"]["last_decision"]
    settle_review(project, driver.run, gate["binding"], gate=choice)
    assert len(list((project / "decisions").glob("DEC-*.json"))) == 3
    assert _decisions(project) == records
    with pytest.raises(ValueError):
        settle_review(project, driver.run, gate["binding"], gate={**choice, "choice": "confirm-prototype"})
    (project / gate["binding"]["prototype_path"]).write_text("changed", encoding="utf-8")
    assert not cc.verify_authorization(project, auth, prerequisites=(review,))["valid"]


def test_later_explicit_request_can_build_reviewed_revision_once(project):
    design = _draft(project, "design")
    gate = design.reply("qa-spec-review", result={"outcome": "PASS"})["gate"]
    assert "approve-and-build" not in gate["options"]
    assert design.answer("confirm-prototype")["type"] == "done"
    assert set(_decisions(project)) == {"REVIEW_APPROVAL"}
    review = _decisions(project)["REVIEW_APPROVAL"]
    delivery = UnifiedDriver(project, "Build the approved version", delivery_intent="build")
    result = delivery.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "context_kind": "feature",
            "contract_path": CONTRACT,
            "review_approval_path": f"decisions/{review['decision_id']}.json",
            "scope_included": ["ALL"],
        },
    )
    assert result.get("request", {}).get("step_id") == "tasks", result
    assert not delivery.gates_by_step
    auth = _decisions(project)["DELIVERY_AUTHORIZATION"]
    assert auth["source"]["channel"] == "user_request"
    assert auth["prerequisites"] == [review["decision_id"]]
    assert auth["target"] == review["target"]
    assert json.loads(result["request"]["args"])["authorization_path"] == f"decisions/{auth['decision_id']}.json"


@pytest.mark.parametrize("intent", ["build", "ask", "design"])
def test_non_ui_is_qa_reviewed_and_respects_original_authority(project, intent):
    driver = _draft(project, intent, ui=False)
    if intent != "build":
        with pytest.raises(ValueError, match="original delivery_intent"):
            driver.engine().resume(driver.run, inputs={"delivery_intent": "build"})
    action = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert not list((project / "specs").rglob("prototype.html"))
    decisions = _decisions(project)
    assert decisions["REVIEW_APPROVAL"]["actor"]["actor_kind"] == "agent"
    if intent == "build":
        assert action.get("request", {}).get("step_id") == "tasks", action
        assert decisions["DELIVERY_AUTHORIZATION"]["source"]["channel"] == "user_request"
    else:
        assert set(decisions) == {"REVIEW_APPROVAL"}
        if intent == "ask":
            assert action["gate"]["step_id"] == "authorize-delivery"
        else:
            assert action["type"] == "done"


@pytest.mark.parametrize(
    ("entry", "author", "result", "kind"),
    [
        (
            "REFACTOR",
            "refactor",
            {"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001"},
            "REFACTOR_AUTHORIZATION",
        ),
        (
            "BUG",
            "bug-triage",
            {"outcome": "FIX_REQUIRED", "bug_id": "BUG-001", "findings": ["F-001"]},
            "FIX_AUTHORIZATION",
        ),
        ("RESEARCH", "research", {"outcome": "NEEDS_EVIDENCE", "experiment_id": "EXP-001"}, "REVIEW_APPROVAL"),
    ],
)
def test_explicit_authority_for_standalone_package(project, entry, author, result, kind):
    driver = UnifiedDriver(project, f"Execute the requested {entry} work", delivery_intent="build")
    driver.reply("classify-goal", result={"outcome": entry, "context_kind": entry.lower()})
    driver.reply(author, result=result)
    action = driver.reply(f"qa-{entry.lower()}-review", result={"outcome": "PASS"})
    assert action.get("request", {}).get("step_id") == "tasks", action
    decision = _decisions(project)[kind]
    assert decision["source"]["channel"] == "user_request"
    assert _load_contract_check().verify_authorization(project, decision)["valid"]
    assert (
        json.loads(action["request"]["args"])["authorization_path"] == f"decisions/{decision['decision_id']}.json"
    )


def test_feedback_cannot_renumber_unchanged_scope(project):
    driver = UnifiedDriver(project, "导出选中的订单")
    scope = {"scope_id": "SCOPE-001", "summary": "Export selected orders", "status": "INCLUDED"}
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "scope_items": [scope],
            "scope_included": [scope["summary"]],
            "assumptions": ["CSV is acceptable."],
        },
    )
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    draft = {
        "outcome": "DRAFT_READY",
        "prototype_applicability": "REQUIRED",
        "contract_id": "fixture",
        "contract_revision": "v1",
        "scope_included": [scope["summary"]],
    }
    driver.reply("specify", result=draft)
    gate = driver.reply("qa-spec-review", result={"outcome": "PASS"})["gate"]
    driver.answer("revise-prototype")
    driver.answer("把按钮改为“导出所选订单”")
    revised = driver.reply("revise-draft", result={**draft, "scope_items": [{**scope, "scope_id": "SCOPE-002"}]})
    args = json.loads(revised["request"]["args"])
    assert args["scope_snapshot"]["context"]["assumptions"] == ["CSV is acceptable."]
    assert args["scope_snapshot"]["feedback"][0]["choice"] == "把按钮改为“导出所选订单”"
    assert args["scope_snapshot_digest"] != gate["binding"]["scope_snapshot_digest"]
    repair = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert "repair-draft" in repair["request"]["step_id"]
    assert "UNSTABLE_SCOPE_ID" in repair["request"]["args"]
    assert _decisions(project) == {}


@pytest.mark.parametrize("approve_charter", [True, False])
def test_partial_scope_delivery_requires_feature_charter_approval(project, approve_charter):
    driver = UnifiedDriver(project, "Design JSON output", delivery_intent="ask")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "scope_included": ["Deliver feature"]})
    driver.reply("govern-propose", result=proposal(project))
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "NOT_APPLICABLE",
            "contract_id": "fixture",
            "contract_revision": "v1",
            "scope_included": ["Deliver feature"],
        },
    )
    gate = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert gate["gate"]["step_id"] == "authorize-delivery"
    assert driver.answer("select-partial-scope")["gate"]["step_id"] == "collect-partial-scope"
    assert driver.answer("FR-001")["gate"]["step_id"] == "confirm-partial-auth"
    charter = driver.answer("authorize-selected-scope")
    assert charter.get("type") == "gate" and charter["gate"]["step_id"] == "review-feature-governance", charter
    if not approve_charter:
        rejected = driver.answer("reject")
        assert rejected["status"] == "aborted"
        assert json.loads((project / ".sdd/governance.json").read_bytes())["version"] == "1.0.0"
        return
    apply_req = driver.answer("approve-governance")["request"]
    assert apply_req["step_id"] == "apply-governance"
    apply_proposal(driver, apply_req)
    tasks_req = driver.reply("apply-governance", result={"outcome": "APPLIED"})["request"]
    assert tasks_req["step_id"] == "tasks"
    assert json.loads((project / ".sdd/governance.json").read_bytes())["version"] == "1.1.0"


@pytest.mark.parametrize(("intent", "expected_auth"), [("build", "FIX_AUTHORIZED"), ("design", "")])
def test_bug_package_authority_propagates_to_cycle_evaluation(project, monkeypatch, intent, expected_auth):
    cc = _load_contract_check()
    original = cc.evaluate_cycle_state
    captured = []

    def spy(project_root, *, inputs):
        captured.append(dict(inputs))
        return original(project_root, inputs=inputs)

    monkeypatch.setattr(cc, "evaluate_cycle_state", spy)
    driver = UnifiedDriver(project, "Handle BUG-001", delivery_intent=intent)
    driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-001", "findings": ["F-001"]})
    action = driver.reply("qa-bug-review", result={"outcome": "PASS"})
    if intent == "build":
        assert action.get("request", {}).get("step_id") == "tasks", action
        action = driver.reply("tasks", result={"outcome": "BLOCKED", "summary": "Stop after cycle evaluation"})
    assert action["type"] == "done"
    assert captured and captured[-1]["bug_auth_outcome"] == expected_auth
