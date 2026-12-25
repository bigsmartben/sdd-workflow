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
    commands_dir = REPO_ROOT / "templates" / "commands"
    cmd_files = sorted(commands_dir.glob("*.md"))
    assert len(cmd_files) == 9
    required_headings = ("## Goal", "## What", "## What NOT", "## How to Verify")
    for cmd_file in cmd_files:
        text = cmd_file.read_text(encoding="utf-8")
        positions = [text.index(h) for h in required_headings]
        assert positions == sorted(positions), f"{cmd_file.name}: headings out of order"
        ordinals = _section_ordinals(text, "## What", "## What NOT")
        if ordinals:
            assert ordinals == list(range(1, len(ordinals) + 1)), f"{cmd_file.name}: {ordinals}"

    specify_text = SPECIFY_TEMPLATE.read_text(encoding="utf-8")
    for mode in ("`CLASSIFY`", "`CLARIFY`", "`AUTHOR`"):
        assert f"**{mode}" in specify_text, mode
