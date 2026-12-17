"""Exercise the cleanup precondition and residue check against real Git repositories."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/python/cleanup_check.py"
TEMPLATE = Path(__file__).resolve().parents[1] / "templates/constitution-template.md"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")


def phase_section(phase, baseline):
    return (
        "## Delivery Phase\n\n<!-- Example: - **Phase**: OFFLINE_ITERATION -->\n\n"
        f"- **Phase**: {phase}\n- **Compatibility Baseline**: {baseline}\n"
        "- **Decided By**: Owner\n- **Decided On**: 2026-12-16\n\n## Governance\n"
    )


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def commit(root, message="update"):
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", message)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    memory = tmp_path / ".sdd/memory"
    memory.mkdir(parents=True)
    (memory / "constitution.md").write_text(
        "# Demo\n\n" + phase_section("OFFLINE_ITERATION", "N/A"), encoding="utf-8")
    (tmp_path / "README.md").write_text("[Guide](docs/guide.md)\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/guide.md").write_text("See [legacy](../specs/001-legacy/spec.md#top).\n")
    (tmp_path / "specs/001-legacy").mkdir(parents=True)
    (tmp_path / "specs/001-legacy/spec.md").write_text("# Legacy\n")
    commit(tmp_path, "initial")
    return tmp_path


def check(root, *extra, error=False, script=SCRIPT):
    result = subprocess.run(
        [sys.executable, str(script), "--json", *extra], check=False, cwd=root,
        env={**os.environ, "SPECIFY_INIT_DIR": str(root)}, capture_output=True, text=True,
    )
    if error:
        assert result.returncode == 1 and not result.stdout
        assert "ERROR:" in result.stderr
        return result.stderr
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_clean_repository_reports_declared_phase_and_no_residue(repo):
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    result = check(repo)
    assert result == {
        "clean": True, "dirty": [], "base_commit": head, "phase": "OFFLINE_ITERATION",
        "phase_source": "declared", "compatibility_baseline": None,
        "broken_links": [], "retired_references": [], "residue_free": True,
    }


def test_first_run_of_installed_check_leaves_clean_repository_unchanged(repo, monkeypatch):
    installed_dir = repo / ".sdd/scripts/python"
    installed_dir.mkdir(parents=True)
    installed_script = installed_dir / SCRIPT.name
    shutil.copyfile(SCRIPT, installed_script)
    shutil.copyfile(SCRIPT.with_name("common.py"), installed_dir / "common.py")
    commit(repo, "install project scripts")
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)

    result = check(repo, script=installed_script)

    assert result["dirty"] == []
    assert result["clean"] and result["residue_free"]
    assert not (installed_dir / "__pycache__").exists()


def test_dirty_tree_includes_untracked_and_renamed_paths(repo):
    (repo / "notes.txt").write_text("draft")
    git(repo, "mv", "README.md", "INDEX.md")
    result = check(repo)
    assert not result["clean"] and not result["residue_free"]
    assert result["dirty"] == ["INDEX.md", "README.md", "notes.txt"]


def test_deletion_exposes_broken_links_and_retired_references(repo):
    shutil.rmtree(repo / "specs/001-legacy")
    result = check(repo, "--retired", "specs/001-legacy")
    assert result["dirty"] == ["specs/001-legacy/spec.md"]
    assert result["broken_links"] == [
        {"file": "docs/guide.md", "line": 1, "target": "../specs/001-legacy/spec.md#top"},
    ]
    assert result["retired_references"] == [
        {"token": "specs/001-legacy", "file": "docs/guide.md", "line": 1},
    ]
    assert not result["residue_free"]
    (repo / "docs/guide.md").write_text("Current guide.\n")
    repaired = check(repo, "--retired", "specs/001-legacy")
    assert repaired["broken_links"] == repaired["retired_references"] == []


def test_links_in_code_fences_urls_and_placeholders_are_ignored(repo):
    (repo / "docs/guide.md").write_text(
        "```\n[x](missing.md)\n```\n[web](https://example.com/a.md) [p]([PATH]) [a](#top)\n")
    commit(repo)
    assert check(repo)["broken_links"] == []


def test_cleanup_skips_core_and_align_corpus_but_scans_other_memory(repo):
    (repo / ".sdd/templates").mkdir()
    (repo / ".sdd/templates/x.md").write_text("[gone](nowhere.md) LEGACY-API\n")
    (repo / ".sdd/memory/domain.md").write_text(
        "## Deprecated & Disambiguation\nLEGACY-API -> OP-001 [old](gone.md)\n")
    commit(repo)
    assert check(repo, "--retired", "LEGACY-API")["residue_free"]

    (repo / ".sdd/memory/notes.md").write_text("[old](gone.md) LEGACY-API\n")
    commit(repo)
    result = check(repo, "--retired", "LEGACY-API")
    assert result["broken_links"] == [
        {"file": ".sdd/memory/notes.md", "line": 1, "target": "gone.md"},
    ]
    assert result["retired_references"] == [
        {"token": "LEGACY-API", "file": ".sdd/memory/notes.md", "line": 1},
    ]


@pytest.mark.parametrize("constitution", [
    "# Demo\n",
    TEMPLATE.read_text(encoding="utf-8"),
])
def test_absent_or_unfilled_phase_defaults_to_online_maintenance(repo, constitution):
    (repo / ".sdd/memory/constitution.md").write_text(constitution, encoding="utf-8")
    commit(repo)
    result = check(repo)
    assert (result["phase"], result["phase_source"]) == ("ONLINE_MAINTENANCE", "default")
    assert result["compatibility_baseline"] is None


def test_online_maintenance_reports_its_baseline(repo):
    (repo / ".sdd/memory/constitution.md").write_text(
        phase_section("ONLINE_MAINTENANCE", "`v2.3.0`"), encoding="utf-8")
    commit(repo)
    result = check(repo)
    assert (result["phase"], result["compatibility_baseline"]) == ("ONLINE_MAINTENANCE", "v2.3.0")


@pytest.mark.parametrize(("constitution", "message"), [
    (phase_section("STAGING", "N/A"), "Unknown delivery phase"),
    (phase_section("ONLINE_MAINTENANCE", "N/A"), "requires a Compatibility Baseline"),
    (phase_section("ONLINE_MAINTENANCE", "[COMPATIBILITY_BASELINE]"), "requires a Compatibility"),
    (phase_section("OFFLINE_ITERATION", "N/A") * 2, "Duplicate Delivery Phase section"),
    ("## Delivery Phase\n- **Phase**: OFFLINE_ITERATION\n- **Phase**: ONLINE_MAINTENANCE\n",
     "Duplicate Delivery Phase field"),
])
def test_invalid_phase_declarations_fail_closed(repo, constitution, message):
    (repo / ".sdd/memory/constitution.md").write_text(constitution, encoding="utf-8")
    commit(repo)
    assert message in check(repo, error=True)


def test_missing_constitution_fails(repo):
    (repo / ".sdd/memory/constitution.md").unlink()
    commit(repo)
    assert "Missing .sdd/memory/constitution.md" in check(repo, error=True)


def test_requires_git_repository_and_committed_head(tmp_path):
    (tmp_path / ".sdd/memory").mkdir(parents=True)
    (tmp_path / ".sdd/memory/constitution.md").write_text("# Demo\n")
    if subprocess.run(["git", "-C", str(tmp_path), "rev-parse"], capture_output=True, check=False).returncode != 0:
        assert "requires a Git repository" in check(tmp_path, error=True)
    git(tmp_path, "init", "-q")
    assert "requires a committed HEAD" in check(tmp_path, error=True)


def test_project_root_must_be_the_repository_root(repo):
    nested = repo / "app"
    (nested / ".sdd/memory").mkdir(parents=True)
    (nested / ".sdd/memory/constitution.md").write_text("# Demo\n")
    commit(repo)
    assert "must be the Git repository root" in check(nested, error=True)


@pytest.mark.parametrize("token", ["", " padded", "two\nlines"])
def test_invalid_retired_tokens_are_rejected(repo, token):
    assert "Invalid retired token" in check(repo, "--retired", token, error=True)


def test_check_is_read_only(repo):
    (repo / "specs/001-legacy/spec.md").unlink()
    before = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                            capture_output=True, text=True, check=True).stdout
    check(repo, "--retired", "specs/001-legacy")
    after = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                           capture_output=True, text=True, check=True).stdout
    assert before == after
