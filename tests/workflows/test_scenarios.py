"""Drive installed YAML through real checkpoints. Only the Skill outcomes are fixtures."""

import pytest
import yaml

from specify_cli.core.install import core_install, core_status
from specify_cli.workflows.command_next import next_action
from specify_cli.workflows.engine import RunState, WorkflowEngine, validate_workflow
from specify_cli.workflows.handoff import HandoffError, build_outcome
from specify_cli.workflows.step.gate import GateResponse


class Driver:
    def __init__(self, root, name, inputs=None):
        self.root = root
        engine = self.engine()
        definition = engine.load_workflow(name)
        assert validate_workflow(definition) == []
        state = engine.execute(definition, {"spec": "a fixture"} if inputs is None else inputs)
        self.run = state.run_id
        self.state = state.runs_dir / "state.json"
        self.log = state.runs_dir / "log.jsonl"

    def engine(self):
        return WorkflowEngine(self.root, allow_gate_prompt=False)

    def next(self):
        return next_action(RunState.load(self.run, self.root))

    def reply(self, step, output=None, status="completed", result=None):
        import re

        action = self.next()
        assert action["type"] == "request"
        request = action["request"]
        normalized_id = re.sub(r":\d+$", "", request["step_id"])
        assert normalized_id.endswith(step), request
        safe_step = re.sub(r"[^A-Za-z0-9_.-]", "_", request["step_id"])
        evidence = f"{safe_step}.txt"
        (self.root / evidence).write_text(f"Fixture for {step}", encoding="utf-8")
        self.engine().resume(self.run, outcome=build_outcome(
            request["request_id"], status, output=output, evidence=[evidence], result=result,
        ))
        return self.next()

    def answer(self, key, option="approve"):
        action = self.next()
        assert action["type"] == "gate"
        if gate_id := action["gate"].get("gate_id"):
            response = GateResponse(gate_id, option) if option else None
            self.engine().resume(self.run, gate_response=response)
        else:
            self.engine().resume(self.run, {key: option})
        return self.next()


@pytest.fixture
def project(tmp_path):
    core_install(tmp_path, source="example-pin")
    return tmp_path


def test_explore_read_only_reuse_and_scope_clarification_have_no_implementation_dispatch(project):
    # Direct read-only / reused valid evidence completes without experiment-loop or delivery dispatch
    driver = Driver(project, "explore", {"spec": "Can browser speech API work offline?"})
    first = driver.next()["request"]
    assert "tests/explore/" in first["prompt"]
    assert "read-only" in first["prompt"]
    investigate = driver.reply("frame-question", result={"outcome": "FRAMED"})["request"]
    assert investigate["skill"] == "sdd-research"
    assert "tests/explore/" in investigate["args"]
    archive = driver.reply("investigate", result={"outcome": "FEASIBLE"})["request"]
    assert archive["step_id"] == "archive-and-deliver"
    assert driver.reply("archive-and-deliver", result={"outcome": "FEASIBLE"})["type"] == "done"

    # Ambiguous / budgeted explore pauses at confirm-explore-scope gate before research
    clarified = Driver(project, "explore", {"spec": "Compare speech SDKs with paid tier"})
    gate = clarified.reply(
        "frame-question",
        result={
            "outcome": "NEEDS_DECISION",
            "question": "Approve $20 trial sandbox budget?",
            "summary": "Cloud SDK requires trial token",
            "scope": "tests/explore/EXP-002-cloud-sdk",
        },
    )
    assert gate["type"] == "gate"
    assert "Approve $20 trial sandbox budget?" in gate["gate"]["message"]
    reframed = clarified.answer("explore_scope", "proceed")["request"]
    assert reframed["step_id"] == "reframe-question"
    assert "proceed" in reframed["prompt"]
    assert clarified.reply("reframe-question", result={"outcome": "FRAMED"})["request"]["skill"] == "sdd-research"


@pytest.mark.parametrize("conclusion", ["FEASIBLE", "CONDITIONALLY_FEASIBLE", "INFEASIBLE", "INCONCLUSIVE"])
def test_explore_objective_experiment_settles_without_human_gate(project, conclusion):
    driver = Driver(project, "explore", {"spec": "Measure single-hypothesis memory ceiling"})
    driver.reply("frame-question", result={"outcome": "FRAMED"})
    run_req = driver.reply("investigate", result={"outcome": "NEEDS_EVIDENCE"})["request"]
    assert run_req["step_id"].endswith("run-experiment")
    assert "tests/explore/" in run_req["prompt"]
    eval_req = driver.reply("run-experiment", result={"outcome": "EXECUTED"})["request"]
    assert eval_req["step_id"].endswith("evaluate-experiment")
    archive = driver.reply("evaluate-experiment", result={"outcome": conclusion})["request"]
    assert archive["step_id"] == "archive-and-deliver"
    done = driver.reply("archive-and-deliver", result={"outcome": conclusion})
    assert done["type"] == "done"


def test_explore_demo_experience_iteration_defer_and_reject(project):
    driver = Driver(project, "explore", {"spec": "Interactive draggable hanzi stroke-pinyin demo"})
    driver.reply("frame-question", result={"outcome": "FRAMED"})
    driver.reply("investigate", result={"outcome": "NEEDS_EVIDENCE"})
    driver.reply("run-experiment", result={"outcome": "EXECUTED"})

    # Subjective Demo experience triggers review-experience gate
    gate = driver.reply(
        "evaluate-experiment",
        result={
            "outcome": "NEEDS_DECISION",
            "question": "Does the drag-to-reveal pinyin timing feel responsive?",
            "evidence_refs": ["EVD-001"],
            "progress": {"step": "demo-v1"},
        },
    )
    assert gate["type"] == "gate"
    assert gate["gate"]["options"] == ["accept-conclusion", "adjust-experiment", "add-control", "defer", "reject"]

    import re

    # Reviewer requests control / adjustment -> loops back through run-experiment
    resumed = driver.answer("experience_verdict", "add-control")["request"]
    assert re.sub(r":\d+$", "", resumed["step_id"]).endswith("evaluate-experiment")
    assert "add-control" in resumed["prompt"]
    rerun = driver.reply(
        "evaluate-experiment",
        result={"outcome": "NEEDS_EVIDENCE", "progress": {"step": "control-requested"}},
    )["request"]
    assert re.sub(r":\d+$", "", rerun["step_id"]).endswith("run-experiment")
    driver.reply("run-experiment", result={"outcome": "EXECUTED"})
    gate2 = driver.reply(
        "evaluate-experiment",
        result={"outcome": "NEEDS_DECISION", "question": "Try control variant B?", "progress": {"step": "demo-v2"}},
    )
    assert gate2["gate"]["gate_id"] != gate["gate"]["gate_id"]

    # Defer preserves recovery context as INCONCLUSIVE without forcing acceptance
    after_defer = driver.answer("experience_verdict", "defer")["request"]
    assert "defer" in after_defer["prompt"]
    archive = driver.reply(
        "evaluate-experiment",
        result={"outcome": "INCONCLUSIVE", "human_decision_state": "DEFERRED"},
    )["request"]
    assert archive["step_id"] == "archive-and-deliver"
    assert driver.reply("archive-and-deliver", result={"outcome": "INCONCLUSIVE"})["type"] == "done"

    # Reject aborts cleanly at review-experience gate
    aborted_driver = Driver(project, "explore", {"spec": "Demo reject test"})
    aborted_driver.reply("frame-question", result={"outcome": "FRAMED"})
    aborted_driver.reply("investigate", result={"outcome": "NEEDS_EVIDENCE"})
    aborted_driver.reply("run-experiment", result={"outcome": "EXECUTED"})
    aborted_driver.reply("evaluate-experiment", result={"outcome": "NEEDS_DECISION", "question": "Review?"})
    rejected = aborted_driver.answer("experience_verdict", "reject")
    assert rejected["status"] == "aborted" and rejected["type"] == "none"


def test_explore_blocks_environment_failures_no_progress_and_invalid_outcomes(project):
    # Environment / demo-launch failure reports BLOCKED and halts (never INFEASIBLE)
    blocked = Driver(project, "explore", {"spec": "Demo blocked by missing audio device"})
    blocked.reply("frame-question", result={"outcome": "FRAMED"})
    req = blocked.reply("investigate", result={"outcome": "NEEDS_EVIDENCE"})["request"]
    before = blocked.state.read_bytes()
    with pytest.raises(HandoffError, match="evidence"):
        blocked.engine().resume(blocked.run, outcome=build_outcome(req["request_id"], "completed", result={"outcome": "EXECUTED"}))
    assert blocked.state.read_bytes() == before
    with pytest.raises(HandoffError, match="routing"):
        build_outcome(req["request_id"], "completed", result={"outcome": "EXECUTED", "next_skill": "sdd-specify"})
    halted = blocked.reply("run-experiment", result={"outcome": "BLOCKED"})
    assert halted["status"] == "failed" and halted["type"] == "resume"

    # No-progress loop halts deterministically
    stalled = Driver(project, "explore", {"spec": "No progress explore"})
    stalled.reply("frame-question", result={"outcome": "FRAMED"})
    stalled.reply("investigate", result={"outcome": "NEEDS_EVIDENCE"})
    stalled.reply("run-experiment", result={"outcome": "EXECUTED"})
    stalled.reply(
        "evaluate-experiment",
        result={"outcome": "NEEDS_EVIDENCE", "progress": {"pass": 1}, "gap_fingerprint": "same"},
    )
    stalled.reply("run-experiment", result={"outcome": "EXECUTED"})
    no_prog = stalled.reply(
        "evaluate-experiment",
        result={"outcome": "NEEDS_EVIDENCE", "progress": {"pass": 1}, "gap_fingerprint": "same"},
    )
    assert no_prog["status"] == "failed" and "no progress" in no_prog["error"].lower()


def test_explore_isolated_demo_and_contract_validation_against_reference_asset(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    ref_root = Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "reference_product"
    proj = tmp_path / "explore_proj"
    shutil.copytree(ref_root, proj)
    core_install(proj, source="example-pin")

    # Clean-env execution of isolated demo.py produces runnable JSON without touching product code
    demo = proj / "tests" / "explore" / "EXP-001-speech-offline" / "demo.py"
    out = subprocess.run(
        [sys.executable, "-c", "import importlib.util, json, sys; s=importlib.util.spec_from_file_location('d', sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); print(json.dumps(m.run_probe()))", str(demo)],
        cwd=proj,
        capture_output=True,
        text=True,
        check=True,
    )
    probe = json.loads(out.stdout)
    assert probe["demo_runnable"] is True and probe["feasible"] is False

    # Verify contract_check enforces tests/explore isolation & forbids .sdd/memory/research/ for explore-experiment
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"
    ok_own = subprocess.run(
        [sys.executable, str(validator), "check-ownership", "--actor", "explore-experiment", "--path", "tests/explore/EXP-001-speech-offline/demo.py", "--operation", "write", "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert ok_own.returncode == 0, ok_own.stdout + ok_own.stderr

    bad_research = subprocess.run(
        [sys.executable, str(validator), "check-ownership", "--actor", "explore-experiment", "--path", ".sdd/memory/research/tech-speech.md", "--operation", "write", "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert bad_research.returncode == 1


def test_specify_create_ui_and_non_ui_modes_approve_without_task_or_code_dispatch(project):
    import json

    for label in ("Hanzi retry button with UI prototype", "API health diagnostic NOT_APPLICABLE"):
        driver = Driver(project, "specify", {"spec": label})
        first = driver.next()["request"]
        assert first["step_id"] == "discover-and-scope"
        assert "domain.md" in first["prompt"]
        spec_req = driver.reply("discover-and-scope", result={"outcome": "SCOPED", "mode": "CREATE"})["request"]
        assert spec_req["skill"] == "sdd-specify"
        consistency_req = driver.reply("specify", result={"outcome": "DRAFT_READY", "progress": {"step": "draft-v1"}})["request"]
        assert consistency_req["step_id"].endswith("check-consistency")
        assert "contract_check.py" in consistency_req["prompt"]
        gate = driver.reply("check-consistency", result={"outcome": "READY_FOR_REVIEW", "progress": {"step": "consistent"}})["gate"]
        assert gate["options"] == ["approve", "request-changes", "defer", "abandon", "reject"]
        finalize_req = driver.answer("review_spec", "approve")["request"]
        assert finalize_req["step_id"].endswith("finalize-review")
        done = driver.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED", "human_decision_state": "APPROVED"})
        assert done["type"] == "done" and done["status"] == "completed"
        state = json.loads(driver.state.read_text(encoding="utf-8"))
        dispatched_skills = [
            entry.get("output", {}).get("request", {}).get("skill")
            for entry in state["step_results"].values()
            if isinstance(entry, dict)
        ]
        assert "sdd-tasks" not in dispatched_skills
        assert "sdd-implement" not in dispatched_skills


def test_specify_multi_round_review_loop_wrong_char_retry_and_clarification(project):
    import re

    driver = Driver(project, "specify", {"spec": "Revise wrong-character retry feature"})
    driver.reply("discover-and-scope", result={"outcome": "SCOPED", "mode": "REVISE"})
    driver.reply("specify", result={"outcome": "DRAFT_READY", "progress": {"step": "v2-init"}})
    gate1 = driver.reply("check-consistency", result={"outcome": "READY_FOR_REVIEW", "progress": {"step": "round-1"}})["gate"]

    # Round 1: human changes historical wrong chars -> current round only
    revise_req = driver.answer("review_spec", "request-changes: retry only current round mistakes and sync UAT")["request"]
    assert revise_req["skill"] == "sdd-specify"
    assert "current round mistakes" in revise_req["args"]
    driver.reply("revise-draft", result={"outcome": "DRAFT_READY", "progress": {"step": "v2-r2"}})
    cons2 = driver.reply("finalize-review", result={"outcome": "REVISION_REQUESTED", "progress": {"step": "r1-revised"}})["request"]
    assert re.sub(r":\d+$", "", cons2["step_id"]).endswith("check-consistency")

    # Round 2: missing zero-mistake edge case triggers repair-draft -> needs clarification
    repair_req = driver.reply("check-consistency", result={"outcome": "GAPS_FOUND", "progress": {"step": "missing-100pct-edge"}})["request"]
    assert repair_req["skill"] == "sdd-specify"
    driver.reply("repair-draft", result={"outcome": "NEEDS_CLARIFICATION", "progress": {"step": "ask-score-rule"}})
    clarify_gate = driver.reply(
        "finalize-review",
        result={"outcome": "NEEDS_CLARIFICATION", "question": "Hide retry when score is 100%?", "progress": {"step": "clarify-score"}},
    )
    assert clarify_gate["type"] == "gate"
    clarify_req = driver.answer("clarify_gate", "Yes, hide retry button and keep score unchanged")["request"]
    assert clarify_req["skill"] == "sdd-clarify"
    driver.reply("clarify", result={"outcome": "CLARIFIED"})
    gate2 = driver.reply("check-consistency", result={"outcome": "READY_FOR_REVIEW", "progress": {"step": "round-3"}})["gate"]
    assert gate2["gate_id"] != gate1["gate_id"]

    import json

    driver.answer("review_spec", "approve")
    done = driver.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED", "human_decision_state": "APPROVED"})
    assert done["type"] == "done"
    dispatched = [
        entry.get("output", {}).get("request", {}).get("skill")
        for entry in json.loads(driver.state.read_text(encoding="utf-8"))["step_results"].values()
        if isinstance(entry, dict)
    ]
    assert "sdd-tasks" not in dispatched and "sdd-implement" not in dispatched


def test_specify_defer_abandon_and_reject_preserve_prior_approved_revision(project):
    import re

    # Defer at review-spec saves draft without producing an approved contract
    deferred = Driver(project, "specify", {"spec": "Defer at review"})
    deferred.reply("discover-and-scope", result={"outcome": "SCOPED", "mode": "CREATE"})
    deferred.reply("specify", result={"outcome": "DRAFT_READY"})
    deferred.reply("check-consistency", result={"outcome": "READY_FOR_REVIEW"})
    after_defer = deferred.answer("review_spec", "defer")["request"]
    assert "defer" in after_defer["prompt"]
    assert deferred.reply("finalize-review", result={"outcome": "DRAFT_SAVED", "human_decision_state": "DEFERRED"})["type"] == "done"

    # Defer at clarify-gate skips check-consistency and settles cleanly as DRAFT_SAVED
    deferred_clarify = Driver(project, "specify", {"spec": "Defer at clarify"})
    deferred_clarify.reply("discover-and-scope", result={"outcome": "SCOPED", "mode": "CREATE"})
    fin_req = deferred_clarify.reply("specify", result={"outcome": "NEEDS_CLARIFICATION", "question": "Auth mode?"})["gate"]
    assert fin_req["options"] == ["defer", "reject"]
    fin_after = deferred_clarify.answer("clarify_gate", "defer")["request"]
    assert re.sub(r":\d+$", "", fin_after["step_id"]).endswith("finalize-review")
    assert deferred_clarify.reply("finalize-review", result={"outcome": "DRAFT_SAVED"})["type"] == "done"

    # Abandon at review-spec settles as ABANDONED
    abandoned = Driver(project, "specify", {"spec": "Abandon v2 draft"})
    abandoned.reply("discover-and-scope", result={"outcome": "SCOPED", "mode": "REVISE"})
    abandoned.reply("specify", result={"outcome": "DRAFT_READY"})
    abandoned.reply("check-consistency", result={"outcome": "READY_FOR_REVIEW"})
    abandoned.answer("review_spec", "abandon")
    assert abandoned.reply("finalize-review", result={"outcome": "ABANDONED", "human_decision_state": "ABANDONED"})["type"] == "done"

    # Reject aborts cleanly at review-spec
    rejected = Driver(project, "specify", {"spec": "Reject draft"})
    rejected.reply("discover-and-scope", result={"outcome": "SCOPED", "mode": "CREATE"})
    rejected.reply("specify", result={"outcome": "DRAFT_READY"})
    rejected.reply("check-consistency", result={"outcome": "READY_FOR_REVIEW"})
    aborted = rejected.answer("review_spec", "reject")
    assert aborted["status"] == "aborted" and aborted["type"] == "none"


def test_specify_blocks_missing_evidence_routing_and_no_progress(project):
    driver = Driver(project, "specify", {"spec": "Edge safety test"})
    req = driver.next()["request"]
    before = driver.state.read_bytes()
    with pytest.raises(HandoffError, match="evidence"):
        driver.engine().resume(driver.run, outcome=build_outcome(req["request_id"], "completed", result={"outcome": "SCOPED"}))
    assert driver.state.read_bytes() == before
    with pytest.raises(HandoffError, match="routing"):
        build_outcome(req["request_id"], "completed", result={"outcome": "SCOPED", "next_skill": "sdd-tasks"})
    blocked = driver.reply("discover-and-scope", result={"outcome": "BLOCKED"})
    assert blocked["status"] == "failed" and blocked["type"] == "resume"

    # No-progress loop halts deterministically
    stalled = Driver(project, "specify", {"spec": "Stalled review"})
    stalled.reply("discover-and-scope", result={"outcome": "SCOPED"})
    stalled.reply("specify", result={"outcome": "DRAFT_READY", "progress": {"step": "same"}})
    stalled.reply("check-consistency", result={"outcome": "NEEDS_CLARIFICATION", "progress": {"step": "same"}})
    stalled.reply("finalize-review", result={"outcome": "REVISION_REQUESTED", "progress": {"step": "same"}})
    stalled.reply("check-consistency", result={"outcome": "NEEDS_CLARIFICATION", "progress": {"step": "same"}})
    halted = stalled.reply("finalize-review", result={"outcome": "REVISION_REQUESTED", "progress": {"step": "same"}})
    assert halted["status"] == "failed" and "no progress" in halted["error"].lower()


def test_specify_revise_baseline_and_contract_check_tamper_invalidation(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    ref_root = Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "reference_product"
    proj = tmp_path / "specify_proj"
    shutil.copytree(ref_root, proj)
    core_install(proj, source="example-pin")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    # v1 approved coexists with v2 draft; human REVIEW_APPROVAL verified
    minimal = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "minimal_cross_session.json").read_text(encoding="utf-8"))
    spec_valid = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "specify_valid.json").read_text(encoding="utf-8"))
    contract_file = proj / "contract-v1.json"
    decision_file = proj / "dec-001.json"
    contract_file.write_text(json.dumps(spec_valid["contract_v1_approved"]), encoding="utf-8")
    decision_file.write_text(json.dumps(minimal["review_approval"]), encoding="utf-8")
    ok = subprocess.run(
        [sys.executable, str(validator), "validate-contract", "--contract", str(contract_file), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr
    auth = subprocess.run(
        [sys.executable, str(validator), "verify-authorization", "--decision", str(decision_file), "--required-kind", "REVIEW_APPROVAL", "--object-id", "wrong-char-retry", "--version", "v1", "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert auth.returncode == 0, auth.stdout + auth.stderr

    # 1-byte tamper in v1/uat.md invalidates REVIEW_APPROVAL immediately
    uat_file = proj / "specs" / "001-wrong-char-retry" / "v1" / "uat.md"
    before_bytes = uat_file.read_bytes()
    uat_file.write_bytes(before_bytes + b"\n")
    tampered = subprocess.run(
        [sys.executable, str(validator), "verify-authorization", "--decision", str(decision_file), "--required-kind", "REVIEW_APPROVAL", "--object-id", "wrong-char-retry", "--version", "v1", "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert tampered.returncode == 1
    assert "CONTENT_DIGEST_MISMATCH" in tampered.stdout


@pytest.mark.parametrize("verdict", ["approve", "reject"])
def test_deliver_calls_bound_speckit(project, verdict):
    driver = Driver(project, "deliver")
    assert driver.next()["request"]["skill"] == "sdd-specify"
    (project / ".sdd/workflows/speckit/workflow.yml").unlink()
    gate = driver.reply("specify")["gate"]
    assert gate["options"] == ["approve", "reject"]
    outcome = driver.answer("speckit_review_spec_verdict", verdict)
    if verdict == "reject":
        assert outcome["status"] == "aborted" and outcome["type"] == "none"
        assert "reject" in outcome["error"].lower()
        return
    assert outcome["request"]["skill"] == "sdd-tasks"
    assert driver.reply("tasks")["request"]["skill"] == "sdd-implement"
    assert driver.reply("implement", result={"outcome": "COMPLETE"})["type"] == "done"


@pytest.mark.parametrize("audit", ["reviewed", "missing", None])
def test_refactor_requires_evidence_before_migration_and_convergence(project, audit):
    driver = Driver(project, "refactor")
    action = driver.reply("audit", output=audit)
    if audit != "reviewed":
        assert action["request"]["skill"] == "sdd-specify"
        assert driver.reply("specify")["gate"]["step_id"].endswith("review-contract")
        driver.answer("contract_verdict")
    request = driver.next()["request"]
    assert request["step_id"] == "baseline"
    before = driver.state.read_bytes()
    with pytest.raises(HandoffError, match="evidence"):
        driver.engine().resume(driver.run, outcome=build_outcome(request["request_id"], "completed"))
    assert driver.state.read_bytes() == before
    assert "baseline.txt" in driver.reply("baseline")["gate"]["message"]
    assert driver.answer("architecture_verdict")["request"]["skill"] == "sdd-tasks"
    assert driver.reply("tasks")["request"]["skill"] == "sdd-implement"
    assert "before/after" in driver.reply("implement", result={"outcome": "COMPLETE"})["request"]["prompt"]
    assert driver.reply("verify")["request"]["skill"] == "sdd-converge"
    assert driver.reply("converge")["request"]["step_id"] == "closeout"
    assert driver.reply("closeout")["type"] == "done"


@pytest.mark.parametrize("stop_at", ["contract", "baseline", "architecture", "implement", "verify"])
def test_refactor_does_not_cross_failed_prerequisites(project, stop_at):
    driver = Driver(project, "refactor")
    if stop_at == "contract":
        driver.reply("audit", "missing")
        driver.reply("specify")
        assert driver.answer("contract_verdict", "reject")["status"] == "aborted"
        return
    driver.reply("audit", "reviewed")
    if stop_at == "baseline":
        assert driver.reply("baseline", status="failed")["type"] == "resume"
        return
    driver.reply("baseline")
    if stop_at == "architecture":
        assert driver.answer("architecture_verdict", "reject")["status"] == "aborted"
        return
    driver.answer("architecture_verdict")
    driver.reply("tasks")
    if stop_at == "verify":
        driver.reply("implement", result={"outcome": "COMPLETE"})
    assert driver.reply(stop_at, status="failed")["type"] == "resume"


@pytest.mark.parametrize("triage", ["fix", "none", None])
def test_accept_fixes_only_after_one_review_and_always_closes_out(project, triage):
    driver = Driver(project, "accept")
    request = driver.next()["request"]
    assert request["skill"] == "sdd-triage" and "Do not change business code" in request["args"]
    before = driver.state.read_bytes()
    with pytest.raises(HandoffError, match="evidence"):
        driver.engine().resume(driver.run, outcome=build_outcome(request["request_id"], "completed"))
    assert driver.state.read_bytes() == before
    gate = driver.reply("triage", output=triage)["gate"]
    assert gate["step_id"].endswith("review-triage") and "triage.txt" in gate["message"]
    action = driver.answer("triage_verdict")
    if triage == "fix":
        assert action["request"]["skill"] == "sdd-converge"
        assert "triage.txt" in action["request"]["args"]
        assert driver.reply("converge")["request"]["skill"] == "sdd-implement"
        assert "Verification table" in driver.reply("implement", result={"outcome": "COMPLETE"})["request"]["prompt"]
        action = driver.reply("verify")
    assert action["request"]["step_id"] == "closeout"
    assert "sdd-wf-deliver" in action["request"]["prompt"]
    assert driver.reply("closeout")["type"] == "done"


@pytest.mark.parametrize("stop_at", ["triage", "review", "converge", "implement", "verify"])
def test_accept_does_not_cross_failed_prerequisites(project, stop_at):
    driver = Driver(project, "accept")
    if stop_at == "triage":
        assert driver.reply("triage", status="failed")["type"] == "resume"
        return
    driver.reply("triage", output="fix")
    if stop_at == "review":
        outcome = driver.answer("triage_verdict", "reject")
        assert outcome["status"] == "aborted" and outcome["type"] == "none"
        return
    driver.answer("triage_verdict")
    for step in ("converge", "implement", "verify"):
        if step == stop_at:
            assert driver.reply(step, status="failed")["type"] == "resume"
            return
        result = {"outcome": "COMPLETE"} if step == "implement" else None
        driver.reply(step, result=result)


def test_entries_install_upgrade_and_repair(project):
    names = {"accept", "explore", "deliver", "govern", "refactor", "specify", "speckit"}
    skills = project / ".sdd/skills"
    for name in names:
        entry = skills / f"sdd-wf-{name}/SKILL.md"
        text = entry.read_text("utf-8")
        assert yaml.safe_load(text.split("---")[1])["name"] == f"sdd-wf-{name}"
        assert f"workflow run {name} " in text
        assert "workflow next" in text and "SDD_PAUSED" in text
    assert not core_install(project, source="example-pin").written
    edited = skills / "sdd-wf-refactor/SKILL.md"
    edited.write_text("local change")
    missing = skills / "sdd-wf-explore/SKILL.md"
    missing.unlink()
    core_install(project, source="new-pin")
    assert missing.is_file() and edited.read_text() == "local change"
    assert core_status(project).modified == [edited.relative_to(project).as_posix()]


def test_evidence_flag_must_be_boolean(project):
    definition = WorkflowEngine(project).load_workflow("explore")
    definition.steps[0]["require_evidence"] = "false"
    assert any("require_evidence" in error for error in validate_workflow(definition))


def test_deliver_resolves_prerequisites_research_and_preserves_original_selection(project):
    import json

    driver = Driver(project, "deliver", {"spec": "only T003"})
    driver.reply("specify")
    driver.answer("speckit_review_spec_verdict")
    tasks_req_id = driver.next()["request"]["request_id"]
    driver.reply("tasks", result={"outcome": "TASKS_READY"})

    action = driver.reply(
        "implement",
        result={
            "outcome": "NEEDS_PREREQUISITES",
            "affected_tasks": ["T003"],
            "questions": ["Can legacy hook run async?"],
            "completed_tasks": ["T001"],
            "gap_fingerprint": "gap-t003-async",
        },
    )
    assert action["request"]["skill"] == "sdd-tasks"
    assert action["request"]["step_id"].endswith("derive-prerequisites")
    assert "only T003" in action["request"]["args"]
    assert "T003" in action["request"]["args"]

    action = driver.reply(
        "derive-prerequisites",
        result={
            "outcome": "TASKS_READY",
            "changed_tasks": ["T008"],
            "research_tasks": [
                {"id": "T008", "mode": "MOD", "question": "Can legacy hook run async?"}
            ],
        },
    )
    assert action["request"]["skill"] == "sdd-research"
    assert action["request"]["step_id"].endswith("investigate-derived")
    assert "T008" in action["request"]["args"]
    research_req_id = action["request"]["request_id"]

    # Simulate interruption/restart + rejection of stale, unknown, and routing-polluted outcomes
    before = driver.state.read_bytes()
    with pytest.raises(HandoffError):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(tasks_req_id, "completed", result={"outcome": "TASKS_READY"}),
        )
    with pytest.raises(HandoffError, match="not allowed"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                research_req_id, "completed", result={"outcome": "UNKNOWN_VERDICT"}
            ),
        )
    with pytest.raises(HandoffError, match="routing"):
        build_outcome(
            research_req_id,
            "completed",
            result={"outcome": "FEASIBLE", "next_skill": "sdd-implement"},
        )
    assert driver.state.read_bytes() == before
    assert next_action(RunState.load(driver.run, project))["request"]["request_id"] == research_req_id

    action = driver.reply(
        "investigate-derived",
        result={"outcome": "FEASIBLE", "snapshot_path": "specs/001/research/mod-hook.md"},
    )
    assert action["request"]["skill"] == "sdd-implement"
    assert action["request"]["step_id"].endswith("resume-implement")
    assert action["request"]["args"].splitlines()[0] == "only T003"

    done = driver.reply("resume-implement", result={"outcome": "COMPLETE"})
    assert done["type"] == "done"

    def _dispatch_for_event(loaded, event):
        cursor = loaded.execution["sequence"]
        steps = yaml.safe_load(cursor["source"])
        config = None
        node = None
        for depth, idx in enumerate(event["execution_path"]):
            if depth % 2 == 0:
                config = steps[idx]
                node = cursor["nodes"][idx]
            elif idx == "workflow":
                cursor = node["children"][0]
                steps = yaml.safe_load(node["binding"]["definition"])["steps"]
            else:
                cursor = node["children"][idx]
                source_holder = cursor if "source" in cursor else node["children"][0]
                steps = yaml.safe_load(source_holder["source"])
        command = (config or {}).get("command")
        result_obj = (((node or {}).get("result") or {}).get("output") or {}).get("result") or {}
        return command, result_obj.get("outcome")

    events = [json.loads(line) for line in driver.log.read_text(encoding="utf-8").splitlines()]
    loaded_state = RunState.load(driver.run, project)
    dispatched = []
    for e in events:
        if (
            e.get("event") != "step_completed"
            or e.get("status") != "completed"
            or "execution_path" not in e
        ):
            continue
        command, outcome = _dispatch_for_event(loaded_state, e)
        if command:
            dispatched.append((command, outcome))
    assert dispatched == [
        ("speckit.specify", None),
        ("speckit.tasks", "TASKS_READY"),
        ("speckit.implement", "NEEDS_PREREQUISITES"),
        ("speckit.tasks", "TASKS_READY"),
        ("speckit.research", "FEASIBLE"),
        ("speckit.implement", "COMPLETE"),
    ]


def test_speckit_skips_research_when_tasks_reuses_existing_evidence(project):
    driver = Driver(project, "speckit", {"spec": "T002"})
    driver.reply("specify")
    driver.answer("speckit_review_spec_verdict")
    driver.reply("tasks", result={"outcome": "TASKS_READY"})

    action = driver.reply(
        "implement",
        result={
            "outcome": "NEEDS_PREREQUISITES",
            "affected_tasks": ["T002"],
            "questions": ["Verify existing parser boundary"],
            "gap_fingerprint": "gap-t002",
        },
    )
    assert action["request"]["skill"] == "sdd-tasks"
    action = driver.reply("derive-prerequisites", result={"outcome": "EVIDENCE_REUSED"})
    assert action["request"]["skill"] == "sdd-implement"
    assert action["request"]["step_id"].endswith("resume-implement")
    assert driver.reply("resume-implement", result={"outcome": "COMPLETE"})["type"] == "done"


def test_speckit_handles_infeasible_finding_with_tech_alternative(project):
    driver = Driver(project, "speckit", {"spec": "T005"})
    driver.reply("specify")
    driver.answer("speckit_review_spec_verdict")
    driver.reply("tasks", result={"outcome": "TASKS_READY"})

    action = driver.reply(
        "implement",
        result={
            "outcome": "NEEDS_EVIDENCE",
            "research_tasks": [{"id": "T004", "mode": "MOD", "question": "Zero-copy mmap?"}],
            "gap_fingerprint": "gap-t004",
        },
    )
    assert action["request"]["skill"] == "sdd-research"
    assert action["request"]["step_id"].endswith("investigate-existing")

    action = driver.reply(
        "investigate-existing",
        result={"outcome": "INFEASIBLE", "candidate_alternatives": ["buffered stream"]},
    )
    assert action["request"]["skill"] == "sdd-implement"

    action = driver.reply(
        "resume-implement",
        result={
            "outcome": "NEEDS_PREREQUISITES",
            "affected_tasks": ["T005"],
            "questions": ["Evaluate buffered stream TECH option"],
            "gap_fingerprint": "gap-t005-tech",
        },
    )
    assert action["request"]["skill"] == "sdd-tasks"

    action = driver.reply(
        "derive-prerequisites",
        result={
            "outcome": "TASKS_READY",
            "research_tasks": [{"id": "T009", "mode": "TECH", "question": "Buffered stream?"}],
        },
    )
    assert action["request"]["skill"] == "sdd-research"
    action = driver.reply("investigate-derived", result={"outcome": "FEASIBLE"})
    assert action["request"]["skill"] == "sdd-implement"
    assert driver.reply("resume-implement", result={"outcome": "COMPLETE"})["type"] == "done"


@pytest.mark.parametrize(
    "case",
    ["infeasible_blocked", "unresolved_partial", "tasks_blocked", "no_progress"],
)
def test_speckit_halts_safely_without_false_completion(project, case):
    driver = Driver(project, "speckit", {"spec": "T006"})
    driver.reply("specify")
    driver.answer("speckit_review_spec_verdict")
    driver.reply("tasks", result={"outcome": "TASKS_READY"})

    if case == "tasks_blocked":
        driver.reply(
            "implement",
            result={
                "outcome": "NEEDS_PREREQUISITES",
                "affected_tasks": ["T006"],
                "gap_fingerprint": "gap-t006",
            },
        )
        halted = driver.reply("derive-prerequisites", result={"outcome": "BLOCKED"})
        assert halted["status"] == "failed" and halted["type"] == "resume"
        return

    driver.reply(
        "implement",
        result={
            "outcome": "NEEDS_EVIDENCE",
            "research_tasks": [{"id": "T004"}],
            "completed_tasks": [],
            "gap_fingerprint": "gap-t004",
        },
    )
    if case == "infeasible_blocked":
        driver.reply("investigate-existing", result={"outcome": "INFEASIBLE"})
        halted = driver.reply("resume-implement", result={"outcome": "BLOCKED"})
    elif case == "unresolved_partial":
        driver.reply("investigate-existing", result={"outcome": "UNRESOLVED"})
        halted = driver.reply("resume-implement", result={"outcome": "PARTIAL"})
    else:
        driver.reply("investigate-existing", result={"outcome": "UNRESOLVED"})
        halted = driver.reply(
            "resume-implement",
            result={
                "outcome": "NEEDS_EVIDENCE",
                "research_tasks": [{"id": "T004"}],
                "completed_tasks": [],
                "gap_fingerprint": "gap-t004",
            },
        )
        assert "no progress" in halted["error"].lower()
    assert halted["status"] == "failed" and halted["type"] == "resume"


def awaiting_implementation(project, workflow):
    driver = Driver(project, workflow, {"spec": "Only T007"})
    if workflow == "accept":
        driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
        driver.answer("triage_verdict")
        driver.reply("converge")
    elif workflow == "refactor":
        driver.reply("audit", output="reviewed")
        driver.reply("baseline")
        driver.answer("architecture_verdict")
        driver.reply("tasks")
    else:
        driver.reply("specify")
        driver.answer("speckit_review_spec_verdict")
        driver.reply("tasks")
    return driver


@pytest.mark.parametrize("workflow", ["speckit", "deliver", "refactor", "accept"])
@pytest.mark.parametrize("verdict", ["approve", "reject"])
def test_implementation_gate_records_decision_and_keeps_original_arguments(project, workflow, verdict):
    driver = awaiting_implementation(project, workflow)
    original = driver.next()["request"]
    question = "Proceed with unchecked items for T007?"
    gate_action = driver.reply(
        "implement",
        result={
            "outcome": "NEEDS_DECISION",
            "question": question,
            "options": ["approve", "reject"],
            "affected_tasks": ["T007"],
            "summary": "Unchecked items in checklists/requirements.md",
        },
    )
    assert gate_action["type"] == "gate"
    assert question in gate_action["gate"]["message"]
    assert "requirements.md" in gate_action["gate"]["message"]
    assert gate_action["gate"]["options"] == ["approve", "reject"]
    assert driver.next() == gate_action
    key = "speckit_implement_verdict" if workflow in {"deliver", "speckit"} else "implement_verdict"
    resumed = driver.answer(key, verdict)
    if verdict == "reject":
        assert resumed["status"] == "aborted" and resumed["type"] == "none"
        return
    request = resumed["request"]
    assert request["skill"] == "sdd-implement"
    assert request["args"].startswith(original["args"] + "\n")
    assert 'Recorded decision: "approve"' in request["args"]
    assert question in request["args"]
    assert driver.next()["request"] == request

    # A checklist can require approval before Implement discovers an evidence gap.
    research = driver.reply("resume-implement", result={
        "outcome": "NEEDS_EVIDENCE", "research_tasks": ["T009"], "gap_fingerprint": "gap-1",
    })
    assert research["request"]["skill"] == "sdd-research"
    resumed = driver.reply("investigate-existing", result={"outcome": "FEASIBLE"})
    assert resumed["request"]["args"] == request["args"]
    finished = driver.reply("resume-implement", result={"outcome": "COMPLETE"})
    if workflow in {"refactor", "accept"}:
        assert finished["request"]["step_id"] == "verify"
    else:
        assert finished["type"] == "done"


@pytest.mark.parametrize("workflow", ["speckit", "deliver", "refactor", "accept"])
def test_implementation_requires_a_fresh_verdict_for_each_question(project, workflow):
    driver = awaiting_implementation(project, workflow)
    verdict = "speckit_implement_verdict" if workflow in {"speckit", "deliver"} else "implement_verdict"
    first_question = "Proceed with the checklist exception?"
    second_question = "Use the restricted interface for the selected task?"
    result = {
        "outcome": "NEEDS_DECISION", "question": first_question,
        "options": ["approve", "reject"], "affected_tasks": ["T007"],
    }
    first = driver.reply("implement", result=result)
    assert first["type"] == "gate"
    driver.answer(verdict)
    second = driver.reply("resume-implement", result={**result, "question": second_question})
    assert second["type"] == "gate"
    assert second_question in second["gate"]["message"]
    assert second["gate"]["choice"] is None
    assert first_question not in second["gate"]["message"]
    assert first["gate"]["gate_id"] != second["gate"]["gate_id"]
    before = driver.state.read_bytes()
    with pytest.raises(ValueError, match="does not match the pending gate"):
        driver.engine().resume(driver.run, gate_response=GateResponse(first["gate"]["gate_id"], "approve"))
    assert driver.state.read_bytes() == before

    # A restart or unrelated input cannot consume an earlier approval.
    driver.engine().resume(driver.run)
    assert driver.next() == second
    driver.engine().resume(driver.run, {"spec": "Only T007"})
    assert driver.next() == second

    # A new human choice may have the same text as the earlier choice.
    restored = driver.answer(verdict, "approve")["request"]
    assert first_question in restored["args"] and second_question in restored["args"]
    assert driver.next()["request"] == restored
    finished = driver.reply("resume-implement", result={"outcome": "COMPLETE"})
    if workflow in {"refactor", "accept"}:
        assert finished["request"]["step_id"] == "verify"
    else:
        assert finished["type"] == "done"


@pytest.mark.parametrize("workflow", ["speckit", "deliver", "refactor", "accept"])
@pytest.mark.parametrize("result", [None, {"outcome": "UNKNOWN"}])
def test_implement_requires_a_recognized_domain_outcome(project, workflow, result):
    driver = awaiting_implementation(project, workflow)
    state = driver.state.read_bytes()
    pending = driver.next()
    with pytest.raises(HandoffError, match="domain result|not allowed"):
        driver.reply("implement", result=result)
    assert driver.state.read_bytes() == state
    assert driver.next() == pending


def test_accept_supports_structured_fix_required_and_prerequisite_loop(project):
    accept = Driver(project, "accept", {"spec": "UAT-002 regression"})
    accept.reply("triage", result={"outcome": "FIX_REQUIRED"})
    assert accept.answer("triage_verdict")["request"]["skill"] == "sdd-converge"
    accept.reply("converge")
    action = accept.reply(
        "implement",
        result={
            "outcome": "NEEDS_PREREQUISITES",
            "affected_tasks": ["T012"],
            "gap_fingerprint": "accept-gap-1",
        },
    )
    assert action["request"]["skill"] == "sdd-tasks"
    action = accept.reply("derive-prerequisites", result={"outcome": "EVIDENCE_REUSED"})
    assert action["request"]["skill"] == "sdd-implement"
    assert accept.reply("resume-implement", result={"outcome": "COMPLETE"})["request"]["step_id"] == "verify"
    assert accept.reply("verify")["request"]["step_id"] == "closeout"
    assert accept.reply("closeout")["type"] == "done"


@pytest.mark.parametrize("outcome", ["RATIFIED", "UNCHANGED"])
def test_govern_ratifies_directly_when_evidence_or_phase_is_ready(project, outcome):
    driver = Driver(project, "govern", {"spec": "Set delivery phase to OFFLINE_ITERATION"})
    assert driver.next()["request"]["skill"] == "sdd-constitution"
    done = driver.reply("constitution", result={"outcome": outcome, "version": "1.0.0"})
    assert done["type"] == "done"


def test_govern_synchronizes_evidence_across_batches_with_restart_recovery(project):
    driver = Driver(project, "govern", {"spec": "Ratify SYS-01 and SUB-02 boundaries"})
    action = driver.reply(
        "constitution",
        result={
            "outcome": "NEEDS_EVIDENCE",
            "scope": "sys-repository",
            "mode": "full",
            "roots": ["src"],
            "gaps": ["missing entrypoint coverage"],
            "pending_paths": ["src/main.py", "src/api.py"],
            "record_sha256": "sha-batch-0",
        },
    )
    assert action["request"]["skill"] == "sdd-research"
    assert "constitution-sync for scope sys-repository" in action["request"]["args"]
    assert "src/main.py" in action["request"]["args"]

    # Batch 1 makes partial progress (INCOMPLETE) -> recheck-constitution updates sha & pending_paths
    action = driver.reply(
        "collect-evidence",
        result={"outcome": "INCOMPLETE", "record_sha256": "sha-batch-1"},
    )
    assert action["request"]["skill"] == "sdd-constitution"
    assert action["request"]["step_id"].endswith("recheck-constitution")

    # Simulate process restart mid-loop: reloaded state returns identical pending request
    reloaded = next_action(RunState.load(driver.run, project))
    assert reloaded["request"]["request_id"] == action["request"]["request_id"]

    action = driver.reply(
        "recheck-constitution",
        result={
            "outcome": "NEEDS_EVIDENCE",
            "scope": "sys-repository",
            "mode": "full",
            "roots": ["src"],
            "gaps": ["src/api.py still pending"],
            "pending_paths": ["src/api.py"],
            "record_sha256": "sha-batch-1",
        },
    )
    assert action["request"]["skill"] == "sdd-research"
    action = driver.reply(
        "collect-evidence",
        result={"outcome": "EVIDENCE_READY", "record_sha256": "sha-batch-2"},
    )
    assert action["request"]["skill"] == "sdd-constitution"
    done = driver.reply(
        "recheck-constitution",
        result={"outcome": "RATIFIED", "version": "1.1.0", "record_sha256": "sha-batch-2"},
    )
    assert done["type"] == "done"


@pytest.mark.parametrize(
    "case",
    ["approve_decision", "reject_decision", "research_blocked", "constitution_blocked", "no_progress"],
)
def test_govern_gates_decisions_and_halts_on_blocked_or_no_progress(project, case):
    driver = Driver(project, "govern", {"spec": "Amend repository governance"})
    if case in {"approve_decision", "reject_decision"}:
        gate = driver.reply(
            "constitution",
            result={
                "outcome": "NEEDS_DECISION",
                "decision_kind": "governance",
                "question": "Which inventory scope should be used?",
                "options": ["keep current scope", "narrow the inventory", "reject"],
            },
        )
        assert gate["type"] == "gate"
        assert gate["gate"]["options"] == ["keep current scope", "narrow the inventory", "reject"]
        verdict = "narrow the inventory" if case == "approve_decision" else "reject"
        resumed = driver.answer("governance_verdict", verdict)
        if verdict == "reject":
            assert resumed["status"] == "aborted" and resumed["type"] == "none"
            return
        assert resumed["request"]["skill"] == "sdd-constitution"
        assert 'Recorded governance decision: "narrow the inventory"' in resumed["request"]["args"]
        assert "Which inventory scope should be used?" in resumed["request"]["args"]
        assert driver.reply("recheck-constitution", result={"outcome": "RATIFIED"})["type"] == "done"
        return

    if case == "constitution_blocked":
        halted = driver.reply("constitution", result={"outcome": "BLOCKED"})
        assert halted["status"] == "failed" and halted["type"] == "resume"
        return

    gap_payload = {
        "outcome": "NEEDS_EVIDENCE",
        "scope": "sys-repository",
        "mode": "full",
        "roots": ["."],
        "gaps": ["missing src/core.py"],
        "pending_paths": ["src/core.py"],
        "record_sha256": "sha-stalled",
    }
    driver.reply("constitution", result=gap_payload)
    if case == "research_blocked":
        halted = driver.reply("collect-evidence", result={"outcome": "BLOCKED"})
        assert halted["status"] == "failed" and halted["type"] == "resume"
        return

    driver.reply("collect-evidence", result={"outcome": "INCOMPLETE"})
    halted = driver.reply("recheck-constitution", result=gap_payload)
    assert halted["status"] == "failed" and halted["type"] == "resume"
    assert "no progress" in halted["error"].lower()


@pytest.mark.parametrize("phase", ["OFFLINE_ITERATION", "ONLINE_MAINTENANCE", "reject"])
def test_govern_records_delivery_phase_and_online_baseline(project, phase):
    driver = Driver(project, "govern", {"spec": "Bootstrap repository governance"})
    decision = {"outcome": "NEEDS_DECISION", "decision_kind": "delivery_phase"}
    gate = driver.reply("constitution", result=decision)
    assert gate["gate"]["options"] == ["OFFLINE_ITERATION", "ONLINE_MAINTENANCE", "reject"]
    action = driver.answer("delivery_phase", phase)
    if phase == "reject":
        assert action["status"] == "aborted" and action["type"] == "none"
        return
    baseline = ""
    if phase == "ONLINE_MAINTENANCE":
        assert action["type"] == "gate" and action["gate"]["allow_text"] is True
        assert action["gate"]["options"] == ["reject"]
        assert driver.next() == action
        assert driver.answer("compatibility_baseline", "") == action
        baseline = "v1.2.3"
        action = driver.answer("compatibility_baseline", baseline)
    request = action["request"]
    assert request["skill"] == "sdd-constitution"
    assert f'Confirmed delivery phase: "{phase}"' in request["args"]
    assert f'Confirmed compatibility baseline: "{baseline}"' in request["args"]
    assert driver.next()["request"] == request
    with pytest.raises(HandoffError, match="evidence"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(request["request_id"], "completed", result={"outcome": "RATIFIED"}),
        )
    assert driver.next()["request"] == request
    research = driver.reply("recheck-constitution", result={"outcome": "NEEDS_EVIDENCE", "scope": "sys-repository"})
    assert research["request"]["skill"] == "sdd-research"
    resumed = driver.reply("collect-evidence", result={"outcome": "EVIDENCE_READY"})
    assert resumed["request"]["args"] == request["args"]
    assert driver.reply("recheck-constitution", result={"outcome": "RATIFIED"})["type"] == "done"


def test_govern_generic_approval_cannot_supply_a_delivery_phase(project):
    driver = Driver(project, "govern")
    driver.reply("constitution", result={"outcome": "NEEDS_DECISION", "decision_kind": "delivery_phase"})
    before = driver.next()
    with pytest.raises(ValueError, match="Invalid gate response"):
        driver.answer("delivery_phase", "approve")
    assert driver.next() == before


def test_govern_reopens_online_baseline_after_constitution_rejects_a_release(project):
    driver = Driver(project, "govern", {"spec": "Bootstrap repository governance"})
    driver.reply("constitution", result={"outcome": "NEEDS_DECISION", "decision_kind": "delivery_phase"})
    first = driver.answer("delivery_phase", "ONLINE_MAINTENANCE")
    assert first["gate"]["allow_text"]
    invalid = driver.answer("compatibility_baseline", "unknown-release")
    assert 'Confirmed compatibility baseline: "unknown-release"' in invalid["request"]["args"]
    correction = driver.reply("recheck-constitution", result={
        "outcome": "NEEDS_DECISION",
        "decision_kind": "compatibility_baseline",
        "question": "Which existing release should the constitution use?",
        "summary": "unknown-release is not an existing release.",
        "options": ["reject"],
    })
    assert correction["type"] == "gate" and correction["gate"]["allow_text"] is True
    assert "unknown-release" in correction["gate"]["message"]
    assert correction["gate"]["gate_id"] != first["gate"]["gate_id"]
    with pytest.raises(ValueError, match="does not match the pending gate"):
        driver.engine().resume(
            driver.run, gate_response=GateResponse(first["gate"]["gate_id"], "unknown-release")
        )
    driver.engine().resume(driver.run)
    assert driver.next() == correction
    corrected = driver.answer("compatibility_baseline", "v0.1.0")["request"]
    assert 'Confirmed delivery phase: "ONLINE_MAINTENANCE"' in corrected["args"]
    assert 'Confirmed compatibility baseline: "v0.1.0"' in corrected["args"]
    assert "unknown-release" not in corrected["args"]
    assert driver.next()["request"] == corrected
    assert driver.reply("recheck-constitution", result={"outcome": "RATIFIED"})["type"] == "done"


def test_govern_distinct_questions_each_require_their_own_verdict(project):
    driver = Driver(project, "govern")
    decision = {"outcome": "NEEDS_DECISION", "decision_kind": "governance",
                "options": ["approve", "reject"]}
    first = driver.reply("constitution", result={**decision, "question": "Ratify the initial principle?"})
    assert first["type"] == "gate"
    driver.answer("governance_verdict")
    second = driver.reply("recheck-constitution", result={**decision, "question": "Narrow the declared system boundary?"})
    assert second["type"] == "gate"
    assert second["gate"]["gate_id"] != first["gate"]["gate_id"]
    assert "Narrow the declared system boundary?" in second["gate"]["message"]
    resumed = driver.answer("governance_verdict")["request"]
    assert "Ratify the initial principle?" in resumed["args"]
    assert "Narrow the declared system boundary?" in resumed["args"]
    assert driver.reply("recheck-constitution", result={"outcome": "RATIFIED"})["type"] == "done"
