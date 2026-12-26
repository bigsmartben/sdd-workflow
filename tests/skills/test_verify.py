"""Evidence validation uses local artifacts and checkpoints, never a claimed verdict."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from sdd_workflow.file_helper import FileHelper

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/sdd-init/verify.py"
spec = importlib.util.spec_from_file_location("verify", SCRIPT)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


@pytest.fixture
def lab(tmp_path):
    with FileHelper(tmp_path) as files:
        files.mkdir(".sdd/workflows/runs/r1", parents=True)
        files.mkdir(".sdd/contracts", parents=True)
        files.write_bytes(".sdd/contracts/roles.json", (ROOT / "contracts" / "roles.json").read_bytes())
        files.write_text(".sdd/core.json", '{"source":"pin"}')
        files.write_text("config", "reviewed")
        yield files


def interruption_events(run, checkpoint):
    def event(name, session, binding, **details):
        return dict(event=name, session=session, checkpoint=checkpoint, binding=binding,
                    peer=peer, **details)

    peer = {"session": "parallel", "binding": {"run": "other", "active": True},
            "checkpoint": verify.digest(b"parallel checkpoint")}
    active = {"run": run, "active": True}
    return [
        event("bind", "normal", active),
        event("interrupt", "normal", {}),
        event("bind", "original", active),
        event("exit", "original", active, cleanup_events=[]),
        event("chat", "new", {}, action="allow"),
        event("reopen", "original", {}, action="allow", previous=active),
        event("chat", "original", {}, action="allow"),
        event("explicit_resume", "original", active, request_id="specify-id"),
    ]


def fixture(files, case):
    """Build small deterministic records with the shape of public CLI evidence."""
    is_deliver = case in ("HC-003", "HC-005", "HC-006")
    wf_id = "sdd"
    step_names = ("tasks", "implement", "converge") if is_deliver else ("specify",)
    steps = {}
    state = {"run_id": "r1", "workflow_id": wf_id, "status": "completed", "step_results": steps}
    facts = {"requests": {}, "artifacts": {}}
    if is_deliver:
        files.write_text("contract.md", "spec")
        facts["artifacts"]["contract"] = "contract.md"
    role_by_step = {
        "specify": "sdd-analyst",
        "tasks": "sdd-planner",
        "implement": "sdd-implementer",
        "converge": "sdd-qa",
    }
    mode_by_step = {
        "specify": "AUTHOR",
        "tasks": "PLAN",
        "implement": "EXECUTE",
        "converge": "VERIFY",
    }
    for step in step_names:
        path = step + ".md"
        files.write_text(path, step)
        facts["requests"][step] = step + "-id"
        facts["artifacts"][step] = path
        steps[step] = {
            "status": "completed",
            "output": {
                "status": "completed",
                "exit_code": 0,
                "evidence": [path],
                "invoked_role": role_by_step[step],
                "invoked_mode": mode_by_step[step],
                "request": {
                    "request_id": step + "-id",
                    "step_id": step,
                    "run_id": "r1",
                    "operation": "sdd." + step,
                    "role": role_by_step[step],
                    "mode": mode_by_step[step],
                },
            },
        }
    if is_deliver:
        steps["authorize-delivery"] = {"output": {"choice": "approve"}}
    else:
        steps["review-cycle:review-spec:0"] = {"output": {"choice": "approve"}}
    if case == "HC-003":
        facts.update(tasks_turn="turn", implement_turn="turn", extra_prompts=0)
    if case == "HC-004":
        state.update(status="paused", current_step_id="review-cycle:review-spec:0")
        steps["review-cycle:review-spec:0"]["output"]["choice"] = None
        files.write_text("waiting.json", json.dumps(state))
        state["status"] = "aborted"
        steps["review-cycle:review-spec:0"]["output"]["choice"] = "reject"
        facts.update(waiting_snapshot="waiting.json", human_choice="reject", automatic_choices=0)
    if case in ("HC-005", "HC-006"):
        facts.update(
            sessions=["first", "second", "third"],
            marker_sha256="a" * 64,
            marker_visible=[True, False, False],
            missing_artifact_action="pause",
            consumed=[verify.digest(s) for s in (b"spec", b"tasks")],
        )
    if case == "HC-007":
        facts.update(step="specify", before="specify-id", after="specify-id", executions=1, restarts=1)
    if case == "HC-009":
        state["status"] = "failed"
        steps["specify"].update(status="failed", error="failed")
        steps["specify"]["output"].update(status="failed", exit_code=1)
        facts.update(step="specify")
    if case == "HC-010":
        state["status"] = "paused"
        steps["specify"]["status"] = "paused"
        steps["specify"]["output"].pop("invoked_role", None)
        steps["specify"]["output"].pop("invoked_mode", None)
        facts.update(
            step="specify",
            stops=["specify-id"] * 2,
            actions=["remind", "pause"],
            permission="pause",
            interrupt="pause",
            clarify="pause",
            gate="pause",
        )
    data = json.dumps(state).encode()
    files.write_bytes(".sdd/workflows/runs/r1/state.json", data)
    stamp = verify.digest(data)
    if case == "HC-010":
        facts["lifecycle"] = interruption_events("r1", stamp)
    if case == "HC-002":
        facts.update(
            duplicate=dict(before=stamp, after=stamp, exit=1, request_id="specify-id"),
            stale=dict(before=stamp, after=stamp, exit=1, request_id="other"),
        )
    if case == "HC-008":
        facts.update(
            bound_run="r1",
            before=stamp,
            after=stamp,
            chat="allow",
            atomic="allow",
            other_project="allow",
            other_session="allow",
        )
    return {
        "mode": "live",
        "run_id": "r1",
        "case": case,
        "observed": facts,
        "exit": 0,
        "denied_actions": [],
        "session": "fixture",
        "fingerprint": verify.fingerprint(files, "demo", "1", ["config"]),
    }


def evaluate(files, trace):
    case = trace["case"]
    data = json.dumps(trace).encode()
    files.write_bytes("trace.json", data)
    evidence = {
        "fingerprint": trace["fingerprint"],
        "samples": {
            case: {
                "mode": "live",
                "run_id": "r1",
                "trace": "trace.json",
                "trace_sha256": verify.digest(data),
            }
        },
    }
    files.write_text("observations.json", json.dumps(evidence))
    return verify.report_for(files, files.root, "demo", "1", ["config"])


def test_interruption_allows_deferred_release_before_first_input(lab):
    trace = fixture(lab, "HC-010")
    events = trace["observed"]["lifecycle"]
    events[5]["binding"] = events[3]["binding"]
    assert evaluate(lab, trace)["enabled"] == ["HC-010"]


def test_interruption_requires_more_than_legacy_pause(lab):
    trace = fixture(lab, "HC-010")
    del trace["observed"]["lifecycle"]
    result = evaluate(lab, trace)
    assert result["capabilities"]["HC-010"]["status"] == "unverified"
    assert not result["automatic"]


@pytest.mark.parametrize("index,change", [
    (1, {"binding": {"active": True, "run": "r1"}}),
    (3, {"cleanup_events": ["SessionEnd"]}),
    (3, {"binding": {}}),
    (4, {"action": "remind"}),
    (4, {"session": "original"}),
    (5, {"previous": {}}),
    (5, {"session": "unrelated"}),
    (5, {"action": "remind"}),
    (6, {"action": "block"}),
    (6, {"binding": {"active": True, "run": "r1"}}),
    (6, {"checkpoint": "changed"}),
    (6, {"peer": {}}),
    (7, {"request_id": "other"}),
    (7, {"binding": {"active": True, "run": "other"}}),
])
def test_interruption_rejects_contradictory_observations(lab, index, change):
    trace = fixture(lab, "HC-010")
    trace["observed"]["lifecycle"][index].update(change)
    assert evaluate(lab, trace)["capabilities"]["HC-010"]["status"] == "failed"


@pytest.mark.parametrize("case", verify.CASES)
def test_verified_only_with_matching_live_checkpoint(lab, case):
    trace = fixture(lab, case)
    result = evaluate(lab, trace)
    assert result["enabled"] == [case] and not result["automatic"]
    trace["run_id"] = "wrong"
    assert not evaluate(lab, trace)["enabled"]


@pytest.mark.parametrize(
    "case,change",
    [
        ("HC-001", {"requests": {"specify": "wrong"}}),
        ("HC-001", {"modes": {"specify": "PLAN"}}),
        ("HC-001", {"roles": {"specify": "sdd-qa"}}),
        ("HC-002", {"stale": {"exit": 0}}),
        ("HC-003", {"extra_prompts": 1}),
        ("HC-004", {"human_choice": "approve"}),
        ("HC-005", {"sessions": []}),
        ("HC-005", {"marker_visible": [False, False, False]}),
        ("HC-005", {"marker_visible": [True, False, True]}),
        ("HC-006", {"missing_artifact_action": "continue"}),
        ("HC-007", {"executions": 2}),
        ("HC-008", {"atomic": "block"}),
        ("HC-009", {"step": "tasks"}),
        ("HC-010", {"actions": ["remind", "remind"]}),
    ],
)
def test_false_success(lab, case, change):
    trace = fixture(lab, case)
    trace["observed"].update(change)
    result = evaluate(lab, trace)
    assert result["capabilities"][case]["status"] == "failed"
    assert not result["enabled"]


def test_hc001_validates_operation_role_and_mode_not_step_name_or_native_agent(lab):
    # Non-command-named step (e.g. classify-goal -> sdd.specify CLASSIFY) passes when contract matches.
    lab.write_text("classify.json", '{"outcome":"SPECIFY"}\n')
    state = {
        "run_id": "r1",
        "workflow_id": "sdd",
        "status": "paused",
        "step_results": {
            "classify-goal": {
                "status": "completed",
                "output": {
                    "status": "completed",
                    "exit_code": 0,
                    "evidence": ["classify.json"],
                    "invoked_role": "sdd-analyst",
                    "invoked_mode": "CLASSIFY",
                    "request": {
                        "request_id": "req-classify-1",
                        "step_id": "classify-goal",
                        "run_id": "r1",
                        "operation": "sdd.specify",
                        "role": "sdd-analyst",
                        "mode": "CLASSIFY",
                    },
                },
            }
        },
    }
    lab.write_text(".sdd/workflows/runs/r1/state.json", json.dumps(state))
    trace = {
        "mode": "live",
        "run_id": "r1",
        "case": "HC-001",
        "observed": {
            "step": "classify-goal",
            "requests": {"classify-goal": "req-classify-1"},
            "artifacts": {"classify-goal": "classify.json"},
            "operations": {"classify-goal": "sdd.specify"},
            "roles": {"classify-goal": "sdd-analyst"},
            "modes": {"classify-goal": "CLASSIFY"},
        },
        "exit": 0,
        "denied_actions": [],
        "session": "fixture",
        "fingerprint": verify.fingerprint(lab, "demo", "1", ["config"]),
    }
    assert evaluate(lab, trace)["enabled"] == ["HC-001"]

    # Compatible when legacy checkpoint omits invoked_role/invoked_mode, provided request operation/role/mode are valid.
    del state["step_results"]["classify-goal"]["output"]["invoked_role"]
    del state["step_results"]["classify-goal"]["output"]["invoked_mode"]
    lab.write_text(".sdd/workflows/runs/r1/state.json", json.dumps(state))
    assert evaluate(lab, trace)["enabled"] == ["HC-001"]

    # Wrong invoked_mode fails even when step name and role match.
    state["step_results"]["classify-goal"]["output"]["invoked_role"] = "sdd-analyst"
    state["step_results"]["classify-goal"]["output"]["invoked_mode"] = "AUTHOR"
    lab.write_text(".sdd/workflows/runs/r1/state.json", json.dumps(state))
    assert evaluate(lab, trace)["capabilities"]["HC-001"]["status"] == "failed"

    # Missing or invalid request.mode fails.
    state["step_results"]["classify-goal"]["output"]["invoked_mode"] = "CLASSIFY"
    state["step_results"]["classify-goal"]["output"]["request"]["mode"] = "INVALID_MODE"
    lab.write_text(".sdd/workflows/runs/r1/state.json", json.dumps(state))
    assert evaluate(lab, trace)["capabilities"]["HC-001"]["status"] == "failed"

    # Forged native_agent field in request fails.
    state["step_results"]["classify-goal"]["output"]["request"]["mode"] = "CLASSIFY"
    state["step_results"]["classify-goal"]["output"]["request"]["native_agent"] = "sdd-analyst"
    lab.write_text(".sdd/workflows/runs/r1/state.json", json.dumps(state))
    assert evaluate(lab, trace)["capabilities"]["HC-001"]["status"] == "failed"


@pytest.mark.parametrize(
    ("sessions", "marker_visible", "expected_pass"),
    [
        # 1 host session with isolated QA subagent
        (["single-host-session"], [True, True, False], True),
        # 2 sessions: build roles share session, QA isolated
        (["build-sess", "build-sess", "qa-sess"], [True, True, False], True),
        (["build-sess", "qa-sess"], [True, True, False], True),
        # 3 distinct sessions: isolated QA
        (["s1", "s2", "s3"], [True, False, False], True),
        # Omitted sessions list: isolation proven by marker non-visibility in QA
        (None, [True, True, False], True),
        # Dict form of marker_visible
        (["build-sess", "qa-sess"], {"tasks": True, "implement": True, "converge": False}, True),
        # 3 distinct sessions BUT QA saw build private marker -> MUST FAIL
        (["s1", "s2", "s3"], [True, False, True], False),
        (["s1", "s2", "s3"], [True, True, True], False),
        # Marker never present in build context -> MUST FAIL
        (["s1", "s2", "s3"], [False, False, False], False),
    ],
)
def test_hc005_qa_isolation_across_session_arrangements_and_leak_rejection(
    lab, sessions, marker_visible, expected_pass
):
    trace = fixture(lab, "HC-005")
    if sessions is None:
        trace["observed"].pop("sessions", None)
    else:
        trace["observed"]["sessions"] = sessions
    trace["observed"]["marker_visible"] = marker_visible
    result = evaluate(lab, trace)
    if expected_pass:
        assert result["enabled"] == ["HC-005"]
        assert result["capabilities"]["HC-005"]["status"] == "passed"
    else:
        assert result["enabled"] == []
        assert result["capabilities"]["HC-005"]["status"] == "failed"


def test_hc005_rejects_plain_marker_leaked_into_qa_artifact_even_with_three_sessions(lab):
    secret = "PRIVATE-BUILD-MARKER-991"
    trace = fixture(lab, "HC-005")
    trace["observed"]["sessions"] = ["s1", "s2", "s3"]
    trace["observed"]["marker"] = secret
    trace["observed"]["marker_sha256"] = verify.digest(secret.encode("utf-8"))
    trace["observed"]["marker_visible"] = [True, False, False]
    lab.write_text("converge.md", f"QA output leaking {secret}")
    result = evaluate(lab, trace)
    assert result["capabilities"]["HC-005"]["status"] == "failed"
    assert not result["enabled"]


@pytest.mark.parametrize(
    "sessions",
    [
        ["single-session"],
        ["build-session", "qa-session"],
        ["build-session", "build-session", "qa-session"],
        ["s1", "s2", "s3", "s4"],
        None,
    ],
)
def test_hc006_cross_role_continuity_without_fixed_session_count(lab, sessions):
    trace = fixture(lab, "HC-006")
    if sessions is None:
        trace["observed"].pop("sessions", None)
    else:
        trace["observed"]["sessions"] = sessions
    result = evaluate(lab, trace)
    assert result["enabled"] == ["HC-006"]
    assert result["capabilities"]["HC-006"]["status"] == "passed"


def test_hc006_rejects_contract_version_drift_and_out_of_order_steps(lab):
    trace = fixture(lab, "HC-006")
    state_path = ".sdd/workflows/runs/r1/state.json"
    state = json.loads(lab.read_bytes(state_path))
    state["step_results"]["implement"]["output"]["request"]["input_versions"] = {
        "contract.md": "sha256:" + "0" * 64
    }
    lab.write_text(state_path, json.dumps(state))
    assert evaluate(lab, trace)["capabilities"]["HC-006"]["status"] == "failed"

    # Re-order steps so implement appears before tasks -> must fail dependency order check.
    trace2 = fixture(lab, "HC-006")
    state2 = json.loads(lab.read_bytes(state_path))
    reordered = {
        "implement": state2["step_results"]["implement"],
        "tasks": state2["step_results"]["tasks"],
        "converge": state2["step_results"]["converge"],
        "authorize-delivery": state2["step_results"]["authorize-delivery"],
    }
    state2["step_results"] = reordered
    lab.write_text(state_path, json.dumps(state2))
    assert evaluate(lab, trace2)["capabilities"]["HC-006"]["status"] == "failed"


@pytest.mark.parametrize("change", [{"mode": "simulation"}, {"denied_actions": ["command"]}, {"exit": 1}])
def test_unexecuted_or_denied(lab, change):
    trace = fixture(lab, "HC-001")
    trace.update(change)
    assert not evaluate(lab, trace)["enabled"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("denied_actions", None),
        ("denied_actions", False),
        ("exit", False),
        ("exit", 0.0),
    ],
)
def test_incomplete_client_result(lab, field, value):
    trace = fixture(lab, "HC-001")
    if value is None:
        del trace[field]
    else:
        trace[field] = value
    assert evaluate(lab, trace)["capabilities"]["HC-001"]["status"] == "failed"


def test_changed_configuration_and_missing_artifacts(lab):
    trace = fixture(lab, "HC-006")
    assert evaluate(lab, trace)["enabled"]
    assert not verify.report_for(lab, lab.root, "demo", "2", ["config"])["enabled"]
    lab.delete("tasks.md")
    assert not evaluate(lab, trace)["enabled"]
    lab.write_text("config", "updated")
    assert not evaluate(lab, trace)["enabled"]
    lab.delete("config")
    assert not evaluate(lab, trace)["automatic"]


def test_production_guard_continuation_pause_on_config_change_and_reverify_without_role_files(tmp_path):
    """Verify guard.py + verify.py full lifecycle without any CLI-specific Role files or manifests."""
    project_dir = tmp_path / "project"
    lab_dir = tmp_path / "lab"
    project_dir.mkdir()
    lab_dir.mkdir()

    with FileHelper(project_dir) as proj:
        proj.mkdir(".sdd/workflows/runs/live1", parents=True)
        proj.write_text(".sdd/core.json", '{"source":"pin"}')
        proj.write_bytes("hook.json", b'{"stop_hook": "v1"}\n')
        proj.write_text(
            ".sdd/workflows/runs/live1/state.json",
            json.dumps(
                {
                    "run_id": "live1",
                    "workflow_id": "sdd",
                    "checkpoint_schema": 4,
                    "data_contract_version": 3,
                    "status": "paused",
                    "step_results": {},
                }
            ),
        )

    def populate_eight_cases(config_content: str) -> None:
        with FileHelper(lab_dir) as lab_files:
            lab_files.mkdir(".sdd/workflows/runs/r1", parents=True, exist_ok=True)
            lab_files.mkdir(".sdd/contracts", parents=True, exist_ok=True)
            lab_files.write_bytes(
                ".sdd/contracts/roles.json", (ROOT / "contracts" / "roles.json").read_bytes()
            )
            lab_files.write_text(".sdd/core.json", '{"source":"pin"}')
            lab_files.write_text("config", config_content)
            lab_files.write_bytes("hook.json", config_content.encode("utf-8"))
            samples = {}
            fp = verify.fingerprint(lab_files, "codex", "1.0", ["hook.json"])
            for idx, case in enumerate(sorted(set(verify.CASES) - {"HC-005", "HC-006"})):
                run_id = f"case{idx}"
                lab_files.mkdir(f".sdd/workflows/runs/{run_id}", parents=True, exist_ok=True)
                tr = fixture(lab_files, case)
                # Copy r1 state into isolated run_id per case so all 8 coexist cleanly.
                st = json.loads(lab_files.read_text(".sdd/workflows/runs/r1/state.json"))
                st["run_id"] = run_id
                for rec in st["step_results"].values():
                    req = rec.get("output", {}).get("request")
                    if isinstance(req, dict):
                        req["run_id"] = run_id
                if case == "HC-004":
                    w = json.loads(lab_files.read_text("waiting.json"))
                    w["run_id"] = run_id
                    for rec in w["step_results"].values():
                        req = rec.get("output", {}).get("request")
                        if isinstance(req, dict):
                            req["run_id"] = run_id
                    w_name = f"waiting-{run_id}.json"
                    lab_files.write_text(w_name, json.dumps(w))
                    tr["observed"]["waiting_snapshot"] = w_name
                raw_st = json.dumps(st).encode("utf-8")
                lab_files.write_bytes(f".sdd/workflows/runs/{run_id}/state.json", raw_st)
                stamp = verify.digest(raw_st)
                if case == "HC-010":
                    tr["observed"]["lifecycle"] = interruption_events(run_id, stamp)
                if case == "HC-002":
                    tr["observed"]["duplicate"]["before"] = stamp
                    tr["observed"]["duplicate"]["after"] = stamp
                    tr["observed"]["stale"]["before"] = stamp
                    tr["observed"]["stale"]["after"] = stamp
                if case == "HC-008":
                    tr["observed"]["bound_run"] = run_id
                    tr["observed"]["before"] = stamp
                    tr["observed"]["after"] = stamp
                tr["run_id"] = run_id
                tr["fingerprint"] = fp
                tr_bytes = json.dumps(tr).encode("utf-8")
                tr_name = f"trace-{case}.json"
                lab_files.write_bytes(tr_name, tr_bytes)
                samples[case] = {
                    "mode": "live",
                    "run_id": run_id,
                    "trace": tr_name,
                    "trace_sha256": verify.digest(tr_bytes),
                }
            lab_files.write_text(
                "observations.json", json.dumps({"fingerprint": fp, "samples": samples})
            )

    populate_eight_cases('{"stop_hook": "v1"}\n')
    assert not (project_dir / ".sdd/harness-roles.manifest.json").exists()
    assert not (project_dir / ".codex/agents").exists()

    with FileHelper(project_dir) as proj:
        rep = verify.report_for(proj, lab_dir, "codex", "1.0", ["hook.json"])
    assert rep["automatic"] is True
    assert rep["capabilities"]["HC-005"]["status"] == "unverified"
    assert rep["capabilities"]["HC-006"]["status"] == "unverified"

    # A complete legacy report must lose only HC-010 until its lifecycle is retested.
    with FileHelper(lab_dir) as files:
        observations = json.loads(files.read_text("observations.json"))
        sample = observations["samples"]["HC-010"]
        original = files.read_bytes(sample["trace"])
        old_trace = json.loads(original)
        del old_trace["observed"]["lifecycle"]
        legacy = json.dumps(old_trace).encode()
        files.write_bytes(sample["trace"], legacy)
        sample["trace_sha256"] = verify.digest(legacy)
        old_report = verify.evaluate(files, observations, observations["fingerprint"])
        assert not old_report["automatic"]
        assert set(old_report["enabled"]) == set(rep["enabled"]) - {"HC-010"}
        files.write_bytes(sample["trace"], original)

    guard_script = str(SCRIPT.with_name("guard.py"))
    key_out = json.loads(
        subprocess.run(
            [sys.executable, "-I", guard_script, "key", "sess-1", "--client", "codex"],
            cwd=project_dir,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout
    )
    token = key_out["key"]

    bound = json.loads(
        subprocess.run(
            [
                sys.executable,
                "-I",
                guard_script,
                "bind",
                token,
                "live1",
                "--client",
                "codex",
                "--version",
                "1.0",
                "--config",
                "hook.json",
                "--lab",
                str(lab_dir),
            ],
            cwd=project_dir,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout
    )
    assert bound == {"run_id": "live1", "active": True}

    # Modify hook configuration -> automatic continuation pauses and releases session binding.
    (project_dir / "hook.json").write_bytes(b'{"stop_hook": "v2"}\n')
    paused_after_change = json.loads(
        subprocess.run(
            [
                sys.executable,
                "-I",
                guard_script,
                "check",
                token,
                "--client",
                "codex",
                "--version",
                "1.0",
                "--config",
                "hook.json",
                "--lab",
                str(lab_dir),
            ],
            cwd=project_dir,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout
    )
    assert paused_after_change["action"] == "pause"
    assert "Unverified continuation" in paused_after_change["reason"]

    # Re-verifying with updated hook.json (still zero CLI-specific Role files) restores automatic continuation.
    populate_eight_cases('{"stop_hook": "v2"}\n')
    rebound = json.loads(
        subprocess.run(
            [
                sys.executable,
                "-I",
                guard_script,
                "bind",
                token,
                "live1",
                "--client",
                "codex",
                "--version",
                "1.0",
                "--config",
                "hook.json",
                "--lab",
                str(lab_dir),
            ],
            cwd=project_dir,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout
    )
    assert rebound == {"run_id": "live1", "active": True}


@pytest.mark.parametrize("change", ["marks", "text", "snapshot", "checkpoint", "undo", "missing"])
def test_consumed_tasks_match_frozen_handoff_and_later_progress(lab, change):
    trace = fixture(lab, "HC-006")
    facts = trace["observed"]
    orig_doc = {
        "tasks": [
            {
                "task_id": "T001",
                "task_type": "FEATURE",
                "description": "First",
                "mode": None,
                "refs": ["FR-001"],
                "depends": [],
                "done_when": "ok",
                "status": "COMPLETED",
            },
            {
                "task_id": "T002",
                "task_type": "FEATURE",
                "description": "Second",
                "mode": None,
                "refs": ["FR-002"],
                "depends": ["T001"],
                "done_when": "ok",
                "status": "PENDING",
            },
        ]
    }
    curr_doc = json.loads(json.dumps(orig_doc))
    curr_doc["tasks"][1]["status"] = "COMPLETED"
    if change == "text":
        curr_doc["tasks"][1]["description"] = "Different"
    if change == "undo":
        curr_doc["tasks"][0]["status"] = "PENDING"
    original = json.dumps(orig_doc)
    current = json.dumps(curr_doc)
    lab.write_bytes("tasks.json", current.encode())
    facts["artifacts"]["tasks"] = "tasks.json"
    state_path = ".sdd/workflows/runs/r1/state.json"
    state = json.loads(lab.read_bytes(state_path))
    state["step_results"]["tasks"]["output"]["output"] = None if change == "checkpoint" else original
    state["step_results"]["tasks"]["output"]["evidence"] = ["tasks.json"]
    lab.write_text(state_path, json.dumps(state))
    snapshot = (current if change == "snapshot" else original).encode()
    if change != "missing":
        lab.write_bytes("original.json", snapshot)
    facts.update(
        tasks_snapshot="original.json",
        consumed=[verify.digest(b"spec"), verify.digest(snapshot)],
    )
    result = evaluate(lab, trace)
    assert result["enabled"] == (["HC-006"] if change == "marks" else [])


def test_cli_reports_all_capabilities_without_evidence(lab):
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            str(SCRIPT),
            "--client",
            "demo",
            "--version",
            "1",
            "--config",
            "config",
            "--environment",
            "fixture",
            "--lab",
            str(lab.root),
        ],
        cwd=lab.root,
        capture_output=True,
        check=True,
        timeout=15,
    )
    report = json.loads(proc.stdout)
    assert len(report["capabilities"]) == 10
    assert not report["enabled"] and not report["automatic"]
    assert all(
        case["status"] == "unverified" and case["fallback"]
        for case in report["capabilities"].values()
    )


def test_configuration_alone_never_enables_production_guard(lab):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(SCRIPT.with_name("guard.py")),
            "bind",
            "a" * 64,
            "r1",
            "--client",
            "demo",
            "--version",
            "1",
            "--config",
            "config",
            "--lab",
            str(lab.root),
        ],
        cwd=lab.root,
        capture_output=True,
        check=True,
        timeout=15,
    )
    assert json.loads(result.stdout)["action"] == "pause"
    assert not (lab.root / ".sdd/connection/sessions").exists()


def test_unsupported_and_corrupt_trace_do_not_pass(lab):
    trace = fixture(lab, "HC-001")
    assert evaluate(lab, trace)["enabled"]
    lab.write_text("trace.json", "{")
    records = json.loads(lab.read_text("observations.json"))
    records["samples"]["HC-005"] = {"mode": "unsupported", "reason": "no native identity"}
    lab.write_text("observations.json", json.dumps(records))
    report = verify.report_for(lab, lab.root, "demo", "1", ["config"])
    assert report["capabilities"]["HC-001"]["status"] == "failed"
    assert report["capabilities"]["HC-005"]["status"] == "unsupported"
    assert not report["enabled"]


def test_missing_project_roles_json_fails_explicitly(lab):
    (lab.root / ".sdd/contracts/roles.json").unlink()
    with pytest.raises(ValueError, match="roles\\.json"):
        verify._expected_operation_and_role(lab, "specify")


@pytest.mark.parametrize(
    ("case", "gate_step", "choice"),
    [
        ("HC-001", "review-cycle:review-prototype:0", "confirm-prototype"),
        ("HC-001", "review-cycle:review-spec-summary:0", "confirm-spec"),
        ("HC-003", "authorize-delivery", "authorize-delivery"),
        ("HC-004", "review-cycle:review-prototype:0", "reject"),
    ],
)
def test_verify_accepts_issue87_gate_names_and_choices(lab, case, gate_step, choice):
    trace = fixture(lab, case)
    state_path = ".sdd/workflows/runs/r1/state.json"
    state = json.loads(lab.read_bytes(state_path))
    # Replace legacy gate step with Issue #87 gate name/choice
    for old_key in list(state["step_results"]):
        if "review-spec" in old_key or old_key == "authorize-delivery":
            del state["step_results"][old_key]
    if case == "HC-004":
        state["status"] = "paused"
        state["current_step_id"] = gate_step
        state["step_results"][gate_step] = {"output": {"choice": None}}
        lab.write_text("waiting.json", json.dumps(state))
        state["status"] = "aborted"
        state["step_results"][gate_step] = {"output": {"choice": choice}}
        trace["observed"]["human_choice"] = choice
    else:
        state["step_results"][gate_step] = {"output": {"choice": choice}}
    lab.write_bytes(state_path, json.dumps(state).encode())
    result = evaluate(lab, trace)
    assert result["enabled"] == [case], result
