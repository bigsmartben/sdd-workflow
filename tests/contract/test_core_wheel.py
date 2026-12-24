"""Build and exercise the public Core distribution in separate processes."""

import configparser
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

REPO = Path(__file__).resolve().parents[2]
PREFIX = "specify_cli/"
PIN = "git+https://github.com/bigsmartben/sdd-workflow@0123456789012345678901234567890123456789"
COMMANDS = {
    "align", "analyze", "architect", "bug", "checklist", "clarify", "cleanup",
    "constitution", "converge", "implement", "refactor", "research", "specify", "tasks",
}
ROLES = {
    "sdd-analyst", "sdd-architect", "sdd-cleanup", "sdd-implement", "sdd-planner", "sdd-qa",
}

pytestmark = pytest.mark.skipif(
    os.environ.get("SPECKIT_TEST_WHEEL") != "1",
    reason="Set SPECKIT_TEST_WHEEL=1 to build and run the wheel through uvx",
)


def run(*args, cwd, env=None, expected=0):
    result = subprocess.run(
        args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
        encoding="utf-8", timeout=180, check=False,
    )
    assert result.returncode == expected, (args, result.stdout, result.stderr)
    return result.stdout


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    built = os.environ.get("SPECKIT_TEST_WHEEL_PATH")
    if built:
        path = Path(built).resolve(strict=True)
        assert path.is_file() and path.suffix == ".whl"
        return path
    output = tmp_path_factory.mktemp("wheel")
    run("uv", "build", "--wheel", "--out-dir", str(output), cwd=REPO)
    (wheel_path,) = output.glob("*.whl")
    return wheel_path


def test_wheel_contains_only_core(wheel):
    with ZipFile(wheel) as archive:
        paths = archive.namelist()
        (metadata,) = [p for p in paths if p.endswith(".dist-info/entry_points.txt")]
        config = configparser.ConfigParser()
        config.read_string(archive.read(metadata).decode("utf-8"))
    assert dict(config["console_scripts"]) == {"sdd": "specify_cli:main"}
    modules = {p.removeprefix(PREFIX).split("/", 1)[0] for p in paths if p.startswith(PREFIX)}
    assert modules == {
        "__init__.py", "_assets.py", "_cli.py", "_console.py", "_file_handles.py", "_file_policy.py",
        "_json_cli.py", "_project.py", "_windows_abi.py", "command_check.py", "command_install.py",
        "command_version.py", "core", "core_pack", "file_helper.py", "workflows",
    }
    assets = {p.removeprefix(PREFIX + "core_pack/") for p in paths if p.startswith(PREFIX + "core_pack/")}
    assert {p.split("/", 1)[0] for p in assets} == {
        "commands", "contracts", "scripts", "skills", "templates", "workflows",
    }
    assert {p for p in assets if p.startswith("contracts/")} == {
        "contracts/asset-ownership.json",
        "contracts/domain-rules.json",
        "contracts/domain-rules.schema.json",
        "contracts/evidence-record.schema.json",
        "contracts/human-decision.schema.json",
        "contracts/requirement-contract.schema.json",
        "contracts/roles.json",
        "contracts/scenario-state.schema.json",
        "contracts/step-outcome.schema.json",
        "contracts/step-request.schema.json",
        "contracts/tasks.schema.json",
        "contracts/uat-expectation.schema.json",
    }
    assert {p for p in assets if p.startswith("workflows/")} == {
        "workflows/entry.md", "workflows/sdd/workflow.yml",
    }
    assert {p for p in assets if p.startswith("scripts/")} == {
        f"scripts/python/{name}.py" for name in (
            "check_prerequisites", "cleanup_check", "common", "contract_check", "create_new_feature",
            "data_contracts", "refactor_package", "research_evidence", "resolve_template", "setup_tasks"
        )
    }
    assert {p for p in assets if p.startswith("commands/")} == {
        f"commands/{name}.md" for name in COMMANDS
    } | {
        f"commands/implement/guides/{guide}.md"
        for guide in ("bugfix", "demo", "feature", "refactor", "research")
    }
    assert {p for p in assets if p.startswith("skills/sdd-init/")} == {
        "skills/sdd-init/SKILL.md",
        "skills/sdd-init/adapt_roles.py",
        "skills/sdd-init/guard.py",
        "skills/sdd-init/verify.py",
    }
    assert "templates/agents-template.md" in assets
    assert "templates/acceptance-template.md" in assets
    assert "templates/refactor-template.md" in assets
    assert "templates/spec-template.json" in assets
    assert "templates/tasks-template.json" in assets
    assert "templates/uat-template.json" in assets
    assert "templates/spec-template.md" not in assets
    assert "templates/tasks-template.md" not in assets
    assert "templates/uat-template.md" not in assets
    assert "templates/quickstart-template.md" not in assets
    for research_template in (
        "templates/research-system-template.md",
        "templates/research-subsystem-template.md",
        "templates/research-component-template.md",
        "templates/research-module-template.md",
        "templates/research-tech-template.md",
    ):
        assert research_template in assets
    for package in ("catalog", "function", "overlay", "step/catalog", "step/github", "step/init", "step/slot"):
        assert not any(p.startswith(f"{PREFIX}workflows/{package}/") for p in paths)


def test_global_bootstrap_and_resumable_run_from_wheel(wheel, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    global_skills = tmp_path / "global-skills"
    env = os.environ.copy()
    for name in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "UV_PROJECT_ENVIRONMENT"):
        env.pop(name, None)
    bin_dir = tmp_path / "tool-bin"
    env.update(
        UV_TOOL_DIR=str(tmp_path / "tools"),
        UV_TOOL_BIN_DIR=str(bin_dir),
        PYTHONUTF8="1",
        PATH=str(bin_dir) + os.pathsep + env["PATH"],
    )
    executables = ("sdd", "specify", "speckit", "speckit-install")
    before = {name: shutil.which(name, path=env["PATH"]) for name in executables}
    assert "sdd install" in run("uvx", "--from", str(wheel), "sdd", "--help", cwd=project, env=env)
    run("uvx", "--from", str(wheel), "sdd", "install", "--dest", str(global_skills),
        "--source", PIN, cwd=project, env=env)
    assert list(project.iterdir()) == []
    init_skill = (global_skills / "sdd-init" / "SKILL.md").read_text(encoding="utf-8")
    assert f"ENGINE = uvx --from {PIN} sdd\n" in init_skill
    assert (global_skills / "sdd-init/adapt_roles.py").is_file()
    assert (global_skills / "sdd-init/verify.py").is_file()
    assert (global_skills / "sdd-init/guard.py").is_file()

    def engine(*args, expected=0):
        return json.loads(run("uvx", "--from", str(wheel), "sdd", *args, "--json",
                              cwd=project, env=env, expected=expected))

    assert engine("core", "install", "--source", PIN)["script"] == "py"
    assert not (project / "AGENTS.md").exists()
    core_state = json.loads((project / ".sdd" / "core.json").read_text(encoding="utf-8"))
    assert core_state["engine"] == f"uvx --from {PIN} sdd"
    agents_cmd, = re.findall(r"`([^`\n]+agents-template --json)`", init_skill)
    agents_result = json.loads(run(*shlex.split(agents_cmd), cwd=project, env=env))
    assert agents_result["TEMPLATE_CONTENT"] == (
        project / ".sdd" / "templates" / "agents-template.md"
    ).read_text(encoding="utf-8")
    assert "__SPECKIT_COMMAND_" not in agents_result["TEMPLATE_CONTENT"]
    assert "sdd-architect" in agents_result["TEMPLATE_CONTENT"]
    assert "sdd-tasks" not in agents_result["TEMPLATE_CONTENT"]
    align = (project / ".sdd" / "commands" / "align.md").read_text(encoding="utf-8")
    command, = re.findall(r"`([^`\n]+align-template --json)`", align)
    result = json.loads(run(*shlex.split(command), cwd=project, env=env))
    assert result["TEMPLATE_CONTENT"] == (REPO / "templates" / "align-template.md").read_text(encoding="utf-8")
    research = (project / ".sdd" / "commands" / "research.md").read_text(encoding="utf-8")
    research_cmd, = re.findall(r"`([^`\n]+research-system-template --json)`", research)
    for template_name in ("research-system-template", "research-module-template", "research-tech-template"):
        cmd = research_cmd.replace("research-system-template", template_name)
        resolved = json.loads(run(*shlex.split(cmd), cwd=project, env=env))
        assert resolved["TEMPLATE_CONTENT"] == (
            project / ".sdd" / "templates" / f"{template_name}.md"
        ).read_text(encoding="utf-8")
    assert (project / ".sdd" / "contracts" / "roles.json").is_file()
    assert (project / ".sdd" / "contracts" / "asset-ownership.json").is_file()
    assert "validate-contract" in run(
        "uv", "run", "--no-project", "--python", ">=3.11", "python", "-X", "utf8",
        ".sdd/scripts/python/contract_check.py", "--help", cwd=project, env=env,
    )
    assert not (project / ".sdd" / "templates" / "domain-template.md").exists()
    assert {p.parent.name for p in (project / ".sdd" / "skills").glob("*/SKILL.md")} == {"sdd-workflow"}
    assert {p.stem for p in (project / ".sdd" / "roles").glob("*.md")} == ROLES
    assert {p.stem for p in (project / ".sdd" / "commands").glob("*.md")} == COMMANDS
    for guide in ("bugfix", "demo", "feature", "refactor", "research"):
        assert (project / ".sdd" / "commands" / "implement" / "guides" / f"{guide}.md").is_file()
    assert engine("core", "status")["missing"] == []
    assert engine("version")["source"] == PIN

    start = engine("workflow", "run", "sdd", "--input", "goal=Verify a local delivery")
    run_id = start["run_id"]

    def next_action():
        return engine("workflow", "next", run_id)

    def complete_req(expected_step, *args, status="completed", expected=0):
        action = next_action()
        assert action["type"] == "request", action
        request = action["request"]
        assert re.sub(r":\d+$", "", request["step_id"]).split(":")[-1] == expected_step
        role_flags = []
        if request["kind"] == "command":
            role_flags = [
                "--role", request["role"],
                "--mode", request["mode"],
                "--role-evidence", f"native:{request['role']}:{request['request_id']}",
            ]
        return engine(
            "workflow", "complete", run_id,
            "--request", request["request_id"],
            "--status", status,
            *role_flags,
            *args,
            expected=expected,
        )

    upgraded_pin = PIN.rsplit("@", 1)[0] + "@" + "a" * 40
    assert engine("core", "install", "--source", upgraded_pin)["source"] == upgraded_pin
    updated_state = json.loads((project / ".sdd" / "core.json").read_text(encoding="utf-8"))
    assert updated_state["engine"] == f"uvx --from {upgraded_pin} sdd"
    assert next_action()["request"] == start["request"]
    evd_file = project / "wheel-evidence.txt"
    evd_file.write_text("Verified prereq.", encoding="utf-8")

    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(project)
    # Classify pre-authorized DELIVER contract -> verify-authorization passes -> inventory-gaps -> tasks
    inv_step = complete_req(
        "classify-goal",
        "--evidence", evd_file.name,
        "--result", json.dumps({
            "outcome": "DELIVER",
            "context_kind": "feature",
            "contract_path": exit_fx["contract_path"],
            "review_approval_path": exit_fx["review_approval_path"],
            "authorization_path": exit_fx["authorization_path"],
        }),
    )
    assert inv_step["request"]["step_id"].split(":")[-1] == "inventory-gaps"
    complete_req("inventory-gaps", "--evidence", evd_file.name, "--result", '{"outcome":"GAPS_INVENTORIED"}')

    # Next step is Planner (speckit.tasks -> sdd-planner)
    task_request = next_action()["request"]
    assert task_request["role"] == "sdd-planner" and task_request["operation"] == "speckit.tasks"
    state = project / ".sdd" / "workflows" / "runs" / run_id / "state.json"
    checkpoint = state.read_bytes()
    # Stale request_id rejected without mutating checkpoint
    run("uvx", "--from", str(wheel), "sdd", "workflow", "complete", run_id,
        "--request", start["request"]["request_id"], "--status", "completed", "--json",
        cwd=project, env=env, expected=1)
    assert state.read_bytes() == checkpoint

    # Failed step retry increments attempt and generates new request_id
    failure = complete_req("tasks", "--error", "Harness interrupted", status="failed", expected=1)
    assert failure["status"] == "failed"
    assert next_action()["type"] == "resume"
    resumed = engine("workflow", "resume", run_id)["request"]
    assert resumed["request_id"] != task_request["request_id"]
    assert resumed["attempt"] == task_request["attempt"] + 1

    from tests.workflows._exit_fixtures import make_tasks_json

    evidence = project / "task-evidence.txt"
    evidence.write_text("Work packages verified.", encoding="utf-8")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tasks_file = project / tasks_rel
    tasks_file.parent.mkdir(parents=True, exist_ok=True)
    tasks_doc = make_tasks_json(
        [{"task_id": "T001", "task_type": "FEATURE", "description": "Implement retry", "refs": ["FR-001"], "done_when": "test passes"}]
    )
    tasks_file.write_text(json.dumps(tasks_doc, indent=2) + "\n", encoding="utf-8")
    # Exercise by-ID read via built-wheel `sdd core read` and standalone `uv run --no-project contract_check.py read-artifact`
    core_read = engine("core", "read", "--kind", "tasks", "--path", tasks_rel, "--id", "T001")
    assert core_read["valid"] is True and [t["task_id"] for t in core_read["tasks"]] == ["T001"]
    standalone_read = json.loads(
        run(
            "uv", "run", "--no-project", "--python", ">=3.11", "python", "-X", "utf8",
            ".sdd/scripts/python/contract_check.py", "read-artifact",
            "--kind", "tasks", "--path", tasks_rel, "--id", "T001", "--json",
            cwd=project, env=env,
        )
    )
    assert standalone_read["valid"] is True and [t["task_id"] for t in standalone_read["tasks"]] == ["T001"]
    complete_req(
        "tasks", "--output-file", str(evidence), "--evidence", evidence.name,
        "--result", json.dumps({"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"}),
    )
    # QA TASK_REVIEW passes -> Engine deterministically executes assign-tasks and dispatches sdd-implement!
    complete_req("qa-task-review", "--evidence", evidence.name, "--result", '{"outcome":"PASS"}')

    initial_implement = next_action()["request"]
    assert initial_implement["role"] == "sdd-implement" and initial_implement["operation"] == "speckit.implement"
    checkpoint = state.read_bytes()
    # Missing --role/--mode/--role-evidence/--evidence rejected without mutating checkpoint
    run("uvx", "--from", str(wheel), "sdd", "workflow", "complete", run_id,
        "--request", initial_implement["request_id"], "--status", "completed", "--json",
        cwd=project, env=env, expected=1)
    assert state.read_bytes() == checkpoint

    # Exercise controlled field-level update via built-wheel `sdd core update` with active run/request binding!
    patch_file = project / "impl-patch.json"
    patch_file.write_text(
        json.dumps({"mark_task_status": [{"task_id": "T001", "status": "COMPLETED", "append_evidence_refs": ["EVD-999"]}]}),
        encoding="utf-8",
    )
    upd = engine(
        "core", "update",
        "--kind", "tasks",
        "--path", tasks_rel,
        "--actor", "speckit.implement",
        "--role", "sdd-implement",
        "--mode", "EXECUTE",
        "--expected-revision", str(core_read["revision"]),
        "--assigned-task", "T001",
        "--run-id", run_id,
        "--request-id", initial_implement["request_id"],
        "--patch-file", "impl-patch.json",
    )
    assert upd["valid"] is True and upd["revision"] == 2
    patch_file.unlink()
    evd_json_rel = "specs/001-wrong-char-retry/v1/EVD-999.json"
    (project / evd_json_rel).write_text(json.dumps({
        "schema_version": "1.0",
        "evidence_id": "EVD-999",
        "evidence_kind": "REGRESSION_CHECK",
        "subject": {"object_kind": "task", "object_id": "T001", "target_refs": ["FR-001", "T001"]},
        "version_binding": {"product_version": {"version_id": "1.0.0"}, "contract_ref": None, "source_digests": {}},
        "environment": {"os": "Linux", "runtime": "Python 3.12", "deployment_target": "local", "data_profile": "synthetic", "contains_sensitive_data": False},
        "input": {"summary": "wheel fixture", "sample_refs": [], "parameters": {}},
        "method": {"kind": "automated_test", "command_or_steps": "pytest", "reproducible": True},
        "recorded_at": "2026-12-23T00:00:00Z",
        "execution_status": "PASSED",
        "actual_result": {"summary": "passed", "metrics": {}, "artifacts": []},
        "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implement"},
    }), encoding="utf-8")
    complete_req("implement", "--evidence", evd_json_rel, "--result", json.dumps({
        "outcome": "COMPLETE",
        "completed_tasks": ["T001"],
        "product_version": "1.0.0",
        "evidence_records": [evd_json_rel],
    }))
    complete_req("verify-deliverable", "--evidence", evidence.name, "--result", json.dumps(exit_fx["deliverable"]))
    complete_req("converge", "--evidence", evidence.name, "--result", json.dumps(exit_fx["converge"]))
    done = complete_req("handoff-acceptance", "--evidence", exit_fx["state_path"], "--result", json.dumps(exit_fx["handoff"]))
    assert done["status"] == "completed"
    assert next_action()["type"] == "done"
    assert engine("workflow", "definition", run_id)["definition"]["workflow"]["id"] == "sdd"

    # Non-provenance custom gate rejection aborts cleanly
    abort_wf = project / "abort-check.yml"
    abort_wf.write_text(
        'schema_version: "1.0"\n'
        'workflow: {id: abort-check, name: Abort Check, version: "1.0.0"}\n'
        'steps:\n'
        '  - id: review\n'
        '    type: gate\n'
        '    record_decisions: true\n'
        '    message: "Proceed?"\n'
        '    options: [approve, reject]\n'
        '    on_reject: abort\n',
        encoding="utf-8",
    )
    declined = engine("workflow", "run", str(abort_wf))
    run_id = declined["run_id"]
    declined_gid = declined["gate"]["gate_id"]
    rejected = engine(
        "workflow", "resume", run_id,
        "--gate-response", f"{declined_gid}=reject",
        expected=1,
    )
    assert rejected["status"] == "aborted"
    assert next_action()["type"] == "none"
    assert not (project / ".specify").exists()
    assert {name: shutil.which(name, path=env["PATH"]) for name in executables} == before
    assert not bin_dir.exists() or not list(bin_dir.iterdir())


def test_issue87_three_gate_strict_choice_cli_from_wheel(wheel, tmp_path):
    """Cross-process built-wheel test of Issue #87 fail-closed provenance boundaries and cryptographic attestation."""
    from tests.workflows._exit_fixtures import bind_decision_to_gate, create_gate_test_authority, stage_deliver_exit

    project = tmp_path / "project87"
    project.mkdir()
    authority = create_gate_test_authority(tmp_path / "external-human-authority")
    attacker = create_gate_test_authority(tmp_path / "attacker-authority", signer="attacker@example.test")

    env = os.environ.copy()
    for name in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "UV_PROJECT_ENVIRONMENT"):
        env.pop(name, None)
    env.update(
        UV_TOOL_DIR=str(tmp_path / "tools87"),
        UV_TOOL_BIN_DIR=str(tmp_path / "bin87"),
        PYTHONUTF8="1",
    )

    def engine(*args, expected=0, run_env=None):
        return json.loads(
            run(
                "uvx", "--from", str(wheel), "sdd", *args, "--json",
                cwd=project, env=run_env or env, expected=expected,
            )
        )

    def wheel_resume_with_authority(run_id: str, gate_id: str, choice: str, att_rel: str, *, expect_ok: bool = True):
        """Invoke the built wheel's WorkflowEngine in a separate process with the external test trust anchor."""
        script = (
            "import json, sys; from pathlib import Path; "
            "from specify_cli.workflows.engine import WorkflowEngine; "
            "from specify_cli.workflows._commands import _workflow_run_payload; "
            "from specify_cli.workflows.step.gate import GateResponse; "
            "eng = WorkflowEngine(Path.cwd(), allow_gate_prompt=False, gate_trust_anchor=Path(sys.argv[1])); "
            "st = eng.resume(sys.argv[2], gate_response=GateResponse(sys.argv[3], sys.argv[4], source=sys.argv[5])); "
            "print(json.dumps(_workflow_run_payload(st)))"
        )
        out = run(
            "uv", "run", "--no-project", "--with", str(wheel), "python", "-c", script,
            str(authority.trust_anchor), run_id, gate_id, choice, att_rel,
            cwd=project, env=env, expected=0 if expect_ok else 1,
        )
        return json.loads(out) if expect_ok else out

    engine("core", "install", "--source", PIN)
    fx = stage_deliver_exit(project)
    evd = project / "step-evd.txt"
    evd.write_text("ok\n", encoding="utf-8")

    started = engine("workflow", "run", "sdd", "--input", "goal=Build a retry page with prototype")
    run_id = started["run_id"]
    state_file = project / ".sdd" / "workflows" / "runs" / run_id / "state.json"

    def complete_req(expected_step, result_obj):
        act = engine("workflow", "next", run_id)
        assert act["type"] == "request", act
        req = act["request"]
        assert re.sub(r":\d+$", "", req["step_id"]).split(":")[-1] == expected_step
        flags = []
        if req["kind"] == "command":
            flags = [
                "--role", req["role"],
                "--mode", req["mode"],
                "--role-evidence", f"native:{req['role']}:{req['request_id']}",
            ]
        return engine(
            "workflow", "complete", run_id,
            "--request", req["request_id"],
            "--status", "completed",
            "--evidence", evd.name,
            "--result", json.dumps(result_obj),
            *flags,
        )

    # Gate 1: confirm-requirements
    g1 = complete_req(
        "classify-goal",
        {
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": True,
            "requirement_summary": {
                "goal": "Retry wrong characters",
                "scope_included": ["Retry queue"],
                "scope_excluded": ["Cloud sync"],
                "constraints": ["Offline only"],
                "expected_outcome": "Wrong characters can be retried",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    assert g1["status"] == "paused" and g1["gate"]["step_id"].split(":")[-1] == "confirm-requirements"
    assert engine("workflow", "next", run_id)["type"] == "gate"
    assert g1["gate"]["strict_choice"] is True and g1["gate"]["require_provenance"] is True
    assert g1["gate"]["attestation_namespace"] == "sdd-workflow-gate-v1"
    assert g1["gate"]["binding_digest"].startswith("sha256:")
    g1_id = g1["gate"]["gate_id"]
    before_bytes = state_file.read_bytes()

    # Negative 1: self-asserted inline token rejected by built wheel without mutating state.json
    run(
        "uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id,
        "--gate-response", f"{g1_id}=confirm-requirements",
        "--gate-source", f"harness:wheel:native_select:{g1_id}:turn-1",
        "--json",
        cwd=project, env=env, expected=1,
    )
    assert state_file.read_bytes() == before_bytes

    # Negative 2: missing --gate-source rejected without mutating state.json
    run(
        "uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id,
        "--gate-response", f"{g1_id}=confirm-requirements",
        "--json",
        cwd=project, env=env, expected=1,
    )
    assert state_file.read_bytes() == before_bytes

    # Negative 3: unsigned workspace JSON receipt rejected without mutating state.json
    unsigned_rel = "unsigned-receipt-g1.json"
    (project / unsigned_rel).write_text(
        json.dumps({
            "run_id": run_id,
            "gate_id": g1_id,
            "step_id": g1["gate"]["step_id"],
            "choice": "confirm-requirements",
            "channel": "native_select",
            "harness": "wheel-cli",
            "interaction_id": "turn-001",
            "prompt_digest": g1["gate"]["prompt_digest"],
            "binding_digest": g1["gate"]["binding_digest"],
        }),
        encoding="utf-8",
    )
    run(
        "uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id,
        "--gate-response", f"{g1_id}=confirm-requirements",
        "--gate-source", unsigned_rel,
        "--json",
        cwd=project, env=env, expected=1,
    )
    assert state_file.read_bytes() == before_bytes

    # Negative 4: Agent-generated untrusted SSH key signed via real `sdd workflow attest` is rejected on resume
    untrusted_rel = ".sdd/attestations/untrusted-g1.json"
    engine(
        "workflow", "attest", run_id,
        "--gate", g1_id,
        "--choice", "confirm-requirements",
        "--signer", attacker.signer,
        "--key", str(attacker.private_key),
        "--output", untrusted_rel,
    )
    assert state_file.read_bytes() == before_bytes
    run(
        "uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id,
        "--gate-response", f"{g1_id}=confirm-requirements",
        "--gate-source", untrusted_rel,
        "--json",
        cwd=project, env=env, expected=1,
    )
    assert state_file.read_bytes() == before_bytes

    # Negative 5 (POSIX): HOME env spoofing cannot redirect default_gate_trust_anchor()
    if os.name != "nt":
        spoof_home = tmp_path / "spoofed-home"
        spoof_anchor = spoof_home / ".config" / "sdd-workflow" / "gate-allowed-signers"
        spoof_anchor.parent.mkdir(parents=True, exist_ok=True)
        spoof_anchor.write_text(attacker.trust_anchor.read_text(encoding="utf-8"), encoding="utf-8")
        os.chmod(spoof_anchor, 0o600)
        spoof_env = dict(env, HOME=str(spoof_home), XDG_CONFIG_HOME=str(spoof_home / ".config"))
        run(
            "uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id,
            "--gate-response", f"{g1_id}=confirm-requirements",
            "--gate-source", untrusted_rel,
            "--json",
            cwd=project, env=spoof_env, expected=1,
        )
        assert state_file.read_bytes() == before_bytes

        # Negative 6 (POSIX): Driving built-wheel `workflow resume` via real PTY stdin stays PAUSED
        import pty
        import subprocess as sp

        master_fd, slave_fd = pty.openpty()
        try:
            proc = sp.Popen(
                ["uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id],
                cwd=project,
                env=env,
                stdin=slave_fd,
                stdout=sp.PIPE,
                stderr=sp.PIPE,
            )
            os.close(slave_fd)
            slave_fd = -1
            os.write(master_fd, b"confirm-requirements\n")
            proc.communicate(timeout=30)
        finally:
            os.close(master_fd)
            if slave_fd != -1:
                os.close(slave_fd)
        assert engine("workflow", "next", run_id)["gate"]["gate_id"] == g1_id

    # Pause & recovery: bare resume keeps the exact same pending gate
    paused = engine("workflow", "resume", run_id)
    assert paused["status"] == "paused"
    assert engine("workflow", "next", run_id)["gate"]["gate_id"] == g1_id
    before_nl = state_file.read_bytes()

    # Gate 1 attested via real built-wheel `sdd workflow attest` and verified against external trust anchor
    att1_rel = ".sdd/attestations/g1.json"
    att1 = engine(
        "workflow", "attest", run_id,
        "--gate", g1_id,
        "--choice", "confirm-requirements",
        "--signer", authority.signer,
        "--key", str(authority.private_key),
        "--output", att1_rel,
        "--channel", "human_cli",
        "--harness", "human-cli",
    )
    assert att1["prompt_digest"] == g1["gate"]["prompt_digest"]
    assert att1["binding_digest"] == g1["gate"]["binding_digest"]
    assert state_file.read_bytes() == before_nl
    # Natural language choice rejected even with a real signed attestation file
    wheel_resume_with_authority(run_id, g1_id, "没问题，直接开始开发", att1_rel, expect_ok=False)
    assert state_file.read_bytes() == before_nl

    after_g1 = wheel_resume_with_authority(run_id, g1_id, "confirm-requirements", att1_rel)
    assert after_g1["request"]["role"] == "sdd-analyst" and after_g1["request"]["mode"] == "AUTHOR"

    # Author + QA -> Gate 2: review-prototype (freeze only)
    complete_req("specify", {"outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED", "prototype_path": "specs/001-wrong-char-retry/v1/prototype.html"})
    complete_req("qa-checklist-design", {"outcome": "CHECKLIST_READY"})
    complete_req("qa-spec-review", {"outcome": "PASS"})
    g2 = complete_req("qa-checklist-record", {"outcome": "REVIEW_RECORDED"})
    assert g2["status"] == "paused" and g2["gate"]["step_id"].split(":")[-1] == "review-prototype"
    assert "approve-and-authorize" not in g2["gate"]["options"]
    g2_id = g2["gate"]["gate_id"]

    att2_rel = ".sdd/attestations/g2.json"
    engine(
        "workflow", "attest", run_id,
        "--gate", g2_id,
        "--choice", "confirm-prototype",
        "--signer", authority.signer,
        "--key", str(authority.private_key),
        "--output", att2_rel,
    )
    wheel_resume_with_authority(run_id, g2_id, "confirm-prototype", att2_rel)
    bind_decision_to_gate(project, fx["review_approval_path"], g2["gate"], "confirm-prototype", run_id=run_id)
    g3 = complete_req(
        "finalize-review",
        {
            "outcome": "CONTRACT_APPROVED",
            "human_decision_state": "APPROVED",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
        },
    )
    # Gate 3: independent post-freeze delivery authorization
    assert g3["status"] == "paused" and g3["gate"]["step_id"].split(":")[-1] == "authorize-post-freeze-delivery"
    g3_id = g3["gate"]["gate_id"]
    assert g3_id != g2_id != g1_id

    # Stale Gate 2 ID + Gate 2 attestation rejected at Gate 3 without mutating state.json
    before_g3 = state_file.read_bytes()
    wheel_resume_with_authority(run_id, g2_id, "authorize-delivery", att2_rel, expect_ok=False)
    assert state_file.read_bytes() == before_g3

    # Independent explicit delivery authorization attested via built-wheel `sdd workflow attest`
    att3_rel = ".sdd/attestations/g3.json"
    engine(
        "workflow", "attest", run_id,
        "--gate", g3_id,
        "--choice", "authorize-delivery",
        "--signer", authority.signer,
        "--key", str(authority.private_key),
        "--output", att3_rel,
    )
    wheel_resume_with_authority(run_id, g3_id, "authorize-delivery", att3_rel)
    bind_decision_to_gate(project, fx["authorization_path"], g3["gate"], "authorize-delivery", run_id=run_id)
    after_g3 = complete_req("record-post-freeze-authorization", fx["auth"])
    assert after_g3["request"]["role"] == "sdd-qa" and after_g3["request"]["operation"] == "speckit.converge"
