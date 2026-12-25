"""Crash-recovery and live-executor exclusion tests for workflow runs (#57)."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml


def _sdd_cmd(project_dir: Path, *args: str, env_extra: dict[str, str] | None = None):
    executable = shutil.which("sdd", path=str(Path(sys.executable).parent))
    assert executable is not None, "checkout's sdd executable is required"
    env = {**os.environ, **(env_extra or {})}
    return subprocess.run(
        [str(Path(executable).absolute()), "workflow", *args],
        cwd=project_dir,
        input="",
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )


def _wait_for_file(path: Path, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert path.exists(), f"Timed out waiting for {path}"


def _write_project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    (project / ".sdd").mkdir(parents=True)
    return project


def _write_yaml(path: Path, data: dict) -> Path:
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def _log_entries(project: Path, run_id: str) -> list[dict]:
    log_path = project / ".sdd" / "workflows" / "runs" / run_id / "log.jsonl"
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _step_completed_count(project: Path, run_id: str, step_id: str) -> int:
    return sum(
        1
        for entry in _log_entries(project, run_id)
        if entry.get("event") == "step_completed" and entry.get("step_id") == step_id
    )


def _run_crash_subprocess(project: Path, wf_path: Path, run_id: str, mode: str) -> subprocess.CompletedProcess:
    code = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "from sdd_workflow.workflows.engine import RunState, WorkflowDefinition, WorkflowEngine\n"
        "root, wf_file, run_id, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]\n"
        "orig_save = RunState.save\n"
        "def crash_save(self):\n"
        "    orig_save(self)\n"
        "    if mode == 'before_execution' and self.status.value == 'running' and self.execution is None:\n"
        "        os._exit(137)\n"
        "    if mode == 'after_step1' and self.execution is not None:\n"
        "        nodes = self.execution['sequence']['nodes']\n"
        "        if len(nodes) >= 2 and nodes[0]['phase'] == 'done' and nodes[1]['phase'] == 'ready':\n"
        "            os._exit(137)\n"
        "    if mode == 'after_pending_request' and self.execution is not None:\n"
        "        nodes = self.execution['sequence']['nodes']\n"
        "        if len(nodes) >= 2 and nodes[1]['phase'] == 'blocked' and nodes[1].get('outcome') == 'paused' and self.status.value == 'running':\n"
        "            os._exit(137)\n"
        "    if mode == 'after_last_step' and self.execution is not None:\n"
        "        nodes = self.execution['sequence']['nodes']\n"
        "        if all(n['phase'] == 'done' for n in nodes) and self.status.value == 'running':\n"
        "            os._exit(137)\n"
        "    if mode == 'after_gate_abort' and self.execution is not None:\n"
        "        nodes = self.execution['sequence']['nodes']\n"
        "        if any(n.get('outcome') == 'aborted' for n in nodes) and self.status.value == 'running':\n"
        "            os._exit(137)\n"
        "RunState.save = crash_save\n"
        "engine = WorkflowEngine(root, allow_gate_prompt=False)\n"
        "engine.execute(WorkflowDefinition.from_yaml(wf_file), run_id=run_id)\n"
    )
    return subprocess.run(
        [sys.executable, "-c", code, str(project), str(wf_path), run_id, mode],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _kill_process_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            check=True,
            capture_output=True,
            timeout=10,
        )
    else:
        proc.kill()
    proc.wait(timeout=10)


def _interrupt_running_step(proc: subprocess.Popen, ready: Path) -> None:
    if os.name == "nt":
        assert proc.poll() is None, "executor exited before the simulated crash"
        proc.kill()
        proc.wait(timeout=10)
    else:
        _kill_process_tree(proc)


_TEST_WAIT_STEP_CODE = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from sdd_workflow.workflows import _register_step\n"
    "from sdd_workflow.workflows.base import StepBase, StepResult, StepStatus\n"
    "from sdd_workflow.workflows.engine import WorkflowDefinition, WorkflowEngine\n"
    "from sdd_workflow.workflows.step.gate import GateResponse\n"
    "class TestWaitStep(StepBase):\n"
    "    type_key = 'test-wait'\n"
    "    def validate(self, config):\n"
    "        return []\n"
    "    def execute(self, config, context):\n"
    "        mode = config.get('mode', 'log')\n"
    "        log = Path(config['log'])\n"
    "        label = config.get('label', 'ok')\n"
    "        if mode == 'wait':\n"
    "            ready, release = Path(config['ready']), Path(config['release'])\n"
    "            with log.open('a', encoding='utf-8') as f:\n"
    "                f.write('entered\\n')\n"
    "            ready.write_text('ready', encoding='utf-8')\n"
    "            deadline = time.monotonic() + 20\n"
    "            interrupted = ready.with_suffix('.interrupted')\n"
    "            while not release.exists() and time.monotonic() < deadline:\n"
    "                if interrupted.exists():\n"
    "                    ready.with_suffix('.stopped').write_text('stopped', encoding='utf-8')\n"
    "                    return StepResult(status=StepStatus.FAILED, error='interrupted')\n"
    "                time.sleep(0.02)\n"
    "            if not release.exists():\n"
    "                return StepResult(status=StepStatus.FAILED, error='timeout')\n"
    "            with log.open('a', encoding='utf-8') as f:\n"
    "                f.write('finished\\n')\n"
    "            return StepResult(status=StepStatus.COMPLETED, output={'done': True})\n"
    "        if mode == 'fan':\n"
    "            item = str(context.item)\n"
    "            ready, release = Path(config['ready']), Path(config['release'])\n"
    "            with log.open('a', encoding='utf-8') as f:\n"
    "                f.write(f'{item}:start\\n')\n"
    "            if item == '1' and not release.exists():\n"
    "                ready.write_text('ready', encoding='utf-8')\n"
    "                deadline = time.monotonic() + 20\n"
    "                interrupted = ready.with_suffix('.interrupted')\n"
    "                while not release.exists() and time.monotonic() < deadline:\n"
    "                    if interrupted.exists():\n"
    "                        ready.with_suffix('.stopped').write_text('stopped', encoding='utf-8')\n"
    "                        return StepResult(status=StepStatus.FAILED, error='interrupted')\n"
    "                    time.sleep(0.02)\n"
    "                return StepResult(status=StepStatus.FAILED, error='timeout')\n"
    "            with log.open('a', encoding='utf-8') as f:\n"
    "                f.write(f'{item}:done\\n')\n"
    "            return StepResult(status=StepStatus.COMPLETED, output={'item': item})\n"
    "        with log.open('a', encoding='utf-8') as f:\n"
    "            f.write(f'{label}\\n')\n"
    "        return StepResult(status=StepStatus.COMPLETED, output={'label': label})\n"
    "_register_step(TestWaitStep())\n"
)


def _spawn_test_wait(project: Path, wf: Path, run_id: str) -> subprocess.Popen:
    code = (
        _TEST_WAIT_STEP_CODE
        + "WorkflowEngine(Path(sys.argv[1]), allow_gate_prompt=False).execute("
        "WorkflowDefinition.from_yaml(Path(sys.argv[2])), run_id=sys.argv[3])\n"
    )
    return subprocess.Popen(
        [sys.executable, "-c", code, str(project), str(wf), run_id],
        cwd=project,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=(os.name == "posix"),
    )


def _resume_test_wait(project: Path, run_id: str, gate_id: str, choice: str) -> subprocess.CompletedProcess:
    code = (
        _TEST_WAIT_STEP_CODE
        + "state = WorkflowEngine(Path(sys.argv[1]), allow_gate_prompt=False).resume("
        "sys.argv[2], gate_response=GateResponse(gate_id=sys.argv[3], choice=sys.argv[4]))\n"
        "import json; print(json.dumps({'status': state.status.value}))\n"
    )
    return subprocess.run(
        [sys.executable, "-c", code, str(project), run_id, gate_id, choice],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_live_executor_blocks_concurrent_takeover(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    ready = project / "live.ready"
    release = project / "live.release"
    wf = _write_yaml(
        project / "live.yml",
        {
            "schema_version": "1.0",
            "workflow": {"id": "live-wf", "name": "Live", "version": "1.0.0"},
            "steps": [
                {"id": "hold", "type": "if", "condition": "{{ true }}", "then": []},
            ],
        },
    )
    run_id = "live-run"
    code = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from sdd_workflow.workflows.base import StepResult, StepStatus\n"
        "from sdd_workflow.workflows.step.if_then import IfThenStep\n"
        "from sdd_workflow.workflows.engine import WorkflowDefinition, WorkflowEngine\n"
        "ready, release = Path(sys.argv[4]), Path(sys.argv[5])\n"
        "def hold(self, config, context):\n"
        "    ready.write_text('ready', encoding='utf-8')\n"
        "    deadline = time.monotonic() + 20\n"
        "    while not release.exists() and time.monotonic() < deadline:\n"
        "        time.sleep(0.02)\n"
        "    return StepResult(status=StepStatus.COMPLETED, output={'held': True})\n"
        "IfThenStep.execute = hold\n"
        "WorkflowEngine(Path(sys.argv[1]), allow_gate_prompt=False).execute("
        "WorkflowDefinition.from_yaml(Path(sys.argv[2])), run_id=sys.argv[3])\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code, str(project), str(wf), run_id, str(ready), str(release)],
        cwd=project,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=(os.name == "posix"),
    )
    try:
        _wait_for_file(ready)
        state_path = project / ".sdd" / "workflows" / "runs" / run_id / "state.json"
        before_bytes = state_path.read_bytes()

        nxt = _sdd_cmd(project, "next", run_id, "--json")
        assert nxt.returncode == 0, nxt.stderr
        nxt_payload = json.loads(nxt.stdout)
        assert nxt_payload["status"] == "running"
        assert nxt_payload["type"] == "none"
        assert not nxt_payload.get("orphaned")

        res = _sdd_cmd(project, "resume", run_id, "--json")
        assert res.returncode == 1
        assert res.stdout == ""
        assert "another executor" in res.stderr.lower()
        assert state_path.read_bytes() == before_bytes

        dup = _sdd_cmd(
            project,
            "run",
            str(wf),
            "--json",
            env_extra={"SDD_WORKFLOW_RUN_ID": run_id},
        )
        assert dup.returncode == 1
        assert dup.stdout == ""
        assert state_path.read_bytes() == before_bytes

        release.write_text("go", encoding="utf-8")
        out, err = proc.communicate(timeout=20)
        assert proc.returncode == 0, (out, err)
        final_state = json.loads(state_path.read_text(encoding="utf-8"))
        assert final_state["status"] == "completed"
    finally:
        _kill_process_tree(proc)


def test_crash_before_execution_checkpoint_recovers_once(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    wf = _write_yaml(
        project / "pre-exec.yml",
        {
            "schema_version": "1.0",
            "workflow": {"id": "pre-exec", "name": "Pre Exec", "version": "1.0.0"},
            "steps": [
                {"id": "step1", "type": "if", "condition": "{{ true }}", "then": []},
                {"id": "step2", "type": "command", "command": "sdd.tasks", "input": {"args": "plan"}},
                {"id": "step3", "type": "if", "condition": "{{ true }}", "then": []},
            ],
        },
    )
    run_id = "crash-pre-exec"
    crashed = _run_crash_subprocess(project, wf, run_id, "before_execution")
    assert crashed.returncode == 137

    state_data = json.loads((project / ".sdd/workflows/runs" / run_id / "state.json").read_text(encoding="utf-8"))
    assert state_data["status"] == "running"
    assert "execution" not in state_data

    nxt = _sdd_cmd(project, "next", run_id, "--json")
    assert nxt.returncode == 0, nxt.stderr
    nxt_payload = json.loads(nxt.stdout)
    assert nxt_payload["orphaned"] is True
    assert nxt_payload["type"] == "resume"

    res = _sdd_cmd(project, "resume", run_id, "--json")
    assert res.returncode == 0, (res.stdout, res.stderr)
    paused = json.loads(res.stdout)
    assert paused["run_id"] == run_id
    assert paused["status"] == "paused"
    req_id = paused["request"]["request_id"]
    assert _step_completed_count(project, run_id, "step1") == 1

    nxt2 = json.loads(_sdd_cmd(project, "next", run_id, "--json").stdout)
    assert nxt2["request"]["request_id"] == req_id
    res2 = json.loads(_sdd_cmd(project, "resume", run_id, "--json").stdout)
    assert res2["request"]["request_id"] == req_id

    done = _sdd_cmd(
        project, "complete", run_id, "--request", req_id,
        "--role", paused["request"]["role"], "--mode", paused["request"]["mode"],
        "--status", "completed", "--json",
    )
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert json.loads(done.stdout)["status"] == "completed"
    assert _step_completed_count(project, run_id, "step1") == 1
    assert _step_completed_count(project, run_id, "step3") == 1


def test_crash_after_completed_step_does_not_redo_step(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    wf = _write_yaml(
        project / "post-step.yml",
        {
            "schema_version": "1.0",
            "workflow": {"id": "post-step", "name": "Post Step", "version": "1.0.0"},
            "steps": [
                {"id": "step1", "type": "if", "condition": "{{ true }}", "then": []},
                {"id": "step2", "type": "command", "command": "sdd.tasks", "input": {"args": "plan"}},
                {"id": "step3", "type": "if", "condition": "{{ true }}", "then": []},
            ],
        },
    )
    run_id = "crash-post-step"
    crashed = _run_crash_subprocess(project, wf, run_id, "after_step1")
    assert crashed.returncode == 137
    state_after_crash = json.loads((project / ".sdd/workflows/runs" / run_id / "state.json").read_text(encoding="utf-8"))
    assert state_after_crash["execution"]["sequence"]["nodes"][0]["phase"] == "done"

    nxt = json.loads(_sdd_cmd(project, "next", run_id, "--json").stdout)
    assert nxt["orphaned"] is True
    assert nxt["type"] == "resume"

    res = _sdd_cmd(project, "resume", run_id, "--json")
    assert res.returncode == 0, (res.stdout, res.stderr)
    paused = json.loads(res.stdout)
    assert paused["status"] == "paused"
    req_id = paused["request"]["request_id"]
    assert _step_completed_count(project, run_id, "step1") == 0

    done = _sdd_cmd(
        project, "complete", run_id, "--request", req_id,
        "--role", paused["request"]["role"], "--mode", paused["request"]["mode"],
        "--status", "completed", "--json",
    )
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert json.loads(done.stdout)["status"] == "completed"
    assert _step_completed_count(project, run_id, "step1") == 0
    assert _step_completed_count(project, run_id, "step3") == 1


@pytest.mark.parametrize(
    ("recovery_mode", "args"),
    [("resume_then_complete", None), ("resume_then_complete", "plan"),
     ("resume_then_complete", "revise"), ("direct_complete", None)],
)
def test_crash_after_pending_request_saved_reconciles_inputs(
    tmp_path: Path, recovery_mode: str, args: str | None,
) -> None:
    project = _write_project(tmp_path)
    wf = _write_yaml(
        project / "pending-req.yml",
        {
            "schema_version": "1.0",
            "workflow": {"id": "pending-req", "name": "Pending Req", "version": "1.0.0"},
            "inputs": {"topic": {"type": "string", "default": "plan"}},
            "steps": [
                {"id": "step1", "type": "if", "condition": "{{ true }}", "then": []},
                {"id": "step2", "type": "command", "command": "sdd.tasks", "input": {"args": "{{ inputs.topic }}"}},
                {"id": "step3", "type": "if", "condition": "{{ true }}", "then": []},
            ],
        },
    )
    run_id = f"crash-req-{recovery_mode}"
    crashed = _run_crash_subprocess(project, wf, run_id, "after_pending_request")
    assert crashed.returncode == 137

    state_data = json.loads((project / ".sdd/workflows/runs" / run_id / "state.json").read_text(encoding="utf-8"))
    assert state_data["status"] == "running"
    saved_req_id = state_data["execution"]["sequence"]["nodes"][1]["result"]["output"]["request"]["request_id"]

    nxt = json.loads(_sdd_cmd(project, "next", run_id, "--json").stdout)
    assert nxt["orphaned"] is True
    assert nxt["type"] == "request"
    assert nxt["request"]["request_id"] == saved_req_id

    request_id = saved_req_id
    if recovery_mode == "resume_then_complete":
        options = ["--input", f"topic={args}"] if args is not None else []
        res = _sdd_cmd(project, "resume", run_id, *options, "--json")
        assert res.returncode == 0, (res.stdout, res.stderr)
        paused = json.loads(res.stdout)
        assert paused["status"] == "paused"
        request_id = paused["request"]["request_id"]
        assert paused["request"]["args"] == (args or "plan")
        if args == "revise":
            assert request_id != saved_req_id
            stale = _sdd_cmd(project, "complete", run_id, "--request", saved_req_id,
                             "--status", "completed", "--json")
            assert stale.returncode != 0
        else:
            assert request_id == saved_req_id

    done = _sdd_cmd(
        project, "complete", run_id, "--request", request_id,
        "--role", nxt["request"]["role"], "--mode", nxt["request"]["mode"],
        "--status", "completed", "--json",
    )
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert json.loads(done.stdout)["status"] == "completed"
    assert _step_completed_count(project, run_id, "step1") == 1
    assert _step_completed_count(project, run_id, "step3") == 1


@pytest.mark.parametrize("decision", ["abort", "retry"])
def test_crash_during_side_effect_step_requires_recovery_decision(tmp_path: Path, decision: str) -> None:
    project = _write_project(tmp_path)
    step1_log = project / "step1.log"
    step2_log = project / "step2.log"
    step3_log = project / "step3.log"
    ready = project / "step2.ready"
    release = project / "step2.release"
    wf = _write_yaml(
        project / "mid-probe.yml",
        {
            "schema_version": "1.0",
            "workflow": {"id": "mid-probe", "name": "Mid Probe", "version": "1.0.0"},
            "steps": [
                {"id": "step1", "type": "test-wait", "mode": "log", "log": str(step1_log), "label": "s1"},
                {
                    "id": "step2",
                    "type": "test-wait",
                    "mode": "wait",
                    "log": str(step2_log),
                    "ready": str(ready),
                    "release": str(release),
                },
                {"id": "step3", "type": "test-wait", "mode": "log", "log": str(step3_log), "label": "s3"},
            ],
        },
    )
    run_id = f"crash-probe-{decision}"
    proc = _spawn_test_wait(project, wf, run_id)
    try:
        _wait_for_file(ready)
        _interrupt_running_step(proc, ready)
    finally:
        _kill_process_tree(proc)

    assert step1_log.read_text(encoding="utf-8").splitlines() == ["s1"]
    assert step2_log.read_text(encoding="utf-8").splitlines() == ["entered"]
    assert not step3_log.exists()

    nxt = json.loads(_sdd_cmd(project, "next", run_id, "--json").stdout)
    assert nxt["orphaned"] is True
    assert nxt["recovery"]["status"] == "verification_required"
    assert any(item["step_id"] == "step2" for item in nxt["recovery"]["ambiguous_steps"])

    res = _sdd_cmd(project, "resume", run_id, "--json")
    assert res.returncode == 0, (res.stdout, res.stderr)
    paused = json.loads(res.stdout)
    assert paused["status"] == "paused"
    gate = paused["gate"]
    assert gate["recovery"] is True
    assert gate["options"] == ["retry", "abort"]
    assert gate["step_id"] == "step2"
    assert gate["gate_id"].startswith("recovery-")
    assert step1_log.read_text(encoding="utf-8").splitlines() == ["s1"]
    assert step2_log.read_text(encoding="utf-8").splitlines() == ["entered"]
    assert not step3_log.exists()

    nxt_gate = json.loads(_sdd_cmd(project, "next", run_id, "--json").stdout)
    assert nxt_gate["type"] == "gate"
    assert nxt_gate["gate"]["gate_id"] == gate["gate_id"]
    assert nxt_gate["gate"]["options"] == ["retry", "abort"]

    res_again = _sdd_cmd(project, "resume", run_id, "--json")
    assert res_again.returncode == 0
    assert json.loads(res_again.stdout)["gate"]["gate_id"] == gate["gate_id"]
    assert step2_log.read_text(encoding="utf-8").splitlines() == ["entered"]

    state_path = project / ".sdd/workflows/runs" / run_id / "state.json"
    before_bad = state_path.read_bytes()
    for bad_resp in ("wrong=retry", f"{gate['gate_id']}=approve"):
        bad = _sdd_cmd(project, "resume", run_id, "--gate-response", bad_resp, "--json")
        assert bad.returncode == 1
        assert state_path.read_bytes() == before_bad

    if decision == "abort":
        aborted = _sdd_cmd(project, "resume", run_id, "--gate-response", f"{gate['gate_id']}=abort", "--json")
        assert aborted.returncode == 1
        payload = json.loads(aborted.stdout)
        assert payload["status"] == "aborted"
        assert step1_log.read_text(encoding="utf-8").splitlines() == ["s1"]
        assert step2_log.read_text(encoding="utf-8").splitlines() == ["entered"]
        assert not step3_log.exists()
    else:
        release.write_text("go", encoding="utf-8")
        retried = _resume_test_wait(project, run_id, gate["gate_id"], "retry")
        assert retried.returncode == 0, (retried.stdout, retried.stderr)
        assert json.loads(retried.stdout.strip())["status"] == "completed"
        assert step1_log.read_text(encoding="utf-8").splitlines() == ["s1"]
        assert step2_log.read_text(encoding="utf-8").splitlines() == ["entered", "entered", "finished"]
        assert step3_log.read_text(encoding="utf-8").splitlines() == ["s3"]


def test_crash_after_last_step_finalizes_completed_and_aborted(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    wf_done = _write_yaml(
        project / "done.yml",
        {
            "schema_version": "1.0",
            "workflow": {"id": "done-wf", "name": "Done", "version": "1.0.0"},
            "steps": [{"id": "only", "type": "if", "condition": "{{ true }}", "then": []}],
        },
    )
    crashed_done = _run_crash_subprocess(project, wf_done, "crash-done", "after_last_step")
    assert crashed_done.returncode == 137
    res_done = _sdd_cmd(project, "resume", "crash-done", "--json")
    assert res_done.returncode == 0, (res_done.stdout, res_done.stderr)
    assert json.loads(res_done.stdout)["status"] == "completed"
    assert _step_completed_count(project, "crash-done", "only") == 0

    wf_abort = _write_yaml(
        project / "abort.yml",
        {
            "schema_version": "1.0",
            "workflow": {"id": "abort-wf", "name": "Abort", "version": "1.0.0"},
            "inputs": {"verdict": {"type": "string", "default": "reject"}},
            "steps": [
                {
                    "id": "review",
                    "type": "gate",
                    "message": "Review",
                    "options": ["approve", "reject"],
                    "verdict_input": "verdict",
                    "on_reject": "abort",
                }
            ],
        },
    )
    crashed_abort = _run_crash_subprocess(project, wf_abort, "crash-abort", "after_gate_abort")
    assert crashed_abort.returncode == 137
    res_abort = _sdd_cmd(project, "resume", "crash-abort", "--json")
    assert res_abort.returncode == 1
    assert json.loads(res_abort.stdout)["status"] == "aborted"


def test_orphaned_fan_out_verification_and_replay_done_item(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    items_log = project / "items.log"
    ready1 = project / "item1.ready"
    release1 = project / "item1.release"
    wf = _write_yaml(
        project / "fan.yml",
        {
            "schema_version": "1.0",
            "workflow": {"id": "fan-wf", "name": "Fan", "version": "1.0.0"},
            "steps": [
                {
                    "id": "fan",
                    "type": "fan-out",
                    "items": ["0", "1"],
                    "max_concurrency": 1,
                    "step": {
                        "id": "item",
                        "type": "test-wait",
                        "mode": "fan",
                        "log": str(items_log),
                        "ready": str(ready1),
                        "release": str(release1),
                    },
                }
            ],
        },
    )
    run_id = "crash-fan"
    proc = _spawn_test_wait(project, wf, run_id)
    try:
        _wait_for_file(ready1)
        _interrupt_running_step(proc, ready1)
    finally:
        _kill_process_tree(proc)

    res = _sdd_cmd(project, "resume", run_id, "--json")
    assert res.returncode == 0, (res.stdout, res.stderr)
    paused = json.loads(res.stdout)
    assert paused["status"] == "paused"
    gate = paused["gate"]
    assert gate["recovery"] is True
    assert any("fan:item:1" == item["step_id"] for item in gate["ambiguous_steps"])

    release1.write_text("go", encoding="utf-8")
    retried = _resume_test_wait(project, run_id, gate["gate_id"], "retry")
    assert retried.returncode == 0, (retried.stdout, retried.stderr)
    assert json.loads(retried.stdout.strip())["status"] == "completed"
    lines = items_log.read_text(encoding="utf-8").splitlines()
    assert lines.count("0:start") == 1
    assert lines.count("0:done") == 1
    assert lines.count("1:start") == 2
    assert lines.count("1:done") == 1
