"""Command handler for ``sdd workflow resume``."""

from __future__ import annotations

from . import _commands as cli
from ._command_resume_flow import resume_run
from .step.gate import GateResponse


@cli.workflow_app.command("resume")
def workflow_resume(
    run_id: str = cli.typer.Argument(..., help="Run ID to resume"),
    input_values: list[str] | None = cli.typer.Option(
        None, "--input", "-i", help="Updated input values as key=value pairs"
    ),
    gate_response: list[str] | None = cli.typer.Option(
        None, "--gate-response", help="Answer the pending gate as gate_id=choice."
    ),
    gate_source: str | None = cli.typer.Option(
        None,
        "--gate-source",
        help="Verifiable human selection provenance (harness:<client>:<native_select|text_code>:<gate_id>:<interaction_id> or project-relative JSON receipt path).",
    ),
    json_output: bool = cli.typer.Option(
        False,
        "--json",
        help="Emit the resume outcome as a single JSON object instead of formatted text.",
    ),
):
    """Resume a paused or failed workflow run."""
    err = cli._error_console(json_output)
    response = None
    if gate_source is not None and not gate_response:
        err.print("[red]Error:[/red] --gate-source requires --gate-response.")
        raise cli.typer.Exit(1)
    if gate_response:
        if len(gate_response) > 1:
            err.print(
                "[red]Error:[/red] Only one --gate-response for the current pending gate may be provided; pre-filling subsequent gate answers is not allowed."
            )
            raise cli.typer.Exit(1)
        gate_id, sep, choice = gate_response[0].partition("=")
        if not sep or not gate_id or not choice.strip():
            err.print("[red]Error:[/red] Use --gate-response gate_id=choice.")
            raise cli.typer.Exit(1)
        response = GateResponse(gate_id, choice, source=gate_source)
    resume_run(run_id, input_values, json_output=json_output, gate_response=response)
