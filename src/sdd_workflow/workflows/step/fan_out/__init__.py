"""Fan-out step — dispatch a step template over a collection."""

from __future__ import annotations

from typing import Any

from sdd_workflow.workflows.base import StepBase, StepContext, StepResult, StepStatus
from sdd_workflow.workflows.expressions import evaluate_expression


class FanOutStep(StepBase):
    """Dispatch a step template for each item in a collection."""

    type_key = "fan-out"

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        items_expr = config.get("items", "[]")
        items = evaluate_expression(items_expr, context)
        max_concurrency = config.get("max_concurrency", 1)
        step_template = config.get("step", {})

        if not isinstance(step_template, dict):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Fan-out step {config.get('id', '?')!r}: 'step' must be a "
                    f"mapping (nested step template), got "
                    f"{type(step_template).__name__}."
                ),
                output={
                    "items": [],
                    "max_concurrency": max_concurrency,
                    "step_template": {},
                    "item_count": 0,
                },
            )

        if not isinstance(items, list):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Fan-out step {config.get('id', '?')!r}: 'items' must "
                    f"resolve to a list, got {type(items).__name__} from "
                    f"{items_expr!r}."
                ),
                output={
                    "items": [],
                    "max_concurrency": max_concurrency,
                    "step_template": step_template,
                    "item_count": 0,
                },
            )

        return StepResult(
            status=StepStatus.COMPLETED,
            output={
                "items": items,
                "max_concurrency": max_concurrency,
                "step_template": step_template,
                "item_count": len(items),
            },
        )

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        if "items" not in config:
            errors.append(
                f"Fan-out step {config.get('id', '?')!r} is missing "
                f"'items' field."
            )
        if "step" not in config:
            errors.append(
                f"Fan-out step {config.get('id', '?')!r} is missing "
                f"'step' field (nested step template)."
            )
        elif not isinstance(config["step"], dict):
            errors.append(
                f"Fan-out step {config.get('id', '?')!r}: 'step' must be a mapping."
            )
        return errors
