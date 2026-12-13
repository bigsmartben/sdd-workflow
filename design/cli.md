# Core CLI architecture

The package exports only `sdd`, invoked through `uvx`. Project and user
Skill installs do not add commands to `PATH`.
See the [target design](core-workflow-only.md) for the public inventory.

## Ownership

- `__init__.py` routes `sdd install` to `command_install.py`. This one-shot
  bootstrap uses `argparse` without loading the engine CLI or workflow
  registry. For other commands, `_cli.py` constructs the Typer app and
  registers `check`, `version`, `core`, and `workflow`.
- Each registered command lives in `command_<name>.py` in its owning package.
  `core/_commands.py` and `workflows/_commands.py` register their groups and
  contain related CLI helpers. Avoid re-exporting individual commands.
- The adapters own argument parsing, project selection, rendering and exit
  codes. Core installation, workflow/step logic, and data contracts live in
  [domain modules](shared.md).
- Workflow YAML IDs resolve inside `.specify/workflows/`. Explicit YAML paths
  use the selected run root, or the working directory when no project exists.
  Reads and writes must follow the [file policy](file-helper.md).

`--json` replies contain one JSON result on stdout; diagnostics belong on
stderr. Commands that return a failed run can emit its state on stdout with
a nonzero exit code. JSON run/resume/complete never prompt at a gate.

## Tests

Mirror command paths in `tests/specify_cli/`. Test parsing, project routing,
machine-readable results, and exit codes at the CLI boundary. Test engine
transitions directly; use one cross-process test against the built wheel
to verify entry points, assets, and the Harness protocol.
