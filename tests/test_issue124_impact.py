"""Change-impact evidence against two separately authorized product revisions."""

import hashlib
import json

import pytest

from sdd_workflow.core.install import core_install
from sdd_workflow.workflows.step.validate import _load_contract_check
from tests.governance import ratify
from tests.sdd_workflow.core.test_command_evidence import IMPL, QA, invoke
from tests.workflows._exit_fixtures import stage_deliver_exit, stage_human_decision


@pytest.fixture
def verified(tmp_path):
    core_install(tmp_path, source="test-impact")
    ratify(tmp_path)
    fx = stage_deliver_exit(tmp_path)
    (tmp_path / "case.py").write_text("# product tests")
    cases = [
        {"test_id": tid, "asset_path": "case.py", "inputs": ["src/hanzi_practice/retry.py"],
         "layer": layer, "condition_refs": [ref]}
        for tid, layer, ref in (
            ("visibility", "UNIT", "FR-001"),
            ("recovery", "UNIT", "FR-002"),
            ("render", "DELIVERABLE", "UAT-001/PC1"),
        )
    ]
    (tmp_path / "results.json").write_text(json.dumps({"cases": [
        {"test_id": row["test_id"], "status": "PASSED"} for row in cases
    ]}))
    spec = {
        **{k: fx[k] for k in ("contract_path", "authorization_path", "review_approval_path")},
        "cases": cases, "product_version": "build-17", "entrypoint": "test", "format": "test-json",
        "report_path": "results.json", "environment": {"os": "linux", "deployment_target": "local",
          "data_profile": "fixture", "runtime": "python", "contains_sensitive_data": False},
    }
    invoke(tmp_path, "collect-evidence", spec, IMPL)
    return {**spec, "evidence_records": [IMPL]}


def _revise(root, old, change):
    new_path = old["contract_path"].replace("/v1/", "/v2/")
    (root / new_path).parent.mkdir()
    doc = json.loads((root / old["contract_path"]).read_bytes())
    doc["revision"] = "v2"
    if change == "requirement":
        doc["requirements"][1]["statement"] += " A failed retry MUST retain the selected answers."
    doc["content_digests"] = {}
    for key in ("uat", "prototype"):
        path = doc[key]["path"]
        raw = (root / path).read_bytes()
        dest = path.replace("/v1/", "/v2/")
        if key == "uat":
            uat = json.loads(raw)
            uat["contract_revision"] = "v2"
            if change == "criterion":
                uat["scenarios"][0]["pass_criteria"][0] += " Retry retains the typed answer."
            raw = json.dumps(uat).encode()
        elif change == "locale":
            raw += "<button>重试</button>".encode()
        (root / dest).write_bytes(raw)
        doc[key]["path"] = dest
        doc["content_digests"][dest] = "sha256:" + hashlib.sha256(raw).hexdigest()
    (root / new_path).write_text(json.dumps(doc))
    args = {"object_id": doc["contract_id"], "contract_id": doc["contract_id"], "contract_revision": "v2",
            "version": "v2", "target_files": [new_path, *doc["content_digests"]], "included": ["ALL"],
            "object_kind": "requirement_contract"}
    review = stage_human_decision(root, decision_id="DEC-010", decision_kind="REVIEW_APPROVAL", **args)
    if change == "reduce":
        args.update(included=["FR-001"], excluded=["FR-002"], verdict="PARTIAL_APPROVE")
    auth = stage_human_decision(root, decision_id="DEC-011", decision_kind="DELIVERY_AUTHORIZATION",
                                prerequisites=["DEC-010"], **args)
    return {**old, "contract_path": new_path, "review_approval_path": review, "authorization_path": auth,
            "changed_paths": [new_path, *doc["content_digests"], review, auth]}


@pytest.mark.parametrize(("change", "expected"), [
    ("requirement", ["visibility"]),
    ("criterion", ["visibility", "recovery"]),
    ("locale", ["visibility", "recovery"]),
    ("reduce", ["visibility"]),
    ("unchanged", ["visibility", "recovery", "render"]),
])
def test_authorized_revision_reuses_only_equivalent_conditions(tmp_path, verified, change, expected):
    before = (tmp_path / IMPL).read_bytes()
    spec = _revise(tmp_path, verified, change)
    assessed = invoke(tmp_path, "verify-evidence", spec)
    assert assessed["reusable"] == expected, assessed["details"]
    assert assessed == invoke(tmp_path, "verify-evidence", spec)
    assert assessed == invoke(tmp_path, "impact", spec)
    if change == "reduce":
        assert "OUT_OF_SCOPE" in assessed["details"]["recovery"]["reason"]
    if change == "requirement":
        assert "REVIEW FR-002/UNIT" in assessed["details"]["recovery"]["reason"]
    projected = invoke(tmp_path, "verify-evidence", spec, QA)
    assert projected["test_reports"] == []
    assert (tmp_path / IMPL).read_bytes() == before
    inherited = json.loads((tmp_path / QA).read_bytes())
    assert inherited["version_binding"]["contract_ref"]["revision"] == "v2"
    origin = inherited["verification"]["inherited_from"]
    assert origin["condition_changes"] == assessed["condition_changes"][IMPL]
    origin["condition_changes"].clear()
    assert not _load_contract_check().check_evidence(tmp_path, inherited)["valid"]


def test_review_and_build_remain_independent_reuse_requirements(tmp_path, verified):
    revised = _revise(tmp_path, verified, "unchanged")
    stale = {**revised, "authorization_path": verified["authorization_path"]}
    assert "Renew review" in invoke(tmp_path, "verify-evidence", stale, code=1)["error"]
    changed = invoke(tmp_path, "verify-evidence", {**revised, "product_version": "build-18"})
    assert "RERUN" in changed["details"]["render"]["reason"]
    assert "render" in changed["rerun"]


def test_missing_or_wrong_dependencies_require_revalidation(tmp_path, verified):
    legacy = {k: v for k, v in verified.items() if k not in {"authorization_path", "review_approval_path"}}
    path = "evidence/implement/EVD-003.json"
    invoke(tmp_path, "collect-evidence", legacy, path)
    old = json.loads((tmp_path / path).read_bytes())
    assert "acceptance" not in old["verification"]
    assert _load_contract_check().check_evidence(tmp_path, old)["valid"]
    result = invoke(tmp_path, "verify-evidence", {**verified, "evidence_records": [path]})
    assert not result["reusable"]
    assert "REVALIDATE" in result["details"]["visibility"]["reason"]
    wrong = {**verified, "cases": [{**verified["cases"][0], "layer": "DELIVERABLE"}]}
    assert "FR-001/DELIVERABLE" in invoke(tmp_path, "collect-evidence", wrong, QA, code=1)["error"]

def test_authorization_expansion_keeps_new_checks_open(tmp_path, verified):
    subset = _revise(tmp_path, verified, "reduce")
    subset["cases"] = subset["cases"][:1]
    invoke(tmp_path, "collect-evidence", subset, QA)
    doc = json.loads((tmp_path / subset["contract_path"]).read_bytes())
    authority = stage_human_decision(
        tmp_path, decision_id="DEC-012", decision_kind="DELIVERY_AUTHORIZATION", prerequisites=["DEC-010"],
        object_id=doc["contract_id"], contract_id=doc["contract_id"], contract_revision="v2", version="v2",
        target_files=[subset["contract_path"], *doc["content_digests"]], included=["ALL"],
        object_kind="requirement_contract",
    )
    spec = {**subset, "authorization_path": authority, "evidence_records": [QA], "cases": verified["cases"],
            "changed_paths": [authority]}
    result = invoke(tmp_path, "verify-evidence", spec)
    assert result["reusable"] == ["visibility"]
    assert result["missing"] == ["recovery", "render"]
    assert any(item["condition_id"] == "FR-002/UNIT" and item["action"] == "AUTHORIZE"
               for item in result["condition_changes"][QA])


def test_approved_governance_change_reopens_affected_claim(tmp_path, verified):
    from sdd_workflow.core.data_contracts import record_human_decision, update_artifact
    from sdd_workflow.workflows.step.gate import compute_gate_binding_digest
    from tests.governance import GOV, proposal

    cc = _load_contract_check()
    candidate = proposal(tmp_path)
    candidate["candidate"]["invariants"] = [
        {"id": "INV-001", "statement": "Retry MUST retain the previous score.", "applies_to": ["FR-002"], "verification_layer": "INTEGRATION", "enforced_by": ["retry-test"]}
    ]
    binding = {"proposal": candidate, "governance_fingerprint": cc.check_engineering_governance(tmp_path)["fingerprint"]}
    approval = record_human_decision(
        tmp_path, decision_kind="GOVERNANCE_DECISION", object_kind="governance", object_id="project-governance",
        version="1.1.0", digest_paths=[], included=["ALL"], gate_decision={
            "step_id": "review-feature-governance", "choice": "approve-governance", "gate_id": "updated",
            "binding": binding, "binding_digest": compute_gate_binding_digest(binding),
        },
    )
    result = update_artifact(
        tmp_path, artifact_kind="governance", rel_path=GOV, actor="sdd.govern", role="sdd-architect", mode="APPLY",
        patch=candidate["candidate"], expected_digest=cc.sha256_digest(tmp_path / GOV), authorization_path=approval["path"],
    )
    assert result["valid"], result
    revised = _revise(tmp_path, verified, "unchanged")
    revised["changed_paths"].append(GOV)
    assessed = invoke(tmp_path, "verify-evidence", revised, QA)
    assert "visibility" in assessed["reusable"]
    assert "recovery" in assessed["stale"]
    assert "REVIEW FR-002" in assessed["details"]["recovery"]["reason"]
    assert any(item["condition_id"] == "INV-001/INTEGRATION" and item["action"] == "AUTHORIZE"
               for item in assessed["condition_changes"][IMPL])
