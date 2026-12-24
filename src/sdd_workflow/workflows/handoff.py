"""Harness execution protocol: step requests and recorded outcomes.

A ``command`` or ``prompt`` step pauses the run with a request that a Harness executes with
its own capabilities, then reports back through ``workflow complete``. The
request is stored in the paused step's result (``output.request``), so the
run's checkpoint is the only source of truth for what is pending.
"""

from __future__ import annotations

import json
import re
import stat
import uuid
from copy import deepcopy
from io import StringIO
from pathlib import Path
from typing import Any

from ..file_helper import FileHelper, FileHelperError
from .base import StepContext, StepResult, StepStatus
from .composition import require_json

#: Structured inline token accepted for Harness native Role invocation provenance.
ROLE_EVIDENCE_TOKEN_RE = re.compile(
    r"^(?:harness:(?:codex|agy|codebuddy|copilot)|native):(?P<role>[a-z0-9-]+):(?P<request_id>[^:\s]+)(?::(?P<session>[^:\s]+))?$"
)

#: Private config key the executor uses to hand a step its handoff state.
HANDOFF_KEY = "__handoff__"

#: Step types that hand work to the Harness.
HANDOFF_STEP_TYPES = frozenset({"command", "prompt"})

REMOVED_DEFAULTS = frozenset({"integration", "model", "options", "reasoning_effort", "context_size"})
REMOVED_STEP_FIELDS = REMOVED_DEFAULTS | {
    "integration_args", "integration_options", "capture", "capture_max_bytes", "timeout",
}

OUTCOME_STATUSES = ("completed", "failed")

#: Valid domain outcome codes: uppercase identifiers, excluding routing verbs.
DOMAIN_OUTCOME_PATTERN = re.compile(r"^(?!(?:CALL|INVOKE|GOTO|RUN)_)[A-Z][A-Z0-9_]*$")
_ROUTING_OUTCOME_PREFIX = re.compile(r"^(?:CALL|INVOKE|GOTO|RUN)_")

#: Keys forbidden anywhere inside a domain result object to prevent prompt-owned routing.
FORBIDDEN_ROUTING_KEYS = frozenset(
    {
        "next_skill",
        "next_command",
        "next_step",
        "next_role",
        "target_role",
        "dispatch",
        "invoke",
        "target_skill",
    }
)

#: Upper bound for an ``--output-file`` recorded into run state.
MAX_OUTPUT_BYTES = 1024 * 1024


class HandoffError(ValueError):
    """A step outcome that cannot be applied to the run."""


def _validate_outcome_code(code: Any, *, source: str) -> str:
    if not isinstance(code, str) or not code.strip():
        raise HandoffError(f"{source} must declare a non-empty string 'outcome'.")
    if _ROUTING_OUTCOME_PREFIX.match(code):
        raise HandoffError(
            f"{source} outcome {code!r} encodes a routing command; "
            "report a factual domain state instead."
        )
    if not DOMAIN_OUTCOME_PATTERN.fullmatch(code):
        raise HandoffError(
            f"{source} outcome {code!r} must be an uppercase identifier (A-Z, 0-9, _)."
        )
    return code


def _reject_routing_keys(value: Any) -> None:
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            forbidden = FORBIDDEN_ROUTING_KEYS.intersection(current)
            if forbidden:
                names = ", ".join(repr(k) for k in sorted(forbidden))
                raise HandoffError(
                    f"Domain result must not contain routing directive field(s): {names}."
                )
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)


_HUMAN_DECISION_STATES = frozenset(
    {
        "NOT_REQUIRED",
        "PENDING",
        "APPROVED",
        "PARTIAL_APPROVED",
        "REJECTED",
        "REQUEST_CHANGES",
        "DEFERRED",
        "ABANDONED",
        "INVALIDATED",
    }
)
_SIDE_EFFECT_STATUSES = frozenset({"applied", "pending", "unknown", "verified"})
_REVISION_PATTERN = re.compile(r"^v[1-9][0-9]*$")


def _require_non_empty_str_list(value: Any, field: str) -> None:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise HandoffError(f"Domain result '{field}' must be a list of non-empty strings.")


def _require_non_empty_str(value: Any, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise HandoffError(f"Domain result '{field}' must be a non-empty string.")


def _validate_shared_result_fields(parsed: dict[str, Any]) -> None:
    if "scope" in parsed:
        scope = parsed["scope"]
        if isinstance(scope, str):
            _require_non_empty_str(scope, "scope")
        elif isinstance(scope, dict):
            _require_non_empty_str(scope.get("object_id"), "scope.object_id")
            if "contract_revision" in scope and (
                not isinstance(scope["contract_revision"], str)
                or not _REVISION_PATTERN.fullmatch(scope["contract_revision"])
            ):
                raise HandoffError(
                    "Domain result 'scope.contract_revision' must match 'v<positive-int>'."
                )
            for key in ("included", "excluded"):
                if key in scope:
                    _require_non_empty_str_list(scope[key], f"scope.{key}")
        else:
            raise HandoffError(
                "Domain result 'scope' must be a non-empty string or scope object."
            )

    for key in ("evidence_refs", "remaining_items"):
        if key in parsed:
            _require_non_empty_str_list(parsed[key], key)

    if "blockers" in parsed:
        blockers = parsed["blockers"]
        if not isinstance(blockers, list):
            raise HandoffError("Domain result 'blockers' must be a list.")
        for idx, item in enumerate(blockers):
            if isinstance(item, str):
                _require_non_empty_str(item, f"blockers[{idx}]")
            elif isinstance(item, dict):
                _require_non_empty_str(item.get("summary"), f"blockers[{idx}].summary")
                for str_key in ("code", "recovery_condition"):
                    if str_key in item:
                        _require_non_empty_str(item[str_key], f"blockers[{idx}].{str_key}")
                for list_key in ("affected_items", "missing_artifacts"):
                    if list_key in item:
                        _require_non_empty_str_list(
                            item[list_key], f"blockers[{idx}].{list_key}"
                        )
            else:
                raise HandoffError(
                    f"Domain result 'blockers[{idx}]' must be a non-empty string or object."
                )

    if "recovery_refs" in parsed:
        refs = parsed["recovery_refs"]
        if not isinstance(refs, dict):
            raise HandoffError("Domain result 'recovery_refs' must be a JSON object.")
        for str_key in ("contract_ref", "idempotency_key"):
            if str_key in refs:
                _require_non_empty_str(refs[str_key], f"recovery_refs.{str_key}")
        for list_key in ("checkpoint_artifacts", "external_side_effects"):
            if list_key in refs:
                _require_non_empty_str_list(refs[list_key], f"recovery_refs.{list_key}")

    if "progress" in parsed:
        progress = parsed["progress"]
        if not isinstance(progress, dict):
            raise HandoffError("Domain result 'progress' must be a JSON object.")
        if "fingerprint" in progress:
            _require_non_empty_str(progress["fingerprint"], "progress.fingerprint")
        for count_key in ("completed_count", "remaining_count", "gap_count"):
            if count_key in progress:
                count = progress[count_key]
                if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                    raise HandoffError(
                        f"Domain result 'progress.{count_key}' must be a non-negative integer."
                    )
        for list_key in ("new_evidence_ids", "decision_ids"):
            if list_key in progress:
                _require_non_empty_str_list(progress[list_key], f"progress.{list_key}")

    if "budget" in parsed:
        budget = parsed["budget"]
        if not isinstance(budget, dict):
            raise HandoffError("Domain result 'budget' must be a JSON object.")
        if "used_attempts" in budget:
            val = budget["used_attempts"]
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise HandoffError(
                    "Domain result 'budget.used_attempts' must be a non-negative integer."
                )
        if "max_attempts" in budget:
            val = budget["max_attempts"]
            if isinstance(val, bool) or not isinstance(val, int) or val < 1:
                raise HandoffError(
                    "Domain result 'budget.max_attempts' must be an integer >= 1."
                )
        if "elapsed_units" in budget:
            val = budget["elapsed_units"]
            if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0:
                raise HandoffError(
                    "Domain result 'budget.elapsed_units' must be a non-negative number."
                )
        if "cost_note" in budget and not isinstance(budget["cost_note"], str):
            raise HandoffError("Domain result 'budget.cost_note' must be a string.")
        if "exhausted" in budget and not isinstance(budget["exhausted"], bool):
            raise HandoffError("Domain result 'budget.exhausted' must be a boolean.")

    if "side_effects" in parsed:
        effects = parsed["side_effects"]
        if not isinstance(effects, list):
            raise HandoffError("Domain result 'side_effects' must be a list.")
        for idx, item in enumerate(effects):
            if not isinstance(item, dict):
                raise HandoffError(
                    f"Domain result 'side_effects[{idx}]' must be a JSON object."
                )
            _require_non_empty_str(
                item.get("idempotency_key"), f"side_effects[{idx}].idempotency_key"
            )
            status = item.get("status")
            if not isinstance(status, str) or status not in _SIDE_EFFECT_STATUSES:
                raise HandoffError(
                    f"Domain result 'side_effects[{idx}].status' must be one of "
                    f"{', '.join(sorted(_SIDE_EFFECT_STATUSES))}."
                )
            for str_key in ("kind", "target", "verification_hint"):
                if str_key in item:
                    _require_non_empty_str(item[str_key], f"side_effects[{idx}].{str_key}")

    if "human_decision_state" in parsed:
        decision_state = parsed["human_decision_state"]
        if (
            not isinstance(decision_state, str)
            or decision_state not in _HUMAN_DECISION_STATES
        ):
            raise HandoffError(
                "Domain result 'human_decision_state' must be one of "
                f"{', '.join(sorted(_HUMAN_DECISION_STATES))}."
            )


def normalize_domain_result(
    raw: Any, *, strict: bool = True
) -> dict[str, Any] | None:
    """Validate and normalize a structured domain result object.

    When *strict* is ``False``, raw ``--output-file`` text is inspected: plain
    text, Markdown, or unrelated JSON values return ``None``, whereas a JSON
    object declaring ``"outcome"`` is validated under the domain-result rules
    so routing pollution or malformed outcome codes are still rejected.
    """
    if raw is None:
        return None
    parsed = raw
    if isinstance(raw, str):
        stripped = raw.lstrip()
        if not strict and not stripped.startswith("{"):
            return None
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            if not strict:
                return None
            raise HandoffError(f"Domain result is not valid JSON: {exc}") from exc
        if not strict and (not isinstance(parsed, dict) or "outcome" not in parsed):
            return None
    if not isinstance(parsed, dict):
        raise HandoffError("Domain result must be a JSON object.")
    try:
        require_json(parsed)
    except ValueError as exc:
        raise HandoffError(f"Domain result must be JSON-safe: {exc}") from exc
    _validate_outcome_code(parsed.get("outcome"), source="Domain result")
    _reject_routing_keys(parsed)
    _validate_shared_result_fields(parsed)
    return deepcopy(parsed)


def unsupported_step_fields(config: dict[str, Any]) -> list[str]:
    errors = [
        f"'{field}' is not supported; command and prompt execution belongs to the Harness"
        for field in sorted(REMOVED_STEP_FIELDS.intersection(config))
    ]
    if not isinstance(config.get("require_evidence", False), bool):
        errors.append("'require_evidence' must be a boolean")
    seen: set[str] = set()
    if "outcomes" in config:
        outcomes = config["outcomes"]
        if not isinstance(outcomes, list) or not outcomes:
            errors.append("'outcomes' must be a non-empty list of domain outcome codes")
        else:
            for item in outcomes:
                try:
                    code = _validate_outcome_code(item, source="Step 'outcomes'")
                except HandoffError as exc:
                    errors.append(str(exc))
                    continue
                if code in seen:
                    errors.append(f"Step 'outcomes' contains duplicate outcome {code!r}.")
                seen.add(code)
    if "evidence_optional_for" in config:
        optional = config["evidence_optional_for"]
        if config.get("require_evidence") is not True:
            errors.append("'evidence_optional_for' requires 'require_evidence: true'")
        if (not isinstance(optional, list) or not optional
                or not all(isinstance(code, str) and code in seen for code in optional)
                or len(set(optional)) != len(optional)):
            errors.append("'evidence_optional_for' must list distinct declared outcomes")
    if "max_attempts" in config:
        max_attempts = config["max_attempts"]
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
            errors.append("'max_attempts' must be an integer >= 1")
    if "require_role_evidence" in config and not isinstance(config["require_role_evidence"], bool):
        errors.append("'require_role_evidence' must be a boolean")
    return errors


def handoff_step(
    config: dict[str, Any],
    context: StepContext,
    *,
    kind: str,
    base_output: dict[str, Any],
    operation: str | None = None,
    role: str | None = None,
    mode: str | None = None,
    args: str | None = None,
    prompt: str | None = None,
    input_versions: dict[str, str] | None = None,
    authorization: Any = None,
    scope: Any = None,
    assignment: Any = None,
) -> StepResult:
    """Issue, reissue, or settle this step's request.

    The executor passes the step's previous request, its status, and any
    matching outcome under :data:`HANDOFF_KEY`. Without an outcome the step
    pauses with a request; a pending request is reissued unchanged so the
    Harness can keep its id across ``resume``. After a failed attempt a new
    request is issued with the next attempt number up to ``max_attempts``.
    """
    step_id = str(config.get("id", "?"))
    if context.inside_fan_out:
        return StepResult(
            status=StepStatus.FAILED,
            output={**base_output, "dispatched": False},
            error=(
                f"Step {step_id!r} cannot hand off to the Harness inside a fan-out template."
            ),
        )

    state = config.get(HANDOFF_KEY)
    state = state if isinstance(state, dict) else {}
    previous = state.get("request")
    previous = previous if isinstance(previous, dict) else None
    outcome = state.get("outcome")
    output = {**base_output, "dispatched": False, "handoff": True}

    if config.get("require_evidence") is True:
        output["require_evidence"] = True
        if isinstance(config.get("evidence_optional_for"), list):
            output["evidence_optional_for"] = list(config["evidence_optional_for"])
    if config.get("require_role_evidence") is True or (
        kind == "command"
        and config.get("require_role_evidence") is not False
        and isinstance(operation, str)
        and operation.startswith("sdd.")
        and config.get("require_evidence") is True
    ):
        output["require_role_evidence"] = True
    if isinstance(config.get("outcomes"), list) and config["outcomes"]:
        output["allowed_outcomes"] = list(config["outcomes"])

    if previous is not None and isinstance(outcome, dict):
        completed = outcome["status"] == "completed"
        error = outcome.get("error")
        if not completed and not error:
            error = f"Step {step_id!r} failed in the Harness."
        domain_result = outcome.get("result")
        if domain_result is None and outcome.get("output") is not None:
            domain_result = normalize_domain_result(outcome.get("output"), strict=False)
        output.update(
            request=previous,
            status=outcome["status"],
            output=outcome.get("output"),
            result=domain_result,
            evidence=list(outcome.get("evidence") or []),
            error=error,
            exit_code=0 if completed else 1,
        )
        if outcome.get("invoked_role") is not None:
            output["invoked_role"] = outcome["invoked_role"]
        if outcome.get("invoked_mode") is not None:
            output["invoked_mode"] = outcome["invoked_mode"]
        if outcome.get("role_evidence") is not None:
            output["role_evidence"] = outcome["role_evidence"]
        return StepResult(
            status=StepStatus.COMPLETED if completed else StepStatus.FAILED,
            output=output,
            error=None if completed else error,
        )

    request: dict[str, Any] = {
        "run_id": context.run_id,
        "step_id": str(state.get("step_id") or step_id),
        "kind": kind,
    }
    if kind == "prompt":
        request["prompt"] = prompt or ""
    else:
        resolved_op = operation or ""
        if resolved_op.startswith("sdd.") and not (isinstance(role, str) and role.strip()):
            return StepResult(
                status=StepStatus.FAILED,
                output={**base_output, "dispatched": False},
                error=(
                    f"Step {step_id!r}: operation {resolved_op!r} is missing its authoritative mapped Role."
                ),
            )
        resolved_role = role.strip() if isinstance(role, str) and role.strip() else resolved_op.replace(".", "-")
        request["operation"] = resolved_op
        request["role"] = resolved_role
        if mode is not None:
            request["mode"] = mode
        request["args"] = args or ""

    for field_name, field_value in (
        ("input_versions", input_versions),
        ("authorization", authorization),
        ("scope", scope),
        ("assignment", assignment),
    ):
        if field_value is not None and field_value != {} and field_value != "" and field_value != []:
            try:
                require_json(field_value)
            except ValueError as exc:
                return StepResult(
                    status=StepStatus.FAILED,
                    output={**base_output, "dispatched": False},
                    error=f"Step {step_id!r}: binding field {field_name!r} must be JSON-safe: {exc}",
                )
            request[field_name] = deepcopy(field_value)

    max_attempts = config.get("max_attempts")
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
        max_attempts = None

    if previous is not None and state.get("previous_status") == "paused":
        attempt = previous.get("attempt", 1)
        if _same_work(previous, request):
            output["request"] = previous
            return StepResult(status=StepStatus.PAUSED, output=output)
    elif previous is not None:
        attempt = previous.get("attempt", 0) + 1
    else:
        attempt = 1
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        attempt = 1

    if max_attempts is not None and attempt > max_attempts:
        return StepResult(
            status=StepStatus.FAILED,
            output={
                **output,
                "request": previous,
                "budget": {
                    "used_attempts": attempt - 1,
                    "max_attempts": max_attempts,
                    "exhausted": True,
                },
            },
            error=(
                f"Step {step_id!r} exhausted retry budget "
                f"(used_attempts={attempt - 1}, max_attempts={max_attempts})."
            ),
        )

    issued = {
        "request_id": str(uuid.uuid4()),
        **request,
        "attempt": attempt,
    }
    if max_attempts is not None:
        issued["max_attempts"] = max_attempts
    output["request"] = issued
    return StepResult(status=StepStatus.PAUSED, output=output)


def _same_work(previous: dict[str, Any], request: dict[str, Any]) -> bool:
    for key in (
        "run_id",
        "step_id",
        "kind",
        "operation",
        "role",
        "mode",
        "args",
        "prompt",
        "input_versions",
        "authorization",
        "scope",
        "assignment",
    ):
        if previous.get(key) != request.get(key):
            return False
    return True


def handoff_state(
    node: dict[str, Any], step_id: str, outcome: dict[str, Any] | None
) -> tuple[dict[str, Any], bool]:
    """Build the handoff state for a step about to execute.

    Returns the state and whether *outcome* was consumed by this step.
    """
    result = node.get("result")
    result = result if isinstance(result, dict) else {}
    output = result.get("output")
    previous = output.get("request") if isinstance(output, dict) else None
    previous = previous if isinstance(previous, dict) else None
    state: dict[str, Any] = {
        "step_id": step_id,
        "request": previous,
        "previous_status": result.get("status"),
    }
    consumed = (
        outcome is not None
        and previous is not None
        and result.get("status") == "paused"
        and previous.get("request_id") == outcome.get("request_id")
    )
    if consumed:
        state["outcome"] = outcome
    return state, consumed


def _pending_request_node(
    state: Any, *, allow_orphaned_running: bool = False
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Return ``(node, request)`` for the run's single pending step request."""
    recovery = getattr(state, "recovery", None)
    if isinstance(recovery, dict) and recovery.get("status") == "verification_required":
        return None
    status = getattr(state.status, "value", state.status)
    if status != "paused" and not (allow_orphaned_running and status == "running"):
        return None
    execution = getattr(state, "execution", None)
    if not execution:
        return None
    from ._execution import active_step

    active = active_step(execution)
    if active is None:
        return None
    _, node, _ = active
    result = node.get("result")
    if not isinstance(result, dict) or result.get("status") != "paused":
        return None
    output = result.get("output")
    request = output.get("request") if isinstance(output, dict) else None
    if isinstance(request, dict) and isinstance(request.get("request_id"), str):
        return node, request
    return None


def pending_request(
    state: Any, *, allow_orphaned_running: bool = False
) -> dict[str, Any] | None:
    """The run's single pending step request, if it is paused on one."""
    pending = _pending_request_node(
        state, allow_orphaned_running=allow_orphaned_running
    )
    return pending[1] if pending is not None else None


def build_outcome(
    request_id: str,
    status: str,
    *,
    output: str | None = None,
    result: dict[str, Any] | str | None = None,
    evidence: list[str] | tuple[str, ...] = (),
    error: str | None = None,
    invoked_role: str | None = None,
    invoked_mode: str | None = None,
    role_evidence: str | None = None,
) -> dict[str, Any]:
    """Validate and normalize a Harness outcome."""
    if not isinstance(request_id, str) or not request_id.strip():
        raise HandoffError("A request id is required.")
    if status not in OUTCOME_STATUSES:
        raise HandoffError(
            f"Invalid status {status!r}: expected one of {', '.join(OUTCOME_STATUSES)}."
        )
    paths: list[str] = []
    for item in evidence:
        if not isinstance(item, str) or not item.strip():
            raise HandoffError("Evidence paths must be non-empty strings.")
        paths.append(item)
    if output is not None and not isinstance(output, str):
        raise HandoffError("Output must be text.")
    if error is not None and not isinstance(error, str):
        raise HandoffError("Error must be text.")
    for label, value in (
        ("--role", invoked_role),
        ("--mode", invoked_mode),
        ("--role-evidence", role_evidence),
    ):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise HandoffError(f"{label} must be a non-empty string.")
    normalized_result = (
        normalize_domain_result(result, strict=True)
        if result is not None
        else normalize_domain_result(output, strict=False)
    )
    payload: dict[str, Any] = {
        "request_id": request_id,
        "status": status,
        "output": output,
        "evidence": paths,
        "error": error or None,
    }
    if normalized_result is not None:
        payload["result"] = normalized_result
    if invoked_role is not None:
        payload["invoked_role"] = invoked_role.strip()
    if invoked_mode is not None:
        payload["invoked_mode"] = invoked_mode.strip()
    if role_evidence is not None:
        payload["role_evidence"] = role_evidence.strip()
    return payload


def read_output_file(path: Path) -> str:
    """Read a Harness output file as UTF-8 text within the size limit."""
    try:
        with FileHelper(path.parent) as files, files.open_read(path.name) as stream:
            payload = stream.read(MAX_OUTPUT_BYTES + 1)
        if len(payload) > MAX_OUTPUT_BYTES:
            raise HandoffError(
                f"Output file {path} exceeds the limit of {MAX_OUTPUT_BYTES} bytes."
            )
        return StringIO(payload.decode("utf-8"), newline=None).read()
    except FileNotFoundError as exc:
        raise HandoffError(f"Output file not found: {path}") from exc
    except UnicodeDecodeError as exc:
        raise HandoffError(f"Output file {path} is not UTF-8 text.") from exc
    except (OSError, FileHelperError) as exc:
        raise HandoffError(f"Cannot read output file {path}: {exc}") from exc


def _validate_role_evidence(
    role_evidence: str,
    *,
    expected_role: str,
    expected_mode: str | None,
    request: dict[str, Any],
    project_root: Path | None,
) -> None:
    """Validate structured Harness native Role invocation provenance."""
    token = role_evidence.strip()
    if token.endswith(".json"):
        if project_root is None:
            raise HandoffError(
                f"Cannot verify JSON --role-evidence receipt {token!r} without a project root."
            )
        rel = Path(token)
        if rel.is_absolute() or ".." in rel.parts:
            raise HandoffError(
                f"Role evidence receipt path {token!r} must be a canonical project-relative path."
            )
        try:
            with FileHelper(project_root) as files:
                st = files.stat(rel)
                if not stat.S_ISREG(st.st_mode):
                    raise HandoffError(f"Role evidence receipt {token!r} is not a regular file.")
                receipt_raw = files.read_bytes(rel).decode("utf-8")
        except HandoffError:
            raise
        except (FileNotFoundError, FileHelperError, OSError, UnicodeDecodeError) as exc:
            raise HandoffError(f"Cannot read role evidence receipt {token!r}: {exc}") from exc
        try:
            receipt = json.loads(receipt_raw)
        except json.JSONDecodeError as exc:
            raise HandoffError(f"Role evidence receipt {token!r} is not valid JSON: {exc}") from exc
        if not isinstance(receipt, dict):
            raise HandoffError(f"Role evidence receipt {token!r} must be a JSON object.")
        if receipt.get("run_id") != request.get("run_id"):
            raise HandoffError(
                f"Role evidence receipt {token!r} run_id mismatch: got {receipt.get('run_id')!r}, "
                f"expected {request.get('run_id')!r}."
            )
        if receipt.get("request_id") != request.get("request_id"):
            raise HandoffError(
                f"Role evidence receipt {token!r} request_id mismatch: got {receipt.get('request_id')!r}, "
                f"expected {request.get('request_id')!r}."
            )
        if receipt.get("role") != expected_role:
            raise HandoffError(
                f"Role evidence receipt {token!r} role mismatch: got {receipt.get('role')!r}, "
                f"expected {expected_role!r}."
            )
        if expected_mode is not None and receipt.get("mode") != expected_mode:
            raise HandoffError(
                f"Role evidence receipt {token!r} mode mismatch: got {receipt.get('mode')!r}, "
                f"expected {expected_mode!r}."
            )
        harness = receipt.get("harness")
        if not isinstance(harness, str) or not harness.strip():
            raise HandoffError(
                f"Role evidence receipt {token!r} must declare a non-empty 'harness' string."
            )
        session = receipt.get("session_id") or receipt.get("invocation_id")
        if not isinstance(session, str) or not session.strip():
            raise HandoffError(
                f"Role evidence receipt {token!r} must declare a non-empty 'session_id' or 'invocation_id'."
            )
        return

    match = ROLE_EVIDENCE_TOKEN_RE.fullmatch(token)
    if match is None:
        raise HandoffError(
            f"Invalid --role-evidence {token!r}: expected "
            "'harness:<codex|agy|codebuddy|copilot>:<role>:<request_id>:<session_id>' "
            "(or 'native:<role>:<request_id>[:<session_id>]') or a project-relative JSON receipt path."
        )
    if match.group("role") != expected_role:
        raise HandoffError(
            f"--role-evidence {token!r} references role {match.group('role')!r}, "
            f"expected {expected_role!r}."
        )
    if match.group("request_id") != request.get("request_id"):
        raise HandoffError(
            f"--role-evidence {token!r} is bound to request_id {match.group('request_id')!r}, "
            f"expected {request.get('request_id')!r}."
        )


def _verify_evidence_files(project_root: Path, evidence_paths: list[str]) -> None:
    """Verify every required evidence path exists as a regular file inside project_root."""
    try:
        with FileHelper(project_root) as files:
            for item in evidence_paths:
                rel = Path(item)
                if rel.is_absolute() or bool(rel.anchor) or ".." in rel.parts:
                    raise HandoffError(
                        f"Evidence path {item!r} must be a canonical project-relative file path."
                    )
                try:
                    st = files.stat(rel)
                except FileNotFoundError as exc:
                    raise HandoffError(f"Evidence file does not exist: {item!r}.") from exc
                except FileHelperError as exc:
                    raise HandoffError(f"Invalid evidence file {item!r}: {exc}") from exc
                if not stat.S_ISREG(st.st_mode):
                    raise HandoffError(f"Evidence path {item!r} is not a regular file.")
    except HandoffError:
        raise
    except (OSError, FileHelperError) as exc:
        raise HandoffError(f"Cannot verify evidence files under {project_root}: {exc}") from exc


def check_outcome(
    state: Any,
    outcome: dict[str, Any],
    *,
    allow_orphaned_running: bool = False,
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Return the pending request *outcome* settles, or raise ``HandoffError``."""
    status = getattr(state.status, "value", state.status)
    if status != "paused" and not (allow_orphaned_running and status == "running"):
        raise HandoffError(
            f"Run {state.run_id!r} is {status}; it has no pending step request."
        )
    pending = _pending_request_node(
        state, allow_orphaned_running=allow_orphaned_running
    )
    if pending is None:
        raise HandoffError(f"Run {state.run_id!r} has no pending step request.")
    node, request = pending
    if request["request_id"] != outcome["request_id"]:
        raise HandoffError(
            f"Request {outcome['request_id']!r} is not the pending request of run "
            f"{state.run_id!r}; the pending request is {request['request_id']!r}."
        )

    expected_role = request.get("role")
    expected_mode = request.get("mode")
    invoked_role = outcome.get("invoked_role")
    invoked_mode = outcome.get("invoked_mode")
    step_output = node["result"]["output"]

    if request.get("kind") == "command":
        if invoked_role is not None and invoked_role != expected_role:
            raise HandoffError(
                f"Role mismatch for step {request['step_id']!r}: received --role {invoked_role!r}, "
                f"expected {expected_role!r} for operation {request.get('operation')!r}."
            )
        if invoked_mode is not None:
            if expected_mode is None or invoked_mode != expected_mode:
                raise HandoffError(
                    f"Mode mismatch for step {request['step_id']!r}: received --mode {invoked_mode!r}, "
                    f"expected {expected_mode!r} for operation {request.get('operation')!r}."
                )
        if step_output.get("require_role_evidence"):
            if invoked_role != expected_role:
                raise HandoffError(
                    f"Step {request['step_id']!r} requires --role {expected_role!r} matching the mapped native Role."
                )
            if expected_mode is not None and invoked_mode != expected_mode:
                raise HandoffError(
                    f"Step {request['step_id']!r} requires --mode {expected_mode!r} matching the requested operation mode."
                )
            role_ev = outcome.get("role_evidence")
            if outcome["status"] == "completed" and not role_ev:
                raise HandoffError(
                    f"Step {request['step_id']!r} requires --role-evidence from the Harness native Role invocation."
                )
            if role_ev:
                _validate_role_evidence(
                    str(role_ev),
                    expected_role=str(expected_role),
                    expected_mode=None if expected_mode is None else str(expected_mode),
                    request=request,
                    project_root=project_root,
                )

    if outcome["status"] == "completed":
        allowed = step_output.get("allowed_outcomes")
        code = None
        if isinstance(allowed, list) and allowed:
            domain_result = outcome.get("result")
            if domain_result is None and outcome.get("output") is not None:
                domain_result = normalize_domain_result(outcome.get("output"), strict=False)
            code = domain_result.get("outcome") if isinstance(domain_result, dict) else None
            if code is None:
                raise HandoffError(
                    f"Step {request['step_id']!r} requires a structured domain result "
                    f"with 'outcome' in {', '.join(allowed)}."
                )
            if code not in allowed:
                raise HandoffError(
                    f"Domain outcome {code!r} is not allowed for step "
                    f"{request['step_id']!r}; expected one of {', '.join(allowed)}."
                )
        exemptions = step_output.get("evidence_optional_for", ())
        evidence_list = list(outcome.get("evidence") or ())
        if step_output.get("require_evidence"):
            if not evidence_list and code not in exemptions:
                raise HandoffError("This request requires --evidence for successful completion.")
            if evidence_list and project_root is not None:
                _verify_evidence_files(project_root, evidence_list)
    return request
