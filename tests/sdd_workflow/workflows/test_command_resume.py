"""Command-focused workflow tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest



class TestWorkflowJsonOutput:
    """Test the --json machine-readable output for run/resume/status."""

    _WF = """
schema_version: "1.0"
workflow:
  id: "json-wf"
  name: "JSON WF"
  version: "1.0.0"
steps:
  - id: ask
    type: gate
    message: "Review"
    options: [approve, reject]
  - id: after
    type: if
    condition: "{{ true }}"
    then: []
"""

    _WF_RAISE = """
schema_version: "1.0"
workflow:
  id: "json-raise"
  name: "JSON Raise"
  version: "1.0.0"
inputs:
  verdict:
    type: string
    default: ""
  payload:
    type: string
    default: "[]"
steps:
  - id: ask
    type: gate
    message: "Review"
    options: [approve, reject]
    verdict_input: verdict
  - id: parse
    type: if
    condition: "{{ inputs.payload | from_json | length }}"
    then:
      - id: after
        type: if
        condition: "{{ true }}"
        then: []
"""

    _WF_FAIL = """
schema_version: "1.0"
workflow:
  id: "json-fail"
  name: "JSON Fail"
  version: "1.0.0"
inputs:
  count:
    type: number
    default: 1
steps:
  - id: boom
    type: switch
    expression: "fail"
    on_unmatched: fail
    cases:
      ok: []
"""

    def _write_wf(self, project_dir, text, name):
        path = project_dir / f"{name}.yml"
        path.write_text(text, encoding="utf-8")
        return path

    def _invoke(self, project_dir, args):
        from typer.testing import CliRunner
        from unittest.mock import patch
        from sdd_workflow import app

        runner = CliRunner()
        with patch.object(Path, "cwd", return_value=project_dir):
            return runner.invoke(app, args, catch_exceptions=False)

    def test_resume_json(self, project_dir):
        wf = self._write_wf(project_dir, self._WF, "gated3")
        rid = json.loads(
            self._invoke(project_dir, ["workflow", "run", str(wf), "--json"]).stdout
        )["run_id"]
        # Non-interactive resume re-runs the gate, which pauses again.
        resumed = json.loads(
            self._invoke(project_dir, ["workflow", "resume", rid, "--json"]).stdout
        )
        assert resumed["run_id"] == rid
        assert resumed["status"] == "paused"

    def test_recorded_gate_requires_the_pending_id_and_rejects_invalid_answers(self, project_dir):
        wf = self._write_wf(
            project_dir, self._WF.replace("    message:", "    record_decisions: true\n    message:", 1),
            "recorded-gate",
        )
        started = json.loads(
            self._invoke(project_dir, ["workflow", "run", str(wf), "--json"]).stdout
        )
        rid = started["run_id"]
        gate_id = started["gate"]["gate_id"]
        path = project_dir / ".sdd" / "workflows" / "runs" / rid / "state.json"
        checkpoint = path.read_bytes()
        for response in ("no-equals", "other-id=approve", f"{gate_id}=unknown"):
            bad = self._invoke(
                project_dir, ["workflow", "resume", rid, "--gate-response", response, "--json"]
            )
            assert bad.exit_code == 1
            assert not bad.stdout and "Error:" in bad.stderr
            assert path.read_bytes() == checkpoint
        approved = self._invoke(
            project_dir, ["workflow", "resume", rid, "--gate-response", f"{gate_id}=approve", "--json"]
        )
        assert approved.exit_code == 0, approved.stderr
        assert json.loads(approved.stdout)["status"] == "completed"
        state = json.loads(path.read_bytes())
        decisions = state["step_results"]["ask"]["output"]["decisions"]
        assert len(decisions) == 1
        assert decisions[0]["gate_id"] == gate_id
        assert decisions[0]["choice"] == "approve"
        assert decisions[0]["question"] == "Review"

    def test_resume_json_step_exception_reports_failed_run(self, project_dir):
        wf = self._write_wf(project_dir, self._WF_RAISE, "raise")
        rid = json.loads(
            self._invoke(project_dir, ["workflow", "run", str(wf), "--json"]).stdout
        )["run_id"]
        # The approved gate lets the run reach `parse`, whose `from_json`
        # raises on the supplied payload and fails the resumed run.
        result = self._invoke(
            project_dir,
            [
                "workflow", "resume", rid, "--json",
                "--input", "verdict=approve", "--input", "payload=not json",
            ],
        )
        assert result.exit_code == 1
        payload = json.loads(result.stdout)
        assert payload["run_id"] == rid
        assert payload["status"] == "failed"
        assert payload["current_step_id"] == "parse"
        assert payload["error"].startswith("from_json: invalid JSON")
        assert result.stderr == ""

    def test_resume_json_refused_before_running_is_not_a_run_outcome(
        self, project_dir
    ):
        from sdd_workflow.workflows.engine import RunState

        wf = self._write_wf(project_dir, self._WF_FAIL, "fail")
        failed = json.loads(
            self._invoke(project_dir, ["workflow", "run", str(wf), "--json"]).stdout
        )
        assert failed["status"] == "failed"
        # Input validation rejects the resume before the run continues, so
        # the run's recorded failure is not this error and is not reported.
        result = self._invoke(
            project_dir,
            ["workflow", "resume", failed["run_id"], "--json", "--input", "count=abc"],
        )
        assert result.exit_code == 1
        assert result.stdout == ""
        assert "Input 'count' expected a number" in result.stderr
        state = RunState.load(failed["run_id"], project_dir)
        assert state.error == failed["error"]

    def test_resume_json_refused_with_matching_old_error_is_not_a_run_outcome(
        self, project_dir
    ):
        """A refused resume is not reported as the run's outcome even when the
        previously recorded failure has exactly the same message."""
        from sdd_workflow.workflows.engine import RunState

        wf = self._write_wf(project_dir, self._WF_FAIL, "fail")
        failed = json.loads(
            self._invoke(project_dir, ["workflow", "run", str(wf), "--json"]).stdout
        )
        message = "Input 'count' expected a number, got 'abc'."
        state = RunState.load(failed["run_id"], project_dir)
        state.error = message
        state.save()

        result = self._invoke(
            project_dir,
            ["workflow", "resume", failed["run_id"], "--json", "--input", "count=abc"],
        )
        assert result.exit_code == 1
        assert result.stdout == ""
        assert message in result.stderr



class TestResumeWithInputs:
    """Test that `workflow resume` can accept updated workflow inputs."""

    _WF_NUM = """
schema_version: "1.0"
workflow:
  id: "resume-num-wf"
  name: "Resume Num WF"
  version: "1.0.0"
inputs:
  count:
    type: number
    default: 1
steps:
  - id: gate
    type: gate
    message: "Review"
    options: [approve, reject]
"""

    def _engine(self, project_dir):
        from sdd_workflow.workflows.engine import WorkflowEngine
        return WorkflowEngine(project_dir)

    def test_cli_resume_input_invalid_format_errors(self, project_dir):
        from typer.testing import CliRunner
        from unittest.mock import patch
        from sdd_workflow import app
        from sdd_workflow.workflows.engine import WorkflowDefinition

        definition = WorkflowDefinition.from_string(self._WF_NUM)
        state = self._engine(project_dir).execute(definition)

        runner = CliRunner()
        with patch.object(Path, "cwd", return_value=project_dir):
            result = runner.invoke(
                app, ["workflow", "resume", state.run_id, "--input", "bogus"]
            )
        assert result.exit_code == 1
        assert "Invalid input format" in result.stdout



class TestWorkflowStepStartProgressLine:
    """The `run`/`resume` step-progress line must render the step id literally.

    The line is built as `  ▸ [<id>] <label> …`, so Rich parsed the bracketed id
    as a style tag: it silently swallowed the id (the only identifying content
    on the line), applied it as formatting when the id happened to be a real
    style like `bold`, and raised MarkupError — failing the whole run — when the
    id formed a closing tag such as `/`. `validate_workflow` places no charset
    restriction on step ids, so all of these are accepted workflows.
    """

    def test_resume_progress_line_shows_step_id(self, tmp_path, monkeypatch):
        """`workflow resume` installs its own copy of the same callback, so it
        needs independent coverage — a one-line fix would miss the twin."""
        import json as _json

        from typer.testing import CliRunner
        from sdd_workflow import app

        monkeypatch.chdir(tmp_path)
        path = tmp_path / "wf.yml"
        path.write_text(
            'schema_version: "1.0"\n'
            "workflow:\n"
            '  id: "probe-resume"\n'
            '  name: "Probe"\n'
            '  version: "1.0.0"\n'
            "steps:\n"
            "  - id: boom\n"
            "    type: switch\n"
            '    expression: "fail"\n'
            "    on_unmatched: fail\n"
            "    cases:\n"
            "      ok: []\n",
            encoding="utf-8",
        )
        runner = CliRunner()
        first = runner.invoke(app, ["workflow", "run", str(path), "--json"])
        run_id = _json.loads(first.stdout).get("run_id")
        assert run_id

        resumed = runner.invoke(app, ["workflow", "resume", run_id])
        assert "[boom]" in resumed.stdout



class TestWorkflowRunExitCodes:
    """CLI-level tests for the run/resume process exit codes."""

    _WF_FAIL = """
schema_version: "1.0"
workflow:
  id: "exit-fail"
  name: "Exit Fail"
  version: "1.0.0"
steps:
  - id: boom
    type: switch
    expression: "fail"
    on_unmatched: fail
    cases:
      ok: []
"""

    def _write(self, tmp_path, content):
        path = tmp_path / "wf.yml"
        path.write_text(content, encoding="utf-8")
        return path

    def test_resume_failed_run_exits_nonzero(self, tmp_path, monkeypatch):
        # End-to-end coverage for the `workflow resume` exit-code mapping:
        # resuming a run whose outcome is still `failed` must exit non-zero,
        # mirroring `workflow run`. Resume re-executes the failed step, which
        # fails again, so the resumed outcome stays `failed`.
        import json as _json
        from typer.testing import CliRunner
        from sdd_workflow import app

        monkeypatch.chdir(tmp_path)
        (tmp_path / ".sdd").mkdir()  # `workflow resume` requires a project
        runner = CliRunner()
        run = runner.invoke(
            app,
            ["workflow", "run", str(self._write(tmp_path, self._WF_FAIL)), "--json"],
        )
        assert run.exit_code == 1, run.stdout
        run_id = _json.loads(run.stdout)["run_id"]

        resumed = runner.invoke(app, ["workflow", "resume", run_id, "--json"])
        assert resumed.exit_code == 1, resumed.stdout
        payload = _json.loads(resumed.stdout)
        assert payload["status"] == "failed"



class TestWorkflowCliAlignment:
    """CLI alignment with extension/preset commands (#2342)."""

    _GATED_WORKFLOW_YAML = """
schema_version: "1.0"
workflow:
  id: "gated-wf"
  name: "Gated Workflow"
  version: "1.0.0"
steps:
  - id: ask
    type: gate
    message: "Review"
    options: [approve, reject]
"""

    def _install_and_run_gated(self, runner, app, project_dir):
        """Install a gate-step workflow and run it to a paused state.

        Returns the run_id. The gate step pauses without any interactive
        input, giving a resumable run tied to an installed workflow ID.
        """
        src = project_dir / ".sdd" / "workflows" / "gated-wf"
        src.mkdir(parents=True, exist_ok=True)
        (src / "workflow.yml").write_text(self._GATED_WORKFLOW_YAML, encoding="utf-8")

        result = runner.invoke(app, ["workflow", "run", "gated-wf", "--json"])
        assert result.exit_code == 0, result.output
        payload = json.loads(result.stdout)
        assert payload["status"] == "paused"
        return payload["run_id"]

    def test_resume_preload_io_error_is_reported_cleanly(
        self, project_dir, monkeypatch
    ):
        from unittest.mock import patch
        from typer.testing import CliRunner
        from sdd_workflow import app
        from sdd_workflow.workflows.engine import RunState

        monkeypatch.chdir(project_dir)
        with patch.object(
            RunState, "load", side_effect=OSError("permission [denied]")
        ):
            result = CliRunner().invoke(
                app, ["workflow", "resume", "unreadable-run"]
            )

        assert result.exit_code != 0
        assert result.exception is None or isinstance(result.exception, SystemExit)
        assert "Resume failed" in result.output
        assert "permission [denied]" in result.output

    def test_resume_legacy_migration_checkpoint_error_is_reported_cleanly(
        self, project_dir, monkeypatch
    ):
        from typer.testing import CliRunner
        from sdd_workflow import app
        from sdd_workflow.workflows._execution import CheckpointError
        from sdd_workflow.workflows.engine import RunState

        monkeypatch.chdir(project_dir)
        runner = CliRunner()
        run_id = self._install_and_run_gated(runner, app, project_dir)
        state_path = project_dir / ".sdd" / "workflows" / "runs" / run_id / "state.json"
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data.pop("installed_workflow_id", None)
        data.pop("installed_registry_root", None)
        state_path.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(RunState, "save", lambda _: (_ for _ in ()).throw(CheckpointError("disk full")))

        result = runner.invoke(app, ["workflow", "resume", run_id])

        assert result.exit_code != 0
        assert result.exception is None or isinstance(result.exception, SystemExit)
        assert "Resume failed" in result.output
        assert "disk full" in result.output

    @pytest.mark.parametrize("malformation", ["non-object", "missing-run-id"])
    def test_resume_preload_rejects_malformed_state_cleanly(
        self, project_dir, monkeypatch, malformation
    ):
        from typer.testing import CliRunner
        from sdd_workflow import app

        monkeypatch.chdir(project_dir)
        runner = CliRunner()
        run_id = self._install_and_run_gated(runner, app, project_dir)
        state_path = (
            project_dir / ".sdd" / "workflows" / "runs" / run_id / "state.json"
        )

        if malformation == "non-object":
            state_path.write_text("[]", encoding="utf-8")
        else:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            data.pop("run_id")
            state_path.write_text(json.dumps(data), encoding="utf-8")

        result = runner.invoke(app, ["workflow", "resume", run_id])

        assert result.exit_code != 0
        assert result.exception is None or isinstance(result.exception, SystemExit)
        assert "Invalid run state" in result.output

    def test_resume_rejects_out_of_range_current_step_index(
        self, project_dir, monkeypatch
    ):
        """An out-of-range positive index must fail cleanly, not silently
        complete the run with no steps executed.

        ``resume()`` slices ``definition.steps[state.current_step_index:]``;
        for any index >= len(steps) that slice is an empty list, so the run
        would otherwise finish with status "completed" having executed
        nothing.
        """
        from typer.testing import CliRunner
        from sdd_workflow import app

        monkeypatch.chdir(project_dir)
        runner = CliRunner()
        run_id = self._install_and_run_gated(runner, app, project_dir)
        state_path = (
            project_dir / ".sdd" / "workflows" / "runs" / run_id / "state.json"
        )
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["current_step_index"] = 5
        state_path.write_text(json.dumps(data), encoding="utf-8")

        result = runner.invoke(app, ["workflow", "resume", run_id])

        assert result.exit_code != 0
        assert result.exception is None or isinstance(result.exception, SystemExit)
        assert "Invalid run state" in result.output
        assert "out of range" in result.output

        reloaded = json.loads(state_path.read_text(encoding="utf-8"))
        assert reloaded["status"] == "paused"

    @pytest.mark.parametrize(
        "field, bad_value",
        [
            ("installed_workflow_id", 123),
            ("installed_workflow_id", ["gated-wf"]),
            ("installed_workflow_id", {"id": "gated-wf"}),
            ("installed_workflow_id", True),
            ("installed_workflow_id", ""),
            ("installed_workflow_id", "gated-wf\n"),
            ("installed_registry_root", 123),
            ("installed_registry_root", ["."]),
            ("installed_registry_root", {"root": "."}),
            ("installed_registry_root", False),
            ("installed_registry_root", ""),
            ("installed_registry_root", "relative-owner"),
        ],
    )
    def test_resume_rejects_malformed_run_state_origin_fields(
        self, project_dir, monkeypatch, field, bad_value
    ):
        """RunState.load() rejects malformed or unsafe origin metadata
        before registry/path lookups and reports a clean CLI error."""
        from typer.testing import CliRunner
        from sdd_workflow import app

        monkeypatch.chdir(project_dir)
        runner = CliRunner()
        run_id = self._install_and_run_gated(runner, app, project_dir)

        state_path = (
            project_dir / ".sdd" / "workflows" / "runs" / run_id / "state.json"
        )
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data[field] = bad_value
        state_path.write_text(json.dumps(data), encoding="utf-8")

        result = runner.invoke(app, ["workflow", "resume", run_id])
        assert result.exit_code != 0
        assert result.exception is None or isinstance(result.exception, SystemExit)
        assert "Error" in result.output

    @pytest.mark.parametrize("command", ["resume", "status"])
    def test_state_load_errors_escape_rich_markup(
        self, project_dir, monkeypatch, command
    ):
        from typer.testing import CliRunner
        from sdd_workflow import app

        monkeypatch.chdir(project_dir)
        runner = CliRunner()
        run_id = self._install_and_run_gated(runner, app, project_dir)

        state_path = (
            project_dir / ".sdd" / "workflows" / "runs" / run_id / "state.json"
        )
        data = json.loads(state_path.read_text(encoding="utf-8"))
        malicious_status = "[bold red]forged[/bold red]"
        data["status"] = malicious_status
        state_path.write_text(json.dumps(data), encoding="utf-8")

        result = runner.invoke(app, ["workflow", command, run_id])

        assert result.exit_code != 0
        assert malicious_status in result.output

    @pytest.mark.parametrize(
        "installed_workflow_id, installed_registry_root",
        [
            (None, None),
            ("gated-wf", None),
        ],
    )
    def test_resume_accepts_valid_run_state_origin_fields(
        self, project_dir, monkeypatch, installed_workflow_id, installed_registry_root
    ):
        """Valid installed-origin values continue to load and resume."""
        from typer.testing import CliRunner
        from sdd_workflow import app

        monkeypatch.chdir(project_dir)
        runner = CliRunner()
        run_id = self._install_and_run_gated(runner, app, project_dir)

        state_path = (
            project_dir / ".sdd" / "workflows" / "runs" / run_id / "state.json"
        )
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["installed_workflow_id"] = installed_workflow_id
        data["installed_registry_root"] = installed_registry_root
        state_path.write_text(json.dumps(data), encoding="utf-8")

        result = runner.invoke(app, ["workflow", "resume", run_id, "--json"])
        assert result.exit_code == 0, result.output


class TestStrictChoiceAndEnginePersistence:
    """Issue #97: strict_choice, removed sshsig/provenance rejection, and Engine-native DEC persistence."""

    _STRICT_WF = """
schema_version: "1.0"
workflow:
  id: "strict-gate-wf"
  name: "Strict Gate WF"
  version: "1.0.0"
steps:
  - id: confirm-requirements
    type: gate
    record_decisions: true
    strict_choice: true
    persist:
      - kind: record_decision
        decision_kind: REQUIREMENT_CONFIRMATION
        when_choices: [confirm-requirements]
        object_kind: requirement_summary
        object_id: "demo-req"
        version: "v1"
        included: ["FR-001"]
        excluded: ["FR-999"]
    binding:
      stage: requirement_confirmation
      version_basis: v1
      scope_included: ["FR-001"]
      scope_excluded: ["FR-999"]
    message: "Confirm requirements summary"
    options: [confirm-requirements, revise-requirements, pause]
    on_reject: skip
  - id: review-prototype
    type: gate
    record_decisions: true
    strict_choice: true
    binding:
      stage: prototype_review
      version_basis: v1
      scope_included: ["FR-001"]
      scope_excluded: ["FR-999"]
    message: "Confirm prototype"
    options: [confirm-prototype, revise-prototype, pause]
    on_reject: skip
"""

    def _invoke(self, project_dir, args):
        from unittest.mock import patch
        from typer.testing import CliRunner
        from sdd_workflow import app

        runner = CliRunner()
        with patch.object(Path, "cwd", return_value=project_dir):
            return runner.invoke(app, args, catch_exceptions=False)

    def test_strict_choice_engine_persistence_idempotency_and_removed_flags(self, project_dir):
        from sdd_workflow.workflows.engine import WorkflowDefinition, WorkflowEngine, validate_workflow
        from sdd_workflow.workflows.step.gate import GateResponse

        # 1. Removed require_provenance field is rejected at validation time
        bad_wf = WorkflowDefinition.from_string(
            'schema_version: "1.0"\n'
            'workflow: {id: bad-prov, name: Bad Prov, version: "1.0.0"}\n'
            'steps:\n  - id: g\n    type: gate\n    message: hi\n    require_provenance: true\n'
        )
        assert any("require_provenance" in err for err in validate_workflow(bad_wf))

        wf = project_dir / "strict.yml"
        wf.write_text(self._STRICT_WF, encoding="utf-8")
        started = json.loads(self._invoke(project_dir, ["workflow", "run", str(wf), "--json"]).stdout)
        rid = started["run_id"]
        gate = started["gate"]
        gid = gate["gate_id"]
        assert gate["strict_choice"] is True
        assert gate["prompt_digest"].startswith("sha256:")
        assert gate["binding_digest"].startswith("sha256:")
        assert gate["binding"]["stage"] == "requirement_confirmation"

        state_path = project_dir / ".sdd" / "workflows" / "runs" / rid / "state.json"
        checkpoint = state_path.read_bytes()

        # 2. Removed --gate-source option is rejected by CLI
        bad_flag = self._invoke(
            project_dir,
            ["workflow", "resume", rid, "--gate-response", f"{gid}=confirm-requirements", "--gate-source", "x.json"],
        )
        assert bad_flag.exit_code == 2
        assert state_path.read_bytes() == checkpoint

        # 3. Natural language, silence, case mismatch, numeric index, multi-value, wrong gate_id rejected
        for bad_response in (
            f"{gid}=没问题",
            f"{gid}=同意",
            f"{gid}=",
            f"{gid}=   ",
            f"{gid}=CONFIRM-REQUIREMENTS",
            f"{gid}=1",
            f"{gid}=confirm-requirements,revise-requirements",
            f"{gid}=confirm-prototype",
            "wrong-gate-id=confirm-requirements",
        ):
            res = self._invoke(
                project_dir,
                ["workflow", "resume", rid, "--gate-response", bad_response, "--json"],
            )
            assert res.exit_code == 1, bad_response
            assert not res.stdout and "Error:" in res.stderr
            assert state_path.read_bytes() == checkpoint

        # 4. Pre-filling two gates in one resume call is rejected
        prefill = self._invoke(
            project_dir,
            [
                "workflow", "resume", rid,
                "--gate-response", f"{gid}=confirm-requirements",
                "--gate-response", "gate-2=confirm-prototype",
                "--json",
            ],
        )
        assert prefill.exit_code == 1
        assert state_path.read_bytes() == checkpoint

        # 5. Valid choice settles Gate 1 and Engine atomically persists DEC-###.json
        step1 = self._invoke(
            project_dir,
            ["workflow", "resume", rid, "--gate-response", f"{gid}=confirm-requirements", "--json"],
        )
        assert step1.exit_code == 0, step1.stderr
        step1_payload = json.loads(step1.stdout)
        assert step1_payload["status"] == "paused"
        gate2 = step1_payload["gate"]
        assert gate2["step_id"] == "review-prototype"
        assert gate2["gate_id"] != gid

        saved_state = json.loads(state_path.read_text(encoding="utf-8"))
        persisted = saved_state["step_results"]["confirm-requirements"]["output"]["persisted"]
        dec_path = project_dir / persisted["decision_path"]
        assert dec_path.is_file()
        dec_doc = json.loads(dec_path.read_text(encoding="utf-8"))
        assert dec_doc["decision_kind"] == "REQUIREMENT_CONFIRMATION"
        assert dec_doc["verdict"] == "APPROVE"
        assert dec_doc["source"]["gate_id"] == gid
        assert dec_doc["source"]["run_id"] == rid
        assert "verification_method" not in dec_doc["source"]
        assert "signer" not in dec_doc["source"]
        assert "attestation_sha256" not in dec_doc["source"]

        # 6. Crash-retry idempotency: re-persisting the same (run_id, gate_id) reuses existing DEC file
        from sdd_workflow.core.data_contracts import record_human_decision

        again = record_human_decision(
            project_dir,
            run_id=rid,
            gate_step_or_id=gid,
            decision_kind="REQUIREMENT_CONFIRMATION",
            object_kind="requirement_summary",
            object_id="demo-req",
            version="v1",
            digest_paths=[],
            included=["FR-001"],
            excluded=["FR-999"],
        )
        assert again["valid"] is True, again
        assert again["path"] == persisted["decision_path"]
        assert len(list((project_dir / "decisions").glob("DEC-*.json"))) == 1

        # 7. Gate 2 completes run
        step2 = self._invoke(
            project_dir,
            ["workflow", "resume", rid, "--gate-response", f"{gate2['gate_id']}=confirm-prototype", "--json"],
        )
        assert step2.exit_code == 0, step2.stderr
        assert json.loads(step2.stdout)["status"] == "completed"

        # 8. Engine direct GateResponse still rejects invalid choice
        eng = WorkflowEngine(project_dir, allow_gate_prompt=False)
        st = eng.execute(WorkflowDefinition.from_string(self._STRICT_WF))
        with pytest.raises(ValueError):
            eng.resume(st.run_id, gate_response=GateResponse(st.step_results["confirm-requirements"]["output"]["gate_id"], "invalid"))

    def test_strict_choice_terminal_tty_prompt_rejects_numeric_empty_and_natural_language(self, monkeypatch):
        from sdd_workflow.workflows.step.gate import GateStep

        step = GateStep()
        answers = iter(["", "1", "APPROVE", "没问题", "approve"])
        monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

        choice = step._prompt(
            "Confirm strictly",
            ["approve", "reject"],
            allow_text=False,
            strict_choice=True,
        )
        assert choice == "approve"
