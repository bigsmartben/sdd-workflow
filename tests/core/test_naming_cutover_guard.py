"""Anti-regression guard tests for Issue #92 Clean Cutover naming & sdd-implementer."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install
from sdd_workflow.core.manifest import CORE_MANIFEST_KEY, CoreManifest
from sdd_workflow.core.roles import FORBIDDEN_ROLE_NAMES, REQUIRED_ROLES, load_role_registry
from sdd_workflow.workflows.handoff import HandoffError, check_outcome

REPO_ROOT = Path(__file__).resolve().parents[2]

EXCLUDED_EXACT = {
    "NOTICE.md",
    "LICENSE",
    "CHANGELOG.md",
    "docs/upgrade.md",
    "tests/core/test_naming_cutover_guard.py",
}
EXCLUDED_PREFIXES = ("docs/workflows/evidence/archive/",)

FORBIDDEN_GLOBAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("specify_cli", re.compile(r"\bspecify_cli\b")),
    ("specify-cli", re.compile(r"\bspecify-cli\b")),
    ("speckit.", re.compile(r"\bspeckit\.")),
    ("__SPECKIT_COMMAND_", re.compile(r"__SPECKIT_COMMAND_")),
    ("SPECKIT_", re.compile(r"\bSPECKIT_")),
    ("SPECIFY_INIT_DIR", re.compile(r"\bSPECIFY_INIT_DIR\b")),
    ("SPECIFY_FEATURE", re.compile(r"\bSPECIFY_FEATURE")),
    ("speckit_version", re.compile(r"\bspeckit_version\b")),
    ("github-spec-kit", re.compile(r"\bgithub-spec-kit\b")),
    ("Spec Kit", re.compile(r"\bSpec Kit\b")),
    ("IntegrationManifest", re.compile(r"\bIntegrationManifest\b")),
    (".sdd/integrations", re.compile(r"\.sdd/integrations\b")),
)

SDD_IMPLEMENT_ALLOWED_FILES = {
    "contracts/roles.json",
    "src/sdd_workflow/core/roles.py",
    "docs/upgrade.md",
}


def test_package_and_test_directories_cut_over() -> None:
    assert not (REPO_ROOT / "src" / "specify_cli").exists()
    assert not (REPO_ROOT / "tests" / "specify_cli").exists()
    assert not (REPO_ROOT / "tests" / "skills" / "test_speckit_connection.py").exists()
    assert (REPO_ROOT / "src" / "sdd_workflow").is_dir()
    assert (REPO_ROOT / "tests" / "sdd_workflow").is_dir()
    assert (REPO_ROOT / "tests" / "skills" / "test_sdd_connection.py").is_file()


def test_no_legacy_naming_residuals_in_tracked_files() -> None:
    tracked = subprocess.check_output(
        ["git", "ls-files"], cwd=REPO_ROOT, text=True, encoding="utf-8"
    ).splitlines()
    violations: list[str] = []
    role_re = re.compile(r"\bsdd-implement\b")

    for rel in tracked:
        if rel in EXCLUDED_EXACT or rel.startswith(EXCLUDED_PREFIXES):
            continue
        path = REPO_ROOT / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for label, pat in FORBIDDEN_GLOBAL_PATTERNS:
            for match in pat.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                violations.append(f"{rel}:{line}: residual {label!r}")
        if rel not in SDD_IMPLEMENT_ALLOWED_FILES:
            for match in role_re.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                violations.append(f"{rel}:{line}: residual 'sdd-implement'")

    assert violations == [], "Legacy naming residuals detected:\n" + "\n".join(violations[:40])


def test_roles_contract_and_registry_enforce_sdd_implementer_and_retire_sdd_implement() -> None:
    registry = load_role_registry()
    assert "sdd-implementer" in REQUIRED_ROLES
    assert "sdd-implementer" in registry.roles
    assert "sdd-implement" not in registry.roles
    assert "sdd-implement" in registry.retired_vertical_skills
    assert "sdd-implement" in FORBIDDEN_ROLE_NAMES
    assert "sdd-cleanup" in FORBIDDEN_ROLE_NAMES
    assert "sdd-cleanup" in registry.retired_vertical_skills
    assert len(REQUIRED_ROLES) == 5
    assert registry.role_for_operation("sdd.tasks") == "sdd-planner"
    assert registry.role_for_operation("sdd.implement") == "sdd-implementer"
    assert all(op.startswith("sdd.") for op in registry.commands)


def test_core_manifest_uses_package_core_without_integration_key(tmp_path: Path) -> None:
    manifest = CoreManifest.for_project(tmp_path, version="0.2.2")
    manifest.record_file(".sdd/sample.txt", "hello\n")
    saved_path = manifest.save()
    raw = json.loads(saved_path.read_text(encoding="utf-8"))
    assert raw["package"] == CORE_MANIFEST_KEY
    assert "integration" not in raw
    assert not (tmp_path / ".sdd" / "integrations").exists()

    loaded = CoreManifest.load_project(tmp_path)
    assert loaded.package == "core"
    assert ".sdd/sample.txt" in loaded.files


def test_core_install_upgrades_pre92_manifest_and_retires_sdd_implement_role(tmp_path: Path) -> None:
    import hashlib

    old_role_rel = ".sdd/roles/sdd-implement.md"
    old_role_bytes = b"legacy role sdd-implement\n"
    old_role_path = tmp_path / old_role_rel
    old_role_path.parent.mkdir(parents=True, exist_ok=True)
    old_role_path.write_bytes(old_role_bytes)
    old_digest = hashlib.sha256(old_role_bytes).hexdigest()

    legacy_manifest = {
        "integration": "core",
        "version": "0.2.1",
        "installed_at": "2026-12-01T00:00:00+00:00",
        "files": {old_role_rel: old_digest},
        "ownership_modes": {old_role_rel: "whole"},
    }
    (tmp_path / ".sdd" / "core.manifest.json").write_text(
        json.dumps(legacy_manifest, indent=2) + "\n", encoding="utf-8"
    )

    result = core_install(tmp_path, source="test-pin")
    assert old_role_rel in result.removed
    assert not old_role_path.exists()
    assert (tmp_path / ".sdd" / "roles" / "sdd-implementer.md").is_file()

    upgraded = json.loads((tmp_path / ".sdd" / "core.manifest.json").read_text(encoding="utf-8"))
    assert upgraded["package"] == "core"
    assert "integration" not in upgraded
    assert upgraded["retired_hashes"][old_role_rel] == old_digest


def test_retired_role_adapter_and_sdd_skills_directory_cut_over(tmp_path: Path) -> None:
    assert not (REPO_ROOT / "skills" / "sdd-init" / "adapt_roles.py").exists()
    assert not (REPO_ROOT / "tests" / "skills" / "test_adapt_roles.py").exists()
    assert (REPO_ROOT / "skills" / "sdd-init" / "SKILL.md").is_file()
    assert (REPO_ROOT / "skills" / "sdd-init" / "guard.py").is_file()
    assert (REPO_ROOT / "skills" / "sdd-init" / "verify.py").is_file()

    result = core_install(tmp_path, source="test-pin")
    assert ".agents/skills/sdd-workflow/SKILL.md" in result.written
    assert (tmp_path / ".agents" / "skills" / "sdd-workflow" / "SKILL.md").is_file()
    assert not (tmp_path / ".sdd" / "skills").exists()

    tracked = subprocess.check_output(
        ["git", "ls-files"], cwd=REPO_ROOT, text=True, encoding="utf-8"
    ).splitlines()
    retired_adapter_patterns = (
        ("adapt_roles", re.compile(r"\badapt_roles(?:\.py)?\b")),
        ("harness-roles.manifest.json", re.compile(r"harness-roles\.manifest\.json")),
        (".sdd/skills/", re.compile(r"\.sdd/skills/")),
        ("codebuddy adapter", re.compile(r"\.codebuddy/(?:agents|skills)")),
    )
    retired_adapter_negative_tests = {
        "tests/contract/test_core_wheel.py",
        "tests/core/test_naming_cutover_guard.py",
        "tests/sdd_workflow/core/test_install.py",
        "tests/sdd_workflow/test_command_install.py",
        "tests/skills/test_verify.py",
    }
    violations: list[str] = []
    for rel in tracked:
        if rel == "CHANGELOG.md" or rel in retired_adapter_negative_tests or rel.startswith(EXCLUDED_PREFIXES):
            continue
        path = REPO_ROOT / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for label, pat in retired_adapter_patterns:
            for match in pat.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                violations.append(f"{rel}:{line}: residual {label!r}")
    assert violations == [], "Retired role-adapter residuals detected:\n" + "\n".join(violations[:40])


def test_handoff_rejects_retired_sdd_implement_role(tmp_path: Path) -> None:
    from sdd_workflow.workflows.engine import WorkflowDefinition, WorkflowEngine

    wf = WorkflowDefinition.from_string(
        'schema_version: "1.0"\n'
        'workflow: {id: cutover-role-check, name: Cutover Check, version: "1.0.0"}\n'
        "steps:\n"
        "  - id: implement\n"
        "    command: sdd.implement\n"
        "    mode: EXECUTE\n"
        "    require_evidence: true\n"
        "    input:\n"
        '      args: "go"\n'
    )
    engine = WorkflowEngine(tmp_path, allow_gate_prompt=False)
    state = engine.execute(wf, {})
    assert state.status.value == "paused"
    from sdd_workflow.workflows.handoff import pending_request

    req = pending_request(state)
    assert req is not None and req["role"] == "sdd-implementer"
    bad_outcome = {
        "request_id": req["request_id"],
        "status": "completed",
        "output": None,
        "evidence": ["ev.txt"],
        "error": None,
        "invoked_role": "sdd-implement",
        "invoked_mode": "EXECUTE",
    }
    with pytest.raises(HandoffError):
        check_outcome(state, bad_outcome)
