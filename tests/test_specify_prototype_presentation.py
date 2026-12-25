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

    assert "Exhaust observable repo facts first" in text
    assert "SYS/SUB/CMP" in text
    assert "REVISE" in text and "CREATE" in text
    assert 'prototype.applicability == "REQUIRED"' in text
    assert '"NOT_APPLICABLE"' in text
    assert "The sample styles and layout are fallbacks" in template


def test_specify_keeps_traceability_nonvisual():
    text = SPECIFY_COMMAND.read_text(encoding="utf-8")

    for clause in (
        "zero external deps",
        "`data-spec-ref` in nonvisual attributes",
        "realistic states",
        "bidirectional `FR`/`SC` ↔ `data-spec-ref` ↔ `UAT-###` traceability",
    ):
        assert clause in text, f"Missing user-facing prototype boundary: {clause}"


def test_specify_domain_result_report_stays_concise_and_user_focused():
    text = SPECIFY_COMMAND.read_text(encoding="utf-8")
    verify_section = text.split("## How to Verify", 1)[1]

    assert "Cross-artifact mapping summary" not in verify_section
    assert "Checklist results summary" not in verify_section
    assert "DRAFT_READY" in verify_section
    assert "CLARIFIED" in verify_section
