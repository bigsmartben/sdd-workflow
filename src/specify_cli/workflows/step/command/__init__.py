"""Command steps request an operation from the mapped native Role in the Harness."""

from __future__ import annotations

from typing import Any

from specify_cli.core.roles import load_role_registry
from ...base import StepBase, StepContext, StepResult, StepStatus
from ...expressions import evaluate_expression
from ...handoff import handoff_step, unsupported_step_fields


class CommandStep(StepBase):
    type_key = "command"

    @staticmethod
    def _resolve_role_and_mode(
        command: str, raw_mode: Any, raw_role: Any = None
    ) -> tuple[str, str | None]:
        """Resolve canonical ``(role, effective_mode)`` for *command*."""
        if command.startswith("speckit."):
            registry = load_role_registry()
            mode = raw_mode if isinstance(raw_mode, str) and raw_mode.strip() else None
            role, effective_mode = registry.validate_operation_and_mode(command, mode)
            if isinstance(raw_role, str) and raw_role.strip() and raw_role != role:
                raise ValueError(
                    f"Command {command!r} binds exclusively to Role {role!r}, not {raw_role!r}."
                )
            return role, effective_mode
        role = (
            raw_role.strip()
            if isinstance(raw_role, str) and raw_role.strip()
            else command.replace(".", "-")
        )
        mode = raw_mode.strip() if isinstance(raw_mode, str) and raw_mode.strip() else None
        return role, mode

    @classmethod
    def _errors(cls, config: dict[str, Any]) -> list[str]:
        errors = unsupported_step_fields(config)
        command = config.get("command")
        if not isinstance(command, str) or not command.strip():
            errors.append("'command' must be a non-empty string")
            return errors
        if not isinstance(config.get("input", {}), dict):
            errors.append("'input' must be a mapping")
        if "mode" in config and (
            not isinstance(config["mode"], str) or not config["mode"].strip()
        ):
            errors.append("'mode' must be a non-empty string")
        if "role" in config and (
            not isinstance(config["role"], str) or not config["role"].strip()
        ):
            errors.append("'role' must be a non-empty string")
        if not errors:
            try:
                cls._resolve_role_and_mode(
                    command.strip(), config.get("mode"), config.get("role")
                )
            except ValueError as exc:
                errors.append(str(exc))
        return errors

    def validate(self, config: dict[str, Any]) -> list[str]:
        return [*super().validate(config), *self._errors(config)]

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        errors = self._errors(config)
        if errors:
            return StepResult(StepStatus.FAILED, error="; ".join(errors))
        command = config["command"].strip()
        role, effective_mode = self._resolve_role_and_mode(
            command, config.get("mode"), config.get("role")
        )
        inputs = {
            key: evaluate_expression(value, context)
            for key, value in config.get("input", {}).items()
        }
        args = inputs.get("args")
        base_output: dict[str, Any] = {
            "command": command,
            "role": role,
            "input": inputs,
        }
        if effective_mode is not None:
            base_output["mode"] = effective_mode
        return handoff_step(
            config,
            context,
            kind="command",
            base_output=base_output,
            operation=command,
            role=role,
            mode=effective_mode,
            args="" if args is None else str(args),
        )
