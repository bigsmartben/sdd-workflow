"""Comparison and membership semantics for workflow expressions."""

from __future__ import annotations

from typing import Any


def _coerce_number(value: Any) -> Any:
    """Return *value* as int/float if it is a numeric string, else unchanged."""
    if isinstance(value, str):
        try:
            return float(value) if "." in value else int(value)
        except ValueError:
            return value
    return value


def _coerce_numeric_pair(left: Any, right: Any) -> tuple[Any, Any]:
    """Return both operands as numbers if both look numeric, else unchanged."""
    cl, cr = _coerce_number(left), _coerce_number(right)
    if isinstance(cl, (int, float)) and isinstance(cr, (int, float)):
        return cl, cr
    return left, right


def _safe_equals(left: Any, right: Any, *, negate: bool) -> bool:
    """Evaluate ``left == right`` (or ``!=``) with the same numeric coercion"""
    left, right = _coerce_numeric_pair(left, right)
    equal = left == right
    return not equal if negate else equal


def _safe_membership(left: Any, right: Any, *, negate: bool) -> bool:
    """Safely evaluate ``left in right`` (or ``not in``) without crashing."""
    try:
        contained = left in right
    except TypeError:
        contained = False
    return not contained if negate else contained


def _safe_compare(left: Any, right: Any, op: str) -> bool:
    """Compare two values for ordering, coercing numeric strings when possible."""
    left, right = _coerce_numeric_pair(left, right)
    try:
        if op == ">":
            return left > right  # type: ignore[operator]
        if op == "<":
            return left < right  # type: ignore[operator]
        if op == ">=":
            return left >= right  # type: ignore[operator]
        if op == "<=":
            return left <= right  # type: ignore[operator]
    except TypeError:
        return False
    return False
