"""Tests for SPECIFY_FEATURE_NO_PERSIST, the env-level equivalent of --no-persist (#4128).

Scripts like setup-tasks call get_feature_paths() without
--no-persist, so every invocation with SPECIFY_FEATURE_DIRECTORY set
overwrites .sdd/feature.json. In multi-agent setups where several
processes each set their own SPECIFY_FEATURE_DIRECTORY, this creates a
write-write race on the shared file. SPECIFY_FEATURE_NO_PERSIST lets an orchestrator
suppress that write across every script invocation without having to patch
each call site.
"""

import json
import shutil
from pathlib import Path

import pytest

from tests.script_helpers import (
    PROJECT_ROOT,
    clean_env,
    install_scripts,
    make_repo,
    py_cmd,
    run,
    write_sample_json_contract,
)

SCRIPT = "setup-tasks"
TASKS_TEMPLATE = PROJECT_ROOT / "templates" / "tasks-template.json"


def _setup_repo(tmp_path: Path, name: str = "proj") -> Path:
    repo = make_repo(tmp_path, name)
    install_scripts(repo, SCRIPT)
    templates = repo / ".sdd" / "templates"
    templates.mkdir(parents=True, exist_ok=True)
    shutil.copy(TASKS_TEMPLATE, templates / "tasks-template.json")
    return repo


def _feature_dir(repo: Path, name: str) -> Path:
    feature = repo / name
    write_sample_json_contract(feature, applicability="REQUIRED")
    return feature


def _feature_json(repo: Path) -> dict | None:
    fj = repo / ".sdd" / "feature.json"
    if not fj.is_file():
        return None
    return json.loads(fj.read_text(encoding="utf-8"))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return _setup_repo(tmp_path)


def test_persists_by_default(repo: Path) -> None:
    _feature_dir(repo, "specs/001-a")
    env = clean_env()
    env["SPECIFY_FEATURE_DIRECTORY"] = "specs/001-a"
    result = run(py_cmd(repo, SCRIPT, "--json"), repo, env)
    assert result.returncode == 0, result.stderr
    assert _feature_json(repo) == {"feature_directory": "specs/001-a"}


@pytest.mark.parametrize("value", ["1", "true"])
def test_specify_no_persist_suppresses_write(repo: Path, value: str) -> None:
    _feature_dir(repo, "specs/001-a")
    env = clean_env()
    env["SPECIFY_FEATURE_DIRECTORY"] = "specs/001-a"
    env["SPECIFY_FEATURE_NO_PERSIST"] = value
    result = run(py_cmd(repo, SCRIPT, "--json"), repo, env)
    assert result.returncode == 0, result.stderr
    assert _feature_json(repo) is None


def test_specify_no_persist_does_not_clobber_existing_pin(repo: Path) -> None:
    """A second agent's SPECIFY_FEATURE_DIRECTORY must not overwrite the
    first agent's persisted feature.json when SPECIFY_FEATURE_NO_PERSIST is set."""
    _feature_dir(repo, "specs/001-a")
    _feature_dir(repo, "specs/002-b")
    env = clean_env()
    env["SPECIFY_FEATURE_DIRECTORY"] = "specs/001-a"
    result = run(py_cmd(repo, SCRIPT, "--json"), repo, env)
    assert result.returncode == 0, result.stderr
    assert _feature_json(repo) == {"feature_directory": "specs/001-a"}

    env["SPECIFY_FEATURE_DIRECTORY"] = "specs/002-b"
    env["SPECIFY_FEATURE_NO_PERSIST"] = "1"
    result = run(py_cmd(repo, SCRIPT, "--json"), repo, env)
    assert result.returncode == 0, result.stderr
    assert _feature_json(repo) == {"feature_directory": "specs/001-a"}


# create-new-feature writes .sdd/feature.json directly (not via
# get_feature_paths()), so it must honor SPECIFY_FEATURE_NO_PERSIST separately.

CREATE_SCRIPT = "create-new-feature"
SPEC_TEMPLATE = PROJECT_ROOT / "templates" / "spec-template.json"


def _create_feature_repo(tmp_path: Path, name: str = "proj") -> Path:
    repo = make_repo(tmp_path, name)
    install_scripts(repo, CREATE_SCRIPT)
    templates = repo / ".sdd" / "templates"
    templates.mkdir(parents=True, exist_ok=True)
    shutil.copy(SPEC_TEMPLATE, templates / "spec-template.json")
    return repo


@pytest.mark.parametrize("value", ["1", "true"])
def test_create_new_feature_no_persist_suppresses_write(tmp_path: Path, value: str) -> None:
    repo = _create_feature_repo(tmp_path)
    env = clean_env()
    env["SPECIFY_FEATURE_NO_PERSIST"] = value
    result = run(py_cmd(repo, CREATE_SCRIPT, "--json", "x"), repo, env)
    assert result.returncode == 0, result.stderr
    assert _feature_json(repo) is None
