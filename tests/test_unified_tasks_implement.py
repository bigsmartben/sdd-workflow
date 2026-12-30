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
    from tests.governance import ratify

    (tmp_path / ".sdd" / "templates").mkdir(parents=True)
    (tmp_path / ".sdd" / "templates" / "tasks-template.json").write_bytes(
        (REPO_ROOT / "templates" / "tasks-template.json").read_bytes()
    )
    (tmp_path / ".sdd" / "feature.json").write_text('{"feature_directory":"specs/001-orig"}\n', encoding="utf-8")
    ratify(tmp_path)
    return tmp_path


def _write_tasks_json(
    project: Path,
    rel: str,
    tasks: list[dict],
    *,
    kind: str = "feature",
    contract_id: str | None = "orig",
    contract_revision: str | None = "v1",
) -> Path:
    from tests.workflows._exit_fixtures import make_tasks_json

    if kind == "explore":
        kind = "experiment"
    kwargs: dict = {"kind": kind}
    if kind == "feature":
        kwargs.update(
            contract_id=contract_id or "orig",
            contract_revision=contract_revision or "v1",
            contract_path="specs/001-orig/contract.json",
            uat_path=None,
            prototype_path=None,
        )
    elif kind == "experiment":
        parent = Path(rel).parent.as_posix()
        kwargs["explore_dir"] = parent if parent.startswith("tests/explore/EXP-") else "tests/explore/EXP-001-demo"
    elif kind == "bug":
        kwargs["bug_id"] = Path(rel).parent.name or "BUG-001"
    elif kind == "refactor":
        kwargs["refactor_id"] = "REF-001"
        kwargs["refactor_revision"] = "v1"
    doc = make_tasks_json(tasks, **kwargs)
    target = project / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return target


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


def _write_typed_ev(
    project: Path,
    rel: str,
    *,
    eid: str,
    evidence_kind: str,
    target_refs: list[str],
    version: str = "1.0.1",
    status: str = "PASSED",
    object_kind: str = "task",
    object_id: str = "T001",
    method_kind: str = "automated_test",
    reproducible: bool = True,
    demo_runnable: bool | None = None,
    artifacts: list[str] | None = None,
    before_after: dict | None = None,
    contains_sensitive_data: bool = False,
    test_asset: dict | None = None,
) -> dict:
    src = project / "src" / "app.py"
    src.parent.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        src.write_text("print('ok')\n", encoding="utf-8")
    actual: dict = {"summary": f"{evidence_kind} {status}", "metrics": {}, "artifacts": list(artifacts or [])}
    if demo_runnable is not None:
        actual["demo_runnable"] = demo_runnable
    if before_after is not None:
        actual["before_after"] = before_after
    ev: dict = {
        "schema_version": "1.0",
        "evidence_id": eid,
        "evidence_kind": evidence_kind,
        "subject": {"object_kind": object_kind, "object_id": object_id, "target_refs": target_refs},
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
            "contains_sensitive_data": contains_sensitive_data,
        },
        "input": {"summary": "safe sample", "sample_refs": [], "parameters": {}},
        "method": {"kind": method_kind, "command_or_steps": "pytest", "reproducible": reproducible},
        "recorded_at": "2026-12-23T05:00:00Z",
        "execution_status": status,
        "actual_result": actual,
        "producer": {"producer_kind": "agent", "producer_id": "p1"},
    }
    if test_asset is not None:
        ev["test_asset"] = test_asset
    out = project / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ev), encoding="utf-8")
    return ev


def _write_junit_report(
    project: Path,
    rel: str,
    status: str,
    *,
    version: str = "1.0.1",
    revision: str = "v1",
    phase: str = "AFTER_FIX",
    test_name: str = "test_one",
) -> dict:
    child = {"PASSED": "", "FAILED": '<failure message="boom"/>', "SKIPPED": "<skipped/>"}[status]
    raw = (
        f'<?xml version="1.0" encoding="utf-8"?>\n'
        f'<testsuites><testsuite name="pytest"><testcase classname="t.mod" name="{test_name}">{child}</testcase></testsuite></testsuites>\n'
    ).encode("utf-8")
    target = project / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return {
        "report_id": f"R-{phase}-{status}-{test_name}",
        "path": rel,
        "format": "junit-xml",
        "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "product_version": version,
        "contract_revision": revision,
        "phase": phase,
        "entrypoint": f"pytest --junitxml={rel}",
    }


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
    assert Path(payload["TASKS"]) == exp_dir / "tasks.json"
    assert (proj / ".sdd" / "feature.json").read_bytes() == feat_before

    # Without tasks.json, --require-tasks fails cleanly.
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
    assert Path(data["TASKS"]) == bug_dir / "tasks.json"
    assert (proj / ".sdd" / "feature.json").read_bytes() == feat_before

    # Excluded finding F-002 is rejected.
    pkg["findings"] = ["F-002"]
    (bug_dir / "bug-package.json").write_text(json.dumps(pkg), encoding="utf-8")
    denied = _run(SETUP_TASKS, "--json", "--bug-package", "bugs/BUG-001/bug-package.json", cwd=proj)
    assert denied.returncode == 1
    assert "F-002" in denied.stderr or "OUT_OF_AUTHORIZED_SCOPE" in denied.stderr


def test_check_tasks_enforces_dag_dedup_assignment_and_evidence(tmp_path: Path) -> None:
    proj = _init_project(tmp_path)
    tasks_rel = "bugs/BUG-001/tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "BUGFIX", "description": "Fix retry filter", "refs": ["F-001"], "done_when": "only wrong chars returned"},
            {"task_id": "T002", "task_type": "BUGFIX", "description": "Duplicate retry filter", "refs": ["F-001"], "done_when": "only wrong chars returned"},
        ],
        kind="bug",
    )
    dup = _run(CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel, "--json", cwd=proj)
    assert dup.returncode == 1
    assert "DUPLICATE_TASK_GAP" in dup.stdout

    # UAT/F IDs in depends rejected.
    _write_tasks_json(
        proj,
        tasks_rel,
        [{"task_id": "T001", "task_type": "BUGFIX", "description": "Fix retry filter", "refs": ["F-001"], "depends": ["UAT-001"], "done_when": "fixed"}],
        kind="bug",
    )
    bad_dep = _run(CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel, "--json", cwd=proj)
    assert bad_dep.returncode == 1
    assert "INVALID_TASK_DEPENDENCY" in bad_dep.stdout

    # Cycle rejected.
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "BUGFIX", "description": "Step A", "refs": ["F-001"], "depends": ["T002"], "done_when": "a"},
            {"task_id": "T002", "task_type": "BUGFIX", "description": "Step B", "refs": ["F-001"], "depends": ["T001"], "done_when": "b"},
        ],
        kind="bug",
    )
    cyc = _run(CONTRACT_CHECK, "check-tasks", "--project-root", str(proj), "--tasks", tasks_rel, "--json", cwd=proj)
    assert cyc.returncode == 1
    assert "TASK_DEPENDENCY_CYCLE" in cyc.stdout

    # Empty selection rejected.
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "BUGFIX", "description": "Base", "refs": ["F-001"], "depends": [], "done_when": "base done"},
            {"task_id": "T002", "task_type": "BUGFIX", "description": "Child", "refs": ["F-001"], "depends": ["T001"], "done_when": "child done"},
        ],
        kind="bug",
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

    # Completion rejects unassigned task, pending task, wrong version, and conflicting evidence.
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "BUGFIX", "description": "Base", "refs": ["F-001"], "depends": [], "done_when": "base done", "status": "COMPLETED"},
            {"task_id": "T002", "task_type": "BUGFIX", "description": "Child", "refs": ["F-001"], "depends": ["T001"], "done_when": "child done", "status": "COMPLETED"},
        ],
        kind="bug",
    )
    ba = {
        "before_status": "FAILED",
        "after_status": "PASSED",
        "before_product_version": "1.0.0",
        "after_product_version": "1.0.1",
        "finding_refs": ["F-001"],
        "comparable_conditions": True,
    }
    _write_typed_ev(proj, "evidence/ok.json", eid="EVD-101", evidence_kind="REGRESSION_CHECK", target_refs=["T001", "F-001"], version="1.0.1", status="PASSED", before_after=ba)
    _write_typed_ev(proj, "evidence/wrong-ver.json", eid="EVD-102", evidence_kind="REGRESSION_CHECK", target_refs=["T001", "F-001"], version="1.0.0", status="PASSED", before_after=ba)
    _write_typed_ev(proj, "evidence/fail.json", eid="EVD-103", evidence_kind="REGRESSION_CHECK", target_refs=["T001", "F-001"], version="1.0.1", status="FAILED", before_after=ba)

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
    tasks_rel = f"{exp_dir}/tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [{"task_id": "T001", "task_type": "RESEARCH", "mode": "TECH", "description": "Measure latency", "refs": ["EXP-001"], "done_when": "isolated run recorded", "status": "COMPLETED"}],
        kind="explore",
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


def _unused_placeholder_removed() -> None:
    pass


def test_check_tasks_completion_requires_passing_junit_report(tmp_path: Path) -> None:
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    tasks_rel = "specs/001-orig/tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [{"task_id": "T001", "task_type": "FEATURE", "description": "Implement retry", "refs": ["FR-001"], "done_when": "test passes", "status": "COMPLETED"}],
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


def test_check_tasks_rejects_forbidden_uat_tasks_in_tasks_json(tmp_path: Path) -> None:
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    tasks_rel = "specs/001-orig/tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "FEATURE", "description": "Implement retry", "refs": ["FR-001"], "done_when": "test passes"},
            {"task_id": "T002", "task_type": "UAT", "description": "Forbidden UAT task", "refs": ["UAT-001"], "depends": ["T001"], "done_when": "forbidden"},
        ],
    )

    disallowed = contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T001"],
    )
    assert disallowed["valid"] is False
    codes = {v["code"] for v in disallowed["violations"]}
    assert codes & {"FORBIDDEN_UAT_TASK", "INVALID_TASK_TYPE", "SCHEMA_ENUM_ERROR"}


def test_missing_retired_and_unknown_task_types_fail_closed(tmp_path: Path) -> None:
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    tasks_rel = "specs/001-orig/tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "", "description": "Missing type", "refs": ["FR-001"], "done_when": "done"},
            {"task_id": "T002", "task_type": "BUILD", "description": "Retired build", "refs": ["FR-002"], "done_when": "done"},
            {"task_id": "T003", "task_type": "MAGIC", "description": "Unknown type", "refs": ["FR-003"], "done_when": "done"},
        ],
    )
    res = contract_check.check_tasks(proj, tasks_rel, mode="graph")
    assert res["valid"] is False
    codes = {v["code"] for v in res["violations"]}
    assert {"MISSING_TASK_TYPE", "RETIRED_TASK_TYPE", "INVALID_TASK_TYPE"} <= codes

    # Traceability bundle also rejects retired BUILD task_type.
    trace = contract_check.check_traceability(
        proj,
        {
            "contracts": [],
            "decisions": [],
            "tasks": [{"task_id": "T001", "task_type": "BUILD", "experiment_id": "EXP-001", "depends": []}],
        },
        verify_digests=False,
    )
    assert trace["valid"] is False
    assert "RETIRED_TASK_TYPE" in {v["code"] for v in trace["violations"]}


def test_all_five_task_types_enforce_evidence_and_reject_wrong_substitution(tmp_path: Path) -> None:
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    # Real demo artifact on disk
    demo_script = proj / "tests/explore/EXP-001-speech/demo.py"
    demo_script.parent.mkdir(parents=True, exist_ok=True)
    demo_script.write_text("print('demo')\n", encoding="utf-8")

    # Evidence records across types
    ev_src = _write_typed_ev(proj, "ev/src.json", eid="EVD-301", evidence_kind="SOURCE_INSPECTION", target_refs=["T001", "T002", "T003", "T004", "T005", "FR-001", "F-001", "EXP-001", "REF-001"], method_kind="static_analysis")
    ev_exp_pass = _write_typed_ev(
        proj, "ev/exp_pass.json", eid="EVD-302", evidence_kind="EXPERIMENT_RUN",
        target_refs=["T003", "EXP-001"], method_kind="benchmark",
        test_asset={"test_id": "EXP-001", "asset_path": "tests/explore/EXP-001-speech/demo.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []},
    )
    ev_exp_unexec = _write_typed_ev(proj, "ev/exp_unexec.json", eid="EVD-303", evidence_kind="EXPERIMENT_RUN", target_refs=["T003", "EXP-001"], status="NOT_RUN", method_kind="benchmark")
    ev_demo_ok = _write_typed_ev(
        proj, "ev/demo_ok.json", eid="EVD-304", evidence_kind="EXPERIMENT_RUN",
        target_refs=["T004", "EXP-001"], method_kind="demo_execution", demo_runnable=True,
        artifacts=["tests/explore/EXP-001-speech/demo.py"],
        test_asset={"test_id": "EXP-001", "asset_path": "tests/explore/EXP-001-speech/demo.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []},
    )
    ev_demo_bad = _write_typed_ev(proj, "ev/demo_bad.json", eid="EVD-305", evidence_kind="EXPERIMENT_RUN", target_refs=["T004", "EXP-001"], method_kind="demo_execution", demo_runnable=False, artifacts=["tests/explore/EXP-001-speech/demo.py"])
    ev_repro = _write_typed_ev(proj, "ev/repro.json", eid="EVD-306", evidence_kind="REPRODUCTION", target_refs=["T002", "F-001"], method_kind="manual_observation", reproducible=False)
    ev_beh = _write_typed_ev(proj, "ev/beh.json", eid="EVD-307", evidence_kind="BEHAVIOR_BASELINE", target_refs=["T005", "REF-001"])
    ev_tgt = _write_typed_ev(proj, "ev/tgt.json", eid="EVD-308", evidence_kind="REFACTOR_TARGET_CHECK", target_refs=["T005", "REF-001"], method_kind="architecture_check")
    ev_feat_ok = _write_typed_ev(proj, "ev/feat.json", eid="EVD-309", evidence_kind="UAT_EXECUTION", target_refs=["T001", "FR-001"])

    # 1. FEATURE: rejects research/demo evidence, accepts UAT_EXECUTION / passing JUnit.
    t_feat = "specs/001-orig/feat-tasks.json"
    _write_tasks_json(
        proj,
        t_feat,
        [{"task_id": "T001", "task_type": "FEATURE", "description": "Feature work", "refs": ["FR-001"], "done_when": "works", "status": "COMPLETED"}],
    )
    assert "WRONG_EVIDENCE_TYPE" in {v["code"] for v in contract_check.check_tasks(
        proj, t_feat, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        product_version="1.0.1", evidence_records=[ev_src],
    )["violations"]}
    assert contract_check.check_tasks(
        proj, t_feat, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        product_version="1.0.1", evidence_records=[ev_feat_ok],
    )["valid"] is True

    # 2. BUGFIX: requires F-### ref; rejects REPRODUCTION-only; accepts BEFORE_FIX+AFTER_FIX JUnit pair.
    t_bug = "bugs/BUG-9/tasks.json"
    _write_tasks_json(
        proj,
        t_bug,
        [{"task_id": "T002", "task_type": "BUGFIX", "description": "Fix missing ref", "refs": ["FR-001"], "done_when": "fixed", "status": "COMPLETED"}],
        kind="bug",
    )
    assert "MISSING_FINDING_REF" in {v["code"] for v in contract_check.check_tasks(proj, t_bug, mode="graph")["violations"]}
    _write_tasks_json(
        proj,
        t_bug,
        [{"task_id": "T002", "task_type": "BUGFIX", "description": "Fix F-001", "refs": ["F-001"], "done_when": "fixed", "status": "COMPLETED"}],
        kind="bug",
    )
    repro_res = contract_check.check_tasks(
        proj, t_bug, mode="completion", assigned_tasks=["T002"], completed_tasks=["T002"],
        product_version="1.0.1", evidence_records=[ev_repro],
    )
    assert repro_res["valid"] is False
    assert {"WRONG_EVIDENCE_TYPE", "INVALID_BEFORE_AFTER_EVIDENCE"} <= {v["code"] for v in repro_res["violations"]}
    j_before = _write_junit_report(proj, "reports/b.xml", "FAILED", version="1.0.0", phase="BEFORE_FIX", test_name="test_reg")
    j_after = _write_junit_report(proj, "reports/a.xml", "PASSED", version="1.0.1", phase="AFTER_FIX", test_name="test_reg")
    # Unbound JUnit pair must NOT satisfy BUGFIX.
    unbound_res = contract_check.check_tasks(
        proj, t_bug, mode="completion", assigned_tasks=["T002"], completed_tasks=["T002"],
        product_version="1.0.1", contract_revision="v1", test_reports=[j_before, j_after],
    )
    assert unbound_res["valid"] is False
    assert "INVALID_BEFORE_AFTER_EVIDENCE" in {v["code"] for v in unbound_res["violations"]}
    # Bound JUnit pair satisfies BUGFIX.
    j_before_bound = {**j_before, "target_tests": {"F-001": ["t.mod::test_reg"]}}
    j_after_bound = {**j_after, "target_tests": {"F-001": ["t.mod::test_reg"]}}
    assert contract_check.check_tasks(
        proj, t_bug, mode="completion", assigned_tasks=["T002"], completed_tasks=["T002"],
        product_version="1.0.1", contract_revision="v1", test_reports=[j_before_bound, j_after_bound],
    )["valid"] is True

    # 3. RESEARCH + DEMO in SAME research spec: research report alone fails DEMO; runnable demo passes!
    t_exp = "tests/explore/EXP-001-speech/tasks.json"
    _write_tasks_json(
        proj,
        t_exp,
        [
            {"task_id": "T003", "task_type": "RESEARCH", "mode": "TECH", "description": "Benchmark offline speech", "refs": ["EXP-001"], "done_when": "metrics saved", "status": "COMPLETED"},
            {"task_id": "T004", "task_type": "DEMO", "description": "Runnable speech demo", "refs": ["EXP-001"], "done_when": "demo starts and runs", "status": "COMPLETED"},
        ],
        kind="explore",
    )
    # RESEARCH accepts reproducible EXPERIMENT_RUN, rejects NOT_RUN
    assert contract_check.check_tasks(
        proj, t_exp, mode="completion", assigned_tasks=["T003"], completed_tasks=["T003"],
        work_kind="EXPERIMENT", explore_dir="tests/explore/EXP-001-speech",
        product_version="1.0.1", evidence_records=[ev_exp_unexec],
    )["valid"] is False
    assert "UNEXECUTED_EVIDENCE" in {v["code"] for v in contract_check.check_tasks(
        proj, t_exp, mode="completion", assigned_tasks=["T003"], completed_tasks=["T003"],
        work_kind="EXPERIMENT", explore_dir="tests/explore/EXP-001-speech",
        product_version="1.0.1", evidence_records=[ev_exp_unexec],
    )["violations"]}
    assert contract_check.check_tasks(
        proj, t_exp, mode="completion", assigned_tasks=["T003"], completed_tasks=["T003"],
        work_kind="EXPERIMENT", explore_dir="tests/explore/EXP-001-speech",
        product_version="1.0.1", evidence_records=[ev_exp_pass],
    )["valid"] is True
    # DEMO rejects research-report/benchmark evidence and demo_runnable=False
    demo_wrong = contract_check.check_tasks(
        proj, t_exp, mode="completion", assigned_tasks=["T004"], completed_tasks=["T004"],
        work_kind="EXPERIMENT", explore_dir="tests/explore/EXP-001-speech",
        product_version="1.0.1", evidence_records=[ev_exp_pass],
    )
    assert demo_wrong["valid"] is False
    assert {"WRONG_EVIDENCE_TYPE", "DEMO_NOT_RUNNABLE"} <= {v["code"] for v in demo_wrong["violations"]}
    demo_false = contract_check.check_tasks(
        proj, t_exp, mode="completion", assigned_tasks=["T004"], completed_tasks=["T004"],
        work_kind="EXPERIMENT", explore_dir="tests/explore/EXP-001-speech",
        product_version="1.0.1", evidence_records=[ev_demo_bad],
    )
    assert demo_false["valid"] is False and "DEMO_NOT_RUNNABLE" in {v["code"] for v in demo_false["violations"]}
    # Both together succeed with their respective evidence
    assert contract_check.check_tasks(
        proj, t_exp, mode="completion", assigned_tasks=["T003", "T004"], completed_tasks=["T003", "T004"],
        work_kind="EXPERIMENT", explore_dir="tests/explore/EXP-001-speech",
        product_version="1.0.1", evidence_records=[ev_exp_pass, ev_demo_ok],
    )["valid"] is True

    # 4. REFACTOR: single baseline fails, dual baselines pass.
    t_ref = "refactors/REF-001/v1/tasks.json"
    _write_tasks_json(
        proj,
        t_ref,
        [{"task_id": "T005", "task_type": "REFACTOR", "description": "Align store", "refs": ["REF-001"], "done_when": "both baselines hold", "status": "COMPLETED"}],
        kind="refactor",
    )
    ref_single = contract_check.check_tasks(
        proj, t_ref, mode="completion", assigned_tasks=["T005"], completed_tasks=["T005"],
        work_kind="REFACTOR", product_version="1.0.1", evidence_records=[ev_beh],
    )
    assert ref_single["valid"] is False and "INCOMPLETE_REFACTOR_EVIDENCE" in {v["code"] for v in ref_single["violations"]}
    assert contract_check.check_tasks(
        proj, t_ref, mode="completion", assigned_tasks=["T005"], completed_tasks=["T005"],
        work_kind="REFACTOR", product_version="1.0.1", evidence_records=[ev_beh, ev_tgt],
    )["valid"] is True


def test_mixed_dag_infeasible_research_blocks_dependent_only_and_permissions_enforced(tmp_path: Path) -> None:
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    tasks_rel = "specs/001-orig/mixed-tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "RESEARCH", "mode": "CMP", "description": "Test option A", "refs": ["FR-001"], "done_when": "measured", "status": "COMPLETED"},
            {"task_id": "T002", "task_type": "FEATURE", "description": "Build option A", "refs": ["FR-001"], "depends": ["T001"], "done_when": "passes"},
            {"task_id": "T003", "task_type": "BUGFIX", "description": "Fix independent F-001", "refs": ["F-001"], "done_when": "fixed"},
            {"task_id": "T004", "task_type": "RESEARCH", "mode": "TECH", "description": "Evaluate option B", "refs": ["FR-001"], "depends": ["T001"], "done_when": "compared"},
        ],
    )
    ev_falsified = _write_typed_ev(proj, "ev/falsified.json", eid="EVD-401", evidence_kind="EXPERIMENT_RUN", target_refs=["T001", "FR-001"], status="FALSIFIED", method_kind="benchmark")
    ev_alt_pass = _write_typed_ev(proj, "ev/alt.json", eid="EVD-402", evidence_kind="SOURCE_INSPECTION", target_refs=["T004", "FR-001"], status="PASSED", method_kind="static_analysis")

    # T001 completes cleanly with FALSIFIED evidence!
    r_done = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        product_version="1.0.1", evidence_records=[ev_falsified],
    )
    assert r_done["valid"] is True, r_done

    # T002 (FEATURE depending on falsified T001) is BLOCKED at assignment.
    blocked = contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T002"],
        evidence_records=[ev_falsified], research_conclusions={"T001": "INFEASIBLE"},
    )
    assert blocked["valid"] is False and "INFEASIBLE_RESEARCH_DEPENDENCY" in {v["code"] for v in blocked["violations"]}

    # Independent T003 and alternative TECH research T004 remain ALLOWED.
    ok_ind = contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T003", "T004"],
        evidence_records=[ev_falsified], research_conclusions={"T001": "INFEASIBLE"},
    )
    assert ok_ind["valid"] is True, ok_ind

    # Once T004 (TECH alternative) completes FEASIBLE, a downstream FEATURE depending on T004 is NOT blocked by T001.
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "RESEARCH", "mode": "CMP", "description": "Test option A", "refs": ["FR-001"], "done_when": "measured", "status": "COMPLETED"},
            {"task_id": "T002", "task_type": "FEATURE", "description": "Build option A", "refs": ["FR-001"], "depends": ["T001"], "done_when": "passes"},
            {"task_id": "T004", "task_type": "RESEARCH", "mode": "TECH", "description": "Evaluate option B", "refs": ["FR-001"], "depends": ["T001"], "done_when": "compared", "status": "COMPLETED"},
            {"task_id": "T005", "task_type": "FEATURE", "description": "Build option B", "refs": ["FR-001"], "depends": ["T004"], "done_when": "option B passes"},
        ],
    )
    ok_alt = contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T005"],
        evidence_records=[ev_falsified, ev_alt_pass],
        research_conclusions={"T001": "INFEASIBLE", "T004": "FEASIBLE"},
    )
    assert ok_alt["valid"] is True, ok_alt

    # Task types never expand permissions / scope / protected writes.
    esc = contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T005"], work_kind="EXPERIMENT",
    )
    assert esc["valid"] is False and "OUT_OF_AUTHORIZED_SCOPE" in {v["code"] for v in esc["violations"]}
    excl = contract_check.check_tasks(
        proj, tasks_rel, mode="assignment", assigned_tasks=["T005"], excluded_refs=["FR-001"],
    )
    assert excl["valid"] is False and "OUT_OF_AUTHORIZED_SCOPE" in {v["code"] for v in excl["violations"]}
    ev_feat = _write_typed_ev(proj, "ev/feat5.json", eid="EVD-403", evidence_kind="UAT_EXECUTION", target_refs=["T005", "FR-001"])
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "RESEARCH", "mode": "CMP", "description": "Test option A", "refs": ["FR-001"], "done_when": "measured", "status": "COMPLETED"},
            {"task_id": "T002", "task_type": "FEATURE", "description": "Build option A", "refs": ["FR-001"], "depends": ["T001"], "done_when": "passes"},
            {"task_id": "T004", "task_type": "RESEARCH", "mode": "TECH", "description": "Evaluate option B", "refs": ["FR-001"], "depends": ["T001"], "done_when": "compared", "status": "COMPLETED"},
            {"task_id": "T005", "task_type": "FEATURE", "description": "Build option B", "refs": ["FR-001"], "depends": ["T004"], "done_when": "option B passes", "status": "COMPLETED"},
        ],
    )
    prot = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T005"], completed_tasks=["T005"],
        product_version="1.0.1", evidence_records=[ev_feat], written_paths=["specs/001-orig/uat.json"],
    )
    assert prot["valid"] is False and "OWNERSHIP_VIOLATION" in {v["code"] for v in prot["violations"]}


def _write_multi_case_junit(
    project: Path,
    rel: str,
    cases: list[tuple[str, str]],
    *,
    version: str,
    phase: str,
    report_id: str,
    target_refs: list[str] | None = None,
    target_tests: dict[str, list[str]] | None = None,
) -> dict:
    body = []
    for name, status in cases:
        if status == "FAILED":
            body.append(f'<testcase classname="suite" name="{name}"><failure message="boom"/></testcase>')
        elif status == "SKIPPED":
            body.append(f'<testcase classname="suite" name="{name}"><skipped/></testcase>')
        else:
            body.append(f'<testcase classname="suite" name="{name}"/>')
    xml = f'<?xml version="1.0" encoding="utf-8"?><testsuite name="suite">{"".join(body)}</testsuite>\n'
    out = project / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(xml, encoding="utf-8")
    entry: dict = {
        "report_id": report_id,
        "path": rel,
        "format": "junit-xml",
        "digest": _digest(out),
        "product_version": version,
        "contract_revision": "v1",
        "entrypoint": "pytest",
        "phase": phase,
    }
    if target_refs is not None:
        entry["target_refs"] = target_refs
    if target_tests is not None:
        entry["target_tests"] = target_tests
    return entry


def test_bugfix_regression_proof_is_bound_per_task_and_finding(tmp_path: Path) -> None:
    """PR #85 r5030427190: one BUGFIX's regression pair must never satisfy another BUGFIX."""
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    tasks_rel = "bugs/BUG-MULTI/tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {"task_id": "T001", "task_type": "BUGFIX", "description": "Fix login crash", "refs": ["F-001", "FR-001"], "done_when": "login fixed", "status": "COMPLETED"},
            {"task_id": "T002", "task_type": "BUGFIX", "description": "Fix billing rounding", "refs": ["F-002", "FR-001"], "done_when": "billing fixed", "status": "COMPLETED"},
        ],
        kind="bug",
    )

    # Negative 1: Unbound before/after JUnit pair fails BOTH tasks.
    b_login_unbound = _write_multi_case_junit(
        proj, "reports/b_login_unbound.xml", [("test_login", "FAILED")],
        version="1.0.0", phase="BEFORE_FIX", report_id="B-LOGIN-U",
    )
    a_login_unbound = _write_multi_case_junit(
        proj, "reports/a_login_unbound.xml", [("test_login", "PASSED")],
        version="1.0.1", phase="AFTER_FIX", report_id="A-LOGIN-U",
    )
    r_unbound = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001", "T002"], completed_tasks=["T001", "T002"],
        product_version="1.0.1", contract_revision="v1", test_reports=[b_login_unbound, a_login_unbound],
    )
    assert r_unbound["valid"] is False
    assert {v["path"] for v in r_unbound["violations"] if v["code"] == "INVALID_BEFORE_AFTER_EVIDENCE"} == {
        "completed_tasks.T001", "completed_tasks.T002",
    }

    # Negative 2: Bound to F-001 only -> T001 passes alone, [T001, T002] fails strictly on T002.
    b_login = _write_multi_case_junit(
        proj, "reports/b_login.xml", [("test_login", "FAILED")],
        version="1.0.0", phase="BEFORE_FIX", report_id="B-LOGIN",
        target_tests={"F-001": ["suite::test_login"]},
    )
    a_login = _write_multi_case_junit(
        proj, "reports/a_login.xml", [("test_login", "PASSED")],
        version="1.0.1", phase="AFTER_FIX", report_id="A-LOGIN",
        target_tests={"F-001": ["suite::test_login"]},
    )
    assert contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        product_version="1.0.1", contract_revision="v1", test_reports=[b_login, a_login],
    )["valid"] is True
    r_partial = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001", "T002"], completed_tasks=["T001", "T002"],
        product_version="1.0.1", contract_revision="v1", test_reports=[b_login, a_login],
    )
    assert r_partial["valid"] is False
    assert [v["path"] for v in r_partial["violations"] if v["code"] == "INVALID_BEFORE_AFTER_EVIDENCE"] == [
        "completed_tasks.T002",
    ]

    # Negative 3: Combined before report where billing did NOT fail before -> T002 fails.
    b_only_login_fail = _write_multi_case_junit(
        proj, "reports/b_combo_bad.xml", [("test_login", "FAILED"), ("test_billing", "PASSED")],
        version="1.0.0", phase="BEFORE_FIX", report_id="B-COMBO-BAD",
    )
    a_combo = _write_multi_case_junit(
        proj, "reports/a_combo.xml", [("test_login", "PASSED"), ("test_billing", "PASSED")],
        version="1.0.1", phase="AFTER_FIX", report_id="A-COMBO",
        target_tests={"F-001": ["suite::test_login"], "F-002": ["suite::test_billing"]},
    )
    r_no_before_fail = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001", "T002"], completed_tasks=["T001", "T002"],
        product_version="1.0.1", contract_revision="v1", test_reports=[b_only_login_fail, a_combo],
    )
    assert r_no_before_fail["valid"] is False
    assert [v["path"] for v in r_no_before_fail["violations"] if v["code"] == "INVALID_BEFORE_AFTER_EVIDENCE"] == [
        "completed_tasks.T002",
    ]

    # Negative 4: REGRESSION_CHECK EVD-### for F-001 + shared FR-001 does NOT satisfy T002 (F-002 + FR-001).
    ba_ok = {
        "before_status": "FAILED",
        "after_status": "PASSED",
        "before_product_version": "1.0.0",
        "after_product_version": "1.0.1",
        "comparable_conditions": True,
    }
    ev_f001 = _write_typed_ev(
        proj, "ev/f001.json", eid="EVD-510", evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "FR-001"], version="1.0.1", before_after=ba_ok,
    )
    r_shared_fr = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001", "T002"], completed_tasks=["T001", "T002"],
        product_version="1.0.1", evidence_records=[ev_f001],
    )
    assert r_shared_fr["valid"] is False
    assert [v["path"] for v in r_shared_fr["violations"] if v["code"] == "INVALID_BEFORE_AFTER_EVIDENCE"] == [
        "completed_tasks.T002",
    ]

    # Positive 1: Combined before/after reports with target_tests mapping both findings pass.
    b_combo_ok = _write_multi_case_junit(
        proj, "reports/b_combo_ok.xml", [("test_login", "FAILED"), ("test_billing", "FAILED")],
        version="1.0.0", phase="BEFORE_FIX", report_id="B-COMBO-OK",
    )
    assert contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001", "T002"], completed_tasks=["T001", "T002"],
        product_version="1.0.1", contract_revision="v1", test_reports=[b_combo_ok, a_combo],
    )["valid"] is True

    # Positive 2: Dedicated per-finding report pairs with matching target_refs pass.
    b_f1 = _write_multi_case_junit(
        proj, "reports/b_f1.xml", [("test_login", "FAILED")],
        version="1.0.0", phase="BEFORE_FIX", report_id="B-F1", target_refs=["F-001"],
    )
    a_f1 = _write_multi_case_junit(
        proj, "reports/a_f1.xml", [("test_login", "PASSED")],
        version="1.0.1", phase="AFTER_FIX", report_id="A-F1", target_refs=["F-001"],
    )
    b_f2 = _write_multi_case_junit(
        proj, "reports/b_f2.xml", [("test_billing", "FAILED")],
        version="1.0.0", phase="BEFORE_FIX", report_id="B-F2", target_refs=["F-002"],
    )
    a_f2 = _write_multi_case_junit(
        proj, "reports/a_f2.xml", [("test_billing", "PASSED")],
        version="1.0.1", phase="AFTER_FIX", report_id="A-F2", target_refs=["F-002"],
    )
    assert contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001", "T002"], completed_tasks=["T001", "T002"],
        product_version="1.0.1", contract_revision="v1", test_reports=[b_f1, a_f1, b_f2, a_f2],
    )["valid"] is True


def test_demo_evidence_requires_existing_regular_artifact_files(tmp_path: Path) -> None:
    """PR #85 r5030427216: missing, escaping, or deleted demo artifacts must fail all three validators."""
    sys.path.insert(0, str(SCRIPTS))
    import contract_check

    proj = _init_project(tmp_path)
    exp_dir = "tests/explore/EXP-001-speech"
    tasks_rel = f"{exp_dir}/tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [{"task_id": "T001", "task_type": "DEMO", "description": "Runnable speech demo", "refs": ["EXP-001"], "done_when": "demo runs", "status": "COMPLETED"}],
        kind="explore",
    )
    (proj / "specs/001-orig/feat.md").parent.mkdir(parents=True, exist_ok=True)
    (proj / "specs/001-orig/feat.md").write_text("outside\n", encoding="utf-8")

    missing_rel = f"{exp_dir}/EVD-601.json"
    ev_missing = _write_typed_ev(
        proj, missing_rel, eid="EVD-601", evidence_kind="EXPERIMENT_RUN",
        target_refs=["T001", "EXP-001"], object_kind="experiment", object_id="EXP-001",
        method_kind="demo_execution", demo_runnable=True,
        artifacts=[f"{exp_dir}/does-not-exist.py"],
        test_asset={"test_id": "EXP-001", "asset_path": f"{exp_dir}/does-not-exist.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []},
    )
    assert "DEMO_NOT_RUNNABLE" in {
        v["code"] for v in contract_check.check_evidence(proj, ev_missing, require_runnable_demo=True, verify_files=True)["violations"]
    }
    comp_missing = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        work_kind="EXPERIMENT", explore_dir=exp_dir, product_version="1.0.1", evidence_records=[ev_missing],
    )
    assert comp_missing["valid"] is False and "DEMO_NOT_RUNNABLE" in {v["code"] for v in comp_missing["violations"]}
    exit_missing = contract_check.check_experiment_exit(
        proj, inputs={"explore_dir": exp_dir, "tasks_path": tasks_rel, "written_paths": [missing_rel], "evidence_paths": [missing_rel]},
    )
    assert exit_missing["valid"] is False and "DEMO_NOT_RUNNABLE" in {v["code"] for v in exit_missing["violations"]}

    # Path traversal and out-of-explore_dir artifacts are rejected.
    for idx, bad_art in enumerate(("../escape.py", "specs/001-orig/feat.md"), start=2):
        ev_rel = f"{exp_dir}/EVD-60{idx}.json"
        ev_bad = _write_typed_ev(
            proj, ev_rel, eid=f"EVD-60{idx}", evidence_kind="EXPERIMENT_RUN",
            target_refs=["T001", "EXP-001"], object_kind="experiment", object_id="EXP-001",
            method_kind="demo_execution", demo_runnable=True,
            artifacts=[bad_art],
            test_asset={"test_id": "EXP-001", "asset_path": f"{exp_dir}/probe.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []},
        )
        assert "DEMO_NOT_RUNNABLE" in {
            v["code"] for v in contract_check.check_tasks(
                proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
                work_kind="EXPERIMENT", explore_dir=exp_dir, product_version="1.0.1", evidence_records=[ev_bad],
            )["violations"]
        }
        assert "DEMO_NOT_RUNNABLE" in {
            v["code"] for v in contract_check.check_experiment_exit(
                proj, inputs={"explore_dir": exp_dir, "tasks_path": tasks_rel, "written_paths": [ev_rel], "evidence_paths": [ev_rel]},
            )["violations"]
        }

    # Creating the real demo file makes all three checks pass; deleting it fails all three again.
    demo_file = proj / exp_dir / "probe.py"
    demo_file.write_text("print('demo')\n", encoding="utf-8")
    ok_rel = f"{exp_dir}/EVD-604.json"
    ev_ok = _write_typed_ev(
        proj, ok_rel, eid="EVD-604", evidence_kind="EXPERIMENT_RUN",
        target_refs=["T001", "EXP-001"], object_kind="experiment", object_id="EXP-001",
        method_kind="demo_execution", demo_runnable=True,
        artifacts=[f"{exp_dir}/probe.py"],
        test_asset={"test_id": "EXP-001", "asset_path": f"{exp_dir}/probe.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []},
    )
    assert contract_check.check_evidence(proj, ev_ok, require_runnable_demo=True, verify_files=True)["valid"] is True
    assert contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        work_kind="EXPERIMENT", explore_dir=exp_dir, product_version="1.0.1", evidence_records=[ev_ok],
    )["valid"] is True
    assert contract_check.check_experiment_exit(
        proj, inputs={"explore_dir": exp_dir, "tasks_path": tasks_rel, "written_paths": [f"{exp_dir}/probe.py", ok_rel], "evidence_paths": [ok_rel]},
    )["valid"] is True

    demo_file.unlink()
    assert "DEMO_NOT_RUNNABLE" in {
        v["code"] for v in contract_check.check_evidence(proj, ev_ok, require_runnable_demo=True, verify_files=True)["violations"]
    }
    assert "DEMO_NOT_RUNNABLE" in {
        v["code"] for v in contract_check.check_tasks(
            proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
            work_kind="EXPERIMENT", explore_dir=exp_dir, product_version="1.0.1", evidence_records=[ev_ok],
        )["violations"]
    }
    assert "DEMO_NOT_RUNNABLE" in {
        v["code"] for v in contract_check.check_experiment_exit(
            proj, inputs={"explore_dir": exp_dir, "tasks_path": tasks_rel, "written_paths": [ok_rel], "evidence_paths": [ok_rel]},
        )["violations"]
    }


def test_setup_tasks_bug_external_authorization_and_paired_before_fix_evidence(tmp_path: Path) -> None:
    from sdd_workflow.workflows.step.validate import _load_contract_check

    contract_check = _load_contract_check()

    proj = _init_project(tmp_path)
    src_file = proj / "src" / "limiter.py"
    src_file.parent.mkdir(parents=True)
    src_file.write_text("def allow(u, l): return u <= l\n", encoding="utf-8")
    before_digest = _digest(src_file)

    bug_rel = "bugs/BUG-001/bug-package.json"
    (proj / bug_rel).parent.mkdir(parents=True)
    (proj / bug_rel).write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "artifact": "bug-package",
                "package_id": "BUG-001",
                "title": "Off by one",
                "revision": "v1",
                "lifecycle_state": "DRAFT",
                "product_version": "1.0.0",
                "contract": None,
                "summary": "Reproduced off-by-one",
                "scope": {"included": ["F-001"], "excluded": []},
                "findings": [{"finding_id": "F-001", "finding_nature": "DEFECT", "disposition": "FIX", "summary": "Extra call"}],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    dec_rel = "decisions/DEC-090.json"
    _write_fix_auth(proj, dec_rel, included=["ALL"], excluded=[], bound_rel=bug_rel)

    before_feat = (proj / ".sdd" / "feature.json").read_bytes()
    setup_res = _run(SETUP_TASKS, "--json", "--bug-package", bug_rel, "--authorization", dec_rel, cwd=proj)
    assert setup_res.returncode == 0, setup_res.stderr
    setup_payload = json.loads(setup_res.stdout)
    assert setup_payload["FINDINGS"] == ["F-001"]
    assert Path(setup_payload["AUTHORIZATION"]) == proj / dec_rel
    assert (proj / ".sdd" / "feature.json").read_bytes() == before_feat

    def _write_lim_ev(rel: str, *, eid: str, version: str, status: str, digest: str, before_after: dict | None = None) -> None:
        ev = _write_typed_ev(
            proj, rel, eid=eid, evidence_kind="REGRESSION_CHECK",
            target_refs=["F-001", "src/limiter.py"], object_kind="finding", object_id="F-001",
            version=version, status=status, before_after=before_after,
        )
        ev["version_binding"]["source_digests"] = {"src/limiter.py": digest}
        (proj / rel).write_text(json.dumps(ev, indent=2) + "\n", encoding="utf-8")

    # Write BEFORE_FIX failing evidence bound to pre-fix src/limiter.py, then apply fix.
    before_ev_rel = "evidence/implement/EVD-001.json"
    _write_lim_ev(before_ev_rel, eid="EVD-001", version="1.0.0-baseline", status="FAILED", digest=before_digest)
    src_file.write_text("def allow(u, l): return u < l\n", encoding="utf-8")
    after_digest = _digest(src_file)
    after_ev_rel = "evidence/implement/EVD-002.json"
    _write_lim_ev(
        after_ev_rel, eid="EVD-002", version="1.0.0", status="PASSED", digest=after_digest,
        before_after={
            "before_status": "FAILED",
            "after_status": "PASSED",
            "before_product_version": "1.0.0-baseline",
            "after_product_version": "1.0.0",
            "before_evidence_ref": before_ev_rel,
            "after_evidence_ref": after_ev_rel,
            "finding_refs": ["F-001"],
            "comparable_conditions": True,
        },
    )
    tasks_rel = "bugs/BUG-001/tasks.json"
    _write_tasks_json(
        proj,
        tasks_rel,
        [
            {
                "task_id": "T001",
                "task_type": "BUGFIX",
                "phase_id": "P1",
                "description": "Fix boundary",
                "refs": ["F-001", "src/limiter.py"],
                "depends": [],
                "done_when": "Tests pass",
                "status": "COMPLETED",
                "verified_evidence_refs": [before_ev_rel, after_ev_rel],
            }
        ],
        kind="bug",
    )

    # Paired BEFORE_FIX FAILED record + AFTER_FIX PASSED record passes completion check (including BUGFIX work_kind alias).
    comp_ok = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        work_kind="BUGFIX", product_version="1.0.0", evidence_records=[before_ev_rel, after_ev_rel],
    )
    assert comp_ok["valid"] is True, comp_ok["violations"]

    # compute_task_assignment normalizes BUG/BUGFIX aliases to canonical BUG_FIX (and rejects unknown kinds).
    for alias in ("BUGFIX", "BUG"):
        assign_norm = contract_check.compute_task_assignment(proj, tasks_path=tasks_rel, work_kind=alias)
        assert assign_norm["work_kind"] == "BUG_FIX"
        assert assign_norm["outcome"] == "ALREADY_SATISFIED"
    assign_bad = contract_check.compute_task_assignment(proj, tasks_path=tasks_rel, work_kind="NONSENSE")
    assert assign_bad["valid"] is False
    assert "UNKNOWN_WORK_KIND" in {v["code"] for v in assign_bad["violations"]}

    # Controlled tasks update rejects raw field names and hints allowed patch operations.
    from sdd_workflow.core.data_contracts import update_artifact
    c_dst = proj / ".sdd" / "contracts"
    c_dst.mkdir(parents=True, exist_ok=True)
    for schema in (REPO_ROOT / "contracts").glob("*.json"):
        (c_dst / schema.name).write_bytes(schema.read_bytes())
    bad_patch = update_artifact(
        proj, artifact_kind="tasks", rel_path=tasks_rel, actor="sdd.tasks", role="sdd-planner", mode="PLAN",
        expected_revision=1, patch={"verification_coverage": []},
    )
    assert bad_patch["valid"] is False
    assert any("set_verification_coverage" in v["message"] for v in bad_patch["violations"]), bad_patch["violations"]

    # Unpaired FAILED record still fails closed with CONFLICTING_VERIFICATION_RESULTS.
    stray_rel = "evidence/implement/EVD-099.json"
    _write_lim_ev(stray_rel, eid="EVD-099", version="1.0.0", status="FAILED", digest=after_digest)
    comp_bad = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        work_kind="BUG_FIX", product_version="1.0.0", evidence_records=[stray_rel, after_ev_rel],
    )
    assert comp_bad["valid"] is False
    assert "CONFLICTING_VERIFICATION_RESULTS" in {v["code"] for v in comp_bad["violations"]}

    # Referenced FAILED record with mismatched version or finding is NOT exempted in check_tasks or bug exit.
    wrong_ver_rel = "evidence/implement/EVD-096.json"
    _write_lim_ev(wrong_ver_rel, eid="EVD-096", version="1.0.0", status="FAILED", digest=after_digest)
    wrong_f_rel = "evidence/implement/EVD-097.json"
    ev_wf = _write_typed_ev(
        proj, wrong_f_rel, eid="EVD-097", evidence_kind="REGRESSION_CHECK",
        target_refs=["F-002", "src/limiter.py"], object_kind="finding", object_id="F-002",
        version="1.0.0-baseline", status="FAILED",
    )
    ev_wf["version_binding"]["source_digests"] = {"src/limiter.py": after_digest}
    (proj / wrong_f_rel).write_text(json.dumps(ev_wf, indent=2) + "\n", encoding="utf-8")
    wrong_f_cur_rel = "evidence/implement/EVD-093.json"
    ev_wfc = _write_typed_ev(
        proj, wrong_f_cur_rel, eid="EVD-093", evidence_kind="REGRESSION_CHECK",
        target_refs=["F-002", "src/limiter.py"], object_kind="finding", object_id="F-002",
        version="1.0.0", status="FAILED",
    )
    ev_wfc["version_binding"]["source_digests"] = {"src/limiter.py": after_digest}
    (proj / wrong_f_cur_rel).write_text(json.dumps(ev_wfc, indent=2) + "\n", encoding="utf-8")
    for bad_before_rel, expected_code in (
        (wrong_ver_rel, "CONFLICTING_VERIFICATION_RESULTS"),
        (wrong_f_rel, "VERSION_MISMATCH"),
        (wrong_f_cur_rel, "CONFLICTING_VERIFICATION_RESULTS"),
    ):
        bad_after_rel = "evidence/implement/EVD-095.json"
        _write_lim_ev(
            bad_after_rel, eid="EVD-095", version="1.0.0", status="PASSED", digest=after_digest,
            before_after={
                "before_status": "FAILED",
                "after_status": "PASSED",
                "before_product_version": "1.0.0-baseline",
                "after_product_version": "1.0.0",
                "before_evidence_ref": bad_before_rel,
                "after_evidence_ref": bad_after_rel,
                "finding_refs": ["F-001"],
                "comparable_conditions": True,
            },
        )
        comp_mismatch = contract_check.check_tasks(
            proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
            work_kind="BUG_FIX", product_version="1.0.0", evidence_records=[bad_before_rel, bad_after_rel],
        )
        assert comp_mismatch["valid"] is False
        assert expected_code in {v["code"] for v in comp_mismatch["violations"]}
        exit_mismatch = contract_check.check_accept_repair_exit(
            proj,
            inputs={
                "authorization": dec_rel,
                "deliverable": {"product_version": "1.0.0", "evidence_records": [bad_before_rel, bad_after_rel]},
                "converge": {"outcome": "CONVERGED", "product_version": "1.0.0", "evidence_records": [bad_after_rel]},
            },
        )
        assert any(e["evidence_id"] == Path(bad_before_rel).stem for e in exit_mismatch["state_payload"]["evidence_records"])
        if bad_before_rel == wrong_ver_rel:
            assert exit_mismatch["valid"] is False
            assert "CONFLICTING_VERIFICATION_RESULTS" in {v["code"] for v in exit_mismatch["violations"]}

    # An after-record bound to a different after_product_version cannot exempt a current-build failure.
    fake_future_rel = "evidence/implement/EVD-094.json"
    _write_lim_ev(
        fake_future_rel, eid="EVD-094", version="1.0.1", status="PASSED", digest=after_digest,
        before_after={
            "before_status": "FAILED",
            "after_status": "PASSED",
            "before_product_version": "1.0.0",
            "after_product_version": "1.0.1",
            "before_evidence_ref": wrong_ver_rel,
            "after_evidence_ref": fake_future_rel,
            "finding_refs": ["F-001"],
            "comparable_conditions": True,
        },
    )
    exit_fake = contract_check.check_accept_repair_exit(
        proj,
        inputs={
            "authorization": dec_rel,
            "deliverable": {"product_version": "1.0.0", "evidence_records": [wrong_ver_rel, after_ev_rel, fake_future_rel]},
            "converge": {"outcome": "CONVERGED", "product_version": "1.0.0", "evidence_records": [after_ev_rel]},
        },
    )
    assert exit_fake["valid"] is False
    assert any(e["evidence_id"] == "EVD-096" for e in exit_fake["state_payload"]["evidence_records"])
    assert "CONFLICTING_VERIFICATION_RESULTS" in {v["code"] for v in exit_fake["violations"]}

    # Malformed subject / finding_refs / evidence_id return structured INVALID_EVIDENCE_SCHEMA without crashing.
    mal_after_rel = "evidence/implement/EVD-092.json"
    mal_after = json.loads((proj / after_ev_rel).read_text(encoding="utf-8"))
    mal_after["evidence_id"] = "EVD-092"
    mal_after["subject"] = "F-001"
    mal_after["actual_result"]["before_after"].pop("finding_refs", None)
    (proj / mal_after_rel).write_text(json.dumps(mal_after, indent=2) + "\n", encoding="utf-8")
    mal_before_rel = "evidence/implement/EVD-091.json"
    mal_before = json.loads((proj / before_ev_rel).read_text(encoding="utf-8"))
    mal_before["evidence_id"] = ["EVD-091"]
    mal_before["subject"] = "F-001"
    (proj / mal_before_rel).write_text(json.dumps(mal_before, indent=2) + "\n", encoding="utf-8")
    comp_mal_after = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        work_kind="BUG_FIX", product_version="1.0.0", evidence_records=[before_ev_rel, mal_after_rel],
    )
    assert comp_mal_after["valid"] is False
    assert "INVALID_EVIDENCE_SCHEMA" in {v["code"] for v in comp_mal_after["violations"]}
    comp_mal_before = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        work_kind="BUG_FIX", product_version="1.0.0", evidence_records=[mal_before_rel, after_ev_rel],
    )
    assert comp_mal_before["valid"] is False
    assert "INVALID_EVIDENCE_SCHEMA" in {v["code"] for v in comp_mal_before["violations"]}
    exit_mal = contract_check.check_accept_repair_exit(
        proj,
        inputs={
            "authorization": dec_rel,
            "deliverable": {"product_version": "1.0.0", "evidence_records": [mal_before_rel, mal_after_rel]},
            "converge": {"outcome": "CONVERGED", "product_version": "1.0.0", "evidence_records": [mal_after_rel]},
        },
    )
    assert exit_mal["valid"] is False
    assert "INVALID_EVIDENCE_SCHEMA" in {v["code"] for v in exit_mal["violations"]}

    # Referenced historical before-fix record with matching target_refs/version but invalid schema (list evidence_id, method=null) is NOT dropped before check_state.
    bad_hist_rel = "evidence/implement/EVD-090.json"
    bad_hist = json.loads((proj / before_ev_rel).read_text(encoding="utf-8"))
    bad_hist["evidence_id"] = ["EVD-090"]
    bad_hist["method"] = None
    (proj / bad_hist_rel).write_text(json.dumps(bad_hist, indent=2) + "\n", encoding="utf-8")
    after_for_bad_hist_rel = "evidence/implement/EVD-089.json"
    _write_lim_ev(
        after_for_bad_hist_rel, eid="EVD-089", version="1.0.0", status="PASSED", digest=after_digest,
        before_after={
            "before_status": "FAILED",
            "after_status": "PASSED",
            "before_product_version": "1.0.0-baseline",
            "after_product_version": "1.0.0",
            "before_evidence_ref": bad_hist_rel,
            "after_evidence_ref": after_for_bad_hist_rel,
            "finding_refs": ["F-001"],
            "comparable_conditions": True,
        },
    )
    exit_bad_hist = contract_check.check_accept_repair_exit(
        proj,
        inputs={
            "authorization": dec_rel,
            "deliverable": {"product_version": "1.0.0", "evidence_records": [bad_hist_rel, after_for_bad_hist_rel]},
            "converge": {"outcome": "CONVERGED", "product_version": "1.0.0", "evidence_records": [after_for_bad_hist_rel]},
        },
    )
    assert exit_bad_hist["valid"] is False
    assert "INVALID_EVIDENCE_SCHEMA" in {v["code"] for v in exit_bad_hist["violations"]}

    # Conflicting records sharing the same evidence_id are rejected regardless of order.
    pass_rec = json.loads((proj / after_ev_rel).read_text(encoding="utf-8"))
    fail_same_id = json.loads((proj / after_ev_rel).read_text(encoding="utf-8"))
    fail_same_id["execution_status"] = "FAILED"
    for pair in ([pass_rec, fail_same_id], [fail_same_id, pass_rec]):
        exit_dup = contract_check.check_accept_repair_exit(
            proj,
            inputs={
                "authorization": dec_rel,
                "deliverable": {"product_version": "1.0.0", "evidence_records": pair},
                "converge": {"outcome": "CONVERGED", "product_version": "1.0.0", "evidence_records": pair},
            },
        )
        assert exit_dup["valid"] is False
        assert "CONFLICTING_VERIFICATION_RESULTS" in {v["code"] for v in exit_dup["violations"]}

    # Stale AFTER_FIX source_digests still fails closed with STALE_EVIDENCE.
    stale_after_rel = "evidence/implement/EVD-098.json"
    _write_lim_ev(
        stale_after_rel, eid="EVD-098", version="1.0.0", status="PASSED", digest=before_digest,
        before_after={
            "before_status": "FAILED",
            "after_status": "PASSED",
            "before_product_version": "1.0.0-baseline",
            "after_product_version": "1.0.0",
            "before_evidence_ref": before_ev_rel,
            "after_evidence_ref": stale_after_rel,
            "finding_refs": ["F-001"],
            "comparable_conditions": True,
        },
    )
    comp_stale = contract_check.check_tasks(
        proj, tasks_rel, mode="completion", assigned_tasks=["T001"], completed_tasks=["T001"],
        work_kind="BUG_FIX", product_version="1.0.0", evidence_records=[before_ev_rel, stale_after_rel],
    )
    assert comp_stale["valid"] is False
    assert "STALE_EVIDENCE" in {v["code"] for v in comp_stale["violations"]}

    # Engine-native bug exit merges QA evidence + implementer before/after proof without tripping on paired BEFORE_FIX.
    qa_ev_rel = "evidence/qa/EVD-003.json"
    _write_lim_ev(qa_ev_rel, eid="EVD-003", version="1.0.0", status="PASSED", digest=after_digest)
    bug_exit = contract_check.check_accept_repair_exit(
        proj,
        inputs={
            "authorization": dec_rel,
            "deliverable": {"product_version": "1.0.0", "evidence_records": [before_ev_rel, after_ev_rel]},
            "converge": {"outcome": "CONVERGED", "product_version": "1.0.0", "evidence_records": [qa_ev_rel]},
        },
    )
    assert bug_exit["valid"] is True, bug_exit["violations"]
    assert {e["evidence_id"] for e in bug_exit["state_payload"]["evidence_records"]} == {"EVD-002", "EVD-003"}
