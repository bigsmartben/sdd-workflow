"""Exercise the repository acceptance lint through its CI entry point."""

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def run_lint(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "linter", *args], cwd=root, capture_output=True, text=True, check=False)


def test_shipped_acceptance_rules_pass():
    result = run_lint(ROOT)
    assert result.returncode == 0, result.stderr


@pytest.fixture
def checkout(tmp_path):
    for directory in ("linter", "scripts/python", "templates", "contracts", "workflows", ".github", "src", "docs", "skills"):
        shutil.copytree(ROOT / directory, tmp_path / directory, ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "tools").mkdir()
    shutil.copyfile(ROOT / "tools/prompt_sources.py", tmp_path / "tools/prompt_sources.py")
    (tmp_path / "tests/sdd_workflow").mkdir(parents=True)
    (tmp_path / "tests/skills").mkdir()
    (tmp_path / "tests/skills/test_sdd_connection.py").touch()
    for path in ("pyproject.toml", *(p.name for p in ROOT.glob("*.md"))):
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
    assert "SDD201 contracts/domain-rules.json" in result.stderr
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
    change("templates/refactor-template.json", lambda d: d["scope"]["included"].append("T-999"))
    change("contracts/work-package.schema.json", lambda d: d["then"]["properties"]["targets"]["additionalProperties"]
           ["properties"]["criteria"]["additionalProperties"]["required"].remove("observe"))
    change("templates/bug-template.json", lambda d: d.update(domain_rules_version="0.0.1"))
    change("contracts/requirement-contract.schema.json",
           lambda d: d["$defs"]["qaCoverageReport"]["properties"]["coverage_items"]["items"]["then"]["required"].clear())
    change("contracts/scenario-state.schema.json",
           lambda d: d["$defs"]["testReport"]["properties"]["case_bindings"]["items"]["required"].remove("layer"))
    change("contracts/evidence-record.schema.json", lambda d: d["required"].remove("actual_result"))
    change("contracts/evidence-record.schema.json",
           lambda d: d["properties"]["verification"]["properties"]["acceptance"]["properties"]["conditions"]
           ["items"]["required"].remove("dependency_digest"))
    change("contracts/uat-expectation.schema.json", lambda d: d["properties"].pop("verdict"))
    change("contracts/roles.json", lambda d: d["commands"]["sdd.converge"]["modes"]["AUDIT"]["writes"].append("product_implementation"))
    change("contracts/domain-rules.json", lambda d: d["domains"][0]["rules"][0]["deliverable_targets"].append("missing"))
    result = run_lint(checkout)
    assert result.returncode == 1
    for error in ("refactor-template.scope.included", "criteria.observe", "verification.acceptance.conditions.dependency_digest", "qaCoverageReport.coverage_items", "testReport.case_bindings.layer",
                  "SDD101", "SDD301", "SDD401", "OBL-999", "FR-001: unresolved reference DOM-WEB-UI-001",
                  "uat-template: stale contract", "completed without verified evidence",
                  "bug-template: stale domain_rules_version", "evidence.actual_result", "execution field verdict",
                  "AUDIT violates QA", "unknown deliverable missing"):
        assert error in result.stderr, result.stderr


def test_lint_parses_embedded_expressions_after_yaml_decoding(checkout):
    path = checkout / "workflows/sdd/workflow.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    states = workflow["steps"][0]["states"]
    states["apply-governance"]["params"]["decision_path"] = "{{ legacy }}"
    states["review-feature-governance"]["message"] = "Approve? ${steps.missing.data.proposal_summary}"
    path.write_text(yaml.safe_dump(workflow, sort_keys=False, width=100000), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    assert "legacy '{{ ... }}' template expression is forbidden" in result.stderr
    assert "unknown state 'missing'" in result.stderr


@pytest.mark.parametrize("kind", ["research", "refactor", "bug"])
def test_package_settlement_requires_matching_lint(checkout, kind):
    path = checkout / "workflows/sdd/workflow.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    name = f"lint-{kind}-coverage"
    workflow["steps"][0]["states"][name].pop("persist", None)
    path.write_text(yaml.safe_dump(workflow, sort_keys=False, width=100000), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    assert f"{name}: package settlement requires the matching lint check" in result.stderr, result.stderr


def test_workflow_lint_rejects_bypasses(checkout):
    path = checkout / "workflows/sdd/workflow.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    steps = workflow["steps"][0]["states"]
    workflow["inputs"]["delivery_intent"]["default"] = "build"
    steps["review-prototype"]["options"] = ["confirm-prototype", "approve-and-build", "reject"]
    steps["review-prototype"]["persist"][0]["when_choices"].append("defer")
    steps["review-prototype"]["binding"]["contract_digest"] = "$steps.specify.result.contract_digest"
    steps["lint-stage03-coverage"]["inputs"]["scope_snapshot"] = "$steps.specify.result"
    steps["lint-stage03-coverage"]["inputs"]["target_kind"] = "bug"
    steps["reassign-after-prerequisites"]["inputs"].pop("require_coverage_check")
    steps["assign-tasks"]["inputs"]["require_qa_review"] = True
    steps["implement"]["binding"]["scope"] = "$steps.tasks.result.authorized_refs"
    steps["resume-implement"]["evidence_optional_for"].append("COMPLETE")
    steps["refactor-revise"]["evidence_optional_for"].append("ALREADY_SATISFIED")
    steps["validate-accept-exit"]["inputs"]["record_signoff"] = "$steps.implement.result"
    steps["persist-bug-exit"]["inputs"]["authorization"] = ""
    steps["validate-prereq-review"]["inputs"]["expected_review_snapshot"] = "$steps.snapshot-task-review.data"
    steps["lint-bug-coverage"]["inputs"]["target_kind"] = "research"
    steps["lint-refactor-coverage"]["inputs"]["target_kind"] = "bug"
    steps["lint-research-coverage"]["inputs"]["effective_context"] = "$steps.research.result"
    # Bypass prototype gate check with an unconditional route to review-prototype.
    steps["review-freeze-check"]["rules"] = [{"to": "review-prototype"}]
    steps["confirm-partial-auth"]["persist"][0]["included"] = ["ALL"]
    steps["confirm-signoff"]["persist"][0]["when_choices"].append("reject")
    steps["review-feature-governance"]["persist"][0]["when_choices"].append("reject")
    steps["exit-deliver-check"]["rules"] = [{"to": "persist-deliver-exit"}]
    steps["validate-accept-exit"]["persist"]["state_path"] = "evidence/state/bug-exit.json"
    steps["validate-task-completion"]["inputs"]["evidence_records"] = "$steps.implement.result.evidence_records"
    steps["feature-charter-check"]["rules"] = [
        {
            "when": {
                "all": [
                    {"eq": ["$steps.govern-propose.result.outcome", "PROPOSAL_READY"]},
                    {"present": "$steps.authorize-delivery.persisted.decision_path"},
                ]
            },
            "to": "review-feature-governance",
        },
        {"to": "engineering-check"},
    ]
    steps["evaluate-cycle"]["inputs"]["bug_auth_outcome"] = ""
    path.write_text(yaml.safe_dump(workflow, sort_keys=False, width=100000), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    for error in ("delivery must not be authorized by default", "settlement requires explicit prototype approval",
                  "wrong approval options for design",
                  "review-prototype: contract_digest", "lint-stage03-coverage: scope_snapshot",
                  "lint-stage03-coverage: lint the current",
                  "reassign-after-prerequisites: require_coverage_check", "assign-tasks: require_coverage_check",
                  "implement: scope", "resume-implement: successful", "validate-prereq-review: expected_review_snapshot",
                  "lint-bug-coverage: lint the current", "lint-refactor-coverage: lint the current",
                  "lint-research-coverage: scope", "review-prototype: must be gated", "partial scope",
                  "misrouted ACCEPTANCE_SIGNOFF", "misrouted GOVERNANCE_DECISION",
                  "persist-deliver-exit: must be gated by converge",
                  "validate-accept-exit: wrong", "evidence_records missing resume-implement",
                  "refactor-revise: successful", "record_signoff missing confirm-signoff",
                  "authorization missing review-bug-triage",
                  "feature-charter-check: charter review must cover every delivery authorization path",
                  "evaluate-cycle: bug_auth_outcome must reflect both package and gate authorization"):
        assert error in result.stderr, result.stderr


def test_catalog_changes_require_new_version(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/python"))
    from linter.rules.sdd.contracts import check_version

    raw = (ROOT / "contracts/domain-rules.json").read_text(encoding="utf-8")
    before, after = json.loads(raw), json.loads(raw)
    after["description"] = "Only display text changed"
    assert not check_version(after, before)
    after["domains"][0]["rules"][0]["qa_positive_checks"].append("New condition")
    assert check_version(after, before)
    after["rules_version"] = "999.0.0"
    assert not check_version(after, before)
    assert check_version(before, after)


def test_active_rules_exemption_basis_and_task_refs(checkout):
    template = checkout / "templates/spec-template.json"
    spec = json.loads(template.read_text(encoding="utf-8"))
    rule = spec["domain_assessments"][0]["rule_bindings"][0]
    rule.update(applicability="NOT_APPLICABLE", not_applicable_reason="Display only. No CLI input.")
    template.write_text(json.dumps(spec), encoding="utf-8")
    good = run_lint(checkout)
    assert good.returncode == 0, good.stderr
    rule.update(not_applicable_reason="  ", severity="OPTIONAL")
    template.write_text(json.dumps(spec), encoding="utf-8")
    path = checkout / "templates/tasks-template.json"
    tasks = json.loads(path.read_text(encoding="utf-8"))
    tasks["tasks"][0]["refs"].append("OBL-999")
    path.write_text(json.dumps(tasks), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    for diagnostic in ("incomplete applicability basis", "severity mismatch", "T001: unresolved reference OBL-999"):
        assert diagnostic in result.stderr


@pytest.mark.parametrize("kind", ["deliver", "bug", "refactor"])
def test_exit_must_use_current_acceptance_version_and_plan(checkout, kind):
    path = checkout / "workflows/sdd/workflow.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    name = f"persist-{kind}-exit"
    inputs = workflow["steps"][0]["states"][name]["inputs"]
    inputs.pop("acceptance_version")
    inputs["plan_review"] = "$steps.validate-task-review.data"
    path.write_text(yaml.safe_dump(workflow, sort_keys=False, width=100000), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1, result.stderr
    for reason in ("acceptance_version must be 1", "plan_review must select"):
        assert f"SDD601 workflows/sdd/workflow.yml: {name}: {reason}" in result.stderr, result.stderr


def test_governance_drift_at_completion_blocks_verification_and_cycle(checkout):
    path = checkout / "workflows/sdd/workflow.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    steps = workflow["steps"][0]["states"]
    steps["stage07-check"]["rules"][0]["when"] = {
        "in": ["$implementation.outcome", ["COMPLETE", "PHASE_COMPLETED"]]
    }
    steps["evaluate-cycle"]["inputs"]["governance_valid"] = True
    path.write_text(yaml.safe_dump(workflow, sort_keys=False, width=100000), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    assert "stage07-check: condition" in result.stderr, result.stderr
    assert "evaluate-cycle: governance_valid" in result.stderr, result.stderr


def test_lint_blocks_stale_and_failed_routes_and_orphaned_inputs(checkout):
    path = checkout / "workflows/sdd/workflow.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    steps = workflow["steps"][0]["states"]
    workflow["inputs"].pop("goal")
    workflow["inputs"]["unauthorized"] = {"type": "string"}
    steps["recheck-governance-completion"]["inputs"]["require_ratified"] = False
    steps["gov-completion-check"]["rules"] = [{"to": "validate-task-completion"}]
    steps["exit-experiment-check"]["rules"] = [{"to": "validate-experiment-exit"}]
    steps["evaluate-cycle"]["inputs"].pop("experiment_exit")
    steps["evaluate-cycle"]["inputs"]["has_new_version_exit"] = True
    steps["evaluate-cycle"]["inputs"]["verified_exit"] = "$steps.persist-deliver-exit.persisted"
    steps["persist-refactor-exit"]["inputs"].pop("verification_request")
    steps["evaluate-cycle"]["inputs"]["handoff_outcome"] = "$steps.converge.result.outcome"
    steps["snapshot-prereq-review"]["inputs"].pop("acceptance_version")
    steps["review-prototype"]["binding"].pop("review_context")
    steps["review-bug-triage"]["binding"].pop("rule_decisions")
    steps["persist-deliver-exit"]["inputs"].pop("repair_entry")
    steps["validate-task-completion"]["inputs"]["test_reports"] = {
        "$ref": "steps.resume-implement.result.test_reports",
        "default": "$steps.implement.result.test_reports",
    }
    steps["stage07-check"]["rules"] = [
        {"when": {"eq": ["$steps.tasks.result.outcome", "ALREADY_SATISFIED"]}, "to": "recheck-governance-stage07"},
        {"to": "evaluate-cycle"},
    ]
    steps["exit-refactor-check"]["rules"] = [
        {"when": {"eq": ["$steps.converge.result.outcome", "BLOCKED"]}, "to": "persist-refactor-exit"},
        {"to": "exit-experiment-check"},
    ]
    steps["exit-experiment-check"]["rules"] = [{"to": "evaluate-experiment"}]
    steps["evaluate-experiment"]["next"] = "validate-experiment-exit"
    steps["validate-experiment-exit"]["next"] = "evaluate-cycle"
    steps["check-cleanup-post"]["inputs"]["phase"] = "pre_apply"
    steps["assign-check"]["rules"] = [{"to": "assign-tasks"}]
    path.write_text(yaml.safe_dump(workflow, sort_keys=False, width=100000), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    for diagnostic in ("SDD101", "SDD501", "SDD601", "inputs: require goal", "has_new_version_exit", "handoff_outcome",
                       "evaluate-cycle: verified_exit", "persist-refactor-exit: verification_request",
                       "evaluate-cycle: experiment_exit", "validate-experiment-exit: must be gated by converge",
                       "snapshot-prereq-review: acceptance_version", "review-prototype: review_context",
                       "review-bug-triage: rule_decisions", "persist-deliver-exit: repair_entry",
                       "validate-task-completion: test_reports", "stage07-check: condition",
                       "persist-refactor-exit: must be gated", "evaluate-experiment: must follow", "cleanup requires a post_apply",
                       "assign-tasks: must be gated", "recheck-governance-completion: ratification required",
                       "validate-task-completion: must be gated by recheck-governance-completion"):
        assert diagnostic in result.stderr, result.stderr


def test_real_entry_rejects_architecture_prompt_and_ci_drift(checkout):
    def replace(rel, old, new):
        path = checkout / rel
        text = path.read_text(encoding="utf-8")
        assert old in text
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    (checkout / "src/sdd_workflow/bad.py").write_text("from . import agents\nimport linter as policy\n", encoding="utf-8")
    (checkout / "scripts/python/bad.py").write_text(
        'import subprocess\nsubprocess.run(["python", "-m", "linter"])\n', encoding="utf-8"
    )
    (checkout / "scripts/python/extra.ps1").touch()
    (checkout / "src" / ("specify" + "_cli")).mkdir()
    replace("pyproject.toml", 'packages = ["src/sdd_workflow"]', 'packages = ["src/sdd_workflow", "linter"]')
    replace("templates/commands/tasks.md", "## Goal", "## What")
    replace("templates/commands/implement/guides/feature.md", "## What NOT", "## Handoffs")
    replace("contracts/roles.json", "implement/guides/feature.md", "implement/guides/wrong.md")
    replace(".github/workflows/lint.yml", "python -m linter", "python -m something")
    replace(".github/workflows/lint.yml", "docs/**/*.md", "missing/*.md")
    replace(".github/workflows/lint.yml", "contents: read", "contents: write")
    replace(".github/workflows/test.yml", "actions/checkout@", "actions/checkout@v")
    replace(".github/workflows/test.yml", "default: false", "default: true")
    result = run_lint(checkout)
    assert result.returncode == 1
    for diagnostic in ("ARCH101", "cannot invoke repository lint", "prohibited import agents", "prohibited import linter", "ARCH103", "extra.ps1",
                       "wheel.packages", "ARCH104", "PROMPT101", "incorrect implementation guide",
                       "duplicate heading", "PROMPT102", "CI101", "CI102", "CI103", "CI104",
                       "unpinned action", "Lint repository.run", "permissions must be read-only"):
        assert diagnostic in result.stderr, result.stderr


def test_real_git_entry_compares_catalog_and_io_to_base(checkout):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=checkout, text=True).strip()

    git("init", "-q")
    git("add", "contracts/domain-rules.json", "src")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", "Base")
    catalog = checkout / "contracts/domain-rules.json"
    data = json.loads(catalog.read_text(encoding="utf-8"))
    catalog.write_text(json.dumps(data, indent=4), encoding="utf-8")
    git("add", "contracts/domain-rules.json")
    valid = run_lint(checkout)
    assert valid.returncode == 0, valid.stderr
    data["domains"][0]["rules"][0]["qa_negative_checks"].append("Check denied roles")
    catalog.write_text(json.dumps(data), encoding="utf-8")
    (checkout / "src/sdd_workflow/bad.py").write_text("open('outside')\n", encoding="utf-8")
    git("add", "contracts/domain-rules.json", "src")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", "Regression")
    invalid = run_lint(checkout, "--base", git("rev-parse", "HEAD^1"), "--head", git("rev-parse", "HEAD"))
    assert invalid.returncode == 1
    assert "ARCH102 src/sdd_workflow/bad.py:1: open" in invalid.stderr
    assert "SDD601" in invalid.stderr and "advance rules_version" in invalid.stderr


def test_ordered_sections_ignore_fenced_examples_and_catch_duplicate_ordinals():
    from linter.rules.prompts.structure import sections

    valid = "## Goal\nG\n## What\n1. Action\n2. Verify\n~~~\n## Goal\n~~~\n## What NOT\nN\n## How to Verify\nV"
    assert not list(sections(valid))
    assert any("ordinals" in reason for reason in sections(valid.replace("2. Verify", "1. Verify")))


def test_pin_is_a_complete_case_insensitive_commit():
    from linter.rules.ci.actions import PINNED_SHA_RE

    assert PINNED_SHA_RE.search("actions/example@0123456789ABCDEF0123456789ABCDEF01234567")
    assert not PINNED_SHA_RE.search("actions/example@main")


def test_refactor_gate_must_use_reviewed_version(checkout):
    path = checkout / "workflows/sdd/workflow.yml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("$steps.lint-refactor-coverage.data.revision", "v1"), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode == 1
    assert "review-refactor-plan.version" in result.stderr


def test_real_entry_reports_role_model_drift(checkout):
    registry = checkout / "contracts/roles.json"
    data = json.loads(registry.read_text(encoding="utf-8"))
    del data["roles"]["sdd-architect"]["verification"]
    del data["field_ownership"]["requirement_contract"]["fields"]["prototype_html"]
    data["commands"]["sdd.specify"]["modes"]["CLASSIFY"]["writes"].append("requirement_contract.prototype")
    registry.write_text(json.dumps(data), encoding="utf-8")

    review = checkout / "docs/agent-guides/role-prompt-review.md"
    text = review.read_text(encoding="utf-8")
    review.write_text(text.replace("- **Output**", "- **What**", 1), encoding="utf-8")

    index = checkout / "templates/command-templates.json"
    catalog = json.loads(index.read_bytes())
    del catalog["Analyzer"]["analyze"]["guides"]["documentation"]
    index.write_text(json.dumps(catalog), encoding="utf-8")

    result = run_lint(checkout)
    assert result.returncode == 1, result.stderr
    for code, path, obj in (
        ("ROLE101", registry, "sdd-architect.verification"),
        ("ROLE201", review, "specify.Output"),
        ("ROLE201", index, "Analyzer.analyze.guides.documentation"),
        ("ROLE401", registry, "prototype_html"),
        ("ROLE501", registry, "sdd.specify.CLASSIFY"),
    ):
        prefix = f"{code} {path.relative_to(checkout).as_posix()}"
        assert any(line.startswith(prefix) and obj in line for line in result.stderr.splitlines()), result.stderr


def test_registered_mode_requires_a_call_site(checkout):
    registry = checkout / "contracts/roles.json"
    data = json.loads(registry.read_text(encoding="utf-8"))
    modes = data["commands"]["sdd.tasks"]["modes"]
    modes["UNUSED"] = modes["PLAN"]
    registry.write_text(json.dumps(data), encoding="utf-8")
    with (checkout / "templates/commands/tasks.md").open("a", encoding="utf-8") as prompt:
        prompt.write("\nUNUSED\n")
    result = run_lint(checkout)
    assert result.returncode == 1
    assert "SDD501 workflows/sdd/workflow.yml: sdd.tasks.UNUSED" in result.stderr


def test_lint_rejects_evidence_drift(checkout):
    path = checkout / "contracts/evidence-record.schema.json"
    schema = json.loads(path.read_bytes())
    fields = schema["properties"]["verification"]["properties"]
    fields["execution"]["required"].remove("argv_digest")
    fields["case_results"]["items"]["properties"]["status"]["enum"].remove("FAILED")
    path.write_text(json.dumps(schema))
    path = checkout / "src/sdd_workflow/core/roles.py"
    path.write_text(path.read_text(encoding="utf-8").replace("### Evidence", "### Other"), encoding="utf-8")
    result = run_lint(checkout)
    assert result.returncode
    output = result.stdout + result.stderr
    assert "verification.execution.argv_digest" in output
    assert "verification.case_results.status" in output
    assert "render ### Evidence once" in output
