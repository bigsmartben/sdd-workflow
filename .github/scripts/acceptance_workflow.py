"""Static checks of the built-in SDD workflow. Do not run commands or evaluate user input."""

from functools import lru_cache
from types import SimpleNamespace

from sdd_workflow.workflows.engine import WorkflowDefinition, validate_workflow
from sdd_workflow.workflows.expressions.api import evaluate_expression
from sdd_workflow.workflows.expressions.engine import _evaluator_rejects, _parse, _syntax_error
from sdd_workflow.workflows.expressions.template import _find_block_close


parse = lru_cache(maxsize=256)(_parse)


def expression(value):
    if isinstance(value, str) and value.startswith("{{") and value.endswith("}}"):
        return parse(value[2:-2])
    return ("lit", value)


def paths(node):
    if isinstance(node, tuple):
        if node and node[0] == "path":
            yield node[1]
        else:
            for child in node:
                yield from paths(child)


def check_expressions(value, location, steps):
    """Parse YAML-decoded command arguments and bindings, including unexecuted branches."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield from check_expressions(child, f"{location}.{key}", steps)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from check_expressions(child, f"{location}[{index}]", steps)
    elif isinstance(value, str):
        start = value.find("{{")
        while start >= 0:
            close = _find_block_close(value, start)
            if close < 0:
                yield f"{location}: unclosed expression"
                return
            text = value[start + 2:close].strip()
            error = (_syntax_error(text) or _evaluator_rejects(text)) if text else "empty expression"
            if error:
                yield f"{location}: {error}"
            else:
                for path in paths(parse(text)):
                    if path.startswith("steps.") and path.split(".")[1] not in steps:
                        yield f"{location}: unknown step reference {path}"
            start = value.find("{{", close + 2)


def requires(node, predicate):
    """A conjunct is necessary. For a disjunction every branch must demand it."""
    if node[0] == "and":
        return any(requires(child, predicate) for child in node[1])
    if node[0] == "or":
        return all(requires(child, predicate) for child in node[1])
    return node == predicate


def walk(sequence, parents=()):
    for step in sequence:
        yield step, parents
        for branch in ("steps", "then", "else"):
            yield from walk(step.get(branch, []), (*parents, (step["id"], branch)))
        for key, branch in step.get("cases", {}).items():
            yield from walk(branch, (*parents, (step["id"], key)))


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


def check_decisions(steps):
    errors = []
    for name, (kind, choices) in DECISIONS.items():
        gate = steps.get(name, {})
        actions = gate.get("persist", [])
        records = [a for a in actions if a["kind"] == "record_decision" and a.get("decision_kind") == kind]
        approved = {c for record in records for c in record.get("when_choices", [])}
        if (gate.get("type") != "gate" or gate.get("record_decisions") is not True
                or approved != set(choices.split()) or not approved <= set(gate.get("options", []))):
            errors.append(f"{name}: missing or misrouted {kind} decision")
        for record in records:
            if kind != "GOVERNANCE_DECISION" and not record.get("digest_files"):
                errors.append(f"{name}: {kind} must bind digest_files")
            if name == "confirm-partial-auth":
                if record.get("verdict") != "PARTIAL_APPROVE" or any(
                    expression(record.get(key)) != ("path", f"steps.collect-partial-scope.output.persisted.{key}")
                    for key in ("included", "excluded")
                ):
                    errors.append(f"{name}: partial scope must match the selected inclusions and exclusions")
    prototype = steps.get("review-prototype", {})
    actions = [a for a in prototype.get("persist", []) if a["kind"] == "settle_review"]
    expected = {"confirm-prototype", "approve-and-build"}
    # Resolve the bundled option list for each constant intent without starting a run.
    for intent in ("design", "ask", "build"):
        context = SimpleNamespace(inputs={"delivery_intent": intent})
        options = evaluate_expression(prototype.get("options", []), context)
        approvals = {"confirm-prototype"} if intent == "design" else expected
        if not isinstance(options, list) or set(options) & expected != approvals:
            errors.append(f"review-prototype: wrong approval options for {intent}")
    if (prototype.get("type") != "gate" or prototype.get("strict_choice") is not True
            or prototype.get("record_decisions") is not True
            or len(actions) != 1 or set(actions[0].get("when_choices", [])) != expected):
        errors.append("review-prototype: settlement requires explicit prototype approval")
    return errors


def check_workflow(workflow: WorkflowDefinition, roles: dict) -> list[str]:
    errors = validate_workflow(workflow)
    if errors:
        return errors
    steps, parents, order = {}, {}, {}
    for index, (step, ancestry) in enumerate(walk(workflow.steps)):
        name = step["id"]
        if name in steps:
            errors.append(f"Duplicate workflow step {name}")
        steps[name], parents[name], order[name] = step, ancestry, index

    for name, step in steps.items():
        for key, value in step.items():
            if key not in {"then", "else", "steps", "cases"}:
                errors.extend(check_expressions(value, f"{name}.{key}", steps))
    if errors:
        return errors

    def need(name, ok, reason):
        if not ok:
            errors.append(f"workflow.yml {name}: {reason}")

    def validate(name, check):
        step = steps.get(name, {})
        need(name, step.get("type") == "validate" and step.get("check") == check, f"expected validate {check}")
        return step.get("inputs", {})

    def guarded(name, source, predicate):
        guard = _parse(predicate)
        ok = any(
            branch == "then" and steps[parent]["type"] == "if" and order.get(source, len(steps)) < order[parent]
            and requires(expression(steps[parent]["condition"]), guard)
            for parent, branch in parents.get(name, ())
        )
        need(name, ok, f"must be gated by {source} ({predicate})")

    def bound(name, field, value, expected):
        need(name, expression(value) == _parse(expected), f"{field} must bind {expected}")

    def consumes(name, data, expected):
        for field, sources in expected.items():
            refs = set(paths(expression(data.get(field))))
            for source in sources.split():
                need(name, any(p.startswith(f"steps.{source}.output.") for p in refs),
                     f"{field} missing {source} binding")

    def command(name, operation, mode):
        step = steps.get(name, {})
        need(name, (step.get("type"), step.get("command"), step.get("mode")) == ("command", operation, mode),
             f"expected {operation} {mode}")
        return step

    for name, step in steps.items():
        if step["type"] == "gate":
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
        elif step["type"] == "validate" and (step.get("persist") or step["check"].endswith("_exit")):
            need(name, name in EXITS, "unmapped exit or state persistence")
        if step["type"] != "command":
            continue
        op, mode = step["command"], step["mode"]
        outcomes = set(roles["commands"][op]["modes"][mode]["outcomes"])
        declared = set(step.get("outcomes", []))
        need(name, bool(declared) and declared <= outcomes, "undeclared command outcome")
        if op == "sdd.implement" and mode == "EXECUTE":
            need(name, name in {"implement", "resume-implement"}, "unreviewed implementation path")
        # Read-only reviews return structured results. Their validators check coverage below.
        if op in {"sdd.tasks", "sdd.specify", "sdd.govern", "sdd.refactor", "sdd.bug", "sdd.research",
                  "sdd.implement", "sdd.converge"} and mode not in {"CLASSIFY", "PROPOSE", "AUDIT", "CLEANUP_APPLY"}:
            if name not in {"clarify-goal-questions", "derive-prerequisites", "investigate-gap"}:
                optional = set(step.get("evidence_optional_for", []))
                exceptions = {"NEEDS_CLARIFICATION", "NEEDS_DECISION", "NEEDS_EVIDENCE", "NEEDS_PREREQUISITES",
                              "BLOCKED", "SCOPE_EXCEEDED", "SCOPE_EXPANSION_REQUIRED", "CONTRACT_CONFLICT",
                              "UNCHANGED", "NOTHING_TO_CLEAN", "NO_FIX_REQUIRED", "BASELINE_INSUFFICIENT"}
                need(name, step.get("require_evidence") is True and optional <= exceptions & declared,
                     "successful outcomes must require evidence")

    errors.extend(check_decisions(steps))
    for name, action in (("collect-partial-scope", "parse_scope_selection"), ("collect-uat-feedback", "record_uat_round")):
        need(name, any(p["kind"] == action for p in steps.get(name, {}).get("persist", [])), f"missing {action}")
    need("delivery_intent", workflow.inputs.get("delivery_intent", {}).get("default") == "ask",
         "delivery must not be authorized by default")
    auth = validate("verify-deliver-auth", "verify_authorization")
    need("verify-deliver-auth", auth.get("required_kind") == "DELIVERY_AUTHORIZATION"
         and auth.get("require_contract") is True and all(auth.get(k) for k in
         ("contract_path", "authorization_path", "review_approval_path", "requested_scope",
          "expected_governance_fingerprint")), "delivery needs contract, scope and authorization")
    baseline = validate("scope-baseline", "scope_snapshot")
    scope = validate("review-scope", "scope_snapshot")
    for name, data in (("scope-baseline", baseline), ("review-scope", scope)):
        bound(name, "user_goal", data.get("user_goal"), "inputs.goal")
    bound("review-scope", "effective_context", scope.get("effective_context"), "steps.scope-baseline.output.data.snapshot.context")
    bound("review-scope", "baseline", scope.get("baseline"), "steps.scope-baseline.output.data.snapshot")
    consumes("review-scope", scope, {"clarification_decisions": "clarify-gate", "feedback": "collect-review-feedback"})
    snapshot_ref = "steps.review-scope.output.data.snapshot"
    draft = validate("validate-draft-contract", "validate_contract")
    bound("validate-draft-contract", "scope_snapshot", draft.get("scope_snapshot"), snapshot_ref)
    bound("validate-draft-contract", "author_request_id", draft.get("author_request_id"), "steps.specify.output.request.request_id")
    guarded("review-prototype", "validate-draft-contract",
            "steps.validate-draft-contract.output.data.prototype_applicability == 'REQUIRED'")
    binding = steps.get("review-prototype", {}).get("binding", {})
    for key in ("contract_path", "contract_digest", "contract_revision", "prototype_path", "content_digests"):
        bound("review-prototype", key, binding.get(key), f"steps.validate-draft-contract.output.data.{key}")
    bound("review-prototype", "scope_snapshot_digest", binding.get("scope_snapshot_digest"),
          "steps.review-scope.output.data.scope_snapshot_digest")
    bound("review-prototype", "qa_coverage_status", binding.get("qa_coverage_status"),
          "steps.validate-stage03-qa-coverage.output.data.domain_coverage_status")
    reviewed = validate("verify-reviewed-delivery", "verify_authorization")
    consumes("verify-reviewed-delivery", reviewed, {
        "contract_path": "validate-draft-contract",
        "review_approval_path": "review-prototype validate-stage03-qa-coverage",
        "authorization_path": "review-prototype validate-stage03-qa-coverage",
    })
    for kind, review, validator, gates in (
        ("contract", "qa-spec-review", "validate-stage03-qa-coverage", ("review-prototype",)),
        ("bug", "qa-bug-review", "validate-bug-qa-coverage", ("review-bug-triage",)),
        ("research", "qa-research-review", "validate-research-qa-coverage", ("authorize-research-delivery",)),
        ("refactor", "qa-refactor-review", "validate-refactor-qa-coverage", ("review-refactor-plan",)),
    ):
        command(review, "sdd.analyze", "SPEC_REVIEW")
        data = validate(validator, "validate_qa_coverage")
        guarded(validator, review, f"(steps.{review}.output.result.outcome | default('')) in ['PASS', 'ISSUES_FOUND']")
        need(validator, data.get("target_kind") == kind and data.get("require_coverage_report") is True,
             "independent coverage report required")
        bound(validator, "qa_review_result", data.get("qa_review_result"), f"steps.{review}.output.result")
        bound(validator, "user_goal", data.get("user_goal"), "inputs.goal")
        context = set(paths(expression(data.get("effective_context"))))
        need(validator, "steps.classify-goal.output.result" in context and all(
            path.split(".")[1] in {"classify-goal", "reclassify-goal", "reclassify-version-mismatch",
                                   "revise-requirements-summary"} for path in context if path.startswith("steps.")),
             "scope must come from the classified goal")
        if kind == "contract":
            need(validator, baseline.get("effective_context") == data.get("effective_context"), "scope baseline drift")
            bound(validator, "scope_snapshot", data.get("scope_snapshot"), snapshot_ref)
            bound(validator, "validate_contract_data", data.get("validate_contract_data"),
                  "steps.validate-draft-contract.output.data")
        else:
            need(validator, any(p.startswith(f"steps.{kind}-") or p.startswith(f"steps.{kind}.")
                                for p in paths(expression(data.get("package_path")))), "missing target package")
        for gate in gates:
            guarded(gate, validator, f"(steps.{validator}.output.data.outcome | default('')) == 'VALID'")

    initial = steps.get("snapshot-task-review", {}).get("inputs", {})
    for phase, assignment, execute in (
        ("task", "assign-tasks", "implement"),
        ("prereq", "reassign-after-prerequisites", "resume-implement"),
    ):
        snapshot, review, result = f"snapshot-{phase}-review", f"qa-{phase}-review", f"validate-{phase}-review"
        snap = validate(snapshot, "stage05_review_snapshot")
        command(review, "sdd.analyze", "TASK_REVIEW")
        verdict = validate(result, "validate_stage05_review")
        assigned = validate(assignment, "compute_task_assignment")
        run = command(execute, "sdd.implement", "EXECUTE")
        chain = [snapshot, review, result, assignment, execute, "validate-task-completion"]
        need(assignment, all(n in steps for n in chain) and chain == sorted(chain, key=order.get),
             "snapshot, QA, validation, assignment and completion out of order")
        for name, data in ((snapshot, snap), (result, verdict), (assignment, assigned)):
            for key in ("authorization_ref", "authorized_refs", "excluded_refs", "contract_path", "uat_path",
                        "tasks_path", "work_kind"):
                refs = set(paths(expression(data.get(key))))
                need(name, refs and data.get(key) == initial.get(key), f"missing or inconsistent {key}")
                if key in {"authorized_refs", "excluded_refs", "authorization_ref"}:
                    need(name, any(p.startswith("steps.confirm-partial-auth.output.") for p in refs)
                         and any(p.startswith("steps.verify-deliver-auth.output.") for p in refs)
                         and not any(p.startswith(("steps.tasks.", "steps.implement.", "steps.qa-")) for p in refs),
                         f"{key} must use verified authorization")
        for name, data in ((assignment, assigned), (result, verdict)):
            bound(name, "expected_review_snapshot", data.get("expected_review_snapshot"), f"steps.{snapshot}.output.data")
            bound(name, "qa_review_result", data.get("qa_review_result"), f"steps.{review}.output.result")
        bound(snapshot, "governance_fingerprint", snap.get("governance_fingerprint"),
              "steps.verify-governance-stage05.output.data.fingerprint | default('')")
        need(assignment, assigned.get("require_coverage_check") is True and assigned.get("require_qa_review") is True,
             "require_coverage_check and require_qa_review must be true")
        guarded(assignment, result, f"(steps.{result}.output.data.outcome | default('')) == 'VALID'")
        binding = run.get("binding", {})
        for key, field in (("assignment", "assigned_tasks"), ("scope", "authorized_refs")):
            bound(execute, key, binding.get(key), f"steps.{assignment}.output.data.{field} | default([])")
        authorization = binding.get("authorization")
        if isinstance(authorization, dict):
            bound(execute, "parent_request_id", authorization.get("parent_request_id"),
                  "steps.implement.output.request.request_id")
            authorization = authorization.get("authorization_ref")
        need(execute, authorization and authorization == assigned.get("authorization_ref"), "assignment authorization drift")
    guarded("implement", "assign-tasks", "(steps.assign-tasks.output.data.outcome | default('')) == 'TASKS_ASSIGNED'")
    guarded("resume-implement", "validate-prereq-review",
            "(steps.validate-prereq-review.output.data.outcome | default('')) == 'VALID'")
    completion = validate("validate-task-completion", "task_completion")
    current_run = ("((steps.resume-implement.output.request.authorization | get('parent_request_id')) "
                   "| default('')) == (steps.implement.output.request.request_id | default('__none__'))")
    guarded("validate-task-completion", "resume-implement",
            f"(steps.resume-implement.output.result.outcome | when({current_run}) | "
            "default(steps.implement.output.result.outcome | default(''))) in ['COMPLETE', 'PHASE_COMPLETED', 'PARTIAL']")
    for key in ("assigned_tasks", "completed_tasks", "product_version", "evidence_records", "test_reports"):
        refs = set(paths(expression(completion.get(key))))
        for name in ("implement", "resume-implement"):
            suffix = "request.assignment" if key == "assigned_tasks" else f"result.{key}"
            need("validate-task-completion", f"steps.{name}.output.{suffix}" in refs, f"{key} missing {name} binding")

    command("converge", "sdd.converge", "VERIFY")
    for name in ("verify-governance-stage05", "recheck-governance", "recheck-governance-pre-qa",
                 "recheck-governance-stage07", "recheck-governance-post-converge"):
        need(name, validate(name, "engineering_governance").get("require_ratified") is True, "ratification required")
    for name, source in (("implement", "recheck-governance"), ("converge", "recheck-governance-stage07"),
                         ("qa-task-review", "recheck-governance-pre-qa")):
        guarded(name, source, f"(steps.{source}.output.data.fingerprint | default('')) == "
                "(steps.verify-governance-stage05.output.data.fingerprint | default(''))")
    cycle = validate("evaluate-cycle", "evaluate_cycle")
    consumes("evaluate-cycle", cycle, {
        "new_version_exit_path": "persist-deliver-exit", "stage05_review_data": "validate-task-review",
        "implement_result": "implement resume-implement", "converge_result": "converge",
        "expected_governance_fingerprint": "verify-governance-stage05",
    })
    entry = validate("validate-accept-entry", "accept_entry_readiness")
    consumes("validate-accept-entry", entry, {"engineering_exit_path": "persist-deliver-exit"})
    for name, (check, state, scenario) in EXITS.items():
        data = validate(name, check)
        persist = steps.get(name, {}).get("persist", {})
        need(name, persist == {"state_path": f"evidence/state/{state}-exit.json", "scenario": scenario},
             "wrong or missing validated exit persistence")
        if state == "accept":
            consumes(name, data, {
                "prepare": "validate-accept-entry", "round": "collect-uat-feedback",
                "record_signoff": "confirm-signoff collect-uat-feedback", "signoff_choice": "confirm-signoff",
                "feedback_choice": "collect-uat-feedback",
            })
            need(name, data.get("engineering_exit_path") == entry.get("engineering_exit_path"),
                 "acceptance exit must bind the same engineering exit as entry")
            continue
        if state == "refactor":
            bound(name, "closeout_evidence", data.get("closeout_evidence"), "steps.converge.output.evidence | default([])")
        else:
            consumes(name, data, {"deliverable": "implement resume-implement",
                                  "authorization": "review-bug-triage" if state == "bug" else
                                  "authorize-delivery confirm-partial-auth verify-deliver-auth"})
        field = "closeout" if state == "refactor" else "converge"
        bound(name, field, data.get(field), "steps.converge.output.result")
        outcome = "== 'REFACTOR_VERIFIED'" if state == "refactor" else "in ['CONVERGED', 'DELIVERABLE_READY']"
        guarded(name, "converge", f"(steps.converge.output.result.outcome | default('')) {outcome}")
        guarded(name, "recheck-governance-post-converge",
                "(steps.recheck-governance-post-converge.output.data.fingerprint | default('')) == "
                "(steps.verify-governance-stage05.output.data.fingerprint | default(''))")
    return errors
