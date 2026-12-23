"""Comprehensive acceptance, boundary, branch, recovery, and NFR tests for Issue #84."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from specify_cli.core.install import core_install
from specify_cli.core.manifest import CoreManifest
from specify_cli.core.roles import FORBIDDEN_ROLE_NAMES, REQUIRED_ROLES, load_role_registry
from specify_cli.workflows.base import RunStatus
from specify_cli.workflows.command_next import next_action
from specify_cli.workflows.engine import (
    CHECKPOINT_SCHEMA,
    RunState,
    WorkflowDefinition,
    WorkflowEngine,
    is_resumable_checkpoint,
)
from specify_cli.workflows.handoff import HandoffError, build_outcome
from tests.workflows._exit_fixtures import stage_accept_exit, stage_deliver_exit
from tests.workflows.test_unified_sdd_workflow import (
    UnifiedDriver,
    _write_task_evidence,
    _write_tasks_file,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
VALIDATOR_DIR = REPO_ROOT / "scripts" / "python"
CONTRACTS_DIR = REPO_ROOT / "contracts"

sys.path.insert(0, str(VALIDATOR_DIR))
_PREV_DONT_WRITE_BYTECODE = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    import contract_check  # noqa: E402
finally:
    sys.dont_write_bytecode = _PREV_DONT_WRITE_BYTECODE


def _violation_codes(res: dict) -> set[str]:
    return {item["code"] for item in res.get("violations", [])}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    core_install(tmp_path, source="issue84-pin")
    return tmp_path


# ---------------------------------------------------------------------------
# Section 9: Design Boundary Regressions
# ---------------------------------------------------------------------------


def test_fourteen_commands_uniquely_mapped_across_six_roles_and_zero_sdd_tasks() -> None:
    registry = load_role_registry(CONTRACTS_DIR)
    ownership = json.loads((CONTRACTS_DIR / "asset-ownership.json").read_text(encoding="utf-8"))

    assert tuple(registry.roles.keys()) == REQUIRED_ROLES
    assert len(registry.commands) == 14
    assert registry.commands["speckit.tasks"].role == "sdd-planner"

    seen: dict[str, str] = {}
    for role_id, role in registry.roles.items():
        assert role_id not in FORBIDDEN_ROLE_NAMES
        assert set(ownership["roles"][role_id]["commands"]) == set(role.commands)
        for cmd_id in role.commands:
            assert cmd_id not in seen, f"Duplicate Role mapping for {cmd_id}"
            seen[cmd_id] = role_id
            assert ownership["capabilities"][cmd_id]["role"] == role_id
    assert set(seen) == set(registry.commands)
    assert "sdd-tasks" not in registry.roles
    assert "sdd-tasks" not in ownership["roles"]
    assert "sdd-tasks" not in ownership["capabilities"]


def test_bugfix_only_assignment_loads_only_bugfix_guide(project: Path) -> None:
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-GUIDE/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix lockout off-by-one | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    assigned = contract_check.compute_task_assignment(
        project,
        tasks_path=tasks_rel,
        work_kind="BUG_FIX",
        authorized_refs=["F-001"],
    )
    assert assigned["valid"] and assigned["outcome"] == "TASKS_ASSIGNED"
    assert assigned["assigned_tasks"] == ["T001"]
    assert assigned["assigned_task_types"] == ["BUGFIX"]
    assert assigned["required_guides"] == [".sdd/commands/implement/guides/bugfix.md"]
    for other_guide in ("feature.md", "research.md", "demo.md", "refactor.md"):
        assert all(other_guide not in g for g in assigned["required_guides"])


@pytest.mark.parametrize(
    ("kwargs", "expect_valid", "expected_code"),
    [
        # Align corpus isolation
        (dict(actor="speckit.specify", role="sdd-analyst", path=".sdd/memory/domain.md", operation="read"), False, "ALIGN_CORPUS_ISOLATION_VIOLATION"),
        (dict(actor="speckit.cleanup", role="sdd-cleanup", mode="APPLY", path=".sdd/memory/domain.md", operation="delete", human_approved=True), False, "ALIGN_CORPUS_ISOLATION_VIOLATION"),
        (dict(actor="speckit.align", role="sdd-analyst", mode="ALIGN", path=".sdd/memory/domain.md", operation="write"), True, None),
        # Architect PROPOSE vs APPLY + human approval gate
        (dict(actor="speckit.architect", role="sdd-architect", mode="PROPOSE", path="blueprint.md", operation="write"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="speckit.architect", role="sdd-architect", mode="APPLY", path="blueprint.md", operation="write", human_approved=False), False, "MISSING_HUMAN_APPROVAL"),
        (dict(actor="speckit.architect", role="sdd-architect", mode="APPLY", path="blueprint.md", operation="write", human_approved=True), True, None),
        (dict(actor="speckit.constitution", role="sdd-architect", mode="PROPOSE", path=".sdd/memory/constitution.md", operation="write"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="speckit.constitution", role="sdd-architect", mode="APPLY", path=".sdd/memory/constitution.md", operation="write", human_approved=False), False, "MISSING_HUMAN_APPROVAL"),
        # Planner vs Implementer tasks.md field separation + non-empty assignment
        (dict(actor="speckit.tasks", role="sdd-planner", mode="PLAN", path="specs/001/tasks.md", operation="write", field="checkboxes"), False, "FIELD_OWNERSHIP_VIOLATION"),
        (dict(actor="speckit.implement", role="sdd-implement", mode="EXECUTE", path="specs/001/tasks.md", operation="write", field="task_graph"), False, "FIELD_OWNERSHIP_VIOLATION"),
        (dict(actor="speckit.implement", role="sdd-implement", mode="EXECUTE", path="src/app.py", operation="write", has_assignment=False), False, "EMPTY_TASK_ASSIGNMENT"),
        # Independent QA read-only & isolated evidence bounds
        (dict(actor="speckit.analyze", role="sdd-qa", mode="SPEC_REVIEW", path="specs/001/spec.md", operation="write"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="speckit.converge", role="sdd-qa", mode="AUDIT", path="specs/001/tasks.md", operation="write"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="speckit.converge", role="sdd-qa", mode="VERIFY", path="src/app.py", operation="write", asset_category="product_implementation"), False, "OWNERSHIP_VIOLATION"),
        (dict(actor="speckit.converge", role="sdd-qa", mode="VERIFY", path="tests/unit/test_x.py", operation="write", asset_category="test_assets", artifact_kind="formal_tests"), False, "OWNERSHIP_VIOLATION"),
        (dict(actor="speckit.checklist", role="sdd-qa", mode="DESIGN", path="specs/001/uat.md", operation="write"), False, "UAT_EXPECTATION_WRITE_VIOLATION"),
        # Cleanup PLAN vs unconfirmed APPLY
        (dict(actor="speckit.cleanup", role="sdd-cleanup", mode="PLAN", path="src/old.py", operation="delete"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="speckit.cleanup", role="sdd-cleanup", mode="APPLY", path="src/old.py", operation="delete", human_approved=False), False, "MISSING_HUMAN_APPROVAL"),
        # Role mismatch & retired actor
        (dict(actor="speckit.tasks", role="sdd-implement", mode="PLAN", path="specs/001/tasks.md", operation="write", field="task_graph"), False, "ROLE_MISMATCH"),
        (dict(actor="sdd-tasks", path="specs/001/tasks.md", operation="write", field="task_graph"), False, "UNKNOWN_ACTOR"),
    ],
)
def test_ownership_positive_and_negative_matrix_for_roles_commands_and_modes(
    kwargs: dict, expect_valid: bool, expected_code: str | None
) -> None:
    matrix = json.loads((CONTRACTS_DIR / "asset-ownership.json").read_text(encoding="utf-8"))
    res = contract_check.check_ownership(matrix, **kwargs)
    assert res["valid"] is expect_valid, res
    if expected_code:
        assert expected_code in _violation_codes(res), res


def test_handoff_rejects_wrong_role_mode_missing_evidence_and_routing_pollution(project: Path) -> None:
    driver = UnifiedDriver(project, "Check strict Role/Mode handoff enforcement")
    req = driver.next()["request"]
    ev_file = project / "ev.txt"
    ev_file.write_text("ok", encoding="utf-8")
    before_bytes = driver.state_path.read_bytes()

    # Wrong role
    with pytest.raises(HandoffError, match="role"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                req["request_id"],
                "completed",
                evidence=[ev_file.name],
                result={"outcome": "AUDIT"},
                invoked_role="sdd-qa",
                invoked_mode=req["mode"],
                role_evidence="native:sdd-qa:wrong",
            ),
        )
    assert driver.state_path.read_bytes() == before_bytes

    # Wrong mode
    with pytest.raises(HandoffError, match="mode"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                req["request_id"],
                "completed",
                evidence=[ev_file.name],
                result={"outcome": "AUDIT"},
                invoked_role=req["role"],
                invoked_mode="AUTHOR",
                role_evidence="native:sdd-analyst:wrong-mode",
            ),
        )
    assert driver.state_path.read_bytes() == before_bytes

    # Missing role_evidence
    with pytest.raises(HandoffError, match="role-evidence"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                req["request_id"],
                "completed",
                evidence=[ev_file.name],
                result={"outcome": "AUDIT"},
                invoked_role=req["role"],
                invoked_mode=req["mode"],
            ),
        )
    assert driver.state_path.read_bytes() == before_bytes

    # Routing pollution keys rejected at build_outcome
    for bad_key in ("next_role", "target_role", "next_skill", "next_command"):
        with pytest.raises(HandoffError, match="routing"):
            build_outcome(
                req["request_id"],
                "completed",
                evidence=[ev_file.name],
                result={"outcome": "AUDIT", bad_key: "sdd-implement"},
                invoked_role=req["role"],
                invoked_mode=req["mode"],
                role_evidence="native:sdd-analyst:1",
            )
    assert driver.state_path.read_bytes() == before_bytes


# ---------------------------------------------------------------------------
# Section 9 & 10: Workflow Branches, E2E-01..E2E-08, NFRs
# ---------------------------------------------------------------------------


def test_e2e_01_analyze_and_deliver_single_reply_approve_and_authorize_zero_in_loop_gates(project: Path) -> None:
    """E2E-01 + NFR-09 + NFR-14: Single approve-and-authorize drives Stages 01-07 with zero in-loop gates."""
    fx = stage_deliver_exit(project)
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-wrong-char-retry/v1/tasks.md",
        ["- [ ] T001 [FEATURE] Add favorites toggle | Refs: FR-001 | Depends: none | Done when: test passes"],
    )
    driver = UnifiedDriver(project, "Add favorites feature, analyze and implement it")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "context_kind": "feature"})
    driver.reply("specify", result={"outcome": "DRAFT_READY"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    gate = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-spec"
    assert "approve-and-authorize" in gate["gate"]["options"]
    driver.answer("approve-and-authorize")

    # Single reply binds REVIEW_APPROVAL + DELIVERY_AUTHORIZATION -> enters Stage 05 directly with ZERO authorize-delivery gate!
    next_after_review = driver.reply(
        "finalize-review",
        result={
            "outcome": "CONTRACT_APPROVED",
            "human_decision_state": "APPROVED",
            "delivery_authorized": True,
            "governance_approved": False,
            "requires_engineering": True,
            "scope": fx["auth"]["scope"],
        },
    )
    assert next_after_review["type"] == "request"
    assert next_after_review["request"]["step_id"].endswith("inventory-gaps")
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})

    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [FEATURE] Add favorites toggle | Refs: FR-001 | Depends: none | Done when: test passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-901.json",
        evidence_id="EVD-901",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "evidence_records": [ev_rel],
        },
    )
    driver.reply("verify-deliverable", result=fx["deliverable"])
    driver.reply("converge", result=fx["converge"])
    done = driver.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    assert done["type"] == "done" and done["status"] == "completed"

    # Exactly ONE human gate fired across the entire analyze+deliver lifecycle (review-spec)
    state_json = json.loads(driver.state_path.read_text(encoding="utf-8"))
    gates_fired = [
        sid for sid, rec in state_json["step_results"].items()
        if isinstance(rec, dict) and isinstance(rec.get("output"), dict) and "choice" in rec["output"]
    ]
    assert gates_fired == ["review-spec"]


def test_e2e_05_readonly_audit_with_deviations_and_unauthorized_fix_stops_outside_engineering(project: Path) -> None:
    """E2E-05: Read-only AUDIT with deviations finishes with zero writes/auth; audit-with-fix stops outside engineering."""
    ro = UnifiedDriver(project, "Check implementation against spec only, do not modify")
    ro.reply("classify-goal", result={"outcome": "AUDIT", "audit_fix_requested": False})
    done = ro.reply("audit-readonly", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "drift-1"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert ro.dispatched_roles() == ["sdd-analyst", "sdd-qa"]

    # Audit with explicit fix request but no prior authorization stops at outside authorize-delivery gate
    fix_req = UnifiedDriver(project, "Audit and fix any deviations")
    fix_req.reply("classify-goal", result={"outcome": "AUDIT", "audit_fix_requested": True})
    auth_gate = fix_req.reply("audit-readonly", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "drift-1"})
    assert auth_gate["type"] == "gate" and auth_gate["gate"]["step_id"] == "authorize-delivery"
    aborted = fix_req.answer("reject")
    assert aborted["status"] == "aborted"
    assert "sdd-planner" not in fix_req.dispatched_roles()
    assert "sdd-implement" not in fix_req.dispatched_roles()


def test_e2e_06_qa_planning_gap_remediation_autonomous_and_scope_expansion_exits_loop(project: Path) -> None:
    """E2E-06 + NFR-11: QA TASK_REVIEW gaps loop autonomously; scope expansion exits engineering loop cleanly."""
    fx = stage_deliver_exit(project)
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-wrong-char-retry/v1/tasks.md",
        ["- [ ] T001 [FEATURE] Partial implementation | Refs: FR-001 | Depends: none | Done when: passes"],
    )
    driver = UnifiedDriver(project, "Deliver with QA planning gap and later scope expansion")
    driver.reply("classify-goal", result={"outcome": "DELIVER"})
    driver.answer("approve")
    driver.reply("record-authorization", result=fx["auth"])
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    # QA TASK_REVIEW detects missing boundary coverage -> loops straight back to Planner with ZERO human gates!
    replan = driver.reply(
        "qa-task-review",
        result={"outcome": "PLANNING_GAPS", "gap_fingerprint": "missing-edge-case-1"},
    )
    assert replan["type"] == "request" and replan["request"]["role"] == "sdd-planner"
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [FEATURE] Partial implementation | Refs: FR-001 | Depends: none | Done when: passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-906.json",
        evidence_id="EVD-906",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
    )
    driver.reply(
        "implement",
        result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ev_rel]},
    )
    driver.reply("verify-deliverable", result=fx["deliverable"])
    # Contrast case: new requirement outside frozen scope -> SCOPE_EXPANSION_REQUIRED -> exits loop to outside gate!
    outside = driver.reply("converge", result={"outcome": "SCOPE_EXPANSION_REQUIRED", "summary": "Requires new FR-003"})
    assert outside["type"] == "gate" and outside["gate"]["step_id"] == "upstream-reentry-gate"
    done = driver.answer("return-to-upstream")
    assert done["type"] == "done" and done["status"] == "completed"


def test_architecture_governance_only_applies_rebaselines_with_zero_tasks(project: Path) -> None:
    """Approved ARCHITECTURE governance updates constitution + architecture, re-baselines, and creates 0 tasks."""
    driver = UnifiedDriver(project, "Update system blueprint and delivery phase governance")
    arch_req = driver.reply("classify-goal", result={"outcome": "ARCHITECTURE", "requires_constitution_amendment": True})["request"]
    assert arch_req["role"] == "sdd-architect" and arch_req["operation"] == "speckit.architect" and arch_req["mode"] == "PROPOSE"
    const_req = driver.reply(
        "propose-architecture",
        result={"outcome": "PROPOSAL_READY", "requires_constitution_amendment": True},
    )["request"]
    assert const_req["role"] == "sdd-architect" and const_req["operation"] == "speckit.constitution" and const_req["mode"] == "PROPOSE"
    driver.reply("propose-constitution", result={"outcome": "PROPOSAL_READY"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    driver.answer("approve-and-authorize")

    apply_const = driver.reply(
        "finalize-review",
        result={
            "outcome": "CONTRACT_APPROVED",
            "governance_approved": True,
            "apply_constitution": True,
            "apply_architecture": True,
            "requires_engineering": False,
        },
    )["request"]
    assert apply_const["role"] == "sdd-architect" and apply_const["operation"] == "speckit.constitution" and apply_const["mode"] == "APPLY"
    apply_arch = driver.reply("apply-constitution", result={"outcome": "RATIFIED"})["request"]
    assert apply_arch["role"] == "sdd-architect" and apply_arch["operation"] == "speckit.architect" and apply_arch["mode"] == "APPLY"
    done = driver.reply("apply-architecture", result={"outcome": "ARCHITECTURE_SYNCED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implement" not in driver.dispatched_roles()


def test_already_satisfied_skips_planner_and_implementer_and_verifies_exit(project: Path) -> None:
    """ALREADY_SATISFIED skips planning and implementation yet still runs QA verification and exit guard."""
    fx = stage_deliver_exit(project)
    driver = UnifiedDriver(project, "Deliver already implemented feature")
    driver.reply("classify-goal", result={"outcome": "DELIVER"})
    driver.answer("approve")
    driver.reply("record-authorization", result=fx["auth"])
    verify_req = driver.reply("inventory-gaps", result={"outcome": "ALREADY_SATISFIED"})["request"]
    assert verify_req["role"] == "sdd-qa" and verify_req["operation"] == "speckit.converge" and verify_req["mode"] == "VERIFY"
    driver.reply("verify-deliverable", result=fx["deliverable"])
    driver.reply("converge", result=fx["converge"])
    done = driver.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implement" not in driver.dispatched_roles()


def test_align_explicit_branch_and_cleanup_plan_drift_invalidates_confirmation(project: Path) -> None:
    # 1. Explicit ALIGN branch
    align_driver = UnifiedDriver(project, "Align repository domain terminology")
    align_req = align_driver.reply("classify-goal", result={"outcome": "ALIGN"})["request"]
    assert align_req["role"] == "sdd-analyst" and align_req["operation"] == "speckit.align" and align_req["mode"] == "ALIGN"
    assert align_driver.reply("align", result={"outcome": "ALIGNED"})["type"] == "done"

    # 2. Explicit CLEANUP branch with commit drift invalidating prior confirmation
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    (project / "retired.txt").write_text("old\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=project, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "c1"],
        cwd=project,
        check=True,
    )
    head1 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project, capture_output=True, text=True, check=True).stdout.strip()

    cleanup = UnifiedDriver(project, "Clean retired legacy file")
    plan_req = cleanup.reply("classify-goal", result={"outcome": "CLEANUP"}, evidence=["retired.txt"])["request"]
    assert plan_req["role"] == "sdd-cleanup" and plan_req["operation"] == "speckit.cleanup" and plan_req["mode"] == "PLAN"
    gate = cleanup.reply(
        "cleanup-plan",
        result={"outcome": "PLAN_READY", "base_commit": head1, "planned_paths": ["retired.txt"]},
        evidence=["retired.txt"],
    )
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "confirm-cleanup-plan"

    # Advance HEAD before confirmation executes -> deterministic cleanup_plan_check returns PLAN_DRIFTED and loops back to PLAN!
    (project / "other.txt").write_text("new commit\n", encoding="utf-8")
    subprocess.run(["git", "add", "other.txt"], cwd=project, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "c2"],
        cwd=project,
        check=True,
    )
    head2 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project, capture_output=True, text=True, check=True).stdout.strip()
    assert head2 != head1

    replan_req = cleanup.answer("confirm-plan")["request"]
    assert re.sub(r":\d+$", "", replan_req["step_id"]).endswith("cleanup-plan") and replan_req["mode"] == "PLAN"
    # Never executed APPLY on drifted plan!
    assert not any(req.get("mode") == "APPLY" for req in cleanup.dispatched_requests())

    # Second round confirms against clean live head2 -> PLAN_VALID -> executes APPLY -> CLEAN
    cleanup.reply(
        "cleanup-plan",
        result={"outcome": "PLAN_READY", "base_commit": head2, "planned_paths": ["retired.txt"]},
        evidence=["retired.txt"],
    )
    apply_req = cleanup.answer("confirm-plan")["request"]
    assert apply_req["role"] == "sdd-cleanup" and apply_req["operation"] == "speckit.cleanup" and apply_req["mode"] == "APPLY"
    done = cleanup.reply("cleanup-apply", result={"outcome": "CLEAN"}, evidence=["retired.txt"])
    assert done["type"] == "done" and done["status"] == "completed"


def test_accept_repair_verified_without_fresh_version_exit_blocks_reacceptance(project: Path) -> None:
    """Section 9: Repair VERIFIED without fresh-version READY_FOR_ACCEPTANCE cannot jump into re-acceptance."""
    deliver_100 = stage_deliver_exit(project, state_name="deliver-100.json")
    fx = stage_accept_exit(project, findings=("F-001",), product_version="1.0.1", signoff_key="item_signoff", prefix="noexit")
    prepare_100 = {
        "outcome": "CONTRACT_UAT",
        "product_version": "1.0.0",
        "contract_id": "wrong-char-retry",
        "contract_revision": "v1",
        "engineering_exit_path": deliver_100["state_path"],
    }
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-NOEXIT/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-NOEXIT/EVD-601.json",
        evidence_id="EVD-601",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1 missing fresh exit")
    driver.reply("classify-goal", result={"outcome": "ACCEPT"})
    driver.reply("prepare-acceptance", result=prepare_100)
    driver.reply("present-uat-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("report-deviations")
    driver.reply("record-uat-feedback", result={"outcome": "DEVIATIONS_FOUND"})
    driver.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    driver.answer("approve-all")
    driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "excluded": []})
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1", "evidence_records": [ev_rel]})
    driver.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    driver.reply("converge", result={"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})

    # Handoff omits engineering_exit_path -> deterministic evaluate-cycle returns REPAIR_VERIFIED_NEEDS_EXIT (blocks re-acceptance!)
    blocked = driver.reply(
        "handoff-acceptance",
        result={**fx["verified"], "product_version": "1.0.1"},
        evidence=[fx["verified_path"]],
    )
    assert blocked["type"] == "gate" and blocked["gate"]["step_id"] == "upstream-reentry-gate"
    assert "REPAIR_VERIFIED_NEEDS_EXIT" in blocked["gate"]["message"]


def test_e2e_07_nfr08_nfr10_recovery_retry_no_progress_and_persistent_budget(project: Path) -> None:
    """E2E-07 + NFR-08 + NFR-10: Lost receipt, failed retry attempt/ID, no-progress termination, persistent budget."""
    # 1. Failed retry allocates new request_id & increments attempt; stale request_id rejected; lost receipt keeps same ID
    driver = UnifiedDriver(project, "Test retry and recovery")
    req1 = driver.next()["request"]
    assert req1["attempt"] == 1
    # Reload across fresh engine simulates interruption before receipt submission: identical request_id preserved
    assert next_action(RunState.load(driver.run, project))["request"]["request_id"] == req1["request_id"]

    # Execution failure -> pauses with type='resume'; calling resume() retries with new request_id and attempt == 2
    after_fail = driver.reply("classify-goal", status="failed", result=None)
    assert after_fail["type"] == "resume" and after_fail["status"] == "failed"
    driver.engine().resume(driver.run)
    req2 = driver.next()["request"]
    assert req2["attempt"] == 2 and req2["request_id"] != req1["request_id"]

    # Stale req1 receipt is rejected without mutating checkpoint
    before = driver.state_path.read_bytes()
    ev = project / "stale.txt"
    ev.write_text("stale", encoding="utf-8")
    with pytest.raises(HandoffError):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                req1["request_id"],
                "completed",
                evidence=[ev.name],
                result={"outcome": "AUDIT"},
                invoked_role=req1["role"],
                invoked_mode=req1["mode"],
                role_evidence="native:sdd-analyst:stale",
            ),
        )
    assert driver.state_path.read_bytes() == before

    # 2. No-progress termination (NFR-08): identical factual gap with reworded prose terminates plan-audit-loop
    fx = stage_deliver_exit(project)
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-wrong-char-retry/v1/tasks.md",
        ["- [ ] T001 [FEATURE] Work | Refs: FR-001 | Depends: none | Done when: passes"],
    )
    stalled = UnifiedDriver(project, "No progress loop test")
    stalled.reply("classify-goal", result={"outcome": "DELIVER"})
    stalled.answer("approve")
    stalled.reply("record-authorization", result=fx["auth"])
    stalled.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    stalled.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    stalled.reply("qa-task-review", result={"outcome": "PLANNING_GAPS", "gap_fingerprint": "same-gap", "summary": "round 1 wording"})
    stalled.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    # Reworded summary + new round/request_id, SAME gap_fingerprint -> deterministic no-progress stop!
    stopped = stalled.reply("qa-task-review", result={"outcome": "PLANNING_GAPS", "gap_fingerprint": "same-gap", "summary": "completely reworded prose"})
    assert stopped["status"] == "failed"
    assert "progress" in stopped["error"].lower()

    # 3. Persistent whole-run max_steps budget never resets across resume and stops cleanly when exhausted
    tiny_yaml = """
schema_version: "1.0"
workflow:
  id: budget-test
  name: Budget Test
  version: "1.0.0"
  max_steps: 2
steps:
  - id: s1
    command: speckit.specify
    mode: CLASSIFY
    outcomes: [OK]
  - id: s2
    command: speckit.converge
    mode: AUDIT
    outcomes: [OK]
  - id: s3
    command: speckit.analyze
    mode: SPEC_REVIEW
    outcomes: [OK]
"""
    defn = WorkflowDefinition.from_string(tiny_yaml)
    eng = WorkflowEngine(project, allow_gate_prompt=False)
    st = eng.execute(defn, {})
    assert st.budget["max_steps"] == 2 and st.budget["steps_executed"] == 1
    r1 = next_action(RunState.load(st.run_id, project))["request"]
    # Reload fresh engine: budget does NOT reset
    reloaded = RunState.load(st.run_id, project)
    assert reloaded.budget["steps_executed"] == 1
    eng2 = WorkflowEngine(project, allow_gate_prompt=False)
    eng2.resume(
        st.run_id,
        outcome=build_outcome(
            r1["request_id"],
            "completed",
            result={"outcome": "OK"},
            invoked_role=r1["role"],
            invoked_mode=r1["mode"],
            role_evidence="native:sdd-analyst:b1",
        ),
    )
    r2 = next_action(RunState.load(st.run_id, project))["request"]
    st2 = eng2.resume(
        st.run_id,
        outcome=build_outcome(
            r2["request_id"],
            "completed",
            result={"outcome": "OK"},
            invoked_role=r2["role"],
            invoked_mode=r2["mode"],
            role_evidence="native:sdd-qa:b2",
        ),
    )
    assert st2.status is RunStatus.FAILED
    assert "budget" in (st2.error or "").lower()


def test_nfr07_deterministic_replay_produces_identical_dispatch_sequence(tmp_path: Path) -> None:
    """NFR-07: Replaying identical inputs & recorded outcomes yields identical Roles/Commands/Modes/assignments."""
    traces: list[list[tuple]] = []
    for name in ("run_a", "run_b"):
        root = tmp_path / name
        root.mkdir()
        core_install(root, source="replay-pin")
        fx = stage_deliver_exit(root)
        tasks_rel = _write_tasks_file(
            root,
            "specs/001-wrong-char-retry/v1/tasks.md",
            [
                "- [ ] T001 [FEATURE] Primary item | Refs: FR-001 | Depends: none | Done when: passes",
                "- [ ] T002 [FEATURE] Excluded item | Refs: FR-099 | Depends: none | Done when: deferred",
            ],
        )
        d = UnifiedDriver(root, "Deterministic replay check")
        d.reply("classify-goal", result={"outcome": "DELIVER"})
        d.answer("approve")
        d.reply("record-authorization", result={**fx["auth"], "scope": {**fx["auth"]["scope"], "included": ["FR-001"], "excluded": ["FR-099"]}})
        d.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
        d.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
        d.reply("qa-task-review", result={"outcome": "PASS"})
        _write_tasks_file(
            root,
            tasks_rel,
            [
                "- [X] T001 [FEATURE] Primary item | Refs: FR-001 | Depends: none | Done when: passes",
                "- [ ] T002 [FEATURE] Excluded item | Refs: FR-099 | Depends: none | Done when: deferred",
            ],
        )
        ev_rel = _write_task_evidence(
            root,
            "specs/001-wrong-char-retry/v1/EVD-907.json",
            evidence_id="EVD-907",
            evidence_kind="REGRESSION_CHECK",
            target_refs=["FR-001", "T001"],
            product_version="1.0.0",
        )
        d.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ev_rel]})
        d.reply("verify-deliverable", result=fx["deliverable"])
        d.reply("converge", result=fx["converge"])
        d.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])

        state = json.loads(d.state_path.read_text(encoding="utf-8"))
        assign_data = next(
            rec["output"]["data"]
            for sid, rec in state["step_results"].items()
            if re.sub(r":\d+$", "", sid).split(":")[-1] == "assign-tasks"
        )
        trace = [
            (
                re.sub(r":\d+$", "", req["step_id"]),
                req.get("kind"),
                req.get("role"),
                req.get("operation"),
                req.get("mode"),
            )
            for req in d.dispatched_requests()
        ]
        trace.append(("ASSIGN", tuple(assign_data["assigned_tasks"]), tuple(assign_data["excluded_tasks"]), tuple(assign_data["required_guides"])))
        traces.append(trace)

    assert traces[0] == traces[1]


def test_e2e_08_in_place_upgrade_retires_legacy_skills_preserves_custom_and_rejects_pre_v3_checkpoint(tmp_path: Path) -> None:
    """E2E-08 + NFR-01: In-place upgrade retires legacy vertical Skills, keeps custom assets, rejects v2 checkpoint read-only."""
    proj = tmp_path / "upgrade_proj"
    proj.mkdir()
    core_install(proj, source="old-pin")

    # Seed legacy managed vertical skill in manifest + unrelated custom skill + pre-v3 checkpoint
    manifest = CoreManifest.load_project(proj)
    legacy_rel = ".sdd/skills/sdd-tasks/SKILL.md"
    legacy_path = proj / legacy_rel
    legacy_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_bytes = b"legacy managed vertical skill\n"
    legacy_path.write_bytes(legacy_bytes)
    manifest.record_installed_file(legacy_rel, hashlib.sha256(legacy_bytes).hexdigest(), written=True)
    manifest.save()

    custom_skill = proj / ".sdd" / "skills" / "custom-helper" / "SKILL.md"
    custom_skill.parent.mkdir(parents=True, exist_ok=True)
    custom_skill.write_text("# Custom user skill\n", encoding="utf-8")

    # Pre-v3 checkpoint on disk
    old_run = proj / ".sdd" / "workflows" / "runs" / "legacy-v2-run"
    old_run.mkdir(parents=True, exist_ok=True)
    old_state = old_run / "state.json"
    old_payload = json.dumps({
        "run_id": "legacy-v2-run",
        "workflow_id": "sdd",
        "checkpoint_schema": 2,
        "status": "paused",
        "workflow_snapshot": "workflow: {id: sdd}",
        "inputs": {"goal": "old"},
        "step_results": {},
        "cursor": [],
    }).encode("utf-8")
    old_state.write_bytes(old_payload)

    # Run in-place upgrade
    res = core_install(proj, source="new-v2-pin")
    assert legacy_rel in res.removed
    assert not legacy_path.exists()
    assert custom_skill.read_text(encoding="utf-8") == "# Custom user skill\n"
    assert (proj / ".sdd" / "skills" / "sdd-workflow" / "SKILL.md").is_file()
    assert sorted(p.stem for p in (proj / ".sdd" / "roles").glob("*.md")) == sorted(REQUIRED_ROLES)

    # Pre-v3 checkpoint is rejected read-only without mutating a single byte
    loaded_old = RunState.load("legacy-v2-run", proj)
    assert is_resumable_checkpoint(loaded_old) is False
    with pytest.raises(ValueError, match="checkpoint_schema=2"):
        WorkflowEngine(proj, allow_gate_prompt=False).resume("legacy-v2-run")
    assert old_state.read_bytes() == old_payload

    # Fresh v3 run works cleanly on the upgraded project
    driver = UnifiedDriver(proj, "Post-upgrade verification audit")
    driver.reply("classify-goal", result={"outcome": "AUDIT"})
    done = driver.reply("audit-readonly", result={"outcome": "CONVERGED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert json.loads(driver.state_path.read_text(encoding="utf-8"))["checkpoint_schema"] == CHECKPOINT_SCHEMA == 3
