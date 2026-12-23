"""Tests for the Harness execution protocol (``workflows.handoff``)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from specify_cli.workflows.base import StepContext, StepStatus
from specify_cli.workflows.engine import RunState, WorkflowEngine
from specify_cli.workflows.handoff import (
    HANDOFF_KEY,
    HandoffError,
    build_outcome,
    check_outcome,
    handoff_step,
    pending_request,
    read_output_file,
)

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"

TWO_STEP = """
schema_version: "1.0"
workflow:
  id: "two"
  name: "Two"
  version: "1.0.0"
inputs:
  spec:
    type: string
    default: "build it"
steps:
  - id: draft
    command: speckit.specify
    input:
      args: "{{ inputs.spec }}"
  - id: echo
    type: prompt
    prompt: "Saw: {{ steps.draft.output.output }}"
"""


def _engine(project_dir: Path) -> WorkflowEngine:
    return WorkflowEngine(project_dir)


def _start(project_dir: Path, text: str = TWO_STEP) -> RunState:
    path = project_dir / "wf.yml"
    path.write_text(text, encoding="utf-8")
    engine = _engine(project_dir)
    return engine.execute(engine.load_workflow(str(path)), {})


def _state_file(project_dir: Path, run_id: str) -> Path:
    return project_dir / ".sdd" / "workflows" / "runs" / run_id / "state.json"


class TestHandoffStep:
    def test_role_names_resolve_from_registry_and_preserve_custom_namespaces(self):
        context = StepContext(run_id="r1")
        core = handoff_step(
            {"id": "t"}, context, kind="command", base_output={},
            operation="speckit.tasks", role="sdd-planner", mode="PLAN",
        )
        other = handoff_step(
            {"id": "t"}, context, kind="command", base_output={},
            operation="custom.tasks",
        )
        assert core.output["request"]["operation"] == "speckit.tasks"
        assert core.output["request"]["role"] == "sdd-planner"
        assert core.output["request"]["mode"] == "PLAN"
        assert "skill" not in core.output["request"]
        assert other.output["request"]["role"] == "custom-tasks"

    def test_legacy_skill_request_is_not_reused_as_pending_request(self):
        context = StepContext(run_id="r1")
        previous = {
            "request_id": "original",
            "run_id": "r1",
            "step_id": "t",
            "kind": "command",
            "operation": "speckit.tasks",
            "skill": "sdd-tasks",
            "args": "a",
            "attempt": 1,
        }
        reissued = handoff_step(
            {"id": "t", HANDOFF_KEY: {"request": previous, "previous_status": "paused"}},
            context, kind="command", base_output={},
            operation="speckit.tasks", role="sdd-planner", mode="PLAN", args="a",
        )
        assert reissued.output["request"]["request_id"] != previous["request_id"]
        assert reissued.output["request"]["role"] == "sdd-planner"
        assert reissued.output["request"]["mode"] == "PLAN"
        assert "skill" not in reissued.output["request"]

        same = handoff_step(
            {"id": "t", HANDOFF_KEY: {"request": reissued.output["request"], "previous_status": "paused"}},
            context, kind="command", base_output={},
            operation="speckit.tasks", role="sdd-planner", mode="PLAN", args="a",
        )
        assert same.output["request"] == reissued.output["request"]

    def test_fan_out_cannot_hand_off(self):
        result = handoff_step(
            {"id": "x"},
            StepContext(inside_fan_out=True),
            kind="command",
            base_output={},
            operation="speckit.tasks",
        )
        assert result.status == StepStatus.FAILED
        assert "fan-out" in result.error

    def test_pending_request_reissued_unchanged(self):
        context = StepContext(run_id="r1")
        first = handoff_step(
            {"id": "t"}, context, kind="command", base_output={},
            operation="speckit.tasks", role="sdd-planner", mode="PLAN", args="a",
        )
        request = first.output["request"]
        again = handoff_step(
            {"id": "t", HANDOFF_KEY: {"request": request, "previous_status": "paused"}},
            context, kind="command", base_output={},
            operation="speckit.tasks", role="sdd-planner", mode="PLAN", args="a",
        )
        assert again.status == StepStatus.PAUSED
        assert again.output["request"] == request

    def test_changed_work_gets_new_request(self):
        context = StepContext(run_id="r1")
        first = handoff_step(
            {"id": "t"}, context, kind="command", base_output={},
            operation="speckit.tasks", role="sdd-planner", mode="PLAN", args="a",
        )
        request = first.output["request"]
        again = handoff_step(
            {"id": "t", HANDOFF_KEY: {"request": request, "previous_status": "paused"}},
            context, kind="command", base_output={},
            operation="speckit.tasks", role="sdd-planner", mode="PLAN", args="b",
        )
        assert again.output["request"]["request_id"] != request["request_id"]
        assert again.output["request"]["args"] == "b"


class TestBuildOutcome:
    def test_rejects_unknown_status(self):
        with pytest.raises(HandoffError, match="Invalid status"):
            build_outcome("id", "done")

    def test_rejects_empty_request_id(self):
        with pytest.raises(HandoffError, match="request id"):
            build_outcome(" ", "completed")

    def test_rejects_blank_evidence(self):
        with pytest.raises(HandoffError, match="Evidence"):
            build_outcome("id", "completed", evidence=[""])

    def test_normalizes_fields(self):
        assert build_outcome("id", "failed", evidence=["a.md"], error="") == {
            "request_id": "id",
            "status": "failed",
            "output": None,
            "evidence": ["a.md"],
            "error": None,
        }


class TestReadOutputFile:
    def test_reads_utf8(self, tmp_path):
        path = tmp_path / "out.txt"
        path.write_bytes("résumé\r\nok".encode("utf-8"))
        assert read_output_file(path) == "résumé\nok"

    def test_missing_file(self, tmp_path):
        with pytest.raises(HandoffError, match="not found"):
            read_output_file(tmp_path / "nope.txt")

    def test_enforces_byte_limit(self, tmp_path, monkeypatch):
        from specify_cli.workflows import handoff

        monkeypatch.setattr(handoff, "MAX_OUTPUT_BYTES", 3)
        path = tmp_path / "out.txt"
        path.write_bytes(b"abc")
        assert read_output_file(path) == "abc"
        path.write_text("éé", encoding="utf-8")
        with pytest.raises(HandoffError, match="limit"):
            read_output_file(path)

    def test_does_not_follow_output_symlink(self, tmp_path):
        target = tmp_path / "target.txt"
        target.write_text("target", encoding="utf-8")
        link = tmp_path / "link.txt"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            pytest.skip("symlinks unavailable")
        with pytest.raises(HandoffError, match="symlink"):
            read_output_file(link)

    def test_non_utf8(self, tmp_path):
        path = tmp_path / "out.txt"
        path.write_bytes(b"\xff\xfe\x00")
        with pytest.raises(HandoffError, match="UTF-8"):
            read_output_file(path)


class TestEngineHandoff:
    def test_command_step_pauses_with_request(self, project_dir):
        state = _start(project_dir)
        assert state.status.value == "paused"
        request = pending_request(state)
        assert request["kind"] == "command"
        assert request["operation"] == "speckit.specify"
        assert request["role"] == "sdd-analyst"
        assert request["mode"] == "AUTHOR"
        assert "skill" not in request
        assert request["args"] == "build it"
        assert request["attempt"] == 1
        assert request["run_id"] == state.run_id
        assert request["step_id"] == "draft"

    def test_resume_without_outcome_keeps_request(self, project_dir):
        state = _start(project_dir)
        request = pending_request(state)
        resumed = _engine(project_dir).resume(state.run_id)
        assert pending_request(resumed) == request

    def test_outcome_output_visible_to_expressions(self, project_dir):
        state = _start(project_dir)
        request = pending_request(state)
        outcome = build_outcome(
            request["request_id"], "completed", output="spec.md", evidence=["spec.md"]
        )
        resumed = _engine(project_dir).resume(state.run_id, outcome=outcome)
        follow = pending_request(resumed)
        assert follow["kind"] == "prompt"
        assert follow["prompt"] == "Saw: spec.md"
        draft = resumed.step_results["draft"]
        assert draft["status"] == "completed"
        assert draft["output"]["status"] == "completed"
        assert draft["output"]["evidence"] == ["spec.md"]
        assert draft["output"]["exit_code"] == 0

    def test_failed_outcome_fails_run_and_retry_increments_attempt(self, project_dir):
        state = _start(project_dir)
        request = pending_request(state)
        outcome = build_outcome(request["request_id"], "failed", error="boom")
        failed = _engine(project_dir).resume(state.run_id, outcome=outcome)
        assert failed.status.value == "failed"
        assert "boom" in (failed.error or "")
        retried = _engine(project_dir).resume(state.run_id)
        retry = pending_request(retried)
        assert retry["attempt"] == 2
        assert retry["request_id"] != request["request_id"]

    @pytest.mark.parametrize("case", ["mismatched", "duplicate", "stale"])
    def test_invalid_outcomes_leave_state_unchanged(self, project_dir, case):
        state = _start(project_dir)
        request = pending_request(state)
        engine = _engine(project_dir)
        if case == "mismatched":
            request_id = "not-the-request"
        elif case == "duplicate":
            outcome = build_outcome(request["request_id"], "completed", output="x")
            engine.resume(state.run_id, outcome=outcome)
            request_id = request["request_id"]
        else:
            failed = build_outcome(request["request_id"], "failed")
            engine.resume(state.run_id, outcome=failed)
            engine.resume(state.run_id)
            request_id = request["request_id"]
        before = _state_file(project_dir, state.run_id).read_bytes()
        with pytest.raises(HandoffError):
            _engine(project_dir).resume(
                state.run_id, outcome=build_outcome(request_id, "completed")
            )
        assert _state_file(project_dir, state.run_id).read_bytes() == before

    def test_outcome_for_unpaused_run_rejected(self, project_dir):
        state = _start(project_dir)
        state = RunState.load(state.run_id, project_dir)
        with pytest.raises(HandoffError):
            check_outcome(
                type("S", (), {"status": "completed", "run_id": state.run_id})(),
                build_outcome("x", "completed"),
            )


class TestContracts:
    def test_outcome_schema_defines_domain_result_and_forbids_routing_directives(self):
        import re

        outcome_schema = json.loads(
            (CONTRACTS / "step-outcome.schema.json").read_text(encoding="utf-8")
        )
        assert outcome_schema["required"] == [
            "request_id",
            "status",
            "output",
            "evidence",
            "error",
        ]
        result_schema = outcome_schema["properties"]["result"]
        null_branch, obj_branch = result_schema["oneOf"]
        assert null_branch == {"type": "null"}
        assert obj_branch["required"] == ["outcome"]
        pattern = re.compile(obj_branch["properties"]["outcome"]["pattern"])
        for valid in ("COMPLETE", "NEEDS_EVIDENCE", "NEEDS_PLANNING", "FEASIBLE", "INFEASIBLE", "RATIFIED"):
            assert pattern.fullmatch(valid), valid
        for invalid in ("CALL_RESEARCH", "INVOKE_TASKS", "GOTO_SPECIFY", "RUN_NEXT", "lowercase", ""):
            assert not pattern.fullmatch(invalid), invalid
        for routing_key in ("next_skill", "next_command", "next_step", "dispatch", "invoke", "target_skill"):
            assert obj_branch["properties"][routing_key] is False

    def test_request_and_outcome_match_schemas(self, project_dir):
        jsonschema = pytest.importorskip("jsonschema")
        request_schema = json.loads(
            (CONTRACTS / "step-request.schema.json").read_text(encoding="utf-8")
        )
        outcome_schema = json.loads(
            (CONTRACTS / "step-outcome.schema.json").read_text(encoding="utf-8")
        )
        state = _start(project_dir)
        request = pending_request(state)
        jsonschema.validate(request, request_schema)
        outcome = build_outcome(request["request_id"], "completed", output="ok")
        jsonschema.validate(outcome, outcome_schema)
        resumed = _engine(project_dir).resume(state.run_id, outcome=outcome)
        jsonschema.validate(pending_request(resumed), request_schema)

    def test_outcome_schema_and_normalizer_support_shared_scenario_result_fields(self):
        from specify_cli.workflows.handoff import normalize_domain_result

        outcome_schema = json.loads(
            (CONTRACTS / "step-outcome.schema.json").read_text(encoding="utf-8")
        )
        obj_props = outcome_schema["properties"]["result"]["oneOf"][1]["properties"]
        for expected_field in (
            "scope",
            "evidence_refs",
            "blockers",
            "remaining_items",
            "recovery_refs",
            "progress",
            "budget",
            "side_effects",
            "human_decision_state",
        ):
            assert expected_field in obj_props, expected_field

        payload = {
            "outcome": "READY_FOR_ACCEPTANCE",
            "scope": {
                "object_id": "wrong-char-retry",
                "contract_revision": "v1",
                "included": ["US1", "FR-001"],
                "excluded": ["FR-003"],
            },
            "evidence_refs": ["EVD-010"],
            "blockers": [{"code": "NONE", "summary": "Awaiting human signoff"}],
            "remaining_items": [],
            "recovery_refs": {"contract_ref": "wrong-char-retry@v1", "idempotency_key": "k1"},
            "progress": {"fingerprint": "deliver:v1:2/2", "completed_count": 2, "remaining_count": 0},
            "budget": {"used_attempts": 1, "max_attempts": 6, "exhausted": False},
            "side_effects": [{"idempotency_key": "build-1", "status": "verified", "kind": "build"}],
            "human_decision_state": "PENDING",
        }
        assert normalize_domain_result(payload) == payload
        assert normalize_domain_result({"outcome": "NEEDS_EVIDENCE", "scope": "sys-repository"})["scope"] == "sys-repository"

        for bad_payload in (
            {"outcome": "PARTIAL", "human_decision_state": "BOGUS"},
            {"outcome": "PARTIAL", "side_effects": [{"idempotency_key": "k1", "status": "mystery"}]},
            {"outcome": "PARTIAL", "budget": {"used_attempts": True}},
            {"outcome": "PARTIAL", "evidence_refs": [""]},
            {"outcome": "PARTIAL", "scope": 123},
        ):
            with pytest.raises(HandoffError):
                normalize_domain_result(bad_payload)


@pytest.mark.parametrize(
    ("options", "error"),
    [
        ({"require_evidence": False, "evidence_optional_for": ["BLOCKED"]}, "requires"),
        ({"evidence_optional_for": "BLOCKED"}, "distinct declared outcomes"),
        ({"evidence_optional_for": ["UNKNOWN"]}, "distinct declared outcomes"),
        ({"evidence_optional_for": ["BLOCKED", "BLOCKED"]}, "distinct declared outcomes"),
    ],
)
def test_evidence_exemptions_require_explicit_outcome_policy(options, error):
    from specify_cli.workflows.handoff import unsupported_step_fields

    config = {"require_evidence": True, "outcomes": ["FEASIBLE", "BLOCKED"], **options}
    errors = unsupported_step_fields(config)
    assert any("evidence_optional_for" in item and error in item for item in errors)


def test_speckit_operation_without_role_fails_closed():
    context = StepContext(run_id="r1")
    result = handoff_step(
        {"id": "t"},
        context,
        kind="command",
        base_output={},
        operation="speckit.tasks",
    )
    assert result.status == StepStatus.FAILED
    assert "mapped Role" in (result.error or "")


def test_input_versions_change_mints_new_request_id():
    context = StepContext(run_id="r1")
    first = handoff_step(
        {"id": "t"},
        context,
        kind="command",
        base_output={},
        operation="speckit.implement",
        role="sdd-implement",
        mode="EXECUTE",
        args="T001",
        input_versions={"tasks.md": "sha256:aaa"},
        authorization={"ref": "DEC-002"},
        scope=["FR-001"],
        assignment=["T001"],
    )
    req1 = first.output["request"]
    same = handoff_step(
        {"id": "t", HANDOFF_KEY: {"request": req1, "previous_status": "paused"}},
        context,
        kind="command",
        base_output={},
        operation="speckit.implement",
        role="sdd-implement",
        mode="EXECUTE",
        args="T001",
        input_versions={"tasks.md": "sha256:aaa"},
        authorization={"ref": "DEC-002"},
        scope=["FR-001"],
        assignment=["T001"],
    )
    assert same.output["request"]["request_id"] == req1["request_id"]

    changed = handoff_step(
        {"id": "t", HANDOFF_KEY: {"request": req1, "previous_status": "paused"}},
        context,
        kind="command",
        base_output={},
        operation="speckit.implement",
        role="sdd-implement",
        mode="EXECUTE",
        args="T001",
        input_versions={"tasks.md": "sha256:bbb"},
        authorization={"ref": "DEC-002"},
        scope=["FR-001"],
        assignment=["T001"],
    )
    assert changed.output["request"]["request_id"] != req1["request_id"]


def test_structured_role_evidence_token_and_json_receipt_validation(tmp_path: Path):
    wf = tmp_path / "strict-role.yml"
    wf.write_text(
        """
schema_version: "1.0"
workflow:
  id: "strict-role"
  name: "Strict Role"
  version: "1.0.0"
steps:
  - id: cls
    command: speckit.specify
    mode: CLASSIFY
    require_role_evidence: true
    outcomes: [SPECIFY, BLOCKED]
""",
        encoding="utf-8",
    )
    engine = _engine(tmp_path)
    state = engine.execute(engine.load_workflow(str(wf)), {})
    req = pending_request(state)
    assert req is not None

    # Rejected tokens: free text, wrong role, wrong request_id
    for bad_token in (
        "trust me",
        f"harness:codex:sdd-qa:{req['request_id']}:s1",
        "harness:codex:sdd-analyst:other-req:s1",
    ):
        with pytest.raises(HandoffError):
            check_outcome(
                state,
                build_outcome(
                    req["request_id"],
                    "completed",
                    result={"outcome": "SPECIFY"},
                    invoked_role="sdd-analyst",
                    invoked_mode="CLASSIFY",
                    role_evidence=bad_token,
                ),
                project_root=tmp_path,
            )

    # Valid JSON receipt accepted; tampered JSON receipt rejected
    receipt_path = tmp_path / "receipt.json"
    receipt = {
        "run_id": state.run_id,
        "request_id": req["request_id"],
        "role": "sdd-analyst",
        "mode": "CLASSIFY",
        "harness": "codex",
        "session_id": "sess-42",
    }
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    matched = check_outcome(
        state,
        build_outcome(
            req["request_id"],
            "completed",
            result={"outcome": "SPECIFY"},
            invoked_role="sdd-analyst",
            invoked_mode="CLASSIFY",
            role_evidence="receipt.json",
        ),
        project_root=tmp_path,
    )
    assert matched["request_id"] == req["request_id"]

    tampered = dict(receipt, request_id="forged-id")
    receipt_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(HandoffError, match="request_id"):
        check_outcome(
            state,
            build_outcome(
                req["request_id"],
                "completed",
                result={"outcome": "SPECIFY"},
                invoked_role="sdd-analyst",
                invoked_mode="CLASSIFY",
                role_evidence="receipt.json",
            ),
            project_root=tmp_path,
        )


def test_failed_receipt_requires_role_and_mode_when_role_evidence_required(tmp_path: Path):
    wf = tmp_path / "fail-role.yml"
    wf.write_text(
        """
schema_version: "1.0"
workflow:
  id: "fail-role"
  name: "Fail Role"
  version: "1.0.0"
steps:
  - id: cls
    command: speckit.specify
    mode: CLASSIFY
    require_role_evidence: true
    outcomes: [SPECIFY, BLOCKED]
""",
        encoding="utf-8",
    )
    engine = _engine(tmp_path)
    state = engine.execute(engine.load_workflow(str(wf)), {})
    req = pending_request(state)
    assert req is not None

    with pytest.raises(HandoffError, match="--role"):
        check_outcome(
            state,
            build_outcome(req["request_id"], "failed", error="boom"),
            project_root=tmp_path,
        )
    with pytest.raises(HandoffError, match="--mode"):
        check_outcome(
            state,
            build_outcome(
                req["request_id"],
                "failed",
                error="boom",
                invoked_role="sdd-analyst",
                invoked_mode="AUTHOR",
            ),
            project_root=tmp_path,
        )
    matched = check_outcome(
        state,
        build_outcome(
            req["request_id"],
            "failed",
            error="boom",
            invoked_role="sdd-analyst",
            invoked_mode="CLASSIFY",
        ),
        project_root=tmp_path,
    )
    assert matched["request_id"] == req["request_id"]
