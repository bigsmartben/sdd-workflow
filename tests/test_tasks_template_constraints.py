"""Scaffold regressions for the three-stage Task work-package contract."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
TASKS_COMMAND = REPO_ROOT / "templates" / "commands" / "tasks.md"
TASKS_TEMPLATE = REPO_ROOT / "templates" / "tasks-template.md"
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
    outline = _section(TASKS_COMMAND, "## Outline", "## Mandatory Post-Execution Hooks")
    for clause in (
        "`spec.md`",
        "`prototype.html`",
        "`uat.md`",
        "Treat `spec.md`, `prototype.html`, and `uat.md` as read-only",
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
        "do not write a new or partial `tasks.md`",
        "Do not invent or repair requirements",
        "`__SPECKIT_COMMAND_SPECIFY__`",
        "`__SPECKIT_COMMAND_CLARIFY__`",
    ):
        assert clause in validation, f"Missing Task blocking rule: {clause}"


def test_task_generation_requires_complete_contract_coverage():
    coverage = _section(
        TASKS_COMMAND, "6. **Prove complete coverage before writing**", "7. **Write `tasks.md`**"
    )
    for clause in (
        "Every `FR-*`",
        "Every `SC-*`",
        "Every `data-spec-ref`",
        "Every `UAT-*`",
        "verification row naming its layer",
        "Never hand an objective condition to a human row",
        "at least one explicit user story, requirement",
    ):
        assert clause in coverage, f"Missing Task coverage rule: {clause}"
    assert "exactly one `[UAT]`" not in coverage


def test_task_format_preserves_technology_neutral_boundaries():
    rules = _section(TASKS_COMMAND, "## Task Generation Rules", "## Done When")
    for clause in (
        "`[FEATURE]`",
        "`[BUGFIX]`",
        "`[RESEARCH]`",
        "`[DEMO]`",
        "`[REFACTOR]`",
        "`[UAT]`",
        "source references",
        "completion conditions",
        "framework",
        "repository file path",
        "Implement owns the paths",
    ):
        assert clause in rules, f"Missing Task format rule: {clause}"


def test_task_template_has_coverage_and_verification_sections():
    text = " ".join(TASKS_TEMPLATE.read_text(encoding="utf-8").split())
    for clause in (
        "## Contract Coverage",
        "| Source Kind | Source ID | Task IDs | Coverage Note |",
        "## Verification Coverage",
        "| Condition | Source | Kind | Layer | Responsible Task | Depends | Done when |",
        "Every objective UAT condition must have a Verification Coverage row",
        "chooses the technical approach, repository paths, and testing mechanisms",
    ):
        assert clause in text, f"Missing Task template structure: {clause}"
    for stale in (
        "## Phase [N+1]: UAT Execution",
        "EVD-### UAT_EXECUTION records PASSED",
        "Every UAT must have exactly one `[UAT]` task",
    ):
        assert stale not in text, f"Stale UAT-execution structure: {stale}"


def test_verification_is_required_not_optional_and_never_a_task_type():
    tasks = " ".join(TASKS_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "**Verification is REQUIRED**",
        "### Verification obligations",
        "carries test-first obligations",
        "without an Agent session",
        "INTEGRATION row is owned by the task that completes the chain",
        "At least one DELIVERABLE row",
        "Do not generate new `[UAT]` tasks",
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
    for path in (TASKS_COMMAND, TASKS_TEMPLATE, IMPLEMENT_COMMAND, ANALYZE_COMMAND, CONVERGE_COMMAND):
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
        "`spec.md`, `prototype.html`, `uat.md`, and `tasks.md`",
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
        "**Legacy `[UAT]` tasks**",
        "treat `uat.md` as strictly read-only",
        "Never treat `FAILED`, `NOT_RUN`, or `UNVERIFIABLE` as completion",
    ):
        assert clause in text, f"Missing Implement/UAT rule: {clause}"
    assert "reproduce its visual styling, layout, component hierarchy" in feature_guide
    assert "observe them fail because the target behavior is missing" in feature_guide
    assert "**REQUIRED**: Read plan.md" not in text


def test_implement_handles_scoped_and_blocked_runs_without_claiming_full_completion():
    text = " ".join(IMPLEMENT_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "Select the invocation scope from `$ARGUMENTS`",
        "`uat.md` is byte-for-byte unchanged",
        "missing/unknown types, retired `[BUILD]`",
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
        "frozen `spec.md`, `prototype.html`, and `uat.md`",
        "Treat each of the following as remaining work even when the task checkbox is checked",
        "prototype anchor, UAT outcome",
        "Never rewrite the UAT baseline in Converge",
        "CONTRACT_CONFLICT",
    ):
        assert clause in text, f"Missing Converge contract rule: {clause}"
    assert "spec, plan, and tasks" not in text


def test_clarify_updates_and_validates_the_applicable_contract():
    text = " ".join(CLARIFY_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "Load and scan `spec.md` and `uat.md`",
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
        assert "N/A" in text, path
        assert "legacy" in text, path


def test_task_and_downstream_commands_omit_parallel_marker():
    docs_complex_features = REPO_ROOT / "docs" / "how-to" / "complex-features.md"
    for path in (
        TASKS_COMMAND,
        TASKS_TEMPLATE,
        IMPLEMENT_COMMAND,
        ANALYZE_COMMAND,
        docs_complex_features,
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
    for path in (TASKS_COMMAND, TASKS_TEMPLATE, IMPLEMENT_COMMAND, ANALYZE_COMMAND):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "higher-numbered" in text
        assert "cycles" in text
        assert "only an earlier task ID" not in text
        assert "task-ID order by default" not in text
    for path in (TASKS_COMMAND, TASKS_TEMPLATE):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "maximum existing ID" in text
        assert "minimal direct" in text


def test_research_checklist_examples_share_the_task_contract():
    for path in (TASKS_COMMAND, TASKS_TEMPLATE):
        examples = re.findall(r"^- \[ \] T\d+ .*?\[RESEARCH\].*$", path.read_text(encoding="utf-8"), re.MULTILINE)
        assert examples
        for example in examples:
            assert re.fullmatch(
                r"- \[ \] T\d{3,} (?:\[US\d+\] )?\[RESEARCH\] [^|]+"
                r" \| Mode: (SYS|SUB|CMP|MOD|TECH) \| Refs: [^|]+"
                r" \| Depends: (none|T\d+(?:, T\d+)*) \| Done when: .+",
                example,
            )


def test_research_cannot_replace_delivery_or_unlock_infeasible_work():
    for path in (TASKS_COMMAND, TASKS_TEMPLATE, ANALYZE_COMMAND):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "Research never counts as delivery coverage" in text
    analyze = _section(ANALYZE_COMMAND, "### 4.")
    assert "duplicate IDs, missing dependencies, self-dependencies and cycles" in analyze
    assert "only directly on non-`RESEARCH` tasks" in analyze
    assert "without a supported alternative" in analyze
    implement = _section(IMPLEMENT_COMMAND, "## Outline")
    assert "INFEASIBLE" in implement and "UNRESOLVED" in implement
    assert "leave dependent delivery unchecked" in implement
    assert "allows dependent TECH evaluation" in implement
    assert "Decide autonomously even for high-impact or irreversible choices" in implement
    assert "Only Task may add tasks or change edges" in implement


def test_implement_isolates_failures_by_dependency_instead_of_parallel_marker():
    text = " ".join(IMPLEMENT_COMMAND.read_text(encoding="utf-8").split())
    for clause in (
        "A task is ready only after every task ID in its `Depends:` field is complete",
        "skip any selected tasks that directly or transitively depend on it",
        "continue executing remaining selected tasks whose dependencies are satisfied",
    ):
        assert clause in text, f"Missing Implement dependency-isolation rule: {clause}"
    assert "non-parallel task" not in text

