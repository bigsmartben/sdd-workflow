"""While loop step — repeat while condition is truthy."""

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


class WhileStep(StepBase):
    """Repeat nested steps while condition is truthy."""

    type_key = "while"

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        condition = config.get("condition", False)
        max_iterations = config.get("max_iterations")
        if max_iterations is None:
            max_iterations = 10
        nested_steps = config.get("steps", [])

        result = evaluate_condition(condition, context)

        if result and not isinstance(nested_steps, list):
            return StepResult(
                status=StepStatus.FAILED,
                output={
                    "condition_result": True,
                    "max_iterations": max_iterations,
                    "loop_type": "while",
                },
                error=(
                    f"While step {config.get('id', '?')!r}: 'steps' must be a "
                    f"list of steps, got {type(nested_steps).__name__}."
                ),
            )

        on_exhausted = config.get("on_exhausted", "complete")
        if on_exhausted not in ("complete", "fail"):
            return StepResult(
                status=StepStatus.FAILED,
                output={
                    "condition_result": bool(result),
                    "max_iterations": max_iterations,
                    "loop_type": "while",
                },
                error=(
                    f"While step {config.get('id', '?')!r}: 'on_exhausted' must be "
                    f"'complete' or 'fail', got {on_exhausted!r}."
                ),
            )

        if result:
            return StepResult(
                status=StepStatus.COMPLETED,
                output={
                    "condition_result": True,
                    "max_iterations": max_iterations,
                    "loop_type": "while",
                },
                next_steps=nested_steps,
            )

        return StepResult(
            status=StepStatus.COMPLETED,
            output={
                "condition_result": False,
                "max_iterations": max_iterations,
                "loop_type": "while",
            },
        )

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        if "condition" not in config:
            errors.append(
                f"While step {config.get('id', '?')!r} is missing "
                f"'condition' field."
            )
        elif not isinstance(config["condition"], (str, bool)):
            errors.append(
                f"While step {config.get('id', '?')!r}: 'condition' must be a "
                f"string or boolean, got {type(config['condition']).__name__}."
            )
        elif condition_is_never_evaluated(config["condition"]):
            errors.append(
                f"While step {config.get('id', '?')!r}: 'condition' "
                f"{config['condition']!r} is not a single complete '{{{{ }}}}' block, so "
                "it is never evaluated as an expression and is always true. "
                + format_condition_remediation(config["condition"])
            )
        elif condition_has_malformed_expression_block(config["condition"]):
            errors.append(
                f"While step {config.get('id', '?')!r}: 'condition' "
                f"{config['condition']!r} opens a '{{{{' the interpolator cannot "
                "close, so it falls back to the first raw '}}' and evaluates a "
                "truncated expression instead of the one written. Balance the "
                "delimiters and quotes."
            )
        elif condition_is_interpolated_to_text(config["condition"]):
            errors.append(
                f"While step {config.get('id', '?')!r}: 'condition' "
                f"{config['condition']!r} holds more than one '{{{{ }}}}' block, or "
                "text around one, so it is substituted into a string and coerced by "
                "bool() instead of being evaluated. Put the whole expression inside a "
                "single '{{ }}' block."
            )
        max_iter = config.get("max_iterations")
        if max_iter is not None:
            if isinstance(max_iter, bool) or not isinstance(max_iter, int) or max_iter < 1:
                errors.append(
                    f"While step {config.get('id', '?')!r}: "
                    f"'max_iterations' must be an integer >= 1."
                )
        on_exhausted = config.get("on_exhausted", "complete")
        if on_exhausted not in ("complete", "fail"):
            errors.append(
                f"While step {config.get('id', '?')!r}: "
                "'on_exhausted' must be 'complete' or 'fail'."
            )
        if "progress_key" in config and config["progress_key"] is not None:
            pk = config["progress_key"]
            if not isinstance(pk, str) or "{{" not in pk:
                errors.append(
                    f"While step {config.get('id', '?')!r}: "
                    "'progress_key' must be a string containing at least one '{{ }}' expression."
                )
            elif condition_has_malformed_expression_block(pk):
                errors.append(
                    f"While step {config.get('id', '?')!r}: "
                    "'progress_key' contains an unclosed '{{' expression block."
                )
        if "steps" not in config:
            errors.append(
                f"While step {config.get('id', '?')!r} is missing 'steps' field."
            )
        nested = config.get("steps", [])
        if not isinstance(nested, list):
            errors.append(
                f"While step {config.get('id', '?')!r}: 'steps' must be a list."
            )
        return errors
