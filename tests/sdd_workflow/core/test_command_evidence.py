"""Native CLI collection and case-level reuse in a multi-component scratch project."""

import json
import sys

import pytest
from typer.testing import CliRunner

from sdd_workflow._cli import app

IMPL = "evidence/implement/EVD-001.json"
QA = "evidence/qa/EVD-002.json"


def invoke(root, operation, spec, output=None, argv=None, code=0):
    (root / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    args = ["core", operation, "--project-root", str(root), "--spec", "spec.json", "--json"]
    if output:
        args.extend(["--output", output])
    if argv:
        args.extend(["--argv", json.dumps(argv)])
    result = CliRunner().invoke(app, args)
    assert result.exit_code == code, (result.output, result.exception)
    return json.loads(result.stdout)


@pytest.fixture
def spec(tmp_path):
    (tmp_path / ".sdd").mkdir()
    boundaries, cases = [], []
    for key, deps in {"UI": ["API"], "API": ["CORE"], "CORE": [], "LOG": []}.items():
        (tmp_path / key).mkdir()
        (tmp_path / key / "main.py").write_text(key)
        boundaries.append(
            {
                "id": f"CMP-{key}",
                "kind": "CMP",
                "responsibility": f"{key} component",
                "owned_paths": [key],
                "allowed_dependencies": ["CMP-" + d for d in deps],
            }
        )
        cases.append(
            {
                "test_id": key,
                "layer": "DELIVERABLE" if key == "UI" else "UNIT",
                "asset_path": "tests.py",
                "components": ["CMP-" + key],
                "condition_refs": ["FR-001", "UAT-002/PC1"],
            }
        )
    from pathlib import Path as _Path

    gov_tpl = json.loads((_Path(__file__).resolve().parents[3] / "templates/governance-template.json").read_bytes())
    gov_tpl["boundaries"] = boundaries
    gov_tpl["verification_obligations"]["standard_test_entry"] = "project-test"
    (tmp_path / ".sdd/governance.json").write_text(json.dumps(gov_tpl), encoding="utf-8")
    (tmp_path / "tests.py").write_text("# stable tests")
    (tmp_path / "cases.json").write_text(
        json.dumps({"cases": [{"test_id": c["test_id"], "status": "PASSED"} for c in cases]})
    )
    return {
        "product_version": "build1",
        "format": "test-json",
        "report_path": "cases.json",
        "cases": cases,
        "environment": {
            "os": "Windows",
            "runtime": "python",
            "deployment_target": "local",
            "data_profile": "sample",
            "contains_sensitive_data": False,
        },
    }


def test_selective_inheritance(tmp_path, spec):
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    original = (tmp_path / IMPL).read_bytes()
    spec["evidence_records"] = [IMPL]
    assert not invoke(tmp_path, "verify-evidence", spec)["rerun"]
    spec.update(changed_paths=["API/main.py"], product_version="build2")
    (tmp_path / "API/main.py").write_text("modified")
    assert invoke(tmp_path, "impact", spec)["affected_components"] == ["CMP-API", "CMP-UI"]
    res = invoke(tmp_path, "verify-evidence", spec, QA)
    assert res["reusable"] == ["CORE", "LOG"]
    assert res["rerun"] == ["API", "UI"]
    assert (tmp_path / IMPL).read_bytes() == original
    derived = json.loads((tmp_path / QA).read_text())
    assert derived["verification"]["inherited_from"]["product_version"] == "build1"
    assert derived["version_binding"]["product_version"]["version_id"] == "build2"
    spec.update(evidence_records=[QA], changed_paths=[])
    assert invoke(tmp_path, "verify-evidence", spec)["reusable"] == ["CORE", "LOG"]
    (tmp_path / "CORE/added.py").write_text("more")
    assert invoke(tmp_path, "verify-evidence", spec)["reusable"] == ["LOG"]
    (tmp_path / "tests.py").write_text("modified asset")
    assert not invoke(tmp_path, "verify-evidence", spec)["reusable"]


@pytest.mark.parametrize("path", ["unassigned.txt", "Cargo.lock", "tests.py"])
def test_fallback(tmp_path, spec, path):
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    spec.update(changed_paths=[path], evidence_records=[IMPL])
    res = invoke(tmp_path, "verify-evidence", spec)
    assert res["full_regression"] and res["reasons"] and not res["reusable"]


@pytest.mark.parametrize("bad", ["empty", "skip", "summary", "wrong", "scratch", "escape", "enum"])
def test_refuse_invalid_collection(tmp_path, spec, bad):
    if bad in {"empty", "skip", "summary"}:
        (tmp_path / "cases.json").write_text(
            {"empty": "", "skip": '{"cases":[{"test_id":"UI","status":"SKIPPED"}]}', "summary": '{"passed":4}'}[bad]
        )
    elif bad == "wrong":
        spec["cases"][0]["test_id"] = "unknown"
    elif bad == "enum":
        spec["cases"][0]["layer"] = "fake"
    elif bad == "escape":
        spec["report_path"] = "../cases.json"
    else:
        (tmp_path / "scratch").mkdir()
        (tmp_path / "scratch/run.py").write_text("transient")
        spec["cases"][0]["asset_path"] = "scratch/run.py"
    assert not invoke(tmp_path, "collect-evidence", spec, IMPL, code=1)["valid"]
    assert not (tmp_path / IMPL).exists()


def test_argv_and_bound_regression(tmp_path, spec):
    spec.update(cases=[{**spec["cases"][1], "condition_refs": ["F-001"]}], capture="stdout", report_path="before.json")

    def argv(status):
        doc = json.dumps({"cases": [{"test_id": "API", "status": status}]})
        return [sys.executable, "-c", f"print({doc!r}); raise SystemExit({int(status == 'FAILED')})"]

    result = invoke(tmp_path, "collect-evidence", spec, IMPL, argv("FAILED"), code=1)
    assert result["metrics"]["exit_code"] == 1
    assert result["execution_status"] == "FAILED"
    (tmp_path / "API/main.py").write_text("fixed")
    spec.update(product_version="fixed", before_evidence_ref=IMPL, report_path="after.json")
    after = "evidence/implement/EVD-002.json"
    result = invoke(tmp_path, "collect-evidence", spec, after, argv("PASSED"))
    assert result["metrics"]["passed"] == 1
    assert json.loads((tmp_path / after).read_text())["actual_result"]["before_after"]["before_evidence_ref"] == IMPL
    (tmp_path / "before.json").write_text("damaged")
    spec["evidence_records"] = [after]
    assert invoke(tmp_path, "verify-evidence", spec)["stale"] == ["API"]


def test_tamper_and_environment(tmp_path, spec):
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    spec["evidence_records"] = [IMPL]
    changed = {**spec, "environment": {**spec["environment"], "runtime": "other"}}
    assert not invoke(tmp_path, "verify-evidence", changed)["reusable"]
    (tmp_path / "cases.json").write_text("{}")
    assert not invoke(tmp_path, "verify-evidence", spec)["reusable"]
    assert not invoke(tmp_path, "collect-evidence", spec, "../EVD-999.json", code=1)["valid"]


def test_conflicting_and_missing_cases(tmp_path, spec):
    spec["cases"] = spec["cases"][1:2]
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    failed = {**spec, "report_path": "failure.json"}
    (tmp_path / "failure.json").write_text('{"cases":[{"test_id":"API","status":"FAILED"}]}')
    invoke(tmp_path, "collect-evidence", failed, QA, code=1)
    spec.update(evidence_records=[QA])
    assert invoke(tmp_path, "verify-evidence", spec)["failed"] == ["API"]
    spec.update(evidence_records=[IMPL, QA])
    assert invoke(tmp_path, "verify-evidence", spec)["conflicting"] == ["API"]
    spec.update(evidence_records=["missing.json"])
    assert invoke(tmp_path, "verify-evidence", spec)["missing"] == ["API"]


def test_changed_scope_and_unknown_build(tmp_path, spec):
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    old = (tmp_path / IMPL).read_bytes()
    assert not invoke(tmp_path, "collect-evidence", spec, IMPL, code=1)["valid"]
    assert (tmp_path / IMPL).read_bytes() == old
    spec["evidence_records"] = [IMPL]
    spec["cases"][1]["condition_refs"] = ["FR-002"]
    assert invoke(tmp_path, "verify-evidence", spec)["stale"] == ["API"]
    spec["product_version"] = "build2"
    assert not invoke(tmp_path, "verify-evidence", spec)["reusable"]
    spec["changed_paths"] = ["LOG/main.py"]
    assert invoke(tmp_path, "verify-evidence", spec)["reusable"] == ["CORE"]


def test_bound_case_closes_two_conditions_only_at_recorded_layer(tmp_path, spec):
    from sdd_workflow.workflows.step.validate import _load_contract_check
    from tests.governance import ratify
    from tests.workflows._exit_fixtures import stage_deliver_exit

    cc = _load_contract_check()
    ratify(tmp_path)
    fx = stage_deliver_exit(tmp_path)
    spec.update(product_version=fx["deliverable"]["product_version"], contract_path=fx["contract_path"])
    spec["cases"] = [{**spec["cases"][1], "condition_refs": ["FR-002", "UAT-002/PC1"]}]
    collected = invoke(tmp_path, "collect-evidence", spec, IMPL)
    assert collected["test_reports"][0]["target_tests"] == {"FR-002": ["API"], "UAT-002": ["API"]}
    fx["deliverable"]["evidence_records"] = collected["evidence_records"]
    fx["deliverable"]["test_reports"] = collected["test_reports"]
    qa = fx["converge"]
    for row in qa["required_verifications"]:
        if row["condition_ref"] in spec["cases"][0]["condition_refs"]:
            del row["tests"]
            row["evidence_refs"] = ["EVD-001"]
    inputs = {"authorization": fx["auth"], "deliverable": fx["deliverable"], "converge": qa}
    result = cc.check_deliver_exit(tmp_path, inputs=inputs)
    assert result["valid"], result["violations"]
    row = next(r for r in qa["required_verifications"] if r["condition_ref"] == "UAT-002/PC1")
    row["layer"] = "DELIVERABLE"
    assert not cc.check_deliver_exit(tmp_path, inputs=inputs)["valid"]


def test_refactor_baselines_remain_distinct(tmp_path, spec):
    spec.update(baseline="behavior", refactor_id="REF-123")
    path = "evidence/architect/EVD-015.json"
    invoke(tmp_path, "collect-evidence", spec, path)
    spec.update(evidence_records=[path])
    assert not invoke(tmp_path, "verify-evidence", spec)["rerun"]
    spec.update(baseline="target")
    assert not invoke(tmp_path, "verify-evidence", spec)["reusable"]


def test_stale_inputs_during_run_are_not_published(tmp_path, spec):
    spec.update(capture="stdout", report_path="captured.json")
    argv = [sys.executable, "-c", "open('tests.py','w').write('changed'); print(open('cases.json').read())"]
    result = invoke(tmp_path, "collect-evidence", spec, IMPL, argv, code=1)
    assert "inputs changed" in result["error"]
    assert not (tmp_path / IMPL).exists()


def test_input_diff_detects_reverse_dependencies_and_new_build_requires_changes(tmp_path, spec):
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    spec.update(evidence_records=[IMPL])
    (tmp_path / "API/extra.py").write_text("discovered")
    result = invoke(tmp_path, "verify-evidence", spec)
    assert result["affected_components"] == ["CMP-API", "CMP-UI"]
    assert set(result["rerun"]) == {"API", "UI"}
    spec.update(product_version="build2")
    assert not invoke(tmp_path, "verify-evidence", spec)["reusable"]


def test_parent_changes_expand_to_children_and_lockfile_forces_regression(tmp_path, spec):
    governance = tmp_path / ".sdd/governance.json"
    doc = json.loads(governance.read_bytes())
    doc["boundaries"][1]["parent_id"] = "SUB-SERVER"
    doc["boundaries"].append(
        {"id": "SUB-SERVER", "kind": "SUB", "owned_paths": ["common"], "allowed_dependencies": []}
    )
    governance.write_text(json.dumps(doc))
    assert invoke(tmp_path, "impact", {"changed_paths": ["common/api.proto"]})["affected_components"] == [
        "CMP-API",
        "CMP-UI",
    ]
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    spec.update(evidence_records=[IMPL])
    (tmp_path / "Cargo.lock").write_text("v2")
    result = invoke(tmp_path, "verify-evidence", spec)
    assert result["full_regression"] and not result["reusable"]
