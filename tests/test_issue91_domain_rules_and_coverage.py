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
from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parents[1]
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
from specify_cli.core.data_contracts import read_artifact, update_artifact  # noqa: E402
from specify_cli.core.install import core_install  # noqa: E402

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


def _make_domain_coverage_items(domain_ids: list[str], *, omit_rule: str | None = None) -> list[dict]:
    cat = _catalog()
    dom_map = {d["domain_id"]: d for d in cat["domains"]}
    items: list[dict] = [
        {
            "item_id": "CHK-SCOPE-001",
            "dimension": "confirmed_scope",
            "severity": "REQUIRED",
            "applicability": "APPLICABLE",
            "scope_ref": "SCOPE-001",
            "target_refs": ["FR-001", "OBL-001"],
            "basis": "Confirmed scope maps directly to FR-001 and OBL-001.",
            "conclusion": "PASS",
        },
        {
            "item_id": "CHK-OBL-001",
            "dimension": "delivery_obligations",
            "severity": "REQUIRED",
            "applicability": "APPLICABLE",
            "scope_ref": "OBL-001",
            "target_refs": ["FR-001", "SC-001", "UAT-001"],
            "basis": "Delivery obligation OBL-001 binds FR-001, SC-001, and UAT-001.",
            "conclusion": "PASS",
        },
        {
            "item_id": "CHK-UAT-001",
            "dimension": "acceptance_mapping",
            "severity": "REQUIRED",
            "applicability": "APPLICABLE",
            "scope_ref": "UAT-001",
            "target_refs": ["FR-001", "UAT-001"],
            "basis": "Expectation-only UAT-001 covers FR-001 with verifiable pass criteria.",
            "conclusion": "PASS",
        },
    ]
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
    validator = Draft202012Validator(schema)
    assert list(validator.iter_errors(catalog)) == []

    assert set(catalog["requirement_types"].keys()) == ALL_7_REQUIREMENT_TYPES
    assert [d["domain_id"] for d in catalog["domains"]] == ALL_12_DOMAINS
    assert catalog["clarification_budget"]["forbid_default_pass_on_exhaustion"] is True
    assert catalog["custom_domain_policy"]["forbid_silent_drop"] is True

    # Data-only guard: executable keys MUST be rejected by schema
    for forbidden_key in ("run", "command", "script", "shell", "exec", "eval"):
        bad = deepcopy(catalog)
        bad["domains"][0][forbidden_key] = "rm -rf /"
        assert list(validator.iter_errors(bad)), f"Expected schema to reject {forbidden_key!r}"

    # Read-only write protection (Core + Standalone + Ownership check)
    for fn in (update_artifact, dc.standalone_update_artifact):
        wres = fn(
            tmp_path,
            artifact_kind="domain-rules",
            rel_path=".sdd/contracts/domain-rules.json",
            actor="speckit.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"rules_version": "9.9.9"},
            expected_digest=_sha256_file(installed_catalog),
        )
        assert wres["valid"] is False
        assert "OWNERSHIP_VIOLATION" in {v["code"] for v in wres["violations"]}

    matrix = json.loads((tmp_path / ".sdd" / "contracts" / "asset-ownership.json").read_text(encoding="utf-8"))
    own_res = cc.check_ownership(
        matrix, actor="speckit.specify", path=".sdd/contracts/domain-rules.json", operation="write"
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
    assert cat["rules_version"] == "1.0.0"
    res = cc.validate_contract_check(tmp_path, inputs={"contract_path": contract_rel, "strict": False})
    assert res["outcome"] == "VALID"
    assert align_file.read_bytes() == sentinel_bytes

    # Ownership check still blocks non-Align actors from reading .sdd/memory/domain.md
    matrix = json.loads((tmp_path / ".sdd" / "contracts" / "asset-ownership.json").read_text(encoding="utf-8"))
    for actor in ("speckit.specify", "speckit.clarify", "speckit.checklist", "speckit.analyze"):
        chk = cc.check_ownership(matrix, actor=actor, path=".sdd/memory/domain.md", operation="read")
        assert chk["valid"] is False
        assert "ALIGN_CORPUS_ISOLATION_VIOLATION" in {v["code"] for v in chk["violations"]}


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
    doc["domain_rules_version"] = "1.0.0"
    doc["scope_items"] = [
        {"scope_id": "SCOPE-001", "summary": "JSON health CLI output", "source": "user_goal", "status": "INCLUDED"}
    ]
    doc["delivery_obligations"][0]["scope_refs"] = ["SCOPE-001"]
    doc["domain_assessments"] = [
        {
            "domain_id": "DOM-CUSTOM-HARDWARE-BLE",
            "rules_version": "1.0.0",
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
                    "rules_version": "1.0.0",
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
            "qa_checklist_record_result": {"outcome": "REVIEW_RECORDED", "review_outcome": "ISSUES_FOUND"},
            "qa_checklist_record_evidence": [ev_rel],
        },
    )
    assert neg_res["outcome"] == "GAPS_FOUND"
    codes = {d["code"] for d in neg_res["details"]}
    for expected_code in (
        "STRUCTURAL_TEST",
        "QA_OUTCOME_MISMATCH",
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
            "--no-require-checklist",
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
            "verification_method": cc.GATE_ATTESTATION_METHOD,
            "namespace": cc.GATE_ATTESTATION_NAMESPACE,
            "gate_id": "gate-alias-001",
            "signer": "tester@local",
            "reference": "gate:gate-alias-001",
            "harness": "codex",
            "interaction_id": "int-001",
            "attestation_sha256": "sha256:" + "a" * 64,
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
