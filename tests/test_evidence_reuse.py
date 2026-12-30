"""Issue #110: cross-role union, per-case execution and invalidation."""

import json

import pytest

from sdd_workflow.workflows.step.validate import _load_contract_check
from tests.governance import ratify
from tests.workflows._exit_fixtures import split_reports, stage_deliver_exit


@pytest.mark.parametrize("owner", ["implement", "split", "qa", "duplicate", "conflict"])
def test_report_union(tmp_path, owner):
    cc = _load_contract_check()
    ratify(tmp_path)
    fx = stage_deliver_exit(tmp_path)
    impl, qa = fx["deliverable"], fx["converge"]
    reports = split_reports(tmp_path, qa["test_reports"][0])
    impl["test_reports"] = [] if owner == "qa" else reports[:1] if owner == "split" else reports
    qa["test_reports"] = [] if owner == "implement" else reports[1:] if owner == "split" else reports
    if owner == "conflict":
        qa["test_reports"] = [{**reports[1], "report_id": "unit"}]
    result = cc.check_deliver_exit(tmp_path, inputs={"authorization": fx["auth"], "deliverable": impl, "converge": qa})
    if owner == "conflict":
        assert "CONFLICTING_VERIFICATION_RESULTS" in {v["code"] for v in result["violations"]}
    else:
        assert result["valid"], result["violations"]
        assert len(result["state_payload"]["test_reports"]) == 2


@pytest.mark.parametrize("status", ["PASSED", "FAILED", "SKIPPED"])
def test_equivalent_native_formats(status):
    cc = _load_contract_check()
    rust, flutter, unit, tag = {
        "PASSED": ("ok", "success", "ok", ""),
        "FAILED": ("failed", "failure", "FAIL", "<failure/>"),
        "SKIPPED": ("ignored", "success", "skipped 'reason'", "<skipped/>"),
    }[status]

    def stream(*rows):
        return "\n".join(map(json.dumps, rows)).encode()

    reports = {
        "junit-xml": f'<testsuite><testcase name="check">{tag}</testcase></testsuite>'.encode(),
        "cargo": (
            f"running 1 test\ntest check ... {'FAILED' if rust == 'failed' else rust}\n"
            f"test result: {'FAILED' if rust == 'failed' else 'ok'}. {int(rust == 'ok')} passed; "
            f"{int(rust == 'failed')} failed; {int(rust == 'ignored')} ignored; 0 measured; 0 filtered out\n"
        ).encode(),
        "cargo-json": stream(
            {"type": "test", "name": "check", "event": rust},
            {"type": "suite", "event": "failed" if status == "FAILED" else "ok"},
        ),
        "flutter-machine": stream(
            {"type": "testStart", "test": {"id": 0, "name": "check"}},
            [{"event": "test.startedProcess", "params": {"vmServiceUri": None}}],
            {"type": "testDone", "testID": 0, "result": flutter, "skipped": status == "SKIPPED"},
            {"type": "done", "success": status != "FAILED"},
        ),
        "test-json": stream({"cases": [{"test_id": "check", "status": status}]}),
        "unittest": f"test (check) ... {unit}\nRan 1 test in 0.002s\n\n{'FAILED' if status == 'FAILED' else 'OK'}\n".encode(),
    }
    for fmt, raw in reports.items():
        assert cc.parse_test_report(raw, fmt) == {"check": {status}}


@pytest.mark.parametrize(
    ("fmt", "raw"),
    [
        ("test-json", b'{"passed":42}'),
        ("test-json", b'{"cases":[],"cases":[]}'),
        ("test-json", b'{"cases":[{"test_id":"a","status":"UNKNOWN"}]}'),
        ("flutter-machine", b'{"type":"testStart","test":{"id":1,"name":"A"}}'),
        ("cargo-json", b'{"type":"test","event":"ok","name":"A"}'),
        ("cargo", b"running 2 tests\ntest check ... ok\ntest result: ok. 2 passed; 0 failed; 0 ignored; 0 measured"),
        ("unittest", b"test (check) ... ok\n"),
        ("junit-xml", b"<testsuite>"),
    ],
)
def test_damaged_report(fmt, raw):
    with pytest.raises(ValueError):
        _load_contract_check().parse_test_report(raw, fmt)


def test_non_empty_marker_never_means_satisfied(tmp_path):
    from tests.test_issue93_stage05_planning_and_admission import (
        _stage_valid_full_coverage_tasks,
    )

    cc = _load_contract_check()
    rel = _stage_valid_full_coverage_tasks(tmp_path)
    doc = json.loads((tmp_path / rel).read_bytes())
    (tmp_path / "marker.json").write_text('{"status":"PASSED"}')
    doc["satisfied_by_evidence"] = [
        {
            "source_id": "FR-001",
            "basis": "old marker",
            "product_version": "v1",
            "environment": {"runtime": "python"},
            "evidence_refs": ["marker.json"],
        }
    ]
    (tmp_path / rel).write_text(json.dumps(doc))
    result = cc.compute_task_assignment(tmp_path, tasks_path=rel, authorized_refs=["ALL"])
    assert "STALE_SATISFIED_EVIDENCE" in {v["code"] for v in result["violations"]}


def test_controlled_plan_rejects_unknown_and_incomplete_without_writing(tmp_path):
    from sdd_workflow.core.data_contracts import update_artifact
    from tests.test_issue93_stage05_planning_and_admission import (
        _stage_valid_full_coverage_tasks,
    )

    rel = _stage_valid_full_coverage_tasks(tmp_path)
    path = tmp_path / rel
    from tests.workflows._exit_fixtures import reference_plan

    path.write_text(json.dumps(reference_plan()))
    doc = json.loads(path.read_bytes())
    rows = doc["verification_coverage"]

    def update(coverage, finalize=False):
        return update_artifact(
            tmp_path,
            artifact_kind="tasks",
            rel_path=rel,
            actor="sdd.tasks",
            role="sdd-planner",
            mode="PLAN",
            expected_revision=json.loads(path.read_bytes())["revision"],
            patch={"set_verification_coverage": coverage, "finalize": finalize},
        )

    assert update(rows[:-1])["valid"]
    saved = path.read_bytes()
    for ref in ("FR-999", "SC-999", "UAT-999", "proto:unknown", "DOM-NOT-REAL", "XDOM-999"):
        bad = update([{**rows[0], "source_id": ref}])
        assert "DANGLING_REFERENCE" in {e["code"] for e in bad["violations"]}, bad
        assert path.read_bytes() == saved
    incomplete = update(rows[:-1], True)
    assert "MISSING_VERIFICATION_COVERAGE" in {e["code"] for e in incomplete["violations"]}
    assert path.read_bytes() == saved
    complete = update(rows, True)
    assert complete["valid"], complete
    assert "finalize" not in json.loads(path.read_bytes())


def test_flutter_late_error_disallows_pass():
    cc = _load_contract_check()
    raw = b"\n".join(
        [
            b'{"type":"testStart","test":{"name":"late","id":1}}',
            b'{"type":"testDone","testID":1,"result":"success"}',
            b'{"type":"error","testID":1}',
            b'{"type":"done","success":false}',
        ]
    )
    assert cc.parse_test_report(raw, "flutter-machine") == {"late": {"FAILED"}}


def test_all_adapters_are_accepted_by_both_schemas():
    from pathlib import Path

    contracts = Path(__file__).resolve().parents[1] / "contracts"
    state = json.loads((contracts / "scenario-state.schema.json").read_bytes())
    evidence = json.loads((contracts / "evidence-record.schema.json").read_bytes())
    expected = list(_load_contract_check()._report_formats().FORMATS)
    assert state["$defs"]["testReport"]["properties"]["format"]["enum"] == expected
    assert evidence["properties"]["verification"]["properties"]["format"]["enum"] == expected


def test_cross_role_split_reports_with_skipped_other_tier_and_single_report_ambiguous_skip(tmp_path):
    import hashlib
    import xml.etree.ElementTree as ET

    cc = _load_contract_check()
    ratify(tmp_path)
    fx = stage_deliver_exit(tmp_path)
    impl, qa = fx["deliverable"], fx["converge"]
    base = qa["test_reports"][0]

    # Build two reports where each role skips the other tier's tests instead of stripping them
    tiered = []
    for layer in ("unit", "integration"):
        tree = ET.parse(tmp_path / base["path"])
        suite = tree.find("testsuite")
        for case in list(suite):
            if not case.get("classname", "").startswith(f"tests.{layer}."):
                ET.SubElement(case, "skipped")
        raw = ET.tostring(tree.getroot())
        rel = f"test-results/{layer}-with-skips.xml"
        (tmp_path / rel).write_bytes(raw)
        tiered.append({**base, "report_id": layer, "path": rel, "digest": "sha256:" + hashlib.sha256(raw).hexdigest()})

    impl["test_reports"] = [tiered[0]]
    qa["test_reports"] = [tiered[1]]
    merged = cc.check_deliver_exit(tmp_path, inputs={"authorization": fx["auth"], "deliverable": impl, "converge": qa})
    assert merged["valid"], merged["violations"]

    # Negative: ambiguous duplicate testcase ID in the SAME report (one passed, one skipped) must fail
    tree = ET.parse(tmp_path / base["path"])
    suite = tree.find("testsuite")
    first = suite.find("testcase")
    dup = ET.SubElement(suite, "testcase", {"classname": first.get("classname", ""), "name": first.get("name", "")})
    ET.SubElement(dup, "skipped")
    raw_ambig = ET.tostring(tree.getroot())
    rel_ambig = "test-results/ambiguous-skip.xml"
    (tmp_path / rel_ambig).write_bytes(raw_ambig)
    impl["test_reports"] = []
    qa["test_reports"] = [
        {**base, "report_id": "ambig", "path": rel_ambig, "digest": "sha256:" + hashlib.sha256(raw_ambig).hexdigest()}
    ]
    ambig_res = cc.check_deliver_exit(
        tmp_path, inputs={"authorization": fx["auth"], "deliverable": impl, "converge": qa}
    )
    assert "REQUIRED_VERIFICATION_SKIPPED" in {v["code"] for v in ambig_res["violations"]}


def test_cargo_json_multi_suite_counts_and_windows_crlf_unittest():
    cc = _load_contract_check()
    # Windows CRLF unittest output with skipped/failures parentheticals
    crlf_ok = b"test_a (pkg.Test.test_a) ... ok\r\ntest_b (pkg.Test.test_b) ... skipped 'win'\r\nRan 2 tests in 0.01s\r\n\r\nOK (skipped=1)\r\n"
    assert cc.parse_test_report(crlf_ok, "unittest") == {
        "pkg.Test.test_a": {"PASSED"},
        "pkg.Test.test_b": {"SKIPPED"},
    }
    # Concatenated duplicate unittest summaries must be rejected
    with pytest.raises(ValueError):
        cc.parse_test_report(crlf_ok + crlf_ok, "unittest")

    # Multi-suite cargo-json where suite 1 fails legitimately, and suite 2 claims failed with 0 failed tests
    bad_suite2 = b"\n".join([
        b'{"type":"suite","event":"started","test_count":1}',
        b'{"type":"test","event":"started","name":"s1"}',
        b'{"type":"test","event":"failed","name":"s1"}',
        b'{"type":"suite","event":"failed","passed":0,"failed":1,"ignored":0}',
        b'{"type":"suite","event":"started","test_count":1}',
        b'{"type":"test","event":"started","name":"s2"}',
        b'{"type":"test","event":"ok","name":"s2"}',
        b'{"type":"suite","event":"failed"}',
    ])
    with pytest.raises(ValueError):
        cc.parse_test_report(bad_suite2, "cargo-json")

    # Mismatched cargo-json passed count or unknown event type rejected
    bad_counts = b"\n".join([
        b'{"type":"suite","event":"started","test_count":2}',
        b'{"type":"test","event":"started","name":"s1"}',
        b'{"type":"test","event":"ok","name":"s1"}',
        b'{"type":"suite","event":"ok","passed":2,"failed":0,"ignored":0}',
    ])
    with pytest.raises(ValueError):
        cc.parse_test_report(bad_counts, "cargo-json")
    with pytest.raises(ValueError):
        cc.parse_test_report(b'{"type":"compiler-message","event":"ok"}\n', "cargo-json")


def test_plan_reference_checks_subconditions_custom_domains_and_experiment_finalize(tmp_path):
    from sdd_workflow.core.data_contracts import update_artifact
    from tests.test_issue93_stage05_planning_and_admission import (
        _stage_valid_full_coverage_tasks,
    )

    rel = _stage_valid_full_coverage_tasks(tmp_path)
    path = tmp_path / rel
    doc = json.loads(path.read_bytes())
    contract_path = tmp_path / doc["context"]["contract_path"]
    cdoc = json.loads(contract_path.read_bytes())
    cdoc.setdefault("domain_assessments", []).append({
        "domain_id": "DOM-CUSTOM-AUDIO",
        "rules_version": cdoc.get("domain_rules_version", "1.0.0"),
        "scope_refs": ["SCOPE-001"],
        "applicability": "APPLICABLE",
        "rationale": "Custom audio checks",
        "rule_bindings": [{
            "rule_id": "DOM-CUSTOM-AUDIO-001",
            "severity": "OPTIONAL",
            "applicability": "APPLICABLE",
            "basis": "Audio latency",
            "target_refs": ["FR-001"],
        }],
    })
    contract_path.write_text(json.dumps(cdoc), encoding="utf-8")

    rows = doc["verification_coverage"]
    sub_and_custom = [
        *rows,
        {**rows[0], "condition_id": "VC-SUB-1", "source_id": "UAT-002/PC1", "rule_ids": ["DOM-CUSTOM-AUDIO-001"]},
    ]
    ok = update_artifact(
        tmp_path,
        artifact_kind="tasks",
        rel_path=rel,
        actor="sdd.tasks",
        role="sdd-planner",
        mode="PLAN",
        expected_revision=doc["revision"],
        patch={"set_verification_coverage": sub_and_custom},
    )
    assert ok["valid"], ok
    bad_sub = update_artifact(
        tmp_path,
        artifact_kind="tasks",
        rel_path=rel,
        actor="sdd.tasks",
        role="sdd-planner",
        mode="PLAN",
        expected_revision=ok["revision"],
        patch={"set_verification_coverage": [{**rows[0], "source_id": "UAT-999/PC1"}]},
    )
    assert "DANGLING_REFERENCE" in {v["code"] for v in bad_sub["violations"]}

    # Standalone experiment tasks.json can finalize without a Feature contract.json
    exp_rel = "tests/explore/EXP-001-probe/tasks.json"
    exp_doc = {
        "schema_version": "1.0",
        "artifact": "tasks",
        "revision": 1,
        "context": {"kind": "experiment", "explore_dir": "tests/explore/EXP-001-probe", "experiment_id": "EXP-001"},
        "phases": [{"phase_id": "P1", "title": "Explore"}],
        "tasks": [{
            "task_id": "T001",
            "phase_id": "P1",
            "task_type": "RESEARCH",
            "mode": "TECH",
            "description": "Measure p95 latency",
            "refs": ["EXP-001"],
            "depends": [],
            "done_when": "Measurement recorded",
            "status": "PENDING",
            "verified_evidence_refs": [],
        }],
        "verification_coverage": [],
        "research_evidence": [],
    }
    created = update_artifact(
        tmp_path,
        artifact_kind="tasks",
        rel_path=exp_rel,
        actor="sdd.tasks",
        role="sdd-planner",
        mode="PLAN",
        create=True,
        patch={**exp_doc, "finalize": True},
    )
    assert created["valid"], created


def test_refactor_exit_combines_stage06_deliverable_and_stage07_closeout_evidence(tmp_path):
    cc = _load_contract_check()
    ratify(tmp_path)
    base_ev = {
        "schema_version": "1.0",
        "evidence_id": "EVD-001",
        "evidence_kind": "BEHAVIOR_BASELINE",
        "subject": {"object_kind": "refactor_scope", "object_id": "REF-001", "target_refs": ["REF-001"]},
        "version_binding": {"product_version": {"version_id": "1.0.0"}, "contract_ref": None, "source_digests": {}},
        "environment": {
            "os": "Linux",
            "runtime": "python",
            "deployment_target": "local",
            "data_profile": "synthetic",
            "contains_sensitive_data": False,
        },
        "input": {"summary": "refactor baseline", "sample_refs": [], "parameters": {}},
        "method": {"kind": "automated_test", "command_or_steps": "pytest", "reproducible": True},
        "recorded_at": "2026-12-30T00:00:00Z",
        "execution_status": "PASSED",
        "actual_result": {"summary": "passed", "metrics": {}, "artifacts": []},
        "producer": {"producer_kind": "program", "producer_id": "pytest"},
    }
    target_ev = {**base_ev, "evidence_id": "EVD-002", "evidence_kind": "REFACTOR_TARGET_CHECK"}
    (tmp_path / "evidence/implement").mkdir(parents=True)
    (tmp_path / "evidence/qa").mkdir(parents=True)
    (tmp_path / "evidence/implement/EVD-001.json").write_text(json.dumps(base_ev), encoding="utf-8")
    (tmp_path / "evidence/qa/EVD-002.json").write_text(json.dumps(target_ev), encoding="utf-8")

    res = cc.check_refactor_exit(
        tmp_path,
        inputs={
            "deliverable": {"evidence_records": ["evidence/implement/EVD-001.json"]},
            "closeout": {
                "outcome": "REFACTOR_VERIFIED",
                "product_version": "1.0.0",
                "scope": {"object_kind": "refactor_scope", "object_id": "REF-001", "included": ["REF-001"], "excluded": []},
                "evidence_records": ["evidence/qa/EVD-002.json"],
                "evidence_refs": ["EVD-001", "EVD-002"],
            },
        },
    )
    assert res["valid"], res["violations"]
