"""Condition validation and remediation for workflow expressions."""

from __future__ import annotations

import json
from typing import Any

from . import namespace
from .engine import (
    _collect_leaves,
    _evaluator_rejects,
    _first_unclosable_block,
    _has_incomplete_operand,
    _is_single_expression,
    _syntax_error,
)
from .template import _split_top_level, _strip_stray_delimiters


def condition_is_never_evaluated(condition: Any) -> bool:
    """True when a string *condition* is silently treated as always-true text."""
    if not isinstance(condition, str):
        return False
    if condition == "":
        return False
    stripped = condition.strip()
    if not stripped:
        return True
    if stripped.lower() in ("true", "false"):
        return False
    if "{{" not in stripped:
        return True
    return _first_unclosable_block(stripped) == "verbatim"


def condition_is_interpolated_to_text(condition: Any) -> bool:
    """True when *condition* holds ``{{ }}`` blocks but is spliced into text, not evaluated."""
    if not isinstance(condition, str):
        return False
    stripped = condition.strip()
    if not stripped or "{{" not in stripped:
        return False
    if condition_is_never_evaluated(condition) or condition_has_malformed_expression_block(condition):
        return False
    return not _is_single_expression(stripped)


def condition_has_malformed_expression_block(condition: Any) -> bool:
    """True when *condition* holds a ``{{`` block the quote-aware scan cannot close,"""
    if not isinstance(condition, str):
        return False
    stripped = condition.strip()
    if not stripped or stripped.lower() in ("true", "false"):
        return False
    return _first_unclosable_block(stripped) == "evaluated"


def format_condition_correction(condition: Any) -> str:
    """Render *condition* wrapped in ``{{ }}`` as a quoted, paste-ready YAML scalar."""
    core = _strip_stray_delimiters(str(condition)).strip()
    body = "{{ " + core + " }}" if core else "{{ }}"
    return json.dumps(body, ensure_ascii=False)


def _has_unbalanced_quote(text: str) -> bool:
    """True when a quote opened in *text* is never closed."""
    quote: str | None = None
    for ch in text:
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
    return quote is not None


_BRACKET_PAIRS = {")": "(", "]": "[", "}": "{"}


def _has_unbalanced_bracket(text: str) -> bool:
    """True when brackets outside a quoted operand do not nest and match."""
    stack: list[str] = []
    quote: str | None = None
    for ch in text:
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch in "([{":
            stack.append(ch)
        elif ch in _BRACKET_PAIRS and (not stack or stack.pop() != _BRACKET_PAIRS[ch]):
            return True
    return bool(stack)


def _unresolvable_leaf(leaf: str) -> str | None:
    """Why the evaluator cannot resolve the name *leaf*, or ``None``."""
    segments = _split_top_level(leaf, ".")
    if not namespace._is_path_segment(segments[0].strip()):
        return f"{leaf!r} is not a name the evaluator can resolve"
    root = segments[0].strip()
    indexed_root = namespace._INDEXED_SEGMENT.match(root)
    if indexed_root is not None and indexed_root.group(1) == "item":
        root = indexed_root.group(1)
    if root not in namespace._NAMESPACE_ROOTS:
        return (
            f"{segments[0].strip()!r} is not one of the namespace roots "
            f"({', '.join(namespace._NAMESPACE_ROOTS)})"
        )
    for segment in segments[1:]:
        if not namespace._is_path_segment(segment.strip()):
            return f"{segment.strip()!r} is not a valid path segment"
    return None


def _unresolvable_term(text: str) -> str | None:
    """The first name in *text* the evaluator cannot resolve, or ``None``."""
    stripped = text.strip()
    if not stripped:
        return "an operand is empty"

    syntax = _syntax_error(stripped)
    if syntax is not None:
        return syntax

    for leaf in _collect_leaves(stripped):
        reason = _unresolvable_leaf(leaf)
        if reason is not None:
            return reason
    return None


def _wrapping_would_not_repair(core: str) -> str | None:
    """Why wrapping *core* in ``{{ }}`` would not yield the expression intended."""
    if not core:
        return "there is no expression here to wrap"
    if _has_unbalanced_quote(core):
        return "the quote opened in it is never closed"
    if _has_unbalanced_bracket(core):
        return "its brackets do not balance"
    if _has_incomplete_operand(core):
        return "an operator in it is missing an operand"
    syntax = _syntax_error(core)
    if syntax is not None:
        return syntax
    unresolvable = _unresolvable_term(core)
    if unresolvable is not None:
        return unresolvable
    rejected = _evaluator_rejects(core)
    if rejected is not None:
        return f"the evaluator rejects it ({rejected})"
    return None


def format_condition_remediation(condition: Any) -> str:
    """The advice sentence for a condition that is never evaluated."""
    core = _strip_stray_delimiters(str(condition)).strip()
    reason = _wrapping_would_not_repair(core)
    if reason is None:
        return "Wrap the expression: " + format_condition_correction(condition) + "."
    return (
        f"No correction is offered because {reason}: wrapping it as written would "
        "produce a different expression from the one intended, and its result can "
        "silently invert the condition rather than repair it. Complete the "
        "expression, or use the literal true or false."
    )
