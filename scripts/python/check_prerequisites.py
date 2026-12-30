#!/usr/bin/env python3
"""Consolidated prerequisite checking script."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True

try:
    from common import (
        FeaturePaths,
        TemplateResolutionError,
        format_sdd_command,
        get_feature_paths,
        get_repo_root,
        resolve_template_content,
        validate_contract,
    )
except ImportError:  # pragma: no cover - direct execution from unusual cwd
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import (
        FeaturePaths,
        TemplateResolutionError,
        format_sdd_command,
        get_feature_paths,
        get_repo_root,
        resolve_template_content,
        validate_contract,
    )


def _json_line(payload: object) -> str:
    # ASCII escapes keep the JSON intact on a legacy Windows stdout code page.
    return json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n"


HELP_TEXT = """Usage: check_prerequisites.py [OPTIONS]

Consolidated prerequisite checking for Spec-Driven Development workflow.

OPTIONS:
  --json              Output in JSON format
  --require-spec      Require contract.json to exist (for analysis phase)
  --require-contract  Require contract.json, uat.json and applicable prototype.html
  --require-tasks     Require tasks.json to exist (for implementation phase)
  --include-tasks     Include tasks.json in AVAILABLE_DOCS list
  --paths-only        Only output path variables (no prerequisite validation)
  --template NAME     Include resolved template content in JSON output
  --refactor-package PATH
                      Use the approved project-relative refactor work package
  --refactor-in-progress
                      Require this revision's existing migration task plan (compatibility option)
  --explore-dir PATH  Use an isolated experiment directory (tests/explore/<EXP-###>-<slug>)
  --bug-package PATH  Use a project-relative bug package (bugs/<id>/bug-package.json)
  --authorization PATH
                      Use an Engine-persisted decision JSON path (decisions/DEC-###.json)
  --pre-authorization Allow pre-gate SPEC_REVIEW of draft work packages without authorization
  --no-persist        Never write .sdd/feature.json (required for read-only sdd-qa)
  --help, -h          Show this help message

EXAMPLES:
  # Check the frozen Specify contract
  ./check_prerequisites.py --json --require-contract

  # Check implementation prerequisites
  ./check_prerequisites.py --json --require-contract --require-tasks --include-tasks

  # Get feature paths only (no validation)
  ./check_prerequisites.py --paths-only

"""


@dataclass(frozen=True)
class Args:
    json_mode: bool = False
    require_spec: bool = False
    require_contract: bool = False
    require_tasks: bool = False
    include_tasks: bool = False
    paths_only: bool = False
    template_name: str | None = None
    refactor_package: str | None = None
    refactor_in_progress: bool = False
    explore_dir: str | None = None
    bug_package: str | None = None
    authorization: str | None = None
    pre_authorization: bool = False
    no_persist: bool = False


def _parse_args(argv: list[str]) -> Args:
    json_mode = False
    require_spec = False
    require_contract = False
    require_tasks = False
    include_tasks = False
    paths_only = False
    template_name = None
    refactor_package = None
    refactor_in_progress = False
    explore_dir = None
    bug_package = None
    authorization = None
    pre_authorization = False
    no_persist = False

    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--json":
            json_mode = True
        elif arg == "--require-spec":
            require_spec = True
        elif arg == "--require-contract":
            require_contract = True
        elif arg == "--require-tasks":
            require_tasks = True
        elif arg == "--include-tasks":
            include_tasks = True
        elif arg == "--paths-only":
            paths_only = True
        elif arg == "--template":
            index += 1
            if index >= len(argv):
                print(
                    "ERROR: --template requires a template name",
                    file=sys.stderr,
                )
                raise SystemExit(1)
            template_name = argv[index]
        elif arg == "--refactor-package":
            index += 1
            if index >= len(argv):
                print("ERROR: --refactor-package requires a path", file=sys.stderr)
                raise SystemExit(1)
            refactor_package = argv[index]
        elif arg == "--refactor-in-progress":
            refactor_in_progress = True
        elif arg == "--explore-dir":
            index += 1
            if index >= len(argv):
                print("ERROR: --explore-dir requires a path", file=sys.stderr)
                raise SystemExit(1)
            explore_dir = argv[index]
        elif arg == "--bug-package":
            index += 1
            if index >= len(argv):
                print("ERROR: --bug-package requires a path", file=sys.stderr)
                raise SystemExit(1)
            bug_package = argv[index]
        elif arg == "--authorization":
            index += 1
            if index >= len(argv):
                print("ERROR: --authorization requires a path", file=sys.stderr)
                raise SystemExit(1)
            authorization = argv[index]
        elif arg == "--pre-authorization":
            pre_authorization = True
        elif arg == "--no-persist":
            no_persist = True
        elif arg in {"--help", "-h"}:
            sys.stdout.write(HELP_TEXT)
            raise SystemExit(0)
        else:
            print(
                f"ERROR: Unknown option '{arg}'. Use --help for usage information.",
                file=sys.stderr,
            )
            raise SystemExit(1)
        index += 1

    return Args(
        json_mode=json_mode,
        require_spec=require_spec,
        require_contract=require_contract,
        require_tasks=require_tasks,
        include_tasks=include_tasks,
        paths_only=paths_only,
        template_name=template_name,
        refactor_package=refactor_package,
        refactor_in_progress=refactor_in_progress,
        explore_dir=explore_dir,
        bug_package=bug_package,
        authorization=authorization,
        pre_authorization=pre_authorization,
        no_persist=no_persist,
    )


def _available_docs(paths: FeaturePaths, include_tasks: bool) -> list[str]:
    docs: list[str] = []
    if paths.feature_spec.is_file():
        docs.append("contract.json")
    if paths.prototype.is_file():
        docs.append("prototype.html")
    if paths.uat.is_file():
        docs.append("uat.json")
    if include_tasks and paths.tasks.is_file():
        docs.append("tasks.json")
    return docs


def _print_paths_only(paths: FeaturePaths, json_mode: bool) -> None:
    if json_mode:
        sys.stdout.write(
            _json_line(
                {
                    "REPO_ROOT": str(paths.repo_root),
                    "BRANCH": paths.current_branch,
                    "FEATURE_DIR": str(paths.feature_dir),
                    "FEATURE_SPEC": str(paths.feature_spec),
                    "PROTOTYPE": str(paths.prototype),
                    "UAT": str(paths.uat),
                    "TASKS": str(paths.tasks),
                }
            )
        )
        return

    print(f"REPO_ROOT: {paths.repo_root}")
    print(f"BRANCH: {paths.current_branch}")
    print(f"FEATURE_DIR: {paths.feature_dir}")
    print(f"FEATURE_SPEC: {paths.feature_spec}")
    print(f"PROTOTYPE: {paths.prototype}")
    print(f"UAT: {paths.uat}")
    print(f"TASKS: {paths.tasks}")


def _status_marker(ok: bool) -> str:
    glyph = "✓" if ok else "✗"
    try:
        glyph.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except (LookupError, UnicodeEncodeError):
        return "[OK]" if ok else "[FAIL]"
    return glyph


def _check_file(path: Path, description: str) -> None:
    print(f"  {_status_marker(path.is_file())} {description}")


def _print_text_results(paths: FeaturePaths, include_tasks: bool, include_prototype: bool) -> None:
    print(f"FEATURE_DIR:{paths.feature_dir}")
    print("AVAILABLE_DOCS:")
    _check_file(paths.feature_spec, "contract.json")
    if include_prototype:
        _check_file(paths.prototype, "prototype.html")
    _check_file(paths.uat, "uat.json")
    if include_tasks:
        _check_file(paths.tasks, "tasks.json")


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(list(argv if argv is not None else sys.argv[1:]))

    if args.refactor_in_progress and args.refactor_package is None:
        print("ERROR: --refactor-in-progress requires --refactor-package", file=sys.stderr)
        return 1
    if sum(x is not None for x in (args.refactor_package, args.explore_dir, args.bug_package)) > 1:
        print("ERROR: Specify at most one of --refactor-package, --explore-dir, or --bug-package", file=sys.stderr)
        return 1

    if args.pre_authorization and (args.require_tasks or args.require_contract):
        print("ERROR: --pre-authorization cannot be combined with --require-tasks or --require-contract", file=sys.stderr)
        return 1
    if args.refactor_package is not None or args.explore_dir is not None or args.bug_package is not None:
        from common import resolve_work_package_context

        root = get_repo_root(script_file=Path(__file__))
        if not args.pre_authorization:
            from contract_check import require_governance

            try:
                require_governance(root)
            except ValueError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 1
        try:
            payload = resolve_work_package_context(
                root,
                refactor_package=args.refactor_package,
                explore_dir=args.explore_dir,
                bug_package=args.bug_package,
                require_tasks=args.require_tasks,
                in_progress=args.refactor_in_progress,
                authorization_path=args.authorization,
                require_authorization=not args.pre_authorization,
            )
            if not args.include_tasks:
                payload["AVAILABLE_DOCS"] = []
            if args.template_name:
                template = resolve_template_content(args.template_name, root)
                if template is None:
                    raise ValueError(f"Could not resolve required {args.template_name} from the template stack")
                payload["TEMPLATE_CONTENT"] = template
        except (OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if args.json_mode:
            sys.stdout.write(_json_line(payload))
        else:
            for key in ("REFACTOR_PACKAGE", "EXPLORE_DIR", "BUG_PACKAGE"):
                if key in payload:
                    print(f"{key}: {payload[key]}")
            print(f"TASKS: {payload['TASKS']}")
        return 0

    try:
        paths = get_feature_paths(
            no_persist=args.paths_only or args.pre_authorization or args.no_persist,
            script_file=Path(__file__),
        )
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        print("ERROR: Failed to resolve feature paths", file=sys.stderr)
        return int(exc.code) if isinstance(exc.code, int) else 1

    if args.paths_only:
        _print_paths_only(paths, args.json_mode)
        return 0

    if not args.pre_authorization and (args.require_contract or args.require_tasks or not args.no_persist):
        from contract_check import require_governance

        try:
            require_governance(paths.repo_root)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if not paths.feature_dir.is_dir():
        print(f"ERROR: Feature directory not found: {paths.feature_dir}", file=sys.stderr)
        print(
            f"Run {format_sdd_command('specify', paths.repo_root)} first to create the feature structure.",
            file=sys.stderr,
        )
        return 1

    legacy_spec_md = paths.feature_dir / "spec.md"
    if args.require_spec and not paths.feature_spec.is_file():
        if legacy_spec_md.exists():
            print(
                f"ERROR: Legacy spec.md found in {paths.feature_dir}, but contract.json is required.",
                file=sys.stderr,
            )
        else:
            print(f"ERROR: contract.json not found in {paths.feature_dir}", file=sys.stderr)
        print(
            f"Run {format_sdd_command('specify', paths.repo_root)} first to create the feature specification.",
            file=sys.stderr,
        )
        return 1

    if args.require_contract:
        try:
            validate_contract(paths)
        except (OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            print(f"Run {format_sdd_command('specify', paths.repo_root)} to repair the contract.", file=sys.stderr)
            return 1

    legacy_tasks_md = paths.feature_dir / "tasks.md"
    if paths.tasks.is_file() and legacy_tasks_md.exists():
        print(
            f"ERROR: Mixed legacy tasks.md and tasks.json found in {paths.feature_dir}; "
            "remove or archive legacy tasks.md before running JSON tasks workflow.",
            file=sys.stderr,
        )
        return 1

    if args.require_tasks and not paths.tasks.is_file():
        if legacy_tasks_md.exists():
            print(
                f"ERROR: Legacy tasks.md found in {paths.feature_dir}, but tasks.json is required.",
                file=sys.stderr,
            )
        else:
            print(f"ERROR: tasks.json not found in {paths.feature_dir}", file=sys.stderr)
        print(
            f"Run {format_sdd_command('tasks', paths.repo_root)} first to create the task list.",
            file=sys.stderr,
        )
        return 1

    docs = _available_docs(paths, args.include_tasks)
    template_content = None
    if args.template_name:
        try:
            template_content = resolve_template_content(
                args.template_name, paths.repo_root
            )
        except TemplateResolutionError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if template_content is None:
            print(
                f"ERROR: Could not resolve required {args.template_name} from "
                f"the template override stack for {paths.repo_root}",
                file=sys.stderr,
            )
            return 1

    if args.json_mode:
        payload: dict[str, object] = {
            "FEATURE_DIR": str(paths.feature_dir),
            "AVAILABLE_DOCS": docs,
        }
        if args.template_name:
            payload["TEMPLATE_CONTENT"] = template_content
        sys.stdout.write(
            _json_line(payload)
        )
    else:
        _print_text_results(paths, args.include_tasks, not args.require_contract or "prototype.html" in docs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
