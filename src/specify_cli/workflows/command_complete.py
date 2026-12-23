"""Command handler for ``sdd workflow complete``."""

from __future__ import annotations

from pathlib import Path

from . import _commands as cli
from ._command_resume_flow import resume_run


@cli.workflow_app.command("complete")
def workflow_complete(
    run_id: str = cli.typer.Argument(..., help="Run ID with a pending step request"),
    request_id: str = cli.typer.Option(
        ..., "--request", help="ID of the pending step request this result settles"
    ),
    status: str = cli.typer.Option(
        ..., "--status", help="Outcome of the requested work: completed or failed"
    ),
    role: str | None = cli.typer.Option(
        None,
        "--role",
        help="Native Role actually invoked by the Harness (validated against pending request.role).",
    ),
    mode: str | None = cli.typer.Option(
        None,
        "--mode",
        help="Controlled operation mode executed (validated against pending request.mode).",
    ),
    role_evidence: str | None = cli.typer.Option(
        None,
        "--role-evidence",
        help="Harness-produced invocation provenance reference for the native Role call.",
    ),
    output_file: Path | None = cli.typer.Option(
        None,
        "--output-file",
        help="UTF-8 file whose text becomes the step's output (max 1 MiB).",
    ),
    result_json: str | None = cli.typer.Option(
        None,
        "--result",
        help="Structured JSON domain result object declaring 'outcome'.",
    ),
    result_file: Path | None = cli.typer.Option(
        None,
        "--result-file",
        help="UTF-8 JSON file containing the structured domain result (max 1 MiB).",
    ),
    evidence: list[str] | None = cli.typer.Option(
        None, "--evidence", help="Path to an artifact the work produced (repeatable)."
    ),
    error: str | None = cli.typer.Option(
        None, "--error", help="Failure description for --status failed."
    ),
    json_output: bool = cli.typer.Option(
        False,
        "--json",
        help="Emit the continued run's outcome as a single JSON object.",
    ),
):
    """Record a Harness result for a pending step request and continue the run."""
    from .handoff import HandoffError, build_outcome, read_output_file

    err = cli._error_console(json_output)
    try:
        if result_json is not None and result_file is not None:
            raise HandoffError("Specify at most one of --result or --result-file.")
        output = read_output_file(output_file) if output_file is not None else None
        raw_result = (
            read_output_file(result_file) if result_file is not None else result_json
        )
        outcome = build_outcome(
            request_id,
            status,
            output=output,
            result=raw_result,
            evidence=evidence or (),
            error=error,
            invoked_role=role,
            invoked_mode=mode,
            role_evidence=role_evidence,
        )
    except HandoffError as exc:
        err.print(f"[red]Error:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1)
    resume_run(run_id, None, json_output=json_output, outcome=outcome)
