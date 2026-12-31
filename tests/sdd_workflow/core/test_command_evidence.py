"""Native CLI collection and case-level reuse in a multi-component scratch project."""

import json
import sys

import pytest
from typer.testing import CliRunner

from sdd_workflow._cli import app

IMPL = "evidence/implement/EVD-001.json"
QA = "evidence/qa/EVD-002.json"


def invoke(root, operation, spec, output=None, argv=None, code=0):
    if operation == "collect-evidence" and argv is None and "execution_inputs" not in spec:
        # Synthetic report fixtures declare their original test inputs explicitly.
        from sdd_workflow.workflows.step.validate import _load_contract_check

        tools = _load_contract_check().evidence_tools()
        try:
            rows, _ = tools.prepare(tools.ProjectInputs(root), spec)
            spec = {**spec, "execution_inputs": tools._union(rows)}
        except (KeyError, TypeError, ValueError, OSError):
            pass  # Invalid specifications are tested through the CLI.
    (root / "evidence").mkdir(exist_ok=True)
    (root / "evidence/spec.json").write_text(json.dumps(spec), encoding="utf-8")
    args = ["core", operation, "--project-root", str(root), "--spec", "evidence/spec.json", "--json"]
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
    path = tmp_path / ".sdd/governance.json"
    policy = json.loads(path.read_bytes())
    for component in policy["boundaries"]:
        component["parent_id"] = "SUB-APP"
    for kind, parent in [("SYS", None), ("SUB", "SYS-APP")]:
        policy["boundaries"].append({"id": kind + "-APP", "kind": kind, "parent_id": parent,
                                     "responsibility": "Application", "owned_paths": [], "allowed_dependencies": []})
    path.write_text(json.dumps(policy))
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
        {
            "id": "SUB-SERVER",
            "kind": "SUB",
            "responsibility": "Server subsystem",
            "owned_paths": ["common"],
            "allowed_dependencies": [],
        }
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


@pytest.mark.parametrize("bad_field", ["format", "entrypoint", "refactor", "before_target"])
def test_invalid_spec_preflight_does_not_execute_argv_subprocess(tmp_path, spec, bad_field):
    marker = tmp_path / "should_not_run.txt"
    argv = [sys.executable, "-c", f"open({str(marker)!r}, 'w').write('ran')"]
    bad = {**spec, "capture": "stdout", "report_path": "captured.json"}
    if bad_field == "format":
        bad["format"] = "unsupported-fmt"
    elif bad_field == "entrypoint":
        bad["entrypoint"] = "other-entrypoint"
    elif bad_field == "refactor":
        bad.update(baseline="behavior", refactor_id="NOT-REF")
    else:
        bad["before_evidence_ref"] = "evidence/implement/EVD-999.json"
    res = invoke(tmp_path, "collect-evidence", bad, IMPL, argv, code=1)
    assert not res["valid"]
    assert not marker.exists()
    assert not (tmp_path / "captured.json").exists()


def test_project_policy_and_ancestor_owned_paths_and_sys_only_fallback(tmp_path, spec):
    # 1. Invalid .sdd/init-options.json policy must be rejected via project_files()
    opts = tmp_path / ".sdd/init-options.json"
    opts.write_text('{"allow_symlinks": "yes"}', encoding="utf-8")
    assert not invoke(tmp_path, "impact", {"changed_paths": []}, code=1)["valid"]
    opts.unlink()

    # 2. Ancestor SUB owned_paths are hashed into child CMP snapshots + optional missing owned_paths do not crash
    (tmp_path / "common").mkdir()
    (tmp_path / "common/api.proto").write_text("v1", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv/ignored.py").write_text("ignored", encoding="utf-8")
    governance = tmp_path / ".sdd/governance.json"
    doc = json.loads(governance.read_bytes())
    doc["boundaries"][1]["parent_id"] = "SUB-SERVER"
    doc["boundaries"][2]["owned_paths"] = ["CORE", "CORE_OPTIONAL_MISSING"]
    doc["boundaries"].append(
        {
            "id": "SUB-SERVER",
            "kind": "SUB",
            "responsibility": "Server subsystem",
            "owned_paths": ["common"],
            "allowed_dependencies": [],
        }
    )
    governance.write_text(json.dumps(doc), encoding="utf-8")
    spec["cases"][3]["inputs"] = ["*.py"]
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    ev_doc = json.loads((tmp_path / IMPL).read_text(encoding="utf-8"))
    assert ".venv/ignored.py" not in ev_doc["version_binding"]["source_digests"]
    assert "common/api.proto" in ev_doc["version_binding"]["source_digests"]

    # Modifying ancestor-owned common/api.proto invalidates API & UI even without changed_paths
    (tmp_path / "common/api.proto").write_text("v2", encoding="utf-8")
    spec["evidence_records"] = [IMPL]
    res = invoke(tmp_path, "verify-evidence", spec)
    assert res["reusable"] == ["CORE", "LOG"]
    assert res["rerun"] == ["API", "UI"]

    # 3. SYS-only boundary with no CMP descendants falls back to full_regression=True
    doc["boundaries"] = [
        {
            "id": "SYS-ALL",
            "kind": "SYS",
            "responsibility": "Monolith system without CMP breakdown",
            "owned_paths": ["API", "CORE"],
            "allowed_dependencies": [],
        }
    ]
    governance.write_text(json.dumps(doc), encoding="utf-8")
    sys_impact = invoke(tmp_path, "impact", {"changed_paths": ["API/main.py"]})
    assert sys_impact["full_regression"] is True and sys_impact["reasons"]


def test_inheritance_edge_cases_finding_projection_and_refactor_baseline_tamper(tmp_path, spec):
    # 1. Mixed finding + feature cases projected to non-finding subset updates subject/evidence_kind cleanly
    spec["cases"] = [
        {**spec["cases"][1], "condition_refs": ["F-001"]},
        {**spec["cases"][2], "condition_refs": ["FR-001"]},
    ]
    (tmp_path / "cases.json").write_text(
        json.dumps({"cases": [{"test_id": "API", "status": "PASSED"}, {"test_id": "CORE", "status": "PASSED"}]}),
        encoding="utf-8",
    )
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    orig = json.loads((tmp_path / IMPL).read_text(encoding="utf-8"))
    assert orig["evidence_kind"] == "REGRESSION_CHECK" and orig["subject"]["object_kind"] == "finding"

    # Undeclared edit to API/main.py invalidates API while CORE stays inheritable onto build2
    (tmp_path / "API/main.py").write_text("edited", encoding="utf-8")
    spec.update(evidence_records=[IMPL], product_version="build2", changed_paths=["LOG/main.py"])
    projected = invoke(tmp_path, "verify-evidence", spec, QA)
    assert projected["reusable"] == ["CORE"]
    derived = json.loads((tmp_path / QA).read_text(encoding="utf-8"))
    assert derived["evidence_kind"] == "UAT_EXECUTION"
    assert derived["subject"]["object_kind"] == "product_slice"
    assert derived["subject"]["object_id"] == "FR-001"
    assert "API/main.py" in derived["verification"]["inherited_from"]["changed_paths"]

    # 2. Publishing when zero cases are reusable fails without writing
    (tmp_path / "CORE/main.py").write_text("edited-core", encoding="utf-8")
    empty_out = "evidence/qa/EVD-003.json"
    bad_pub = invoke(tmp_path, "verify-evidence", spec, empty_out, code=1)
    assert not bad_pub["valid"] and "No reusable cases" in bad_pub["error"]
    assert not (tmp_path / empty_out).exists()

    # 3. Refactor baseline kind/scope cannot be forged across inheritance
    ref_base = "evidence/architect/EVD-010.json"
    ref_der = "evidence/qa/EVD-011.json"
    ref_spec = {
        **spec,
        "product_version": "r1",
        "baseline": "behavior",
        "refactor_id": "REF-010",
        "cases": [{**spec["cases"][1], "condition_refs": ["REF-010"]}],
    }
    ref_spec.pop("evidence_records", None)
    ref_spec.pop("changed_paths", None)
    invoke(tmp_path, "collect-evidence", ref_spec, ref_base)
    ref_spec.update(evidence_records=[ref_base, ref_base], product_version="r2", changed_paths=["LOG/main.py"])
    assert invoke(tmp_path, "verify-evidence", ref_spec, ref_der)["reusable"] == ["CORE"]
    tampered = json.loads((tmp_path / ref_der).read_text(encoding="utf-8"))
    tampered["evidence_kind"] = "REFACTOR_TARGET_CHECK"
    (tmp_path / ref_der).write_text(json.dumps(tampered), encoding="utf-8")
    check_tamper = invoke(
        tmp_path,
        "verify-evidence",
        {**ref_spec, "baseline": "target", "evidence_records": [ref_der], "changed_paths": []},
    )
    assert check_tamper["stale"] == ["CORE"] and not check_tamper["reusable"]


def test_mixed_batch_keeps_individual_verdicts(tmp_path, spec):
    spec["cases"] = spec["cases"][:3]
    (tmp_path / "cases.json").write_text(json.dumps({"cases": [
        {"test_id": key, "status": "FAILED" if key == "CORE" else "PASSED"}
        for key in ("UI", "API", "CORE")
    ]}))
    invoke(tmp_path, "collect-evidence", spec, IMPL, code=1)
    result = invoke(tmp_path, "verify-evidence", {**spec, "evidence_records": [IMPL]})
    assert result["failed"] == ["CORE"]
    assert not result["reusable"]
    assert result["details"]["API"]["case_status"] == "PASSED"
    assert result["details"]["API"]["batch_status"] == "FAILED"
    assert result["details"]["API"]["record_valid"]


def test_import_without_execution_inputs_is_only_history(tmp_path, spec):
    invoke(tmp_path, "collect-evidence", {**spec, "execution_inputs": None}, IMPL)
    record = json.loads((tmp_path / IMPL).read_bytes())
    execution = record["verification"]["execution"]
    assert execution["mode"] == "import" and execution["inputs"] == "unknown"
    assert execution["started_at"] is None and execution["argv_digest"] is None
    assert "exit_code" not in record["actual_result"]["metrics"]
    assert record["version_binding"]["source_digests"] == {}
    result = invoke(tmp_path, "verify-evidence", {**spec, "evidence_records": [IMPL]})
    assert not result["reusable"] and result["details"]["UI"]["record_valid"]


def test_git_comparison_and_private_arguments(tmp_path, spec):
    import subprocess

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path).decode().strip()

    (tmp_path / "API/__init__.py").write_text("enabled = True")
    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Fixture", "-c", "user.email=test@example.org", "commit", "-qm", "A")
    (tmp_path / "LOG/main.py").write_text("dirty A")
    spec.update(report_path="evidence/run.json", capture="stdout")
    # Import a module in an owned directory. Python writes bytecode even
    # when the scratch repository has no .gitignore.
    argv = [sys.executable, "-c", "import API; print(open('cases.json').read())", "-k", "private-filter"]
    invoke(tmp_path, "collect-evidence", spec, IMPL, argv)
    raw = (tmp_path / IMPL).read_bytes()
    execution = json.loads(raw)["verification"]["execution"]
    assert execution["mode"] == "direct" and execution["started_at"]
    assert execution["workspace"]["commit"] == git("rev-parse", "HEAD")
    assert execution["argv_digest"] and b"private-filter" not in raw
    git("mv", "API/main.py", "API/new.py")
    (tmp_path / "API/added.py").write_text("new")
    spec.update(evidence_records=[IMPL], product_version="B")
    result = invoke(tmp_path, "impact", spec)
    assert result["changed_paths"] == ["API/added.py", "API/main.py", "API/new.py"]
    assert result["reusable"] == ["CORE", "LOG"]
    assert result["details"]["CORE"]["product_version"] == "build1"
    from types import SimpleNamespace
    from sdd_workflow.workflows.step.validate import _load_contract_check

    cc = _load_contract_check()
    claim = {"source_id": "FR-001", "product_version": "B", "environment": spec["environment"],
             "verification_layers": ["UNIT"], "test_ids": ["LOG"], "basis": "No changed dependencies",
             "evidence_refs": [IMPL]}
    plan = SimpleNamespace(rel_path="tasks.json", doc={"satisfied_by_evidence": [claim]})
    errors, references = [], {}
    cc._verify_satisfied_by_evidence(tmp_path, plan, "v1", errors, references=references)
    assert not errors and references["EVD-001", "FR-001", "UNIT"]["evidence_id"] == "EVD-001"
    assert not (tmp_path / QA).exists()
    (tmp_path / "LOG/main.py").write_text("changed")
    git("add", "LOG/main.py")
    (tmp_path / "LOG/main.py").write_text("dirty A")
    assert invoke(tmp_path, "verify-evidence", spec)["reusable"] == ["CORE"]
    cc._verify_satisfied_by_evidence(tmp_path, plan, "v1", errors)
    assert errors[0]["code"] == "STALE_SATISFIED_EVIDENCE"
    (tmp_path / "extra.conf").write_text("unknown")
    assert not invoke(tmp_path, "verify-evidence", spec)["reusable"]
    assert (tmp_path / IMPL).read_bytes() == raw


def test_failed_process_preserves_passing_observations(tmp_path, spec):
    spec.update(report_path="evidence/run.json", capture="stdout")
    argv = [sys.executable, "-c", "print(open('cases.json').read()); raise SystemExit(2)"]
    result = invoke(tmp_path, "collect-evidence", spec, IMPL, argv, code=1)
    assert result["metrics"]["exit_code"] == 2 and result["execution_status"] == "FAILED"
    decision = invoke(tmp_path, "verify-evidence", {**spec, "evidence_records": [IMPL]})
    assert len(decision["blocked"]) == 4 and not decision["failed"] and not decision["reusable"]


def test_indirect_changes_are_potential_impact(tmp_path, spec):
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    (tmp_path / "API/main.py").write_text("API\n# ordinary comment")
    result = invoke(tmp_path, "verify-evidence", {**spec, "evidence_records": [IMPL]})
    assert "Direct input" in result["details"]["API"]["reason"]
    assert "Potential dependency" in result["details"]["UI"]["reason"]
    assert result["reusable"] == ["CORE", "LOG"]
