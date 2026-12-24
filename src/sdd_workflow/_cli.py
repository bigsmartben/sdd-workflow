"""SDD Workflow Core CLI, invoked on demand through uvx."""

import typer

from . import command_check, command_version
from ._assets import get_sdd_version
from .core._commands import register as register_core
from .workflows._commands import register as register_workflow

app = typer.Typer(
    name="sdd",
    help="Install and run the SDD Workflow Core workflow.",
    epilog="Use sdd install to write the global sdd-init Skill (see sdd install --help).",
    add_completion=False,
    no_args_is_help=True,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"sdd {get_sdd_version()}")
        raise typer.Exit()


@app.callback()
def callback(
    version: bool = typer.Option(
        False, "--version", "-V", callback=_version_callback, is_eager=True,
        help="Show version and exit.",
    ),
) -> None:
    """SDD Workflow Core."""


command_check.register(app)
command_version.register(app)
register_core(app)
register_workflow(app)
