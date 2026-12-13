"""Spec Kit Core. The global Skill bootstrap does not load the engine CLI."""


def main() -> None:
    from ._cli import app

    app()


def __getattr__(name: str):
    if name == "app":
        from ._cli import app

        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
