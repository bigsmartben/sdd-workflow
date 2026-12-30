"""Regression coverage for rendered prototype review and delivery evidence."""

import json

import pytest

from sdd_workflow.core.install import core_install
from sdd_workflow.workflows.step.validate import _load_contract_check
from tests.governance import ratify
from tests.workflows._exit_fixtures import add_ui_evidence, make_deliver_exit_tasks_json, stage_deliver_exit
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver, _legacy_build_qa_coverage_report

cc = _load_contract_check()
VIEWS = ["390x844", "1280x800"]


@pytest.mark.parametrize("gap", ["omitted", "dead_control", "clipped", "stale", "missing_basis"])
def test_anchors_alone_do_not_admit_a_prototype(tmp_path, gap):
    core_install(tmp_path, source="prototype-review")
    ratify(tmp_path)
    driver = UnifiedDriver(tmp_path, "Build an order list")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "context_kind": "feature",
                                         "scope_included": ["Deliver feature"], "scope_excluded": []})
    driver.answer("confirm-requirements")
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    driver.reply("specify", result={"outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED",
                                    "contract_revision": "v1", "contract_id": "fixture"})
    draft = tmp_path / "specs/001-fixture/v1/contract.json"
    if gap == "missing_basis":
        doc = json.loads(draft.read_bytes())
        del doc["prototype"]["comparison"]
        draft.write_text(json.dumps(doc), encoding="utf-8")
    report = _legacy_build_qa_coverage_report(tmp_path, driver.run, "qa-spec-review")
    if gap == "omitted":
        del report["ui_checks"]
    elif gap == "dead_control":
        report["ui_checks"][0]["behavior"] = "FAILED"
    elif gap == "clipped":
        report["ui_checks"][0]["visual"] = "FAILED"
    elif gap == "stale":
        draft.with_name("prototype.html").write_text('<main data-spec-ref="main-view">changed</main>', encoding="utf-8")
    action = driver.reply("qa-spec-review", result={"outcome": "PASS", "qa_coverage_report": report})
    assert action["request"]["step_id"].endswith("repair-draft")
    assert json.loads(draft.read_bytes())["lifecycle_state"] == "DRAFT"


@pytest.fixture
def delivery(tmp_path):
    ratify(tmp_path)
    staged = stage_deliver_exit(tmp_path)
    contract_path = tmp_path / staged["contract_path"]
    contract = json.loads(contract_path.read_bytes())
    contract["prototype"]["comparison"] = {
        "viewports": VIEWS, "locale": "zh-CN", "allowed_variation": "Ignore timestamp values only."
    }
    contract_path.write_text(json.dumps(contract), encoding="utf-8")
    staged = stage_deliver_exit(tmp_path)
    record = staged["converge"]["evidence_records"][0]
    add_ui_evidence(tmp_path, staged["contract_path"], record)
    record["producer"]["producer_id"] = "sdd-qa"
    return dict(authorization=staged["authorization_path"], deliverable=staged["deliverable"], converge=staged["converge"])


def test_comparison_without_bound_artifacts_is_not_reusable(tmp_path, delivery):
    record = delivery["converge"]["evidence_records"][0]
    assert cc.check_evidence(tmp_path, record)["reusable"]
    record["actual_result"]["artifacts"] = []
    assert not cc.check_evidence(tmp_path, record)["reusable"]


def test_current_build_with_paired_renders_and_behavior_passes(tmp_path, delivery):
    result = cc.check_deliver_exit(tmp_path, inputs=delivery)
    assert result["valid"], result


@pytest.mark.parametrize("gap", ["mobile", "hidden", "retry", "stale", "missing", "replaced",
                                 "locale", "role", "unbound", "build", "same_render", "implement_only"])
def test_passing_summary_cannot_hide_missing_or_failed_ui_checks(tmp_path, delivery, gap):
    qa = delivery["converge"]
    record = qa["evidence_records"][0]
    rows = record["actual_result"]["ui_checks"]
    row = rows[0]
    if gap == "mobile":
        rows.pop(0)
    elif gap == "hidden":
        row["visual"] = "FAILED"
    elif gap == "retry":
        row["behavior"] = "FAILED"
    elif gap == "stale":
        record["version_binding"]["contract_ref"]["content_digests"].pop("specs/001-wrong-char-retry/v1/prototype.html")
    elif gap == "missing":
        (tmp_path / row["product_render"]).unlink()
    elif gap == "replaced":
        (tmp_path / row["assertion_report"]).write_bytes(b"changed")
    elif gap in ("locale", "role"):
        row[gap] = "other"
    elif gap == "unbound":
        record["version_binding"]["source_digests"].pop(row["assertion_report"])
    elif gap == "build":
        qa["product_version"] = "2.0.0"
    elif gap == "same_render":
        row["product_render"] = row["prototype_render"]
    else:
        delivery["deliverable"]["evidence_records"] = qa.pop("evidence_records")
    result = cc.check_deliver_exit(tmp_path, inputs=delivery)
    assert not result["valid"], gap


def test_planning_requires_observable_deliverable_check_for_each_ui_journey(tmp_path, delivery):
    tasks = make_deliver_exit_tasks_json()
    path = "specs/001-wrong-char-retry/v1/tasks.json"
    inputs = dict(tasks_path=path, authorized_refs=["ALL"], strict=True)
    (tmp_path / "review.txt").write_text("Checked the task graph.", encoding="utf-8")

    def review():
        (tmp_path / path).write_text(json.dumps(tasks), encoding="utf-8")
        snapshot = cc.stage05_review_snapshot(tmp_path, inputs=inputs)
        return cc.validate_stage05_review(tmp_path, inputs=dict(
            inputs, expected_review_snapshot=snapshot, qa_review_result={"outcome": "PASS"},
            qa_review_evidence=["review.txt"],
        ))

    assert review()["valid"]
    tasks["verification_coverage"][-1]["layer"] = "UNIT"
    assert "MISSING_UI_OWNER" in {v["code"] for v in review()["violations"]}


def test_partial_scope_excludes_unrelated_journeys(tmp_path, delivery):
    record = delivery["converge"]["evidence_records"][0]
    source = cc._stage05_source_info(tmp_path, None, contract_path="specs/001-wrong-char-retry/v1/contract.json")
    scope = {"included": ["FR-001"], "excluded": ["FR-002"]}
    rows = record["actual_result"]["ui_checks"]
    rows[:] = [row for row in rows if row["uat_id"] == "UAT-002"]
    violations = []
    cc._check_ui_evidence(source, [record], "1.0.0", violations, scope=scope)
    assert not violations
    rows.pop()
    cc._check_ui_evidence(source, [record], "1.0.0", violations, scope=scope)
    assert {v["code"] for v in violations} == {"MISSING_UI_EVIDENCE"}


def test_changed_baseline_cannot_remove_comparison_at_exit(tmp_path, delivery):
    path = tmp_path / "specs/001-wrong-char-retry/v1/contract.json"
    contract = json.loads(path.read_bytes())
    del contract["prototype"]["comparison"]
    path.write_text(json.dumps(contract), encoding="utf-8")
    result = cc.check_deliver_exit(tmp_path, inputs=delivery)
    assert "STALE_UI_BASELINE" in {v["code"] for v in result["violations"]}


def test_qa_can_cite_a_reproducible_evidence_file(tmp_path, delivery):
    qa = delivery["converge"]
    path = "evidence/qa/EVD-010.json"
    (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / path).write_text(json.dumps(qa["evidence_records"][0]), encoding="utf-8")
    qa["evidence_records"] = [path]
    assert cc.check_deliver_exit(tmp_path, inputs=delivery)["valid"]


def test_task_completion_needs_checks_for_assigned_ui_scenarios(tmp_path, delivery):
    tasks = make_deliver_exit_tasks_json(status="COMPLETED", verified_evidence_refs=["EVD-010"])
    path = "specs/001-wrong-char-retry/v1/tasks.json"
    (tmp_path / path).write_text(json.dumps(tasks), encoding="utf-8")
    record = delivery["converge"]["evidence_records"][0]
    record["producer"]["producer_id"] = "sdd-implementer"

    def complete():
        return cc.check_tasks(tmp_path, path, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
                              evidence_records=[record], product_version="1.0.0", work_kind="DELIVER")

    assert complete()["valid"]
    record["actual_result"]["ui_checks"].pop()
    assert not complete()["valid"]
