"""Scaffold checks for the read-only upstream Converge command."""

from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
CONVERGE_TEMPLATE = REPO_ROOT / "templates" / "commands" / "converge.md"


def _normalized_template() -> str:
    return " ".join(CONVERGE_TEMPLATE.read_text(encoding="utf-8").split())


def test_converge_scaffold_is_strictly_read_only_upstream():
    text = _normalized_template()
    for required in (
        "Never write any file in `AUDIT`",
        "never write outside `evidence/qa/` in `VERIFY`",
        "Never edit `tasks.json`",
        "`REMEDIATION_SPEC_READY`",
        "`CONVERGED`",
        "`gap_fingerprint`",
        "`remediation_items`",
        'never trust `status: "COMPLETED"` without live evidence',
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
        "`.sdd/governance.json`",
        "`SYS/SUB/CMP`",
        "`boundaries`",
        "`allowed_dependencies`",
        "`delivery_phase`",
        "`verification_obligations`",
    ):
        assert clause in text, f"converge.md is missing boundary authority: {clause!r}"


def test_converge_audits_layered_verification_results():
    text = _normalized_template()
    for clause in (
        "`verification_coverage[]`",
        "missing layers",
        "boundary-bypassing doubles",
        "agent-dependent tests",
        "stale/conflicting reports",
        "unverified rendered UI",
        "reuse only when",
        "uat.json",
    ):
        assert clause in text, f"converge.md is missing verification audit rule: {clause!r}"
