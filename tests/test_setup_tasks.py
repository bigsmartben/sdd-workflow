"""Test Python task setup and its frozen contract inputs."""

from pathlib import Path
import json

import pytest

from sdd_workflow.core.install import core_install
from tests.script_helpers import (
    PROJECT_ROOT,
    clean_env,
    install_scripts,
    json_stdout,
    make_repo,
    py_cmd,
    run,
    write_feature_json,
    write_sample_json_contract,
)

SCRIPT = "setup-tasks"


@pytest.fixture
def repo(tmp_path):
    project = make_repo(tmp_path, "project [v1]")
    install_scripts(project, SCRIPT)
    write_feature_json(project)
    feature = project / "specs" / "001-my-feature"
    write_sample_json_contract(feature, applicability="REQUIRED")
    template = project / ".sdd" / "templates" / "tasks-template.json"
    template.parent.mkdir(exist_ok=True)
    template.write_bytes((PROJECT_ROOT / "templates" / "tasks-template.json").read_bytes())
    return project


def invoke(repo, *args, env=None):
    return run(py_cmd(repo, SCRIPT, *args), repo, env)


@pytest.mark.parametrize("use_override", [False, True])
@pytest.mark.parametrize("feature_env", [False, True])
def test_resolves_and_returns_template_without_changing_frozen_files(repo, use_override, feature_env):
    feature = repo / "specs" / "001-my-feature"
    write_sample_json_contract(feature, applicability="REQUIRED", with_tasks=True)
    before = {path: path.read_bytes() for path in feature.iterdir()}
    directory = repo / ".sdd" / "templates"
    for legacy in ("extensions", "presets"):
        ignored = repo / ".sdd" / legacy / "sample" / "templates" / "tasks-template.json"
        ignored.parent.mkdir(parents=True)
        ignored.write_text('{"ignored": true}\n', encoding="utf-8")
    if use_override:
        directory /= "overrides"
        directory.mkdir()
        custom = json.loads((PROJECT_ROOT / "templates" / "tasks-template.json").read_text(encoding="utf-8"))
        custom["phases"][0]["title"] = "自定义任务阶段"
        (directory / "tasks-template.json").write_bytes((json.dumps(custom, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    env = {**clean_env(), "PYTHONIOENCODING": "cp1252"}
    if feature_env:
        (repo / ".sdd" / "feature.json").unlink()
        env["SDD_FEATURE_DIRECTORY"] = "specs/001-my-feature"

    result = invoke(repo, "--json", env=env)

    assert result.returncode == 0, result.stderr
    payload = json_stdout(result)
    template = directory / "tasks-template.json"
    assert Path(payload["FEATURE_DIR"]) == feature
    assert Path(payload["TASKS_TEMPLATE"]) == template
    assert Path(payload["TASKS"]) == feature / "tasks.json"
    assert payload["TASKS_TEMPLATE_CONTENT"] == template.read_bytes().decode("utf-8")
    assert payload["AVAILABLE_DOCS"] == ["contract.json", "prototype.html", "uat.json"]
    assert {path: path.read_bytes() for path in feature.iterdir()} == before


def test_replanning_setup_preserves_existing_research_and_selection(repo):
    feature = repo / "specs" / "001-my-feature"
    research = feature / "research"
    research.mkdir()
    (research / "cmp-export.md").write_text("T008: limit exceeded", encoding="utf-8")
    write_sample_json_contract(feature, applicability="REQUIRED", with_tasks=True)
    before = {p: p.read_bytes() for p in feature.rglob("*") if p.is_file()}
    for _ in range(2):
        result = invoke(repo, "--json")
        assert result.returncode == 0, result.stderr
        assert json_stdout(result)["AVAILABLE_DOCS"] == ["contract.json", "prototype.html", "uat.json"]
        assert {p: p.read_bytes() for p in feature.rglob("*") if p.is_file()} == before


def test_installed_script_emits_stock_template_including_uat(tmp_path):
    core_install(tmp_path, source="git+https://github.com/bigsmartben/sdd-workflow@2.0.0")
    from tests.governance import ratify

    ratify(tmp_path)
    created = run(py_cmd(tmp_path, "create-new-feature", "--json", "User authentication"), tmp_path)
    assert created.returncode == 0, created.stderr
    spec = Path(json_stdout(created)["SPEC_FILE"])
    assert spec.name == "contract.json"
    feature = spec.parent
    (feature / "prototype.html").write_text(
        '<!doctype html><html lang="en"><body><main data-spec-ref="main-view">Auth</main></body></html>\n',
        encoding="utf-8",
    )
    uat_doc = json.loads((tmp_path / ".sdd" / "templates" / "uat-template.json").read_text(encoding="utf-8"))
    (feature / "uat.json").write_text(json.dumps(uat_doc, indent=2) + "\n", encoding="utf-8")

    # create-new-feature copies the template with prototype.applicability=PENDING. Specify must make the decision.
    pending = invoke(tmp_path, "--json")
    assert pending.returncode == 1
    assert "Applicability" in pending.stderr or "PENDING" in pending.stderr or "applicability" in pending.stderr
    contract_doc = json.loads(spec.read_text(encoding="utf-8"))
    contract_doc["prototype"] = {
        "applicability": "REQUIRED",
        "path": f"specs/{feature.name}/prototype.html",
        "anchors": [{"anchor": "main-view", "requirement_refs": ["FR-001"], "behavior": "Auth view"}],
    }
    contract_doc["uat"]["path"] = f"specs/{feature.name}/uat.json"
    spec.write_text(json.dumps(contract_doc, indent=2) + "\n", encoding="utf-8")
    result = invoke(tmp_path, "--json")

    assert result.returncode == 0, result.stderr
    expected = (tmp_path / ".sdd" / "templates" / "tasks-template.json").read_bytes().decode("utf-8")
    parsed_tpl = json.loads(expected)
    assert parsed_tpl["schema_version"] == "1.0"
    assert parsed_tpl["artifact"] == "tasks"
    assert "verification_coverage" in parsed_tpl
    assert "research_evidence" in parsed_tpl
    assert json_stdout(result)["TASKS_TEMPLATE_CONTENT"] == expected


@pytest.mark.parametrize(
    ("path", "diagnostic"),
    [
        ("specs/001-my-feature/contract.json", "contract.json not found"),
        ("specs/001-my-feature/prototype.html", "prototype.html not found"),
        ("specs/001-my-feature/uat.json", "uat.json not found"),
        (".sdd/templates/tasks-template.json", "tasks-template"),
        (".sdd/feature.json", "Feature directory not found"),
    ],
)
def test_missing_inputs_report_an_error_on_stderr(repo, path, diagnostic):
    (repo / path).unlink()
    result = invoke(repo, "--json")

    assert result.returncode == 1
    assert not result.stdout
    assert diagnostic in result.stderr


@pytest.mark.parametrize("data", [b"{invalid JSON", b"\xff"])
def test_malformed_feature_state_is_rejected(repo, data):
    (repo / ".sdd" / "feature.json").write_bytes(data)
    result = invoke(repo, "--json")

    assert result.returncode == 1
    assert not result.stdout
    assert "Feature directory not found" in result.stderr


def test_help_wins_over_unknown_option(repo):
    invalid = invoke(repo, "--bogus")
    assert invalid.returncode == 1
    assert not invalid.stdout and "--bogus" in invalid.stderr

    help_result = invoke(repo, "--help", "--bogus")
    assert help_result.returncode == 0
    assert not help_result.stderr and "Usage" in help_result.stdout


def test_text_output_remains_readable_on_legacy_code_page(repo):
    result = invoke(repo, env={**clean_env(), "PYTHONIOENCODING": "cp1252"})

    assert result.returncode == 0, result.stderr
    assert not result.stderr
    for doc in ("contract.json", "prototype.html", "uat.json"):
        assert f"[OK] {doc}" in result.stdout
