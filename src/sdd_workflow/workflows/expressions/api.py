"""Public evaluation API for workflow expression templates."""

from __future__ import annotations

from typing import Any

from .engine import _evaluate_template
from .namespace import _build_namespace


def evaluate_expression(template: str, context: Any) -> Any:
    """Evaluate a template string with ``{{ ... }}`` expressions."""
    if not isinstance(template, str) or getattr(context, "literal", False):
        return template

    namespace = _build_namespace(context)
    return _evaluate_template(template, namespace)


def evaluate_condition(condition: str, context: Any) -> bool:
    """Evaluate a condition expression and return a boolean."""
    result = evaluate_expression(condition, context)
    if isinstance(result, str):
        lower = result.strip().lower()
        if lower == "false":
            return False
        if lower == "true":
            return True
    return bool(result)
