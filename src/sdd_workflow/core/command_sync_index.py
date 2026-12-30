"""Mechanical AGENTS.md index maintenance for sdd-init."""

from pathlib import Path

import typer

from ._commands import console, core_app, emit_json, fail, project_directory
from .index import sync_index


@core_app.command("sync-index")
def sync(
    path: Path | None = typer.Argument(None, help="Installed project directory."),
    json_output: bool = typer.Option(False, "--json", help="Emit a JSON result."),
) -> None:
    """Merge static SDD pointers and report possible legacy summaries."""
    try:
        result = sync_index(project_directory(path))
    except (OSError, ValueError) as exc:
        fail(str(exc), json_output=json_output)
    if json_output:
        emit_json(result)
    else:
        console.print("AGENTS.md updated." if result["changed"] else "AGENTS.md unchanged.")
        if result["review_lines"]:
            console.print(result["message"], result["review_lines"])
