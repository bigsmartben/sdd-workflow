"""Join registry grants to logical artifacts and shared-field operations."""

from collections import defaultdict

from linter.diagnostics import Finding
from scripts.python import contract_check
from scripts.python.common import FORBIDDEN_UAT_EXECUTION_FIELDS

REGISTRY = "contracts/roles.json"
RECORDS = "delivery_acceptance_records"
TASKS = f"{RECORDS}.tasks"
LEDGER = f"{RECORDS}.acceptance_ledger"
EVIDENCE = f"{RECORDS}.evidence_records"
DELETIONS = {"requirement_contract.retired_deletion", "test_assets.retired_deletion"}

# Bridge the registry's field and permission vocabularies. None means a prohibited
# field. Owners come from the actual modes and actors, never from file extensions.
FIELD_TARGETS = {
    "requirement_contract": {
        "spec_content": "requirement_contract.spec",
        "prototype_html": "requirement_contract.prototype",
        "uat_expectations": "requirement_contract.uat_expectation",
        "lifecycle_state_freeze": "requirement_contract.lifecycle_transition",
        "uat_execution_fields": None,
    },
    "tasks.json": {
        "planning_fields": f"{TASKS}.task_graph",
        "research_evidence_planning": f"{TASKS}.research_evidence_planning",
        "execution_status": f"{TASKS}.execution_status",
        "research_evidence_verified": f"{TASKS}.research_evidence_verified",
        "runtime_continuation_pointers": None,
    },
    "governance.json": {
        "policy": "governance.policy",
        "agents_managed_index": "governance.agents_entrypoint",
    },
    "acceptance.json": {
        "uat_rounds": f"{LEDGER}.uat_rounds",
        "triage_findings": f"{LEDGER}.triage_findings",
        "repair_verifications": f"{LEDGER}.repair_verifications",
        "runtime_continuation_pointers": None,
    },
    "human_decision": {"decision_record": f"{RECORDS}.human_decision"},
    "evidence_records": {
        "qa_verification": f"{EVIDENCE}.qa_verification",
        "implement_self_check": f"{EVIDENCE}.implement_self_check",
        "architect_repro_baseline": f"{EVIDENCE}.architect_repro_baseline",
    },
}
FIELD_NAMES = {target: name for fields in FIELD_TARGETS.values() for name, target in fields.items() if target}
FIELD_NAMES["governance.agents_entrypoint.managed_index"] = FIELD_NAMES.pop("governance.agents_entrypoint")


def _problem(reason):
    return Finding("ROLE401", REGISTRY, reason)


def _permission(reason):
    return Finding("ROLE501", REGISTRY, reason)


def _artifacts(registry):
    return {f"{category}.{name}": spec
            for category, group in registry["asset_categories"].items()
            for name, spec in group["artifacts"].items()}


def _grants(registry):
    for op, command in registry["commands"].items():
        for mode, spec in command["modes"].items():
            yield op, f"{op}.{mode}", spec
    for actor, spec in registry["actors"].items():
        yield actor, f"actors.{actor}", spec


def _names(values):
    return isinstance(values, list) and all(isinstance(v, str) and v.strip() for v in values)


def _writers(key, declared, expected):
    if not _names(declared) or len(declared) != len(expected) or set(declared) != expected:
        yield _problem(f"{key} declares {declared!r}, expected {sorted(expected)} from grants")


def check_artifacts(registry: dict):
    commands = registry["commands"]
    artifacts = _artifacts(registry)
    grants = defaultdict(set)
    for writer, _, spec in _grants(registry):
        if _names(spec.get("writes")):
            for target in spec["writes"]:
                grants[target].add(writer)

    # Human edits the entrypoint, onboarding only its managed index. A human
    # decision authorizes applying policy but does not perform the Command edit.
    grants["governance.agents_entrypoint"].update(grants.pop("governance.agents_entrypoint.managed_index", set()))
    shared = registry["field_ownership"]
    for doc in sorted(shared.keys() - FIELD_TARGETS.keys()):
        yield _problem(f"field_ownership.{doc} has no logical artifact binding")
    for doc, targets in FIELD_TARGETS.items():
        fields = shared.get(doc, {}).get("fields", {})
        for name in sorted(fields.keys() - targets.keys()):
            yield _problem(f"{doc}.{name} has no permission binding")
        for name, target in targets.items():
            field = fields.get(name, {})
            key = f"field_ownership.{doc}.{name}"
            operation = "append" if doc == "acceptance.json" and target else "write"
            if ({"write", "append", "delete"} & field.keys()) - {operation}:
                yield _problem(f"{key} permits an operation other than {operation}")
            expected = grants[target] if target else set()
            if target == "governance.policy":
                expected = expected - {"human"}
                if field.get("requires_human_decision") != "GOVERNANCE_DECISION":
                    yield _problem(f"{key}.requires_human_decision must bind GOVERNANCE_DECISION")
            if name == "uat_execution_fields":
                missing = FORBIDDEN_UAT_EXECUTION_FIELDS - set(field.get("forbidden_fields", []))
                if missing:
                    yield _problem(f"{key}.forbidden_fields missing {sorted(missing)}")
            if target and not expected:
                yield _problem(f"{key} has no grant for {target}")
            yield from _writers(f"{key}.{operation}", field.get(operation), expected)
            if doc == "evidence_records":
                leaf = f"{RECORDS}.{name}"
                if not field.get("paths") or field["paths"] != artifacts.get(leaf, {}).get("paths"):
                    yield _problem(f"{key}.paths must match {leaf}")

    totals = defaultdict(set, {"governance.core_contracts": set()})
    for target, writers in grants.items():
        if target in DELETIONS or target in {"requirement_contract", "test_assets"}:
            # Confirmed retirement and external input do not confer authorship.
            continue
        if len({commands[w]["role"] for w in writers if w in commands}) > 1:
            yield _problem(f"{target} has conflicting professional writers {sorted(writers)}")
        if target == "product_implementation":
            target += ".source_and_config"
        if target.startswith(EVIDENCE + "."):
            totals[f"{RECORDS}.{target.split('.')[-1]}"].update(writers)
        totals[".".join(target.split(".")[:2])].update(writers)

    for key in sorted(totals.keys() | artifacts.keys()):
        artifact = artifacts.get(key, {})
        paths = artifact.get("paths")
        if not paths or not _names(paths):
            yield _problem(f"asset_categories.{key}.paths requires nonempty paths")
        if not totals[key] and key != "governance.core_contracts":
            yield _problem(f"asset_categories.{key} has no writer grant")
        yield from _writers(f"asset_categories.{key}.writers", artifact.get("writers"), totals[key])
    if artifacts.get(LEDGER, {}).get("history_policy") != "append_only":
        yield _problem(f"{LEDGER}.history_policy must preserve append_only history")


def _check_grant(registry, artifacts, owner, key, target):
    """Would the project ownership validator permit this declared operation?"""
    category, _, rest = target.partition(".")
    kind = rest.split(".")[0] or "source_and_config"
    field = FIELD_NAMES.get(target)
    leaf = field if kind == "evidence_records" else kind
    paths = artifacts.get(f"{category}.{leaf}", {}).get("paths", [])
    if not _names(paths):
        return  # Reported on the artifact itself.
    mode = key.split(".")[-1] if owner in registry["commands"] else None
    operation = "append" if kind == "acceptance_ledger" else "write"
    if key == "sdd.implement.CLEANUP_APPLY":
        operation = "delete"
    for path in paths:
        # The validator needs a file below a directory prefix. It performs no file I/O.
        try:
            result = contract_check.check_ownership(
                registry, actor=owner, mode=mode, path=path + "item" if path.endswith("/") else path,
                asset_category=category, artifact_kind="spec" if kind == "lifecycle_transition" else kind,
                operation=operation, field=field,
                human_approved=True, has_assignment=True,
            )
        except contract_check.ContractIOError as exc:
            yield _permission(f"{key}.writes {target} has invalid path {path!r}: {exc}")
            continue
        for violation in result["violations"]:
            yield _permission(f"{key}.writes {target} at {path}: {violation['message']}")


def check_permissions(registry: dict, decision_schema: dict):
    artifacts = _artifacts(registry)
    reads = registry["asset_categories"].keys() | artifacts.keys() | FIELD_NAMES.keys()
    writes_allowed = (artifacts.keys() | FIELD_NAMES.keys() | {"product_implementation"}) - {TASKS, LEDGER, EVIDENCE}
    decisions = set(decision_schema["properties"]["decision_kind"]["enum"])
    for name in sorted(contract_check.DECISION_KINDS ^ decisions):
        yield Finding("ROLE501", "contracts/human-decision.schema.json", f"decision_kind disagrees with validator on {name}")

    def check_access(owner, key, spec):
        if not _names(spec.get("reads")):
            yield _permission(f"{key}.reads requires a list of permission targets")
        else:
            for target in spec["reads"]:
                if target not in reads or (target.split(".")[0] == "engine_runtime_state" and owner != "workflow-engine"):
                    yield _permission(f"{key}.reads has unresolved or isolated target {target}")
        if not _names(spec.get("writes")):
            yield _permission(f"{key}.writes requires a list of permission targets")
            return set()
        return set(spec["writes"])

    ceilings = defaultdict(set)
    for owner, key, spec in _grants(registry):
        writes = yield from check_access(owner, key, spec)
        if owner in registry["commands"]:
            ceilings[registry["commands"][owner]["role"]].update(writes)
        for target in sorted(writes):
            if target in DELETIONS:
                if key != "sdd.implement.CLEANUP_APPLY":
                    yield _permission(f"{key}.writes cannot retire {target}")
                continue
            if owner == "external-producer" and target in {"requirement_contract", "test_assets", EVIDENCE}:
                continue
            if target not in writes_allowed:
                yield _permission(f"{key}.writes has no writable logical target {target}")
            else:
                yield from _check_grant(registry, artifacts, owner, key, target)
        if key in ("sdd.specify.CLASSIFY", "sdd.govern.PROPOSE", "sdd.converge.AUDIT") and writes:
            yield _permission(f"{key} must be read-only, found {sorted(writes)}")
        if key == "sdd.research.EVALUATE" and writes != {"test_assets.explore_notes"}:
            yield _permission(f"{key} may record only the experiment evaluation")
        if key == "sdd.implement.CLEANUP_APPLY" and writes != DELETIONS | {"product_implementation"}:
            yield _permission(f"{key} must be confined to approved retirement")
        plans = f"{RECORDS}.cleanup_plans"
        if key == "sdd.refactor.CLEANUP_PLAN":
            if writes != {plans}:
                yield _permission(f"{key} may write only the retirement assessment")
        elif plans in writes:
            yield _permission(f"{key} may not write {plans} outside CLEANUP_PLAN")
        decision = {"sdd.govern.APPLY": "GOVERNANCE_DECISION",
                    "sdd.implement.CLEANUP_APPLY": "CLEANUP_CONFIRMATION"}.get(key)
        if decision and spec.get("requires_human_decision") != decision:
            yield _permission(f"{key}.requires_human_decision must bind {decision}")
        elif "requires_human_decision" in spec and spec["requires_human_decision"] not in decisions:
            yield _permission(f"{key}.requires_human_decision references unknown {spec['requires_human_decision']}")
    for role, spec in registry["roles"].items():
        ceiling = spec["permission_ceiling"]
        allowed = yield from check_access(role, role, ceiling)
        for target in sorted(allowed - ceilings[role]):
            yield _permission(f"{role}.permission_ceiling.writes has no owned operation for {target}")
