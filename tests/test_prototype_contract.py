"""Exercise the same frozen contract through both installed prerequisite scripts."""

from pathlib import Path

import pytest

from tests.script_helpers import install_scripts, json_stdout, make_repo, py_cmd, run, write_feature_json


HEADING = "## Prototype Contract *(mandatory)*\n\n"
REQUIRED = HEADING + "- **Applicability**: REQUIRED\n"
EXEMPT = HEADING + "- **Applicability**: NOT_APPLICABLE\n"
REASON = "- **Reason**: 重构保持界面和交互不变。\n"


@pytest.fixture(params=["setup-tasks", "check-prerequisites"])
def contract(tmp_path, request):
    project = make_repo(tmp_path)
    script = request.param
    install_scripts(project, script)
    write_feature_json(project)
    feature = project / "specs" / "001-my-feature"
    feature.mkdir(parents=True)
    (feature / "uat.md").write_text("UAT-001", encoding="utf-8")
    templates = project / ".sdd" / "templates"
    templates.mkdir()
    (templates / "tasks-template.md").write_text("# Tasks", encoding="utf-8")
    flags = ["--require-contract"] if script == "check-prerequisites" else []

    def invoke(spec, *args):
        (feature / "spec.md").write_text(spec, encoding="utf-8-sig")
        return run(py_cmd(project, script, *flags, *args), project)

    return feature, invoke


def test_exempt_contract_preserves_paths_but_omits_prototype(contract):
    feature, invoke = contract
    spec = EXEMPT + REASON + "\n## Requirements\n\nNo UI change."
    result = invoke(spec, "--json")
    assert result.returncode == 0, result.stderr
    payload = json_stdout(result)
    assert payload["AVAILABLE_DOCS"] == ["spec.md", "uat.md"]
    if "TASKS_TEMPLATE" in payload:
        assert Path(payload["PROTOTYPE"]) == feature / "prototype.html"
    report = invoke(spec)
    assert report.returncode == 0, report.stderr
    assert "prototype.html" not in report.stdout
    assert not (feature / "prototype.html").exists()
    (feature / "uat.md").unlink()
    missing = invoke(spec, "--json")
    assert missing.returncode == 1
    assert "uat.md not found" in missing.stderr


@pytest.mark.parametrize("spec", [REQUIRED, HEADING + "- **Prototype**: [prototype.html](./prototype.html)"])
def test_required_and_legacy_contracts_need_nonempty_html(contract, spec):
    feature, invoke = contract
    for contents in (None, ""):
        if contents is not None:
            (feature / "prototype.html").write_text(contents, encoding="utf-8")
        result = invoke(spec, "--json")
        assert result.returncode == 1
        assert "prototype.html" in result.stderr
    (feature / "prototype.html").write_text("<!doctype html>", encoding="utf-8")
    assert invoke(spec, "--json").returncode == 0


@pytest.mark.parametrize("spec", [
    EXEMPT,
    EXEMPT + "- **Reason**:   \n",
    EXEMPT + "- **Reason**: [Explain why]\n",
    EXEMPT + REASON + "- **Applicability**: REQUIRED\n",
    EXEMPT + REASON + REQUIRED,
    HEADING + "- **Applicability**: OPTIONAL\n",
    EXEMPT + REASON,
])
def test_invalid_declaration_or_stale_html_blocks_even_with_file(contract, spec):
    feature, invoke = contract
    (feature / "prototype.html").write_text("old", encoding="utf-8")
    result = invoke(spec, "--json")
    assert result.returncode == 1
    assert not result.stdout
    assert "speckit.specify" in result.stderr
    assert (feature / "prototype.html").read_text(encoding="utf-8") == "old"


@pytest.mark.parametrize("spec", [
    "## Examples\n- **Applicability**: NOT_APPLICABLE\n" + REASON,
    "```md\n" + EXEMPT + REASON + "```\n",
    "<!--\n" + EXEMPT + REASON + "-->\n",
    EXEMPT + "## Other\n" + REASON,
    HEADING + "### Example\n- **Applicability**: NOT_APPLICABLE\n" + REASON,
    EXEMPT,
    EXEMPT + "- **Reason**: N/A\n",
    EXEMPT + "- **Reason**: TBD\n",
    EXEMPT + "- **Reason**: [Explain why]\n",
    EXEMPT + REASON + REQUIRED,
    EXEMPT + REASON + "- **Applicability**: REQUIRED\n",
])
def test_examples_and_unjustified_exemptions_cannot_bypass_html(contract, spec):
    _, invoke = contract
    result = invoke(spec, "--json")
    assert result.returncode == 1
    assert not result.stdout


@pytest.mark.parametrize("bad_uat", [
    "---\nschema_version: \"1.0\"\nbaseline_status: PASS\n---\n### UAT-001\n",
    "### UAT-001 - Retry\n- **Status**: PASS\n",
    "### UAT-001 - Retry\n- **Actual Result**: Passed on Chrome\n",
    "### UAT-001 - Retry\n- **Evidence**: EVD-001\n",
    "### UAT-001 - Retry\n- **Signoff**: approved\n",
])
def test_uat_rejects_execution_evidence_and_signoff_fields(contract, bad_uat):
    feature, invoke = contract
    (feature / "uat.md").write_text(bad_uat, encoding="utf-8")
    result = invoke(EXEMPT + REASON + "\n## Requirements\n\nNo UI change.", "--json")
    assert result.returncode == 1
    assert not result.stdout
    assert "expectation-only" in result.stderr


def test_uat_allows_forbidden_field_names_inside_comments_and_code_fences(contract):
    feature, invoke = contract
    (feature / "uat.md").write_text(
        "---\nschema_version: \"1.0\"\nartifact: \"uat-expectation\"\n---\n"
        "<!--\n- **Status**: PASS\nbaseline_status: PASS\n-->\n"
        "```markdown\n- **Actual Result**: example\n```\n"
        "### UAT-001 - Retry wrong chars\n"
        "- **Expected Result**: Retry only failed chars\n",
        encoding="utf-8",
    )
    result = invoke(EXEMPT + REASON + "\n## Requirements\n\nNo UI change.", "--json")
    assert result.returncode == 0, result.stderr
