"""Test Python task setup and its frozen contract inputs."""

from pathlib import Path

import pytest

from specify_cli.core.install import core_install
from tests.script_helpers import (
    clean_env,
    install_scripts,
    json_stdout,
    make_repo,
    py_cmd,
    run,
    write_feature_json,
)

SCRIPT = "setup-tasks"


@pytest.fixture
def repo(tmp_path):
    project = make_repo(tmp_path, "project [v1]")
    install_scripts(project, SCRIPT)
    write_feature_json(project)
    feature = project / "specs" / "001-my-feature"
    feature.mkdir(parents=True)
    for name in ("spec.md", "prototype.html", "uat.md"):
        (feature / name).write_text("Content", encoding="utf-8")
    template = project / ".sdd" / "templates" / "tasks-template.md"
    template.parent.mkdir()
    template.write_bytes(b"# Tasks template\r\n")
    return project


def invoke(repo, *args, env=None):
    return run(py_cmd(repo, SCRIPT, *args), repo, env)


@pytest.mark.parametrize("use_override", [False, True])
@pytest.mark.parametrize("feature_env", [False, True])
def test_resolves_and_returns_template_without_changing_frozen_files(repo, use_override, feature_env):
    feature = repo / "specs" / "001-my-feature"
    (feature / "tasks.md").write_text("# Existing tasks\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in feature.iterdir()}
    directory = repo / ".sdd" / "templates"
    for legacy in ("extensions", "presets"):
        ignored = repo / ".sdd" / legacy / "sample" / "templates" / "tasks-template.md"
        ignored.parent.mkdir(parents=True)
        ignored.write_text("Ignored", encoding="utf-8")
    if use_override:
        directory /= "overrides"
        directory.mkdir()
        (directory / "tasks-template.md").write_bytes("# 任务\r\n".encode())
    env = {**clean_env(), "PYTHONIOENCODING": "cp1252"}
    if feature_env:
        (repo / ".sdd" / "feature.json").unlink()
        env["SPECIFY_FEATURE_DIRECTORY"] = "specs/001-my-feature"

    result = invoke(repo, "--json", env=env)

    assert result.returncode == 0, result.stderr
    payload = json_stdout(result)
    template = directory / "tasks-template.md"
    assert Path(payload["FEATURE_DIR"]) == feature
    assert Path(payload["TASKS_TEMPLATE"]) == template
    assert payload["TASKS_TEMPLATE_CONTENT"] == template.read_bytes().decode("utf-8")
    assert payload["AVAILABLE_DOCS"] == ["spec.md", "prototype.html", "uat.md"]
    assert {path: path.read_bytes() for path in feature.iterdir()} == before


def test_replanning_setup_preserves_existing_research_and_selection(repo):
    feature = repo / "specs" / "001-my-feature"
    research = feature / "research"
    research.mkdir()
    (research / "cmp-export.md").write_text("T008: limit exceeded", encoding="utf-8")
    (feature / "tasks.md").write_text(
        "- [ ] T003 [FEATURE] Export | Refs: FR-001 | Depends: T009 | Done when: export succeeds\n"
        "- [X] T008 [RESEARCH] Check limit | Mode: CMP | Refs: FR-001 | Depends: none | Done when: measured\n"
        "- [ ] T009 [RESEARCH] Compare options | Mode: TECH | Refs: FR-001 | Depends: T008 | Done when: compared\n"
        "## Research evidence\nOriginal selection: T003. T008: research/cmp-export.md\n",
        encoding="utf-8",
    )
    before = {p: p.read_bytes() for p in feature.rglob("*") if p.is_file()}
    for _ in range(2):
        result = invoke(repo, "--json")
        assert result.returncode == 0, result.stderr
        assert json_stdout(result)["AVAILABLE_DOCS"] == ["spec.md", "prototype.html", "uat.md"]
        assert {p: p.read_bytes() for p in feature.rglob("*") if p.is_file()} == before


def test_installed_script_emits_stock_template_including_uat(tmp_path):
    core_install(tmp_path, source="git+https://github.com/bigsmartben/sdd-workflow@2.0.0")
    created = run(py_cmd(tmp_path, "create-new-feature", "--json", "User authentication"), tmp_path)
    assert created.returncode == 0, created.stderr
    spec = Path(json_stdout(created)["SPEC_FILE"])
    feature = spec.parent
    (feature / "prototype.html").write_text("<!doctype html>\n", encoding="utf-8")
    (feature / "uat.md").write_text("# UAT\n", encoding="utf-8")

    # create-new-feature copies the template. Specify must make the decision.
    pending = invoke(tmp_path, "--json")
    assert pending.returncode == 1
    assert "Applicability" in pending.stderr
    template = spec.read_text(encoding="utf-8")
    spec.write_text(template.replace("[REQUIRED or NOT_APPLICABLE]", "REQUIRED"), encoding="utf-8")
    result = invoke(tmp_path, "--json")

    assert result.returncode == 0, result.stderr
    expected = (tmp_path / ".sdd" / "templates" / "tasks-template.md").read_bytes().decode("utf-8")
    assert "## Verification Coverage" in expected
    assert "[UAT]" in expected  # only as the legacy-compatibility note
    for task_type in ("[FEATURE]", "[BUGFIX]", "[RESEARCH]", "[DEMO]", "[REFACTOR]"):
        assert task_type in expected
    assert "retired" in expected.lower() and "[BUILD]" in expected
    assert "## Research evidence" in expected
    assert json_stdout(result)["TASKS_TEMPLATE_CONTENT"] == expected


@pytest.mark.parametrize(
    ("path", "diagnostic"),
    [
        ("specs/001-my-feature/spec.md", "spec.md not found"),
        ("specs/001-my-feature/prototype.html", "prototype.html not found"),
        ("specs/001-my-feature/uat.md", "uat.md not found"),
        (".sdd/templates/tasks-template.md", "tasks-template"),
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
    for doc in ("spec.md", "prototype.html", "uat.md"):
        assert f"[OK] {doc}" in result.stdout
