"""Static checks of the built-in SDD workflow. Do not run commands or evaluate user input."""

from functools import lru_cache
from types import SimpleNamespace

from linter.diagnostics import Finding
from sdd_workflow.workflows.step.validate import ALLOWED_CHECKS
from sdd_workflow.workflows.engine import WorkflowDefinition, validate_workflow
from sdd_workflow.workflows.expressions.api import evaluate_condition, evaluate_expression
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
    if node == predicate:
        return True
    if node[0] == "and":
        return any(requires(child, predicate) for child in node[1])
    if node[0] == "or":
        return all(requires(child, predicate) for child in node[1])
    return False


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
            if name == "review-refactor-plan":
                source = "steps.validate-refactor-qa-coverage.output.data."
                for field, key in (("object_id", "package_id"), ("version", "revision"),
                                   ("included", "scope.included"), ("excluded", "scope.excluded")):
                    if expression(record.get(field)) != ("path", source + key):
                        errors.append(Finding("SDD101", "workflows/sdd/workflow.yml",
                                              f"{name}.{field} must bind the reviewed {key}"))
            if name == "confirm-partial-auth":
                if record.get("verdict") != "PARTIAL_APPROVE" or any(
                    expression(record.get(key)) != ("path", f"steps.collect-partial-scope.output.persisted.{key}")
                    for key in ("included", "excluded")
                ):
                    errors.append(Finding("SDD101", "workflows/sdd/workflow.yml",
                                          f"{name}: partial scope must match the selected inclusions and exclusions"))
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


def check_entry(root, raw):
    bundled = {p.name for p in (root / "workflows").iterdir() if p.is_dir()}
    if bundled != {"sdd"}:
        yield f"only workflows/sdd may ship, found {sorted(bundled)}"
    for key, value in {"id": "sdd", "version": "5.0.0", "entry_input": "goal",
                       "entry_skill": "sdd-workflow", "max_steps": 200}.items():
        if raw["workflow"].get(key) != value:
            yield f"workflow.{key} must be {value}"
    if "integrations" in raw.get("requires", {}):
        yield "integration dependencies are forbidden"
    text = str(raw)
    for token in ("DIRECT_FIX", "sdd.triage", "sdd-tasks", "sdd-cleanup", "approve-and-authorize",
                  "delivery_obligations (with id,", "verification_layer,"):
        if token in text:
            yield f"retired workflow reference {token}"


def check_workflow(workflow: WorkflowDefinition, roles: dict) -> list[str | Finding]:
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

    def need(name, ok, reason, code="SDD501"):
        if not ok:
            errors.append(Finding(code, "workflows/sdd/workflow.yml", f"{name}: {reason}"))

    need("inputs", list(workflow.inputs) == ["goal", "delivery_intent"]
         and workflow.inputs["goal"] == {"type": "string", "required": True}
         and workflow.inputs["delivery_intent"] == {"type": "string", "default": "ask"},
         "require goal and optional delivery_intent only, delivery must not be authorized by default", "SDD101")
    used = {s["command"] for s in steps.values() if s["type"] == "command"}
    need("commands", used == set(roles["commands"]) and {roles["commands"][x]["role"] for x in used}
         == set(roles["roles"]), "all registered commands and roles must be reachable")
    for name, step in steps.items():
        need(name, step["type"] not in {"shell", "prompt"} and "integration" not in step,
             "unified steps must be shell-, prompt- and integration-free")
        if step["type"] == "gate":
            need(name, ("engineering-loop", "then") not in parents[name], "no human gates inside Stages 05-07")
        if step["type"] == "validate":
            need(name, step["check"] in ALLOWED_CHECKS, "unregistered validator")
            if step["check"] in {"stage05_review_snapshot", "validate_qa_coverage", "task_completion",
                                "deliver_exit", "accept_repair_exit", "refactor_exit", "evaluate_cycle"}:
                need(name, type(step["inputs"].get("acceptance_version")) is int
                     and step["inputs"]["acceptance_version"] == 1, "acceptance_version must be 1", "SDD601")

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
        code = "SDD501"
        if field in {"expected_review_snapshot", "contract_digest", "proposal_digest", "scope_snapshot_digest",
                     "rule_decisions", "verification_request", "verified_exit", "review_context", "target_digest", "repair_entry", "plan_review", "governance_fingerprint"}:
            code = "SDD601"
        elif field in {"qa_review_result", "scope_snapshot", "validate_contract_data"}:
            code = "SDD401"
        elif field in {"evidence_records", "test_reports", "closeout_evidence"}:
            code = "SDD301"
        label = expected if len(expected) < 200 else "the current guarded results for this path"
        need(name, expression(value) == _parse(expected), f"{field} must bind {label}", code)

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
            need(name, name in EXITS or (name == "validate-experiment-exit" and not step.get("persist")),
                 "unmapped exit or state persistence")
        if step["type"] != "command":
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
        # Read-only reviews return structured results. Their validators check coverage below.
        if op in {"sdd.tasks", "sdd.specify", "sdd.govern", "sdd.refactor", "sdd.bug", "sdd.research",
                  "sdd.implement", "sdd.converge"} and mode not in {"CLASSIFY", "PROPOSE", "AUDIT", "CLEANUP_APPLY"}:
            if name not in {"clarify-goal-questions", "derive-prerequisites", "investigate-gap"}:
                optional = set(step.get("evidence_optional_for", []))
                exceptions = {"NEEDS_CLARIFICATION", "NEEDS_DECISION", "NEEDS_EVIDENCE", "NEEDS_PREREQUISITES",
                              "BLOCKED", "SCOPE_EXCEEDED", "SCOPE_EXPANSION_REQUIRED", "CONTRACT_CONFLICT",
                              "UNCHANGED", "NOTHING_TO_CLEAN", "NO_FIX_REQUIRED", "BASELINE_INSUFFICIENT"}
                need(name, step.get("require_evidence") is True and optional <= exceptions & declared,
                     "successful outcomes must require evidence", "SDD301")

    errors.extend(check_decisions(steps))
    command("audit-readonly", "sdd.converge", "AUDIT")
    command("cleanup-plan", "sdd.refactor", "CLEANUP_PLAN")
    command("cleanup-apply", "sdd.implement", "CLEANUP_APPLY")
    guarded("cleanup-apply", "confirm-cleanup-plan", "steps.confirm-cleanup-plan.output.choice == 'confirm-plan'")
    guarded("cleanup-apply", "check-cleanup-plan-drift",
            "(steps.check-cleanup-plan-drift.output.data.outcome | default('')) == 'PLAN_VALID'")
    guarded("check-cleanup-post", "cleanup-apply", "steps.cleanup-apply.output.result.outcome == 'CLEAN'")
    for name, phase in (("check-cleanup-plan-drift", "pre_apply"), ("check-cleanup-post", "post_apply")):
        data = validate(name, "cleanup_plan_check")
        need(name, data.get("phase") == phase and ("check-cleanup-plan", "PLAN_READY") in parents.get(name, ()),
             f"cleanup requires a {phase} check on the confirmed plan")
        bound(name, "planned_paths", data.get("planned_paths"), "steps.cleanup-plan.output.result.planned_paths")
        bound(name, "expected_base_commit", data.get("expected_base_commit"), "steps.cleanup-plan.output.result.base_commit")
    for name, action in (("collect-partial-scope", "parse_scope_selection"), ("collect-uat-feedback", "record_uat_round")):
        need(name, any(p["kind"] == action for p in steps.get(name, {}).get("persist", [])), f"missing {action}")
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
    for key in ("contract_path", "contract_digest", "contract_revision", "prototype_path", "content_digests",
                "review_context"):
        bound("review-prototype", key, binding.get(key), f"steps.validate-draft-contract.output.data.{key}")
    bound("review-prototype", "scope_snapshot_digest", binding.get("scope_snapshot_digest"),
          "steps.review-scope.output.data.scope_snapshot_digest")
    bound("review-prototype", "qa_coverage_status", binding.get("qa_coverage_status"),
          "steps.validate-stage03-qa-coverage.output.data.domain_coverage_status")
    bound("review-prototype", "rule_decisions", binding.get("rule_decisions"),
          "steps.validate-stage03-qa-coverage.output.data.rule_decisions | default([])")
    bound("review-prototype", "proposal_digest", binding.get("proposal_digest"),
          "steps.validate-draft-contract.output.data.proposal_digest | default('')")
    for name in ("collect-uat-feedback", "confirm-signoff"):
        bound(name, "acceptance", steps.get(name, {}).get("binding", {}).get("acceptance"),
              "steps.validate-accept-entry.output.data")
    reviewed = validate("verify-reviewed-delivery", "verify_authorization")
    consumes("verify-reviewed-delivery", reviewed, {
        "contract_path": "validate-draft-contract",
        "review_approval_path": "review-prototype validate-stage03-qa-coverage",
        "authorization_path": "review-prototype validate-stage03-qa-coverage",
    })
    charter = steps.get("feature-charter-needed", {}).get("condition", "")
    guarded("review-feature-governance", "govern-propose",
            "(steps.govern-propose.output.result.outcome | default('')) == 'PROPOSAL_READY'")
    for auth_steps, expected_charter in (
        ({}, False),
        ({"verify-reviewed-delivery": {"output": {"data": {"outcome": "AUTHORIZED"}}}}, True),
        ({"authorize-delivery": {"output": {"persisted": {"decision_path": "decisions/DEC-002.json"}}}}, True),
        ({"confirm-partial-auth": {"output": {"persisted": {"decision_path": "decisions/DEC-002.json"}}}}, True),
    ):
        ctx = SimpleNamespace(inputs={}, steps={
            "govern-propose": {"output": {"result": {"outcome": "PROPOSAL_READY"}}}, **auth_steps,
        })
        need("feature-charter-needed", evaluate_condition(charter, ctx) is expected_charter,
             "charter review must cover every delivery authorization path")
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
            if kind != "contract":
                package = steps.get(gate, {}).get("binding", {})
                for field in ("target_digest", "review_context", "rule_decisions"):
                    fallback = " | default([])" if field == "rule_decisions" else ""
                    bound(gate, field, package.get(field), f"steps.{validator}.output.data.{field}{fallback}")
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
                         f"{key} must use verified authorization", "SDD101")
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

    # Bind resumed evidence to this parent request. A stale output from a
    # different loop iteration can still be present in the engine context.
    for key in ("evidence_records", "test_reports"):
        bound("validate-task-completion", key, completion.get(key),
              f"steps.resume-implement.output.result.{key} | default([]) | when({current_run}) | "
              f"default(steps.implement.output.result.{key} | default([]))")
    bound("validate-task-completion", "plan_review", completion.get("plan_review"),
          f"steps.validate-prereq-review.output.data | when({current_run}) | default(steps.validate-task-review.output.data)")
    command("converge", "sdd.converge", "VERIFY")
    for name in ("verify-governance-stage05", "recheck-governance", "recheck-governance-pre-qa",
                 "recheck-governance-completion", "recheck-governance-stage07", "recheck-governance-post-converge"):
        need(name, validate(name, "engineering_governance").get("require_ratified") is True, "ratification required")
    for name, source in (("implement", "recheck-governance"), ("converge", "recheck-governance-stage07"),
                         ("qa-task-review", "recheck-governance-pre-qa"),
                         ("validate-task-completion", "recheck-governance-completion")):
        guarded(name, source, f"(steps.{source}.output.data.fingerprint | default('')) == "
                "(steps.verify-governance-stage05.output.data.fingerprint | default(''))")
    cycle = validate("evaluate-cycle", "evaluate_cycle")
    consumes("evaluate-cycle", cycle, {
        "new_version_exit_path": "persist-deliver-exit", "stage05_review_data": "validate-task-review",
        "implement_result": "implement resume-implement", "converge_result": "converge",
        "expected_governance_fingerprint": "verify-governance-stage05",
    })
    bug_base = {
        "bug-phase": {"output": {"condition_result": True}},
        "bug-review-and-auth": {"output": {"condition_result": True}},
    }
    for bug_steps, expected_bug_auth in (
        ({"bug-gate-if-verified": {"output": {"condition_result": False}}}, ""),
        ({
            "bug-gate-if-verified": {"output": {"condition_result": False}},
            "validate-bug-qa-coverage": {"output": {"persisted": {"decision_path": "decisions/DEC-002.json"}}},
        }, "FIX_AUTHORIZED"),
        ({
            "bug-gate-if-verified": {"output": {"condition_result": True}},
            "review-bug-triage": {"output": {"choice": "approve-all", "persisted": {"decision_path": "decisions/DEC-002.json"}}},
        }, "FIX_AUTHORIZED"),
        ({
            "bug-gate-if-verified": {"output": {"condition_result": True}},
            "review-bug-triage": {"output": {"choice": "defer"}},
        }, "NO_FIX_AUTHORIZED"),
    ):
        ctx = SimpleNamespace(inputs={}, steps={**bug_base, **bug_steps})
        need("evaluate-cycle", evaluate_expression(cycle.get("bug_auth_outcome", ""), ctx) == expected_bug_auth,
             "bug_auth_outcome must reflect both package and gate authorization")
    def ran(step):
        return f"((steps.{step}.output.condition_result | default(false)) == true)"

    def branch(name, *tail):
        ancestry = parents.get(name, ())
        need(name, ancestry[-len(tail):] == tuple(tail), f"expected path through {tail}")

    # Proof must occur in this cycle and on the same branch, not just
    # somewhere earlier in a depth-first traversal.
    branch("evaluate-cycle", ("delivery-lifecycle", "steps"), ("sdd-cycle", "steps"))
    branch("assign-tasks", ("engineering-loop", "then"), ("assign-tasks-if-reviewed", "then"))
    branch("validate-task-review", ("plan-audit-loop", "steps"), ("qa-task-review-if-ready", "then"),
           ("stage05-after-gov-check", "then"), ("validate-task-review-if-passed", "then"))
    completion_path = (("stage06-execute", "then"), ("stage06-after-gov-check", "then"),
                       ("task-completion-if-done", "then"))
    branch("recheck-governance-completion", *completion_path)
    branch("validate-task-completion", *completion_path, ("completion-after-gov-check", "then"))
    branch("resume-implement", ("gap-loop", "steps"), ("prereq-after-review", "then"))
    branch("converge", ("engineering-loop", "then"), ("stage07-verify-and-exit", "then"),
           ("stage07-after-gov-check", "then"))
    branch("validate-accept-exit", ("accept-closeout-branch", "then"))
    for first, second in (("snapshot-task-review", "qa-task-review"),
                          ("snapshot-prereq-review", "qa-prereq-review"),
                          ("reassign-after-prerequisites", "resume-implement"),
                          ("validate-experiment-exit", "evaluate-experiment")):
        need(second, parents.get(first) == parents.get(second) and order.get(first, 0) < order.get(second, 0),
             f"must follow {first} on the same branch")
    for loop in ("cleanup-loop", "sdd-cycle", "delivery-lifecycle", "plan-audit-loop", "review-cycle"):
        need(loop, steps.get(loop, {}).get("on_exhausted") == "fail", "retry exhaustion must fail")
    bound("sdd-cycle", "condition", steps.get("sdd-cycle", {}).get("condition"),
          "(steps.evaluate-cycle.output.data.outcome | default('')) in ['MORE_TASKS_REMAINING', 'REMEDIATION_REQUIRED']")
    for guard in ("qa-task-review-if-ready", "stage05-after-gov-check", "validate-task-review-if-passed"):
        guarded("assign-tasks", guard, ran(guard))
    guarded("validate-task-review", "qa-task-review",
            "(steps.qa-task-review.output.result.outcome | default('')) in ['PASS', 'ISSUES_FOUND']")
    guarded("implement", "assign-tasks-if-reviewed", ran("assign-tasks-if-reviewed"))
    need("engineering-loop", requires(expression(steps["engineering-loop"]["condition"]),
                                      _parse("inputs.delivery_intent != 'design'")),
         "design-only review cannot enter engineering", "SDD101")
    stage06 = f"{ran('stage06-execute')} and {ran('stage06-after-gov-check')}"
    assignment = f"{ran('assign-tasks-if-reviewed')} and ((steps.assign-tasks.output.data.outcome | default('')) == 'ALREADY_SATISFIED')"
    completed = (f"(steps.resume-implement.output.result.outcome | when({current_run}) | "
                 "default(steps.implement.output.result.outcome | default(''))) in ['COMPLETE', 'PHASE_COMPLETED']")
    bound("stage07-verify-and-exit", "condition", steps.get("stage07-verify-and-exit", {}).get("condition"),
          f"({assignment}) or ({stage06} and {ran('completion-after-gov-check')} and ({completed}))")
    bound("evaluate-cycle", "governance_valid", cycle.get("governance_valid"),
          f"((steps.recheck-governance.output.data.valid | when({ran('engineering-loop')} and "
          f"{ran('stage06-execute')})) | default(true)) and "
          f"((steps.completion-after-gov-check.output.condition_result | when({ran('engineering-loop')} and "
          f"{stage06} and {ran('task-completion-if-done')}) | default(true)) == true)")
    guarded("qa-task-review", "tasks", "((steps.plan-needed-if-not-stale.output.condition_result | default(false)) == false "
            "and (steps.validate-task-review.output.data.outcome | default('')) == 'STALE_REVIEW') or "
            f"((steps.tasks-remediate.output.result.outcome | when({ran('tasks-step')})) | "
            "default(steps.tasks.output.result.outcome | default(''))) in "
            "['TASKS_READY', 'ALREADY_SATISFIED', 'EVIDENCE_REUSED', 'EXISTING_TASKS_PENDING']")
    experiment = validate("validate-experiment-exit", "experiment_exit")
    command("evaluate-experiment", "sdd.research", "EVALUATE")
    branch("validate-experiment-exit", ("stage07-exit-after-gov-check", "then"),
           ("evaluate-experiment-branch", "then"))
    consumes("validate-experiment-exit", experiment, {"tasks_path": "tasks tasks-remediate",
             "explore_dir": "research research-revise", "written_paths": "implement resume-implement",
             "evidence_paths": "implement resume-implement"})
    stage07 = f"{ran('stage07-verify-and-exit')} and {ran('stage07-after-gov-check')}"
    delivery = f"{stage07} and {ran('stage07-exit-after-gov-check')} and {ran('validate-deliver-exit')}"
    bound("evaluate-cycle", "new_version_exit_path", cycle.get("new_version_exit_path"),
          f"(steps.persist-deliver-exit.output.persisted.state_path | when({delivery})) | default('')")
    bound("evaluate-cycle", "has_new_version_exit", cycle.get("has_new_version_exit"),
          f"{ran('engineering-loop')} and {delivery} and "
          "((steps.persist-deliver-exit.output.data.outcome | default('')) == 'READY_FOR_ACCEPTANCE')")
    bound("evaluate-cycle", "converge_result", cycle.get("converge_result"),
          f"(steps.converge.output.result | when({stage07})) | default('{{}}')")
    handoff = "''"
    verified_exit = "'{}'"
    request = "steps.converge.output.request.request_id | default('')"
    bound("evaluate-cycle", "verification_request", cycle.get("verification_request"), request)
    bound("validate-experiment-exit", "verification_request", experiment.get("verification_request"), request)
    guarded("validate-experiment-exit", "converge",
            "(steps.converge.output.result.outcome | default('')) in ['CONVERGED', 'DELIVERABLE_READY']")
    bound("evaluate-cycle", "experiment_exit", cycle.get("experiment_exit"),
          f"(steps.validate-experiment-exit.output.data | when({stage07} and {ran('stage07-exit-after-gov-check')} "
          f"and {ran('evaluate-experiment-branch')})) | default('{{}}')")
    for name, guard in (("persist-refactor-exit", "validate-refactor-exit-branch"),
                        ("persist-bug-exit", "validate-bug-exit-branch"),
                        ("persist-deliver-exit", "validate-deliver-exit")):
        fresh = f"{stage07} and {ran('stage07-exit-after-gov-check')} and {ran(guard)}"
        handoff = f"(steps.{name}.output.data.outcome | when({fresh})) | default({handoff})"
        verified_exit = f"(steps.{name}.output.persisted | when({fresh})) | default({verified_exit})"
        bound(name, "verification_request", steps.get(name, {}).get("inputs", {}).get("verification_request"), request)
        branch(name, ("engineering-loop", "then"), ("stage07-verify-and-exit", "then"),
               ("stage07-after-gov-check", "then"), ("stage07-exit-after-gov-check", "then"), (guard, "then"))
        need(name, order.get("validate-task-completion", 0) < order.get("converge", 0) < order.get(name, 0)
             < order.get("evaluate-cycle", 0), "completion, QA, exit and cycle settlement out of order")
    bound("evaluate-cycle", "handoff_outcome", cycle.get("handoff_outcome"), handoff)
    bound("evaluate-cycle", "verified_exit", cycle.get("verified_exit"), verified_exit)
    entry = validate("validate-accept-entry", "accept_entry_readiness")
    consumes("validate-accept-entry", entry, {"engineering_exit_path": "persist-deliver-exit"})
    for name, (check, state, scenario) in EXITS.items():
        data = validate(name, check)
        persist = steps.get(name, {}).get("persist", {})
        need(name, persist == {"state_path": f"evidence/state/{state}-exit.json", "scenario": scenario},
             "wrong or missing validated exit persistence")
        if state == "accept":
            bound(name, "record_signoff", data.get("record_signoff"),
                  "(steps.confirm-signoff.output.persisted | when((steps.confirm-signoff.output.persisted.decision_path "
                  "| default('')) != '')) | default(steps.collect-uat-feedback.output.persisted | default('{}'))")
            consumes(name, data, {
                "prepare": "validate-accept-entry", "round": "collect-uat-feedback",
                "record_signoff": "confirm-signoff collect-uat-feedback", "signoff_choice": "confirm-signoff",
                "feedback_choice": "collect-uat-feedback",
            })
            need(name, data.get("engineering_exit_path") == entry.get("engineering_exit_path"),
                 "acceptance exit must bind the same engineering exit as entry")
            continue
        if state == "deliver":
            bound(name, "repair_entry", data.get("repair_entry"),
                  "steps.validate-accept-entry.output.data | when(steps.accept-phase.output.condition_result "
                  "| default(false)) | default('{}')")
        need(name, expression(data.get("plan_review")) == expression(completion.get("plan_review")),
             "plan_review must select the same current review as completion", "SDD601")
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
