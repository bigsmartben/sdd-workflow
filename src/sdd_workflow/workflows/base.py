"""Base classes for workflow step types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class StepStatus(str, Enum):
    """Status of a step execution."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    PAUSED = "paused"


class RunStatus(str, Enum):
    """Status of a workflow run."""

    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    ABORTED = "aborted"


@dataclass
class StepContext:
    """Execution context passed to each step."""

    inputs: dict[str, Any] = field(default_factory=dict)

    steps: dict[str, dict[str, Any]] = field(default_factory=dict)

    item: Any = None

    inside_fan_out: bool = False

    fan_in: dict[str, Any] = field(default_factory=dict)

    project_root: str | None = None

    run_id: str | None = None

    is_resume: bool = False

    workflow_dir: str | None = None

    allow_gate_prompt: bool = True

    literal: bool = False
    """Engine-materialized flow states carry literal values; never evaluate them."""


@dataclass
class StepResult:
    """Return value from a step execution."""

    status: StepStatus = StepStatus.COMPLETED

    output: dict[str, Any] = field(default_factory=dict)

    next_steps: list[dict[str, Any]] = field(default_factory=list)

    error: str | None = None


class StepBase(ABC):
    """Abstract base class for workflow step types."""

    type_key: str = ""

    @abstractmethod
    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        """Execute the step with the given config and context."""

    def validate(self, config: dict[str, Any]) -> list[str]:
        """Validate step configuration and return a list of error messages."""
        errors: list[str] = []
        if "id" not in config:
            errors.append("Step is missing required 'id' field.")
        return errors

    def can_resume(self, state: dict[str, Any]) -> bool:
        """Return whether this step can be resumed from the given state."""
        return True
