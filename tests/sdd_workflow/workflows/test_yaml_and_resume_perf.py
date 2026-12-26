"""Regression tests for depth-bounded YAML acceleration and resume/next call-count fixes."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from sdd_workflow.workflows import _execution, _yaml, command_next, handoff
from sdd_workflow.workflows.base import RunStatus
from sdd_workflow.workflows.engine import RunState, WorkflowDefinition, WorkflowEngine


def _make_prompt_workflow(wf_id: str = "perf-demo") -> WorkflowDefinition:
    return WorkflowDefinition.from_string(
        f"""\
schema_version: "1.0"
workflow:
  id: {wf_id}
  name: Perf Demo
  version: "1.0.0"
inputs:
  goal: {{type: string, required: true}}
steps:
  - id: ask
    type: command
    command: sdd.specify
    input:
      nested:
        items: ["a"]
    outcomes: [DRAFT_READY]
  - id: review
    type: gate
    message: "Approve?"
    options: ["approve", "reject"]
    on_reject: abort
"""
    )


def test_fast_safe_yaml_roundtrips_native_types_like_safe_load_dump() -> None:
    payload = {
        "date": date(2026, 12, 23),
        "unicode": "你好 🚀 café",
        "multiline": "line one\nline two\n",
        "steps": [{"id": "s1", "type": "prompt", "prompt": "hi\nworld"}],
    }
    expected_dump = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    actual_dump = _yaml.fast_safe_dump(payload, sort_keys=False, allow_unicode=True)
    assert yaml.safe_load(actual_dump) == yaml.safe_load(expected_dump)
    assert _yaml.fast_safe_load(actual_dump) == payload


def test_load_cached_yaml_reuses_parsed_result_per_unique_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _yaml.load_cached_yaml.cache_clear()
    calls = 0
    original = _yaml.fast_safe_load

    def counting_load(source: str):
        nonlocal calls
        calls += 1
        return original(source)

    monkeypatch.setattr(_yaml, "fast_safe_load", counting_load)

    src_a = "- id: a\n  type: prompt\n  prompt: one\n"
    src_b = "- id: b\n  type: prompt\n  prompt: two\n"

    first_a = _yaml.load_cached_yaml(src_a)
    second_a = _yaml.load_cached_yaml(src_a)
    first_b = _yaml.load_cached_yaml(src_b)

    assert first_a == second_a
    assert first_b[0]["id"] == "b"
    assert calls == 2
    assert _yaml.load_cached_yaml.cache_info().hits == 1


def test_record_mutation_does_not_corrupt_cached_yaml_source(tmp_path: Path) -> None:
    _yaml.load_cached_yaml.cache_clear()
    defn = _make_prompt_workflow()
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)

    first = engine.execute(defn, {"goal": "first"})
    assert first.status is RunStatus.PAUSED
    first.step_results["ask"]["input"]["nested"]["items"].append("MUTATED")
    first.step_results["ask"]["output"]["allowed_outcomes"].append("MUTATED")
    first_req = handoff.pending_request(first)
    assert first_req is not None
    first_after_cmd = engine.resume(
        first.run_id,
        outcome=handoff.build_outcome(
            first_req["request_id"],
            "completed",
            result={"outcome": "DRAFT_READY"},
            invoked_role=first_req["role"],
            invoked_mode=first_req["mode"],
        ),
    )
    assert first_after_cmd.status is RunStatus.PAUSED
    first_after_cmd.step_results["review"]["output"]["options"].append("MUTATED")

    second = engine.execute(defn, {"goal": "second"})
    assert second.step_results["ask"]["input"]["nested"]["items"] == ["a"]
    assert second.step_results["ask"]["output"]["allowed_outcomes"] == ["DRAFT_READY"]
    second_req = handoff.pending_request(second)
    assert second_req is not None
    second_after_cmd = engine.resume(
        second.run_id,
        outcome=handoff.build_outcome(
            second_req["request_id"],
            "completed",
            result={"outcome": "DRAFT_READY"},
            invoked_role=second_req["role"],
            invoked_mode=second_req["mode"],
        ),
    )
    assert second_after_cmd.step_results["review"]["output"]["options"] == [
        "approve",
        "reject",
    ]


@pytest.mark.parametrize(
    "payload",
    [
        "a: " + "[" * 100000,
        "a: " + "[" * 5000 + "]" * 5000,
    ],
    ids=["unbalanced-100k", "balanced-5k"],
)
def test_deeply_nested_yaml_raises_without_caching_error(payload: str) -> None:
    _yaml.load_cached_yaml.cache_clear()
    before_size = _yaml.load_cached_yaml.cache_info().currsize

    with pytest.raises(RecursionError):
        _yaml.fast_safe_load(payload)
    with pytest.raises(RecursionError):
        _yaml.load_cached_yaml(payload)
    assert _yaml.load_cached_yaml.cache_info().currsize == before_size

    with pytest.raises(ValueError, match="nested too deeply"):
        WorkflowDefinition.from_string(payload)


@pytest.mark.parametrize(
    "payload",
    [
        "!!python/object/apply:os.system [echo hi]\n",
        "a: [1, 2\n",
    ],
    ids=["unsafe-tag", "malformed"],
)
def test_unsafe_and_malformed_yaml_rejected(payload: str) -> None:
    with pytest.raises(yaml.YAMLError):
        _yaml.fast_safe_load(payload)
    with pytest.raises(ValueError, match="Invalid YAML"):
        WorkflowDefinition.from_string(payload)


def test_steps_of_rejects_non_string_source_and_validate_execution_wraps_error() -> None:
    with pytest.raises(TypeError, match="Expected YAML string source"):
        _execution.steps_of({"source": ["not", "a", "string"]})

    bad_tree = {
        "version": _execution.EXECUTION_VERSION,
        "offset": 0,
        "initial": {},
        "sequence": {"source": 123, "nodes": []},
    }
    with pytest.raises(ValueError, match="Invalid execution"):
        _execution.validate_execution(bad_tree)


def test_corrupted_schema_two_execution_rejected_without_writes(tmp_path: Path) -> None:
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(_make_prompt_workflow(), {"goal": "corrupt check"})
    state_path = state.runs_dir / "state.json"
    raw = json.loads(state_path.read_text(encoding="utf-8"))
    raw["execution"]["sequence"]["nodes"][0]["phase"] = "bogus"
    state_path.write_text(json.dumps(raw), encoding="utf-8")
    before = state_path.read_bytes()

    with pytest.raises(ValueError, match="Invalid execution"):
        engine.resume(state.run_id)

    assert state_path.read_bytes() == before


def test_legacy_schema_one_invalid_execution_rejected_without_locks(
    tmp_path: Path,
) -> None:
    run_id = "legacy-bad-tree"
    runs_dir = tmp_path / ".sdd" / "workflows" / "runs" / run_id
    runs_dir.mkdir(parents=True, exist_ok=True)
    state_payload = {
        "run_id": run_id,
        "workflow_id": "custom-old",
        "checkpoint_schema": 1,
        "installed_workflow_id": None,
        "installed_registry_root": None,
        "status": "paused",
        "current_step_index": 0,
        "execution": {"version": 1},
    }
    state_path = runs_dir / "state.json"
    state_path.write_text(json.dumps(state_payload), encoding="utf-8")
    before = state_path.read_bytes()

    with pytest.raises(ValueError, match="cannot be resumed"):
        WorkflowEngine(tmp_path, allow_gate_prompt=False).resume(run_id)

    assert state_path.read_bytes() == before
    assert not list((tmp_path / ".sdd" / "workflows").glob(".*.lock"))


def test_resume_validates_execution_tree_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(_make_prompt_workflow(), {"goal": "resume count"})
    req = handoff.pending_request(state)
    assert req is not None

    original = _execution.check_sequence
    top_level_calls = 0
    depth = 0

    def counting_check_sequence(seq, steps=None, *, shared=False):
        nonlocal top_level_calls, depth
        if depth == 0 and not shared:
            top_level_calls += 1
        depth += 1
        try:
            return original(seq, steps, shared=shared)
        finally:
            depth -= 1

    monkeypatch.setattr(_execution, "check_sequence", counting_check_sequence)
    resumed = engine.resume(
        state.run_id,
        outcome=handoff.build_outcome(
            req["request_id"],
            "completed",
            result={"outcome": "DRAFT_READY"},
            invoked_role=req["role"],
            invoked_mode=req["mode"],
        ),
    )
    assert resumed.status is RunStatus.PAUSED
    assert top_level_calls == 1


def test_next_action_skips_gate_outcome_for_pending_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(_make_prompt_workflow(), {"goal": "next short circuit"})
    loaded = RunState.load(state.run_id, tmp_path)

    gate_calls = 0
    original = command_next.cli._gate_outcome

    def counting_gate_outcome(s):
        nonlocal gate_calls
        gate_calls += 1
        return original(s)

    monkeypatch.setattr(command_next.cli, "_gate_outcome", counting_gate_outcome)
    action = command_next.next_action(loaded)

    assert action["type"] == "request"
    assert gate_calls == 0


def test_check_outcome_completed_walks_active_step_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(_make_prompt_workflow(), {"goal": "handoff count"})
    req = handoff.pending_request(state)
    assert req is not None
    outcome = handoff.build_outcome(
        req["request_id"],
        "completed",
        result={"outcome": "DRAFT_READY"},
        invoked_role=req["role"],
        invoked_mode=req["mode"],
    )

    active_calls = 0
    original = _execution.active_step

    def counting_active_step(tree):
        nonlocal active_calls
        active_calls += 1
        return original(tree)

    monkeypatch.setattr(_execution, "active_step", counting_active_step)
    matched = handoff.check_outcome(state, outcome)

    assert matched["request_id"] == req["request_id"]
    assert active_calls == 1


def test_loop_iteration_allocates_from_existing_nodes_without_steps_of(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    defn = WorkflowDefinition.from_string(
        """\
schema_version: "1.0"
workflow:
  id: loop-alloc
  name: Loop Alloc
  version: "1.0.0"
steps:
  - id: loop
    type: do-while
    condition: "{{ true }}"
    max_iterations: 3
    steps:
      - id: body
        type: prompt
        prompt: "step"
"""
    )
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    original_occurrences = _execution.occurrences
    original_transition = _execution.Execution.transition
    in_iterate = False
    iterate_count = 0
    saw_nodes_shell = False

    def spy_occurrences(steps):
        nonlocal saw_nodes_shell
        if steps and isinstance(steps[0], dict) and "phase" in steps[0]:
            saw_nodes_shell = True
        return original_occurrences(steps)

    def spy_transition(self, operation, *args, **kwargs):
        nonlocal in_iterate, iterate_count
        if operation == "iterate":
            iterate_count += 1
            in_iterate = True
        try:
            return original_transition(self, operation, *args, **kwargs)
        finally:
            if operation == "iterate":
                in_iterate = False

    monkeypatch.setattr(_execution, "occurrences", spy_occurrences)
    monkeypatch.setattr(_execution.Execution, "transition", spy_transition)

    state = engine.execute(defn)
    for _ in range(3):
        req = handoff.pending_request(state)
        assert req is not None
        state = engine.resume(
            state.run_id,
            outcome=handoff.build_outcome(req["request_id"], "completed", output="ok"),
        )
    assert state.status is RunStatus.COMPLETED
    assert iterate_count == 2
    assert saw_nodes_shell
    assert not in_iterate


def test_workflow_definition_from_yaml_reuses_yaml_cache_with_isolated_copies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _yaml.load_cached_yaml.cache_clear()
    wf_path = tmp_path / "cached.yml"
    wf_path.write_text(
        """\
schema_version: "1.0"
workflow:
  id: cached-def
  name: Cached Def
  version: "1.0.0"
steps:
  - id: ask
    type: prompt
    prompt: "hello"
""",
        encoding="utf-8",
    )
    calls = 0
    original = _yaml.fast_safe_load

    def counting_load(source):
        nonlocal calls
        calls += 1
        return original(source)

    monkeypatch.setattr(_yaml, "fast_safe_load", counting_load)

    first = WorkflowDefinition.from_yaml(wf_path)
    first.steps[0]["prompt"] = "MUTATED"
    first.data["workflow"]["name"] = "MUTATED"
    second = WorkflowDefinition.from_yaml(wf_path)

    assert calls == 1
    assert second.steps[0]["prompt"] == "hello"
    assert second.name == "Cached Def"


def test_checkpoint_uses_retired_shell_skips_load_definition_deepcopy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sdd_workflow.workflows.engine import checkpoint_uses_retired_shell

    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(_make_prompt_workflow("no-shell-check"), {"goal": "ok"})

    def fail_load_definition(self):
        raise AssertionError("checkpoint_uses_retired_shell should read YAML read-only")

    monkeypatch.setattr(RunState, "load_definition", fail_load_definition)
    assert checkpoint_uses_retired_shell(state) is False

    # Negative: a retired shell step in an unexpanded branch is still detected.
    state.definition_path.write_text(
        """\
schema_version: "1.0"
workflow:
  id: no-shell-check
  name: Shell Branch
  version: "1.0.0"
steps:
  - id: gate-branch
    type: if
    condition: "{{ false }}"
    then:
      - id: legacy
        type: shell
        run: echo hi
""",
        encoding="utf-8",
    )
    assert checkpoint_uses_retired_shell(state) is True


def test_run_state_save_skips_unchanged_inputs_json_and_updates_on_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = RunState(run_id="inputs-skip", workflow_id="demo", project_root=tmp_path)
    state.inputs = {"goal": "initial"}

    written: list[str] = []
    original = RunState._atomic_write_json

    @staticmethod
    def spy_write(path: Path, data: dict) -> None:
        written.append(path.name)
        original(path, data)

    monkeypatch.setattr(RunState, "_atomic_write_json", spy_write)

    state.save()
    state.save()
    state.save()
    assert written == ["state.json", "inputs.json", "state.json", "state.json"]

    state.inputs = {"goal": "updated"}
    state.save()
    assert written == [
        "state.json",
        "inputs.json",
        "state.json",
        "state.json",
        "state.json",
        "inputs.json",
    ]
    assert json.loads((state.runs_dir / "inputs.json").read_text(encoding="utf-8")) == {
        "inputs": {"goal": "updated"}
    }


def test_if_and_switch_children_share_parent_source_and_preserve_legacy_compat(
    tmp_path: Path,
) -> None:
    defn = WorkflowDefinition.from_string(
        """\
schema_version: "1.0"
workflow:
  id: branch-share
  name: Branch Share
  version: "1.0.0"
inputs:
  route: {type: string, default: "a"}
steps:
  - id: outer-if
    type: if
    condition: "{{ true }}"
    then:
      - id: inner-switch
        type: switch
        expression: "{{ inputs.route }}"
        cases:
          a:
            - id: ask-a
              type: prompt
              prompt: "branch a"
        on_unmatched: fail
"""
    )
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(defn, {"route": "a"})
    assert state.status is RunStatus.PAUSED

    raw = json.loads((state.runs_dir / "state.json").read_text(encoding="utf-8"))
    if_node = raw["execution"]["sequence"]["nodes"][0]
    switch_node = if_node["children"][0]["nodes"][0]
    assert "source" not in if_node["children"][0]
    assert "source" not in switch_node["children"][0]

    # Resume completes cleanly using shared branch sources.
    req = handoff.pending_request(state)
    assert req is not None
    done = engine.resume(
        state.run_id,
        outcome=handoff.build_outcome(req["request_id"], "completed", output="ok"),
    )
    assert done.status is RunStatus.COMPLETED

    # Negative: tampering matched_case or child node length is rejected on load.
    bad_case = json.loads((state.runs_dir / "state.json").read_text(encoding="utf-8"))
    bad_case["execution"]["sequence"]["nodes"][0]["children"][0]["nodes"][0]["result"][
        "output"
    ]["matched_case"] = "nonexistent"
    with pytest.raises(ValueError, match="Invalid execution"):
        _execution.validate_execution(bad_case["execution"])

    bad_len = json.loads((state.runs_dir / "state.json").read_text(encoding="utf-8"))
    bad_len["execution"]["sequence"]["nodes"][0]["children"][0]["nodes"].append(
        {"phase": "ready"}
    )
    with pytest.raises(ValueError, match="Invalid execution"):
        _execution.validate_execution(bad_len["execution"])

    # Backward compatibility: legacy persisted if/switch child with explicit source still loads.
    legacy = json.loads((state.runs_dir / "state.json").read_text(encoding="utf-8"))
    legacy["execution"]["sequence"]["nodes"][0]["children"][0]["source"] = (
        _yaml.fast_safe_dump(defn.steps[0]["then"], sort_keys=False)
    )
    _execution.validate_execution(legacy["execution"])
