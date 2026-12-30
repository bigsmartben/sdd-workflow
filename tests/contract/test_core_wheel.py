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
PREFIX = "sdd_workflow/"
PIN = "git+https://github.com/bigsmartben/sdd-workflow@0123456789012345678901234567890123456789"
COMMANDS = {
    "analyze", "bug", "converge", "govern", "implement",
    "refactor", "research", "specify", "tasks",
}
ROLES = {
    "sdd-analyst", "sdd-architect", "sdd-implementer", "sdd-planner", "sdd-qa",
}

pytestmark = pytest.mark.skipif(
    os.environ.get("SDD_TEST_WHEEL") != "1",
    reason="Set SDD_TEST_WHEEL=1 to build and run the wheel through uvx",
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
    built = os.environ.get("SDD_TEST_WHEEL_PATH")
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
    assert dict(config["console_scripts"]) == {"sdd": "sdd_workflow:main"}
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
        "contracts/acceptance-ledger.schema.json",
        "contracts/domain-rules.json",
        "contracts/domain-rules.schema.json",
        "contracts/evidence-record.schema.json",
        "contracts/governance.schema.json",
        "contracts/human-decision.schema.json",
        "contracts/requirement-contract.schema.json",
        "contracts/roles.json",
        "contracts/scenario-state.schema.json",
        "contracts/step-outcome.schema.json",
        "contracts/step-request.schema.json",
        "contracts/tasks.schema.json",
        "contracts/uat-expectation.schema.json",
        "contracts/work-package.schema.json",
    }
    assert {p for p in assets if p.startswith("workflows/")} == {
        "workflows/entry.md", "workflows/sdd/workflow.yml",
    }
    assert {p for p in assets if p.startswith("scripts/")} == {
        f"scripts/python/{name}.py" for name in (
            "check_prerequisites", "cleanup_check", "common", "contract_check", "create_new_feature",
            "data_contracts", "research_evidence", "resolve_template", "sdd_evidence", "sdd_impact",
            "sdd_reports", "setup_tasks"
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
        "skills/sdd-init/guard.py",
        "skills/sdd-init/instances.py",
        "skills/sdd-init/verify.py",
    }
    assert "templates/agents-template.md" in assets
    for json_tpl in (
        "acceptance-template.json",
        "bug-template.json",
        "explore-template.json",
        "governance-template.json",
        "refactor-template.json",
        "research-template.json",
        "spec-template.json",
        "tasks-template.json",
        "uat-template.json",
    ):
        assert f"templates/{json_tpl}" in assets, json_tpl
    for retired_tpl in (
        "acceptance-template.md",
        "checklist-template.md",
        "constitution-template.md",
        "refactor-template.md",
        "research-system-template.md",
        "research-subsystem-template.md",
        "research-component-template.md",
        "research-module-template.md",
        "research-tech-template.md",
        "spec-template.md",
        "tasks-template.md",
        "uat-template.md",
        "quickstart-template.md",
    ):
        assert f"templates/{retired_tpl}" not in assets, retired_tpl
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
    assert not (global_skills / "sdd-init/adapt_roles.py").exists()
    assert (global_skills / "sdd-init/instances.py").is_file()
    assert (global_skills / "sdd-init/verify.py").is_file()
    assert (global_skills / "sdd-init/guard.py").is_file()

    def engine(*args, expected=0):
        return json.loads(run("uvx", "--from", str(wheel), "sdd", *args, "--json",
                              cwd=project, env=env, expected=expected))

    assert engine("core", "install", "--source", PIN)["script"] == "py"
    assert not (project / "AGENTS.md").exists()
    helper = global_skills / "sdd-init/instances.py"
    preview = json.loads(run(
        "uv", "run", "--no-project", "--with", str(wheel), "python", "-I", str(helper),
        "plan", "--client", "codex", "--tier", "flagship=primary", "--tier", "standard=main",
        "--inventory", '{"primary":["high","xhigh"],"main":["high"]}', cwd=project, env=env,
    ))
    assert set(preview["instances"]["roles"]) == ROLES
    assert not (project / ".codex").exists()
    core_state = json.loads((project / ".sdd" / "core.json").read_text(encoding="utf-8"))
    assert core_state["engine"] == f"uvx --from {PIN} sdd"
    assert "core sync-index --json" in init_skill
    sync_out = engine("core", "sync-index")
    assert sync_out["ok"] and sync_out["changed"]
    assert not engine("core", "sync-index")["changed"]
    agents_cmd = (
        'uv run --no-project --python ">=3.11" python -X utf8 '
        ".sdd/scripts/python/resolve_template.py agents-template --json"
    )
    agents_result = json.loads(run(*shlex.split(agents_cmd), cwd=project, env=env))
    assert agents_result["TEMPLATE_CONTENT"] == (
        project / ".sdd" / "templates" / "agents-template.md"
    ).read_text(encoding="utf-8")
    assert "__SDD_COMMAND_" not in agents_result["TEMPLATE_CONTENT"]
    assert "sdd-architect" in agents_result["TEMPLATE_CONTENT"]
    assert "sdd-tasks" not in agents_result["TEMPLATE_CONTENT"]
    assert "sdd-cleanup" not in agents_result["TEMPLATE_CONTENT"]
    govern = (project / ".sdd" / "commands" / "govern.md").read_text(encoding="utf-8")
    command, = re.findall(r"`([^`\n]+governance-template --json)`", govern)
    result = json.loads(run(*shlex.split(command), cwd=project, env=env))
    assert result["TEMPLATE_CONTENT"] == (REPO / "templates" / "governance-template.json").read_text(encoding="utf-8")
    research = (project / ".sdd" / "commands" / "research.md").read_text(encoding="utf-8")
    research_cmd, = re.findall(r"`([^`\n]+research-template --json)`", research)
    for template_name in ("research-template", "explore-template"):
        cmd = research_cmd.replace("research-template", template_name)
        resolved = json.loads(run(*shlex.split(cmd), cwd=project, env=env))
        assert resolved["TEMPLATE_CONTENT"] == (
            project / ".sdd" / "templates" / f"{template_name}.json"
        ).read_text(encoding="utf-8")
    assert (project / ".sdd" / "contracts" / "roles.json").is_file()
    assert not (project / ".sdd" / "contracts" / "asset-ownership.json").exists()
    assert "validate-contract" in run(
        "uv", "run", "--no-project", "--python", ">=3.11", "python", "-X", "utf8",
        ".sdd/scripts/python/contract_check.py", "--help", cwd=project, env=env,
    )
    assert not (project / ".sdd" / "templates" / "domain-template.md").exists()
    assert not (project / ".sdd" / "skills").exists()
    assert {p.parent.name for p in (project / ".agents" / "skills").glob("*/SKILL.md")} == {"sdd-workflow"}
    assert {p.stem for p in (project / ".sdd" / "roles").glob("*.md")} == ROLES
    assert {p.stem for p in (project / ".sdd" / "commands").glob("*.md")} == COMMANDS
    for guide in ("bugfix", "demo", "feature", "refactor", "research"):
        assert (project / ".sdd" / "commands" / "implement" / "guides" / f"{guide}.md").is_file()
    assert engine("core", "status")["missing"] == []
    assert engine("version")["source"] == PIN

    # Exercise built-wheel evidence CLI (`collect-evidence`, `verify-evidence`, `impact`)
    (project / "wheel_test_asset.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    (project / "wheel_src.py").write_text("VALUE = 1\n", encoding="utf-8")
    (project / "wheel_report.json").write_text('{"cases":[{"test_id":"wheel.ok","status":"PASSED"}]}\n', encoding="utf-8")
    (project / "wheel_ev_spec.json").write_text(
        json.dumps({
            "product_version": "1.0.0",
            "format": "test-json",
            "report_path": "wheel_report.json",
            "entrypoint": "pytest",
            "environment": {
                "os": "Linux",
                "runtime": "Python 3.12",
                "deployment_target": "local",
                "data_profile": "synthetic",
                "contains_sensitive_data": False,
            },
            "cases": [{
                "test_id": "wheel.ok",
                "layer": "UNIT",
                "asset_path": "wheel_test_asset.py",
                "inputs": ["wheel_src.py"],
                "condition_refs": ["FR-001"],
            }],
            "evidence_records": ["evidence/implement/EVD-801.json"],
            "changed_paths": [],
        }),
        encoding="utf-8",
    )
    collected_ev = engine(
        "core", "collect-evidence", "--spec", "wheel_ev_spec.json", "--output", "evidence/implement/EVD-801.json",
    )
    assert collected_ev["valid"] is True and collected_ev["execution_status"] == "PASSED"
    verified_ev = engine("core", "verify-evidence", "--spec", "wheel_ev_spec.json")
    assert verified_ev["valid"] is True and verified_ev["reusable"] == ["wheel.ok"]
    impact_ev = engine("core", "impact", "--spec", "wheel_ev_spec.json")
    assert impact_ev["valid"] is True and impact_ev["full_regression"] is False
    for cleanup_name in ("wheel_test_asset.py", "wheel_src.py", "wheel_report.json", "wheel_ev_spec.json"):
        (project / cleanup_name).unlink()

    from tests.governance import ratify

    ratify(project)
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
            role_flags = ["--role", request["role"], "--mode", request["mode"]]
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
    # Classify pre-authorized DELIVER contract -> verify-authorization passes -> tasks
    task_step = complete_req(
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
    assert task_step["request"]["step_id"].split(":")[-1] == "tasks"

    # Next step is Planner (sdd.tasks -> sdd-planner)
    task_request = next_action()["request"]
    assert task_request["role"] == "sdd-planner" and task_request["operation"] == "sdd.tasks"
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

    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    evidence = project / "task-evidence.txt"
    evidence.write_text("Work packages verified.", encoding="utf-8")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tasks_file = project / tasks_rel
    tasks_file.parent.mkdir(parents=True, exist_ok=True)
    tasks_doc = make_deliver_exit_tasks_json()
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
    # QA TASK_REVIEW passes -> Engine deterministically executes assign-tasks and dispatches sdd-implementer!
    complete_req("qa-task-review", "--evidence", evidence.name, "--result", '{"outcome":"PASS"}')

    initial_implement = next_action()["request"]
    assert initial_implement["role"] == "sdd-implementer" and initial_implement["operation"] == "sdd.implement"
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
        "--actor", "sdd.implement",
        "--role", "sdd-implementer",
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
        "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implementer"},
    }), encoding="utf-8")
    complete_req("implement", "--evidence", evd_json_rel, "--result", json.dumps({
        "outcome": "COMPLETE",
        "completed_tasks": ["T001"],
        "product_version": "1.0.0",
        "evidence_records": [evd_json_rel],
    }))
    exit_state = json.loads((project / exit_fx["state_path"]).read_text(encoding="utf-8"))
    done = complete_req("converge", "--evidence", exit_fx["state_path"], "--result", json.dumps({
        **exit_fx["converge"],
        "product_version": "1.0.0",
        "test_reports": exit_state["test_reports"],
        "evidence_records": exit_state["evidence_records"],
        "required_verifications": exit_state["domain_result"]["required_verifications"],
    }))
    assert done["status"] == "completed"
    assert (project / "evidence/state/deliver-exit.json").is_file()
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
    """Cross-process built-wheel test of Engine-native three-gate strict-choice persistence and stripped security theater."""
    import hashlib as _hashlib

    from tests.test_issue91_domain_rules_and_coverage import _catalog, _make_domain_coverage_items

    project = tmp_path / "project87"
    project.mkdir()

    env = os.environ.copy()
    for name in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "UV_PROJECT_ENVIRONMENT"):
        env.pop(name, None)
    env.update(
        UV_TOOL_DIR=str(tmp_path / "tools87"),
        UV_TOOL_BIN_DIR=str(tmp_path / "bin87"),
        PYTHONUTF8="1",
    )

    def engine(*args, expected=0):
        return json.loads(
            run(
                "uvx", "--from", str(wheel), "sdd", *args, "--json",
                cwd=project, env=env, expected=expected,
            )
        )

    engine("core", "install", "--source", PIN)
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
        flags = ["--role", req["role"], "--mode", req["mode"]] if req["kind"] == "command" else []
        return engine(
            "workflow", "complete", run_id,
            "--request", req["request_id"],
            "--status", "completed",
            "--evidence", evd.name,
            "--result", json.dumps(result_obj),
            *flags,
        )

    initial = complete_req(
        "classify-goal",
        {
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": True,
            "scope_included": ["Retry queue"],
            "scope_excluded": ["Cloud sync"],
            "summary": "Retry wrong characters offline",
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
    assert initial["request"]["step_id"] == "initial-governance-proposal"
    candidate = json.loads((project / ".sdd/governance.json").read_bytes())
    candidate["delivery_phase"]["compatibility_baseline"] = "v2.0.0"
    approval = complete_req("initial-governance-proposal", {
        "outcome": "PROPOSAL_READY", "candidate": candidate, "target_version": candidate["version"],
    })
    assert "v2.0.0" in approval["gate"]["message"]
    apply_req = engine("workflow", "resume", run_id, "--gate-response",
                       approval["gate"]["gate_id"] + "=approve-governance")["request"]
    engine("core", "update", "--kind", "governance", "--path", ".sdd/governance.json",
           "--actor", "sdd.govern", "--mode", "APPLY", "--run-id", run_id, "--request-id", apply_req["request_id"],
           "--expected-digest", "sha256:" + _hashlib.sha256((project / ".sdd/governance.json").read_bytes()).hexdigest(),
           "--patch", json.dumps(candidate))
    g1 = complete_req("apply-initial-governance", {"outcome": "RATIFIED"})
    assert g1["status"] == "paused" and g1["gate"]["step_id"].split(":")[-1] == "confirm-requirements"
    assert engine("workflow", "next", run_id)["type"] == "gate"
    assert g1["gate"]["strict_choice"] is True
    assert "require_provenance" not in g1["gate"]
    assert "attestation_namespace" not in g1["gate"]
    g1_id = g1["gate"]["gate_id"]
    before_bytes = state_file.read_bytes()

    # Negative 1: retired --gate-source flag is rejected by built wheel
    run(
        "uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id,
        "--gate-response", f"{g1_id}=confirm-requirements",
        "--gate-source", "harness:wheel:native_select:g1:turn-1",
        "--json",
        cwd=project, env=env, expected=2,
    )
    assert state_file.read_bytes() == before_bytes

    # Negative 2: retired `sdd workflow attest` command is rejected by built wheel
    run(
        "uvx", "--from", str(wheel), "sdd", "workflow", "attest", run_id,
        "--gate", g1_id, "--choice", "confirm-requirements",
        cwd=project, env=env, expected=2,
    )
    assert state_file.read_bytes() == before_bytes

    # Negative 3: natural language choice rejected on strict_choice gate without mutating state
    run(
        "uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id,
        "--gate-response", f"{g1_id}=没问题，直接开始开发",
        "--json",
        cwd=project, env=env, expected=1,
    )
    assert state_file.read_bytes() == before_bytes

    # Negative 4: bare resume keeps the exact same pending gate
    paused = engine("workflow", "resume", run_id)
    assert paused["status"] == "paused"
    assert engine("workflow", "next", run_id)["gate"]["gate_id"] == g1_id

    # Settle Gate 1 -> Engine records REQUIREMENT_CONFIRMATION DEC and routes to sdd-architect govern-propose
    after_g1 = engine("workflow", "resume", run_id, "--gate-response", f"{g1_id}=confirm-requirements")
    assert after_g1["request"]["role"] == "sdd-architect" and after_g1["request"]["operation"] == "sdd.govern"
    assert after_g1["request"]["mode"] == "PROPOSE"
    dec_files = sorted((project / "decisions").glob("DEC-*.json"))
    assert len(dec_files) == 2
    d1 = json.loads(dec_files[1].read_text(encoding="utf-8"))
    assert d1["decision_kind"] == "REQUIREMENT_CONFIRMATION" and d1["source"]["gate_id"] == g1_id

    after_gov = complete_req("govern-propose", {"outcome": "NO_ARCHITECTURAL_CHANGE"})
    assert after_gov["request"]["role"] == "sdd-analyst" and after_gov["request"]["mode"] == "AUTHOR"

    # Author + QA -> Gate 2: review-prototype (Engine freezes contract.json -> APPROVED & writes REVIEW_APPROVAL DEC)
    cat = _catalog()
    web_dom = next(d for d in cat["domains"] if d["domain_id"] == "DOM-WEB-UI")
    c_rel = "specs/001-wrong-char-retry/v1/contract.json"
    u_rel = "specs/001-wrong-char-retry/v1/uat.json"
    p_rel = "specs/001-wrong-char-retry/v1/prototype.html"
    (project / p_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / p_rel).write_text(
        '<!doctype html><html><body><button data-spec-ref="retry-entry">Retry</button></body></html>\n',
        encoding="utf-8",
    )
    uat_doc = {
        "schema_version": "1.0",
        "artifact": "uat-expectation",
        "contract_id": "wrong-char-retry",
        "contract_revision": "v1",
        "scenarios": [
            {
                "uat_id": "UAT-001",
                "title": "Retry wrong chars",
                "role": "User",
                "preconditions": ["Practice round done"],
                "actions": ["Click retry entry"],
                "expected_results": ["Wrong chars retried"],
                "pass_criteria": ["Only wrong chars appear"],
                "requirement_refs": ["FR-001"],
                "prototype_refs": ["retry-entry"],
            }
        ],
    }
    (project / u_rel).write_text(json.dumps(uat_doc, indent=2) + "\n", encoding="utf-8")
    p_dig = "sha256:" + _hashlib.sha256((project / p_rel).read_bytes()).hexdigest()
    u_dig = "sha256:" + _hashlib.sha256((project / u_rel).read_bytes()).hexdigest()
    draft_contract = {
        "schema_version": "2.0",
        "artifact": "requirement-contract",
        "contract_id": "wrong-char-retry",
        "revision": "v1",
        "title": "Retry wrong characters",
        "lifecycle_state": "DRAFT",
        "mode": "CREATE",
        "domain_rules_version": cat["rules_version"],
        "requirement_types": ["FEATURE", "PROTOTYPE"],
        "summary": {
            "background": "Users want to retry wrong characters.",
            "goal": "Retry wrong characters",
            "current_problem": "No isolated retry queue.",
            "scope_included": ["Retry queue"],
            "scope_excluded": ["Cloud sync"],
            "constraints": ["Offline only"],
            "expected_outcome": "Wrong characters can be retried",
            "open_items": [],
            "version_basis": "v1",
        },
        "scope_items": [
            {
                "scope_id": "SCOPE-001",
                "summary": "Retry queue",
                "source": "user_goal",
                "status": "INCLUDED",
                "requirement_types": ["FEATURE", "PROTOTYPE"],
                "domain_ids": ["DOM-WEB-UI"],
            }
        ],
        "delivery_obligations": [
            {
                "obligation_id": "OBL-001",
                "kind": "FEATURE",
                "summary": "Deliver wrong-character retry UI",
                "preconditions": [],
                "acceptance_criteria": ["Only wrong chars appear"],
                "verification_layers": ["UNIT", "INTEGRATION", "DELIVERABLE"],
                "target_refs": ["US1", "FR-001", "SC-001", "UAT-001", "retry-entry"],
                "scope_refs": ["SCOPE-001"],
                "domain_ids": ["DOM-WEB-UI"],
                "status": "UNCONDITIONAL",
            }
        ],
        "domain_assessments": [
            {
                "domain_id": "DOM-WEB-UI",
                "rules_version": cat["rules_version"],
                "scope_refs": ["SCOPE-001"],
                "applicability": "APPLICABLE",
                "rationale": "Interactive retry button UI.",
                "rule_bindings": [
                    {
                        "rule_id": r["rule_id"],
                        "severity": r["severity"],
                        "applicability": "APPLICABLE",
                        "basis": f"Bound to FR-001 and UAT-001 ({r['title']}).",
                        "target_refs": ["FR-001", "UAT-001"],
                    }
                    for r in web_dom["rules"]
                    if r["severity"] == "REQUIRED"
                ],
            }
        ],
        "cross_domain_conditions": [],
        "open_decisions": [],
        "prototype": {
            "applicability": "REQUIRED",
            "path": p_rel,
            "scope": "Retry entry UI",
            "design_basis": "Interactive button and states.",
            "anchors": [{"anchor": "retry-entry", "requirement_refs": ["FR-001"], "behavior": "Starts retry"}],
        },
        "uat": {"applicability": "REQUIRED", "path": u_rel},
        "stories": [
            {"story_id": "US1", "title": "Retry", "priority": "P1", "narrative": "As a user I retry mistakes.", "user_visible": True}
        ],
        "requirements": [
            {"req_id": "FR-001", "statement": "Retry wrong characters.", "story_refs": ["US1"], "domain_ids": ["DOM-WEB-UI"], "verification_layers": ["UNIT", "INTEGRATION", "DELIVERABLE"], "verifiable_condition": "Tests pass."}
        ],
        "success_criteria": [{"sc_id": "SC-001", "statement": "Only wrong chars appear.", "requirement_refs": ["FR-001"]}],
        "entities": [],
        "edge_cases": ["Zero wrong characters hides entry."],
        "assumptions": [],
        "clarifications": [],
        "retired_ids": [],
        "content_digests": {u_rel: u_dig, p_rel: p_dig},
    }
    (project / c_rel).write_text(json.dumps(draft_contract, indent=2) + "\n", encoding="utf-8")
    c_dig = "sha256:" + _hashlib.sha256((project / c_rel).read_bytes()).hexdigest()

    complete_req(
        "specify",
        {
            "outcome": "DRAFT_READY",
            "contract_path": c_rel,
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "uat_path": u_rel,
            "prototype_applicability": "REQUIRED",
            "prototype_path": p_rel,
            "scope_included": ["Retry queue"],
            "scope_excluded": ["Cloud sync"],
        },
    )
    g2 = complete_req(
        "qa-spec-review",
        {
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": cat["rules_version"],
                "target_digest": c_dig,
                "target_revision": "v1",
                "confirmed_gate_id": g1_id,
                "independent_domains": ["DOM-WEB-UI"],
                "coverage_items": _make_domain_coverage_items(
                    ["DOM-WEB-UI"], scope_ids=["SCOPE-001"], obligation_ids=["OBL-001"]
                ),
                "critical_open_count": 0,
                "unresolved_conflicts": [],
            },
        },
    )
    assert g2["status"] == "paused" and g2["gate"]["step_id"].split(":")[-1] == "review-prototype"
    assert "approve-and-authorize" not in g2["gate"]["options"]
    g2_id = g2["gate"]["gate_id"]

    # Settle Gate 2 -> Engine freezes contract.json to APPROVED and writes REVIEW_APPROVAL DEC, then opens Gate 3
    g3 = engine("workflow", "resume", run_id, "--gate-response", f"{g2_id}=confirm-prototype")
    assert json.loads((project / c_rel).read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"
    assert g3["status"] == "paused" and g3["gate"]["step_id"].split(":")[-1] == "authorize-delivery"
    g3_id = g3["gate"]["gate_id"]
    assert g3_id != g2_id != g1_id

    # Negative 5: stale Gate 2 ID rejected at Gate 3 without mutating state.json
    before_g3 = state_file.read_bytes()
    run(
        "uvx", "--from", str(wheel), "sdd", "workflow", "resume", run_id,
        "--gate-response", f"{g2_id}=authorize-delivery",
        "--json",
        cwd=project, env=env, expected=1,
    )
    assert state_file.read_bytes() == before_g3

    # Settle Gate 3 -> Engine writes DELIVERY_AUTHORIZATION DEC and dispatches sdd-planner sdd.tasks
    after_g3 = engine("workflow", "resume", run_id, "--gate-response", f"{g3_id}=authorize-delivery")
    assert after_g3["request"]["role"] == "sdd-planner" and after_g3["request"]["operation"] == "sdd.tasks"
    decs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((project / "decisions").glob("DEC-*.json"))]
    assert {d["decision_kind"] for d in decs} == {"GOVERNANCE_DECISION", "REQUIREMENT_CONFIRMATION", "REVIEW_APPROVAL", "DELIVERY_AUTHORIZATION"}
