"""Regression evidence for decision integrity and interrupted UAT settlement."""

import json

import pytest

from sdd_workflow.core.data_contracts import record_human_decision
from sdd_workflow.core.install import core_install
from sdd_workflow.file_helper import FileHelper
from sdd_workflow.workflows.base import StepContext
from sdd_workflow.workflows.step.gate import (
    _execute_freeze_contract,
    _execute_record_uat_round,
    compute_gate_binding_digest,
)
from sdd_workflow.workflows.step.validate import _load_contract_check
from tests.governance import proposal, ratify
from tests.test_prototype_only_review import CONTRACT, _decisions, _draft
from tests.workflows._exit_fixtures import stage_deliver_exit
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver


@pytest.fixture
def project(tmp_path):
    core_install(tmp_path, source="test-decision")
    ratify(tmp_path)
    return tmp_path


def test_product_gate_cannot_ratify_a_valid_governance_proposal(project):
    cc = _load_contract_check()
    binding = {
        "governance_proposal": proposal(project),
        "governance_fingerprint": cc.check_engineering_governance(project)["fingerprint"],
    }
    res = record_human_decision(
        project, decision_kind="GOVERNANCE_DECISION", object_kind="governance",
        object_id="project-governance", version="1.1.0", digest_paths=[], included=["ALL"],
        gate_decision={"step_id": "review-prototype", "gate_id": "ui", "choice": "confirm-prototype",
                       "binding": binding, "binding_digest": compute_gate_binding_digest(binding)},
    )
    assert not res["valid"] and res["violations"][0]["code"] == "DECISION_KIND_MISMATCH"
    assert len(list((project / "decisions").glob("DEC-*.json"))) == 1


def test_legacy_freeze_does_not_approve_same_revision_edit(project):
    driver = _draft(project)
    binding = driver.next()["gate"]["binding"]
    p = project / CONTRACT
    original = p.read_bytes()
    p.write_bytes(original + b" ")
    ctx = StepContext(project_root=str(project))
    with pytest.raises(ValueError):
        _execute_freeze_contract({"path": CONTRACT}, project, ctx, {"binding": binding})
    assert p.read_bytes() == original + b" "


@pytest.mark.parametrize("target", ["draft", "prototype", "uat", "catalog"])
def test_review_invalidated_before_freeze(project, target):
    driver = _draft(project)
    gate = driver.next()["gate"]
    contract = json.loads((project / CONTRACT).read_bytes())
    if target == "catalog":
        rules = project / ".sdd/contracts/domain-rules.json"
        doc = json.loads(rules.read_bytes())
        doc["domains"][0]["rules"][0]["qa_positive_checks"].append("Exercise retry")
        rules.write_text(json.dumps(doc))
    else:
        f = project / (CONTRACT if target == "draft" else contract[target]["path"])
        f.write_bytes(f.read_bytes() + b" ")
    assert driver.answer("approve-and-build")["status"] == "failed"
    assert gate["binding"]["contract_revision"] == contract["revision"]
    assert json.loads((project / CONTRACT).read_bytes())["lifecycle_state"] == "DRAFT"
    assert not _decisions(project)


def _record(project, text, gid, **updates):
    action = {"path": "acceptance.json", "contract_id": "export", "contract_revision": "v1",
              "product_version": "1", "uat_path": "uat.json", **updates}
    if not (project / "uat.json").exists():
        (project / "uat.json").write_text(json.dumps({"scenarios": [{"uat_id": "UAT-001"}, {"uat_id": "UAT-002"}]}))
    return _execute_record_uat_round(action, project, StepContext(project_root=str(project)), text, {"gate_id": gid})


@pytest.mark.parametrize("text", ["Export is broken", "pass-batch is not my answer", "confirm-and-signoff later", "pause"])
def test_feedback_preserves_deviation_and_pending_items(project, text):
    _record(project, "report-deviations UAT-001: permission error", "1")
    _record(project, text, "2")
    rounds = json.loads((project / "acceptance.json").read_bytes())["rounds"]
    assert rounds[1]["feedback_choice"] == text
    assert [s["status"] for s in rounds[1]["uat_progress"]] == ["DEVIATION", "PENDING"]
    assert _record(project, text, "2")["idempotent"]
    with pytest.raises(ValueError):
        _record(project, "pass-batch", "2")


@pytest.mark.parametrize("scope", [{"included": ["UAT-001"]}, {"included": ["ALL"], "excluded": ["UAT-002"]}])
def test_advance_only_authorized_batch(project, scope):
    _record(project, "pass-batch", "1", **scope)
    path = project / "acceptance.json"
    before = path.read_bytes()
    assert [s["status"] for s in json.loads(before)["rounds"][0]["uat_progress"]] == ["FEEDBACK_PASSED", "PENDING"]
    with pytest.raises(ValueError):
        _record(project, "confirm-and-signoff UAT-002", "2", **scope)
    assert path.read_bytes() == before


def _accept(project, fx=None):
    fx = fx or stage_deliver_exit(project)
    driver = UnifiedDriver(project, "Accept product")
    gate = driver.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature",
                                                "engineering_exit_path": fx["state_path"]})["gate"]
    assert gate["step_id"] == "collect-uat-feedback"
    return driver


@pytest.mark.parametrize("two_step", [False, True])
def test_separate_signoffs_keep_prior_acceptance_on_same_build(project, two_step):
    fx = stage_deliver_exit(project)
    for number in (1, 2):
        driver = _accept(project, fx)
        uid = f"UAT-{number:03d}"
        if two_step:
            assert driver.answer("pass-batch")["gate"]["step_id"] == "confirm-signoff"
            done = driver.answer(f"signoff-item {uid}")
        else:
            done = driver.answer(f"confirm-and-signoff {uid}")
        assert done["status"] == "completed"
        state = json.loads((project / "evidence/state/accept-exit.json").read_bytes())
        accepted = [row["uat_id"] for row in state["uat_progress"] if row["status"] == "ACCEPTED"]
        assert accepted == ["UAT-001", "UAT-002"][:number]
        assert not set(accepted).intersection(state["domain_result"].get("remaining_items", []))
        ledger = project / "specs/001-wrong-char-retry/v1/acceptance.json"
        latest = json.loads(ledger.read_bytes())["rounds"][-1]
        assert latest["signoff_refs"] == [state["human_decision"]["decision_id"]]
        assert [row["uat_id"] for row in latest["uat_progress"] if row["status"] == "ACCEPTED"] == accepted
        assert _load_contract_check().verify_authorization(project, state["human_decision"])["valid"]


def test_prior_signoff_does_not_survive_deviation_or_transfer_to_another_build(project):
    driver = _accept(project)
    assert driver.answer("confirm-and-signoff UAT-001")["status"] == "completed"
    path = "specs/001-wrong-char-retry/v1/acceptance.json"
    ledger = project / path
    doc = json.loads(ledger.read_bytes())
    first = doc["rounds"][0]
    target = dict(path=path, contract_id=doc["contract_id"], contract_revision=first["contract_revision"],
                  uat_path="specs/001-wrong-char-retry/v1/uat.json")
    _record(project, "pause", "other", product_version="2.0.0", **target)
    _record(project, "report-deviations UAT-001: broken", "reopen", product_version=first["product_version"], **target)
    original, other, reopened = json.loads(ledger.read_bytes())["rounds"]
    assert original == first
    assert all(row["status"] == "PENDING" for row in other["uat_progress"])
    assert reopened["uat_progress"][0]["status"] == "DEVIATION"
    assert not other["signoff_refs"] and not reopened["signoff_refs"]


def test_uat_recovery_does_not_publish_signoff_early(project, monkeypatch):
    driver = _accept(project)
    write = FileHelper.write_bytes

    class Interrupted(BaseException):
        pass

    def crash(self, path, *args, **kwargs):
        if str(path).startswith("decisions/DEC-"):
            raise Interrupted()
        return write(self, path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(FileHelper, "write_bytes", crash)
        with pytest.raises(Interrupted):
            driver.answer("confirm-and-signoff")
    ledger = project / "specs/001-wrong-char-retry/v1/acceptance.json"
    pending = json.loads(ledger.read_bytes())["rounds"][0]
    assert all(row["status"] != "ACCEPTED" for row in pending["uat_progress"])
    assert "ACCEPTANCE_SIGNOFF" not in _decisions(project)
    assert driver.answer("confirm-and-signoff")["status"] == "completed"
    assert len(json.loads(ledger.read_bytes())["rounds"]) == 1
    exit_state = json.loads((project / "evidence/state/accept-exit.json").read_bytes())
    assert exit_state["domain_result"]["outcome"] == "ACCEPTED"
    assert all(row["status"] == "ACCEPTED" for row in exit_state["uat_progress"])


@pytest.mark.parametrize("after_write", [False, True])
def test_confirm_signoff_replays_interrupted_ledger_update(project, monkeypatch, after_write):
    driver = _accept(project)
    gate = driver.answer("pass-batch")["gate"]
    path = gate["binding"]["acceptance"]["acceptance_path"]
    ledger = project / path
    write = FileHelper.write_bytes

    class Interrupted(BaseException):
        pass

    def crash(self, target, *args, **kwargs):
        if str(target) == path:
            if after_write:
                write(self, target, *args, **kwargs)
            raise Interrupted()
        return write(self, target, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(FileHelper, "write_bytes", crash)
        with pytest.raises(Interrupted):
            driver.answer("signoff-item UAT-001")
    decision = _decisions(project)["ACCEPTANCE_SIGNOFF"]
    assert _load_contract_check().verify_authorization(project, decision)["valid"] is after_write
    assert driver.answer("signoff-item UAT-001")["status"] == "completed"
    assert _load_contract_check().verify_authorization(project, decision)["valid"]
    current, = json.loads(ledger.read_bytes())["rounds"]
    assert current["signoff_refs"] == [decision["decision_id"]]
    assert [r["status"] for r in current["uat_progress"]] == ["ACCEPTED", "FEEDBACK_PASSED"]


@pytest.mark.parametrize("choice", ["Export is broken", "confirm-and-signoff after it is fixed"])
def test_ordinary_feedback_persists_without_a_signoff(project, choice):
    driver = _accept(project)
    assert driver.answer(choice)["status"] == "completed"
    exit_state = json.loads((project / "evidence/state/accept-exit.json").read_bytes())
    assert exit_state["domain_result"]["outcome"] == "PAUSED"
    assert exit_state["human_decision_state"] == "PENDING"
    assert "ACCEPTANCE_SIGNOFF" not in _decisions(project)


@pytest.mark.parametrize("target", ["ledger", "uat", "engineering_exit"])
def test_reject_stale_signoff_before_publishing_decision(project, target):
    driver = _accept(project)
    gate = driver.answer("pass-batch")["gate"]
    entry = gate["binding"]["acceptance"]
    key = "acceptance_path" if target == "ledger" else target + "_path"
    path = project / entry[key]
    path.write_bytes(path.read_bytes() + b" ")
    assert driver.answer("signoff-release")["status"] == "failed"
    assert "ACCEPTANCE_SIGNOFF" not in _decisions(project)


def test_no_decision_published_for_unpassed_scenarios(project):
    driver = _accept(project)
    driver.answer("pass-batch UAT-001")
    assert driver.answer("signoff-item UAT-002")["status"] == "failed"
    assert "ACCEPTANCE_SIGNOFF" not in _decisions(project)


def test_recover_non_ui_approval_after_frozen_write(project, monkeypatch):
    driver = _draft(project, "build", ui=False, before_author=True)
    write = FileHelper.write_bytes

    class Interrupted(BaseException):
        pass

    def crash(self, path, *args, **kwargs):
        if str(path).startswith("decisions/events/") and json.loads(args[0]).get("committed"):
            raise Interrupted()
        return write(self, path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(FileHelper, "write_bytes", crash)
        with pytest.raises(Interrupted):
            driver.reply("specify", result={"outcome": "DRAFT_READY", "prototype_applicability": "NOT_APPLICABLE",
                                            "contract_id": "fixture", "contract_revision": "v1",
                                            "scope_included": ["Deliver feature"]})
    partial = _decisions(project)
    assert not _load_contract_check().verify_authorization(project, partial["REVIEW_APPROVAL"])["valid"]
    driver.engine().resume(driver.run)
    assert driver.next()["request"]["step_id"] == "tasks"
    assert _decisions(project) == partial
    assert _load_contract_check().verify_authorization(project, partial["REVIEW_APPROVAL"])["valid"]


def test_catalog_change_requires_fresh_review_even_after_freeze(project):
    driver = _draft(project)
    driver.answer("confirm-prototype")
    review = _decisions(project)["REVIEW_APPROVAL"]
    cc = _load_contract_check()
    assert cc.verify_authorization(project, review)["valid"]
    path = project / ".sdd/contracts/domain-rules.json"
    catalog = json.loads(path.read_bytes())
    path.write_text(json.dumps(catalog, sort_keys=True))
    assert cc.verify_authorization(project, review)["valid"]
    catalog["domains"][0]["rules"][0]["qa_negative_checks"].append("Retry loses input.")
    path.write_text(json.dumps(catalog))
    result = cc.verify_authorization(project, review)
    assert "INVALID_REVIEW_EVENT" in {row["code"] for row in result["violations"]}
    assert _decisions(project)["REVIEW_APPROVAL"] == review
