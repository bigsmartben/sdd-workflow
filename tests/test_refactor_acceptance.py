"""Work packages and scoped architecture checks use the common acceptance loop."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from sdd_workflow.workflows.step.validate import _load_contract_check
from tests.governance import ratify
from tests.test_contract_acceptance import _boundary

cc = _load_contract_check()
dc = cc._import_data_contracts()
ROOT = Path(__file__).resolve().parents[1]


def package():
    doc = json.loads((ROOT / "templates/refactor-template.json").read_bytes())
    criterion = {"when": "100 orders, 10 workers", "observe": "P95 ms", "operator": "lte",
                 "expected": 200, "evidence": "same benchmark", "layer": "INTEGRATION"}
    doc.update(package_id="REF-234", revision="v3", scope={"included": ["T-001"], "excluded": ["T-002"]},
               behaviors=["Exactly one release"], findings=[{"finding_id": "F-001", "basis": "deferred"}],
               targets={"T-001": {"description": "Throughput", "paths": ["orders/cancel.py"],
                                  "criteria": {"AC-001": criterion, "AC-002": {**criterion, "observe": "P99 ms", "expected": 300}}},
                        "T-002": {"description": "Memory", "paths": ["orders/cancel.py"], "criteria": {"AC-001": criterion}}})
    return doc


def test_independent_criteria_and_shared_path():
    doc = package()
    inv = cc._build_contract_id_sets(None, None, doc)
    rows, errors = cc._conditions().derive({"source_doc": doc, "source_revision": "v3"}, inv,
                                           {"T-001", "REF-234"}, {"T-002"})
    assert not errors
    assert {r["condition_ref"] for r in rows} == {"REF-234", "T-001/AC-001", "T-001/AC-002"}
    covered = {("REF-234", "INTEGRATION"), ("T-001/AC-001", "INTEGRATION")}
    assert cc._conditions().assign(rows, {}, covered)["missing"] == ["T-001/AC-002/INTEGRATION"]
    assert "F-001" not in inv["findings"]
    assert set(cc._collect_expected_coverage_targets("refactor", doc, None, {}, {})[2]) == {
        "T-001/AC-001", "T-001/AC-002", "T-002/AC-001",
    }


def test_package_contract_rejects_ambiguous_or_removed_inputs(tmp_path):
    schema = dc.load_contract_schema(tmp_path, "refactor")
    doc = package()
    assert not dc.validate_schema(doc, schema)
    for invalid in ({"targets": {}}, {"targets": []}, {"refactor_type": "COMPOSITE"}, {"composite_types": []}):
        assert dc.validate_schema({**doc, **invalid}, schema)
    for field in ("when", "observe", "expected", "operator", "evidence", "layer"):
        bad = deepcopy(doc)
        del bad["targets"]["T-001"]["criteria"]["AC-001"][field]
        assert dc.validate_schema(bad, schema)


def orders(root):
    path = root / ".sdd/governance.json"
    path.parent.mkdir(exist_ok=True)
    policy = json.loads((ROOT / "templates/governance-template.json").read_bytes())
    for directory in ("orders", "inventory"):
        (root / directory).mkdir()
    for name in ("orders/filter", "inventory/api", "inventory/ledger"):
        (root / f"{name}.py").write_text("pass")
    (root / "orders/timeout.py").write_text("import inventory.ledger")
    (root / "orders/batch.py").write_text("import inventory.api")
    (root / "stock.json").write_text('{"release": "once"}')
    (root / "lint.py").write_text("pass")
    api = {"id": "IF-STOCK", "path": "inventory/api.py", "contract_ref": "stock.json"}
    policy["boundaries"] = [
        _boundary("SYS-APP"),
        {**_boundary("SUB-ORDERS", "SYS-APP", ["orders"], ["SUB-STOCK"]), "required_interfaces": ["IF-STOCK"]},
        {**_boundary("SUB-STOCK", "SYS-APP", ["inventory"]), "provided_interfaces": [api]},
        _boundary("CMP-LEDGER", "SUB-STOCK", ["inventory/ledger.py"]),
    ]
    policy["invariants"] = [
        {"id": "INV-001", "statement": "Release once", "applies_to": ["SUB-STOCK"], "checker_paths": ["lint.py"]},
        {"id": "INV-002", "statement": "System only", "boundary_ref": "SYS-APP", "scope": "SELF"},
    ]
    path.write_text(json.dumps(policy))
    ratify(root)
    return policy


def test_order_filter_batch_and_unification(tmp_path):
    policy = orders(tmp_path)
    assert not cc.validate_governance_policy(tmp_path, policy)
    project = cc.evidence_tools().ProjectInputs(tmp_path)
    module = cc._conditions()
    before = module.owned_snapshot(project)
    def inspect(*paths):
        errors = []
        edges = cc._check_implementation(tmp_path, errors, {
            "affected_paths": list(paths), "owned_sources": before,
            "conditions": [{"source_id": "FR-001", "governance_refs": ["SYS-APP", "SUB-ORDERS", "SUB-STOCK", "CMP-LEDGER", "INV-001"]}],
        })
        return edges, errors
    assert inspect("orders/filter.py") == ([], [])
    edges, errors = inspect("orders/batch.py")
    assert not errors and edges[0]["target"] == "SUB-STOCK"
    edges, errors = inspect("orders/timeout.py", "orders/batch.py")
    assert errors[0]["code"] == "PROHIBITED_DEPENDENCY" and errors[0]["path"] == "orders/timeout.py"
    batch = tmp_path / "orders/batch.py"
    for code in ("import inventory.ledger", "from . import timeout"):
        batch.write_text(code)
        _, errors = inspect("orders/filter.py")
        assert any(e["code"] == "PROHIBITED_DEPENDENCY" for e in errors)
    batch.write_text("import inventory.api")
    (tmp_path / "orders/timeout.py").write_text("import inventory.api")
    assert not inspect("orders/timeout.py", "orders/batch.py")[1]


@pytest.mark.parametrize(("kind", "sid"), [("contract", "FR-001"), ("bug", "F-001"), ("refactor", "T-001")])
def test_applicability_follows_the_selected_callers(tmp_path, kind, sid):
    orders(tmp_path)
    project = cc.evidence_tools().ProjectInputs(tmp_path)
    module = cc._conditions()

    def scope(path, **fields):
        row = {"affected_paths": [path], **fields}
        docs = {
            "contract": {"requirements": [{"req_id": sid, **row}]},
            "bug": {"findings": [{"finding_id": sid, **row}]},
            "refactor": {"artifact": "refactor-package", "targets": {
                sid: {"paths": [path], **fields}, "T-002": {"paths": ["orders/batch.py"], "interface_refs": ["IF-STOCK"]},
            }},
        }
        source = {"source_doc": docs[kind]}
        return module.planning_policy(project, source, {sid})

    filtered = scope("orders/filter.py")
    assert {b["id"] for b in filtered["boundaries"]} == {"SYS-APP", "SUB-ORDERS"}
    assert filtered["invariants"] == [] and filtered["policy_inputs"] == {}
    for scoped in (scope("orders/batch.py"), scope("orders/timeout.py", interface_refs=["IF-STOCK"])):
        assert {b["id"] for b in scoped["boundaries"]} == {"SYS-APP", "SUB-ORDERS", "SUB-STOCK"}
        assert [row["id"] for row in scoped["invariants"]] == ["INV-001"]
        assert set(scoped["policy_inputs"]["SUB-STOCK"]) == {"stock.json"}
    with pytest.raises(ValueError, match="IF-MISSING"):
        scope("orders/filter.py", interface_refs=["IF-MISSING"])


def test_unreported_changes_and_unrelated_sources(tmp_path):
    orders(tmp_path)
    project = cc.evidence_tools().ProjectInputs(tmp_path)
    (tmp_path / "inventory/__init__.py").write_text("")
    (tmp_path / "orders/unrelated.py").write_text("not valid python!")
    (tmp_path / "orders/batch.py").write_text("from inventory import api")
    summary = {
        "affected_paths": ["orders/batch.py"], "owned_sources": cc._conditions().owned_snapshot(project),
        "writable_paths": {"T001": ["orders/batch.py"]}, "excluded_paths": [],
        "conditions": [{"source_id": "T-001", "governance_refs": ["SYS-APP", "SUB-ORDERS", "SUB-STOCK", "INV-001"]}],
    }
    errors = []
    edges = cc._check_implementation(tmp_path, errors, summary)
    assert not errors and edges[0]["target_path"] == "inventory/api.py"
    (tmp_path / "orders/filter.py").write_text("status = 1")
    cc._check_implementation(tmp_path, errors, summary)
    assert [(e["code"], e["path"]) for e in errors] == [("OUT_OF_AUTHORIZED_SCOPE", "orders/filter.py")]
    (tmp_path / "orders/batch.py").write_text("from . import unrelated")
    cc._check_implementation(tmp_path, errors, summary)
    assert errors[-1]["code"] == "UNVERIFIED_DEPENDENCY"


def test_provider_resolution_inheritance_and_checker_scope(tmp_path):
    policy = orders(tmp_path)
    module = cc._conditions()
    project = cc.evidence_tools().ProjectInputs(tmp_path)
    def scoped():
        return module.scoped_policy(project, ["orders/batch.py"], {"FR-001"}, module.implementation_edges(project, ["orders/batch.py"]))
    before = scoped()
    assert {r["id"] for r in before["invariants"]} == {"INV-001"}
    (tmp_path / "lint.py").write_text("check()")
    assert before["invariants"] == scoped()["invariants"]
    assert before["policy_inputs"] != scoped()["policy_inputs"]
    (tmp_path / "stock.json").unlink()
    assert "MISSING_INTERFACE_CONTRACT" in {r["code"] for r in cc.validate_governance_policy(tmp_path, policy)}
    api = policy["boundaries"][2]["provided_interfaces"].pop()
    assert "MISSING_INTERFACE_PROVIDER" in {r["code"] for r in cc.validate_governance_policy(tmp_path, policy)}
    policy["boundaries"][2]["provided_interfaces"] = [api, api]
    assert "AMBIGUOUS_INTERFACE" in {r["code"] for r in cc.validate_governance_policy(tmp_path, policy)}


@pytest.mark.parametrize("intent", ["ask", "build", "design", "reject"])
def test_revised_performance_package(tmp_path, intent):
    from sdd_workflow.core.install import core_install
    from tests.workflows._exit_fixtures import bind_refactor_result, refactor_package, specialist_report
    from tests.workflows.test_unified_sdd_workflow import UnifiedDriver, _stage_refactor_closeout, _write_tasks_file

    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    rid, revision = "REF-237", "v4"
    path = f"refactors/{rid}/{revision}/work-package.json"
    state, closeout, ev_paths = _stage_refactor_closeout(tmp_path, ref_id=rid, version=revision)
    doc = refactor_package(tmp_path, rid, revision)
    doc["targets"]["T-001"].update(description="Reduce batch latency", criteria={
        "AC-001": package()["targets"]["T-001"]["criteria"]["AC-001"]})
    doc["targets"]["T-002"] = deepcopy(doc["targets"]["T-001"])
    doc["targets"]["T-002"].update(description="Reduce memory usage")
    doc["targets"]["T-002"]["criteria"]["AC-001"]["observe"] = "Peak RSS in MB"
    doc["scope"]["excluded"] = ["T-002"]
    baseline = tmp_path / doc["baseline_records"][1]
    record = json.loads(baseline.read_bytes())
    record["subject"]["target_refs"].append("T-002/AC-001")
    record["actual_result"]["metrics"] = {"T-001/AC-001": 260, "T-002/AC-001": 240}
    baseline.write_text(json.dumps(record))
    doc["content_digests"][doc["baseline_records"][1]] = cc.sha256_digest(baseline)
    (tmp_path / path).write_text(json.dumps(doc))
    driver = UnifiedDriver(tmp_path, "Reduce batch P95 only", delivery_intent="ask" if intent == "reject" else intent)
    driver.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})
    driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "package_path": path})
    action = driver.next()
    if intent in {"reject", "ask"}:
        assert action["type"] == "gate"
        action = driver.answer("reject" if intent == "reject" else "approve")
    if intent in {"reject", "design"}:
        assert not {"sdd.tasks", "sdd.implement"} & set(driver.dispatched_operations())
        assert action["type"] != "gate"
        return
    assert action["request"]["operation"] == "sdd.tasks"
    decision = json.loads(action["request"]["args"])["authorization_path"]
    auth = json.loads((tmp_path / decision).read_bytes())
    assert auth["scope"] == doc["scope"]
    assert (auth["target"]["object_id"], auth["target"]["version"]) == (rid, revision)
    assert set(auth["target"]["content_digests"]) == {path, *doc["baseline_records"]}
    assert not cc.planning_conditions(tmp_path, path, decision, "REFACTOR")["issues"]
    task = f"- [ ] T001 [REFACTOR] Optimize | Refs: {rid} | Depends: none | Done when: P95 <= 200"
    tasks = _write_tasks_file(tmp_path, path.replace("work-package", "tasks"), [task])
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks, "work_kind": "REFACTOR"})
    action = driver.next()
    assert action["request"]["operation"] == "sdd.implement", action
    assert driver.next()["request"]["request_id"] == action["request"]["request_id"]
    phase = {"primary_outcome": "REFACTOR", "work_kind": "REFACTOR", "tasks_path": tasks,
             "converge_outcome": "PHASE_COMPLETED", "implement_outcome": "COMPLETE"}
    assert cc.evaluate_cycle_state(tmp_path, inputs=phase)["outcome"] == "MORE_TASKS_REMAINING"
    plan = json.loads((tmp_path / tasks).read_bytes())
    plan["tasks"][0]["refs"].append("T-002")
    (tmp_path / tasks).write_text(json.dumps(plan))
    check = cc.compute_task_assignment(tmp_path, tasks_path=tasks, work_kind="REFACTOR", package_path=path,
                                       authorization_ref=decision, authorized_refs=["ALL"])
    assert check["outcome"] == "BLOCKED" and not check["assigned_tasks"]
    _write_tasks_file(tmp_path, tasks, [task.replace("[ ]", "[X]")])
    assert cc.evaluate_cycle_state(tmp_path, inputs=phase)["outcome"] == "PHASE_COMPLETED"
    phase["implement_result"] = {"remaining_obligations": ["T-001/AC-001"]}
    assert cc.evaluate_cycle_state(tmp_path, inputs=phase)["outcome"] == "MORE_TASKS_REMAINING"
    bind_refactor_result(tmp_path, state, ev_paths)
    saved = json.loads((tmp_path / state).read_bytes())
    saved["domain_result"]["scope"].update(doc["scope"])
    saved["evidence_records"][1]["actual_result"]["metrics"]["T-001/AC-001"] = 195
    (tmp_path / state).write_text(json.dumps(saved))
    report = specialist_report(tmp_path, rid, "INTEGRATION", source="src/app.py")
    report["contract_revision"] = revision
    result = {"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0",
              "test_reports": [report], "evidence_records": saved["evidence_records"], "written_paths": ["src/app.py"]}
    steps = json.loads(driver.state_path.read_bytes())["step_results"]
    review = steps["validate-task-review"]["output"]["data"]
    def verify(payload):
        return cc.check_tasks(tmp_path, tasks, mode="completion", assigned_tasks=["T001"], acceptance_version=1,
                              plan_review=review, **payload)["violations"]
    assert not verify(result)
    for extra in ("requirements.txt", "unowned.ini"):
        (tmp_path / extra).write_text("unexpected")
        assert "OUT_OF_AUTHORIZED_SCOPE" in {v["code"] for v in verify(result)}
        (tmp_path / extra).unlink()
    assert "OUT_OF_AUTHORIZED_SCOPE" in {v["code"] for v in verify({**result, "written_paths": ["src/private.py"]})}
    for index, key, observation, code in (
        (0, rid, False, "REGRESSION_DETECTED"), (1, "T-001/AC-001", 201, "TARGET_NOT_MET"),
        (1, "T-001/AC-001", None, "MISSING_REQUIRED_VERIFICATION"),
    ):
        bad = deepcopy(result)
        bad["evidence_records"][index]["actual_result"]["metrics"][key] = observation
        assert code in {v["code"] for v in verify(bad)}
    driver.reply("implement", result=result)
    done = driver.reply("converge", result=closeout, evidence=[state])
    assert done["type"] == "done" and done["status"] == "completed", done
    assert not (tmp_path / "specs").exists()
    exit_state = json.loads((tmp_path / "evidence/state/refactor-exit.json").read_bytes())
    assert cc.check_state(tmp_path, exit_state)["valid"]
    (tmp_path / "extra.conf").write_text("late edit")
    assert not cc.check_state(tmp_path, exit_state)["valid"]
    (tmp_path / "extra.conf").unlink()
    baseline.write_text("{}")
    assert not cc.check_state(tmp_path, exit_state)["valid"]
    assert not cc.compute_task_assignment(tmp_path, tasks_path=tasks, work_kind="REFACTOR", package_path=path,
                                          authorization_ref=decision)["assigned_tasks"]


def test_zero_tasks_reuses_only_measured_criteria(tmp_path):
    from sdd_workflow.core.install import core_install
    from tests.sdd_workflow.core.test_command_evidence import invoke
    from tests.workflows._exit_fixtures import make_tasks_json, refactor_package
    from tests.workflows.test_unified_sdd_workflow import UnifiedDriver

    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    root = "refactors/REF-001/v1"
    path = root + "/work-package.json"
    tasks = root + "/tasks.json"
    (tmp_path / root).mkdir(parents=True)
    doc = refactor_package(tmp_path)
    (tmp_path / path).write_text(json.dumps(doc))
    (tmp_path / "tests.py").write_text("# characterization suite")
    driver = UnifiedDriver(tmp_path, "Verify cancellation structure", delivery_intent="build")
    driver.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})
    driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "package_path": path})
    action = driver.next()
    decision = json.loads(action["request"]["args"])["authorization_path"]
    plan = make_tasks_json([], kind="refactor")
    plan.update(zero_tasks_reason={"category": "ALREADY_SATISFIED_BY_EVIDENCE", "reason": "Reuse this build"},
                satisfied_by_evidence=[])
    environment = {"os": "Windows", "runtime": "python", "deployment_target": "local", "data_profile": "sample",
                   "contains_sensitive_data": False}
    refs = []
    for n, (kind, ref, observed) in enumerate([("behavior", "REF-001", True), ("target", "T-001/AC-001", 0)], 1):
        report = f"evidence/{kind}.json"
        rows = [{"test_id": kind, "status": "PASSED", "observations": {ref: observed}}]
        cases = [{"test_id": kind, "layer": "INTEGRATION", "condition_refs": [ref]}]
        if n == 1:
            rows.append({"test_id": "phase", "status": "PASSED"})
            cases.append({"test_id": "phase", "layer": "DELIVERABLE", "condition_refs": ["GOV-PHASE"]})
        (tmp_path / report).write_text(json.dumps({"cases": rows}))
        ev = f"evidence/implement/EVD-10{n}.json"
        refs.append(ev)
        spec = {"entrypoint": "pytest", "product_version": "build2", "format": "test-json",
                "report_path": report, "baseline": kind, "refactor_id": "REF-001", "environment": environment,
                "cases": [dict(case, inputs=[path, "src/app.py"], asset_path="tests.py") for case in cases]}
        invoke(tmp_path, "collect-evidence", spec, ev)
        for case in cases:
            plan["satisfied_by_evidence"].append({
                "source_id": case["condition_refs"][0].split("/")[0], "product_version": "build2",
                "basis": "Current build", "environment": environment, "contract_revision": "v1",
                "verification_layers": [case["layer"]], "evidence_refs": [ev],
            })
    def assignment():
        (tmp_path / tasks).write_text(json.dumps(plan))
        return cc.compute_task_assignment(tmp_path, tasks_path=tasks, work_kind="REFACTOR", package_path=path,
                                          authorization_ref=decision, require_coverage_check=True)
    claim = plan["satisfied_by_evidence"].pop()
    assert assignment()["outcome"] == "BLOCKED"
    plan["satisfied_by_evidence"].append(claim)
    original = (tmp_path / refs[1]).read_bytes()
    (tmp_path / "evidence/target.json").write_text(json.dumps({"cases": [
        {"test_id": "target", "status": "PASSED", "observations": {"T-001/AC-001": 5}},
    ]}))
    invoke(tmp_path, "collect-evidence", spec, "evidence/implement/EVD-103.json")
    claim["evidence_refs"] = ["evidence/implement/EVD-103.json"]
    assert assignment()["outcome"] == "BLOCKED"
    claim["evidence_refs"] = [refs[1]]
    (tmp_path / "evidence/target.json").write_text(json.dumps({"cases": rows}))
    assert (tmp_path / refs[1]).read_bytes() == original
    result = assignment()
    assert result["outcome"] == "ALREADY_SATISFIED", result
    driver.reply("tasks", result={"outcome": "ALREADY_SATISFIED", "tasks_path": tasks, "work_kind": "REFACTOR"})
    action = driver.next()
    assert action["request"]["operation"] == "sdd.converge", action
    result = driver.reply("converge", result={
        "outcome": "REFACTOR_VERIFIED", "product_version": "build2",
        "scope": {"object_id": "REF-001", "contract_revision": "v1", **doc["scope"]},
        "evidence_records": refs, "evidence_refs": ["EVD-101", "EVD-102"],
    }, evidence=refs)
    assert result["type"] == "done" and result["status"] == "completed", result
    state = json.loads((tmp_path / "evidence/state/refactor-exit.json").read_bytes())
    assert cc.check_state(tmp_path, state)["valid"]
    state["evidence_records"][1]["actual_result"]["metrics"]["T-001/AC-001"] = 5
    assert not cc.check_state(tmp_path, state)["valid"]
    (tmp_path / "src/app.py").write_text("changed")
    assert assignment()["outcome"] == "BLOCKED"


def test_shared_cancellation_change_proves_every_approved_criterion(tmp_path):
    from sdd_workflow.core.install import core_install
    from tests.sdd_workflow.core.test_command_evidence import invoke
    from tests.workflows._exit_fixtures import refactor_package
    from tests.workflows.test_unified_sdd_workflow import UnifiedDriver, _write_tasks_file

    core_install(tmp_path, source="test-pin")
    orders(tmp_path)
    source = "orders/timeout.py"
    api = "inventory/api.py"
    path = "refactors/REF-001/v1/work-package.json"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / "inventory/ledger.py").write_text("released = {}")
    (tmp_path / api).write_text("from inventory import ledger\ndef release(k, n): ledger.released.setdefault(k, n)")
    (tmp_path / source).write_text("from inventory import ledger\ndef cancel(k, n): ledger.released[k] = n")
    (tmp_path / "check.py").write_text(
        "from orders.timeout import cancel\nfrom inventory import ledger\n"
        "cancel('a', 3)\ncancel('a', 3)\nassert ledger.released == {'a': 3}\n"
    )
    module = cc._conditions()

    def measure():
        edges = module.implementation_edges(cc.evidence_tools().ProjectInputs(tmp_path), [source])
        subprocess.run([sys.executable, "-B", "check.py"], cwd=tmp_path, check=True)
        return {"T-001/AC-001": sum(not edge["allowed"] for edge in edges),
                "T-001/AC-002": sum(edge["target_path"] == api for edge in edges),
                "T-002/AC-001": sum(edge["source"] == "SUB-ORDERS" and edge["target"] == "CMP-LEDGER" for edge in edges)}

    doc = refactor_package(tmp_path, source=source)
    first = doc["targets"]["T-001"]
    first["interface_refs"] = ["IF-STOCK"]
    criterion = first["criteria"]["AC-001"]
    first["criteria"]["AC-002"] = {**criterion, "observe": "Timeout public imports", "expected": 1}
    doc["targets"]["T-002"] = {"description": "Remove direct ledger dependencies", "paths": [source],
                               "criteria": {"AC-001": {**criterion, "observe": "Private ledger edges"}}}
    doc["scope"]["included"].append("T-002")
    doc["contracts"] = ["stock.json"]
    doc["content_digests"]["stock.json"] = cc.sha256_digest(tmp_path / "stock.json")
    baseline = tmp_path / doc["baseline_records"][1]
    record = json.loads(baseline.read_bytes())
    observed = measure()
    assert list(observed.values()) == [1, 0, 1]
    record["subject"]["target_refs"] = ["REF-001", *observed]
    record["actual_result"]["metrics"] = observed
    baseline.write_text(json.dumps(record))
    doc["content_digests"][doc["baseline_records"][1]] = cc.sha256_digest(baseline)
    (tmp_path / path).write_text(json.dumps({**doc, "contracts": []}))
    with pytest.raises(ValueError, match="Bind approved interface contracts"):
        cc._import_common().resolve_work_package_context(tmp_path, refactor_package=path, require_authorization=False)
    (tmp_path / path).write_text(json.dumps(doc))
    driver = UnifiedDriver(tmp_path, "Unify stock release and remove ledger access", delivery_intent="build")
    driver.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})
    driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "package_path": path})
    action = driver.next()
    auth = json.loads(action["request"]["args"])["authorization_path"]
    decision = json.loads((tmp_path / auth).read_bytes())
    assert decision["target"]["content_digests"]["stock.json"] == cc.sha256_digest(tmp_path / "stock.json")
    tasks = _write_tasks_file(tmp_path, path.replace("work-package", "tasks"), [
        "- [ ] T001 [REFACTOR] Migrate | Refs: REF-001 | Depends: none | Done when: Public release only",
    ])
    plan = json.loads((tmp_path / tasks).read_bytes())
    plan["tasks"][0]["refs"].append("T-002")
    for ref in ("T-001/AC-002", "T-002/AC-001"):
        assert cc.compute_task_assignment(tmp_path, tasks_path=tasks, work_kind="REFACTOR", package_path=path,
                                          authorization_ref=auth, require_coverage_check=True)["outcome"] == "BLOCKED"
        plan["verification_coverage"].append({**plan["verification_coverage"][1],
            "condition_id": f"{ref}/INTEGRATION", "source_id": ref.split("/")[0]})
        (tmp_path / tasks).write_text(json.dumps(plan))
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks, "work_kind": "REFACTOR"})
    action = driver.next()
    assert action["request"]["operation"] == "sdd.implement", action
    (tmp_path / source).write_text("from inventory import api\ndef cancel(k, n): api.release(k, n)")
    plan["tasks"][0]["status"] = "COMPLETED"
    (tmp_path / tasks).write_text(json.dumps(plan))
    measured = measure()
    assert list(measured.values()) == [0, 1, 0]
    refs = []
    for index, (kind, values) in enumerate([("behavior", {"REF-001": True}), ("target", measured)], 1):
        report = f"evidence/{kind}.json"
        rows = [{"test_id": kind, "status": "PASSED", "observations": values}]
        cases = [{"test_id": kind, "layer": "INTEGRATION", "condition_refs": list(values)}]
        if index == 1:
            rows.append({"test_id": "phase", "status": "PASSED"})
            cases.append({"test_id": "phase", "layer": "DELIVERABLE", "condition_refs": ["GOV-PHASE"]})
        (tmp_path / report).write_text(json.dumps({"cases": rows}))
        refs.append(f"evidence/implement/EVD-20{index}.json")
        invoke(tmp_path, "collect-evidence", {
            "entrypoint": "check.py", "product_version": "after", "format": "test-json",
            "report_path": report, "baseline": kind, "refactor_id": "REF-001",
            "environment": {"os": sys.platform, "runtime": "python", "deployment_target": "local",
                            "data_profile": "sample", "contains_sensitive_data": False},
            "cases": [dict(case, inputs=[path, source, api], asset_path="check.py") for case in cases],
        }, refs[-1])
    action = driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"],
        "product_version": "after", "evidence_records": refs, "written_paths": [source]}, evidence=refs)
    assert action["request"]["operation"] == "sdd.converge", action
    reviews = [{"condition_ref": ref, "conclusion": "PASS", "basis": "Timeout uses stock.json release once",
                "source_digests": {p: cc.sha256_digest(tmp_path / p) for p in [source, api, "stock.json"]}}
               for ref in ["SYS-APP", "SUB-ORDERS", "SUB-STOCK", "CMP-LEDGER", "INV-001"]]
    result = driver.reply("converge", result={
        "outcome": "REFACTOR_VERIFIED", "product_version": "after", "governance_reviews": reviews,
        "scope": {"object_id": "REF-001", "contract_revision": "v1", **doc["scope"]},
        "evidence_records": refs, "evidence_refs": ["EVD-201", "EVD-202"],
    }, evidence=refs)
    assert result["type"] == "done" and result["status"] == "completed", result
    state = json.loads((tmp_path / "evidence/state/refactor-exit.json").read_bytes())
    assert cc.check_state(tmp_path, state)["valid"]
    verified = json.loads(driver.state_path.read_bytes())["step_results"]["evaluate-cycle"]
    assert verified["output"]["data"]["outcome"] == "REFACTOR_VERIFIED"
    assert not (tmp_path / "specs").exists()
    for rel in ("lint.py", "stock.json", api, source, "inventory/ledger.py"):
        file = tmp_path / rel
        original = file.read_bytes()
        file.write_bytes(original + b"\n")
        assert not cc.check_state(tmp_path, state)["valid"]
        file.write_bytes(original)


def test_native_baseline_survives_only_verified_source_transitions(tmp_path):
    from sdd_workflow.core.install import core_install
    from tests.sdd_workflow.core.test_command_evidence import invoke
    from tests.workflows.test_unified_sdd_workflow import UnifiedDriver

    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    doc = json.loads((tmp_path / ".sdd/templates/refactor-template.json").read_bytes())
    directory = tmp_path / "refactors/REF-001/v1"
    directory.mkdir(parents=True)
    path = "refactors/REF-001/v1/work-package.json"
    source = tmp_path / "orders.py"
    source.write_text("old = True")
    doc["targets"]["T-001"]["paths"] = ["orders.py"]
    (tmp_path / "probe.py").write_text(
        "import json, sys\nfrom orders import old\n"
        "print(json.dumps({'cases':[{'test_id':sys.argv[1], 'status':'PASSED' if old else 'FAILED',"
        " 'observations':{sys.argv[2]:json.loads(sys.argv[3])}}]}))"
    )
    for dest, kind, ref, value in zip(doc["baseline_records"], ("behavior", "target"),
                                      ("REF-001", "T-001/AC-001"), (True, 1), strict=True):
        report = f"evidence/{kind}.json"
        invoke(tmp_path, "collect-evidence", {
            "entrypoint": "probe.py", "product_version": doc["baseline_product_version"], "format": "test-json",
            "report_path": report, "capture": "stdout", "baseline": kind, "refactor_id": "REF-001",
            "environment": {"os": sys.platform, "runtime": "python", "deployment_target": "local",
                            "data_profile": "sample", "contains_sensitive_data": False},
            "cases": [{"test_id": kind, "layer": "INTEGRATION", "condition_refs": [ref],
                       "asset_path": "probe.py", "inputs": ["orders.py"]}],
        }, dest, [sys.executable, "probe.py", kind, ref, json.dumps(value)])
        doc["content_digests"][dest] = cc.sha256_digest(tmp_path / dest)
    (tmp_path / path).write_text(json.dumps(doc))
    for name in ("requirements.txt", "unknown.cfg"):
        (tmp_path / name).write_text("before authorization")
        with pytest.raises(ValueError, match="STALE_EVIDENCE"):
            cc.authorization_workspace(tmp_path, path)
        (tmp_path / name).unlink()
    driver = UnifiedDriver(tmp_path, "Update cancellation", delivery_intent="build")
    driver.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})
    driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "package_path": path})
    action = driver.next()
    auth = json.loads(action["request"]["args"])["authorization_path"]

    def resolve():
        return cc._import_common().resolve_work_package_context(tmp_path, refactor_package=path, authorization_path=auth)

    assert resolve()["REFACTOR_ID"] == "REF-001"
    source.write_text("new = True")
    assert resolve()["REFACTOR_ID"] == "REF-001"
    for unexpected in ("extra.ini", "requirements.txt"):
        (tmp_path / unexpected).write_text("changed")
        with pytest.raises(ValueError, match="OUT_OF_AUTHORIZED_SCOPE"):
            resolve()
        (tmp_path / unexpected).unlink()
    for delete in (False, True):
        if delete:
            source.unlink()
        assert not (directory / "migration-writes.json").exists()
        assert resolve()["REFACTOR_ID"] == "REF-001"
        for name in ("probe.py", "evidence/target.json"):
            file = tmp_path / name
            prior = file.read_bytes()
            file.write_bytes(prior + b"\n")
            with pytest.raises(ValueError, match="STALE_EVIDENCE|OUT_OF_AUTHORIZED_SCOPE"):
                resolve()
            file.write_bytes(prior)
        assert not cc.check_evidence(tmp_path, json.loads((tmp_path / doc["baseline_records"][1]).read_bytes()))["valid"]


def test_normalized_findings_and_computed_governance_digests(tmp_path):
    a = {"source_refs": ["b", "a", "a"], "gap_type": " Risk "}
    b = {"source_refs": ["a", "b"], "gap_type": "risk"}
    assert cc._canonical_findings_fingerprint([a, b]) == cc._canonical_findings_fingerprint([b])
    (tmp_path / "check.py").write_text("pass")
    review = {"condition_ref": "INV-001", "basis": "check.py:1", "conclusion": "PASS",
              "source_refs": ["check.py", "check.py"]}
    errors = []
    rows = cc._record_governance(tmp_path, [{"source_id": "INV-001"}], {"governance_reviews": [review]}, errors)
    assert not errors
    assert rows[0]["source_digests"] == {"check.py": cc.sha256_digest(tmp_path / "check.py")}
