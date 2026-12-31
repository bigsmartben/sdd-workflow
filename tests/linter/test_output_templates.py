"""The installed output index and the professional ownership tree must agree."""

import json
from pathlib import Path
import shutil

import pytest

from linter.rules.prompts.model import OUTPUT_INDEX, REVIEW, check_outputs

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def index():
    return json.loads((ROOT / OUTPUT_INDEX).read_bytes())


def test_template_index_covers_each_scenario(index):
    assert {role: set(commands) for role, commands in index.items()} == {
        "Analyst": {"specify", "prototype"},
        "Architect": {"blueprint", "govern"},
        "Planner": {"tasks"},
        "Implementer": {"research", "diagnose", "retirement", "implement", "automate", "experiment", "demo"},
        "QA": {"uat", "test-design", "verify", "audit"},
        "Analyzer": {"analyze"},
    }
    commands = {key: spec for group in index.values() for key, spec in group.items()}
    types = json.loads((ROOT / "contracts/domain-rules.json").read_bytes())["requirement_types"]
    assert {key: set(spec["guides"]) for key, spec in commands.items() if "guides" in spec} == {
        "specify": {name.lower().replace("/", "-") for name in types},
        "prototype": {"visual", "interaction", "state", "accessibility"},
        "blueprint": {"logical", "physical", "engineering", "data", "runtime", "evolution"},
        "govern": {"ownership", "dependency", "contract", "quality", "lifecycle"},
        "research": {"evaluation", "experiment-design"},
        "diagnose": {"reproduction", "root-cause"},
        "implement": {"design", "contract", "feature", "bugfix", "refactor", "cleanup", "implement-rules"},
        "analyze": {"requirements", "architecture", "tasks", "implementation", "documentation"},
    }
    assert all(forms == [] for spec in index["Analyst"].values() for forms in spec["guides"].values())
    assert commands["diagnose"]["templates"] == ["bug-template.json", "acceptance-template.json"]
    assert commands["blueprint"]["templates"] == commands["govern"]["templates"] == ["governance-template.json"]
    assert {key: spec["attachments"] for key, spec in commands.items() if "attachments" in spec} == {
        key: ["decision-template.md"] for key in ("blueprint", "govern", "research", "implement")
    }
    assert commands["analyze"]["guides"]["documentation"] == []
    assert not list(check_outputs(ROOT, index))


def test_architecture_template_offers_three_levels_and_five_questions(index):
    name, = index["Analyzer"]["analyze"]["guides"]["architecture"]
    text = (ROOT / "templates" / name).read_text(encoding="utf-8")
    rows = [line.strip("|").split("|") for line in text.splitlines() if line.startswith("|")]
    levels = {row[0].strip(): row[1:] for row in rows}
    assert [column.strip().split()[0] for column in levels["Level"]] == list("SOLID")
    for key in ("SYS", "SUB", "CMP"):
        assert len(levels[key]) == 5 and all(cell.strip() for cell in levels[key])


def test_misplaced_and_swapped_outputs_are_detected(index):
    index["Analyst"]["uat"] = index["QA"].pop("uat")
    guides = index["Analyzer"]["analyze"]["guides"]
    guides["tasks"], guides["architecture"] = guides["architecture"], guides["tasks"]
    failures = list(check_outputs(ROOT, index))
    for path in ("Analyst.uat", "QA.uat", "Analyzer.analyze.guides.tasks", "Analyzer.analyze.guides.architecture"):
        assert any(path in error for error in failures)


def test_guide_scope_and_attachment_kind_cannot_drift(index):
    engineering = index["Implementer"]
    engineering["implement"]["guides"]["experiment-design"] = engineering["research"]["guides"].pop("experiment-design")
    engineering["cleanup"] = {"templates": engineering["implement"]["guides"].pop("cleanup")}
    govern = index["Architect"]["govern"]
    govern["templates"].extend(govern.pop("attachments"))
    failures = list(check_outputs(ROOT, index))
    for path in ("research.guides.experiment-design", "implement.guides.experiment-design",
                 "implement.guides.cleanup", "Implementer.cleanup", "govern.attachments", "govern.templates"):
        assert any(path in error for error in failures)


@pytest.mark.parametrize("value", [
    ["spec-template.json"], {}, {"templates": None}, {"templates": "spec-template.json"},
    {"templates": ["spec-template.json", "spec-template.json"]}, {"templates": ["../spec-template.json"]},
    {"templates": ["spec-template.json"], "guides": [{"name": "extra"}]},
])
def test_invalid_or_legacy_command_bindings_fail_at_the_affected_path(index, value):
    index["Analyst"]["specify"] = value
    failures = list(check_outputs(ROOT, index))
    assert failures and all("Analyst.specify" in error for error in failures)


@pytest.fixture
def catalog_root(tmp_path):
    (tmp_path / REVIEW).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / REVIEW, tmp_path / REVIEW)
    shutil.copytree(ROOT / "templates", tmp_path / "templates")
    return tmp_path


@pytest.mark.parametrize("template, reason", [
    ("spec-template.json", "conflicting professional owners"),
    ("decision-template.md", "both an output and a shared attachment"),
])
def test_matching_links_cannot_transfer_ownership_or_promote_attachments(catalog_root, index, template, reason):
    review = catalog_root / REVIEW
    text = review.read_text(encoding="utf-8").replace("uat-template.json", template)
    review.write_text(text, encoding="utf-8")
    index["QA"]["uat"]["templates"] = [template]
    assert any(template in error and reason in error for error in check_outputs(catalog_root, index))


def test_missing_empty_and_unreferenced_assets_are_detected(catalog_root, index):
    (catalog_root / "templates/decision-template.md").unlink()
    (catalog_root / "templates/test-design-template.md").write_text("  ", encoding="utf-8")
    (catalog_root / "templates/unused-template.md").write_text("Unused", encoding="utf-8")
    failures = list(check_outputs(catalog_root, index))
    assert any("decision-template.md" in f for f in failures)
    assert any("test-design-template.md" in f for f in failures)
    assert any("unused-template.md" in f for f in failures)
