"""Issue #91 Section 5 compositional acceptance scenarios & Section 6 workflow resilience tests.

Covers all 5 multi-domain / multi-obligation compositional scenarios end-to-end through the
unified ``workflows/sdd/workflow.yml`` Engine, plus:
- QA checklist DESIGN/RECORD_REVIEW BLOCKED guards (Stage 03, Research, Refactor)
- Clarification budget exhaustion (never default-passes)
- Scope change recalculation & stale Gate 1 QA invalidation
- Pause/resume across clarification, Clarify->Specify sync, and QA coverage repair
- Read-only paths byte-identical verification
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "python"
REF_API_HEALTH = (
    REPO_ROOT / "tests" / "fixtures" / "contracts" / "reference_product" / "specs" / "001-api-health" / "v1"
)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import contract_check as cc  # noqa: E402
import data_contracts as dc  # noqa: E402
from sdd_workflow.core.install import core_install  # noqa: E402
from tests.test_issue91_domain_rules_and_coverage import _catalog, _make_domain_coverage_items  # noqa: E402
from tests.workflows._exit_fixtures import make_tasks_json  # noqa: E402
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver  # noqa: E402


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, doc: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dc.canonical_json_bytes(doc))
    return _sha256_file(path)


def _write_prototype(project: Path, rel: str, anchors: list[str]) -> str:
    p = project / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    nodes = "\n".join(f'  <section data-spec-ref="{a}">{a}</section>' for a in anchors)
    p.write_text(f"<!doctype html><html><body>\n{nodes}\n</body></html>\n", encoding="utf-8")
    return _sha256_file(p)


def _build_contract_with_domains(
    project: Path,
    *,
    rel_dir: str,
    contract_id: str,
    title: str,
    requirement_types: list[str],
    scope_included: list[str],
    scope_excluded: list[str],
    scope_items: list[dict],
    obligations: list[dict],
    applicable_domains: list[str],
    excluded_domains: list[tuple[str, str]] = (),
    ui_anchors: list[str] | None = None,
    cross_domain_rule_ids: list[str] = (),
    stories: list[dict] | None = None,
    requirements: list[dict] | None = None,
    uat_scenarios: list[dict] | None = None,
) -> tuple[str, str, str]:
    cat = _catalog()
    dom_map = {d["domain_id"]: d for d in cat["domains"]}
    contract_rel = f"{rel_dir}/contract.json"
    uat_rel = f"{rel_dir}/uat.json"

    story_list = stories if stories is not None else [
        {
            "story_id": "US1",
            "title": title,
            "priority": "P1",
            "narrative": f"As a user I use {title}.",
            "user_visible": True,
        }
    ]
    reqs = requirements or [
        {
            "req_id": "FR-001",
            "statement": f"System MUST fulfill {title} with verifiable acceptance behavior.",
            "story_refs": [s["story_id"] for s in story_list],
            "domain_ids": list(applicable_domains),
            "verification_layers": ["UNIT", "INTEGRATION", "DELIVERABLE"],
            "verifiable_condition": "Automated and deliverable assertions pass.",
        }
    ]
    scenarios = uat_scenarios or [
        {
            "uat_id": "UAT-001",
            "title": f"Verify {title}",
            "journey": "Primary flow",
            "role": "User",
            "preconditions": ["Baseline ready"],
            "actions": ["Execute primary action"],
            "expected_results": ["Expected verifiable outcome observed"],
            "pass_criteria": ["All checks succeed"],
            "requirement_refs": ["FR-001"],
            "prototype_refs": list(ui_anchors) if ui_anchors else [],
        }
    ]

    uat_doc = {
        "schema_version": "1.0",
        "artifact": "uat-expectation",
        "contract_id": contract_id,
        "contract_revision": "v1",
        "scenarios": scenarios,
    }
    uat_digest = _write_json(project / uat_rel, uat_doc)

    content_digests: dict[str, str] = {uat_rel: uat_digest}
    if ui_anchors:
        proto_rel = f"{rel_dir}/prototype.html"
        proto_digest = _write_prototype(project, proto_rel, ui_anchors)
        content_digests[proto_rel] = proto_digest
        proto_block: dict = {
            "applicability": "REQUIRED",
            "path": proto_rel,
            "scope": f"UI states for {title}",
            "design_basis": "Greenfield interactive prototype covering normal, loading, empty, and error states.",
            "anchors": [
                {"anchor": a, "requirement_refs": ["FR-001"], "behavior": f"Visible UI behavior for {a}"}
                for a in ui_anchors
            ],
        }
    else:
        proto_block = {
            "applicability": "NOT_APPLICABLE",
            "reason": f"{title} has no UI or interactive screen changes.",
        }

    domain_assessments: list[dict] = []
    default_scope_refs = [si["scope_id"] for si in scope_items if si["status"] != "EXCLUDED"][:1] or ["SCOPE-001"]
    for did in applicable_domains:
        dom = dom_map[did]
        domain_assessments.append(
            {
                "domain_id": did,
                "rules_version": cat["rules_version"],
                "applicability": "APPLICABLE",
                "rationale": f"Scope directly exercises {dom['name']}.",
                "scope_refs": default_scope_refs,
                "rule_bindings": [
                    {
                        "rule_id": r["rule_id"],
                        "severity": r["severity"],
                        "applicability": "APPLICABLE",
                        "basis": f"Bound to FR-001 and UAT-001 for {r['title']}.",
                        "target_refs": ["FR-001", "UAT-001"],
                    }
                    for r in dom["rules"]
                    if r["severity"] == "REQUIRED"
                ],
            }
        )
    for did, reason in excluded_domains:
        domain_assessments.append(
            {
                "domain_id": did,
                "rules_version": cat["rules_version"],
                "scope_refs": default_scope_refs,
                "applicability": "NOT_APPLICABLE",
                "rationale": reason,
            }
        )

    xdom_conditions = [
        {
            "condition_id": f"XCOND-{idx + 1:03d}",
            "rule_id": xrid,
            "domain_ids": next(r["domain_ids"] for r in cat["cross_domain_rules"] if r["rule_id"] == xrid),
            "description": next(r["title"] for r in cat["cross_domain_rules"] if r["rule_id"] == xrid),
            "acceptance_criteria": [next(r["title"] for r in cat["cross_domain_rules"] if r["rule_id"] == xrid)],
            "target_refs": ["FR-001", "UAT-001"],
        }
        for idx, xrid in enumerate(cross_domain_rule_ids)
    ]

    contract_doc = {
        "schema_version": "2.0",
        "artifact": "requirement-contract",
        "contract_id": contract_id,
        "revision": "v1",
        "title": title,
        "lifecycle_state": "DRAFT",
        "mode": "CREATE",
        "domain_rules_version": cat["rules_version"],
        "requirement_types": requirement_types,
        "summary": {
            "background": f"Deliver {title}.",
            "goal": title,
            "current_problem": "Capability not yet delivered.",
            "scope_included": scope_included,
            "scope_excluded": scope_excluded,
            "constraints": ["Deterministic verifiable acceptance"],
            "expected_outcome": f"All confirmed obligations for {title} verified.",
            "open_items": [],
            "version_basis": "v1",
        },
        "scope_items": scope_items,
        "delivery_obligations": obligations,
        "domain_assessments": domain_assessments,
        "cross_domain_conditions": xdom_conditions,
        "open_decisions": [],
        "prototype": proto_block,
        "uat": {"applicability": "REQUIRED", "path": uat_rel},
        "stories": story_list,
        "requirements": reqs,
        "success_criteria": [
            {
                "sc_id": "SC-001",
                "statement": f"{title} meets all acceptance pass criteria.",
                "requirement_refs": ["FR-001"],
            }
        ],
        "entities": [],
        "edge_cases": ["Failure and boundary inputs handled safely."],
        "assumptions": [],
        "clarifications": [],
        "retired_ids": [],
        "content_digests": content_digests,
    }
    digest = _write_json(project / contract_rel, contract_doc)
    return contract_rel, uat_rel, digest


# ---------------------------------------------------------------------------
# Scenario 1 (§5.1): Research local search + Runnable Demo + Conditional Feature
# ---------------------------------------------------------------------------


def test_scenario1_local_search_research_demo_and_conditional_feature(tmp_path: Path) -> None:
    """3 stable obligations: research-only or feature-only blocks Gate 2; falsified research
    keeps independent Demo assignable while blocking conditional Feature integration."""
    core_install(tmp_path, source="issue91-pin")
    scope_items = [
        {"scope_id": "SCOPE-001", "summary": "调研本地检索方案", "source": "user_goal", "status": "INCLUDED", "requirement_types": ["RESEARCH"]},
        {"scope_id": "SCOPE-002", "summary": "交付可运行 Demo", "source": "user_goal", "status": "INCLUDED", "requirement_types": ["DEMO"]},
        {"scope_id": "SCOPE-003", "summary": "可行后集成到主产品", "source": "user_goal", "status": "CONDITIONAL", "condition": "OBL-001 research concludes FEASIBLE", "requirement_types": ["FEATURE"]},
    ]
    full_obligations = [
        {
            "obligation_id": "OBL-001",
            "kind": "RESEARCH",
            "summary": "调研本地检索方案",
            "preconditions": [],
            "acceptance_criteria": ["Evaluate latency and recall with falsification criteria"],
            "verification_layers": ["UNIT"],
            "target_refs": ["FR-001"],
            "scope_refs": ["SCOPE-001"],
            "status": "UNCONDITIONAL",
        },
        {
            "obligation_id": "OBL-002",
            "kind": "DEMO",
            "summary": "交付可运行 Demo",
            "preconditions": [],
            "acceptance_criteria": ["Runnable demo executes core search path with declared mock boundaries"],
            "verification_layers": ["DELIVERABLE"],
            "target_refs": ["FR-001", "UAT-001"],
            "scope_refs": ["SCOPE-002"],
            "status": "UNCONDITIONAL",
        },
        {
            "obligation_id": "OBL-003",
            "kind": "FEATURE",
            "summary": "可行后集成到主产品",
            "preconditions": ["OBL-001 research concludes FEASIBLE"],
            "depends_on": ["OBL-001"],
            "acceptance_criteria": ["Integrate local search only when research succeeds"],
            "verification_layers": ["UNIT", "INTEGRATION", "DELIVERABLE"],
            "target_refs": ["FR-001", "SC-001", "UAT-001"],
            "scope_refs": ["SCOPE-003"],
            "status": "CONDITIONAL",
        },
    ]

    # Negative: Feature-only contract omitting Research and Demo blocks Gate 2
    bad_rel, bad_uat, _ = _build_contract_with_domains(
        tmp_path,
        rel_dir="specs/001-local-search-bad/v1",
        contract_id="local-search-bad",
        title="Local Search Feature Only",
        requirement_types=["FEATURE"],
        scope_included=["可行后集成到主产品"],
        scope_excluded=["云端索引"],
        scope_items=[scope_items[2]],
        obligations=[{**full_obligations[2], "depends_on": []}],
        applicable_domains=["DOM-AI-ALGO"],
    )

    driver = UnifiedDriver(tmp_path, "调研本地检索，交付可运行 Demo，可行后集成", auto_qa_coverage=False)
    g1 = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["RESEARCH", "DEMO", "FEATURE"],
            "matched_domains": ["DOM-AI-ALGO"],
            "scope_items": scope_items,
            "delivery_obligations": full_obligations,
            "requirement_summary": {
                "goal": "调研本地检索、交付可运行 Demo，可行后集成",
                "scope_included": ["调研本地检索方案", "交付可运行 Demo", "可行后集成到主产品"],
                "scope_excluded": ["云端索引"],
                "constraints": ["离线运行"],
                "expected_outcome": "三项义务完整覆盖",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    assert g1["gate"]["step_id"] == "confirm-requirements"
    driver.answer("confirm-requirements")
    g1_id = driver.gates_by_step["confirm-requirements"]["gate_id"]

    # First draft delivers Feature only -> must loop to repair-draft even if QA returns PASS!
    driver.reply(
        "specify",
        result={"outcome": "DRAFT_READY", "contract_path": bad_rel, "uat_path": bad_uat, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "CLI/library search"},
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    repair_req = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert repair_req["type"] == "request" and repair_req["request"]["step_id"].endswith("repair-draft")

    # Repair delivers all 3 obligations -> independent QA coverage passes -> reaches Gate 2!
    good_rel, good_uat, good_digest = _build_contract_with_domains(
        tmp_path,
        rel_dir="specs/001-local-search/v1",
        contract_id="local-search",
        title="Local Search Research Demo and Conditional Integration",
        requirement_types=["RESEARCH", "DEMO", "FEATURE"],
        scope_included=["调研本地检索方案", "交付可运行 Demo", "可行后集成到主产品"],
        scope_excluded=["云端索引"],
        scope_items=scope_items,
        obligations=full_obligations,
        applicable_domains=["DOM-AI-ALGO"],
    )
    driver.reply(
        "repair-draft",
        result={"outcome": "DRAFT_READY", "contract_path": good_rel, "uat_path": good_uat, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "Local search engine CLI/library"},
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": good_digest,
                "target_revision": "v1",
                "confirmed_gate_id": g1_id,
                "independent_domains": ["DOM-AI-ALGO"],
                "coverage_items": _make_domain_coverage_items(
                    ["DOM-AI-ALGO"],
                    scope_ids=["SCOPE-001", "SCOPE-002", "SCOPE-003"],
                    obligation_ids=["OBL-001", "OBL-002", "OBL-003"],
                ),
                "critical_open_count": 0,
                "unresolved_conflicts": [],
            },
        },
    )
    g2 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "review-spec-summary"
    assert g2["gate"]["binding"]["qa_coverage_status"] == "VERIFIED"

    # Falsified research (T001=INFEASIBLE) preserves independent DEMO (T002) while blocking conditional FEATURE (T003)!
    tasks_rel = "specs/001-local-search/v1/tasks.json"
    tasks_doc = make_tasks_json(
        [
            {
                "task_id": "T001",
                "task_type": "RESEARCH",
                "mode": "TECH",
                "story_id": None,
                "phase_id": "P1",
                "description": "Evaluate local search feasibility",
                "refs": ["OBL-001", "FR-001"],
                "depends": [],
                "done_when": "Feasibility concluded",
                "status": "COMPLETED",
                "verified_evidence_refs": ["EVD-001"],
                "research_conclusion": "INFEASIBLE",
            },
            {
                "task_id": "T002",
                "task_type": "DEMO",
                "mode": None,
                "story_id": "US1",
                "phase_id": "P1",
                "description": "Deliver standalone runnable local search demo",
                "refs": ["OBL-002", "FR-001"],
                "depends": [],
                "done_when": "Demo runs cleanly",
                "status": "PENDING",
                "verified_evidence_refs": [],
                "research_conclusion": None,
            },
            {
                "task_id": "T003",
                "task_type": "FEATURE",
                "mode": None,
                "story_id": "US1",
                "phase_id": "P2",
                "description": "Integrate local search into main app",
                "refs": ["OBL-003", "FR-001"],
                "depends": ["T001"],
                "done_when": "Integrated in main app",
                "status": "PENDING",
                "verified_evidence_refs": [],
                "research_conclusion": None,
            },
        ],
        kind="feature",
    )
    _write_json(tmp_path / tasks_rel, tasks_doc)
    assign = cc.compute_task_assignment(
        tmp_path,
        tasks_path=tasks_rel,
        work_kind="DELIVER",
        authorized_refs=["ALL"],
        research_conclusions={"T001": "INFEASIBLE"},
    )
    assert assign["outcome"] == "TASKS_ASSIGNED"
    assert assign["assigned_tasks"] == ["T002"]  # Independent DEMO advances!
    assert "T003" not in assign["assigned_tasks"]  # Conditional FEATURE blocked by INFEASIBLE T001!


# ---------------------------------------------------------------------------
# Scenario 2 (§5.2): Mobile offline refund + payment callback on reconnect
# ---------------------------------------------------------------------------


def test_scenario2_mobile_offline_refund_and_payment_callback(tmp_path: Path) -> None:
    """Matches 7 domains + cross-domain rules (XDOM-001/002/003/004/005), reuses clarified
    answers through Clarify->Specify sync, catches missing cross-domain duplicate-refund rule,
    and passes Gate 2 after repair."""
    core_install(tmp_path, source="issue91-pin")
    domains = [
        "DOM-MOBILE-OFFLINE",
        "DOM-PAYMENT",
        "DOM-WORKFLOW-STATE",
        "DOM-EXTERNAL-INT",
        "DOM-AUTH-PRIVACY",
        "DOM-WEB-UI",
        "DOM-DATA-STORAGE",
    ]
    xdoms = ["XDOM-001", "XDOM-002", "XDOM-003", "XDOM-004", "XDOM-005"]
    scope_items = [
        {"scope_id": "SCOPE-001", "summary": "移动端离线发起退款申请", "source": "user_goal", "status": "INCLUDED", "domain_ids": ["DOM-MOBILE-OFFLINE", "DOM-WEB-UI", "DOM-AUTH-PRIVACY"]},
        {"scope_id": "SCOPE-002", "summary": "联网重连复核权限并同步退款", "source": "clarification", "status": "INCLUDED", "domain_ids": ["DOM-MOBILE-OFFLINE", "DOM-AUTH-PRIVACY", "DOM-WORKFLOW-STATE", "DOM-DATA-STORAGE"]},
        {"scope_id": "SCOPE-003", "summary": "接收支付平台回调防重复退款", "source": "user_goal", "status": "INCLUDED", "domain_ids": ["DOM-PAYMENT", "DOM-EXTERNAL-INT", "DOM-WORKFLOW-STATE"]},
    ]
    obligations = [
        {
            "obligation_id": "OBL-001",
            "kind": "FEATURE",
            "summary": "Offline refund staging, reconnect auth re-check, and idempotent payment callback settlement",
            "preconditions": [],
            "acceptance_criteria": [
                "Offline refund queues locally without double payout",
                "Revoked permission fails safely on reconnect",
                "Duplicate or out-of-order callbacks never trigger duplicate refund and preserve monetary conservation",
            ],
            "verification_layers": ["UNIT", "INTEGRATION", "DELIVERABLE"],
            "target_refs": ["US1", "FR-001", "SC-001", "UAT-001", "refund-offline-banner", "refund-status-badge"],
            "scope_refs": ["SCOPE-001", "SCOPE-002", "SCOPE-003"],
            "domain_ids": domains,
            "status": "UNCONDITIONAL",
        }
    ]
    c_rel, u_rel, c_digest = _build_contract_with_domains(
        tmp_path,
        rel_dir="specs/002-offline-refund/v1",
        contract_id="offline-refund",
        title="Mobile Offline Refund with Payment Callback",
        requirement_types=["FEATURE", "PROTOTYPE"],
        scope_included=["移动端离线发起退款申请", "联网重连复核权限并同步退款", "接收支付平台回调防重复退款"],
        scope_excluded=["多币种汇兑"],
        scope_items=scope_items,
        obligations=obligations,
        applicable_domains=domains,
        ui_anchors=["refund-offline-banner", "refund-status-badge"],
        cross_domain_rule_ids=xdoms,
    )

    driver = UnifiedDriver(tmp_path, "移动端离线发起退款，联网后接收支付平台回调", auto_qa_coverage=False)
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "REQUIRED",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["FEATURE", "PROTOTYPE"],
            "matched_domains": domains,
            "scope_items": scope_items,
            "delivery_obligations": obligations,
            "requirement_summary": {
                "goal": "Mobile offline refund and payment callback settlement",
                "scope_included": ["移动端离线发起退款申请", "联网重连复核权限并同步退款", "接收支付平台回调防重复退款"],
                "scope_excluded": ["多币种汇兑"],
                "constraints": ["货币金额守恒，撤权后不可提交退款"],
                "expected_outcome": "全领域及跨领域条件 100% 覆盖",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    g1_id = driver.gates_by_step["confirm-requirements"]["gate_id"]

    # Specify requests clarification -> Clarify sets requires_specify_sync -> Engine dispatches sync-after-clarify!
    driver.reply(
        "specify",
        result={"outcome": "NEEDS_CLARIFICATION", "contract_path": c_rel, "uat_path": u_rel, "question": "离线仅暂存还是立即生效？重连撤权如何处理？重复回调怎么收敛？"},
    )
    driver.answer("离线仅暂存；重连实时复核权限被撤则拒绝；重复回调按幂等键去重绝不重复退款")
    sync_req = driver.reply(
        "clarify",
        result={
            "outcome": "CLARIFIED",
            "contract_path": c_rel,
            "requires_specify_sync": True,
            "sync_targets": ["prototype", "uat", "delivery_obligations", "content_digests"],
        },
    )
    assert sync_req["request"]["step_id"].endswith("sync-after-clarify")
    driver.reply(
        "sync-after-clarify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": c_rel,
            "uat_path": u_rel,
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/002-offline-refund/v1/prototype.html",
        },
    )

    # First QA pass omits XDOM-001 (duplicate refund check) -> validate-stage03-qa-coverage blocks Gate 2!
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "confirmed_gate_id": g1_id,
                "independent_domains": domains,
                "coverage_items": _make_domain_coverage_items(
                    domains,
                    omit_rule="XDOM-001",
                    scope_ids=["SCOPE-001", "SCOPE-002", "SCOPE-003"],
                    obligation_ids=["OBL-001"],
                ),
            },
        },
    )
    repair = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert repair["type"] == "request" and repair["request"]["step_id"].endswith("repair-draft")

    # After repair, full 7-domain + 5 cross-domain coverage passes Gate 2!
    driver.reply(
        "repair-draft",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": c_rel,
            "uat_path": u_rel,
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/002-offline-refund/v1/prototype.html",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "confirmed_gate_id": g1_id,
                "independent_domains": domains,
                "coverage_items": _make_domain_coverage_items(
                    domains,
                    scope_ids=["SCOPE-001", "SCOPE-002", "SCOPE-003"],
                    obligation_ids=["OBL-001"],
                ),
                "critical_open_count": 0,
                "unresolved_conflicts": [],
            },
        },
    )
    g2 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "review-prototype"
    assert g2["gate"]["binding"]["qa_coverage_status"] == "VERIFIED"


# ---------------------------------------------------------------------------
# Scenario 3 (§5.3): Admin-only cross-page order export explicitly excluding payment
# ---------------------------------------------------------------------------


def test_scenario3_order_export_admin_only_excludes_payment_even_with_payment_repo_module(
    tmp_path: Path,
) -> None:
    """Repo contains a payment module, yet user explicitly excludes payment -> DOM-PAYMENT is
    NOT_APPLICABLE (zero payment rules/questions), while UI + Data + Auth + XDOM-004/005 pass."""
    core_install(tmp_path, source="issue91-pin")
    # Existing payment module in repo MUST NOT activate DOM-PAYMENT!
    pay_mod = tmp_path / "src" / "payments" / "billing.py"
    pay_mod.parent.mkdir(parents=True, exist_ok=True)
    pay_mod.write_text("def refund_charge(amount): return amount\n", encoding="utf-8")

    domains = ["DOM-WEB-UI", "DOM-DATA-STORAGE", "DOM-AUTH-PRIVACY"]
    scope_items = [
        {"scope_id": "SCOPE-001", "summary": "订单列表跨页导出", "source": "user_goal", "status": "INCLUDED", "domain_ids": domains},
        {"scope_id": "SCOPE-002", "summary": "仅管理员可导出", "source": "user_goal", "status": "INCLUDED", "domain_ids": ["DOM-AUTH-PRIVACY", "DOM-WEB-UI"]},
        {"scope_id": "SCOPE-003", "summary": "支付逻辑修改", "source": "user_goal", "status": "EXCLUDED"},
    ]
    obligations = [
        {
            "obligation_id": "OBL-001",
            "kind": "FEATURE",
            "summary": "Admin-only cross-page order export preserving active filters",
            "preconditions": [],
            "acceptance_criteria": ["Export matches active cross-page filter", "Non-admin export is rejected"],
            "verification_layers": ["UNIT", "INTEGRATION", "DELIVERABLE"],
            "target_refs": ["US1", "FR-001", "SC-001", "UAT-001", "export-btn"],
            "scope_refs": ["SCOPE-001", "SCOPE-002"],
            "domain_ids": domains,
            "status": "UNCONDITIONAL",
        }
    ]
    c_rel, u_rel, c_digest = _build_contract_with_domains(
        tmp_path,
        rel_dir="specs/003-order-export/v1",
        contract_id="order-export",
        title="Admin-Only Cross-Page Order Export",
        requirement_types=["FEATURE", "PROTOTYPE"],
        scope_included=["订单列表跨页导出", "仅管理员可导出"],
        scope_excluded=["支付逻辑修改"],
        scope_items=scope_items,
        obligations=obligations,
        applicable_domains=domains,
        excluded_domains=[("DOM-PAYMENT", "User explicitly declared no payment changes despite existing src/payments module.")],
        ui_anchors=["export-btn"],
        cross_domain_rule_ids=["XDOM-004", "XDOM-005"],
    )

    driver = UnifiedDriver(tmp_path, "给订单列表加跨页导出，只有管理员可导出，明确不改支付", auto_qa_coverage=False)
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "REQUIRED",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["FEATURE", "PROTOTYPE"],
            "matched_domains": domains,
            "scope_items": scope_items,
            "delivery_obligations": obligations,
            "requirement_summary": {
                "goal": "Admin-only cross-page order export",
                "scope_included": ["订单列表跨页导出", "仅管理员可导出"],
                "scope_excluded": ["支付逻辑修改"],
                "constraints": ["仅管理员可执行导出"],
                "expected_outcome": "跨页筛选一致导出且越权被拒",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    g1_id = driver.gates_by_step["confirm-requirements"]["gate_id"]
    driver.reply(
        "specify",
        result={"outcome": "DRAFT_READY", "contract_path": c_rel, "uat_path": u_rel, "prototype_applicability": "REQUIRED", "prototype_path": "specs/003-order-export/v1/prototype.html"},
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "confirmed_gate_id": g1_id,
                "independent_domains": domains,
                "coverage_items": _make_domain_coverage_items(
                    domains,
                    scope_ids=["SCOPE-001", "SCOPE-002", "SCOPE-003"],
                    obligation_ids=["OBL-001"],
                ),
                "critical_open_count": 0,
                "unresolved_conflicts": [],
            },
        },
    )
    g2 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "review-prototype"
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    qa_cov = state["step_results"]["validate-stage03-qa-coverage"]["output"]["data"]
    assert "DOM-PAYMENT" not in qa_cov["coverage_summary"]["domains"]


# ---------------------------------------------------------------------------
# Scenario 4 (§5.4): Fix login lockout defect + adjust new rule + refactor
# ---------------------------------------------------------------------------


def test_scenario4_bugfix_rule_change_and_refactor_separation(tmp_path: Path) -> None:
    """Mixing SPEC_CONFORMING new login lockout rule into BUG FIX scope blocks bug authorization
    and loops to bug-revise; separating F-001 (DEFECT) lets bug authorization advance cleanly
    without forcing Feature gates."""
    core_install(tmp_path, source="issue91-pin")
    bug_pkg_rel = "bugs/BUG-LOGIN-01/bug-package.json"
    bug_pkg_path = tmp_path / bug_pkg_rel

    # First triage erroneously mixes F-002 (SPEC_CONFORMING new rule) into FIX scope!
    _write_json(
        bug_pkg_path,
        {
            "bug_id": "BUG-LOGIN-01",
            "product_version": "1.0.0",
            "findings": ["F-001", "F-002"],
            "included": ["F-001", "F-002"],
            "finding_details": [
                {"finding_id": "F-001", "finding_nature": "DEFECT", "disposition": "FIX", "reproduction_evidence": "REPRODUCED"},
                {"finding_id": "F-002", "finding_nature": "SPEC_CONFORMING", "disposition": "FIX", "reproduction_evidence": "REPRODUCED"},
            ],
        },
    )

    driver = UnifiedDriver(tmp_path, "修复旧版登录锁定缺陷，顺带调整新规则并重构", auto_qa_coverage=False)
    driver.reply("classify-goal", result={"outcome": "BUG", "summary": "Triage login lockout defect first"})
    driver.reply("bug", result={"outcome": "FIX_REQUIRED", "bug_package": bug_pkg_rel, "findings": ["F-001", "F-002"]})
    # Even if QA mistakenly returns PASS, validate-bug-qa-coverage catches SPEC_CHANGE_IN_FIX_SCOPE and loops to bug-revise!
    revise = driver.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    assert revise["type"] == "request" and revise["request"]["step_id"].endswith("bug-revise")
    assert "SPEC_CHANGE_IN_FIX_SCOPE" in revise["request"]["args"]

    # bug-revise separates F-002 as CHANGE_REQUEST outside FIX scope -> advances cleanly to review-bug-triage!
    _write_json(
        bug_pkg_path,
        {
            "bug_id": "BUG-LOGIN-01",
            "product_version": "1.0.0",
            "findings": ["F-001"],
            "included": ["F-001"],
            "excluded": ["F-002"],
            "finding_details": [
                {"finding_id": "F-001", "finding_nature": "DEFECT", "disposition": "FIX", "reproduction_evidence": "REPRODUCED"},
                {"finding_id": "F-002", "finding_nature": "SPEC_CONFORMING", "disposition": "CHANGE_REQUEST", "reproduction_evidence": "REPRODUCED"},
            ],
        },
    )
    bug_digest = _sha256_file(bug_pkg_path)
    qa_bug_req = driver.reply("bug-revise", result={"outcome": "FIX_REQUIRED", "bug_package": bug_pkg_rel, "findings": ["F-001"]})
    assert qa_bug_req["type"] == "request" and "qa-bug-spec-review" in qa_bug_req["request"]["step_id"]
    import re as _re
    m_ctx = _re.search(r"scope_snapshot_digest=(sha256:[0-9a-f]{64})", qa_bug_req["request"]["args"])
    assert m_ctx, f"Expected scope_snapshot_digest exposed in qa-bug-spec-review args: {qa_bug_req['request']['args']}"
    bug_ctx_digest = m_ctx.group(1)
    gate = driver.reply(
        "qa-bug-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": bug_digest,
                "target_revision": "1.0.0",
                "scope_snapshot_digest": bug_ctx_digest,
                "independent_domains": [],
                "coverage_items": [
                    {
                        "item_id": "CHK-BUG-SCOPE-001",
                        "dimension": "confirmed_scope",
                        "scope_ref": "F-001",
                        "severity": "REQUIRED",
                        "applicability": "APPLICABLE",
                        "target_refs": ["F-001", bug_pkg_rel],
                        "basis": "Defect F-001 scoped strictly to regression fix while F-002 stays CHANGE_REQUEST.",
                        "conclusion": "PASS",
                    },
                    {
                        "item_id": "CHK-BUG-OBL-001",
                        "dimension": "delivery_obligations",
                        "scope_ref": "BUG-LOGIN-01",
                        "severity": "REQUIRED",
                        "applicability": "APPLICABLE",
                        "target_refs": ["BUG-LOGIN-01", "F-001"],
                        "basis": "Bug package BUG-LOGIN-01 isolates defect fix.",
                        "conclusion": "PASS",
                    },
                ],
                "critical_open_count": 0,
                "unresolved_conflicts": [],
            },
        },
    )
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-bug-triage"


# ---------------------------------------------------------------------------
# Scenario 5 (§5.5): Single-domain non-UI CLI JSON output (zero bloat)
# ---------------------------------------------------------------------------


def test_scenario5_cli_json_only_non_ui_zero_unrelated_questions(tmp_path: Path) -> None:
    """Single-domain DOM-CLI-SDK non-UI request passes directly with prototype=NOT_APPLICABLE,
    uat prototype_refs=[], zero HTML, and zero unrelated mandatory questions."""
    core_install(tmp_path, source="issue91-pin")
    scope_items = [
        {"scope_id": "SCOPE-001", "summary": "CLI 增加 --json 输出", "source": "user_goal", "status": "INCLUDED", "domain_ids": ["DOM-CLI-SDK"]},
    ]
    obligations = [
        {
            "obligation_id": "OBL-001",
            "kind": "FEATURE",
            "summary": "Emit deterministic JSON output and exit codes on CLI",
            "preconditions": [],
            "acceptance_criteria": ["Success/error payloads and exit codes match schema; default text output preserved"],
            "verification_layers": ["UNIT", "DELIVERABLE"],
            "target_refs": ["FR-001", "SC-001", "UAT-001"],
            "scope_refs": ["SCOPE-001"],
            "domain_ids": ["DOM-CLI-SDK"],
            "status": "UNCONDITIONAL",
        }
    ]
    c_rel, u_rel, c_digest = _build_contract_with_domains(
        tmp_path,
        rel_dir="specs/005-cli-json/v1",
        contract_id="cli-json",
        title="CLI JSON Output Mode",
        requirement_types=["FEATURE"],
        scope_included=["CLI 增加 --json 输出"],
        scope_excluded=["Web 仪表盘"],
        scope_items=scope_items,
        obligations=obligations,
        applicable_domains=["DOM-CLI-SDK"],
        stories=[],
        ui_anchors=None,
    )
    assert not (tmp_path / "specs/005-cli-json/v1/prototype.html").exists()

    driver = UnifiedDriver(tmp_path, "仅给现有 CLI 增加 JSON 输出", auto_qa_coverage=False)
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["FEATURE"],
            "matched_domains": ["DOM-CLI-SDK"],
            "scope_items": scope_items,
            "delivery_obligations": obligations,
            "requirement_summary": {
                "goal": "Add --json output mode to existing CLI",
                "scope_included": ["CLI 增加 --json 输出"],
                "scope_excluded": ["Web 仪表盘"],
                "constraints": ["Preserve existing text output compatibility"],
                "expected_outcome": "Valid JSON stdout and exit codes",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    g1_id = driver.gates_by_step["confirm-requirements"]["gate_id"]
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": c_rel,
            "uat_path": u_rel,
            "prototype_applicability": "NOT_APPLICABLE",
            "prototype_reason": "CLI-only JSON output without UI changes.",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "confirmed_gate_id": g1_id,
                "independent_domains": ["DOM-CLI-SDK"],
                "coverage_items": _make_domain_coverage_items(["DOM-CLI-SDK"]),
                "critical_open_count": 0,
                "unresolved_conflicts": [],
            },
        },
    )
    g2 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "review-spec-summary"
    assert "clarify-goal-questions" not in {r["step_id"] for r in driver.dispatched_requests()}


# ---------------------------------------------------------------------------
# Workflow resilience: QA BLOCKED, budget exhaustion, scope change, pause/resume, read-only
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("blocked_step", ["qa-checklist-design", "qa-checklist-record"])
def test_stage03_qa_checklist_blocked_never_opens_gate2(tmp_path: Path, blocked_step: str) -> None:
    """If qa-checklist-design or qa-checklist-record returns BLOCKED, Gate 2 MUST NOT open."""
    core_install(tmp_path, source="issue91-pin")
    dst = tmp_path / "specs" / "001-api-health" / "v1"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REF_API_HEALTH, dst)

    driver = UnifiedDriver(tmp_path, "Check checklist BLOCKED admission guard", auto_qa_coverage=False)
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "requirement_summary": {
                "goal": "JSON health CLI output",
                "scope_included": ["JSON health CLI output"],
                "scope_excluded": ["Visual dashboard"],
                "constraints": [],
                "expected_outcome": "JSON health output",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": "specs/001-api-health/v1/contract.json",
            "uat_path": "specs/001-api-health/v1/uat.json",
            "prototype_applicability": "NOT_APPLICABLE",
            "prototype_reason": "CLI only",
        },
    )
    if blocked_step == "qa-checklist-design":
        end = driver.reply("qa-checklist-design", result={"outcome": "BLOCKED", "blockers": ["Template resolution failed"]})
        assert end["type"] == "done" and end["status"] == "completed"
        assert "qa-spec-review" not in {r["step_id"] for r in driver.dispatched_requests()}
    else:
        driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
        driver.reply("qa-spec-review", result={"outcome": "PASS"})
        end = driver.reply("qa-checklist-record", result={"outcome": "BLOCKED", "blockers": ["Checklist write failed"]})
        assert end["type"] == "done" and end["status"] == "completed"
    assert "review-spec-summary" not in driver.gates_by_step
    assert "review-prototype" not in driver.gates_by_step


def test_p1_1_workflow_rejects_new_legacy_shaped_draft_and_specialist_without_qa_report(
    tmp_path: Path,
) -> None:
    """PR #94 P1-1 workflow negative test: new legacy-shaped DRAFT contract (zero domain fields)
    and legacy-shaped Specialist package (research/refactor/bug) with bare QA PASS cannot reach
    Gate 2 or specialist authorization gates."""
    core_install(tmp_path, source="issue91-pin")
    # Copy stock 001-api-health DRAFT (zero domain_rules_version / domain_assessments)
    dst = tmp_path / "specs" / "001-api-health" / "v1"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        REPO_ROOT / "tests" / "fixtures" / "contracts" / "reference_product" / "specs" / "001-api-health" / "v1",
        dst,
    )
    c_rel = "specs/001-api-health/v1/contract.json"
    u_rel = "specs/001-api-health/v1/uat.json"

    # 1. Stage 03 new DRAFT lacking domain fields + bare QA PASS -> blocked, routes to repair-draft!
    d_spec = UnifiedDriver(tmp_path, "JSON health CLI output", auto_qa_coverage=False)
    d_spec.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "requirement_summary": {
                "goal": "JSON health CLI output",
                "scope_included": ["JSON health CLI output"],
                "scope_excluded": ["Visual dashboard"],
                "constraints": ["Exit code 0 on healthy status"],
                "expected_outcome": "Valid JSON",
                "open_items": [],
            },
        },
    )
    d_spec.answer("confirm-requirements")
    d_spec.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": c_rel,
            "uat_path": u_rel,
            "prototype_applicability": "NOT_APPLICABLE",
            "prototype_reason": "Pure JSON CLI",
        },
    )
    d_spec.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    d_spec.reply("qa-spec-review", result={"outcome": "PASS"})
    blocked = d_spec.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert blocked["type"] == "request" and blocked["request"]["step_id"].endswith("repair-draft")
    assert "MISSING_DOMAIN_COVERAGE_EVIDENCE" in blocked["request"]["args"]
    assert "review-spec-summary" not in d_spec.gates_by_step

    # 2. Legacy-shaped Specialist REFACTOR package with bare QA PASS -> blocked, routes to refactor-revise!
    ref_pkg_rel = "refactors/REF-LEGACY/v1/work-package.json"
    _write_json(
        tmp_path / ref_pkg_rel,
        {
            "refactor_id": "REF-LEGACY",
            "revision": "v1",
            "refactor_type": "RESPONSIBILITY",
            "included": ["REF-LEGACY"],
            "behavior_baseline": "Existing output preserved",
            "target_baseline": "Cleaner module split",
            "baseline_records": [
                {"kind": "BEHAVIOR_BASELINE", "status": "PASSED", "evidence": c_rel},
                {"kind": "REFACTOR_TARGET_CHECK", "status": "PASSED", "evidence": c_rel},
            ],
            "targets": [{"target_id": "TGT-1", "metric": "coupling"}],
        },
    )
    d_ref = UnifiedDriver(tmp_path, "Legacy-shaped refactor package", auto_qa_coverage=False)
    d_ref.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})
    d_ref.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-LEGACY", "work_package": ref_pkg_rel})
    d_ref.reply("qa-refactor-checklist-design", result={"outcome": "CHECKLIST_READY"})
    d_ref.reply("qa-refactor-review", result={"outcome": "PASS"})
    ref_blocked = d_ref.reply("qa-refactor-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert ref_blocked["type"] == "request" and ref_blocked["request"]["step_id"].endswith("refactor-revise")
    assert "MISSING_DOMAIN_COVERAGE_EVIDENCE" in ref_blocked["request"]["args"]
    assert "review-refactor-plan" not in d_ref.gates_by_step


def test_p1_3_workflow_rejects_omitted_gate1_id_after_gate1_change_on_identical_contract_bytes(
    tmp_path: Path,
) -> None:
    """PR #94 P1-3 workflow negative test: changing Gate 1 while contract.json bytes remain
    identical must reject a QA report that omits confirmed_gate_id (cannot reuse prior QA)."""
    core_install(tmp_path, source="issue91-pin")
    c_rel, u_rel, c_digest = _build_contract_with_domains(
        tmp_path,
        rel_dir="specs/010-gate-omitted/v1",
        contract_id="gate-omitted",
        title="CLI JSON Output",
        requirement_types=["FEATURE"],
        scope_included=["CLI JSON output"],
        scope_excluded=["GUI"],
        scope_items=[{"scope_id": "SCOPE-001", "summary": "CLI JSON output", "source": "user_goal", "status": "INCLUDED", "domain_ids": ["DOM-CLI-SDK"]}],
        obligations=[
            {
                "obligation_id": "OBL-001",
                "kind": "FEATURE",
                "summary": "CLI JSON output",
                "preconditions": [],
                "acceptance_criteria": ["Valid JSON output"],
                "verification_layers": ["UNIT"],
                "target_refs": ["FR-001", "SC-001", "UAT-001"],
                "scope_refs": ["SCOPE-001"],
                "domain_ids": ["DOM-CLI-SDK"],
                "status": "UNCONDITIONAL",
            }
        ],
        applicable_domains=["DOM-CLI-SDK"],
        excluded_domains=[],
    )
    driver = UnifiedDriver(tmp_path, "CLI JSON output", auto_qa_coverage=False)
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["FEATURE"],
            "matched_domains": ["DOM-CLI-SDK"],
            "requirement_summary": {
                "goal": "CLI JSON output",
                "scope_included": ["CLI JSON output"],
                "scope_excluded": ["GUI"],
                "constraints": [],
                "expected_outcome": "Valid JSON",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    old_g1 = driver.gates_by_step["confirm-requirements"]["gate_id"]
    driver.reply("specify", result={"outcome": "DRAFT_READY", "contract_path": c_rel, "uat_path": u_rel, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "CLI"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "confirmed_gate_id": old_g1,
                "independent_domains": ["DOM-CLI-SDK"],
                "coverage_items": _make_domain_coverage_items(["DOM-CLI-SDK"]),
            },
        },
    )
    assert driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})["gate"]["step_id"] == "review-spec-summary"

    # Re-confirm Gate 1 with a new gate_id while contract.json bytes stay identical!
    driver.answer("return-to-requirements")
    driver.answer("Reconfirm CLI JSON output")
    driver.reply(
        "revise-requirements-summary",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["FEATURE"],
            "matched_domains": ["DOM-CLI-SDK"],
            "requirement_summary": {
                "goal": "CLI JSON output",
                "scope_included": ["CLI JSON output"],
                "scope_excluded": ["GUI"],
                "constraints": [],
                "expected_outcome": "Valid JSON",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    new_g1 = driver.gates_by_step["confirm-requirements"]["gate_id"]
    assert new_g1 != old_g1
    driver.reply("specify", result={"outcome": "DRAFT_READY", "contract_path": c_rel, "uat_path": u_rel, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "CLI"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    # QA tries to reuse prior review by omitting confirmed_gate_id -> MUST BE BLOCKED!
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "independent_domains": ["DOM-CLI-SDK"],
                "coverage_items": _make_domain_coverage_items(["DOM-CLI-SDK"]),
            },
        },
    )
    omitted_blocked = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert omitted_blocked["type"] == "request" and omitted_blocked["request"]["step_id"].endswith("repair-draft")
    assert "MISSING_QA_GATE_BINDING" in omitted_blocked["request"]["args"]


def test_clarification_budget_exhaustion_fails_and_readonly_paths_untouched(tmp_path: Path) -> None:
    """Exhausting clarify-goal-loop max_iterations with unresolved NEEDS_CLARIFICATION MUST fail
    (never default-pass), and Stage 01 CLASSIFY/CLARIFY leave project files byte-identical."""
    core_install(tmp_path, source="issue91-pin")
    sentinel = tmp_path / "src" / "app.py"
    sentinel.parent.mkdir(parents=True, exist_ok=True)
    sentinel_bytes = b"def main():\n    return 0\n"
    sentinel.write_bytes(sentinel_bytes)

    driver = UnifiedDriver(tmp_path, "Ambiguous request that stays unresolved", auto_qa_coverage=False)
    driver.reply("classify-goal", result={"outcome": "NEEDS_CLARIFICATION", "question": "Which scope?"})
    for idx in range(4):
        driver.reply("clarify-goal-questions", result={"outcome": "NEEDS_CLARIFICATION", "question": f"Round {idx + 1}?"})
        driver.answer(f"Still undecided round {idx + 1}")
        nxt = driver.reply("reclassify-goal", result={"outcome": "NEEDS_CLARIFICATION", "question": f"Need more detail {idx + 1}"})
    # Exhausting clarification budget MUST fail/halt the loop — NEVER default-pass or open Gate 1/2!
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    assert nxt["type"] in {"done", "resume"}
    assert state["status"] == "failed"
    assert "confirm-requirements" not in driver.gates_by_step
    assert "specify" not in {r["step_id"] for r in driver.dispatched_requests()}
    assert sentinel.read_bytes() == sentinel_bytes


@pytest.mark.parametrize("branch", ["RESEARCH", "REFACTOR"])
def test_specialist_qa_checklist_blocked_never_opens_authorization_gate(
    tmp_path: Path, branch: str
) -> None:
    """In Research and Refactor QA loops, checklist DESIGN BLOCKED must block authorization."""
    core_install(tmp_path, source="issue91-pin")
    driver = UnifiedDriver(tmp_path, f"Specialist {branch} checklist BLOCKED check", auto_qa_coverage=False)
    driver.reply("classify-goal", result={"outcome": branch})
    if branch == "RESEARCH":
        driver.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": "tests/explore/EXP-001-x"})
        end = driver.reply("qa-research-checklist-design", result={"outcome": "BLOCKED", "blockers": ["Template error"]})
        assert "authorize-research-delivery" not in driver.gates_by_step
        assert "qa-research-spec-review" not in {r["step_id"] for r in driver.dispatched_requests()}
    else:
        driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001"})
        end = driver.reply("qa-refactor-checklist-design", result={"outcome": "BLOCKED", "blockers": ["Template error"]})
        assert "review-refactor-plan" not in driver.gates_by_step
        assert "qa-refactor-review" not in {r["step_id"] for r in driver.dispatched_requests()}
    assert end["type"] == "done" and end["status"] == "completed"


def test_scope_change_recalculation_invalidates_stale_gate1_qa_and_pause_resume(tmp_path: Path) -> None:
    """Returning from Gate 2 to Gate 1 creates a new confirmed_gate_id; a fresh engine instance
    (pause/resume) rejects any QA report still citing the old Gate 1 ID until freshly re-reviewed."""
    core_install(tmp_path, source="issue91-pin")
    c_rel, u_rel, c_digest = _build_contract_with_domains(
        tmp_path,
        rel_dir="specs/006-recalc/v1",
        contract_id="recalc-cli",
        title="CLI Output Scope Change",
        requirement_types=["FEATURE"],
        scope_included=["CLI JSON output"],
        scope_excluded=["GUI"],
        scope_items=[{"scope_id": "SCOPE-001", "summary": "CLI JSON output", "source": "user_goal", "status": "INCLUDED", "domain_ids": ["DOM-CLI-SDK"]}],
        obligations=[
            {
                "obligation_id": "OBL-001",
                "kind": "FEATURE",
                "summary": "CLI JSON output",
                "preconditions": [],
                "acceptance_criteria": ["JSON schema valid"],
                "verification_layers": ["UNIT"],
                "target_refs": ["FR-001", "SC-001", "UAT-001"],
                "scope_refs": ["SCOPE-001"],
                "domain_ids": ["DOM-CLI-SDK"],
                "status": "UNCONDITIONAL",
            }
        ],
        applicable_domains=["DOM-CLI-SDK"],
        stories=[],
    )

    driver = UnifiedDriver(tmp_path, "CLI JSON output", auto_qa_coverage=False)
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["FEATURE"],
            "matched_domains": ["DOM-CLI-SDK"],
            "requirement_summary": {
                "goal": "CLI JSON output",
                "scope_included": ["CLI JSON output"],
                "scope_excluded": ["GUI"],
                "constraints": [],
                "expected_outcome": "Valid JSON output",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    old_g1_id = driver.gates_by_step["confirm-requirements"]["gate_id"]
    driver.reply("specify", result={"outcome": "DRAFT_READY", "contract_path": c_rel, "uat_path": u_rel, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "CLI"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "confirmed_gate_id": old_g1_id,
                "independent_domains": ["DOM-CLI-SDK"],
                "coverage_items": _make_domain_coverage_items(["DOM-CLI-SDK"]),
            },
        },
    )
    g2_first = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2_first["gate"]["step_id"] == "review-spec-summary"

    # Human returns to requirements to revise scope (triggers pause/resume with fresh engine inside driver.engine())
    driver.answer("return-to-requirements")
    driver.answer("Keep CLI JSON output and tighten exit code contract")
    driver.reply(
        "revise-requirements-summary",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["FEATURE"],
            "matched_domains": ["DOM-CLI-SDK"],
            "requirement_summary": {
                "goal": "CLI JSON output with strict exit codes",
                "scope_included": ["CLI JSON output"],
                "scope_excluded": ["GUI"],
                "constraints": ["Non-zero exit code on errors"],
                "expected_outcome": "Valid JSON output and exit codes",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    new_g1_id = driver.gates_by_step["confirm-requirements"]["gate_id"]
    assert new_g1_id != old_g1_id

    driver.reply("specify", result={"outcome": "DRAFT_READY", "contract_path": c_rel, "uat_path": u_rel, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "CLI"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    # Stale QA citing old_g1_id MUST be rejected by validate-stage03-qa-coverage -> routes to repair-draft!
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "confirmed_gate_id": old_g1_id,
                "independent_domains": ["DOM-CLI-SDK"],
                "coverage_items": _make_domain_coverage_items(["DOM-CLI-SDK"]),
            },
        },
    )
    stale_blocked = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert stale_blocked["type"] == "request" and stale_blocked["request"]["step_id"].endswith("repair-draft")
    assert "STALE_QA_REVIEW" in stale_blocked["request"]["args"]

    # Fresh QA bound to new_g1_id passes cleanly!
    driver.reply("repair-draft", result={"outcome": "DRAFT_READY", "contract_path": c_rel, "uat_path": u_rel, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "CLI"})
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply(
        "qa-spec-review",
        result={
            "outcome": "PASS",
            "qa_coverage_report": {
                "rules_version": "1.0.0",
                "target_digest": c_digest,
                "target_revision": "v1",
                "confirmed_gate_id": new_g1_id,
                "independent_domains": ["DOM-CLI-SDK"],
                "coverage_items": _make_domain_coverage_items(["DOM-CLI-SDK"]),
            },
        },
    )
    g2_fresh = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2_fresh["type"] == "gate" and g2_fresh["gate"]["step_id"] == "review-spec-summary"


def test_qa_checklist_design_blocked_on_iteration2_does_not_leak_stale_review_recorded(
    tmp_path: Path,
) -> None:
    """Live Codex sampling regression: when iteration 1 completes qa-checklist-record
    (REVIEW_RECORDED after CRITICAL_ISSUES -> repair-draft) and iteration 2 hits
    qa-checklist-design BLOCKED, verify-sdd-outcome must settle cleanly as BLOCKED
    instead of failing on stale REVIEW_RECORDED."""
    core_install(tmp_path, source="issue91-pin")
    c_rel, u_rel, _ = _build_contract_with_domains(
        tmp_path,
        rel_dir="specs/009-iter2-blocked/v1",
        contract_id="iter2-blocked",
        title="Iter 2 Blocked",
        requirement_types=["FEATURE"],
        scope_included=["CLI JSON output"],
        scope_excluded=["GUI"],
        scope_items=[{"scope_id": "SCOPE-001", "summary": "CLI JSON output", "source": "user_goal", "status": "INCLUDED", "domain_ids": ["DOM-CLI-SDK"]}],
        obligations=[
            {
                "obligation_id": "OBL-001",
                "kind": "FEATURE",
                "summary": "CLI JSON output",
                "preconditions": [],
                "acceptance_criteria": ["Outputs valid JSON"],
                "verification_layers": ["UNIT"],
                "target_refs": ["FR-001", "SC-001", "UAT-001"],
                "scope_refs": ["SCOPE-001"],
                "domain_ids": ["DOM-CLI-SDK"],
                "status": "UNCONDITIONAL",
            }
        ],
        applicable_domains=["DOM-CLI-SDK"],
        excluded_domains=[],
    )

    driver = UnifiedDriver(tmp_path, "Add --json flag to CLI", auto_qa_coverage=False)
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "domain_rules_version": "1.0.0",
            "requirement_types": ["FEATURE"],
            "matched_domains": ["DOM-CLI-SDK"],
            "requirement_summary": {
                "goal": "CLI JSON output",
                "scope_included": ["CLI JSON output"],
                "scope_excluded": ["GUI"],
                "constraints": [],
                "expected_outcome": "Valid JSON",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    driver.reply("specify", result={"outcome": "DRAFT_READY", "contract_path": c_rel, "uat_path": u_rel, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "CLI"})
    # Iteration 1: QA flags CRITICAL_ISSUES and records REVIEW_RECORDED -> repair-draft
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "CRITICAL_ISSUES", "summary": "Omitted DOM-CLI-SDK", "gap_fingerprint": "omit-cli"})
    driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    driver.reply("repair-draft", result={"outcome": "DRAFT_READY", "contract_path": c_rel, "uat_path": u_rel, "prototype_applicability": "NOT_APPLICABLE", "prototype_reason": "CLI"})
    # Iteration 2: qa-checklist-design returns BLOCKED -> Gate 2 blocked, workflow settles cleanly!
    done = driver.reply("qa-checklist-design", result={"outcome": "BLOCKED", "summary": "Sandbox denied checklist write"})
    assert done["type"] == "done"
    assert done["status"] == "completed"
    assert "review-spec-summary" not in driver.gates_by_step
    assert "review-prototype" not in driver.gates_by_step
