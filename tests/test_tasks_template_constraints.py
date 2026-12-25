"""Scaffold regressions for Task work-package JSON contract and architectural boundary discipline."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
TASKS_COMMAND = REPO_ROOT / "templates" / "commands" / "tasks.md"
TASKS_TEMPLATE = REPO_ROOT / "templates" / "tasks-template.json"
TASKS_SCHEMA = REPO_ROOT / "contracts" / "tasks.schema.json"
IMPLEMENT_COMMAND = REPO_ROOT / "templates" / "commands" / "implement.md"
ANALYZE_COMMAND = REPO_ROOT / "templates" / "commands" / "analyze.md"
CONVERGE_COMMAND = REPO_ROOT / "templates" / "commands" / "converge.md"
CLARIFY_COMMAND = REPO_ROOT / "templates" / "commands" / "clarify.md"


def _norm(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_task_generation_preserves_frozen_authority_and_anchors_to_architecture():
    tasks = _norm(TASKS_COMMAND)
    for clause in (
        "`contract.json`",
        "`prototype.html`",
        "`uat.json`",
        "as read-only authority",
        "SYS/SUB/CMP",
        "in-place evolution / call-chain consolidation",
        "ALREADY_SATISFIED",
    ):
        assert clause in tasks, f"Missing Task boundary/evolution guidance: {clause}"
    assert "Required**: `plan.md`" not in tasks
    assert "Do not read or infer a technical plan" not in tasks


def test_task_generation_blocks_incomplete_or_conflicting_contracts():
    tasks = _norm(TASKS_COMMAND)
    for clause in (
        "reject duplicate/malformed IDs or anchors",
        "contract contradictions",
        "**STOP** and do not write a new or partial `tasks.json`",
        "Do not invent or repair requirements",
        "`__SDD_COMMAND_SPECIFY__`",
        "`__SDD_COMMAND_CLARIFY__`",
    ):
        assert clause in tasks, f"Missing Task blocking rule: {clause}"


def test_task_generation_requires_complete_contract_coverage():
    tasks = _norm(TASKS_COMMAND)
    for clause in (
        "`FR-*`",
        "`SC-*`",
        "`data-spec-ref`",
        "`UAT-*`",
        "`verification_coverage[]`",
        "never hand an objective condition to a `HUMAN` row",
        "Do **not** maintain a duplicate manual Contract Coverage table",
    ):
        assert clause in tasks, f"Missing Task coverage rule: {clause}"
    assert "exactly one `[UAT]`" not in tasks


def test_task_format_preserves_five_typed_tasks_and_module_anchoring():
    tasks = _norm(TASKS_COMMAND)
    for clause in (
        "`FEATURE`",
        "`BUGFIX`",
        "`RESEARCH`",
        "`DEMO`",
        "`REFACTOR`",
        "`refs`",
        "owning `SYS/SUB/CMP` module boundary",
        "leaving line-level internal coding mechanics to `__SDD_COMMAND_IMPLEMENT__`",
    ):
        assert clause in tasks, f"Missing Task format rule: {clause}"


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


def test_verification_is_required_not_optional_and_never_a_task_type():
    tasks = _norm(TASKS_COMMAND)
    for clause in (
        "**Verification is REQUIRED**",
        "test-first standard-entry obligations without an Agent session",
        "`INTEGRATION` owned by the chain-completing task",
        "at least one `DELIVERABLE` row",
        "Do not generate new UAT tasks",
    ):
        assert clause in tasks, f"Missing Task verification rule: {clause}"
    for stale in ("Tests are OPTIONAL", "exactly one `[UAT]` execution task", "one task per `UAT-*`"):
        assert stale not in tasks, f"Stale Task rule: {stale}"
    assert "TEST]" not in tasks


def test_constitution_carries_the_verification_obligations():
    template = _norm(REPO_ROOT / "templates" / "constitution-template.md")
    command = _norm(REPO_ROOT / "templates" / "commands" / "constitution.md")
    for clause in (
        "## Verification Obligations",
        "MUST run from the project's standard test entry without an Agent session",
        "MUST be developed test-first",
        "Repeat runs from the same initial conditions MUST produce the same verdict",
        "reuse valid results, rerun only missing, invalidated, or failed checks",
        "Human acceptance MUST NOT substitute for engineering verification",
        "Never hand an objective condition to human acceptance",
    ):
        assert clause in template, f"Missing constitution obligation: {clause}"
    assert template.index("## Delivery Phase") < template.index("## Verification Obligations") < template.index("## Governance")
    assert "Never weaken or remove it" in command
    assert "Do not add it during a phase-only amendment" in command


def test_verification_rules_have_single_source_of_truth():
    for path in (TASKS_COMMAND, IMPLEMENT_COMMAND, ANALYZE_COMMAND, CONVERGE_COMMAND):
        text = _norm(path)
        assert "## Verification Obligations" in text, f"Expected Constitution reference in {path}"
    implement = _norm(IMPLEMENT_COMMAND)
    guides = {
        p.stem: _norm(p)
        for p in (REPO_ROOT / "templates" / "commands" / "implement" / "guides").glob("*.md")
    }
    assert set(guides) == {"feature", "bugfix", "research", "demo", "refactor"}
    assert "build-bound valid evidence is reused" in implement.lower()
    assert "Repeat runs from the same initial conditions" not in implement
    converge = _norm(CONVERGE_COMMAND)
    assert "per Constitution's build-bound reuse rule" in converge


def test_analyze_checks_all_contract_inventory_and_architectural_fit():
    text = _norm(ANALYZE_COMMAND)
    for clause in (
        "`contract.json`, `prototype.html`, `uat.json`, and `tasks.json`",
        "**Prototype-anchor inventory**",
        "**UAT inventory**",
        "Every prototype anchor with zero associated UI `[FEATURE]` or `[DEMO]` task",
        "Every UAT with no responsible task coverage",
        "Keyword inference never counts as coverage",
        "SYS/SUB/CMP",
    ):
        assert clause in text, f"Missing Analyze contract rule: {clause}"
    assert "spec.md, plan.md, and tasks.md" not in text


def test_implement_owns_automated_verification_and_escalates_irreversible_architecture():
    text = _norm(IMPLEMENT_COMMAND)
    feature_guide = _norm(REPO_ROOT / "templates" / "commands" / "implement" / "guides" / "feature.md")
    for clause in (
        "Load **ONLY** the `guides/<type>.md` files required by `assigned_tasks`",
        "**Choose the technical approach**",
        "**Tests before code (mandatory)**",
        "without an Agent session",
        "**Cover real collaboration boundaries**",
        "sdd core read",
        "sdd core update",
        "`contract.json`, `uat.json`, and applicable `prototype.html` are byte-for-byte unchanged",
        "irreversible architectural shift, cross-layer boundary change, or unapproved external dependency",
        "`NEEDS_DECISION` or `SCOPE_EXCEEDED`",
    ):
        assert clause in text, f"Missing Implement/UAT rule: {clause}"
    assert "Decide autonomously even for high-impact or irreversible choices" not in text
    assert "reproduce its visual styling, layout, component hierarchy" in feature_guide
    assert "observe them fail because the target behavior is missing" in feature_guide
    assert "**REQUIRED**: Read plan.md" not in text


def test_implement_handles_scoped_and_blocked_runs_without_claiming_full_completion():
    text = _norm(IMPLEMENT_COMMAND)
    for clause in (
        "Select the invocation scope from `$ARGUMENTS`",
        "`contract.json`, `uat.json`, and applicable `prototype.html` are byte-for-byte unchanged",
        "RETIRED_TASK_TYPE",
        "MISSING_TASK_TYPE",
        "INVALID_TASK_TYPE",
        "report `PARTIAL`, `BLOCKED`, `NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, `CONTRACT_CONFLICT`, or `SCOPE_EXCEEDED`",
        "report the contract conflict for `__SDD_COMMAND_SPECIFY__`",
    ):
        assert clause in text, f"Missing Implement scope/failure rule: {clause}"
    assert "Verify all required tasks are completed" not in text
    assert "All tasks in tasks.md completed and marked `[X]`" not in text


def test_converge_uses_contract_and_uat_state_and_audits_architecture_boundaries():
    text = _norm(CONVERGE_COMMAND)
    for clause in (
        "frozen `contract.json` v2.0, `prototype.html`, and `uat.json` v1.0",
        "Treat each of the following as remaining work even when the task `status` is `COMPLETED`",
        "prototype anchor, `UAT-###` outcome",
        "Never rewrite the UAT baseline in Converge",
        "architectural boundary erosion or additive bloat",
        "CONTRACT_CONFLICT",
    ):
        assert clause in text, f"Missing Converge contract rule: {clause}"
    assert "spec, plan, and tasks" not in text


def test_clarify_emits_bounded_gate_questions_and_atomic_contract_updates():
    text = _norm(CLARIFY_COMMAND)
    for clause in (
        "load `contract.json` (v2.0), `uat.json` (v1.0)",
        "in one atomic transaction via `sdd core update --kind contract --actor sdd.clarify --mode CLARIFY`",
        "Never run an internal multi-turn chat loop inside this Role",
        "every `data-spec-ref` resolves once and every `UAT-###` maps to valid requirements",
        "paths to all updated contract artifacts",
    ):
        assert clause in text, f"Missing Clarify contract rule: {clause}"
    assert "--require-contract" in text


def test_prototype_exemption_is_understood_by_all_contract_consumers():
    for path in (TASKS_COMMAND, ANALYZE_COMMAND, IMPLEMENT_COMMAND, CONVERGE_COMMAND, CLARIFY_COMMAND):
        text = path.read_text(encoding="utf-8")
        assert "NOT_APPLICABLE" in text, path


def test_task_and_downstream_commands_omit_parallel_marker():
    for path in (TASKS_COMMAND, IMPLEMENT_COMMAND, ANALYZE_COMMAND):
        text = _norm(path)
        for forbidden in (
            "[P]",
            "Parallel Opportunities",
            "parallel boundaries",
            "parallel markers",
            "Halt execution if any non-parallel task fails",
        ):
            assert forbidden not in text, f"Unexpected parallel marker {forbidden!r} in {path}"


def test_task_dependencies_are_independent_of_id_order():
    for path in (TASKS_COMMAND, IMPLEMENT_COMMAND, ANALYZE_COMMAND):
        text = _norm(path)
        assert "higher-numbered" in text
        assert "cycles" in text
        assert "only an earlier task ID" not in text
        assert "task-ID order by default" not in text
    text = _norm(TASKS_COMMAND)
    assert "maximum existing ID" in text
    assert "minimal direct" in text


def test_research_json_example_matches_tasks_schema():
    text = TASKS_COMMAND.read_text(encoding="utf-8")
    assert '"task_type": "RESEARCH"' in text
    assert '"mode": "CMP"' in text
    assert '"depends": []' in text


def test_research_cannot_replace_delivery_or_unlock_infeasible_work():
    for path in (TASKS_COMMAND, ANALYZE_COMMAND):
        text = _norm(path)
        assert "Research never counts as delivery coverage" in text
    analyze = _norm(ANALYZE_COMMAND)
    assert "duplicate IDs, missing dependencies, self-dependencies and cycles" in analyze
    assert "only directly on non-`RESEARCH` tasks" in analyze
    assert "without a supported alternative" in analyze
    implement = _norm(IMPLEMENT_COMMAND)
    assert "INFEASIBLE" in implement and "UNRESOLVED" in implement
    assert "leaving feasibility-dependent delivery `PENDING`" in implement
    assert "allows dependent `TECH` evaluation" in implement
    assert "Only Task (`__SDD_COMMAND_TASKS__`) may add tasks or change edges" in implement


def test_implement_isolates_failures_by_dependency_instead_of_parallel_marker():
    text = _norm(IMPLEMENT_COMMAND)
    for clause in (
        "A task is ready only after every task ID in its `depends` array is `COMPLETED`",
        "skip any selected tasks that directly or transitively depend on it",
        "continue executing remaining selected tasks whose dependencies are satisfied",
    ):
        assert clause in text, f"Missing Implement dependency-isolation rule: {clause}"
    assert "non-parallel task" not in text
