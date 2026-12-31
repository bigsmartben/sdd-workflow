"""Exercise the actual registry's logical products, field operations and mode grants."""

import json
from pathlib import Path

import pytest

from linter.rules.sdd.authority import check_artifacts, check_permissions

ROOT = Path(__file__).resolve().parents[2]
DECISIONS = "contracts/human-decision.schema.json"
REGISTRY = "contracts/roles.json"


@pytest.fixture
def registry():
    return json.loads((ROOT / REGISTRY).read_text(encoding="utf-8"))


def permissions(registry):
    return list(check_permissions(registry, json.loads((ROOT / DECISIONS).read_text(encoding="utf-8"))))


def test_shared_files_and_cross_role_reads_are_not_conflicts(registry):
    # Planning and execution share tasks.json. Two Architect commands share
    # baseline evidence. Experiment definitions and code share tests/explore/.
    registry["commands"]["sdd.tasks"]["modes"]["PLAN"]["reads"].extend([
        "requirement_contract.prototype", "test_assets.formal_tests",
        "delivery_acceptance_records.evidence_records.qa_verification",
    ])
    assert not permissions(registry)
    assert not list(check_artifacts(registry))


@pytest.mark.parametrize("doc, field, change", [
    ("requirement_contract", "prototype_html", None),
    ("requirement_contract", "uat_expectations", {"write": ["sdd.converge"]}),
    ("tasks.json", "research_evidence_planning", {"write": ["sdd.implement"]}),
    ("tasks.json", "research_evidence_verified", {"write": ["sdd.tasks"]}),
    ("tasks.json", "runtime_continuation_pointers", {"write": ["workflow-engine"]}),
    ("governance.json", "policy", {"requires_human_decision": "ACCEPTANCE_SIGNOFF"}),
    ("acceptance.json", "triage_findings", {"write": ["sdd.bug"]}),
    ("acceptance.json", "repair_verifications", {"append": ["sdd.implement", "sdd.bug"]}),
    ("acceptance.json", "uat_rounds", {"append": ["sdd.converge"]}),
    ("evidence_records", "qa_verification", {"paths": ["evidence/implement/"]}),
    ("evidence_records", "architect_repro_baseline", {"write": ["sdd.bug"]}),
    ("human_decision", "decision_record", {"append": ["sdd.specify"]}),
])
def test_shared_field_operations(registry, doc, field, change):
    fields = registry["field_ownership"][doc]["fields"]
    if change is None:
        del fields[field]
    else:
        fields[field].update(change)
    assert any(f.code == "ROLE401" and f.path == REGISTRY and f"{doc}.{field}" in f.reason
               for f in check_artifacts(registry))


@pytest.mark.parametrize("category, artifact, writer", [
    ("requirement_contract", "prototype", "sdd.implement"),
    ("test_assets", "formal_tests", "sdd.converge"),
    ("test_assets", "explore_notes", "sdd.implement"),
    ("delivery_acceptance_records", "tasks", "sdd.research"),
    ("delivery_acceptance_records", "human_decision", "sdd.analyze"),
    ("delivery_acceptance_records", "evidence_records", "unknown"),
    ("governance", "core_contracts", "sdd.govern"),
])
def test_artifact_writer_must_have_a_grant(registry, category, artifact, writer):
    registry["asset_categories"][category]["artifacts"][artifact]["writers"].append(writer)
    assert any(f.code == "ROLE401" and f"{category}.{artifact}.writers" in f.reason
               and writer in f.reason for f in check_artifacts(registry))


def test_adding_writer_to_ceiling_mode_and_artifact_cannot_authorize_cross_role_edit(registry):
    target = "test_assets.formal_tests"
    registry["roles"]["sdd-planner"]["permission_ceiling"]["writes"].append(target)
    registry["commands"]["sdd.tasks"]["modes"]["PLAN"]["writes"].append(target)
    registry["asset_categories"]["test_assets"]["artifacts"]["formal_tests"]["writers"].append("sdd.tasks")
    assert any(f.code == "ROLE401" and target in f.reason and "sdd.tasks" in f.reason
               for f in check_artifacts(registry))


@pytest.mark.parametrize("command, mode, field, target", [
    ("specify", "CLASSIFY", "writes", "requirement_contract.prototype"),
    ("govern", "PROPOSE", "writes", "governance.policy"),
    ("research", "EVALUATE", "writes", "test_assets.research_evidence"),
    ("refactor", "CLEANUP_PLAN", "writes", "delivery_acceptance_records.refactor_packages"),
    ("refactor", "SPECIFY", "writes", "delivery_acceptance_records.cleanup_plans"),
    ("implement", "EXECUTE", "writes", "test_assets.retired_deletion"),
    ("implement", "CLEANUP_APPLY", "writes", "test_assets.formal_tests"),
    ("tasks", "REMEDIATE", "writes", "delivery_acceptance_records.tasks"),
    ("tasks", "PLAN", "reads", "test_assets.unknown"),
    ("converge", "VERIFY", "reads", "engine_runtime_state.run_checkpoints"),
])
def test_mode_grants_need_a_resolved_and_authorized_target(registry, command, mode, field, target):
    op = f"sdd.{command}"
    registry["commands"][op]["modes"][mode][field].append(target)
    assert any(f.code == "ROLE501" and f.path == REGISTRY and f"{op}.{mode}" in f.reason
               for f in permissions(registry))


@pytest.mark.parametrize("op, mode", [("sdd.govern", "APPLY"), ("sdd.implement", "CLEANUP_APPLY")])
def test_required_decision_must_survive_in_both_registry_and_schema(registry, op, mode):
    schema = json.loads((ROOT / DECISIONS).read_text(encoding="utf-8"))
    spec = registry["commands"][op]["modes"][mode]
    decision = spec["requires_human_decision"]
    schema["properties"]["decision_kind"]["enum"].remove(decision)
    assert any(f.path == DECISIONS and decision in f.reason for f in check_permissions(registry, schema))
    del spec["requires_human_decision"]
    assert any(f.path == REGISTRY and f"{op}.{mode}" in f.reason and decision in f.reason
               for f in permissions(registry))


def test_an_unbound_ceiling_is_not_authority(registry):
    registry["roles"]["sdd-analyst"]["permission_ceiling"]["writes"].append("product_implementation")
    assert any("sdd-analyst" in f.reason and "product_implementation" in f.reason for f in permissions(registry))


def test_even_consistent_registry_edits_cannot_transfer_the_prototype(registry):
    target = "requirement_contract.prototype"
    registry["roles"]["sdd-analyst"]["permission_ceiling"]["writes"].remove(target)
    for mode in ("CLARIFY", "AUTHOR"):
        registry["commands"]["sdd.specify"]["modes"][mode]["writes"].remove(target)
    registry["roles"]["sdd-implementer"]["permission_ceiling"]["writes"].append(target)
    registry["commands"]["sdd.implement"]["modes"]["EXECUTE"]["writes"].append(target)
    registry["asset_categories"]["requirement_contract"]["artifacts"]["prototype"]["writers"] = ["sdd.implement"]
    registry["field_ownership"]["requirement_contract"]["fields"]["prototype_html"]["write"] = ["sdd.implement"]
    assert any("sdd.implement.EXECUTE" in f.reason and target in f.reason for f in permissions(registry))


@pytest.mark.parametrize("target", [
    "governance.agents_entrypoint", "engine_runtime_state.run_checkpoints", "governance.core_contracts",
])
def test_actor_cannot_claim_the_whole_entrypoint_or_protected_assets(registry, target):
    registry["actors"]["sdd-init"]["writes"] = [target]
    assert any("sdd-init" in f.reason and target in f.reason for f in permissions(registry))


@pytest.mark.parametrize("target", [
    "product_implementation.source_and_config", "delivery_acceptance_records.qa_verification",
])
def test_aliases_cannot_bypass_field_authority(registry, target):
    registry["commands"]["sdd.tasks"]["modes"]["PLAN"]["writes"].append(target)
    registry["roles"]["sdd-planner"]["permission_ceiling"]["writes"].append(target)
    category, artifact = target.split(".")
    registry["asset_categories"][category]["artifacts"][artifact]["writers"].append("sdd.tasks")
    assert any("sdd.tasks.PLAN" in f.reason and target in f.reason for f in permissions(registry))


def test_unknown_approvals_and_missing_mode_permissions_have_local_diagnostics(registry):
    mode = registry["commands"]["sdd.tasks"]["modes"]["PLAN"]
    mode.update(requires_human_decision="NEW_DECISION", reads=None)
    del mode["writes"]
    errors = permissions(registry)
    for key in ("reads", "writes", "requires_human_decision"):
        assert any(f"sdd.tasks.PLAN.{key}" in f.reason for f in errors), errors


def test_uat_cannot_drop_an_execution_exclusion(registry):
    fields = registry["field_ownership"]["requirement_contract"]["fields"]
    fields["uat_execution_fields"]["forbidden_fields"].remove("actual_result")
    assert any("uat_execution_fields" in f.reason and "actual_result" in f.reason for f in check_artifacts(registry))


def test_no_silent_abandonment_of_formal_test_code(registry):
    registry["asset_categories"]["test_assets"]["artifacts"]["formal_tests"]["writers"] = []
    registry["commands"]["sdd.implement"]["modes"]["EXECUTE"]["writes"].remove("test_assets.formal_tests")
    registry["roles"]["sdd-implementer"]["permission_ceiling"]["writes"].remove("test_assets.formal_tests")
    assert any("test_assets.formal_tests" in f.reason for f in check_artifacts(registry))
