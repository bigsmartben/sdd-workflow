"""Command handler for ``sdd workflow info``."""

from . import _commands as cli
from .engine import load_workflow_id, validate_workflow


@cli.workflow_app.command("info")
def workflow_info(workflow_id: str = cli.typer.Argument(..., help="Local workflow ID")):
    """Show a local workflow's details and step graph."""
    project_root = cli._require_sdd_project()
    try:
        definition = load_workflow_id(project_root, workflow_id)
        errors = validate_workflow(definition)
        if errors:
            raise ValueError("; ".join(errors))
    except (OSError, ValueError) as exc:
        cli.err_console.print(f"[red]Error:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1) from exc

    safe = cli._escape_markup
    cli.console.print(f"\n[bold cyan]{safe(str(definition.name))}[/bold cyan] ({safe(definition.id)})")
    cli.console.print(f"  Version:     {safe(str(definition.version))}")
    if definition.author:
        cli.console.print(f"  Author:      {safe(str(definition.author))}")
    if definition.description:
        cli.console.print(f"  Description: {safe(str(definition.description))}")
    if definition.inputs:
        cli.console.print("\n  [bold]Inputs:[/bold]")
        for name, spec in definition.inputs.items():
            required = "required" if spec.get("required") else "optional"
            cli.console.print(f"    {safe(str(name))} ({safe(str(spec.get('type', 'string')))}) - {required}")

    cli.console.print(f"\n  [bold]Steps ({len(definition.steps)}):[/bold]")
    for step in definition.steps:
        kind = step.get("type", "command")
        cli.console.print(f"    {safe(step['id'])} \\[{safe(kind)}]")
        if kind == "flow":
            from ._flow import flow_scenarios

            table = flow_scenarios(step)
            rows = (table or {}).get("rows") if isinstance(table, dict) else None
            if isinstance(rows, list) and rows:
                cli.console.print(f"\n  [bold]Scenarios ({len(rows)}):[/bold]")
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    row_id = safe(str(row.get("id", "?")))
                    match = ", ".join(safe(str(m)) for m in (row.get("match") or []))
                    analysis = row.get("analysis") or {}
                    op = safe(str(analysis.get("command", "")))
                    mode = safe(str(analysis.get("mode", "")))
                    call = f"{op} / {mode}" if op and mode else op or "—"
                    before = safe(str(row.get("before_planning") or row.get("summary") or ""))
                    cli.console.print(
                        f"    {row_id} \\[{match}] -> {call}"
                        + (f" ({before})" if before else "")
                    )
            states = step.get("states")
            if isinstance(states, dict) and states:
                cli.console.print(f"\n  [bold]States ({len(states)}):[/bold]")
                for state_id, state_cfg in states.items():
                    skind = state_cfg.get("type", "command") if isinstance(state_cfg, dict) else "?"
                    cli.console.print(f"    {safe(str(state_id))} \\[{safe(str(skind))}]")
