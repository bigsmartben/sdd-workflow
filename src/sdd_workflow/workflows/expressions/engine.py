"""Lark (LALR) engine for workflow expressions."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from lark import Lark, Token, Transformer_NonRecursive, Tree, v_args
from lark.exceptions import UnexpectedCharacters, UnexpectedInput, UnexpectedToken, VisitError

from . import namespace
from .filters import FILTER_TABLE, _expected_filters, call_form_ok
from .namespace import _resolve_dot_path
from .operators import _safe_compare, _safe_equals, _safe_membership
from .template import (
    _collapse_whitespace,
    _find_block_close,
    _first_unclosable_block,
    _is_single_expression,
)


__all__ = [
    "_COMPARISON_OPERATORS",
    "_WORD_OPERATORS",
    "_collect_leaves",
    "_evaluate_template",
    "_evaluator_rejects",
    "_first_unclosable_block",
    "_has_incomplete_operand",
    "_is_single_expression",
    "_syntax_error",
]


_COMPARISON_OPERATORS = ("!=", "==", ">=", "<=", ">", "<", " not in ", " in ")

_WORD_OPERATORS = tuple(
    op for op in (" or ", " and ") + _COMPARISON_OPERATORS if op.startswith(" ")
)


def _path_terminal_pattern(plain_pattern: str, indexed_pattern: str) -> str:
    """The ``PATH`` regex, built from the namespace's own segment definitions."""
    plain = plain_pattern.strip("^$")
    indexed = indexed_pattern.strip("^$")
    later = f"(?:{indexed}|{plain})"
    first = f"(?:{indexed}|(?!(?:and|or|not|in)(?![\\w-]))[^\\W\\d]{plain[:-1]}*)"
    return f"{first}(?:\\.{later})*"


def _grammar(path_pattern: str) -> str:
    return r"""
?start: expr

?expr: or_expr

?or_expr: and_expr
        | or_expr OR and_expr      -> or_op

?and_expr: not_expr
         | and_expr AND not_expr   -> and_op

?not_expr: NOT not_expr            -> not_op
         | comparison

?comparison: postfix
           | comparison CMP_OP cmp_rhs  -> cmp

?cmp_rhs: postfix
        | NOT cmp_rhs              -> not_op

?postfix: operand
        | postfix "|" filter       -> filtered

?operand: string
        | number
        | list_lit
        | path
        | group

group: "(" start ")"

string: STRING
number: NUMBER
path: PATH

list_lit: "[" list_body? "]"
list_body: [start] ("," [start])*

?filter: filter_bare
       | filter_call

filter_bare: FILTER_NAME
filter_call: FILTER_NAME "(" [start ("," start)*] ")"

CMP_OP.2: "!=" | "==" | ">=" | "<=" | ">" | "<" | /(?<![\w-])not\s+in(?![\w-])/ | /(?<![\w-])in(?![\w-])/
NOT.2: /(?<![\w-])not(?![\w-])/
AND.2: /(?<![\w-])and(?![\w-])/
OR.2: /(?<![\w-])or(?![\w-])/
FILTER_NAME: /[A-Za-z_][\w-]*/
PATH: /""" + path_pattern + r"""/
STRING: /'[^']*'/ | /"[^"]*"/
NUMBER: /[+-]?(?:(?:\d(?:_?\d)*\.(?:\d(?:_?\d)*)?|\.\d(?:_?\d)*)(?:[eE][+-]?\d(?:_?\d)*)?|\d(?:_?\d)*)/
%import common.WS
%ignore WS
"""


@lru_cache(maxsize=None)
def _parser_for(plain_pattern: str, indexed_pattern: str) -> Lark:
    """Build the parser for one pair of namespace patterns, once."""
    return Lark(
        _grammar(_path_terminal_pattern(plain_pattern, indexed_pattern)),
        parser="lalr",
        maybe_placeholders=False,
    )


def _parser() -> Lark:
    return _parser_for(
        namespace._PLAIN_SEGMENT.pattern, namespace._INDEXED_SEGMENT.pattern
    )


@v_args(inline=True)
class _BuildAst(Transformer_NonRecursive):
    """Turn the parse tree into the tuple AST that ``_eval`` and ``_visit`` walk."""

    def string(self, token: Token) -> tuple[str, str]:
        return ("lit", str(token)[1:-1])

    def number(self, token: Token) -> tuple[str, Any]:
        text = str(token)
        return ("lit", float(text) if "." in text else int(text))

    def path(self, token: Token) -> tuple[str, str]:
        return ("path", str(token))

    def group(self, inner: Any) -> Any:
        return inner

    def list_body(self, *items: Any) -> tuple[Any, ...]:
        return items

    def list_lit(self, body: tuple[Any, ...] | None = None) -> tuple[str, tuple[Any, ...]]:
        return ("list", body or ())

    def filter_bare(self, name: Token) -> tuple[str, str, tuple[Any, ...], bool]:
        return ("filter", str(name), (), False)

    def filter_call(self, name: Token, *args: Any) -> tuple[str, str, tuple[Any, ...], bool]:
        return ("filter", str(name), args, True)

    def filtered(self, head: Any, filt: Any) -> tuple[str, Any, tuple[Any, ...]]:
        if head[0] == "pipe":
            return ("pipe", head[1], head[2] + (filt,))
        return ("pipe", head, (filt,))

    def cmp(self, left: Any, op: Token, right: Any) -> tuple[str, ...]:
        return ("cmp", " ".join(str(op).split()), left, right)

    def or_op(self, left: Any, _op: Token, right: Any) -> tuple[str, tuple[Any, ...]]:
        operands = left[1] if left[0] == "or" else (left,)
        return ("or", operands + (right,))

    def and_op(self, left: Any, _op: Token, right: Any) -> tuple[str, tuple[Any, ...]]:
        operands = left[1] if left[0] == "and" else (left,)
        return ("and", operands + (right,))

    def not_op(self, _op: Token, inner: Any) -> tuple[str, Any]:
        return ("not", inner)


class _FilterPrecedenceError(Exception):
    """A filter chain is the operand of an operator."""

    def __init__(self, operator: Token, chain_first: bool) -> None:
        super().__init__(str(operator))
        self.operator = operator
        self.chain_first = chain_first


_OPERATOR_NODES = frozenset({"cmp", "and_op", "or_op", "not_op"})


def _misplaced_filter_chains(tree: Tree) -> list[_FilterPrecedenceError]:
    """Every operator in *tree* that has a filter chain as a direct operand."""
    found: list[_FilterPrecedenceError] = []
    for node in tree.iter_subtrees():
        if node.data not in _OPERATOR_NODES:
            continue
        operator = node.children[0] if node.data == "not_op" else node.children[1]
        for index, child in enumerate(node.children):
            if isinstance(child, Tree) and child.data == "filtered":
                chain_first = node.data != "not_op" and index == 0
                found.append(_FilterPrecedenceError(operator, chain_first))
    return found


def _parse(text: str) -> Any:
    """Parse one block body into the tuple AST."""
    tree = _parser().parse(text)
    misplaced = _misplaced_filter_chains(tree)
    if misplaced:
        raise min(misplaced, key=lambda err: err.operator.start_pos)
    return _BuildAst().transform(tree)


_PARSE_ERRORS = (UnexpectedInput, _FilterPrecedenceError, VisitError)


def _parse_error_message(
    text: str, exc: UnexpectedInput | _FilterPrecedenceError | VisitError
) -> str:
    """The author-facing message for a parse failure of *text*."""
    if isinstance(exc, VisitError):
        return f"invalid expression '{text}': {exc.orig_exc}"
    if isinstance(exc, _FilterPrecedenceError):
        operator = " ".join(str(exc.operator).split())
        if not exc.chain_first:
            return (
                f"ambiguous filter precedence in '{text}': a filter cannot be an "
                f"operand of '{operator}'; parenthesize the filtered operand, "
                f"as in '(inputs.limit | default(5))'"
            )
        return (
            f"ambiguous filter precedence in '{text}': '{operator}' follows a "
            f"filter chain, and a filter chain cannot be an operand of an "
            f"operator; parenthesize the filtered operand, as in "
            f"'(inputs.items | length) > 0'"
        )
    token = getattr(exc, "token", None)
    if token is not None and token.type == "$END":
        return f"invalid expression '{text}': unexpected end of text"
    if isinstance(exc, UnexpectedCharacters):
        char = getattr(exc, "char", "?")
        column = getattr(exc, "column", "?")
        return f"invalid expression '{text}': unexpected character '{char}' at column {column}"
    if token is not None and token.value:
        column = getattr(token, "column", "?")
        return f"invalid expression '{text}': unexpected '{token.value}' at column {column}"
    return f"invalid expression '{text}'"


def _syntax_error(text: str) -> str | None:
    """The parser's complaint about *text*, or ``None`` when it parses."""
    collapsed = _collapse_whitespace(text)
    if not collapsed:
        return None
    try:
        _parse(collapsed)
    except _PARSE_ERRORS as exc:
        return _parse_error_message(collapsed, exc)
    return None


def _apply_filter(
    value: Any, filt: tuple[str, str, tuple[Any, ...], bool], namespace_: dict[str, Any]
) -> Any:
    """Apply one ``("filter", name, args, has_parens)`` node to *value*."""
    _, name, arg_nodes, has_parens = filt
    display = f"{name}(...)" if has_parens else name

    spec = FILTER_TABLE.get(name)
    if spec is None:
        raise ValueError(
            f"unknown filter '{name}': {_expected_filters()} (got '| {display}')"
        )
    if has_parens and spec.max_args == 0:
        raise ValueError(
            f"{name}: expected '| {name}' with no arguments or trailing "
            f"tokens, got '| {display}'"
        )
    if not call_form_ok(spec, len(arg_nodes), has_parens):
        raise ValueError(
            f"filter '{name}' used in an unsupported form (got '| {display}'): "
            f"{_expected_filters()}"
        )
    evaluated_args = [_eval(arg, namespace_) for arg in arg_nodes]
    return spec.function(value, *evaluated_args)


def _eval(node: Any, namespace_: dict[str, Any]) -> Any:
    """Evaluate a tuple AST node against *namespace_*."""
    tag = node[0]
    if tag == "lit":
        return node[1]
    if tag == "path":
        text = node[1]
        if _is_literal_path(text):
            lowered = text.lower()
            if lowered == "true":
                return True
            if lowered == "false":
                return False
            return None
        return _resolve_dot_path(namespace_, text)
    if tag == "list":
        return [_eval(item, namespace_) for item in node[1]]
    if tag == "pipe":
        value = _eval(node[1], namespace_)
        for filt in node[2]:
            value = _apply_filter(value, filt, namespace_)
        return value
    if tag == "not":
        return not bool(_eval(node[1], namespace_))

    if tag == "cmp":
        op = node[1]
        left = _eval(node[2], namespace_)
        right = _eval(node[3], namespace_)
        if op == "==":
            return _safe_equals(left, right, negate=False)
        if op == "!=":
            return _safe_equals(left, right, negate=True)
        if op == "in":
            return _safe_membership(left, right, negate=False)
        if op == "not in":
            return _safe_membership(left, right, negate=True)
        return _safe_compare(left, right, op)

    if tag in ("and", "or"):
        decides = tag == "or"
        for operand in node[1]:
            if bool(_eval(operand, namespace_)) is decides:
                return decides
        return not decides
    raise ValueError(f"unsupported expression node {tag!r}")


def _evaluate_simple_expression(expr: str, namespace_: dict[str, Any]) -> Any:
    """Evaluate the body of one ``{{ }}`` block against *namespace_*."""
    collapsed = _collapse_whitespace(expr)
    if not collapsed:
        return None
    try:
        ast = _parse(collapsed)
    except _PARSE_ERRORS as exc:
        raise ValueError(_parse_error_message(collapsed, exc)) from exc
    return _eval(ast, namespace_)


def _interpolate_expressions(template: str, namespace_: dict[str, Any]) -> str:
    """Substitute every top-level ``{{ ... }}`` block, quote-aware."""
    out: list[str] = []
    i = 0
    n = len(template)
    while i < n:
        start = template.find("{{", i)
        if start == -1:
            out.append(template[i:])
            break
        out.append(template[i:start])
        close = _find_block_close(template, start)
        if close == -1:
            raw_close = template.find("}}", start + 2)
            if raw_close == -1:
                out.append(template[start:])
                break
            close = raw_close
        val = _evaluate_simple_expression(template[start + 2:close].strip(), namespace_)
        out.append(str(val) if val is not None else "")
        i = close + 2
    return "".join(out)


def _evaluate_template(template: str, namespace_: dict[str, Any]) -> Any:
    """Evaluate *template*: a single block stays typed, text is interpolated."""
    stripped = template.strip()
    if _is_single_expression(stripped):
        return _evaluate_simple_expression(stripped[2:-2].strip(), namespace_)
    return _interpolate_expressions(template, namespace_)


_LITERAL_WORDS = ("true", "false", "none", "null")


def _is_literal_path(text: str) -> bool:
    """True for a bare literal keyword, which the grammar lexes as a path."""
    return "." not in text and "[" not in text and text.lower() in _LITERAL_WORDS


def _visit(node: Any, paths: list[str] | None = None, filters: list[Any] | None = None) -> None:
    """Walk *node* in evaluation order, collecting paths and filter nodes."""
    tag = node[0]
    if tag == "path":
        if paths is not None and not _is_literal_path(node[1]):
            paths.append(node[1])
        return
    if tag == "list":
        for item in node[1]:
            _visit(item, paths, filters)
    elif tag == "pipe":
        _visit(node[1], paths, filters)
        for filt in node[2]:
            if filters is not None:
                filters.append(filt)
            for arg in filt[2]:
                _visit(arg, paths, filters)
    elif tag == "not":
        _visit(node[1], paths, filters)
    elif tag in ("and", "or"):
        for operand in node[1]:
            _visit(operand, paths, filters)
    elif tag == "cmp":
        _visit(node[2], paths, filters)
        _visit(node[3], paths, filters)


def _collect_leaves(text: str) -> list[str]:
    """Every name *text* hands to the evaluator as a path to resolve."""
    collapsed = _collapse_whitespace(text)
    if not collapsed:
        return []
    try:
        ast = _parse(collapsed)
    except _PARSE_ERRORS:
        return []
    leaves: list[str] = []
    _visit(ast, paths=leaves)
    return leaves


def _check_filter(filt: tuple[str, str, tuple[Any, ...], bool]) -> str | None:
    """Why *filt* would be refused at evaluation time, or ``None``."""
    _, name, args, has_parens = filt
    spec = FILTER_TABLE.get(name)
    if spec is None:
        return f"unknown filter '{name}'"
    if has_parens and spec.max_args == 0:
        return f"{name}: expected '| {name}' with no arguments or trailing tokens"
    if call_form_ok(spec, len(args), has_parens):
        return None
    return f"filter '{name}' used in an unsupported form"


def _evaluator_rejects(text: str) -> str | None:
    """The evaluator's own complaint about how *text* wires its filters."""
    collapsed = _collapse_whitespace(text)
    if not collapsed:
        return None
    try:
        ast = _parse(collapsed)
    except _PARSE_ERRORS:
        return None
    filters: list[Any] = []
    _visit(ast, filters=filters)
    for filt in filters:
        problem = _check_filter(filt)
        if problem is not None:
            return problem
    return None


_OPERATOR_TOKENS = frozenset({"CMP_OP", "AND", "OR", "NOT"})

_OPERAND_EXPECTED = frozenset({"PATH", "FILTER_NAME"})


def _has_incomplete_operand(text: str) -> bool:
    """True when an operator in *text* is missing an operand on either side."""
    stripped = text.strip()
    if not stripped:
        return True
    try:
        _parse(_collapse_whitespace(stripped))
    except UnexpectedToken as exc:
        token_type = str(exc.token.type)
        if token_type == "$END":
            return True
        if token_type in _OPERATOR_TOKENS or token_type == "VBAR":
            return bool(set(exc.expected) & _OPERAND_EXPECTED)
        return False
    except _PARSE_ERRORS:
        return False
    return False
