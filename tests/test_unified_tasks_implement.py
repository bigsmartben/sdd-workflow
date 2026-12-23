"""Tests for unified Tasks and Implement contexts, DAG validation, and isolation."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "scripts" / "python"
SETUP_TASKS = SCRIPTS / "setup_tasks.py"
CHECK_PREREQ = SCRIPTS / "check_prerequisites.py"
CONTRACT_CHECK = SCRIPTS / "contract_check.py"


def _digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _init_project(tmp_path: Path) -> Path:
    (tmp_path / ".sdd" / "templates").mkdir(parents=True)
    (tmp_path / ".sdd" / "templates" / "tasks-template.md").write_text("# Tasks\n", encoding="utf-8")
    (tmp_path / ".sdd" / "feature.json").write_text('{"feature_directory":"specs/001-orig"}\n', encoding="utf-8")
    return tmp_path


def _run(script: Path, *args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def _write_fix_auth(project: Path, rel: str, *, included: list[str], excluded: list[str], bound_rel: str) -> None:
    target = project / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    dec = {
        "schema_version": "1.0",
        "decision_id": "DEC-090",
        "decision_kind": "FIX_AUTHORIZATION",
        "verdict": "PARTIAL_APPROVE" if excluded else "APPROVE",
        "actor": {"actor_id": "alice", "actor_kind": "human", "role": "owner"},
        "source": {"channel": "workflow_gate", "trust_level": "verified_human", "reference": "gate:bug-1"},
        "target": {
            "object_kind": "acceptance_batch",
            "object_id": "BUG-001",
            "version": "1.0.0",
            "content_digests": {bound_rel: _digest(project / bound_rel)},
        },
        "scope": {"included": included, "excluded": excluded},
        "decided_at": "2026-12-23T05:00:00Z",
    }
    target.write_text(json.dumps(dec), encoding="utf-8")


def _write_evidence(
    project: Path,
    rel: str,
    *,
    eid: str = "EVD-100",
    target_refs: list[str],
    version: str = "1.0.1",
    status: str = "PASSED",
    ci_discovery: str | None = None,
    reverse_imports: list[str] | None = None,
) -> dict:
    src = project / "src" / "app.py"
    src.parent.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        src.write_text("print('ok')\n", encoding="utf-8")
    ev = {
        "schema_version": "1.0",
        "evidence_id": eid,
        "evidence_kind": "EXPERIMENT_RUN" if ci_discovery is not None else "REGRESSION_CHECK",
        "subject": {"object_kind": "experiment" if ci_discovery is not None else "task", "object_id": "EXP-001" if ci_discovery is not None else "T001", "target_refs": target_refs},
        "version_binding": {
            "product_version": {"version_id": version},
            "contract_ref": None,
            "source_digests": {"src/app.py": _digest(src)},
        },
        "environment": {
            "os": "win32",
            "runtime": "python-3.14",
            "deployment_target": "local",
            "data_profile": "safe-synthetic",
            "contains_sensitive_data": False,
        },
        "input": {"summary": "safe sample", "sample_refs": [], "parameters": {}},
        "method": {"kind": "automated_test", "command_or_steps": "pytest", "reproducible": True},
        "recorded_at": "2026-12-23T05:00:00Z",
        "execution_status": status,
        "actual_result": {"summary": "ok", "metrics": {}, "artifacts": []},
        "producer": {"producer_kind": "agent", "producer_id": "p1"},
    }
    if ci_discovery is not None:
        ev["test_asset"] = {
            "test_id": "EXP-001",
            "asset_path": "tests/explore/EXP-001-demo/demo.py",
            "lifecycle_state": "EXPERIMENTAL",
            "ci_discovery": ci_discovery,
            "reverse_imports": reverse_imports or [],
        }
    out = project / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ev), encoding="utf-8")
    return ev


def test_explore_dir_resolves_without_touching_feature_pointer(tmp_path: Path) -> None:
    proj = _init_project(tmp_path)
    feat_before = (proj / ".sdd" / "feature.json").read_bytes()
    exp_dir = proj / "tests" / "explore" / "EXP-001-audio-demo"
    exp_dir.mkdir(parents=True)

    setup = _run(SETUP_TASKS, "--json", "--explore-dir", "tests/explore/EXP-001-audio-demo", cwd=proj)
    assert setup.returncode == 0, setup.stderr
    payload = json.loads(setup.stdout)
    assert payload["CONTEXT_KIND"] == "explore"
    assert payload["EXPERIMENT_ID"] == "EXP-001"
    assert Path(payload["TASKS"]) == exp_dir / "tasks.md"
    assert (proj / ".sdd" / "feature.json").read_bytes() == feat_before

    # Without tasks.md, --require-tasks fails cleanly.
    req = _run(CHECK_PREREQ, "--json", "--require-tasks", "--explore-dir", "tests/explore/EXP-001-audio-demo", cwd=proj)
    assert req.returncode == 1

    # With invalid directory format, fails closed.
    bad = _run(SETUP_TASKS, "--json", "--explore-dir", "tests/research/EXP-001-wrong", cwd=proj)
    assert bad.returncode == 1

    # Combining context flags is rejected.
    combo = _run(
        SETUP_TASKS,
        "--json",
        "--explore-dir",
        "tests/explore/EXP-001-audio-demo",
        "--bug-package",
        "bugs/BUG-001/bug-package.json",
        cwd=proj,
    )
    assert combo.returncode == 1


def test_bug_package_binds_findings_without_feature_contract(tmp_path: Path) -> None:
    proj = _init_project(tmp_path)
    feat_before = (proj / ".sdd" / "feature.json").read_bytes()
    bug_dir = proj / "bugs" / "BUG-001"
    bug_dir.mkdir(parents=True)
    bug_md = bug_dir / "bug.md"
    bug_md.write_text("# Bug BUG-001\n\n## F-001\n", encoding="utf-8")
    _write_fix_auth(proj, "bugs/BUG-001/auth.json", included=["F-001"], excluded=["F-002"], bound_rel="bugs/BUG-001/bug.md")
    pkg = {
        "bug_id": "BUG-001",
        "findings": ["F-001"],
        "product_version": "1.0.0",
        "included": ["src/app.py"],
        "excluded": ["src/other.py"],
        "contract": None,
        "authorization": "bugs/BUG-001/auth.json",
    }
    (bug_dir / "bug-package.json").write_text(json.dumps(pkg), encoding="utf-8")

    setup = _run(SETUP_TASKS, "--json", "--bug-package", "bugs/BUG-001/bug-package.json", cwd=proj)
    assert setup.returncode == 0, setup.stderr
    data = json.loads(setup.stdout)
    assert data["CONTEXT_KIND"] == "bug"
    assert data["BUG_ID"] == "BUG-001"
    assert data["FINDINGS"] == ["F-001"]
    assert data["CONTRACTS"] == []
    assert Path(data["TASKS"]) == bug_dir / "tasks.md"
    assert (proj / ".sdd" / "feature.json").read_bytes() == feat_before

    # Excluded finding F-002 is rejected.
    pkg["findings"] = ["F-002"]
    (bug_dir / "bug-package.json").write_text(json.dumps(pkg), encoding="utf-8")
    denied = _run(SETUP_TASKS, "--json", "--bug-package", "bugs/BUG-001/bug-package.json", cwd=proj)
    assert denied.returncode == 1
    assert "F-002" in denied.stderr or "OUT_OF_AUTHORIZED_SCOPE" in denied.stderr


def test_check_tasks_enforces_dag_dedup_assignment_and_evidence(tmp_path: Path) -> None:
    proj = _init_project(tmp_path)
    tasks_rel = "bugs/BUG-001/tasks.md"
    tasks_file = proj / tasks_rel
    tasks_file.parent.mkdir(parents=True)
    tasks_file.write_text(
        "# Tasks\n\n"
        "- [ ] T001 [BUILD] Fix retry filter | Refs: F-001 | Depends: none | Done when: only wrong chars returned\n"
        "- [ ] T002 [BUILD] Duplicate retry filter | Refs: F-001 | Depends: none | Done when: only wrong chars returned\n",
        encoding="utf-8",
    )
    dup = _run(CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel, "--json", cwd=proj)
    assert dup.returncode == 1
    assert "DUPLICATE_TASK_GAP" in dup.stdout

    # UAT/F IDs in Depends rejected.
    tasks_file.write_text(
        "- [ ] T001 [BUILD] Fix retry filter | Refs: F-001 | Depends: UAT-001 | Done when: fixed\n",
        encoding="utf-8",
    )
    bad_dep = _run(CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel, "--json", cwd=proj)
    assert bad_dep.returncode == 1
    assert "INVALID_TASK_DEPENDENCY" in bad_dep.stdout

    # Cycle rejected.
    tasks_file.write_text(
        "- [ ] T001 [BUILD] Step A | Refs: F-001 | Depends: T002 | Done when: a\n"
        "- [ ] T002 [BUILD] Step B | Refs: F-001 | Depends: T001 | Done when: b\n",
        encoding="utf-8",
    )
    cyc = _run(CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel, "--json", cwd=proj)
    assert cyc.returncode == 1
    assert "TASK_DEPENDENCY_CYCLE" in cyc.stdout

    # Empty selection rejected.
    tasks_file.write_text(
        "- [ ] T001 [BUILD] Base | Refs: F-001 | Depends: none | Done when: base done\n"
        "- [ ] T002 [BUILD] Child | Refs: F-001 | Depends: T001 | Done when: child done\n",
        encoding="utf-8",
    )
    empty = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "assignment", "--json", cwd=proj,
    )
    assert empty.returncode == 1
    assert "EMPTY_TASK_SELECTION" in empty.stdout

    # Unsatisfied dependency rejected on assignment.
    unmet = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "assignment", "--assign", "T002", "--json", cwd=proj,
    )
    assert unmet.returncode == 1
    assert "UNSATISFIED_TASK_DEPENDENCY" in unmet.stdout

    # Valid ordered assignment passes.
    ok_assign = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "assignment", "--assign", "T001", "--assign", "T002", "--json", cwd=proj,
    )
    assert ok_assign.returncode == 0, ok_assign.stdout

    # Completion rejects unassigned task, unchecked task, wrong version, and conflicting evidence.
    tasks_file.write_text(
        "- [X] T001 [BUILD] Base | Refs: F-001 | Depends: none | Done when: base done\n"
        "- [X] T002 [BUILD] Child | Refs: F-001 | Depends: T001 | Done when: child done\n",
        encoding="utf-8",
    )
    _write_evidence(proj, "evidence/ok.json", eid="EVD-101", target_refs=["T001", "F-001"], version="1.0.1", status="PASSED")
    _write_evidence(proj, "evidence/wrong-ver.json", eid="EVD-102", target_refs=["T001", "F-001"], version="1.0.0", status="PASSED")
    _write_evidence(proj, "evidence/fail.json", eid="EVD-103", target_refs=["T001", "F-001"], version="1.0.1", status="FAILED")

    ok_done = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "completion", "--assign", "T001", "--completed", "T001",
        "--product-version", "1.0.1", "--evidence", "evidence/ok.json", "--json", cwd=proj,
    )
    assert ok_done.returncode == 0, ok_done.stdout

    unassigned_done = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "completion", "--assign", "T001", "--completed", "T002",
        "--product-version", "1.0.1", "--evidence", "evidence/ok.json", "--json", cwd=proj,
    )
    assert unassigned_done.returncode == 1
    assert "UNASSIGNED_TASK_COMPLETED" in unassigned_done.stdout

    wrong_ver = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "completion", "--assign", "T001", "--completed", "T001",
        "--product-version", "1.0.1", "--evidence", "evidence/wrong-ver.json", "--json", cwd=proj,
    )
    assert wrong_ver.returncode == 1
    assert "VERSION_MISMATCH" in wrong_ver.stdout

    conflict = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "completion", "--assign", "T001", "--completed", "T001",
        "--product-version", "1.0.1", "--evidence", "evidence/ok.json", "--evidence", "evidence/fail.json", "--json", cwd=proj,
    )
    assert conflict.returncode == 1
    assert "CONFLICTING_VERIFICATION_RESULTS" in conflict.stdout


def test_experiment_completion_blocks_product_write_and_ci_inclusion(tmp_path: Path) -> None:
    proj = _init_project(tmp_path)
    exp_dir = "tests/explore/EXP-001-demo"
    tasks_rel = f"{exp_dir}/tasks.md"
    tasks_file = proj / tasks_rel
    tasks_file.parent.mkdir(parents=True)
    tasks_file.write_text(
        "- [X] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-001 | Depends: none | Done when: isolated run recorded\n",
        encoding="utf-8",
    )
    _write_evidence(proj, f"{exp_dir}/EVD-201.json", eid="EVD-201", target_refs=["T001", "EXP-001"], version="exp-1", ci_discovery="excluded")
    _write_evidence(proj, f"{exp_dir}/EVD-202.json", eid="EVD-202", target_refs=["T001", "EXP-001"], version="exp-1", ci_discovery="routine_ci")

    ok = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "completion", "--assign", "T001", "--completed", "T001",
        "--work-kind", "EXPERIMENT", "--explore-dir", exp_dir,
        "--product-version", "exp-1", "--evidence", f"{exp_dir}/EVD-201.json",
        "--written-path", f"{exp_dir}/demo.py", "--json", cwd=proj,
    )
    assert ok.returncode == 0, ok.stdout

    escaped = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "completion", "--assign", "T001", "--completed", "T001",
        "--work-kind", "EXPERIMENT", "--explore-dir", exp_dir,
        "--product-version", "exp-1", "--evidence", f"{exp_dir}/EVD-201.json",
        "--written-path", "src/app.py", "--json", cwd=proj,
    )
    assert escaped.returncode == 1
    assert "EXPERIMENT_ISOLATION_VIOLATION" in escaped.stdout

    in_ci = _run(
        CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel,
        "--mode", "completion", "--assign", "T001", "--completed", "T001",
        "--work-kind", "EXPERIMENT", "--explore-dir", exp_dir,
        "--product-version", "exp-1", "--evidence", f"{exp_dir}/EVD-202.json",
        "--written-path", f"{exp_dir}/demo.py", "--json", cwd=proj,
    )
    assert in_ci.returncode == 1
    assert "EXPERIMENT_NOT_EXCLUDED_FROM_CI" in in_ci.stdout


def test_implement_template_forbids_default_select_all() -> None:
    text = " ".join((REPO_ROOT / "templates" / "commands" / "implement.md").read_text(encoding="utf-8").split())
    assert "select every unchecked task" not in text.lower()
    assert "EMPTY_TASK_SELECTION" in text
    assert "--explore-dir" in text and "--bug-package" in text


def _write_junit_report(project: Path, rel: str, status: str, *, version: str = "1.0.1", revision: str = "v1") -> dict:
    child = {"PASSED": "", "FAILED": '<failure message="boom"/>', "SKIPPED": "<skipped/>"}[status]
    raw = (
        f'<?xml version="1.0" encoding="utf-8"?>\n'
        f'<testsuites><testsuite name="pytest"><testcase classname="t.mod" name="test_one">{child}</testcase></testsuite></testsuites>\n'
    ).encode("utf-8")
    target = project / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return {
        "report_id": f"R-{status}",
        "path": rel,
        "format": "junit-xml",
        "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "product_version": version,
        "contract_revision": revision,
        "entrypoint": f"pytest --junitxml={rel}",
    }


def test_check_tasks_completion_requires_passing_junit_report(tmp_path: Path) -> None:
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    tasks_rel = "specs/001-orig/tasks.md"
    tasks_file = proj / tasks_rel
    tasks_file.parent.mkdir(parents=True)
    tasks_file.write_text(
        "- [X] T001 [BUILD] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes\n",
        encoding="utf-8",
    )

    skipped = _write_junit_report(proj, "reports/skip.xml", "SKIPPED")
    res_skip = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        product_version="1.0.1", contract_revision="v1", test_reports=[skipped],
    )
    assert res_skip["valid"] is False
    codes = {v["code"] for v in res_skip["violations"]}
    assert "REQUIRED_VERIFICATION_SKIPPED" in codes
    assert "MISSING_REQUIRED_VERIFICATION" in codes

    failed = _write_junit_report(proj, "reports/fail.xml", "FAILED")
    res_fail = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        product_version="1.0.1", contract_revision="v1", test_reports=[failed],
    )
    assert res_fail["valid"] is False
    assert "REQUIRED_VERIFICATION_FAILED" in {v["code"] for v in res_fail["violations"]}

    passed = _write_junit_report(proj, "reports/pass.xml", "PASSED")
    res_pass = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        product_version="1.0.1", contract_revision="v1", test_reports=[passed],
    )
    assert res_pass["valid"] is True, res_pass


def test_check_tasks_preserves_legacy_uat_and_blocks_new_ones(tmp_path: Path) -> None:
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    tasks_rel = "specs/001-orig/tasks.md"
    tasks_file = proj / tasks_rel
    tasks_file.parent.mkdir(parents=True)
    tasks_file.write_text(
        "- [ ] T001 [BUILD] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes\n"
        "- [ ] T002 [UAT] Legacy UAT | Refs: UAT-001 | Depends: T001 | Done when: legacy pass\n",
        encoding="utf-8",
    )

    assert contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T001"],
    )["valid"] is True

    disallowed = contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T001"], allow_legacy_uat=False,
    )
    assert disallowed["valid"] is False
    assert "FORBIDDEN_UAT_TASK" in {v["code"] for v in disallowed["violations"]}

    assert contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T001"], allowed_legacy_uat_ids=["T002"],
    )["valid"] is True

    tasks_file.write_text(
        tasks_file.read_text(encoding="utf-8")
        + "- [ ] T003 [UAT] Newly added UAT | Refs: UAT-002 | Depends: T001 | Done when: forbidden\n",
        encoding="utf-8",
    )
    new_uat = contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T001"], allowed_legacy_uat_ids=["T002"],
    )
    assert new_uat["valid"] is False
    assert "FORBIDDEN_UAT_TASK" in {v["code"] for v in new_uat["violations"]}
