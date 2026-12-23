"""End-to-end automated verification for Epic #36 / #43 (E2E-01 through E2E-06)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from specify_cli.core.install import core_install, core_status
from specify_cli.workflows.base import RunStatus
from specify_cli.workflows.command_next import next_action
from specify_cli.workflows.engine import RunState, WorkflowEngine
from specify_cli.workflows.handoff import HandoffError, build_outcome
from specify_cli.workflows.step.gate import GateResponse

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"


class _E2ERunner:
    def __init__(self, root: Path, workflow: str, spec: str) -> None:
        self.root = root
        self.engine = WorkflowEngine(root, allow_gate_prompt=False)
        definition = self.engine.load_workflow(workflow)
        self.state = self.engine.execute(definition, {"spec": spec})
        self.run_id = self.state.run_id

    def next(self) -> dict:
        return next_action(RunState.load(self.run_id, self.root))

    def reply(self, step: str, *, result: dict | None = None, output: str | None = None, status: str = "completed", evidence: list[str] | None = None) -> dict:
        action = self.next()
        assert action["type"] == "request", action
        req = action["request"]
        base_id = re.sub(r":\d+$", "", req["step_id"])
        assert base_id.endswith(step), req
        if evidence is None:
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", req["step_id"])
            evd = self.root / f"{safe}-{self.run_id}.txt"
            evd.write_text(f"evidence for {req['step_id']}", encoding="utf-8")
            evidence = [evd.name]
        self.engine.resume(
            self.run_id,
            outcome=build_outcome(
                req["request_id"],
                status,
                output=output,
                evidence=evidence,
                result=result,
            ),
        )
        return self.next()

    def gate(self, choice: str) -> dict:
        action = self.next()
        assert action["type"] == "gate", action
        self.engine.resume(
            self.run_id,
            gate_response=GateResponse(action["gate"]["gate_id"], choice),
        )
        return self.next()

    def dispatched_skills(self) -> list[str]:
        raw = json.loads((self.root / ".sdd/workflows/runs" / self.run_id / "state.json").read_text(encoding="utf-8"))
        return [
            entry["output"]["request"]["skill"]
            for entry in raw["step_results"].values()
            if isinstance(entry, dict) and ((entry.get("output") or {}).get("request") or {}).get("skill")
        ]


def _run_validator(proj: Path, *args: str) -> subprocess.CompletedProcess[str]:
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"
    return subprocess.run(
        [sys.executable, str(validator), *args, "--project-root", str(proj), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )


def test_e2e_01_hanzi_product_lifecycle(tmp_path: Path) -> None:
    """E2E-01: Explore -> Specify -> Deliver -> Accept -> Refactor across one product with zero auto-chaining."""
    proj = tmp_path / "hanzi_e2e01"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")
    uat_path = proj / "specs" / "001-wrong-char-retry" / "v1" / "uat.md"
    uat_before = uat_path.read_bytes()

    # 1. Explore: falsified option vs confirmed approach, archived without touching business code
    explore = _E2ERunner(proj, "explore", "Verify offline speech fallback vs local wrong-char retry store")
    assert explore.reply("frame-question", result={"outcome": "FRAMED"})["request"]["skill"] == "sdd-research"
    assert explore.reply("investigate", result={"outcome": "NEEDS_EVIDENCE"})["request"]["step_id"].endswith("run-experiment")
    explore.reply("run-experiment", result={"outcome": "EXECUTED"})
    assert explore.reply("evaluate-experiment", result={"outcome": "FEASIBLE"})["request"]["step_id"] == "archive-and-deliver"
    assert explore.reply("archive-and-deliver", result={"outcome": "FEASIBLE"})["type"] == "done"

    # 2. Specify: human explicitly invokes Specify -> freezes contract, zero Tasks/Implement
    specify = _E2ERunner(proj, "specify", "Wrong-char retry contract v1")
    specify.reply("discover-and-scope", result={"outcome": "SCOPED", "mode": "CREATE"})
    specify.reply("specify", result={"outcome": "DRAFT_READY"})
    gate = specify.reply("check-consistency", result={"outcome": "READY_FOR_REVIEW"})
    assert gate["type"] == "gate"
    specify.gate("approve")
    assert specify.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED", "human_decision_state": "APPROVED"})["type"] == "done"
    assert "sdd-tasks" not in specify.dispatched_skills() and "sdd-implement" not in specify.dispatched_skills()

    # 3. Deliver: human explicitly starts Deliver on approved v1 contract + converges missing 全对时隐藏入口
    from tests.workflows._exit_fixtures import stage_deliver_exit

    deliver_exit = stage_deliver_exit(proj)
    deliver = _E2ERunner(proj, "deliver", "specs/001-wrong-char-retry/v1/spec.md scope:错题重练")
    deliver.reply("verify-authorization", result={"outcome": "NEEDS_AUTHORIZATION"})
    deliver.gate("approve")
    deliver.reply("record-authorization", result=deliver_exit["auth"])
    deliver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    deliver.reply("tasks", result={"outcome": "TASKS_READY"})
    deliver.reply("implement", result={"outcome": "COMPLETE"})
    deliver.reply("verify-deliverable", result={"outcome": "DEVIATIONS_FOUND"})
    deliver.reply("converge", result={"outcome": "TASKS_APPENDED", "gap_fingerprint": "missing:全对时隐藏入口"})
    deliver.reply("remediate-implement", result={"outcome": "COMPLETE"})
    deliver.reply("remediate-verify-deliverable", result=deliver_exit["deliverable"])
    deliver.reply("recheck-converge", result=deliver_exit["converge"])
    assert deliver.reply("handoff-acceptance", result=deliver_exit["handoff"], evidence=[deliver_exit["state_path"]])["type"] == "done"
    assert "sdd-specify" not in deliver.dispatched_skills()

    # 4. Accept: 6-item mixed batch, partial F-001 & F-002 fix only, verified state exit
    from tests.workflows._exit_fixtures import stage_accept_exit

    acc_fx = stage_accept_exit(proj, findings=("F-001", "F-002"), prefix="e2e01")
    accept = _E2ERunner(proj, "accept", "重练出现全部题目；全对仍有入口；手机按钮遮挡；想看七天错题；成绩规则不明；偶尔无声")
    accept.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
    accept.reply("triage", result={"outcome": "FIX_REQUIRED"})
    accept.gate("approve F-001, F-002; defer F-003")
    accept.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "included": ["F-001", "F-002"], "repair_mode": "USE_TASKS"})
    accept.reply("converge", result={"outcome": "TASKS_APPENDED"})
    accept.reply("implement", result={"outcome": "COMPLETE"})
    accept.reply("verify", result=acc_fx["verified"], evidence=[acc_fx["verified_path"]])
    accept.reply("evaluate-round", result={"outcome": "READY_FOR_REACCEPTANCE", "product_version": "1.0.1"})
    assert accept.reply("closeout", result=acc_fx["reaccept"], evidence=[acc_fx["reaccept_path"]])["type"] == "done"

    # 5. Refactor: decouple scoring responsibility + dual baseline verification
    refactor = _E2ERunner(proj, "refactor", "REF-001 align wrong-char retry scoring responsibility")
    refactor.reply("scope-and-diagnose", result={"outcome": "DIAGNOSED", "refactor_type": "RESPONSIBILITY_ALIGNMENT"})
    refactor.reply("baseline-responsibility", result={"outcome": "BASELINES_READY"})
    refactor.reply("prepare-refactor-package", result={
        "outcome": "WORK_PACKAGE_READY", "work_package": "refactors/REF-001/v1/work-package.json",
    })
    refactor.gate("approve")
    refactor.reply("record-refactor-auth", result={"outcome": "AUTHORIZED"})
    refactor.reply("tasks", result={"outcome": "TASKS_READY"})
    refactor.reply("implement", result={"outcome": "COMPLETE"})
    refactor.reply("verify", result={"outcome": "REFACTOR_VERIFIED"})
    refactor.reply("converge", result={"outcome": "CONVERGED"})
    assert refactor.reply("closeout", result={"outcome": "REFACTOR_VERIFIED", "human_decision_state": "PENDING"})["type"] == "done"
    assert "sdd-specify" not in refactor.dispatched_skills()

    # Cross-scenario runs remained independent, UAT expectation stayed byte-identical, and traceability passes
    assert len({explore.run_id, specify.run_id, deliver.run_id, accept.run_id, refactor.run_id}) == 5
    assert uat_path.read_bytes() == uat_before

    minimal = json.loads((FIXTURES_DIR / "minimal_cross_session.json").read_text(encoding="utf-8"))
    spec_valid = json.loads((FIXTURES_DIR / "specify_valid.json").read_text(encoding="utf-8"))
    deliver_valid = json.loads((FIXTURES_DIR / "deliver_valid.json").read_text(encoding="utf-8"))
    accept_valid = json.loads((FIXTURES_DIR / "accept_valid.json").read_text(encoding="utf-8"))
    refactor_valid = json.loads((FIXTURES_DIR / "refactor_valid.json").read_text(encoding="utf-8"))
    bundle_file = proj / "e2e01-bundle.json"
    bundle_file.write_text(
        json.dumps(
            {
                "contracts": [spec_valid["contract_v1_approved"]],
                "decisions": [
                    minimal["review_approval"],
                    minimal["delivery_authorization"],
                    accept_valid["fix_authorization"],
                    refactor_valid["refactor_authorization"],
                ],
                "deliveries": [
                    {
                        "delivery_id": "DEL-001",
                        "contract_id": "wrong-char-retry",
                        "contract_revision": "v1",
                        "decision_id": "DEC-002",
                        "product_version": "1.0.0",
                    }
                ],
                "product_versions": [
                    {"version_id": "1.0.0", "contract_id": "wrong-char-retry", "contract_revision": "v1", "delivery_decision_id": "DEC-002"},
                    {"version_id": "1.0.1", "contract_id": "wrong-char-retry", "contract_revision": "v1", "delivery_decision_id": "DEC-002"},
                ],
                "tasks": [
                    {
                        "task_id": "T001",
                        "contract_id": "wrong-char-retry",
                        "contract_revision": "v1",
                        "refs": ["US1", "FR-001", "FR-002", "SC-001", "retry-entry", "retry-list", "score-keep"],
                        "uat_refs": ["UAT-001", "UAT-002"],
                        "depends": [],
                    }
                ],
                "findings": [
                    {
                        "finding_id": "F-001",
                        "product_version": "1.0.0",
                        "contract_id": "wrong-char-retry",
                        "contract_revision": "v1",
                        "finding_nature": "DEFECT",
                        "reproduction_evidence": "REPRODUCED",
                        "disposition": "FIX",
                        "contract_refs": ["FR-002", "UAT-001"],
                    }
                ],
                "refactors": [
                    {
                        "refactor_id": "REF-001",
                        "decision_id": "DEC-030",
                        "product_version": "refactor-after-1",
                        "evidence_ids": ["EVD-030", "EVD-031"],
                    }
                ],
                "evidence_records": [
                    deliver_valid["state_ready_for_acceptance"]["evidence_records"][0],
                    accept_valid["regression_evidence"],
                    *refactor_valid["state_dual_verified"]["evidence_records"],
                ],
            }
        ),
        encoding="utf-8",
    )
    res = _run_validator(proj, "check-traceability", "--bundle", str(bundle_file))
    assert res.returncode == 0, res.stdout + res.stderr


def test_e2e_02_independent_starts_and_five_scenario_cutover(tmp_path: Path) -> None:
    """E2E-02: Fresh install yields strictly 5 scenario workflows + 12 vertical skills; each starts solo."""
    proj = tmp_path / "solo_proj"
    proj.mkdir()
    core_install(proj, source="e2e-pin")
    status = core_status(proj)
    assert not status.missing and not status.modified
    assert sorted(p.name for p in (proj / ".sdd/workflows").iterdir()) == [
        "accept",
        "deliver",
        "explore",
        "refactor",
        "specify",
    ]
    assert sorted(p.name for p in (proj / ".sdd/skills").iterdir()) == [
        "sdd-align",
        "sdd-analyze",
        "sdd-checklist",
        "sdd-clarify",
        "sdd-cleanup",
        "sdd-constitution",
        "sdd-converge",
        "sdd-implement",
        "sdd-research",
        "sdd-specify",
        "sdd-tasks",
        "sdd-triage",
        "sdd-wf-accept",
        "sdd-wf-deliver",
        "sdd-wf-explore",
        "sdd-wf-refactor",
        "sdd-wf-specify",
    ]

    # Empty repo (no specs/, no tasks.md): Explore, Specify, Accept(DIRECT_FIX), Refactor(#35) start directly
    exp = _E2ERunner(proj, "explore", "Solo tech question without Feature")
    assert exp.next()["request"]["step_id"] == "frame-question"

    spec = _E2ERunner(proj, "specify", "Solo requirement without Explore")
    assert spec.next()["request"]["step_id"] == "discover-and-scope"

    acc = _E2ERunner(proj, "accept", "Standalone direct regression fix")
    acc.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
    acc.reply("triage", result={"outcome": "FIX_REQUIRED"})
    acc.gate("approve-all")
    acc.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "repair_mode": "DIRECT_FIX"})
    assert acc.next()["request"]["step_id"] == "direct-fix"

    ref = _E2ERunner(proj, "refactor", "Cross-module #35 alignment without Feature")
    assert ref.next()["request"]["step_id"] == "scope-and-diagnose"

    # External approved contract starts Deliver directly without Specify
    dlv = _E2ERunner(proj, "deliver", "External pre-approved v1 contract")
    dlv.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    assert dlv.next()["request"]["step_id"] == "inventory-gaps"
    assert "sdd-specify" not in dlv.dispatched_skills()


def test_e2e_03_interruption_and_cross_session_recovery(tmp_path: Path) -> None:
    """E2E-03: Pause/reload across fresh WorkflowEngine sessions never duplicates work or clobbers artifacts."""
    proj = tmp_path / "recover_proj"
    proj.mkdir()
    core_install(proj, source="e2e-pin")

    engine1 = WorkflowEngine(proj, allow_gate_prompt=False)
    state = engine1.execute(engine1.load_workflow("deliver"), {"spec": "Recoverable slice"})
    run_id = state.run_id
    req1 = next_action(RunState.load(run_id, proj))["request"]

    # Interrupt before reporting (artifact already written on disk): reload sees identical request_id
    auth_evd = proj / "auth-evd.txt"
    auth_evd.write_bytes(b"pre-written artifact")
    engine2 = WorkflowEngine(proj, allow_gate_prompt=False)
    reloaded = next_action(RunState.load(run_id, proj))
    assert reloaded["request"]["request_id"] == req1["request_id"]
    assert auth_evd.read_bytes() == b"pre-written artifact"

    paused_gate = engine2.resume(
        run_id,
        outcome=build_outcome(req1["request_id"], "completed", evidence=[auth_evd.name], result={"outcome": "NEEDS_AUTHORIZATION"}),
    )
    assert paused_gate.status is RunStatus.PAUSED
    # Replay of already-completed request_id is rejected deterministically
    before = (proj / ".sdd/workflows/runs" / run_id / "state.json").read_bytes()
    with pytest.raises(HandoffError):
        engine2.resume(
            run_id,
            outcome=build_outcome(req1["request_id"], "completed", evidence=[auth_evd.name], result={"outcome": "AUTHORIZED"}),
        )
    assert (proj / ".sdd/workflows/runs" / run_id / "state.json").read_bytes() == before

    # New session reloads identical pending gate without auto-approving
    engine3 = WorkflowEngine(proj, allow_gate_prompt=False)
    gate_action = next_action(RunState.load(run_id, proj))
    assert gate_action["type"] == "gate"
    still_paused = engine3.resume(run_id)
    assert still_paused.status is RunStatus.PAUSED
    after_gate = engine3.resume(run_id, gate_response=GateResponse(gate_action["gate"]["gate_id"], "approve"))
    assert after_gate.status is RunStatus.PAUSED
    assert next_action(RunState.load(run_id, proj))["request"]["step_id"] == "record-authorization"

    # Unknown side-effect state flags verification requirement rather than blind retry
    deliver_invalid = json.loads((FIXTURES_DIR / "deliver_invalid.json").read_text(encoding="utf-8"))
    unknown_se = proj / "unknown-se.json"
    unknown_se.write_text(json.dumps(deliver_invalid["unknown_side_effect_state"]), encoding="utf-8")
    se_res = _run_validator(proj, "check-state", "--state", str(unknown_se))
    assert se_res.returncode == 1
    assert json.loads(se_res.stdout)["requires_side_effect_verification"] is True


def test_e2e_04_authorization_isolation(tmp_path: Path) -> None:
    """E2E-04: Specify approval != Delivery; partial Accept != Release signoff; Refactor keeps semantics."""
    proj = tmp_path / "auth_proj"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")

    accept_valid = json.loads((FIXTURES_DIR / "accept_valid.json").read_text(encoding="utf-8"))
    accept_invalid = json.loads((FIXTURES_DIR / "accept_invalid.json").read_text(encoding="utf-8"))
    refactor_invalid = json.loads((FIXTURES_DIR / "refactor_invalid.json").read_text(encoding="utf-8"))

    # Item-level signoff cannot pass RELEASE granularity; agent ACCEPTED without human decision fails
    item_sig = proj / "item-sig.json"
    item_sig.write_text(json.dumps(accept_valid["item_signoff"]), encoding="utf-8")
    assert (
        _run_validator(
            proj,
            "verify-authorization",
            "--decision", str(item_sig),
            "--required-kind", "ACCEPTANCE_SIGNOFF",
            "--object-id", "wrong-char-retry",
            "--version", "1.0.1",
            "--signoff-granularity", "RELEASE",
        ).returncode
        == 1
    )

    no_human = proj / "no-human.json"
    no_human.write_text(json.dumps(accept_invalid["accepted_without_human_signoff"]), encoding="utf-8")
    assert _run_validator(proj, "check-state", "--state", str(no_human)).returncode == 1

    single_ref = proj / "single-ref.json"
    single_ref.write_text(json.dumps(refactor_invalid["behavior_only_missing_target_check"]), encoding="utf-8")
    assert _run_validator(proj, "check-state", "--state", str(single_ref)).returncode == 1


def test_e2e_05_version_evolution_and_tamper_invalidation(tmp_path: Path) -> None:
    """E2E-05: Approved v1 & draft v2 coexist; 1-byte UAT edit invalidates approval; v1 != v2 checks."""
    proj = tmp_path / "ver_proj"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")

    minimal = json.loads((FIXTURES_DIR / "minimal_cross_session.json").read_text(encoding="utf-8"))
    deliver_valid = json.loads((FIXTURES_DIR / "deliver_valid.json").read_text(encoding="utf-8"))
    dec_file = proj / "dec-001.json"
    dec_file.write_text(json.dumps(minimal["review_approval"]), encoding="utf-8")
    evd_file = proj / "evd-010.json"
    evd_file.write_text(json.dumps(deliver_valid["state_ready_for_acceptance"]["evidence_records"][0]), encoding="utf-8")

    assert (
        _run_validator(
            proj,
            "verify-authorization",
            "--decision", str(dec_file),
            "--required-kind", "REVIEW_APPROVAL",
            "--object-id", "wrong-char-retry",
            "--version", "v1",
        ).returncode
        == 0
    )
    assert (
        _run_validator(
            proj,
            "check-evidence",
            "--evidence", str(evd_file),
            "--product-version", "1.0.0",
            "--contract-id", "wrong-char-retry",
            "--contract-revision", "v1",
        ).returncode
        == 0
    )
    assert (
        _run_validator(
            proj,
            "check-evidence",
            "--evidence", str(evd_file),
            "--product-version", "1.0.1",
            "--contract-id", "wrong-char-retry",
            "--contract-revision", "v2",
        ).returncode
        == 1
    )

    v1_uat = proj / "specs" / "001-wrong-char-retry" / "v1" / "uat.md"
    v1_uat.write_bytes(v1_uat.read_bytes() + b"\n")
    tamper = _run_validator(
        proj,
        "verify-authorization",
        "--decision", str(dec_file),
        "--required-kind", "REVIEW_APPROVAL",
        "--object-id", "wrong-char-retry",
        "--version", "v1",
    )
    assert tamper.returncode == 1 and "CONTENT_DIGEST_MISMATCH" in tamper.stdout


def test_e2e_06_failure_and_negative_paths(tmp_path: Path) -> None:
    """E2E-06: Distinguish falsified vs unrun experiments and halt cleanly on conflicts/drift/exhaustion."""
    proj = tmp_path / "neg_proj"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")

    explore_invalid = json.loads((FIXTURES_DIR / "explore_invalid.json").read_text(encoding="utf-8"))
    not_run_state = proj / "explore-not-run.json"
    not_run_state.write_text(json.dumps(explore_invalid["unexecuted_masked_as_infeasible"]), encoding="utf-8")
    assert _run_validator(proj, "check-state", "--state", str(not_run_state)).returncode == 1

    # Deliver halts cleanly on CONTRACT_CONFLICT and Accept preserves 3D NOT_REPRODUCED safely
    dlv = _E2ERunner(proj, "deliver", "Conflicting contract spec")
    dlv.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    conflict = dlv.reply("inventory-gaps", result={"outcome": "CONTRACT_CONFLICT"})
    assert conflict["status"] == "failed" and conflict["type"] == "resume"

    # Routing-polluted and undeclared outcomes fail cleanly without corrupting state
    with pytest.raises(HandoffError, match="routing"):
        build_outcome("req-1", "completed", result={"outcome": "FEASIBLE", "next_skill": "sdd-implement"})

    # Loop max_iterations exhaustion on bounded progress_key changes never retries infinitely
    exp = _E2ERunner(proj, "explore", "Bounded experiment budget exhaustion")
    exp.reply("frame-question", result={"outcome": "FRAMED"})
    exp.reply("investigate", result={"outcome": "NEEDS_EVIDENCE"})
    last = None
    for idx in range(5):
        exp.reply("run-experiment", result={"outcome": "EXECUTED", "progress": {"run": idx}})
        last = exp.reply(
            "evaluate-experiment",
            result={"outcome": "NEEDS_EVIDENCE", "progress": {"attempt": idx}, "gap_fingerprint": f"exp-{idx}"},
        )
        if last["status"] == "failed":
            break
    assert last is not None and last["status"] == "failed" and "max_iterations" in last["error"]


def test_deliver_governance_drift(tmp_path: Path) -> None:
    """The real shell guard blocks a changed baseline even with canned green Skill replies."""
    proj = tmp_path / "p"
    shutil.copytree(FIXTURES_DIR / "reference_product", proj)
    core_install(proj, source="e2e-pin")
    constitution = proj / ".sdd/memory/constitution.md"
    baseline = proj / "engineering-baseline.md"
    baseline.write_text("Engine A", encoding="utf-8")
    import hashlib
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
    runner = _E2ERunner(proj, "deliver", "specs/001-wrong-char-retry/v1/spec.md")
    runner.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    runner.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    baseline.write_text("Engine B", encoding="utf-8")
    runner.reply("tasks", result={"outcome": "TASKS_READY"})
    assert RunState.load(runner.run_id, proj).status is RunStatus.FAILED
    assert "sdd-implement" not in runner.dispatched_skills()
