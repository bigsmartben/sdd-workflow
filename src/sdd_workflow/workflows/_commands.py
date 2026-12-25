"""Shared infrastructure and registration for ``sdd workflow`` commands."""
from __future__ import annotations

import contextlib
import json
import math
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer
from rich.markup import escape as _escape_markup

from .._console import console, err_console
from .._project import _resolve_init_dir_override as _resolve_init_dir_override

if TYPE_CHECKING:
    from .engine import RunState

workflow_app = typer.Typer(
    name="workflow",
    help="Run, resume, and inspect local workflows",
    add_completion=False,
)


def _error_console(json_output: bool):
    """Console for error text: stderr under ``--json`` so the JSON stdout"""
    return err_console if json_output else console


def _fail_workflow_execution(
    exc: Exception, *, json_output: bool, state: Any, resume: bool = False,
):
    """Report execution failures with the actual, context-local run state."""
    if json_output:
        payload = _workflow_run_payload(state) if state is not None else {
            "run_id": None, "workflow_id": None,
            "current_step_id": None, "current_step_index": None,
        }
        payload.update(status="failed", error=str(exc))
        _emit_workflow_json(payload)
    else:
        label = "Resume failed" if resume else "Workflow failed"
        console.print(f"[red]{label}:[/red] {_escape_markup(str(exc))}")
    raise typer.Exit(1) from exc


def _fail_recorded_run(
    exc: Exception, *, json_output: bool, state: Any, resume: bool = False,
) -> None:
    """Report *exc* as the run's outcome when the engine recorded it as one."""
    if state is not None and getattr(state, "_recorded_exception", None) is exc:
        _fail_workflow_execution(
            exc, json_output=json_output, state=state, resume=resume
        )


def _parse_input_values(
    input_values: list[str] | None, *, json_output: bool = False
) -> dict[str, Any]:
    """Parse repeated ``key=value`` CLI inputs into a dict."""
    inputs: dict[str, Any] = {}
    for kv in input_values or []:
        if "=" not in kv:
            _error_console(json_output).print(
                f"[red]Error:[/red] Invalid input format: {kv!r} (expected key=value)"
            )
            raise typer.Exit(1)
        key, _, value = kv.partition("=")
        inputs[key.strip()] = value.strip()
    return inputs


def _reject_unsafe_workflow_storage(project_root: Path) -> None:
    """Refuse symlinked workflow storage directories before workflow commands run."""
    from ._storage import WorkflowStorageError, validate_workflow_storage

    try:
        validate_workflow_storage(project_root)
    except (OSError, WorkflowStorageError) as exc:
        err_console.print(f"[red]Error:[/red] {_escape_markup(str(exc))}")
        raise typer.Exit(1) from exc


def _require_sdd_project() -> Path:
    from .._project import ProjectResolutionError, render_project_error, resolve_sdd_project_root

    try:
        project_root = resolve_sdd_project_root()
    except ProjectResolutionError as exc:
        render_project_error(exc)
    _reject_unsafe_workflow_storage(project_root)
    return project_root


def _failed_step_error(state: Any) -> str | None:
    """Terminal error for a failed/aborted run, if any."""
    if getattr(state.status, "value", state.status) not in ("failed", "aborted"):
        return None
    return getattr(state, "error", None)


def _workflow_run_payload(state: Any) -> dict[str, Any]:
    """Machine-readable summary of a run/resume outcome."""
    payload = {
        "run_id": state.run_id,
        "workflow_id": state.workflow_id,
        "status": state.status.value,
        "current_step_id": state.current_step_id,
        "current_step_index": state.current_step_index,
    }
    gate = _gate_outcome(state)
    if gate is not None:
        payload["gate"] = gate
    from .handoff import pending_request

    request = pending_request(state)
    if request is not None:
        payload["request"] = request
    error = _failed_step_error(state)
    if error is not None:
        payload["error"] = error
    if getattr(state, "execution", None):
        from ._execution import scope_summaries

        scopes = scope_summaries(state.execution, state.status.value)
        if scopes:
            payload["workflow_scopes"] = scopes
    recovery = getattr(state, "recovery", None)
    if recovery is not None:
        payload["recovery"] = recovery
    budget = getattr(state, "budget", None)
    if isinstance(budget, dict):
        payload["budget"] = dict(budget)
    return payload


def _is_gate_step(step: dict[str, Any]) -> bool:
    """Whether a recorded step result is a gate."""
    step_type = step.get("type")
    if step_type == "gate":
        return True
    if step_type:
        return False
    output = step.get("output")
    return isinstance(output, dict) and "on_reject" in output


def _extract_gate_from_execution(state: Any) -> dict[str, Any] | None:
    """Build gate metadata from the active step without checking top-level status."""
    step = (getattr(state, "step_results", None) or {}).get(state.current_step_id)
    step_id = state.current_step_id
    scope_path = None
    if getattr(state, "execution", None):
        from ._execution import active_step

        active = active_step(state.execution)
        if active is None:
            return None
        path, node, step_id = active
        scope_path = path[:-1]
        step = node.get("result")
    if not isinstance(step, dict) or not _is_gate_step(step):
        return None
    output = step.get("output") or {}
    message = output.get("message")
    choice = output.get("choice")
    detail = {
        "step_id": step_id,
        "message": None if message is None else str(message),
        "options": _normalize_gate_options(output.get("options")),
        "choice": None if choice is None else str(choice),
    }
    if "gate_id" in output:
        detail["gate_id"] = output["gate_id"]
    if output.get("allow_text") is True:
        detail["allow_text"] = True
    if output.get("strict_choice") is True:
        detail["strict_choice"] = True
    if "prompt_digest" in output:
        detail["prompt_digest"] = output["prompt_digest"]
    if "binding" in output:
        detail["binding"] = output["binding"]
    if "binding_digest" in output:
        detail["binding_digest"] = output["binding_digest"]
    if scope_path:
        detail["scope_path"] = scope_path
    return detail


def _gate_outcome(state: Any) -> dict[str, Any] | None:
    """Gate detail for the structured outcome, when the run rests at a gate."""
    if getattr(state.status, "value", state.status) not in ("paused", "aborted"):
        return None
    recovery = getattr(state, "recovery", None)
    if isinstance(recovery, dict) and recovery.get("status") in (
        "verification_required",
        "aborted",
    ):
        return {
            "step_id": recovery["step_id"],
            "message": recovery["message"],
            "options": list(recovery["options"]),
            "choice": recovery.get("choice"),
            "gate_id": recovery["gate_id"],
            "recovery": True,
            "ambiguous_steps": list(recovery["ambiguous_steps"]),
        }
    return _extract_gate_from_execution(state)


def _normalize_gate_options(options: Any) -> list[str] | None:
    """Normalise a gate's ``options`` to a stable ``list[str]`` (or ``None``)."""
    if options is None:
        return None
    if isinstance(options, (list, tuple)):
        return [str(o) for o in options]
    return [str(options)]


def _run_outcome_exit_code(status_value: str) -> int:
    """Exit code for a finished run/resume: non-zero on terminal failure."""
    return 1 if status_value in ("failed", "aborted") else 0


_MAX_JSON_NODES = 100000

_MAX_JSON_BYTES = 5 * 1024 * 1024

_MAX_RESPONSE_BYTES = 32 * 1024 * 1024

_MAX_JSON_KEY_CHARS = 256


class _ResponseBudget:
    """Bytes a whole response may use across several converted payloads."""

    def __init__(self, max_bytes: int | None = None) -> None:
        self.max_bytes = _MAX_RESPONSE_BYTES if max_bytes is None else max_bytes
        self.used = 0


def _check_json_byte_budget(
    plain: Any, response: _ResponseBudget | None = None
) -> None:
    """Raise ``ValueError`` once *plain* encodes to more than the byte cap."""
    total = 0
    for chunk in json.JSONEncoder(indent=2).iterencode(plain):
        total += len(chunk)
        if total > _MAX_JSON_BYTES:
            raise ValueError(
                "Workflow JSON output is too large to represent: it "
                f"exceeds {_MAX_JSON_BYTES} bytes"
            )
    if response is not None:
        response.used += total
        if response.used > response.max_bytes:
            raise ValueError(
                "Workflow JSON output is too large to represent: the "
                f"response exceeds {response.max_bytes} bytes"
            )


def _plain_workflow_json(
    payload: Any,
    *,
    max_nodes: int | None = None,
    response: _ResponseBudget | None = None,
) -> Any:
    """Convert *payload* to plain JSON-representable values."""
    remaining_nodes = max_nodes
    set_key_bytes = 0

    def json_key(key: Any) -> str:
        """Canonicalize a mapping key to the property name json.dumps emits."""
        if isinstance(key, str):
            return key
        if isinstance(key, (bytes, bytearray)):
            return f"<binary: {len(key)} bytes>"
        if isinstance(key, (int, float, bool)) or key is None:
            text = json.dumps(key)
        else:
            text = str(key)
        if max_nodes is not None and len(text) > _MAX_JSON_KEY_CHARS:
            raise ValueError(
                "Workflow JSON output is too large to represent: a mapping "
                f"key exceeds {_MAX_JSON_KEY_CHARS} characters"
            )
        return text

    def plain_json(value: Any, active_containers: set[int]) -> Any:
        nonlocal remaining_nodes, set_key_bytes
        if remaining_nodes is not None:
            remaining_nodes -= 1
            if remaining_nodes < 0:
                raise ValueError(
                    "Workflow JSON output is too large to represent: it "
                    f"exceeds {max_nodes} nodes"
                )
        if isinstance(value, dict):
            container_id = id(value)
            if container_id in active_containers:
                raise ValueError(
                    "Workflow JSON output cannot represent recursive YAML aliases"
                )
            active_containers.add(container_id)
            try:
                result: dict[str, Any] = {}
                for key, item in value.items():
                    canonical = json_key(key)
                    if canonical in result:
                        raise ValueError(
                            "Workflow JSON output cannot represent duplicate "
                            f"mapping key {canonical!r}"
                        )
                    result[canonical] = plain_json(item, active_containers)
                return result
            finally:
                active_containers.remove(container_id)
        if isinstance(value, float) and not math.isfinite(value):
            return str(value)
        if isinstance(value, (list, tuple)):
            container_id = id(value)
            if container_id in active_containers:
                raise ValueError(
                    "Workflow JSON output cannot represent recursive YAML aliases"
                )
            active_containers.add(container_id)
            try:
                return [plain_json(item, active_containers) for item in value]
            finally:
                active_containers.remove(container_id)
        if isinstance(value, (bytes, bytearray)):
            return f"<binary: {len(value)} bytes>"
        if isinstance(value, (set, frozenset)):
            items = [plain_json(item, active_containers) for item in value]
            keyed = []
            for item in items:
                encoded = json.dumps(item)
                if max_nodes is not None:
                    set_key_bytes += len(encoded)
                    if set_key_bytes > _MAX_JSON_BYTES:
                        raise ValueError(
                            "Workflow JSON output is too large to represent: "
                            f"it exceeds {_MAX_JSON_BYTES} bytes"
                        )
                keyed.append((encoded, item))
            keyed.sort(key=lambda pair: pair[0])
            return [item for _, item in keyed]
        if isinstance(value, (str, int, float)) or value is None:
            return value
        return str(value)

    try:
        plain = plain_json(payload, set())
        if max_nodes is not None:
            _check_json_byte_budget(plain, response)
        return plain
    except RecursionError:
        raise ValueError(
            "Workflow JSON output is nested too deeply to represent"
        ) from None


def _emit_workflow_json(
    payload: dict[str, Any], *, max_nodes: int | None = None
) -> None:
    """Write a workflow payload as machine-readable JSON to stdout."""
    plain = _plain_workflow_json(payload, max_nodes=max_nodes)
    try:
        text = json.dumps(plain, indent=2)
    except RecursionError:
        raise ValueError(
            "Workflow JSON output is nested too deeply to represent"
        ) from None
    print(text)


def _load_run_state(run_id: str, project_root: Path) -> RunState:
    """Load a run's state; raise ValueError with a user-facing message on failure."""
    from .engine import RunState

    try:
        return RunState.load(run_id, project_root)
    except FileNotFoundError:
        raise ValueError(f"Run not found: {run_id}") from None
    except OSError as exc:
        raise ValueError(str(exc)) from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid run state for {run_id}: {exc}") from None
    except RecursionError:
        raise ValueError(
            f"Invalid run state for {run_id}: nested too deeply"
        ) from None


@contextlib.contextmanager
def _stdout_to_stderr_when(active: bool):
    """Redirect everything written to stdout onto stderr while *active*."""
    if not active:
        yield
        return
    sys.stdout.flush()
    saved_stdout_fd = os.dup(1)
    try:
        os.dup2(2, 1)  # fd 1 (stdout) now points at fd 2 (stderr)
        with contextlib.redirect_stdout(sys.stderr):
            yield
    finally:
        sys.stdout.flush()
        os.dup2(saved_stdout_fd, 1)  # restore the real stdout
        os.close(saved_stdout_fd)


def register(app: typer.Typer) -> None:
    """Attach the workflow command group to the root Typer app."""
    from . import (  # noqa: F401 -- register handlers
        command_complete,
        command_definition,
        command_info,
        command_list,
        command_next,
        command_resume,
        command_run,
        command_status,
    )

    app.add_typer(workflow_app, name="workflow")
