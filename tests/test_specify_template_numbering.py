"""Regression tests for top-level step numbering in specify.md and core commands."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
SPECIFY_TEMPLATE = REPO_ROOT / "templates" / "commands" / "specify.md"


def _section_ordinals(text: str, start_heading: str, end_heading: str) -> list[int]:
    _, start, body = text.partition(start_heading)
    body, end, _ = body.partition(end_heading)
    if not start or not end:
        return []
    return [
        int(match.group(1))
        for line in body.splitlines()
        if (match := re.match(r"^(\d+)\. ", line))
    ]


def test_specify_mode_lists_are_sequential_without_duplicates():
    text = SPECIFY_TEMPLATE.read_text(encoding="utf-8")
    classify_ordinals = _section_ordinals(
        text, "### Mode `CLASSIFY`", "### Mode `AUTHOR`"
    )
    author_ordinals = _section_ordinals(
        text, "### Mode `AUTHOR`", "## What NOT"
    )
    assert classify_ordinals == [1, 2, 3]
    assert author_ordinals == [1, 2, 3, 4]
