"""Run local PR checks from a clean checkout with uv run --extra test python scripts/ci.py."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml


ROOT = Path(__file__).resolve().parents[1]


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).rstrip("\n")


def revision(base_ref: str) -> tuple[str, str]:
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError("Local CI needs a clean checkout of the candidate commit.")
    head = git("rev-parse", "HEAD")
    base = git("rev-parse", "--verify", "--end-of-options", f"{base_ref}^{{commit}}")
    if git("merge-base", base, head) != base:
        raise RuntimeError("Test the merge result against the current PR base.")
    return base, head


def run(*args: str, **env: str) -> None:
    print("+", *args, flush=True)
    subprocess.run(args, cwd=ROOT, env={**os.environ, **env}, check=True)


def checks(base: str, head: str, tmp: Path) -> None:
    python = sys.executable
    run("git", "diff", "--check", base, head)
    run(python, ".github/scripts/check_acceptance_rules.py", ACCEPTANCE_DIFF_BASE=base)
    run(python, ".github/scripts/check_file_helper_migration.py", "--base", base, "--head", head)
    run(python, ".github/scripts/check_security_requirements.py",
        DEPENDENCY_DIFF_BASE=base, DEPENDENCY_DIFF_HEAD=head,
        GENERATED_REQUIREMENTS=str(tmp / "audit.txt"))
    run("uvx", "--from", "pip-audit==2.10.0", "pip-audit", "--disable-pip", "--require-hashes",
        "-r", ".github/security-audit-requirements.txt", "--progress-spinner", "off")
    run("uvx", "ruff@0.15.0", "check", "src", "tests", "scripts/ci.py")
    workflow = yaml.safe_load((ROOT / ".github/workflows/lint.yml").read_text(encoding="utf-8"))
    globs = workflow["jobs"]["checks"]["env"]["DOC_GLOBS"].split()
    run(shutil.which("npx") or "npx", "--yes", "markdownlint-cli2@0.24.2", *globs)
    scripts = git("ls-files", "-z", "--", "*.sh").split("\0")[:-1]
    if scripts:
        run("shellcheck", "--severity=error", "--", *scripts)
    run(str(Path(python).with_name("sdd.exe" if os.name == "nt" else "sdd")), "--help")
    run("uv", "build", "--wheel", "--out-dir", str(tmp))
    wheel, = tmp.glob("*.whl")
    run(python, "-m", "pytest", "tests", "-n", "auto", "-q", "-rs", PYTEST_ADDOPTS="",
        SDD_TEST_WHEEL="1", SDD_TEST_WHEEL_PATH=str(wheel))


def main(base_ref: str) -> None:
    if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        raise RuntimeError("Use uv run --extra test python scripts/ci.py in this checkout.")
    base, head = revision(base_ref)
    print(f"Local CI {base}..{head} with Python {sys.version.split()[0]}", flush=True)
    with TemporaryDirectory() as tmp:
        checks(base, head, Path(tmp))
    if revision(base_ref) != (base, head):
        raise RuntimeError("The candidate or base changed during local CI.")
    print(f"Local CI passed for {base}..{head}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/main", help="Fetched PR base ref or commit")
    try:
        main(parser.parse_args().base)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Local CI failed: {exc}")
