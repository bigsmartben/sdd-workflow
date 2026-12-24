"""SDD Workflow Core. The global Skill bootstrap does not load the engine CLI."""

import sys


def main() -> None:
    if sys.argv[1:2] == ["install"]:
        from .command_install import run

        run(sys.argv[2:])
        return
    from ._cli import app

    app()


def __getattr__(name: str):
    if name == "app":
        from ._cli import app

        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
