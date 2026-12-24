"""Command handler for ``sdd workflow next``."""

from __future__ import annotations

from typing import Any

from . import _commands as cli


def next_action(state: Any) -> dict[str, Any]:
    """What a Harness must do next to advance *state*."""
    from ._recovery import assess_orphaned_run, is_run_active
    from .engine import is_resumable_checkpoint, legacy_checkpoint_error
    from .handoff import pending_request

    status = state.status.value
    action: dict[str, Any] = {"run_id": state.run_id, "status": status}
    if status == "completed":
        action["type"] = "done"
        return action
    if not is_resumable_checkpoint(state):
        action.update(type="none", legacy=True, error=legacy_checkpoint_error(state))
        return action
    request = pending_request(state)
    if request is not None:
        action.update(type="request", request=request)
        return action
    gate = cli._gate_outcome(state) if status == "paused" else None
    if gate is not None:
        action.update(type="gate", gate=gate)
        recovery = getattr(state, "recovery", None)
        if recovery is not None:
            action["recovery"] = recovery
    elif status == "running" and not is_run_active(state.project_root, state.run_id):
        assessment = assess_orphaned_run(state)
        action["orphaned"] = True
        action["recovery"] = assessment.to_dict()
        if assessment.kind == "pending_request" and assessment.request is not None:
            action.update(type="request", request=assessment.request)
        elif assessment.kind == "pending_gate" and assessment.gate is not None:
            action.update(type="gate", gate=assessment.gate)
        else:
            action["type"] = "resume"
            if assessment.error is not None:
                action["error"] = assessment.error
    elif status in ("paused", "failed"):
        action["type"] = "resume"
        error = cli._failed_step_error(state)
        if error is not None:
            action["error"] = error
    elif status == "completed":
        action["type"] = "done"
    else:
        action["type"] = "none"
        error = cli._failed_step_error(state)
        if error is not None:
            action["error"] = error
    return action


@cli.workflow_app.command("next")
def workflow_next(
    run_id: str = cli.typer.Argument(..., help="Run ID to inspect"),
    json_output: bool = cli.typer.Option(
        False,
        "--json",
        help="Emit the next action as a single JSON object instead of formatted text.",
    ),
):
    """Show the next action needed to advance a workflow run."""
    project_root = cli._require_specify_project()
    err = cli._error_console(json_output)
    try:
        state = cli._load_run_state(run_id, project_root)
        from .base import RunStatus
        from .engine import assert_resumable_checkpoint

        if state.status != RunStatus.COMPLETED:
            assert_resumable_checkpoint(state)
    except ValueError as exc:
        err.print(f"[red]Error:[/red] {cli._escape_markup(str(exc))}")
        raise cli.typer.Exit(1)

    action = next_action(state)
    if json_output:
        cli._emit_workflow_json(action)
        return

    kind = action["type"]
    rid = cli._escape_markup(state.run_id)
    if kind == "request":
        from ._command_resume_flow import print_pending_request

        if action.get("orphaned"):
            cli.console.print(f"Run {rid} appears orphaned (no active executor).")
        print_pending_request(state, request=action["request"])
        request = action["request"]
        if request.get("kind") == "prompt":
            cli.console.print(f"\n{cli._escape_markup(str(request.get('prompt', '')))}")
        elif request.get("args"):
            cli.console.print(f"Arguments: {cli._escape_markup(str(request['args']))}")
    elif kind == "gate":
        gate = action["gate"]
        if action.get("orphaned"):
            cli.console.print(f"Run {rid} appears orphaned (no active executor).")
        cli.console.print(
            f"Run {rid} is waiting at gate "
            f"[cyan]{cli._escape_markup(str(gate['step_id']))}[/cyan]: "
            f"{cli._escape_markup(str(gate.get('message') or ''))}"
        )
        if gate.get("options"):
            options = ", ".join(cli._escape_markup(o) for o in gate["options"])
            cli.console.print(f"Options: {options}")
        if gate_id := gate.get("gate_id"):
            response = f"--gate-response {cli._escape_markup(gate_id)}=<choice>"
            if gate.get("require_provenance"):
                from .step.gate import default_gate_trust_anchor

                if gate.get("trust_anchor_configured") is False:
                    anchor = cli._escape_markup(str(default_gate_trust_anchor()))
                    cli.console.print(
                        f"[yellow]Trust anchor not configured at {anchor}[/yellow]: "
                        "configure trusted human/Harness signers outside the project root before resuming."
                    )
                cli.console.print(
                    "Attest out-of-band: [cyan]workflow attest "
                    f"{rid} --gate {cli._escape_markup(gate_id)} --choice <choice> "
                    "--signer <principal> --key <external-ssh-key> --output <attestation.json>[/cyan]"
                )
                response += " --gate-source <attestation.json>"
        else:
            response = "--input <name>=<choice>"
        cli.console.print(f"Decide with: [cyan]workflow resume {rid} {response}[/cyan]")
    elif kind == "resume":
        if action.get("orphaned"):
            cli.console.print(f"Run {rid} appears orphaned (no active executor).")
            recovery = action.get("recovery") or {}
            if recovery.get("status") == "verification_required":
                cli.console.print(
                    "Interrupted step has ambiguous side effects; recovery verification required."
                )
        if action.get("error"):
            cli.console.print(f"[red]Error:[/red] {cli._escape_markup(action['error'])}")
        cli.console.print(f"Continue with: [cyan]workflow resume {rid}[/cyan]")
    elif kind == "done":
        cli.console.print(f"Run {rid} is completed.")
    else:
        cli.console.print(f"Run {rid} is {cli._escape_markup(action['status'])}.")
