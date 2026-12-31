"""Decision-table flows run as a deterministic state machine inside the workflow engine."""

from ...base import StepBase, StepResult, StepStatus


class FlowStep(StepBase):
    type_key = "flow"

    def validate(self, config):
        from ..._flow import validate_flow

        return [*super().validate(config), *validate_flow(config)]

    def execute(self, config, context):
        return StepResult(
            status=StepStatus.FAILED,
            error="Flow steps require the workflow engine",
        )
