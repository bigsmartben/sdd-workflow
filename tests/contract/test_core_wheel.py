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
SKILLS = {
    f"sdd-{name}" for name in (
        "align", "analyze", "bug", "checklist", "clarify", "cleanup", "constitution", "converge",
        "implement", "refactor", "research", "specify", "tasks",
    )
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
        "contracts/evidence-record.schema.json",
        "contracts/human-decision.schema.json",
        "contracts/requirement-contract.schema.json",
        "contracts/scenario-state.schema.json",
        "contracts/step-outcome.schema.json",
        "contracts/step-request.schema.json",
        "contracts/uat-expectation.schema.json",
    }
    assert {p for p in assets if p.startswith("workflows/")} == {
        "workflows/entry.md", "workflows/sdd/workflow.yml",
    }
    assert {p for p in assets if p.startswith("scripts/")} == {
        f"scripts/python/{name}.py" for name in (
            "check_prerequisites", "cleanup_check", "common", "contract_check", "create_new_feature",
            "refactor_package", "research_evidence", "resolve_template", "setup_tasks"
        )
    }
    assert {p for p in assets if p.startswith("commands/")} == {
        f"commands/{name.removeprefix('sdd-')}.md" for name in SKILLS
    } | {
        f"commands/implement/guides/{guide}.md"
        for guide in ("bugfix", "demo", "feature", "refactor", "research")
    }
    assert {p for p in assets if p.startswith("skills/sdd-init/")} == {
        "skills/sdd-init/SKILL.md", "skills/sdd-init/guard.py", "skills/sdd-init/verify.py",
    }
    assert "templates/agents-template.md" in assets
    assert "templates/acceptance-template.md" in assets
    assert "templates/refactor-template.md" in assets
    assert "templates/uat-template.md" in assets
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
    assert "sdd-constitution" in agents_result["TEMPLATE_CONTENT"]
    align = (project / ".sdd" / "skills" / "sdd-align" / "SKILL.md").read_text(encoding="utf-8")
    command, = re.findall(r"`([^`\n]+align-template --json)`", align)
    result = json.loads(run(*shlex.split(command), cwd=project, env=env))
    assert result["TEMPLATE_CONTENT"] == (REPO / "templates" / "align-template.md").read_text(encoding="utf-8")
    research = (project / ".sdd" / "skills" / "sdd-research" / "SKILL.md").read_text(encoding="utf-8")
    research_cmd, = re.findall(r"`([^`\n]+research-system-template --json)`", research)
    for template_name in ("research-system-template", "research-module-template", "research-tech-template"):
        cmd = research_cmd.replace("research-system-template", template_name)
        resolved = json.loads(run(*shlex.split(cmd), cwd=project, env=env))
        assert resolved["TEMPLATE_CONTENT"] == (
            project / ".sdd" / "templates" / f"{template_name}.md"
        ).read_text(encoding="utf-8")
    assert (project / ".sdd" / "contracts" / "asset-ownership.json").is_file()
    assert "validate-contract" in run(
        "uv", "run", "--no-project", "--python", ">=3.11", "python", "-X", "utf8",
        ".sdd/scripts/python/contract_check.py", "--help", cwd=project, env=env,
    )
    assert not (project / ".sdd" / "templates" / "domain-template.md").exists()
    assert {p.parent.name for p in (project / ".sdd" / "skills").glob("*/SKILL.md")} == SKILLS | {
        "sdd-workflow",
    }
    for guide in ("bugfix", "demo", "feature", "refactor", "research"):
        assert (project / ".sdd" / "skills" / "sdd-implement" / "guides" / f"{guide}.md").is_file()
    assert engine("core", "status")["missing"] == []
    assert engine("version")["source"] == PIN
    start = engine("workflow", "run", "sdd", "--input", "goal=Verify a local delivery")
    run_id = start["run_id"]

    def next_action():
        return engine("workflow", "next", run_id)

    def complete_req(expected_skill_or_step, *args, status="completed", expected=0):
        action = next_action()
        assert action["type"] == "request"
        request = action["request"]
        if expected_skill_or_step.startswith("sdd-"):
            assert request["skill"] == expected_skill_or_step
        else:
            assert re.sub(r":\d+$", "", request["step_id"]).split(":")[-1] == expected_skill_or_step
        return engine("workflow", "complete", run_id, "--request", request["request_id"],
                      "--status", status, *args, expected=expected)

    upgraded_pin = PIN.rsplit("@", 1)[0] + "@" + "a" * 40
    assert engine("core", "install", "--source", upgraded_pin)["source"] == upgraded_pin
    updated_state = json.loads((project / ".sdd" / "core.json").read_text(encoding="utf-8"))
    assert updated_state["engine"] == f"uvx --from {upgraded_pin} sdd"
    assert next_action()["request"] == start["request"]
    evd_file = project / "wheel-evidence.txt"
    evd_file.write_text("Verified prereq.", encoding="utf-8")
    complete_req("classify-goal", "--evidence", evd_file.name, "--result", '{"outcome":"DELIVER","context_kind":"feature"}')
    first_gate = complete_req("verify-authorization", "--evidence", evd_file.name,
                              "--result", '{"outcome":"NEEDS_AUTHORIZATION"}')
    assert first_gate["gate"]["step_id"].split(":")[-1] == "authorize-delivery"
    assert next_action()["type"] == "gate"
    from tests.workflows._exit_fixtures import stage_deliver_exit

    exit_fx = stage_deliver_exit(project)
    engine("workflow", "resume", run_id, "--gate-response", f"{first_gate['gate']['gate_id']}=approve")
    complete_req("record-authorization", "--evidence", evd_file.name, "--result", json.dumps(exit_fx["auth"]))
    complete_req("inventory-gaps", "--evidence", evd_file.name, "--result", '{"outcome":"GAPS_INVENTORIED"}')
    assert next_action()["request"]["skill"] == "sdd-tasks"
    state = project / ".sdd" / "workflows" / "runs" / run_id / "state.json"
    checkpoint = state.read_bytes()
    run("uvx", "--from", str(wheel), "sdd", "workflow", "complete", run_id,
        "--request", start["request"]["request_id"], "--status", "completed", "--json",
        cwd=project, env=env, expected=1)
    assert state.read_bytes() == checkpoint
    task_request = next_action()["request"]
    failure = complete_req("sdd-tasks", "--error", "Harness interrupted",
                           status="failed", expected=1)
    assert failure["status"] == "failed"
    assert next_action()["type"] == "resume"
    resumed = engine("workflow", "resume", run_id)["request"]
    assert resumed["request_id"] != task_request["request_id"]
    assert resumed["attempt"] == task_request["attempt"] + 1
    evidence = project / "task-evidence.txt"
    evidence.write_text("Work packages verified.", encoding="utf-8")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.md"
    tasks_file = project / tasks_rel
    tasks_file.parent.mkdir(parents=True, exist_ok=True)
    tasks_file.write_text("# Tasks\n\n## Tasks\n\n- [ ] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes\n", encoding="utf-8")
    complete_req("sdd-tasks", "--output-file", str(evidence), "--evidence", evidence.name,
                 "--result", '{"outcome":"TASKS_READY"}')
    assign_res = {
        "outcome": "TASKS_ASSIGNED",
        "tasks_path": tasks_rel,
        "assigned_tasks": ["T001"],
        "excluded_tasks": [],
        "work_kind": "DELIVER",
    }
    complete_req("assign-tasks", "--evidence", evidence.name, "--result", json.dumps(assign_res))
    initial_implement = next_action()["request"]
    checkpoint = state.read_bytes()
    run("uvx", "--from", str(wheel), "sdd", "workflow", "complete", run_id,
        "--request", initial_implement["request_id"], "--status", "completed", "--json",
        cwd=project, env=env, expected=1)
    assert state.read_bytes() == checkpoint
    paused = complete_req("sdd-implement", "--evidence", evidence.name, "--result", json.dumps({
        "outcome": "NEEDS_DECISION",
        "question": "Proceed despite unchecked checklist items?",
        "options": ["approve", "reject"],
    }))
    gate_id = paused["gate"]["gate_id"]
    approved = engine("workflow", "resume", run_id, "--gate-response", f"{gate_id}=approve")
    assert next_action()["request"] == approved["request"]
    assert 'Recorded decision: "approve"' in approved["request"]["args"]
    tasks_file.write_text("# Tasks\n\n## Tasks\n\n- [X] T001 [FEATURE] Implement retry | Refs: FR-001 | Depends: none | Done when: test passes\n", encoding="utf-8")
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
    complete_req("sdd-implement", "--evidence", evd_json_rel, "--result", json.dumps({
        "outcome": "COMPLETE",
        "completed_tasks": ["T001"],
        "product_version": "1.0.0",
        "evidence_records": [evd_json_rel],
    }))
    complete_req("verify-deliverable", "--evidence", evidence.name, "--result", json.dumps(exit_fx["deliverable"]))
    complete_req("sdd-converge", "--evidence", evidence.name, "--result", json.dumps(exit_fx["converge"]))
    complete_req("handoff-acceptance", "--evidence", exit_fx["state_path"], "--result", json.dumps(exit_fx["handoff"]))
    assert complete_req(
        "evaluate-cycle", "--evidence", evidence.name,
        "--result", '{"outcome":"READY_FOR_ACCEPTANCE","round":1,"progress":{"step":"done"}}',
    )["status"] == "completed"
    assert next_action()["type"] == "done"
    assert engine("workflow", "definition", run_id)["definition"]["workflow"]["id"] == "sdd"

    declined = engine("workflow", "run", "sdd", "--input", "goal=Decline this feature")
    run_id = declined["run_id"]
    engine("workflow", "complete", run_id, "--request", declined["request"]["request_id"],
           "--status", "completed", "--evidence", evd_file.name,
           "--result", '{"outcome":"DELIVER","context_kind":"feature"}')
    declined_gate = engine(
        "workflow", "complete", run_id, "--request", next_action()["request"]["request_id"],
        "--status", "completed", "--evidence", evd_file.name,
        "--result", '{"outcome":"NEEDS_AUTHORIZATION"}',
    )
    rejected = engine("workflow", "resume", run_id, "--gate-response",
                      f"{declined_gate['gate']['gate_id']}=reject", expected=1)
    assert rejected["status"] == "aborted"
    assert next_action()["type"] == "none"
    assert not (project / ".specify").exists()
    assert {name: shutil.which(name, path=env["PATH"]) for name in executables} == before
    assert not bin_dir.exists() or not list(bin_dir.iterdir())
