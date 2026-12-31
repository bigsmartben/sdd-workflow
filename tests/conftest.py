"""Shared test helpers for the SDD Workflow test suite."""

from functools import lru_cache
import os
import re
import shutil
import subprocess
import sys
import pytest
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


@lru_cache(maxsize=1)
def _has_working_bash() -> bool:
    """Check whether a functional native bash is available.

    On Windows, ``subprocess.run(["bash", ...])`` uses CreateProcess,
    which searches System32 *before* PATH — so it may find the WSL
    launcher even when Git-for-Windows bash appears first in PATH via
    ``shutil.which``.  We therefore probe with bare ``"bash"`` (the
    same way test helpers invoke it) to get an accurate result.

    On Windows, only Git-for-Windows bash (MSYS2/MINGW) is accepted.
    The WSL launcher is rejected because it runs in a separate Linux
    filesystem and cannot handle native Windows paths used by the
    test fixtures.

    Set SDD_TEST_BASH=1 to force-enable bash tests regardless.
    """
    if os.environ.get("SDD_TEST_BASH") == "1":
        return True
    if shutil.which("bash") is None:
        return False
    # Probe with bare "bash" — same as the test helpers — so that
    # Windows CreateProcess resolution order is respected.
    try:
        r = subprocess.run(
            ["bash", "-c", "echo ok"],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode != 0 or "ok" not in r.stdout:
            return False
    except (OSError, subprocess.TimeoutExpired):
        return False
    # On Windows, verify we have MSYS/MINGW bash (Git for Windows),
    # not the WSL launcher which can't handle native paths.
    if sys.platform == "win32":
        try:
            u = subprocess.run(
                ["bash", "-c", "uname -s"],
                capture_output=True, text=True, timeout=5,
            )
            kernel = u.stdout.strip().upper()
            if not any(k in kernel for k in ("MSYS", "MINGW", "CYGWIN")):
                return False
        except (OSError, subprocess.TimeoutExpired):
            return False
    return True


requires_bash = pytest.mark.requires_bash


def __getattr__(name: str):
    if name == "HAS_BASH":
        return _has_working_bash()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "requires_bash: skip test when a functional native bash is unavailable",
    )


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("requires_bash") is not None and not _has_working_bash():
        pytest.skip("working bash not available")


_RECORDED_TRACES: dict = {}


@pytest.fixture(autouse=True)
def _sdd_behavior_trace(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch):
    """Compare each bundled ``sdd`` run with the recorded pre-refactor baseline (issue #132)."""
    from sdd_workflow.workflows import _execution, engine
    from tests.workflows._trace import Recorder, load_golden, record_path

    recorder = Recorder()
    original_finish = _execution.Execution.finish

    def finish(self, occurrence, result):
        outcome = original_finish(self, occurrence, result)
        recorder.observe(self.state, occurrence.config, occurrence.node)
        return outcome

    def wrap(name):
        original = getattr(engine.WorkflowEngine, name)

        def call(self, *args, **kwargs):
            try:
                state = original(self, *args, **kwargs)
            except BaseException:
                current = self._execution_state.get()
                if current is not None:
                    recorder.finished(current)
                raise
            recorder.finished(state)
            return state

        monkeypatch.setattr(engine.WorkflowEngine, name, call)

    monkeypatch.setattr(_execution.Execution, "finish", finish)
    wrap("execute")
    wrap("resume")
    yield
    if not recorder.entries:
        return
    if record_path() is not None:
        _RECORDED_TRACES[request.node.nodeid] = recorder.entries
        return
    expected = load_golden().get(request.node.nodeid)
    if expected is not None and request.node.rep_call_passed:
        assert recorder.entries == expected, (
            f"sdd behavior trace changed for {request.node.nodeid}; "
            "compare with tests/workflows/golden/sdd-traces.json"
        )


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call):
    report = yield
    if report.when == "call":
        item.rep_call_passed = report.passed
    elif not hasattr(item, "rep_call_passed"):
        item.rep_call_passed = False
    return report


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    from tests.workflows._trace import record_path

    target = record_path()
    if target is None or not _RECORDED_TRACES:
        return
    import json
    from pathlib import Path

    path = Path(target)
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker:
        path = path.with_name(f"{path.name}.{worker}")
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = {}
    if path.exists():
        merged = json.loads(path.read_text(encoding="utf-8"))
    merged.update(_RECORDED_TRACES)
    path.write_text(
        "{\n" + ",\n".join(
            f"{json.dumps(key)}: {json.dumps(merged[key], ensure_ascii=False, separators=(',', ':'))}"
            for key in sorted(merged)
        ) + "\n}\n",
        encoding="utf-8",
    )


def strip_ansi(text: str) -> str:
    """Remove ANSI escape codes from Rich-formatted CLI output."""
    return _ANSI_ESCAPE_RE.sub("", text)


_STRIPPED_SDD_ENV_VARS = (
    "SDD_INIT_DIR",
    "SDD_FEATURE",
    "SDD_FEATURE_DIRECTORY",
    "SDD_FEATURE_NO_PERSIST",
    "SDD_WORKFLOW_RUN_ID",
)


@pytest.fixture(autouse=True)
def _strip_sdd_env(monkeypatch):
    """Drop inherited SDD_* project/run override vars for every test.

    Preserves test-harness flags such as ``SDD_TEST_WHEEL``,
    ``SDD_TEST_WHEEL_PATH``, and ``SDD_TEST_BASH``."""
    for key in _STRIPPED_SDD_ENV_VARS:
        monkeypatch.delenv(key, raising=False)
