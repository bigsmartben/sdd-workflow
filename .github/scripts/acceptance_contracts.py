"""Cross-file invariants for the Core schemas, ownership matrix and shipped examples."""

from pathlib import Path
import subprocess

from data_contracts import (
    JSON_DATA_TEMPLATES, load_contract_schema, load_strict_json, load_strict_json_bytes,
    validate_json_template_bytes, validate_schema,
)


def check_version(catalog: dict, previous: dict) -> list[str]:
    # Ignore formatting and catalog display metadata. The report binds rules_version.
    policy = ("requirement_types", "domains", "cross_domain_rules", "custom_domain_policy", "clarification_budget")
    before = tuple(map(int, previous["rules_version"].split(".")))
    after = tuple(map(int, catalog["rules_version"].split(".")))
    if after < before or (after == before and any(catalog[k] != previous[k] for k in policy)):
        return ["domain-rules.json: advance rules_version and reassess evidence for changed rules"]
    return []


def check_baseline(root: Path, catalog: dict, base: str) -> list[str]:
    if not base or base == "0" * 40:
        return []
    result = subprocess.run(
        ["git", "show", "--no-ext-diff", "--end-of-options", f"{base}:contracts/domain-rules.json"],
        cwd=root, capture_output=True, check=False,
    )
    if result.returncode:
        return [f"Cannot read contracts/domain-rules.json at {base}"]
    return check_version(catalog, load_strict_json_bytes(result.stdout, base))


def check_schemas(root: Path, contract: dict, roles: dict) -> list[str]:
    errors = []

    def fields(doc: dict, path: str, required: str = "", nonempty: str = "") -> dict:
        properties = doc["properties"]
        for name in required.split():
            if name not in doc.get("required", []) or not properties.get(name):
                errors.append(f"{path}.{name} must be required")
        for name in nonempty.split():
            spec = properties[name]
            if spec.get("type") == "array":
                if spec.get("minItems", 0) < 1:
                    errors.append(f"{path}.{name} must be nonempty")
            elif spec.get("type") != "string" or spec.get("minLength", 0) < 1:
                errors.append(f"{path}.{name} must be nonempty")
        return properties

    props = fields(contract, "contract", "summary revision content_digests requirements success_criteria uat")
    fields(props["summary"], "summary", "scope_included scope_excluded", "scope_included")
    obligation = props["delivery_obligations"]["items"]
    fields(obligation, "obligation", "obligation_id kind target_refs status")
    fields(props["cross_domain_conditions"]["items"], "cross_domain_conditions",
           "domain_ids acceptance_criteria target_refs", "domain_ids acceptance_criteria")
    domains = fields(props["domain_assessments"]["items"], "domain_assessments",
                     "domain_id rules_version scope_refs applicability rationale")
    fields(domains["rule_bindings"]["items"], "rule_bindings", "rule_id severity applicability basis", "basis")
    tasks = fields(load_contract_schema(None, "tasks"), "tasks", "tasks revision context")
    task = fields(tasks["tasks"]["items"], "task",
                  "task_id task_type refs depends done_when status verified_evidence_refs", "refs done_when")
    fields(tasks["satisfied_by_evidence"]["items"], "satisfied_by_evidence",
           "source_id evidence_refs basis", "source_id evidence_refs basis")
    row = fields(tasks["verification_coverage"]["items"], "verification_coverage",
                 "condition_id source_id kind layer responsible_task done_when", "source_id done_when")
    layers = set(obligation["properties"]["verification_layers"]["items"]["enum"])
    policy = load_contract_schema(None, "governance")["properties"]["verification_obligations"]
    if layers != set(row["layer"]["enum"]) or layers != set(policy["properties"]["layers"]["items"]["enum"]):
        errors.append("verification layers disagree across contract, governance and task coverage")
    guides = roles["commands"]["sdd.implement"]["guides"]
    if set(task["task_type"]["enum"]) != set(guides):
        errors.append("task types and implementation guides disagree")

    uat = load_contract_schema(None, "uat")
    scenarios = fields(uat, "uat", "contract_id contract_revision scenarios")["scenarios"]["items"]
    fields(scenarios, "uat.scenarios", "uat_id actions expected_results pass_criteria requirement_refs",
           "actions expected_results pass_criteria requirement_refs")
    ownership = roles["field_ownership"]
    frozen = ownership["requirement_contract"]
    forbidden = frozen["fields"]["uat_execution_fields"]["forbidden_fields"]
    for doc in (uat, scenarios):
        for name in forbidden:
            if doc["properties"].get(name) is not False:
                errors.append(f"UAT expectations must prohibit execution field {name}")
    if set(frozen["editable_states"]) & set(frozen["immutable_states"]) or "APPROVED" not in frozen["immutable_states"]:
        errors.append("approved contracts must remain immutable")
    decision = fields(load_contract_schema(None, "human-decision"), "decision",
                      "decision_kind verdict actor source target scope")
    fields(decision["target"], "decision.target", "object_id version content_digests")
    fields(decision["scope"], "decision.scope", "included excluded", "included")
    rounds = fields(load_contract_schema(None, "acceptance"), "ledger", "contract_id rounds")["rounds"]
    fields(rounds["items"], "round", "product_version contract_revision uat_progress findings")

    evidence = fields(load_strict_json(root / "contracts/evidence-record.schema.json"), "evidence",
                      "evidence_id evidence_kind subject version_binding environment input method recorded_at "
                      "execution_status actual_result producer")
    fields(evidence["subject"], "evidence.subject", "object_kind object_id target_refs", "target_refs")
    fields(evidence["method"], "evidence.method", "kind command_or_steps reproducible", "command_or_steps")
    fields(evidence["actual_result"], "evidence.actual_result", "summary artifacts", "summary")
    version = fields(evidence["version_binding"], "version_binding", "product_version contract_ref source_digests")
    fields(version["contract_ref"], "contract_ref", "contract_id revision content_digests")
    fields(version["product_version"], "product_version", "version_id", "version_id")
    if version["contract_ref"]["properties"]["content_digests"].get("minProperties", 0) < 1:
        errors.append("contract_ref.content_digests cannot be empty")
    return errors


def check_ownership(registry: dict) -> list[str]:
    errors = []
    roles = registry["roles"]
    ownership = registry["field_ownership"]
    qa = "delivery_acceptance_records.evidence_records.qa_verification"
    if roles["sdd-qa"]["isolation"] != "isolated_from_build_roles":
        errors.append("sdd-qa must be isolated from build roles")
    for role, definition in roles.items():
        ceiling = set(definition["permission_ceiling"]["writes"])
        if role == "sdd-qa" and ceiling != {qa}:
            errors.append("sdd-qa may only write independent verification evidence")
        if role != "sdd-qa" and any(qa == p or qa.startswith(p + ".") for p in ceiling):
            errors.append(f"{role} may not write QA evidence")
    for name, command in registry["commands"].items():
        role = command["role"]
        if name not in roles[role]["commands"] or (role == "sdd-qa") != (name in {"sdd.analyze", "sdd.converge"}):
            errors.append(f"{name}: incorrect role ownership")
        for mode, definition in command["modes"].items():
            writes = set(definition["writes"])
            if writes - set(roles[role]["permission_ceiling"]["writes"]):
                errors.append(f"{name}.{mode} exceeds {role} write permissions")
            if role == "sdd-qa" and writes != ({qa} if mode == "VERIFY" else set()):
                errors.append(f"{name}.{mode} violates QA write isolation")
    for artifact, field, writers in (
        ("requirement_contract", "spec_content", {"sdd.specify"}),
        ("requirement_contract", "uat_expectations", {"sdd.specify"}),
        ("requirement_contract", "lifecycle_state_freeze", {"workflow-engine"}),
        ("requirement_contract", "uat_execution_fields", set()),
        ("tasks.json", "planning_fields", {"sdd.tasks"}),
        ("tasks.json", "execution_status", {"sdd.implement"}),
        ("evidence_records", "qa_verification", {"sdd.converge"}),
        ("human_decision", "decision_record", {"human", "workflow-engine"}),
    ):
        if set(ownership[artifact]["fields"][field]["write"]) != writers:
            errors.append(f"{artifact}.{field}: invalid writers")
    if ownership["acceptance.json"]["history_policy"] != "append_only":
        errors.append("acceptance history must be append-only")
    return errors


def check_templates(root: Path, catalog: dict) -> list[str]:
    errors = []
    docs = {}
    for name in sorted(JSON_DATA_TEMPLATES):
        path = root / "templates" / f"{name}.json"
        validate_json_template_bytes(name, path.read_bytes())
        kind = name.removesuffix("-template")
        doc = docs[kind] = load_strict_json(path)
        schema = load_contract_schema(None, "contract" if kind == "spec" else kind)
        for violation in validate_schema(doc, schema):
            # The draft seed deliberately defers the applicability decision to Specify.
            if (kind == "spec" and violation["path"] == "$.prototype.applicability"
                    and doc["prototype"]["applicability"] == "PENDING" and violation["code"] == "SCHEMA_ENUM_ERROR"):
                continue
            errors.append(f"{name}: {violation['message']}")
        if kind in {"spec", "bug", "explore", "refactor"} or "domain_rules_version" in doc:
            if doc.get("domain_rules_version") != catalog["rules_version"]:
                errors.append(f"{name}: stale domain_rules_version")
        for assessment in doc.get("domain_assessments", []):
            if assessment.get("rules_version") != catalog["rules_version"]:
                errors.append(f"{name}: stale domain assessment rules_version")
    spec, uat, plan = docs["spec"], docs["uat"], docs["tasks"]
    for name, ref in (("uat", uat), ("tasks", plan["context"])):
        if (ref["contract_id"], ref["contract_revision"]) != (spec["contract_id"], spec["revision"]):
            errors.append(f"{name}-template: stale contract binding")

    def ids(rows, key):
        result = {r[key] for r in rows}
        if len(result) != len(rows):
            errors.append(f"duplicate {key} in templates")
        return result

    def refs(owner, values, valid):
        for value in sorted(set(values) - valid):
            errors.append(f"{owner}: unresolved reference {value}")

    rules = {d["domain_id"]: {r["rule_id"]: r for r in d["rules"]} for d in catalog["domains"]}
    for assessment in spec["domain_assessments"]:
        domain = assessment["domain_id"]
        refs("domain_assessments", [domain], rules.keys())
        bindings = assessment.get("rule_bindings", [])
        declared = rules.get(domain, {})
        bound = ids(bindings, "rule_id")
        refs(domain, bound, declared.keys())
        if assessment["applicability"] == "APPLICABLE":
            for rid, rule in declared.items():
                if rule["severity"] == "REQUIRED" and rid not in bound:
                    errors.append(f"{domain}: missing required binding {rid}")
        for binding in bindings:
            if binding["rule_id"] in declared and declared[binding["rule_id"]]["severity"] != binding["severity"]:
                errors.append(f"{domain}: severity mismatch for {binding['rule_id']}")

    requirements = ids(spec["requirements"], "req_id")
    stories = ids(spec["stories"], "story_id")
    sources = requirements | stories | ids(spec["success_criteria"], "sc_id")
    for scenario in uat["scenarios"]:
        refs(scenario["uat_id"], scenario["requirement_refs"], sources)
    sources |= ids(uat["scenarios"], "uat_id")
    obligations = ids(spec["delivery_obligations"], "obligation_id")
    scope = ids(spec["scope_items"], "scope_id")
    for assessment in spec["domain_assessments"]:
        refs(assessment["domain_id"], assessment["scope_refs"], scope)
        for binding in assessment.get("rule_bindings", []):
            refs(binding["rule_id"], binding.get("target_refs", []), sources | obligations)
    for req in spec["requirements"]:
        domains = req.get("domain_ids", [])
        refs(req["req_id"], domains, rules.keys())
        refs(req["req_id"], req.get("story_refs", []), stories)
        refs(req["req_id"], req.get("rule_refs", []), {r for d in domains for r in rules.get(d, {})})
    for criterion in spec["success_criteria"]:
        refs(criterion["sc_id"], criterion.get("requirement_refs", []), requirements)
    allowed = {k for t in spec["requirement_types"] for k in catalog["requirement_types"][t]["allowed_obligation_kinds"]}
    for item in spec["scope_items"]:
        refs(item["scope_id"], item.get("obligation_refs", []), obligations)
        refs(item["scope_id"], item.get("target_refs", []), sources)
    for item in spec["delivery_obligations"]:
        if not all(value.strip() for value in item["acceptance_criteria"]):
            errors.append(f"{item['obligation_id']}: blank acceptance criterion")
        refs(item["obligation_id"], item.get("depends_on", []), obligations - {item["obligation_id"]})
        refs(item["obligation_id"], item.get("domain_ids", []), rules.keys())
        refs(item["obligation_id"], item["target_refs"], sources)
        refs(item["obligation_id"], item.get("scope_refs", []), scope)
        refs(item["obligation_id"], [item["kind"]], allowed)
    task_ids = ids(plan["tasks"], "task_id")
    for task in plan["tasks"]:
        refs(task["task_id"], task["refs"], sources | obligations)
        refs(task["task_id"], task.get("obligation_refs", []), obligations)
        refs(task["task_id"], task["depends"], task_ids - {task["task_id"]})
        if task["status"] == "COMPLETED" and not task["verified_evidence_refs"]:
            errors.append(f"{task['task_id']}: completed without verified evidence")
    for row in plan["verification_coverage"]:
        refs(row["condition_id"], [row["source_id"]], sources | obligations)
        if row["kind"] == "OBJECTIVE":
            refs(row["condition_id"], [row["responsible_task"]], task_ids)
    return errors
