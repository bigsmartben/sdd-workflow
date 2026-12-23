"""Shared resume flow for ``workflow resume`` and ``workflow complete``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from . import _commands as cli

if TYPE_CHECKING:
    from .step.gate import GateResponse


def resume_run(
    run_id: str,
    input_values: list[str] | None,
    *,
    json_output: bool,
    outcome: dict[str, Any] | None = None,
    gate_response: GateResponse | None = None,
) -> None:
    """Resume *run_id*, optionally settling its pending request, and report."""
    from .engine import RunState, WorkflowEngine

    project_root = cli._require_specify_project()
    engine = WorkflowEngine(project_root, allow_gate_prompt=not json_output)
    if not json_output:
        # Escape the literal bracket (\[) so Rich renders `[<step id>]` instead
        # of parsing it as a style tag named after the step id -- which it
        # silently swallows (losing the only identifying content on the line),
        # applies as formatting when the id happens to be a real style such as
        # `bold`, or raises MarkupError when the id forms a closing tag (`/`),
        # failing the whole run. Escape the interpolated values too, since both
        # come from workflow YAML. Mirrors the `\[<type>]` step-graph precedent
        # in workflow_info below.
        engine.on_step_start = lambda sid, label: cli.console.print(
            f"  \u25b8 \\[{cli._escape_markup(str(sid))}] "
            f"{cli._escape_markup(str(label))} \u2026"
        )

    inputs = cli._parse_input_values(input_values, json_output=json_output)
    err = cli._error_console(json_output)

    try:
        pre_state = RunState.load(run_id, project_root)
    except FileNotFoundError:
        err.print(f"[red]Error:[/red] Run not found: {cli._escape_markup(run_id)}")
        raise cli.typer.Exit(1)
    except ValueError as exc:
        err.print(f"[red]Error:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1)
    except OSError as exc:
        err.print(f"[red]Resume failed:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1)

    from .engine import assert_resumable_checkpoint

    try:
        assert_resumable_checkpoint(pre_state)
    except ValueError as exc:
        err.print(f"[red]Error:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1)

    if outcome is not None:
        from ._recovery import assess_orphaned_run, is_run_active
        from .handoff import HandoffError, check_outcome

        allow_orphaned_running = (
            pre_state.status.value == "running"
            and not is_run_active(project_root, run_id)
            and assess_orphaned_run(pre_state).kind == "pending_request"
        )
        try:
            check_outcome(
                pre_state,
                outcome,
                allow_orphaned_running=allow_orphaned_running,
                project_root=project_root,
            )
        except HandoffError as exc:
            err.print(f"[red]Error:[/red] {cli._escape_markup(str(exc))}")
            raise cli.typer.Exit(1)

    try:
        with cli._stdout_to_stderr_when(json_output):
            if gate_response is not None:
                state = engine.resume(run_id, inputs or None, outcome=outcome, gate_response=gate_response)
            elif outcome is None:
                state = engine.resume(run_id, inputs or None)
            else:
                state = engine.resume(run_id, inputs or None, outcome=outcome)
    except OSError as exc:
        cli._fail_workflow_execution(
            exc, json_output=json_output, state=engine._execution_state.get(), resume=True,
        )
    except ValueError as exc:
        cli._fail_recorded_run(
            exc, json_output=json_output, state=engine._execution_state.get(), resume=True,
        )
        err.print(f"[red]Error:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1)
    except Exception as exc:
        cli._fail_recorded_run(
            exc, json_output=json_output, state=engine._execution_state.get(), resume=True,
        )
        err.print(f"[red]Resume failed:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1)

    if json_output:
        cli._emit_workflow_json(cli._workflow_run_payload(state))
        raise cli.typer.Exit(cli._run_outcome_exit_code(state.status.value))

    status_colors = {
        "completed": "green",
        "paused": "yellow",
        "failed": "red",
        "aborted": "red",
    }
    color = status_colors.get(state.status.value, "white")
    cli.console.print(f"\n[{color}]Status: {state.status.value}[/{color}]")

    err_msg = cli._failed_step_error(state)
    if err_msg:
        cli.console.print(f"[red]Error:[/red] {cli._escape_markup(err_msg)}")
    recovery = getattr(state, "recovery", None)
    if (
        state.status.value == "paused"
        and isinstance(recovery, dict)
        and recovery.get("status") == "verification_required"
    ):
        options = ", ".join(cli._escape_markup(o) for o in recovery["options"])
        cli.console.print(f"\n{cli._escape_markup(recovery['message'])}")
        cli.console.print(f"Options: {options}")
        cli.console.print(
            "Decide with: [cyan]workflow resume "
            f"{cli._escape_markup(state.run_id)} --gate-response "
            f"{cli._escape_markup(recovery['gate_id'])}=<choice>[/cyan]"
        )
    else:
        print_pending_request(state)

    raise cli.typer.Exit(cli._run_outcome_exit_code(state.status.value))


def print_pending_request(state: Any, request: dict[str, Any] | None = None) -> bool:
    """Print the run's pending step request and how to settle it."""
    from .handoff import pending_request

    if request is None:
        request = pending_request(state)
    if request is None:
        return False
    if request.get("kind") == "command":
        role = request.get("role") or "?"
        op = request.get("operation") or "?"
        mode = request.get("mode")
        work = f"{role} · {op}({mode})" if mode else f"{role} · {op}"
        role_flags = f" --role {cli._escape_markup(str(role))}"
        if mode:
            role_flags += f" --mode {cli._escape_markup(str(mode))}"
        role_flags += (
            f' --role-evidence "harness:<client>:{cli._escape_markup(str(role))}:'
            f'{cli._escape_markup(str(request["request_id"]))}:<session_id>"'
        )
    else:
        work = "prompt"
        role_flags = ""
    cli.console.print(
        f"\nPending step request [cyan]{cli._escape_markup(request['request_id'])}[/cyan] "
        f"for step [cyan]{cli._escape_markup(str(request.get('step_id')))}[/cyan] "
        f"({cli._escape_markup(str(work))})."
    )
    cli.console.print(
        "Record the result with: [cyan]workflow complete "
        f"{cli._escape_markup(state.run_id)} --request "
        f"{cli._escape_markup(request['request_id'])} --status completed|failed{role_flags}[/cyan]"
    )
    return True
