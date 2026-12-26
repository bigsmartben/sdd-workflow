"""Sandboxed Jinja2-subset expression evaluator facade for workflow templates."""

from __future__ import annotations

from .api import evaluate_condition, evaluate_expression
from .diagnostics import (
    condition_has_malformed_expression_block,
    condition_is_interpolated_to_text,
    condition_is_never_evaluated,
    format_condition_correction,
    format_condition_remediation,
    _has_unbalanced_bracket,
    _has_unbalanced_quote,
    _unresolvable_term,
)
from .engine import (
    _COMPARISON_OPERATORS,
    _WORD_OPERATORS,
    _collect_leaves,
    _evaluator_rejects,
    _has_incomplete_operand,
)
from .filters import (
    FILTER_TABLE,
    _REGISTERED_FILTERS,
)
from .template import _strip_stray_delimiters

__all__ = [
    "condition_has_malformed_expression_block",
    "condition_is_interpolated_to_text",
    "condition_is_never_evaluated",
    "evaluate_condition",
    "evaluate_expression",
    "format_condition_correction",
    "format_condition_remediation",
    "_COMPARISON_OPERATORS",
    "_REGISTERED_FILTERS",
    "FILTER_TABLE",
    "_WORD_OPERATORS",
    "_collect_leaves",
    "_evaluator_rejects",
    "_has_incomplete_operand",
    "_has_unbalanced_bracket",
    "_has_unbalanced_quote",
    "_strip_stray_delimiters",
    "_unresolvable_term",
]
