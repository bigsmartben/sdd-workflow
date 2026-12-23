"""Scaffold checks for the read-only upstream Converge command."""

from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
CONVERGE_TEMPLATE = REPO_ROOT / "templates" / "commands" / "converge.md"


def _normalized_template() -> str:
    return " ".join(CONVERGE_TEMPLATE.read_text(encoding="utf-8").split())


def test_converge_scaffold_is_strictly_read_only_upstream():
    text = _normalized_template()
    for required in (
        "**STRICTLY READ-ONLY**",
        "create, modify, append to, renumber, or delete `tasks.md`",
        "`REMEDIATION_SPEC_READY`",
        "`recommended_task_type`",
        "`CONVERGED`",
        "`gap_fingerprint`",
        "`remediation_items`",
        "completion claims are not evidence",
        "regardless of checkbox state or prior Convergence phase",
    ):
        assert required in text, f"converge.md is missing read-only guidance: {required!r}"

    for forbidden in (
        "`TASKS_APPENDED`",
        "`EXISTING_TASKS_PENDING`",
        "All appended Convergence tasks MUST use `[BUILD]`",
        "Append to the **end** of `tasks.md`",
        "responsible `[BUILD]`",
        "a UI `[BUILD]`",
    ):
        assert forbidden not in text, f"converge.md must not keep legacy write instruction: {forbidden!r}"


def test_converge_scaffold_supports_all_target_profiles():
    text = _normalized_template()
    for profile in ("--refactor-package", "--bug-package", "--explore-dir"):
        assert profile in text, profile


def test_converge_scaffold_consumes_constitution_boundaries_only():
    text = _normalized_template()
    for clause in (
        "`Repository Architecture`",
        "`SYS-*`",
        "`SUB-*`",
        "`CMP-*`",
        "Do not infer product contracts, interfaces, or invariants from the Constitution",
    ):
        assert clause in text, f"converge.md is missing boundary authority: {clause!r}"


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
        "never rewrite the UAT baseline",
    ):
        assert clause in text, f"converge.md is missing verification audit rule: {clause!r}"
