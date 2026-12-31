"""Mutate the review tree and raw registry independently of their renderers."""

import json
from pathlib import Path
import re
import shutil

import pytest

from linter.rules.prompts.model import OUTPUT_INDEX, check_outputs, check_roles, check_tree

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = "contracts/roles.json"
REVIEW = "docs/agent-guides/role-prompt-review.md"


@pytest.fixture
def registry():
    return json.loads((ROOT / REGISTRY).read_text(encoding="utf-8"))


def review_findings(tmp_path, registry, text):
    path = tmp_path / REVIEW
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return list(check_tree(tmp_path, registry))


def catalog_drift(tmp_path, text):
    """Compare a coordinated change to the table and definitions against the shipped catalog."""
    path = tmp_path / REVIEW
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    shutil.copytree(ROOT / "templates", tmp_path / "templates")
    return list(check_outputs(tmp_path, json.loads((ROOT / OUTPUT_INDEX).read_bytes())))


def test_professional_scenarios_do_not_require_individual_operations(registry):
    assert (len(registry["roles"]), len(registry["commands"])) == (5, 8)
    assert "sdd-analyzer" not in registry["roles"]
    assert "sdd.prototype" not in registry["commands"]
    assert registry["commands"]["sdd.research"]["role"] == "sdd-architect"
    assert "research" in json.loads((ROOT / OUTPUT_INDEX).read_bytes())["Implementer"]
    assert not list(check_roles(registry))
    assert not list(check_tree(ROOT, registry))


@pytest.mark.parametrize("key, value", [
    ("display_name", "Architect"), ("title", " "), ("summary", None),
    ("deliverable", ""), ("verification", []), ("boundaries", []), ("boundaries", ["limit", " "]),
])
def test_role_specific_principles_cannot_rely_on_renderer_defaults(registry, key, value):
    registry["roles"]["sdd-planner"][key] = value
    assert any(f.code == "ROLE101" and f.path == REGISTRY and f"sdd-planner.{key}" in f.reason
               for f in check_roles(registry))


def test_command_transfer_must_match_review_coverage_even_with_consistent_indexes(registry):
    registry["commands"]["sdd.research"]["role"] = "sdd-planner"
    registry["roles"]["sdd-architect"]["commands"].remove("sdd.research")
    registry["roles"]["sdd-planner"]["commands"].append("sdd.research")
    findings = list(check_tree(ROOT, registry))
    for role in ("Architect", "Planner"):
        assert any(f.code == "ROLE201" and f.path == REVIEW and f"{role}.coverage.research" in f.reason
                   for f in findings)


@pytest.mark.parametrize("pattern, replacement, code, subject", [
    (r"^### Analyst — .*", "### Analyst", "ROLE101", "Analyst"),
    (r"^#### `prototype`.*", "", "ROLE201", "Analyst.prototype"),
    (r"^#### `prototype`", "#### `specify`", "ROLE201", "Analyst.specify"),
    (r"\| QA \| uat,", "| QA | prototype, uat,", "ROLE201", "duplicate scenario 'prototype'"),
    (r"^- \*\*Input\*\* — .*", "- **Input** —   ", "ROLE201", "Analyst.specify.Input"),
    (r"^- \*\*Output\*\*", "- **What**", "ROLE201", "Analyst.specify.What"),
    (r"^- \*\*Constraints\*\*.*", "", "ROLE201", "Analyst.specify.Constraints"),
    (r"^- \*\*Judgment principles\*\*.*", "", "ROLE101", "Analyzer.Judgment principles"),
    (r"^#### `analyze`", "#### `analyze-tasks`", "ROLE201", "Analyzer.analyze occurs 0"),
    (r"^\| Analyze \|[^|]+", "| Analyze | ", "ROLE201", "Analyzer.analyze.Input"),
    (r"^(\| Analyze \|[^|]+\|).*", r"\1   |", "ROLE201", "Analyzer.analyze.What"),
    (r"^\| Analyze \|", "| Requirements consistency |", "ROLE201", "Analyzer.analyze.Analyze"),
    (r"^- `physical`", "- `logical`", "ROLE201", "Architect.blueprint.guides.logical"),
    (r"^- `cleanup` — .*", "- `cleanup` —   ", "ROLE201", "Implementer.implement.guides.cleanup"),
    (r"^(#### `blueprint` .*)", r"\1\n\n##### Misplaced Guides", "ROLE201", "Architect.blueprint.Input"),
    (r"^- `evaluation` — ", r"\g<0>Follow ../../templates/commands/bug.md. ", "ROLE202", "Implementer.research"),
    (r"^(- \*\*What\*\* — )", r"\1Follow [tasks](../../templates/commands/tasks.md). ", "ROLE202", "Analyst.specify"),
])
def test_design_drift(tmp_path, registry, pattern, replacement, code, subject):
    original = (ROOT / REVIEW).read_text(encoding="utf-8")
    text, count = re.subn(pattern, replacement, original, count=1, flags=re.M)
    assert count == 1
    findings = review_findings(tmp_path, registry, text)
    assert any(f.code == code and f.path == REVIEW and subject in f.reason for f in findings), findings


def test_deleting_both_label_and_definition_leaves_a_coverage_gap(tmp_path):
    text = (ROOT / REVIEW).read_text(encoding="utf-8").replace("specify, prototype |", "specify |", 1)
    text = re.sub(r"^#### `prototype`.*?(?=^### )", "", text, flags=re.M | re.S)
    assert any("Analyst.prototype" in error for error in catalog_drift(tmp_path, text))


@pytest.mark.parametrize("field", ["Output", "Constraints", "How to Verify"])
def test_analyze_needs_its_own_fields(tmp_path, registry, field):
    before, marker, after = (ROOT / REVIEW).read_text(encoding="utf-8").partition("### Consistency analysis Commands")
    text = before + marker + after.replace(f"- **{field}**", "- **Other**", 1)
    findings = review_findings(tmp_path, registry, text)
    assert any(f.code == "ROLE201" and f.path == REVIEW and f"Analyzer.analyze.{field}" in f.reason for f in findings)


@pytest.mark.parametrize("name", ["requirements", "architecture", "tasks", "implementation", "documentation"])
def test_analysis_guides_cannot_be_dropped_or_hidden_in_examples(tmp_path, name):
    original = (ROOT / REVIEW).read_text(encoding="utf-8")
    text, count = re.subn(rf"^- `{name}` — .*", r"```text\n\g<0>\n```", original, flags=re.M)
    assert count == 1
    assert any(f"Analyzer.analyze.guides.{name}" in error for error in catalog_drift(tmp_path, text))


def test_only_scoped_guide_sections_define_practices(tmp_path):
    original = (ROOT / REVIEW).read_text(encoding="utf-8")
    text = original.replace("##### Diagnosis Guides", "##### Examples")
    assert any("Implementer.diagnose.guides" in error for error in catalog_drift(tmp_path, text))


def test_shared_facts_and_operation_ids_are_allowed(tmp_path, registry):
    original = (ROOT / REVIEW).read_text(encoding="utf-8")
    marker = "- **Input** — "
    facts = "Use `tasks.json` from `sdd.tasks` and [schema](../../contracts/tasks.schema.json). "
    text = original.replace(marker, marker + facts, 1)
    assert text != original
    assert not review_findings(tmp_path, registry, text)


def test_example_and_comment_cannot_fill_a_missing_output(tmp_path, registry):
    original = (ROOT / REVIEW).read_text(encoding="utf-8")
    example = "```text\n- **Output** — Example\n```\n<!-- - **Output** — Old -->"
    text = re.sub(r"^- \*\*Output\*\*.*", example, original, count=1, flags=re.M)
    findings = review_findings(tmp_path, registry, text)
    assert any("Analyst.specify.Output" in f.reason for f in findings), findings


def test_syncing_the_file_cannot_transfer_professional_ownership_of_uat(tmp_path):
    original = (ROOT / REVIEW).read_text(encoding="utf-8")
    text = original.replace("| QA | uat, ", "| QA | ").replace("| specify, prototype |", "| specify, prototype, uat |")
    start = text.index("#### `uat`")
    end = text.index("#### `test-design`", start)
    insert = text.index("### Architect —")
    text = text[:insert] + text[start:end] + text[insert:start] + text[end:]
    failures = catalog_drift(tmp_path, text)
    assert any("QA.uat" in error for error in failures)
    assert any("Analyst.uat" in error for error in failures)
