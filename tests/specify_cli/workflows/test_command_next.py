"""Tests for ``specify workflow next``."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

REPO = Path(__file__).resolve().parents[3]
SPECIFY = REPO / "workflows" / "specify" / "workflow.yml"


def _invoke(project_dir: Path, args: list[str]):
    from specify_cli import app

    with patch.object(Path, "cwd", return_value=project_dir):
        return CliRunner().invoke(app, args, catch_exceptions=False)


def _next(project_dir: Path, run_id: str) -> dict:
    result = _invoke(project_dir, ["workflow", "next", run_id, "--json"])
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def _complete(project_dir: Path, run_id: str, request: dict) -> dict:
    step_id = request["step_id"]
    outcome = {
        "discover-and-scope": "SCOPED",
        "specify": "DRAFT_READY",
        "finalize-review": "CONTRACT_APPROVED",
    }.get(step_id.rsplit(":", 1)[-1].split(":", 1)[-1], "READY_FOR_REVIEW")
    if step_id.endswith("check-consistency") or ":check-consistency:" in step_id:
        outcome = "READY_FOR_REVIEW"
    elif step_id.endswith("finalize-review") or ":finalize-review:" in step_id:
        outcome = "CONTRACT_APPROVED"
    (project_dir / "evd.txt").write_text("fixture evidence", encoding="utf-8")
    result = _invoke(
        project_dir,
        [
            "workflow", "complete", run_id, "--request", request["request_id"],
            "--status", "completed", "--evidence", "evd.txt", "--result", json.dumps({"outcome": outcome}), "--json",
        ],
    )
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def test_interrupted_harness_continues_from_next(project_dir):
    """After every pause a fresh Harness session recovers the action from ``next``."""
    run = json.loads(
        _invoke(
            project_dir,
            ["workflow", "run", str(SPECIFY), "--input", "spec=x", "--json"],
        ).stdout
    )
    run_id = run["run_id"]
    seen = []
    while True:
        action = _next(project_dir, run_id)
        seen.append(action["type"])
        if action["type"] == "request":
            assert action["request"] == run.get("request") or run.get("request") is None
            run = _complete(project_dir, run_id, action["request"])
        elif action["type"] == "gate":
            assert action["gate"]["options"] == ["approve", "request-changes", "defer", "abandon", "reject"]
            gate_id = action["gate"]["gate_id"]
            run = json.loads(
                _invoke(
                    project_dir,
                    [
                        "workflow", "resume", run_id,
                        "--gate-response", f"{gate_id}=approve", "--json",
                    ],
                ).stdout
            )
        else:
            break
    assert seen == ["request", "request", "request", "gate", "request", "done"]


def test_failed_run_reports_resume(project_dir):
    run = json.loads(
        _invoke(
            project_dir,
            ["workflow", "run", str(SPECIFY), "--input", "spec=x", "--json"],
        ).stdout
    )
    _invoke(
        project_dir,
        [
            "workflow", "complete", run["run_id"], "--request",
            run["request"]["request_id"], "--status", "failed", "--error", "nope",
        ],
    )
    action = _next(project_dir, run["run_id"])
    assert action["type"] == "resume"
    assert "nope" in action["error"]


def test_human_output_shows_request(project_dir):
    run = json.loads(
        _invoke(
            project_dir,
            ["workflow", "run", str(SPECIFY), "--input", "spec=x", "--json"],
        ).stdout
    )
    result = _invoke(project_dir, ["workflow", "next", run["run_id"]])
    assert result.exit_code == 0
    assert run["request"]["request_id"] in result.output.replace("\n", "")


def test_unknown_run_fails(project_dir):
    result = _invoke(project_dir, ["workflow", "next", "missing-run"])
    assert result.exit_code == 1
