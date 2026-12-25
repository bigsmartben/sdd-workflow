"""Comprehensive acceptance, boundary, branch, recovery, and NFR tests for Issue #84."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install
from sdd_workflow.core.manifest import CoreManifest
from sdd_workflow.core.roles import FORBIDDEN_ROLE_NAMES, REQUIRED_ROLES, load_role_registry
from sdd_workflow.workflows.base import RunStatus
from sdd_workflow.workflows.command_next import next_action
from sdd_workflow.workflows.engine import (
    CHECKPOINT_SCHEMA,
    RunState,
    WorkflowDefinition,
    WorkflowEngine,
    is_resumable_checkpoint,
)
from sdd_workflow.workflows.handoff import HandoffError, build_outcome
from tests.workflows._exit_fixtures import (
    stage_accept_exit,
    stage_deliver_exit,
    stage_human_decision,
)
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
    assert len(registry.commands) == 13
    assert "sdd.align" not in registry.commands
    assert registry.commands["sdd.tasks"].role == "sdd-planner"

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
        # Retired sdd.align actor & Planner read-only product_implementation ceiling
        (dict(actor="sdd.align", role="sdd-analyst", mode="ALIGN", path=".sdd/memory/constitution.md", operation="read"), False, "UNKNOWN_ACTOR"),
        (dict(actor="sdd.tasks", role="sdd-planner", mode="PLAN", path="src/app.py", operation="read", asset_category="product_implementation"), True, None),
        (dict(actor="sdd.tasks", role="sdd-planner", mode="PLAN", path="src/app.py", operation="write", asset_category="product_implementation"), False, "OWNERSHIP_VIOLATION"),
        # Architect PROPOSE vs APPLY + human approval gate
        (dict(actor="sdd.architect", role="sdd-architect", mode="PROPOSE", path="blueprint.md", operation="write"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="sdd.architect", role="sdd-architect", mode="APPLY", path="blueprint.md", operation="write", human_approved=False), False, "MISSING_HUMAN_APPROVAL"),
        (dict(actor="sdd.architect", role="sdd-architect", mode="APPLY", path="blueprint.md", operation="write", human_approved=True), True, None),
        (dict(actor="sdd.constitution", role="sdd-architect", mode="PROPOSE", path=".sdd/memory/constitution.md", operation="write"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="sdd.constitution", role="sdd-architect", mode="APPLY", path=".sdd/memory/constitution.md", operation="write", human_approved=False), False, "MISSING_HUMAN_APPROVAL"),
        # Planner vs Implementer tasks.json field separation + non-empty assignment
        (dict(actor="sdd.tasks", role="sdd-planner", mode="PLAN", path="specs/001/tasks.json", operation="write", field="status"), False, "FIELD_OWNERSHIP_VIOLATION"),
        (dict(actor="sdd.implement", role="sdd-implementer", mode="EXECUTE", path="specs/001/tasks.json", operation="write", field="task_graph"), False, "FIELD_OWNERSHIP_VIOLATION"),
        (dict(actor="sdd.implement", role="sdd-implementer", mode="EXECUTE", path="src/app.py", operation="write", has_assignment=False), False, "EMPTY_TASK_ASSIGNMENT"),
        # Independent QA read-only & isolated evidence bounds
        (dict(actor="sdd.analyze", role="sdd-qa", mode="SPEC_REVIEW", path="specs/001/contract.json", operation="write"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="sdd.converge", role="sdd-qa", mode="AUDIT", path="specs/001/tasks.json", operation="write"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="sdd.converge", role="sdd-qa", mode="VERIFY", path="src/app.py", operation="write", asset_category="product_implementation"), False, "OWNERSHIP_VIOLATION"),
        (dict(actor="sdd.converge", role="sdd-qa", mode="VERIFY", path="tests/unit/test_x.py", operation="write", asset_category="test_assets", artifact_kind="formal_tests"), False, "OWNERSHIP_VIOLATION"),
        (dict(actor="sdd.checklist", role="sdd-qa", mode="DESIGN", path="specs/001/uat.json", operation="write"), False, "UAT_EXPECTATION_WRITE_VIOLATION"),
        # Cleanup PLAN vs unconfirmed APPLY
        (dict(actor="sdd.cleanup", role="sdd-cleanup", mode="PLAN", path="src/old.py", operation="delete"), False, "MODE_WRITE_VIOLATION"),
        (dict(actor="sdd.cleanup", role="sdd-cleanup", mode="APPLY", path="src/old.py", operation="delete", human_approved=False), False, "MISSING_HUMAN_APPROVAL"),
        # Role mismatch & retired actor
        (dict(actor="sdd.tasks", role="sdd-implementer", mode="PLAN", path="specs/001/tasks.json", operation="write", field="task_graph"), False, "ROLE_MISMATCH"),
        (dict(actor="sdd-tasks", path="specs/001/tasks.json", operation="write", field="task_graph"), False, "UNKNOWN_ACTOR"),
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
                result={"outcome": "AUDIT", bad_key: "sdd-implementer"},
                invoked_role=req["role"],
                invoked_mode=req["mode"],
                role_evidence="native:sdd-analyst:1",
            )
    assert driver.state_path.read_bytes() == before_bytes


# ---------------------------------------------------------------------------
# Section 9 & 10: Workflow Branches, E2E-01..E2E-08, NFRs
# ---------------------------------------------------------------------------


def test_e2e_01_analyze_and_deliver_single_reply_approve_and_authorize_zero_in_loop_gates(project: Path) -> None:
    """E2E-01 + #87: Three independent strict gates (confirm-requirements -> review-prototype -> authorize-post-freeze-delivery) with zero in-loop gates."""
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(description="Add favorites toggle"), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Add favorites feature, analyze and implement it")
    # Gate 1/3: Independent Requirement Confirmation (even on direct SPECIFY classification)
    req_gate = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "prototype_applicability": "REQUIRED",
            "requirement_summary": {
                "goal": "Add favorites toggle",
                "scope_included": ["FR-001", "FR-002", "SC-001", "UAT-001"],
                "scope_excluded": ["FR-099"],
                "version_basis": "v1",
            },
        },
    )
    assert req_gate["type"] == "gate" and req_gate["gate"]["step_id"] == "confirm-requirements"
    assert req_gate["gate"]["strict_choice"] is True and req_gate["gate"]["require_provenance"] is True
    spec_req = driver.answer("confirm-requirements")["request"]
    assert spec_req["role"] == "sdd-analyst" and spec_req["operation"] == "sdd.specify" and spec_req["mode"] == "AUTHOR"

    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001-wrong-char-retry/v1/prototype.html",
            "contract_path": fx["contract_path"],
            "contract_revision": "v1",
            "confirmed_gate_id": req_gate["gate"]["gate_id"],
            "confirmed_prompt_digest": req_gate["gate"]["prompt_digest"],
        },
    )
    # Gate 2/3: Prototype Review (Freeze ONLY — never combined with delivery authorization!)
    proto_gate = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert proto_gate["type"] == "gate" and proto_gate["gate"]["step_id"] == "review-prototype"
    assert "approve-and-authorize" not in proto_gate["gate"]["options"]
    assert "approve-partial" not in proto_gate["gate"]["options"]
    driver.answer("confirm-prototype")
    driver.bind_decision(fx["review_approval_path"], "confirm-prototype", gate_step="review-prototype")

    # finalize-review freezes specification ONLY -> pauses at separate Gate 3/3 (authorize-post-freeze-delivery)
    auth_gate = driver.reply(
        "finalize-review",
        result={
            "outcome": "CONTRACT_APPROVED",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
        },
    )
    assert auth_gate["type"] == "gate" and auth_gate["gate"]["step_id"] == "authorize-post-freeze-delivery"
    assert auth_gate["gate"]["strict_choice"] is True and auth_gate["gate"]["require_provenance"] is True
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()

    # Gate 3/3: Independent Delivery Authorization (separate gate_id & provenance from REVIEW_APPROVAL)
    rec_auth_req = driver.answer("authorize-delivery")["request"]
    assert rec_auth_req["step_id"].endswith("record-post-freeze-authorization")
    driver.bind_decision(
        fx["authorization_path"],
        "authorize-delivery",
        gate_step="authorize-post-freeze-delivery",
    )
    next_after_auth = driver.reply(
        "record-post-freeze-authorization",
        result={
            "outcome": "AUTHORIZED",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
            "authorization_path": fx["authorization_path"],
        },
    )
    assert next_after_auth["type"] == "request"
    assert next_after_auth["request"]["step_id"].endswith("tasks")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})

    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(status="COMPLETED", description="Add favorites toggle"), indent=2) + "\n", encoding="utf-8")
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
    driver.reply("converge", result=fx["converge"])
    done = driver.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    assert done["type"] == "done" and done["status"] == "completed"

    # Exactly THREE independent human gates fired (all before Stage 05), ZERO inside Stages 05-07!
    state_json = json.loads(driver.state_path.read_text(encoding="utf-8"))
    gates_fired = [
        sid for sid, rec in state_json["step_results"].items()
        if isinstance(rec, dict) and isinstance(rec.get("output"), dict) and "choice" in rec["output"]
    ]
    assert gates_fired == ["confirm-requirements", "review-prototype", "authorize-post-freeze-delivery"]


def test_e2e_05_readonly_audit_with_deviations_and_unauthorized_fix_stops_outside_engineering(project: Path) -> None:
    """E2E-05: Read-only AUDIT with deviations leaves assets byte-identical; audit-with-fix stops outside engineering."""
    spec_file = project / "specs" / "001-audit" / "contract.json"
    spec_file.parent.mkdir(parents=True, exist_ok=True)
    spec_file.write_text('{"schema_version": "2.0"}\n', encoding="utf-8")
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-audit/tasks.json",
        ["- [ ] T001 [FEATURE] Existing | Refs: FR-001 | Depends: none | Done when: ok"],
    )
    tasks_file = project / tasks_rel
    spec_before = spec_file.read_bytes()
    tasks_before = tasks_file.read_bytes()

    ro = UnifiedDriver(project, "Check implementation against spec only, do not modify")
    ro.reply("classify-goal", result={"outcome": "AUDIT", "audit_fix_requested": False})
    done = ro.reply("audit-readonly", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "drift-1"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert ro.dispatched_roles() == ["sdd-analyst", "sdd-qa"]
    assert spec_file.read_bytes() == spec_before
    assert tasks_file.read_bytes() == tasks_before

    # Audit with explicit fix request but no prior authorization stops at outside authorize-delivery gate
    fix_req = UnifiedDriver(project, "Audit and fix any deviations")
    fix_req.reply("classify-goal", result={"outcome": "AUDIT", "audit_fix_requested": True})
    auth_gate = fix_req.reply("audit-readonly", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "drift-1"})
    assert auth_gate["type"] == "gate" and auth_gate["gate"]["step_id"] == "authorize-delivery"
    aborted = fix_req.answer("reject")
    assert aborted["status"] == "aborted"
    assert "sdd-planner" not in fix_req.dispatched_roles()
    assert "sdd-implementer" not in fix_req.dispatched_roles()
    assert spec_file.read_bytes() == spec_before
    assert tasks_file.read_bytes() == tasks_before


def test_e2e_06_qa_planning_gap_remediation_autonomous_and_scope_expansion_exits_loop(project: Path) -> None:
    """E2E-06 + NFR-11: QA TASK_REVIEW CRITICAL_ISSUES(PLANNING) loops autonomously; scope expansion exits loop cleanly."""
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(description="Partial implementation", done_when="passes"), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Deliver with QA planning gap and later scope expansion")
    driver.reply("classify-goal", result={"outcome": "DELIVER"})
    driver.answer("authorize-delivery")
    driver.bind_decision(fx["authorization_path"], "authorize-delivery")
    driver.reply("record-authorization", result=fx["auth"])
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    # QA TASK_REVIEW detects critical planning gap -> loops straight back to Planner with ZERO human gates!
    replan = driver.reply(
        "qa-task-review",
        result={"outcome": "CRITICAL_ISSUES", "defect_source": "PLANNING", "gap_fingerprint": "missing-edge-case-1"},
    )
    assert replan["type"] == "request" and replan["request"]["role"] == "sdd-planner"
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(status="COMPLETED", description="Partial implementation", done_when="passes"), indent=2) + "\n", encoding="utf-8")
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
    # Contrast case: new requirement outside frozen scope -> SCOPE_EXPANSION_REQUIRED -> exits loop to outside gate!
    outside = driver.reply("converge", result={"outcome": "SCOPE_EXPANSION_REQUIRED", "summary": "Requires new FR-003"})
    assert outside["type"] == "gate" and outside["gate"]["step_id"] == "upstream-reentry-gate"
    done = driver.answer("pause-affected")
    assert done["type"] == "done" and done["status"] == "completed"


def test_architecture_governance_only_applies_rebaselines_with_zero_tasks(project: Path) -> None:
    """Approved ARCHITECTURE governance runs Requirement Confirmation -> PROPOSE -> AUTHOR -> QA -> Spec Review -> APPLIED, re-baselines, creates 0 tasks."""
    const_path = project / ".sdd" / "memory" / "constitution.md"
    const_path.parent.mkdir(parents=True, exist_ok=True)
    if not const_path.exists():
        const_path.write_text("# Constitution\n", encoding="utf-8")
    gov_dec = stage_human_decision(
        project,
        decision_id="DEC-401",
        decision_kind="GOVERNANCE_DECISION",
        object_kind="constitution",
        object_id="arch-gov",
        version="v1",
        target_files=[".sdd/memory/constitution.md"],
        included=["GOV-1"],
        rel_path="decisions/DEC-401-gov.json",
    )
    driver = UnifiedDriver(project, "Update system blueprint and delivery phase governance")
    req_gate = driver.reply(
        "classify-goal",
        result={
            "outcome": "ARCHITECTURE",
            "requires_constitution_amendment": True,
            "requires_engineering": False,
        },
    )
    assert req_gate["type"] == "gate" and req_gate["gate"]["step_id"] == "confirm-requirements"
    arch_req = driver.answer("confirm-requirements")["request"]
    assert arch_req["role"] == "sdd-architect" and arch_req["operation"] == "sdd.architect" and arch_req["mode"] == "PROPOSE"
    const_req = driver.reply(
        "propose-architecture",
        result={"outcome": "PROPOSAL_READY", "requires_constitution_amendment": True},
    )["request"]
    assert const_req["role"] == "sdd-architect" and const_req["operation"] == "sdd.constitution" and const_req["mode"] == "PROPOSE"
    driver.reply("propose-constitution", result={"outcome": "PROPOSAL_READY"})
    spec_req = driver.reply("specify", result={"outcome": "DRAFT_READY", "requires_engineering": False})
    assert spec_req["request"]["step_id"].endswith("qa-spec-review")
    rev_gate = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert rev_gate["type"] == "gate" and rev_gate["gate"]["step_id"] == "review-spec-summary"
    driver.answer("confirm-spec")
    driver.bind_decision(gov_dec, "confirm-spec", gate_step="review-spec-summary")

    apply_const = driver.reply(
        "finalize-review",
        result={
            "outcome": "CONTRACT_APPROVED",
            "governance_decision_path": gov_dec,
        },
    )["request"]
    assert apply_const["role"] == "sdd-architect" and apply_const["operation"] == "sdd.constitution" and apply_const["mode"] == "APPLY"
    apply_arch = driver.reply("apply-constitution", result={"outcome": "RATIFIED"})["request"]
    assert apply_arch["role"] == "sdd-architect" and apply_arch["operation"] == "sdd.architect" and apply_arch["mode"] == "APPLY"
    done = driver.reply("apply-architecture", result={"outcome": "APPLIED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()


def test_already_satisfied_skips_planner_and_implementer_and_verifies_exit(project: Path) -> None:
    """ALREADY_SATISFIED from Planner skips implementation yet still runs QA verification and exit guard."""
    fx = stage_deliver_exit(project)
    driver = UnifiedDriver(project, "Deliver already implemented feature")
    driver.reply("classify-goal", result={"outcome": "DELIVER"})
    driver.answer("authorize-delivery")
    driver.bind_decision(fx["authorization_path"], "authorize-delivery")
    driver.reply("record-authorization", result=fx["auth"])
    verify_req = driver.reply("tasks", result={"outcome": "ALREADY_SATISFIED"})["request"]
    assert verify_req["role"] == "sdd-qa" and verify_req["operation"] == "sdd.converge" and verify_req["mode"] == "VERIFY"
    driver.reply("converge", result=fx["converge"])
    done = driver.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-implementer" not in driver.dispatched_roles()
    sr = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]
    eval_out = next(v["output"]["data"] for k, v in sr.items() if re.sub(r":\d+$", "", k).split(":")[-1] == "evaluate-cycle")
    assert eval_out["outcome"] == "ALREADY_SATISFIED"


def test_already_satisfied_requires_evidence_and_cannot_override_qa_blocked_or_needs_evidence(project: Path) -> None:
    """Planner ALREADY_SATISFIED requires evidence and never reports ALREADY_SATISFIED when Stage 07 QA returns BLOCKED or NEEDS_EVIDENCE."""
    fx = stage_deliver_exit(project)

    for qa_outcome in ("BLOCKED", "NEEDS_EVIDENCE"):
        driver = UnifiedDriver(project, f"Zero-task delivery where QA returns {qa_outcome}")
        driver.reply("classify-goal", result={"outcome": "DELIVER"})
        driver.answer("authorize-delivery")
        driver.bind_decision(fx["authorization_path"], "authorize-delivery")
        driver.reply("record-authorization", result=fx["auth"])

        # Planner ALREADY_SATISFIED without evidence must be rejected at handoff
        if qa_outcome == "BLOCKED":
            with pytest.raises(HandoffError, match="evidence"):
                driver.reply("tasks", result={"outcome": "ALREADY_SATISFIED"}, evidence=[])

        verify_req = driver.reply("tasks", result={"outcome": "ALREADY_SATISFIED"})["request"]
        assert verify_req["role"] == "sdd-qa" and verify_req["operation"] == "sdd.converge" and verify_req["mode"] == "VERIFY"

        settled = driver.reply(
            "converge",
            result={"outcome": qa_outcome, "summary": f"Independent QA could not confirm current version ({qa_outcome})"},
        )
        assert settled["type"] == "done"
        assert "sdd-implementer" not in driver.dispatched_roles()
        sr = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]
        executed_steps = {re.sub(r":\d+$", "", k).split(":")[-1] for k in sr}
        assert "handoff-acceptance" not in executed_steps
        assert "validate-deliver-exit" not in executed_steps
        eval_out = next(v["output"]["data"] for k, v in sr.items() if re.sub(r":\d+$", "", k).split(":")[-1] == "evaluate-cycle")
        assert eval_out["outcome"] == "BLOCKED"
        assert eval_out["outcome"] != "ALREADY_SATISFIED"


def test_align_explicit_branch_and_cleanup_plan_drift_invalidates_confirmation(project: Path) -> None:
    # 1. Retired ALIGN outcome is rejected at classify-goal
    align_driver = UnifiedDriver(project, "Attempt retired align branch")
    with pytest.raises(HandoffError, match="ALIGN"):
        align_driver.reply("classify-goal", result={"outcome": "ALIGN"})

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
    assert plan_req["role"] == "sdd-cleanup" and plan_req["operation"] == "sdd.cleanup" and plan_req["mode"] == "PLAN"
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
    assert apply_req["role"] == "sdd-cleanup" and apply_req["operation"] == "sdd.cleanup" and apply_req["mode"] == "APPLY"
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
    bug_dec = stage_human_decision(
        project,
        decision_id="DEC-402",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-NOEXIT",
        version="v1",
        target_files=[tasks_rel],
        included=["F-001"],
        rel_path="decisions/DEC-402-noexit.json",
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
    driver.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    driver.answer("approve-all")
    driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec})
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1", "evidence_records": [ev_rel]})
    driver.reply("converge", result={"outcome": "CONVERGED", "product_version": "1.0.1", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})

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
    stalled.answer("authorize-delivery")
    stalled.bind_decision(fx["authorization_path"], "authorize-delivery")
    stalled.reply("record-authorization", result=fx["auth"])
    stalled.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    stalled.reply("qa-task-review", result={"outcome": "CRITICAL_ISSUES", "defect_source": "PLANNING", "gap_fingerprint": "same-gap", "summary": "round 1 wording"})
    stalled.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    # Reworded summary + new round/request_id, SAME gap_fingerprint -> deterministic no-progress stop!
    stopped = stalled.reply("qa-task-review", result={"outcome": "CRITICAL_ISSUES", "defect_source": "PLANNING", "gap_fingerprint": "same-gap", "summary": "completely reworded prose"})
    assert stopped["status"] == "failed"
    assert "progress" in stopped["error"].lower()

    # 3. Persistent whole-run max_steps budget never resets across resume and stops cleanly with remaining_state
    tiny_yaml = """
schema_version: "1.0"
workflow:
  id: budget-test
  name: Budget Test
  version: "1.0.0"
  max_steps: 2
steps:
  - id: s1
    command: sdd.specify
    mode: CLASSIFY
    outcomes: [SPECIFY, BLOCKED]
  - id: s2
    command: sdd.converge
    mode: AUDIT
    outcomes: [CONVERGED, BLOCKED]
  - id: s3
    command: sdd.analyze
    mode: SPEC_REVIEW
    outcomes: [PASS, BLOCKED]
"""
    defn = WorkflowDefinition.from_string(tiny_yaml)
    eng = WorkflowEngine(project, allow_gate_prompt=False)
    st = eng.execute(defn, {})
    assert st.budget["max_steps"] == 2 and st.budget["steps_executed"] == 1
    r1 = next_action(RunState.load(st.run_id, project))["request"]
    # Reload fresh engine: budget does NOT reset, and bare resume() charges 0 steps!
    for _ in range(5):
        RunState.load(st.run_id, project)
        eng.resume(st.run_id)
    reloaded = RunState.load(st.run_id, project)
    assert reloaded.budget["steps_executed"] == 1
    eng2 = WorkflowEngine(project, allow_gate_prompt=False)
    eng2.resume(
        st.run_id,
        outcome=build_outcome(
            r1["request_id"],
            "completed",
            result={"outcome": "SPECIFY"},
            invoked_role=r1["role"],
            invoked_mode=r1["mode"],
            role_evidence=f"native:sdd-analyst:{r1['request_id']}",
        ),
    )
    r2 = next_action(RunState.load(st.run_id, project))["request"]
    st2 = eng2.resume(
        st.run_id,
        outcome=build_outcome(
            r2["request_id"],
            "completed",
            result={"outcome": "CONVERGED"},
            invoked_role=r2["role"],
            invoked_mode=r2["mode"],
            role_evidence=f"native:sdd-qa:{r2['request_id']}",
        ),
    )
    assert st2.status is RunStatus.FAILED
    assert "budget" in (st2.error or "").lower()
    assert st2.budget.get("exhausted") is True
    assert st2.budget.get("remaining_state") is not None

    # Reloaded checkpoint and CLI payload must preserve exhausted and remaining_state.
    from sdd_workflow.workflows._commands import _workflow_run_payload

    reloaded_exhausted = RunState.load(st.run_id, project)
    assert reloaded_exhausted.budget.get("exhausted") is True
    assert reloaded_exhausted.budget.get("remaining_state") == st2.budget["remaining_state"]
    payload = _workflow_run_payload(reloaded_exhausted)
    assert payload["budget"]["exhausted"] is True
    assert payload["budget"]["remaining_state"] == st2.budget["remaining_state"]

    # Negative: malformed exhausted / remaining_state in checkpoint are rejected.
    state_file = project / ".sdd" / "workflows" / "runs" / st.run_id / "state.json"
    orig_text = state_file.read_text(encoding="utf-8")
    try:
        bad_ex = json.loads(orig_text)
        bad_ex["budget"]["exhausted"] = "yes"
        state_file.write_text(json.dumps(bad_ex), encoding="utf-8")
        with pytest.raises(ValueError, match="budget\\.exhausted"):
            RunState.load(st.run_id, project)

        bad_rem = json.loads(orig_text)
        bad_rem["budget"]["remaining_state"] = ["not-a-dict"]
        state_file.write_text(json.dumps(bad_rem), encoding="utf-8")
        with pytest.raises(ValueError, match="budget\\.remaining_state"):
            RunState.load(st.run_id, project)
    finally:
        state_file.write_text(orig_text, encoding="utf-8")


def test_nfr07_deterministic_replay_produces_identical_dispatch_sequence(tmp_path: Path) -> None:
    """NFR-07: Replaying identical inputs & recorded outcomes yields identical Roles/Commands/Modes/assignments."""
    traces: list[list[tuple]] = []
    for name in ("run_a", "run_b"):
        root = tmp_path / name
        root.mkdir()
        core_install(root, source="replay-pin")
        from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

        fx = stage_deliver_exit(root)
        tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
        tpath = root / tasks_rel
        tpath.parent.mkdir(parents=True, exist_ok=True)
        excluded_task = {"task_id": "T002", "task_type": "FEATURE", "description": "Excluded item", "refs": ["FR-099"], "depends": [], "done_when": "deferred"}
        tpath.write_text(
            json.dumps(make_deliver_exit_tasks_json(description="Primary item", done_when="passes", extra_tasks=[excluded_task]), indent=2) + "\n",
            encoding="utf-8",
        )
        d = UnifiedDriver(root, "Deterministic replay check")
        d.reply("classify-goal", result={"outcome": "DELIVER"})
        d.answer("authorize-delivery")
        d.bind_decision(fx["authorization_path"], "authorize-delivery")
        d.reply("record-authorization", result={**fx["auth"], "scope": {**fx["auth"]["scope"], "included": ["FR-001"], "excluded": ["FR-099"]}})
        d.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
        d.reply("qa-task-review", result={"outcome": "PASS"})
        tpath.write_text(
            json.dumps(make_deliver_exit_tasks_json(status="COMPLETED", description="Primary item", done_when="passes", extra_tasks=[excluded_task]), indent=2) + "\n",
            encoding="utf-8",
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

    # Pre-v3 checkpoint on disk (paused): Issue #88 compatibility preflight blocks upgrade before writing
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

    from sdd_workflow.core.install import CoreInstallError

    with pytest.raises(CoreInstallError, match="UNFINISHED_LEGACY_RUN"):
        core_install(proj, source="new-v2-pin")
    assert legacy_path.is_file()
    assert old_state.read_bytes() == old_payload

    # Once finished on old pin (status=completed), in-place upgrade succeeds and keeps historical state untouched
    completed_payload = json.dumps({
        "run_id": "legacy-v2-run",
        "workflow_id": "sdd",
        "checkpoint_schema": 2,
        "status": "completed",
        "workflow_snapshot": "workflow: {id: sdd}",
        "inputs": {"goal": "old"},
        "step_results": {},
        "cursor": [],
    }).encode("utf-8")
    old_state.write_bytes(completed_payload)
    res = core_install(proj, source="new-v2-pin")
    assert legacy_rel in res.removed
    assert not legacy_path.exists()
    assert custom_skill.read_text(encoding="utf-8") == "# Custom user skill\n"
    assert (proj / ".sdd" / "skills" / "sdd-workflow" / "SKILL.md").is_file()
    assert sorted(p.stem for p in (proj / ".sdd" / "roles").glob("*.md")) == sorted(REQUIRED_ROLES)

    # Restore paused pre-v3 checkpoint to verify read-only resume rejection without mutating a single byte
    old_state.write_bytes(old_payload)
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


# ---------------------------------------------------------------------------
# Issue #84 Review Regression Suite (Cross-artifact, Fail-closed, E2E-02/03/04)
# ---------------------------------------------------------------------------


def test_cross_artifact_sync_roles_ownership_workflow_templates_and_agents() -> None:
    import yaml
    from sdd_workflow.core.install import plan_core_files

    roles_raw = json.loads((CONTRACTS_DIR / "roles.json").read_text(encoding="utf-8"))
    ownership = json.loads((CONTRACTS_DIR / "asset-ownership.json").read_text(encoding="utf-8"))

    # 1. asset-ownership.json capabilities match roles.json across all 14 commands & modes
    for cmd_id, cmd_spec in roles_raw["commands"].items():
        cap = ownership["capabilities"][cmd_id]
        assert cap["role"] == cmd_spec["role"]
        assert set(cap["modes"]) == set(cmd_spec["modes"])
        for mode_id, m_spec in cmd_spec["modes"].items():
            o_spec = cap["modes"][mode_id]
            for key in ("reads", "writes", "outcomes"):
                assert o_spec.get(key) == m_spec.get(key), (cmd_id, mode_id, key)
            assert o_spec.get("requires_human_decision") == m_spec.get("requires_human_decision")
            assert o_spec.get("requires_non_empty_assignment") == m_spec.get("requires_non_empty_assignment")

    # 2. workflow.yml sdd.* outcomes are subsets of roles.json
    wf = yaml.safe_load((REPO_ROOT / "workflows" / "sdd" / "workflow.yml").read_text(encoding="utf-8"))

    def walk(steps):
        for s in steps:
            yield s
            for k in ("steps", "then", "else"):
                if isinstance(s.get(k), list):
                    yield from walk(s[k])
            for branch in (s.get("cases") or {}).values():
                if isinstance(branch, list):
                    yield from walk(branch)

    for step in walk(wf["steps"]):
        cmd = step.get("command")
        if isinstance(cmd, str) and cmd.startswith("sdd."):
            mode = step.get("mode") or roles_raw["commands"][cmd]["default_mode"]
            allowed = set(roles_raw["commands"][cmd]["modes"][mode]["outcomes"])
            declared = set(step.get("outcomes") or [])
            assert declared <= allowed, (step["id"], cmd, mode, declared - allowed)

    # 3. All 14 templates/commands/*.md document every outcome declared in roles.json
    for cmd_id, cmd_spec in roles_raw["commands"].items():
        tpl_name = cmd_id.split(".", 1)[1] + ".md"
        text = (REPO_ROOT / "templates" / "commands" / tpl_name).read_text(encoding="utf-8")
        for mode_id, m_spec in cmd_spec["modes"].items():
            for out_code in m_spec["outcomes"]:
                assert out_code in text, f"{tpl_name} missing outcome {out_code} ({cmd_id}.{mode_id})"

    # 4. agents-template.md renders cleanly via plan_core_files with zero unresolved tokens
    plan = plan_core_files(version="1.0.0")
    agents = next(item for item in plan if item.rel.endswith("agents-template.md"))
    agents_text = agents.content.decode("utf-8")
    assert "{{ROLE_COMMAND_INDEX}}" not in agents_text
    assert "__SDD_COMMAND_" not in agents_text


def test_b1_self_reported_scope_without_dec_cannot_enter_engineering(project: Path) -> None:
    """B1 regression: record-authorization returning self-reported scope=['ALL'] with no DEC never enters engineering-loop."""
    driver = UnifiedDriver(project, "Deliver unapproved spec")
    gate = driver.reply("classify-goal", result={"outcome": "DELIVER"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "authorize-delivery"
    driver.answer("authorize-delivery")
    nxt = driver.reply(
        "record-authorization",
        result={"outcome": "AUTHORIZED", "scope": {"object_id": "unapproved", "included": ["ALL"], "excluded": []}},
    )
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()
    # Fails closed at confirm-authorized instead of entering engineering-loop without DEC
    assert nxt["status"] == "failed"


def test_b4_fail_closed_ownership_and_isolation_matrix() -> None:
    """B4 + Role isolation: missing flags default closed; isolated evidence/index/research/cleanup enforced."""
    matrix = json.loads((CONTRACTS_DIR / "asset-ownership.json").read_text(encoding="utf-8"))
    cases = [
        (dict(actor="sdd.architect", role="sdd-architect", mode="APPLY", path="blueprint.md", operation="write"), "MISSING_HUMAN_APPROVAL"),
        (dict(actor="sdd.cleanup", role="sdd-cleanup", mode="APPLY", path="old.txt", operation="delete"), "MISSING_HUMAN_APPROVAL"),
        (dict(actor="sdd.implement", role="sdd-implementer", mode="EXECUTE", path="src/app.py", operation="write"), "EMPTY_TASK_ASSIGNMENT"),
        (dict(actor="sdd.constitution", role="sdd-architect", path=".sdd/memory/constitution.md", operation="write"), "MODE_WRITE_VIOLATION"),
        (dict(actor="sdd.implement", role="sdd-implementer", mode="EXECUTE", path="evidence/qa/EVD-1.json", operation="write", has_assignment=True), "EVIDENCE_ISOLATION_VIOLATION"),
        (dict(actor="sdd.architect", role="sdd-architect", mode="APPLY", path="AGENTS.md", operation="write", field="agents_managed_index", human_approved=True), "FIELD_OWNERSHIP_VIOLATION"),
        (dict(actor="sdd.tasks", role="sdd-planner", mode="PLAN", path="specs/001/tasks.json", operation="write", field="research_evidence_verified"), "FIELD_OWNERSHIP_VIOLATION"),
        (dict(actor="sdd.implement", role="sdd-implementer", mode="EXECUTE", path="specs/001/tasks.json", operation="write", field="research_evidence_planning", has_assignment=True), "FIELD_OWNERSHIP_VIOLATION"),
        (dict(actor="sdd.cleanup", role="sdd-cleanup", mode="APPLY", path="src/other.py", operation="delete", human_approved=True, approved_paths=["src/retired.py"]), "OUT_OF_APPROVED_CLEANUP_PLAN"),
    ]
    for kwargs, expected_code in cases:
        res = contract_check.check_ownership(matrix, **kwargs)
        assert res["valid"] is False, (kwargs, res)
        assert expected_code in _violation_codes(res), (kwargs, res)


def test_b2_rejects_forged_evidence_missing_file_and_failed_without_role(project: Path) -> None:
    """B2: Rejects 'trust me', wrong role, nonexistent --evidence, and failed receipt lacking --role/--mode."""
    driver = UnifiedDriver(project, "Check strict B2")
    req = driver.next()["request"]
    ev = project / "ok.txt"
    ev.write_text("ok", encoding="utf-8")
    before = driver.state_path.read_bytes()

    with pytest.raises(HandoffError):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                req["request_id"],
                "completed",
                evidence=[ev.name],
                result={"outcome": "AUDIT"},
                invoked_role=req["role"],
                invoked_mode=req["mode"],
                role_evidence="trust me",
            ),
        )
    with pytest.raises(HandoffError):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                req["request_id"],
                "completed",
                evidence=[ev.name],
                result={"outcome": "AUDIT"},
                invoked_role=req["role"],
                invoked_mode=req["mode"],
                role_evidence=f"harness:codex:sdd-qa:{req['request_id']}:s1",
            ),
        )
    with pytest.raises(HandoffError):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                req["request_id"],
                "failed",
                error="boom",
            ),
        )
    assert driver.state_path.read_bytes() == before

    # Explicit nonexistent --evidence on a require_evidence: true step is rejected
    driver.reply("classify-goal", result={"outcome": "AUDIT"})
    audit_req = driver.next()["request"]
    before_audit = driver.state_path.read_bytes()
    with pytest.raises(HandoffError, match="canonical project-relative"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                audit_req["request_id"],
                "completed",
                evidence=["/nonexistent/x"],
                result={"outcome": "CONVERGED"},
                invoked_role=audit_req["role"],
                invoked_mode=audit_req["mode"],
                role_evidence=f"harness:codex:{audit_req['role']}:{audit_req['request_id']}:s1",
            ),
        )
    with pytest.raises(HandoffError, match="does not exist"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                audit_req["request_id"],
                "completed",
                evidence=["missing-rel.txt"],
                result={"outcome": "CONVERGED"},
                invoked_role=audit_req["role"],
                invoked_mode=audit_req["mode"],
                role_evidence=f"harness:codex:{audit_req['role']}:{audit_req['request_id']}:s1",
            ),
        )
    assert driver.state_path.read_bytes() == before_audit


def test_assignment_fail_closed_natural_sort_and_research_gates(project: Path) -> None:
    tasks_rel = _write_tasks_file(
        project,
        "specs/assign/tasks.md",
        [
            "- [ ] T1000 [FEATURE] Later item | Refs: FR-001 | Depends: none | Done when: later item ok",
            "- [ ] T999 [FEATURE] Earlier item | Refs: FR-001 | Depends: none | Done when: earlier item ok",
        ],
    )
    # 1. Empty authorized_refs fails closed
    empty_auth = contract_check.compute_task_assignment(
        project, tasks_path=tasks_rel, work_kind="DELIVER", authorized_refs=[]
    )
    assert empty_auth["outcome"] == "NO_ASSIGNABLE_TASKS"
    assert "MISSING_AUTHORIZATION_SCOPE" in str(empty_auth)

    # 2. Unknown work_kind fails closed -> BLOCKED
    bad_kind = contract_check.compute_task_assignment(
        project, tasks_path=tasks_rel, work_kind="NONSENSE", authorized_refs=["FR-001"]
    )
    assert bad_kind["valid"] is False and bad_kind["outcome"] == "BLOCKED"

    # 3. Natural numeric sort: T999 before T1000
    ordered = contract_check.compute_task_assignment(
        project, tasks_path=tasks_rel, work_kind="DELIVER", authorized_refs=["FR-001"]
    )
    assert ordered["assigned_tasks"] == ["T999", "T1000"]

    # 4. Checked RESEARCH dep without conclusion blocks dependent; CONDITIONALLY_FEASIBLE blocked unless verified
    res_tasks = _write_tasks_file(
        project,
        "specs/res-gate/tasks.md",
        [
            "- [X] T001 [RESEARCH] Probe A | Mode: TECH | Refs: FR-001 | Depends: none | Done when: done",
            "- [ ] T002 [FEATURE] Use A | Refs: FR-001 | Depends: T001 | Done when: A integrated",
            "- [ ] T003 [FEATURE] Needs T002 | Refs: FR-001 | Depends: T002 | Done when: T002 consumer verified",
            "- [ ] T004 [FEATURE] Finalize after T003 | Refs: FR-001 | Depends: T003 | Done when: T004 finalized",
        ],
    )
    awaiting = contract_check.compute_task_assignment(
        project, tasks_path=res_tasks, work_kind="DELIVER", authorized_refs=["FR-001"]
    )
    assert awaiting["outcome"] == "NO_ASSIGNABLE_TASKS"
    assert any("AWAITING_RESEARCH_CONCLUSION:T001" in v.get("message", "") for v in awaiting.get("excluded_details", [])) or "AWAITING_RESEARCH_CONCLUSION:T001" in json.dumps(awaiting)

    cond_blocked = contract_check.compute_task_assignment(
        project,
        tasks_path=res_tasks,
        work_kind="DELIVER",
        authorized_refs=["FR-001"],
        research_conclusions={"T001": "CONDITIONALLY_FEASIBLE"},
    )
    assert cond_blocked["assigned_tasks"] == []

    cond_ok = contract_check.compute_task_assignment(
        project,
        tasks_path=res_tasks,
        work_kind="DELIVER",
        authorized_refs=["FR-001"],
        research_conclusions={"T001": "CONDITIONALLY_FEASIBLE"},
        verified_research_conditions={"T001": True},
    )
    assert cond_ok["assigned_tasks"] == ["T002", "T003", "T004"]

    capped = contract_check.compute_task_assignment(
        project,
        tasks_path=res_tasks,
        work_kind="DELIVER",
        authorized_refs=["FR-001"],
        research_conclusions={"T001": "CONDITIONALLY_FEASIBLE"},
        verified_research_conditions={"T001": True},
        max_batch=1,
    )
    assert capped["assigned_tasks"] == ["T002"]
    assert {"task_id": "T003", "reason": "DEFERRED_TO_NEXT_BATCH"} in capped["exclusion_reasons"]
    assert {"task_id": "T004", "reason": "DEFERRED_BY_BATCH_PREREQUISITE"} in capped["exclusion_reasons"]


def test_evaluate_cycle_canonical_fingerprint_partial_loop_and_stale_resume_guard(project: Path) -> None:
    c1 = contract_check.evaluate_cycle_state(
        project,
        inputs={
            "primary_outcome": "DELIVER",
            "converge_outcome": "REMEDIATION_SPEC_READY",
            "converge_findings": json.dumps([
                {"finding_id": "F-001", "source_refs": ["FR-001"], "gap_type": "MISSING", "correction_target": "edge"}
            ]),
        },
    )
    c2 = contract_check.evaluate_cycle_state(
        project,
        inputs={
            "primary_outcome": "DELIVER",
            "converge_outcome": "REMEDIATION_SPEC_READY",
            "converge_findings": json.dumps([
                {"finding_id": "F-999", "source_refs": ["FR-001"], "gap_type": "MISSING", "correction_target": "edge"}
            ]),
        },
    )
    assert c1["progress_fingerprint"] == c2["progress_fingerprint"]

    # PARTIAL with remaining unchecked tasks loops back as MORE_TASKS_REMAINING
    tasks_rel = _write_tasks_file(
        project,
        "specs/partial/tasks.md",
        [
            "- [X] T001 [FEATURE] Done | Refs: FR-001 | Depends: none | Done when: ok",
            "- [ ] T002 [FEATURE] Left | Refs: FR-001 | Depends: T001 | Done when: ok",
        ],
    )
    part = contract_check.evaluate_cycle_state(
        project,
        inputs={
            "primary_outcome": "DELIVER",
            "tasks_path": tasks_rel,
            "implement_outcome": "PARTIAL",
            "stage06_ran": True,
        },
    )
    assert part["outcome"] == "MORE_TASKS_REMAINING"

    # Stale resumed_implement_outcome from prior parent request_id is ignored
    stale = contract_check.evaluate_cycle_state(
        project,
        inputs={
            "primary_outcome": "DELIVER",
            "implement_outcome": "COMPLETE",
            "implement_request_id": "req-new",
            "resumed_implement_outcome": "NEEDS_DECISION",
            "resumed_implement_parent_request_id": "req-old",
            "stage06_ran": True,
            "stage07_ran": True,
            "verify_outcome": "DELIVERABLE_READY",
            "converge_outcome": "CONVERGED",
            "handoff_outcome": "READY_FOR_ACCEPTANCE",
        },
    )
    assert stale["outcome"] != "EXIT_TO_UPSTREAM"


def test_e2e_02_spec_only_no_engineering_authorization_or_tasks(project: Path) -> None:
    """E2E-02: Spec-only goal confirms requirements and freezes via review-spec-summary with zero Planner/Implementer calls or auth options."""
    driver = UnifiedDriver(project, "Only clarify member points requirements, do not implement")
    req_gate = driver.reply("classify-goal", result={"outcome": "SPECIFY", "requires_engineering": False})
    assert req_gate["type"] == "gate" and req_gate["gate"]["step_id"] == "confirm-requirements"
    driver.answer("confirm-requirements")
    driver.reply("specify", result={"outcome": "DRAFT_READY", "requires_engineering": False, "prototype_applicability": "NOT_APPLICABLE"})
    gate = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-spec-summary"
    assert "approve-and-authorize" not in gate["gate"]["options"]
    driver.answer("confirm-spec")
    done = driver.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in driver.dispatched_roles()
    assert "sdd-implementer" not in driver.dispatched_roles()


def test_e2e_03_partial_bug_fix_scope_and_e2e_04_readonly_research_qa(project: Path) -> None:
    # E2E-03: approve-partial minimal BUG_FIX with F-001 only
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-E2E03/tasks.md",
        [
            "- [ ] T001 [BUGFIX] Lock on 5th failure | Refs: F-001 | Depends: none | Done when: reg passes",
            "- [ ] T002 [BUGFIX] Unrelated refactor | Refs: F-002 | Depends: none | Done when: reg passes",
        ],
    )
    bug_dec = stage_human_decision(
        project,
        decision_id="DEC-501",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-E2E03",
        version="v1",
        target_files=[tasks_rel],
        included=["F-001"],
        excluded=["F-002"],
        rel_path="decisions/DEC-501-e2e03.json",
    )
    bug = UnifiedDriver(project, "Login fails to lock after 5 attempts; fix minimal scope")
    bug.reply("classify-goal", result={"outcome": "BUG"})
    bug.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001", "F-002"]})
    # QA catches a critical triage gap -> loops back to bug-revise, then PASS goes straight to gate (no checklist ceremony)
    revise_req = bug.reply(
        "qa-bug-spec-review",
        result={"outcome": "CRITICAL_ISSUES", "gap_fingerprint": "missing-repro"},
    )["request"]
    assert revise_req["role"] == "sdd-analyst" and revise_req["step_id"].endswith("bug-revise")
    bug.reply("bug-revise", result={"outcome": "FIX_REQUIRED", "findings": ["F-001", "F-002"]})
    gate = bug.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-bug-triage"
    bug.answer("approve-partial")
    plan_req = bug.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec})["request"]
    # BUG skips redundant pre-task inventory-gaps and goes straight to Planner
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"
    bug.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    impl_req = bug.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["assignment"] == ["T001"]
    assert impl_req["scope"] == ["F-001"]
    # Confirm zero redundant qa-bug-checklist-* or inventory-gaps requests were dispatched
    dispatched_steps = [re.sub(r":\d+$", "", r["step_id"]) for r in bug.dispatched_requests()]
    assert "qa-bug-checklist-design" not in dispatched_steps
    assert "qa-bug-checklist-record" not in dispatched_steps
    assert "inventory-gaps" not in dispatched_steps

    # E2E-04: Read-only RESEARCH conclusion runs qa-readonly-research-review without entering engineering
    ro_res = UnifiedDriver(project, "Read-only feasibility check for local search")
    ro_res.reply("classify-goal", result={"outcome": "RESEARCH"})
    qa_ro = ro_res.reply("research", result={"outcome": "FEASIBLE"})["request"]
    assert qa_ro["step_id"].endswith("qa-readonly-research-review")
    assert qa_ro["role"] == "sdd-qa" and qa_ro["operation"] == "sdd.analyze"
    done = ro_res.reply("qa-readonly-research-review", result={"outcome": "PASS"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in ro_res.dispatched_roles()
    assert "sdd-implementer" not in ro_res.dispatched_roles()


def test_task_review_spec_defect_gap_loop_reentry_and_cleanup_post_apply(project: Path) -> None:
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(description="Main work", done_when="ok"), indent=2) + "\n", encoding="utf-8")

    # 1. TASK_REVIEW CRITICAL_ISSUES with defect_source=SPEC exits to upstream-reentry-gate (does NOT loop Planner)
    d_spec = UnifiedDriver(project, "Deliver hitting spec defect in TASK_REVIEW")
    d_spec.reply("classify-goal", result={"outcome": "DELIVER"})
    d_spec.answer("authorize-delivery")
    d_spec.bind_decision(fx["authorization_path"], "authorize-delivery")
    d_spec.reply("record-authorization", result=fx["auth"])
    d_spec.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    gate = d_spec.reply("qa-task-review", result={"outcome": "CRITICAL_ISSUES", "defect_source": "SPEC"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "upstream-reentry-gate"

    # 2. Full upstream authorize-expanded-scope re-entry loops delivery-lifecycle back through Stage 05 to completion
    expanded_dec = stage_human_decision(
        project,
        decision_id="DEC-602",
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=[
            "specs/001-wrong-char-retry/v1/contract.json",
            "specs/001-wrong-char-retry/v1/prototype.html",
            "specs/001-wrong-char-retry/v1/uat.json",
        ],
        included=fx["auth"]["scope"]["included"],
        prerequisites=["DEC-001"],
        rel_path="decisions/DEC-602-expanded.json",
    )
    d_spec.answer("authorize-expanded-scope")
    d_spec.bind_decision(expanded_dec, "authorize-expanded-scope")
    replan = d_spec.reply(
        "record-expanded-authorization",
        result={
            "outcome": "AUTHORIZED",
            "review_approval_path": fx["review_approval_path"],
            "authorization_path": expanded_dec,
        },
    )
    assert replan["type"] == "request" and replan["request"]["role"] == "sdd-planner"

    # 3. Stage 06 gap-loop: qa-prereq-review + reassign + recursive binding.authorization.parent_request_id
    d_spec.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = d_spec.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    d_spec.reply("implement", result={"outcome": "NEEDS_PREREQUISITES", "affected_tasks": ["T001"], "gap_fingerprint": "g-prereq"})
    d_spec.reply("derive-prerequisites", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "research_tasks": []})
    prereq_qa = d_spec.next()["request"]
    assert prereq_qa["step_id"].endswith("qa-prereq-review")
    resume_req = d_spec.reply("qa-prereq-review", result={"outcome": "PASS"})["request"]
    assert resume_req["step_id"].endswith("resume-implement")
    assert resume_req["authorization"]["parent_request_id"] == impl_req["request_id"]

    # 4. Cleanup post_apply catches out-of-plan edits & BLOCKED settles cleanly
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    (project / "retired.txt").write_text("old\n", encoding="utf-8")
    (project / "keep.txt").write_text("keep\n", encoding="utf-8")
    subprocess.run(["git", "add", "retired.txt", "keep.txt"], cwd=project, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "init"],
        cwd=project,
        check=True,
    )
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project, capture_output=True, text=True, check=True).stdout.strip()
    (project / "keep.txt").write_text("oops modified\n", encoding="utf-8")
    post_res = contract_check.cleanup_plan_check(
        project,
        inputs={"phase": "post_apply", "base_commit": head, "planned_paths": ["retired.txt"]},
    )
    assert post_res["valid"] is False or post_res["outcome"] != "CLEAN"

    # Reset keep.txt and verify cleanup-plan BLOCKED settles cleanly without error
    subprocess.run(["git", "checkout", "--", "keep.txt"], cwd=project, check=True)
    cl_blocked = UnifiedDriver(project, "Clean blocked path")
    cl_blocked.reply("classify-goal", result={"outcome": "CLEANUP"})
    done_cl = cl_blocked.reply("cleanup-plan", result={"outcome": "BLOCKED", "summary": "dirty tree"})
    assert done_cl["type"] == "done" and done_cl["status"] == "completed"


def test_inventory_gaps_scope_expansion_routes_to_upstream_reentry_gate(project: Path) -> None:
    """Pre-task inventory SCOPE_EXPANSION_REQUIRED must evaluate to EXIT_TO_UPSTREAM and hit upstream-reentry-gate."""
    # Direct validator positive & negative cases
    pos = contract_check.evaluate_cycle_state(
        project,
        inputs={
            "work_kind": "DELIVER",
            "engineering_ran": True,
            "planning_outcome": "SCOPE_EXPANSION_REQUIRED",
        },
    )
    assert pos["outcome"] == "EXIT_TO_UPSTREAM"

    neg = contract_check.evaluate_cycle_state(
        project,
        inputs={
            "work_kind": "DELIVER",
            "engineering_ran": True,
            "planning_outcome": "BLOCKED",
        },
    )
    assert neg["outcome"] == "BLOCKED"

    # End-to-end unified workflow: Planner tasks -> SCOPE_EXPANSION_REQUIRED skips Stages 06-07 and pauses at gate
    fx = stage_deliver_exit(project)
    driver = UnifiedDriver(project, "Deliver needing pre-task scope expansion")
    driver.reply("classify-goal", result={"outcome": "DELIVER"})
    driver.answer("authorize-delivery")
    driver.bind_decision(fx["authorization_path"], "authorize-delivery")
    driver.reply("record-authorization", result=fx["auth"])
    gate = driver.reply("tasks", result={"outcome": "SCOPE_EXPANSION_REQUIRED"})
    assert gate["type"] == "gate"
    assert gate["gate"]["step_id"] == "upstream-reentry-gate"
    assert "sdd-implementer" not in driver.dispatched_roles()
