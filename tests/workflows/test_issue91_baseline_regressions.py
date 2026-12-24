"""Issue #91 Section 1 P1/P2 baseline regression tests.

Created BEFORE implementing Issue #91 fixes to provide reproducible before-fix
failure evidence against baseline ``8d28fc0`` and after-fix pass verification.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from copy import deepcopy
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "python"
REF_API_HEALTH = REPO_ROOT / "tests" / "fixtures" / "contracts" / "reference_product" / "specs" / "001-api-health" / "v1"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import contract_check as cc  # noqa: E402
from specify_cli.core.data_contracts import update_artifact  # noqa: E402
from specify_cli.core.install import core_install  # noqa: E402
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver  # noqa: E402


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _install_api_health(project: Path) -> tuple[str, str]:
    dst = project / "specs" / "001-api-health" / "v1"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REF_API_HEALTH, dst)
    return "specs/001-api-health/v1/contract.json", "specs/001-api-health/v1/uat.json"


# ---------------------------------------------------------------------------
# P1-1: Clarification context must propagate to ALL applicable branches
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("target_branch", ["RESEARCH", "REFACTOR", "BUG"])
def test_p1_clarification_context_propagates_to_specialist_branches(
    tmp_path: Path, target_branch: str
) -> None:
    """After NEEDS_CLARIFICATION -> clarify-goal-gate -> reclassify-goal,
    RESEARCH, REFACTOR, and BUG first requests must receive the latest scope,
    exclusions, version basis, and confirmed human answers."""
    core_install(tmp_path, source="issue91-pin")
    driver = UnifiedDriver(tmp_path, "Initial ambiguous request", auto_qa_coverage=False)

    driver.reply("classify-goal", result={"outcome": "NEEDS_CLARIFICATION", "question": "Clarify scope?"})
    driver.reply(
        "clarify-goal-questions",
        result={"outcome": "NEEDS_CLARIFICATION", "question": "What exact scope, exclusions, and baseline apply?"},
    )
    driver.answer("UNIQUE-SCOPE-91: support offline sync; exclude billing; baseline v1.2")

    next_act = driver.reply(
        "reclassify-goal",
        result={
            "outcome": target_branch,
            "summary": "Clarified specialist request",
            "requirement_summary": {
                "background": "Clarified goal context",
                "goal": "Execute clarified specialist scope",
                "current_problem": "Needs targeted work",
                "scope_included": ["UNIQUE-SCOPE-91: offline sync"],
                "scope_excluded": ["EXCLUDED-BILLING-91"],
                "constraints": ["Preserve existing API"],
                "expected_outcome": "Deliver clarified scope only",
                "open_items": [],
                "version_basis": "v1.2",
            },
        },
    )
    assert next_act["type"] == "request"
    args_text = next_act["request"]["args"]
    assert "UNIQUE-SCOPE-91" in args_text, f"{target_branch} dropped clarified scope: {args_text}"
    assert "EXCLUDED-BILLING-91" in args_text, f"{target_branch} dropped clarified exclusions: {args_text}"
    assert "v1.2" in args_text, f"{target_branch} dropped version_basis: {args_text}"


# ---------------------------------------------------------------------------
# P1-2: Combined obligations omission must block freeze even with QA PASS
# ---------------------------------------------------------------------------


def test_p1_combined_obligations_omission_blocks_freeze_even_with_qa_pass(tmp_path: Path) -> None:
    """Confirming Research + Runnable Demo + JSON health check while delivering only
    001-api-health/v1 must report the 2 omitted items and block Gate 2 even if QA returns PASS."""
    core_install(tmp_path, source="issue91-pin")
    contract_rel, uat_rel = _install_api_health(tmp_path)

    driver = UnifiedDriver(tmp_path, "调研本地检索、交付可运行 Demo，并提供 JSON 健康检查", auto_qa_coverage=False)
    g1 = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": True,
            "prototype_applicability": "NOT_APPLICABLE",
            "requirement_types": ["RESEARCH", "DEMO", "FEATURE"],
            "delivery_obligations": [
                {
                    "obligation_id": "OBL-001",
                    "kind": "RESEARCH",
                    "summary": "调研本地检索方案与可行性",
                    "status": "UNCONDITIONAL",
                },
                {
                    "obligation_id": "OBL-002",
                    "kind": "DEMO",
                    "summary": "交付可运行 Demo",
                    "status": "UNCONDITIONAL",
                },
                {
                    "obligation_id": "OBL-003",
                    "kind": "FEATURE",
                    "summary": "Deliver JSON CLI status endpoint.",
                    "status": "UNCONDITIONAL",
                },
            ],
            "requirement_summary": {
                "background": "Need local search research, runnable demo, and JSON health CLI.",
                "goal": "Deliver research, runnable demo, and JSON health CLI.",
                "current_problem": "None of the three deliverables exist yet.",
                "scope_included": [
                    "调研本地检索",
                    "可运行 Demo",
                    "JSON health CLI output",
                ],
                "scope_excluded": ["Visual dashboard"],
                "constraints": ["Exit code 0 on healthy status"],
                "expected_outcome": "All three confirmed items covered.",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    assert g1["type"] == "gate" and g1["gate"]["step_id"] == "confirm-requirements"
    driver.answer("confirm-requirements")

    # Analyst mistakenly delivers ONLY the 3rd item (001-api-health/v1)
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "prototype_applicability": "NOT_APPLICABLE",
            "prototype_reason": "Pure JSON CLI diagnostic command.",
            "summary": "Delivered JSON health check only",
        },
    )
    # Even if QA mistakenly returns PASS, deterministic Stage 03 check must catch the 2 missing items
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    after_qa = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})

    # Must NOT advance to review-spec-summary gate; must route to repair-draft
    assert after_qa["type"] == "request", f"Expected repair-draft request, got {after_qa}"
    assert after_qa["request"]["step_id"].endswith("repair-draft"), after_qa

    # Verify validate-draft-contract reported the exact 2 missing items
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    val_out = state["step_results"]["validate-draft-contract"]["output"]["data"]
    assert val_out["outcome"] == "GAPS_FOUND", val_out
    details = val_out.get("details") or []
    detail_text = json.dumps(details, ensure_ascii=False)
    assert "调研本地检索" in detail_text
    assert "可运行 Demo" in detail_text
    assert "JSON health CLI output" not in {
        d.get("missing") for d in details if d.get("code") == "MISSING_CONFIRMED_SCOPE"
    }


# ---------------------------------------------------------------------------
# P1-3: Clarify write boundary preserved + Engine schedules Specify sync
# ---------------------------------------------------------------------------


def test_p1_clarify_write_boundary_preserved_and_engine_schedules_specify_sync(tmp_path: Path) -> None:
    """Clarify must remain forbidden from writing uat.json or prototype/obligations/digests,
    clarify.md must not instruct direct writes to those artifacts, and Engine must schedule
    speckit.specify(AUTHOR) sync after clarify flags sync needed."""
    core_install(tmp_path, source="issue91-pin")
    contract_rel, uat_rel = _install_api_health(tmp_path)

    # 1. Write boundary enforcement stays intact
    uat_res = update_artifact(
        tmp_path,
        artifact_kind="uat",
        rel_path=uat_rel,
        actor="speckit.clarify",
        role="sdd-analyst",
        mode="CLARIFY",
        expected_digest=_sha256_file(tmp_path / uat_rel),
        patch={"remove_scenarios": ["UAT-001"]},
    )
    assert uat_res["valid"] is False
    assert "UAT_EXPECTATION_WRITE_VIOLATION" in {v["code"] for v in uat_res["violations"]}

    contract_res = update_artifact(
        tmp_path,
        artifact_kind="contract",
        rel_path=contract_rel,
        actor="speckit.clarify",
        role="sdd-analyst",
        mode="CLARIFY",
        expected_digest=_sha256_file(tmp_path / contract_rel),
        patch={"content_digests": {uat_rel: _sha256_file(tmp_path / uat_rel)}},
    )
    assert contract_res["valid"] is False
    assert "FIELD_OWNERSHIP_VIOLATION" in {v["code"] for v in contract_res["violations"]}

    # 2. clarify.md must not instruct Clarify to directly write prototype.html, uat.json, or content_digests
    clarify_md = (REPO_ROOT / "templates" / "commands" / "clarify.md").read_text(encoding="utf-8")
    assert "Update `uat.json` via controlled atomic update" not in clarify_md
    assert "before updating `prototype.html`" not in clarify_md
    assert 'refresh `contract.json.content_digests["uat.json"]`' not in clarify_md

    # 3. Workflow Engine must schedule speckit.specify(AUTHOR) sync before QA review
    driver = UnifiedDriver(tmp_path, "Clarify then sync prototype and UAT", auto_qa_coverage=False)
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "requirement_summary": {
                "background": "Clarify sync test",
                "goal": "JSON CLI health output",
                "current_problem": "Needs clarification",
                "scope_included": ["JSON health CLI output"],
                "scope_excluded": ["Visual dashboard"],
                "constraints": ["Exit code 0 on healthy status"],
                "expected_outcome": "Synced contract and UAT",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    driver.answer("confirm-requirements")
    driver.reply(
        "specify",
        result={
            "outcome": "NEEDS_CLARIFICATION",
            "contract_path": contract_rel,
            "uat_path": uat_rel,
            "question": "Should error payload include diagnostic code?",
        },
    )
    driver.answer("Yes, include numeric error_code in JSON output and UAT")
    after_clarify = driver.reply(
        "clarify",
        result={
            "outcome": "CLARIFIED",
            "contract_path": contract_rel,
            "requires_specify_sync": True,
            "sync_targets": ["uat", "delivery_obligations", "content_digests"],
            "summary": "Recorded clarification in contract.json; UAT and digests need Specify sync.",
        },
    )
    assert after_clarify["type"] == "request"
    assert after_clarify["request"]["operation"] == "speckit.specify", (
        f"Expected Engine to schedule speckit.specify(AUTHOR) sync after clarify, got {after_clarify['request']}"
    )
    assert after_clarify["request"]["mode"] == "AUTHOR"


# ---------------------------------------------------------------------------
# P1-4: 6+ deterministic coverage & consistency validation gaps on 001-api-health/v1
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case_name", "expected_code", "expected_path_part"),
    [
        ("dangling_obligation_ref", "DANGLING_REFERENCE", "delivery_obligations"),
        ("dangling_clarification_ref", "DANGLING_REFERENCE", "clarifications"),
        ("uncovered_visible_story", "UNCOVERED_USER_STORY", "stories"),
        ("conditional_empty_preconditions", "EMPTY_CONDITIONAL_PRECONDITIONS", "preconditions"),
        ("critical_permission_open_item", "UNRESOLVED_OPEN_ITEM", "open_items"),
        ("prototype_type_non_ui_conflict", "PROTOTYPE_APPLICABILITY_CONFLICT", "prototype"),
        ("feature_without_uat", "MISSING_FEATURE_UAT", "uat"),
    ],
)
def test_p1_stage03_validation_catches_each_coverage_gap_independently(
    tmp_path: Path, case_name: str, expected_code: str, expected_path_part: str
) -> None:
    """Each of the Stage 03 structural/coverage defects must fail independently with
    error code, target ID, field path, missing detail, and repair owner."""
    core_install(tmp_path, source="issue91-pin")
    contract_rel, uat_rel = _install_api_health(tmp_path)
    contract_path = tmp_path / contract_rel
    doc = json.loads(contract_path.read_text(encoding="utf-8"))

    if case_name == "dangling_obligation_ref":
        doc["delivery_obligations"][0]["target_refs"].append("FR-999")
    elif case_name == "dangling_clarification_ref":
        doc["clarifications"] = [
            {
                "session_date": "2026-12-24",
                "question": "Which field holds status?",
                "answer": "status",
                "target_refs": ["FR-999"],
            }
        ]
    elif case_name == "uncovered_visible_story":
        doc["stories"] = [
            {
                "story_id": "US1",
                "title": "Operator inspects verbose diagnostic report",
                "priority": "P1",
                "narrative": "As an operator I see verbose diagnostic details on screen.",
            }
        ]
    elif case_name == "conditional_empty_preconditions":
        doc["delivery_obligations"][0]["status"] = "CONDITIONAL"
        doc["delivery_obligations"][0]["preconditions"] = []
    elif case_name == "critical_permission_open_item":
        doc["summary"]["open_items"] = ["Who is allowed to view sensitive diagnostic tokens?"]
    elif case_name == "prototype_type_non_ui_conflict":
        doc["requirement_types"] = ["FEATURE", "PROTOTYPE"]
    elif case_name == "feature_without_uat":
        doc["uat"] = {"applicability": "NOT_APPLICABLE", "reason": "Trying to remove Feature UAT"}
        doc["content_digests"] = {}

    contract_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    res = cc.validate_contract_check(
        tmp_path,
        inputs={
            "contract_path": contract_rel,
            "uat_path": "" if case_name == "feature_without_uat" else uat_rel,
            "strict": False,
        },
    )
    assert res["outcome"] == "GAPS_FOUND", f"{case_name} unexpectedly passed: {res}"
    details = res.get("details") or []
    matching = [d for d in details if d.get("code") == expected_code]
    assert matching, f"{case_name}: expected {expected_code}, got {details}"
    first = matching[0]
    assert expected_path_part in first.get("path", ""), first
    assert first.get("target_id"), f"Missing target_id in violation: {first}"
    assert first.get("missing"), f"Missing gap detail in violation: {first}"
    assert first.get("repair_owner"), f"Missing repair_owner in violation: {first}"


# ---------------------------------------------------------------------------
# P2-5: Template, Command, Workflow, and Schema alignment
# ---------------------------------------------------------------------------


def test_p2_templates_commands_and_schema_mapping_are_consistent(tmp_path: Path) -> None:
    """Clarify date->session_date, Specify non-UI omitted prototype fields,
    spec-template.json schema validity, and summary.version_basis + obligation_id mapping."""
    core_install(tmp_path, source="issue91-pin")

    # 1. clarify.md must use session_date (not date:)
    clarify_md = (REPO_ROOT / "templates" / "commands" / "clarify.md").read_text(encoding="utf-8")
    assert '{date: "YYYY-MM-DD"' not in clarify_md
    assert "session_date" in clarify_md

    # 2. specify.md must omit forbidden non-UI prototype fields instead of setting path: null / anchors: []
    specify_md = (REPO_ROOT / "templates" / "commands" / "specify.md").read_text(encoding="utf-8")
    assert "prototype.path: null" not in specify_md
    assert "prototype.anchors: []" not in specify_md

    # 3. spec-template.json keeps PENDING applicability until Specify resolves it, with zero forbidden path/anchors
    spec_tpl = json.loads((REPO_ROOT / "templates" / "spec-template.json").read_text(encoding="utf-8"))
    assert spec_tpl["prototype"] == {"applicability": "PENDING"}
    assert "path" not in spec_tpl["prototype"] and "anchors" not in spec_tpl["prototype"]

    # 4. Copying requirement_summary with version_basis into contract.json.summary validates cleanly
    contract_rel, uat_rel = _install_api_health(tmp_path)
    doc = json.loads((tmp_path / contract_rel).read_text(encoding="utf-8"))
    with_vb = deepcopy(doc)
    with_vb["summary"]["version_basis"] = "v1"
    ok = cc.validate_contract(tmp_path, with_vb, contract_path=contract_rel)
    assert ok["valid"] is True, ok

    # Negative: mismatched version_basis (e.g. v9 on v1 contract) must fail
    bad_vb = deepcopy(doc)
    bad_vb["summary"]["version_basis"] = "v9"
    bad = cc.validate_contract(tmp_path, bad_vb, contract_path=contract_rel)
    assert bad["valid"] is False
    assert "VERSION_BASIS_MISMATCH" in {v["code"] for v in bad["violations"]}

    # 5. workflow.yml uses canonical obligation_id & verification_layers
    wf_text = (REPO_ROOT / "workflows" / "sdd" / "workflow.yml").read_text(encoding="utf-8")
    assert "delivery_obligations (with id," not in wf_text
    assert "verification_layer," not in wf_text
    assert "obligation_id" in wf_text
    assert "verification_layers" in wf_text
