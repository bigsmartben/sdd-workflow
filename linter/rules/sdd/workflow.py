"""Static checks of the built-in decision-table SDD workflow. Do not run commands or evaluate user input."""

from __future__ import annotations

from typing import Any

from linter.diagnostics import Finding
from sdd_workflow.workflows._flow import (
    END,
    EXECUTED_TYPES,
    FAIL,
    FlowRuntime,
    _transition_table,
    state_type,
)
from sdd_workflow.workflows.engine import WorkflowDefinition, validate_workflow
from sdd_workflow.workflows.step.validate import ALLOWED_CHECKS


PACKAGE_REVIEWS = {f"validate-{kind}-qa-coverage": kind for kind in ("bug", "research", "refactor")}

EXITS = {
    "persist-deliver-exit": ("deliver_exit", "deliver", "sdd"),
    "persist-bug-exit": ("accept_repair_exit", "bug", "sdd"),
    "persist-refactor-exit": ("refactor_exit", "refactor", "refactor"),
    "validate-accept-exit": ("accept_exit", "accept", "accept"),
}

DECISIONS = {
    "review-initial-governance": ("GOVERNANCE_DECISION", "approve-governance"),
    "review-feature-governance": ("GOVERNANCE_DECISION", "approve-governance"),
    "review-governance-summary": ("GOVERNANCE_DECISION", "confirm-spec"),
    "confirm-cleanup-plan": ("CLEANUP_CONFIRMATION", "confirm-plan"),
    "authorize-delivery": ("DELIVERY_AUTHORIZATION", "authorize-delivery"),
    "confirm-partial-auth": ("DELIVERY_AUTHORIZATION", "authorize-selected-scope"),
    "upstream-reentry-gate": ("DELIVERY_AUTHORIZATION", "authorize-expanded-scope"),
    "authorize-research-delivery": ("REVIEW_APPROVAL", "approve"),
    "review-refactor-plan": ("REFACTOR_AUTHORIZATION", "approve"),
    "review-bug-triage": ("FIX_AUTHORIZATION", "approve-all approve-partial"),
    "collect-uat-feedback": ("ACCEPTANCE_SIGNOFF", "confirm-and-signoff"),
    "confirm-signoff": ("ACCEPTANCE_SIGNOFF", "signoff-release signoff-batch signoff-item"),
}

REQUIRED_SCENARIOS = {
    "SPECIFY",
    "ARCHITECTURE",
    "DELIVER",
    "RESEARCH",
    "REFACTOR",
    "BUG",
    "ACCEPT",
    "AUDIT",
    "CLEANUP",
    "UNRESOLVED",
}


def walk(sequence, parents=()):
    """Yield every step (and every state inside a ``flow`` step) with its ancestry."""
    for step in sequence:
        if not isinstance(step, dict):
            continue
        yield step, parents
        if step.get("type") == "flow" and isinstance(step.get("states"), dict):
            flow_ancestry = (*parents, (step.get("id", "flow"), "states"))
            for state_id, state in step["states"].items():
                if isinstance(state, dict):
                    yield {"id": state_id, **state}, flow_ancestry
        for branch in ("steps", "then", "else"):
            yield from walk(step.get(branch, []), (*parents, (step["id"], branch)))
        for key, branch in (step.get("cases") or {}).items():
            yield from walk(branch, (*parents, (step["id"], key)))


def _contains_legacy_templates(value: Any, location: str) -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            errors.extend(_contains_legacy_templates(child, f"{location}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(_contains_legacy_templates(child, f"{location}[{index}]"))
    elif isinstance(value, str) and ("{{" in value or "}}" in value):
        errors.append(f"{location}: legacy '{{{{ ... }}}}' template expression is forbidden in decision-table YAML")
    return errors


def _normalize_ref(value: Any) -> str | None:
    if isinstance(value, str) and value.startswith("$") and not value.startswith(("$$", "${")):
        return value[1:]
    if isinstance(value, dict) and "$ref" in value and len(value) <= 2 and set(value) <= {"$ref", "default"}:
        return str(value["$ref"]).lstrip("$")
    return None


def _ref_with_default(value: Any) -> tuple[str | None, Any]:
    if isinstance(value, str) and value.startswith("$") and not value.startswith(("$$", "${")):
        return value[1:], None
    if isinstance(value, dict) and "$ref" in value:
        return str(value["$ref"]).lstrip("$"), value.get("default")
    return None, None


def _provenance(value: Any, artifacts: dict[str, Any], seen: set[str] | None = None) -> set[str]:
    """Collect every producer state referenced directly or through ``artifacts``."""
    visited = set() if seen is None else seen
    found: set[str] = set()
    if isinstance(value, str):
        if value.startswith("$") and not value.startswith(("$$", "${")):
            parts = value[1:].split(".")
            if parts[0] == "steps" and len(parts) > 1:
                found.add(parts[1])
            elif parts[0] in artifacts and parts[0] not in visited:
                found |= _artifact_provenance(parts[0], parts[1] if len(parts) > 1 else None, artifacts, visited | {parts[0]})
    elif isinstance(value, dict):
        if "$literal" in value:
            return found
        if "$ref" in value:
            found |= _provenance("$" + str(value["$ref"]).lstrip("$"), artifacts, visited)
            if "default" in value:
                found |= _provenance(value["default"], artifacts, visited)
            return found
        for item in value.values():
            found |= _provenance(item, artifacts, visited)
    elif isinstance(value, list):
        for item in value:
            found |= _provenance(item, artifacts, visited)
    return found


def _artifact_provenance(name: str, field: str | None, artifacts: dict[str, Any], visited: set[str]) -> set[str]:
    spec = artifacts.get(name)
    if not isinstance(spec, dict):
        return set()
    if "value" in spec:
        return _provenance(spec["value"], artifacts, visited)
    found: set[str] = set()
    for producer in spec.get("producers") or []:
        if not isinstance(producer, dict):
            continue
        fields = producer.get("fields") or {}
        if field is None or field in fields:
            state_id = producer.get("state")
            if isinstance(state_id, str):
                found.add(state_id)
        found |= _provenance(producer.get("when"), artifacts, visited)
    return found


def _guard_requires(guard: Any, predicate: Any, artifacts: dict[str, Any] | None = None) -> bool:
    """True when *guard* logically entails *predicate* (expanding derived ``$test`` artifacts)."""
    if guard is None:
        return False
    if guard == predicate:
        return True
    if not isinstance(guard, dict) or len(guard) != 1:
        return False
    op, arg = next(iter(guard.items()))
    if op == "all" and isinstance(arg, list):
        return any(_guard_requires(item, predicate, artifacts) for item in arg)
    if op == "any" and isinstance(arg, list) and arg:
        return all(_guard_requires(item, predicate, artifacts) for item in arg)
    if op == "truthy" and isinstance(arg, str) and arg.startswith("$") and artifacts:
        art = artifacts.get(arg[1:])
        if isinstance(art, dict) and isinstance(art.get("value"), dict) and "$test" in art["value"]:
            return _guard_requires(art["value"]["$test"], predicate, artifacts)
    return False


def _state_edges(
    flow: dict[str, Any],
) -> list[tuple[str, str, str | None, Any]]:
    """Return ``(src, dst, key, guard)`` for every state transition in *flow*."""
    states = flow.get("states") or {}
    scenarios = flow.get("scenarios") or {}
    rows = [r for r in (scenarios.get("rows") or []) if isinstance(r, dict)]
    edges: list[tuple[str, str, str | None, Any]] = []

    def emit_target(src: str, spec: Any, key: str | None, guard: Any) -> None:
        if isinstance(spec, str):
            if spec.startswith("$scenario."):
                col = spec.split(".", 2)[1]
                for row in rows:
                    dst = row.get(col)
                    if isinstance(dst, str):
                        edges.append((src, dst, key, guard))
            else:
                edges.append((src, spec, key, guard))
        elif isinstance(spec, dict) and "to" in spec:
            combined = (
                spec.get("when")
                if guard is None
                else {"all": [guard, spec["when"]]}
                if spec.get("when") is not None
                else guard
            )
            emit_target(src, spec["to"], key, combined)
        elif isinstance(spec, list):
            for rule in spec:
                if isinstance(rule, dict) and "to" in rule:
                    combined = (
                        rule.get("when")
                        if guard is None
                        else {"all": [guard, rule["when"]]}
                        if rule.get("when") is not None
                        else guard
                    )
                    emit_target(src, rule["to"], key, combined)

    for state_id, state in states.items():
        if not isinstance(state, dict):
            continue
        kind = state_type(state)
        if kind in EXECUTED_TYPES:
            if "next" in state:
                emit_target(state_id, state["next"], None, None)
            else:
                table = _transition_table(state) or {}
                if isinstance(table, dict):
                    for key, spec in table.items():
                        emit_target(state_id, spec, str(key), None)
        elif kind == "decide":
            for rule in state.get("rules") or []:
                if isinstance(rule, dict) and "to" in rule:
                    emit_target(state_id, rule["to"], None, rule.get("when"))
        elif kind == "scenario":
            for key in ("next", "on_unmatched"):
                if key in state:
                    emit_target(state_id, state[key], key, None)
    for loop in (flow.get("loops") or {}).values():
        if isinstance(loop, dict) and isinstance(loop.get("on_exhausted"), dict):
            entry = loop.get("entry")
            exit_state = loop["on_exhausted"].get("exit")
            if isinstance(entry, str) and isinstance(exit_state, str):
                edges.append((entry, exit_state, "on_exhausted", None))
    return edges


def _reachable(
    start: str,
    edges: list[tuple[str, str, str | None, Any]],
    *,
    block_states: set[str] = frozenset(),
    block_edge=None,
) -> set[str]:
    if start in block_states:
        return set()
    seen = {start}
    stack = [start]
    by_src: dict[str, list[tuple[str, str | None, Any]]] = {}
    for src, dst, key, guard in edges:
        by_src.setdefault(src, []).append((dst, key, guard))
    while stack:
        current = stack.pop()
        for dst, key, guard in by_src.get(current, ()):
            if dst in {END, FAIL} or dst in seen or dst in block_states:
                continue
            if block_edge is not None and block_edge(current, dst, key, guard):
                continue
            seen.add(dst)
            stack.append(dst)
    return seen


def _rec(
    *,
    result: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    persisted: dict[str, Any] | None = None,
    request: dict[str, Any] | None = None,
    choice: str | None = None,
    decisions: list[Any] | None = None,
    evidence: list[str] | None = None,
    valid: bool = True,
    status: str = "completed",
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if result is not None:
        out["result"] = result
    if data is not None:
        out["data"] = data
    if persisted is not None:
        out["persisted"] = persisted
    if request is not None:
        out["request"] = request
    if choice is not None:
        out["choice"] = choice
    if decisions is not None:
        out["decisions"] = decisions
    if evidence is not None:
        out["evidence"] = evidence
    out["valid"] = valid
    return {"status": status, "output": out}


def check_decisions(flow: dict[str, Any], states: dict[str, Any]) -> list[str | Finding]:
    errors: list[str | Finding] = []
    for name, (kind, choices) in DECISIONS.items():
        gate = states.get(name, {})
        actions = gate.get("persist", [])
        records = [a for a in actions if isinstance(a, dict) and a.get("kind") == "record_decision" and a.get("decision_kind") == kind]
        approved = {c for record in records for c in record.get("when_choices", [])}
        options = gate.get("options", [])
        if (state_type(gate) != "gate" or gate.get("record_decisions") is not True
                or approved != set(choices.split()) or not isinstance(options, list) or not approved <= set(options)):
            errors.append(f"{name}: missing or misrouted {kind} decision")
        for record in records:
            if kind != "GOVERNANCE_DECISION" and not record.get("digest_files"):
                errors.append(f"{name}: {kind} must bind digest_files")
            if name == "review-refactor-plan":
                source = "steps.validate-refactor-qa-coverage.data."
                for field, key in (("object_id", "package_id"), ("version", "revision"),
                                   ("included", "scope.included"), ("excluded", "scope.excluded")):
                    if _normalize_ref(record.get(field)) != source + key:
                        errors.append(Finding("SDD101", "workflows/sdd/workflow.yml",
                                              f"{name}.{field} must bind the reviewed {key}"))
            if name == "confirm-partial-auth":
                if record.get("verdict") != "PARTIAL_APPROVE" or any(
                    _normalize_ref(record.get(key)) != f"steps.collect-partial-scope.persisted.{key}"
                    for key in ("included", "excluded")
                ):
                    errors.append(Finding("SDD101", "workflows/sdd/workflow.yml",
                                          f"{name}: partial scope must match the selected inclusions and exclusions"))
    prototype = states.get("review-prototype", {})
    actions = [a for a in prototype.get("persist", []) if isinstance(a, dict) and a.get("kind") == "settle_review"]
    expected = {"confirm-prototype", "approve-and-build"}
    for intent in ("design", "ask", "build"):
        rt = FlowRuntime(flow, {"goal": "g", "delivery_intent": intent}, [], None)
        options = rt.value(prototype.get("options", []))
        approvals = {"confirm-prototype"} if intent == "design" else expected
        if not isinstance(options, list) or set(options) & expected != approvals:
            errors.append(f"review-prototype: wrong approval options for {intent}")
    if (state_type(prototype) != "gate" or prototype.get("strict_choice") is not True
            or prototype.get("record_decisions") is not True
            or len(actions) != 1 or set(actions[0].get("when_choices", [])) != expected):
        errors.append("review-prototype: settlement requires explicit prototype approval")
    return errors


def check_entry(root, raw):
    bundled = {p.name for p in (root / "workflows").iterdir() if p.is_dir()}
    if bundled != {"sdd"}:
        yield f"only workflows/sdd may ship, found {sorted(bundled)}"
    for key, value in {"id": "sdd", "version": "6.0.0", "entry_input": "goal",
                       "entry_skill": "sdd-workflow", "max_steps": 200}.items():
        if raw["workflow"].get(key) != value:
            yield f"workflow.{key} must be {value}"
    if "integrations" in raw.get("requires", {}):
        yield "integration dependencies are forbidden"
    steps = raw.get("steps")
    if not isinstance(steps, list) or len(steps) != 1 or not isinstance(steps[0], dict) or steps[0].get("type") != "flow":
        yield "workflows/sdd/workflow.yml must declare a single root 'flow' decision-table step"
    for msg in _contains_legacy_templates(raw, "workflow"):
        yield msg
    text = str(raw)
    for token in ("DIRECT_FIX", "sdd.triage", "sdd-tasks", "sdd-cleanup", "approve-and-authorize",
                  "delivery_obligations (with id,", "verification_layer,"):
        if token in text:
            yield f"retired workflow reference {token}"


def check_workflow(workflow: WorkflowDefinition, roles: dict) -> list[str | Finding]:
    errors: list[str | Finding] = list(validate_workflow(workflow))

    def need(name: str, ok: bool, reason: str, code: str = "SDD501") -> None:
        if not ok:
            errors.append(Finding(code, "workflows/sdd/workflow.yml", f"{name}: {reason}"))

    need("inputs", list(workflow.inputs) == ["goal", "delivery_intent"]
         and workflow.inputs.get("goal") == {"type": "string", "required": True}
         and workflow.inputs.get("delivery_intent") == {"type": "string", "default": "ask"},
         "require goal and optional delivery_intent only, delivery must not be authorized by default", "SDD101")

    if len(workflow.steps) != 1 or not isinstance(workflow.steps[0], dict) or workflow.steps[0].get("type") != "flow":
        need("sdd", False, "bundled workflow must be a single decision-table flow")
        return errors

    flow = workflow.steps[0]
    errors.extend(_contains_legacy_templates(flow, "sdd"))
    if not isinstance(flow.get("states"), dict) or not isinstance(flow.get("start"), str):
        return errors

    states: dict[str, dict[str, Any]] = flow["states"]
    artifacts: dict[str, dict[str, Any]] = flow.get("artifacts") or {}
    loops: dict[str, dict[str, Any]] = flow.get("loops") or {}
    scenarios: dict[str, Any] = flow.get("scenarios") or {}
    start: str = flow["start"]
    edges = _state_edges(flow)

    # Scenario table invariants
    rows = {r["id"]: r for r in (scenarios.get("rows") or []) if isinstance(r, dict) and "id" in r}
    need("scenarios", scenarios.get("classifier") == "classify-goal"
         and _normalize_ref(scenarios.get("select")) == "classification.outcome"
         and set(rows) == REQUIRED_SCENARIOS,
         "scenario table must cover all classify-goal scenarios")
    classify_outcomes = set(states.get("classify-goal", {}).get("outcomes") or [])
    matched_outcomes = {m for r in rows.values() for m in (r.get("match") or [])}
    need("scenarios", classify_outcomes == matched_outcomes,
         "scenario table must partition every classify-goal outcome")
    for scen_id, expected_op, expected_mode in (
        ("SPECIFY", "sdd.specify", "AUTHOR"),
        ("BUG", "sdd.bug", "TRIAGE"),
        ("RESEARCH", "sdd.research", "INVESTIGATE"),
        ("REFACTOR", "sdd.refactor", "SPECIFY"),
    ):
        analysis = (rows.get(scen_id) or {}).get("analysis") or {}
        need(f"scenarios.{scen_id}", analysis == {"command": expected_op, "mode": expected_mode}
             and bool((rows.get(scen_id) or {}).get("confirm"))
             and all(g in states and state_type(states[g]) == "gate" for g in rows[scen_id]["confirm"]),
             f"must declare {expected_op} / {expected_mode} and valid confirmation gates")

    # Command / role coverage & Stage 05-07 gate prohibition
    used = {s["command"] for s in states.values() if state_type(s) == "command"}
    need("commands", used == set(roles["commands"]) and {roles["commands"][x]["role"] for x in used}
         == set(roles["roles"]), "all registered commands and roles must be reachable")

    sdd_cycle_states = set((loops.get("sdd-cycle") or {}).get("states") or [])
    need("sdd-cycle", "evaluate-cycle" in sdd_cycle_states and loops.get("sdd-cycle", {}).get("entry") == "engineering-check",
         "autonomous engineering loop must run from engineering-check through evaluate-cycle")
    for name, step in states.items():
        kind = state_type(step)
        need(name, kind not in {"shell", "prompt"} and "integration" not in step,
             "unified steps must be shell-, prompt- and integration-free")
        if kind == "gate":
            need(name, name not in sdd_cycle_states and step.get("stage") not in {"05", "06", "07"},
                 "no human gates inside Stages 05-07")
        if kind == "validate":
            need(name, step["check"] in ALLOWED_CHECKS, "unregistered validator")
            if step["check"] in {"stage05_review_snapshot", "validate_qa_coverage", "task_completion",
                                 "deliver_exit", "accept_repair_exit", "refactor_exit", "evaluate_cycle"}:
                need(name, type(step.get("inputs", {}).get("acceptance_version")) is int
                     and step["inputs"]["acceptance_version"] == 1, "acceptance_version must be 1", "SDD601")

    for loop_name in ("cleanup", "sdd-cycle", "delivery-lifecycle", "plan-audit", "review-cycle"):
        need(loop_name, (loops.get(loop_name) or {}).get("on_exhausted", "fail") == "fail",
             "retry exhaustion must fail")

    def validate_state(name: str, check: str) -> dict[str, Any]:
        step = states.get(name, {})
        need(name, state_type(step) == "validate" and step.get("check") == check, f"expected validate {check}")
        return step.get("inputs", {})

    def command_state(name: str, operation: str, mode: str) -> dict[str, Any]:
        step = states.get(name, {})
        need(name, (state_type(step), step.get("command"), step.get("mode")) == ("command", operation, mode),
             f"expected {operation} {mode}")
        return step

    def bind_code(field: str) -> str:
        if field in {"expected_review_snapshot", "contract_digest", "proposal_digest", "scope_snapshot_digest",
                     "rule_decisions", "verification_request", "verified_exit", "review_context", "target_digest",
                     "repair_entry", "plan_review", "governance_fingerprint"}:
            return "SDD601"
        if field in {"qa_review_result", "scope_snapshot", "validate_contract_data"}:
            return "SDD401"
        if field in {"evidence_records", "test_reports", "closeout_evidence"}:
            return "SDD301"
        return "SDD501"

    def bound_ref(name: str, field: str, value: Any, expected_ref: str, *, default: Any = "__no_default__") -> None:
        ref, actual_default = _ref_with_default(value)
        ok = ref == expected_ref and (default == "__no_default__" or actual_default == default)
        need(name, ok, f"{field} must bind ${expected_ref}", bind_code(field))

    def consumes(name: str, data: dict[str, Any], expected: dict[str, str]) -> None:
        for field, sources in expected.items():
            prov = _provenance(data.get(field), artifacts)
            for source in sources.split():
                need(name, source in prov, f"{field} missing {source} binding", bind_code(field))

    def dominates(source: str, target: str, *, origin: str | None = None, reason: str | None = None) -> None:
        root = start if origin is None else origin

        def requires_settled(g: Any) -> bool:
            if _guard_requires(g, {"settled": source}, artifacts):
                return True
            return any(
                _guard_requires(g, {"settled_in": [source, loop_id]}, artifacts)
                for loop_id in loops
            )

        without = _reachable(
            root,
            edges,
            block_states={source},
            block_edge=lambda _u, _v, _k, g: requires_settled(g),
        )
        need(target, target not in without, reason or f"must be gated by {source}")

    def gated_by_transition(target: str, source: str, allowed_keys: set[str], *, origin: str | None = None) -> None:
        root = start if origin is None else origin
        without = _reachable(
            root,
            edges,
            block_edge=lambda u, _v, k, _g: u == source and k in allowed_keys,
        )
        need(target, target not in without, f"must be gated by {source} ({sorted(allowed_keys)})")

    def gated_by_guard(target: str, label: str, predicate: dict[str, Any], *, origin: str | None = None) -> None:
        root = start if origin is None else origin
        without = _reachable(
            root,
            edges,
            block_edge=lambda _u, _v, _k, g: _guard_requires(g, predicate, artifacts),
        )
        need(target, target not in without, f"must be gated by {label}")

    def gated_by_outcome(target: str, source: str, outcomes: set[str], *, origin: str | None = None) -> None:
        root = start if origin is None else origin
        state_ref_result = f"$steps.{source}.result.outcome"
        state_ref_data = f"$steps.{source}.data.outcome"

        def guard_entails_outcome(g: Any) -> bool:
            if not isinstance(g, dict) or len(g) != 1:
                return False
            op, arg = next(iter(g.items()))
            if op == "all" and isinstance(arg, list):
                return any(guard_entails_outcome(item) for item in arg)
            if op == "any" and isinstance(arg, list) and arg:
                return all(guard_entails_outcome(item) for item in arg)
            if op == "eq" and isinstance(arg, list) and len(arg) == 2 and arg[0] in (state_ref_result, state_ref_data):
                return arg[1] in outcomes
            if op == "in" and isinstance(arg, list) and len(arg) == 2 and arg[0] in (state_ref_result, state_ref_data):
                return isinstance(arg[1], list) and bool(arg[1]) and set(arg[1]) <= outcomes
            return False

        def matches_edge(u: str, _v: str, k: str | None, g: Any) -> bool:
            if u == source and k in outcomes:
                return True
            return guard_entails_outcome(g)

        without = _reachable(root, edges, block_edge=matches_edge)
        need(target, target not in without, f"must be gated by {source}")

    for name, step in states.items():
        kind = state_type(step)
        if kind == "gate":
            for action in step.get("persist", []):
                if action["kind"] == "record_decision":
                    need(name, name in DECISIONS and action.get("decision_kind") == DECISIONS[name][0],
                         "unmapped decision writer")
                if action["kind"] == "settle_review":
                    need(name, name == "review-prototype", "review settlement outside the prototype gate")
                if action["kind"] == "freeze_contract":
                    need(name, action.get("target_state") == "ABANDONED", "direct freeze bypasses review")
        if name == "validate-stage03-qa-coverage":
            need(name, step.get("persist") == {"review": "non_ui"}, "non-UI settlement must follow QA")
        elif name == "verify-deliver-auth":
            need(name, step.get("persist") == {"review": "existing"}, "existing reviews require authorization validation")
        elif name in PACKAGE_REVIEWS:
            need(name, step.get("persist") == {"review": "package"}
                 and step.get("check") == "validate_qa_coverage"
                 and step.get("inputs", {}).get("target_kind") == PACKAGE_REVIEWS[name],
                 "package settlement requires the matching QA check")
        elif kind == "validate" and (step.get("persist") or step["check"].endswith("_exit")):
            need(name, name in EXITS or (name == "validate-experiment-exit" and not step.get("persist")),
                 "unmapped exit or state persistence")
        if kind != "command":
            continue
        op, mode = step["command"], step["mode"]
        outcomes = set(roles["commands"][op]["modes"][mode]["outcomes"])
        declared = set(step.get("outcomes", []))
        need(name, bool(declared) and declared <= outcomes, "undeclared command outcome")
        allowed_writers = {
            ("sdd.implement", "EXECUTE"): {"implement", "resume-implement"},
            ("sdd.implement", "CLEANUP_APPLY"): {"cleanup-apply"},
            ("sdd.converge", "VERIFY"): {"converge"},
            ("sdd.research", "EVALUATE"): {"evaluate-experiment"},
        }
        if (op, mode) in allowed_writers:
            need(name, name in allowed_writers[op, mode], f"unreviewed {op} {mode} path")
        if op in {"sdd.tasks", "sdd.specify", "sdd.govern", "sdd.refactor", "sdd.bug", "sdd.research",
                  "sdd.implement", "sdd.converge"} and mode not in {"CLASSIFY", "PROPOSE", "AUDIT", "CLEANUP_APPLY"}:
            if name not in {"clarify-goal-questions", "derive-prerequisites", "investigate-gap"}:
                optional = set(step.get("evidence_optional_for", []))
                exceptions = {"NEEDS_CLARIFICATION", "NEEDS_DECISION", "NEEDS_EVIDENCE", "NEEDS_PREREQUISITES",
                              "BLOCKED", "SCOPE_EXCEEDED", "SCOPE_EXPANSION_REQUIRED", "CONTRACT_CONFLICT",
                              "UNCHANGED", "NOTHING_TO_CLEAN", "NO_FIX_REQUIRED", "BASELINE_INSUFFICIENT"}
                need(name, step.get("require_evidence") is True and optional <= exceptions & declared,
                     "successful outcomes must require evidence", "SDD301")

    errors.extend(check_decisions(flow, states))

    # Cleanup & Audit
    command_state("audit-readonly", "sdd.converge", "AUDIT")
    command_state("cleanup-plan", "sdd.refactor", "CLEANUP_PLAN")
    command_state("cleanup-apply", "sdd.implement", "CLEANUP_APPLY")
    gated_by_transition("check-cleanup-plan-drift", "cleanup-plan", {"PLAN_READY"})
    gated_by_transition("cleanup-apply", "confirm-cleanup-plan", {"confirm-plan"})
    gated_by_outcome("cleanup-apply", "check-cleanup-plan-drift", {"PLAN_VALID"})
    gated_by_outcome("check-cleanup-post", "cleanup-apply", {"CLEAN"})
    for name, phase in (("check-cleanup-plan-drift", "pre_apply"), ("check-cleanup-post", "post_apply")):
        data = validate_state(name, "cleanup_plan_check")
        without_plan = _reachable(
            start,
            edges,
            block_edge=lambda u, _v, k, _g: u == "cleanup-plan" and k == "PLAN_READY",
        )
        need(name, data.get("phase") == phase and name not in without_plan,
             f"cleanup requires a {phase} check on the confirmed plan")
        bound_ref(name, "planned_paths", data.get("planned_paths"), "steps.cleanup-plan.result.planned_paths")
        bound_ref(name, "expected_base_commit", data.get("expected_base_commit"), "steps.cleanup-plan.result.base_commit")

    for name, action in (("collect-partial-scope", "parse_scope_selection"), ("collect-uat-feedback", "record_uat_round")):
        need(name, any(p.get("kind") == action for p in states.get(name, {}).get("persist", [])), f"missing {action}")

    auth = validate_state("verify-deliver-auth", "verify_authorization")
    need("verify-deliver-auth", auth.get("required_kind") == "DELIVERY_AUTHORIZATION"
         and auth.get("require_contract") is True and all(auth.get(k) for k in
         ("contract_path", "authorization_path", "review_approval_path", "requested_scope",
          "expected_governance_fingerprint")), "delivery needs contract, scope and authorization")

    baseline = validate_state("scope-baseline", "scope_snapshot")
    scope = validate_state("review-scope", "scope_snapshot")
    for name, data in (("scope-baseline", baseline), ("review-scope", scope)):
        bound_ref(name, "user_goal", data.get("user_goal"), "inputs.goal")
    bound_ref("review-scope", "effective_context", scope.get("effective_context"), "steps.scope-baseline.data.snapshot.context")
    bound_ref("review-scope", "baseline", scope.get("baseline"), "steps.scope-baseline.data.snapshot")
    consumes("review-scope", scope, {"clarification_decisions": "clarify-gate", "feedback": "collect-review-feedback"})

    draft = validate_state("validate-draft-contract", "validate_contract")
    bound_ref("validate-draft-contract", "scope_snapshot", draft.get("scope_snapshot"), "steps.review-scope.data.snapshot")
    bound_ref("validate-draft-contract", "author_request_id", draft.get("author_request_id"), "steps.specify.request.request_id")
    gated_by_guard("review-prototype", "validate-draft-contract",
                   {"eq": ["$steps.validate-draft-contract.data.prototype_applicability", "REQUIRED"]})
    gated_by_outcome("review-prototype", "validate-stage03-qa-coverage", {"VALID"})
    gated_by_outcome("review-prototype", "qa-spec-review", {"PASS", "ISSUES_FOUND"})
    binding = states.get("review-prototype", {}).get("binding", {})
    for key in ("contract_path", "contract_digest", "contract_revision", "prototype_path", "content_digests", "review_context"):
        bound_ref("review-prototype", key, binding.get(key), f"steps.validate-draft-contract.data.{key}")
    bound_ref("review-prototype", "scope_snapshot_digest", binding.get("scope_snapshot_digest"),
              "steps.review-scope.data.scope_snapshot_digest")
    bound_ref("review-prototype", "qa_coverage_status", binding.get("qa_coverage_status"),
              "steps.validate-stage03-qa-coverage.data.domain_coverage_status")
    bound_ref("review-prototype", "rule_decisions", binding.get("rule_decisions"),
              "steps.validate-stage03-qa-coverage.data.rule_decisions", default=[])
    bound_ref("review-prototype", "proposal_digest", binding.get("proposal_digest"),
              "steps.validate-draft-contract.data.proposal_digest", default="")

    for name in ("collect-uat-feedback", "confirm-signoff"):
        bound_ref(name, "acceptance", states.get(name, {}).get("binding", {}).get("acceptance"),
                  "steps.validate-accept-entry.data")

    reviewed = validate_state("verify-reviewed-delivery", "verify_authorization")
    consumes("verify-reviewed-delivery", reviewed, {
        "contract_path": "validate-draft-contract",
        "review_approval_path": "review-prototype validate-stage03-qa-coverage",
        "authorization_path": "review-prototype validate-stage03-qa-coverage",
    })

    # Feature charter check: verify with FlowRuntime across all 4 authorization cases
    gated_by_outcome("review-feature-governance", "govern-propose", {"PROPOSAL_READY"})
    for auth_children, expected_target in (
        ([], "engineering-check"),
        ([("verify-reviewed-delivery", _rec(data={"outcome": "AUTHORIZED"}))], "review-feature-governance"),
        ([("authorize-delivery", _rec(persisted={"decision_path": "decisions/DEC-002.json"}))], "review-feature-governance"),
        ([("confirm-partial-auth", _rec(persisted={"decision_path": "decisions/DEC-002.json"}))], "review-feature-governance"),
    ):
        rt = FlowRuntime(
            flow,
            {"goal": "g", "delivery_intent": "ask"},
            [("govern-propose", _rec(result={"outcome": "PROPOSAL_READY"})), *auth_children],
            None,
        )
        target = rt.resolve_target(states.get("feature-charter-check", {}).get("rules", []))
        need("feature-charter-check", target == expected_target,
             "charter review must cover every delivery authorization path")

    # Independent QA coverage checks
    allowed_context_producers = {
        "classify-goal", "reclassify-goal", "reclassify-version-mismatch", "revise-requirements-summary"
    }
    for kind, review, validator, gates in (
        ("contract", "qa-spec-review", "validate-stage03-qa-coverage", ("review-prototype",)),
        ("bug", "qa-bug-review", "validate-bug-qa-coverage", ("review-bug-triage",)),
        ("research", "qa-research-review", "validate-research-qa-coverage", ("authorize-research-delivery",)),
        ("refactor", "qa-refactor-review", "validate-refactor-qa-coverage", ("review-refactor-plan",)),
    ):
        command_state(review, "sdd.analyze", "SPEC_REVIEW")
        data = validate_state(validator, "validate_qa_coverage")
        gated_by_outcome(validator, review, {"PASS", "ISSUES_FOUND"})
        need(validator, data.get("target_kind") == kind and data.get("require_coverage_report") is True,
             "independent coverage report required")
        bound_ref(validator, "qa_review_result", data.get("qa_review_result"), f"steps.{review}.result")
        bound_ref(validator, "user_goal", data.get("user_goal"), "inputs.goal")
        ctx_prov = _provenance(data.get("effective_context"), artifacts)
        need(validator, "classify-goal" in ctx_prov and ctx_prov <= allowed_context_producers,
             "scope must come from the classified goal")
        if kind == "contract":
            need(validator, baseline.get("effective_context") == data.get("effective_context"), "scope baseline drift")
            bound_ref(validator, "scope_snapshot", data.get("scope_snapshot"), "steps.review-scope.data.snapshot")
            bound_ref(validator, "validate_contract_data", data.get("validate_contract_data"),
                      "steps.validate-draft-contract.data")
        else:
            pkg_prov = _provenance(data.get("package_path"), artifacts)
            need(validator, any(p == kind or p.startswith(f"{kind}-") for p in pkg_prov), "missing target package")
        for gate in gates:
            if kind != "contract":
                package = states.get(gate, {}).get("binding", {})
                bound_ref(gate, "target_digest", package.get("target_digest"), f"steps.{validator}.data.target_digest")
                bound_ref(gate, "review_context", package.get("review_context"), f"steps.{validator}.data.review_context")
                bound_ref(gate, "rule_decisions", package.get("rule_decisions"), f"steps.{validator}.data.rule_decisions", default=[])
            gated_by_outcome(gate, validator, {"VALID"})

    # Stage 05-06 planning, review, assignment, implementation & completion
    gated_by_guard("verify-governance-stage05", "engineering-check",
                   {"ne": ["$inputs.delivery_intent", "design"]}, origin="engineering-check")
    initial = states.get("snapshot-task-review", {}).get("inputs", {})
    for phase, assignment, execute in (
        ("task", "assign-tasks", "implement"),
        ("prereq", "reassign-after-prerequisites", "resume-implement"),
    ):
        snapshot, review, result = f"snapshot-{phase}-review", f"qa-{phase}-review", f"validate-{phase}-review"
        snap = validate_state(snapshot, "stage05_review_snapshot")
        command_state(review, "sdd.analyze", "TASK_REVIEW")
        verdict = validate_state(result, "validate_stage05_review")
        assigned = validate_state(assignment, "compute_task_assignment")
        run = command_state(execute, "sdd.implement", "EXECUTE")
        dominates(snapshot, review, origin="engineering-check")
        dominates(review, result, origin="engineering-check")
        dominates(result, assignment, origin="engineering-check")
        dominates(assignment, execute, origin="engineering-check")
        for name, data in ((snapshot, snap), (result, verdict), (assignment, assigned)):
            for key in ("authorization_ref", "authorized_refs", "excluded_refs", "contract_path", "uat_path",
                        "tasks_path", "work_kind"):
                prov = _provenance(data.get(key), artifacts)
                need(name, bool(prov) and data.get(key) == initial.get(key), f"missing or inconsistent {key}")
                if key in {"authorized_refs", "excluded_refs", "authorization_ref"}:
                    need(name, "confirm-partial-auth" in prov and "verify-deliver-auth" in prov
                         and not (prov & {"tasks", "tasks-remediate", "implement", "resume-implement",
                                          "qa-task-review", "qa-prereq-review"}),
                         f"{key} must use verified authorization", "SDD101")
        for name, data in ((assignment, assigned), (result, verdict)):
            bound_ref(name, "expected_review_snapshot", data.get("expected_review_snapshot"), f"steps.{snapshot}.data")
            bound_ref(name, "qa_review_result", data.get("qa_review_result"), f"steps.{review}.result")
        bound_ref(snapshot, "governance_fingerprint", snap.get("governance_fingerprint"),
                  "steps.verify-governance-stage05.data.fingerprint", default="")
        need(assignment, assigned.get("require_coverage_check") is True and assigned.get("require_qa_review") is True,
             "require_coverage_check and require_qa_review must be true")
        gated_by_outcome(assignment, result, {"VALID"}, origin="engineering-check")
        binding = run.get("binding", {})
        for key, field in (("assignment", "assigned_tasks"), ("scope", "authorized_refs")):
            bound_ref(execute, key, binding.get(key), f"steps.{assignment}.data.{field}", default=[])
        authorization = binding.get("authorization")
        if isinstance(authorization, dict) and "$ref" not in authorization:
            bound_ref(execute, "parent_request_id", authorization.get("parent_request_id"),
                      "steps.implement.request.request_id")
            authorization = authorization.get("authorization_ref")
        need(execute, bool(authorization) and authorization == assigned.get("authorization_ref"),
             "assignment authorization drift")

    gated_by_outcome("validate-task-review", "qa-task-review", {"PASS", "ISSUES_FOUND"}, origin="engineering-check")
    gated_by_guard("assign-tasks", "plan-audit review",
                   {"settled_in": ["validate-task-review", "plan-audit"]}, origin="engineering-check")
    gated_by_outcome("implement", "assign-tasks", {"TASKS_ASSIGNED"}, origin="engineering-check")
    gated_by_outcome("resume-implement", "validate-prereq-review", {"VALID"}, origin="implement")

    completion = validate_state("validate-task-completion", "task_completion")
    dominates("implement", "recheck-governance-completion", origin="engineering-check")
    dominates("recheck-governance-completion", "validate-task-completion", origin="engineering-check")
    for key in ("assigned_tasks", "completed_tasks", "product_version", "evidence_records", "test_reports"):
        consumes("validate-task-completion", completion, {key: "implement resume-implement"})

    # Verify correlated vs stale resume-implement resolution via FlowRuntime
    stale_history = [
        ("validate-task-review", _rec(data={"rev": "task-rev"})),
        ("validate-prereq-review", _rec(data={"rev": "stale-prereq-rev"})),
        ("resume-implement", _rec(
            request={"request_id": "r0", "authorization": {"parent_request_id": "imp-old"}, "assignment": ["T_STALE"]},
            result={"outcome": "COMPLETE", "evidence_records": ["stale.json"], "test_reports": ["stale-rep"], "completed_tasks": ["T_STALE"]},
        )),
        ("assign-tasks", _rec(data={"assigned_tasks": ["T_CUR"]})),
        ("implement", _rec(
            request={"request_id": "imp-cur", "assignment": ["T_CUR"]},
            result={"outcome": "COMPLETE", "evidence_records": ["cur.json"], "test_reports": ["cur-rep"], "completed_tasks": ["T_CUR"]},
        )),
    ]
    correlated_history = [
        *stale_history,
        ("validate-prereq-review", _rec(data={"rev": "cur-prereq-rev"})),
        ("resume-implement", _rec(
            request={"request_id": "r1", "authorization": {"parent_request_id": "imp-cur"}, "assignment": ["T_RES"]},
            result={"outcome": "COMPLETE", "evidence_records": ["res.json"], "test_reports": ["res-rep"], "completed_tasks": ["T_RES"]},
        )),
    ]
    stale_mat = FlowRuntime(flow, {"goal": "g", "delivery_intent": "build"}, stale_history, None).materialize("validate-task-completion")["inputs"]
    corr_mat = FlowRuntime(flow, {"goal": "g", "delivery_intent": "build"}, correlated_history, None).materialize("validate-task-completion")["inputs"]
    for key, cur_val, res_val in (
        ("evidence_records", ["cur.json"], ["res.json"]),
        ("test_reports", ["cur-rep"], ["res-rep"]),
    ):
        need("validate-task-completion", stale_mat.get(key) == cur_val and corr_mat.get(key) == res_val,
             f"{key} must bind correlated resume-implement and ignore stale iterations", "SDD301")
    need("validate-task-completion",
         stale_mat.get("plan_review") == {"rev": "task-rev"} and corr_mat.get("plan_review") == {"rev": "cur-prereq-rev"},
         "plan_review must bind correlated prereq review or current task review", "SDD601")

    # Stage 07 governance rechecks & exits
    command_state("converge", "sdd.converge", "VERIFY")
    for name in ("verify-governance-stage05", "recheck-governance", "recheck-governance-pre-qa",
                 "recheck-governance-completion", "recheck-governance-stage07", "recheck-governance-post-converge"):
        need(name, validate_state(name, "engineering_governance").get("require_ratified") is True,
             "ratification required")
    for target, check_node in (
        ("qa-task-review", "recheck-governance-pre-qa"),
        ("implement", "recheck-governance"),
        ("validate-task-completion", "recheck-governance-completion"),
        ("converge", "recheck-governance-stage07"),
    ):
        dominates(check_node, target, origin="engineering-check")
        gated_by_guard(
            target,
            check_node,
            {"eq": [
                {"$ref": f"steps.{check_node}.data.fingerprint", "default": ""},
                {"$ref": "steps.verify-governance-stage05.data.fingerprint", "default": ""},
            ]},
            origin="engineering-check",
        )

    # Stage 07 entry condition: requires ALREADY_SATISFIED in current sdd-cycle OR completed implement + validate-task-completion in current sdd-cycle
    for label, children, cycle_start, expected_s07 in (
        ("unreviewed tasks ALREADY_SATISFIED cannot enter stage07",
         [("tasks", _rec(result={"outcome": "ALREADY_SATISFIED"}))], 0, "evaluate-cycle"),
        ("stale assign-tasks from prior cycle cannot enter stage07",
         [("assign-tasks", _rec(data={"outcome": "ALREADY_SATISFIED"}))], 1, "evaluate-cycle"),
        ("current assign-tasks ALREADY_SATISFIED enters stage07",
         [("assign-tasks", _rec(data={"outcome": "ALREADY_SATISFIED"}))], 0, "recheck-governance-stage07"),
        ("implement COMPLETE without validate-task-completion (gov drift) cannot enter stage07",
         [("implement", _rec(request={"request_id": "i1"}, result={"outcome": "COMPLETE"}))], 0, "evaluate-cycle"),
        ("implement PARTIAL cannot enter stage07",
         [("implement", _rec(request={"request_id": "i1"}, result={"outcome": "PARTIAL"})),
          ("validate-task-completion", _rec(data={"valid": True}))], 0, "evaluate-cycle"),
        ("implement COMPLETE with validate-task-completion enters stage07",
         [("implement", _rec(request={"request_id": "i1"}, result={"outcome": "COMPLETE"})),
          ("validate-task-completion", _rec(data={"valid": True}))], 0, "recheck-governance-stage07"),
    ):
        rt = FlowRuntime(
            flow,
            {"goal": "g", "delivery_intent": "build"},
            children,
            {"loops": {"sdd-cycle": {"start": 0, "iteration_start": cycle_start, "iterations": 1, "progress": []}}},
        )
        actual_s07 = rt.resolve_target(states.get("stage07-check", {}).get("rules", []))
        need("stage07-check", actual_s07 == expected_s07, f"condition failed ({label})")

    # evaluate-cycle invariants (provenance + current-cycle scoping via FlowRuntime)
    cycle = validate_state("evaluate-cycle", "evaluate_cycle")
    bound_ref("evaluate-cycle", "verification_request", cycle.get("verification_request"),
              "steps.converge.request.request_id", default="")
    consumes("evaluate-cycle", cycle, {
        "new_version_exit_path": "persist-deliver-exit",
        "stage05_review_data": "validate-task-review",
        "implement_result": "implement resume-implement",
        "converge_result": "converge",
        "expected_governance_fingerprint": "verify-governance-stage05",
        "experiment_exit": "validate-experiment-exit",
        "handoff_outcome": "persist-deliver-exit persist-bug-exit persist-refactor-exit",
        "verified_exit": "persist-deliver-exit persist-bug-exit persist-refactor-exit",
    })
    eval_transitions = _transition_table(states.get("evaluate-cycle", {})) or {}
    need("sdd-cycle",
         eval_transitions.get("MORE_TASKS_REMAINING") == "engineering-check"
         and eval_transitions.get("REMEDIATION_REQUIRED") == "engineering-check",
         "condition must loop back on MORE_TASKS_REMAINING and REMEDIATION_REQUIRED")

    # Stale cycle outputs must NOT leak into evaluate-cycle in iteration 2
    prior_cycle_history = [
        ("classify-goal", _rec(result={"outcome": "DELIVER"})),
        ("persist-deliver-exit", _rec(data={"outcome": "READY_FOR_ACCEPTANCE"}, persisted={"state_path": "evidence/state/deliver-exit.json"})),
        ("validate-experiment-exit", _rec(data={"outcome": "EXPERIMENT_VALID"})),
        ("converge", _rec(request={"request_id": "c1"}, result={"outcome": "CONVERGED"})),
        ("recheck-governance-completion", _rec(data={"valid": True}, valid=True)),
    ]
    rt_stale_cycle = FlowRuntime(
        flow,
        {"goal": "g", "delivery_intent": "build"},
        prior_cycle_history,
        {"scenario": "DELIVER", "loops": {"sdd-cycle": {"start": 0, "iteration_start": len(prior_cycle_history), "iterations": 2, "progress": []}}},
    )
    eval_stale = rt_stale_cycle.materialize("evaluate-cycle")["inputs"]
    need("evaluate-cycle", eval_stale.get("has_new_version_exit") is False and eval_stale.get("new_version_exit_path") == "",
         "has_new_version_exit and new_version_exit_path must be scoped to the current sdd-cycle", "SDD601")
    need("evaluate-cycle", eval_stale.get("verified_exit") == "{}" and eval_stale.get("handoff_outcome") == "",
         "verified_exit and handoff_outcome must be scoped to the current sdd-cycle", "SDD601")
    need("evaluate-cycle", eval_stale.get("experiment_exit") == "{}",
         "experiment_exit must be scoped to the current sdd-cycle", "SDD601")

    # Governance drift at completion must set governance_valid = False in evaluate-cycle
    drift_history = [
        ("classify-goal", _rec(result={"outcome": "DELIVER"})),
        ("recheck-governance", _rec(data={"valid": True}, valid=True)),
        ("implement", _rec(request={"request_id": "i1"}, result={"outcome": "COMPLETE"})),
        ("recheck-governance-completion", _rec(data={"valid": True}, valid=True)),
    ]
    rt_drift = FlowRuntime(
        flow,
        {"goal": "g", "delivery_intent": "build"},
        drift_history,
        {"scenario": "DELIVER", "loops": {"sdd-cycle": {"start": 0, "iteration_start": 1, "iterations": 1, "progress": []}}},
    )
    need("evaluate-cycle", rt_drift.materialize("evaluate-cycle")["inputs"].get("governance_valid") is False,
         "governance_valid must be false when completion governance check fails")

    # bug_auth_outcome across package and gate authorization paths
    bug_base = [
        ("classify-goal", _rec(result={"outcome": "BUG"})),
        ("bug-triage", _rec(request={"request_id": "bt1"}, result={"outcome": "FIX_REQUIRED"})),
        ("qa-bug-review", _rec(result={"outcome": "PASS"})),
        ("validate-bug-qa-coverage", _rec(data={"outcome": "VALID"})),
    ]
    for extra_bug, expected_bug_auth in (
        ([], ""),
        ([("validate-bug-qa-coverage", _rec(data={"outcome": "VALID"}, persisted={"decision_path": "decisions/DEC-002.json"}))], "FIX_AUTHORIZED"),
        ([("review-bug-triage", _rec(choice="approve-all", persisted={"decision_path": "decisions/DEC-002.json"}))], "FIX_AUTHORIZED"),
        ([("review-bug-triage", _rec(choice="defer"))], "NO_FIX_AUTHORIZED"),
    ):
        rt_bug = FlowRuntime(
            flow,
            {"goal": "g", "delivery_intent": "ask"},
            [*bug_base, *extra_bug],
            {"scenario": "BUG", "loops": {
                "delivery-lifecycle": {"start": 0, "iteration_start": 0, "iterations": 1, "progress": []},
                "sdd-cycle": {"start": 0, "iteration_start": 0, "iterations": 1, "progress": []},
            }},
        )
        need("evaluate-cycle", rt_bug.materialize("evaluate-cycle")["inputs"].get("bug_auth_outcome") == expected_bug_auth,
             "bug_auth_outcome must reflect both package and gate authorization")

    # Experiment exit & evaluation ordering
    experiment = validate_state("validate-experiment-exit", "experiment_exit")
    command_state("evaluate-experiment", "sdd.research", "EVALUATE")
    dominates("converge", "validate-experiment-exit", origin="engineering-check")
    dominates("validate-experiment-exit", "evaluate-experiment", origin="engineering-check",
              reason="must follow validate-experiment-exit on the same branch")
    gated_by_outcome("validate-experiment-exit", "converge", {"CONVERGED", "DELIVERABLE_READY"}, origin="engineering-check")
    bound_ref("validate-experiment-exit", "verification_request", experiment.get("verification_request"),
              "steps.converge.request.request_id", default="")
    consumes("validate-experiment-exit", experiment, {
        "tasks_path": "tasks tasks-remediate",
        "explore_dir": "research research-revise",
        "written_paths": "implement resume-implement",
        "evidence_paths": "implement resume-implement",
    })

    # Exit checks & Stage 08 acceptance
    entry = validate_state("validate-accept-entry", "accept_entry_readiness")
    consumes("validate-accept-entry", entry, {"engineering_exit_path": "persist-deliver-exit"})
    for name, (check, state, scenario) in EXITS.items():
        data = validate_state(name, check)
        persist = states.get(name, {}).get("persist", {})
        need(name, persist == {"state_path": f"evidence/state/{state}-exit.json", "scenario": scenario},
             "wrong or missing validated exit persistence")
        if state == "accept":
            consumes(name, data, {
                "prepare": "validate-accept-entry",
                "round": "collect-uat-feedback",
                "record_signoff": "confirm-signoff collect-uat-feedback",
                "signoff_choice": "confirm-signoff",
                "feedback_choice": "collect-uat-feedback",
            })
            need(name, data.get("engineering_exit_path") == entry.get("engineering_exit_path"),
                 "acceptance exit must bind the same engineering exit as entry")
            continue
        dominates("converge", name, origin="engineering-check")
        dominates("recheck-governance-post-converge", name, origin="engineering-check")
        gated_by_guard(
            name,
            "recheck-governance-post-converge",
            {"eq": [
                {"$ref": "steps.recheck-governance-post-converge.data.fingerprint", "default": ""},
                {"$ref": "steps.verify-governance-stage05.data.fingerprint", "default": ""},
            ]},
            origin="engineering-check",
        )
        bound_ref(name, "verification_request", data.get("verification_request"),
                  "steps.converge.request.request_id", default="")
        if state == "deliver":
            consumes(name, data, {"repair_entry": "validate-accept-entry"})
            # Stale validate-accept-entry from prior lifecycle iteration must not leak into repair_entry
            rt_repair = FlowRuntime(
                flow,
                {"goal": "g", "delivery_intent": "build"},
                [("validate-accept-entry", _rec(data={"stale": True})), ("converge", _rec(request={"request_id": "c1"}, result={"outcome": "CONVERGED"}))],
                {"loops": {"delivery-lifecycle": {"start": 0, "iteration_start": 1, "iterations": 2, "progress": []}}},
            )
            need(name, rt_repair.materialize(name)["inputs"].get("repair_entry") == "{}",
                 "repair_entry must be scoped to the current delivery-lifecycle iteration", "SDD601")
        need(name, data.get("plan_review") == completion.get("plan_review"),
             "plan_review must select the same current review as completion", "SDD601")
        if state == "refactor":
            bound_ref(name, "closeout_evidence", data.get("closeout_evidence"), "steps.converge.evidence", default=[])
        else:
            consumes(name, data, {
                "deliverable": "implement resume-implement",
                "authorization": "review-bug-triage" if state == "bug" else "authorize-delivery confirm-partial-auth verify-deliver-auth",
            })
        field = "closeout" if state == "refactor" else "converge"
        bound_ref(name, field, data.get(field), "steps.converge.result")
        expected_outcomes = {"REFACTOR_VERIFIED"} if state == "refactor" else {"CONVERGED", "DELIVERABLE_READY"}
        gated_by_outcome(name, "converge", expected_outcomes, origin="engineering-check")
    return errors
