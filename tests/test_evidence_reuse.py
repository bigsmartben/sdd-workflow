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
