"""Scaffold checks for the converge command's task-assessment guidance.

These tests verify that the generated prompt includes the instructions needed
to scaffold assessment of every task, including tasks marked complete or added
during an earlier Convergence phase. They do not execute an LLM or assert how
an LLM will respond.
"""

from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
CONVERGE_TEMPLATE = REPO_ROOT / "templates" / "commands" / "converge.md"


def _normalized_template() -> str:
    return " ".join(CONVERGE_TEMPLATE.read_text(encoding="utf-8").split())


def test_converge_scaffold_includes_complete_assessment_guidance():
    text = _normalized_template()
    required_clauses = (
        "Include every existing task in the intent inventory",
        "regardless of checkbox state or Convergence phase",
        "completion claims are not evidence",
        "Verify current behavior against the frozen contract, tasks, and constitution",
        "for corrective task chains, assess the resulting behavior, "
        "not superseded implementation details",
        "Check both unmet obligations and implementation that contradicts, exceeds, "
        "or falls outside the stated intent",
    )

    for clause in required_clauses:
        assert clause in text, f"converge.md is missing scaffold guidance: {clause!r}"


def test_converge_scaffold_uses_the_defined_intent_inventory():
    assert "assessment inventory" not in _normalized_template()


def test_converge_scaffold_consumes_constitution_boundaries_only():
    text = _normalized_template()
    for clause in (
        "`Repository Architecture`",
        "`SYS-*`",
        "`SUB-*`",
        "`CMP-*`",
        "responsibility boundaries as architecture authority",
        "system purpose and boundary",
        "subsystem responsibility and boundary",
        "component responsibility and boundary",
    ):
        assert clause in text, f"converge.md is missing boundary authority: {clause!r}"

    assert "do not infer them from the constitution" in text
    assert "public-contract owners" not in text
    assert "cross-component sequences" not in text
    assert "`CAP-*`" not in text
    assert "`ACCEPT-*`" not in text
    assert "`SEQ-*`" not in text
    assert "`CON-*`" not in text
    assert "`INV-*`" not in text


def test_converge_scaffold_reuses_existing_tasks_before_appending():
    text = _normalized_template()
    for clause in (
        "**Existing task map**",
        "Reuse an existing unchecked task",
        "Reuse a legacy `[UAT]` task when one already covers the work",
        "`append_build` findings",
        "`existing_tasks_pending`",
        "repeated symptoms MUST NOT become duplicate tasks",
        "Do **not** modify `tasks.md` and do not create an empty Convergence phase",
    ):
        assert clause in text, f"converge.md is missing task deduplication guidance: {clause!r}"


def test_converge_scaffold_only_appends_build_tasks():
    text = _normalized_template()

    assert "- [ ] T042 [BUILD]" in text
    assert "corrective or refactoring `[BUILD]` task" in text
    assert "All appended Convergence tasks MUST use `[BUILD]`" in text
    assert "Never append a `[UAT]` task" in text
    assert "Never append a new `[UAT]` task" not in text
    assert "[BUILD|UAT]" not in text


def test_converge_audits_layered_verification_results():
    text = _normalized_template()
    for clause in (
        "**Verification map**",
        "an objective condition with no test case at its required layer",
        "a required test that depends on an Agent",
        "filtered, skipped, or executed zero times",
        "bound to another build, contract revision, or changed source (stale)",
        "a test double or direct driver that bypasses the boundary",
        "without real rendered verification",
        "Reuse results that are still valid",
        "Never rewrite the UAT baseline in Converge",
    ):
        assert clause in text, f"converge.md is missing verification audit rule: {clause!r}"
    assert "Never infer that a new UAT execution task is needed" not in text
