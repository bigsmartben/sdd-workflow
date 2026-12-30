"""Regressions against the decision boundary, using the shipped reference product."""

import json
from copy import deepcopy

import pytest

from sdd_workflow.workflows.step.validate import _load_contract_check
from tests.governance import ratify
from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json, stage_deliver_exit

cc = _load_contract_check()


@pytest.fixture()
def delivery(tmp_path):
    ratify(tmp_path)
    fixture = stage_deliver_exit(tmp_path)
    fixture["auth"]["scope"]["included"] = ["ALL"]
    return {"authorization": fixture["auth"], "converge": fixture["converge"], "deliverable": fixture["deliverable"]}


def test_omitting_both_qa_rows_cannot_reduce_all(tmp_path, delivery):
    for name in ("required_conditions", "required_verifications"):
        rows = delivery["converge"][name]
        rows[:] = [row for row in rows if row["condition_ref"] != "FR-002"]
    result = cc.check_deliver_exit(tmp_path, inputs=delivery)
    assert not result["valid"]
    assert any("FR-002" in row["message"] for row in result["violations"])


def test_batch_green_is_not_proof_for_another_target(tmp_path, delivery):
    plan = make_deliver_exit_tasks_json(status="COMPLETED")
    (tmp_path / "tasks.json").write_text(json.dumps(plan))
    reports = delivery["converge"]["test_reports"]
    reports[0]["target_refs"] = ["FR-999"]
    result = cc.check_tasks(tmp_path, "tasks.json", mode="completion", assigned_tasks=["T001"],
                            completed_tasks=["T001"], test_reports=reports, product_version="1.0.0")
    assert not result["valid"]
    assert any("T001" in row["message"] for row in result["violations"])


def test_changing_layer_does_not_reassign_proof(tmp_path, delivery):
    report = delivery["converge"]["test_reports"][0]
    report["layer"] = "DELIVERABLE"
    report["target_refs"] = ["FR-001"]
    result = cc.check_deliver_exit(tmp_path, inputs=delivery)
    assert not result["valid"]
    assert any("FR-001" in row["message"] and "UNIT" in row["message"] for row in result["violations"])


def test_invalid_governance_hierarchy_and_dependencies(tmp_path):
    ratify(tmp_path)
    policy = json.loads((tmp_path / ".sdd/governance.json").read_bytes())
    policy["boundaries"] = [{"kind": "CMP", "id": "CMP-WEB", "responsibility": "UI",
                              "owned_paths": ["ui"], "allowed_dependencies": ["CMP-MISSING"]}]
    codes = {v["code"] for v in cc.validate_governance_policy(tmp_path, policy)}
    assert {"INVALID_BOUNDARY_PARENT", "INVALID_DEPENDENCY"} <= codes


def test_generic_refactor_success_requires_verified_exit(tmp_path):
    ratify(tmp_path)
    result = cc.evaluate_cycle_state(tmp_path, inputs={
        "primary_outcome": "REFACTOR", "work_kind": "REFACTOR", "converge_outcome": "CONVERGED",
    })
    assert result["outcome"] == "BLOCKED"


def _reference_baseline(root, inputs):
    source = cc._stage05_source_info(root, None, contract_path=inputs["authorization"]["contract_path"])
    errors = []
    rows, decisions = cc._derive_baseline(root, source, inputs["authorization"], errors)
    assert not errors, errors
    return rows, decisions


def test_full_and_partial_scope_include_distinct_criteria(tmp_path, delivery):
    rows, _ = _reference_baseline(tmp_path, delivery)
    refs = {row["condition_id"] for row in rows}
    assert {"UAT-001/SJ1/HUMAN_JUDGMENT", "FR-001/UNIT", "FR-002/UNIT", "SC-001/INTEGRATION",
            "proto:retry-entry/DELIVERABLE", "GOV-PHASE/DELIVERABLE", "OBL-001/AC1/UNIT"} <= refs
    delivery["authorization"]["scope"]["excluded"] = ["FR-002"]
    partial, _ = _reference_baseline(tmp_path, delivery)
    delivery["authorization"]["scope"]["included"] = ["FR-001"]
    selected, _ = _reference_baseline(tmp_path, delivery)
    assert {r["condition_id"] for r in partial} == {r["condition_id"] for r in selected}
    assert not {"FR-002", "UAT-001", "proto:retry-list"} & {r["source_id"] for r in selected}
    assert {"FR-001", "UAT-002", "GOV-PHASE"} <= {r["source_id"] for r in selected}


def test_plan_cannot_borrow_layer_from_other_requirement(tmp_path, delivery):
    from tests.workflows._exit_fixtures import reference_plan

    plan = reference_plan()
    conditions, _ = _reference_baseline(tmp_path, delivery)
    module = cc._conditions()
    metrics = module.assign(deepcopy(conditions), plan, set())
    assert metrics["numerator"] == metrics["denominator"] > 10
    row = next(row for row in plan["verification_coverage"] if row["condition_id"] == "FR-002/UNIT")
    row["layer"] = "INTEGRATION"
    gaps = module.assign(conditions, plan, set())
    assert gaps["missing"] == ["FR-002/UNIT"]
    assert gaps["numerator"] == gaps["denominator"] - 1


def test_every_uat_criterion_requires_an_individual_mapping(tmp_path, delivery):
    source = cc._stage05_source_info(tmp_path, None, contract_path=delivery["authorization"]["contract_path"])
    source["uat_doc"]["scenarios"][0]["pass_criteria"].append("Retry preserves the original score.")
    inv = cc._build_contract_id_sets(source["contract_doc"], source["uat_doc"], None)
    rows, errors = cc._conditions().derive(source, inv, inv["all_known"], set())
    assert not errors
    assert {row["condition_ref"] for row in rows if row["source_id"] == "UAT-001"} == {
        "UAT-001/PC1", "UAT-001/PC2", "UAT-001/SJ1"
    }


def test_rule_exemption_survives_only_equivalent_scope():
    module = cc._conditions()
    catalog = {"rules_version": "1.0.0", "domains": [{"domain_id": "DOM-WEB", "rules": [
        {"rule_id": "DOM-WEB-001", "severity": "REQUIRED", "version": "1.0.0",
         "qa_positive_checks": ["Retry succeeds"], "qa_negative_checks": ["Failure retains input"]}
    ]}], "cross_domain_rules": []}
    contract = {"revision": "v1", "requirements": [{"req_id": "FR-001", "statement": "Display status."}]}
    item = {"rule_id": "DOM-WEB-001", "applicability": "NOT_APPLICABLE", "conclusion": "PASS", "basis": "Static display without controls.",
            "target_refs": ["FR-001"], "qa_approved_exemption": True}
    def resolve(items, previous=None):
        return module.applicable_rules(contract, catalog, {"DOM-WEB"}, items, approved=previous)
    approved = resolve([item])
    assert approved[0]["status"] == "EXEMPT"
    assert resolve([], approved) == approved
    assert resolve([{**item, "target_refs": ["ALL"]}])[0]["status"] == "UNRESOLVED"
    contract["requirements"].append({"req_id": "FR-002", "statement": "Submit form."})
    assert resolve([], approved)[0]["status"] == "UNRESOLVED"
    passed = resolve([{"rule_id": "DOM-WEB-001", "conclusion": "PASS", "target_refs": ["FR-001", "FR-002"]}])
    assert passed[0]["negative"] == ["Failure retains input"]


def _boundary(name, parent=None, paths=(), deps=()):
    return {"id": name, "parent_id": parent, "kind": name.split("-")[0], "responsibility": name,
            "owned_paths": list(paths), "allowed_dependencies": list(deps)}


def test_actual_import_cannot_hide_behind_unchanged_governance(tmp_path):
    ratify(tmp_path)
    path = tmp_path / ".sdd/governance.json"
    policy = json.loads(path.read_bytes())
    assert cc.validate_governance_policy(tmp_path, policy) == []
    policy["boundaries"] = [
        _boundary("SYS-APP"), _boundary("SUB-APP", "SYS-APP"),
        _boundary("CMP-UI", "SUB-APP", ["ui"], ["CMP-API"]), _boundary("CMP-API", "SUB-APP", ["api"], ["CMP-DB"]),
        _boundary("CMP-DB", "SUB-APP", ["db"]),
    ]
    assert cc.validate_governance_policy(tmp_path, policy) == []
    path.write_text(json.dumps(policy))
    for name in ("ui", "api", "db"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "service.py").write_text("pass")
    ui = tmp_path / "ui/service.py"
    ui.write_text("from api import service")
    errors = []
    assert cc._check_implementation(tmp_path, errors)[0]["allowed"] and not errors
    before = path.read_bytes()
    ui.write_text("from db import service")
    edges = cc._check_implementation(tmp_path, errors)
    assert errors[0]["code"] == "PROHIBITED_DEPENDENCY"
    assert edges[0]["target"] == "CMP-DB"
    assert path.read_bytes() == before
    policy["boundaries"][-1]["allowed_dependencies"] = ["CMP-UI"]
    policy["boundaries"][-1]["owned_paths"] = ["ui"]
    policy["boundaries"][-1]["parent_id"] = "SYS-APP"
    assert {v["code"] for v in cc.validate_governance_policy(tmp_path, policy)} >= {
        "DEPENDENCY_CYCLE", "INVALID_OWNERSHIP", "INVALID_BOUNDARY_PARENT"
    }


@pytest.mark.parametrize("outcome", ["SKIPPED", "FAILED"])
def test_green_case_cannot_mask_another_bound_result(tmp_path, outcome):
    import hashlib

    from tests.workflows._exit_fixtures import reference_delivery

    ratify(tmp_path)
    fx = reference_delivery(tmp_path)
    report = fx["converge"]["test_reports"][-1]
    raw = tmp_path / report["path"]
    doc = json.loads(raw.read_bytes())
    doc["cases"].append({"test_id": "required-negative", "status": outcome})
    raw.write_text(json.dumps(doc))
    report["digest"] = "sha256:" + hashlib.sha256(raw.read_bytes()).hexdigest()
    report["case_bindings"].append({"test_id": "required-negative", "layer": "UNIT", "condition_refs": ["FR-001"]})
    result = cc.check_deliver_exit(tmp_path, inputs={"converge": fx["converge"], "authorization": fx["auth"],
                                                   "deliverable": fx["deliverable"]})
    assert any(v["code"] == "CONFLICTING_VERIFICATION_RESULTS" and "FR-001" in v["message"]
               for v in result["violations"]), result["violations"]


def test_reviewed_exclusions_and_cross_domain_criteria_follow_scope(tmp_path, delivery):
    source = cc._stage05_source_info(tmp_path, None, contract_path=delivery["authorization"]["contract_path"])
    doc = source["contract_doc"]
    doc["scope_items"] = [{"scope_id": "SCOPE-003", "target_refs": ["FR-002"], "status": "EXCLUDED"}]
    doc["cross_domain_conditions"] = [{"condition_id": "COND-001", "target_refs": ["FR-001"],
                                       "acceptance_criteria": ["Visible when eligible", "No mutation on denial"]}]
    scenarios = source["uat_doc"]["scenarios"]
    assert cc.authorized_uats(scenarios, ["FR-001"], [], doc) == {"UAT-002"}
    assert cc.authorized_uats(scenarios, ["ALL"], ["SCOPE-003"], doc) == {"UAT-002"}
    for scope in (["ALL"], ["FR-001"]):
        errors = []
        rows, _ = cc._derive_baseline(tmp_path, source, {"included": scope, "excluded": ["SCOPE-003"]}, errors)
        assert not errors
        assert {r["condition_ref"] for r in rows if r["source_id"] == "COND-001"} == {"COND-001/AC1", "COND-001/AC2"}
        assert "FR-002" not in {r["source_id"] for r in rows}


def test_batch_maps_each_task_and_rejects_colliding_reports(tmp_path, delivery):
    from tests.workflows._exit_fixtures import reference_report

    report = reference_report(tmp_path)
    errors = []
    loaded = cc._load_report_set(tmp_path, [report, report], "1.0.0", "v1", errors, allow_before=False)
    assert len(loaded) == 1 and not errors
    conditions = [{"condition_ref": ref, "source_id": ref, "layer": "UNIT", "responsible_task": task}
                  for ref, task in (("FR-001", "T001"), ("FR-002", "T002"))]
    for task in ("T001", "T002"):
        cc._verify_task_proof({"task_id": task}, conditions, loaded, [], errors)
    assert not errors
    altered = deepcopy(report)
    altered["case_bindings"][0]["condition_refs"].remove("FR-002")
    cc._load_report_set(tmp_path, [report, altered], "1.0.0", "v1", errors, allow_before=False)
    assert [e["code"] for e in errors] == ["CONFLICTING_VERIFICATION_RESULTS"]
    errors.clear()
    reduced = cc._load_report_set(tmp_path, [altered], "1.0.0", "v1", errors, allow_before=False)
    for task in ("T001", "T002"):
        cc._verify_task_proof({"task_id": task}, conditions, reduced, [], errors)
    assert [e["path"] for e in errors] == ["T002"]


def test_semantic_review_requires_live_source_citations(tmp_path):
    source = tmp_path / "app.py"
    source.write_text("offline = True")
    rows = [{"source_id": "INV-001"}]
    review = {"condition_ref": "INV-001", "basis": "app.py selects local storage.",
              "source_digests": {"app.py": cc.sha256_digest(source)}, "conclusion": "PASS"}
    errors = []
    assert not cc._record_governance(tmp_path, rows, {}, errors)
    assert errors[0]["code"] == "UNVERIFIED_GOVERNANCE"
    errors.clear()
    qa = {"governance_reviews": [review]}
    assert cc._record_governance(tmp_path, rows, qa, errors) == [review]
    assert not errors
    source.write_text("offline = False")
    cc._record_governance(tmp_path, rows, qa, errors)
    assert errors[0]["code"] == "STALE_EVIDENCE"


def test_cleanup_postcheck_requires_stable_head_and_every_planned_change(tmp_path):
    import subprocess

    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
                                       cwd=tmp_path, text=True).strip()
    git("init", "-q")
    old = tmp_path / "old.txt"
    old.write_text("old")
    git("add", "old.txt")
    git("commit", "-qm", "baseline")
    head = git("rev-parse", "HEAD")

    def check(*paths, commit=head):
        return cc.cleanup_plan_check(tmp_path, inputs={"phase": "post_apply", "expected_base_commit": commit,
                                                     "planned_paths": list(paths)})
    for path in (".sdd/governance.json", ".sdd/contracts/rules.json", ".sdd/workflows/runs/id/state.json"):
        assert check(path)["violations"][0]["code"] == "CLEANUP_PROTECTED_PATH"
    assert not check("old.txt", commit="old")["valid"]
    assert check("old.txt")["violations"][0]["code"] == "CLEANUP_INCOMPLETE"
    git("mv", "old.txt", "new.txt")
    assert "old.txt" in check("new.txt")["unexpected_paths"]
    assert check("old.txt", "new.txt")["outcome"] == "CLEAN_SCOPE_VERIFIED"
