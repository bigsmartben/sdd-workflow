import pytest

from linter.rules.prompts.structure import find_vertical_skill_coupling_violations


@pytest.mark.parametrize(
    ("bad_sample", "expected_rule"),
    [
        ("Auto-invoke sdd-tasks whenever tasks.md is missing.", "direct_cross_skill_call"),
        (
            "Ask the Harness to invoke sdd-research and Keep the current Implement request open.",
            "harness_delegated_skill_call",
        ),
        (
            "Request __SDD_COMMAND_RESEARCH__ constitution-sync through the Harness.",
            "harness_delegated_skill_call",
        ),
        (
            "On a request from sdd-implementer, update only incremental edges.",
            "caller_identity_branching",
        ),
        (
            "In interactive standalone mode ask the user; in workflow mode return JSON.",
            "caller_identity_branching",
        ),
        (
            "## Handoffs\n\nWhen this Skill completes, offer these follow-up Skills:",
            "static_handoff_heading",
        ),
        (
            "Run `uvx --from pin sdd workflow complete 123 --status completed` after editing.",
            "workflow_control_plane_command",
        ),
    ],
)
def test_vertical_skill_coupling_detector_blocks_regressions(
    bad_sample: str, expected_rule: str
) -> None:
    assert expected_rule in find_vertical_skill_coupling_violations(bad_sample)


@pytest.mark.parametrize(
    "good_sample",
    [
        'Run `uv run --no-project --python ">=3.11" python -X utf8 '
        ".sdd/scripts/python/research_evidence.py sys-repository --json` from repo root.",
        "`checklists/requirements.md` is maintained by `sdd-specify` and `sdd-clarify`; "
        "`.sdd/contracts/domain-rules.json` is declarative Core policy; `sdd-planner` owns `tasks.json`.",
        "Never auto-invoke sdd-research, never directly invoke __SDD_COMMAND_TASKS__, "
        "and never start or advance a workflow run (`workflow run` / `complete` belong to Harness).",
    ],
)
def test_vertical_skill_coupling_detector_allows_scripts_and_ownership_prose(
    good_sample: str,
) -> None:
    assert find_vertical_skill_coupling_violations(good_sample) == []
