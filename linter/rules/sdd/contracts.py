"""Cross-file invariants for the Core schemas, ownership matrix and shipped examples."""

from html.parser import HTMLParser
from pathlib import Path
import subprocess

from linter.diagnostics import Finding
from sdd_workflow.core.roles import REQUIRED_ROLES

import contract_check
import sdd_conditions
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

    names = {
        "acceptance-ledger", "domain-rules", "evidence-record", "governance", "human-decision",
        "requirement-contract", "scenario-state", "step-outcome", "step-request", "tasks",
        "uat-expectation", "work-package",
    }
    expected = {name + ".schema.json" for name in names} | {"roles.json", "domain-rules.json"}
    paths = list((root / "contracts").glob("*.json"))
    for name in sorted(expected ^ {p.name for p in paths}):
        errors.append(f"unexpected or missing contract {name}")
    for path in paths:
        if not isinstance(load_strict_json(path), dict):
            errors.append(f"{path.name} must be an object")
    rules = load_strict_json(root / "contracts/domain-rules.schema.json")
    if not rules["$schema"].endswith("2020-12/schema") or rules["additionalProperties"] is not False:
        errors.append("domain-rules.schema.json must remain closed Draft 2020-12")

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

    package = load_strict_json(root / "contracts/work-package.schema.json")
    refactor = package["then"]
    targets = refactor["properties"]["targets"]
    target = fields(targets["additionalProperties"], "targets", "description paths criteria")
    criteria = target["criteria"]
    fields(criteria["additionalProperties"], "criteria", "when observe operator expected evidence layer")
    if ("targets" not in refactor["required"] or package["properties"]["targets"].get("type") != "object"
            or any(group.get("minProperties", 0) < 1 for group in (targets, criteria))):
        errors.append("work-package requires nonempty refactor targets and criteria")
    review = fields(contract["$defs"]["qaCoverageReport"], "qaCoverageReport",
                    "rules_version target_digest independent_domains coverage_items")
    coverage = review["coverage_items"]["items"]
    fields(coverage, "qaCoverageReport.coverage_items", "item_id dimension severity applicability basis conclusion",
           "item_id basis")
    if (coverage["if"]["properties"]["applicability"] != {"const": "NOT_APPLICABLE"}
            or "qa_approved_exemption" not in coverage["then"]["required"]
            or coverage["then"]["properties"]["qa_approved_exemption"].get("const") is not True
            or "target_refs" not in coverage["else"]["required"]
            or coverage["else"]["properties"]["target_refs"].get("minItems", 0) < 1):
        errors.append("qaCoverageReport.coverage_items require independent exemption or target references")
    fields(review["ui_checks"]["items"], "qaCoverageReport.ui_checks",
           "uat_id viewport locale role visual behavior observed", "observed")
    state = load_strict_json(root / "contracts/scenario-state.schema.json")["$defs"]
    report = fields(state["testReport"], "testReport",
                    "report_id path format digest product_version contract_revision entrypoint")
    bindings = fields(report["case_bindings"]["items"], "testReport.case_bindings",
                      "test_id layer condition_refs", "test_id condition_refs")
    if set(bindings["layer"]["enum"]) != {"UNIT", "INTEGRATION", "DELIVERABLE"}:
        errors.append("testReport.case_bindings.layer must reference an objective verification layer")
    fields(state["requiredVerification"], "requiredVerification", "condition_ref layer")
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
    verification = fields(evidence["verification"], "verification", "format report_path report_digest case_results")
    cases = fields(verification["case_results"]["items"], "verification.case_results",
                   "test_id asset_path condition_refs layer status source_digests inputs components")
    if set(cases["status"]["enum"]) != {"PASSED", "FAILED"}:
        errors.append("verification.case_results.status must retain both passing and failing observations")
    execution = fields(verification.get("execution", {}), "verification.execution", "mode inputs started_at argv_digest")
    if set(execution["mode"]["enum"]) != {"direct", "import"} or "unknown" not in execution["inputs"]["enum"]:
        errors.append("verification.execution must distinguish direct and imported runs and unknown inputs")
    workspace = execution["workspace"]
    fields(workspace, "verification.execution.workspace", "commit index files")
    decision = load_strict_json(root / "contracts/human-decision.schema.json")
    if decision["properties"]["target"]["properties"].get("workspace") != workspace:
        errors.append("human-decision.target.workspace must match verification.execution.workspace")
    acceptance = fields(evidence["verification"]["properties"]["acceptance"], "verification.acceptance",
                        "contract_path authorization_path review_approval_path authorization_digest "
                        "execution_policy_digest scope conditions", "conditions")
    if not {"included", "excluded"}.issubset(acceptance["scope"]["required"]):
        errors.append("verification.acceptance.scope must retain inclusions and exclusions")
    fields(acceptance["conditions"]["items"], "verification.acceptance.conditions",
           "condition_id dependency_digest layer revision", "condition_id layer revision")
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
    if registry["schema_version"] != "2.0" or tuple(roles) != REQUIRED_ROLES:
        errors.append("schema_version 2.0 must declare the five logical roles in order")
    if set(registry["asset_categories"]) != {
        "governance", "requirement_contract", "product_implementation", "test_assets",
        "delivery_acceptance_records", "engine_runtime_state",
    }:
        errors.append("asset_categories must preserve the six ownership boundaries")
    isolation = registry["isolation_rules"]
    if ("align_corpus" in isolation or "domain_corpus" in registry["asset_categories"]["governance"]["artifacts"]
            or isolation["engine_runtime_state"]["allowed_writers"] != ["workflow-engine"]):
        errors.append("isolation_rules must preserve exclusive engine state and retired corpus boundaries")
    commands = registry["commands"]
    if ("ALIGN" in commands["sdd.specify"]["modes"]["CLASSIFY"]["outcomes"]
            or set(commands) & set(registry["retired_commands"])):
        errors.append("retired command or ALIGN outcome in registry")
    if commands["sdd.implement"]["modes"]["EXECUTE"].get("requires_non_empty_assignment") is not True:
        errors.append("EXECUTE requires a nonempty assignment")
    if roles["sdd-qa"]["isolation"] != "isolated_from_build_roles":
        errors.append("sdd-qa must be isolated from build roles")
    for role, definition in roles.items():
        expected = sorted(name for name, c in commands.items() if c["role"] == role)
        if sorted(definition["commands"]) != expected:
            errors.append(f"{role}.commands must map each owned command exactly once")
        ceiling = set(definition["permission_ceiling"]["writes"])
        if role == "sdd-qa" and ceiling != {qa}:
            errors.append("sdd-qa may only write independent verification evidence")
        if role != "sdd-qa" and any(qa == p or qa.startswith(p + ".") for p in ceiling):
            errors.append(f"{role} may not write QA evidence")
    for name, command in registry["commands"].items():
        role = command["role"]
        if name not in roles[role]["commands"] or (role == "sdd-qa") != (name == "sdd.converge"):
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


class _PrototypeAnchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.anchors = []

    def handle_starttag(self, tag, attrs):
        self.anchors.extend(value for name, value in attrs if name == "data-spec-ref")


def check_templates(root: Path, catalog: dict) -> list[str | Finding]:
    errors = []
    docs = {}
    for name in sorted(JSON_DATA_TEMPLATES):
        path = root / "templates" / f"{name}.json"
        validate_json_template_bytes(name, path.read_bytes())
        kind = name.removesuffix("-template")
        doc = docs[kind] = load_strict_json(path)
        schema_kind = {"spec": "contract", "retirement": "cleanup", "verify": "evidence"}.get(kind, kind)
        schema = load_contract_schema(None, schema_kind)
        for violation in validate_schema(doc, schema):
            # The draft seed deliberately defers the applicability decision to Specify.
            if (kind == "spec" and violation["path"] == "$.prototype.applicability"
                    and doc["prototype"]["applicability"] == "PENDING" and violation["code"] == "SCHEMA_ENUM_ERROR"):
                continue
            errors.append(f"{name}: {violation['message']}")
        if kind in {"spec", "bug", "explore", "refactor"} or "domain_rules_version" in doc:
            if doc.get("domain_rules_version") != catalog["rules_version"]:
                errors.append(Finding("SDD601", f"templates/{name}.json", f"{name}: stale domain_rules_version"))
        for assessment in doc.get("domain_assessments", []):
            if assessment.get("rules_version") != catalog["rules_version"]:
                errors.append(f"{name}: stale domain assessment rules_version")
    refactor = docs["refactor"]
    if set(refactor["scope"]["included"]) - refactor["targets"].keys():
        errors.append("refactor-template.scope.included references unknown targets")
    spec, uat, plan = docs["spec"], docs["uat"], docs["tasks"]
    if spec["prototype"] != {"applicability": "PENDING"}:
        errors.append("spec-template.prototype must defer applicability with no path or anchors")
    # Comments and scripts must not introduce anchors the project validator sees only in source.
    prototype = "templates/prototype-template.md"
    html = (root / prototype).read_text(encoding="utf-8")
    parser = _PrototypeAnchors()
    parser.feed(html)
    parser.close()
    anchors = contract_check._DATA_SPEC_REF_RE.findall(html)
    if anchors != parser.anchors:
        errors.append(Finding("SDD101", prototype, "Declare quoted data-spec-ref values only on HTML elements"))
    for anchor in anchors:
        if not contract_check.PROTO_ANCHOR_RE.fullmatch(anchor):
            errors.append(Finding("SDD101", prototype, f"Invalid data-spec-ref {anchor!r} in prototype example"))
    if (plan["schema_version"] != "1.0" or plan["artifact"] != "tasks"
            or {"contract_coverage", "assigned_tasks", "current_batch"} & plan.keys()
            or "research_evidence" not in plan or len(plan.get("verification_coverage", [])) < 2):
        errors.append("tasks-template must use a single verification_coverage and no execution assignments")
    governance = docs["governance"]
    checks = governance["verification_obligations"]
    if (governance["artifact"] != "governance" or governance["schema_version"] != "1.0"
            or governance["delivery_phase"]["phase"] != "ONLINE_MAINTENANCE"
            or set(checks["layers"]) != {"UNIT", "INTEGRATION", "DELIVERABLE", "HUMAN"}
            or checks["require_test_first"] is not True or checks["require_agent_independent_tests"] is not True):
        errors.append("governance-template must carry maintenance phase and independent layered verification")
    for name, ref in (("uat", uat), ("tasks", plan["context"])):
        if (ref["contract_id"], ref["contract_revision"]) != (spec["contract_id"], spec["revision"]):
            errors.append(f"{name}-template: stale contract binding")

    def ids(rows, key):
        result = {r[key] for r in rows}
        if len(result) != len(rows):
            errors.append(f"duplicate {key} in templates")
        return result

    def refs(owner, values, valid, filename="spec-template"):
        for value in sorted(set(values) - valid):
            errors.append(Finding("SDD101", f"templates/{filename}.json", f"{owner}: unresolved reference {value}"))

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
            if not binding["basis"].strip() or (binding["applicability"] == "NOT_APPLICABLE"
                    and not binding.get("not_applicable_reason", "").strip()):
                errors.append(Finding("SDD201", "templates/spec-template.json",
                                      f"{domain}: incomplete applicability basis for {binding['rule_id']}"))
            if binding["rule_id"] in declared and declared[binding["rule_id"]]["severity"] != binding["severity"]:
                errors.append(f"{domain}: severity mismatch for {binding['rule_id']}")

    requirements = ids(spec["requirements"], "req_id")
    stories = ids(spec["stories"], "story_id")
    sources = requirements | stories | ids(spec["success_criteria"], "sc_id")
    for scenario in uat["scenarios"]:
        refs(scenario["uat_id"], scenario["requirement_refs"], sources, "uat-template")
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
        refs(task["task_id"], task["refs"], sources | obligations, "tasks-template")
        refs(task["task_id"], task.get("obligation_refs", []), obligations, "tasks-template")
        refs(task["task_id"], task["depends"], task_ids - {task["task_id"]}, "tasks-template")
        if task["status"] == "COMPLETED" and not task["verified_evidence_refs"]:
            errors.append(Finding("SDD301", "templates/tasks-template.json",
                                  f"{task['task_id']}: completed without verified evidence"))
    ids(plan["verification_coverage"], "condition_id")
    # Bind only the examples shown. Complete coverage depends on the authorized scope.
    conditions, _ = sdd_conditions.derive(
        {"source_doc": spec, "source_revision": spec["revision"], "uat_doc": uat},
        contract_check._build_contract_id_sets(spec, uat, None), sources | obligations, set(),
    )
    coverage = sdd_conditions.assign(conditions, plan, set())
    assigned = {c["condition_id"] for c in coverage["conditions"] if "responsible_task" in c}
    for row in plan["verification_coverage"]:
        refs(row["condition_id"], [row["source_id"]], sources | obligations, "tasks-template")
        if row["kind"] == "OBJECTIVE":
            refs(row["condition_id"], [row["responsible_task"]], task_ids, "tasks-template")
        if row["condition_id"] not in assigned:
            errors.append(Finding("SDD101", "templates/tasks-template.json",
                                  f"Unbound condition_id {row['condition_id']!r} for {row['source_id']} at {row['layer']}"))
    return errors
