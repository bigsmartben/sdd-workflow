"""Exercise the local PR runner without dispatching CI or recursively running pytest."""

from pathlib import Path
import runpy
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / "scripts/ci.py"


@pytest.fixture
def runner(monkeypatch):
    main = runpy.run_path(str(CI))["main"]
    state = {"base": "a" * 40, "head": "b" * 40, "dirty": "", "scripts": ""}
    calls = []

    def git(*args):
        if args[0] == "status":
            return state["dirty"]
        if args[0] == "rev-parse":
            return state["head"] if args[-1] == "HEAD" else state["base"]
        if args[0] == "merge-base":
            return state.get("ancestor", state["base"])
        if args[0] == "ls-files":
            return state["scripts"]
        pytest.fail(f"Unexpected Git command {args}")

    def run(*args, **env):
        calls.append((args, env))
        if args[:2] == ("uv", "build"):
            (Path(args[-1]) / "test.whl").touch()
        if "pytest" in args:
            assert Path(env["SDD_TEST_WHEEL_PATH"]).is_file()
            state.update(state.get("after", {}))
        if state.get("fail") in args:
            raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(sys, "prefix", str(ROOT / ".venv"))
    monkeypatch.setitem(main.__globals__, "git", git)
    monkeypatch.setitem(main.__globals__, "run", run)
    return main, state, calls


def test_ci_checks_the_whole_diff_and_runs_wheel_tests(runner):
    main, state, calls = runner
    main("origin/main")
    base, head = state["base"], state["head"]
    assert (("git", "diff", "--check", base, head), {}) in calls
    assert ((sys.executable, ".github/scripts/check_acceptance_rules.py"), {"ACCEPTANCE_DIFF_BASE": base}) in calls
    assert ((sys.executable, ".github/scripts/check_file_helper_migration.py", "--base", base, "--head", head), {}) in calls
    audit = next(env for args, env in calls if ".github/scripts/check_security_requirements.py" in args)
    assert (audit["DEPENDENCY_DIFF_BASE"], audit["DEPENDENCY_DIFF_HEAD"]) == (base, head)
    commands = [args for args, _ in calls]
    assert any("pip-audit" in args and "--require-hashes" in args for args in commands)
    assert any("ruff@0.15.0" in args for args in commands)
    assert any("markdownlint-cli2@0.24.2" in args and "docs/**/*.md" in args for args in commands)
    assert all(args[0] != "shellcheck" for args in commands)
    assert calls[-1][0][:6] == (sys.executable, "-m", "pytest", "tests", "-n", "auto")
    assert calls[-1][1]["SDD_TEST_WHEEL"] == "1"


@pytest.mark.parametrize("bad", [{"dirty": " M file"}, {"ancestor": "c" * 40}])
def test_ci_rejects_unverified_input_before_starting(runner, bad):
    main, state, calls = runner
    state.update(bad)
    with pytest.raises(RuntimeError):
        main("origin/main")
    assert not calls


@pytest.mark.parametrize("change", [{"dirty": "?? file"}, {"base": "c" * 40}, {"head": "c" * 40}])
def test_ci_refuses_stale_success(runner, change):
    main, state, _ = runner
    state["after"] = change
    with pytest.raises(RuntimeError):
        main("origin/main")


@pytest.mark.parametrize("failure", ["pip-audit", "shellcheck", "pytest"])
def test_ci_propagates_failures(runner, failure):
    main, state, calls = runner
    state.update(fail=failure, scripts="a b.sh\0")
    with pytest.raises(subprocess.CalledProcessError):
        main("origin/main")
    assert failure in calls[-1][0]
