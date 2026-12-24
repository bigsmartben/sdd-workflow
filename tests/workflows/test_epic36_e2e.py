"""End-to-end automated verification for Epic #36 / #43 on the v2.0 unified role-based sdd workflow (#84)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install, core_status
from sdd_workflow.workflows.base import RunStatus
from sdd_workflow.workflows.command_next import next_action
from sdd_workflow.workflows.engine import RunState, WorkflowEngine
from sdd_workflow.workflows.handoff import HandoffError, build_outcome
from sdd_workflow.workflows.step.gate import GateResponse
from tests.workflows._exit_fixtures import (
    bind_decision_to_gate,
    get_test_gate_authority,
    stage_accept_exit,
    stage_deliver_exit,
    stage_human_decision,
    stage_research_auth_pair,
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"


def _write_tasks(
    root: Path,
    rel_path: str,
    checked: bool = False,
    *,
    task_type: str = "FEATURE",
    refs: str = "FR-001, F-001, REF-001, EXP-001",
) -> str:
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json, make_tasks_json

    if rel_path.endswith(".md"):
        rel_path = rel_path[:-3] + ".json"
    kind = "feature"
    if rel_path.startswith("tests/explore/"):
        kind = "explore"
    elif rel_path.startswith("bugs/"):
        kind = "bug"
    elif rel_path.startswith("refactors/"):
        kind = "refactor"
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    if rel_path == "specs/001-wrong-char-retry/v1/tasks.json":
        doc = make_deliver_exit_tasks_json(status="COMPLETED" if checked else "PENDING", description="Work item", done_when="verified")
    else:
        doc = make_tasks_json(
            [
                {
                    "task_id": "T001",
                    "task_type": task_type,
                    "description": "Work item",
                    "refs": [r.strip() for r in refs.split(",") if r.strip()],
                    "done_when": "verified",
                    "status": "COMPLETED" if checked else "PENDING",
                }
            ],
            kind=kind,
        )
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return rel_path


def _write_evd(
    root: Path,
    rel_path: str,
    *,
    evidence_id: str,
    evidence_kind: str,
    target_refs: list[str],
    product_version: str = "1.0.0",
    object_kind: str = "task",
    object_id: str = "T001",
    method_kind: str = "automated_test",
    source_digests: dict[str, str] | None = None,
    demo_runnable: bool | None = None,
    artifacts: list[str] | None = None,
    before_after: dict | None = None,
    test_asset: dict | None = None,
) -> str:
    actual: dict = {"summary": f"{evidence_kind} passed", "metrics": {}, "artifacts": list(artifacts or [])}
    if demo_runnable is not None:
        actual["demo_runnable"] = demo_runnable
    if before_after is not None:
        actual["before_after"] = before_after
    doc: dict = {
        "schema_version": "1.0",
        "evidence_id": evidence_id,
        "evidence_kind": evidence_kind,
        "subject": {"object_kind": object_kind, "object_id": object_id, "target_refs": target_refs},
        "version_binding": {
            "product_version": {"version_id": product_version},
            "contract_ref": None,
            "source_digests": dict(source_digests or {}),
        },
        "environment": {
            "os": "Ubuntu 24.04",
            "runtime": "Python 3.12",
            "deployment_target": "local",
            "data_profile": "synthetic",
            "contains_sensitive_data": False,
        },
        "input": {"summary": "fixture", "sample_refs": [], "parameters": {}},
        "method": {"kind": method_kind, "command_or_steps": "pytest", "reproducible": True},
        "recorded_at": "2026-12-23T00:00:00Z",
        "execution_status": "PASSED",
        "actual_result": actual,
        "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implementer"},
    }
    if test_asset is not None:
        doc["test_asset"] = test_asset
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return rel_path


class _E2ERunner:
    def __init__(self, root: Path, goal: str) -> None:
        self.root = root
        self.authority = get_test_gate_authority()
        self.engine = WorkflowEngine(
            root,
            allow_gate_prompt=False,
            gate_trust_anchor=self.authority.trust_anchor,
        )
        definition = self.engine.load_workflow("sdd")
        self.state = self.engine.execute(definition, {"goal": goal})
        self.run_id = self.state.run_id
        self.last_gate: dict | None = None

    def next(self) -> dict:
        return next_action(RunState.load(self.run_id, self.root))

    def reply(
        self,
        step: str,
        *,
        result: dict | None = None,
        output: str | None = None,
        status: str = "completed",
        evidence: list[str] | None = None,
    ) -> dict:
        action = self.next()
        assert action["type"] == "request", action
        req = action["request"]
        base_id = re.sub(r":\d+$", "", req["step_id"]).split(":")[-1]
        assert base_id == step, f"Expected {step}, got {req['step_id']}"
        if isinstance(result, dict):
            from tests.workflows.test_unified_sdd_workflow import (
                _legacy_build_qa_coverage_report,
                _legacy_materialize_stage_artifact,
            )

            result = _legacy_materialize_stage_artifact(self.root, self.run_id, base_id, result)
            if (
                base_id in {"qa-spec-review", "qa-research-spec-review", "qa-refactor-review", "qa-bug-spec-review", "upstream-qa-spec-review"}
                and result.get("outcome") in {"PASS", "ISSUES_FOUND"}
                and "qa_coverage_report" not in result
                and "independent_domains" not in result
                and "coverage_items" not in result
            ):
                result = dict(result)
                result["qa_coverage_report"] = _legacy_build_qa_coverage_report(self.root, self.run_id, base_id)
        if evidence is None:
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", req["step_id"])
            evd = self.root / f"{safe}-{self.run_id}.txt"
            evd.write_text(f"evidence for {req['step_id']}", encoding="utf-8")
            evidence = [evd.name]
        if req["kind"] == "command":
            outcome = build_outcome(
                req["request_id"],
                status,
                output=output,
                evidence=evidence,
                result=result,
                invoked_role=req["role"],
                invoked_mode=req["mode"],
                role_evidence=f"native:{req['role']}:{req['request_id']}",
            )
        else:
            outcome = build_outcome(
                req["request_id"],
                status,
                output=output,
                evidence=evidence,
                result=result,
            )
        self.engine.resume(self.run_id, outcome=outcome)
        return self.next()

    def gate(self, choice: str) -> dict:
        action = self.next()
        assert action["type"] == "gate", action
        gate = action["gate"]
        self.last_gate = gate
        source = (
            self.authority.attest(self.root, self.run_id, gate, choice)["attestation_path"]
            if gate.get("require_provenance")
            else None
        )
        self.engine.resume(
            self.run_id,
            gate_response=GateResponse(gate["gate_id"], choice, source=source),
        )
        return self.next()

    def dispatched_requests(self) -> list[dict]:
        raw = json.loads((self.root / ".sdd/workflows/runs" / self.run_id / "state.json").read_text(encoding="utf-8"))
        return [
            entry["output"]["request"]
            for entry in raw["step_results"].values()
            if isinstance(entry, dict) and isinstance((entry.get("output") or {}).get("request"), dict)
        ]

    def dispatched_roles(self) -> list[str]:
        return [req["role"] for req in self.dispatched_requests() if req.get("role")]


def _run_validator(proj: Path, *args: str) -> subprocess.CompletedProcess[str]:
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"
    return subprocess.run(
        [sys.executable, str(validator), *args, "--project-root", str(proj), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )


def test_e2e_01_hanzi_product_lifecycle(tmp_path: Path) -> None:
    """E2E-01: All five upstream goals run independently through unified v2.0 sdd with zero auto-chaining."""
    proj = tmp_path / "hanzi_e2e01"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")
    uat_path = proj / "specs" / "001-wrong-char-retry" / "v1" / "uat.json"
    uat_before = uat_path.read_bytes()

    # 1. RESEARCH / EXPERIMENT (DEMO)
    exp_dir = "tests/explore/EXP-001-e2e"
    exp_tasks = _write_tasks(proj, f"{exp_dir}/tasks.json", checked=False, task_type="DEMO", refs="EXP-001")
    (proj / exp_dir / "probe.py").write_text("print('ok')\n", encoding="utf-8")
    exp_evd = _write_evd(
        proj, f"{exp_dir}/EVD-501.json", evidence_id="EVD-501", evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-001", "T001"], object_kind="experiment", object_id="EXP-001",
        method_kind="demo_execution", demo_runnable=True, artifacts=[f"{exp_dir}/probe.py"],
        test_asset={"test_id": "EXP-001", "asset_path": f"{exp_dir}/probe.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []},
    )
    explore = _E2ERunner(proj, "Verify offline speech fallback vs local wrong-char retry store")
    explore.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})
    explore.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir})
    explore.reply("qa-research-checklist-design", result={"outcome": "CHECKLIST_READY"})
    explore.reply("qa-research-spec-review", result={"outcome": "PASS"})
    explore.reply("qa-research-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    explore.gate("approve")
    exp_review, exp_dec = stage_research_auth_pair(
        proj,
        review_id="DEC-100",
        auth_id="DEC-101",
        object_id="EXP-001",
        version="v1",
        target_files=[f"{exp_dir}/tasks.json"],
        included=["EXP-001"],
        review_rel_path="decisions/DEC-100-research-review.json",
        auth_rel_path="decisions/DEC-101-research.json",
    )
    explore.reply(
        "record-research-auth",
        result={
            "outcome": "AUTHORIZED",
            "review_approval_path": exp_review,
            "authorization_path": exp_dec,
        },
    )
    explore.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": exp_tasks, "work_kind": "EXPERIMENT", "explore_dir": exp_dir})
    explore.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks(proj, exp_tasks, checked=True, task_type="DEMO", refs="EXP-001")
    explore.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/probe.py", exp_evd], "evidence_records": [exp_evd]})
    explore.reply("verify-experiment", result={"outcome": "DELIVERABLE_READY"})
    explore.reply("converge-experiment", result={"outcome": "CONVERGED"})
    explore.reply("evaluate-experiment", result={"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/probe.py", exp_evd]}, evidence=[exp_evd])
    assert explore.reply("archive-experiment", result={"outcome": "FEASIBLE"})["type"] == "done"

    # 2. SPECIFY (spec-only: Requirement Confirmation -> Spec/Prototype Review -> Freeze; zero delivery auth or tasks)
    specify = _E2ERunner(proj, "Wrong-char retry contract v1")
    specify.reply("classify-goal", result={"outcome": "SPECIFY", "context_kind": "feature", "requires_engineering": False})
    specify.gate("confirm-requirements")
    specify.reply("specify", result={"outcome": "DRAFT_READY", "requires_engineering": False, "prototype_applicability": "REQUIRED", "prototype_path": "specs/001-wrong-char-retry/v1/prototype.html"})
    specify.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    specify.reply("qa-spec-review", result={"outcome": "PASS"})
    specify.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    specify.gate("confirm-prototype")
    assert specify.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED", "human_decision_state": "APPROVED"})["type"] == "done"
    assert "sdd-planner" not in specify.dispatched_roles() and "sdd-implementer" not in specify.dispatched_roles()

    # 3. DELIVER
    deliver_exit = stage_deliver_exit(proj)
    deliv_tasks = _write_tasks(proj, "specs/001-wrong-char-retry/v1/tasks.json", checked=False)
    deliver = _E2ERunner(proj, "Deliver specs/001-wrong-char-retry/v1/contract.json")
    deliver.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    deliver.gate("authorize-delivery")
    assert deliver.last_gate is not None
    bind_decision_to_gate(proj, deliver_exit["authorization_path"], deliver.last_gate, "authorize-delivery", run_id=deliver.run_id)
    deliver.reply("record-authorization", result=deliver_exit["auth"])
    deliver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    deliver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": deliv_tasks, "work_kind": "DELIVER"})
    deliver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks(proj, deliv_tasks, checked=True)
    deliv_evd = _write_evd(proj, "specs/001-wrong-char-retry/v1/EVD-502.json", evidence_id="EVD-502", evidence_kind="REGRESSION_CHECK", target_refs=["FR-001", "T001"])
    deliver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [deliv_evd]})
    deliver.reply("verify-deliverable", result=deliver_exit["deliverable"])
    deliver.reply("converge", result=deliver_exit["converge"])
    assert deliver.reply("handoff-acceptance", result=deliver_exit["handoff"], evidence=[deliver_exit["state_path"]])["type"] == "done"
    assert not any(req.get("operation") == "sdd.specify" and req.get("mode") == "AUTHOR" for req in deliver.dispatched_requests())

    # 4. ACCEPT (with live engineering exit prerequisite, bug repair, and fresh-version re-acceptance)
    acc_fx = stage_accept_exit(proj, findings=("F-001",), product_version="1.0.1", signoff_key="item_signoff", prefix="e2e01")
    prepare_100 = {
        "outcome": "CONTRACT_UAT",
        "product_version": "1.0.0",
        "contract_id": "wrong-char-retry",
        "contract_revision": "v1",
        "engineering_exit_path": deliver_exit["state_path"],
    }
    bug_tasks = _write_tasks(proj, "bugs/BUG-E2E/tasks.json", checked=False, task_type="BUGFIX", refs="F-001")
    bug_dec = stage_human_decision(
        proj,
        decision_id="DEC-102",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-E2E",
        version="v1",
        target_files=[bug_tasks],
        included=["F-001"],
        rel_path="decisions/DEC-102-fix.json",
    )
    accept = _E2ERunner(proj, "Accept wrong-char-retry@v1")
    accept.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature"})
    accept.reply("prepare-acceptance", result=prepare_100)
    accept.reply("present-uat-scenarios", result={"outcome": "SCENARIOS_READY"})
    accept.gate("report-deviations")
    accept.reply("record-uat-feedback", result={"outcome": "DEVIATIONS_FOUND"})
    assert accept.next()["request"]["operation"] == "sdd.bug"
    accept.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    accept.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    accept.gate("approve-all")
    accept.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec})
    accept.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": bug_tasks, "work_kind": "BUG_FIX"})
    accept.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks(proj, bug_tasks, checked=True, task_type="BUGFIX", refs="F-001")
    bug_evd = _write_evd(
        proj, "bugs/BUG-E2E/EVD-503.json", evidence_id="EVD-503", evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"], product_version="1.0.1", object_kind="finding", object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    accept.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1", "evidence_records": [bug_evd]})
    accept.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    accept.reply("converge", result={"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})
    accept.reply(
        "handoff-acceptance",
        result={**acc_fx["verified"], "product_version": "1.0.1", "engineering_exit_path": acc_fx["engineering_exit_path"]},
        evidence=[acc_fx["verified_path"]],
    )
    # Round 2 re-acceptance on fresh build 1.0.1
    accept.reply("prepare-acceptance", result=acc_fx["prepare"])
    accept.reply("present-uat-scenarios", result={"outcome": "SCENARIOS_READY"})
    accept.gate("pass-batch")
    accept.reply("record-uat-feedback", result={"outcome": "NO_DEVIATIONS"})
    accept.gate("signoff-item UAT-001 exclude UAT-002")
    accept.reply("record-signoff", result=acc_fx["record_signoff"])
    assert accept.reply("closeout-accept", result=acc_fx["accepted"], evidence=[acc_fx["accepted_path"]])["type"] == "done"

    # 5. REFACTOR
    src_file = proj / "src" / "hanzi_practice" / "retry.py"
    src_digest = "sha256:" + hashlib.sha256(src_file.read_bytes()).hexdigest()
    ref_evd1 = _write_evd(proj, "refactors/REF-001/v1/EVD-504.json", evidence_id="EVD-504", evidence_kind="BEHAVIOR_BASELINE", target_refs=["REF-001", "T001"], object_kind="refactor_scope", object_id="REF-001", source_digests={"src/hanzi_practice/retry.py": src_digest})
    ref_evd2 = _write_evd(proj, "refactors/REF-001/v1/EVD-505.json", evidence_id="EVD-505", evidence_kind="REFACTOR_TARGET_CHECK", target_refs=["REF-001", "T001"], object_kind="refactor_scope", object_id="REF-001", method_kind="architecture_check", source_digests={"src/hanzi_practice/retry.py": src_digest})
    ref_state_rel = "refactors/REF-001/v1/closeout.json"
    (proj / ref_state_rel).write_text(json.dumps({
        "scenario": "sdd", "execution_status": "completed", "product_version": "1.0.0", "human_decision_state": "PENDING",
        "evidence_records": [json.loads((proj / ref_evd1).read_text("utf-8")), json.loads((proj / ref_evd2).read_text("utf-8"))],
        "domain_result": {"outcome": "REFACTOR_VERIFIED", "scope": {"object_id": "REF-001", "contract_revision": "v1", "included": ["src/hanzi_practice/retry.py"], "excluded": []}, "evidence_refs": ["EVD-504", "EVD-505"], "human_decision_state": "PENDING"},
    }), encoding="utf-8")
    ref_tasks = _write_tasks(proj, "refactors/REF-001/v1/tasks.json", checked=False, task_type="REFACTOR", refs="REF-001")
    ref_dec = stage_human_decision(
        proj,
        decision_id="DEC-103",
        decision_kind="REFACTOR_AUTHORIZATION",
        object_kind="refactor_proposal",
        object_id="REF-001",
        version="v1",
        target_files=[ref_tasks],
        included=["REF-001"],
        rel_path="decisions/DEC-103-refactor.json",
    )
    refactor = _E2ERunner(proj, "REF-001 align wrong-char retry scoring responsibility")
    refactor.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})
    refactor.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001"})
    refactor.reply("qa-refactor-checklist-design", result={"outcome": "CHECKLIST_READY"})
    refactor.reply("qa-refactor-review", result={"outcome": "PASS"})
    refactor.reply("qa-refactor-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    refactor.gate("approve")
    refactor.reply("record-refactor-auth", result={"outcome": "AUTHORIZED", "authorization_path": ref_dec})
    refactor.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    refactor.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": ref_tasks, "work_kind": "REFACTOR"})
    refactor.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks(proj, ref_tasks, checked=True, task_type="REFACTOR", refs="REF-001")
    refactor.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ref_evd1, ref_evd2]})
    refactor.reply("verify-refactor-baselines", result={"outcome": "REFACTOR_VERIFIED"})
    refactor.reply("converge-refactor", result={"outcome": "CONVERGED"})
    assert refactor.reply("closeout-refactor", result={"outcome": "REFACTOR_VERIFIED", "state_path": ref_state_rel}, evidence=[ref_state_rel])["type"] == "done"
    assert not any(req.get("operation") == "sdd.specify" and req.get("mode") == "AUTHOR" for req in refactor.dispatched_requests())

    assert len({explore.run_id, specify.run_id, deliver.run_id, accept.run_id, refactor.run_id}) == 5
    assert uat_path.read_bytes() == uat_before


def test_e2e_02_fresh_install_yields_single_skill_six_roles_and_fourteen_commands(tmp_path: Path) -> None:
    proj = tmp_path / "solo_proj"
    proj.mkdir()
    core_install(proj, source="e2e-pin")
    status = core_status(proj)
    assert not status.missing and not status.modified
    assert [p.name for p in (proj / ".sdd/workflows").iterdir() if p.name != "runs"] == ["sdd"]
    assert sorted(p.name for p in (proj / ".sdd/skills").iterdir()) == ["sdd-workflow"]
    assert sorted(p.stem for p in (proj / ".sdd/roles").glob("*.md")) == [
        "sdd-analyst",
        "sdd-architect",
        "sdd-cleanup",
        "sdd-implementer",
        "sdd-planner",
        "sdd-qa",
    ]
    assert sorted(p.stem for p in (proj / ".sdd/commands").glob("*.md")) == [
        "align",
        "analyze",
        "architect",
        "bug",
        "checklist",
        "clarify",
        "cleanup",
        "constitution",
        "converge",
        "implement",
        "refactor",
        "research",
        "specify",
        "tasks",
    ]


def test_e2e_03_interruption_and_cross_session_recovery(tmp_path: Path) -> None:
    proj = tmp_path / "recover_proj"
    proj.mkdir()
    core_install(proj, source="e2e-pin")

    engine1 = WorkflowEngine(proj, allow_gate_prompt=False)
    state = engine1.execute(engine1.load_workflow("sdd"), {"goal": "Recoverable slice"})
    run_id = state.run_id
    req1 = next_action(RunState.load(run_id, proj))["request"]

    evd = proj / "auth-evd.txt"
    evd.write_bytes(b"pre-written artifact")
    engine2 = WorkflowEngine(proj, allow_gate_prompt=False)
    assert next_action(RunState.load(run_id, proj))["request"]["request_id"] == req1["request_id"]
    engine2.resume(
        run_id,
        outcome=build_outcome(
            req1["request_id"],
            "completed",
            evidence=[evd.name],
            result={"outcome": "DELIVER"},
            invoked_role=req1["role"],
            invoked_mode=req1["mode"],
            role_evidence=f"native:{req1['role']}:{req1['request_id']}",
        ),
    )

    # Deterministic verify-authorization ran and paused at authorize-delivery gate
    gate_action = next_action(RunState.load(run_id, proj))
    assert gate_action["type"] == "gate" and gate_action["gate"]["step_id"] == "authorize-delivery"

    before = (proj / ".sdd/workflows/runs" / run_id / "state.json").read_bytes()
    with pytest.raises(HandoffError):
        engine2.resume(
            run_id,
            outcome=build_outcome(
                req1["request_id"],
                "completed",
                evidence=[evd.name],
                result={"outcome": "AUTHORIZED"},
                invoked_role=req1["role"],
                invoked_mode=req1["mode"],
                role_evidence=f"native:{req1['role']}:{req1['request_id']}",
            ),
        )
    assert (proj / ".sdd/workflows/runs" / run_id / "state.json").read_bytes() == before

    authority = get_test_gate_authority()
    engine3 = WorkflowEngine(
        proj,
        allow_gate_prompt=False,
        gate_trust_anchor=authority.trust_anchor,
    )
    assert engine3.resume(run_id).status is RunStatus.PAUSED
    att = authority.attest(proj, run_id, gate_action["gate"], "authorize-delivery")
    after_gate = engine3.resume(
        run_id,
        gate_response=GateResponse(
            gate_action["gate"]["gate_id"],
            "authorize-delivery",
            source=att["attestation_path"],
        ),
    )
    assert after_gate.status is RunStatus.PAUSED
    assert next_action(RunState.load(run_id, proj))["request"]["step_id"].split(":")[-1] == "record-authorization"


def test_e2e_04_authorization_isolation(tmp_path: Path) -> None:
    proj = tmp_path / "auth_proj"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")

    accept_valid = json.loads((FIXTURES_DIR / "accept_valid.json").read_text(encoding="utf-8"))
    accept_invalid = json.loads((FIXTURES_DIR / "accept_invalid.json").read_text(encoding="utf-8"))
    refactor_invalid = json.loads((FIXTURES_DIR / "refactor_invalid.json").read_text(encoding="utf-8"))

    item_sig = proj / "item-sig.json"
    item_sig.write_text(json.dumps(accept_valid["item_signoff"]), encoding="utf-8")
    assert _run_validator(
        proj, "verify-authorization", "--decision", str(item_sig),
        "--required-kind", "ACCEPTANCE_SIGNOFF", "--object-id", "wrong-char-retry",
        "--version", "1.0.1", "--signoff-granularity", "RELEASE",
    ).returncode == 1

    no_human = proj / "no-human.json"
    no_human.write_text(json.dumps(accept_invalid["accepted_without_human_signoff"]), encoding="utf-8")
    assert _run_validator(proj, "check-state", "--state", str(no_human)).returncode == 1

    single_ref = proj / "single-ref.json"
    single_ref.write_text(json.dumps(refactor_invalid["behavior_only_missing_target_check"]), encoding="utf-8")
    assert _run_validator(proj, "check-state", "--state", str(single_ref)).returncode == 1


def test_e2e_05_version_evolution_and_tamper_invalidation(tmp_path: Path) -> None:
    proj = tmp_path / "ver_proj"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")

    minimal = json.loads((FIXTURES_DIR / "minimal_cross_session.json").read_text(encoding="utf-8"))
    deliver_valid = json.loads((FIXTURES_DIR / "deliver_valid.json").read_text(encoding="utf-8"))
    dec_file = proj / "dec-001.json"
    dec_file.write_text(json.dumps(minimal["review_approval"]), encoding="utf-8")
    evd_file = proj / "evd-010.json"
    evd_file.write_text(json.dumps(deliver_valid["state_ready_for_acceptance"]["evidence_records"][0]), encoding="utf-8")

    assert _run_validator(proj, "verify-authorization", "--decision", str(dec_file), "--required-kind", "REVIEW_APPROVAL", "--object-id", "wrong-char-retry", "--version", "v1").returncode == 0
    assert _run_validator(proj, "check-evidence", "--evidence", str(evd_file), "--product-version", "1.0.0", "--contract-id", "wrong-char-retry", "--contract-revision", "v1").returncode == 0
    assert _run_validator(proj, "check-evidence", "--evidence", str(evd_file), "--product-version", "1.0.1", "--contract-id", "wrong-char-retry", "--contract-revision", "v2").returncode == 1

    v1_uat = proj / "specs" / "001-wrong-char-retry" / "v1" / "uat.json"
    v1_uat.write_bytes(v1_uat.read_bytes() + b"\n")
    tamper = _run_validator(proj, "verify-authorization", "--decision", str(dec_file), "--required-kind", "REVIEW_APPROVAL", "--object-id", "wrong-char-retry", "--version", "v1")
    assert tamper.returncode == 1 and "CONTENT_DIGEST_MISMATCH" in tamper.stdout


def test_e2e_06_failure_and_negative_paths(tmp_path: Path) -> None:
    proj = tmp_path / "neg_proj"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")

    explore_invalid = json.loads((FIXTURES_DIR / "explore_invalid.json").read_text(encoding="utf-8"))
    not_run_state = proj / "explore-not-run.json"
    not_run_state.write_text(json.dumps(explore_invalid["unexecuted_masked_as_infeasible"]), encoding="utf-8")
    assert _run_validator(proj, "check-state", "--state", str(not_run_state)).returncode == 1

    dlv_fx = stage_deliver_exit(proj, state_name="neg-dlv-state.json")
    dlv = _E2ERunner(proj, "Conflicting contract spec")
    dlv.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    dlv.gate("authorize-delivery")
    assert dlv.last_gate is not None
    bind_decision_to_gate(proj, dlv_fx["authorization_path"], dlv.last_gate, "authorize-delivery", run_id=dlv.run_id)
    dlv.reply("record-authorization", result=dlv_fx["auth"])
    # CONTRACT_CONFLICT exits engineering loop cleanly to outside upstream-reentry-gate!
    conflict = dlv.reply("inventory-gaps", result={"outcome": "CONTRACT_CONFLICT"})
    assert conflict["type"] == "gate" and conflict["gate"]["step_id"] == "upstream-reentry-gate"

    with pytest.raises(HandoffError, match="routing"):
        build_outcome("req-1", "completed", result={"outcome": "FEASIBLE", "next_role": "sdd-implementer"})


def test_deliver_governance_drift(tmp_path: Path) -> None:
    """The built-in validate step blocks a changed engineering governance baseline and exits cleanly."""
    proj = tmp_path / "p"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")
    constitution = proj / ".sdd/memory/constitution.md"
    baseline = proj / "engineering-baseline.md"
    baseline.write_text("Engine A", encoding="utf-8")
    digest = "sha256:" + hashlib.sha256(baseline.read_bytes()).hexdigest()
    record = {
        "schema_version": "1.0", "decision_id": "DEC-001",
        "decision_kind": "GOVERNANCE_DECISION", "verdict": "APPROVE",
        "actor": {"actor_id": "owner", "actor_kind": "human", "role": "owner"},
        "source": {"channel": "interactive_session", "trust_level": "verified_human", "reference": "test"},
        "target": {"object_kind": "constitution", "object_id": "engine", "version": "1",
                   "content_digests": {"engineering-baseline.md": digest}},
        "scope": {"included": ["ALL"], "excluded": []},
        "decided_at": "2026-01-01T00:00:00Z",
    }
    (proj / "DEC-001.json").write_text(json.dumps(record), encoding="utf-8")
    constitution.write_text("# Constitution\n## Approved Engineering Decisions\n- Decision: `DEC-001.json`\n", encoding="utf-8")
    dlv_fx = stage_deliver_exit(proj, state_name="gov-dlv-state.json")
    tasks_rel = _write_tasks(proj, "specs/001-wrong-char-retry/v1/tasks.json", checked=False)
    e2e = _E2ERunner(proj, "Deliver specs/001-wrong-char-retry/v1/contract.json")
    e2e.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    e2e.gate("authorize-delivery")
    assert e2e.last_gate is not None
    bind_decision_to_gate(proj, dlv_fx["authorization_path"], e2e.last_gate, "authorize-delivery", run_id=e2e.run_id)
    e2e.reply("record-authorization", result=dlv_fx["auth"])
    e2e.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    e2e.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    baseline.write_text("Engine B", encoding="utf-8")
    gate = e2e.reply("qa-task-review", result={"outcome": "PASS"})
    assert "sdd-implementer" not in e2e.dispatched_roles()
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "upstream-reentry-gate"
    assert "GOVERNANCE_DRIFT" in gate["gate"]["message"]
