"""Acceptance and regression tests for Issue #132: decision-table SDD workflow."""

from __future__ import annotations

from copy import deepcopy
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from sdd_workflow.core.install import core_install
from sdd_workflow.core.render import render_workflow_entry, split_frontmatter
from sdd_workflow.workflows._flow import validate_flow
from sdd_workflow.workflows.base import RunStatus
from sdd_workflow.workflows.command_next import next_action
from sdd_workflow.workflows.engine import (
    RunState,
    WorkflowDefinition,
    WorkflowEngine,
    validate_workflow,
)
from sdd_workflow.workflows.handoff import HandoffError, build_outcome
from sdd_workflow.workflows.step.gate import GateResponse
from tests.governance import ratify
from tests.workflows._exit_fixtures import reference_delivery, reference_plan
from tests.workflows.test_unified_sdd_workflow import (
    SDD_WORKFLOW_PATH,
    _legacy_build_qa_coverage_report,
    _legacy_materialize_stage_artifact,
    _stage_refactor_closeout,
    _write_task_evidence,
    _write_tasks_file,
    specialist_report,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
LEGACY_V5_PATH = REPO_ROOT / "tests" / "fixtures" / "workflows" / "sdd-5.0.0.yml"


# ---------------------------------------------------------------------------
# 1. Configuration & Static Table Validation (table > row > field diagnostics)
# ---------------------------------------------------------------------------


def test_bundled_yaml_contains_only_structured_decision_tables() -> None:
    from linter.rules.sdd.workflow import _contains_legacy_templates

    raw_text = SDD_WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "{{" not in raw_text
    assert "| default(" not in raw_text
    assert "| to_json" not in raw_text
    assert "| from_json" not in raw_text

    doc = yaml.safe_load(raw_text)
    assert _contains_legacy_templates(doc, "workflow") == []
    assert doc["workflow"]["id"] == "sdd"
    assert doc["workflow"]["version"] == "6.0.0"
    assert doc["workflow"]["entry_skill"] == "sdd-workflow"
    assert len(doc["steps"]) == 1
    flow = doc["steps"][0]
    assert flow["type"] == "flow"
    assert set(flow) >= {"id", "type", "start", "scenarios", "artifacts", "loops", "states"}
    # Zero gates inside Stages 05-07 autonomous engineering loop
    sdd_cycle = set(flow["loops"]["sdd-cycle"]["states"])
    for state_id, state in flow["states"].items():
        assert state.get("type") not in {"if", "switch", "while", "do-while", "shell", "prompt"}
        if state_id in sdd_cycle or state.get("stage") in {"05", "06", "07"}:
            assert state.get("type") != "gate", f"Stage 05-07 state {state_id} cannot be a gate"

    definition = WorkflowDefinition.from_yaml(SDD_WORKFLOW_PATH)
    assert validate_workflow(definition) == []


def test_static_validation_pinpoints_table_row_and_field_on_invalid_samples() -> None:
    base = yaml.safe_load(SDD_WORKFLOW_PATH.read_text(encoding="utf-8"))

    def errors_for(mutate) -> list[str]:
        doc = deepcopy(base)
        mutate(doc, doc["steps"][0])
        return validate_workflow(WorkflowDefinition(doc))

    # 1. Duplicate scenario ID and conflicting scenario match outcome
    errs = errors_for(
        lambda _d, f: f["scenarios"]["rows"].append(
            {"id": "SPECIFY", "match": ["BUG", "NOT_AN_OUTCOME"], "entry": "ghost-entry"}
        )
    )
    assert any("scenarios > SPECIFY: duplicate scenario id" in e for e in errs), errs
    assert any("scenarios > SPECIFY > match: 'BUG' conflicts with scenario 'BUG'" in e for e in errs), errs
    assert any("scenarios > SPECIFY > match: 'NOT_AN_OUTCOME' is not an outcome of 'classify-goal'" in e for e in errs), errs
    assert any("scenarios > SPECIFY > entry: unknown state 'ghost-entry'" in e for e in errs), errs

    # 2. Unknown references: undeclared input, unknown artifact/field, unknown state, non-settling state
    def add_bad_refs(_d, f):
        f["states"]["tasks"]["params"]["goal"] = "$inputs.missing_input"
        f["states"]["tasks"]["params"]["bad_art"] = "$no_such_artifact.path"
        f["states"]["tasks"]["params"]["bad_field"] = "$contract.no_such_field"
        f["states"]["tasks"]["params"]["bad_step"] = "$steps.no_such_state.result"
        f["states"]["tasks"]["params"]["decide_step"] = "$steps.qa-ready.result"
        f["states"]["tasks"]["params"]["bad_scen"] = "$scenario.no_such_col"

    errs = errors_for(add_bad_refs)
    assert any("states > tasks > params > goal: undeclared workflow input 'missing_input'" in e for e in errs), errs
    assert any("states > tasks > params > bad_art: unknown reference $no_such_artifact.path" in e for e in errs), errs
    assert any("states > tasks > params > bad_field: artifact 'contract' has no field 'no_such_field'" in e for e in errs), errs
    assert any("states > tasks > params > bad_step: unknown state 'no_such_state'" in e for e in errs), errs
    assert any("states > tasks > params > decide_step: state 'qa-ready' in $steps.qa-ready.result does not settle" in e for e in errs), errs
    assert any("states > tasks > params > bad_scen: unknown scenario column 'no_such_col'" in e for e in errs), errs

    # 3. Duplicate / conflicting route rules and missing unconditional fallback
    def add_conflicting_rules(_d, f):
        f["states"]["qa-ready"]["rules"] = [
            {"when": {"eq": ["$inputs.delivery_intent", "design"]}, "to": "plan-continue"},
            {"when": {"eq": ["$inputs.delivery_intent", "design"]}, "to": "recheck-governance-pre-qa"},
            {"when": {"eq": ["$inputs.delivery_intent", "build"]}, "to": "plan-continue"},
        ]

    errs = errors_for(add_conflicting_rules)
    assert any("states > qa-ready > rules[1]: conflicting route rule" in e for e in errs), errs
    assert any("states > qa-ready > rules: the last rule must be unconditional" in e for e in errs), errs

    # 4. Outcomes / gate options with no transition and undeclared outcome keys
    def break_transitions(_d, f):
        del f["states"]["cleanup-plan"]["transitions"]["BLOCKED"]
        f["states"]["cleanup-plan"]["transitions"]["MADE_UP_OUTCOME"] = "cleanup-continue"
        f["states"]["review-initial-governance"].pop("next", None)
        del f["states"]["review-initial-governance"]["transitions"]["defer"]

    errs = errors_for(break_transitions)
    assert any("states > cleanup-plan > transitions: outcome 'BLOCKED' has no transition" in e for e in errs), errs
    assert any("states > cleanup-plan > transitions > MADE_UP_OUTCOME: not a declared outcome" in e for e in errs), errs
    assert any("states > review-initial-governance > transitions: option 'defer' has no transition" in e for e in errs), errs

    # 5. Illegal command/mode, mode mismatch in params, missing params, and loop entry bypass
    def break_command_and_loop(_d, f):
        f["states"]["audit-readonly"]["mode"] = "NO_SUCH_MODE"
        f["states"]["cleanup-apply"]["params"]["mode"] = "EXECUTE"
        f["states"]["tasks"].pop("params")
        f["states"]["classify-goal"]["transitions"]["CLEANUP"] = "cleanup-apply"

    errs = errors_for(break_command_and_loop)
    assert any("states > audit-readonly:" in e and "NO_SUCH_MODE" in e for e in errs), errs
    assert any("states > cleanup-apply > params > mode: 'EXECUTE' does not match state mode 'CLEANUP_APPLY'" in e for e in errs), errs
    assert any("states > tasks > params: expected a mapping" in e for e in errs), errs
    assert any("loops > cleanup: state 'classify-goal' enters member 'cleanup-apply' instead of entry 'cleanup-plan'" in e for e in errs), errs

    # 6. Unquoted YAML 1.1 boolean True ('on:') and conflicting artifact scope keys
    raw_unquoted_on = validate_flow(
        {
            "id": "bad",
            "type": "flow",
            "start": "s1",
            "artifacts": {
                "a": {
                    "within": "l1",
                    "after": "s1",
                    "producers": [{"state": "s1", "fields": {"x": "choice"}}],
                }
            },
            "loops": {"l1": {"entry": "s1", "states": ["s1"]}},
            "states": {
                "s1": {
                    "type": "gate",
                    "message": "ok?",
                    "options": ["approve", "reject"],
                    True: {"approve": "end"},
                }
            },
        }
    )
    assert any("conflicting scope keys" in e for e in raw_unquoted_on), raw_unquoted_on
    assert any("boolean True; use 'transitions'" in e for e in raw_unquoted_on), raw_unquoted_on


def test_editing_single_yaml_transition_changes_execution_path_without_code_changes(tmp_path: Path) -> None:
    """Changing one valid transition in YAML reroutes execution with zero Skill or Python edits."""
    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    ev = tmp_path / "ev.txt"
    ev.write_text("ok\n", encoding="utf-8")

    doc = yaml.safe_load(SDD_WORKFLOW_PATH.read_text(encoding="utf-8"))
    # Redirect UNRESOLVED scenario's entry from snapshot-scope-context to audit-readonly in the table
    for row in doc["steps"][0]["scenarios"]["rows"]:
        if row["id"] == "UNRESOLVED":
            row["entry"] = "audit-readonly"
    edited = WorkflowDefinition(doc)
    assert validate_workflow(edited) == []

    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(edited, {"goal": "Custom table route probe"})
    req1 = next_action(state)["request"]
    assert req1["step_id"] == "classify-goal"

    resumed = engine.resume(
        state.run_id,
        outcome=build_outcome(
            req1["request_id"],
            "completed",
            evidence=["ev.txt"],
            result={"outcome": "DEFERRED"},
            invoked_role="sdd-analyst",
            invoked_mode="CLASSIFY",
        ),
    )
    req2 = next_action(resumed)["request"]
    assert req2["step_id"] == "audit-readonly"
    assert req2["operation"] == "sdd.converge" and req2["mode"] == "AUDIT"


# ---------------------------------------------------------------------------
# 2. Direct v5.0.0 vs v6.0.0 Side-by-Side Parity (incl. zero-task exit check)
# ---------------------------------------------------------------------------


def _drive_definition(root: Path, definition: WorkflowDefinition, goal: str, script: list[tuple]) -> dict:
    """Execute *script* against *definition* and capture requests, gates, and exit state."""
    engine = WorkflowEngine(root, allow_gate_prompt=False)
    assert validate_workflow(definition) == []
    state = engine.execute(definition, {"goal": goal, "delivery_intent": "ask"})
    run_id = state.run_id
    transcript: list[dict] = []

    import re as _re

    req_aliases: dict[str, str] = {}
    root_variants = [str(root.resolve()), str(root.resolve()).replace("\\", "/"), str(root)]
    sha_re = _re.compile(r"sha256:[0-9a-f]{64}")
    uuid_re = _re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
    hex32_re = _re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
    git_re = _re.compile(r"(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])")
    ts_re = _re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")

    def norm(value):
        if isinstance(value, str):
            for rv in sorted(root_variants, key=len, reverse=True):
                value = value.replace(rv, "<ROOT>")
            value = value.replace(run_id, "<RUN>")
            for raw_id, alias in req_aliases.items():
                value = value.replace(raw_id, alias)
            value = uuid_re.sub("<UUID>", value)
            value = sha_re.sub("<SHA>", value)
            value = hex32_re.sub("<HEX>", value)
            value = git_re.sub("<GIT>", value)
            return ts_re.sub("<TS>", value)
        if isinstance(value, dict):
            return {k: norm(v) for k, v in value.items()}
        if isinstance(value, list):
            return [norm(v) for v in value]
        return value

    for idx, action_spec in enumerate(script):
        act = next_action(RunState.load(run_id, root))
        kind = action_spec[0]
        if kind == "call":
            _, expected_step, payload = action_spec
            assert act["type"] == "request", (idx, expected_step, act)
            req = act["request"]
            req_aliases.setdefault(req["request_id"], f"<req-{len(req_aliases)}>")
            step_base = req["step_id"].split(":")[-2] if req["step_id"].split(":")[-1].isdigit() else req["step_id"].split(":")[-1]
            assert step_base == expected_step
            if callable(payload):
                result_obj, ev_list = payload(root, run_id, req)
            else:
                result_obj, ev_list = deepcopy(payload), None
            result_obj = _legacy_materialize_stage_artifact(root, run_id, step_base, result_obj)
            if (
                step_base in {"qa-spec-review", "qa-research-review", "qa-refactor-review", "qa-bug-review"}
                and result_obj.get("outcome") in {"PASS", "ISSUES_FOUND"}
                and "qa_coverage_report" not in result_obj
            ):
                result_obj = dict(result_obj, qa_coverage_report=_legacy_build_qa_coverage_report(root, run_id, step_base))
            if ev_list is None:
                ev_name = f".ev-{idx}.txt"
                (root / ev_name).write_text("ok\n", encoding="utf-8")
                ev_list = [ev_name]
            parsed_args = norm(json.loads(req["args"]))
            transcript.append(
                {
                    "kind": "request",
                    "step": step_base,
                    "operation": req["operation"],
                    "mode": req["mode"],
                    "role": req["role"],
                    "args": parsed_args,
                    "has_auth": bool(req.get("authorization")),
                    "scope": norm(req.get("scope")),
                    "assignment": norm(req.get("assignment")),
                }
            )
            engine.resume(
                run_id,
                outcome=build_outcome(
                    req["request_id"],
                    "completed",
                    evidence=ev_list,
                    result=result_obj,
                    invoked_role=req["role"],
                    invoked_mode=req["mode"],
                ),
            )
        elif kind == "gate":
            _, expected_gate, choice = action_spec
            assert act["type"] == "gate", (idx, expected_gate, act)
            gate = act["gate"]
            step_base = gate["step_id"].split(":")[-2] if gate["step_id"].split(":")[-1].isdigit() else gate["step_id"].split(":")[-1]
            assert step_base == expected_gate
            transcript.append(
                {
                    "kind": "gate",
                    "step": step_base,
                    "options": gate["options"],
                    "strict_choice": gate.get("strict_choice", False),
                    "choice": choice,
                }
            )
            engine.resume(run_id, gate_response=GateResponse(gate["gate_id"], choice))

    final = RunState.load(run_id, root)
    decisions = [
        (d["decision_kind"], d["verdict"], d["scope"]["included"], d["scope"]["excluded"])
        for p in sorted((root / "decisions").glob("DEC-*.json"))
        for d in [json.loads(p.read_text(encoding="utf-8"))]
    ]
    exits = sorted(p.relative_to(root).as_posix() for p in (root / "evidence").rglob("*-exit.json")) if (root / "evidence").exists() else []
    return {
        "status": final.status.value,
        "next_type": next_action(final)["type"],
        "transcript": transcript,
        "decisions": decisions,
        "exits": exits,
    }


def test_side_by_side_v5_and_v6_parity_including_zero_task_already_satisfied_exit(tmp_path: Path) -> None:
    """v5.0.0 and v6.0.0 produce identical requests, gates, decisions, and exit state on zero-task ALREADY_SATISFIED."""
    v5_def = WorkflowDefinition.from_yaml(LEGACY_V5_PATH)
    v6_def = WorkflowDefinition.from_yaml(SDD_WORKFLOW_PATH)

    results = []
    for label, wf_def in (("v5", v5_def), ("v6", v6_def)):
        proj = tmp_path / label
        proj.mkdir()
        core_install(proj, source="test-pin")
        ratify(proj)
        fx = reference_delivery(proj)
        tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
        (proj / tasks_rel).parent.mkdir(parents=True, exist_ok=True)
        (proj / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")

        script = [
            ("call", "classify-goal", {
                "outcome": "DELIVER",
                "context_kind": "feature",
                "contract_path": fx["contract_path"],
                "contract_id": "wrong-char-retry",
                "contract_revision": "v1",
                "scope_included": fx["auth"]["scope"]["included"],
                "scope_excluded": [],
            }),
            ("gate", "authorize-delivery", "authorize-delivery"),
            ("call", "tasks", {"outcome": "ALREADY_SATISFIED", "tasks_path": tasks_rel, "work_kind": "DELIVER"}),
            ("call", "qa-task-review", {"outcome": "PASS"}),
            ("call", "converge", lambda _r, _id, _req: (fx["converge"], [fx["state_path"]])),
        ]
        results.append(_drive_definition(proj, wf_def, "Verify zero-task satisfied delivery", script))

    assert results[0] == results[1]
    assert results[1]["status"] == "completed"
    # Zero-task path skipped implement, ran converge, and persisted verified deliver-exit.json
    called_steps = [entry["step"] for entry in results[1]["transcript"]]
    assert "implement" not in called_steps
    assert "converge" in called_steps
    assert results[1]["exits"] == ["evidence/state/deliver-exit.json"]


def test_side_by_side_v5_and_v6_bug_retriage_invalidates_prior_scope_and_reconfirms(tmp_path: Path) -> None:
    """Retriage re-runs bug diagnosis + QA and requires fresh confirmation before Tasks receives parameters."""
    v5_def = WorkflowDefinition.from_yaml(LEGACY_V5_PATH)
    v6_def = WorkflowDefinition.from_yaml(SDD_WORKFLOW_PATH)

    results = []
    for label, wf_def in (("v5", v5_def), ("v6", v6_def)):
        proj = tmp_path / label
        proj.mkdir()
        core_install(proj, source="test-pin")
        ratify(proj)
        tasks_rel = _write_tasks_file(
            proj,
            "bugs/BUG-009/tasks.json",
            ["- [ ] T001 [BUGFIX] Fix F-002 | Refs: F-002 | Depends: none | Done when: regression passes"],
        )
        ev_rel = _write_task_evidence(
            proj,
            "bugs/BUG-009/EVD-901.json",
            evidence_id="EVD-901",
            evidence_kind="REGRESSION_CHECK",
            target_refs=["F-002", "T001"],
            product_version="1.0.2",
            object_kind="finding",
            object_id="F-002",
            before_after={
                "before_status": "FAILED",
                "after_status": "PASSED",
                "before_product_version": "1.0.1",
                "after_product_version": "1.0.2",
                "finding_refs": ["F-002"],
                "comparable_conditions": True,
            },
        )

        def finish_impl(root: Path, _run_id: str, _req: dict):
            _write_tasks_file(
                root,
                tasks_rel,
                ["- [X] T001 [BUGFIX] Fix F-002 | Refs: F-002 | Depends: none | Done when: regression passes"],
            )
            return (
                {
                    "outcome": "COMPLETE",
                    "completed_tasks": ["T001"],
                    "product_version": "1.0.2",
                    "test_reports": [specialist_report(root, "F-002", "UNIT", version="1.0.2")],
                    "evidence_records": [ev_rel],
                },
                [ev_rel],
            )

        script = [
            ("call", "classify-goal", {"outcome": "BUG", "context_kind": "bug"}),
            ("call", "bug-triage", {"outcome": "FIX_REQUIRED", "bug_id": "BUG-009", "findings": ["F-001"]}),
            ("call", "qa-bug-review", {"outcome": "PASS"}),
            ("gate", "review-bug-triage", "retriage Narrow to F-002"),
            ("call", "bug-revise", {"outcome": "FIX_REQUIRED", "bug_id": "BUG-009", "findings": ["F-002"]}),
            ("call", "qa-bug-review", {"outcome": "PASS"}),
            ("gate", "review-bug-triage", "approve-partial"),
            ("call", "tasks", {"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"}),
            ("call", "qa-task-review", {"outcome": "PASS"}),
            ("call", "implement", finish_impl),
            ("call", "converge", {"outcome": "CONVERGED", "product_version": "1.0.2", "evidence_records": [ev_rel], "test_reports": [specialist_report(proj, "F-002", "UNIT", version="1.0.2")]}),
        ]
        results.append(_drive_definition(proj, wf_def, "Fix crash after retriage", script))

    assert results[0] == results[1]
    assert results[1]["status"] == "completed"
    assert ("FIX_AUTHORIZATION", "PARTIAL_APPROVE", ["F-002"], []) in results[1]["decisions"]
    assert results[1]["exits"] == ["evidence/state/bug-exit.json"]


# ---------------------------------------------------------------------------
# 3. Recovery, Saved Definition Isolation, Legacy Compatibility & CLI Skill Flow
# ---------------------------------------------------------------------------


def test_saved_definition_isolation_v5_resumability_and_readonly_legacy(tmp_path: Path) -> None:
    """In-flight runs follow their persisted definition after YAML edits; v5.0.0 runs resume; pre-v4 stays read-only."""
    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    ev = tmp_path / "ev.txt"
    ev.write_text("ok\n", encoding="utf-8")

    # (A) Start v6.0.0 run, then mutate installed .sdd/workflows/sdd/workflow.yml mid-run -> run uses saved snapshot
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(engine.load_workflow("sdd"), {"goal": "Audit read-only"})
    run_id = state.run_id
    req1 = next_action(state)["request"]
    budget_at_pause = dict(state.budget)

    installed_yaml = tmp_path / ".sdd" / "workflows" / "sdd" / "workflow.yml"
    mutated_doc = yaml.safe_load(installed_yaml.read_text(encoding="utf-8"))
    for row in mutated_doc["steps"][0]["scenarios"]["rows"]:
        if row["id"] == "AUDIT":
            row["entry"] = "cleanup-plan"
    installed_yaml.write_text(yaml.safe_dump(mutated_doc, sort_keys=False), encoding="utf-8")

    # Plain resume while paused on command does not duplicate request or reset budget
    still_paused = engine.resume(run_id)
    assert still_paused.status is RunStatus.PAUSED
    assert next_action(still_paused)["request"]["request_id"] == req1["request_id"]
    assert still_paused.budget == budget_at_pause

    # Settling classify-goal follows saved snapshot (audit-readonly), NOT mutated installed YAML (cleanup-plan)
    after_classify = engine.resume(
        run_id,
        outcome=build_outcome(
            req1["request_id"],
            "completed",
            evidence=["ev.txt"],
            result={"outcome": "AUDIT"},
            invoked_role="sdd-analyst",
            invoked_mode="CLASSIFY",
        ),
    )
    req2 = next_action(after_classify)["request"]
    assert req2["step_id"] == "audit-readonly"
    assert req2["operation"] == "sdd.converge" and req2["mode"] == "AUDIT"
    assert after_classify.budget["steps_executed"] > budget_at_pause["steps_executed"]

    # Wrong request_id and missing required evidence are rejected without mutating checkpoint
    before_bytes = (after_classify.runs_dir / "state.json").read_bytes()
    with pytest.raises(HandoffError):
        engine.resume(
            run_id,
            outcome=build_outcome("wrong-request-id", "completed", result={"outcome": "CONVERGED"}, invoked_role="sdd-qa", invoked_mode="AUDIT"),
        )
    assert (after_classify.runs_dir / "state.json").read_bytes() == before_bytes

    done = engine.resume(
        run_id,
        outcome=build_outcome(
            req2["request_id"],
            "completed",
            result={"outcome": "CONVERGED"},
            invoked_role="sdd-qa",
            invoked_mode="AUDIT",
        ),
    )
    assert done.status is RunStatus.COMPLETED

    # (B) Saved v5.0.0 resumable run continues to completion under v6.0.0 Engine
    core_install(tmp_path, source="test-pin")
    v5_state = engine.execute(WorkflowDefinition.from_yaml(LEGACY_V5_PATH), {"goal": "Resume v5 run"})
    v5_req = next_action(v5_state)["request"]
    v5_after = engine.resume(
        v5_state.run_id,
        outcome=build_outcome(
            v5_req["request_id"],
            "completed",
            evidence=["ev.txt"],
            result={"outcome": "AUDIT"},
            invoked_role="sdd-analyst",
            invoked_mode="CLASSIFY",
        ),
    )
    v5_audit = next_action(v5_after)["request"]
    assert v5_audit["step_id"] == "audit-readonly"
    v5_done = engine.resume(
        v5_state.run_id,
        outcome=build_outcome(
            v5_audit["request_id"],
            "completed",
            result={"outcome": "ALREADY_SATISFIED"},
            invoked_role="sdd-qa",
            invoked_mode="AUDIT",
        ),
    )
    assert v5_done.status is RunStatus.COMPLETED

    # (C) Pre-v4 historical run remains read-only and untouched
    legacy_state_file = v5_state.runs_dir / "state.json"
    legacy_data = json.loads(legacy_state_file.read_text(encoding="utf-8"))
    legacy_data["status"] = "paused"
    legacy_data["checkpoint_schema"] = 3
    legacy_state_file.write_text(json.dumps(legacy_data, indent=2), encoding="utf-8")
    snapshot = legacy_state_file.read_bytes()
    legacy_next = next_action(RunState.load(v5_state.run_id, tmp_path))
    assert legacy_next["type"] == "none" and legacy_next["legacy"] is True
    with pytest.raises(ValueError, match="read-only"):
        engine.resume(v5_state.run_id)
    assert legacy_state_file.read_bytes() == snapshot

    # (D) Other local workflows (traditional if/switch steps) continue to validate and run
    custom_dir = tmp_path / ".sdd" / "workflows" / "local-check"
    custom_dir.mkdir(parents=True)
    (custom_dir / "workflow.yml").write_text(
        'schema_version: "1.0"\n'
        'workflow: {id: local-check, name: Local Check, version: "1.0.0"}\n'
        'inputs: {flag: {type: string, default: "yes"}}\n'
        'steps:\n'
        '  - id: branch\n'
        '    type: if\n'
        '    condition: "{{ inputs.flag == \'yes\' }}"\n'
        '    then:\n'
        '      - id: confirm\n'
        '        type: gate\n'
        '        record_decisions: true\n'
        '        message: "Confirm local check?"\n'
        '        options: [approve, reject]\n',
        encoding="utf-8",
    )
    local_def = engine.load_workflow("local-check")
    assert validate_workflow(local_def) == []
    local_run = engine.execute(local_def)
    assert local_run.status is RunStatus.PAUSED
    local_gate = next_action(local_run)["gate"]
    assert engine.resume(local_run.run_id, gate_response=GateResponse(local_gate["gate_id"], "approve")).status is RunStatus.COMPLETED


def test_real_cli_skill_interaction_and_interrupt_recovery(tmp_path: Path) -> None:
    """Exercise the rendered Skill's real CLI commands across scenario lookup, gates, rework, and interrupt recovery."""
    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)

    skill_md = (tmp_path / ".agents" / "skills" / "sdd-workflow" / "SKILL.md").read_text(encoding="utf-8")
    meta, body = split_frontmatter(skill_md)
    assert meta["name"] == "sdd-workflow"
    assert "scenarios.rows" in body
    assert "workflow info sdd" in body
    assert "workflow definition <run_id> --json" in body
    # Rendered entry matches repo template
    rendered = render_workflow_entry(
        "sdd",
        SDD_WORKFLOW_PATH.read_text(encoding="utf-8"),
        (REPO_ROOT / "workflows" / "entry.md").read_text(encoding="utf-8"),
        None,
    )
    assert split_frontmatter(rendered.content)[1] == body

    def cli(*args: str, json_mode: bool = True, expected: int = 0):
        cmd = [sys.executable, "-I", "-X", "utf8", "-c", "from sdd_workflow import main; main()", "workflow", *args]
        if json_mode:
            cmd.append("--json")
        proc = subprocess.run(cmd, cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=30, check=False)
        assert proc.returncode == expected, (args, proc.stdout, proc.stderr)
        return json.loads(proc.stdout) if json_mode else proc.stdout

    # 1. Skill consults `sdd workflow info sdd` — sees shared scenario table
    info_text = cli("info", "sdd", json_mode=False)
    for token in ("Scenarios (10):", "SPECIFY", "sdd.specify / AUTHOR", "BUG", "sdd.bug / TRIAGE", "RESEARCH", "REFACTOR"):
        assert token in info_text, info_text

    # 2. Ambiguous goal -> NEEDS_CLARIFICATION -> CLARIFY -> gate -> CLASSIFY -> REFACTOR
    closeout_rel, closeout_res, ev_paths = _stage_refactor_closeout(tmp_path)
    tasks_rel = _write_tasks_file(
        tmp_path,
        "refactors/REF-001/v1/tasks.json",
        ["- [ ] T001 [REFACTOR] Extract flow table | Refs: REF-001 | Depends: none | Done when: baselines hold"],
    )
    started = cli("run", "sdd", "--input", "goal=Clean up or refactor app.py?", "--input", "delivery_intent=ask")
    run_id = started["run_id"]

    # Recover definition via CLI (as Skill does on resume)
    saved_def = cli("definition", run_id)["definition"]
    assert saved_def["workflow"]["version"] == "6.0.0"
    assert len(saved_def["steps"][0]["scenarios"]["rows"]) == 10

    req = cli("next", run_id)["request"]
    assert req["step_id"] == "classify-goal"
    clarify_req = cli(
        "complete", run_id, "--request", req["request_id"], "--status", "completed",
        "--role", req["role"], "--mode", req["mode"],
        "--result", json.dumps({"outcome": "NEEDS_CLARIFICATION", "summary": "Cleanup vs refactor?"}),
    )["request"]
    assert clarify_req["step_id"] == "clarify-goal-questions" and clarify_req["mode"] == "CLARIFY"

    clarify_gate = cli(
        "complete", run_id, "--request", clarify_req["request_id"], "--status", "completed",
        "--role", clarify_req["role"], "--mode", clarify_req["mode"],
        "--result", json.dumps({"outcome": "NEEDS_CLARIFICATION", "question": "Retire dead files or refactor app.py?"}),
    )["gate"]
    assert clarify_gate["step_id"] == "clarify-goal-gate"

    # Simulate process interruption while paused on human confirmation gate -> `definition` + `next` recover cleanly
    status_before = cli("status", run_id)
    assert status_before["status"] == "paused"
    assert cli("next", run_id)["gate"]["gate_id"] == clarify_gate["gate_id"]

    reclass_req = cli("resume", run_id, "--gate-response", f"{clarify_gate['gate_id']}=Refactor src/app.py")["request"]
    assert reclass_req["step_id"] == "reclassify-goal"

    refactor_req = cli(
        "complete", run_id, "--request", reclass_req["request_id"], "--status", "completed",
        "--role", reclass_req["role"], "--mode", reclass_req["mode"],
        "--result", json.dumps({"outcome": "REFACTOR", "context_kind": "refactor"}),
    )["request"]
    assert refactor_req["step_id"] == "refactor" and refactor_req["operation"] == "sdd.refactor"

    # Materialize refactor work package via helper & complete
    ref_payload = _legacy_materialize_stage_artifact(
        tmp_path, run_id, "refactor", {"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001"}
    )
    ev_stub = tmp_path / "ref-ev.txt"
    ev_stub.write_text("work package written\n", encoding="utf-8")
    qa_ref_req = cli(
        "complete", run_id, "--request", refactor_req["request_id"], "--status", "completed",
        "--role", refactor_req["role"], "--mode", refactor_req["mode"],
        "--evidence", ev_stub.name, "--result", json.dumps(ref_payload),
    )["request"]
    assert qa_ref_req["step_id"] == "qa-refactor-review"

    qa_cov = _legacy_build_qa_coverage_report(tmp_path, run_id, "qa-refactor-review")
    ref_gate = cli(
        "complete", run_id, "--request", qa_ref_req["request_id"], "--status", "completed",
        "--role", qa_ref_req["role"], "--mode", qa_ref_req["mode"],
        "--result", json.dumps({"outcome": "PASS", "qa_coverage_report": qa_cov}),
    )["gate"]
    assert ref_gate["step_id"] == "review-refactor-plan"

    tasks_req = cli("resume", run_id, "--gate-response", f"{ref_gate['gate_id']}=approve")["request"]
    assert tasks_req["step_id"] == "tasks"
    tasks_args = json.loads(tasks_req["args"])
    assert tasks_args["package_path"].endswith(".json")
    assert tasks_args["authorization_path"].startswith("decisions/DEC-")

    # Simulate interruption while waiting on command (`status: running` orphaned without lock)
    state_path = tmp_path / ".sdd" / "workflows" / "runs" / run_id / "state.json"
    orphan_doc = json.loads(state_path.read_text(encoding="utf-8"))
    budget_saved = dict(orphan_doc["budget"])
    orphan_doc["status"] = "running"
    state_path.write_text(json.dumps(orphan_doc, indent=2), encoding="utf-8")
    recovered_next = cli("next", run_id)
    assert recovered_next["orphaned"] is True and recovered_next["request"]["request_id"] == tasks_req["request_id"]
    recovered_resume = cli("resume", run_id)
    assert recovered_resume["status"] == "paused"
    assert json.loads(state_path.read_text(encoding="utf-8"))["budget"] == budget_saved

    # Complete tasks -> QA task review -> implement -> converge -> refactor-exit.json!
    qa_task_req = cli(
        "complete", run_id, "--request", tasks_req["request_id"], "--status", "completed",
        "--role", tasks_req["role"], "--mode", tasks_req["mode"],
        "--evidence", tasks_rel,
        "--result", json.dumps({"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "REFACTOR"}),
    )["request"]
    impl_req = cli(
        "complete", run_id, "--request", qa_task_req["request_id"], "--status", "completed",
        "--role", qa_task_req["role"], "--mode", qa_task_req["mode"],
        "--result", json.dumps({"outcome": "PASS"}),
    )["request"]
    assert impl_req["step_id"] == "implement"

    _write_tasks_file(
        tmp_path,
        tasks_rel,
        ["- [X] T001 [REFACTOR] Extract flow table | Refs: REF-001 | Depends: none | Done when: baselines hold"],
    )
    from tests.workflows._exit_fixtures import bind_refactor_result

    bind_refactor_result(tmp_path, closeout_rel, ev_paths)
    report = specialist_report(tmp_path, "REF-001", "INTEGRATION", source="src/app.py")
    conv_req = cli(
        "complete", run_id, "--request", impl_req["request_id"], "--status", "completed",
        "--role", impl_req["role"], "--mode", impl_req["mode"],
        "--evidence", ev_paths[0],
        "--result", json.dumps({
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "test_reports": [report],
            "evidence_records": ev_paths,
        }),
    )["request"]
    assert conv_req["step_id"] == "converge"

    finished = cli(
        "complete", run_id, "--request", conv_req["request_id"], "--status", "completed",
        "--role", conv_req["role"], "--mode", conv_req["mode"],
        "--evidence", closeout_rel,
        "--result", json.dumps(closeout_res),
    )
    assert finished["status"] == "completed"
    assert cli("next", run_id)["type"] == "done"
    assert (tmp_path / "evidence" / "state" / "refactor-exit.json").is_file()


@pytest.mark.parametrize(
    "scenario_kind",
    ["SPECIFY", "RESEARCH", "REFACTOR", "ARCHITECTURE", "CLEANUP", "AUDIT", "ACCEPT"],
)
def test_side_by_side_v5_and_v6_across_all_scenarios_and_independent_branches(
    tmp_path: Path, scenario_kind: str
) -> None:
    """Compare v5.0.0 and v6.0.0 with identical mock responses across every scenario and branch."""
    from tests.governance import proposal
    from tests.workflows._exit_fixtures import bind_refactor_result

    v5_def = WorkflowDefinition.from_yaml(LEGACY_V5_PATH)
    v6_def = WorkflowDefinition.from_yaml(SDD_WORKFLOW_PATH)
    results = []

    for label, wf_def in (("v5", v5_def), ("v6", v6_def)):
        proj = tmp_path / f"{scenario_kind.lower()}_{label}"
        proj.mkdir()
        core_install(proj, source="test-pin")
        ratify(proj)

        if scenario_kind == "SPECIFY":
            script = [
                ("call", "classify-goal", {"outcome": "SPECIFY", "context_kind": "feature", "scope_included": ["Deliver feature"], "scope_excluded": []}),
                ("call", "govern-propose", {"outcome": "NO_ARCHITECTURAL_CHANGE"}),
                ("call", "specify", {
                    "outcome": "DRAFT_READY",
                    "prototype_applicability": "REQUIRED",
                    "prototype_path": "specs/001-fixture/v1/prototype.html",
                    "contract_revision": "v1",
                    "contract_id": "fixture",
                    "scope_included": ["Deliver feature"],
                    "scope_excluded": [],
                }),
                ("call", "qa-spec-review", {"outcome": "PASS"}),
                ("gate", "review-prototype", "confirm-prototype"),
            ]
        elif scenario_kind == "RESEARCH":
            exp_dir = "tests/explore/EXP-001-demo"
            tasks_rel = _write_tasks_file(
                proj,
                f"{exp_dir}/tasks.json",
                ["- [ ] T001 [DEMO] Build isolated probe | Refs: EXP-001 | Depends: none | Done when: probe runs"],
            )
            (proj / exp_dir / "probe.py").write_text("print('ok')\n", encoding="utf-8")
            ev_rel = _write_task_evidence(
                proj,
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

            def finish_exp(root: Path, _run_id: str, _req: dict, tr=tasks_rel, er=ev_rel):
                _write_tasks_file(
                    root,
                    tr,
                    ["- [X] T001 [DEMO] Build isolated probe | Refs: EXP-001 | Depends: none | Done when: probe runs"],
                )
                return (
                    {
                        "outcome": "COMPLETE",
                        "completed_tasks": ["T001"],
                        "product_version": "1.0.0",
                        "written_paths": [f"{exp_dir}/probe.py", er],
                        "test_reports": [specialist_report(root, "EXP-001", "DELIVERABLE", source=f"{exp_dir}/probe.py")],
                        "evidence_records": [er],
                    },
                    [er],
                )

            script = [
                ("call", "classify-goal", {"outcome": "RESEARCH", "context_kind": "experiment"}),
                ("call", "research", {"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir, "experiment_id": "EXP-001"}),
                ("call", "qa-research-review", {"outcome": "PASS"}),
                ("gate", "authorize-research-delivery", "approve"),
                ("call", "tasks", {"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "EXPERIMENT", "explore_dir": exp_dir}),
                ("call", "qa-task-review", {"outcome": "PASS"}),
                ("call", "implement", finish_exp),
                ("call", "converge", {"outcome": "DELIVERABLE_READY", "evidence_refs": [ev_rel]}),
                ("call", "evaluate-experiment", lambda _r, _id, _req, er=ev_rel: ({"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/probe.py", er]}, [er])),
            ]
        elif scenario_kind == "REFACTOR":
            closeout_rel, closeout_res, ev_paths = _stage_refactor_closeout(proj)
            tasks_rel = _write_tasks_file(
                proj,
                "refactors/REF-001/v1/tasks.json",
                ["- [ ] T001 [REFACTOR] Align module | Refs: REF-001 | Depends: none | Done when: baselines hold"],
            )

            def finish_ref(root: Path, _run_id: str, _req: dict, tr=tasks_rel, cr=closeout_rel, ep=ev_paths):
                _write_tasks_file(
                    root,
                    tr,
                    ["- [X] T001 [REFACTOR] Align module | Refs: REF-001 | Depends: none | Done when: baselines hold"],
                )
                bind_refactor_result(root, cr, ep)
                return (
                    {
                        "outcome": "COMPLETE",
                        "completed_tasks": ["T001"],
                        "product_version": "1.0.0",
                        "test_reports": [specialist_report(root, "REF-001", "INTEGRATION", source="src/app.py")],
                        "evidence_records": ep,
                    },
                    ep,
                )

            script = [
                ("call", "classify-goal", {"outcome": "REFACTOR", "context_kind": "refactor"}),
                ("call", "refactor", {"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001"}),
                ("call", "qa-refactor-review", {"outcome": "PASS"}),
                ("gate", "review-refactor-plan", "approve"),
                ("call", "tasks", {"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "REFACTOR"}),
                ("call", "qa-task-review", {"outcome": "PASS"}),
                ("call", "implement", finish_ref),
                ("call", "converge", lambda _r, _id, _req, res=closeout_res, cr=closeout_rel: (res, [cr])),
            ]
        elif scenario_kind == "ARCHITECTURE":
            from sdd_workflow.core.data_contracts import update_artifact
            from sdd_workflow.workflows.step.validate import _load_contract_check

            prop = proposal(proj, "1.1.0", "Add SUB-001 boundary")

            def apply_gov(root: Path, run_id: str, req: dict):
                cc = _load_contract_check()
                cand = json.loads(req["args"])["proposal"]["candidate"]
                upd = update_artifact(
                    root,
                    artifact_kind="governance",
                    rel_path=".sdd/governance.json",
                    actor="sdd.govern",
                    role="sdd-architect",
                    mode="APPLY",
                    patch=cand,
                    expected_digest=cc.sha256_digest(root / ".sdd/governance.json"),
                    run_id=run_id,
                    request_id=req["request_id"],
                )
                assert upd["valid"], upd
                return ({"outcome": "APPLIED"}, [".sdd/governance.json"])

            script = [
                ("call", "classify-goal", {"outcome": "ARCHITECTURE", "requires_engineering": False}),
                ("call", "govern-propose", prop),
                ("gate", "review-governance-summary", "confirm-spec"),
                ("call", "apply-governance-arch-cmd", apply_gov),
            ]
        elif scenario_kind == "CLEANUP":
            subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
            (proj / ".gitignore").write_text(".sdd/\ndecisions/\n.ev-*.txt\n", encoding="utf-8")
            dead = proj / "legacy_unused.txt"
            dead.write_text("obsolete\n", encoding="utf-8")
            plan_path = proj / "cleanup-plan.json"
            plan_path.write_text('{"planned_paths":["legacy_unused.txt"]}\n', encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(
                ["git", "-c", "user.name=T", "-c", "user.email=t@e.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "init"],
                cwd=proj,
                check=True,
            )
            base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            def do_cleanup(root: Path, _run_id: str, _req: dict):
                (root / "legacy_unused.txt").unlink()
                return ({"outcome": "CLEAN"}, ["cleanup-plan.json"])

            script = [
                ("call", "classify-goal", {"outcome": "CLEANUP"}),
                ("call", "cleanup-plan", lambda _r, _id, _req, sha=base_sha: ({
                    "outcome": "PLAN_READY",
                    "plan_id": "CLN-001",
                    "plan_path": "cleanup-plan.json",
                    "base_commit": sha,
                    "planned_paths": ["legacy_unused.txt"],
                }, ["cleanup-plan.json"])),
                ("gate", "confirm-cleanup-plan", "confirm-plan"),
                ("call", "cleanup-apply", do_cleanup),
            ]
        elif scenario_kind == "AUDIT":
            script = [
                ("call", "classify-goal", {"outcome": "AUDIT", "context_kind": "feature"}),
                ("call", "audit-readonly", {"outcome": "ALREADY_SATISFIED"}),
            ]
        else:  # ACCEPT (partial item signoff)
            deliver_fx = reference_delivery(proj, state_name="deliver-100-exit.json")
            script = [
                ("call", "classify-goal", {"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_fx["state_path"]}),
                ("gate", "collect-uat-feedback", "pass-batch UAT-001"),
                ("gate", "confirm-signoff", "signoff-item UAT-001 exclude UAT-002"),
            ]

        results.append(_drive_definition(proj, wf_def, f"Parity check {scenario_kind}", script))

    assert results[0] == results[1]
    assert results[1]["status"] == "completed"


def test_failure_protections_and_interrupt_recovery_at_rework_and_acceptance_write(tmp_path: Path) -> None:
    """Verify design-only, empty assignment, missing evidence, and interrupt recovery at rework & acceptance write."""
    # 1. Design-only stops after review without entering tasks or implement
    design_proj = tmp_path / "design_only"
    design_proj.mkdir()
    core_install(design_proj, source="test-pin")
    ratify(design_proj)
    eng = WorkflowEngine(design_proj, allow_gate_prompt=False)
    st = eng.execute(eng.load_workflow("sdd"), {"goal": "Design retry UI only", "delivery_intent": "design"})
    ev = design_proj / "ev.txt"
    ev.write_text("ok\n", encoding="utf-8")

    def step_reply(engine_inst: WorkflowEngine, root: Path, rid: str, res: dict, *, with_evidence: bool = True):
        req = next_action(RunState.load(rid, root))["request"]
        step_name = req["step_id"].split(":")[-1]
        res = _legacy_materialize_stage_artifact(root, rid, step_name, res)
        if step_name == "qa-spec-review" and res.get("outcome") == "PASS":
            res = dict(res, qa_coverage_report=_legacy_build_qa_coverage_report(root, rid, step_name))
        return engine_inst.resume(
            rid,
            outcome=build_outcome(
                req["request_id"],
                "completed",
                evidence=["ev.txt"] if with_evidence else [],
                result=res,
                invoked_role=req["role"],
                invoked_mode=req["mode"],
            ),
        )

    step_reply(eng, design_proj, st.run_id, {"outcome": "SPECIFY", "context_kind": "feature", "scope_included": ["UI"]})
    step_reply(eng, design_proj, st.run_id, {"outcome": "NO_ARCHITECTURAL_CHANGE"})
    step_reply(eng, design_proj, st.run_id, {
        "outcome": "DRAFT_READY",
        "prototype_applicability": "REQUIRED",
        "prototype_path": "specs/001-fixture/v1/prototype.html",
        "contract_revision": "v1",
        "contract_id": "fixture",
    })
    after_qa = step_reply(eng, design_proj, st.run_id, {"outcome": "PASS"})
    proto_gate = next_action(after_qa)["gate"]
    assert "approve-and-build" not in proto_gate["options"]
    design_done = eng.resume(st.run_id, gate_response=GateResponse(proto_gate["gate_id"], "confirm-prototype"))
    assert design_done.status is RunStatus.COMPLETED
    assert "tasks" not in design_done.step_results and "implement" not in design_done.step_results

    # 2. Missing required evidence on tasks PLAN & empty task assignment blocked without entering implement
    rework_proj = tmp_path / "rework_and_empty"
    rework_proj.mkdir()
    core_install(rework_proj, source="test-pin")
    ratify(rework_proj)
    (rework_proj / "ev.txt").write_text("ok\n", encoding="utf-8")
    fx = reference_delivery(rework_proj)
    eng2 = WorkflowEngine(rework_proj, allow_gate_prompt=False)
    st2 = eng2.execute(eng2.load_workflow("sdd"), {"goal": "Deliver with checks"})
    step_reply(eng2, rework_proj, st2.run_id, {
        "outcome": "DELIVER",
        "contract_path": fx["contract_path"],
        "review_approval_path": fx["review_approval_path"],
        "authorization_path": fx["authorization_path"],
    })
    tasks_req = next_action(RunState.load(st2.run_id, rework_proj))["request"]
    assert tasks_req["step_id"] == "tasks"
    # Missing evidence for TASKS_READY must raise HandoffError and leave run paused at tasks
    with pytest.raises(HandoffError, match="evidence"):
        eng2.resume(
            st2.run_id,
            outcome=build_outcome(
                tasks_req["request_id"],
                "completed",
                evidence=[],
                result={"outcome": "TASKS_READY", "tasks_path": "specs/001-wrong-char-retry/v1/tasks.json", "work_kind": "DELIVER"},
                invoked_role="sdd-planner",
                invoked_mode="PLAN",
            ),
        )
    assert next_action(RunState.load(st2.run_id, rework_proj))["request"]["request_id"] == tasks_req["request_id"]

    # Empty assignment: all tasks excluded -> assign-tasks yields NO_ASSIGNABLE_TASKS -> never dispatches implement!
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    (rework_proj / tasks_rel).parent.mkdir(parents=True, exist_ok=True)
    (rework_proj / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    step_reply(eng2, rework_proj, st2.run_id, {
        "outcome": "TASKS_READY",
        "tasks_path": tasks_rel,
        "work_kind": "DELIVER",
        "excluded_tasks": ["T001"],
    })
    blocked_empty = step_reply(eng2, rework_proj, st2.run_id, {"outcome": "PASS"})
    assert blocked_empty.status is RunStatus.COMPLETED
    assert "implement" not in blocked_empty.step_results
    assert blocked_empty.step_results["evaluate-cycle"]["output"]["data"]["outcome"] == "NO_ASSIGNABLE_TASKS"

    # 3. Interrupt & recovery during rework (REMEDIATION_REQUIRED -> tasks-remediate) and acceptance write
    st3 = eng2.execute(eng2.load_workflow("sdd"), {"goal": "Deliver with rework interrupt"})
    step_reply(eng2, rework_proj, st3.run_id, {
        "outcome": "DELIVER",
        "contract_path": fx["contract_path"],
        "review_approval_path": fx["review_approval_path"],
        "authorization_path": fx["authorization_path"],
    })
    step_reply(eng2, rework_proj, st3.run_id, {"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    step_reply(eng2, rework_proj, st3.run_id, {"outcome": "PASS"})
    (rework_proj / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    ev_doc = fx["converge"]["evidence_records"][0]
    ev_rel = "specs/001-wrong-char-retry/v1/EVD-333.json"
    (rework_proj / ev_rel).write_text(json.dumps(ev_doc), encoding="utf-8")
    step_reply(eng2, rework_proj, st3.run_id, {
        "outcome": "COMPLETE",
        "completed_tasks": ["T001"],
        "product_version": fx["deliverable"]["product_version"],
        "test_reports": [fx["converge"]["test_reports"][1]],
        "evidence_records": [ev_doc],
    })
    remed_paused = step_reply(eng2, rework_proj, st3.run_id, {"outcome": "DEVIATIONS_FOUND", "remediation_items": ["Fix edge"]})
    remed_req = next_action(remed_paused)["request"]
    assert remed_req["step_id"] == "tasks-remediate"
    remed_budget = dict(remed_paused.budget)

    # Simulate crash while paused on rework request -> resume does not reset budget or replay converge
    st3_file = remed_paused.runs_dir / "state.json"
    crash_doc = json.loads(st3_file.read_text(encoding="utf-8"))
    crash_doc["status"] = "running"
    st3_file.write_text(json.dumps(crash_doc, indent=2), encoding="utf-8")
    recovered = eng2.resume(st3.run_id)
    assert recovered.status is RunStatus.PAUSED
    assert recovered.budget == remed_budget
    assert next_action(recovered)["request"]["request_id"] == remed_req["request_id"]

    # 4. Interrupt & recovery after acceptance UAT round write (before confirm-signoff) -> no duplicate round or decision
    acc_proj = tmp_path / "accept_interrupt"
    acc_proj.mkdir()
    core_install(acc_proj, source="test-pin")
    ratify(acc_proj)
    (acc_proj / "ev.txt").write_text("ok\n", encoding="utf-8")
    acc_fx = reference_delivery(acc_proj, state_name="deliver-acc-exit.json")
    eng_acc = WorkflowEngine(acc_proj, allow_gate_prompt=False)
    st_acc = eng_acc.execute(eng_acc.load_workflow("sdd"), {"goal": "Accept release"})
    step_reply(eng_acc, acc_proj, st_acc.run_id, {"outcome": "ACCEPT", "engineering_exit_path": acc_fx["state_path"]})
    uat_gate = next_action(RunState.load(st_acc.run_id, acc_proj))["gate"]
    assert uat_gate["step_id"] == "collect-uat-feedback"
    after_uat = eng_acc.resume(st_acc.run_id, gate_response=GateResponse(uat_gate["gate_id"], "pass-batch UAT-001"))
    signoff_gate = next_action(after_uat)["gate"]
    assert signoff_gate["step_id"] == "confirm-signoff"
    acc_budget = dict(after_uat.budget)
    ledger_file = acc_proj / "specs/001-wrong-char-retry/v1/acceptance.json"
    assert len(json.loads(ledger_file.read_text(encoding="utf-8"))["rounds"]) == 1

    # Simulate orphan interruption while waiting on confirm-signoff -> recovery preserves round count and budget
    acc_state_file = after_uat.runs_dir / "state.json"
    acc_crash = json.loads(acc_state_file.read_text(encoding="utf-8"))
    acc_crash["status"] = "running"
    acc_state_file.write_text(json.dumps(acc_crash, indent=2), encoding="utf-8")
    acc_recovered = eng_acc.resume(st_acc.run_id)
    assert acc_recovered.status is RunStatus.PAUSED
    assert acc_recovered.budget == acc_budget
    assert len(json.loads(ledger_file.read_text(encoding="utf-8"))["rounds"]) == 1

    acc_done = eng_acc.resume(
        st_acc.run_id,
        gate_response=GateResponse(signoff_gate["gate_id"], "signoff-item UAT-001 exclude UAT-002"),
    )
    assert acc_done.status is RunStatus.COMPLETED
    assert len(json.loads(ledger_file.read_text(encoding="utf-8"))["rounds"]) == 1
    signoff_decs = [
        d for p in sorted((acc_proj / "decisions").glob("DEC-*.json"))
        for d in [json.loads(p.read_text(encoding="utf-8"))]
        if d["decision_kind"] == "ACCEPTANCE_SIGNOFF"
    ]
    assert len(signoff_decs) == 1
    assert (acc_proj / "evidence/state/accept-exit.json").is_file()
