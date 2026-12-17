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
    gate_response: str | None = cli.typer.Option(
        None, "--gate-response", help="Answer the pending gate as gate_id=choice."
    ),
    json_output: bool = cli.typer.Option(
        False,
        "--json",
        help="Emit the resume outcome as a single JSON object instead of formatted text.",
    ),
):
    """Resume a paused or failed workflow run."""
    response = None
    if gate_response is not None:
        gate_id, _, choice = gate_response.partition("=")
        if not gate_id or not choice.strip():
            cli._error_console(json_output).print("[red]Error:[/red] Use --gate-response gate_id=choice.")
            raise cli.typer.Exit(1)
        response = GateResponse(gate_id, choice)
    resume_run(run_id, input_values, json_output=json_output, gate_response=response)
