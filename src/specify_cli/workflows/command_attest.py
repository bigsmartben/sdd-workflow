"""Command handler for ``sdd workflow attest``."""

from __future__ import annotations

from pathlib import Path

from . import _commands as cli
from .step.gate import create_gate_attestation


@cli.workflow_app.command("attest")
def workflow_attest(
    run_id: str = cli.typer.Argument(..., help="Paused workflow run ID"),
    gate_id: str = cli.typer.Option(
        ..., "--gate", help="Pending gate occurrence ID from `sdd workflow next`."
    ),
    choice: str = cli.typer.Option(
        ..., "--choice", help="Exact displayed option value selected by the human."
    ),
    signer: str = cli.typer.Option(
        ...,
        "--signer",
        help="Principal identity authorized in the external gate-allowed-signers file.",
    ),
    key: Path = cli.typer.Option(
        ...,
        "--key",
        help="Path to the OpenSSH private key (or ssh-agent public key) outside the project root.",
    ),
    output: str = cli.typer.Option(
        ...,
        "--output",
        help="Canonical project-relative path where the signed sdd_gate_attestation JSON will be written.",
    ),
    channel: str = cli.typer.Option(
        "human_cli",
        "--channel",
        help="Verified human selection channel (human_cli, native_select, or text_code).",
    ),
    harness: str = cli.typer.Option(
        "human-cli",
        "--harness",
        help="Lowercase Harness or human-CLI client identifier.",
    ),
    interaction_id: str | None = cli.typer.Option(
        None,
        "--interaction-id",
        help="Optional unique interaction identifier (generated automatically when omitted).",
    ),
    json_output: bool = cli.typer.Option(
        False,
        "--json",
        help="Emit the attestation summary as a single JSON object instead of formatted text.",
    ),
) -> None:
    """Sign an out-of-band human gate selection attestation for a paused run."""
    project_root = cli._require_specify_project()
    err = cli._error_console(json_output)
    try:
        summary = create_gate_attestation(
            project_root=project_root,
            run_id=run_id,
            gate_id=gate_id,
            choice=choice,
            signer=signer,
            key_path=key,
            output_rel_path=output,
            channel=channel,
            harness=harness,
            interaction_id=interaction_id,
        )
    except ValueError as exc:
        err.print(f"[red]Error:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1) from exc

    if json_output:
        cli._emit_workflow_json(summary)
        return

    cli.console.print(
        f"Signed gate attestation for [cyan]{cli._escape_markup(summary['step_id'])}[/cyan] "
        f"(choice=[green]{cli._escape_markup(summary['choice'])}[/green], "
        f"signer={cli._escape_markup(summary['signer'])}) -> "
        f"[cyan]{cli._escape_markup(summary['attestation_path'])}[/cyan]"
    )
    if not summary["verified_against_trust_anchor"]:
        cli.console.print(
            "[yellow]Note:[/yellow] External trust anchor is not yet configured or does not authorize "
            "this signer; configure it outside the project root before resuming."
        )
    cli.console.print(
        "Resume with: [cyan]workflow resume "
        f"{cli._escape_markup(run_id)} --gate-response "
        f"{cli._escape_markup(gate_id)}={cli._escape_markup(summary['choice'])} "
        f"--gate-source {cli._escape_markup(summary['attestation_path'])}[/cyan]"
    )
