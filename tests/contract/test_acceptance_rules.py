"""Exercise the repository acceptance lint through its CI entry point."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ".github/scripts/check_acceptance_rules.py"


def run_lint(root: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "ACCEPTANCE_DIFF_BASE": ""}
    return subprocess.run([sys.executable, SCRIPT], cwd=root, env=env, capture_output=True, text=True, check=False)


def test_shipped_acceptance_rules_pass():
    result = run_lint(ROOT)
    assert result.returncode == 0, result.stderr


@pytest.fixture
def checkout(tmp_path):
    for path in (
        SCRIPT,
        ".github/scripts/acceptance_contracts.py",
        ".github/scripts/acceptance_workflow.py",
        "scripts/python/data_contracts.py",
        "workflows/sdd/workflow.yml",
        *(p.relative_to(ROOT) for p in ROOT.glob("contracts/*.json")),
        *(p.relative_to(ROOT) for p in ROOT.glob("templates/*.json")),
    ):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, tmp_path / path)
    return tmp_path


def test_lint_rejects_contract_and_catalog_drift(checkout):
    tmp_path = checkout

    contract = tmp_path / "contracts/requirement-contract.schema.json"
    schema = json.loads(contract.read_text(encoding="utf-8"))
    props = schema["properties"]
    schema["required"].remove("delivery_obligations")
    props["requirement_types"]["items"]["enum"].remove("PROTOTYPE")
    props["requirement_types"]["items"]["enum"].append("NEW_TYPE")
    obligation = props["delivery_obligations"]["items"]
    obligation["properties"]["kind"]["enum"].remove("FEATURE")
    obligation["properties"]["kind"]["enum"].append("NEW_KIND")
    obligation["required"].remove("acceptance_criteria")
    obligation["properties"]["verification_layers"]["minItems"] = 0
    contract.write_text(json.dumps(schema), encoding="utf-8")

    path = tmp_path / "contracts/domain-rules.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    catalog["requirement_types"]["FEATURE"]["type_id"] = "BUGFIX"
    catalog["requirement_types"]["FEATURE"]["minimum_qa_checks"] = [" "]
    catalog["custom_domain_policy"]["generic_required_checks"] = [" "]
    domains = catalog["domains"]
    domains.append(domains[0])
    domains[0]["rules"][0]["qa_positive_checks"] = [" "]
    cross = catalog["cross_domain_rules"][0]
    cross["domain_ids"][0] = "DOM-UNKNOWN"
    cross["deliverable_targets"] = [" "]
    cross["qa_negative_checks"] = [" "]
    path.write_text(json.dumps(catalog), encoding="utf-8")

    result = run_lint(tmp_path)
    assert result.returncode == 1
    for diagnostic in (
        "NEW_TYPE has no acceptance rules",
        "PROTOTYPE is not a contract requirement type",
        "require nonempty delivery_obligations",
        "FEATURE.type_id must match",
        "FEATURE allows unknown obligation kind FEATURE",
        "No requirement type covers obligation kind NEW_KIND",
        "require nonempty acceptance_criteria",
        "require nonempty verification_layers",
        "FEATURE.minimum_qa_checks",
        "custom_domain_policy.generic_required_checks",
        "Duplicate domain ID",
        "Duplicate rule ID",
        "unknown domain DOM-UNKNOWN",
        "deliverable_targets",
        "qa_positive_checks",
        "qa_negative_checks",
    ):
        assert diagnostic in result.stderr, result.stderr

    path.write_text("{}", encoding="utf-8")
    result = run_lint(tmp_path)
    assert result.returncode == 1
    assert "Invalid domain-rules.json" in result.stderr


def test_cross_file_evidence_and_scope(checkout):
    def change(path, edit):
        file = checkout / path
        data = json.loads(file.read_text(encoding="utf-8"))
        edit(data)
        file.write_text(json.dumps(data), encoding="utf-8")

    change("templates/spec-template.json", lambda d: d["scope_items"][0]["obligation_refs"].append("OBL-999"))
    change("templates/spec-template.json", lambda d: d["requirements"][0]["rule_refs"].append("DOM-WEB-UI-001"))
    change("templates/uat-template.json", lambda d: d.update(contract_revision="v99"))
    change("templates/tasks-template.json", lambda d: d["tasks"][0].update(status="COMPLETED"))
    change("templates/bug-template.json", lambda d: d.update(domain_rules_version="0.0.1"))
    change("contracts/evidence-record.schema.json", lambda d: d["required"].remove("actual_result"))
    change("contracts/uat-expectation.schema.json", lambda d: d["properties"].pop("verdict"))
    change("contracts/roles.json", lambda d: d["commands"]["sdd.analyze"]["modes"]["TASK_REVIEW"]["writes"].append("product_implementation"))
    change("contracts/domain-rules.json", lambda d: d["domains"][0]["rules"][0]["deliverable_targets"].append("missing"))
    result = run_lint(checkout)
    assert result.returncode == 1
    for error in ("OBL-999", "FR-001: unresolved reference DOM-WEB-UI-001",
                  "uat-template: stale contract", "completed without verified evidence",
                  "bug-template: stale domain_rules_version", "evidence.actual_result", "execution field verdict",
                  "TASK_REVIEW violates QA", "unknown deliverable missing"):
        assert error in result.stderr, result.stderr


def test_lint_parses_embedded_expressions_after_yaml_decoding(checkout):
    path = checkout / "workflows/sdd/workflow.yml"
    text = path.read_text(encoding="utf-8")
    # YAML decodes a doubled quote in a single-quoted scalar as one quote.
    text = text.replace("review-feature-governance.output.persisted.decision_path | default(\"\")",
                        "review-feature-governance.output.persisted.decision_path | default('')")
    text = text.replace("steps.validate-governance-proposal.output.data.proposal_summary",
                        "steps.missing.output.data.proposal_summary")
    path.write_text(text, encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    assert "apply-governance.input.args: unclosed expression" in result.stderr
    assert "unknown step reference steps.missing" in result.stderr


@pytest.mark.parametrize("kind", ["research", "refactor", "bug"])
def test_package_settlement_requires_matching_qa(checkout, kind):
    path = checkout / "workflows/sdd/workflow.yml"
    text = path.read_text(encoding="utf-8")
    name = f"validate-{kind}-qa-coverage"
    before, after = text.split(f"- id: {name}\n")
    after = after.replace("persist: {review: package}", "", 1)
    path.write_text(before + f"- id: {name}\n" + after, encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    assert f"{name}: package settlement requires the matching QA check" in result.stderr, result.stderr


def test_workflow_lint_rejects_bypasses(checkout):
    path = checkout / "workflows/sdd/workflow.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))

    def index(seq):
        for step in seq:
            yield step["id"], step
            for branch in ("steps", "then", "else"):
                yield from index(step.get(branch, []))

    steps = dict(index(workflow["steps"]))
    workflow["inputs"]["delivery_intent"]["default"] = "build"
    steps["review-prototype"]["options"] = ["confirm-prototype", "approve-and-build", "reject"]
    steps["review-prototype"]["persist"][0]["when_choices"].append("defer")
    steps["review-prototype"]["binding"]["contract_digest"] = "{{ steps.specify.output.result.contract_digest }}"
    steps["validate-stage03-qa-coverage"]["inputs"]["scope_snapshot"] = "{{ steps.qa-spec-review.output.result }}"
    steps["stage03-after-qa"]["condition"] = "{{ true }}"
    steps["reassign-after-prerequisites"]["inputs"].pop("require_coverage_check")
    steps["assign-tasks"]["inputs"]["require_qa_review"] = False
    steps["implement"]["binding"]["scope"] = "{{ steps.tasks.output.result.authorized_refs }}"
    steps["resume-implement"]["evidence_optional_for"].append("COMPLETE")
    steps["refactor-revise"]["evidence_optional_for"].append("ALREADY_SATISFIED")
    steps["validate-accept-exit"]["inputs"]["record_signoff"] = "{{ steps.implement.output.result }}"
    steps["persist-bug-exit"]["inputs"]["authorization"] = ""
    steps["validate-prereq-review"]["inputs"]["expected_review_snapshot"] = "{{ steps.snapshot-task-review.output.data }}"
    steps["validate-bug-qa-coverage"]["inputs"]["require_coverage_report"] = False
    steps["validate-refactor-qa-coverage"]["inputs"]["qa_review_result"] = "{{ steps.refactor.output.result }}"
    steps["validate-research-qa-coverage"]["inputs"]["effective_context"] = "{{ steps.qa-research-review.output.result }}"
    # The expected predicate is still present but no longer necessary.
    gate = steps["gate2-freeze"]
    gate["condition"] = gate["condition"][:-2] + " or true }}"
    steps["confirm-partial-auth"]["persist"][0]["included"] = ["ALL"]
    steps["confirm-signoff"]["persist"][0]["when_choices"].append("reject")
    steps["review-feature-governance"]["persist"][0]["when_choices"].append("reject")
    steps["validate-deliver-exit"]["condition"] = "{{ true }}"
    steps["validate-accept-exit"]["persist"]["state_path"] = "evidence/state/bug-exit.json"
    steps["validate-task-completion"]["inputs"]["evidence_records"] = "{{ steps.implement.output.result.evidence_records }}"
    path.write_text(yaml.safe_dump(workflow, sort_keys=False, width=100000), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    for error in ("delivery must not be authorized by default", "settlement requires explicit prototype approval",
                  "wrong approval options for design",
                  "review-prototype: contract_digest", "validate-stage03-qa-coverage: scope_snapshot",
                  "validate-stage03-qa-coverage: must be gated by qa-spec-review",
                  "reassign-after-prerequisites: require_coverage_check", "assign-tasks: require_coverage_check",
                  "implement: scope", "resume-implement: successful", "validate-prereq-review: expected_review_snapshot",
                  "validate-bug-qa-coverage: independent", "validate-refactor-qa-coverage: qa_review_result",
                  "validate-research-qa-coverage: scope", "review-prototype: must be gated", "partial scope",
                  "misrouted ACCEPTANCE_SIGNOFF", "misrouted GOVERNANCE_DECISION",
                  "persist-deliver-exit: must be gated by converge",
                  "validate-accept-exit: wrong", "evidence_records missing resume-implement",
                  "refactor-revise: successful", "record_signoff missing confirm-signoff",
                  "authorization missing review-bug-triage"):
        assert error in result.stderr, result.stderr


def test_catalog_changes_require_new_version(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/python"))
    monkeypatch.syspath_prepend(str(ROOT / ".github/scripts"))
    from acceptance_contracts import check_version

    raw = (ROOT / "contracts/domain-rules.json").read_text(encoding="utf-8")
    before, after = json.loads(raw), json.loads(raw)
    after["description"] = "Only display text changed"
    assert not check_version(after, before)
    after["domains"][0]["rules"][0]["qa_positive_checks"].append("New condition")
    assert check_version(after, before)
    after["rules_version"] = "999.0.0"
    assert not check_version(after, before)
    assert check_version(before, after)
