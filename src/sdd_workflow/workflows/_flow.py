"""Decision-table flow: a deterministic state machine for workflow definitions.

A ``flow`` step holds four tables (issue #132):

``scenarios``
    Rows matched against one classification value. The Engine binds exactly
    one row per run and persists that binding.
``artifacts``
    Named current values. Each producer state maps result paths to fields.
    The Engine resolves the latest settled production instead of YAML
    fallback chains.
``loops``
    Single-entry state groups with iteration limits and progress checks.
``states``
    ``command``, ``gate`` and ``validate`` states reuse the existing step
    implementations. ``decide`` and ``scenario`` states route inline. ``on``
    maps an outcome, gate choice or validate outcome to the next state.

Values are literals or references: ``"$inputs.goal"``, ``"$<artifact>.<field>"``,
``"$scenario.<column>"``, ``"$steps.<state>.<path>"`` and ``"$self.<path>"``.
``{"$ref": "...", "default": value}`` supplies a literal default and
``"${ref}"`` interpolates inside a string. The Engine materializes a state's
literal configuration before executing it, so step implementations never
evaluate expressions or user data.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any

END = "end"
FLOW_ONLY_KEYS = frozenset({"transitions", "on", "next", "select", "params", "rules", "summary", "stage"})
STATE_TYPES = frozenset({"command", "gate", "validate", "decide", "scenario"})
EXECUTED_TYPES = frozenset({"command", "gate", "validate"})
VALUE_KEYS = {
    "command": ("binding",),
    "gate": ("message", "options", "binding", "persist"),
    "validate": ("inputs", "persist"),
}
RECORD_ROOTS = {
    "result": ("output", "result"),
    "data": ("output", "data"),
    "persisted": ("output", "persisted"),
    "request": ("output", "request"),
    "choice": ("output", "choice"),
    "decisions": ("output", "decisions"),
    "evidence": ("output", "evidence"),
    "gate_id": ("output", "gate_id"),
    "valid": ("output", "valid"),
    "output": ("output",),
    "status": ("status",),
}
GUARD_OPS = frozenset(
    {"all", "any", "not", "eq", "ne", "in", "not_in", "empty", "present", "truthy", "search",
     "settled", "settled_after", "settled_in", "repeat"}
)
FAIL = "fail"
_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_INTERPOLATION = re.compile(r"\$\{([^}]+)\}")
_MAX_ROUTE_HOPS = 64


class FlowError(ValueError):
    """A flow definition or runtime routing error."""


def is_empty(value: Any) -> bool:
    """Missing values: ``None`` and ``""`` (the same rule as the ``default`` filter)."""
    return value is None or value == ""


def _blank(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def dig(value: Any, path: str | list[str]) -> Any:
    parts = path.split(".") if isinstance(path, str) else path
    for part in parts:
        if part == "":
            continue
        if isinstance(value, dict):
            value = value.get(part)
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def dig_record(record: Any, path: str) -> Any:
    if not isinstance(record, dict):
        return None
    if not path:
        return record
    head, _, rest = path.partition(".")
    root = RECORD_ROOTS.get(head)
    if root is None:
        return dig(record, path)
    return dig(dig(record, list(root)), rest)


def interpolate_text(value: Any) -> str:
    return "" if value is None else str(value)


def state_type(state: Any) -> str:
    return state.get("type", "command") if isinstance(state, dict) else ""


class FlowRuntime:
    """Resolve values, routes and loop accounting from a flow node's settled history."""

    def __init__(
        self,
        config: dict[str, Any],
        inputs: dict[str, Any],
        children: list[tuple[str, dict[str, Any] | None]],
        flow_state: dict[str, Any] | None,
    ) -> None:
        self.config = config
        self.inputs = inputs
        self.states: dict[str, Any] = config.get("states") or {}
        self.artifacts: dict[str, Any] = config.get("artifacts") or {}
        self.loops: dict[str, Any] = config.get("loops") or {}
        self.children = children
        self.flow_state = deepcopy(flow_state) if isinstance(flow_state, dict) else {}
        self.flow_state.setdefault("loops", {})
        self._memo: dict[str, Any] = {}

    # -- history ------------------------------------------------------------

    def latest(self, state_id: str) -> dict[str, Any] | None:
        for name, record in reversed(self.children):
            if name == state_id and record is not None:
                return record
        return None

    def last_index(self, state_id: str) -> int | None:
        for index in range(len(self.children) - 1, -1, -1):
            name, record = self.children[index]
            if name == state_id and record is not None:
                return index
        return None

    def iteration_start(self, loop_id: str) -> int:
        instance = self.flow_state["loops"].get(loop_id)
        if not isinstance(instance, dict):
            return len(self.children) + 1
        return int(instance["iteration_start"])

    def scenario_row(self) -> dict[str, Any] | None:
        bound = self.flow_state.get("scenario")
        rows = (self.config.get("scenarios") or {}).get("rows") or []
        return next((row for row in rows if row.get("id") == bound), None)

    # -- values -------------------------------------------------------------

    def ref(self, path: str, self_record: Any = None) -> Any:
        head, _, rest = path.partition(".")
        if head == "inputs":
            return dig(self.inputs, rest)
        if head == "scenario":
            return dig(self.scenario_row(), rest)
        if head == "steps":
            state_id, _, sub = rest.partition(".")
            return dig_record(self.latest(state_id), sub)
        if head == "self":
            return dig_record(self_record, rest)
        if head in self.artifacts:
            value = self.artifact(head)
            return dig(value, rest) if rest else value
        raise FlowError(f"unknown reference ${path}")

    def value(self, spec: Any, self_record: Any = None) -> Any:
        if isinstance(spec, str):
            if spec.startswith("$$"):
                return spec[1:]
            if spec.startswith("$") and not spec.startswith("${"):
                return deepcopy(self.ref(spec[1:], self_record))
            if "${" in spec:
                return _INTERPOLATION.sub(
                    lambda m: interpolate_text(self.ref(m.group(1).strip().lstrip("$"), self_record)),
                    spec,
                )
            return spec
        if isinstance(spec, dict):
            if "$ref" in spec:
                resolved = self.ref(str(spec["$ref"]).lstrip("$"), self_record)
                if is_empty(resolved) and "default" in spec:
                    return self.value(spec["default"], self_record)
                return deepcopy(resolved)
            if "$literal" in spec:
                return deepcopy(spec["$literal"])
            if "$test" in spec:
                return self.guard(spec["$test"], self_record)
            if "$case" in spec:
                for rule in spec["$case"]:
                    if self.guard(rule.get("when"), self_record):
                        return self.value(rule.get("value"), self_record)
                return None
            if "$pluck" in spec:
                items = self.value(spec["$pluck"].get("from"), self_record)
                key = str(spec["$pluck"].get("field") or "")
                if not isinstance(items, list):
                    return []
                return [dig(item, key) if isinstance(item, dict) else item for item in items]
            return {key: self.value(item, self_record) for key, item in spec.items()}
        if isinstance(spec, list):
            return [self.value(item, self_record) for item in spec]
        return deepcopy(spec)

    def guard(self, spec: Any, self_record: Any = None) -> bool:
        if spec is None:
            return True
        if not isinstance(spec, dict) or len(spec) != 1:
            raise FlowError(f"invalid guard {spec!r}")
        op, arg = next(iter(spec.items()))
        if op == "all":
            return all(self.guard(item, self_record) for item in arg)
        if op == "any":
            return any(self.guard(item, self_record) for item in arg)
        if op == "not":
            return not self.guard(arg, self_record)
        if op == "settled":
            return self.last_index(arg) is not None
        if op == "settled_after":
            first, second = (self.last_index(name) for name in arg)
            return first is not None and (second is None or first > second)
        if op == "settled_in":
            found = self.last_index(arg[0])
            return found is not None and found >= self.iteration_start(arg[1])
        if op == "repeat":
            instance = self.flow_state["loops"].get(arg)
            return isinstance(instance, dict) and instance["iterations"] > 1
        if op in {"empty", "present", "truthy"}:
            value = self.value(arg, self_record)
            if op == "truthy":
                return bool(value)
            return _blank(value) if op == "empty" else not _blank(value)
        left, right = (self.value(item, self_record) for item in arg)
        if op == "eq":
            return left == right
        if op == "ne":
            return left != right
        if op == "in":
            return isinstance(right, list) and left in right
        if op == "not_in":
            return not (isinstance(right, list) and left in right)
        if op == "search":
            return re.search(str(right), "" if left is None else str(left)) is not None
        raise FlowError(f"unknown guard operator {op!r}")

    # -- artifacts ----------------------------------------------------------

    def _scope_start(self, spec: dict[str, Any]) -> int | None:
        if spec.get("after") is not None:
            found = self.last_index(spec["after"])
            return -1 if found is None else found + 1
        for key, field in (("within", "start"), ("within_iteration", "iteration_start")):
            loop_id = spec.get(key)
            if loop_id is None:
                continue
            instance = self.flow_state["loops"].get(loop_id)
            if not isinstance(instance, dict):
                return len(self.children) + 1
            return int(instance[field])
        return None

    def productions(self, spec: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        producers = spec.get("producers") or []
        default_start = self._scope_start(spec)
        starts = {
            item["state"]: (self._scope_start(item) if self._has_scope(item) else default_start)
            for item in producers
        }
        found = []
        for producer in producers:
            name = producer["state"]
            index = self.last_index(name)
            if index is None:
                continue
            start = starts[name]
            if start is not None and index < start:
                continue
            record = self.children[index][1]
            if record.get("status") != "completed":
                continue
            if not self.guard(producer.get("when"), record):
                continue
            found.append((index, producer, record))
        if spec.get("order") != "priority":
            found.sort(key=lambda item: item[0], reverse=True)
        return [(producer, record) for _, producer, record in found]

    @staticmethod
    def _has_scope(spec: dict[str, Any]) -> bool:
        return any(key in spec for key in ("after", "within", "within_iteration"))

    def field(self, record: dict[str, Any], path_spec: Any) -> Any:
        if isinstance(path_spec, dict) and "value" in path_spec:
            return deepcopy(path_spec["value"])
        if isinstance(path_spec, list):
            for item in path_spec:
                found = self.field(record, item)
                if not is_empty(found):
                    return found
            return None
        return deepcopy(dig_record(record, str(path_spec)))

    def artifact(self, name: str) -> Any:
        if name in self._memo:
            return self._memo[name]
        spec = self.artifacts[name]
        if "value" in spec:
            self._memo[name] = None
            result = self.value(spec["value"])
            self._memo[name] = result
            return result
        productions = self.productions(spec)
        result: dict[str, Any] = {}
        if spec.get("merge", "fields") == "record":
            if productions:
                producer, record = productions[0]
                result = {
                    key: self.field(record, path)
                    for key, path in (producer.get("fields") or {}).items()
                }
        else:
            for key in artifact_fields(spec):
                for producer, record in productions:
                    if key not in (producer.get("fields") or {}):
                        continue
                    found = self.field(record, producer["fields"][key])
                    if not is_empty(found):
                        result[key] = found
                        break
        self._memo[name] = result
        return result

    # -- routing ------------------------------------------------------------

    def selector(self, state: dict[str, Any], record: dict[str, Any]) -> Any:
        if "select" in state:
            return self.value(state["select"], record)
        kind = state_type(state)
        if kind == "command":
            return dig_record(record, "result.outcome")
        if kind == "gate":
            return dig_record(record, "choice")
        data = dig_record(record, "data")
        return data.get("outcome") if isinstance(data, dict) else None

    def resolve_target(self, spec: Any, record: Any = None) -> str:
        if isinstance(spec, str):
            if spec == FAIL:
                raise FlowError("routed to 'fail'")
            if spec.startswith("$"):
                target = self.value(spec, record)
                if not isinstance(target, str) or not target:
                    raise FlowError(f"dynamic target {spec} resolved to {target!r}")
                return target
            return spec
        if isinstance(spec, dict):
            if not self.guard(spec.get("when"), record):
                raise FlowError("no route matched")
            return self.resolve_target(spec["to"], record)
        if isinstance(spec, list):
            for rule in spec:
                if self.guard(rule.get("when"), record):
                    return self.resolve_target(rule["to"], record)
            raise FlowError("no route rule matched")
        raise FlowError(f"invalid route {spec!r}")

    def route(self, state_id: str, record: dict[str, Any]) -> str:
        state = self.states[state_id]
        if "next" in state:
            return self.resolve_target(state["next"], record)
        selected = self.selector(state, record)
        table = _transition_table(state) or {}
        key = selected if isinstance(selected, str) and selected in table else "*"
        if key not in table:
            raise FlowError(f"State {state_id!r} has no transition for {selected!r}")
        try:
            return self.resolve_target(table[key], record)
        except FlowError as exc:
            raise FlowError(f"State {state_id!r} transition {key!r}: {exc}") from None

    def bind_scenario(self, state_id: str) -> str:
        state = self.states[state_id]
        table = self.config.get("scenarios") or {}
        selected = self.value(table.get("select"))
        rows = [row for row in table.get("rows") or [] if selected in (row.get("match") or [])]
        if len(rows) != 1:
            if "on_unmatched" not in state:
                raise FlowError(
                    f"Scenario state {state_id!r}: classification {selected!r} matched {len(rows)} rows"
                )
            return self.resolve_target(state["on_unmatched"])
        self.flow_state["scenario"] = rows[0]["id"]
        self._memo.clear()
        return self.resolve_target(state.get("next", END))

    def advance(self, settled: str | None, record: dict[str, Any] | None) -> tuple[str, list[str]]:
        """Return the next executed state (or ``end``) and the inline states visited on the way."""
        hops: list[str] = []
        source = settled
        if settled is None:
            target = self.config["start"]
        else:
            target = self.route(settled, record or {})
        while True:
            target = self._enter(source, target)
            if target == END:
                return END, hops
            if target not in self.states:
                raise FlowError(f"unknown target state {target!r}")
            kind = state_type(self.states[target])
            if kind in EXECUTED_TYPES:
                return target, hops
            if len(hops) >= _MAX_ROUTE_HOPS:
                raise FlowError("routing did not reach an executable state")
            hops.append(target)
            source = target
            if kind == "decide":
                try:
                    target = self.resolve_target(self.states[target]["rules"])
                except FlowError as exc:
                    raise FlowError(f"Decide state {source!r}: {exc}") from None
            else:
                target = self.bind_scenario(target)

    # -- loops --------------------------------------------------------------

    def _progress(self, loop: dict[str, Any]) -> str:
        value = self.value(loop.get("progress") or [])
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, default=str)

    def _enter(self, source: str | None, target: str) -> str:
        position = len(self.children)
        for loop_id, loop in self.loops.items():
            if loop.get("entry") != target:
                continue
            instances = self.flow_state["loops"]
            instance = instances.get(loop_id)
            back_edge = (
                isinstance(instance, dict)
                and source is not None
                and source in set(loop.get("states") or [])
            )
            if not back_edge:
                fresh = {"start": position, "iteration_start": position, "iterations": 1, "progress": []}
                if loop.get("progress_initial") and loop.get("progress"):
                    fresh["progress"] = [self._progress(loop)]
                instances[loop_id] = fresh
                self._memo.clear()
                continue
            limit = int(loop.get("max_iterations", 10))
            if instance["iterations"] >= limit:
                exhausted = loop.get("on_exhausted", "fail")
                if isinstance(exhausted, dict):
                    return self._enter(source, exhausted["exit"])
                raise FlowError(
                    f"Loop {loop_id!r} exhausted max_iterations ({limit}) while condition remained true."
                )
            if loop.get("progress"):
                digest = self._progress(loop)
                if digest in instance["progress"]:
                    raise FlowError(
                        f"Loop {loop_id!r} made no progress: progress key repeated {digest} "
                        f"before iteration {instance['iterations'] + 1}."
                    )
                instance["progress"] = [*instance["progress"], digest]
            instance["iterations"] += 1
            instance["iteration_start"] = position
            self._memo.clear()
        return target

    # -- materialization ----------------------------------------------------

    def materialize(self, state_id: str) -> dict[str, Any]:
        state = self.states[state_id]
        kind = state_type(state)
        config: dict[str, Any] = {"id": state_id, "type": kind}
        for key, item in state.items():
            if key in FLOW_ONLY_KEYS or key in {"id", "type"}:
                continue
            config[key] = self.value(item) if key in VALUE_KEYS.get(kind, ()) else deepcopy(item)
        if kind == "command" and "params" in state:
            params = self.value(state["params"])
            config["input"] = {"args": json.dumps(params, ensure_ascii=False, allow_nan=False)}
        return config


def artifact_fields(spec: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for producer in spec.get("producers") or []:
        for key in producer.get("fields") or {}:
            if key not in names:
                names.append(key)
    return names


# -- static validation ---------------------------------------------------------


def _refs_in(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, str):
        if value.startswith("$$"):
            return found
        if value.startswith("$") and not value.startswith("${"):
            found.append(value[1:])
        found.extend(m.group(1).strip().lstrip("$") for m in _INTERPOLATION.finditer(value))
    elif isinstance(value, dict):
        if "$literal" in value:
            return found
        if "$test" in value:
            return found
        if "$ref" in value:
            found.append(str(value["$ref"]).lstrip("$"))
            if "default" in value:
                found.extend(_refs_in(value["default"]))
            return found
        if "$case" in value:
            for rule in value["$case"] if isinstance(value["$case"], list) else []:
                if isinstance(rule, dict):
                    found.extend(_refs_in(rule.get("value")))
            return found
        if "$pluck" in value:
            source = value["$pluck"]
            return _refs_in(source.get("from")) if isinstance(source, dict) else found
        for item in value.values():
            found.extend(_refs_in(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_refs_in(item))
    return found


def _guard_values(
    spec: Any,
    where: str,
    errors: list[str],
    *,
    states: dict[str, Any] | None = None,
    loops: dict[str, Any] | None = None,
) -> list[Any]:
    if spec is None:
        return []
    if not isinstance(spec, dict) or len(spec) != 1:
        errors.append(f"{where}: a guard must be a mapping with exactly one operator")
        return []
    op, arg = next(iter(spec.items()))
    if op not in GUARD_OPS:
        errors.append(f"{where}: unknown guard operator {op!r}")
        return []
    if op in {"all", "any"}:
        if not isinstance(arg, list) or not arg:
            errors.append(f"{where}.{op}: expected a non-empty list of guards")
            return []
        values: list[Any] = []
        for index, item in enumerate(arg):
            values.extend(
                _guard_values(item, f"{where}.{op}[{index}]", errors, states=states, loops=loops)
            )
        return values
    if op == "not":
        return _guard_values(arg, f"{where}.not", errors, states=states, loops=loops)
    if op == "settled":
        if not isinstance(arg, str) or (states is not None and arg not in states):
            errors.append(f"{where}.settled: unknown state {arg!r}")
        elif states is not None and state_type(states[arg]) not in EXECUTED_TYPES:
            errors.append(f"{where}.settled: state {arg!r} does not settle a result")
        return []
    if op == "settled_after":
        if not isinstance(arg, list) or len(arg) != 2 or not all(isinstance(x, str) for x in arg):
            errors.append(f"{where}.settled_after: expected [state, other_state]")
        elif states is not None:
            for item in arg:
                if item not in states:
                    errors.append(f"{where}.settled_after: unknown state {item!r}")
                elif state_type(states[item]) not in EXECUTED_TYPES:
                    errors.append(f"{where}.settled_after: state {item!r} does not settle a result")
        return []
    if op == "settled_in":
        if not isinstance(arg, list) or len(arg) != 2 or not all(isinstance(x, str) for x in arg):
            errors.append(f"{where}.settled_in: expected [state, loop]")
        else:
            if states is not None:
                if arg[0] not in states:
                    errors.append(f"{where}.settled_in: unknown state {arg[0]!r}")
                elif state_type(states[arg[0]]) not in EXECUTED_TYPES:
                    errors.append(f"{where}.settled_in: state {arg[0]!r} does not settle a result")
            if loops is not None and arg[1] not in loops:
                errors.append(f"{where}.settled_in: unknown loop {arg[1]!r}")
        return []
    if op == "repeat":
        if not isinstance(arg, str) or (loops is not None and arg not in loops):
            errors.append(f"{where}.repeat: unknown loop {arg!r}")
        return []
    if op in {"empty", "present", "truthy"}:
        return [arg]
    if not isinstance(arg, list) or len(arg) != 2:
        errors.append(f"{where}.{op}: expected [left, right]")
        return []
    if op == "search":
        try:
            re.compile(str(arg[1]))
        except re.error as exc:
            errors.append(f"{where}.search: invalid pattern: {exc}")
    return list(arg)


def _value_guards(value: Any, where: str, out: list[tuple[str, Any]]) -> None:
    """Collect guards embedded in ``$test`` / ``$case`` value forms."""
    if isinstance(value, dict):
        if "$test" in value:
            out.append((f"{where}.$test", value["$test"]))
            return
        if "$case" in value:
            rules = value["$case"]
            if not isinstance(rules, list) or not rules:
                out.append((f"{where}.$case", {"invalid": rules}))
                return
            for index, rule in enumerate(rules):
                if isinstance(rule, dict):
                    out.append((f"{where}.$case[{index}].when", rule.get("when")))
                    _value_guards(rule.get("value"), f"{where}.$case[{index}].value", out)
            return
        for key, item in value.items():
            if key == "$literal":
                return
            _value_guards(item, where, out)
    elif isinstance(value, list):
        for item in value:
            _value_guards(item, where, out)


def _literal_options(spec: Any) -> list[Any] | None:
    if isinstance(spec, list) and not _refs_in(spec):
        return spec
    if isinstance(spec, dict) and isinstance(spec.get("$case"), list):
        union: list[Any] = []
        for rule in spec["$case"]:
            values = rule.get("value") if isinstance(rule, dict) else None
            if not isinstance(values, list) or _refs_in(values):
                return None
            union.extend(item for item in values if item not in union)
        return union
    return None


def _targets(spec: Any, where: str, errors: list[str], guards: list[tuple[str, Any]]) -> list[str]:
    if isinstance(spec, str):
        return [spec]
    if isinstance(spec, dict):
        if "to" not in spec:
            errors.append(f"{where}: a route rule needs 'to'")
            return []
        guards.append((f"{where}.when", spec.get("when")))
        return _targets(spec["to"], f"{where}.to", errors, guards)
    if isinstance(spec, list):
        if not spec:
            errors.append(f"{where}: empty route list")
            return []
        found: list[str] = []
        seen_guards: dict[str, str] = {}
        for index, rule in enumerate(spec):
            if not isinstance(rule, dict) or "to" not in rule:
                errors.append(f"{where}[{index}]: a route rule needs 'to'")
                continue
            if "when" not in rule and index < len(spec) - 1:
                errors.append(
                    f"{where}[{index}]: unconditional rule before the end makes later rules unreachable"
                )
            if "when" in rule:
                key = json.dumps(rule["when"], sort_keys=True, ensure_ascii=False, default=str)
                dest = json.dumps(rule["to"], sort_keys=True, ensure_ascii=False, default=str)
                if key in seen_guards:
                    kind_msg = "duplicate" if seen_guards[key] == dest else "conflicting"
                    errors.append(f"{where}[{index}]: {kind_msg} route rule for the same 'when' guard")
                else:
                    seen_guards[key] = dest
            guards.append((f"{where}[{index}].when", rule.get("when")))
            found.extend(_targets(rule["to"], f"{where}[{index}].to", errors, guards))
        if isinstance(spec[-1], dict) and "when" in spec[-1]:
            errors.append(f"{where}: the last rule must be unconditional so every case has a route")
        return found
    errors.append(f"{where}: invalid route {spec!r}")
    return []


def _transition_table(state: dict[str, Any]) -> Any:
    if "transitions" in state:
        return state["transitions"]
    return state.get("on")


def _executed_config(state: dict[str, Any], state_id: str) -> dict[str, Any]:
    """A placeholder literal config for reusing a step implementation's own validation."""

    def placeholder(value: Any) -> Any:
        if isinstance(value, str) and (value.startswith("$") or "${" in value):
            return "placeholder"
        if isinstance(value, dict):
            if "$ref" in value or "$literal" in value:
                return "placeholder"
            if "$test" in value:
                return False
            if "$pluck" in value:
                return ["placeholder"]
            if "$case" in value:
                cases = value["$case"]
                if isinstance(cases, list) and cases and isinstance(cases[0], dict):
                    return placeholder(cases[0].get("value"))
                return "placeholder"
            return {key: placeholder(item) for key, item in value.items()}
        if isinstance(value, list):
            return [placeholder(item) for item in value]
        return value

    kind = state_type(state)
    config = {"id": state_id, "type": kind}
    for key, item in state.items():
        if key in FLOW_ONLY_KEYS or key is True or key in {"id", "type"}:
            continue
        config[key] = placeholder(item)
    if kind == "gate":
        literal_opts = _literal_options(state.get("options"))
        if literal_opts is not None:
            config["options"] = literal_opts
        elif not isinstance(config.get("options"), list):
            config["options"] = ["placeholder", "reject"]
    if kind == "command" and "params" in state:
        config["input"] = {"args": "{}"}
    return config


def validate_flow(
    config: dict[str, Any],
    *,
    input_defs: dict[str, Any] | None = None,
    registry: Any = None,
) -> list[str]:
    """Statically check a flow's tables; diagnostics name the table, row and field."""
    from . import STEP_REGISTRY

    flow_id = config.get("id", "?")
    errors: list[str] = []
    prefix = f"flow {flow_id!r}"
    states = config.get("states")
    if not isinstance(states, dict) or not states:
        return [f"{prefix} > states: expected a non-empty mapping"]
    artifacts = config.get("artifacts") or {}
    loops = config.get("loops") or {}
    scenarios = config.get("scenarios")
    if not isinstance(artifacts, dict):
        errors.append(f"{prefix} > artifacts: expected a mapping")
        artifacts = {}
    if not isinstance(loops, dict):
        errors.append(f"{prefix} > loops: expected a mapping")
        loops = {}
    unknown_keys = sorted(
        set(config) - {"id", "type", "start", "states", "artifacts", "loops", "scenarios", "description"}
    )
    if unknown_keys:
        errors.append(f"{prefix}: unknown field(s) {unknown_keys}")

    columns: set[str] = set()
    rows: list[dict[str, Any]] = []
    if scenarios is not None:
        if not isinstance(scenarios, dict) or not isinstance(scenarios.get("rows"), list):
            errors.append(f"{prefix} > scenarios: expected a mapping with a 'rows' list")
        else:
            rows = [row for row in scenarios["rows"] if isinstance(row, dict)]
            for row in rows:
                columns.update(row)

    def check_ref(path: str, where: str) -> None:
        head, _, rest = path.partition(".")
        if head == "inputs":
            if not rest:
                errors.append(f"{where}: reference ${path} needs a field")
                return
            input_name = rest.split(".", 1)[0]
            if input_defs is not None and input_name not in input_defs:
                errors.append(f"{where}: undeclared workflow input {input_name!r} in ${path}")
            return
        if head == "self":
            if not rest:
                errors.append(f"{where}: reference ${path} needs a field")
            return
        if head == "scenario":
            column = rest.split(".", 1)[0]
            if scenarios is None:
                errors.append(f"{where}: ${path} needs a scenarios table")
            elif column not in columns:
                errors.append(f"{where}: unknown scenario column {column!r}")
            return
        if head == "steps":
            state_id = rest.split(".", 1)[0]
            if state_id not in states:
                errors.append(f"{where}: unknown state {state_id!r} in ${path}")
            elif state_type(states[state_id]) not in EXECUTED_TYPES:
                errors.append(f"{where}: state {state_id!r} in ${path} does not settle a result")
            return
        if head in artifacts:
            field = rest.split(".", 1)[0]
            spec = artifacts[head]
            if field and isinstance(spec, dict) and "value" not in spec and field not in artifact_fields(spec):
                errors.append(f"{where}: artifact {head!r} has no field {field!r}")
            return
        errors.append(f"{where}: unknown reference ${path}")

    def check_guard(guard_value: Any, gwhere: str) -> None:
        for item in _guard_values(guard_value, gwhere, errors, states=states, loops=loops):
            check_values(item, gwhere)

    def check_values(value: Any, where: str) -> None:
        if isinstance(value, str):
            for path in _refs_in(value):
                check_ref(path, where)
            return
        if isinstance(value, list):
            for index, item in enumerate(value):
                check_values(item, f"{where}[{index}]")
            return
        if isinstance(value, dict):
            if "$literal" in value:
                return
            if "$test" in value:
                check_guard(value["$test"], f"{where}.$test")
                return
            if "$ref" in value:
                check_ref(str(value["$ref"]).lstrip("$"), f"{where}.$ref")
                if "default" in value:
                    check_values(value["default"], f"{where}.default")
                return
            if "$case" in value:
                rules = value["$case"]
                if not isinstance(rules, list) or not rules:
                    errors.append(f"{where}.$case: expected a non-empty list of cases")
                    return
                for index, rule in enumerate(rules):
                    if not isinstance(rule, dict) or "value" not in rule:
                        errors.append(f"{where}.$case[{index}]: expected a mapping with 'value'")
                        continue
                    if "when" not in rule and index < len(rules) - 1:
                        errors.append(
                            f"{where}.$case[{index}]: unconditional case before the end makes later cases unreachable"
                        )
                    check_guard(rule.get("when"), f"{where}.$case[{index}].when")
                    check_values(rule.get("value"), f"{where}.$case[{index}].value")
                return
            if "$pluck" in value:
                pluck = value["$pluck"]
                if not isinstance(pluck, dict) or "from" not in pluck or not isinstance(pluck.get("field"), str):
                    errors.append(f"{where}.$pluck: expected {{from, field}}")
                    return
                check_values(pluck.get("from"), f"{where}.$pluck.from")
                return
            for key, item in value.items():
                check_values(item, f"{where} > {key}")

    def check_scope(spec: dict[str, Any], where: str) -> None:
        scope_keys = [key for key in ("within", "within_iteration", "after") if key in spec]
        if len(scope_keys) > 1:
            errors.append(f"{where}: conflicting scope keys {scope_keys}; declare at most one")
        for key in ("within", "within_iteration"):
            if key in spec and spec[key] not in loops:
                errors.append(f"{where} > {key}: unknown loop {spec[key]!r}")
        if "after" in spec and spec["after"] not in states:
            errors.append(f"{where} > after: unknown state {spec['after']!r}")

    # artifacts
    for name, spec in artifacts.items():
        where = f"{prefix} > artifacts > {name}"
        if not isinstance(name, str) or not _NAME.fullmatch(name) or name in {"inputs", "scenario", "steps", "self"}:
            errors.append(f"{where}: invalid artifact name")
            continue
        if isinstance(spec, dict) and "value" in spec:
            if set(spec) - {"value", "summary"}:
                errors.append(f"{where}: a derived artifact only declares 'value'")
            check_values(spec["value"], f"{where} > value")
            continue
        if not isinstance(spec, dict) or not isinstance(spec.get("producers"), list) or not spec["producers"]:
            errors.append(f"{where}: expected a mapping with a non-empty 'producers' list")
            continue
        if spec.get("merge", "fields") not in {"fields", "record"}:
            errors.append(f"{where} > merge: expected 'fields' or 'record'")
        if spec.get("order", "recency") not in {"recency", "priority"}:
            errors.append(f"{where} > order: expected 'recency' or 'priority'")
        check_scope(spec, where)
        seen_producers: set[str] = set()
        for index, producer in enumerate(spec["producers"]):
            pwhere = f"{where} > producers[{index}]"
            if not isinstance(producer, dict) or producer.get("state") not in states:
                errors.append(f"{pwhere}: unknown producer state {producer.get('state') if isinstance(producer, dict) else producer!r}")
                continue
            if producer["state"] in seen_producers:
                errors.append(f"{pwhere}: duplicate producer state {producer['state']!r}")
            seen_producers.add(producer["state"])
            if state_type(states[producer["state"]]) not in EXECUTED_TYPES:
                errors.append(f"{pwhere}: producer {producer['state']!r} does not settle a result")
            if not isinstance(producer.get("fields"), dict) or not producer["fields"]:
                errors.append(f"{pwhere} > fields: expected a non-empty mapping")
            check_scope(producer, pwhere)
            check_guard(producer.get("when"), f"{pwhere} > when")

    # loops
    for loop_id, loop in loops.items():
        where = f"{prefix} > loops > {loop_id}"
        if not isinstance(loop, dict):
            errors.append(f"{where}: expected a mapping")
            continue
        members = loop.get("states")
        if not isinstance(members, list) or not members:
            errors.append(f"{where} > states: expected a non-empty list")
            members = []
        for member in members:
            if member not in states:
                errors.append(f"{where} > states: unknown state {member!r}")
        if loop.get("entry") not in members:
            errors.append(f"{where} > entry: must be one of the loop's states")
        limit = loop.get("max_iterations", 10)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            errors.append(f"{where} > max_iterations: expected a positive integer")
        if loop.get("on_exhausted", "fail") != "fail":
            exhausted = loop.get("on_exhausted")
            if not isinstance(exhausted, dict) or exhausted.get("exit") not in states:
                errors.append(f"{where} > on_exhausted: expected 'fail' or {{exit: <state>}}")
            elif exhausted["exit"] in members:
                errors.append(f"{where} > on_exhausted: the exit state must be outside the loop")
        check_values(loop.get("progress"), f"{where} > progress")

    # scenarios
    if rows:
        where = f"{prefix} > scenarios"
        check_values(scenarios.get("select"), f"{where} > select")
        if "select" not in scenarios:
            errors.append(f"{where} > select: required")
        ids: set[str] = set()
        matched: dict[str, str] = {}
        classifier = scenarios.get("classifier")
        allowed = None
        if classifier is not None:
            cstate = states.get(classifier)
            if not isinstance(cstate, dict) or state_type(cstate) != "command":
                errors.append(f"{where} > classifier: unknown command state {classifier!r}")
            else:
                allowed = set(cstate.get("outcomes") or [])
        for index, row in enumerate(rows):
            rwhere = f"{where} > rows[{index}]"
            row_id = row.get("id")
            if not isinstance(row_id, str) or not row_id:
                errors.append(f"{rwhere} > id: required")
                continue
            rwhere = f"{where} > {row_id}"
            if row_id in ids:
                errors.append(f"{rwhere}: duplicate scenario id")
            ids.add(row_id)
            match = row.get("match")
            if not isinstance(match, list) or not match:
                errors.append(f"{rwhere} > match: expected a non-empty list")
                match = []
            for value in match:
                if value in matched:
                    errors.append(
                        f"{rwhere} > match: {value!r} conflicts with scenario {matched[value]!r}"
                    )
                matched[value] = row_id
                if allowed is not None and value not in allowed:
                    errors.append(f"{rwhere} > match: {value!r} is not an outcome of {classifier!r}")
            for column in scenarios.get("state_columns") or []:
                target = row.get(column)
                values = target if isinstance(target, list) else [target]
                for item in values:
                    if item is not None and item != END and item not in states:
                        errors.append(f"{rwhere} > {column}: unknown state {item!r}")
            analysis = row.get("analysis")
            if analysis is not None:
                if not isinstance(analysis, dict) or "command" not in analysis:
                    errors.append(f"{rwhere} > analysis: expected {{command, mode}}")
                elif not any(
                    state_type(s) == "command"
                    and s.get("command") == analysis.get("command")
                    and s.get("mode") == analysis.get("mode")
                    for s in states.values()
                ):
                    errors.append(
                        f"{rwhere} > analysis: no state calls {analysis.get('command')} / {analysis.get('mode')}"
                    )

    # states
    if config.get("start") not in states:
        errors.append(f"{prefix} > start: unknown state {config.get('start')!r}")
    edges: dict[str, set[str]] = {}
    for state_id, state in states.items():
        where = f"{prefix} > states > {state_id}"
        if not isinstance(state_id, str) or not state_id or ":" in state_id:
            errors.append(f"{where}: invalid state id")
            continue
        if not isinstance(state, dict):
            errors.append(f"{where}: expected a mapping")
            continue
        kind = state_type(state)
        if kind not in STATE_TYPES:
            errors.append(f"{where} > type: {kind!r} is not a flow state type ({', '.join(sorted(STATE_TYPES))})")
            continue
        guards: list[tuple[str, Any]] = []
        targets: list[str] = []
        if True in state:
            errors.append(
                f"{where}: unquoted YAML 1.1 key 'on' was parsed as boolean True; use 'transitions'"
            )
            continue
        if kind in EXECUTED_TYPES:
            impl = STEP_REGISTRY.get(kind)
            for message in impl.validate(_executed_config(state, state_id)) if impl else ():
                errors.append(f"{where}: {message}")
            for key in VALUE_KEYS.get(kind, ()):
                check_values(state.get(key), f"{where} > {key}")
            if kind == "command":
                if "input" in state:
                    errors.append(f"{where} > input: use structured 'params'; the Engine builds the JSON args")
                elif not isinstance(state.get("params"), dict):
                    errors.append(f"{where} > params: expected a mapping of command parameters")
                else:
                    if (
                        isinstance(state.get("command"), str)
                        and state["command"].startswith("sdd.")
                        and isinstance(state.get("mode"), str)
                        and "mode" in state["params"]
                        and state["params"]["mode"] != state["mode"]
                    ):
                        errors.append(
                            f"{where} > params > mode: {state['params']['mode']!r} does not match state mode {state['mode']!r}"
                        )
                    check_values(state.get("params"), f"{where} > params")
            if kind == "gate" and isinstance(state.get("verdict_input"), str) and state["verdict_input"]:
                if input_defs is not None and state["verdict_input"] not in input_defs:
                    errors.append(
                        f"{where} > verdict_input: undeclared workflow input {state['verdict_input']!r}"
                    )
            has_table = "transitions" in state or "on" in state
            if "transitions" in state and "on" in state:
                errors.append(f"{where}: use 'transitions', not both 'transitions' and 'on'")
            if "next" in state and has_table:
                errors.append(f"{where}: use either 'next' or 'transitions'")
            table_key = "transitions" if "transitions" in state else "on"
            table_raw = _transition_table(state)
            if "next" in state:
                targets.extend(_targets(state["next"], f"{where} > next", errors, guards))
            elif isinstance(table_raw, dict) and table_raw:
                table = table_raw
                for key, spec in table.items():
                    targets.extend(_targets(spec, f"{where} > {table_key} > {key}", errors, guards))
                covered = set(table)
                if "*" not in covered:
                    if kind == "command":
                        declared = list(state.get("outcomes") or [])
                        missing = [item for item in declared if item not in covered]
                        if not declared:
                            errors.append(f"{where} > {table_key}: declare 'outcomes' or add a '*' route")
                        for item in missing:
                            errors.append(f"{where} > {table_key}: outcome {item!r} has no transition")
                    elif kind == "gate":
                        options = _literal_options(state.get("options"))
                        if isinstance(options, list):
                            for item in options:
                                if item not in covered and not (item == "reject" and state.get("on_reject") == "abort"):
                                    errors.append(f"{where} > {table_key}: option {item!r} has no transition")
                        else:
                            errors.append(f"{where} > {table_key}: dynamic options need a '*' route")
                        if state.get("allow_text"):
                            errors.append(f"{where} > {table_key}: free-text answers need a '*' route")
                    else:
                        errors.append(f"{where} > {table_key}: add a '*' route for unlisted outcomes")
                if kind == "command":
                    declared = set(state.get("outcomes") or [])
                    for key in table:
                        if key != "*" and declared and key not in declared:
                            errors.append(f"{where} > {table_key} > {key}: not a declared outcome")
            else:
                errors.append(f"{where}: missing transitions ('transitions' or 'next')")
            if "select" in state:
                check_values(state["select"], f"{where} > select")
        elif kind == "decide":
            rules = state.get("rules")
            if not isinstance(rules, list) or not rules:
                errors.append(f"{where} > rules: expected a non-empty list")
            else:
                targets.extend(_targets(rules, f"{where} > rules", errors, guards))
        elif kind == "scenario":
            if scenarios is None:
                errors.append(f"{where}: a scenario state needs a scenarios table")
            for key in ("next", "on_unmatched"):
                if key not in state:
                    errors.append(f"{where} > {key}: required")
                else:
                    targets.extend(_targets(state[key], f"{where} > {key}", errors, guards))
        for gwhere, guard_value in guards:
            check_guard(guard_value, gwhere)
        resolved: set[str] = set()
        for target in targets:
            if isinstance(target, str) and target.startswith("$scenario."):
                column = target.split(".", 2)[1]
                check_ref(target[1:], f"{where} > route")
                if column not in (scenarios or {}).get("state_columns", []):
                    errors.append(f"{where} > route: scenario column {column!r} is not declared in state_columns")
                for row in rows:
                    item = row.get(column)
                    if isinstance(item, str):
                        resolved.add(item)
            elif isinstance(target, str) and target.startswith("$"):
                errors.append(f"{where} > route: dynamic targets must use a scenario state column")
            elif target in {END, FAIL}:
                continue
            elif target not in states:
                errors.append(f"{where} > route: unknown target {target!r}")
            else:
                resolved.add(target)
        edges[state_id] = resolved

    # single-entry loops
    for loop_id, loop in loops.items():
        if not isinstance(loop, dict):
            continue
        members = set(loop.get("states") or [])
        for source, targets in edges.items():
            if source in members:
                continue
            for target in targets:
                if target in members and target != loop.get("entry"):
                    errors.append(
                        f"{prefix} > loops > {loop_id}: state {source!r} enters member {target!r} "
                        f"instead of entry {loop.get('entry')!r}"
                    )

    # reachability
    for loop in loops.values():
        if isinstance(loop, dict) and isinstance(loop.get("on_exhausted"), dict):
            edges.setdefault(loop.get("entry"), set()).add(loop["on_exhausted"].get("exit"))
    start = config.get("start")
    if start in states:
        seen = {start}
        stack = [start]
        while stack:
            for target in edges.get(stack.pop(), ()):
                if target in states and target not in seen:
                    seen.add(target)
                    stack.append(target)
        for state_id in states:
            if state_id not in seen:
                errors.append(f"{prefix} > states > {state_id}: unreachable from start")
    return errors


def flow_scenarios(config: dict[str, Any]) -> dict[str, Any] | None:
    """The scenario table as shared with the Skill."""
    table = config.get("scenarios")
    return deepcopy(table) if isinstance(table, dict) else None
