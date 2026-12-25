"""Deterministic tests for P2 workflow orchestration primitives (#35).

Covers:
- Structured domain result normalization, JSON ``--output-file`` auto-projection
  without altering raw ``output``, anti-routing validation, and step ``outcomes``
- ``SwitchStep`` ``on_unmatched: fail | skip`` validation and execution
- ``WhileStep`` and ``DoWhileStep`` ``on_exhausted: fail | complete`` and
  persisted ``progress_key`` no-progress detection across restarts and legacy
  checkpoints
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sdd_workflow.workflows.base import RunStatus
from sdd_workflow.workflows.engine import RunState, WorkflowDefinition, WorkflowEngine, validate_workflow
from sdd_workflow.workflows.handoff import (
    HandoffError,
    build_outcome,
    normalize_domain_result,
    pending_request,
)


def _run_yaml(tmp_path: Path, yaml_text: str, inputs: dict | None = None) -> tuple[WorkflowEngine, RunState]:
    wf_path = tmp_path / "workflow.yml"
    wf_path.write_text(yaml_text, encoding="utf-8")
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    definition = engine.load_workflow(wf_path)
    assert validate_workflow(definition) == []
    state = engine.execute(definition, inputs or {})
    return engine, state


class TestDomainResultContract:
    def test_auto_projects_json_output_file_while_preserving_raw_output_text(self, tmp_path: Path):
        raw_json = '{"outcome": "NEEDS_EVIDENCE", "affected_tasks": ["T003"]}\n'
        outcome = build_outcome("req-1", "completed", output=raw_json)
        assert outcome["output"] == raw_json
        assert outcome["result"] == {"outcome": "NEEDS_EVIDENCE", "affected_tasks": ["T003"]}

    def test_plain_text_markdown_and_unrelated_json_leave_result_absent(self):
        for raw in (
            None,
            "reviewed",
            "fix",
            "# Tasks\n- [ ] T001 [FEATURE] Work\n",
            '["not", "an", "object"]',
            '{"unrelated": 123}',
        ):
            outcome = build_outcome("req-1", "completed", output=raw)
            assert "result" not in outcome
            assert outcome["output"] == raw

    @pytest.mark.parametrize(
        "bad",
        [
            {"outcome": "CALL_RESEARCH"},
            {"outcome": "INVOKE_TASKS"},
            {"outcome": "GOTO_SPECIFY"},
            {"outcome": "RUN_NEXT"},
            {"outcome": "lowercase"},
            {"outcome": ""},
            {"outcome": "NEEDS_EVIDENCE", "next_skill": "sdd-research"},
            {"outcome": "NEEDS_EVIDENCE", "nested": [{"dispatch": "sdd-tasks"}]},
            {"outcome": "NEEDS_EVIDENCE", "target_skill": "sdd-implementer"},
        ],
    )
    def test_rejects_routing_directives_and_malformed_outcomes(self, bad):
        with pytest.raises(HandoffError):
            normalize_domain_result(bad, strict=True)
        with pytest.raises(HandoffError):
            build_outcome("req-1", "completed", output=json.dumps(bad))

    def test_explicit_result_requires_outcome_key(self):
        with pytest.raises(HandoffError, match="outcome"):
            normalize_domain_result({"no_outcome": True}, strict=True)
        with pytest.raises(HandoffError, match="outcome"):
            build_outcome("req-1", "completed", result={"no_outcome": True})

    def test_validates_step_outcomes_list_in_workflow_definition(self):
        invalid_yaml = """
schema_version: "1.0"
workflow:
  id: "bad-outcomes"
  name: "Bad Outcomes"
  version: "1.0.0"
steps:
  - id: s1
    command: sdd.tasks
    outcomes: [PLANNED, CALL_RESEARCH, PLANNED]
    input:
      args: "x"
"""
        definition = WorkflowDefinition.from_string(invalid_yaml)
        errors = validate_workflow(definition)
        assert any("routing command" in err for err in errors)
        assert any("duplicate outcome 'PLANNED'" in err for err in errors)


class TestStrictSwitch:
    def test_on_unmatched_fail_halts_on_unexpected_outcome(self, tmp_path: Path):
        yaml_text = """
schema_version: "1.0"
workflow:
  id: "strict-switch"
  name: "Strict Switch"
  version: "1.0.0"
steps:
  - id: work
    command: sdd.implement
    input:
      args: "all"
  - id: route
    type: switch
    expression: "{{ steps.work.output.result.outcome | default('MISSING') }}"
    on_unmatched: fail
    cases:
      COMPLETE:
        - id: done-note
          type: prompt
          prompt: "Completed cleanly"
"""
        engine, state = _run_yaml(tmp_path, yaml_text)
        req = pending_request(state)
        failed = engine.resume(
            state.run_id,
            outcome=build_outcome(
                req["request_id"], "completed", result={"outcome": "PARTIAL"},
                invoked_role=req["role"], invoked_mode=req["mode"],
            ),
        )
        assert failed.status is RunStatus.FAILED
        assert "PARTIAL" in (failed.error or "")
        assert "did not match any case" in (failed.error or "")

    def test_switch_validation_rejects_default_with_on_unmatched_fail(self):
        definition = WorkflowDefinition.from_string(
            """
schema_version: "1.0"
workflow:
  id: "bad-switch"
  name: "Bad Switch"
  version: "1.0.0"
steps:
  - id: route
    type: switch
    expression: "{{ inputs.x }}"
    on_unmatched: fail
    cases:
      A: []
    default: []
"""
        )
        errors = validate_workflow(definition)
        assert any("cannot combine 'default' with on_unmatched='fail'" in e for e in errors)


class TestBoundedLoopsAndNoProgress:
    LOOP_WORKFLOW = """
schema_version: "1.0"
workflow:
  id: "evidence-loop"
  name: "Evidence Loop"
  version: "1.0.0"
steps:
  - id: assess
    command: sdd.implement
    outcomes: [COMPLETE, NEEDS_EVIDENCE]
    input:
      args: "T003"
  - id: resolve
    type: while
    condition: "{{ (steps.reassess.output.result.outcome | default(steps.assess.output.result.outcome)) == 'NEEDS_EVIDENCE' }}"
    max_iterations: 3
    on_exhausted: fail
    progress_key: "{{ [steps.reassess.output.result.outcome | default(steps.assess.output.result.outcome), steps.reassess.output.result.gap | default(steps.assess.output.result.gap)] }}"
    steps:
      - id: research
        command: sdd.research
        outcomes: [FEASIBLE, INFEASIBLE, UNRESOLVED]
        input:
          args: "{{ steps.reassess.output.result.gap | default(steps.assess.output.result.gap) }}"
      - id: reassess
        command: sdd.implement
        outcomes: [COMPLETE, NEEDS_EVIDENCE]
        input:
          args: "T003"
"""

    def test_loop_converges_across_distinct_gaps(self, tmp_path: Path):
        engine, state = _run_yaml(tmp_path, self.LOOP_WORKFLOW)
        r0 = pending_request(state)
        state = engine.resume(
            state.run_id,
            outcome=build_outcome(
                r0["request_id"], "completed", result={"outcome": "NEEDS_EVIDENCE", "gap": "gap-1"},
                invoked_role=r0["role"], invoked_mode=r0["mode"],
            ),
        )
        req_res_0 = pending_request(state)
        assert req_res_0["operation"] == "sdd.research"
        assert req_res_0["role"] == "sdd-architect"
        assert req_res_0["args"] == "gap-1"
        state = engine.resume(
            state.run_id,
            outcome=build_outcome(
                req_res_0["request_id"], "completed", result={"outcome": "FEASIBLE"},
                invoked_role=req_res_0["role"], invoked_mode=req_res_0["mode"],
            ),
        )
        req_imp_0 = pending_request(state)
        state = engine.resume(
            state.run_id,
            outcome=build_outcome(
                req_imp_0["request_id"], "completed", result={"outcome": "NEEDS_EVIDENCE", "gap": "gap-2"},
                invoked_role=req_imp_0["role"], invoked_mode=req_imp_0["mode"],
            ),
        )
        req_res_1 = pending_request(state)
        assert req_res_1["args"] == "gap-2"
        state = engine.resume(
            state.run_id,
            outcome=build_outcome(
                req_res_1["request_id"], "completed", result={"outcome": "FEASIBLE"},
                invoked_role=req_res_1["role"], invoked_mode=req_res_1["mode"],
            ),
        )
        req_imp_1 = pending_request(state)
        state = engine.resume(
            state.run_id,
            outcome=build_outcome(
                req_imp_1["request_id"], "completed", result={"outcome": "COMPLETE"},
                invoked_role=req_imp_1["role"], invoked_mode=req_imp_1["mode"],
            ),
        )
        assert state.status is RunStatus.COMPLETED

    def test_no_progress_detected_across_process_restart_and_oscillation(self, tmp_path: Path):
        engine, state = _run_yaml(tmp_path, self.LOOP_WORKFLOW)
        run_id = state.run_id
        r0 = pending_request(state)
        state = engine.resume(
            run_id,
            outcome=build_outcome(
                r0["request_id"], "completed", result={"outcome": "NEEDS_EVIDENCE", "gap": "gap-A"},
                invoked_role=r0["role"], invoked_mode=r0["mode"],
            ),
        )
        r1 = pending_request(state)
        state = engine.resume(
            run_id,
            outcome=build_outcome(
                r1["request_id"], "completed", result={"outcome": "FEASIBLE"},
                invoked_role=r1["role"], invoked_mode=r1["mode"],
            ),
        )
        r2 = pending_request(state)
        state = engine.resume(
            run_id,
            outcome=build_outcome(
                r2["request_id"], "completed", result={"outcome": "NEEDS_EVIDENCE", "gap": "gap-B"},
                invoked_role=r2["role"], invoked_mode=r2["mode"],
            ),
        )
        reloaded_state = RunState.load(run_id, tmp_path)
        pending_before_restart = pending_request(reloaded_state)
        assert pending_before_restart["args"] == "gap-B"

        fresh_engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
        reloaded_state = fresh_engine.resume(
            run_id,
            outcome=build_outcome(
                pending_before_restart["request_id"], "completed", result={"outcome": "UNRESOLVED"},
                invoked_role=pending_before_restart["role"], invoked_mode=pending_before_restart["mode"],
            ),
        )
        r3 = pending_request(reloaded_state)
        stalled = fresh_engine.resume(
            run_id,
            outcome=build_outcome(
                r3["request_id"], "completed", result={"outcome": "NEEDS_EVIDENCE", "gap": "gap-A"},
                invoked_role=r3["role"], invoked_mode=r3["mode"],
            ),
        )
        assert stalled.status is RunStatus.FAILED
        assert "made no progress" in (stalled.error or "")
        assert pending_request(stalled) is None

    def test_on_exhausted_fail_halts_when_max_iterations_reached_unconverged(self, tmp_path: Path):
        yaml_text = """
schema_version: "1.0"
workflow:
  id: "exhaust-loop"
  name: "Exhaust Loop"
  version: "1.0.0"
steps:
  - id: spin
    type: do-while
    max_iterations: 2
    on_exhausted: fail
    progress_key: "{{ steps.attempt.output.result.step }}"
    condition: "{{ steps.attempt.output.result.outcome == 'NEEDS_EVIDENCE' }}"
    steps:
      - id: attempt
        command: sdd.research
        outcomes: [NEEDS_EVIDENCE, FEASIBLE]
        input:
          args: "probe"
"""
        engine, state = _run_yaml(tmp_path, yaml_text)
        r1 = pending_request(state)
        state = engine.resume(
            state.run_id,
            outcome=build_outcome(
                r1["request_id"], "completed", result={"outcome": "NEEDS_EVIDENCE", "step": 1},
                invoked_role=r1["role"], invoked_mode=r1["mode"],
            ),
        )
        assert state.status is RunStatus.PAUSED
        r2 = pending_request(state)
        exhausted = engine.resume(
            state.run_id,
            outcome=build_outcome(
                r2["request_id"], "completed", result={"outcome": "NEEDS_EVIDENCE", "step": 2},
                invoked_role=r2["role"], invoked_mode=r2["mode"],
            ),
        )
        assert exhausted.status is RunStatus.FAILED
        assert "exhausted max_iterations (2)" in (exhausted.error or "")

    def test_loop_validation_rejects_static_progress_key_and_bad_on_exhausted(self):
        definition = WorkflowDefinition.from_string(
            """
schema_version: "1.0"
workflow:
  id: "bad-loop"
  name: "Bad Loop"
  version: "1.0.0"
steps:
  - id: w
    type: while
    condition: "{{ inputs.x }}"
    on_exhausted: halt
    progress_key: "constant-without-expression"
    steps:
      - id: p
        type: prompt
        prompt: "hi"
"""
        )
        errors = validate_workflow(definition)
        assert any("'on_exhausted' must be 'complete' or 'fail'" in e for e in errors)
        assert any("'progress_key' must be a string containing at least one" in e for e in errors)

    def test_legacy_saved_loop_checkpoint_without_progress_or_result_resumes_cleanly(
        self, tmp_path: Path
    ):
        yaml_text = """
schema_version: "1.0"
workflow:
  id: "legacy-loop"
  name: "Legacy Loop"
  version: "1.0.0"
steps:
  - id: repeat
    type: do-while
    max_iterations: 2
    condition: "{{ steps.ask.output.output != 'done' }}"
    steps:
      - id: ask
        type: prompt
        prompt: "check"
"""
        engine, state = _run_yaml(tmp_path, yaml_text)
        # First iteration returns 'more', pausing inside second iteration without 'progress' key in node
        state = engine.resume(
            state.run_id,
            outcome=build_outcome(pending_request(state)["request_id"], "completed", output="more"),
        )
        state_path = state.runs_dir / "state.json"
        raw_state = json.loads(state_path.read_text("utf-8"))
        loop_node = raw_state["execution"]["sequence"]["nodes"][0]
        assert "progress" not in loop_node

        finished = WorkflowEngine(tmp_path, allow_gate_prompt=False).resume(
            state.run_id,
            outcome=build_outcome(pending_request(state)["request_id"], "completed", output="done"),
        )
        assert finished.status is RunStatus.COMPLETED
