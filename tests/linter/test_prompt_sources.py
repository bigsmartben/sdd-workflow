"""Exercise professional prompt validation against editable copies of the shipped sources."""

import json
from pathlib import Path
import re
import shutil

import pytest

from linter.rules.prompts import model
from tools.prompt_sources import CATALOG, PROMPTS, sources

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def index(tmp_path):
    shutil.copytree(ROOT / "templates", tmp_path / "templates")
    return json.loads((tmp_path / CATALOG).read_bytes())


def expect_finding(root, index, path, code, field=""):
    findings = list(model.check_sources(root, index))
    relative = path.relative_to(root).as_posix()
    assert any(f.code == code and f.path == relative and field in f.reason for f in findings), findings


def test_sources_keep_same_named_guides_under_their_own_commands(tmp_path, index):
    contracts = {s.key: s.path for s in sources(index) if s.kind == "guide" and s.name == "contract"}
    assert contracts == {
        "architect.govern.contract": f"{PROMPTS}/architect/govern/guides/contract.md",
        "implementer.implement.contract": f"{PROMPTS}/implementer/implement/guides/contract.md",
    }
    assert not list(model.check_sources(tmp_path, index))


def test_renamed_guide_reports_both_missing_and_unlisted_paths(tmp_path, index):
    expected = tmp_path / PROMPTS / "architect/govern/guides/contract.md"
    unlisted = expected.with_name("extra.md")
    expected.rename(unlisted)
    expect_finding(tmp_path, index, expected, "ROLE201")
    expect_finding(tmp_path, index, unlisted, "ROLE201")


@pytest.mark.parametrize("rel, field, code", [
    ("analyst/role.md", "Judgment principles", "ROLE101"),
    ("qa/verify/command.md", "What", "ROLE201"),
    ("implementer/implement/guides/contract.md", "Practice", "ROLE201"),
])
@pytest.mark.parametrize("change", ["missing", "blank", "duplicate"])
def test_each_required_section_occurs_once_with_content(tmp_path, index, rel, field, code, change):
    path = tmp_path / PROMPTS / rel
    text = path.read_text(encoding="utf-8")
    heading = f"## {field}\n"
    assert text.count(heading) == 1
    if change == "missing":
        changed = text.replace(heading, "")
    elif change == "blank":
        changed = re.sub(rf"^{heading}.*?(?=^## |\Z)", heading + "\n  \n\n", text, flags=re.M | re.S)
    else:
        changed = text + f"\n{heading}\nAnother instruction.\n"
    assert changed != text
    path.write_text(changed, encoding="utf-8")
    expect_finding(tmp_path, index, path, code, field)


@pytest.mark.parametrize("rel, code", [
    ("planner/role.md", "ROLE101"),
    ("analyst/prototype/command.md", "ROLE201"),
])
def test_reordered_sections_with_intact_bodies(tmp_path, index, rel, code):
    path = tmp_path / PROMPTS / rel
    first, second, *rest = path.read_text(encoding="utf-8").split("## ")[1:]
    path.write_text("".join("## " + part for part in (second, first, *rest)), encoding="utf-8")
    expect_finding(tmp_path, index, path, code)


def test_guide_cannot_add_a_command_section_before_practice(tmp_path, index):
    path = tmp_path / PROMPTS / "architect/govern/guides/contract.md"
    text = path.read_text(encoding="utf-8")
    path.write_text("## Output\n\nExtra deliverable.\n\n" + text, encoding="utf-8")
    expect_finding(tmp_path, index, path, "ROLE201")


@pytest.mark.parametrize("rel, template", [
    ("implementer/diagnose/command.md", "acceptance-template.json"),
    ("architect/govern/command.md", "decision-template.md"),
    ("implementer/implement/guides/cleanup.md", "cleanup-template.md"),
])
def test_templates_must_appear_in_output_or_guide_practice(tmp_path, index, rel, template):
    path = tmp_path / PROMPTS / rel
    text = path.read_text(encoding="utf-8")
    reference = f"`{template}`"
    assert reference in text
    text = text.replace(reference, "the form")
    if path.name == "command.md":
        text = text.replace("## Input\n", f"## Input\n\nRead {reference}.\n")
    else:
        text = f"Read {reference}.\n\n" + text
    path.write_text(text, encoding="utf-8")
    expect_finding(tmp_path, index, path, "ROLE201")


@pytest.mark.parametrize("rel, section, foreign", [
    ("analyst/specify/command.md", "Output", "uat-template.json"),
    ("implementer/implement/command.md", "Output", "cleanup-template.md"),
    ("implementer/implement/guides/contract.md", "Practice", "refactor-template.json"),
])
def test_cross_owner_templates_cannot_supplement_correct_bindings(tmp_path, index, rel, section, foreign):
    path = tmp_path / PROMPTS / rel
    text = path.read_text(encoding="utf-8")
    heading = f"## {section}\n"
    assert heading in text
    path.write_text(text.replace(heading, f"{heading}\nUse `{foreign}`.\n"), encoding="utf-8")
    expect_finding(tmp_path, index, path, "ROLE201")


@pytest.mark.parametrize("reference", [
    "templates/prompts/planner/tasks/command.md",
    "../../planner/tasks/command.md",
    ".sdd/commands/tasks.md",
])
def test_command_cannot_depend_on_another_prompt(tmp_path, index, reference):
    path = tmp_path / PROMPTS / "analyst/specify/command.md"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(f"\nFollow [the planning instructions]({reference}).\n")
    expect_finding(tmp_path, index, path, "ROLE202")
