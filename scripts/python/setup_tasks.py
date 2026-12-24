#!/usr/bin/env python3
"""Check tasks prerequisites and resolve the tasks template."""

from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    from common import (
        TemplateResolutionError,
        format_speckit_command,
        get_feature_paths,
        get_repo_root,
        resolve_template,
        resolve_template_content,
        validate_contract,
    )
except ImportError:  # pragma: no cover - direct execution from unusual cwd
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import (
        TemplateResolutionError,
        format_speckit_command,
        get_feature_paths,
        get_repo_root,
        resolve_template,
        resolve_template_content,
        validate_contract,
    )


def _json_line(payload: object) -> str:
    # ASCII escapes keep the JSON intact on a legacy Windows stdout code page.
    return json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n"


def _help_text(argv0: str) -> str:
    return f"""Usage: {argv0} [--json]
  --json    Output results in JSON format
  --refactor-package PATH
            Use the approved project-relative refactor work package
  --refactor-in-progress
            Require this revision's existing migration task plan (compatibility option)
  --explore-dir PATH
            Use an isolated experiment directory (tests/explore/<EXP-###>-<slug>)
  --bug-package PATH
            Use a project-relative bug package (bugs/<id>/bug-package.json)
  --help    Show this help message
"""


def _status_marker(ok: bool) -> str:
    """Return the status glyph, downgraded to ASCII when stdout cannot encode it.

    On Windows sys.stdout falls back to the ANSI code page whenever it is not a
    console - a pipe or a file redirect, which is how agents and workflow steps
    invoke these scripts - and U+2713 is unencodable in cp1252, so printing it
    raised UnicodeEncodeError and aborted the report mid-listing.
    Fall back to "[OK]"/"[FAIL]" for those streams.
    """
    glyph = "✓" if ok else "✗"
    try:
        glyph.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except (LookupError, UnicodeEncodeError):
        return "[OK]" if ok else "[FAIL]"
    return glyph


def _check_file(path: Path, description: str) -> None:
    print(f"  {_status_marker(path.is_file())} {description}")


def main(argv: list[str] | None = None) -> int:
    json_mode = False
    package = None
    refactor_in_progress = False
    explore_dir = None
    bug_package = None
    args = iter(argv if argv is not None else sys.argv[1:])
    for arg in args:
        if arg == "--json":
            json_mode = True
        elif arg == "--refactor-package":
            package = next(args, None)
            if package is None:
                print("ERROR: --refactor-package requires a path", file=sys.stderr)
                return 1
        elif arg == "--refactor-in-progress":
            refactor_in_progress = True
        elif arg == "--explore-dir":
            explore_dir = next(args, None)
            if explore_dir is None:
                print("ERROR: --explore-dir requires a path", file=sys.stderr)
                return 1
        elif arg == "--bug-package":
            bug_package = next(args, None)
            if bug_package is None:
                print("ERROR: --bug-package requires a path", file=sys.stderr)
                return 1
        elif arg in {"--help", "-h"}:
            sys.stdout.write(_help_text(sys.argv[0]))
            return 0
        else:
            print(f"ERROR: Unknown option '{arg}'", file=sys.stderr)
            return 1

    if refactor_in_progress and package is None:
        print("ERROR: --refactor-in-progress requires --refactor-package", file=sys.stderr)
        return 1
    if sum(x is not None for x in (package, explore_dir, bug_package)) > 1:
        print("ERROR: Specify at most one of --refactor-package, --explore-dir, or --bug-package", file=sys.stderr)
        return 1

    if package is not None:
        from refactor_package import refactor_context

        repo_root = get_repo_root(script_file=Path(__file__))
        try:
            payload = refactor_context(repo_root, package, in_progress=refactor_in_progress)
        except (OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
    elif explore_dir is not None:
        from refactor_package import explore_context

        repo_root = get_repo_root(script_file=Path(__file__))
        try:
            payload = explore_context(repo_root, explore_dir)
        except (OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
    elif bug_package is not None:
        from refactor_package import bug_context

        repo_root = get_repo_root(script_file=Path(__file__))
        try:
            payload = bug_context(repo_root, bug_package)
        except (OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
    else:
        try:
            paths = get_feature_paths(script_file=Path(__file__))
        except SystemExit as exc:
            if exc.code == 0:
                return 0
            print("ERROR: Failed to resolve feature paths", file=sys.stderr)
            return int(exc.code) if isinstance(exc.code, int) else 1

        repo_root = paths.repo_root
        try:
            contract = validate_contract(paths)
        except (OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            print(f"Run {format_speckit_command('specify', repo_root)} to repair the contract.", file=sys.stderr)
            return 1
        payload = {
            "FEATURE_DIR": str(paths.feature_dir),
            "FEATURE_SPEC": str(paths.feature_spec),
            "PROTOTYPE": str(paths.prototype),
            "UAT": str(paths.uat),
            "TASKS": str(paths.tasks),
            "AVAILABLE_DOCS": [path.name for path in contract],
        }

    try:
        tasks_template_content = resolve_template_content(
            "tasks-template", repo_root
        )
    except TemplateResolutionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if tasks_template_content is None:
        print(
            "ERROR: Could not resolve required tasks-template from the template "
            f"override stack for {repo_root}",
            file=sys.stderr,
        )
        print(
            "Template 'tasks-template' was not found in "
            ".sdd/templates/overrides/ or .sdd/templates/. Add an override "
            "at .sdd/templates/overrides/tasks-template.json, or run the "
            "sdd-init skill to install Spec Kit Core into this project.",
            file=sys.stderr,
        )
        return 1

    tasks_template = resolve_template("tasks-template", repo_root)
    if json_mode:
        payload["TASKS_TEMPLATE"] = str(tasks_template) if tasks_template else ""
        payload["TASKS_TEMPLATE_CONTENT"] = tasks_template_content
        sys.stdout.write(_json_line(payload))
    elif package is not None:
        print(f"REFACTOR_PACKAGE: {payload['REFACTOR_PACKAGE']}")
        print(f"TASKS: {payload['TASKS']}")
        print(f"TASKS_TEMPLATE: {tasks_template or 'not found'}")
    elif explore_dir is not None:
        print(f"EXPLORE_DIR: {payload['EXPLORE_DIR']}")
        print(f"TASKS: {payload['TASKS']}")
        print(f"TASKS_TEMPLATE: {tasks_template or 'not found'}")
    elif bug_package is not None:
        print(f"BUG_PACKAGE: {payload['BUG_PACKAGE']}")
        print(f"TASKS: {payload['TASKS']}")
        print(f"TASKS_TEMPLATE: {tasks_template or 'not found'}")
    else:
        print(f"FEATURE_DIR: {paths.feature_dir}")
        print(f"TASKS_TEMPLATE: {tasks_template or 'not found'}")
        print("AVAILABLE_DOCS:")
        for path in contract:
            _check_file(path, path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
