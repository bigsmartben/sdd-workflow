"""Scaffold regressions for Task work-package JSON contract and Four-Element 9-command templates."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
COMMANDS_DIR = REPO_ROOT / "templates" / "commands"
TASKS_COMMAND = COMMANDS_DIR / "tasks.md"
TASKS_TEMPLATE = REPO_ROOT / "templates" / "tasks-template.json"
TASKS_SCHEMA = REPO_ROOT / "contracts" / "tasks.schema.json"
IMPLEMENT_COMMAND = COMMANDS_DIR / "implement.md"
ANALYZE_COMMAND = COMMANDS_DIR / "analyze.md"
CONVERGE_COMMAND = COMMANDS_DIR / "converge.md"
SPECIFY_COMMAND = COMMANDS_DIR / "specify.md"
GOVERN_COMMAND = COMMANDS_DIR / "govern.md"
GOVERN_TEMPLATE = REPO_ROOT / "templates" / "governance-template.json"


def _norm(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_all_nine_commands_follow_four_element_structure():
    expected = {"analyze", "bug", "converge", "govern", "implement", "refactor", "research", "specify", "tasks"}
    assert {p.stem for p in COMMANDS_DIR.glob("*.md")} == expected
    for name in expected:
        text = _norm(COMMANDS_DIR / f"{name}.md")
        for heading in ("## Goal", "## What", "## What NOT", "## How to Verify"):
            assert heading in text, (name, heading)


def test_task_generation_preserves_governance_and_typed_dag_contract():
    tasks = _norm(TASKS_COMMAND)
    for clause in (
        "sdd-planner",
        ".sdd/governance.json",
        "SYS/SUB/CMP",
        "ALREADY_SATISFIED",
        "verification_coverage[]",
        "FEATURE",
        "BUGFIX",
        "RESEARCH",
        "DEMO",
        "REFACTOR",
        "sdd core update --kind tasks --actor sdd.tasks --role sdd-planner",
    ):
        assert clause in tasks, clause
    assert "plan.md" not in tasks


def test_task_template_is_valid_json_schema_without_duplicate_coverage_table():
    tpl = json.loads(TASKS_TEMPLATE.read_text(encoding="utf-8"))
    schema = json.loads(TASKS_SCHEMA.read_text(encoding="utf-8"))
    assert tpl["schema_version"] == "1.0"
    assert tpl["artifact"] == "tasks"
    assert "verification_coverage" in tpl and len(tpl["verification_coverage"]) >= 2
    assert "research_evidence" in tpl
    assert "contract_coverage" not in tpl
    assert "assigned_tasks" not in tpl
    assert "current_batch" not in tpl
    assert schema["properties"]["schema_version"]["const"] == "1.0"
    assert set(schema["properties"]["tasks"]["items"]["properties"]["task_type"]["enum"]) == {
        "FEATURE", "BUGFIX", "RESEARCH", "DEMO", "REFACTOR",
    }


def test_governance_template_carries_verification_obligations_and_delivery_phase():
    tpl = json.loads(GOVERN_TEMPLATE.read_text(encoding="utf-8"))
    assert tpl["schema_version"] == "1.0"
    assert tpl["artifact"] == "governance"
    assert tpl["delivery_phase"]["phase"] == "ONLINE_MAINTENANCE"
    vo = tpl["verification_obligations"]
    assert vo["require_test_first"] is True
    assert vo["require_agent_independent_tests"] is True
    assert set(vo["layers"]) == {"UNIT", "INTEGRATION", "DELIVERABLE", "HUMAN"}
    govern = _norm(GOVERN_COMMAND)
    assert "PROPOSE" in govern and "APPLY" in govern
    assert ".sdd/governance.json" in govern


def test_implement_and_guides_enforce_assignment_and_five_guides():
    implement = _norm(IMPLEMENT_COMMAND)
    for clause in ("EXECUTE", "CLEANUP_APPLY", "EMPTY_TASK_SELECTION", "assigned_tasks", "SYS/SUB/CMP"):
        assert clause in implement, clause
    guides = {p.stem for p in (COMMANDS_DIR / "implement" / "guides").glob("*.md")}
    assert guides == {"feature", "bugfix", "research", "demo", "refactor"}


def test_analyze_converge_and_specify_cover_json_ssot_boundaries():
    analyze = _norm(ANALYZE_COMMAND)
    for clause in ("SPEC_REVIEW", "TASK_REVIEW", "sdd-qa", "qa_coverage_report", "Zero file writes"):
        assert clause in analyze, clause
    converge = _norm(CONVERGE_COMMAND)
    for clause in ("VERIFY", "AUDIT", "evidence/qa/", "frozen contract", "uat.json"):
        assert clause in converge, clause
    specify = _norm(SPECIFY_COMMAND)
    for clause in ("CLASSIFY", "CLARIFY", "AUTHOR", "contract.json", "uat.json", "NOT_APPLICABLE"):
        assert clause in specify, clause
