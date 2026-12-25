"""Contract tests for templates/commands/constitution.md and constitution-template.md."""

from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
CONSTITUTION_COMMAND = REPO_ROOT / "templates" / "commands" / "constitution.md"
CONSTITUTION_TEMPLATE = REPO_ROOT / "templates" / "constitution-template.md"


def test_constitution_command_forbids_temporary_scratch_html_and_quota_ritual():
    content = CONSTITUTION_COMMAND.read_text(encoding="utf-8")
    normalized = " ".join(content.split()).lower()

    assert "zero temporary scratch html comments" in normalized
    assert "sync impact report" not in normalized
    assert ">= 80%" not in content and "≥ 80%" not in content


def test_constitution_command_limits_architecture_to_system_boundaries():
    content = CONSTITUTION_COMMAND.read_text(encoding="utf-8")

    assert "high-level system/subsystem/component boundary" in content
    assert "Defer public contracts" in content
    assert "Write only `.sdd/memory/constitution.md`" in content
    assert "architecture section contains no capability" in content


def test_constitution_command_resolves_only_one_scaffold():
    content = CONSTITUTION_COMMAND.read_text(encoding="utf-8")

    assert "`blueprint-template`" not in content
    assert "`contract-template`" not in content
    assert "parse `TEMPLATE_CONTENT` as the active template" in content
    assert "Resolve the constitution scaffold" in content


def test_no_parallel_architecture_template_assets():
    assert not (REPO_ROOT / "templates" / "blueprint-template.md").exists()
    assert not (REPO_ROOT / "templates" / "contract-template.md").exists()

    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "templates/blueprint-template.md" not in pyproject
    assert "templates/contract-template.md" not in pyproject


def test_constitution_architecture_is_only_a_boundary_map():
    command = CONSTITUTION_COMMAND.read_text(encoding="utf-8")
    template = CONSTITUTION_TEMPLATE.read_text(encoding="utf-8")
    architecture = template.split("## Repository Architecture", 1)[1].split(
        "## Governance", 1
    )[0]

    assert "## Repository Architecture" in template
    assert "### Responsibility Boundaries" in architecture
    assert "`SYS-*`" in command
    assert "`SUB-*`" in command
    assert "`CMP-*`" in command
    assert "SYS-" in architecture
    assert "SUB-" in architecture
    assert "CMP-" in architecture
    assert "**Boundary**" in architecture

    for forbidden_heading in (
        "Capability Use Cases",
        "Acceptance Use Cases",
        "Component Sequences",
        "Public Contracts",
        "Architectural Invariants",
        "Traceability",
    ):
        assert forbidden_heading not in architecture

    for forbidden_id in ("CAP-", "ACCEPT-", "SEQ-", "CON-", "INV-"):
        assert forbidden_id not in architecture

    for forbidden_field in (
        "**Depends on**",
        "**Dependency direction rule**",
        "**Version and compatibility**",
        "**Long-term stability need**",
    ):
        assert forbidden_field not in architecture


def test_constitution_enforces_source_code_ssot_hierarchy():
    content = CONSTITUTION_COMMAND.read_text(encoding="utf-8")
    normalized = " ".join(content.split()).lower()

    assert "single source of truth (ssot)" in normalized
    assert "production / main source code" in normalized
    assert "executable project manifests and engineering configurations" in normalized
    assert "main > test" in normalized
    assert "supporting evidence only" in normalized
    assert "comments / docstrings" in normalized
    assert "read relevant repository evidence such as readme files" not in normalized
    assert "must not be used as evidence of current repository state" in normalized


def test_constitution_fails_closed_on_missing_evidence_without_guessing():
    content = CONSTITUTION_COMMAND.read_text(encoding="utf-8")
    normalized = " ".join(content.split())

    assert "`NEEDS_EVIDENCE`" in normalized
    assert "rather than guessing or silently ratifying drift" in normalized
    assert "research_evidence.py sys-repository --json" in normalized


def test_constitution_is_decoupled_from_research_dispatch():
    content = CONSTITUTION_COMMAND.read_text(encoding="utf-8")
    normalized = " ".join(content.split())

    for outcome in ("`RATIFIED`", "`UNCHANGED`", "`NEEDS_EVIDENCE`", "`NEEDS_DECISION`", "`BLOCKED`"):
        assert outcome in normalized
    assert "regardless of producer" in normalized
    for forbidden in (
        "The Harness owns dispatch",
        "through the Harness",
        "Resume at this step after Research returns",
    ):
        assert forbidden.lower() not in normalized.lower()
