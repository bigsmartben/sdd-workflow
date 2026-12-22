"""Exercise the installed project script against the working tree, without Git."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/python/research_evidence.py"


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".sdd").mkdir()
    evidence = tmp_path / "tests/research/evidence"
    evidence.mkdir(parents=True)
    for name in ("main", "api", "helper", "other", "last"):
        (tmp_path / f"{name}.py").write_text(f"def {name}(): pass", encoding="utf-8")
    (tmp_path / "README.md").touch()
    return {
        "policy": "source-ssot-v1", "mode": "full", "roots": ["."],
        "exclude": {"README.md": "documentation"}, "entrypoints": ["main.py"],
        "files": {path.name: {"kind": "source"} for path in tmp_path.glob("*.py")},
    }


def check(root, manifest, *, error=False):
    path = root / "tests/research/evidence/sys-demo.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "sys-demo", "--json"], cwd=root,
        env={**os.environ, "SPECIFY_INIT_DIR": str(root)}, capture_output=True, text=True,
    )
    if error:
        assert result.returncode == 1 and not result.stdout
        assert "ERROR:" in result.stderr
        return
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def inspect_files(root, project):
    initial = check(root, project)
    assert initial["inspected"] == 0 and not initial["meets_minimum"]
    for name, digest in initial["hashes"].items():
        project["files"][name].update(sha256=digest, anchor=f"def {Path(name).stem}(")


def test_reuse_and_incremental_invalidation(tmp_path, project):
    inspect_files(tmp_path, project)
    project["files"]["main.py"]["depends_on"] = ["api.py"]
    project["files"]["api.py"]["depends_on"] = ["helper.py"]
    (tmp_path / "README.md").write_text("changed")
    result = check(tmp_path, project)
    assert result["inspected"] == result["total"] == 5 and result["meets_minimum"]
    (tmp_path / "helper.py").write_text("def helper(): return 2")
    result = check(tmp_path, project)
    assert result["pending"] == ["api.py", "helper.py", "main.py"]
    assert result["missing_entrypoints"] == ["main.py"]
    assert not result["meets_minimum"]
    (tmp_path / "helper.py").unlink()
    (tmp_path / "new.py").touch()
    result = check(tmp_path, project)
    assert result["removed"] == ["helper.py"] and result["unknown"] == ["new.py"]
    assert not result["meets_minimum"]


def test_full_and_scoped_thresholds(tmp_path, project):
    inspect_files(tmp_path, project)
    project["files"]["last.py"] = {"kind": "source"}
    assert check(tmp_path, project)["meets_minimum"]
    project["mode"] = "incremental"
    assert not check(tmp_path, project)["meets_minimum"]
    project["mode"] = "full"
    project["entrypoints"].append("last.py")
    assert not check(tmp_path, project)["meets_minimum"]
    project["entrypoints"] = ["main.py"]
    project["files"]["main.py"]["anchor"] = "absent"
    assert not check(tmp_path, project)["meets_minimum"]


@pytest.mark.parametrize("field,value", [
    ("policy", "legacy"), ("roots", ["../outside"]), ("roots", []),
    ("roots", ["missing"]), ("entrypoints", []), ("files", {"x": None}),
])
def test_invalid_or_unverifiable_manifest(tmp_path, project, field, value):
    project[field] = value
    check(tmp_path, project, error=True)


def test_greenfield_and_new_entrypoint(tmp_path, project):
    package = tmp_path / "package"
    package.mkdir()
    project.update(roots=["package"], files={}, entrypoints=[], no_entrypoints="Empty package")
    result = check(tmp_path, project)
    assert result["production"] == result["total"] == 0 and result["meets_minimum"]
    entry = "package/__init__.py"
    (tmp_path / entry).touch()
    assert check(tmp_path, project)["unknown"] == [entry]
    del project["no_entrypoints"]
    project["entrypoints"] = [entry]
    project["files"][entry] = {"kind": "source"}
    digest = check(tmp_path, project)["hashes"][entry]
    project["files"][entry].update(sha256=digest, anchor="<empty>")
    assert check(tmp_path, project)["meets_minimum"]


def test_scoped_refresh_includes_external_interface_and_config(tmp_path, project):
    (tmp_path / "build.toml").write_text("enabled = true")
    project.update(mode="incremental", roots=["main.py", "api.py", "build.toml"])
    project["files"] = {
        "main.py": {"kind": "source", "depends_on": ["api.py"]},
        "api.py": {"kind": "source"},
        "build.toml": {"kind": "config"},
    }
    hashes = check(tmp_path, project)["hashes"]
    for name, digest in hashes.items():
        project["files"][name].update(sha256=digest, anchor=(tmp_path / name).read_text())
    before = check(tmp_path, project)
    assert before["production"] == 2 and before["inspected"] == 3
    (tmp_path / "other.py").unlink()
    assert check(tmp_path, project) == before
    (tmp_path / "api.py").write_text("def api(version): pass")
    changed = check(tmp_path, project)
    assert changed["stale"] == ["api.py", "main.py"]
    assert not changed["meets_minimum"]
    for name in changed["stale"]:
        project["files"][name].update(sha256=changed["hashes"][name], anchor=(tmp_path / name).read_text())
    assert check(tmp_path, project)["meets_minimum"]


def test_producer_agnostic_evidence_contract_accepts_valid_and_rejects_narrow_or_stale(tmp_path):
    """Any compliant producer's evidence passes without producer tags; narrow/stale fails."""
    (tmp_path / ".sdd").mkdir()
    (tmp_path / "tests/research/evidence").mkdir(parents=True)
    (tmp_path / "pkg").mkdir()
    (tmp_path / "other_pkg").mkdir()
    (tmp_path / "pkg/core.py").write_text("class CoreEngine: pass\n", encoding="utf-8")
    (tmp_path / "other_pkg/worker.py").write_text("def run_worker(): pass\n", encoding="utf-8")

    # Narrower scope record covers pkg/ only; fails when evaluated against repository-wide root '.'
    narrow = {
        "policy": "source-ssot-v1",
        "mode": "full",
        "roots": ["pkg"],
        "exclude": {},
        "entrypoints": ["pkg/core.py"],
        "files": {"pkg/core.py": {"kind": "source"}},
    }
    digest = check(tmp_path, narrow)["hashes"]["pkg/core.py"]
    narrow["files"]["pkg/core.py"].update(sha256=digest, anchor="class CoreEngine:")
    assert check(tmp_path, narrow)["meets_minimum"]

    repo_wide_from_narrow = {**narrow, "roots": ["."]}
    widened_report = check(tmp_path, repo_wide_from_narrow)
    assert widened_report["unknown"] == ["other_pkg/worker.py"]
    assert not widened_report["meets_minimum"]

    # Independent compliant producer computes SHA-256 directly with no producer identity tag
    import hashlib

    worker_digest = hashlib.sha256((tmp_path / "other_pkg/worker.py").read_bytes()).hexdigest()
    compliant = {
        "policy": "source-ssot-v1",
        "mode": "full",
        "roots": ["."],
        "exclude": {},
        "entrypoints": ["pkg/core.py", "other_pkg/worker.py"],
        "files": {
            "pkg/core.py": {"kind": "source", "sha256": digest, "anchor": "class CoreEngine:"},
            "other_pkg/worker.py": {
                "kind": "source",
                "sha256": worker_digest,
                "anchor": "def run_worker():",
            },
        },
    }
    accepted = check(tmp_path, compliant)
    assert accepted["meets_minimum"] and accepted["record_sha256"]

    # Stale digest after source mutation is rejected
    (tmp_path / "other_pkg/worker.py").write_text("def run_worker(v2): pass\n", encoding="utf-8")
    stale_report = check(tmp_path, compliant)
    assert stale_report["stale"] == ["other_pkg/worker.py"]
    assert not stale_report["meets_minimum"]


def test_migrated_record_preserves_bytes_without_legacy_fallback(tmp_path, project):
    inspect_files(tmp_path, project)
    assert check(tmp_path, project)["meets_minimum"]
    canonical = tmp_path / "tests/research/evidence/sys-demo.json"
    original = canonical.read_bytes()
    old = tmp_path / ".sdd/memory/research/evidence/sys-demo.json"
    old.parent.mkdir(parents=True)
    old.write_bytes(original)
    canonical.unlink()
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "sys-demo", "--json"], cwd=tmp_path,
        env={**os.environ, "SPECIFY_INIT_DIR": str(tmp_path)}, capture_output=True, text=True,
    )
    assert result.returncode == 1  # never read an old path silently
    canonical.write_bytes(old.read_bytes())
    assert canonical.read_bytes() == original == old.read_bytes()
    assert check(tmp_path, project)["meets_minimum"]
