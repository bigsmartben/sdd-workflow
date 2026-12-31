"""Tests for Core install, status, and uninstall operations."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from sdd_workflow.core.install import (
    CORE_STATE_FILE,
    LOCK_FILE,
    CoreInstallError,
    core_install,
    core_status,
    core_uninstall,
    plan_core_files,
)
from sdd_workflow.core.manifest import CoreManifest
from tests.script_helpers import clean_env, write_feature_json

SOURCE = "git+https://github.com/bigsmartben/sdd-workflow@0123456789abcdef"
TASKS_CMD = ".sdd/commands/tasks.md"
WORKFLOW_SKILL = ".agents/skills/sdd-workflow/SKILL.md"


def _install(root: Path, **kwargs):
    return core_install(root, source=SOURCE, **kwargs)


@pytest.mark.parametrize("name", ["retirement-template", "verify-template"])
def test_installed_output_override_matches_resolver_identity(tmp_path: Path, name: str) -> None:
    _install(tmp_path)
    folder = tmp_path / ".sdd/templates"
    override = folder / "overrides" / f"{name}.json"
    override.parent.mkdir(exist_ok=True)
    cmd = [sys.executable, "-B", ".sdd/scripts/python/resolve_template.py", name, "--json"]
    data = json.loads((folder / override.name).read_bytes())
    if name == "verify-template":
        data["evidence_id"] = "EVD-123"
    else:
        data["package_id"] = "PLAN-123"
    override.write_text(json.dumps(data), encoding="utf-8")
    assert not core_status(tmp_path).compatibility_issues
    result = subprocess.run(cmd, cwd=tmp_path, capture_output=True, check=True)
    assert json.loads(json.loads(result.stdout)["TEMPLATE_CONTENT"]) == data

    data["artifact"] = "bug-package"
    override.write_text(json.dumps(data), encoding="utf-8")
    result = subprocess.run(cmd, cwd=tmp_path, capture_output=True, check=False)
    assert result.returncode and b"Invalid JSON template" in result.stderr
    assert any(issue["code"] == "INVALID_TEMPLATE_OVERRIDE" for issue in core_status(tmp_path).compatibility_issues)


def _track_legacy_files(root: Path, *paths: str) -> None:
    manifest = CoreManifest.load_project(root)
    content = b"previously managed\n"
    for rel in paths:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        manifest.record_installed_file(rel, hashlib.sha256(content).hexdigest(), written=True)
    manifest.save()
    state_path = root / CORE_STATE_FILE
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state.update(script="ps", source="git+https://github.com/bigsmartben/sdd-workflow@aaaaaaaa")
    state_path.write_text(json.dumps(state), encoding="utf-8")


def _can_symlink(tmp_path: Path) -> bool:
    try:
        (tmp_path / "probe-link").symlink_to(tmp_path)
    except (OSError, NotImplementedError):
        return False
    (tmp_path / "probe-link").unlink()
    return True


def test_install_materializes_core(tmp_path: Path) -> None:
    result = _install(tmp_path)

    specify = tmp_path / ".sdd"
    # Strictly ONE runtime project Skill installed at .agents/skills/sdd-workflow/SKILL.md (zero .sdd/skills/)
    assert not (specify / "skills").exists()
    assert sorted(p.name for p in (tmp_path / ".agents" / "skills").iterdir()) == ["sdd-workflow"]
    assert (tmp_path / WORKFLOW_SKILL).is_file()
    # Strictly FIVE logical Role definitions (zero sdd-tasks / sdd-cleanup)
    assert sorted(p.name for p in (specify / "roles").iterdir()) == [
        "sdd-analyst.md",
        "sdd-architect.md",
        "sdd-implementer.md",
        "sdd-planner.md",
        "sdd-qa.md",
    ]
    # Strictly NINE on-demand Command modules + FIVE implement guides
    assert sorted(p.stem for p in (specify / "commands").glob("*.md")) == [
        "bug",
        "converge",
        "govern",
        "implement",
        "refactor",
        "research",
        "specify",
        "tasks",
    ]
    assert sorted(
        p.relative_to(specify / "commands" / "implement").as_posix()
        for p in (specify / "commands" / "implement" / "guides").glob("*.md")
    ) == [
        "guides/bugfix.md",
        "guides/demo.md",
        "guides/feature.md",
        "guides/refactor.md",
        "guides/research.md",
    ]
    assert (specify / "templates" / "agents-template.md").is_file()
    for json_template in (
        "acceptance-template.json",
        "bug-template.json",
        "explore-template.json",
        "governance-template.json",
        "refactor-template.json",
        "research-template.json",
        "spec-template.json",
        "tasks-template.json",
        "uat-template.json",
    ):
        assert (specify / "templates" / json_template).is_file(), json_template
    for retired_md in (
        "acceptance-template.md",
        "checklist-template.md",
        "constitution-template.md",
        "quickstart-template.md",
        "refactor-template.md",
        "research-system-template.md",
        "spec-template.md",
        "tasks-template.md",
        "uat-template.md",
    ):
        assert not (specify / "templates" / retired_md).exists(), retired_md
    assert not (tmp_path / "AGENTS.md").exists()
    assert not (specify / "templates" / "vscode-settings.json").exists()
    assert [p.name for p in (specify / "scripts").iterdir()] == ["python"]
    assert (specify / "scripts" / "python" / "common.py").is_file()
    assert (specify / "scripts" / "python" / "contract_check.py").is_file()
    assert (specify / "scripts" / "python" / "data_contracts.py").is_file()
    assert not (specify / "contracts" / "asset-ownership.json").exists()
    for contract_name in (
        "acceptance-ledger.schema.json",
        "domain-rules.json",
        "evidence-record.schema.json",
        "governance.schema.json",
        "human-decision.schema.json",
        "requirement-contract.schema.json",
        "roles.json",
        "scenario-state.schema.json",
        "step-outcome.schema.json",
        "step-request.schema.json",
        "tasks.schema.json",
        "uat-expectation.schema.json",
        "work-package.schema.json",
    ):
        assert (specify / "contracts" / contract_name).is_file(), contract_name
    assert (specify / "workflows" / "sdd" / "workflow.yml").is_file()
    for retired in ("accept", "deliver", "explore", "refactor", "specify", "speckit", "govern"):
        assert not (specify / "workflows" / retired).exists(), retired
    assert (specify / "governance.json").is_file()
    assert not (specify / "memory" / "constitution.md").exists()
    assert not (specify / "memory" / "domain.md").exists()
    assert "feature.json" in (specify / ".gitignore").read_text(encoding="utf-8")
    gitignore_text = (specify / ".gitignore").read_text(encoding="utf-8")
    assert "__pycache__/" in gitignore_text
    assert "*.py[cod]" in gitignore_text
    for path in (specify / "templates").iterdir():
        assert "__SDD_COMMAND_" not in path.read_text(encoding="utf-8")

    state = json.loads((tmp_path / CORE_STATE_FILE).read_text(encoding="utf-8"))
    assert state["source"] == SOURCE
    assert state["engine"] == f"uvx --from {SOURCE} sdd"
    assert state["script"] == "py"
    assert result.governance_created
    assert TASKS_CMD in result.written
    assert ".sdd/roles/sdd-planner.md" in result.written
    assert WORKFLOW_SKILL in result.written
    assert ".sdd/contracts/roles.json" in result.written
    assert ".sdd/contracts/asset-ownership.json" not in result.written
    assert ".sdd/scripts/python/contract_check.py" in result.written
    assert (specify / "core.manifest.json").is_file()


def test_installed_workflow_loads(tmp_path: Path) -> None:
    from sdd_workflow.workflows.engine import WorkflowEngine

    _install(tmp_path)

    engine = WorkflowEngine(tmp_path)
    assert engine.load_workflow("sdd").id == "sdd"


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not available")
def test_installed_python_command_ignores_host_project_python_requirement(tmp_path: Path) -> None:
    _install(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "host-project"\nversion = "0.0.0"\nrequires-python = ">=99"\n',
        encoding="utf-8",
    )
    cmd_text = (tmp_path / ".sdd" / "commands" / "govern.md").read_text(encoding="utf-8")
    command, = re.findall(r"`([^`\n]+governance-template --json)`", cmd_text)
    result = subprocess.run(
        shlex.split(command), cwd=tmp_path, capture_output=True, encoding="utf-8",
        timeout=30, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["TEMPLATE_CONTENT"] == (
        tmp_path / ".sdd" / "templates" / "governance-template.json"
    ).read_text(encoding="utf-8")
    assert not (tmp_path / ".venv").exists()


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not available")
def test_installed_agents_template_resolves_and_supports_override(tmp_path: Path) -> None:
    _install(tmp_path)
    init_skill = (
        Path(__file__).resolve().parents[3] / "skills" / "sdd-init" / "SKILL.md"
    ).read_text(encoding="utf-8")
    assert "core sync-index --json" in init_skill
    command = (
        'uv run --no-project --python ">=3.11" python -X utf8 '
        ".sdd/scripts/python/resolve_template.py agents-template --json"
    )

    resolved = subprocess.run(
        shlex.split(command), cwd=tmp_path, capture_output=True, encoding="utf-8",
        timeout=30, check=False,
    )
    assert resolved.returncode == 0, resolved.stderr
    payload = json.loads(resolved.stdout)
    installed_template = (
        tmp_path / ".sdd" / "templates" / "agents-template.md"
    ).read_text(encoding="utf-8")
    assert payload["TEMPLATE_NAME"] == "agents-template"
    assert payload["TEMPLATE_CONTENT"] == installed_template
    assert "__SDD_COMMAND_" not in payload["TEMPLATE_CONTENT"]
    for token in (
        "sdd-workflow",
        "sdd-analyst",
        "sdd-architect",
        "sdd-planner",
        "sdd-implementer",
        "sdd-qa",
    ):
        assert token in payload["TEMPLATE_CONTENT"]
    assert "sdd-tasks" not in payload["TEMPLATE_CONTENT"]
    assert "sdd-cleanup" not in payload["TEMPLATE_CONTENT"]

    override = tmp_path / ".sdd" / "templates" / "overrides" / "agents-template.md"
    override.parent.mkdir(parents=True)
    override.write_text("# Custom AGENTS.md\n", encoding="utf-8", newline="\n")
    overridden = subprocess.run(
        shlex.split(command), cwd=tmp_path, capture_output=True, encoding="utf-8",
        timeout=30, check=False,
    )
    assert overridden.returncode == 0, overridden.stderr
    assert json.loads(overridden.stdout)["TEMPLATE_CONTENT"] == "# Custom AGENTS.md\n"

    override.unlink()
    (tmp_path / ".sdd" / "templates" / "agents-template.md").unlink()
    missing = subprocess.run(
        shlex.split(command), cwd=tmp_path, capture_output=True, encoding="utf-8",
        timeout=30, check=False,
    )
    assert missing.returncode == 1
    assert not missing.stdout
    assert "agents-template" in missing.stderr


@pytest.mark.skipif(shutil.which("uv") is None or shutil.which("git") is None,
                    reason="uv or git not available")
def test_installed_cleanup_check_script_checks_clean_state_and_phase(tmp_path: Path) -> None:
    _install(tmp_path)
    from tests.governance import ratify

    ratify(tmp_path)
    command = (
        'uv run --no-project --python ">=3.11" python -X utf8 '
        ".sdd/scripts/python/cleanup_check.py --json"
    )

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*shlex.split(command), *args], cwd=tmp_path, capture_output=True,
            encoding="utf-8", timeout=60, check=False,
        )

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    assert "committed HEAD" in run().stderr

    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "commit", "-qm", "init"], cwd=tmp_path, check=True)
    result = run()
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["clean"] and payload["residue_free"]
    assert payload["phase"] == "ONLINE_MAINTENANCE"
    assert payload["phase_source"] in {"default", "declared"}

    (tmp_path / "draft.txt").write_text("uncommitted", encoding="utf-8")
    assert json.loads(run().stdout)["dirty"] == ["draft.txt"]


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not available")
def test_research_evidence_script_rechecks_source_ssot(tmp_path: Path) -> None:
    _install(tmp_path)
    command = shlex.split(
        'uv run --no-project --python ">=3.11" python -X utf8 '
        ".sdd/scripts/python/research_evidence.py sys-repository --json"
    )

    def compare():
        result = subprocess.run(
            command, cwd=tmp_path, capture_output=True, encoding="utf-8",
            timeout=30, check=True,
        )
        return json.loads(result.stdout)

    source = tmp_path / "main.py"
    source.write_text("def run(): pass", encoding="utf-8")
    evidence = tmp_path / "tests/research/evidence/sys-repository.json"
    evidence.parent.mkdir(parents=True)
    record = {
        "policy": "source-ssot-v1", "mode": "full", "roots": ["."], "exclude": {},
        "entrypoints": ["main.py"], "files": {"main.py": {"kind": "source"}},
    }
    evidence.write_text(json.dumps(record), encoding="utf-8")
    first = compare()
    assert not first["meets_minimum"]
    record["files"]["main.py"].update(sha256=first["hashes"]["main.py"], anchor="def run(")
    evidence.write_text(json.dumps(record), encoding="utf-8")
    accepted = compare()
    assert accepted["meets_minimum"] and compare() == accepted
    source.write_text("def run(): return 1", encoding="utf-8")
    changed = compare()
    assert changed["record_sha256"] == accepted["record_sha256"]
    assert changed["stale"] == ["main.py"] and not changed["meets_minimum"]


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not available")
def test_installed_research_templates_resolve_and_support_override(tmp_path: Path) -> None:
    _install(tmp_path)
    cmd_text = (tmp_path / ".sdd" / "commands" / "research.md").read_text(encoding="utf-8")
    base_command, = re.findall(r"`([^`\n]+research-template --json)`", cmd_text)

    for template_name in ("research-template", "explore-template"):
        cmd = base_command.replace("research-template", template_name)
        resolved = subprocess.run(
            shlex.split(cmd), cwd=tmp_path, capture_output=True, encoding="utf-8",
            timeout=30, check=False,
        )
        assert resolved.returncode == 0, resolved.stderr
        payload = json.loads(resolved.stdout)
        installed_template = (
            tmp_path / ".sdd" / "templates" / f"{template_name}.json"
        ).read_text(encoding="utf-8")
        assert payload["TEMPLATE_NAME"] == template_name
        assert payload["TEMPLATE_CONTENT"] == installed_template
        assert "__SDD_COMMAND_" not in payload["TEMPLATE_CONTENT"]
        json.loads(payload["TEMPLATE_CONTENT"])

    override = tmp_path / ".sdd" / "templates" / "overrides" / "research-template.json"
    override.parent.mkdir(parents=True)
    custom_tpl = '{"schema_version": "1.0", "artifact": "research-snapshot", "custom": true}\n'
    override.write_text(custom_tpl, encoding="utf-8", newline="\n")
    overridden = subprocess.run(
        shlex.split(base_command), cwd=tmp_path, capture_output=True, encoding="utf-8",
        timeout=30, check=False,
    )
    assert overridden.returncode == 0, overridden.stderr
    assert json.loads(overridden.stdout)["TEMPLATE_CONTENT"] == custom_tpl

    override.unlink()
    (tmp_path / ".sdd" / "templates" / "research-template.json").unlink()
    missing = subprocess.run(
        shlex.split(base_command), cwd=tmp_path, capture_output=True, encoding="utf-8",
        timeout=30, check=False,
    )
    assert missing.returncode == 1
    assert not missing.stdout
    assert "research-template" in missing.stderr

    invalid_cmd = base_command.replace("research-template", "../research-template")
    invalid = subprocess.run(
        shlex.split(invalid_cmd), cwd=tmp_path, capture_output=True, encoding="utf-8",
        timeout=30, check=False,
    )
    assert invalid.returncode == 1
    assert not invalid.stdout


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not available")
def test_installed_bug_command_resolves_bug_template_without_tasks(tmp_path: Path) -> None:
    _install(tmp_path)
    cmd_text = (tmp_path / ".sdd" / "commands" / "bug.md").read_text(encoding="utf-8")
    command, = re.findall(r"`([^`\n]+resolve_template\.py bug-template --json)`", cmd_text)

    resolved = subprocess.run(
        shlex.split(command), cwd=tmp_path, capture_output=True, encoding="utf-8",
        env=clean_env(), timeout=30, check=False,
    )
    assert resolved.returncode == 0, resolved.stderr
    payload = json.loads(resolved.stdout)
    assert payload["TEMPLATE_NAME"] == "bug-template"
    assert payload["TEMPLATE_CONTENT"] == (
        tmp_path / ".sdd" / "templates" / "bug-template.json"
    ).read_text(encoding="utf-8")
    assert json.loads(payload["TEMPLATE_CONTENT"])["artifact"] == "bug-package"


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not available")
def test_installed_python_command_reports_unicode_feature_errors(tmp_path: Path) -> None:
    _install(tmp_path)
    from tests.governance import ratify

    ratify(tmp_path)
    (tmp_path / "specs" / "001-功能").mkdir(parents=True)
    write_feature_json(tmp_path, "specs/001-功能")
    cmd_text = (tmp_path / ".sdd" / "commands" / "converge.md").read_text(encoding="utf-8")
    command = re.findall(r"`(uv run [^`\n]+check_prerequisites\.py[^`\n]*)`", cmd_text)[0]
    result = subprocess.run(
        shlex.split(command) + ["--require-spec"], cwd=tmp_path, capture_output=True, encoding="utf-8",
        env={**clean_env(), "PYTHONUTF8": "0"}, timeout=30, check=False,
    )
    assert result.returncode == 1
    assert not result.stdout
    assert "contract.json not found" in result.stderr
    assert "001-功能" in result.stderr


def test_reinstall_is_idempotent_and_preserves_user_edits(tmp_path: Path) -> None:
    _install(tmp_path)
    gov = tmp_path / ".sdd" / "governance.json"
    gov.write_text('{"custom": true}\n', encoding="utf-8")
    cmd_file = tmp_path / TASKS_CMD
    cmd_file.write_text("edited", encoding="utf-8")

    result = _install(tmp_path)

    assert result.written == []
    assert result.preserved == [TASKS_CMD]
    assert cmd_file.read_text(encoding="utf-8") == "edited"
    assert gov.read_text(encoding="utf-8") == '{"custom": true}\n'
    assert not result.governance_created
    assert core_status(tmp_path).modified == [TASKS_CMD]


def test_force_overwrites_user_edits(tmp_path: Path) -> None:
    _install(tmp_path)
    (tmp_path / TASKS_CMD).write_text("edited", encoding="utf-8")

    result = _install(tmp_path, force=True)

    assert result.written == [TASKS_CMD]
    assert core_status(tmp_path).modified == []


def test_untracked_existing_file_is_skipped_unless_forced(tmp_path: Path) -> None:
    existing = tmp_path / TASKS_CMD
    existing.parent.mkdir(parents=True)
    existing.write_text("mine", encoding="utf-8")

    result = _install(tmp_path)
    assert TASKS_CMD in result.skipped
    assert existing.read_text(encoding="utf-8") == "mine"

    forced = _install(tmp_path, force=True)
    assert TASKS_CMD in forced.written
    assert existing.read_text(encoding="utf-8") != "mine"


def test_upgrade_removes_only_unmodified_managed_legacy_scripts(tmp_path: Path) -> None:
    _install(tmp_path)
    removed = ".sdd/scripts/powershell/setup-tasks.ps1"
    modified = ".sdd/scripts/powershell/common.ps1"
    bash = ".sdd/scripts/bash/common.sh"
    untracked = ".sdd/scripts/powershell/custom.ps1"
    _track_legacy_files(tmp_path, removed, modified, bash, TASKS_CMD)
    (tmp_path / modified).write_text("customized", encoding="utf-8")
    (tmp_path / untracked).write_text("untracked", encoding="utf-8")
    assert core_status(tmp_path).script_type == "ps"

    result = _install(tmp_path)

    assert result.removed == [bash, removed]
    assert result.stale_preserved == [modified]
    assert (tmp_path / modified).read_text(encoding="utf-8") == "customized"
    assert (tmp_path / untracked).read_text(encoding="utf-8") == "untracked"
    assert not (tmp_path / removed).exists()
    assert not (tmp_path / bash).exists()
    assert "uv run --no-project" in (tmp_path / TASKS_CMD).read_text(encoding="utf-8")
    status = core_status(tmp_path)
    assert status.script_type == "py"
    assert status.source == SOURCE
    assert not status.modified
    assert not status.missing


def test_upgrade_retires_legacy_commands_without_discarding_customizations(tmp_path: Path) -> None:
    _install(tmp_path)
    old_align_cmd = ".sdd/commands/align.md"
    old_cleanup_role = ".sdd/roles/sdd-cleanup.md"
    old_checklist_cmd = ".sdd/commands/checklist.md"
    _track_legacy_files(tmp_path, old_align_cmd, old_cleanup_role, old_checklist_cmd)
    (tmp_path / old_checklist_cmd).write_text("customized", encoding="utf-8")
    untracked = tmp_path / ".agents/skills/custom-user-skill/SKILL.md"
    untracked.parent.mkdir(parents=True)
    untracked.write_text("untracked", encoding="utf-8")

    result = _install(tmp_path)

    assert old_align_cmd in result.removed
    assert old_cleanup_role in result.removed
    assert old_checklist_cmd in result.stale_preserved
    assert not (tmp_path / old_align_cmd).exists()
    assert not (tmp_path / old_cleanup_role).exists()
    assert (tmp_path / old_checklist_cmd).read_text(encoding="utf-8") == "customized"
    assert untracked.read_text(encoding="utf-8") == "untracked"
    assert (tmp_path / ".sdd/commands/tasks.md").is_file()
    assert (tmp_path / ".sdd/roles/sdd-planner.md").is_file()
    assert (tmp_path / WORKFLOW_SKILL).is_file()
    assert not (tmp_path / ".sdd/skills").exists()


def test_upgrade_to_unified_sdd_removes_retired_entries_and_reports_legacy_runs(
    tmp_path: Path,
) -> None:
    _install(tmp_path)
    legacy_paths = (
        ".sdd/workflows/accept/workflow.yml",
        ".sdd/workflows/deliver/workflow.yml",
        ".sdd/workflows/explore/workflow.yml",
        ".sdd/workflows/refactor/workflow.yml",
        ".sdd/workflows/specify/workflow.yml",
        ".sdd/commands/align.md",
        ".sdd/commands/clarify.md",
        ".sdd/commands/checklist.md",
        ".sdd/commands/constitution.md",
        ".sdd/roles/sdd-cleanup.md",
        ".sdd/templates/quickstart-template.md",
    )
    _track_legacy_files(tmp_path, *legacy_paths)
    customized_legacy = ".sdd/templates/quickstart-template.md"
    (tmp_path / customized_legacy).write_text("custom local quickstart copy\n", encoding="utf-8")

    # Business artifacts and user memory must survive in-place upgrade untouched.
    constitution = tmp_path / ".sdd/memory/constitution.md"
    constitution.parent.mkdir(parents=True, exist_ok=True)
    constitution.write_text("# User Constitution\n", encoding="utf-8")
    for rel, body in (
        ("specs/001-demo/spec.md", "# User Spec\n"),
        ("bugs/BUG-001/bug-package.json", "{}\n"),
        ("refactors/REF-001/v1/work-package.json", "{}\n"),
        ("tests/explore/EXP-001-demo/notes.md", "# Explore\n"),
    ):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    # Simulate an UNFINISHED pre-v3 run (checkpoint_schema=2, status=paused):
    # Issue #88 preflight must block BEFORE writing/removing any managed file.
    legacy_run_dir = tmp_path / ".sdd/workflows/runs/legacy-spec"
    legacy_run_dir.mkdir(parents=True, exist_ok=True)
    paused_state_bytes = json.dumps(
        {
            "run_id": "legacy-spec",
            "workflow_id": "sdd",
            "checkpoint_schema": 2,
            "installed_workflow_id": "sdd",
            "installed_registry_root": str(tmp_path.resolve()),
            "status": "paused",
            "step_results": {},
        }
    ).encode("utf-8")
    (legacy_run_dir / "state.json").write_bytes(paused_state_bytes)

    with pytest.raises(CoreInstallError, match="compatibility preflight failed"):
        _install(tmp_path)
    assert (tmp_path / legacy_paths[0]).is_file()
    assert (legacy_run_dir / "state.json").read_bytes() == paused_state_bytes
    assert any(
        issue["code"] == "UNFINISHED_LEGACY_RUN"
        for issue in core_status(tmp_path).compatibility_issues
    )

    # Once finished on the old pin (status=completed), historical run & legacy specs stay untouched and upgrade succeeds.
    legacy_state_bytes = json.dumps(
        {
            "run_id": "legacy-spec",
            "workflow_id": "sdd",
            "checkpoint_schema": 2,
            "installed_workflow_id": "sdd",
            "installed_registry_root": str(tmp_path.resolve()),
            "status": "completed",
            "step_results": {},
        }
    ).encode("utf-8")
    (legacy_run_dir / "state.json").write_bytes(legacy_state_bytes)

    result = _install(tmp_path)

    for rel in legacy_paths[:-1]:
        assert rel in result.removed, rel
        assert not (tmp_path / rel).exists(), rel
    assert result.stale_preserved == [customized_legacy]
    assert (tmp_path / customized_legacy).read_text(encoding="utf-8") == "custom local quickstart copy\n"
    assert constitution.read_text(encoding="utf-8") == "# User Constitution\n"
    assert (tmp_path / "specs/001-demo/spec.md").read_text(encoding="utf-8") == "# User Spec\n"
    assert (tmp_path / "bugs/BUG-001/bug-package.json").is_file()
    assert (tmp_path / "refactors/REF-001/v1/work-package.json").is_file()
    assert (tmp_path / "tests/explore/EXP-001-demo/notes.md").is_file()
    assert [p.name for p in (tmp_path / ".sdd/workflows").iterdir() if p.name != "runs"] == ["sdd"]
    assert not (tmp_path / ".sdd/skills").exists()
    assert sorted(p.name for p in (tmp_path / ".agents/skills").iterdir()) == ["sdd-workflow"]
    assert (tmp_path / ".sdd/commands/bug.md").is_file()
    assert (tmp_path / ".sdd/commands/refactor.md").is_file()
    assert (tmp_path / ".sdd/commands/govern.md").is_file()
    assert not (tmp_path / ".sdd/commands/architect.md").exists()
    assert (tmp_path / ".sdd/roles/sdd-planner.md").is_file()
    assert not (tmp_path / ".sdd/roles/sdd-cleanup.md").exists()
    assert (tmp_path / ".sdd/templates/refactor-template.json").is_file()
    assert len(result.legacy_runs) == 1
    assert result.legacy_runs[0]["run_id"] == "legacy-spec"
    assert (legacy_run_dir / "state.json").read_bytes() == legacy_state_bytes
    assert len(core_status(tmp_path).legacy_runs) == 1


def test_forced_refresh_does_not_follow_a_replaced_stale_directory(tmp_path: Path) -> None:
    if not _can_symlink(tmp_path):
        pytest.skip("symlinks unavailable")
    project = tmp_path / "project"
    project.mkdir()
    _install(project)
    _track_legacy_files(project, ".sdd/scripts/bash/common.sh")
    scripts = project / ".sdd" / "scripts" / "bash"
    outside = tmp_path / "outside"
    scripts.rename(outside)
    scripts.symlink_to(outside, target_is_directory=True)

    assert ".sdd/scripts/bash/common.sh" in core_status(project).modified
    result = _install(project, force=True)

    assert ".sdd/scripts/bash/common.sh" in result.stale_preserved
    assert (outside / "common.sh").is_file()


def test_status_reports_missing_and_uninstalled(tmp_path: Path) -> None:
    assert not core_status(tmp_path).installed

    _install(tmp_path)
    (tmp_path / TASKS_CMD).unlink()
    status = core_status(tmp_path)

    assert status.installed
    assert status.source == SOURCE
    assert status.script_type == "py"
    assert status.missing == [TASKS_CMD]


def test_uninstall_keeps_memory_runs_and_modified_files(tmp_path: Path) -> None:
    _install(tmp_path)
    (tmp_path / TASKS_CMD).write_text("edited", encoding="utf-8")
    run_state = tmp_path / ".sdd" / "workflows" / "runs" / "r1" / "state.json"
    run_state.parent.mkdir(parents=True)
    run_state.write_text("{}", encoding="utf-8")

    result = core_uninstall(tmp_path)

    assert result.preserved == [TASKS_CMD]
    assert CORE_STATE_FILE in result.removed
    assert (tmp_path / TASKS_CMD).exists()
    assert (tmp_path / ".sdd" / "governance.json").exists()
    assert run_state.exists()
    assert not (tmp_path / ".sdd" / "templates").exists()
    assert not (tmp_path / ".sdd" / "core.manifest.json").exists()
    assert (tmp_path / LOCK_FILE).is_file()
    assert not core_status(tmp_path).installed


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("legacy", [False, True])
def test_uninstall_preserves_identical_preexisting_file(tmp_path: Path, force: bool, legacy: bool) -> None:
    planned = next(item for item in plan_core_files() if item.rel == ".sdd/.gitignore")
    existing = tmp_path / planned.rel
    existing.parent.mkdir(parents=True)
    existing.write_bytes(planned.content)

    first = _install(tmp_path)
    assert planned.rel in first.unchanged
    if legacy:
        manifest_path = tmp_path / ".sdd/core.manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        data.setdefault("ownership_modes", {}).pop(planned.rel, None)
        manifest_path.write_text(json.dumps(data), encoding="utf-8")

    else:
        # Reinstalling must not promote a file Core never wrote to owned.
        again = _install(tmp_path)
        assert planned.rel in again.unchanged
    removed = core_uninstall(tmp_path, force=force)
    assert planned.rel in removed.preserved
    assert existing.read_bytes() == planned.content
    assert TASKS_CMD in removed.removed
    assert not (tmp_path / TASKS_CMD).exists()


def test_upgrade_preserves_preexisting_file_no_longer_shipped(tmp_path: Path, monkeypatch) -> None:
    planned = next(item for item in plan_core_files() if item.rel == ".sdd/.gitignore")
    existing = tmp_path / planned.rel
    existing.parent.mkdir(parents=True)
    existing.write_bytes(planned.content)
    _install(tmp_path)

    remaining = [item for item in plan_core_files() if item.rel != planned.rel]
    monkeypatch.setattr("sdd_workflow.core.install.plan_core_files", lambda **_: remaining)
    refreshed = _install(tmp_path, force=True)
    assert planned.rel in refreshed.stale_preserved
    assert existing.read_bytes() == planned.content
    assert planned.rel not in CoreManifest.load_project(tmp_path).files


def test_uninstall_force_removes_modified_files(tmp_path: Path) -> None:
    _install(tmp_path)
    (tmp_path / TASKS_CMD).write_text("edited", encoding="utf-8")
    (tmp_path / WORKFLOW_SKILL).write_text("edited skill", encoding="utf-8")

    result = core_uninstall(tmp_path, force=True)

    assert result.preserved == []
    assert not (tmp_path / ".agents" / "skills" / "sdd-workflow").exists()
    assert (tmp_path / ".agents" / "skills").is_dir()
    assert (tmp_path / ".agents").is_dir()
    assert not (tmp_path / ".sdd" / "commands").exists()
    assert not (tmp_path / ".sdd" / "roles").exists()


def test_uninstall_without_install_fails(tmp_path: Path) -> None:
    with pytest.raises(CoreInstallError, match="not installed"):
        core_uninstall(tmp_path)


def test_install_rejects_missing_project_and_bad_inputs(tmp_path: Path) -> None:
    with pytest.raises(CoreInstallError, match="does not exist"):
        _install(tmp_path / "missing")
    with pytest.raises(CoreInstallError):
        core_install(tmp_path, source="-x")
    assert not (tmp_path / ".sdd" / "core.json").exists()


def test_symlinked_managed_directory_is_never_written(tmp_path: Path) -> None:
    if not _can_symlink(tmp_path):
        pytest.skip("symlinks unavailable")
    outside = tmp_path / "outside"
    outside.mkdir()
    project = tmp_path / "project"
    (project / ".sdd").mkdir(parents=True)
    (project / ".sdd" / "commands").symlink_to(outside, target_is_directory=True)

    result = _install(project)

    assert TASKS_CMD in result.skipped
    assert list(outside.iterdir()) == []

    # Symlinked .agents/skills must fail closed without writing outside or misreporting success.
    project_entry = tmp_path / "project_entry"
    (project_entry / ".agents").mkdir(parents=True)
    (project_entry / ".agents" / "skills").symlink_to(outside, target_is_directory=True)
    with pytest.raises(CoreInstallError, match="Shared project Skill conflict"):
        _install(project_entry)
    assert list(outside.iterdir()) == []


def test_plan_is_deterministic() -> None:
    first = plan_core_files(version="1.0.0")
    second = plan_core_files(version="1.0.0")

    assert first == second
    assert len({item.rel for item in first}) == len(first)


def test_implement_guides_upgrade_status_uninstall_and_fail_closed(tmp_path: Path) -> None:
    from sdd_workflow.core.install import CoreAssets, locate_core_assets

    proj = tmp_path / "proj"
    proj.mkdir()
    _install(proj)
    guide_rels = [
        f".sdd/commands/implement/guides/{g}.md"
        for g in ("bugfix", "demo", "feature", "refactor", "research")
    ]
    for rel in guide_rels:
        assert (proj / rel).is_file(), rel

    # Simulate missing guides with user business assets preserved.
    shutil.rmtree(proj / ".sdd/commands/implement/guides")
    status_missing = core_status(proj)
    assert sorted(status_missing.missing) == guide_rels
    user_tasks = proj / "specs/001-demo/tasks.md"
    user_tasks.parent.mkdir(parents=True)
    user_tasks.write_text("- [ ] T001 [BUILD] Legacy task | Refs: FR-001 | Depends: none | Done when: ok\n", encoding="utf-8")

    # In-place upgrade restores all 5 guides without touching user assets.
    refreshed = _install(proj)
    for rel in guide_rels:
        assert rel in refreshed.written, rel
        assert (proj / rel).is_file(), rel
    assert "Legacy task" in user_tasks.read_text(encoding="utf-8")

    # Modifying one guide is detected by status and preserved on reinstall/uninstall.
    feature_guide = proj / ".sdd/commands/implement/guides/feature.md"
    feature_guide.write_text("custom feature guide", encoding="utf-8")
    assert core_status(proj).modified == [".sdd/commands/implement/guides/feature.md"]
    uninst = core_uninstall(proj)
    assert ".sdd/commands/implement/guides/feature.md" in uninst.preserved
    assert feature_guide.read_text(encoding="utf-8") == "custom feature guide"
    assert not (proj / ".sdd/commands/implement/guides/bugfix.md").exists()

    # Forced uninstall on a fresh install removes modified guide and prunes empty guides/ directory.
    proj_force = tmp_path / "proj_force"
    proj_force.mkdir()
    _install(proj_force)
    (proj_force / ".sdd/commands/implement/guides/feature.md").write_text("custom feature guide", encoding="utf-8")
    core_uninstall(proj_force, force=True)
    assert not (proj_force / ".sdd/commands/implement/guides").exists()

    # Missing required guide fails closed at plan_core_files.
    base_assets = locate_core_assets()
    broken_cmds = tmp_path / "broken_cmds"
    shutil.copytree(base_assets.commands, broken_cmds)
    (broken_cmds / "implement/guides/demo.md").unlink()
    broken_assets = CoreAssets(
        commands=broken_cmds,
        templates=base_assets.templates,
        scripts=base_assets.scripts,
        workflows=base_assets.workflows,
        contracts=base_assets.contracts,
    )
    with pytest.raises(CoreInstallError, match="missing required guide.*guides/demo.md"):
        plan_core_files(assets=broken_assets, version="1.0.0")


def test_upgrade_persists_previous_and_retired_hashes_in_manifest(tmp_path: Path) -> None:
    import hashlib

    _install(tmp_path)
    manifest_path = tmp_path / ".sdd" / "core.manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry_rel = WORKFLOW_SKILL
    old_entry_bytes = b"old sdd-workflow content\n"
    old_entry_hash = hashlib.sha256(old_entry_bytes).hexdigest()
    (tmp_path / entry_rel).write_bytes(old_entry_bytes)
    data["files"][entry_rel] = old_entry_hash

    legacy_rel = ".sdd/roles/sdd-cleanup.md"
    legacy_bytes = b"old retired sdd-cleanup\n"
    legacy_hash = hashlib.sha256(legacy_bytes).hexdigest()
    legacy_path = tmp_path / legacy_rel
    legacy_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_path.write_bytes(legacy_bytes)
    data["files"][legacy_rel] = legacy_hash
    data.setdefault("ownership_modes", {})[legacy_rel] = "whole"
    manifest_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    res = _install(tmp_path)
    assert legacy_rel in res.removed
    assert entry_rel in res.written

    updated = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert updated.get("retired_hashes", {}).get(legacy_rel) == legacy_hash
    assert old_entry_hash in updated.get("previous_hashes", {}).get(entry_rel, [])


def test_shared_entry_lifecycle_repair_conflict_and_parent_protection(tmp_path: Path) -> None:
    from sdd_workflow._assets import get_sdd_version
    from sdd_workflow.core.install import _prune_empty_parents
    from sdd_workflow.file_helper import FileHelper

    # 1. Pre-existing unmanaged .agents/skills/sdd-workflow/SKILL.md blocks install (even if identical bytes!).
    planned_entry = next(
        item for item in plan_core_files(version=get_sdd_version()) if item.rel == WORKFLOW_SKILL
    )
    conflict_proj = tmp_path / "conflict_proj"
    conflict_entry = conflict_proj / WORKFLOW_SKILL
    conflict_entry.parent.mkdir(parents=True)
    conflict_entry.write_bytes(planned_entry.content)
    with pytest.raises(CoreInstallError, match="not managed by SDD Workflow Core"):
        _install(conflict_proj)
    assert not (conflict_proj / ".sdd").exists()
    assert conflict_entry.read_bytes() == planned_entry.content

    # Forced install claims whole ownership and subsequent install is idempotent.
    forced = _install(conflict_proj, force=True)
    assert WORKFLOW_SKILL in forced.written
    assert CoreManifest.load_project(conflict_proj).owns_file(WORKFLOW_SKILL)
    repeat = _install(conflict_proj)
    assert repeat.written == []
    assert WORKFLOW_SKILL in repeat.unchanged

    # 2. Missing shared entry is detected by status and repaired by core_install.
    conflict_entry.unlink()
    assert core_status(conflict_proj).missing == [WORKFLOW_SKILL]
    repaired = _install(conflict_proj)
    assert repaired.written == [WORKFLOW_SKILL]
    assert conflict_entry.read_bytes() == planned_entry.content
    assert core_status(conflict_proj).missing == []

    # 3. User modification is detected by status, blocks non-forced install without overwriting, and survives uninstall.
    conflict_entry.write_text("# Custom user edits\n", encoding="utf-8")
    assert core_status(conflict_proj).modified == [WORKFLOW_SKILL]
    with pytest.raises(CoreInstallError, match="modified locally"):
        _install(conflict_proj)
    assert conflict_entry.read_text(encoding="utf-8") == "# Custom user edits\n"

    sibling_skill = conflict_proj / ".agents/skills/user-own-skill/SKILL.md"
    sibling_skill.parent.mkdir(parents=True)
    sibling_skill.write_text("# Sibling skill\n", encoding="utf-8")
    agents_note = conflict_proj / ".agents/README.md"
    agents_note.write_text("# User agents dir note\n", encoding="utf-8")

    uninst_keep = core_uninstall(conflict_proj)
    assert WORKFLOW_SKILL in uninst_keep.preserved
    assert conflict_entry.read_text(encoding="utf-8") == "# Custom user edits\n"
    assert sibling_skill.read_text(encoding="utf-8") == "# Sibling skill\n"
    assert agents_note.read_text(encoding="utf-8") == "# User agents dir note\n"

    # 4. Clean install + uninstall preserves sibling skills, user files, and empty .agents/.agents/skills parents.
    clean_proj = tmp_path / "clean_proj"
    clean_proj.mkdir()
    _install(clean_proj)
    uninst_clean = core_uninstall(clean_proj)
    assert WORKFLOW_SKILL in uninst_clean.removed
    assert not (clean_proj / ".agents/skills/sdd-workflow").exists()
    assert (clean_proj / ".agents/skills").is_dir()
    assert (clean_proj / ".agents").is_dir()

    # Direct _prune_empty_parents also stops at .agents/skills and .agents.
    (clean_proj / ".agents/skills/temp-empty").mkdir(parents=True)
    with FileHelper(clean_proj) as files:
        _prune_empty_parents(files, Path(".agents/skills/temp-empty"))
    assert not (clean_proj / ".agents/skills/temp-empty").exists()
    assert (clean_proj / ".agents/skills").is_dir()
    assert (clean_proj / ".agents").is_dir()


def test_agents_template_renders_role_command_index_without_unresolved_tokens() -> None:
    plan = plan_core_files(version="1.0.0")
    agents_file = next((p for p in plan if p.rel == "templates/agents-template.md"), None)
    if agents_file is None:
        agents_file = next(p for p in plan if p.rel.endswith("agents-template.md"))
    text = agents_file.content.decode("utf-8")
    assert "{{ROLE_COMMAND_INDEX}}" not in text
    assert "__SDD_COMMAND_" not in text
    for cmd in ("sdd.specify", "sdd.govern", "sdd.tasks", "sdd.implement", "sdd.converge"):
        assert cmd in text
    assert "sdd.cleanup" not in text
    assert "sdd-cleanup" not in text
