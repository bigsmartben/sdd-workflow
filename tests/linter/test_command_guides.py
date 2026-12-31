"""Mutate installed Command and Guide sources without changing the checkout."""

import json
from pathlib import Path
import re
import shutil

import pytest

from linter.diagnostics import Finding
from linter.rules.prompts import structure

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = "contracts/roles.json"
TASKS = "templates/commands/tasks.md"
GUIDE = "templates/commands/implement/guides/feature.md"


@pytest.fixture
def prompts(tmp_path):
    shutil.copytree(ROOT / "templates/commands", tmp_path / "templates/commands")
    for name in (REGISTRY, "templates/prototype-template.md", "templates/agents-template.md",
                 "workflows/entry.md", "workflows/sdd/workflow.yml", "scripts/python/resolve_template.py",
                 "scripts/python/check_prerequisites.py", "scripts/python/setup_tasks.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    return tmp_path


def findings(root):
    registry = json.loads((root / REGISTRY).read_text(encoding="utf-8"))
    return list(structure.check(root, registry))


def test_installed_contract_needs_real_input_and_output(prompts):
    path = prompts / TASKS
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"## Input\n.*?## Goal", "## Input\n```text\n$ARGUMENTS\n```\n## Goal", text, flags=re.S)
    path.write_text(text.replace("## Output", "## Missing"), encoding="utf-8")
    errors = findings(prompts)
    for field in ("Input", "Output"):
        assert any(isinstance(e, Finding) and e.code == "PROMPT101" and e.path == TASKS
                   and field in e.reason for e in errors), errors


def test_registry_cannot_redirect_a_command_or_claim_another_guide(prompts):
    path = prompts / REGISTRY
    data = json.loads(path.read_text(encoding="utf-8"))
    commands = data["commands"]
    commands["sdd.tasks"].update(name="bug", command_path=".sdd/commands/bug.md",
                                  guides=commands["sdd.implement"]["guides"])
    path.write_text(json.dumps(data), encoding="utf-8")
    errors = findings(prompts)
    for code, key in (("PROMPT101", "name"), ("PROMPT101", "command_path"), ("ROLE301", "guides")):
        assert any(isinstance(e, Finding) and e.code == code and e.path == REGISTRY
                   and "sdd.tasks" in e.reason and key in e.reason for e in errors), errors


def test_command_metadata_cannot_reassign_authority(prompts):
    path = prompts / TASKS
    text = path.read_text(encoding="utf-8")
    matching = "operation: sdd.tasks\nrole: sdd-planner\n"
    path.write_text(text.replace("---\n", "---\n" + matching, 1), encoding="utf-8")
    assert not findings(prompts)
    conflicts = "operation: sdd.implement\nrole: sdd-implementer\nwrites: [product_implementation]\n"
    path.write_text(text.replace("---\n", "---\n" + conflicts, 1), encoding="utf-8")
    errors = findings(prompts)
    for key in ("role", "operation", "writes"):
        assert any(isinstance(e, Finding) and e.code == "PROMPT101" and e.path == TASKS
                   and key in e.reason for e in errors), errors


def test_support_files_must_match_the_registered_guide(prompts):
    feature = prompts / GUIDE
    orphan = "templates/commands/implement/other.md"
    shutil.copyfile(feature, prompts / orphan)
    shutil.copyfile(feature.with_name("bugfix.md"), feature)
    errors = findings(prompts)
    for path, detail in ((GUIDE, "FEATURE"), (orphan, "unregistered")):
        assert any(isinstance(e, Finding) and e.code == "ROLE301" and e.path == path
                   and detail in e.reason for e in errors), errors


def test_missing_guide_names_the_source_and_task(prompts):
    (prompts / GUIDE).unlink()
    assert any(isinstance(e, Finding) and e.code == "ROLE301" and e.path == GUIDE and "FEATURE" in e.reason
               for e in findings(prompts))


@pytest.mark.parametrize("key", ["writes", "permissions", "operation", "modes", "script", "handoffs"])
def test_guide_cannot_grant_authority(prompts, key):
    path = prompts / GUIDE
    path.write_text(f"---\n{key}: [product_implementation]\n---\n" + path.read_text(encoding="utf-8"),
                    encoding="utf-8")
    assert any(isinstance(e, Finding) and e.code == "ROLE301" and e.path == GUIDE and key in e.reason
               for e in findings(prompts))


def test_guide_cannot_supply_its_own_script(prompts):
    with (prompts / GUIDE).open("a", encoding="utf-8") as stream:
        stream.write("\nRun `{SCRIPT}`.\n")
    assert any(isinstance(e, Finding) and e.code == "ROLE301" and e.path == GUIDE and "{SCRIPT}" in e.reason
               for e in findings(prompts))


def test_external_command_paths_but_not_shared_facts(prompts):
    with (prompts / TASKS).open("a", encoding="utf-8") as stream:
        stream.write("\nUse sdd.specify's contract.json, docs/specify.md, .sdd/contracts/roles.json, "
                     "and .sdd/commands/implement/guides/refactor.md.\n")
    with (prompts / GUIDE).open("a", encoding="utf-8") as stream:
        stream.write("\nParent [instructions](../../implement.md).\n")
    assert not findings(prompts)
    for path, ref in ((TASKS, ".sdd/commands/specify.md"), (GUIDE, "../../research.md#what"),
                      (TASKS, "templates/commands/bug.md"), (TASKS, "./govern.md")):
        with (prompts / path).open("a", encoding="utf-8") as stream:
            stream.write(f"\nFollow [instructions]({ref}).\n")
        assert any(isinstance(e, Finding) and e.code == "ROLE202" and e.path == path
                   and ref.split("#")[0] in e.reason for e in findings(prompts))
