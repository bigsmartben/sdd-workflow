"""Exercise the Python prerequisite script's path, contract, and output behavior."""

import sys
from pathlib import Path

import pytest

from tests.script_helpers import (
    clean_env,
    install_scripts,
    json_stdout,
    make_repo,
    py_cmd,
    run,
    write_feature_json,
    write_sample_json_contract,
)

SCRIPT = "check-prerequisites"


@pytest.fixture
def repo(tmp_path):
    repo = make_repo(tmp_path, "project [v2]")
    install_scripts(repo, SCRIPT)
    feature = repo / "specs" / "001-功能"
    write_feature_json(repo, "specs/001-功能")
    write_sample_json_contract(feature, applicability="REQUIRED", with_tasks=True)
    return repo


def invoke(repo, *args, env=None):
    return run(py_cmd(repo, SCRIPT, *args), repo, env)


def test_json_reports_frozen_contract_and_selected_tasks_on_legacy_stdout(repo):
    result = invoke(
        repo, "--json", "--require-contract", "--require-tasks", "--include-tasks",
        env={**clean_env(), "PYTHONIOENCODING": "cp1252"},
    )

    assert result.returncode == 0, result.stderr
    payload = json_stdout(result)
    assert Path(payload["FEATURE_DIR"]) == repo / "specs" / "001-功能"
    assert payload["AVAILABLE_DOCS"] == ["contract.json", "prototype.html", "uat.json", "tasks.json"]


def test_text_lists_documents_on_a_legacy_code_page(repo):
    (repo / "specs" / "001-功能").rename(repo / "specs" / "001-feature")
    write_feature_json(repo, "specs/001-feature")
    result = invoke(repo, env={**clean_env(), "PYTHONIOENCODING": "cp1252"})

    assert result.returncode == 0, result.stderr
    assert "AVAILABLE_DOCS:" in result.stdout
    for name in ("contract.json", "prototype.html", "uat.json"):
        assert f"[OK] {name}" in result.stdout
    assert "tasks.json" not in result.stdout


@pytest.mark.parametrize("json_mode", [False, True])
@pytest.mark.parametrize("contents", [None, b"", b"valid", b" \t\n"])
def test_contract_diagnostics_do_not_modify_spec(repo, json_mode, contents):
    spec = repo / "specs" / "001-功能" / "contract.json"
    valid_bytes = spec.read_bytes()
    if contents is None:
        spec.unlink()
    elif contents == b"valid":
        before = spec.stat().st_mtime_ns
    else:
        spec.write_bytes(contents)
        before = spec.stat().st_mtime_ns
    args = ("--json", "--require-contract") if json_mode else ("--require-contract",)
    result = invoke(repo, *args)

    if contents != b"valid":
        assert result.returncode == 1
        assert not result.stdout
        if contents is None:
            assert "contract.json not found" in result.stderr
            assert "sdd.specify" in result.stderr
        elif contents == b"":
            assert "contract.json is empty" in result.stderr
        else:
            assert "contract.json" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
    if contents is None:
        assert not spec.exists()
    else:
        assert spec.read_bytes() == (valid_bytes if contents == b"valid" else contents)
        assert spec.stat().st_mtime_ns == before


@pytest.mark.parametrize(
    ("filename", "flags", "expected"),
    [
        (None, (), "Feature directory not found"),
        ("prototype.html", ("--require-contract",), "prototype.html not found"),
        ("uat.json", ("--require-contract",), "uat.json not found"),
        ("tasks.json", ("--require-tasks",), "tasks.json not found"),
    ],
)
def test_negative_cases_are_stderr_only(repo, filename, flags, expected):
    path = repo / "specs" / "001-功能" / filename if filename else repo / ".sdd" / "feature.json"
    path.unlink()
    result = invoke(repo, "--json", *flags)

    assert result.returncode == 1
    assert not result.stdout
    assert expected in result.stderr


@pytest.mark.parametrize("json_mode", [False, True])
def test_template_selection_and_missing_template(repo, json_mode):
    templates = repo / ".sdd" / "templates" / "overrides"
    templates.mkdir(parents=True)
    custom = templates / "research-template.json"
    custom.write_bytes('{"schema_version":"1.0","artifact":"research-snapshot"}\r\n'.encode("utf-8"))
    args = ("--template", "research-template") + (("--json",) if json_mode else ())
    result = invoke(repo, *args)

    assert result.returncode == 0, result.stderr
    if json_mode:
        assert json_stdout(result)["TEMPLATE_CONTENT"] == '{"schema_version":"1.0","artifact":"research-snapshot"}\r\n'
    custom.unlink()
    missing = invoke(repo, *args)
    assert missing.returncode == 1
    assert not missing.stdout
    assert "research-template" in missing.stderr


@pytest.mark.parametrize("paths_only", [True, False])
def test_feature_directory_override_only_persists_in_normal_mode(repo, paths_only):
    feature = repo / "specs" / "002-other"
    feature.mkdir()
    state = repo / ".sdd" / "feature.json"
    before = state.read_bytes()
    env = {**clean_env(), "SDD_FEATURE_DIRECTORY": "specs/002-other"}
    args = ("--json", "--paths-only") if paths_only else ("--json",)
    result = invoke(repo, *args, env=env)

    assert result.returncode == 0, result.stderr
    payload = json_stdout(result)
    assert Path(payload["FEATURE_DIR"]) == feature
    if paths_only:
        assert payload["BRANCH"] == "002-other"
        assert state.read_bytes() == before
    else:
        assert state.read_bytes() == b'{"feature_directory":"specs/002-other"}\n'


def test_checkout_script_finds_project_from_outside_working_directory(repo, tmp_path):
    bundled = repo / ".sdd" / "scripts"
    bundled.rename(repo / "scripts")
    command = [sys.executable, "-X", "utf8", str(repo / "scripts" / "python" / "check_prerequisites.py"), "--json"]
    result = run(command, tmp_path)

    assert result.returncode == 0, result.stderr
    assert Path(json_stdout(result)["FEATURE_DIR"]) == repo / "specs" / "001-功能"
