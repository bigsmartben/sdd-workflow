"""Restricted built-in validate step — allowlisted read-only contract checks.

Runs deterministic contract validations directly from the packaged Core
``contract_check.py`` without spawning a shell, resolving arbitrary script
paths, or accepting dynamic check names.
"""

from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path
from types import ModuleType
from typing import Any

from specify_cli.file_helper import FileHelper, FileHelperError
from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

#: Static allowlist mapping check name -> allowed input keys.
ALLOWED_CHECKS: dict[str, frozenset[str]] = {
    "engineering_governance": frozenset({"compare", "expected_fingerprint"}),
    "deliver_exit": frozenset(
        {"authorization", "deliverable", "converge", "handoff", "handoff_evidence"}
    ),
    "accept_repair_exit": frozenset(
        {
            "prepare",
            "fix_auth",
            "fix_auth_request_id",
            "expanded_auth",
            "verify",
            "verify_evidence",
            "verify_request_id",
            "reverify",
            "reverify_evidence",
            "reverify_prompt",
        }
    ),
    "accept_exit": frozenset(
        {
            "prepare",
            "feedback_choice",
            "signoff_choice",
            "fix_auth",
            "fix_auth_request_id",
            "expanded_auth",
            "round",
            "record_signoff",
            "closeout",
            "closeout_evidence",
            "engineering_exit_state",
            "engineering_exit_path",
        }
    ),
}

#: Fields explicitly forbidden on ``type: validate`` steps to prevent arbitrary execution.
FORBIDDEN_FIELDS: frozenset[str] = frozenset(
    {"run", "command", "cmd", "script", "shell", "eval", "exec", "path", "code", "env"}
)

_LOADER_LOCK = threading.Lock()
_LOADED_MODULE: tuple[Path, ModuleType] | None = None


def _load_contract_check() -> ModuleType:
    """Load the packaged Core ``contract_check.py`` once per Core asset location."""
    global _LOADED_MODULE
    from specify_cli.core.install import locate_core_assets

    script_dir = locate_core_assets().scripts / "python"
    script_path = script_dir / "contract_check.py"
    with _LOADER_LOCK:
        if _LOADED_MODULE is not None and _LOADED_MODULE[0] == script_path:
            return _LOADED_MODULE[1]
        spec = importlib.util.spec_from_file_location(
            "_speckit_core_contract_check", script_path
        )
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load packaged contract_check.py from {script_path}")
        module = importlib.util.module_from_spec(spec)
        added_path = str(script_dir)
        inserted = added_path not in sys.path
        if inserted:
            sys.path.insert(0, added_path)
        try:
            spec.loader.exec_module(module)
        finally:
            if inserted and added_path in sys.path:
                sys.path.remove(added_path)
        _LOADED_MODULE = (script_path, module)
        return module


def _dispatch_check(
    module: ModuleType,
    check_name: str,
    project_root: Path,
    resolved_inputs: dict[str, Any],
) -> dict[str, Any]:
    if check_name == "engineering_governance":
        compare = resolved_inputs.get("compare", False)
        if not isinstance(compare, bool):
            raise ValueError("'compare' must be a boolean.")
        expected: str | None = None
        if compare:
            raw_expected = resolved_inputs.get("expected_fingerprint")
            if not isinstance(raw_expected, str) or not module.DIGEST_RE.fullmatch(raw_expected):
                raise ValueError(
                    "Missing or invalid initial engineering governance fingerprint."
                )
            expected = raw_expected
        return module.check_engineering_governance(project_root, expected=expected)
    if check_name == "deliver_exit":
        return module.check_deliver_exit(project_root, inputs=resolved_inputs)
    if check_name == "accept_repair_exit":
        return module.check_accept_repair_exit(project_root, inputs=resolved_inputs)
    if check_name == "accept_exit":
        return module.check_accept_exit(project_root, inputs=resolved_inputs)
    raise ValueError(f"Unknown validate check {check_name!r}.")


class ValidateStep(StepBase):
    """Execute one allowlisted read-only deterministic contract check."""

    type_key = "validate"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        step_id = config.get("id", "?")
        prefix = f"Validate step {step_id!r}: "

        forbidden = sorted(FORBIDDEN_FIELDS.intersection(config))
        if forbidden:
            errors.append(
                prefix
                + f"forbidden field(s) {forbidden}; 'validate' only runs allowlisted read-only checks."
            )

        check_name = config.get("check")
        if not isinstance(check_name, str) or not check_name.strip():
            errors.append(prefix + "missing required string field 'check'.")
            return errors
        if "{{" in check_name or "}}" in check_name:
            errors.append(
                prefix
                + "'check' must be a static allowlisted check name; expressions are forbidden."
            )
            return errors
        allowed_keys = ALLOWED_CHECKS.get(check_name)
        if allowed_keys is None:
            errors.append(
                prefix
                + f"unknown check {check_name!r}. Allowed: {', '.join(sorted(ALLOWED_CHECKS))}."
            )
            return errors

        if "inputs" in config:
            inputs = config["inputs"]
            if not isinstance(inputs, dict):
                errors.append(prefix + "'inputs' must be a mapping.")
            else:
                unknown_keys = sorted(
                    k for k in inputs if not isinstance(k, str) or k not in allowed_keys
                )
                if unknown_keys:
                    errors.append(
                        prefix
                        + f"unknown input key(s) {unknown_keys!r} for check {check_name!r}."
                    )
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        errors = self.validate(config)
        check_name = config.get("check") if isinstance(config.get("check"), str) else ""
        if errors:
            return StepResult(
                status=StepStatus.FAILED,
                output={
                    "valid": False,
                    "check": check_name,
                    "data": None,
                    "violations": [
                        {"code": "INVALID_VALIDATE_CONFIG", "path": check_name, "message": msg}
                        for msg in errors
                    ],
                },
                error="; ".join(errors),
            )

        resolved_inputs: dict[str, Any] = {}
        raw_inputs = config.get("inputs") or {}
        for key, value in raw_inputs.items():
            try:
                resolved_inputs[key] = (
                    evaluate_expression(value, context)
                    if isinstance(value, str) and "{{" in value
                    else value
                )
            except ValueError as exc:
                msg = f"Validate step {config.get('id', '?')!r}: input {key!r}: {exc}"
                return StepResult(
                    status=StepStatus.FAILED,
                    output={
                        "valid": False,
                        "check": check_name,
                        "data": None,
                        "violations": [
                            {"code": "INVALID_VALIDATE_INPUT", "path": key, "message": msg}
                        ],
                    },
                    error=msg,
                )

        try:
            with FileHelper(Path(context.project_root or ".")) as files:
                project_root = files.canonical_root
            module = _load_contract_check()
            payload = _dispatch_check(module, check_name, project_root, resolved_inputs)
        except (FileHelperError, OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            msg = f"Validate step {config.get('id', '?')!r} ({check_name}) failed: {exc}"
            return StepResult(
                status=StepStatus.FAILED,
                output={
                    "valid": False,
                    "check": check_name,
                    "data": None,
                    "violations": [
                        {"code": "VALIDATION_ERROR", "path": check_name, "message": str(exc)}
                    ],
                },
                error=msg,
            )

        violations = list(payload.get("violations") or [])
        if payload.get("valid") is True:
            return StepResult(
                status=StepStatus.COMPLETED,
                output={
                    "valid": True,
                    "check": check_name,
                    "data": payload,
                    "violations": [],
                },
            )
        summary = (
            f"{violations[0].get('code')}: {violations[0].get('message')}"
            if violations
            else "validation returned invalid"
        )
        return StepResult(
            status=StepStatus.FAILED,
            output={
                "valid": False,
                "check": check_name,
                "data": payload,
                "violations": violations,
            },
            error=f"Validate step {config.get('id', '?')!r} ({check_name}) failed: {summary}",
        )
