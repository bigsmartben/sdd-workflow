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

    def reply(self, step, output=None, status="completed", result=None, evidence=None):
        import re

        action = self.next()
        assert action["type"] == "request"
        request = action["request"]
        normalized_id = re.sub(r":\d+$", "", request["step_id"])
        assert normalized_id.endswith(step), request
        if evidence is None:
            safe_step = re.sub(r"[^A-Za-z0-9_.-]", "_", request["step_id"])
            ev_name = f"{safe_step}.txt"
            (self.root / ev_name).write_text(f"Fixture for {step}", encoding="utf-8")
            evidence = [ev_name]
        self.engine().resume(self.run, outcome=build_outcome(
            request["request_id"], status, output=output, evidence=evidence, result=result,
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


@pytest.mark.parametrize("auth_mode", ["AUTHORIZED", "approve", "reject", "BLOCKED"])
def test_deliver_starts_from_approved_contract_and_gates_authorization(project, auth_mode):
    import json

    driver = Driver(project, "deliver", {"spec": "specs/001-wrong-char-retry/v1/spec.md"})
    assert driver.next()["request"]["step_id"] == "verify-authorization"
    assert not (project / ".sdd/workflows/speckit/workflow.yml").exists()

    if auth_mode == "BLOCKED":
        halted = driver.reply("verify-authorization", result={"outcome": "BLOCKED"})
        assert halted["status"] == "failed" and halted["type"] == "resume"
        return

    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(project)
    if auth_mode in {"approve", "reject"}:
        gate_action = driver.reply(
            "verify-authorization",
            result={"outcome": "NEEDS_AUTHORIZATION", "summary": "Missing DELIVERY_AUTHORIZATION"},
        )
        assert gate_action["type"] == "gate"
        assert gate_action["gate"]["options"] == ["approve", "reject"]
        assert not gate_action["gate"].get("allow_text")
        resumed = driver.answer("authorize_delivery", auth_mode)
        if auth_mode == "reject":
            assert resumed["status"] == "aborted" and resumed["type"] == "none"
            assert "reject" in resumed["error"].lower()
            return
        assert resumed["request"]["step_id"] == "record-authorization"
        assert "DELIVERY_AUTHORIZATION" in resumed["request"]["prompt"]
        inv = driver.reply("record-authorization", result=exit_fx["auth"])
    else:
        inv = driver.reply("verify-authorization", result=exit_fx["auth"])

    assert inv["request"]["step_id"] == "inventory-gaps"
    assert driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})["request"]["skill"] == "sdd-tasks"
    assert driver.reply("tasks", result={"outcome": "TASKS_READY"})["request"]["skill"] == "sdd-implement"
    assert driver.reply("implement", result={"outcome": "COMPLETE"})["request"]["step_id"] == "verify-deliverable"
    assert driver.reply("verify-deliverable", result=exit_fx["deliverable"])["request"]["skill"] == "sdd-converge"
    assert driver.reply("converge", result=exit_fx["converge"])["request"]["step_id"] == "handoff-acceptance"
    done = driver.reply("handoff-acceptance", result=exit_fx["handoff"], evidence=[exit_fx["state_path"]])
    assert done["type"] == "done"

    dispatched = [
        entry.get("output", {}).get("request", {}).get("skill")
        for entry in json.loads(driver.state.read_text(encoding="utf-8"))["step_results"].values()
        if isinstance(entry, dict)
    ]
    assert "sdd-specify" not in dispatched


def test_deliver_supports_batch_scoping_dependency_conflict_and_takeover(project):
    import json

    # Batch scope ("错题重练") propagates into tasks and implement
    batch = Driver(project, "deliver", {"spec": "specs/001-wrong-char-retry/v1/spec.md scope:错题重练"})
    batch.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    tasks_req = batch.reply(
        "inventory-gaps",
        result={"outcome": "GAPS_INVENTORIED", "included": ["US1", "错题重练"]},
    )["request"]
    assert tasks_req["skill"] == "sdd-tasks"
    assert "错题重练" in tasks_req["args"]
    assert batch.reply("tasks", result={"outcome": "TASKS_READY"})["request"]["skill"] == "sdd-implement"

    # Unapproved dependency conflict in batch halts safely
    conflict = Driver(project, "deliver", {"spec": "scope:错题重练"})
    conflict.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    halted = conflict.reply("inventory-gaps", result={"outcome": "BLOCKED"})
    assert halted["status"] == "failed" and halted["type"] == "resume"

    # Existing implementation takeover with ALREADY_SATISFIED skips tasks/implement
    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(project)
    takeover = Driver(project, "deliver", {"spec": "specs/001-wrong-char-retry/v1/spec.md takeover"})
    takeover.reply("verify-authorization", result=exit_fx["auth"])
    verify = takeover.reply("inventory-gaps", result={"outcome": "ALREADY_SATISFIED"})
    assert verify["request"]["step_id"] == "verify-deliverable"
    takeover.reply("verify-deliverable", result=exit_fx["deliverable"])
    takeover.reply("converge", result=exit_fx["converge"])
    done = takeover.reply("handoff-acceptance", result=exit_fx["handoff"], evidence=[exit_fx["state_path"]])
    assert done["type"] == "done"
    dispatched = [
        entry.get("output", {}).get("request", {}).get("skill")
        for entry in json.loads(takeover.state.read_text(encoding="utf-8"))["step_results"].values()
        if isinstance(entry, dict)
    ]
    assert "sdd-tasks" not in dispatched and "sdd-implement" not in dispatched


def test_deliver_converge_detects_omission_and_loops_remediation_until_converged(project):
    import re

    def _base_step(step_id: str) -> str:
        return re.sub(r":\d+$", "", step_id)

    driver = Driver(project, "deliver", {"spec": "specs/001-wrong-char-retry/v1/spec.md"})
    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(project)
    driver.reply("verify-authorization", result=exit_fx["auth"])
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    driver.reply("implement", result={"outcome": "COMPLETE"})

    driver.reply("verify-deliverable", result={"outcome": "DEVIATIONS_FOUND"})
    rem_req = driver.reply(
        "converge",
        result={
            "outcome": "TASKS_APPENDED",
            "gap_fingerprint": "missing:全对时隐藏入口",
            "evidence_refs": ["verify-deliverable.txt"],
        },
    )
    assert _base_step(rem_req["request"]["step_id"]).endswith("remediate-implement")

    # Iteration 1: NEEDS_DECISION gate inside remediation loop
    gate = driver.reply(
        "remediate-implement",
        result={
            "outcome": "NEEDS_DECISION",
            "question": "Hide wrong-book entry on empty set (全对时隐藏入口)?",
            "options": ["approve", "reject"],
            "affected_tasks": ["T021"],
            "gap_fingerprint": "gap-rem-dec",
        },
    )
    assert gate["type"] == "gate"
    next_rem = driver.answer("rem_dec", "approve")
    assert _base_step(next_rem["request"]["step_id"]).endswith("remediate-implement")
    assert 'Recorded decision: "approve"' in next_rem["request"]["args"]

    # Iteration 2: NEEDS_PREREQUISITES + derived research
    prereq = driver.reply(
        "remediate-implement",
        result={
            "outcome": "NEEDS_PREREQUISITES",
            "affected_tasks": ["T021"],
            "questions": ["Verify empty wrong-book DOM hook"],
            "gap_fingerprint": "gap-rem-prereq",
        },
    )
    assert _base_step(prereq["request"]["step_id"]).endswith("remediate-prerequisites")
    res_derived = driver.reply(
        "remediate-prerequisites",
        result={"outcome": "TASKS_READY", "research_tasks": [{"id": "T022", "mode": "MOD"}]},
    )
    assert _base_step(res_derived["request"]["step_id"]).endswith("remediate-derived-research")
    after_research = driver.reply("remediate-derived-research", result={
        "outcome": "CONDITIONALLY_FEASIBLE", "summary": "T022 requires a verified empty-set hook",
    })["request"]
    assert _base_step(after_research["step_id"]).endswith("remediate-implement")
    assert "CONDITIONALLY_FEASIBLE" in after_research["args"]
    assert "T022 requires a verified empty-set hook" in after_research["args"]

    # Iteration 3: NEEDS_EVIDENCE direct research
    ev_req = driver.reply(
        "remediate-implement",
        result={
            "outcome": "NEEDS_EVIDENCE",
            "research_tasks": [{"id": "T023", "mode": "MOD"}],
            "gap_fingerprint": "gap-rem-evd",
        },
    )
    assert _base_step(ev_req["request"]["step_id"]).endswith("remediate-research")
    after_research = driver.reply("remediate-research", result={"outcome": "FEASIBLE"})["request"]
    assert _base_step(after_research["step_id"]).endswith("remediate-implement")
    assert 'Existing prerequisite research: {"outcome": "FEASIBLE"}' in after_research["args"]

    # Iteration 4: COMPLETE -> remediate-verify-deliverable -> recheck-converge CONVERGED -> handoff
    re_verify = driver.reply(
        "remediate-implement",
        result={"outcome": "COMPLETE", "completed_tasks": ["T021", "T022", "T023"]},
    )
    assert _base_step(re_verify["request"]["step_id"]).endswith("remediate-verify-deliverable")
    recheck = driver.reply("remediate-verify-deliverable", result=exit_fx["deliverable"])
    assert _base_step(recheck["request"]["step_id"]).endswith("recheck-converge")
    handoff = driver.reply("recheck-converge", result=exit_fx["converge"])
    assert handoff["request"]["step_id"] == "handoff-acceptance"
    assert driver.reply("handoff-acceptance", result=exit_fx["handoff"], evidence=[exit_fx["state_path"]])["type"] == "done"


@pytest.mark.parametrize("case", ["missing_env", "contract_conflict", "no_progress"])
def test_deliver_halts_on_contract_conflict_missing_env_and_remediation_no_progress(project, case):
    driver = Driver(project, "deliver", {"spec": "specs/001-wrong-char-retry/v1/spec.md"})
    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(project)
    driver.reply("verify-authorization", result=exit_fx["auth"])
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    driver.reply("implement", result={"outcome": "COMPLETE"})

    if case == "missing_env":
        halted = driver.reply("verify-deliverable", result={"outcome": "BLOCKED"})
        assert halted["status"] == "failed" and halted["type"] == "resume"
        return

    driver.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY"})
    if case == "contract_conflict":
        halted = driver.reply("converge", result={"outcome": "CONTRACT_CONFLICT"})
        assert halted["status"] == "failed" and halted["type"] == "resume"
        return

    stalled_converge = {"outcome": "TASKS_APPENDED", "gap_fingerprint": "gap-stalled"}
    stalled_impl = {"outcome": "COMPLETE", "completed_tasks": [], "gap_fingerprint": "gap-stalled"}
    driver.reply("converge", result=stalled_converge)
    driver.reply("remediate-implement", result=stalled_impl)
    driver.reply("remediate-verify-deliverable", result={"outcome": "DEVIATIONS_FOUND"})
    driver.reply("recheck-converge", result=stalled_converge)
    driver.reply("remediate-implement", result=stalled_impl)
    driver.reply("remediate-verify-deliverable", result={"outcome": "DEVIATIONS_FOUND"})
    halted = driver.reply("recheck-converge", result=stalled_converge)
    assert halted["status"] == "failed" and "no progress" in halted["error"].lower()


def test_deliver_contract_check_enforces_uat_readonly_and_evidence_freshness(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    fixtures_dir = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
    proj = tmp_path / "deliver_proj"
    shutil.copytree(fixtures_dir / "reference_product", proj)
    core_install(proj, source="example-pin")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    uat_path = proj / "specs" / "001-wrong-char-retry" / "v1" / "uat.md"
    uat_before = uat_path.read_bytes()

    deliver_valid = json.loads((fixtures_dir / "deliver_valid.json").read_text(encoding="utf-8"))
    deliver_invalid = json.loads((fixtures_dir / "deliver_invalid.json").read_text(encoding="utf-8"))
    evd_file = proj / "evd-010.json"
    evd_file.write_text(
        json.dumps(deliver_valid["state_ready_for_acceptance"]["evidence_records"][0]),
        encoding="utf-8",
    )

    ok = subprocess.run(
        [
            sys.executable, str(validator), "check-evidence",
            "--evidence", str(evd_file), "--product-version", "1.0.0",
            "--contract-id", "wrong-char-retry", "--contract-revision", "v1",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr

    stale_version = subprocess.run(
        [
            sys.executable, str(validator), "check-evidence",
            "--evidence", str(evd_file), "--product-version", "2.0.0",
            "--contract-id", "wrong-char-retry", "--contract-revision", "v1",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert stale_version.returncode == 1

    stale_contract = subprocess.run(
        [
            sys.executable, str(validator), "check-evidence",
            "--evidence", str(evd_file), "--product-version", "1.0.0",
            "--contract-id", "wrong-char-retry", "--contract-revision", "v2",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert stale_contract.returncode == 1

    ready_state = proj / "state-ready.json"
    ready_state.write_text(json.dumps(deliver_valid["state_ready_for_acceptance"]), encoding="utf-8")
    state_ok = subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(ready_state), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert state_ok.returncode == 0, state_ok.stdout + state_ok.stderr

    missing_ev_state = proj / "state-missing.json"
    missing_ev_state.write_text(json.dumps(deliver_invalid["missing_evidence_for_ready"]), encoding="utf-8")
    state_fail = subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(missing_ev_state), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert state_fail.returncode == 1
    assert uat_path.read_bytes() == uat_before


@pytest.mark.parametrize(
    ("refactor_type", "baseline_step"),
    [
        ("RESPONSIBILITY_ALIGNMENT", "baseline-responsibility"),
        ("DATA_FLOW_ALIGNMENT", "baseline-data-flow"),
        ("ALGORITHM_OPTIMIZATION", "baseline-algorithm"),
        ("INFRASTRUCTURE_MIGRATION", "baseline-infrastructure"),
        ("COMPOSITE", "baseline-composite"),
    ],
)
@pytest.mark.parametrize("close_outcome", ["REFACTOR_VERIFIED", "PHASE_COMPLETED"])
def test_refactor_supports_all_five_types_and_staged_dual_verification(
    project, refactor_type, baseline_step, close_outcome
):
    import json

    driver = Driver(project, "refactor", {"spec": f"Cross-module {refactor_type} refactor (#35)"})
    diag = driver.next()["request"]
    assert diag["step_id"] == "scope-and-diagnose"
    before = driver.state.read_bytes()
    with pytest.raises(HandoffError, match="evidence"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                diag["request_id"],
                "completed",
                result={"outcome": "DIAGNOSED", "refactor_type": refactor_type},
            ),
        )
    assert driver.state.read_bytes() == before

    base_req = driver.reply(
        "scope-and-diagnose",
        result={"outcome": "DIAGNOSED", "refactor_type": refactor_type},
    )["request"]
    assert base_req["step_id"] == baseline_step

    driver.reply(baseline_step, result={"outcome": "BASELINES_READY"})
    gate = _prepare_refactor_package(driver)["gate"]
    assert gate["step_id"] == "review-refactor-plan"
    assert f"{baseline_step}.txt" in gate["message"]

    auth_req = driver.answer("review_refactor_plan", "approve")["request"]
    assert auth_req["step_id"] == "record-refactor-auth"
    assert "REFACTOR_AUTHORIZATION" in auth_req["prompt"]
    assert driver.reply("record-refactor-auth", result={"outcome": "AUTHORIZED"})["request"]["skill"] == "sdd-tasks"
    assert driver.reply("tasks", result={"outcome": "TASKS_READY"})["request"]["skill"] == "sdd-implement"

    impl_outcome = "COMPLETE" if close_outcome == "REFACTOR_VERIFIED" else "PHASE_COMPLETED"
    verify_req = driver.reply("implement", result={"outcome": impl_outcome})["request"]
    assert verify_req["step_id"] == "verify"
    assert "BEHAVIOR_BASELINE" in verify_req["prompt"] and "REFACTOR_TARGET_CHECK" in verify_req["prompt"]

    converge_req = driver.reply("verify", result={"outcome": close_outcome})["request"]
    assert converge_req["skill"] == "sdd-converge"
    closeout_req = driver.reply("converge", result={"outcome": "CONVERGED"})["request"]
    assert closeout_req["step_id"] == "closeout"
    assert driver.reply("closeout", result={"outcome": close_outcome, "human_decision_state": "PENDING"})["type"] == "done"

    dispatched = [
        entry.get("output", {}).get("request", {}).get("skill")
        for entry in json.loads(driver.state.read_text(encoding="utf-8"))["step_results"].values()
        if isinstance(entry, dict)
    ]
    assert "sdd-specify" not in dispatched


def test_refactor_clarifies_vague_request_skips_satisfied_and_halts_missing_type_or_baseline(project):
    import json

    # Vague cleanup request enters clarify-scope gate before any baselines or edits
    vague = Driver(project, "refactor", {"spec": "模块太乱，优化一下"})
    gate = vague.reply(
        "scope-and-diagnose",
        result={"outcome": "NEEDS_CLARIFICATION", "question": "Specify module boundary, type, and target metric."},
    )
    assert gate["type"] == "gate" and gate["gate"]["options"] == ["confirm", "reject"]
    assert gate["gate"]["allow_text"] is True
    confirmed = vague.answer("clarify_scope", "Align data flow in retry store; single writer; no semantic drift")["request"]
    assert confirmed["step_id"] == "rediagnose-scope"
    base_req = vague.reply("rediagnose-scope", result={"outcome": "DIAGNOSED", "refactor_type": "DATA_FLOW_ALIGNMENT"})["request"]
    assert base_req["step_id"] == "baseline-data-flow"

    # Rejecting clarification aborts cleanly
    vague_reject = Driver(project, "refactor", {"spec": "模块太乱，优化一下"})
    vague_reject.reply("scope-and-diagnose", result={"outcome": "NEEDS_CLARIFICATION"})
    assert vague_reject.answer("clarify_scope", "reject")["status"] == "aborted"

    # ALREADY_SATISFIED skips baselines, tasks, implement, converge and closes out directly
    satisfied = Driver(project, "refactor", {"spec": "Verify retry scoring responsibility already centralized"})
    closeout_req = satisfied.reply("scope-and-diagnose", result={"outcome": "ALREADY_SATISFIED"})["request"]
    assert closeout_req["step_id"] == "closeout"
    assert satisfied.reply("closeout", result={"outcome": "ALREADY_SATISFIED"})["type"] == "done"
    dispatched = [
        entry.get("output", {}).get("request", {}).get("skill")
        for entry in json.loads(satisfied.state.read_text(encoding="utf-8"))["step_results"].values()
        if isinstance(entry, dict)
    ]
    assert "sdd-tasks" not in dispatched and "sdd-implement" not in dispatched and "sdd-specify" not in dispatched

    # BASELINE_INSUFFICIENT and unknown refactor_type fail closed without auto-invoking Specify
    insufficient = Driver(project, "refactor", {"spec": "Optimize missing-spec component"})
    halted_ins = insufficient.reply("scope-and-diagnose", result={"outcome": "BASELINE_INSUFFICIENT"})
    assert halted_ins["status"] == "failed" and halted_ins["type"] == "resume"

    bad_type = Driver(project, "refactor", {"spec": "Unknown type test"})
    halted_type = bad_type.reply("scope-and-diagnose", result={"outcome": "DIAGNOSED", "refactor_type": "UNKNOWN"})
    assert halted_type["status"] == "failed" and halted_type["type"] == "resume"


@pytest.mark.parametrize("stop_at", ["scope", "baseline", "review", "implement", "regression", "target_not_met"])
def test_refactor_halts_on_semantic_regression_target_failure_and_failed_prerequisites(project, stop_at):
    driver = Driver(project, "refactor", {"spec": "Migrate SQLite order storage to PostgreSQL with pagination parity"})
    if stop_at == "scope":
        assert driver.reply("scope-and-diagnose", status="failed")["type"] == "resume"
        return
    driver.reply("scope-and-diagnose", result={"outcome": "DIAGNOSED", "refactor_type": "INFRASTRUCTURE_MIGRATION"})
    if stop_at == "baseline":
        assert driver.reply("baseline-infrastructure", result={"outcome": "BASELINE_INSUFFICIENT"})["status"] == "failed"
        return
    driver.reply("baseline-infrastructure", result={"outcome": "BASELINES_READY"})
    _prepare_refactor_package(driver)
    if stop_at == "review":
        assert driver.answer("review_refactor_plan", "reject")["status"] == "aborted"
        return
    driver.answer("review_refactor_plan", "approve")
    driver.reply("record-refactor-auth", result={"outcome": "AUTHORIZED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY"})
    if stop_at == "implement":
        assert driver.reply("implement", result={"outcome": "PARTIAL"})["status"] == "failed"
        return
    driver.reply("implement", result={"outcome": "COMPLETE"})
    verify_outcome = "REGRESSION_DETECTED" if stop_at == "regression" else "TARGET_NOT_MET"
    halted = driver.reply("verify", result={"outcome": verify_outcome})
    assert halted["status"] == "failed" and halted["type"] == "resume"


def test_refactor_contract_check_enforces_dual_baselines_and_authorization(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    fixtures_dir = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
    proj = tmp_path / "refactor_proj"
    shutil.copytree(fixtures_dir / "reference_product", proj)
    core_install(proj, source="example-pin")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    ref_valid = json.loads((fixtures_dir / "refactor_valid.json").read_text(encoding="utf-8"))
    ref_invalid = json.loads((fixtures_dir / "refactor_invalid.json").read_text(encoding="utf-8"))

    auth_file = proj / "dec-030.json"
    auth_file.write_text(json.dumps(ref_valid["refactor_authorization"]), encoding="utf-8")
    assert subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(auth_file), "--required-kind", "REFACTOR_AUTHORIZATION",
            "--object-id", "REF-001", "--version", "1.0",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    ).returncode == 0

    dual_ok = proj / "state-dual-ok.json"
    dual_ok.write_text(json.dumps(ref_valid["state_dual_verified"]), encoding="utf-8")
    assert subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(dual_ok), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    ).returncode == 0

    single_fail = proj / "state-single-fail.json"
    single_fail.write_text(json.dumps(ref_invalid["behavior_only_missing_target_check"]), encoding="utf-8")
    assert subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(single_fail), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    ).returncode == 1


@pytest.mark.parametrize(
    "decision",
    ["partial_direct", "no_fix", "retriage_then_approve", "reject"],
)
def test_accept_mixed_six_item_batch_partial_authorization_and_direct_fix_without_tasks(project, decision):
    import json
    import re

    def _base_step(step_id: str) -> str:
        return re.sub(r":\d+$", "", step_id)

    batch = "重练出现全部题目；全对仍有入口；手机按钮遮挡；想看七天错题；成绩规则不明；偶尔无声"
    driver = Driver(project, "accept", {"spec": batch})
    assert driver.next()["request"]["step_id"] == "prepare-acceptance"
    request = driver.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})["request"]
    assert request["skill"] == "sdd-triage"
    assert not (project / "specs/001-demo/tasks.md").exists()
    before = driver.state.read_bytes()
    with pytest.raises(HandoffError, match="evidence"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(request["request_id"], "completed", result={"outcome": "FIX_REQUIRED"}),
        )
    assert driver.state.read_bytes() == before

    if decision == "no_fix":
        gate = driver.reply("triage", result={"outcome": "NO_FIX_REQUIRED"})["gate"]
        assert gate["options"] == ["approve-all", "approve-partial", "defer", "retriage", "reject"]
        assert gate["allow_text"] is True
        rec = driver.answer("review_triage", "defer")["request"]
        assert rec["step_id"].endswith("record-fix-authorization")
        evaluate = driver.reply("record-fix-authorization", result={"outcome": "NO_FIX_AUTHORIZED"})["request"]
        assert evaluate["step_id"] == "evaluate-round"
        closeout = driver.reply("evaluate-round", result={"outcome": "NO_FIX_REQUIRED"})["request"]
        assert closeout["step_id"] == "closeout"
        assert "sdd-wf-specify" in closeout["prompt"]
        assert driver.reply("closeout", result={"outcome": "NO_FIX_REQUIRED"})["type"] == "done"
        return

    gate = driver.reply("triage", result={"outcome": "FIX_REQUIRED"})["gate"]
    assert gate["step_id"].endswith("review-triage") and "triage.txt" in gate["message"]

    if decision == "reject":
        aborted = driver.answer("review_triage", "reject")
        assert aborted["status"] == "aborted" and aborted["type"] == "none"
        return

    if decision == "retriage_then_approve":
        retriage_req = driver.answer("review_triage", "retriage")["request"]
        assert _base_step(retriage_req["step_id"]).endswith("triage")
        assert retriage_req["step_id"] != request["step_id"]
        assert retriage_req["skill"] == "sdd-triage"
        second_gate = driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
        assert second_gate["type"] == "gate"
        rec_req = driver.answer("review_triage", "approve-all")["request"]
        assert "record-fix-authorization" in rec_req["step_id"]
        assert "review-triage-loop_triage_1.txt" in rec_req["prompt"]
        converge = driver.reply(
            "record-fix-authorization",
            result={"outcome": "FIX_AUTHORIZED", "repair_mode": "USE_TASKS"},
        )["request"]
        assert converge["skill"] == "sdd-converge"
        return

    # Partial authorization on the 6-item batch: fix F-001 & F-002 only, defer F-003, via DIRECT_FIX (no tasks.md)
    from tests.workflows._exit_fixtures import stage_accept_exit

    acc_fx = stage_accept_exit(project, findings=("F-001", "F-002"), prefix="six")
    rec = driver.answer("review_triage", "approve F-001, F-002; defer F-003")["request"]
    assert _base_step(rec["step_id"]).endswith("record-fix-authorization")
    assert "approve F-001, F-002; defer F-003" in rec["prompt"]

    direct = driver.reply(
        "record-fix-authorization",
        result={
            "outcome": "FIX_AUTHORIZED",
            "included": ["F-001", "F-002"],
            "excluded": ["F-003", "F-004", "F-005", "F-006"],
            "repair_mode": "DIRECT_FIX",
        },
    )["request"]
    assert direct["step_id"] == "direct-fix"
    assert "F-001" in direct["prompt"] and "F-003" in direct["prompt"]

    scope_gate = driver.reply(
        "direct-fix",
        result={"outcome": "SCOPE_EXCEEDED", "summary": "F-002 shares hide helper with another view"},
    )
    assert scope_gate["type"] == "gate"
    assert scope_gate["gate"]["options"] == ["authorize-expanded-scope", "pause-affected", "reject"]
    resumed_scope = driver.answer("scope", "pause-affected")["request"]
    assert resumed_scope["step_id"] == "resume-direct-scope"
    verify = driver.reply("resume-direct-scope", result={"outcome": "PARTIAL"})["request"]
    assert verify["step_id"] == "verify"
    assert "REGRESSION_CHECK" in verify["prompt"]
    evaluate = driver.reply("verify", result={"outcome": "PARTIAL"})["request"]
    assert evaluate["step_id"] == "evaluate-round"
    closeout = driver.reply("evaluate-round", result={"outcome": "READY_FOR_REACCEPTANCE", "product_version": "1.0.1"})["request"]
    assert closeout["step_id"] == "closeout"
    assert "ACCEPTED" in closeout["prompt"] and "sdd-wf-specify" in closeout["prompt"]
    done = driver.reply("closeout", result=acc_fx["reaccept"], evidence=[acc_fx["reaccept_path"]])
    assert done["type"] == "done"

    dispatched = [
        entry.get("output", {}).get("request", {}).get("skill")
        for entry in json.loads(driver.state.read_text(encoding="utf-8"))["step_results"].values()
        if isinstance(entry, dict)
    ]
    assert "sdd-converge" not in dispatched and "sdd-implement" not in dispatched


@pytest.mark.parametrize(
    "stop_at", ["prepare", "triage", "review", "converge", "implement", "verify", "evaluate-round", "closeout"]
)
def test_accept_does_not_cross_failed_prerequisites(project, stop_at):
    driver = Driver(project, "accept")
    if stop_at == "prepare":
        assert driver.reply("prepare-acceptance", status="failed")["type"] == "resume"
        return
    driver.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
    if stop_at == "triage":
        assert driver.reply("triage", status="failed")["type"] == "resume"
        return
    driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
    if stop_at == "review":
        outcome = driver.answer("review_triage", "reject")
        assert outcome["status"] == "aborted" and outcome["type"] == "none"
        return
    driver.answer("review_triage", "approve-all")
    from tests.workflows._exit_fixtures import stage_accept_exit

    acc_fx = stage_accept_exit(project, findings=("F-001",), prefix="prereq")
    driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "repair_mode": "USE_TASKS"})
    for step, result, ev in (
        ("converge", {"outcome": "TASKS_APPENDED"}, None),
        ("implement", {"outcome": "COMPLETE"}, None),
        ("verify", acc_fx["verified"], [acc_fx["verified_path"]]),
        ("evaluate-round", {"outcome": "READY_FOR_REACCEPTANCE", "product_version": "1.0.1"}, None),
        ("closeout", acc_fx["reaccept"], [acc_fx["reaccept_path"]]),
    ):
        if step == stop_at:
            assert driver.reply(step, status="failed")["type"] == "resume"
            return
        driver.reply(step, result=result, evidence=ev)


def test_entries_install_upgrade_and_repair(project):
    names = {"accept", "explore", "deliver", "refactor", "specify"}
    skills = project / ".sdd/skills"
    assert not (skills / "sdd-wf-speckit").exists()
    assert not (skills / "sdd-wf-govern").exists()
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
    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(project)
    driver = Driver(project, "deliver", {"spec": "only T003"})
    driver.reply("verify-authorization", result=exit_fx["auth"])
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    tasks_req_id = driver.next()["request"]["request_id"]
    original_implement_args = driver.reply("tasks", result={"outcome": "TASKS_READY"})["request"]["args"]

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
    (project / "evd.txt").write_text("evidence", encoding="utf-8")
    with pytest.raises(HandoffError):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                tasks_req_id, "completed", evidence=["evd.txt"], result={"outcome": "TASKS_READY"}
            ),
        )
    with pytest.raises(HandoffError, match="not allowed"):
        driver.engine().resume(
            driver.run,
            outcome=build_outcome(
                research_req_id, "completed", evidence=["evd.txt"], result={"outcome": "UNKNOWN_VERDICT"}
            ),
        )
    with pytest.raises(HandoffError, match="routing"):
        build_outcome(
            research_req_id,
            "completed",
            evidence=["evd.txt"],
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
    assert action["request"]["args"].startswith(original_implement_args + "\n")
    assert "only T003" in action["request"]["args"].splitlines()[0]
    assert "specs/001/research/mod-hook.md" in action["request"]["args"]

    verification = driver.reply("resume-implement", result={"outcome": "COMPLETE"})
    assert verification["request"]["step_id"] == "verify-deliverable"
    assert driver.reply("verify-deliverable", result=exit_fx["deliverable"])["request"]["skill"] == "sdd-converge"
    assert driver.reply("converge", result=exit_fx["converge"])["request"]["step_id"] == "handoff-acceptance"
    done = driver.reply("handoff-acceptance", result=exit_fx["handoff"], evidence=[exit_fx["state_path"]])
    assert done["type"] == "done"

    events = [json.loads(line) for line in driver.log.read_text(encoding="utf-8").splitlines()]
    assert all("execution_path" not in e for e in events)
    loaded_state = RunState.load(driver.run, project)
    dispatched = []
    for e in events:
        if e.get("event") != "step_completed" or e.get("status") != "completed":
            continue
        output = (loaded_state.step_results.get(e["step_id"]) or {}).get("output") or {}
        command = (output.get("request") or {}).get("operation", "")
        if command.startswith("speckit."):
            outcome = (output.get("result") or {}).get("outcome")
            dispatched.append((command, outcome))
    assert dispatched == [
        ("speckit.tasks", "TASKS_READY"),
        ("speckit.implement", "NEEDS_PREREQUISITES"),
        ("speckit.tasks", "TASKS_READY"),
        ("speckit.research", "FEASIBLE"),
        ("speckit.implement", "COMPLETE"),
        ("speckit.converge", "CONVERGED"),
    ]


def test_deliver_skips_research_when_tasks_reuses_existing_evidence(project):
    driver = Driver(project, "deliver", {"spec": "T002"})
    driver.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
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
    assert driver.reply("resume-implement", result={"outcome": "COMPLETE"})["request"]["step_id"] == "verify-deliverable"


def test_deliver_handles_infeasible_finding_with_tech_alternative(project):
    driver = Driver(project, "deliver", {"spec": "T005"})
    driver.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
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
    assert driver.reply("resume-implement", result={"outcome": "COMPLETE"})["request"]["step_id"] == "verify-deliverable"


@pytest.mark.parametrize(
    "case",
    ["infeasible_blocked", "unresolved_partial", "tasks_blocked", "no_progress"],
)
def test_deliver_halts_safely_without_false_completion(project, case):
    driver = Driver(project, "deliver", {"spec": "T006"})
    driver.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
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


def _prepare_refactor_package(driver, reference="refactors/REF-001/v1/work-package.json"):
    return driver.reply("prepare-refactor-package", result={"outcome": "WORK_PACKAGE_READY", "work_package": reference})


def awaiting_implementation(project, workflow):
    driver = Driver(project, workflow, {"spec": "Only T007"})
    if workflow == "accept":
        driver.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
        driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
        driver.answer("review_triage", "approve-all")
        driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "repair_mode": "USE_TASKS"})
        driver.reply("converge", result={"outcome": "TASKS_APPENDED"})
    elif workflow == "refactor":
        driver.reply("scope-and-diagnose", result={"outcome": "DIAGNOSED", "refactor_type": "RESPONSIBILITY_ALIGNMENT"})
        driver.reply("baseline-responsibility", result={"outcome": "BASELINES_READY"})
        _prepare_refactor_package(driver)
        driver.answer("review_refactor_plan", "approve")
        driver.reply("record-refactor-auth", result={"outcome": "AUTHORIZED"})
        driver.reply("tasks", result={"outcome": "TASKS_READY"})
    else:
        driver.reply("verify-authorization", result={"outcome": "AUTHORIZED"})
        driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
        driver.reply("tasks", result={"outcome": "TASKS_READY"})
    return driver


@pytest.mark.parametrize("workflow", ["deliver", "refactor", "accept"])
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
    resumed = driver.answer("implement_verdict", verdict)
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
    assert resumed["request"]["args"].startswith(original["args"] + "\n")
    assert 'Recorded decision: "approve"' in resumed["request"]["args"]
    assert question in resumed["request"]["args"]
    assert 'Existing prerequisites: {"outcome": "FEASIBLE"}' in resumed["request"]["args"]
    finished = driver.reply("resume-implement", result={"outcome": "COMPLETE"})
    if workflow == "deliver":
        assert finished["request"]["step_id"] == "verify-deliverable"
    else:
        assert finished["request"]["step_id"] == "verify"


@pytest.mark.parametrize("workflow", ["deliver", "refactor", "accept"])
def test_implementation_requires_a_fresh_verdict_for_each_question(project, workflow):
    driver = awaiting_implementation(project, workflow)
    first_question = "Proceed with the checklist exception?"
    second_question = "Use the restricted interface for the selected task?"
    result = {
        "outcome": "NEEDS_DECISION", "question": first_question,
        "options": ["approve", "reject"], "affected_tasks": ["T007"],
    }
    first = driver.reply("implement", result=result)
    assert first["type"] == "gate"
    driver.answer("implement_verdict")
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
    restored = driver.answer("implement_verdict", "approve")["request"]
    assert first_question in restored["args"] and second_question in restored["args"]
    assert driver.next()["request"] == restored
    finished = driver.reply("resume-implement", result={"outcome": "COMPLETE"})
    if workflow == "deliver":
        assert finished["request"]["step_id"] == "verify-deliverable"
    else:
        assert finished["request"]["step_id"] == "verify"


@pytest.mark.parametrize("workflow", ["deliver", "refactor", "accept"])
@pytest.mark.parametrize("result", [None, {"outcome": "UNKNOWN"}])
def test_implement_requires_a_recognized_domain_outcome(project, workflow, result):
    driver = awaiting_implementation(project, workflow)
    state = driver.state.read_bytes()
    pending = driver.next()
    with pytest.raises(HandoffError, match="domain result|not allowed"):
        driver.reply("implement", result=result)
    assert driver.state.read_bytes() == state
    assert driver.next() == pending


def test_accept_supports_tasks_repair_scope_expansion_and_reanalyze_loop(project):
    import re

    def _base_step(step_id: str) -> str:
        return re.sub(r":\d+$", "", step_id)

    accept = Driver(project, "accept", {"spec": "UAT-002 regression + F-006 intermittent resume"})
    accept.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
    accept.reply("triage", result={"outcome": "FIX_REQUIRED"})
    accept.answer("review_triage", "approve F-001")
    accept.reply(
        "record-fix-authorization",
        result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "repair_mode": "USE_TASKS"},
    )
    assert accept.reply("converge", result={"outcome": "TASKS_APPENDED"})["request"]["skill"] == "sdd-implement"

    # Resolve prerequisites, then scope expansion gate, then COMPLETE -> verify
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

    scope_gate = accept.reply(
        "resume-implement",
        result={
            "outcome": "SCOPE_EXCEEDED",
            "summary": "Shared validator helper also touches UAT-003",
            "affected_tasks": ["T012", "T013"],
            "gap_fingerprint": "accept-scope-1",
        },
    )
    assert scope_gate["type"] == "gate"
    assert scope_gate["gate"]["options"] == ["authorize-expanded-scope", "pause-affected", "reject"]
    accept.answer("scope_expansion", "authorize-expanded-scope")
    resumed = accept.reply("record-expanded-fix-authorization", result={
        "outcome": "FIX_AUTHORIZED", "decision_id": "DEC-002", "included": ["F-001"],
    })
    assert resumed["request"]["skill"] == "sdd-implement"

    assert accept.reply("resume-implement", result={"outcome": "COMPLETE"})["request"]["step_id"] == "verify"

    # Root cause turns out wrong -> reanalyze-triage -> reauthorize-fix -> remediate-fix -> reverify
    reanalyze_req = accept.reply(
        "verify",
        result={"outcome": "REANALYZE_ROOT_CAUSE", "gap_fingerprint": "root-cause-1"},
    )["request"]
    assert _base_step(reanalyze_req["step_id"]).endswith("reanalyze-triage")
    assert reanalyze_req["skill"] == "sdd-triage"
    reauth_gate = accept.reply("reanalyze-triage", result={"outcome": "FIX_REQUIRED"})
    assert reauth_gate["type"] == "gate" and reauth_gate["gate"]["options"] == ["approve", "defer", "reject"]
    remed = accept.answer("reauth", "approve")["request"]
    assert _base_step(remed["step_id"]).endswith("remediate-fix")
    from tests.workflows._exit_fixtures import stage_accept_exit

    acc_fx = stage_accept_exit(project, findings=("F-001",), prefix="reana")
    reverify = accept.reply("remediate-fix", result={"outcome": "COMPLETE"})["request"]
    assert _base_step(reverify["step_id"]).endswith("reverify")
    evaluate = accept.reply("reverify", result=acc_fx["verified"], evidence=[acc_fx["verified_path"]])["request"]
    assert evaluate["step_id"] == "evaluate-round"
    closeout = accept.reply("evaluate-round", result={"outcome": "READY_FOR_REACCEPTANCE", "product_version": "1.0.1"})["request"]
    assert closeout["step_id"] == "closeout"
    assert accept.reply("closeout", result=acc_fx["reaccept"], evidence=[acc_fx["reaccept_path"]])["type"] == "done"


def test_accept_reanalyze_defer_and_no_progress_halt_cleanly(project):
    import re

    def _base_step(step_id: str) -> str:
        return re.sub(r":\d+$", "", step_id)

    # Human deferring at reauthorize-fix exits loop cleanly as PARTIAL
    deferred = Driver(project, "accept", {"spec": "Defer reanalyzed finding"})
    deferred.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
    deferred.reply("triage", result={"outcome": "FIX_REQUIRED"})
    deferred.answer("review_triage", "approve-all")
    deferred.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "repair_mode": "DIRECT_FIX"})
    deferred.reply("direct-fix", result={"outcome": "COMPLETE"})
    deferred.reply("verify", result={"outcome": "REANALYZE_ROOT_CAUSE", "gap_fingerprint": "rc-1"})
    deferred.reply("reanalyze-triage", result={"outcome": "FIX_REQUIRED"})
    paused = deferred.answer("reauth", "defer")
    assert _base_step(paused["request"]["step_id"]).endswith("pause-after-defer")
    deferred.reply("pause-after-defer", result={"outcome": "PARTIAL"})
    to_evaluate = deferred.reply("defer-to-reverify", result={"outcome": "PARTIAL"})
    assert to_evaluate["request"]["step_id"] == "evaluate-round"
    to_closeout = deferred.reply("evaluate-round", result={"outcome": "PARTIAL"})
    assert to_closeout["request"]["step_id"] == "closeout"
    assert deferred.reply("closeout", result={"outcome": "PARTIAL"})["type"] == "done"

    # Repeated unchanged REANALYZE_ROOT_CAUSE halts cleanly on no progress
    stalled = Driver(project, "accept", {"spec": "Stalled reanalysis"})
    stalled.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
    stalled.reply("triage", result={"outcome": "FIX_REQUIRED"})
    stalled.answer("review_triage", "approve-all")
    stalled.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "repair_mode": "DIRECT_FIX"})
    stalled.reply("direct-fix", result={"outcome": "COMPLETE"})
    same_rc = {"outcome": "REANALYZE_ROOT_CAUSE", "gap_fingerprint": "same-rc"}
    stalled.reply("verify", result=same_rc)
    stalled.reply("reanalyze-triage", result={"outcome": "FIX_REQUIRED", "gap_fingerprint": "same-triage"})
    stalled.answer("reauth", "approve")
    stalled.reply("remediate-fix", result={"outcome": "COMPLETE"})
    stalled.reply("reverify", result=same_rc)
    stalled.reply("reanalyze-triage", result={"outcome": "FIX_REQUIRED", "gap_fingerprint": "same-triage"})
    stalled.answer("reauth", "approve")
    stalled.reply("remediate-fix", result={"outcome": "COMPLETE"})
    halted = stalled.reply("reverify", result=same_rc)
    assert halted["status"] == "failed" and "no progress" in halted["error"].lower()


def test_accept_contract_check_enforces_3d_triage_signoff_granularity_and_v1_v2_isolation(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    fixtures_dir = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
    proj = tmp_path / "accept_proj"
    shutil.copytree(fixtures_dir / "reference_product", proj)
    core_install(proj, source="example-pin")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    accept_valid = json.loads((fixtures_dir / "accept_valid.json").read_text(encoding="utf-8"))
    accept_invalid = json.loads((fixtures_dir / "accept_invalid.json").read_text(encoding="utf-8"))

    # Item-level ACCEPTANCE_SIGNOFF cannot satisfy RELEASE signoff granularity
    item_signoff = proj / "item-signoff.json"
    item_signoff.write_text(json.dumps(accept_valid["item_signoff"]), encoding="utf-8")
    item_ok = subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(item_signoff), "--required-kind", "ACCEPTANCE_SIGNOFF",
            "--object-id", "wrong-char-retry", "--version", "1.0.1",
            "--signoff-granularity", "ITEM", "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert item_ok.returncode == 0, item_ok.stdout + item_ok.stderr

    release_reject = subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(item_signoff), "--required-kind", "ACCEPTANCE_SIGNOFF",
            "--object-id", "wrong-char-retry", "--version", "1.0.1",
            "--signoff-granularity", "RELEASE", "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert release_reject.returncode == 1

    # Before/after regression check and VERIFIED!=ACCEPTED state enforcement
    evd_file = proj / "reg-evd.json"
    evd_file.write_text(json.dumps(accept_valid["regression_evidence"]), encoding="utf-8")
    evd_ok = subprocess.run(
        [
            sys.executable, str(validator), "check-evidence",
            "--evidence", str(evd_file), "--product-version", "1.0.1",
            "--contract-id", "wrong-char-retry", "--contract-revision", "v1",
            "--require-before-after", "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert evd_ok.returncode == 0, evd_ok.stdout + evd_ok.stderr

    pending_state = proj / "verified-pending.json"
    pending_state.write_text(json.dumps(accept_valid["state_verified_pending_human"]), encoding="utf-8")
    assert subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(pending_state), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    ).returncode == 0

    for bad_key in ("accepted_without_human_signoff", "invalid_3d_findings"):
        bad_file = proj / f"{bad_key}.json"
        bad_file.write_text(json.dumps(accept_invalid[bad_key]), encoding="utf-8")
        assert subprocess.run(
            [sys.executable, str(validator), "check-state", "--state", str(bad_file), "--project-root", str(proj), "--json"],
            capture_output=True, text=True, check=False,
        ).returncode == 1

    # v1 product evaluated against v2 contract draft is rejected by check-traceability
    wrong_bundle = proj / "wrong-version.json"
    wrong_bundle.write_text(json.dumps(accept_invalid["wrong_version_bundle"]), encoding="utf-8")
    trace_fail = subprocess.run(
        [sys.executable, str(validator), "check-traceability", "--bundle", str(wrong_bundle), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert trace_fail.returncode == 1


@pytest.mark.parametrize("workflow", ["deliver", "refactor"])
def test_start_authorization_requires_an_explicit_approval(project, workflow):
    driver = Driver(project, workflow)
    if workflow == "deliver":
        gate = driver.reply("verify-authorization", result={"outcome": "NEEDS_AUTHORIZATION"})
        record_step = "record-authorization"
    else:
        driver.reply("scope-and-diagnose", result={"outcome": "DIAGNOSED", "refactor_type": "RESPONSIBILITY_ALIGNMENT"})
        driver.reply("baseline-responsibility", result={"outcome": "BASELINES_READY"})
        gate = _prepare_refactor_package(driver)
        record_step = "record-refactor-auth"
    original = driver.state.read_bytes()
    with pytest.raises(ValueError, match="Invalid gate response"):
        driver.answer("authorization", "Please clarify the scope")
    assert driver.state.read_bytes() == original
    assert driver.next() == gate
    assert driver.answer("authorization")["request"]["step_id"].endswith(record_step)


@pytest.mark.parametrize("decision", ["authorize-expanded-scope", "pause-affected"])
def test_accept_tasks_scope_decision_survives_harness_recovery(project, decision):
    driver = awaiting_implementation(project, "accept")
    gate = driver.reply("implement", result={
        "outcome": "SCOPE_EXCEEDED",
        "summary": "The shared helper also touches F-002",
        "affected_tasks": ["T012"],
        "affected_findings": ["F-002"],
    })
    assert gate["type"] == "gate"
    resumed = driver.answer("scope", decision)
    if decision == "authorize-expanded-scope":
        assert "record-expanded-fix-authorization" in resumed["request"]["step_id"]
        assert "T012" in resumed["request"]["prompt"]
        assert "F-002" in resumed["request"]["prompt"]
        resumed = driver.reply("record-expanded-fix-authorization", result={
            "outcome": "FIX_AUTHORIZED",
            "decision_id": "DEC-002",
            "included": ["F-001", "F-002"],
        })
        assert "DEC-002" in resumed["request"]["args"]
    else:
        assert "pause-affected" in resumed["request"]["args"]
        assert "T012" in resumed["request"]["args"]
    assert resumed["request"]["skill"] == "sdd-implement"
    assert driver.next()["request"] == resumed["request"]


@pytest.mark.parametrize("workflow", ["deliver", "accept", "refactor"])
@pytest.mark.parametrize("outcome", ["CONDITIONALLY_FEASIBLE", "INCONCLUSIVE", "NEEDS_EVIDENCE", "BLOCKED"])
def test_task_research_handoff_preserves_each_legal_result(project, workflow, outcome):
    driver = awaiting_implementation(project, workflow)
    request = driver.reply("implement", result={
        "outcome": "NEEDS_EVIDENCE", "research_tasks": ["T008"],
    })["request"]
    assert request["skill"] == "sdd-research"
    resumed = driver.reply("investigate-existing", result={"outcome": outcome, "summary": "T008 finding"})
    assert resumed["request"]["skill"] == "sdd-implement"
    assert outcome in resumed["request"]["args"]
    assert "T008 finding" in resumed["request"]["args"]


@pytest.mark.parametrize("with_unrelated_feature", [False, True])
def test_refactor_work_package_is_used_by_installed_scripts(project, with_unrelated_feature):
    import hashlib
    import json
    from pathlib import Path

    from tests.script_helpers import clean_env, json_stdout, py_cmd, run

    fixtures = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
    source = json.loads((fixtures / "refactor_valid.json").read_text(encoding="utf-8"))
    ref_dir = project / "refactors/REF-001/v1"
    ref_dir.mkdir(parents=True)
    package = ref_dir / "work-package.json"
    auth = ref_dir / "authorization.json"
    writes = ref_dir / "migration-writes.json"
    baselines = [ref_dir / "EVD-030.json", ref_dir / "EVD-031.json"]
    baseline_source = project / "app.py"
    baseline_source.write_bytes(b"score = 1\n")
    baseline_bytes = baseline_source.read_bytes()
    support = project / "support.py"
    support.write_bytes(b"limit = 10\n")
    original_support = support.read_bytes()

    def digest(content):
        return "sha256:" + hashlib.sha256(content).hexdigest()

    scope = source["refactor_authorization"]["scope"]
    scope["included"] = ["app.py"]
    scope["excluded"] = ["support.py"]
    for path, record in zip(baselines, source["state_dual_verified"]["evidence_records"], strict=True):
        record["version_binding"]["source_digests"] = {
            "app.py": digest(baseline_bytes),
            "support.py": digest(original_support),
        }
        path.write_text(json.dumps(record), encoding="utf-8")
    package.write_text(json.dumps({
        "refactor_id": "REF-001",
        "revision": "v1",
        "baseline_product_version": "refactor-after-1",
        "baseline_records": [path.relative_to(project).as_posix() for path in baselines],
        "contracts": [],
        "included": source["refactor_authorization"]["scope"]["included"],
        "excluded": source["refactor_authorization"]["scope"]["excluded"],
    }), encoding="utf-8")
    package_ref = package.relative_to(project).as_posix()
    approval = source["refactor_authorization"]
    approval["target"]["version"] = "v1"
    approval["target"]["content_digests"] = {
        path.relative_to(project).as_posix(): digest(path.read_bytes())
        for path in [package, *baselines]
    }
    auth.write_text(json.dumps(approval), encoding="utf-8")

    env = clean_env()
    pointer = project / ".sdd/feature.json"
    unrelated = project / "specs/100-unrelated"
    if with_unrelated_feature:
        unrelated.mkdir(parents=True)
        for name in ("spec.md", "prototype.html", "uat.md", "tasks.md"):
            (unrelated / name).write_text(name, encoding="utf-8")
        pointer.write_text(json.dumps({"feature_directory": "specs/100-unrelated"}), encoding="utf-8")
        env["SPECIFY_FEATURE_DIRECTORY"] = "specs/100-unrelated"
    before = {path: path.read_bytes() for path in [pointer, *unrelated.glob("*")] if path.is_file()}

    driver = Driver(project, "refactor", {"spec": "Cross-module scoring responsibilities"})
    driver.reply("scope-and-diagnose", result={"outcome": "DIAGNOSED", "refactor_type": "RESPONSIBILITY_ALIGNMENT"})
    driver.reply("baseline-responsibility", result={"outcome": "BASELINES_READY"})
    _prepare_refactor_package(driver, package_ref)
    driver.answer("review-refactor-plan")
    planning = driver.reply("record-refactor-auth", result={"outcome": "AUTHORIZED", "work_package": package_ref})
    assert planning["request"]["skill"] == "sdd-tasks"
    setup_cmd = py_cmd(project, "setup-tasks", "--json", "--refactor-package", package_ref)
    baseline_source.write_bytes(b"score = 2\n")
    stale_planning = run(setup_cmd, project, env)
    assert stale_planning.returncode == 1 and not stale_planning.stdout
    assert "STALE_EVIDENCE" in stale_planning.stderr and "app.py" in stale_planning.stderr
    assert not (ref_dir / "tasks.md").exists()
    baseline_source.write_bytes(baseline_bytes)
    setup = run(setup_cmd, project, env)
    assert setup.returncode == 0, setup.stderr
    assert package_ref in planning["request"]["args"]
    tasks = ref_dir / "tasks.md"
    assert Path(json_stdout(setup)["TASKS"]) == tasks
    assert not tasks.exists()
    tasks.write_text("# REF-001 migration tasks", encoding="utf-8")

    implement = driver.reply("tasks", result={"outcome": "TASKS_READY"})
    assert implement["request"]["skill"] == "sdd-implement"
    assert package_ref in implement["request"]["args"]
    check = py_cmd(project, "check-prerequisites", "--json", "--require-contract",
                   "--require-tasks", "--include-tasks", "--refactor-package", package_ref)
    baseline_source.write_bytes(b"score = 2\n")
    stale_start = run(check, project, env)
    assert stale_start.returncode == 1 and not stale_start.stdout
    assert "STALE_EVIDENCE" in stale_start.stderr and "app.py" in stale_start.stderr
    baseline_source.write_bytes(baseline_bytes)
    ready = run(check, project, env)
    assert ready.returncode == 0, ready.stderr
    assert Path(json_stdout(ready)["TASKS"]) == tasks
    gate = driver.reply("implement", result={
        "outcome": "NEEDS_DECISION",
        "question": "Proceed with the checklist exception?",
        "affected_tasks": ["T007"],
        "completed_tasks": [],
    })
    assert gate["type"] == "gate"
    baseline_source.write_bytes(b"score = 2\n")
    resumed = driver.answer("implement_verdict")
    assert resumed["request"]["skill"] == "sdd-implement"
    assert package_ref in resumed["request"]["args"]
    resume_check = check.copy()
    if "--refactor-in-progress" in resumed["request"]["args"]:
        resume_check.append("--refactor-in-progress")
    stale_resume = run(resume_check, project, env)
    assert stale_resume.returncode == 1 and not stale_resume.stdout
    assert "STALE_EVIDENCE" in stale_resume.stderr and "app.py" in stale_resume.stderr
    assert baseline_source.read_bytes() == b"score = 2\n"
    assert tasks.read_text(encoding="utf-8") == "# REF-001 migration tasks"
    baseline_source.write_bytes(baseline_bytes)
    assert run(resume_check, project, env).returncode == 0

    # Old Harness requests may still carry the compatibility option.
    baseline_source.write_bytes(b"score = int(1)\n")
    for command in (check, setup_cmd):
        unconfirmed = run([*command, "--refactor-in-progress"], project, env)
        assert unconfirmed.returncode == 1 and not unconfirmed.stdout
        assert "STALE_EVIDENCE" in unconfirmed.stderr and "app.py" in unconfirmed.stderr

    original_auth = auth.read_bytes()
    original_after = baseline_source.read_bytes()
    transition = {"before": digest(baseline_bytes), "after": digest(original_after)}

    def record_writes(changes, authorization_digest=digest(original_auth)):
        writes.write_text(json.dumps({
            "authorization_digest": authorization_digest,
            "writes": changes,
        }), encoding="utf-8")

    record_writes({"app.py": transition}, digest(b"obsolete approval"))
    obsolete = run(check, project, env)
    assert obsolete.returncode == 1 and not obsolete.stdout
    assert "STALE_EVIDENCE" in obsolete.stderr and "authorization" in obsolete.stderr

    support.write_bytes(b"limit = 11\n")
    support_transition = {"before": digest(original_support), "after": digest(support.read_bytes())}
    record_writes({"app.py": transition, "support.py": support_transition})
    excluded = run(check, project, env)
    assert excluded.returncode == 1 and not excluded.stdout
    assert "OUT_OF_AUTHORIZED_SCOPE" in excluded.stderr and "support.py" in excluded.stderr

    record_writes({"app.py": {**transition, "before": digest(b"other source")}})
    wrong_baseline = run(check, project, env)
    assert wrong_baseline.returncode == 1 and not wrong_baseline.stdout
    assert "INVALID_MIGRATION_WRITES" in wrong_baseline.stderr and "app.py" in wrong_baseline.stderr

    record_writes({"app.py": transition})
    unrelated_drift = run(check, project, env)
    assert unrelated_drift.returncode == 1 and not unrelated_drift.stdout
    assert "STALE_EVIDENCE" in unrelated_drift.stderr and "support.py" in unrelated_drift.stderr
    support.write_bytes(original_support)

    baseline_source.write_bytes(b"score = int(2)\n")
    stale_write = run(check, project, env)
    assert stale_write.returncode == 1 and not stale_write.stdout
    assert "STALE_EVIDENCE" in stale_write.stderr and "app.py" in stale_write.stderr

    baseline_source.unlink()
    record_writes({"app.py": {**transition, "after": None}})
    confirmed_delete = run(check, project, env)
    assert confirmed_delete.returncode == 0, confirmed_delete.stderr
    unexpectedly_present = b"score = int(3)\n"
    baseline_source.write_bytes(unexpectedly_present)
    stale_delete = run(check, project, env)
    assert stale_delete.returncode == 1 and not stale_delete.stdout
    assert "STALE_EVIDENCE" in stale_delete.stderr and "app.py" in stale_delete.stderr

    baseline_source.write_bytes(original_after)
    record_writes({"app.py": transition})
    research = driver.reply("resume-implement", result={"outcome": "NEEDS_EVIDENCE", "research_tasks": ["T008"]})
    assert package_ref in research["request"]["args"]
    assert "--refactor-in-progress" not in research["request"]["args"]
    resumed = driver.reply("investigate-existing", result={"outcome": "FEASIBLE"})
    assert package_ref in resumed["request"]["args"]
    assert "--refactor-in-progress" not in resumed["request"]["args"]
    assert run(check, project, env).returncode == 0
    driver.reply("resume-implement", result={"outcome": "COMPLETE"})
    converge = driver.reply("verify", result={"outcome": "REFACTOR_VERIFIED"})
    assert converge["request"]["skill"] == "sdd-converge"
    assert package_ref in converge["request"]["args"]
    assert "--refactor-in-progress" not in converge["request"]["args"]
    assert run(check, project, env).returncode == 0
    assert run(setup_cmd, project, env).returncode == 0
    driver.reply("converge", result={"outcome": "CONVERGED"})
    assert driver.reply("closeout", result={"outcome": "REFACTOR_VERIFIED"})["type"] == "done"

    approval["scope"]["included"] = ["src/unrelated.py"]
    auth.write_text(json.dumps(approval), encoding="utf-8")
    wrong_scope = run(check, project, env)
    assert wrong_scope.returncode == 1 and not wrong_scope.stdout
    assert "scope must match" in wrong_scope.stderr
    auth.write_bytes(original_auth)

    baselines[0].write_text("stale baseline", encoding="utf-8")
    blocked = run(check, project, env)
    assert blocked.returncode == 1 and not blocked.stdout
    assert "CONTENT_DIGEST_MISMATCH" in blocked.stderr
    assert before == {path: path.read_bytes() for path in [pointer, *unrelated.glob("*")] if path.is_file()}
    assert list((project / "specs").glob("*")) == ([unrelated] if with_unrelated_feature else [])


@pytest.mark.parametrize("workflow", ["deliver", "accept", "refactor"])
def test_research_blocked_without_an_artifact_can_settle(project, workflow):
    driver = awaiting_implementation(project, workflow)
    action = driver.reply("implement", result={
        "outcome": "NEEDS_EVIDENCE", "research_tasks": ["T008"],
    })
    request = action["request"]
    assert request["skill"] == "sdd-research"
    before = driver.state.read_bytes()
    with pytest.raises(HandoffError, match="requires --evidence"):
        driver.engine().resume(driver.run, outcome=build_outcome(
            request["request_id"], "completed", result={"outcome": "FEASIBLE"},
        ))
    assert before == driver.state.read_bytes()
    assert driver.next() == action

    driver.engine().resume(driver.run, outcome=build_outcome(
        request["request_id"], "completed",
        result={"outcome": "BLOCKED", "summary": "T008 source was inaccessible"},
    ))
    resumed = driver.next()["request"]
    assert resumed["skill"] == "sdd-implement"
    assert "T008 source was inaccessible" in resumed["args"]
    assert "BLOCKED" in resumed["args"]


@pytest.mark.parametrize("claimed", ["ALREADY_SATISFIED", "REFACTOR_VERIFIED", "PHASE_COMPLETED"])
def test_refactor_closeout_preserves_the_verified_phase_outcome(project, claimed):
    driver = awaiting_implementation(project, "refactor")
    phase = {"outcome": "PHASE_COMPLETED", "remaining_tasks": ["T009"]}
    driver.reply("implement", result=phase)
    driver.reply("verify", result=phase)
    assert driver.reply("converge", result={"outcome": "CONVERGED"})["request"]["step_id"] == "closeout"
    result = driver.reply("closeout", result={"outcome": claimed})
    if claimed == "PHASE_COMPLETED":
        assert result["type"] == "done"
    else:
        assert result["status"] == "failed" and result["type"] == "resume"


@pytest.mark.parametrize(
    ("pending", "verified"),
    [("TASKS_APPENDED", "REFACTOR_VERIFIED"), ("EXISTING_TASKS_PENDING", "PHASE_COMPLETED")],
)
def test_refactor_remediates_convergence_on_same_run(project, pending, verified):
    driver = awaiting_implementation(project, "refactor")
    run_id = driver.run
    driver.reply("implement", result={"outcome": "COMPLETE"})
    driver.reply("verify", result={"outcome": "REFACTOR_VERIFIED"})

    fix = driver.reply("converge", result={"outcome": pending, "gap_fingerprint": "T008"})
    assert fix["request"]["skill"] == "sdd-implement"
    assert "--refactor-package" in fix["request"]["args"]
    assert "T008" in fix["request"]["args"]
    assert driver.next() == fix
    paired = driver.reply("convergence-implement", result={"outcome": "COMPLETE"})
    assert "BEHAVIOR_BASELINE" in paired["request"]["prompt"]
    assert "REFACTOR_TARGET_CHECK" in paired["request"]["prompt"]
    recheck = driver.reply("reverify-convergence", result={"outcome": verified})
    assert recheck["request"]["skill"] == "sdd-converge"
    assert "--refactor-package" in recheck["request"]["args"]
    assert "reverify-convergence" in recheck["request"]["args"]
    closeout = driver.reply("recheck-convergence", result={"outcome": "CONVERGED"})
    assert closeout["request"]["step_id"] == "closeout"
    assert driver.reply("closeout", result={"outcome": verified})["type"] == "done"
    assert RunState.load(run_id, project).run_id == run_id


def test_refactor_convergence_stalls_without_closing_out(project):
    driver = awaiting_implementation(project, "refactor")
    driver.reply("implement", result={"outcome": "COMPLETE"})
    driver.reply("verify", result={"outcome": "REFACTOR_VERIFIED"})
    pending = {"outcome": "TASKS_APPENDED", "gap_fingerprint": "unchanged"}
    driver.reply("converge", result=pending)
    first = driver.next()["request"]["request_id"]

    for _ in range(2):
        driver.reply("convergence-implement", result={"outcome": "COMPLETE"})
        driver.reply("reverify-convergence", result={"outcome": "REFACTOR_VERIFIED"})
        action = driver.reply("recheck-convergence", result=pending)
        if action["type"] != "request":
            break
        assert action["request"]["skill"] == "sdd-implement"
        assert action["request"]["request_id"] != first
    assert action["status"] == "failed" and action["type"] == "resume"


def test_refactor_convergence_conflict_does_not_dispatch_remediation(project):
    driver = awaiting_implementation(project, "refactor")
    driver.reply("implement", result={"outcome": "COMPLETE"})
    driver.reply("verify", result={"outcome": "REFACTOR_VERIFIED"})
    stopped = driver.reply("converge", result={"outcome": "CONTRACT_CONFLICT"})
    assert stopped["status"] == "failed" and stopped["type"] == "resume"


def test_refactor_convergence_remediation_requires_human_for_scope_change(project):
    driver = awaiting_implementation(project, "refactor")
    driver.reply("implement", result={"outcome": "COMPLETE"})
    driver.reply("verify", result={"outcome": "REFACTOR_VERIFIED"})
    driver.reply("converge", result={"outcome": "TASKS_APPENDED", "gap_fingerprint": "scope"})
    gate = driver.reply("convergence-implement", result={
        "outcome": "NEEDS_DECISION", "question": "T008 crosses the approved boundary?",
    })
    assert gate["type"] == "gate"
    assert "T008" in gate["gate"]["message"]
    stopped = driver.answer("convergence-scope-decision", "reject")
    assert stopped["type"] != "request"


@pytest.mark.parametrize("bad_mode", ["bare_outcome", "missing_converge_layer", "stale_report"])
def test_deliver_engine_blocks_invalid_exit_and_recovers_without_rerunning_tests(project, bad_mode):
    import json
    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(project)
    state_path = project / exit_fx["state_path"]
    state_data = json.loads(state_path.read_text(encoding="utf-8"))
    original_bytes = state_path.read_bytes()

    if bad_mode == "missing_converge_layer":
        state_data["domain_result"]["required_verifications"] = [
            item for item in state_data["domain_result"]["required_verifications"]
            if not (item["layer"] == "INTEGRATION" and item["condition_ref"] in {"FR-001", "UAT-001/PC1"})
        ]
        state_path.write_text(json.dumps(state_data), encoding="utf-8")
    elif bad_mode == "stale_report":
        state_data["test_reports"][0]["digest"] = "sha256:" + "0" * 64
        state_path.write_text(json.dumps(state_data), encoding="utf-8")

    driver = Driver(project, "deliver", {"spec": "specs/001-wrong-char-retry/v1/spec.md takeover"})
    driver.reply("verify-authorization", result=exit_fx["auth"])
    driver.reply("inventory-gaps", result={"outcome": "ALREADY_SATISFIED"})
    driver.reply("verify-deliverable", result=exit_fx["deliverable"])
    driver.reply("converge", result=exit_fx["converge"])

    if bad_mode == "bare_outcome":
        halted = driver.reply("handoff-acceptance", result={"outcome": "READY_FOR_ACCEPTANCE"})
        assert halted["status"] == "failed" and halted["type"] == "resume"
        assert RunState.load(driver.run, project).current_step_id == "verify-deliver-exit"
        return

    halted = driver.reply("handoff-acceptance", result=exit_fx["handoff"], evidence=[exit_fx["state_path"]])
    assert halted["status"] == "failed" and halted["type"] == "resume"
    assert RunState.load(driver.run, project).current_step_id == "verify-deliver-exit"

    # Retrying without fixing the state still blocks at verify-deliver-exit.
    driver.engine().resume(driver.run)
    still = driver.next()
    assert still["status"] == "failed" and still["type"] == "resume"

    # Fixing the state file on disk (no test rerun) lets verify-deliver-exit pass.
    state_path.write_bytes(original_bytes)
    driver.engine().resume(driver.run)
    assert driver.next()["type"] == "done"


def test_explore_research_can_report_an_early_block_without_an_artifact(project):
    driver = Driver(project, "explore")
    request = driver.reply("frame-question", result={"outcome": "FRAMED"})["request"]
    driver.engine().resume(driver.run, outcome=build_outcome(
        request["request_id"], "completed", output='{"outcome":"BLOCKED","summary":"No readable source"}',
    ))
    result = driver.next()
    assert result["status"] == "failed" and result["type"] == "resume"
    state = RunState.load(driver.run, project)
    investigation = state.step_results[request["step_id"]]["output"]
    assert investigation["result"]["outcome"] == "BLOCKED"
    assert investigation["evidence"] == []
