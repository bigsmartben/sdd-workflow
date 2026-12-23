"""End-to-end orchestration and regression tests for the unified workflows/sdd/workflow.yml."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
import yaml

from specify_cli.core.install import core_install
from specify_cli.workflows.command_next import next_action
from specify_cli.workflows.engine import RunState, WorkflowDefinition, WorkflowEngine, validate_workflow
from specify_cli.workflows.handoff import build_outcome
from specify_cli.workflows.step.gate import GateResponse
from specify_cli.workflows.step.validate import ALLOWED_CHECKS
from tests.workflows._exit_fixtures import stage_deliver_exit

REPO_ROOT = Path(__file__).resolve().parents[2]
SDD_WORKFLOW_PATH = REPO_ROOT / "workflows" / "sdd" / "workflow.yml"


def _all_steps(steps):
    for step in steps:
        yield step
        for key in ("steps", "then", "else"):
            if isinstance(step.get(key), list):
                yield from _all_steps(step[key])
        for branch in (step.get("cases") or {}).values():
            yield from _all_steps(branch or [])


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _write_tasks_file(root: Path, rel_path: str, task_lines: list[str]) -> str:
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "# Tasks\n\n## Tasks\n\n" + "\n".join(task_lines) + "\n"
    path.write_text(content, encoding="utf-8")
    return rel_path


def _write_task_evidence(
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
    before_after: dict | None = None,
    test_asset: dict | None = None,
    artifacts: list[str] | None = None,
) -> str:
    actual_result: dict = {
        "summary": f"{evidence_kind} passed",
        "metrics": {},
        "artifacts": list(artifacts or []),
    }
    if demo_runnable is not None:
        actual_result["demo_runnable"] = demo_runnable
    if before_after is not None:
        actual_result["before_after"] = before_after
    doc: dict = {
        "schema_version": "1.0",
        "evidence_id": evidence_id,
        "evidence_kind": evidence_kind,
        "subject": {
            "object_kind": object_kind,
            "object_id": object_id,
            "target_refs": target_refs,
        },
        "version_binding": {
            "product_version": {"version_id": product_version},
            "contract_ref": None,
            "source_digests": dict(source_digests or {}),
        },
        "environment": {
            "os": "Windows 11",
            "runtime": "Python 3.14",
            "deployment_target": "local",
            "data_profile": "synthetic",
            "contains_sensitive_data": False,
        },
        "input": {"summary": "fixture input", "sample_refs": [], "parameters": {}},
        "method": {"kind": method_kind, "command_or_steps": "pytest", "reproducible": True},
        "recorded_at": "2026-12-23T00:00:00Z",
        "execution_status": "PASSED",
        "actual_result": actual_result,
        "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implement"},
    }
    if test_asset is not None:
        doc["test_asset"] = test_asset
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return rel_path


def _stage_refactor_closeout(root: Path, *, ref_id: str = "REF-001", version: str = "v1") -> tuple[str, dict, list[str]]:
    pkg_dir = root / "refactors" / ref_id / version
    pkg_dir.mkdir(parents=True, exist_ok=True)
    target = root / "src" / "app.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("VALUE = 1\n", encoding="utf-8")
    src_digest = _sha256_file(target)

    ev_files = {}
    ev_paths = []
    for ev_id, kind in (("EVD-101", "BEHAVIOR_BASELINE"), ("EVD-102", "REFACTOR_TARGET_CHECK")):
        ev_rel = f"refactors/{ref_id}/{version}/{ev_id}.json"
        _write_task_evidence(
            root,
            ev_rel,
            evidence_id=ev_id,
            evidence_kind=kind,
            target_refs=[ref_id, "T001"],
            product_version="1.0.0",
            object_kind="refactor_scope",
            object_id=ref_id,
            method_kind="architecture_check" if kind == "REFACTOR_TARGET_CHECK" else "automated_test",
            source_digests={"src/app.py": src_digest},
        )
        ev_files[kind] = json.loads((root / ev_rel).read_text(encoding="utf-8"))
        ev_paths.append(ev_rel)

    state_rel = f"refactors/{ref_id}/{version}/closeout.json"
    state_doc = {
        "scenario": "refactor",
        "execution_status": "completed",
        "product_version": "1.0.0",
        "human_decision_state": "PENDING",
        "evidence_records": [ev_files["BEHAVIOR_BASELINE"], ev_files["REFACTOR_TARGET_CHECK"]],
        "domain_result": {
            "outcome": "REFACTOR_VERIFIED",
            "scope": {
                "object_id": ref_id,
                "contract_revision": version,
                "included": ["src/app.py"],
                "excluded": [],
            },
            "evidence_refs": ["EVD-101", "EVD-102"],
            "human_decision_state": "PENDING",
        },
    }
    (root / state_rel).write_text(json.dumps(state_doc), encoding="utf-8")
    return state_rel, {"outcome": "REFACTOR_VERIFIED", "state_path": state_rel}, ev_paths


class UnifiedDriver:
    def __init__(self, root: Path, goal: str = "test goal"):
        self.root = root
        definition = WorkflowDefinition.from_yaml(SDD_WORKFLOW_PATH)
        assert validate_workflow(definition) == []
        state = self.engine().execute(definition, {"goal": goal})
        self.run = state.run_id
        self.state_path = state.runs_dir / "state.json"

    def engine(self) -> WorkflowEngine:
        return WorkflowEngine(self.root, allow_gate_prompt=False)

    def next(self) -> dict:
        return next_action(RunState.load(self.run, self.root))

    def reply(self, step: str, *, result: dict, evidence: list[str] | None = None, status: str = "completed") -> dict:
        action = self.next()
        assert action["type"] == "request", f"Expected request for {step}, got {action}"
        request = action["request"]
        normalized_id = re.sub(r":\d+$", "", request["step_id"]).split(":")[-1]
        assert normalized_id == step, f"Expected step {step}, got {request['step_id']}"
        if evidence is None:
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", request["step_id"])
            ev_name = f".evd-{safe}.txt"
            (self.root / ev_name).write_text(f"fixture for {step}", encoding="utf-8")
            evidence = [ev_name]
        self.engine().resume(
            self.run,
            outcome=build_outcome(request["request_id"], status, evidence=evidence, result=result),
        )
        return self.next()

    def answer(self, option: str) -> dict:
        action = self.next()
        assert action["type"] == "gate", f"Expected gate, got {action}"
        gate_id = action["gate"]["gate_id"]
        self.engine().resume(self.run, gate_response=GateResponse(gate_id, option))
        return self.next()

    def dispatched_skills(self) -> list[str]:
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        out = []
        for entry in state["step_results"].values():
            if isinstance(entry, dict):
                skill = entry.get("output", {}).get("request", {}).get("skill")
                if skill:
                    out.append(skill)
        return out


@pytest.fixture
def project(tmp_path: Path) -> Path:
    core_install(tmp_path, source="test-pin")
    return tmp_path


def test_unified_sdd_workflow_structural_invariants() -> None:
    text = SDD_WORKFLOW_PATH.read_text(encoding="utf-8")
    raw = yaml.safe_load(text)
    definition = WorkflowDefinition.from_string(text)

    assert validate_workflow(definition) == []
    assert raw["workflow"]["id"] == "sdd"
    assert raw["workflow"]["entry_input"] == "goal"
    assert raw["workflow"]["entry_skill"] == "sdd-workflow"
    assert set(raw["inputs"]) == {"goal"}
    assert "spec" not in raw["inputs"]
    assert "DIRECT_FIX" not in text
    assert "speckit.triage" not in text

    all_steps = list(_all_steps(raw["steps"]))
    by_id = {s["id"]: s for s in all_steps if "id" in s}

    assert all(s.get("type") != "shell" for s in all_steps), "workflows/sdd/workflow.yml must contain zero shell steps"
    for required_id in ("specify", "review-spec", "authorize-delivery", "tasks", "implement", "converge", "research", "refactor", "bug"):
        assert required_id in by_id, f"Missing required step id {required_id}"

    for s in all_steps:
        if s.get("type") == "validate":
            assert s["check"] in ALLOWED_CHECKS, f"Unallowlisted validate check {s['check']!r}"


def test_unified_sdd_specify_approves_without_tasks_or_implement(project: Path) -> None:
    driver = UnifiedDriver(project, "Define wrong-char retry spec v1")
    assert driver.reply("classify-goal", result={"outcome": "SPECIFY", "context_kind": "feature"})["request"]["skill"] == "sdd-specify"
    assert driver.reply("specify", result={"outcome": "DRAFT_READY"})["request"]["step_id"].startswith("check-consistency")
    gate = driver.reply("check-consistency", result={"outcome": "READY_FOR_REVIEW"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-spec"
    assert driver.answer("approve")["request"]["step_id"].startswith("finalize-review")
    done = driver.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED", "human_decision_state": "APPROVED"})
    assert done["type"] == "done" and done["status"] == "completed"
    skills = driver.dispatched_skills()
    assert "sdd-specify" in skills
    assert "sdd-tasks" not in skills
    assert "sdd-implement" not in skills


def test_unified_sdd_research_experiment_runs_unified_loop_and_validates_isolation(project: Path) -> None:
    exp_dir = "tests/explore/EXP-001-demo"
    tasks_rel = _write_tasks_file(
        project,
        f"{exp_dir}/tasks.md",
        ["- [ ] T001 [DEMO] Build isolated probe | Refs: EXP-001 | Depends: none | Done when: probe runs"],
    )
    (project / exp_dir / "probe.py").write_text("print('ok')\n", encoding="utf-8")
    ev_rel = _write_task_evidence(
        project,
        f"{exp_dir}/EVD-001.json",
        evidence_id="EVD-001",
        evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-001", "T001"],
        object_kind="experiment",
        object_id="EXP-001",
        method_kind="demo_execution",
        demo_runnable=True,
        artifacts=[f"{exp_dir}/probe.py"],
        test_asset={
            "test_id": "EXP-001",
            "asset_path": f"{exp_dir}/probe.py",
            "lifecycle_state": "EXPERIMENTAL",
            "ci_discovery": "excluded",
            "reverse_imports": [],
        },
    )

    driver = UnifiedDriver(project, "Run isolated speech API demo")
    assert driver.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})["request"]["skill"] == "sdd-research"
    assert driver.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir})["request"]["skill"] == "sdd-tasks"
    assert driver.reply("tasks", result={"outcome": "TASKS_READY"})["request"]["step_id"].startswith("assign-tasks")
    assert driver.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T001"],
            "excluded_tasks": [],
            "work_kind": "EXPERIMENT",
            "explore_dir": exp_dir,
        },
    )["request"]["skill"] == "sdd-implement"

    # Mark task complete as sdd-implement would
    _write_tasks_file(
        project,
        f"{exp_dir}/tasks.md",
        ["- [X] T001 [DEMO] Build isolated probe | Refs: EXP-001 | Depends: none | Done when: probe runs"],
    )
    next_req = driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "written_paths": [f"{exp_dir}/probe.py", ev_rel],
            "evidence_records": [ev_rel],
        },
    )
    assert next_req["request"]["step_id"].startswith("evaluate-experiment")
    assert driver.reply(
        "evaluate-experiment",
        result={"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/probe.py", ev_rel]},
        evidence=[ev_rel],
    )["request"]["step_id"].startswith("archive-experiment")
    assert driver.reply("archive-experiment", result={"outcome": "FEASIBLE"})["request"]["step_id"].startswith("evaluate-cycle")
    done = driver.reply("evaluate-cycle", result={"outcome": "FEASIBLE", "round": 1, "progress": {"step": "done"}})
    assert done["type"] == "done" and done["status"] == "completed"
    assert not (project / ".sdd" / "feature.json").exists()


def test_unified_sdd_deliver_reuses_contract_and_passes_validate_exit(project: Path) -> None:
    fx = stage_deliver_exit(project)
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-wrong-char-retry/v1/tasks.md",
        ["- [ ] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes"],
    )
    driver = UnifiedDriver(project, "Deliver specs/001-wrong-char-retry/v1")
    driver.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    gate = driver.reply("verify-authorization", result={"outcome": "NEEDS_AUTHORIZATION", "summary": "Need approval"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "authorize-delivery"
    driver.answer("approve")
    driver.reply("record-authorization", result=fx["auth"])
    assert driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})["request"]["skill"] == "sdd-tasks"
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    driver.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T001"],
            "excluded_tasks": [],
            "work_kind": "DELIVER",
        },
    )
    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-201.json",
        evidence_id="EVD-201",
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
    assert driver.reply("converge", result=fx["converge"])["request"]["step_id"].startswith("handoff-acceptance")
    driver.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    done = driver.reply("evaluate-cycle", result={"outcome": "READY_FOR_ACCEPTANCE", "round": 1, "progress": {"step": "done"}})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-specify" not in driver.dispatched_skills()


def test_unified_sdd_refactor_passes_dual_baseline_exit(project: Path) -> None:
    closeout_rel, closeout_res, ev_paths = _stage_refactor_closeout(project)
    tasks_rel = _write_tasks_file(
        project,
        "refactors/REF-001/v1/tasks.md",
        ["- [ ] T001 [REFACTOR] Align module | Refs: REF-001 | Depends: none | Done when: baselines hold"],
    )
    driver = UnifiedDriver(project, "Refactor src/app.py responsibility")
    assert driver.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})["request"]["skill"] == "sdd-refactor"
    gate = driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-refactor-plan"
    driver.answer("approve")
    assert driver.reply("record-refactor-auth", result={"outcome": "AUTHORIZED", "refactor_id": "REF-001"})["request"]["skill"] == "sdd-tasks"
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    driver.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T001"],
            "excluded_tasks": [],
            "work_kind": "REFACTOR",
        },
    )
    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [REFACTOR] Align module | Refs: REF-001 | Depends: none | Done when: baselines hold"],
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "evidence_records": ev_paths,
        },
    )
    driver.reply("verify-refactor-baselines", result={"outcome": "REFACTOR_VERIFIED"})
    driver.reply("converge-refactor", result={"outcome": "CONVERGED"})
    driver.reply("closeout-refactor", result=closeout_res, evidence=[closeout_rel])
    done = driver.reply("evaluate-cycle", result={"outcome": "REFACTOR_VERIFIED", "round": 1, "progress": {"step": "done"}})
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_standalone_bug_and_converge_remediation_loop(project: Path) -> None:
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-001/tasks.md",
        [
            "- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes",
            "- [ ] T002 [BUGFIX] Excluded task | Refs: F-002 | Depends: none | Done when: deferred",
        ],
    )
    driver = UnifiedDriver(project, "Fix crash F-001")
    assert driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})["request"]["skill"] == "sdd-bug"
    gate = driver.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    assert gate["type"] == "gate"
    driver.answer("approve-partial")
    assert driver.reply(
        "record-fix-authorization",
        result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "excluded": ["F-002"]},
    )["request"]["skill"] == "sdd-tasks"
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    driver.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T001"],
            "excluded_tasks": ["T002"],
            "work_kind": "BUG_FIX",
        },
    )
    # Pause/resume inside gap-loop preserves assigned/excluded/completed tasks
    gap_gate = driver.reply(
        "implement",
        result={"outcome": "NEEDS_DECISION", "question": "Confirm guard?", "completed_tasks": []},
    )
    assert gap_gate["type"] == "gate"
    resumed = driver.answer("approve")
    assert resumed["request"]["skill"] == "sdd-implement"
    assert '"assigned_tasks": ["T001"]' in resumed["request"]["args"]
    assert '"excluded_tasks": ["T002"]' in resumed["request"]["args"]
    _write_tasks_file(
        project,
        tasks_rel,
        [
            "- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes",
            "- [ ] T002 [BUGFIX] Excluded task | Refs: F-002 | Depends: none | Done when: deferred",
        ],
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-001/EVD-301.json",
        evidence_id="EVD-301",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    driver.reply(
        "resume-implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.1",
            "evidence_records": [ev_rel],
        },
    )
    driver.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    # Converge emits REMEDIATION_SPEC_READY (never edits tasks.md) -> loops via evaluate-cycle to Tasks -> Implement
    driver.reply("converge", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "gap-1"})
    remed_tasks = driver.reply(
        "evaluate-cycle",
        result={"outcome": "REMEDIATION_REQUIRED", "round": 1, "progress": {"step": "remediate"}, "gap_fingerprint": "gap-1"},
    )
    assert remed_tasks["request"]["skill"] == "sdd-tasks"
    assert not (project / ".sdd" / "feature.json").exists()


def test_unified_sdd_converge_standalone_and_empty_assignment_blocked(project: Path) -> None:
    # Standalone Converge read-only CONVERGED completes directly without Tasks/Implement
    conv = UnifiedDriver(project, "Audit current build read-only")
    assert conv.reply("classify-goal", result={"outcome": "CONVERGE", "context_kind": "feature"})["request"]["skill"] == "sdd-converge"
    conv.reply("converge-standalone", result={"outcome": "CONVERGED"})
    done = conv.reply("evaluate-cycle", result={"outcome": "CONVERGED", "round": 1, "progress": {"step": "done"}})
    assert done["type"] == "done"
    assert "sdd-tasks" not in conv.dispatched_skills()
    assert "sdd-implement" not in conv.dispatched_skills()

    # Empty task assignment fails deterministically at validate-task-assignment
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-002/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: test passes"],
    )
    empty = UnifiedDriver(project, "Fix F-001")
    empty.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    empty.reply("bug", result={"outcome": "FIX_REQUIRED"})
    empty.answer("approve-all")
    empty.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED"})
    empty.reply("tasks", result={"outcome": "TASKS_READY"})
    failed = empty.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": [],
            "excluded_tasks": ["T001"],
            "work_kind": "BUG_FIX",
        },
    )
    assert failed["status"] == "failed"
    assert "EMPTY_TASK_SELECTION" in failed["error"]


def test_unified_sdd_deliver_remediation_round_two_still_runs_deliver_exit(project: Path) -> None:
    """Bug A regression: round-2 REMEDIATION_REQUIRED must still execute validate-deliver-exit."""
    fx = stage_deliver_exit(project)
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-wrong-char-retry/v1/tasks.md",
        ["- [ ] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes"],
    )
    driver = UnifiedDriver(project, "Deliver specs/001-wrong-char-retry/v1 with remediation")
    driver.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    driver.reply("verify-authorization", result=fx["auth"])
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    driver.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T001"],
            "excluded_tasks": [],
            "work_kind": "DELIVER",
        },
    )
    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-202.json",
        evidence_id="EVD-202",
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
    driver.reply("converge", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "r1-gap"})
    # Round 2 loops straight back into engineering-loop (deliver-phase evaluates false)
    assert (
        driver.reply(
            "evaluate-cycle",
            result={
                "outcome": "REMEDIATION_REQUIRED",
                "round": 1,
                "progress": {"step": "r1"},
                "gap_fingerprint": "r1-gap",
            },
        )["request"]["skill"]
        == "sdd-tasks"
    )
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    driver.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T001"],
            "excluded_tasks": [],
            "work_kind": "REMEDIATION",
        },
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
    driver.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    done = driver.reply(
        "evaluate-cycle",
        result={"outcome": "READY_FOR_ACCEPTANCE", "round": 2, "progress": {"step": "r2-done"}},
    )
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(
        re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-deliver-exit"
        and rec.get("status") == "completed"
        for sid, rec in step_results.items()
    ), f"validate-deliver-exit was skipped on round 2: {sorted(step_results)}"


def test_unified_sdd_accept_entry_blocks_missing_engineering_exit(project: Path) -> None:
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1")
    driver.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature"})
    halted = driver.reply(
        "prepare-acceptance",
        result={
            "outcome": "CONTRACT_UAT",
            "product_version": "1.0.1",
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
        },
    )
    assert halted["status"] == "failed"
    assert "MISSING_ENGINEERING_EXIT" in halted["error"]


def test_unified_sdd_accept_full_cycle_repair_reacceptance_and_exact_signoff(project: Path) -> None:
    from tests.workflows._exit_fixtures import stage_accept_exit

    fx = stage_accept_exit(project, findings=("F-001",), product_version="1.0.1", signoff_key="item_signoff", prefix="uacc")
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-ACC-1/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1 on 1.0.1")
    driver.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature"})
    driver.reply("prepare-acceptance", result=fx["prepare"])
    # validate-accept-entry passes automatically because fx["prepare"]["engineering_exit_path"] is live!
    driver.reply("present-uat-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("report-deviations")
    driver.reply("record-uat-feedback", result={"outcome": "DEVIATIONS_FOUND"})
    assert driver.next()["request"]["skill"] == "sdd-bug"
    driver.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    driver.answer("approve-all")
    driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "excluded": []})
    assert driver.next()["request"]["skill"] == "sdd-tasks"
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    driver.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T001"],
            "excluded_tasks": [],
            "work_kind": "BUG_FIX",
        },
    )
    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-ACC-1/EVD-401.json",
        evidence_id="EVD-401",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.1",
            "evidence_records": [ev_rel],
        },
    )
    driver.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    driver.reply("converge", result={"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})
    driver.reply("handoff-acceptance", result=fx["verified"], evidence=[fx["verified_path"]])
    driver.reply(
        "evaluate-cycle",
        result={"outcome": "NEEDS_REACCEPTANCE", "round": 1, "product_version": "1.0.1", "progress": {"step": "reaccept"}},
    )
    # Round 2: re-acceptance with exact item signoff
    driver.reply("prepare-acceptance", result=fx["prepare"])
    driver.reply("present-uat-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("pass-batch")
    driver.reply("record-uat-feedback", result={"outcome": "NO_DEVIATIONS"})
    gate = driver.reply(
        "evaluate-cycle",
        result={"outcome": "READY_FOR_SIGNOFF", "round": 2, "product_version": "1.0.1", "progress": {"step": "signoff"}},
    )
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "confirm-signoff"
    driver.answer("signoff-item UAT-001 exclude UAT-002")
    driver.reply("record-signoff", result=fx["record_signoff"])
    done = driver.reply("closeout-accept", result=fx["accepted"], evidence=[fx["accepted_path"]])
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-accept-entry" and rec.get("status") == "completed" for sid, rec in step_results.items())
    assert any(re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-accept-repair-exit" and rec.get("status") == "completed" for sid, rec in step_results.items())
    assert any(re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-accept-exit" and rec.get("status") == "completed" for sid, rec in step_results.items())


def test_unified_sdd_standalone_bug_handoff_blocks_arbitrary_evidence(project: Path) -> None:
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-EXIT-BAD/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-EXIT-BAD/EVD-501.json",
        evidence_id="EVD-501",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    bogus = project / "bogus-bug.txt"
    bogus.write_text("not a state file", encoding="utf-8")

    bad = UnifiedDriver(project, "Fix standalone F-001")
    bad.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    bad.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    bad.answer("approve-all")
    bad.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "excluded": []})
    bad.reply("tasks", result={"outcome": "TASKS_READY"})
    bad.reply("assign-tasks", result={"outcome": "TASKS_ASSIGNED", "tasks_path": tasks_rel, "assigned_tasks": ["T001"], "excluded_tasks": [], "work_kind": "BUG_FIX"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    bad.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1", "evidence_records": [ev_rel]})
    bad.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    bad.reply("converge", result={"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})
    halted = bad.reply("handoff-acceptance", result={"outcome": "READY_FOR_ACCEPTANCE", "state_path": bogus.name}, evidence=[bogus.name])
    assert halted["status"] == "failed"
    assert "validate-remediation-exit" in halted["error"]


def test_unified_sdd_standalone_bug_handoff_passes_remediation_exit_guard(project: Path) -> None:
    from tests.workflows._exit_fixtures import stage_accept_exit

    fx = stage_accept_exit(project, findings=("F-001",), product_version="1.0.1", signoff_key="item_signoff", prefix="sbug")
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-EXIT-OK/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-EXIT-OK/EVD-501.json",
        evidence_id="EVD-501",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )

    good = UnifiedDriver(project, "Fix standalone F-001 verified")
    good.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    good.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    good.answer("approve-all")
    good.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "excluded": []})
    good.reply("tasks", result={"outcome": "TASKS_READY"})
    good.reply("assign-tasks", result={"outcome": "TASKS_ASSIGNED", "tasks_path": tasks_rel, "assigned_tasks": ["T001"], "excluded_tasks": [], "work_kind": "BUG_FIX"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    good.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1", "evidence_records": [ev_rel]})
    good.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    good.reply("converge", result={"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})
    good.reply("handoff-acceptance", result=fx["verified"], evidence=[fx["verified_path"]])
    done = good.reply("evaluate-cycle", result={"outcome": "READY_FOR_ACCEPTANCE", "round": 1, "progress": {"step": "done"}})
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(good.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(
        re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-remediation-exit"
        and rec.get("status") == "completed"
        for sid, rec in step_results.items()
    )


def test_unified_sdd_standalone_converge_remediation_blocks_arbitrary_evidence(project: Path) -> None:
    fx = stage_deliver_exit(project, state_name="sconv-bad-state.json")
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-wrong-char-retry/v1/tasks.md",
        ["- [ ] T001 [FEATURE] Remediate FR-001 | Refs: FR-001 | Depends: none | Done when: test passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-502.json",
        evidence_id="EVD-502",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
    )
    bogus = project / "bogus-conv.txt"
    bogus.write_text("not a state file", encoding="utf-8")

    bad = UnifiedDriver(project, "Audit and remediate FR-001")
    bad.reply("classify-goal", result={"outcome": "CONVERGE", "context_kind": "feature"})
    bad.reply("converge-standalone", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "g-1"})
    bad.reply("tasks", result={"outcome": "TASKS_READY"})
    bad.reply("assign-tasks", result={"outcome": "TASKS_ASSIGNED", "tasks_path": tasks_rel, "assigned_tasks": ["T001"], "excluded_tasks": [], "work_kind": "REMEDIATION"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [FEATURE] Remediate FR-001 | Refs: FR-001 | Depends: none | Done when: test passes"])
    bad.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ev_rel]})
    bad.reply("verify-deliverable", result=fx["deliverable"])
    bad.reply("converge", result=fx["converge"])
    halted = bad.reply("handoff-acceptance", result={"outcome": "READY_FOR_ACCEPTANCE", "state_path": bogus.name}, evidence=[bogus.name])
    assert halted["status"] == "failed"
    assert "validate-remediation-exit" in halted["error"]


def test_unified_sdd_standalone_converge_remediation_passes_exit_guard(project: Path) -> None:
    fx = stage_deliver_exit(project, state_name="sconv-state.json")
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-wrong-char-retry/v1/tasks.md",
        ["- [ ] T001 [FEATURE] Remediate FR-001 | Refs: FR-001 | Depends: none | Done when: test passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-502.json",
        evidence_id="EVD-502",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
    )

    good = UnifiedDriver(project, "Audit and remediate FR-001 valid")
    good.reply("classify-goal", result={"outcome": "CONVERGE", "context_kind": "feature"})
    good.reply("converge-standalone", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "g-1"})
    good.reply("tasks", result={"outcome": "TASKS_READY"})
    good.reply("assign-tasks", result={"outcome": "TASKS_ASSIGNED", "tasks_path": tasks_rel, "assigned_tasks": ["T001"], "excluded_tasks": [], "work_kind": "REMEDIATION"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [FEATURE] Remediate FR-001 | Refs: FR-001 | Depends: none | Done when: test passes"])
    good.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ev_rel]})
    good.reply("verify-deliverable", result=fx["deliverable"])
    good.reply("converge", result=fx["converge"])
    good.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    done = good.reply("evaluate-cycle", result={"outcome": "READY_FOR_ACCEPTANCE", "round": 1, "progress": {"step": "done"}})
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(good.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(
        re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-remediation-exit"
        and rec.get("status") == "completed"
        for sid, rec in step_results.items()
    )


def test_unified_sdd_research_dual_research_and_demo_blocks_report_only(project: Path) -> None:
    """One research spec yields RESEARCH + DEMO; report-only fails DEMO, runnable demo passes."""
    exp_dir = "tests/explore/EXP-002-dual"
    tasks_rel = _write_tasks_file(
        project,
        f"{exp_dir}/tasks.md",
        [
            "- [ ] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [ ] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    (project / exp_dir / "demo.py").write_text("print('ok')\n", encoding="utf-8")
    ta = {"test_id": "EXP-002", "asset_path": f"{exp_dir}/demo.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []}
    ev_research = _write_task_evidence(
        project, f"{exp_dir}/EVD-801.json", evidence_id="EVD-801", evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-002", "T001"], object_kind="experiment", object_id="EXP-002",
        method_kind="benchmark", test_asset=ta,
    )
    ev_demo = _write_task_evidence(
        project, f"{exp_dir}/EVD-802.json", evidence_id="EVD-802", evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-002", "T002"], object_kind="experiment", object_id="EXP-002",
        method_kind="demo_execution", demo_runnable=True, artifacts=[f"{exp_dir}/demo.py"], test_asset=ta,
    )

    bad = UnifiedDriver(project, "Benchmark and demo offline speech")
    bad.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})
    bad.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir})
    bad.reply("tasks", result={"outcome": "TASKS_READY"})
    bad.reply("assign-tasks", result={"outcome": "TASKS_ASSIGNED", "tasks_path": tasks_rel, "assigned_tasks": ["T001", "T002"], "excluded_tasks": [], "work_kind": "EXPERIMENT", "explore_dir": exp_dir})
    _write_tasks_file(
        project, tasks_rel,
        [
            "- [X] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [X] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    halted = bad.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001", "T002"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/demo.py"], "evidence_records": [ev_research]})
    assert halted["status"] == "failed" and "WRONG_EVIDENCE_TYPE" in halted["error"]
    assert "cannot complete a Demo" in halted["error"]

    good = UnifiedDriver(project, "Benchmark and demo offline speech with runnable demo")
    good.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})
    good.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir})
    clarify_gate = good.reply("tasks", result={"outcome": "NEEDS_CLARIFICATION", "question": "Confirm demo scope?"})
    assert clarify_gate["type"] == "gate" and clarify_gate["gate"]["step_id"] == "clarify-tasks-gate"
    good.answer("confirm")
    good.reply("tasks-after-clarify", result={"outcome": "TASKS_READY"})
    good.reply("assign-tasks", result={"outcome": "TASKS_ASSIGNED", "tasks_path": tasks_rel, "assigned_tasks": ["T001", "T002"], "excluded_tasks": [], "work_kind": "EXPERIMENT", "explore_dir": exp_dir})
    good.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001", "T002"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/demo.py"], "evidence_records": [ev_research, ev_demo]})
    exp_gate = good.reply("evaluate-experiment", result={"outcome": "NEEDS_DECISION", "question": "Review experience?"})
    assert exp_gate["type"] == "gate" and exp_gate["gate"]["step_id"] == "review-experience"
    good.answer("accept-conclusion")
    good.reply("re-evaluate-experiment", result={"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/demo.py"]}, evidence=[ev_research, ev_demo])
    good.reply("archive-experiment", result={"outcome": "FEASIBLE"})
    done = good.reply("evaluate-cycle", result={"outcome": "FEASIBLE", "round": 1, "progress": {"step": "done"}})
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_mixed_dag_infeasible_blocks_dependent_and_resume_preserves_state(project: Path) -> None:
    tasks_rel = _write_tasks_file(
        project,
        "specs/001-mixed/tasks.md",
        [
            "- [X] T001 [RESEARCH] Test infeasible option | Mode: TECH | Refs: FR-001 | Depends: none | Done when: measured",
            "- [ ] T002 [FEATURE] Build infeasible option | Refs: FR-001 | Depends: T001 | Done when: passes",
            "- [ ] T003 [BUGFIX] Fix independent F-001 | Refs: F-001 | Depends: none | Done when: regression passes",
        ],
    )
    bad = UnifiedDriver(project, "Deliver mixed DAG")
    bad.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    bad.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    bad.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    bad.reply("tasks", result={"outcome": "TASKS_READY"})
    blocked = bad.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T002"],
            "excluded_tasks": ["T003"],
            "work_kind": "DELIVER",
            "research_conclusions": {"T001": "INFEASIBLE"},
        },
    )
    assert blocked["status"] == "failed" and "INFEASIBLE_RESEARCH_DEPENDENCY" in blocked["error"]

    ok = UnifiedDriver(project, "Deliver independent authorized task")
    ok.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    ok.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    ok.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    ok.reply("tasks", result={"outcome": "TASKS_READY"})
    ok.reply(
        "assign-tasks",
        result={
            "outcome": "TASKS_ASSIGNED",
            "tasks_path": tasks_rel,
            "assigned_tasks": ["T003"],
            "excluded_tasks": ["T002"],
            "work_kind": "DELIVER",
            "research_conclusions": {"T001": "INFEASIBLE"},
        },
    )
    pause_gate = ok.reply("implement", result={"outcome": "NEEDS_DECISION", "question": "Continue T003?", "completed_tasks": []})
    assert pause_gate["type"] == "gate"
    resumed_req = ok.answer("approve")["request"]
    assert '"assigned_tasks": ["T003"]' in resumed_req["args"]
    assert '"excluded_tasks": ["T002"]' in resumed_req["args"]
    assert "without re-executing it" in resumed_req["args"]
