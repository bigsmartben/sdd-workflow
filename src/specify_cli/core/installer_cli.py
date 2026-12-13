"""``speckit-install``: write the global ``sdd-init`` Skill for a host.

This is the only host bootstrap step::

    uvx --from <source> speckit-install [--dest <dir>] [--source <spec>]

It writes ``<dest>/sdd-init/SKILL.md`` with the pinned engine source baked
in and never touches any project.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .._assets import _locate_core_pack, _repo_root
from .._file_policy import prepare_init_root
from ..file_helper import FileHelper, FileHelperError
from .render import read_template_text
from .source import SourceResolutionError, engine_command, resolve_pinned_source

SKILL_NAME = "sdd-init"
PLACEHOLDER = "{{PINNED_SOURCE}}"


class InstallerError(Exception):
    """Expected failure while writing the global Skill."""


def skill_template_path() -> Path:
    core_pack = _locate_core_pack()
    if core_pack is not None:
        candidate = core_pack / "skills" / SKILL_NAME / "SKILL.md"
        if candidate.is_file():
            return candidate
    return _repo_root() / "skills" / SKILL_NAME / "SKILL.md"


def render_init_skill(source: str, template: Path | None = None) -> str:
    path = template or skill_template_path()
    try:
        with FileHelper(path.parent) as files:
            text = read_template_text(files, path.name)
    except (OSError, FileHelperError) as exc:
        raise InstallerError(f"sdd-init Skill source not found: {path}") from exc
    if PLACEHOLDER not in text:
        raise InstallerError(f"sdd-init Skill source has no {PLACEHOLDER} placeholder")
    return text.replace(PLACEHOLDER, source)


def install_init_skill(dest: Path, source: str) -> Path:
    """Write ``<dest>/sdd-init/SKILL.md`` for *source*."""
    content = render_init_skill(source).encode("utf-8")
    target = dest / SKILL_NAME / "SKILL.md"
    destination = target.absolute()
    try:
        with FileHelper(prepare_init_root(dest.absolute().parent)) as files:
            try:
                previous = files.read_bytes(destination)
            except FileNotFoundError:
                previous = None
            if previous == content:
                return target
            files.mkdir(destination.parent, parents=True, exist_ok=True)
            files.write_bytes(destination, content, respect_umask=True)
    except (OSError, FileHelperError) as exc:
        raise InstallerError(f"Cannot write {target}: {exc}") from exc
    return target


def main(argv: list[str] | None = None) -> None:
    if os.name == "nt":
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
            except (AttributeError, ValueError, OSError):
                pass
    parser = argparse.ArgumentParser(
        prog="speckit-install", description="Write the global sdd-init Skill.", allow_abbrev=False,
    )
    parser.add_argument("--dest", type=Path, help="Global Skill directory (default: ~/.agents/skills).")
    parser.add_argument("--source", help="Pinned engine source, if not discoverable from the installed package.")
    args = parser.parse_args(argv)
    try:
        pinned = resolve_pinned_source(args.source)
        dest = args.dest.expanduser() if args.dest else Path.home() / ".agents" / "skills"
        target = install_init_skill(dest, pinned)
    except (SourceResolutionError, InstallerError) as exc:
        parser.exit(1, f"Error: {exc}\n")
    print(f"sdd-init Skill written to {target}")
    print(f"Pinned engine: {engine_command(pinned)}")


if __name__ == "__main__":
    main()
