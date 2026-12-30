"""Exercise installed instructions through the actual workflow handoff."""

import json
from pathlib import Path

import pytest
import yaml

from sdd_workflow.core.data_contracts import _load_data_contracts
from sdd_workflow.core.install import core_install
from sdd_workflow.core.roles import load_role_registry
from sdd_workflow.workflows.handoff import HandoffError
from tests.governance import ratify
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver, _legacy_build_qa_coverage_report


def test_installed_commands_resolve_to_their_actual_roles_and_guides(tmp_path: Path):
    core_install(tmp_path, source="render-test")
    registry = load_role_registry(tmp_path / ".sdd/contracts")
    entry = (tmp_path / ".agents/skills/sdd-workflow/SKILL.md").read_text(encoding="utf-8")
    for op, command in registry.commands.items():
        module = (tmp_path / command.command_path).read_text(encoding="utf-8")
        role = (tmp_path / f".sdd/roles/{command.role}.md").read_text(encoding="utf-8")
        metadata = yaml.safe_load(module.split("---", 2)[1])
        assert metadata["operation"] == op and metadata["role"] == command.role
        assert metadata["modes"] == list(command.modes)
        assert command.command_path in role and command.command_path in entry
        assert "{SCRIPT}" not in module
        for path in command.guides.values():
            assert path in role and (tmp_path / path).is_file()


@pytest.mark.parametrize("fault", ["missing_evidence", "changed_scope", "none"])
def test_submit_independent_review_for_the_actual_request(tmp_path: Path, fault: str):
    core_install(tmp_path, source="render-test")
    ratify(tmp_path)
    goal = "仅设计订单导出，已归档订单不可导出。"
    driver = UnifiedDriver(tmp_path, goal, delivery_intent="design")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "scope_included": ["Export eligible orders"]})
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    request = driver.reply("specify", result={
        "outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED",
        "contract_revision": "v1", "contract_id": "fixture",
    })["request"]
    assert request["role"] == "sdd-qa" and request["mode"] == "SPEC_REVIEW"
    args = json.loads(request["args"])
    assert args["scope_snapshot"]["goal"] == goal
    report = _legacy_build_qa_coverage_report(tmp_path, driver.run, "qa-spec-review")
    assert report["scope_snapshot_digest"] == args["scope_snapshot_digest"]
    schema = json.loads((tmp_path / ".sdd/contracts/requirement-contract.schema.json").read_bytes())
    validate = _load_data_contracts().validate_schema
    assert not validate(report, schema["$defs"]["qaCoverageReport"])
    result = {"outcome": "PASS", "qa_coverage_report": report}
    if fault == "missing_evidence":
        before = driver.state_path.read_bytes()
        with pytest.raises(HandoffError, match="does not exist"):
            driver.reply("qa-spec-review", result=result, evidence=["missing-browser-run.txt"])
        assert driver.state_path.read_bytes() == before
        assert driver.next()["request"]["request_id"] == request["request_id"]
        del report["ui_checks"]
    if fault == "changed_scope":
        report["scope_snapshot_digest"] = "sha256:" + "0" * 64
    answer = driver.reply("qa-spec-review", result=result, evidence=[args["contract_path"]])
    if fault != "none":
        assert answer["request"]["step_id"].endswith("repair-draft")
    else:
        assert answer["gate"]["step_id"].endswith("review-prototype")
        assert "approve-and-build" not in answer["gate"]["options"]


def test_refactor_already_satisfied_needs_evidence(tmp_path: Path):
    core_install(tmp_path, source="render-test")
    ratify(tmp_path)
    driver = UnifiedDriver(tmp_path, "Check existing refactor baseline")
    driver.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})
    pending = driver.next()["request"]
    with pytest.raises(HandoffError, match="evidence"):
        driver.reply("refactor", result={"outcome": "ALREADY_SATISFIED"}, evidence=[])
    assert driver.next()["request"]["request_id"] == pending["request_id"]
    driver.reply("refactor", result={"outcome": "ALREADY_SATISFIED"})


def test_installed_qa_report_shape_retains_the_exemption_basis(tmp_path: Path):
    core_install(tmp_path, source="render-test")
    schema = json.loads((tmp_path / ".sdd/contracts/requirement-contract.schema.json").read_bytes())
    validate = _load_data_contracts().validate_schema
    report = {
        "rules_version": "1.0.2",
        "target_digest": "sha256:" + "1" * 64,
        "independent_domains": ["DOM-WEB-UI"],
        "coverage_items": [{
            "item_id": "CHK-001", "dimension": "domain_rules", "rule_id": "DOM-WEB-UI-002",
            "severity": "REQUIRED", "applicability": "NOT_APPLICABLE", "conclusion": "PASS",
            "basis": "Static labels have no request or validation states.", "qa_approved_exemption": True,
        }],
    }
    shape = schema["$defs"]["qaCoverageReport"]
    assert not validate(report, shape)
    report["coverage_items"][0]["qa_approved_exemption"] = False
    assert any("qa_approved_exemption" in issue["path"] for issue in validate(report, shape))
    report["coverage_items"][0]["applicability"] = "APPLICABLE"
    assert any("target_refs" in issue["path"] for issue in validate(report, shape))
