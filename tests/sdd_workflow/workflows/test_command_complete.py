"""Tests for ``specify workflow complete``, driven by a fake Harness."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

REPO = Path(__file__).resolve().parents[3]
SDD_WORKFLOW = REPO / "workflows" / "sdd" / "workflow.yml"


def _invoke(project_dir: Path, args: list[str]):
    from sdd_workflow import app

    with patch.object(Path, "cwd", return_value=project_dir):
        return CliRunner().invoke(app, args, catch_exceptions=False)


def _json(result) -> dict:
    return json.loads(result.stdout)


def _state_file(project_dir: Path, run_id: str) -> Path:
    return project_dir / ".sdd" / "workflows" / "runs" / run_id / "state.json"


class FakeHarness:
    """Executes step requests and gate decisions through the public CLI."""

    def __init__(self, project_dir: Path, verdict: str = "authorize-delivery"):
        self.project_dir = project_dir
        self.verdict = verdict
        self.executed: list[str] = []
        self._exit_fx: dict | None = None
        self._last_gate: dict | None = None

    def _deliver_exit_fx(self) -> dict:
        if self._exit_fx is None:
            from tests.workflows._exit_fixtures import stage_deliver_exit

            self._exit_fx = stage_deliver_exit(self.project_dir)
        return self._exit_fx

    def complete(self, payload: dict, status: str = "completed") -> dict:
        import re

        request = payload["request"]
        self.executed.append(request.get("role") or request["step_id"])
        step_base = re.sub(r":\d+$", "", request["step_id"]).split(":")[-1]
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", request["step_id"])
        out = self.project_dir / f"{safe_id}.out"
        out.write_text(f"{request.get('role') or step_base} done", encoding="utf-8")
        exit_steps = {
            "record-authorization": "auth",
            "verify-deliverable": "deliverable",
            "converge": "converge",
            "handoff-acceptance": "handoff",
        }
        tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
        static_outcomes = {
            "classify-goal": {"outcome": "DELIVER", "context_kind": "feature", "work_kind": "DELIVER"},
            "inventory-gaps": {"outcome": "GAPS_INVENTORIED"},
            "qa-task-review": {"outcome": "PASS"},
        }
        evidence = f"specs/{safe_id}.txt"
        ev_path = self.project_dir / evidence
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        ev_path.write_text(f"evidence for {safe_id}", encoding="utf-8")
        result_args: list[str] = []
        role_args: list[str] = []
        if request.get("kind") == "command":
            role_args.extend(["--role", request["role"]])
            if request.get("mode"):
                role_args.extend(["--mode", request["mode"]])
        if status == "completed":
            if step_base == "classify-goal":
                exit_fx = self._deliver_exit_fx()
                cls_payload = {
                    "outcome": "DELIVER",
                    "context_kind": "feature",
                    "work_kind": "DELIVER",
                    "contract_path": exit_fx["contract_path"],
                }
                if self.verdict != "reject":
                    cls_payload["review_approval_path"] = exit_fx["review_approval_path"]
                    cls_payload["authorization_path"] = exit_fx["authorization_path"]
                result_args = ["--result", json.dumps(cls_payload)]
            elif step_base in exit_steps:
                exit_fx = self._deliver_exit_fx()
                if step_base == "converge":
                    exit_state = json.loads((self.project_dir / exit_fx["state_path"]).read_text(encoding="utf-8"))
                    result_args = ["--result", json.dumps({
                        **exit_fx["converge"],
                        "product_version": "1.0.0",
                        "test_reports": exit_state["test_reports"],
                        "evidence_records": exit_state["evidence_records"],
                        "required_verifications": exit_state["domain_result"]["required_verifications"],
                    })]
                    evidence = exit_fx["state_path"]
                else:
                    if step_base == "record-authorization" and self._last_gate is not None:
                        from tests.workflows._exit_fixtures import bind_decision_to_gate

                        bind_decision_to_gate(
                            self.project_dir,
                            exit_fx["authorization_path"],
                            self._last_gate,
                            self.verdict,
                            run_id=payload["run_id"],
                        )
                    result_args = ["--result", json.dumps(exit_fx[exit_steps[step_base]])]
                    if step_base == "handoff-acceptance":
                        evidence = exit_fx["state_path"]
            elif step_base == "tasks":
                from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

                self._deliver_exit_fx()
                tpath = self.project_dir / tasks_rel
                tpath.parent.mkdir(parents=True, exist_ok=True)
                tpath.write_text(
                    json.dumps(make_deliver_exit_tasks_json(), indent=2) + "\n",
                    encoding="utf-8",
                )
                result_args = ["--result", json.dumps({
                    "outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER",
                })]
            elif step_base == "implement":
                from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

                tpath = self.project_dir / tasks_rel
                tpath.write_text(
                    json.dumps(make_deliver_exit_tasks_json(status="COMPLETED"), indent=2) + "\n",
                    encoding="utf-8",
                )
                evd_rel = "specs/001-wrong-char-retry/v1/EVD-801.json"
                (self.project_dir / evd_rel).write_text(json.dumps({
                    "schema_version": "1.0", "evidence_id": "EVD-801", "evidence_kind": "REGRESSION_CHECK",
                    "subject": {"object_kind": "task", "object_id": "T001", "target_refs": ["FR-001", "T001"]},
                    "version_binding": {"product_version": {"version_id": "1.0.0"}, "contract_ref": None, "source_digests": {}},
                    "environment": {"os": "Windows 11", "runtime": "Python 3.14", "deployment_target": "local", "data_profile": "synthetic", "contains_sensitive_data": False},
                    "input": {"summary": "fixture", "sample_refs": [], "parameters": {}},
                    "method": {"kind": "automated_test", "command_or_steps": "pytest", "reproducible": True},
                    "recorded_at": "2026-12-23T00:00:00Z", "execution_status": "PASSED",
                    "actual_result": {"summary": "passed", "metrics": {}, "artifacts": []},
                    "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implementer"},
                }), encoding="utf-8")
                evidence = evd_rel
                result_args = ["--result", json.dumps({
                    "outcome": "COMPLETE", "completed_tasks": ["T001"],
                    "product_version": "1.0.0", "evidence_records": [evd_rel],
                })]
            elif step_base in static_outcomes:
                result_args = ["--result", json.dumps(static_outcomes[step_base])]
        result = _invoke(
            self.project_dir,
            [
                "workflow", "complete", payload["run_id"],
                "--request", request["request_id"],
                "--status", status,
                *role_args,
                "--output-file", str(out),
                "--evidence", evidence,
                *result_args,
                "--json",
            ],
        )
        if status == "completed":
            assert result.exit_code == 0, result.output
        return _json(result)

    def drive(self, payload: dict) -> dict:
        while payload["status"] == "paused":
            if "request" in payload:
                payload = self.complete(payload)
            else:
                gate = payload["gate"]
                assert gate["step_id"].endswith("authorize-delivery")
                self._last_gate = gate
                cmd = [
                    "workflow", "resume", payload["run_id"],
                    "--gate-response", f"{gate['gate_id']}={self.verdict}",
                    "--json",
                ]
                result = _invoke(self.project_dir, cmd)
                payload = _json(result)
        return payload


def _install_deliver_core(project_dir: Path) -> None:
    from sdd_workflow.core.install import core_install

    from tests.governance import ratify

    core_install(project_dir, source="test-pin")
    ratify(project_dir)


def _start(project_dir: Path) -> dict:
    _install_deliver_core(project_dir)
    return _json(
        _invoke(
            project_dir,
            ["workflow", "run", str(SDD_WORKFLOW), "--input", "goal=Build a todo app", "--json"],
        )
    )


def test_deliver_workflow_completes_without_integration(project_dir):
    first = _start(project_dir)
    assert first["status"] == "paused"
    assert first["request"]["step_id"] == "classify-goal"
    assert first["request"]["role"] == "sdd-analyst"
    assert first["request"]["mode"] == "CLASSIFY"
    harness = FakeHarness(project_dir)
    final = harness.drive(first)
    assert final["status"] == "completed"
    # Deterministic verify-authorization, assign-tasks, and evaluate-cycle run in Engine without prompts!
    assert harness.executed == [
        "sdd-analyst",         # classify-goal
        "sdd-planner",         # tasks
        "sdd-qa",              # qa-task-review
        "sdd-implementer",     # implement
        "sdd-qa",              # converge (VERIFY)
    ]
    state = json.loads(_state_file(project_dir, first["run_id"]).read_text("utf-8"))
    tasks_key = next(k for k in state["step_results"] if k.split(":")[-1] == "tasks")
    tasks = state["step_results"][tasks_key]["output"]
    assert tasks["output"] == "sdd-planner done"
    assert any(k.split(":")[-1] == "persist-deliver-exit" and v["output"]["valid"] is True for k, v in state["step_results"].items())


def test_gate_reject_aborts(project_dir):
    final = FakeHarness(project_dir, verdict="reject").drive(_start(project_dir))
    assert final["status"] == "aborted"
    assert final["gate"]["choice"] == "reject"


def test_failed_outcome_fails_run(project_dir):
    first = _start(project_dir)
    payload = FakeHarness(project_dir).complete(first, status="failed")
    assert payload["status"] == "failed"
    retry = _json(_invoke(project_dir, ["workflow", "resume", first["run_id"], "--json"]))
    assert retry["request"]["attempt"] == 2


def test_mismatched_request_rejected_without_state_change(project_dir):
    first = _start(project_dir)
    before = _state_file(project_dir, first["run_id"]).read_bytes()
    result = _invoke(
        project_dir,
        ["workflow", "complete", first["run_id"], "--request", "other", "--status", "completed"],
    )
    assert result.exit_code == 1
    assert "not the pending request" in result.output
    assert _state_file(project_dir, first["run_id"]).read_bytes() == before


def test_duplicate_complete_rejected_without_state_change(project_dir):
    first = _start(project_dir)
    harness = FakeHarness(project_dir)
    harness.complete(first)
    before = _state_file(project_dir, first["run_id"]).read_bytes()
    result = _invoke(
        project_dir,
        [
            "workflow", "complete", first["run_id"],
            "--request", first["request"]["request_id"], "--status", "completed",
        ],
    )
    assert result.exit_code == 1
    assert _state_file(project_dir, first["run_id"]).read_bytes() == before


def test_invalid_status_rejected(project_dir):
    first = _start(project_dir)
    before = _state_file(project_dir, first["run_id"]).read_bytes()
    result = _invoke(
        project_dir,
        [
            "workflow", "complete", first["run_id"],
            "--request", first["request"]["request_id"], "--status", "done",
        ],
    )
    assert result.exit_code == 1
    assert "Invalid status" in result.output
    assert _state_file(project_dir, first["run_id"]).read_bytes() == before


def test_missing_output_file_rejected(project_dir):
    first = _start(project_dir)
    result = _invoke(
        project_dir,
        [
            "workflow", "complete", first["run_id"],
            "--request", first["request"]["request_id"], "--status", "completed",
            "--output-file", str(project_dir / "missing.txt"),
        ],
    )
    assert result.exit_code == 1
    assert "not found" in result.output


def test_human_output_explains_how_to_complete(project_dir):
    _install_deliver_core(project_dir)
    result = _invoke(
        project_dir, ["workflow", "run", str(SDD_WORKFLOW), "--input", "goal=x"]
    )
    assert result.exit_code == 0
    assert "workflow complete" in result.output
    assert "--request" in result.output


def test_racing_completions_settle_only_once(project_dir, monkeypatch):
    """Two independent engines read the same request before either can save."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, BrokenBarrierError

    from sdd_workflow.workflows.engine import RunState, WorkflowEngine
    from sdd_workflow.workflows.handoff import HandoffError, build_outcome

    first = _start(project_dir)
    (project_dir / "evd.txt").write_text("race evidence", encoding="utf-8")
    outcome = build_outcome(
        first["request"]["request_id"],
        "completed",
        evidence=["evd.txt"],
        result={"outcome": "DELIVER", "context_kind": "feature"},
        invoked_role="sdd-analyst",
        invoked_mode="CLASSIFY",
    )
    rendezvous = Barrier(2)
    original = RunState.load

    def load(*args):
        state = original(*args)
        try:
            rendezvous.wait(timeout=1)
        except BrokenBarrierError:
            pass  # Serialized readers cannot reach this barrier together.
        return state

    monkeypatch.setattr(RunState, "load", staticmethod(load))

    def settle(_):
        try:
            WorkflowEngine(project_dir, allow_gate_prompt=False).resume(
                first["run_id"], outcome=outcome,
            )
            return "accepted"
        except HandoffError:
            return "stale"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(settle, range(2))) == ["accepted", "stale"]


def test_complete_accepts_structured_result_and_preserves_raw_output_file(project_dir):
    wf = project_dir / "domain.yml"
    wf.write_text(
        """
schema_version: "1.0"
workflow:
  id: "domain-cli"
  name: "Domain CLI"
  version: "1.0.0"
steps:
  - id: check
    command: sdd.tasks
    outcomes: [TASKS_READY, BLOCKED]
    input:
      args: "plan"
  - id: echo
    type: prompt
    prompt: "Outcome={{ steps.check.output.result.outcome }} Tasks={{ steps.check.output.result.count }}"
""",
        encoding="utf-8",
    )
    started = _json(_invoke(project_dir, ["workflow", "run", str(wf), "--json"]))
    raw_tasks = project_dir / "tasks.md"
    raw_tasks.write_text("- [ ] T001 [FEATURE] Demo\n", encoding="utf-8")
    result_file = project_dir / "result.json"
    result_file.write_text(
        json.dumps({"outcome": "TASKS_READY", "count": 1}), encoding="utf-8"
    )

    res = _invoke(
        project_dir,
        [
            "workflow",
            "complete",
            started["run_id"],
            "--request",
            started["request"]["request_id"],
            "--status",
            "completed",
            "--role",
            "sdd-planner",
            "--mode",
            "PLAN",
            "--output-file",
            str(raw_tasks),
            "--result-file",
            str(result_file),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    continued = _json(res)
    assert continued["request"]["prompt"] == "Outcome=TASKS_READY Tasks=1"
    saved = json.loads(_state_file(project_dir, started["run_id"]).read_text("utf-8"))
    check_out = saved["step_results"]["check"]["output"]
    assert check_out["output"] == "- [ ] T001 [FEATURE] Demo\n"
    assert check_out["result"] == {"outcome": "TASKS_READY", "count": 1}


def test_complete_rejects_routing_directives_and_undeclared_outcomes_without_state_change(
    project_dir,
):
    wf = project_dir / "strict-outcomes.yml"
    wf.write_text(
        """
schema_version: "1.0"
workflow:
  id: "strict-outcomes"
  name: "Strict Outcomes"
  version: "1.0.0"
steps:
  - id: impl
    command: sdd.implement
    outcomes: [COMPLETE, NEEDS_EVIDENCE]
    input:
      args: "all"
""",
        encoding="utf-8",
    )
    started = _json(_invoke(project_dir, ["workflow", "run", str(wf), "--json"]))
    run_id = started["run_id"]
    req_id = started["request"]["request_id"]
    before = _state_file(project_dir, run_id).read_bytes()

    # Both --result and --result-file together are rejected
    rf = project_dir / "r.json"
    rf.write_text('{"outcome": "COMPLETE"}', encoding="utf-8")
    both = _invoke(
        project_dir,
        [
            "workflow", "complete", run_id, "--request", req_id,
            "--status", "completed", "--result", '{"outcome": "COMPLETE"}',
            "--result-file", str(rf),
        ],
    )
    assert both.exit_code == 1
    assert _state_file(project_dir, run_id).read_bytes() == before

    # Routing directive disguised as domain result is rejected
    for bad_payload in (
        '{"outcome": "CALL_RESEARCH"}',
        '{"outcome": "NEEDS_EVIDENCE", "next_skill": "sdd-research"}',
        '{"outcome": "UNKNOWN_STATE"}',
    ):
        bad = _invoke(
            project_dir,
            [
                "workflow", "complete", run_id, "--request", req_id,
                "--status", "completed", "--result", bad_payload,
            ],
        )
        assert bad.exit_code == 1
        assert _state_file(project_dir, run_id).read_bytes() == before

    # Missing domain result when step declares outcomes is rejected
    missing = _invoke(
        project_dir,
        ["workflow", "complete", run_id, "--request", req_id, "--status", "completed"],
    )
    assert missing.exit_code == 1
    assert _state_file(project_dir, run_id).read_bytes() == before
