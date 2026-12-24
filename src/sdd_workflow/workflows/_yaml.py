"""Depth-bounded safe YAML helpers with optional libyaml acceleration."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

_MAX_YAML_DEPTH = 256

try:
    from yaml._yaml import CParser as _CParser  # type: ignore[import-not-found]
    from yaml.composer import Composer as _Composer
    from yaml.constructor import SafeConstructor as _SafeConstructor
    from yaml.resolver import Resolver as _Resolver

    class _BoundedCLoader(_Composer, _CParser, _SafeConstructor, _Resolver):
        """libyaml-backed safe loader with a Python-enforced nesting depth cap.

        PyYAML's stock ``CSafeLoader`` recurses inside Cython's C composer and
        can overflow the C stack (SIGSEGV) on pathologically nested documents.
        Placing ``Composer`` ahead of ``CParser`` keeps libyaml's C scanner
        and parser while enforcing ``_MAX_YAML_DEPTH`` in Python so excessive
        nesting raises ``RecursionError`` deterministically.
        """

        _MAX_DEPTH = _MAX_YAML_DEPTH

        def __init__(self, stream: Any) -> None:
            _CParser.__init__(self, stream)
            _Composer.__init__(self)
            _SafeConstructor.__init__(self)
            _Resolver.__init__(self)
            self._depth = 0

        def compose_node(self, parent: Any, index: Any) -> Any:
            self._depth += 1
            if self._depth > self._MAX_DEPTH:
                raise RecursionError("YAML nesting depth exceeded")
            try:
                return super().compose_node(parent, index)
            finally:
                self._depth -= 1

    _SAFE_LOADER: type = _BoundedCLoader
except ImportError:
    _SAFE_LOADER = yaml.SafeLoader

_SAFE_DUMPER: type = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


def fast_safe_load(source: Any) -> Any:
    """Safely load YAML, returning a fresh mutable object graph."""
    try:
        return yaml.load(source, Loader=_SAFE_LOADER)
    except yaml.scanner.ScannerError as exc:
        if "exceeded maximum nesting depth" in str(exc):
            raise RecursionError("YAML nesting depth exceeded") from exc
        raise


def fast_safe_dump(
    data: Any,
    *,
    sort_keys: bool = False,
    allow_unicode: bool = False,
) -> str:
    """Safely dump YAML using libyaml when available."""
    return yaml.dump(
        data,
        Dumper=_SAFE_DUMPER,
        sort_keys=sort_keys,
        allow_unicode=allow_unicode,
    )


@lru_cache(maxsize=128)
def load_cached_yaml(source: str) -> Any:
    """Parse an immutable YAML string with LRU caching.

    Callers MUST treat the returned object graph as read-only and copy any
    mutable subtrees before storing them in mutable state or returning them
    to external callers.
    """
    return fast_safe_load(source)
