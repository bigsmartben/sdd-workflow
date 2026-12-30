"""Workflow-level Issue #93 P1 red-first regressions via UnifiedDriver."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sdd_workflow.core.install import core_install
from tests.governance import ratify
from tests.workflows._exit_fixtures import make_tasks_json, stage_deliver_exit
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver


@pytest.fixture
def project(tmp_path: Path) -> Path:
    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    return tmp_path


def _write_tasks(project: Path, tasks_doc: dict[str, Any], rel: str = "specs/001-wrong-char-retry/v1/tasks.json") -> str:
    if rel == "specs/001-wrong-char-retry/v1/tasks.json":
        from tests.workflows._exit_fixtures import plan_reference_conditions
        plan_reference_conditions(tasks_doc)
    p = project / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(tasks_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return rel


def _enter_stage05_tasks(driver: UnifiedDriver, project: Path, *, included: list[str] | None = None, excluded: list[str] | None = None) -> dict[str, Any]:
    fx = stage_deliver_exit(project)
    if included is not None or excluded is not None:
        auth_path = project / fx["authorization_path"]
        auth_doc = json.loads(auth_path.read_text(encoding="utf-8"))
        if included is not None:
            auth_doc["scope"]["included"] = list(included)
        if excluded is not None:
            auth_doc["scope"]["excluded"] = list(excluded)
        auth_path.write_text(json.dumps(auth_doc, indent=2) + "\n", encoding="utf-8")
        fx["auth"]["scope"] = auth_doc["scope"]
    nxt = driver.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "context_kind": "feature",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
            "authorization_path": fx["authorization_path"],
        },
    )
    assert nxt["type"] == "request"
    assert nxt["request"]["step_id"].split(":")[-1] == "tasks"
    return fx


def test_p1_1_workflow_incomplete_plan_and_version_mismatch_never_dispatch_implement(project: Path) -> None:
    # Case A: missing FR-002 and empty verification_coverage on matching v1
    driver_a = UnifiedDriver(project, goal="Deliver retry feature (incomplete)")
    _enter_stage05_tasks(driver_a, project)
    tasks_a = _write_tasks(
        project,
        make_tasks_json(
            [{"task_id": "T001", "task_type": "FEATURE", "description": "Only FR-001", "refs": ["FR-001"], "done_when": "ok"}],
            contract_revision="v1",
            verification_coverage=[],
        ),
        rel="specs/001-wrong-char-retry/v1/tasks-incomplete.json",
    )
    driver_a.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_a})
    driver_a.reply("qa-task-review", result={"outcome": "PASS"})
    assert "sdd-implementer" not in driver_a.dispatched_roles(), (
        "Incomplete plan (missing FR-002 / empty verification_coverage) must never reach sdd-implementer"
    )

    # Case B: full coverage plan targeting stale/mismatched contract_revision v99
    driver_b = UnifiedDriver(project, goal="Deliver retry feature (version mismatch)")
    _enter_stage05_tasks(driver_b, project)
    tasks_b = _write_tasks(
        project,
        make_tasks_json(
            [
                {"task_id": "T001", "task_type": "FEATURE", "description": "Retry entry", "refs": ["US1", "FR-001", "proto:retry-entry", "UAT-002"], "done_when": "ok"},
                {"task_id": "T002", "task_type": "FEATURE", "description": "Retry session", "refs": ["US1", "FR-002", "SC-001", "proto:retry-list", "proto:score-keep", "UAT-001"], "done_when": "ok"},
            ],
            contract_revision="v99",
            verification_coverage=[
                {"condition_id": "FR-001/U", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
                {"condition_id": "FR-002/U", "source_id": "FR-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "ok"},
                {"condition_id": "SC-001/I", "source_id": "SC-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T002", "depends": ["T001", "T002"], "done_when": "ok"},
                {"condition_id": "UAT-001/D", "source_id": "UAT-001", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T002", "depends": ["T001", "T002"], "done_when": "ok"},
                {"condition_id": "UAT-002/U", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
            ],
        ),
        rel="specs/001-wrong-char-retry/v1/tasks-v99.json",
    )
    driver_b.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_b})
    driver_b.reply("qa-task-review", result={"outcome": "PASS"})
    assert "sdd-implementer" not in driver_b.dispatched_roles(), (
        "v99 revision mismatch must never reach sdd-implementer even after QA PASS"
    )


def test_p1_3_workflow_partial_auth_composite_and_excluded_verification_blocked(project: Path) -> None:
    # Case A: composite task citing FR-001 and unauthorized FR-002
    driver_a = UnifiedDriver(project, goal="Deliver FR-001 only")
    _enter_stage05_tasks(driver_a, project, included=["FR-001"], excluded=[])
    tasks_a = _write_tasks(
        project,
        make_tasks_json(
            [{"task_id": "T001", "task_type": "FEATURE", "description": "Composite", "refs": ["FR-001", "FR-002"], "done_when": "ok"}],
            verification_coverage=[
                {
                    "condition_id": "FR-001/U",
                    "source_id": "FR-001",
                    "kind": "OBJECTIVE",
                    "layer": "UNIT",
                    "responsible_task": "T001",
                    "depends": [],
                    "done_when": "FR-001 passes",
                }
            ],
        ),
        rel="specs/001-wrong-char-retry/v1/tasks-a.json",
    )
    driver_a.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_a})
    driver_a.reply("qa-task-review", result={"outcome": "PASS"})
    assert "sdd-implementer" not in driver_a.dispatched_roles()

    # Case B: excluded FR-002 smuggled into verification_coverage
    driver_b = UnifiedDriver(project, goal="Deliver FR-001 excluding FR-002")
    _enter_stage05_tasks(driver_b, project, included=["FR-001"], excluded=["FR-002"])
    tasks_b = _write_tasks(
        project,
        make_tasks_json(
            [{"task_id": "T001", "task_type": "FEATURE", "description": "Only FR-001", "refs": ["FR-001"], "done_when": "ok"}],
            verification_coverage=[
                {
                    "condition_id": "FR-002/EXCL",
                    "source_id": "FR-002",
                    "kind": "OBJECTIVE",
                    "layer": "UNIT",
                    "responsible_task": "T001",
                    "depends": [],
                    "done_when": "Excluded FR-002 check",
                }
            ],
        ),
        rel="specs/001-wrong-char-retry/v1/tasks-b.json",
    )
    driver_b.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_b})
    driver_b.reply("qa-task-review", result={"outcome": "PASS"})
    assert "sdd-implementer" not in driver_b.dispatched_roles()


def test_p1_4_workflow_tasks_mutated_during_qa_review_invalidates_stale_pass(project: Path) -> None:
    driver = UnifiedDriver(project, goal="Deliver retry feature with mid-review drift")
    _enter_stage05_tasks(driver, project)
    rev1_tasks = make_tasks_json(
        [
            {"task_id": "T001", "task_type": "FEATURE", "description": "Retry entry", "refs": ["US1", "FR-001", "proto:retry-entry", "UAT-002"], "done_when": "ok"},
            {"task_id": "T002", "task_type": "FEATURE", "description": "Retry session", "refs": ["US1", "FR-002", "SC-001", "proto:retry-list", "proto:score-keep", "UAT-001"], "done_when": "ok"},
        ],
        revision=1,
        verification_coverage=[
            {"condition_id": "FR-001/U", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
            {"condition_id": "FR-002/U", "source_id": "FR-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "ok"},
            {"condition_id": "SC-001/I", "source_id": "SC-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T002", "depends": ["T001", "T002"], "done_when": "ok"},
            {"condition_id": "UAT-001/D", "source_id": "UAT-001", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T002", "depends": ["T001", "T002"], "done_when": "ok"},
            {"condition_id": "UAT-002/U", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
        ],
    )
    tasks_rel = _write_tasks(project, rev1_tasks)
    qa_req = driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel})
    assert qa_req["request"]["step_id"].split(":")[-1] == "qa-task-review"

    # Mutate tasks.json to revision 2 adding T003 BEFORE QA responds PASS to revision 1
    rev2_tasks = json.loads((project / tasks_rel).read_text(encoding="utf-8"))
    rev2_tasks["revision"] = 2
    rev2_tasks["tasks"].append(
        {
            "task_id": "T003",
            "task_type": "FEATURE",
            "story_id": "US1",
            "phase_id": "P1",
            "description": "Unreviewed extra task added mid-QA",
            "mode": None,
            "refs": ["FR-002"],
            "depends": ["T002"],
            "done_when": "unreviewed",
            "status": "PENDING",
            "verified_evidence_refs": [],
            "research_conclusion": None,
        }
    )
    _write_tasks(project, rev2_tasks, rel=tasks_rel)

    after_stale = driver.reply("qa-task-review", result={"outcome": "PASS"})
    assert "sdd-implementer" not in driver.dispatched_roles(), (
        "Stale PASS on revision 1 must NOT dispatch revision 2 including unreviewed T003"
    )
    assert after_stale["type"] == "request"
    assert after_stale["request"]["step_id"].split(":")[-1] == "qa-task-review"

    # After fresh QA PASS on revision 2, all reviewed tasks are dispatched
    impl_next = driver.reply("qa-task-review", result={"outcome": "PASS"})
    assert impl_next["type"] == "request"
    assert impl_next["request"]["role"] == "sdd-implementer"
    assert impl_next["request"]["assignment"] == ["T001", "T002", "T003"]


def test_p1_5_workflow_pending_research_cannot_be_unlocked_by_planner_feasible(project: Path) -> None:
    driver = UnifiedDriver(project, goal="Deliver research + dependent integration + independent demo")
    _enter_stage05_tasks(driver, project)
    tasks_rel = _write_tasks(
        project,
        make_tasks_json(
            [
                {"task_id": "T001", "task_type": "RESEARCH", "mode": "TECH", "description": "Pending probe", "refs": ["FR-001"], "depends": [], "done_when": "probe done", "status": "PENDING"},
                {"task_id": "T002", "task_type": "FEATURE", "description": "Product integration", "refs": ["FR-001", "FR-002", "SC-001", "proto:retry-entry", "proto:retry-list", "proto:score-keep", "UAT-001", "UAT-002"], "depends": ["T001"], "done_when": "integrated"},
                {"task_id": "T003", "task_type": "DEMO", "description": "Independent Demo", "refs": ["FR-001"], "depends": [], "done_when": "demo runs"},
            ],
            verification_coverage=[
                {"condition_id": "FR-001/U", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "ok"},
                {"condition_id": "FR-002/U", "source_id": "FR-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "ok"},
                {"condition_id": "SC-001/I", "source_id": "SC-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T002", "depends": ["T002"], "done_when": "ok"},
                {"condition_id": "UAT-001/D", "source_id": "UAT-001", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T002", "depends": ["T002"], "done_when": "ok"},
                {"condition_id": "UAT-002/U", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "ok"},
            ],
        ),
    )
    driver.reply(
        "tasks",
        result={
            "outcome": "TASKS_READY",
            "tasks_path": tasks_rel,
            "research_conclusions": {"T001": "FEASIBLE"},
        },
    )
    after = driver.reply("qa-task-review", result={"outcome": "PASS"})
    assert after["type"] == "request"
    assert after["request"]["role"] == "sdd-implementer"
    assert after["request"]["assignment"] == ["T001", "T003"]
    assert "T002" not in after["request"]["assignment"]


def test_p1_6_workflow_upstream_clarification_collect_answer_and_reenter(project: Path) -> None:
    driver = UnifiedDriver(project, goal="Offline refund clarification full loop")
    _enter_stage05_tasks(driver, project)
    question = "谁可执行退款？"
    scope_marker = "SCOPE-REFUND-42"
    nxt = driver.reply(
        "tasks",
        result={
            "outcome": "NEEDS_CLARIFICATION",
            "question": question,
            "affected_scope": [scope_marker],
            "decision_impact": "决定退款授权角色与权限校验规则",
            "known_facts": ["当前契约仅定义普通用户视图"],
            "defect_source": "SPEC",
        },
    )
    assert nxt["type"] == "gate"
    assert nxt["gate"]["step_id"].split(":")[-1] == "upstream-reentry-gate"
    assert question in nxt["gate"]["message"]
    assert scope_marker in nxt["gate"]["message"]
    clar_gate = driver.answer("return-to-upstream")
    assert clar_gate["type"] == "gate"
    assert clar_gate["gate"]["step_id"].split(":")[-1] == "collect-upstream-clarification"
    assert question in clar_gate["gate"]["message"]
    rev_req = driver.answer("仅财务管理员可执行退款")
    assert rev_req["type"] == "request"
    assert rev_req["request"]["step_id"].split(":")[-1] == "upstream-revise-spec"
    assert "仅财务管理员可执行退款" in rev_req["request"]["args"]
    assert question in rev_req["request"]["args"]


@pytest.mark.parametrize("source_step", ["tasks", "qa-task-review"])
def test_p1_6_workflow_preserves_specific_clarification_question_outside_stage05(
    project: Path, source_step: str
) -> None:
    driver = UnifiedDriver(project, goal="Offline refund clarification")
    _enter_stage05_tasks(driver, project)
    question = "谁可执行退款？"
    scope_marker = "SCOPE-REFUND-42"
    clar_payload = {
        "outcome": "NEEDS_CLARIFICATION",
        "question": question,
        "affected_scope": [scope_marker],
        "decision_impact": "决定退款授权角色与权限校验规则",
        "known_facts": ["当前契约仅定义普通用户视图"],
        "defect_source": "SPEC",
    }
    if source_step == "tasks":
        nxt = driver.reply("tasks", result=clar_payload)
    else:
        tasks_rel = _write_tasks(
            project,
            make_tasks_json(
                [{"task_id": "T001", "task_type": "FEATURE", "description": "Retry", "refs": ["FR-001"], "done_when": "ok"}],
            ),
        )
        driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel})
        nxt = driver.reply("qa-task-review", result=clar_payload)

    assert nxt["type"] == "gate"
    gate = nxt["gate"]
    assert gate["step_id"].split(":")[-1] == "upstream-reentry-gate"
    assert question in gate["message"]
    assert scope_marker in gate["message"]
    assert question in json.dumps(gate["binding"], ensure_ascii=False)
    assert scope_marker in json.dumps(gate["binding"], ensure_ascii=False)


def test_p1_7_workflow_qa_issues_found_with_high_finding_never_dispatches_implement(project: Path) -> None:
    driver = UnifiedDriver(project, goal="Deliver retry feature with QA severity contradiction")
    _enter_stage05_tasks(driver, project)
    tasks_rel = _write_tasks(
        project,
        make_tasks_json(
            [
                {"task_id": "T001", "task_type": "FEATURE", "description": "Retry entry", "refs": ["US1", "FR-001", "proto:retry-entry", "UAT-002"], "done_when": "ok"},
                {"task_id": "T002", "task_type": "FEATURE", "description": "Retry session", "refs": ["US1", "FR-002", "SC-001", "proto:retry-list", "proto:score-keep", "UAT-001"], "done_when": "ok"},
            ],
            verification_coverage=[
                {"condition_id": "FR-001/U", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
                {"condition_id": "FR-002/U", "source_id": "FR-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "ok"},
                {"condition_id": "SC-001/I", "source_id": "SC-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T002", "depends": ["T001", "T002"], "done_when": "ok"},
                {"condition_id": "UAT-001/D", "source_id": "UAT-001", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T002", "depends": ["T001", "T002"], "done_when": "ok"},
                {"condition_id": "UAT-002/U", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "ok"},
            ],
        ),
    )
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel})
    driver.reply(
        "qa-task-review",
        result={
            "outcome": "ISSUES_FOUND",
            "findings": [
                {
                    "severity": "HIGH",
                    "condition_id": "FR-002",
                    "source_refs": ["FR-002"],
                    "summary": "HIGH missing required coverage",
                    "owner": "sdd-planner",
                }
            ],
        },
    )
    assert "sdd-implementer" not in driver.dispatched_roles()
