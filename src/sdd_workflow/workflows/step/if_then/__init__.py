"""If/Then/Else step — conditional branching."""

from __future__ import annotations

from typing import Any

from sdd_workflow.workflows.base import StepBase, StepContext, StepResult, StepStatus
from sdd_workflow.workflows.expressions import (
    condition_has_malformed_expression_block,
    condition_is_interpolated_to_text,
    condition_is_never_evaluated,
    format_condition_remediation,
    evaluate_condition,
)


class IfThenStep(StepBase):
    """Branch based on a boolean condition expression."""

    type_key = "if"

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        condition = config.get("condition", False)
        result = evaluate_condition(condition, context)

        if result:
            branch_name = "then"
            branch = config.get("then", [])
        else:
            branch_name = "else"
            branch = config.get("else", [])

        if branch is None and branch_name == "else":
            branch = []
        elif not isinstance(branch, list):
            return StepResult(
                status=StepStatus.FAILED,
                output={"condition_result": result},
                error=(
                    f"If step {config.get('id', '?')!r}: {branch_name!r} must be "
                    f"a list of steps, got {type(branch).__name__}."
                ),
            )

        return StepResult(
            status=StepStatus.COMPLETED,
            output={"condition_result": result},
            next_steps=branch,
        )

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        if "condition" not in config:
            errors.append(
                f"If step {config.get('id', '?')!r} is missing 'condition' field."
            )
        elif not isinstance(config["condition"], (str, bool)):
            errors.append(
                f"If step {config.get('id', '?')!r}: 'condition' must be a "
                f"string or boolean, got {type(config['condition']).__name__}."
            )
        elif condition_is_never_evaluated(config["condition"]):
            errors.append(
                f"If step {config.get('id', '?')!r}: 'condition' "
                f"{config['condition']!r} is not a single complete '{{{{ }}}}' block, so "
                "it is never evaluated as an expression and is always true. "
                + format_condition_remediation(config["condition"])
            )
        elif condition_has_malformed_expression_block(config["condition"]):
            errors.append(
                f"If step {config.get('id', '?')!r}: 'condition' "
                f"{config['condition']!r} opens a '{{{{' the interpolator cannot "
                "close, so it falls back to the first raw '}}' and evaluates a "
                "truncated expression instead of the one written. Balance the "
                "delimiters and quotes."
            )
        elif condition_is_interpolated_to_text(config["condition"]):
            errors.append(
                f"If step {config.get('id', '?')!r}: 'condition' "
                f"{config['condition']!r} holds more than one '{{{{ }}}}' block, or "
                "text around one, so it is substituted into a string and coerced by "
                "bool() instead of being evaluated. Put the whole expression inside a "
                "single '{{ }}' block."
            )
        if "then" not in config:
            errors.append(
                f"If step {config.get('id', '?')!r} is missing 'then' field."
            )
        then_branch = config.get("then", [])
        if not isinstance(then_branch, list):
            errors.append(
                f"If step {config.get('id', '?')!r}: 'then' must be a list of steps."
            )
        else_branch = config.get("else")
        if else_branch is not None and not isinstance(else_branch, list):
            errors.append(
                f"If step {config.get('id', '?')!r}: 'else' must be a list of steps."
            )
        return errors
