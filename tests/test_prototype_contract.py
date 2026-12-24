"""Exercise the same frozen JSON contract through both installed prerequisite scripts."""

import json
from pathlib import Path

import pytest

from tests.script_helpers import (
    PROJECT_ROOT,
    install_scripts,
    json_stdout,
    make_repo,
    py_cmd,
    run,
    write_feature_json,
    write_sample_json_contract,
)


@pytest.fixture(params=["setup-tasks", "check-prerequisites"])
def contract(tmp_path, request):
    project = make_repo(tmp_path)
    script = request.param
    install_scripts(project, script)
    write_feature_json(project)
    feature = project / "specs" / "001-my-feature"
    write_sample_json_contract(feature, applicability="NOT_APPLICABLE", reason="重构保持界面和交互不变。")
    templates = project / ".sdd" / "templates"
    templates.mkdir(exist_ok=True)
    (templates / "tasks-template.json").write_bytes(
        (PROJECT_ROOT / "templates" / "tasks-template.json").read_bytes()
    )
    flags = ["--require-contract"] if script == "check-prerequisites" else []

    def invoke(contract_override=None, *args):
        if contract_override is not None:
            raw = contract_override if isinstance(contract_override, str) else json.dumps(contract_override, ensure_ascii=False, indent=2) + "\n"
            (feature / "contract.json").write_text(raw, encoding="utf-8")
        return run(py_cmd(project, script, *flags, *args), project)

    return feature, invoke


def _load_contract(feature: Path) -> dict:
    return json.loads((feature / "contract.json").read_text(encoding="utf-8-sig"))


def test_exempt_contract_preserves_paths_but_omits_prototype(contract):
    feature, invoke = contract
    result = invoke(None, "--json")
    assert result.returncode == 0, result.stderr
    payload = json_stdout(result)
    assert payload["AVAILABLE_DOCS"] == ["contract.json", "uat.json"]
    if "TASKS_TEMPLATE" in payload:
        assert Path(payload["PROTOTYPE"]) == feature / "prototype.html"
    report = invoke()
    assert report.returncode == 0, report.stderr
    assert "prototype.html" not in report.stdout
    assert not (feature / "prototype.html").exists()
    (feature / "uat.json").unlink()
    missing = invoke(None, "--json")
    assert missing.returncode == 1
    assert "uat.json not found" in missing.stderr


def test_required_contract_needs_nonempty_html(contract):
    feature, invoke = contract
    doc = _load_contract(feature)
    doc["prototype"] = {
        "applicability": "REQUIRED",
        "path": "specs/001-my-feature/prototype.html",
        "anchors": [{"anchor": "main-view", "requirement_refs": ["FR-001"], "behavior": "Main view"}],
    }
    for contents in (None, ""):
        if contents is not None:
            (feature / "prototype.html").write_text(contents, encoding="utf-8")
        result = invoke(doc, "--json")
        assert result.returncode == 1
        assert "prototype.html" in result.stderr
    (feature / "prototype.html").write_text(
        '<!doctype html><html><body><main data-spec-ref="main-view">OK</main></body></html>\n',
        encoding="utf-8",
    )
    assert invoke(doc, "--json").returncode == 0


@pytest.mark.parametrize(
    "bad_proto",
    [
        {"applicability": "NOT_APPLICABLE"},
        {"applicability": "NOT_APPLICABLE", "reason": "   "},
        {"applicability": "NOT_APPLICABLE", "reason": "[Explain why]"},
        {"applicability": "NOT_APPLICABLE", "reason": "N/A"},
        {"applicability": "NOT_APPLICABLE", "reason": "TBD"},
        {"applicability": "PENDING"},
        {"applicability": "OPTIONAL"},
        {"applicability": "NOT_APPLICABLE", "reason": "No UI changes."},
    ],
)
def test_invalid_declaration_or_stale_html_blocks_even_with_file(contract, bad_proto):
    feature, invoke = contract
    (feature / "prototype.html").write_text("old", encoding="utf-8")
    doc = _load_contract(feature)
    doc["prototype"] = bad_proto
    result = invoke(doc, "--json")
    assert result.returncode == 1
    assert not result.stdout
    assert "speckit.specify" in result.stderr
    assert (feature / "prototype.html").read_text(encoding="utf-8") == "old"


def test_legacy_markdown_and_mixed_artifacts_are_rejected(contract):
    feature, invoke = contract
    (feature / "spec.md").write_text("# Legacy spec\n", encoding="utf-8")
    mixed = invoke(None, "--json")
    assert mixed.returncode == 1
    assert not mixed.stdout
    assert "legacy" in mixed.stderr.lower() or "spec.md" in mixed.stderr
    (feature / "spec.md").unlink()

    (feature / "uat.md").write_text("# Legacy uat\n", encoding="utf-8")
    mixed_uat = invoke(None, "--json")
    assert mixed_uat.returncode == 1
    assert not mixed_uat.stdout
    assert "legacy" in mixed_uat.stderr.lower() or "uat.md" in mixed_uat.stderr


@pytest.mark.parametrize(
    "bad_field",
    [
        {"status": "PASS"},
        {"execution_status": "PASSED"},
        {"actual_result": "Passed on Chrome"},
        {"evidence": "EVD-001"},
        {"signoff": "approved"},
        {"verdict": "APPROVE"},
    ],
)
def test_uat_rejects_execution_evidence_and_signoff_fields(contract, bad_field):
    feature, invoke = contract
    uat_doc = json.loads((feature / "uat.json").read_text(encoding="utf-8"))
    uat_doc["scenarios"][0].update(bad_field)
    (feature / "uat.json").write_text(json.dumps(uat_doc, indent=2) + "\n", encoding="utf-8")
    result = invoke(None, "--json")
    assert result.returncode == 1
    assert not result.stdout
    assert "expectation-only" in result.stderr or "forbidden" in result.stderr.lower() or "UAT" in result.stderr
