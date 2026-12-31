"""CLI for collecting, assessing and selectively reusing test evidence."""

from pathlib import Path
from typing import Annotated

import typer

from ..file_helper import FileHelperError
from ._commands import core_app, emit_json, project_directory
from .evidence import process


def _reply(operation, root, spec, output=None, argv=None):
    try:
        result = process(project_directory(root), operation, spec, output, argv)
    except (FileHelperError, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        result = {"valid": False, "error": str(exc)}
    emit_json(result)
    if not result["valid"] or result.get("execution_status") == "FAILED":
        raise typer.Exit(1)


@core_app.command("collect-evidence")
def collect_evidence(
    spec: str = typer.Option(..., "--spec"),
    output: str = typer.Option(..., "--output"),
    argv: str | None = typer.Option(
        None, "--argv", help="Explicit JSON argument array. Omit to import an existing report."
    ),
    root: Annotated[Path | None, typer.Option("--project-root")] = None,
    json_output: bool = typer.Option(True, "--json/--no-json"),
):
    """Bind a native test report to current verification inputs.

    --spec names a project JSON file with product_version, environment, format,
    report_path, cases and optional contract_path, entrypoint and capture
    (file, stdout or stderr). Each case declares test_id, asset_path, layer,
    condition_refs and inputs or components. For example use test-json with
    {"cases":[{"test_id":"retry","status":"PASSED"}]} as the report.
    """
    _reply("collect", root, spec, output, argv)


@core_app.command("verify-evidence")
def verify_evidence(
    spec: str = typer.Option(..., "--spec"),
    output: str | None = typer.Option(None, "--output", help="Optionally publish a derived record of reusable cases."),
    root: Annotated[Path | None, typer.Option("--project-root")] = None,
    json_output: bool = typer.Option(True, "--json/--no-json"),
):
    """Explain which cases are reusable and which need to run.

    Use the desired build, environment, contract_path and cases from the
    collection spec, plus evidence_records (paths) and optional supplemental changed_paths.
    """
    _reply("verify", root, spec, output)


@core_app.command("impact")
def impact(
    spec: str = typer.Option(..., "--spec"),
    root: Annotated[Path | None, typer.Option("--project-root")] = None,
    json_output: bool = typer.Option(True, "--json/--no-json"),
):
    """Compute impact from an evidence request or a project-relative changed_paths array."""
    _reply("impact", root, spec)
