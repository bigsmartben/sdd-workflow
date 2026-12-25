"""The fixed set of pipe filters the workflow expression evaluator supports."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, NoReturn


def _filter_default(value: Any, default_value: Any = "") -> Any:
    """Return *default_value* when *value* is ``None`` or empty string."""
    if value is None or value == "":
        return default_value
    return value


def _filter_when(value: Any, condition: Any) -> Any:
    """Return *value* when *condition* is truthy, else ``None``."""
    return value if bool(condition) else None


def _filter_get(value: Any, key: str) -> Any:
    if not isinstance(key, str):
        raise ValueError("get: expected a string key")
    return value.get(key) if isinstance(value, dict) else None


def _filter_join(value: Any, separator: str = ", ") -> str:
    """Join a list into a string with *separator*."""
    if not isinstance(separator, str):
        raise ValueError(
            f"join: expected a string separator, got {type(separator).__name__}"
        )
    if isinstance(value, list):
        return separator.join(str(v) for v in value)
    return str(value)


def _filter_map(value: Any, attr: str) -> list[Any]:
    """Map a list of dicts to a specific attribute."""
    if not isinstance(attr, str):
        raise ValueError(
            f"map: expected a string attribute name, got {type(attr).__name__}"
        )
    if isinstance(value, list):
        result = []
        for item in value:
            if isinstance(item, dict):
                parts = attr.split(".")
                v = item
                for part in parts:
                    if isinstance(v, dict):
                        v = v.get(part)
                    else:
                        v = None
                        break
                result.append(v)
            else:
                result.append(item)
        return result
    return []


def _filter_contains(value: Any, substring: Any) -> bool:
    """Check if a string or list contains *substring*."""
    if isinstance(value, str):
        if not isinstance(substring, str):
            raise ValueError(
                "contains: expected a string argument when the value is a "
                f"string, got {type(substring).__name__}"
            )
        return substring in value
    if isinstance(value, list):
        return substring in value
    return False


def _reject_json_constant(value: str) -> NoReturn:
    """Reject the non-JSON numeric constants accepted by Python's decoder."""
    raise ValueError(f"from_json: invalid JSON constant: {value}")


def _filter_from_json(value: Any) -> Any:
    """Parse a JSON string into a typed value (list/dict/scalar)."""
    if not isinstance(value, str):
        raise ValueError(
            f"from_json: expected a JSON string, got {type(value).__name__}"
        )
    try:
        return json.loads(value, parse_constant=_reject_json_constant)
    except json.JSONDecodeError as exc:
        raise ValueError(f"from_json: invalid JSON: {exc}") from exc


def _filter_upper(value: Any) -> str:
    """Return *value* uppercased."""
    if not isinstance(value, str):
        raise ValueError(f"upper: expected a string value, got {type(value).__name__}")
    return value.upper()


def _filter_lower(value: Any) -> str:
    """Return *value* lowercased."""
    if not isinstance(value, str):
        raise ValueError(f"lower: expected a string value, got {type(value).__name__}")
    return value.lower()


def _filter_split(value: Any, separator: str) -> list[str]:
    """Split *value* on *separator* into a list of strings."""
    if not isinstance(value, str):
        raise ValueError(f"split: expected a string value, got {type(value).__name__}")
    if not isinstance(separator, str):
        raise ValueError(
            f"split: expected a string separator, got {type(separator).__name__}"
        )
    if separator == "":
        raise ValueError("split: separator must not be empty")
    return value.split(separator)


def _filter_length(value: Any) -> int:
    """Return the length of a list or string."""
    if isinstance(value, (list, str)):
        return len(value)
    raise ValueError(
        "length: expected a list or string, got "
        f"{type(value).__name__} (mappings are not supported)"
    )


def _filter_to_json(value: Any) -> str:
    """Serialize *value* to a JSON string — the inverse of ``from_json``."""
    _check_json_keys(value)
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"to_json: value is not JSON-serializable: {exc}") from exc


def _check_json_keys(value: Any) -> None:
    """Raise ``ValueError`` if any mapping reachable from *value* has a"""
    seen: set[int] = set()
    stack: list[Any] = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if id(item) in seen:
                continue
            seen.add(id(item))
            for key, sub_value in item.items():
                if not isinstance(key, str):
                    raise ValueError(
                        "to_json: mapping keys must be strings, got "
                        f"{type(key).__name__}: {key!r}"
                    )
                stack.append(sub_value)
        elif isinstance(item, (list, tuple)):
            if id(item) in seen:
                continue
            seen.add(id(item))
            stack.extend(item)


@dataclass(frozen=True)
class FilterSpec:
    """One pipe filter and the number of explicit arguments it accepts."""

    function: Callable[..., Any]
    min_args: int
    max_args: int
    usage: str = ""


def call_form_ok(spec: FilterSpec, arg_count: int, has_parens: bool) -> bool:
    """Whether a call with *arg_count* arguments is valid for *spec*."""
    if has_parens:
        return max(1, spec.min_args) <= arg_count <= spec.max_args
    return spec.min_args == 0


FILTER_TABLE: Mapping[str, FilterSpec] = MappingProxyType({
    "default": FilterSpec(_filter_default, 0, 1, "default or default('x')"),
    "when": FilterSpec(_filter_when, 1, 1, "when(cond)"),
    "get": FilterSpec(_filter_get, 1, 1, "get('key')"),
    "join": FilterSpec(_filter_join, 1, 1, "join('sep')"),
    "map": FilterSpec(_filter_map, 1, 1, "map('attr')"),
    "contains": FilterSpec(_filter_contains, 1, 1, "contains('s')"),
    "split": FilterSpec(_filter_split, 1, 1, "split('sep')"),
    "from_json": FilterSpec(_filter_from_json, 0, 0, "from_json"),
    "upper": FilterSpec(_filter_upper, 0, 0, "upper"),
    "lower": FilterSpec(_filter_lower, 0, 0, "lower"),
    "length": FilterSpec(_filter_length, 0, 0, "length"),
    "to_json": FilterSpec(_filter_to_json, 0, 0, "to_json"),
})


_REGISTERED_FILTERS = tuple(FILTER_TABLE)


def _expected_filters() -> str:
    """Build the expected-filter diagnostic from the built-in table."""
    usages = [
        spec.usage for spec in FILTER_TABLE.values()
    ]
    if not usages:
        return "expected one of no filters"
    if len(usages) == 1:
        return f"expected one of {usages[0]}"
    return "expected one of " + ", ".join(usages[:-1]) + ", or " + usages[-1]
