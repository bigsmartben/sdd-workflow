"""Switch step — multi-branch dispatch."""

from __future__ import annotations

from typing import Any

from sdd_workflow.workflows.base import StepBase, StepContext, StepResult, StepStatus
from sdd_workflow.workflows.expressions import evaluate_expression


class SwitchStep(StepBase):
    """Multi-branch dispatch on an expression."""

    type_key = "switch"

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        expression = config.get("expression", "")
        value = evaluate_expression(expression, context)

        str_value = str(value).strip() if value is not None else ""

        cases = config.get("cases", {})
        if not isinstance(cases, dict):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Switch step {config.get('id', '?')!r}: 'cases' must be a "
                    f"mapping, got {type(cases).__name__}."
                ),
                output={"matched_case": None, "expression_value": value},
            )
        on_unmatched = config.get("on_unmatched", "skip")
        if on_unmatched not in ("skip", "fail"):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Switch step {config.get('id', '?')!r}: 'on_unmatched' must "
                    f"be 'skip' or 'fail', got {on_unmatched!r}."
                ),
                output={"matched_case": None, "expression_value": value},
            )
        if on_unmatched == "fail" and config.get("default") is not None:
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Switch step {config.get('id', '?')!r}: cannot combine "
                    "'default' with on_unmatched='fail'."
                ),
                output={"matched_case": None, "expression_value": value},
            )

        for case_key, case_steps in cases.items():
            if str(case_key) == str_value:
                if not isinstance(case_steps, list):
                    return self._non_list_branch_failure(
                        config, f"case {str(case_key)!r}", case_steps, value
                    )
                return StepResult(
                    status=StepStatus.COMPLETED,
                    output={"matched_case": str(case_key), "expression_value": value},
                    next_steps=case_steps,
                )

        if on_unmatched == "fail":
            expected = ", ".join(repr(str(k)) for k in cases)
            return StepResult(
                status=StepStatus.FAILED,
                output={"matched_case": None, "expression_value": value},
                error=(
                    f"Switch step {config.get('id', '?')!r}: value {str_value!r} "
                    f"did not match any case ({expected})."
                ),
            )

        default_steps = config.get("default", [])
        if default_steps is None:
            default_steps = []
        elif not isinstance(default_steps, list):
            return self._non_list_branch_failure(
                config, "'default'", default_steps, value
            )
        return StepResult(
            status=StepStatus.COMPLETED,
            output={"matched_case": "__default__", "expression_value": value},
            next_steps=default_steps,
        )

    @staticmethod
    def _non_list_branch_failure(
        config: dict[str, Any], branch_label: str, branch: Any, value: Any
    ) -> StepResult:
        """Fail the step for a non-list branch instead of crashing the run."""
        return StepResult(
            status=StepStatus.FAILED,
            output={"matched_case": None, "expression_value": value},
            error=(
                f"Switch step {config.get('id', '?')!r}: {branch_label} must be "
                f"a list of steps, got {type(branch).__name__}."
            ),
        )

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        if "expression" not in config:
            errors.append(
                f"Switch step {config.get('id', '?')!r} is missing "
                f"'expression' field."
            )
        if "cases" not in config:
            errors.append(
                f"Switch step {config.get('id', '?')!r} is missing "
                f"'cases' field."
            )
        cases = config.get("cases", {})
        if not isinstance(cases, dict):
            errors.append(
                f"Switch step {config.get('id', '?')!r}: 'cases' must be a mapping."
            )
        else:
            for key, val in cases.items():
                if not isinstance(val, list):
                    errors.append(
                        f"Switch step {config.get('id', '?')!r}: "
                        f"case {key!r} must be a list of steps."
                    )
        default = config.get("default")
        if default is not None and not isinstance(default, list):
            errors.append(
                f"Switch step {config.get('id', '?')!r}: "
                f"'default' must be a list of steps."
            )
        on_unmatched = config.get("on_unmatched", "skip")
        if on_unmatched not in ("skip", "fail"):
            errors.append(
                f"Switch step {config.get('id', '?')!r}: "
                f"'on_unmatched' must be 'skip' or 'fail'."
            )
        elif on_unmatched == "fail" and default is not None:
            errors.append(
                f"Switch step {config.get('id', '?')!r}: "
                "cannot combine 'default' with on_unmatched='fail'."
            )
        return errors
