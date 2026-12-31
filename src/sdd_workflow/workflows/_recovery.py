"""Orphaned running-state inspection and recovery helpers."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .engine import RunState

SIDE_EFFECT_FREE_STEP_TYPES = frozenset(
    {
        "command",
        "prompt",
        "gate",
        "validate",
        "if",
        "switch",
        "while",
        "do-while",
        "fan-out",
        "fan-in",
        "workflow",
        "flow",
    }
)
RECOVERY_OPTIONS = ("retry", "abort")
_RECOVERY_STATUSES = frozenset({"verification_required", "aborted"})


def run_lock_relpath(run_id: str) -> Path:
    """Return the project-relative lock path shared by execute/resume/probes."""
    return Path(".sdd", "workflows", f".{run_id}.lock")


def is_run_active(project_root: Path, run_id: str) -> bool:
    """Return True if another executor currently holds *run_id*'s OS lock."""
    from ..file_helper import FileHelper

    with FileHelper(project_root) as files:
        if not files.directory_exists(".sdd/workflows"):
            return False
        return files.is_exclusively_locked(run_lock_relpath(run_id))


@dataclass(frozen=True)
class OrphanedRunAssessment:
    """Deterministic classification of an unlocked ``running`` checkpoint."""

    kind: str
    reason: str
    ambiguous_steps: list[dict[str, Any]] = field(default_factory=list)
    request: dict[str, Any] | None = None
    gate: dict[str, Any] | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "status": (
                "verification_required"
                if self.kind == "verification_required"
                else self.kind
            ),
            "reason": self.reason,
        }
        if self.ambiguous_steps:
            payload["ambiguous_steps"] = list(self.ambiguous_steps)
        if self.error is not None:
            payload["error"] = self.error
        return payload


def assess_orphaned_run(state: RunState) -> OrphanedRunAssessment:
    """Classify an orphaned ``running`` checkpoint without modifying state."""
    from ._commands import _extract_gate_from_execution
    from ._execution import active_step, walk_execution
    from .handoff import pending_request

    execution = state.execution
    if execution is None:
        return OrphanedRunAssessment(
            kind="resume_safe",
            reason="interrupted_before_execution",
        )

    ambiguous: list[dict[str, Any]] = []
    for config, node, path, step_id in walk_execution(
        execution["sequence"], skip_done=True
    ):
        kind = config.get("type", "command")
        if (
            node.get("active") is True
            and node["phase"] in {"ready", "blocked"}
            and kind not in SIDE_EFFECT_FREE_STEP_TYPES
        ):
            ambiguous.append(
                {
                    "step_id": step_id,
                    "path": list(path),
                    "type": kind,
                    "phase": node["phase"],
                }
            )
    if ambiguous:
        return OrphanedRunAssessment(
            kind="verification_required",
            reason="ambiguous_side_effects",
            ambiguous_steps=ambiguous,
        )

    active = active_step(execution)
    if active is None:
        return OrphanedRunAssessment(
            kind="finalize_completed",
            reason="interrupted_after_last_step",
        )

    _, node, _ = active
    result = node.get("result")
    if node["phase"] == "blocked" and isinstance(result, dict):
        if result.get("status") == "paused":
            request = pending_request(state, allow_orphaned_running=True)
            if request is not None:
                return OrphanedRunAssessment(
                    kind="pending_request",
                    reason="interrupted_with_pending_request",
                    request=request,
                )
            gate = _extract_gate_from_execution(state)
            if gate is not None:
                return OrphanedRunAssessment(
                    kind="pending_gate",
                    reason="interrupted_with_pending_gate",
                    gate=gate,
                )
        elif node.get("outcome") == "aborted":
            return OrphanedRunAssessment(
                kind="finalize_aborted",
                reason="interrupted_after_abort",
                error=node.get("error"),
            )
        elif node.get("outcome") == "failed":
            return OrphanedRunAssessment(
                kind="resume_safe",
                reason="interrupted_after_failure",
                error=node.get("error"),
            )

    return OrphanedRunAssessment(
        kind="resume_safe",
        reason="interrupted_between_steps",
    )


def clear_stale_active_flags(execution: dict[str, Any] | None) -> None:
    """Clear orphaned ``active`` markers after acquiring the exclusive run lock."""
    if execution is None:
        return
    from ._execution import walk_execution

    for _, node, _, _ in walk_execution(execution["sequence"], skip_done=True):
        if node.get("active") is True:
            node["active"] = False


def build_recovery_gate(
    run_id: str, ambiguous_steps: list[dict[str, Any]]
) -> dict[str, Any]:
    """Construct the persisted recovery verification gate record."""
    step_id = ambiguous_steps[0]["step_id"]
    names = ", ".join(item["step_id"] for item in ambiguous_steps)
    return {
        "gate_id": f"recovery-{uuid.uuid4()}",
        "status": "verification_required",
        "reason": "ambiguous_side_effects",
        "step_id": step_id,
        "ambiguous_steps": list(ambiguous_steps),
        "options": list(RECOVERY_OPTIONS),
        "choice": None,
        "message": (
            f"Run {run_id!r} stopped unexpectedly while step(s) [{names}] were running "
            "with possibly incomplete side effects. Verify external state, then choose "
            "'retry' to re-run the interrupted step or 'abort' to stop."
        ),
    }


def validate_recovery_state(recovery: Any) -> dict[str, Any] | None:
    """Validate optional persisted ``recovery`` state from ``state.json``."""
    if recovery is None:
        return None
    if not isinstance(recovery, dict):
        raise ValueError("Invalid run state: 'recovery' must be a JSON object")
    if recovery.get("status") not in _RECOVERY_STATUSES:
        raise ValueError("Invalid run state: 'recovery.status' is invalid")
    for key in ("gate_id", "step_id", "message"):
        val = recovery.get(key)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(
                f"Invalid run state: 'recovery.{key}' must be a non-empty string"
            )
    options = recovery.get("options")
    if (
        not isinstance(options, list)
        or not options
        or not all(isinstance(opt, str) for opt in options)
    ):
        raise ValueError(
            "Invalid run state: 'recovery.options' must be a non-empty list of strings"
        )
    ambiguous_steps = recovery.get("ambiguous_steps")
    if not isinstance(ambiguous_steps, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("step_id"), str)
        and isinstance(item.get("type"), str)
        and isinstance(item.get("phase"), str)
        for item in ambiguous_steps
    ):
        raise ValueError(
            "Invalid run state: 'recovery.ambiguous_steps' must describe interrupted steps"
        )
    return dict(recovery)
