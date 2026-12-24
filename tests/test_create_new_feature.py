"""Behavior of the installed Python feature creation script."""

import json
import re
from pathlib import Path

import pytest

from scripts.python import create_new_feature
from scripts.python.common import persist_feature_json
from tests.script_helpers import clean_env, install_scripts, json_stdout, make_repo, py_cmd, run

SCRIPT = "create-new-feature"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    project = make_repo(tmp_path, "O'Brien [project]")
    install_scripts(project, SCRIPT)
    templates = project / ".sdd" / "templates"
    templates.mkdir()
    src_tpl = Path(__file__).resolve().parents[1] / "templates" / "spec-template.json"
    (templates / "spec-template.json").write_bytes(src_tpl.read_bytes())
    return project


def invoke(repo, *args, env=None):
    return run(py_cmd(repo, SCRIPT, "--json", *args), repo, env)


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Add user authentication system", "user-authentication-system"),
        ("Fix UI for DB sync", "fix-ui-db-sync"),
        ("添加用户", "添加用户"),
        ("добавить", "добавить"),
        ("!!! ??? ***", ""),
    ],
)
def test_dry_run_derives_feature_name_without_writing(repo, description, expected):
    result = invoke(repo, "--dry-run", description)

    assert result.returncode == 0, result.stderr
    assert json_stdout(result)["BRANCH_NAME"] == f"001-{expected}"
    assert ("Feature name is empty" in result.stderr) is (not expected)
    assert not (repo / "specs").exists()
    assert not (repo / ".sdd" / "feature.json").exists()


@pytest.mark.parametrize(
    ("name", "expected"), [("x²", "x"), ("xⅫ", "x"), ("x٥", "x٥"), ("x𝟘", "x𝟘")]
)
def test_short_name_keeps_only_supported_unicode_numbers(repo, name, expected):
    result = invoke(repo, "--dry-run", "--short-name", name, "x")

    assert result.returncode == 0, result.stderr
    assert json_stdout(result)["BRANCH_NAME"] == f"001-{expected}"


@pytest.mark.parametrize(("name", "expected"), [("a" * 300, 244), ("界" * 100, 244)])
def test_limits_branch_name_to_git_byte_budget(repo, name, expected):
    result = invoke(repo, "--dry-run", "--short-name", name, "x")

    assert result.returncode == 0, result.stderr
    assert len(json_stdout(result)["BRANCH_NAME"].encode("utf-8")) == expected


@pytest.mark.parametrize("args", [("--number",), ("--short-name",), (" ",), ()])
def test_rejects_incomplete_arguments(repo, args):
    result = invoke(repo, *args)

    assert result.returncode == 1
    assert not result.stdout
    assert result.stderr
    assert not (repo / "specs").exists()


@pytest.mark.parametrize("number", ["-1", "+1", "abc", str(2**63), "9" * 5000])
def test_rejects_invalid_and_out_of_range_numbers(repo, number):
    result = invoke(repo, "--dry-run", "--number", number, "x")

    assert result.returncode == 1
    assert not result.stdout
    assert "--number must be" in result.stderr


@pytest.mark.parametrize(("number", "expected"), [("", "001"), ("007", "007"), (str(2**63 - 1), str(2**63 - 1))])
def test_explicit_and_empty_numbers(repo, number, expected):
    result = invoke(repo, "--dry-run", "--number", number, "x")

    assert result.returncode == 0, result.stderr
    assert json_stdout(result)["FEATURE_NUM"] == expected


def test_sequence_ignores_timestamp_short_and_out_of_range_prefixes(repo):
    for name in ("001-first", "0005-fourdigit", "20260101-120000-stamp", "12-short", f"{2**63}-invalid"):
        (repo / "specs" / name).mkdir(parents=True)
    result = invoke(repo, "--dry-run", "x")

    assert result.returncode == 0, result.stderr
    assert json_stdout(result)["FEATURE_NUM"] == "006"


def test_auto_sequence_errors_when_range_is_exhausted(repo):
    (repo / "specs" / f"{2**63 - 1}-existing").mkdir(parents=True)
    result = invoke(repo, "--dry-run", "x")

    assert result.returncode == 1
    assert not result.stdout
    assert "feature number must be between" in result.stderr


def test_timestamp_takes_precedence_over_explicit_number(repo):
    result = invoke(repo, "--dry-run", "--timestamp", "--number", "5", "--short-name", "user-auth", "x")

    assert result.returncode == 0, result.stderr
    payload = json_stdout(result)
    assert re.fullmatch(r"\d{8}-\d{6}", payload["FEATURE_NUM"])
    assert payload["BRANCH_NAME"] == f'{payload["FEATURE_NUM"]}-user-auth'
    assert "--number is ignored when --timestamp is used" in result.stderr


def test_creates_from_override_and_persists_relative_feature_pin(repo):
    overrides = repo / ".sdd" / "templates" / "overrides"
    overrides.mkdir()
    base = json.loads((repo / ".sdd" / "templates" / "spec-template.json").read_text(encoding="utf-8"))
    base["title"] = "功能覆盖模板"
    content = json.dumps(base, ensure_ascii=False, indent=2) + "\n"
    (overrides / "spec-template.json").write_bytes(content.encode("utf-8"))
    env = {**clean_env(), "PYTHONIOENCODING": "cp1252"}

    result = invoke(repo, "添加用户", env=env)

    assert result.returncode == 0, result.stderr
    payload = json_stdout(result)
    assert payload["BRANCH_NAME"] == "001-添加用户"
    assert Path(payload["SPEC_FILE"]).name == "contract.json"
    assert Path(payload["CONTRACT_FILE"]) == Path(payload["SPEC_FILE"])
    assert Path(payload["SPEC_FILE"]).read_bytes() == content.encode("utf-8")
    assert (repo / ".sdd" / "feature.json").read_bytes() == (
        '{"feature_directory":"specs/001-添加用户"}\n'.encode("utf-8")
    )


def test_missing_template_warns_and_creates_empty_spec(repo):
    (repo / ".sdd" / "templates" / "spec-template.json").unlink()
    result = invoke(repo, "x")

    assert result.returncode == 0, result.stderr
    assert "Spec template not found" in result.stderr
    assert Path(json_stdout(result)["SPEC_FILE"]).read_bytes() == b""


def test_corrects_conflict_and_reuses_exact_feature_without_overwriting(repo):
    feature = repo / "specs" / "001-login"
    feature.mkdir(parents=True)
    (repo / "specs" / "001-login-redesign").mkdir()
    spec = feature / "contract.json"
    spec.write_bytes(b'{"existing": true}\r\n')

    corrected = invoke(repo, "--number", "1", "--short-name", "login", "x")
    reused = invoke(repo, "--number", "1", "--short-name", "login", "--allow-existing-branch", "x")

    assert corrected.returncode == reused.returncode == 0, corrected.stderr + reused.stderr
    assert json_stdout(corrected)["BRANCH_NAME"] == "002-login"
    assert Path(json_stdout(reused)["SPEC_FILE"]) == spec
    assert spec.read_bytes() == b'{"existing": true}\r\n'


def test_lexical_pin_survives_symlinked_specs(repo, tmp_path):
    target = tmp_path / "real-specs"
    target.mkdir()
    try:
        (repo / "specs").symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    result = invoke(repo, "x")

    assert result.returncode == 0, result.stderr
    assert (target / "001-x" / "contract.json").exists()
    assert json.loads((repo / ".sdd" / "feature.json").read_bytes()) == {
        "feature_directory": "specs/001-x",
    }


def test_prefix_scan_tolerates_permission_error(tmp_path, monkeypatch):
    specs = tmp_path / "specs"
    specs.mkdir()

    def deny_listing(_path):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "iterdir", deny_listing)
    assert not create_new_feature._has_spec_prefix_conflict(specs, "001", specs / "001-x", allow_existing=False)


def test_persist_feature_json_keeps_lf(tmp_path, monkeypatch):
    def windows_write_text(path, data, **kwargs):
        return path.write_bytes(data.replace("\n", "\r\n").encode(kwargs.get("encoding") or "utf-8"))

    monkeypatch.setattr(Path, "write_text", windows_write_text)
    persist_feature_json(tmp_path, "specs/001-test")

    assert (tmp_path / ".sdd" / "feature.json").read_bytes() == b'{"feature_directory":"specs/001-test"}\n'


def test_windows_persistence_hint_still_escapes_apostrophes():
    assert create_new_feature._persistence_assignments("007-x", r"C:\repo\O'Brien", powershell=True) == (
        "$env:SPECIFY_FEATURE = '007-x'",
        "$env:SPECIFY_FEATURE_DIRECTORY = 'C:\\repo\\O''Brien'",
    )
