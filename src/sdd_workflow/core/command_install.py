"""Implementation of ``sdd core install``."""

from __future__ import annotations

from pathlib import Path

import typer

from ._commands import console, core_app, emit_json, fail, project_directory
from .install import CORE_SCRIPT, DATA_CONTRACT_VERSION, CoreInstallError, core_install
from .source import SourceResolutionError, resolve_pinned_source


@core_app.command("install")
def install(
    path: Path | None = typer.Argument(
        None, help="Project directory (defaults to the current directory)."
    ),
    source: str | None = typer.Option(
        None,
        "--source",
        help="Pinned engine source recorded in .sdd/core.json (default: this engine's install source).",
    ),
    force: bool = typer.Option(
        False, "--force", help="Overwrite user-modified or unmanaged files."
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit a JSON result."),
) -> None:
    """Install or refresh Core assets under .sdd/ and the shared project Skill under .agents/skills/."""
    try:
        pinned = resolve_pinned_source(source)
        result = core_install(
            project_directory(path), source=pinned, force=force
        )
    except (SourceResolutionError, CoreInstallError) as exc:
        fail(str(exc), json_output=json_output)

    if json_output:
        emit_json(
            {
                "ok": True,
                "project": str(result.project_root),
                "source": result.source,
                "version": result.version,
                "script": CORE_SCRIPT,
                "data_contract_version": DATA_CONTRACT_VERSION,
                "written": result.written,
                "unchanged": result.unchanged,
                "preserved": result.preserved,
                "skipped": result.skipped,
                "removed": result.removed,
                "stale_preserved": result.stale_preserved,
                "legacy_runs": result.legacy_runs,
                "constitution_created": result.constitution_created,
            }
        )
        return

    console.print(f"[green]SDD Workflow Core {result.version} installed[/green] in {result.project_root}")
    console.print(f"Engine source: {result.source}")
    console.print(
        f"written {len(result.written)}, unchanged {len(result.unchanged)}, "
        f"removed {len(result.removed)}"
    )
    for label, items in (
        ("Preserved user-modified files (use --force to overwrite)", result.preserved),
        ("Skipped unmanaged or unsafe paths", result.skipped),
        ("Kept modified files no longer shipped", result.stale_preserved),
    ):
        if items:
            console.print(f"[yellow]{label}:[/yellow]")
            for item in items:
                console.print(f"  {item}", markup=False)
    if result.legacy_runs:
        console.print(
            "[yellow]Pre-upgrade workflow runs detected (read-only; cannot be resumed — start fresh with sdd-workflow / 'sdd'):[/yellow]"
        )
        for run in result.legacy_runs:
            console.print(
                f"  {run['run_id']} ({run['workflow_id']}, {run['status']}): {run['reason']}",
                markup=False,
            )
