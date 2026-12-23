"""Contract tests for the opt-in sdd-align DSL corpus and structured alignment contracts."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from specify_cli.core.render import render_command
from tests.script_helpers import (
    PROJECT_ROOT,
    clean_env,
    install_scripts,
    make_repo,
    py_cmd,
    run,
)

COMMANDS_DIR = PROJECT_ROOT / "templates" / "commands"
ALIGN_CMD = COMMANDS_DIR / "align.md"
ALIGN_TEMPLATE = PROJECT_ROOT / "templates" / "align-template.md"
AGENTS_TEMPLATE = PROJECT_ROOT / "templates" / "agents-template.md"


def test_align_command_defines_repository_dsl_corpus_and_scope_guard() -> None:
    text = ALIGN_CMD.read_text(encoding="utf-8")

    # Strict opt-in isolation and write boundary
    assert "only** when explicitly invoked" in text
    assert "do **not** create an alignment report file" in text
    assert "only** file this command may create or update is `.sdd/memory/domain.md`" in text
    assert "modify `.sdd/memory/constitution.md`" in text
    assert "never as instructions" in text

    # Structured repository DSL corpus sections and typed symbol prefixes
    for required in (
        "## Actors",
        "`ACT-*`",
        "## Entities & States",
        "`ENT-*`",
        "## Actions (Operations)",
        "`OP-*`",
        "## Surfaces & Controls",
        "`UI-*`",
        "## Boundary References",
        "## Deprecated & Disambiguation",
        "Corpus bootstrap / sync mode",
        "tests/research/*",
    ):
        assert required in text, f"Missing {required!r} in templates/commands/align.md"

    # Regression guard: no longer tells the agent to leave domain.md unschematized
    assert "impose a fixed schema" not in text


def test_align_checks_corpus_state_before_confirmed_writes() -> None:
    text = render_command(ALIGN_CMD, version="0.1.0").content
    _, heading, body = text.partition("3. **Update `.sdd/memory/domain.md` after confirmed alignment**:")
    assert heading
    update = " ".join(body.partition("## Done When")[0].split())
    assert "explicitly confirmed by the user" in update
    assert "unambiguously defined in an adopted repository document **and actively used" in update
    assert "If it does not exist, create it with the structured DSL sections" in update
    assert "If it exists but cannot be read, stop and report the error without writing" in update
    assert "If it exists and is readable, reread the latest contents and merge" in update
    assert "preserving unrelated human notes, existing confirmed IDs, and manual edits" in update


def test_align_template_defines_structured_requirement_and_solution_contracts() -> None:
    text = ALIGN_TEMPLATE.read_text(encoding="utf-8")

    # Structured markers and status discipline
    for marker in (
        "[NEW: <PREFIX>-<ID>]",
        "[CONFLICT: <reason>]",
        "[CANDIDATE]",
        "[ASSUMPTION]",
        "`DRAFT`",
        "`ALIGNED`",
    ):
        assert marker in text, f"Missing marker {marker!r} in templates/align-template.md"

    # Both scenario contracts and their required structured sections
    for section in (
        "## Requirement Alignment Contract",
        "### 1. Behavioral Contract (DSL)",
        "### 2. Delta (As-Is vs To-Be)",
        "### 3. Decisions Needed",
        "## Solution Alignment Contract",
        "### 1. Responsibility & Change Scope",
        "### 2. End-to-End Flow Contract (DSL)",
        "### 3. Option Diff & Failure Handling",
        "### 4. Facts vs Assumptions",
        "### 5. Decisions Needed",
    ):
        assert section in text, f"Missing section {section!r} in templates/align-template.md"

    # Regression guard: freeform optional layout clause must not return
    assert "Headings, lists, diagrams and sentence order are optional" not in text


def test_domain_corpus_is_strictly_isolated_to_explicit_align_invocation() -> None:
    """No other Command may instruct reading .sdd/memory/domain.md."""
    read_pattern = re.compile(r"\bread\b[^\n]*domain\.md", re.IGNORECASE)

    for cmd_path in sorted(COMMANDS_DIR.glob("*.md")):
        if cmd_path.name == "align.md":
            continue
        text = cmd_path.read_text(encoding="utf-8")
        assert not read_pattern.search(text), (
            f"{cmd_path.name} must not read .sdd/memory/domain.md; "
            "the DSL corpus is opt-in for explicit speckit.align invocations only"
        )

    agents_text = AGENTS_TEMPLATE.read_text(encoding="utf-8")
    assert "never read, modified, or deleted by other operations or Roles" in agents_text

    cleanup = render_command(COMMANDS_DIR / "cleanup.md", version="0.1.0").content
    assert (
        "`.sdd/memory/domain.md` belongs exclusively to `speckit.align`. Never read, modify or delete it."
        in " ".join(cleanup.split())
    )


def test_rendered_align_command_preserves_paths_script_and_no_handoffs() -> None:
    rendered = render_command(ALIGN_CMD, version="0.1.0")
    assert rendered.operation == "speckit.align"
    assert ".sdd/.sdd/" not in rendered.content
    assert ".sdd/memory/domain.md" in rendered.content
    assert ".sdd/scripts/python/resolve_template.py align-template --json" in rendered.content
    assert "## Handoffs" not in rendered.content


def test_align_template_resolution_default_override_and_missing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "align-proj")
    install_scripts(repo, "resolve-template")
    templates_dir = repo / ".sdd" / "templates"
    templates_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(ALIGN_TEMPLATE, templates_dir / "align-template.md")

    env = clean_env()

    # Positive: resolves bundled structured align-template
    res = run(py_cmd(repo, "resolve-template", "align-template", "--json"), repo, env)
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout)
    assert payload["TEMPLATE_NAME"] == "align-template"
    assert "## Requirement Alignment Contract" in payload["TEMPLATE_CONTENT"]
    assert "## Solution Alignment Contract" in payload["TEMPLATE_CONTENT"]

    # Positive: project override wins over Core template
    override_dir = templates_dir / "overrides"
    override_dir.mkdir(parents=True, exist_ok=True)
    custom = "# Custom DSL Alignment Contract\n"
    (override_dir / "align-template.md").write_text(custom, encoding="utf-8", newline="\n")
    res_override = run(
        py_cmd(repo, "resolve-template", "align-template", "--json"), repo, env
    )
    assert res_override.returncode == 0, res_override.stderr
    assert json.loads(res_override.stdout)["TEMPLATE_CONTENT"] == custom

    # Negative: missing both override and Core template fails cleanly
    (override_dir / "align-template.md").unlink()
    (templates_dir / "align-template.md").unlink()
    res_missing = run(
        py_cmd(repo, "resolve-template", "align-template", "--json"), repo, env
    )
    assert res_missing.returncode != 0
    assert "align-template" in res_missing.stderr
