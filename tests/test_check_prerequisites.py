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


def test_no_persist_does_not_write_feature_json(repo):
    feature = repo / "specs" / "002-ro"
    feature.mkdir()
    state = repo / ".sdd" / "feature.json"
    before = state.read_bytes()
    env = {**clean_env(), "SDD_FEATURE_DIRECTORY": "specs/002-ro"}
    result = invoke(repo, "--json", "--no-persist", env=env)

    assert result.returncode == 0, result.stderr
    assert Path(json_stdout(result)["FEATURE_DIR"]) == feature
    assert state.read_bytes() == before


def test_bug_package_pre_authorization_and_external_decision(repo):
    import hashlib
    import json

    install_scripts(repo, "contract-check")
    bug_dir = repo / "bugs" / "BUG-001"
    bug_dir.mkdir(parents=True)
    pkg = bug_dir / "bug-package.json"
    pkg.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "artifact": "bug-package",
                "package_id": "BUG-001",
                "title": "Off by one",
                "revision": "v1",
                "lifecycle_state": "DRAFT",
                "product_version": "1.0.0",
                "contract": None,
                "summary": "Reproduced off-by-one.",
                "scope": {"included": ["F-001"], "excluded": []},
                "findings": [
                    {
                        "finding_id": "F-001",
                        "finding_nature": "DEFECT",
                        "disposition": "FIX",
                        "summary": "Extra request allowed",
                    }
                ],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    state = repo / ".sdd" / "feature.json"
    before = state.read_bytes()

    # Without --pre-authorization or --authorization, bug package fails closed.
    missing_auth = invoke(repo, "--json", "--bug-package", "bugs/BUG-001/bug-package.json")
    assert missing_auth.returncode == 1
    assert "FIX_AUTHORIZATION" in missing_auth.stderr

    # With --pre-authorization, draft review succeeds without writing .sdd/feature.json.
    pre_ok = invoke(repo, "--json", "--bug-package", "bugs/BUG-001/bug-package.json", "--pre-authorization")
    assert pre_ok.returncode == 0, pre_ok.stderr
    pre_payload = json_stdout(pre_ok)
    assert pre_payload["CONTEXT_KIND"] == "bug"
    assert pre_payload["AUTHORIZATION"] == ""
    assert pre_payload["FINDINGS"] == ["F-001"]
    assert state.read_bytes() == before

    # --pre-authorization is rejected when combined with --require-tasks or --require-contract.
    bad_combo = invoke(repo, "--json", "--bug-package", "bugs/BUG-001/bug-package.json", "--pre-authorization", "--require-tasks")
    assert bad_combo.returncode == 1
    assert "--pre-authorization cannot be combined" in bad_combo.stderr

    # External Engine-persisted DEC-002.json with included=["ALL"] authorizes post-gate checks.
    dec_dir = repo / "decisions"
    dec_dir.mkdir(parents=True, exist_ok=True)
    dec = dec_dir / "DEC-002.json"
    pkg_digest = "sha256:" + hashlib.sha256(pkg.read_bytes()).hexdigest()
    dec.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "decision_id": "DEC-002",
                "decision_kind": "FIX_AUTHORIZATION",
                "verdict": "APPROVE",
                "actor": {"actor_id": "human", "actor_kind": "human", "role": "owner"},
                "source": {"channel": "workflow_gate", "trust_level": "verified_human", "reference": "gate:1"},
                "target": {
                    "object_kind": "bug_package",
                    "object_id": "BUG-001",
                    "version": "1.0.0",
                    "content_digests": {"bugs/BUG-001/bug-package.json": pkg_digest},
                },
                "scope": {"included": ["ALL"], "excluded": []},
                "decided_at": "2026-12-26T00:00:00Z",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    post_ok = invoke(
        repo, "--json", "--bug-package", "bugs/BUG-001/bug-package.json", "--authorization", "decisions/DEC-002.json"
    )
    assert post_ok.returncode == 0, post_ok.stderr
    post_payload = json_stdout(post_ok)
    assert post_payload["FINDINGS"] == ["F-001"]
    assert Path(post_payload["AUTHORIZATION"]) == repo / "decisions" / "DEC-002.json"
    assert state.read_bytes() == before
