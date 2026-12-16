"""Drive installed YAML through real checkpoints. Only the Skill outcomes are fixtures."""

import pytest
import yaml

from specify_cli.core.install import core_install, core_status
from specify_cli.workflows.command_next import next_action
from specify_cli.workflows.engine import RunState, WorkflowEngine, validate_workflow
from specify_cli.workflows.handoff import HandoffError, build_outcome


class Driver:
    def __init__(self, root, name):
        self.root = root
        engine = self.engine()
        definition = engine.load_workflow(name)
        assert validate_workflow(definition) == []
        state = engine.execute(definition, {"spec": "a fixture"})
        self.run = state.run_id
        self.state = state.runs_dir / "state.json"

    def engine(self):
        return WorkflowEngine(self.root, allow_gate_prompt=False)

    def next(self):
        return next_action(RunState.load(self.run, self.root))

    def reply(self, step, output=None, status="completed"):
        action = self.next()
        assert action["type"] == "request"
        request = action["request"]
        assert request["step_id"].endswith(step), request
        evidence = f"{step}.txt"
        (self.root / evidence).write_text(f"Fixture for {step}", encoding="utf-8")
        self.engine().resume(self.run, outcome=build_outcome(
            request["request_id"], status, output=output, evidence=[evidence],
        ))
        return self.next()

    def answer(self, key, option="approve"):
        assert self.next()["type"] == "gate"
        self.engine().resume(self.run, {key: option})
        return self.next()


@pytest.fixture
def project(tmp_path):
    core_install(tmp_path, source="example-pin")
    return tmp_path


def test_explore_has_no_implementation_dispatch(project):
    driver = Driver(project, "explore")
    assert "read-only" in driver.next()["request"]["prompt"]
    assert driver.reply("ground")["request"]["skill"] == "sdd-research"
    assert "unresolved questions" in driver.reply("compare")["request"]["prompt"]
    assert driver.reply("decision")["type"] == "done"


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
    assert driver.reply("implement")["type"] == "done"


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
    assert "before/after" in driver.reply("implement")["request"]["prompt"]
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
        driver.reply("implement")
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
        assert "Verification table" in driver.reply("implement")["request"]["prompt"]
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
        driver.reply(step)


def test_entries_install_upgrade_and_repair(project):
    names = {"accept", "explore", "deliver", "refactor", "speckit"}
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
