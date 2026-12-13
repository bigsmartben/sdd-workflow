"""Project boundary and precedence for Python scripts in a monorepo."""

from pathlib import Path

import pytest

from tests.script_helpers import clean_env, install_scripts, json_stdout, make_repo, py_cmd, run, write_feature_json

SCRIPT = "check-prerequisites"


@pytest.fixture
def projects(tmp_path):
    cwd = make_repo(tmp_path, "cwd")
    target = make_repo(tmp_path, "target [member]")
    install_scripts(cwd, SCRIPT)
    for project in (cwd, target):
        (project / "specs" / "001-my-feature").mkdir(parents=True)
        write_feature_json(project)
    return cwd, target


@pytest.mark.parametrize("absolute", [True, False])
def test_explicit_init_dir_overrides_working_directory(projects, absolute):
    cwd, target = projects
    override = str(target) if absolute else f"../{target.name}/"
    env = {**clean_env(), "SPECIFY_INIT_DIR": override}
    result = run(py_cmd(cwd, SCRIPT, "--json", "--paths-only"), cwd, env)

    assert result.returncode == 0, result.stderr
    assert Path(json_stdout(result)["FEATURE_DIR"]) == target / "specs" / "001-my-feature"


def test_init_dir_composes_with_feature_override(projects):
    cwd, target = projects
    feature = target / "specs" / "002-other"
    feature.mkdir()
    env = {
        **clean_env(), "SPECIFY_INIT_DIR": str(target),
        "SPECIFY_FEATURE_DIRECTORY": "specs/002-other", "SPECIFY_FEATURE": "custom-feature",
    }
    result = run(py_cmd(cwd, SCRIPT, "--json", "--paths-only"), cwd, env)

    assert result.returncode == 0, result.stderr
    assert Path(json_stdout(result)["FEATURE_DIR"]) == feature
    assert json_stdout(result)["BRANCH"] == "custom-feature"


@pytest.mark.parametrize(("override", "expected"), [
    ("missing", "does not point to an existing directory"),
    ("file", "does not point to an existing directory"),
    ("ordinary", "is not a Spec Kit project"),
])
def test_invalid_init_dir_errors_without_fallback(projects, override, expected):
    cwd, _ = projects
    (cwd / "file").write_text("not a directory", encoding="utf-8")
    (cwd / "ordinary").mkdir()
    env = {**clean_env(), "SPECIFY_INIT_DIR": override}
    result = run(py_cmd(cwd, SCRIPT, "--json", "--paths-only"), cwd, env)

    assert result.returncode == 1
    assert not result.stdout
    assert expected in result.stderr


def test_empty_init_dir_preserves_working_directory_discovery(projects):
    cwd, _ = projects
    subdir = cwd / "nested"
    subdir.mkdir()
    result = run(py_cmd(cwd, SCRIPT, "--json", "--paths-only"), subdir, {**clean_env(), "SPECIFY_INIT_DIR": ""})

    assert result.returncode == 0, result.stderr
    assert Path(json_stdout(result)["FEATURE_DIR"]) == cwd / "specs" / "001-my-feature"
