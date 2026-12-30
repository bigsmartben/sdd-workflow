"""Lint the shipped acceptance rules against the requirement contract."""

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts/python")]
from data_contracts import load_contract_schema, load_domain_rules_catalog, load_strict_json  # noqa: E402
from acceptance_contracts import check_baseline, check_schemas, check_templates, check_ownership  # noqa: E402
from acceptance_workflow import check_workflow, WorkflowDefinition  # noqa: E402


def lint(catalog: dict, contract: dict) -> list[str]:
    errors = []
    properties = contract["properties"]
    types = set(properties["requirement_types"]["items"]["enum"])
    obligation = properties["delivery_obligations"]["items"]
    kinds = set(obligation["properties"]["kind"]["enum"])
    definitions = catalog["requirement_types"]

    # Derive expected coverage from the contract, independently of the catalog.
    for name in sorted(types - definitions.keys()):
        errors.append(f"{name} has no acceptance rules")
    for name in sorted(definitions.keys() - types):
        errors.append(f"{name} is not a contract requirement type")

    def require_array(schema: dict, owner: str, field: str) -> None:
        spec = schema["properties"][field]
        if field not in schema["required"] or spec.get("type") != "array" or spec.get("minItems", 0) < 1:
            errors.append(f"{owner} must require nonempty {field}")

    for field in ("requirement_types", "delivery_obligations"):
        require_array(contract, "requirement-contract", field)
    for field in ("acceptance_criteria", "verification_layers"):
        require_array(obligation, "delivery_obligations", field)

    def check_text(owner: str, field: str, values: list[str]) -> None:
        if not values or any(not value.strip() for value in values):
            errors.append(f"{owner}.{field} must contain nonblank entries")

    covered = set()
    for name, definition in definitions.items():
        if definition["type_id"] != name:
            errors.append(f"{name}.type_id must match the catalog key")
        check_text(name, "minimum_qa_checks", definition["minimum_qa_checks"])
        allowed = set(definition["allowed_obligation_kinds"])
        for kind in sorted(allowed - kinds):
            errors.append(f"{name} allows unknown obligation kind {kind}")
        if name in types:
            covered.update(allowed)
    for kind in sorted(kinds - covered):
        errors.append(f"No requirement type covers obligation kind {kind}")
    check_text(
        "custom_domain_policy", "generic_required_checks",
        catalog["custom_domain_policy"]["generic_required_checks"],
    )

    domain_ids = set()
    rules = []
    for domain in catalog["domains"]:
        domain_id = domain["domain_id"]
        if domain_id in domain_ids:
            errors.append(f"Duplicate domain ID {domain_id}")
        domain_ids.add(domain_id)
        rules.extend(domain["rules"])
    for rule in catalog["cross_domain_rules"]:
        for unknown in sorted(set(rule["domain_ids"]) - domain_ids):
            errors.append(f"{rule['rule_id']} references unknown domain {unknown}")
        rules.append(rule)

    seen = set()
    targets = set(properties) | set(properties["summary"]["properties"])
    targets.update("prototype." + key for key in properties["prototype"]["properties"])
    targets.update("uat." + key for key, spec in load_contract_schema(None, "uat")["properties"].items() if spec)
    for rule in rules:
        rule_id = rule["rule_id"]
        if rule_id in seen:
            errors.append(f"Duplicate rule ID {rule_id}")
        seen.add(rule_id)
        for field in ("deliverable_targets", "qa_positive_checks", "qa_negative_checks"):
            check_text(rule_id, field, rule[field])
        for target in sorted(set(rule["deliverable_targets"]) - targets):
            errors.append(f"{rule_id} references unknown deliverable {target}")
        conditions = ("trigger_condition",) if "domain_ids" in rule else ("applicability_condition", "exclusion_condition")
        for field in conditions:
            check_text(rule_id, field, [rule[field]])
    return errors


def main() -> int:
    errors = []
    try:
        catalog = load_domain_rules_catalog(None)
        contract = load_contract_schema(None, "contract")
        roles = load_strict_json(ROOT / "contracts/roles.json")
        errors = lint(catalog, contract)
        errors.extend(check_schemas(ROOT, contract, roles))
        errors.extend(check_ownership(roles))
        errors.extend(check_templates(ROOT, catalog))
        base = os.environ.get("ACCEPTANCE_DIFF_BASE") or ("HEAD" if (ROOT / ".git").exists() else "")
        errors.extend(check_baseline(ROOT, catalog, base))
        workflow = WorkflowDefinition.from_yaml(ROOT / "workflows/sdd/workflow.yml")
        errors.extend(check_workflow(workflow, roles))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        errors.append(f"Cannot validate acceptance rules: {exc}")
    for error in errors:
        print(f"acceptance: {error}", file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
