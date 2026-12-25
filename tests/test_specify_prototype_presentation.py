"""Regression checks for the user-facing Specify prototype and contract-evolution boundaries."""

from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
SPECIFY_COMMAND = REPO_ROOT / "templates" / "commands" / "specify.md"
PROTOTYPE_TEMPLATE = REPO_ROOT / "templates" / "prototype-template.md"


def test_prototype_template_omits_internal_explanatory_copy():
    text = PROTOTYPE_TEMPLATE.read_text(encoding="utf-8")

    assert "[PAGE PURPOSE]" not in text
    assert "[Replace this scaffold with the exact page structure" not in text
    assert "documented state links" not in text
    assert "<title>[FEATURE NAME] - Prototype</title>" not in text
    assert "<header data-spec-ref" not in text
    assert "[PRIMARY USER TASK]" not in text


def test_specify_grounds_prototype_and_anchors_to_architecture_boundaries():
    text = SPECIFY_COMMAND.read_text(encoding="utf-8")
    template = PROTOTYPE_TEMPLATE.read_text(encoding="utf-8")

    assert text.index("Inspect the current repository") < text.index("Make informed defaults")
    assert "never invent existing screens, fields, or workflows" in text
    assert "SYS/SUB/CMP" in text
    assert "REVISE" in text and "in-place contract evolution" in text
    assert 'prototype.applicability: "REQUIRED"' in text
    assert '"NOT_APPLICABLE"' in text
    for token in ("`Greenfield`", "`Brownfield`", "`with`", "`without`"):
        assert token in text
    assert "The sample styles and layout are fallbacks" in template


def test_specify_keeps_traceability_nonvisual():
    text = SPECIFY_COMMAND.read_text(encoding="utf-8")

    for clause in (
        "Keep visible content strictly limited to real product UI and user-facing copy",
        "put all traceability (`data-spec-ref`, state markers) in nonvisual attributes",
        "omit internal IDs, workflow/UAT step navigators, demo/debug/state switchers, or backend/vendor implementation controls",
        "starting from the primary user task screen with clear hierarchy, realistic end-user copy, progressive disclosure",
        "bidirectional `FR`/`SC` ↔ `prototype.html` `data-spec-ref` ↔ `UAT-###` traceability",
    ):
        assert clause in text, f"Missing user-facing prototype boundary: {clause}"


def test_specify_domain_result_report_stays_concise_and_user_focused():
    text = SPECIFY_COMMAND.read_text(encoding="utf-8")
    domain_contract = text.split("## Domain Result Contract", 1)[1]

    assert "Cross-artifact mapping summary" not in domain_contract
    assert "Checklist results summary" not in domain_contract
    assert "`prototype_path`" in domain_contract
    assert "detail validation errors only on failure" in domain_contract
