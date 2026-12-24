"""CLI adapter for ``sdd check``."""

from __future__ import annotations

import shutil

import typer


def check() -> None:
    """Check uv, uvx, and Git for Core and its Python project scripts."""
    missing = [tool for tool in ("uv", "uvx", "git") if shutil.which(tool) is None]
    if missing:
        typer.echo(f"Missing Core prerequisites: {', '.join(missing)}", err=True)
        raise typer.Exit(1)
    typer.echo("SDD Workflow Core prerequisites are available (Python via uv).")


def register(app: typer.Typer) -> None:
    app.command()(check)
