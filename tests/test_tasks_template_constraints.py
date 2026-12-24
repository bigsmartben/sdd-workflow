"""Scaffold regressions for the three-stage Task work-package JSON contract."""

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


def _section(path: Path, start: str, end: str | None = None) -> str:
    text = path.read_text(encoding="utf-8")
    tail = text.split(start, 1)[1]
    if end is not None:
        tail = tail.split(end, 1)[0]
    return " ".join(tail.split())


def test_task_generation_preserves_frozen_authority():
    outline = _section(TASKS_COMMAND, "## Outline", "## Research planning")
    for clause in (
        "`contract.json`",
        "`prototype.html`",
        "`uat.json`",
        "Treat `contract.json`, `prototype.html`, and `uat.json` as read-only",
        "Do not read or infer a technical plan",
        "Implement owns those decisions",
    ):
        assert clause in outline, f"Missing Task input-boundary guidance: {clause}"
    assert "Required**: `plan.md`" not in outline


def test_task_generation_blocks_incomplete_or_conflicting_contracts():
    validation = _section(
        TASKS_COMMAND, "3. **Validate before generation**", "4. **Derive work packages**"
    )
    for clause in (
        "Reject duplicate or malformed source IDs/anchors",
        "Resolve every prototype and requirement reference",
        "Detect contradictions",
        "**STOP**",
        "do not write a new or partial `tasks.json`",
        "Do not invent or repair requirements",
        "`__SPECKIT_COMMAND_SPECIFY__`",
        "`__SPECKIT_COMMAND_CLARIFY__`",
    ):
        assert clause in validation, f"Missing Task blocking rule: {clause}"


def test_task_generation_requires_complete_contract_coverage():
    coverage = _section(
        TASKS_COMMAND, "6. **Prove complete coverage before writing**", "7. **Write `tasks.json` atomically**"
    )
    for clause in (
        "Every `FR-*`",
        "Every `SC-*`",
        "Every `data-spec-ref`",
        "Every `UAT-*`",
        "`verification_coverage` row naming its `layer`",
        "Never hand an objective condition to a `HUMAN` row",
        "at least one explicit user story, requirement",
        "Do **not** maintain a duplicate manual Contract Coverage table",
    ):
        assert clause in coverage, f"Missing Task coverage rule: {clause}"
    assert "exactly one `[UAT]`" not in coverage


def test_task_format_preserves_technology_neutral_boundaries():
    rules = _section(TASKS_COMMAND, "## Task Generation Rules", "## Done When")
    for clause in (
        "`FEATURE`",
        "`BUGFIX`",
        "`RESEARCH`",
        "`DEMO`",
        "`REFACTOR`",
        "`refs`",
        "Observable acceptance condition",
        "framework",
        "repository file path",
        "Implement owns the paths",
    ):
        assert clause in rules, f"Missing Task format rule: {clause}"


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
    tasks = " ".join(TASKS_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "**Verification is REQUIRED**",
        "### Verification obligations",
        "carries test-first obligations",
        "without an Agent session",
        "INTEGRATION row is owned by the task that completes the chain",
        "At least one DELIVERABLE row",
        "Do not generate new `UAT` tasks",
    ):
        assert clause in tasks, f"Missing Task verification rule: {clause}"
    for stale in ("Tests are OPTIONAL", "exactly one `[UAT]` execution task", "one task per `UAT-*`"):
        assert stale not in tasks, f"Stale Task rule: {stale}"
    assert "TEST]" not in tasks


def test_constitution_carries_the_verification_obligations():
    template = " ".join((REPO_ROOT / "templates" / "constitution-template.md").read_text(encoding="utf-8").split())
    command = " ".join((REPO_ROOT / "templates" / "commands" / "constitution.md").read_text(encoding="utf-8").split())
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
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "## Verification Obligations" in text, f"Expected Constitution reference in {path}"
    implement = " ".join(IMPLEMENT_COMMAND.read_text(encoding="utf-8").split())
    guides = {
        p.stem: " ".join(p.read_text(encoding="utf-8").split())
        for p in (REPO_ROOT / "templates" / "commands" / "implement" / "guides").glob("*.md")
    }
    assert set(guides) == {"feature", "bugfix", "research", "demo", "refactor"}
    assert "build-bound valid evidence is reused" in implement.lower()
    assert "Repeat runs from the same initial conditions" not in implement
    assert "partial failure, restart" not in implement
    converge = " ".join(CONVERGE_COMMAND.read_text(encoding="utf-8").split())
    assert "per Constitution's build-bound reuse rule" in converge
    assert "idempotency assertion for a retry" not in converge


def test_analyze_checks_all_contract_inventory_and_no_legacy_plan_artifact():
    text = " ".join(ANALYZE_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "`contract.json`, `prototype.html`, `uat.json`, and `tasks.json`",
        "**Prototype-anchor inventory**",
        "**UAT inventory**",
        "Every prototype anchor with zero associated UI `[FEATURE]` or `[DEMO]` task",
        "Every UAT with no responsible task coverage",
        "Keyword inference never counts as coverage",
    ):
        assert clause in text, f"Missing Analyze contract rule: {clause}"
    assert "spec.md, plan.md, and tasks.md" not in text
    assert "data-model.md + `Entity.field`" not in text


def test_implement_owns_automated_verification_and_preserves_read_only_uat_contract():
    text = " ".join(IMPLEMENT_COMMAND.read_text(encoding="utf-8").split())
    feature_guide = " ".join(
        (REPO_ROOT / "templates" / "commands" / "implement" / "guides" / "feature.md")
        .read_text(encoding="utf-8")
        .split()
    )
    for clause in (
        "Load ONLY the `guides/<type>.md` files required by `assigned_tasks`",
        "**Choose the technical approach**",
        "**Tests before code (mandatory)**",
        "without an Agent session",
        "**Cover real collaboration boundaries**",
        "sdd core read",
        "sdd core update",
        "`contract.json`, `uat.json`, and applicable `prototype.html` are byte-for-byte unchanged",
    ):
        assert clause in text, f"Missing Implement/UAT rule: {clause}"
    assert "reproduce its visual styling, layout, component hierarchy" in feature_guide
    assert "observe them fail because the target behavior is missing" in feature_guide
    assert "**REQUIRED**: Read plan.md" not in text


def test_implement_handles_scoped_and_blocked_runs_without_claiming_full_completion():
    text = " ".join(IMPLEMENT_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "Select the invocation scope from `$ARGUMENTS`",
        "`contract.json`, `uat.json`, and applicable `prototype.html` are byte-for-byte unchanged",
        "missing/unknown types, retired `BUILD`",
        "RETIRED_TASK_TYPE",
        "MISSING_TASK_TYPE",
        "INVALID_TASK_TYPE",
        "report `PARTIAL`, `BLOCKED`, `NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, or `SCOPE_EXCEEDED`",
        "report the contract conflict for `__SPECKIT_COMMAND_SPECIFY__`",
    ):
        assert clause in text, f"Missing Implement scope/failure rule: {clause}"
    assert "Verify all required tasks are completed" not in text
    assert "All tasks in tasks.md completed and marked `[X]`" not in text


def test_converge_uses_contract_and_uat_state_without_plan():
    text = " ".join(CONVERGE_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "frozen `contract.json` v2.0, `prototype.html`, and `uat.json` v1.0",
        "Treat each of the following as remaining work even when the task `status` is `COMPLETED`",
        "prototype anchor, UAT outcome",
        "Never rewrite the UAT baseline in Converge",
        "CONTRACT_CONFLICT",
    ):
        assert clause in text, f"Missing Converge contract rule: {clause}"
    assert "spec, plan, and tasks" not in text


def test_clarify_updates_and_validates_the_applicable_contract():
    text = " ".join(CLARIFY_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "Load and scan `contract.json` (v2.0) and `uat.json` (v1.0)",
        "Write the contract update as one validation transaction",
        "Every changed or newly referenced `data-spec-ref` resolves exactly once",
        "Every changed UAT resolves to an existing requirement",
        "Paths to all updated contract artifacts",
    ):
        assert clause in text, f"Missing Clarify contract rule: {clause}"
    assert "--require-contract" in text


def test_prototype_exemption_is_understood_by_all_contract_consumers():
    for path in (TASKS_COMMAND, ANALYZE_COMMAND, IMPLEMENT_COMMAND, CONVERGE_COMMAND, CLARIFY_COMMAND):
        text = path.read_text(encoding="utf-8")
        assert "NOT_APPLICABLE" in text, path


def test_task_and_downstream_commands_omit_parallel_marker():
    for path in (
        TASKS_COMMAND,
        IMPLEMENT_COMMAND,
        ANALYZE_COMMAND,
    ):
        text = " ".join(path.read_text(encoding="utf-8").split())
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
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "higher-numbered" in text
        assert "cycles" in text
        assert "only an earlier task ID" not in text
        assert "task-ID order by default" not in text
    text = " ".join(TASKS_COMMAND.read_text(encoding="utf-8").split())
    assert "maximum existing ID" in text
    assert "minimal direct" in text


def test_research_json_example_matches_tasks_schema():
    text = TASKS_COMMAND.read_text(encoding="utf-8")
    assert '"task_type": "RESEARCH"' in text
    assert '"mode": "CMP"' in text
    assert '"depends": []' in text


def test_research_cannot_replace_delivery_or_unlock_infeasible_work():
    for path in (TASKS_COMMAND, ANALYZE_COMMAND):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "Research never counts as delivery coverage" in text
    analyze = _section(ANALYZE_COMMAND, "### 4.")
    assert "duplicate IDs, missing dependencies, self-dependencies and cycles" in analyze
    assert "only directly on non-`RESEARCH` tasks" in analyze
    assert "without a supported alternative" in analyze
    implement = _section(IMPLEMENT_COMMAND, "## Outline")
    assert "INFEASIBLE" in implement and "UNRESOLVED" in implement
    assert "leave dependent delivery `PENDING`" in implement
    assert "allows dependent TECH evaluation" in implement
    assert "Decide autonomously even for high-impact or irreversible choices" in implement
    assert "Only Task may add tasks or change edges" in implement


def test_implement_isolates_failures_by_dependency_instead_of_parallel_marker():
    text = " ".join(IMPLEMENT_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "A task is ready only after every task ID in its `depends` array is `COMPLETED`",
        "skip any selected tasks that directly or transitively depend on it",
        "continue executing remaining selected tasks whose dependencies are satisfied",
    ):
        assert clause in text, f"Missing Implement dependency-isolation rule: {clause}"
    assert "non-parallel task" not in text
