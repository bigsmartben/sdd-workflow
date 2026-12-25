"""Fan-in step — join point for parallel steps."""

from __future__ import annotations

from typing import Any

from sdd_workflow.workflows.base import StepBase, StepContext, StepResult, StepStatus
from sdd_workflow.workflows.expressions import evaluate_expression


class FanInStep(StepBase):
    """Join point that aggregates results from ``wait_for:`` steps."""

    type_key = "fan-in"

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        wait_for = config.get("wait_for", [])
        output_config = config.get("output")
        if output_config is None:
            output_config = {}
        elif not isinstance(output_config, dict):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Fan-in step {config.get('id', '?')!r}: 'output' must be a "
                    f"mapping of key -> expression, got "
                    f"{type(output_config).__name__}."
                ),
                output={"results": []},
            )

        if not isinstance(wait_for, list):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Fan-in step {config.get('id', '?')!r}: 'wait_for' must be "
                    f"a list of step IDs, got {type(wait_for).__name__}."
                ),
                output={"results": []},
            )

        bad_entries = [w for w in wait_for if not isinstance(w, str)]
        if bad_entries:
            first = bad_entries[0]
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Fan-in step {config.get('id', '?')!r}: 'wait_for' entries "
                    f"must be step-id strings, got {type(first).__name__} "
                    f"({first!r})."
                ),
                output={"results": []},
            )

        aliased_entries = [w for w in wait_for if ":" in w]
        if aliased_entries:
            first = aliased_entries[0]
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Fan-in step {config.get('id', '?')!r}: 'wait_for' entry "
                    f"{first!r} looks like a fan-out item alias; wait on the "
                    f"fan-out step id instead — its 'output.results' holds the "
                    f"ordered item results."
                ),
                output={"results": []},
            )

        results = []
        for step_id in wait_for:
            step_data = context.steps.get(step_id, {})
            results.append(step_data.get("output", {}))

        prev_fan_in = getattr(context, "fan_in", None)
        context.fan_in = {"results": results}
        resolved_output: dict[str, Any] = {"results": results}

        try:
            for key, expr in output_config.items():
                if isinstance(expr, str) and "{{" in expr:
                    resolved_output[key] = evaluate_expression(expr, context)
                else:
                    resolved_output[key] = expr
        finally:
            context.fan_in = prev_fan_in

        return StepResult(
            status=StepStatus.COMPLETED,
            output=resolved_output,
        )

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        wait_for = config.get("wait_for", [])
        if not isinstance(wait_for, list) or not wait_for:
            errors.append(
                f"Fan-in step {config.get('id', '?')!r}: "
                f"'wait_for' must be a non-empty list of step IDs."
            )
        output = config.get("output")
        if output is not None and not isinstance(output, dict):
            errors.append(
                f"Fan-in step {config.get('id', '?')!r}: 'output' must be a "
                f"mapping of key -> expression, got {type(output).__name__}."
            )
        return errors
