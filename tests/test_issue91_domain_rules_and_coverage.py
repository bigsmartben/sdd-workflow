"""Issue #91 deterministic tests: versioned domain rules catalog, 12-domain matrix,
custom domain fallback, on-demand projection, read-only guards, legacy compatibility,
and independent QA per-dimension coverage verification."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

try:
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover - optional dev dependency outside pyproject extras
    Draft202012Validator = None

REPO_ROOT = Path(__file__).resolve().parents[1]
RULES_VERSION = json.loads((REPO_ROOT / "contracts/domain-rules.json").read_text(encoding="utf-8"))["rules_version"]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "python"
REF_API_HEALTH = (
    REPO_ROOT / "tests" / "fixtures" / "contracts" / "reference_product" / "specs" / "001-api-health" / "v1"
)
REF_WRONG_CHAR = (
    REPO_ROOT / "tests" / "fixtures" / "contracts" / "reference_product" / "specs" / "001-wrong-char-retry" / "v1"
)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import contract_check as cc  # noqa: E402
import data_contracts as dc  # noqa: E402
from sdd_workflow.core.data_contracts import read_artifact, update_artifact  # noqa: E402
from sdd_workflow.core.install import core_install  # noqa: E402

ALL_12_DOMAINS = [
    "DOM-WEB-UI",
    "DOM-BACKEND-API",
    "DOM-DATA-STORAGE",
    "DOM-WORKFLOW-STATE",
    "DOM-AUTH-PRIVACY",
    "DOM-PERF-CAPACITY",
    "DOM-EXTERNAL-INT",
    "DOM-CLI-SDK",
    "DOM-AI-ALGO",
    "DOM-MOBILE-OFFLINE",
    "DOM-INFRA-OPS",
    "DOM-PAYMENT",
]

ALL_7_REQUIREMENT_TYPES = {
    "FEATURE",
    "PROTOTYPE",
    "ARCHITECTURE/GOVERNANCE",
    "BUGFIX",
    "REFACTOR",
    "RESEARCH",
    "DEMO",
}


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _install_api_health(project: Path) -> tuple[str, str]:
    dst = project / "specs" / "001-api-health" / "v1"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REF_API_HEALTH, dst)
    return "specs/001-api-health/v1/contract.json", "specs/001-api-health/v1/uat.json"


def _install_wrong_char(project: Path) -> tuple[str, str]:
    dst = project / "specs" / "001-wrong-char-retry" / "v1"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REF_WRONG_CHAR, dst)
    return "specs/001-wrong-char-retry/v1/contract.json", "specs/001-wrong-char-retry/v1/uat.json"


def _write_non_empty_evidence(project: Path, rel: str = "evidence/qa/spec-review.md") -> str:
    p = project / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("# QA Review Evidence\nVerified all required rules.\n", encoding="utf-8")
    return rel


def _catalog() -> dict:
    return json.loads((REPO_ROOT / "contracts" / "domain-rules.json").read_text(encoding="utf-8"))


def _make_domain_coverage_items(
    domain_ids: list[str],
    *,
    omit_rule: str | None = None,
    scope_ids: list[str] | None = None,
    obligation_ids: list[str] | None = None,
    uat_ids: list[str] | None = None,
) -> list[dict]:
    cat = _catalog()
    dom_map = {d["domain_id"]: d for d in cat["domains"]}
    items: list[dict] = []
    for i, sid in enumerate(scope_ids or ["SCOPE-001"], start=1):
        items.append(
            {
                "item_id": f"CHK-SCOPE-{i:03d}",
                "dimension": "confirmed_scope",
                "severity": "REQUIRED",
                "applicability": "APPLICABLE",
                "scope_ref": sid,
                "target_refs": ["FR-001", "OBL-001"],
                "basis": f"Confirmed scope {sid} maps directly to contract deliverables.",
                "conclusion": "PASS",
            }
        )
    for i, oid in enumerate(obligation_ids or ["OBL-001"], start=1):
        items.append(
            {
                "item_id": f"CHK-OBL-{i:03d}",
                "dimension": "delivery_obligations",
                "severity": "REQUIRED",
                "applicability": "APPLICABLE",
                "scope_ref": oid,
                "target_refs": [oid, "FR-001", "SC-001", "UAT-001"],
                "basis": f"Delivery obligation {oid} binds contract deliverables and acceptance criteria.",
                "conclusion": "PASS",
            }
        )
    for i, uid in enumerate(uat_ids or ["UAT-001"], start=1):
        items.append(
            {
                "item_id": f"CHK-UAT-{i:03d}",
                "dimension": "acceptance_mapping",
                "severity": "REQUIRED",
                "applicability": "APPLICABLE",
                "scope_ref": uid,
                "target_refs": ["FR-001", uid],
                "basis": f"Expectation-only {uid} covers FR-001 with verifiable pass criteria.",
                "conclusion": "PASS",
            }
        )
    for did in domain_ids:
        dom = dom_map.get(did)
        if not dom:
            items.append(
                {
                    "item_id": f"CHK-{did}-001",
                    "dimension": "domain",
                    "domain_ids": [did],
                    "rule_id": f"{did}-R1",
                    "severity": "REQUIRED",
                    "applicability": "APPLICABLE",
                    "target_refs": ["FR-001", "UAT-001"],
                    "basis": f"Custom domain {did} generic + supplemental check verified.",
                    "conclusion": "PASS",
                }
            )
            continue
        for rule in dom["rules"]:
            if rule["rule_id"] == omit_rule:
                continue
            items.append(
                {
                    "item_id": f"CHK-{rule['rule_id']}",
                    "dimension": "domain",
                    "domain_ids": [did],
                    "rule_id": rule["rule_id"],
                    "severity": rule["severity"],
                    "applicability": "APPLICABLE",
                    "target_refs": ["FR-001", "UAT-001"],
                    "basis": f"Verified {rule['title']} against FR-001 and UAT-001.",
                    "conclusion": "PASS",
                }
            )
    dset = set(domain_ids)
    for xr in cat["cross_domain_rules"]:
        if set(xr["domain_ids"]).issubset(dset):
            if xr["rule_id"] == omit_rule:
                continue
            items.append(
                {
                    "item_id": f"CHK-{xr['rule_id']}",
                    "dimension": "cross_domain",
                    "domain_ids": list(xr["domain_ids"]),
                    "rule_id": xr["rule_id"],
                    "severity": xr["severity"],
                    "applicability": "APPLICABLE",
                    "target_refs": ["FR-001", "UAT-001"],
                    "basis": f"Verified cross-domain rule {xr['title']}.",
                    "conclusion": "PASS",
                }
            )
    return items


# ---------------------------------------------------------------------------
# 1. Domain rules catalog schema, data-only guard, install & on-demand projection
# ---------------------------------------------------------------------------


def test_domain_rules_catalog_schema_data_only_and_on_demand_projection(tmp_path: Path) -> None:
    """Catalog matches strict Draft 2020-12 schema, rejects executable keys, installs via
    core_install, rejects writes, and supports on-demand ID/type projection."""
    core_install(tmp_path, source="issue91-pin")
    installed_catalog = tmp_path / ".sdd" / "contracts" / "domain-rules.json"
    installed_schema = tmp_path / ".sdd" / "contracts" / "domain-rules.schema.json"
    assert installed_catalog.is_file()
    assert installed_schema.is_file()

    schema = json.loads(installed_schema.read_text(encoding="utf-8"))
    catalog = json.loads(installed_catalog.read_text(encoding="utf-8"))
    assert dc.validate_schema(catalog, schema) == []
    assert dc.load_domain_rules_catalog(tmp_path)["rules_version"] == catalog["rules_version"]
    assert schema["$schema"].endswith("2020-12/schema")
    assert schema["additionalProperties"] is False
    if Draft202012Validator is not None:
        validator = Draft202012Validator(schema)
        assert list(validator.iter_errors(catalog)) == []

    assert set(catalog["requirement_types"].keys()) == ALL_7_REQUIREMENT_TYPES
    assert [d["domain_id"] for d in catalog["domains"]] == ALL_12_DOMAINS
    assert catalog["clarification_budget"]["forbid_default_pass_on_exhaustion"] is True
    assert catalog["custom_domain_policy"]["forbid_silent_drop"] is True

    # Data-only guard: executable keys MUST be rejected by schema validator
    for forbidden_key in ("run", "command", "script", "shell", "exec", "eval"):
        bad = deepcopy(catalog)
        bad["domains"][0][forbidden_key] = "rm -rf /"
        assert dc.validate_schema(bad, schema), f"Expected schema validator to reject {forbidden_key!r}"
        if Draft202012Validator is not None:
            assert list(Draft202012Validator(schema).iter_errors(bad)), f"Expected schema to reject {forbidden_key!r}"

    # Read-only write protection (Core + Standalone + Ownership check)
    for fn in (update_artifact, dc.standalone_update_artifact):
        wres = fn(
            tmp_path,
            artifact_kind="domain-rules",
            rel_path=".sdd/contracts/domain-rules.json",
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"rules_version": "9.9.9"},
            expected_digest=_sha256_file(installed_catalog),
        )
        assert wres["valid"] is False
        assert "OWNERSHIP_VIOLATION" in {v["code"] for v in wres["violations"]}

    matrix = json.loads((tmp_path / ".sdd" / "contracts" / "roles.json").read_text(encoding="utf-8"))
    own_res = cc.check_ownership(
        matrix, actor="sdd.specify", path=".sdd/contracts/domain-rules.json", operation="write"
    )
    assert own_res["valid"] is False
    assert "OWNERSHIP_VIOLATION" in {v["code"] for v in own_res["violations"]}

    # On-demand projection via Core API and standalone CLI
    proj_cli = read_artifact(
        tmp_path,
        artifact_kind="domain-rules",
        rel_path=".sdd/contracts/domain-rules.json",
        domain_ids=("DOM-CLI-SDK",),
        requirement_types=("FEATURE",),
    )
    assert proj_cli["valid"] is True
    assert [d["domain_id"] for d in proj_cli["domains"]] == ["DOM-CLI-SDK"]
    assert list(proj_cli["requirement_types"].keys()) == ["FEATURE"]

    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "contract_check.py"),
            "read-artifact",
            "--project-root",
            str(tmp_path),
            "--kind",
            "domain-rules",
            "--domain-id",
            "DOM-PAYMENT",
            "--domain-id",
            "DOM-EXTERNAL-INT",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    cli_data = json.loads(proc.stdout)
    assert {d["domain_id"] for d in cli_data["domains"]} == {"DOM-PAYMENT", "DOM-EXTERNAL-INT"}
    assert any(r["rule_id"] == "XDOM-001" for r in cli_data["cross_domain_rules"])


def test_align_domain_corpus_never_read_by_regular_domain_flows(tmp_path: Path) -> None:
    """Ordinary domain rules, contract validation, and QA coverage MUST NOT read .sdd/memory/domain.md."""
    core_install(tmp_path, source="issue91-pin")
    contract_rel, _ = _install_api_health(tmp_path)
    align_file = tmp_path / ".sdd" / "memory" / "domain.md"
    align_file.parent.mkdir(parents=True, exist_ok=True)
    sentinel_bytes = b"\x00INVALID-UTF8-SENTINEL-ALIGN-ONLY\xff\xfe"
    align_file.write_bytes(sentinel_bytes)

    # Regular domain loading & validation work even when domain.md has unreadable/sentinel bytes
    cat = dc.load_domain_rules_catalog(tmp_path)
    assert cat["rules_version"] == RULES_VERSION
    res = cc.validate_contract_check(tmp_path, inputs={"contract_path": contract_rel, "strict": False})
    assert res["outcome"] == "VALID"
    assert align_file.read_bytes() == sentinel_bytes

    # Ownership check rejects retired sdd.align actor deterministically
    matrix = json.loads((tmp_path / ".sdd" / "contracts" / "roles.json").read_text(encoding="utf-8"))
    chk = cc.check_ownership(matrix, actor="sdd.align", path=".sdd/memory/domain.md", operation="read")
    assert chk["valid"] is False
    assert "UNKNOWN_ACTOR" in {v["code"] for v in chk["violations"]}


# ---------------------------------------------------------------------------
# 2. All 12 vertical domains: positive hit, exclusion, and missing-rule negative
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("domain_id", ALL_12_DOMAINS)
def test_each_of_12_vertical_domains_positive_exclusion_and_missing_rule(
    tmp_path: Path, domain_id: str
) -> None:
    """Every built-in vertical domain must have positive match validation, negative-signal
    exclusion validation (and placeholder rejection), and missing-rule gap rejection."""
    core_install(tmp_path, source="issue91-pin")
    contract_rel, uat_rel = _install_api_health(tmp_path)
    cpath = tmp_path / contract_rel
    base_doc = json.loads(cpath.read_text(encoding="utf-8"))
    cat = _catalog()
    dom = next(d for d in cat["domains"] if d["domain_id"] == domain_id)
    req_rules = [r for r in dom["rules"] if r["severity"] == "REQUIRED"]
    assert dom["applicability_signals"] and dom["exclusion_rules"] and dom["clarification_triggers"] and req_rules

    ev_rel = _write_non_empty_evidence(tmp_path)

    # A. Positive hit: contract binds every REQUIRED rule + QA evaluates every rule -> 100% PASS
    pos_doc = deepcopy(base_doc)
    pos_doc["domain_rules_version"] = cat["rules_version"]
    pos_doc["scope_items"] = [
        {"scope_id": "SCOPE-001", "summary": "JSON health CLI output", "source": "user_goal", "status": "INCLUDED"}
    ]
    pos_doc["delivery_obligations"][0]["scope_refs"] = ["SCOPE-001"]
    pos_doc["delivery_obligations"][0]["domain_ids"] = [domain_id]
    pos_doc["domain_assessments"] = [
        {
            "domain_id": domain_id,
            "rules_version": cat["rules_version"],
            "applicability": "APPLICABLE",
            "rationale": f"User goal explicitly exercises {dom['name']} signals.",
            "scope_refs": ["SCOPE-001"],
            "rule_bindings": [
                {
                    "rule_id": r["rule_id"],
                    "severity": r["severity"],
                    "applicability": "APPLICABLE",
                    "basis": f"Satisfied via FR-001 and UAT-001 for {r['title']}.",
                    "target_refs": ["FR-001", "UAT-001"],
                }
                for r in req_rules
            ],
        }
    ]
    cpath.write_bytes(dc.canonical_json_bytes(pos_doc))
    digest = _sha256_file(cpath)

    val_ok = cc.validate_contract(tmp_path, pos_doc, contract_path=contract_rel)
    assert val_ok["valid"] is True, val_ok

    qa_ok = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": cat["rules_version"],
                    "target_digest": digest,
                    "target_revision": "v1",
                    "independent_domains": [domain_id],
                    "coverage_items": _make_domain_coverage_items([domain_id]),
                    "critical_open_count": 0,
                    "unresolved_conflicts": [],
                },
            },
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED", "review_outcome": "PASS"},
            "qa_checklist_record_evidence": [ev_rel],
            "require_checklist": True,
            "strict": False,
        },
    )
    assert qa_ok["outcome"] == "VALID", qa_ok
    assert qa_ok["domain_coverage_status"] == "VERIFIED"
    assert qa_ok["coverage_summary"]["domains"][domain_id]["status"] == "PASS"

    # B. Exclusion / negative signal: concrete exclusion passes without activating rules; placeholder fails
    excl_doc = deepcopy(pos_doc)
    excl_doc["delivery_obligations"][0]["domain_ids"] = []
    excl_doc["domain_assessments"] = [
        {
            "domain_id": domain_id,
            "rules_version": cat["rules_version"],
            "applicability": "NOT_APPLICABLE",
            "rationale": f"User explicitly excluded {dom['name']} changes despite existing repo modules.",
            "scope_refs": ["SCOPE-001"],
        }
    ]
    assert cc.validate_contract(tmp_path, excl_doc, contract_path=contract_rel)["valid"] is True

    bad_excl = deepcopy(excl_doc)
    bad_excl["domain_assessments"][0]["rationale"] = "N/A"
    res_bad_excl = cc.validate_contract(tmp_path, bad_excl, contract_path=contract_rel)
    assert res_bad_excl["valid"] is False
    assert "INVALID_DOMAIN_EXEMPTION" in {v["code"] for v in res_bad_excl["violations"]}

    # C. Missing-rule gap: omitting target_refs in contract AND omitting rule in QA both fail!
    gap_doc = deepcopy(pos_doc)
    gap_doc["domain_assessments"][0]["rule_bindings"][0]["target_refs"] = []
    res_gap_contract = cc.validate_contract(tmp_path, gap_doc, contract_path=contract_rel)
    assert res_gap_contract["valid"] is False
    assert "UNCOVERED_DOMAIN_RULE" in {v["code"] for v in res_gap_contract["violations"]}

    # Restore valid contract on disk and test QA omitting first required rule
    cpath.write_bytes(dc.canonical_json_bytes(pos_doc))
    missing_rid = req_rules[0]["rule_id"]
    qa_gap = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": cat["rules_version"],
                    "target_digest": digest,
                    "target_revision": "v1",
                    "independent_domains": [domain_id],
                    "coverage_items": _make_domain_coverage_items([domain_id], omit_rule=missing_rid),
                    "critical_open_count": 0,
                    "unresolved_conflicts": [],
                },
            },
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED", "review_outcome": "PASS"},
            "qa_checklist_record_evidence": [ev_rel],
            "require_checklist": True,
            "strict": False,
        },
    )
    assert qa_gap["outcome"] == "GAPS_FOUND"
    assert "MISSING_DOMAIN_RULE_CHECK" in {d["code"] for d in qa_gap["details"]}
    assert qa_gap["coverage_summary"]["domains"][domain_id]["status"] == "FAIL"


# ---------------------------------------------------------------------------
# 3. Custom domain fallback, multi-deliverable/multi-domain, QA catch & anti-masking
# ---------------------------------------------------------------------------


def test_custom_domain_fallback_preserved_and_checked(tmp_path: Path) -> None:
    """Uncataloged domains must use DOM-CUSTOM-* fallback instead of being silently dropped."""
    core_install(tmp_path, source="issue91-pin")
    contract_rel, uat_rel = _install_api_health(tmp_path)
    cpath = tmp_path / contract_rel
    doc = json.loads(cpath.read_text(encoding="utf-8"))
    doc["domain_rules_version"] = RULES_VERSION
    doc["scope_items"] = [
        {"scope_id": "SCOPE-001", "summary": "JSON health CLI output", "source": "user_goal", "status": "INCLUDED"}
    ]
    doc["delivery_obligations"][0]["scope_refs"] = ["SCOPE-001"]
    doc["domain_assessments"] = [
        {
            "domain_id": "DOM-CUSTOM-HARDWARE-BLE",
            "rules_version": RULES_VERSION,
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": "Device communicates with custom BLE sensor outside the 12 built-in domains.",
            "rule_bindings": [
                {
                    "rule_id": "DOM-CUSTOM-HARDWARE-BLE-R1",
                    "severity": "REQUIRED",
                    "applicability": "APPLICABLE",
                    "basis": "Generic and supplemental BLE hardware handshake checks bound to FR-001/UAT-001.",
                    "target_refs": ["FR-001", "UAT-001"],
                }
            ],
        }
    ]
    cpath.write_bytes(dc.canonical_json_bytes(doc))
    ev_rel = _write_non_empty_evidence(tmp_path)

    assert cc.validate_contract(tmp_path, doc, contract_path=contract_rel)["valid"] is True
    qa = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": RULES_VERSION,
                    "target_digest": _sha256_file(cpath),
                    "target_revision": "v1",
                    "independent_domains": ["DOM-CUSTOM-HARDWARE-BLE"],
                    "coverage_items": _make_domain_coverage_items(["DOM-CUSTOM-HARDWARE-BLE"]),
                },
            },
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED", "review_outcome": "PASS"},
            "qa_checklist_record_evidence": [ev_rel],
        },
    )
    assert qa["outcome"] == "VALID", qa
    assert qa["coverage_summary"]["domains"]["DOM-CUSTOM-HARDWARE-BLE"]["status"] == "PASS"

    # NEEDS_CLARIFICATION domain assessment must fail validation
    pending_doc = deepcopy(doc)
    pending_doc["domain_assessments"][0]["applicability"] = "NEEDS_CLARIFICATION"
    bad = cc.validate_contract(tmp_path, pending_doc, contract_path=contract_rel)
    assert bad["valid"] is False
    assert "UNRESOLVED_DOMAIN_ASSESSMENT" in {v["code"] for v in bad["violations"]}


def test_independent_qa_catches_omitted_domain_and_cross_domain_masking_and_dedup(
    tmp_path: Path,
) -> None:
    """Verifies Issue #91 §4 core invariants:
    - Analyst omitting an entire domain is caught (OMITTED_DOMAIN_DETECTED).
    - Payment 5/5 + Callback 3/3 + cross-domain 'no duplicate refund' 0/1 -> BLOCKED (zero average masking).
    - Shared check IDs deduplicate cleanly across domains.
    - Unverified exemption, disputed item, empty evidence, fake PASS, stale digest/rules/gate all fail.
    """
    core_install(tmp_path, source="issue91-pin")
    contract_rel, uat_rel = _install_api_health(tmp_path)
    cpath = tmp_path / contract_rel
    doc = json.loads(cpath.read_text(encoding="utf-8"))
    cat = _catalog()
    pay_rules = next(d for d in cat["domains"] if d["domain_id"] == "DOM-PAYMENT")["rules"]
    ext_rules = next(d for d in cat["domains"] if d["domain_id"] == "DOM-EXTERNAL-INT")["rules"]

    # 1. Analyst omits DOM-AUTH-PRIVACY entirely while declaring only DOM-PAYMENT
    doc["domain_rules_version"] = cat["rules_version"]
    doc["scope_items"] = [
        {"scope_id": "SCOPE-001", "summary": "JSON health CLI output", "source": "user_goal", "status": "INCLUDED"}
    ]
    doc["domain_assessments"] = [
        {
            "domain_id": "DOM-PAYMENT",
            "rules_version": cat["rules_version"],
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": "Processes refund payouts.",
            "rule_bindings": [
                {"rule_id": r["rule_id"], "severity": r["severity"], "applicability": "APPLICABLE", "basis": "Bound to FR-001", "target_refs": ["FR-001"]}
                for r in pay_rules
                if r["severity"] == "REQUIRED"
            ],
        }
    ]
    cpath.write_bytes(dc.canonical_json_bytes(doc))
    digest = _sha256_file(cpath)
    ev_rel = _write_non_empty_evidence(tmp_path)

    omitted_res = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": cat["rules_version"],
                    "target_digest": digest,
                    "target_revision": "v1",
                    "independent_domains": ["DOM-PAYMENT", "DOM-AUTH-PRIVACY"],
                    "coverage_items": _make_domain_coverage_items(["DOM-PAYMENT", "DOM-AUTH-PRIVACY"]),
                },
            },
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED", "review_outcome": "PASS"},
            "qa_checklist_record_evidence": [ev_rel],
        },
    )
    assert omitted_res["outcome"] == "GAPS_FOUND"
    assert "DOM-AUTH-PRIVACY" in omitted_res["omitted_domains"]
    assert "OMITTED_DOMAIN_DETECTED" in {d["code"] for d in omitted_res["details"]}

    # 2. Issue #91 §4 exact example: Payment 100%, External Integration 100%, Cross-domain XDOM-001 0/1 -> BLOCKED!
    doc["domain_assessments"].append(
        {
            "domain_id": "DOM-EXTERNAL-INT",
            "rules_version": cat["rules_version"],
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": "Receives payment gateway callbacks.",
            "rule_bindings": [
                {"rule_id": r["rule_id"], "severity": r["severity"], "applicability": "APPLICABLE", "basis": "Bound to FR-001", "target_refs": ["FR-001"]}
                for r in ext_rules
                if r["severity"] == "REQUIRED"
            ],
        }
    )
    cpath.write_bytes(dc.canonical_json_bytes(doc))
    digest = _sha256_file(cpath)
    items_xdom_fail = _make_domain_coverage_items(["DOM-PAYMENT", "DOM-EXTERNAL-INT"])
    for it in items_xdom_fail:
        if it.get("rule_id") == "XDOM-001":
            it["conclusion"] = "FAIL"
            it["basis"] = "Missing duplicate callback idempotent refund guard."
    xdom_res = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": cat["rules_version"],
                    "target_digest": digest,
                    "target_revision": "v1",
                    "independent_domains": ["DOM-PAYMENT", "DOM-EXTERNAL-INT"],
                    "coverage_items": items_xdom_fail,
                },
            },
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED", "review_outcome": "PASS"},
            "qa_checklist_record_evidence": [ev_rel],
        },
    )
    assert xdom_res["outcome"] == "GAPS_FOUND"
    assert xdom_res["coverage_summary"]["cross_domain"]["status"] == "FAIL"
    assert xdom_res["coverage_summary"]["cross_domain"]["passed"] == 0
    assert xdom_res["coverage_summary"]["cross_domain"]["total"] == 1

    # 3. Shared check ID deduplication + optional/deferred/unauthorized/conditional separation
    shared_items = _make_domain_coverage_items(["DOM-PAYMENT", "DOM-EXTERNAL-INT"])
    shared_check = {
        "item_id": "CHK-SHARED-DEDUP",
        "dimension": "domain",
        "domain_ids": ["DOM-PAYMENT", "DOM-EXTERNAL-INT"],
        "severity": "REQUIRED",
        "applicability": "APPLICABLE",
        "target_refs": ["FR-001"],
        "basis": "Shared idempotency key check across payment and external callback.",
        "conclusion": "PASS",
    }
    shared_items.extend([
        shared_check,
        deepcopy(shared_check),  # duplicate ID must deduplicate!
        {
            "item_id": "CHK-OPT-1",
            "dimension": "domain",
            "domain_ids": ["DOM-PAYMENT"],
            "severity": "OPTIONAL",
            "applicability": "APPLICABLE",
            "conclusion": "FAIL",
            "basis": "Nice-to-have telemetry suggestion.",
        },
        {
            "item_id": "CHK-DEF-1",
            "dimension": "confirmed_scope",
            "severity": "REQUIRED",
            "applicability": "APPLICABLE",
            "conclusion": "DEFERRED",
            "basis": "Deferred with explicit revisit condition.",
        },
        {
            "item_id": "CHK-UNAUTH-1",
            "dimension": "delivery_obligations",
            "severity": "REQUIRED",
            "applicability": "APPLICABLE",
            "conclusion": "UNAUTHORIZED",
            "basis": "Awaiting separate authorization.",
        },
        {
            "item_id": "CHK-COND-1",
            "dimension": "delivery_obligations",
            "severity": "REQUIRED",
            "applicability": "APPLICABLE",
            "conclusion": "CONDITIONAL_PENDING",
            "basis": "Depends on research feasibility conclusion.",
        },
        {
            "item_id": "CHK-VERIFIED-EX",
            "dimension": "domain",
            "domain_ids": ["DOM-PAYMENT"],
            "severity": "REQUIRED",
            "applicability": "NOT_APPLICABLE",
            "not_applicable_reason": "Single currency USD only; FX conversion explicitly out of scope.",
            "qa_approved_exemption": True,
            "conclusion": "PASS",
        },
    ])
    dedup_res = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": cat["rules_version"],
                    "target_digest": digest,
                    "target_revision": "v1",
                    "independent_domains": ["DOM-PAYMENT", "DOM-EXTERNAL-INT"],
                    "coverage_items": shared_items,
                },
            },
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED", "review_outcome": "PASS"},
            "qa_checklist_record_evidence": [ev_rel],
        },
    )
    assert dedup_res["outcome"] == "VALID", dedup_res
    assert len(dedup_res["optional_gaps"]) == 1
    assert len(dedup_res["deferred_items"]) == 1
    assert len(dedup_res["unauthorized_obligations"]) == 1
    assert len(dedup_res["conditional_obligations"]) == 1
    # Verify CHK-SHARED-DEDUP was only counted once per domain (not twice)
    pay_req_count = sum(1 for r in pay_rules if r["severity"] == "REQUIRED")
    # payment required rules + XDOM-001 (which has domain_ids=[DOM-PAYMENT, DOM-EXTERNAL-INT]) + CHK-SHARED-DEDUP
    assert dedup_res["coverage_summary"]["domains"]["DOM-PAYMENT"]["total"] == pay_req_count + 2

    # 4. Anti-forgery & freshness negatives: empty evidence, unverified exemption, disputed, fake PASS, stale digest/rules/gate
    empty_ev = tmp_path / "evidence" / "qa" / "empty.md"
    empty_ev.parent.mkdir(parents=True, exist_ok=True)
    empty_ev.write_text("   \n", encoding="utf-8")

    bad_items = _make_domain_coverage_items(["DOM-PAYMENT", "DOM-EXTERNAL-INT"])
    bad_items.append(
        {
            "item_id": "CHK-UNVERIFIED-EX",
            "dimension": "domain",
            "domain_ids": ["DOM-PAYMENT"],
            "severity": "REQUIRED",
            "applicability": "NOT_APPLICABLE",
            "not_applicable_reason": "Skipped for time",
            "qa_approved_exemption": False,
        }
    )
    bad_items.append(
        {
            "item_id": "CHK-DISPUTED",
            "dimension": "domain",
            "domain_ids": ["DOM-PAYMENT"],
            "severity": "REQUIRED",
            "applicability": "APPLICABLE",
            "conclusion": "DISPUTED",
            "basis": "Author and QA disagree on rounding mode.",
        }
    )
    bad_items[0]["target_refs"] = []  # fake PASS without target_refs

    neg_res = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "confirmed_requirements_gate": {"gate_id": "gate-current-2"},
            "validate_contract_data": {"outcome": "GAPS_FOUND", "details": [{"code": "STRUCTURAL_TEST", "path": "x", "message": "layer1"}]},
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": "0.9.0",
                    "target_digest": "sha256:" + "0" * 64,
                    "target_revision": "v9",
                    "confirmed_gate_id": "gate-stale-1",
                    "independent_domains": ["DOM-PAYMENT", "DOM-EXTERNAL-INT"],
                    "coverage_items": bad_items,
                    "critical_open_count": 1,
                    "unresolved_conflicts": ["DOM-PAYMENT vs DOM-MOBILE-OFFLINE rounding"],
                },
            },
            "qa_review_evidence": ["evidence/qa/empty.md"],
        },
    )
    assert neg_res["outcome"] == "GAPS_FOUND"
    codes = {d["code"] for d in neg_res["details"]}
    for expected_code in (
        "STRUCTURAL_TEST",
        "EMPTY_QA_EVIDENCE",
        "STALE_QA_REVIEW",
        "STALE_DOMAIN_RULES_VERSION",
        "UNVERIFIED_EXEMPTION",
        "DISPUTED_COVERAGE_ITEM",
        "EMPTY_COVERAGE_EVIDENCE",
        "UNRESOLVED_CRITICAL_DECISION",
        "UNRESOLVED_DOMAIN_CONFLICT",
    ):
        assert expected_code in codes, f"Missing expected code {expected_code!r} in {codes}"


# ---------------------------------------------------------------------------
# 4. Conflicts, deferrables, obligation cycles, specialist packages, legacy compat
# ---------------------------------------------------------------------------


def test_contract_open_decisions_conflicts_deferrables_and_obligation_cycles(tmp_path: Path) -> None:
    """Critical decisions, cross-domain conflicts, incomplete deferrals, and cyclic
    obligation dependencies must each fail deterministically."""
    core_install(tmp_path, source="issue91-pin")
    contract_rel, _ = _install_api_health(tmp_path)
    base_doc = json.loads((tmp_path / contract_rel).read_text(encoding="utf-8"))

    # Critical conflict
    doc_conflict = deepcopy(base_doc)
    doc_conflict["open_decisions"] = [
        {
            "decision_id": "OPEN-001",
            "question": "How should offline retry reconcile with strict permission expiry?",
            "impact": "Determines whether queued refunds fail closed on revoked permission.",
            "affected_scope_refs": ["OBL-001"],
            "kind": "CONFLICT",
            "severity": "CRITICAL",
            "status": "OPEN",
            "domain_ids": ["DOM-MOBILE-OFFLINE", "DOM-AUTH-PRIVACY"],
        }
    ]
    r1 = cc.validate_contract(tmp_path, doc_conflict, contract_path=contract_rel)
    assert r1["valid"] is False
    assert "UNRESOLVED_DOMAIN_CONFLICT" in {v["code"] for v in r1["violations"]}

    # Incomplete deferred non-critical decision (missing revisit_condition)
    doc_bad_defer = deepcopy(base_doc)
    doc_bad_defer["open_decisions"] = [
        {
            "decision_id": "OPEN-002",
            "question": "Should CSV columns allow custom ordering?",
            "impact": "Column display order only",
            "affected_scope_refs": ["OBL-001"],
            "kind": "AMBIGUITY",
            "severity": "LOW",
            "status": "DEFERRED",
            "defer_reason": "Low impact on v1",
        }
    ]
    r2 = cc.validate_contract(tmp_path, doc_bad_defer, contract_path=contract_rel)
    assert r2["valid"] is False
    assert "INCOMPLETE_DEFERRED_ITEM" in {v["code"] for v in r2["violations"]}

    # Complete deferred non-critical decision passes!
    doc_ok_defer = deepcopy(doc_bad_defer)
    doc_ok_defer["open_decisions"][0]["revisit_condition"] = "Revisit if export UI adds column customization."
    assert cc.validate_contract(tmp_path, doc_ok_defer, contract_path=contract_rel)["valid"] is True

    # Obligation dependency cycle & dangling dependency
    doc_cycle = deepcopy(base_doc)
    doc_cycle["delivery_obligations"].append(
        {
            "obligation_id": "OBL-002",
            "kind": "RESEARCH",
            "summary": "Evaluate format",
            "preconditions": [],
            "acceptance_criteria": ["Document findings"],
            "verification_layers": ["UNIT"],
            "target_refs": ["FR-001"],
            "status": "UNCONDITIONAL",
            "depends_on": ["OBL-001"],
        }
    )
    doc_cycle["delivery_obligations"][0]["depends_on"] = ["OBL-002"]
    r3 = cc.validate_contract(tmp_path, doc_cycle, contract_path=contract_rel)
    assert r3["valid"] is False
    assert "OBLIGATION_DEPENDENCY_CYCLE" in {v["code"] for v in r3["violations"]}

    doc_dangling = deepcopy(base_doc)
    doc_dangling["delivery_obligations"][0]["depends_on"] = ["OBL-999"]
    r4 = cc.validate_contract(tmp_path, doc_dangling, contract_path=contract_rel)
    assert r4["valid"] is False
    assert "DANGLING_OBLIGATION_DEPENDENCY" in {v["code"] for v in r4["violations"]}


def test_specialist_packages_validation_and_legacy_contract_compatibility(tmp_path: Path) -> None:
    """Specialist packages enforce type-specific essentials, and legacy frozen contracts
    remain readable/valid under original rules without ever being marked passed on new coverage."""
    core_install(tmp_path, source="issue91-pin")
    ev_rel = _write_non_empty_evidence(tmp_path)

    # 1. Legacy frozen contract (001-wrong-char-retry/v1) reads & validates under original schema
    legacy_contract, _ = _install_wrong_char(tmp_path)
    legacy_bytes_before = (tmp_path / legacy_contract).read_bytes()
    legacy_doc = json.loads(legacy_bytes_before.decode("utf-8"))
    assert "domain_rules_version" not in legacy_doc
    assert cc.validate_contract(tmp_path, legacy_doc, contract_path=legacy_contract)["valid"] is True

    # Checking legacy contract under strict check-qa-coverage MUST NOT mark it VERIFIED!
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "contract_check.py"),
            "check-qa-coverage",
            "--project-root",
            str(tmp_path),
            "--contract",
            legacy_contract,
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    legacy_cov = json.loads(proc.stdout)
    assert legacy_cov["domain_coverage_status"] == "UNVERIFIED_LEGACY"
    assert legacy_cov["legacy_unverified"] is True
    assert "MISSING_DOMAIN_COVERAGE_EVIDENCE" in {d["code"] for d in legacy_cov["details"]}
    assert (tmp_path / legacy_contract).read_bytes() == legacy_bytes_before

    # 2. Specialist Research/Demo package missing required criteria
    res_pkg = tmp_path / "tests" / "explore" / "EXP-001-search" / "package.json"
    res_pkg.parent.mkdir(parents=True, exist_ok=True)
    res_pkg.write_text(json.dumps({"requirement_types": ["RESEARCH", "DEMO"]}), encoding="utf-8")
    r_res = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "research",
            "package_path": "tests/explore/EXP-001-search/package.json",
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED"},
            "qa_checklist_record_evidence": [ev_rel],
            "require_checklist": True,
        },
    )
    assert r_res["outcome"] == "GAPS_FOUND"
    assert {"INCOMPLETE_RESEARCH_SPEC", "INCOMPLETE_DEMO_SPEC"} <= {d["code"] for d in r_res["details"]}

    # 3. Specialist Refactor COMPOSITE package missing component_types & dual baselines
    ref_pkg = tmp_path / "refactors" / "REF-001" / "v1" / "work-package.json"
    ref_pkg.parent.mkdir(parents=True, exist_ok=True)
    ref_pkg.write_text(json.dumps({"refactor_type": "COMPOSITE", "included": [], "targets": []}), encoding="utf-8")
    r_ref = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "refactor",
            "package_path": "refactors/REF-001/v1/work-package.json",
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED"},
            "qa_checklist_record_evidence": [ev_rel],
            "require_checklist": True,
        },
    )
    assert r_ref["outcome"] == "GAPS_FOUND"
    assert {"MISSING_DUAL_BASELINES", "MISSING_REFACTOR_TARGETS", "INCOMPLETE_COMPOSITE_REFACTOR"} <= {
        d["code"] for d in r_ref["details"]
    }

    # 4. Specialist Bug package mixing SPEC_CONFORMING into FIX scope
    bug_pkg = tmp_path / "bugs" / "BUG-001" / "bug-package.json"
    bug_pkg.parent.mkdir(parents=True, exist_ok=True)
    bug_pkg.write_text(
        json.dumps(
            {
                "bug_id": "BUG-001",
                "product_version": "1.0.0",
                "findings": [
                    {
                        "finding_id": "F-001",
                        "finding_nature": "SPEC_CONFORMING",
                        "disposition": "FIX",
                        "reproduction_evidence": "REPRODUCED",
                    }
                ],
                "included": ["F-001"],
            }
        ),
        encoding="utf-8",
    )
    r_bug = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "bug",
            "package_path": "bugs/BUG-001/bug-package.json",
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
        },
    )
    assert r_bug["outcome"] == "GAPS_FOUND"
    assert "SPEC_CHANGE_IN_FIX_SCOPE" in {d["code"] for d in r_bug["details"]}


def test_confirmed_obligation_kind_alias_normalizes_without_weakening_distinct_kinds(
    tmp_path: Path,
) -> None:
    """Stage 01 synonym obligation kind (e.g., SPECIFICATION) maps cleanly to schema-canonical
    FEATURE when obligation_id and summary match, while substituting RESEARCH with FEATURE
    still fails deterministically with MISSING_CONFIRMED_OBLIGATION."""
    core_install(tmp_path, source="issue91-pin")
    contract_rel, uat_rel = _install_api_health(tmp_path)

    gate_alias = {
        "gate_id": "gate-alias-001",
        "choice": "confirm-requirements",
        "provenance": {
            "trust_level": "verified_human",
            "channel": "native_select",
            "gate_id": "gate-alias-001",
            "reference": "gate:gate-alias-001",
            "harness": "codex",
            "interaction_id": "int-001",
        },
        "binding": {
            "scope_included": ["JSON health CLI output"],
            "scope_excluded": ["Visual dashboard"],
            "delivery_obligations": [
                {
                    "obligation_id": "OBL-001",
                    "kind": "SPECIFICATION",
                    "summary": "Deliver JSON CLI status endpoint.",
                    "status": "UNCONDITIONAL",
                }
            ],
        },
    }
    res_alias = cc.validate_contract_check(
        tmp_path,
        inputs={
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "confirmed_requirements_gate": gate_alias,
            "require_confirmed_requirements": True,
            "strict": False,
        },
    )
    assert res_alias["outcome"] == "VALID", res_alias

    gate_distinct = deepcopy(gate_alias)
    gate_distinct["binding"]["delivery_obligations"][0]["kind"] = "RESEARCH"
    res_distinct = cc.validate_contract_check(
        tmp_path,
        inputs={
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "confirmed_requirements_gate": gate_distinct,
            "require_confirmed_requirements": True,
            "strict": False,
        },
    )
    assert res_distinct["outcome"] == "GAPS_FOUND"
    assert "MISSING_CONFIRMED_OBLIGATION" in {d["code"] for d in res_distinct["details"]}


# ---------------------------------------------------------------------------
# 5. PR #94 P1 Admission Loophole Regressions (All 3 P1 Findings)
# ---------------------------------------------------------------------------


def test_p1_1_legacy_shaped_draft_and_specialist_cannot_bypass_coverage_while_frozen_readonly_preserved(
    tmp_path: Path,
) -> None:
    """PR #94 P1-1: New DRAFT contracts lacking domain fields and specialist packages
    cannot bypass coverage with bare QA PASS or missing target; only explicit read-only
    inspection of already-frozen APPROVED legacy contracts returns VALID_LEGACY_UNVERIFIED."""
    core_install(tmp_path, source="issue91-pin")
    ev_rel = _write_non_empty_evidence(tmp_path)

    # 1. New legacy-shaped DRAFT contract (zero domain_* fields) + bare QA PASS -> MUST FAIL!
    api_contract, api_uat = _install_api_health(tmp_path)
    api_doc = json.loads((tmp_path / api_contract).read_text(encoding="utf-8"))
    assert api_doc["lifecycle_state"] == "DRAFT"
    assert "domain_rules_version" not in api_doc
    res_draft = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": api_contract,
            "uat_path": api_uat,
            "qa_checklist_design_result": {"outcome": "CHECKLIST_READY"},
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": [ev_rel],
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED"},
            "qa_checklist_record_evidence": [ev_rel],
            "require_checklist": True,
            "require_coverage_report": True,
        },
    )
    assert res_draft["outcome"] == "GAPS_FOUND"
    assert res_draft["domain_coverage_status"] == "FAILED"
    assert res_draft["legacy_unverified"] is False
    assert "MISSING_DOMAIN_COVERAGE_EVIDENCE" in {d["code"] for d in res_draft["details"]}

    # Even with allow_legacy_readonly=True, a DRAFT contract is NEVER treated as frozen historical legacy!
    res_draft_ro = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": api_contract,
            "uat_path": api_uat,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": False,
            "allow_legacy_readonly": True,
        },
    )
    assert res_draft_ro["outcome"] == "GAPS_FOUND"
    assert "MISSING_DOMAIN_COVERAGE_EVIDENCE" in {d["code"] for d in res_draft_ro["details"]}

    # 2. Missing target artifact on specialist package MUST FAIL with MISSING_TARGET_ARTIFACT!
    res_missing_target = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "refactor",
            "package_path": "",
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": True,
        },
    )
    assert res_missing_target["outcome"] == "GAPS_FOUND"
    codes_mt = {d["code"] for d in res_missing_target["details"]}
    assert "MISSING_TARGET_ARTIFACT" in codes_mt
    assert "MISSING_DOMAIN_COVERAGE_EVIDENCE" in codes_mt

    # 3. Already-frozen historical APPROVED contract preserves bytes identically, fails strict
    # admission, and only reports VALID_LEGACY_UNVERIFIED under explicit read-only mode.
    frozen_rel, _ = _install_wrong_char(tmp_path)
    frozen_before = (tmp_path / frozen_rel).read_bytes()
    res_frozen_strict = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": frozen_rel,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": True,
        },
    )
    assert res_frozen_strict["outcome"] == "GAPS_FOUND"
    assert res_frozen_strict["domain_coverage_status"] == "UNVERIFIED_LEGACY"
    assert res_frozen_strict["legacy_unverified"] is True

    res_frozen_ro = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": frozen_rel,
            "qa_review_result": {"outcome": "PASS"},
            "qa_review_evidence": [ev_rel],
            "require_coverage_report": False,
        },
    )
    assert res_frozen_ro["outcome"] == "GAPS_FOUND"
    assert res_frozen_ro["domain_coverage_status"] == "UNVERIFIED_LEGACY"
    assert (tmp_path / frozen_rel).read_bytes() == frozen_before


def test_p1_2_derived_denominators_catalog_severity_attribution_and_target_ref_resolution(
    tmp_path: Path,
) -> None:
    """PR #94 P1-2: Reject omitted scope/obligation/acceptance dimensions (no bogus N/A),
    reject catalog-REQUIRED relabeled OPTIONAL/DEFERRED or misattributed domain/dimension,
    reject unresolvable target_refs, and preserve genuine zero-denominator N/A + shared-ID dedup."""
    core_install(tmp_path, source="issue91-pin")
    ev_rel = _write_non_empty_evidence(tmp_path)
    contract_rel, uat_rel = _install_api_health(tmp_path)
    doc = json.loads((tmp_path / contract_rel).read_text(encoding="utf-8"))
    doc["domain_rules_version"] = RULES_VERSION
    doc["scope_items"] = [
        {"scope_id": "SCOPE-001", "summary": "JSON health CLI output", "status": "INCLUDED", "source": "user_goal", "domain_ids": ["DOM-CLI-SDK"]},
    ]
    doc["domain_assessments"] = [
        {
            "domain_id": "DOM-CLI-SDK",
            "rules_version": RULES_VERSION,
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": "CLI JSON output command.",
            "evidence_basis": ["explicit_request"],
            "rule_bindings": [
                {"rule_id": "DOM-CLI-SDK-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "basis": "FR-001", "target_refs": ["FR-001", "UAT-001"]},
                {"rule_id": "DOM-CLI-SDK-002", "severity": "REQUIRED", "applicability": "APPLICABLE", "basis": "SC-001", "target_refs": ["FR-001", "SC-001"]},
            ],
        }
    ]
    (tmp_path / contract_rel).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    digest = _sha256_file(tmp_path / contract_rel)

    def _run_cov(items: list[dict], *, domains: list[str] | None = None) -> dict:
        return cc.validate_qa_coverage(
            tmp_path,
            inputs={
                "target_kind": "contract",
                "contract_path": contract_rel,
                "uat_path": uat_rel,
                "qa_review_result": {
                    "outcome": "PASS",
                    "qa_coverage_report": {
                        "rules_version": RULES_VERSION,
                        "target_digest": digest,
                        "target_revision": "v1",
                        "independent_domains": domains or ["DOM-CLI-SDK"],
                        "coverage_items": items,
                        "critical_open_count": 0,
                        "unresolved_conflicts": [],
                    },
                },
                "qa_review_evidence": [ev_rel],
                "require_checklist": False,
                "require_coverage_report": True,
            },
        )

    # Baseline valid report: genuine single-domain CLI has cross_domain N/A, 100% everywhere else!
    good_items = _make_domain_coverage_items(["DOM-CLI-SDK"])
    res_good = _run_cov(good_items)
    assert res_good["outcome"] == "VALID", res_good
    assert res_good["coverage_summary"]["cross_domain"]["status"] == "N/A"
    assert res_good["coverage_summary"]["confirmed_scope"]["ratio"] == "1/1"

    # Case A: Omitting all scope, obligation, and acceptance checks (supplying only DOM-CLI-SDK rules)
    domain_only = [i for i in good_items if i["dimension"] == "domain"]
    res_omit_dims = _run_cov(domain_only)
    assert res_omit_dims["outcome"] == "GAPS_FOUND"
    codes_a = {d["code"] for d in res_omit_dims["details"]}
    assert {
        "MISSING_SCOPE_COVERAGE_CHECK",
        "MISSING_OBLIGATION_COVERAGE_CHECK",
        "MISSING_ACCEPTANCE_COVERAGE_CHECK",
    } <= codes_a
    assert res_omit_dims["coverage_summary"]["confirmed_scope"]["status"] == "FAIL"
    assert res_omit_dims["coverage_summary"]["delivery_obligations"]["status"] == "FAIL"
    assert res_omit_dims["coverage_summary"]["acceptance_mapping"]["status"] == "FAIL"

    # Case B: Relabeling catalog-REQUIRED DOM-CLI-SDK-001 as OPTIONAL + FAIL
    downgraded = deepcopy(good_items)
    for item in downgraded:
        if item.get("rule_id") == "DOM-CLI-SDK-001":
            item["severity"] = "OPTIONAL"
            item["conclusion"] = "FAIL"
    res_downgrade = _run_cov(downgraded)
    assert res_downgrade["outcome"] == "GAPS_FOUND"
    assert "SEVERITY_DOWNGRADE_REJECTED" in {d["code"] for d in res_downgrade["details"]}

    # Case C: Marking catalog-REQUIRED DOM-CLI-SDK-001 as DEFERRED
    deferred_req = deepcopy(good_items)
    for item in deferred_req:
        if item.get("rule_id") == "DOM-CLI-SDK-001":
            item["conclusion"] = "DEFERRED"
    res_defer = _run_cov(deferred_req)
    assert res_defer["outcome"] == "GAPS_FOUND"
    assert "COVERAGE_GAP" in {d["code"] for d in res_defer["details"]}

    # Case D: Reporting catalog rule DOM-CLI-SDK-001 under wrong domain (DOM-WEB-UI)
    wrong_dom = deepcopy(good_items)
    for item in wrong_dom:
        if item.get("rule_id") == "DOM-CLI-SDK-001":
            item["domain_ids"] = ["DOM-WEB-UI"]
    res_wdom = _run_cov(wrong_dom)
    assert res_wdom["outcome"] == "GAPS_FOUND"
    assert "WRONG_DOMAIN_ATTRIBUTION" in {d["code"] for d in res_wdom["details"]}

    # Case E: Reporting cross-domain XDOM-001 under wrong dimension ('domain') and downgraded OPTIONAL
    doc_pay = deepcopy(doc)
    doc_pay["domain_assessments"] = [
        {
            "domain_id": "DOM-PAYMENT",
            "rules_version": RULES_VERSION,
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": "Payment",
            "evidence_basis": ["explicit_request"],
            "rule_bindings": [],
        },
        {
            "domain_id": "DOM-EXTERNAL-INT",
            "rules_version": RULES_VERSION,
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": "External",
            "evidence_basis": ["explicit_request"],
            "rule_bindings": [],
        },
    ]
    (tmp_path / contract_rel).write_text(json.dumps(doc_pay, indent=2) + "\n", encoding="utf-8")
    digest = _sha256_file(tmp_path / contract_rel)
    pay_items = _make_domain_coverage_items(["DOM-PAYMENT", "DOM-EXTERNAL-INT"])
    for item in pay_items:
        if item.get("rule_id") == "XDOM-001":
            item["dimension"] = "domain"
            item["severity"] = "OPTIONAL"
    res_xdim = _run_cov(pay_items, domains=["DOM-PAYMENT", "DOM-EXTERNAL-INT"])
    assert res_xdim["outcome"] == "GAPS_FOUND"
    codes_e = {d["code"] for d in res_xdim["details"]}
    assert {"SEVERITY_DOWNGRADE_REJECTED", "WRONG_DIMENSION_ATTRIBUTION"} <= codes_e

    # Case F: PASS with unresolvable fabricated target_refs -> UNRESOLVED_COVERAGE_TARGET_REF
    (tmp_path / contract_rel).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    digest = _sha256_file(tmp_path / contract_rel)
    bad_ref_items = deepcopy(good_items)
    bad_ref_items[0]["target_refs"] = ["FR-999-DOES-NOT-EXIST"]
    res_badref = _run_cov(bad_ref_items)
    assert res_badref["outcome"] == "GAPS_FOUND"
    assert "UNRESOLVED_COVERAGE_TARGET_REF" in {d["code"] for d in res_badref["details"]}

    # Case G: Shared check ID deduplication across domains preserved
    shared_items = deepcopy(good_items)
    shared_items.append(
        {
            "item_id": "CHK-DOM-CLI-SDK-001",
            "dimension": "domain",
            "domain_ids": ["DOM-CLI-SDK"],
            "rule_id": "DOM-CLI-SDK-001",
            "severity": "REQUIRED",
            "applicability": "APPLICABLE",
            "target_refs": ["FR-001", "UAT-001"],
            "basis": "Duplicate shared check ID still deduplicates cleanly.",
            "conclusion": "PASS",
        }
    )
    res_dedup = _run_cov(shared_items)
    assert res_dedup["outcome"] == "VALID", res_dedup
    assert res_dedup["coverage_summary"]["domains"]["DOM-CLI-SDK"]["total"] == res_good["coverage_summary"]["domains"]["DOM-CLI-SDK"]["total"]


def test_p1_3_mandatory_freshness_bindings_reject_omitted_gate_id_revision_and_stale_context(
    tmp_path: Path,
) -> None:
    """PR #94 P1-3: Omitted confirmed_gate_id, omitted target_revision, and stale specialist
    effective_context snapshot must each fail deterministically."""
    core_install(tmp_path, source="issue91-pin")
    ev_rel = _write_non_empty_evidence(tmp_path)
    contract_rel, uat_rel = _install_api_health(tmp_path)
    doc = json.loads((tmp_path / contract_rel).read_text(encoding="utf-8"))
    doc["domain_rules_version"] = RULES_VERSION
    doc["scope_items"] = [
        {"scope_id": "SCOPE-001", "summary": "JSON health CLI output", "status": "INCLUDED", "source": "user_goal", "domain_ids": ["DOM-CLI-SDK"]},
    ]
    doc["domain_assessments"] = [
        {
            "domain_id": "DOM-CLI-SDK",
            "rules_version": RULES_VERSION,
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": "CLI JSON output.",
            "evidence_basis": ["explicit_request"],
            "rule_bindings": [],
        }
    ]
    (tmp_path / contract_rel).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    digest = _sha256_file(tmp_path / contract_rel)
    items = _make_domain_coverage_items(["DOM-CLI-SDK"])
    g1 = {"gate_id": "gate1-fresh-001", "choice": "confirm-requirements", "binding": {"scope_included": ["JSON health CLI output"]}}

    # 1. Omitted confirmed_gate_id -> MISSING_QA_GATE_BINDING
    res_no_gate = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "confirmed_requirements_gate": g1,
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": RULES_VERSION,
                    "target_digest": digest,
                    "target_revision": "v1",
                    "independent_domains": ["DOM-CLI-SDK"],
                    "coverage_items": items,
                },
            },
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": True,
            "require_confirmed_gate": True,
        },
    )
    assert res_no_gate["outcome"] == "GAPS_FOUND"
    assert "MISSING_QA_GATE_BINDING" in {d["code"] for d in res_no_gate["details"]}

    # 2. Omitted target_revision -> MISSING_QA_REVISION_BINDING
    res_no_rev = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "confirmed_requirements_gate": g1,
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": RULES_VERSION,
                    "target_digest": digest,
                    "confirmed_gate_id": "gate1-fresh-001",
                    "independent_domains": ["DOM-CLI-SDK"],
                    "coverage_items": items,
                },
            },
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": True,
            "require_confirmed_gate": True,
        },
    )
    assert res_no_rev["outcome"] == "GAPS_FOUND"
    assert "MISSING_QA_REVISION_BINDING" in {d["code"] for d in res_no_rev["details"]}

    # 3. Complete freshness bindings pass cleanly!
    res_ok = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "contract",
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "confirmed_requirements_gate": g1,
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": RULES_VERSION,
                    "target_digest": digest,
                    "target_revision": "v1",
                    "confirmed_gate_id": "gate1-fresh-001",
                    "independent_domains": ["DOM-CLI-SDK"],
                    "coverage_items": items,
                },
            },
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": True,
            "require_confirmed_gate": True,
        },
    )
    assert res_ok["outcome"] == "VALID", res_ok

    # 4. Specialist freshness bound to latest effective_context without adding a human gate
    ref_pkg = tmp_path / "refactors" / "REF-099" / "v1" / "work-package.json"
    ref_pkg.parent.mkdir(parents=True, exist_ok=True)
    ref_pkg.write_text(
        json.dumps(
            {
                "refactor_id": "REF-099",
                "revision": "v1",
                "refactor_type": "RESPONSIBILITY",
                "included": ["REF-099"],
                "behavior_baseline": "Existing CLI behavior",
                "target_baseline": "Decoupled module",
                "baseline_records": [
                    {"kind": "BEHAVIOR_BASELINE", "status": "PASSED", "evidence": ev_rel},
                    {"kind": "REFACTOR_TARGET_CHECK", "status": "PASSED", "evidence": ev_rel},
                ],
                "targets": [{"target_id": "TGT-001", "metric": "coupling"}],
            }
        ),
        encoding="utf-8",
    )
    ref_digest = _sha256_file(ref_pkg)
    # Same SCOPE-REF-1 ID, identical package bytes, but meaning/constraints revised!
    ctx_v1 = {
        "outcome": "REFACTOR",
        "requirement_summary": {
            "goal": "Decouple CLI parser",
            "constraints": ["Preserve exit code 0 on success"],
        },
        "scope_items": [{"scope_id": "SCOPE-REF-1", "status": "INCLUDED", "summary": "Decouple parser only"}],
    }
    ctx_v2_same_id = {
        "outcome": "REFACTOR",
        "requirement_summary": {
            "goal": "Decouple CLI parser",
            "constraints": ["Preserve exit code 0 on success AND exit code 2 on invalid flags"],
        },
        "scope_items": [
            {
                "scope_id": "SCOPE-REF-1",
                "status": "INCLUDED",
                "summary": "Decouple parser and preserve structured JSON error formatting",
            }
        ],
    }
    stale_ctx_digest = cc._compute_effective_context_digest(ctx_v1, user_goal="Refactor CLI parser")
    fresh_ctx_digest = cc._compute_effective_context_digest(ctx_v2_same_id, user_goal="Refactor CLI parser")
    assert stale_ctx_digest != fresh_ctx_digest

    ref_items = [
        {"item_id": "CHK-SC-1", "dimension": "confirmed_scope", "scope_ref": "SCOPE-REF-1", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["REF-099"], "basis": "Covered", "conclusion": "PASS"},
        {"item_id": "CHK-OB-1", "dimension": "delivery_obligations", "scope_ref": "REF-099", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["REF-099"], "basis": "Covered", "conclusion": "PASS"},
        {"item_id": "CHK-AC-1", "dimension": "acceptance_mapping", "scope_ref": "TGT-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["TGT-001"], "basis": "Covered", "conclusion": "PASS"},
    ]
    # 4a. Omitting scope_snapshot_digest on same-ID revised context -> MISSING_QA_CONTEXT_BINDING!
    res_omitted_ctx = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "refactor",
            "package_path": "refactors/REF-099/v1/work-package.json",
            "effective_context": ctx_v2_same_id,
            "user_goal": "Refactor CLI parser",
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": RULES_VERSION,
                    "target_digest": ref_digest,
                    "target_revision": "v1",
                    "independent_domains": [],
                    "coverage_items": ref_items,
                },
            },
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": True,
        },
    )
    assert res_omitted_ctx["outcome"] == "GAPS_FOUND"
    assert "MISSING_QA_CONTEXT_BINDING" in {d["code"] for d in res_omitted_ctx["details"]}

    # 4b. Stale scope_snapshot_digest on same-ID revised context -> STALE_QA_REVIEW!
    res_stale_spec = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "refactor",
            "package_path": "refactors/REF-099/v1/work-package.json",
            "effective_context": ctx_v2_same_id,
            "user_goal": "Refactor CLI parser",
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": RULES_VERSION,
                    "target_digest": ref_digest,
                    "target_revision": "v1",
                    "scope_snapshot_digest": stale_ctx_digest,
                    "independent_domains": [],
                    "coverage_items": ref_items,
                },
            },
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": True,
        },
    )
    assert res_stale_spec["outcome"] == "GAPS_FOUND"
    assert "STALE_QA_REVIEW" in {d["code"] for d in res_stale_spec["details"]}

    # 4c. Fresh scope_snapshot_digest bound to revised context -> VALID!
    res_fresh_spec = cc.validate_qa_coverage(
        tmp_path,
        inputs={
            "target_kind": "refactor",
            "package_path": "refactors/REF-099/v1/work-package.json",
            "effective_context": ctx_v2_same_id,
            "user_goal": "Refactor CLI parser",
            "qa_review_result": {
                "outcome": "PASS",
                "qa_coverage_report": {
                    "rules_version": RULES_VERSION,
                    "target_digest": ref_digest,
                    "target_revision": "v1",
                    "scope_snapshot_digest": fresh_ctx_digest,
                    "independent_domains": [],
                    "coverage_items": ref_items,
                },
            },
            "qa_review_evidence": [ev_rel],
            "require_checklist": False,
            "require_coverage_report": True,
        },
    )
    assert res_fresh_spec["outcome"] == "VALID", res_fresh_spec


def test_validate_qa_coverage_extracts_nested_specialist_work_package_scope(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin-nested-scope")
    ev_rel = "evidence/qa/EVD-001.json"
    ev_path = tmp_path / ev_rel
    ev_path.parent.mkdir(parents=True, exist_ok=True)
    ev_path.write_text(json.dumps({"evidence_id": "EVD-001", "status": "PASSED"}), encoding="utf-8")

    pkg_rel = "refactors/REF-100/v1/work-package.json"
    pkg_doc = {
        "schema_version": "1.0",
        "artifact": "refactor-package",
        "package_id": "REF-100",
        "revision": "v1",
        "lifecycle_state": "IN_REVIEW",
        "refactor_type": "RESPONSIBILITY_ALIGNMENT",
        "baseline_records": ["EVD-001", "EVD-002"],
        "scope": {
            "included": ["src/mod.py"],
            "excluded": [],
            "scope_items": [{"scope_id": "SCOPE-001", "status": "INCLUDED", "summary": "Decouple adapter"}],
            "delivery_obligations": [{"obligation_id": "OBL-001", "kind": "REFACTOR", "status": "UNCONDITIONAL"}],
        },
        "targets": {"TGT-001": {"metric": "coupling"}},
        "content_digests": {},
    }
    assert dc.validate_schema(pkg_doc, dc.load_contract_schema(tmp_path, "refactor")) == []
    pkg_path = tmp_path / pkg_rel
    pkg_path.parent.mkdir(parents=True, exist_ok=True)
    pkg_path.write_text(json.dumps(pkg_doc, indent=2) + "\n", encoding="utf-8")
    pkg_digest = _sha256_file(pkg_path)
    ctx = {"outcome": "REFACTOR", "requirement_summary": {"goal": "Decouple adapter"}}
    ctx_digest = cc._compute_effective_context_digest(ctx, user_goal="Decouple adapter")

    def _run_cov(items: list[dict]) -> dict:
        return cc.validate_qa_coverage(
            tmp_path,
            inputs={
                "target_kind": "refactor",
                "package_path": pkg_rel,
                "effective_context": ctx,
                "user_goal": "Decouple adapter",
                "qa_review_result": {
                    "outcome": "PASS",
                    "qa_coverage_report": {
                        "rules_version": RULES_VERSION,
                        "target_digest": pkg_digest,
                        "target_revision": "v1",
                        "scope_snapshot_digest": ctx_digest,
                        "independent_domains": [],
                        "coverage_items": items,
                    },
                },
                "qa_review_evidence": [ev_rel],
                "require_checklist": False,
                "require_coverage_report": True,
            },
        )

    # Negative: citing only package_id REF-100 while omitting nested OBL-001 must fail with non-empty gap_fingerprint
    neg = _run_cov([
        {"item_id": "CHK-SC-1", "dimension": "confirmed_scope", "scope_ref": "SCOPE-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["SCOPE-001"], "basis": "Covered", "conclusion": "PASS"},
        {"item_id": "CHK-OB-1", "dimension": "delivery_obligations", "scope_ref": "REF-100", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["REF-100"], "basis": "Incomplete", "conclusion": "PASS"},
        {"item_id": "CHK-AC-1", "dimension": "acceptance_mapping", "scope_ref": "TGT-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["TGT-001"], "basis": "Covered", "conclusion": "PASS"},
    ])
    assert neg["outcome"] == "GAPS_FOUND", neg
    assert "MISSING_OBLIGATION_COVERAGE_CHECK" in {d["code"] for d in neg["details"]}, neg
    assert isinstance(neg["gap_fingerprint"], str) and neg["gap_fingerprint"].startswith("sha256:"), neg

    # Distinct gaps (omitting both SCOPE-001 and OBL-001) must emit a distinct gap_fingerprint
    neg2 = _run_cov([
        {"item_id": "CHK-AC-1", "dimension": "acceptance_mapping", "scope_ref": "TGT-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["TGT-001"], "basis": "Covered", "conclusion": "PASS"},
    ])
    assert neg2["outcome"] == "GAPS_FOUND", neg2
    assert isinstance(neg2["gap_fingerprint"], str) and neg2["gap_fingerprint"].startswith("sha256:"), neg2
    assert neg2["gap_fingerprint"] != neg["gap_fingerprint"], (neg["gap_fingerprint"], neg2["gap_fingerprint"])

    # Positive: referencing nested SCOPE-001, OBL-001, and object-keyed TGT-001 succeeds with empty gap_fingerprint
    pos = _run_cov([
        {"item_id": "CHK-SC-1", "dimension": "confirmed_scope", "scope_ref": "SCOPE-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["SCOPE-001"], "basis": "Covered", "conclusion": "PASS"},
        {"item_id": "CHK-OB-1", "dimension": "delivery_obligations", "scope_ref": "OBL-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["OBL-001"], "basis": "Covered", "conclusion": "PASS"},
        {"item_id": "CHK-AC-1", "dimension": "acceptance_mapping", "scope_ref": "TGT-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["TGT-001"], "basis": "Covered", "conclusion": "PASS"},
    ])
    assert pos["outcome"] == "VALID", pos
    assert pos["gap_fingerprint"] == "", pos
