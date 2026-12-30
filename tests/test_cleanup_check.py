"""Exercise the cleanup precondition and residue check against real Git repositories."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.governance import ratify

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/python/cleanup_check.py"
TEMPLATE = Path(__file__).resolve().parents[1] / "templates/governance-template.json"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")


def gov_json(phase, baseline="N/A"):
    doc = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    doc["delivery_phase"] = {
        "phase": phase,
        "compatibility_baseline": baseline,
        "decided_by_decision_id": None,
    }
    return json.dumps(doc, indent=2) + "\n"


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def commit(root, message="update"):
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", message)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    sdd = tmp_path / ".sdd"
    sdd.mkdir(parents=True)
    (sdd / "governance.json").write_text(gov_json("OFFLINE_ITERATION"), encoding="utf-8")
    ratify(tmp_path)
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
        env={**os.environ, "SDD_INIT_DIR": str(root)}, capture_output=True, text=True,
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
    for name in ("common.py", "sdd_conditions.py", "contract_check.py", "data_contracts.py"):
        shutil.copyfile(SCRIPT.with_name(name), installed_dir / name)
    contracts = repo / ".sdd/contracts"
    contracts.mkdir()
    for name in ("governance.schema.json", "human-decision.schema.json"):
        shutil.copyfile(TEMPLATE.parents[1] / "contracts" / name, contracts / name)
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


def test_cleanup_skips_core_but_scans_governance_and_docs(repo):
    (repo / ".sdd/templates").mkdir()
    (repo / ".sdd/templates/x.md").write_text("[gone](nowhere.md) LEGACY-API\n")
    commit(repo)
    assert check(repo, "--retired", "LEGACY-API")["residue_free"]

    (repo / ".sdd/governance.json").write_text(
        gov_json("ONLINE_MAINTENANCE", "v1.0") + "", encoding="utf-8"
    )
    gov_doc = json.loads((repo / ".sdd/governance.json").read_text(encoding="utf-8"))
    gov_doc["deferred_intents"] = ["LEGACY-API"]
    (repo / ".sdd/governance.json").write_text(json.dumps(gov_doc, indent=2) + "\n", encoding="utf-8")
    ratify(repo)
    (repo / "docs/notes.md").write_text("[old](gone.md) LEGACY-API\n")
    commit(repo)
    result = check(repo, "--retired", "LEGACY-API")
    assert result["broken_links"] == [
        {"file": "docs/notes.md", "line": 1, "target": "gone.md"},
    ]
    assert any(r["token"] == "LEGACY-API" and r["file"] == "docs/notes.md" for r in result["retired_references"])
    assert any(r["token"] == "LEGACY-API" and r["file"] == ".sdd/governance.json" for r in result["retired_references"])


@pytest.mark.parametrize("gov_text", [
    "{}\n",
    gov_json(""),
])
def test_absent_or_unfilled_phase_never_defaults_to_online_maintenance(repo, gov_text):
    (repo / ".sdd/governance.json").write_text(gov_text, encoding="utf-8")
    commit(repo)
    assert "INVALID REPAIR_GOVERNANCE" in check(repo, error=True)


def test_online_maintenance_reports_its_baseline(repo):
    (repo / ".sdd/governance.json").write_text(
        gov_json("ONLINE_MAINTENANCE", "v2.3.0"), encoding="utf-8")
    ratify(repo)
    commit(repo)
    result = check(repo)
    assert (result["phase"], result["compatibility_baseline"]) == ("ONLINE_MAINTENANCE", "v2.3.0")


@pytest.mark.parametrize(("gov_text", "message"), [
    (gov_json("STAGING", "N/A"), "$.delivery_phase.phase"),
    (gov_json("ONLINE_MAINTENANCE", "N/A"), "delivery_phase.compatibility_baseline"),
    (gov_json("ONLINE_MAINTENANCE", "[COMPATIBILITY_BASELINE]"), "delivery_phase.compatibility_baseline"),
    ("not json\n", "Repair the governance file"),
    ("[]\n", "Expected type ['object']"),
])
def test_invalid_phase_declarations_fail_closed(repo, gov_text, message):
    (repo / ".sdd/governance.json").write_text(gov_text, encoding="utf-8")
    commit(repo)
    diagnostic = check(repo, error=True)
    assert "INVALID REPAIR_GOVERNANCE" in diagnostic and message in diagnostic


def test_missing_governance_fails(repo):
    (repo / ".sdd/governance.json").unlink()
    commit(repo)
    assert "MISSING RESTORE_GOVERNANCE" in check(repo, error=True)


def test_requires_git_repository_and_committed_head(tmp_path):
    (tmp_path / ".sdd").mkdir(parents=True)
    (tmp_path / ".sdd/governance.json").write_text(gov_json("OFFLINE_ITERATION"), encoding="utf-8")
    if subprocess.run(["git", "-C", str(tmp_path), "rev-parse"], capture_output=True, check=False).returncode != 0:
        assert "requires a Git repository" in check(tmp_path, error=True)
    git(tmp_path, "init", "-q")
    assert "requires a committed HEAD" in check(tmp_path, error=True)


def test_project_root_must_be_the_repository_root(repo):
    nested = repo / "app"
    (nested / ".sdd").mkdir(parents=True)
    (nested / ".sdd/governance.json").write_text(gov_json("OFFLINE_ITERATION"), encoding="utf-8")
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
