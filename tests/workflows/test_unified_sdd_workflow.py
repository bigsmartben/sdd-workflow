"""End-to-end orchestration and regression tests for the unified workflows/sdd/workflow.yml (v2.0)."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
import yaml

from sdd_workflow.core.install import core_install
from sdd_workflow.core.roles import load_role_registry
from sdd_workflow.workflows.command_next import next_action
from sdd_workflow.workflows.engine import RunState, WorkflowDefinition, WorkflowEngine, validate_workflow
from sdd_workflow.workflows.handoff import build_outcome
from sdd_workflow.workflows.step.gate import GateResponse
from sdd_workflow.workflows.step.validate import ALLOWED_CHECKS
from tests.workflows._exit_fixtures import (
    stage_accept_exit,
    stage_deliver_exit,
    stage_human_decision,
    stage_research_auth_pair,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SDD_WORKFLOW_PATH = REPO_ROOT / "workflows" / "sdd" / "workflow.yml"


def _all_steps(steps):
    for step in steps:
        yield step
        for key in ("steps", "then", "else"):
            if isinstance(step.get(key), list):
                yield from _all_steps(step[key])
        for branch in (step.get("cases") or {}).values():
            yield from _all_steps(branch or [])


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


_TASK_SPEC_RE = re.compile(
    r"^\s*-\s*\[(?P<done>[ xX])\]\s*(?P<id>T\d{3,})\s+"
    r"(?:\[(?P<story>US\d+)\]\s+)?"
    r"(?:\[(?P<type>[A-Z]+)\]\s+)?"
    r"(?P<desc>[^|]+?)"
    r"(?:\s*\|\s*(?P<meta>.+))?\s*$"
)


def _write_tasks_file(root: Path, rel_path: str, task_lines: list[str] | list[dict]) -> str:
    """Write a schema-valid tasks.json v1.0 file from structured dicts or concise test specs."""
    from tests.workflows._exit_fixtures import make_tasks_json

    if rel_path.endswith(".md"):
        rel_path = rel_path[:-3] + ".json"
    kind = "feature"
    extra_ctx: dict = {}
    if rel_path.startswith("tests/explore/"):
        kind = "experiment"
        parent = Path(rel_path).parent.as_posix()
        extra_ctx["explore_dir"] = parent if parent.startswith("tests/explore/EXP-") else "tests/explore/EXP-001-demo"
    elif rel_path.startswith("bugs/"):
        kind = "bug"
        extra_ctx["bug_id"] = Path(rel_path).parent.name or "BUG-001"
    elif rel_path.startswith("refactors/"):
        kind = "refactor"
        extra_ctx["refactor_id"] = "REF-001"
        extra_ctx["refactor_revision"] = "v1"

    tasks: list[dict] = []
    for entry in task_lines:
        if isinstance(entry, dict):
            tasks.append(dict(entry))
            continue
        m = _TASK_SPEC_RE.match(entry)
        assert m, f"Unparseable test task spec: {entry!r}"
        meta = {}
        if m.group("meta"):
            for seg in m.group("meta").split("|"):
                if ":" in seg:
                    k, v = seg.split(":", 1)
                    meta[k.strip().lower()] = v.strip()
        refs = [r.strip() for r in meta.get("refs", "FR-001").split(",") if r.strip()]
        dep_raw = meta.get("depends", "none")
        depends = [] if dep_raw.lower() == "none" else [d.strip() for d in dep_raw.split(",") if d.strip()]
        tasks.append({
            "task_id": m.group("id"),
            "task_type": m.group("type") or "",
            "story_id": m.group("story") or ("US1" if kind == "feature" else None),
            "phase_id": "P1",
            "description": m.group("desc").strip(),
            "mode": meta.get("mode") or None,
            "refs": refs,
            "depends": depends,
            "done_when": meta.get("done when", "done"),
            "status": "COMPLETED" if m.group("done").lower() == "x" else "PENDING",
            "verified_evidence_refs": [],
            "research_conclusion": None,
        })
    doc = make_tasks_json(tasks, kind=kind, **extra_ctx)
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return rel_path


def _write_task_evidence(
    root: Path,
    rel_path: str,
    *,
    evidence_id: str,
    evidence_kind: str,
    target_refs: list[str],
    product_version: str = "1.0.0",
    object_kind: str = "task",
    object_id: str = "T001",
    method_kind: str = "automated_test",
    source_digests: dict[str, str] | None = None,
    demo_runnable: bool | None = None,
    before_after: dict | None = None,
    test_asset: dict | None = None,
    artifacts: list[str] | None = None,
) -> str:
    actual_result: dict = {
        "summary": f"{evidence_kind} passed",
        "metrics": {},
        "artifacts": list(artifacts or []),
    }
    if demo_runnable is not None:
        actual_result["demo_runnable"] = demo_runnable
    if before_after is not None:
        actual_result["before_after"] = before_after
    doc: dict = {
        "schema_version": "1.0",
        "evidence_id": evidence_id,
        "evidence_kind": evidence_kind,
        "subject": {
            "object_kind": object_kind,
            "object_id": object_id,
            "target_refs": target_refs,
        },
        "version_binding": {
            "product_version": {"version_id": product_version},
            "contract_ref": None,
            "source_digests": dict(source_digests or {}),
        },
        "environment": {
            "os": "Ubuntu 24.04",
            "runtime": "Python 3.12",
            "deployment_target": "local",
            "data_profile": "synthetic",
            "contains_sensitive_data": False,
        },
        "input": {"summary": "fixture input", "sample_refs": [], "parameters": {}},
        "method": {"kind": method_kind, "command_or_steps": "pytest", "reproducible": True},
        "recorded_at": "2026-12-23T00:00:00Z",
        "execution_status": "PASSED",
        "actual_result": actual_result,
        "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implementer"},
    }
    if test_asset is not None:
        doc["test_asset"] = test_asset
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return rel_path


def _stage_refactor_closeout(root: Path, *, ref_id: str = "REF-001", version: str = "v1") -> tuple[str, dict, list[str]]:
    pkg_dir = root / "refactors" / ref_id / version
    pkg_dir.mkdir(parents=True, exist_ok=True)
    target = root / "src" / "app.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("VALUE = 1\n", encoding="utf-8")
    src_digest = _sha256_file(target)

    ev_files = {}
    ev_paths = []
    for ev_id, kind in (("EVD-101", "BEHAVIOR_BASELINE"), ("EVD-102", "REFACTOR_TARGET_CHECK")):
        ev_rel = f"refactors/{ref_id}/{version}/{ev_id}.json"
        _write_task_evidence(
            root,
            ev_rel,
            evidence_id=ev_id,
            evidence_kind=kind,
            target_refs=[ref_id, "T001"],
            product_version="1.0.0",
            object_kind="refactor_scope",
            object_id=ref_id,
            method_kind="architecture_check" if kind == "REFACTOR_TARGET_CHECK" else "automated_test",
            source_digests={"src/app.py": src_digest},
        )
        ev_files[kind] = json.loads((root / ev_rel).read_text(encoding="utf-8"))
        ev_paths.append(ev_rel)

    state_rel = f"refactors/{ref_id}/{version}/closeout.json"
    state_doc = {
        "scenario": "refactor",
        "execution_status": "completed",
        "product_version": "1.0.0",
        "human_decision_state": "PENDING",
        "evidence_records": [ev_files["BEHAVIOR_BASELINE"], ev_files["REFACTOR_TARGET_CHECK"]],
        "domain_result": {
            "outcome": "REFACTOR_VERIFIED",
            "scope": {
                "object_id": ref_id,
                "contract_revision": version,
                "included": ["src/app.py"],
                "excluded": [],
            },
            "evidence_refs": ["EVD-101", "EVD-102"],
            "human_decision_state": "PENDING",
        },
    }
    (root / state_rel).write_text(json.dumps(state_doc), encoding="utf-8")
    return state_rel, {"outcome": "REFACTOR_VERIFIED", "state_path": state_rel}, ev_paths


def _legacy_materialize_stage_artifact(
    root: Path,
    run_id: str,
    step: str,
    result: dict,
) -> dict:
    """For pre-#91 test fixtures that omit on-disk artifacts on mock replies, materialize a
    minimal valid draft contract or specialist package matching that test's reply payload."""
    import hashlib

    out = dict(result)
    state = json.loads((root / ".sdd" / "workflows" / "runs" / run_id / "state.json").read_text(encoding="utf-8"))
    sr = state.get("step_results") or {}
    g1_binding = (sr.get("confirm-requirements", {}).get("output", {}).get("binding") or {})
    eff = (
        sr.get("revise-requirements-summary", {}).get("output", {}).get("result")
        or sr.get("reclassify-version-mismatch", {}).get("output", {}).get("result")
        or sr.get("reclassify-goal", {}).get("output", {}).get("result")
        or sr.get("classify-goal", {}).get("output", {}).get("result")
        or {}
    )

    if step in {"specify", "repair-draft", "revise-draft", "sync-after-clarify", "upstream-revise-spec"}:
        if out.get("outcome") in {"DRAFT_READY", "SPEC_REVISED"} and not out.get("contract_path"):
            if str(eff.get("outcome") or "").upper() == "ARCHITECTURE":
                return out
            feat_dir = root / "specs" / "001-fixture" / "v1"
            feat_dir.mkdir(parents=True, exist_ok=True)
            c_rel = "specs/001-fixture/v1/contract.json"
            u_rel = "specs/001-fixture/v1/uat.json"
            proto_app = str(out.get("prototype_applicability") or ("REQUIRED" if out.get("prototype_path") else "NOT_APPLICABLE")).upper()
            p_rel = str(out.get("prototype_path") or "specs/001-fixture/v1/prototype.html")
            proto_anchors = ["main-view"]
            if proto_app == "REQUIRED":
                p_file = root / p_rel
                p_file.parent.mkdir(parents=True, exist_ok=True)
                if not p_file.is_file():
                    p_file.write_text('<!doctype html><html><body><main data-spec-ref="main-view">UI</main></body></html>\n', encoding="utf-8")
                else:
                    found_anchors = re.findall(r'data-spec-ref="([^"]+)"', p_file.read_text(encoding="utf-8"))
                    if found_anchors:
                        proto_anchors = list(dict.fromkeys(found_anchors))
            uat_doc = {
                "schema_version": "1.0",
                "artifact": "uat-expectation",
                "contract_id": "fixture",
                "contract_revision": str(out.get("contract_revision") or "v1"),
                "scenarios": [
                    {
                        "uat_id": "UAT-001",
                        "title": "Fixture expectation",
                        "role": "User",
                        "preconditions": ["System ready"],
                        "actions": ["Invoke behavior"],
                        "expected_results": ["Expected output produced"],
                        "pass_criteria": ["Behavior matches FR-001"],
                        "requirement_refs": ["FR-001"],
                        "prototype_refs": [proto_anchors[0]] if proto_app == "REQUIRED" else [],
                    }
                ],
            }
            (root / u_rel).write_text(json.dumps(uat_doc, indent=2) + "\n", encoding="utf-8")
            digests = {u_rel: "sha256:" + hashlib.sha256((root / u_rel).read_bytes()).hexdigest()}
            if proto_app == "REQUIRED":
                digests[p_rel] = "sha256:" + hashlib.sha256((root / p_rel).read_bytes()).hexdigest()
            scope_inc = list(g1_binding.get("scope_included") or ["Deliver feature"])
            scope_exc = list(g1_binding.get("scope_excluded") or [])
            domains = ["DOM-WEB-UI"] if proto_app == "REQUIRED" else ["DOM-CLI-SDK"]
            cat = json.loads((REPO_ROOT / "contracts" / "domain-rules.json").read_text(encoding="utf-8"))
            dom_map = {d["domain_id"]: d for d in cat["domains"]}
            dom_assessments = []
            for d_id in domains:
                bindings = [
                    {
                        "rule_id": r["rule_id"],
                        "severity": r["severity"],
                        "applicability": "APPLICABLE",
                        "basis": f"Covered by FR-001 and UAT-001 ({r['title']}).",
                        "target_refs": ["FR-001", "UAT-001"],
                    }
                    for r in dom_map[d_id]["rules"]
                    if r["severity"] == "REQUIRED"
                ]
                dom_assessments.append(
                    {
                        "domain_id": d_id,
                        "rules_version": "1.0.0",
                        "scope_refs": ["SCOPE-001"],
                        "applicability": "APPLICABLE",
                        "rationale": f"Applicable {d_id} domain for fixture.",
                        "evidence_basis": ["explicit_request"],
                        "rule_bindings": bindings,
                    }
                )
            contract_doc = {
                "schema_version": "2.0",
                "artifact": "requirement-contract",
                "contract_id": "fixture",
                "title": "Fixture Contract",
                "revision": str(out.get("contract_revision") or "v1"),
                "lifecycle_state": "DRAFT",
                "mode": "CREATE",
                "domain_rules_version": "1.0.0",
                "requirement_types": ["FEATURE", "PROTOTYPE"] if proto_app == "REQUIRED" else ["FEATURE"],
                "summary": {
                    "background": "Fixture background",
                    "goal": "Fixture goal",
                    "current_problem": "Fixture problem",
                    "scope_included": scope_inc,
                    "scope_excluded": scope_exc,
                    "constraints": [],
                    "expected_outcome": "Fixture outcome",
                    "open_items": [],
                    "version_basis": str(out.get("contract_revision") or "v1"),
                },
                "scope_items": [
                    {
                        "scope_id": f"SCOPE-{i:03d}",
                        "summary": s,
                        "status": "INCLUDED",
                        "source": "user_goal",
                        "domain_ids": domains,
                    }
                    for i, s in enumerate(scope_inc, start=1)
                ],
                "delivery_obligations": [
                    {
                        "obligation_id": "OBL-001",
                        "kind": "FEATURE",
                        "summary": "Deliver fixture capability",
                        "preconditions": [],
                        "acceptance_criteria": ["Matches UAT-001"],
                        "verification_layers": ["UNIT"],
                        "scope_refs": [f"SCOPE-{i:03d}" for i in range(1, len(scope_inc) + 1)],
                        "domain_ids": domains,
                        "target_refs": ["US1", "FR-001", "SC-001", "UAT-001"],
                        "status": "UNCONDITIONAL",
                    }
                ],
                "domain_assessments": dom_assessments,
                "cross_domain_conditions": [],
                "open_decisions": [],
                "prototype": (
                    {
                        "applicability": "REQUIRED",
                        "path": p_rel,
                        "anchors": [{"anchor": a, "requirement_refs": ["FR-001"], "behavior": f"UI {a}"} for a in proto_anchors],
                    }
                    if proto_app == "REQUIRED"
                    else {"applicability": "NOT_APPLICABLE", "reason": "Non-UI CLI fixture."}
                ),
                "uat": {"applicability": "REQUIRED", "path": u_rel},
                "stories": [
                    {
                        "story_id": "US1",
                        "title": "Fixture story",
                        "priority": "P1",
                        "narrative": "As a user I use the fixture.",
                        "why_priority": "Core",
                        "independent_test": "Verify UAT-001",
                        "user_visible": True,
                        "acceptance_scenarios": [{"given": "ready", "when": "invoke", "then": "ok"}],
                    }
                ],
                "requirements": [{"req_id": "FR-001", "statement": "System MUST work.", "story_refs": ["US1"], "domain_ids": domains}],
                "success_criteria": [{"sc_id": "SC-001", "statement": "UAT-001 passes.", "requirement_refs": ["FR-001"]}],
                "entities": [],
                "edge_cases": [],
                "assumptions": [],
                "clarifications": [],
                "retired_ids": [],
                "content_digests": digests,
            }
            (root / c_rel).write_text(json.dumps(contract_doc, indent=2) + "\n", encoding="utf-8")
            out["contract_path"] = c_rel
            out["uat_path"] = u_rel
            if proto_app == "REQUIRED":
                out["prototype_path"] = p_rel
        return out

    if step in {"research", "research-after-scope", "research-revise"} and out.get("outcome") == "NEEDS_EVIDENCE" and not out.get("package_path"):
        exp_dir = str(out.get("explore_dir") or "tests/explore/EXP-001")
        pkg_rel = f"{exp_dir.rstrip('/')}/package.json"
        p = root / pkg_rel
        p.parent.mkdir(parents=True, exist_ok=True)
        pkg_doc = {
            "experiment_id": "EXP-001",
            "revision": "v1",
            "requirement_types": ["RESEARCH"],
            "sources": ["benchmark"],
            "hypothesis": "Hypothesis holds",
            "variables": ["mode"],
            "controls": ["baseline"],
            "safe_samples": ["sample-1"],
            "measurement_method": "timing",
            "budget": "10m",
            "stop_conditions": ["done"],
            "judgment_criteria": "p95 < 50ms",
        }
        p.write_text(json.dumps(pkg_doc, indent=2) + "\n", encoding="utf-8")
        out["package_path"] = pkg_rel
        return out

    if step in {"refactor", "refactor-rediagnose", "refactor-revise"} and out.get("outcome") == "WORK_PACKAGE_READY" and not (out.get("work_package") or out.get("package_path")):
        rid = str(out.get("refactor_id") or "REF-001")
        pkg_rel = f"refactors/{rid}/v1/work-package.json"
        p = root / pkg_rel
        p.parent.mkdir(parents=True, exist_ok=True)
        pkg_doc = {
            "refactor_id": rid,
            "revision": "v1",
            "refactor_type": "RESPONSIBILITY",
            "included": [rid],
            "behavior_baseline": "Existing CLI behavior preserved",
            "target_baseline": "Cleaner module boundaries",
            "baseline_records": [
                {"kind": "BEHAVIOR_BASELINE", "status": "PASSED", "evidence": "tests/test_app.py"},
                {"kind": "REFACTOR_TARGET_CHECK", "status": "PASSED", "evidence": "metrics/coupling.json"},
            ],
            "targets": [{"target_id": "TGT-001", "metric": "coupling"}],
        }
        p.write_text(json.dumps(pkg_doc, indent=2) + "\n", encoding="utf-8")
        out["package_path"] = pkg_rel
        return out

    if step in {"bug", "bug-revise"} and out.get("outcome") == "FIX_REQUIRED" and not (out.get("bug_package") or out.get("package_path")):
        pkg_rel = "bugs/BUG-001/bug-package.json"
        p = root / pkg_rel
        p.parent.mkdir(parents=True, exist_ok=True)
        raw_findings = out.get("findings") or ["F-001"]
        f_list = [
            f if isinstance(f, dict) else {"finding_id": str(f), "finding_nature": "DEFECT", "disposition": "FIX", "reproduction_evidence": "REPRODUCED"}
            for f in raw_findings
        ]
        pkg_doc = {"bug_id": "BUG-001", "product_version": "v1", "findings": f_list}
        p.write_text(json.dumps(pkg_doc, indent=2) + "\n", encoding="utf-8")
        out["package_path"] = pkg_rel
        return out

    return out


def _legacy_build_qa_coverage_report(root: Path, run_id: str, step: str) -> dict:
    """Build an authentic artifact-derived qa_coverage_report for legacy pre-#91 workflow tests."""
    import hashlib

    state = json.loads((root / ".sdd" / "workflows" / "runs" / run_id / "state.json").read_text(encoding="utf-8"))
    sr = state.get("step_results") or {}
    g1 = sr.get("confirm-requirements", {}).get("output", {}).get("last_decision") or {}
    g1_id = str(g1.get("gate_id") or "")
    g1_binding = g1.get("binding") if isinstance(g1.get("binding"), dict) else {}
    eff = (
        sr.get("revise-requirements-summary", {}).get("output", {}).get("result")
        or sr.get("reclassify-version-mismatch", {}).get("output", {}).get("result")
        or sr.get("reclassify-goal", {}).get("output", {}).get("result")
        or sr.get("classify-goal", {}).get("output", {}).get("result")
        or {}
    )
    cat = json.loads((REPO_ROOT / "contracts" / "domain-rules.json").read_text(encoding="utf-8"))
    dom_map = {d["domain_id"]: d for d in cat["domains"]}

    target_rel = ""
    target_kind = "contract"
    if step == "qa-spec-review":
        active = (sr.get("validate-draft-contract", {}).get("output", {}).get("data", {}).get("active_author_result") or sr.get("specify", {}).get("output", {}).get("result") or {})
        target_rel = str(active.get("contract_path") or "")
        if not target_rel:
            for sname in ("propose-architecture-post-draft", "propose-architecture", "propose-constitution", "specify"):
                ev = (sr.get(sname, {}).get("output", {}).get("evidence") or [])
                if ev:
                    target_rel = str(ev[0])
                    break
    elif step == "upstream-qa-spec-review":
        target_rel = str((sr.get("upstream-revise-spec", {}).get("output", {}).get("result") or {}).get("contract_path") or "")
    elif step == "qa-research-spec-review":
        target_kind = "research"
        res = sr.get("research-revise", {}).get("output", {}).get("result") or sr.get("research-after-scope", {}).get("output", {}).get("result") or sr.get("research", {}).get("output", {}).get("result") or {}
        target_rel = str(res.get("package_path") or "")
    elif step == "qa-refactor-review":
        target_kind = "refactor"
        res = sr.get("refactor-revise", {}).get("output", {}).get("result") or sr.get("refactor-rediagnose", {}).get("output", {}).get("result") or sr.get("refactor", {}).get("output", {}).get("result") or {}
        target_rel = str(res.get("work_package") or res.get("package_path") or "")
    elif step == "qa-bug-spec-review":
        target_kind = "bug"
        res = sr.get("bug-revise", {}).get("output", {}).get("result") or sr.get("bug", {}).get("output", {}).get("result") or {}
        target_rel = str(res.get("bug_package") or res.get("package_path") or "")

    target_doc = None
    uat_doc = None
    live_digest = ""
    live_rev = ""
    if target_rel and (root / target_rel).is_file():
        live_digest = "sha256:" + hashlib.sha256((root / target_rel).read_bytes()).hexdigest()
        if target_rel.lower().endswith(".json"):
            target_doc = json.loads((root / target_rel).read_text(encoding="utf-8"))
            live_rev = str(target_doc.get("revision") or target_doc.get("product_version") or target_doc.get("version") or "")
            u_path = (target_doc.get("uat") or {}).get("path") if isinstance(target_doc.get("uat"), dict) else ""
            if u_path and (root / u_path).is_file():
                uat_doc = json.loads((root / u_path).read_text(encoding="utf-8"))

    # Collect applicable domains from target_doc or context
    domains: list[str] = []
    if isinstance(target_doc, dict) and isinstance(target_doc.get("domain_assessments"), list):
        for da in target_doc["domain_assessments"]:
            if isinstance(da, dict) and da.get("applicability") == "APPLICABLE" and da.get("domain_id") not in domains:
                domains.append(da["domain_id"])
    for src in (g1_binding, eff):
        for d in src.get("matched_domains") or ():
            did = d if isinstance(d, str) else (d.get("domain_id") if isinstance(d, dict) else "")
            if did and did not in domains:
                domains.append(did)

    # Pick one valid target_ref for rules
    default_ref = target_rel
    if isinstance(target_doc, dict):
        if target_doc.get("requirements"):
            default_ref = target_doc["requirements"][0]["req_id"]
        elif target_doc.get("bug_id"):
            default_ref = target_doc["bug_id"]
        elif target_doc.get("refactor_id"):
            default_ref = target_doc["refactor_id"]
        elif target_doc.get("experiment_id"):
            default_ref = target_doc["experiment_id"]

    # Derive expected scope/obligations/acceptance using contract_check's own helper
    import sys as _sys
    if str(REPO_ROOT / "scripts" / "python") not in _sys.path:
        _sys.path.insert(0, str(REPO_ROOT / "scripts" / "python"))
    import contract_check as _cc

    exp_scope, exp_ob, exp_acc = _cc._collect_expected_coverage_targets(
        target_kind, target_doc, uat_doc, g1_binding, eff
    )
    items: list[dict] = []
    for i, skey in enumerate(sorted(exp_scope), start=1):
        items.append(
            {
                "item_id": f"CHK-SCOPE-{i:03d}",
                "dimension": "confirmed_scope",
                "scope_ref": skey,
                "severity": "REQUIRED",
                "applicability": "APPLICABLE",
                "target_refs": [default_ref or target_rel],
                "basis": f"Confirmed scope {skey} verified against live artifact.",
                "conclusion": "PASS",
            }
        )
    for i, okey in enumerate(sorted(exp_ob), start=1):
        items.append(
            {
                "item_id": f"CHK-OBL-{i:03d}",
                "dimension": "delivery_obligations",
                "scope_ref": okey,
                "severity": "REQUIRED",
                "applicability": "APPLICABLE",
                "target_refs": [okey if target_doc else (default_ref or target_rel)],
                "basis": f"Obligation {okey} verified against live artifact.",
                "conclusion": "PASS",
            }
        )
    for i, akey in enumerate(sorted(exp_acc), start=1):
        items.append(
            {
                "item_id": f"CHK-ACC-{i:03d}",
                "dimension": "acceptance_mapping",
                "scope_ref": akey,
                "severity": "REQUIRED",
                "applicability": "APPLICABLE",
                "target_refs": [akey],
                "basis": f"Acceptance target {akey} verified against live artifact.",
                "conclusion": "PASS",
            }
        )
    for d_id in domains:
        dom = dom_map.get(d_id)
        if not dom:
            continue
        for rule in dom["rules"]:
            if rule["severity"] != "REQUIRED":
                continue
            items.append(
                {
                    "item_id": f"CHK-{rule['rule_id']}",
                    "dimension": "domain",
                    "domain_ids": [d_id],
                    "rule_id": rule["rule_id"],
                    "severity": "REQUIRED",
                    "applicability": "APPLICABLE",
                    "target_refs": [default_ref or target_rel],
                    "basis": f"Verified {rule['title']}.",
                    "conclusion": "PASS",
                }
            )
    dset = set(domains)
    for xr in cat["cross_domain_rules"]:
        if xr["severity"] == "REQUIRED" and set(xr["domain_ids"]).issubset(dset):
            items.append(
                {
                    "item_id": f"CHK-{xr['rule_id']}",
                    "dimension": "cross_domain",
                    "domain_ids": list(xr["domain_ids"]),
                    "rule_id": xr["rule_id"],
                    "severity": "REQUIRED",
                    "applicability": "APPLICABLE",
                    "target_refs": [default_ref or target_rel],
                    "basis": f"Verified cross-domain rule {xr['title']}.",
                    "conclusion": "PASS",
                }
            )

    rep: dict = {
        "rules_version": "1.0.0",
        "independent_domains": domains,
        "coverage_items": items,
        "critical_open_count": 0,
        "unresolved_conflicts": [],
    }
    if live_digest:
        rep["target_digest"] = live_digest
    if live_rev:
        rep["target_revision"] = live_rev
    if g1_id and step in {"qa-spec-review", "upstream-qa-spec-review"}:
        rep["confirmed_gate_id"] = g1_id
    else:
        user_goal = str((state.get("inputs") or {}).get("goal") or "")
        clar_dec = (sr.get("clarify-goal-gate", {}).get("output", {}).get("decisions") or [])
        ctx_digest = _cc._compute_effective_context_digest(
            eff,
            user_goal=user_goal,
            clarification_decisions=clar_dec if isinstance(clar_dec, list) else [],
        )
        if ctx_digest:
            rep["scope_snapshot_digest"] = ctx_digest
    return rep


class UnifiedDriver:
    def __init__(
        self,
        root: Path,
        goal: str = "test goal",
        *,
        gate_trust_anchor: Path | None = None,
        auto_qa_coverage: bool = True,
    ):
        from tests.workflows._exit_fixtures import get_test_gate_authority

        self.root = root
        self.authority = get_test_gate_authority()
        self.gate_trust_anchor = (
            gate_trust_anchor if gate_trust_anchor is not None else self.authority.trust_anchor
        )
        self.auto_qa_coverage = auto_qa_coverage
        definition = WorkflowDefinition.from_yaml(SDD_WORKFLOW_PATH)
        assert validate_workflow(definition) == []
        state = self.engine().execute(definition, {"goal": goal})
        self.run = state.run_id
        self.state_path = state.runs_dir / "state.json"
        self.last_gate: dict | None = None
        self.gates_by_step: dict[str, dict] = {}

    def engine(self) -> WorkflowEngine:
        return WorkflowEngine(
            self.root,
            allow_gate_prompt=False,
            gate_trust_anchor=self.gate_trust_anchor,
        )

    def next(self) -> dict:
        return next_action(RunState.load(self.run, self.root))

    def reply(
        self,
        step: str,
        *,
        result: dict | None = None,
        evidence: list[str] | None = None,
        status: str = "completed",
        invoked_role: str | None = None,
        invoked_mode: str | None = None,
        role_evidence: str | None = None,
    ) -> dict:
        action = self.next()
        assert action["type"] == "request", f"Expected request for {step}, got {action}"
        request = action["request"]
        normalized_id = re.sub(r":\d+$", "", request["step_id"]).split(":")[-1]
        assert normalized_id == step, f"Expected step {step}, got {request['step_id']}"
        assert "skill" not in request, f"Legacy skill field leaked in request: {request}"
        if self.auto_qa_coverage and isinstance(result, dict):
            result = _legacy_materialize_stage_artifact(self.root, self.run, step, result)
            if (
                step in {"qa-spec-review", "qa-research-spec-review", "qa-refactor-review", "qa-bug-spec-review", "upstream-qa-spec-review"}
                and result.get("outcome") in {"PASS", "ISSUES_FOUND"}
                and "qa_coverage_report" not in result
                and "independent_domains" not in result
                and "coverage_items" not in result
            ):
                result = dict(result)
                result["qa_coverage_report"] = _legacy_build_qa_coverage_report(self.root, self.run, step)
        if evidence is None:
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", request["step_id"])
            ev_name = f".evd-{safe}.txt"
            (self.root / ev_name).write_text(f"fixture for {step}", encoding="utf-8")
            evidence = [ev_name]
        if request["kind"] == "command":
            role = invoked_role if invoked_role is not None else request["role"]
            mode = invoked_mode if invoked_mode is not None else request["mode"]
            r_ev = role_evidence if role_evidence is not None else f"native:{role}:{request['request_id']}"
            outcome = build_outcome(
                request["request_id"],
                status,
                evidence=evidence,
                result=result,
                invoked_role=role,
                invoked_mode=mode,
                role_evidence=r_ev,
            )
        else:
            outcome = build_outcome(
                request["request_id"],
                status,
                evidence=evidence,
                result=result,
            )
        self.engine().resume(self.run, outcome=outcome)
        return self.next()

    def answer(
        self,
        option: str,
        *,
        source: str | None = None,
        auto_provenance: bool = True,
        client: str = "codex",
        channel: str = "native_select",
    ) -> dict:
        action = self.next()
        assert action["type"] == "gate", f"Expected gate, got {action}"
        gate = action["gate"]
        gate_id = gate["gate_id"]
        step_base = re.sub(r":\d+$", "", gate["step_id"]).split(":")[-1]
        self.last_gate = gate
        self.gates_by_step[step_base] = gate
        resolved_source = source
        if resolved_source is None and auto_provenance and gate.get("require_provenance"):
            att = self.authority.attest(
                self.root,
                self.run,
                gate,
                option,
                harness=client,
                channel=channel,
            )
            resolved_source = att["attestation_path"]
        self.engine().resume(
            self.run,
            gate_response=GateResponse(gate_id, option, source=resolved_source),
        )
        return self.next()

    def bind_decision(
        self,
        rel_path: str,
        choice: str,
        *,
        gate_step: str | None = None,
        verdict: str | None = None,
        included: list[str] | tuple[str, ...] | None = None,
        excluded: list[str] | tuple[str, ...] | None = None,
        prerequisites: list[str] | tuple[str, ...] | None = None,
        decision_id: str | None = None,
    ) -> str:
        from tests.workflows._exit_fixtures import bind_decision_to_gate

        gate = self.gates_by_step[gate_step] if gate_step else self.last_gate
        assert gate is not None, "No prior gate recorded on driver"
        return bind_decision_to_gate(
            self.root,
            rel_path,
            gate,
            choice,
            run_id=self.run,
            verdict=verdict,
            included=included,
            excluded=excluded,
            prerequisites=prerequisites,
            decision_id=decision_id,
        )

    def dispatched_requests(self) -> list[dict]:
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        out = []
        for entry in state["step_results"].values():
            if isinstance(entry, dict):
                req = (entry.get("output") or {}).get("request")
                if isinstance(req, dict):
                    out.append(req)
        return out

    def dispatched_roles(self) -> list[str]:
        return [req["role"] for req in self.dispatched_requests() if req.get("role")]

    def dispatched_operations(self) -> list[str]:
        return [req["operation"] for req in self.dispatched_requests() if req.get("operation")]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    core_install(tmp_path, source="test-pin")
    return tmp_path


def test_unified_sdd_workflow_structural_invariants() -> None:
    text = SDD_WORKFLOW_PATH.read_text(encoding="utf-8")
    raw = yaml.safe_load(text)
    definition = WorkflowDefinition.from_string(text)
    registry = load_role_registry()

    assert validate_workflow(definition) == []
    assert raw["workflow"]["id"] == "sdd"
    assert raw["workflow"]["version"] == "2.0.0"
    assert raw["workflow"]["entry_input"] == "goal"
    assert raw["workflow"]["entry_skill"] == "sdd-workflow"
    assert raw["workflow"]["max_steps"] == 200
    assert set(raw["inputs"]) == {"goal"}
    assert "spec" not in raw["inputs"]
    assert "DIRECT_FIX" not in text
    assert "sdd.triage" not in text
    assert "sdd-tasks" not in text
    assert "approve-and-authorize" not in text

    all_steps = list(_all_steps(raw["steps"]))
    by_id = {s["id"]: s for s in all_steps if "id" in s}

    assert all(s.get("type") != "shell" for s in all_steps), "workflows/sdd/workflow.yml must contain zero shell steps"

    # All 14 Commands present and all 6 Roles reachable
    commands_used = {s["command"] for s in all_steps if s.get("command")}
    assert commands_used == set(registry.commands)
    roles_reached = {registry.commands[cmd].role for cmd in commands_used}
    assert roles_reached == set(registry.roles)

    # Zero human gates inside Stages 05-07 (`engineering-loop`)
    eng_loop = by_id["engineering-loop"]
    eng_gates = [s["id"] for s in _all_steps(eng_loop.get("then", [])) if s.get("type") == "gate"]
    assert eng_gates == [], f"Stages 05-07 must contain zero human gates, found: {eng_gates}"

    # Deterministic validate steps replace baseline prompt steps
    assert by_id["verify-authorization"]["type"] == "validate"
    assert by_id["assign-tasks"]["type"] == "validate"
    assert by_id["evaluate-cycle"]["type"] == "validate"

    for s in all_steps:
        if s.get("type") == "validate":
            assert s["check"] in ALLOWED_CHECKS, f"Unallowlisted validate check {s['check']!r}"


def test_unified_sdd_specify_approves_without_tasks_or_implement(project: Path) -> None:
    driver = UnifiedDriver(project, "Define wrong-char retry spec v1")
    req_gate = driver.reply("classify-goal", result={"outcome": "SPECIFY", "context_kind": "feature"})
    assert req_gate["type"] == "gate" and req_gate["gate"]["step_id"] == "confirm-requirements"
    assert req_gate["gate"]["strict_choice"] is True and req_gate["gate"]["require_provenance"] is True

    req = driver.answer("confirm-requirements")["request"]
    assert req["role"] == "sdd-analyst" and req["operation"] == "sdd.specify" and req["mode"] == "AUTHOR"

    qa_design = driver.reply("specify", result={"outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED", "prototype_path": "specs/001/v1/prototype.html"})["request"]
    assert qa_design["role"] == "sdd-qa" and qa_design["operation"] == "sdd.checklist" and qa_design["mode"] == "DESIGN"
    qa_review = driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})["request"]
    assert qa_review["role"] == "sdd-qa" and qa_review["operation"] == "sdd.analyze" and qa_review["mode"] == "SPEC_REVIEW"
    qa_record = driver.reply("qa-spec-review", result={"outcome": "PASS"})["request"]
    assert qa_record["role"] == "sdd-qa" and qa_record["operation"] == "sdd.checklist" and qa_record["mode"] == "RECORD_REVIEW"

    gate = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-prototype"
    assert "approve-and-authorize" not in gate["gate"]["options"]
    assert driver.answer("confirm-prototype")["request"]["step_id"].startswith("finalize-review")
    auth_gate = driver.reply("finalize-review", result={"outcome": "CONTRACT_APPROVED", "human_decision_state": "APPROVED"})
    assert auth_gate["type"] == "gate" and auth_gate["gate"]["step_id"] == "authorize-post-freeze-delivery"
    done = driver.answer("defer-delivery")
    assert done["type"] == "done" and done["status"] == "completed"
    roles = driver.dispatched_roles()
    assert "sdd-analyst" in roles and "sdd-qa" in roles
    assert "sdd-planner" not in roles
    assert "sdd-implementer" not in roles


def test_unified_sdd_research_experiment_runs_unified_loop_and_validates_isolation(project: Path) -> None:
    exp_dir = "tests/explore/EXP-001-demo"
    tasks_rel = _write_tasks_file(
        project,
        f"{exp_dir}/tasks.md",
        ["- [ ] T001 [DEMO] Build isolated probe | Refs: EXP-001 | Depends: none | Done when: probe runs"],
    )
    (project / exp_dir / "probe.py").write_text("print('ok')\n", encoding="utf-8")
    ev_rel = _write_task_evidence(
        project,
        f"{exp_dir}/EVD-001.json",
        evidence_id="EVD-001",
        evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-001", "T001"],
        object_kind="experiment",
        object_id="EXP-001",
        method_kind="demo_execution",
        demo_runnable=True,
        artifacts=[f"{exp_dir}/probe.py"],
        test_asset={
            "test_id": "EXP-001",
            "asset_path": f"{exp_dir}/probe.py",
            "lifecycle_state": "EXPERIMENTAL",
            "ci_discovery": "excluded",
            "reverse_imports": [],
        },
    )

    driver = UnifiedDriver(project, "Run isolated speech API demo")
    req = driver.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})["request"]
    assert req["role"] == "sdd-analyst" and req["operation"] == "sdd.research" and req["mode"] == "INVESTIGATE"

    driver.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir})
    driver.reply("qa-research-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-research-spec-review", result={"outcome": "PASS"})
    driver.reply("qa-research-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    driver.answer("approve")
    exp_review, exp_dec = stage_research_auth_pair(
        project,
        review_id="DEC-200",
        auth_id="DEC-201",
        object_id="EXP-001",
        version="v1",
        target_files=[tasks_rel],
        included=["EXP-001"],
        review_rel_path="decisions/DEC-200-exp-review.json",
        auth_rel_path="decisions/DEC-201-exp.json",
    )
    plan_req = driver.reply(
        "record-research-auth",
        result={
            "outcome": "AUTHORIZED",
            "review_approval_path": exp_review,
            "authorization_path": exp_dec,
        },
    )["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks" and plan_req["mode"] == "PLAN"

    qa_tr = driver.reply(
        "tasks",
        result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "EXPERIMENT", "explore_dir": exp_dir},
    )["request"]
    assert qa_tr["role"] == "sdd-qa" and qa_tr["operation"] == "sdd.analyze" and qa_tr["mode"] == "TASK_REVIEW"

    # Engine deterministically executes assign-tasks and dispatches sdd-implementer with DEMO guide only
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer" and impl_req["operation"] == "sdd.implement"
    assert ".sdd/commands/implement/guides/demo.md" in impl_req["args"]

    _write_tasks_file(
        project,
        f"{exp_dir}/tasks.md",
        ["- [X] T001 [DEMO] Build isolated probe | Refs: EXP-001 | Depends: none | Done when: probe runs"],
    )
    verify_req = driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "written_paths": [f"{exp_dir}/probe.py", ev_rel],
            "evidence_records": [ev_rel],
        },
    )["request"]
    assert verify_req["role"] == "sdd-qa" and verify_req["operation"] == "sdd.converge" and verify_req["mode"] == "VERIFY"

    conv_req = driver.reply("verify-experiment", result={"outcome": "DELIVERABLE_READY"})["request"]
    assert conv_req["role"] == "sdd-qa" and conv_req["operation"] == "sdd.converge" and conv_req["mode"] == "AUDIT"

    eval_req = driver.reply("converge-experiment", result={"outcome": "CONVERGED"})["request"]
    assert eval_req["role"] == "sdd-analyst" and eval_req["operation"] == "sdd.research" and eval_req["mode"] == "EVALUATE"

    arch_req = driver.reply(
        "evaluate-experiment",
        result={"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/probe.py", ev_rel]},
        evidence=[ev_rel],
    )["request"]
    assert arch_req["role"] == "sdd-analyst" and arch_req["operation"] == "sdd.research" and arch_req["mode"] == "ARCHIVE"

    # Engine deterministically runs evaluate-cycle -> FEASIBLE -> done
    done = driver.reply("archive-experiment", result={"outcome": "FEASIBLE"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert not (project / ".sdd" / "feature.json").exists()


def test_unified_sdd_deliver_reuses_contract_and_passes_validate_exit(project: Path) -> None:
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Deliver specs/001-wrong-char-retry/v1")
    # Deterministic verify-authorization finds no auth record -> authorize-delivery gate
    gate = driver.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "authorize-delivery"
    driver.answer("authorize-delivery")
    driver.bind_decision(fx["authorization_path"], "authorize-delivery")
    inv_req = driver.reply("record-authorization", result=fx["auth"])["request"]
    assert inv_req["role"] == "sdd-qa" and inv_req["operation"] == "sdd.converge" and inv_req["mode"] == "AUDIT"

    plan_req = driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"

    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"

    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-201.json",
        evidence_id="EVD-201",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "evidence_records": [ev_rel],
        },
    )
    driver.reply("verify-deliverable", result=fx["deliverable"])
    assert driver.reply("converge", result=fx["converge"])["request"]["step_id"].startswith("handoff-acceptance")
    done = driver.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    assert done["type"] == "done" and done["status"] == "completed"
    # Only CLASSIFY ran for sdd.specify; never AUTHOR
    assert not any(
        req.get("operation") == "sdd.specify" and req.get("mode") == "AUTHOR"
        for req in driver.dispatched_requests()
    )


def test_unified_sdd_refactor_passes_dual_baseline_exit(project: Path) -> None:
    closeout_rel, closeout_res, ev_paths = _stage_refactor_closeout(project)
    tasks_rel = _write_tasks_file(
        project,
        "refactors/REF-001/v1/tasks.md",
        ["- [ ] T001 [REFACTOR] Align module | Refs: REF-001 | Depends: none | Done when: baselines hold"],
    )
    ref_dec = stage_human_decision(
        project,
        decision_id="DEC-202",
        decision_kind="REFACTOR_AUTHORIZATION",
        object_kind="refactor_proposal",
        object_id="REF-001",
        version="v1",
        target_files=[tasks_rel],
        included=["REF-001"],
        rel_path="decisions/DEC-202-ref.json",
    )
    driver = UnifiedDriver(project, "Refactor src/app.py responsibility")
    ref_req = driver.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})["request"]
    assert ref_req["role"] == "sdd-analyst" and ref_req["operation"] == "sdd.refactor"

    driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001"})
    driver.reply("qa-refactor-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-refactor-review", result={"outcome": "PASS"})
    gate = driver.reply("qa-refactor-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-refactor-plan"
    driver.answer("approve")
    inv_req = driver.reply("record-refactor-auth", result={"outcome": "AUTHORIZED", "authorization_path": ref_dec})["request"]
    assert inv_req["role"] == "sdd-qa" and inv_req["operation"] == "sdd.converge"
    plan_req = driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"

    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "REFACTOR"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [REFACTOR] Align module | Refs: REF-001 | Depends: none | Done when: baselines hold"],
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "evidence_records": ev_paths,
        },
    )
    driver.reply("verify-refactor-baselines", result={"outcome": "REFACTOR_VERIFIED"})
    driver.reply("converge-refactor", result={"outcome": "CONVERGED"})
    done = driver.reply("closeout-refactor", result=closeout_res, evidence=[closeout_rel])
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_standalone_bug_remediation_and_outside_loop_exit(project: Path) -> None:
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-001/tasks.md",
        [
            "- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes",
            "- [ ] T002 [BUGFIX] Excluded task | Refs: F-002 | Depends: none | Done when: deferred",
        ],
    )
    bug_dec = stage_human_decision(
        project,
        decision_id="DEC-203",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-001",
        version="v1",
        target_files=[tasks_rel],
        included=["F-001"],
        excluded=["F-002"],
        rel_path="decisions/DEC-203-bug.json",
    )
    driver = UnifiedDriver(project, "Fix crash F-001")
    bug_req = driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})["request"]
    assert bug_req["role"] == "sdd-analyst" and bug_req["operation"] == "sdd.bug"
    driver.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001", "F-002"]})
    gate = driver.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    assert gate["type"] == "gate"
    driver.answer("approve-partial")
    plan_req = driver.reply(
        "record-fix-authorization",
        result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec},
    )["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"

    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"
    assert '"assigned_tasks": ["T001"]' in impl_req["args"]
    assert '"excluded_tasks": ["T002"]' in impl_req["args"]
    assert '[".sdd/commands/implement/guides/bugfix.md"]' in impl_req["args"]

    _write_tasks_file(
        project,
        tasks_rel,
        [
            "- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes",
            "- [ ] T002 [BUGFIX] Excluded task | Refs: F-002 | Depends: none | Done when: deferred",
        ],
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-001/EVD-301.json",
        evidence_id="EVD-301",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.1",
            "evidence_records": [ev_rel],
        },
    )
    driver.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    # Converge emits REMEDIATION_SPEC_READY -> deterministic evaluate-cycle loops back to Planner REMEDIATE with ZERO gates!
    remed = driver.reply("converge", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "gap-1"})["request"]
    assert remed["role"] == "sdd-planner" and remed["operation"] == "sdd.tasks" and remed["mode"] == "REMEDIATE"
    assert not (project / ".sdd" / "feature.json").exists()

    # Separate run: NEEDS_DECISION inside implement exits engineering loop cleanly to outside upstream-reentry-gate
    tasks_rel2 = _write_tasks_file(
        project,
        "bugs/BUG-001B/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    bug_dec2 = stage_human_decision(
        project,
        decision_id="DEC-204",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-001B",
        version="v1",
        target_files=[tasks_rel2],
        included=["F-001"],
        rel_path="decisions/DEC-204-bugb.json",
    )
    exit_driver = UnifiedDriver(project, "Fix crash F-001 hitting scope question")
    exit_driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    exit_driver.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    exit_driver.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    exit_driver.answer("approve-all")
    exit_driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec2})
    exit_driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel2, "work_kind": "BUG_FIX"})
    exit_driver.reply("qa-task-review", result={"outcome": "PASS"})
    outside_gate = exit_driver.reply(
        "implement",
        result={"outcome": "NEEDS_DECISION", "question": "Change public contract?", "completed_tasks": []},
    )
    assert outside_gate["type"] == "gate" and outside_gate["gate"]["step_id"] == "upstream-reentry-gate"
    done_exit = exit_driver.answer("pause-affected")
    assert done_exit["type"] == "done" and done_exit["status"] == "completed"


def test_unified_sdd_audit_standalone_and_no_assignable_tasks_blocked(project: Path) -> None:
    # Standalone read-only AUDIT finishes directly without authorization or Tasks/Implement
    audit = UnifiedDriver(project, "Audit current build read-only")
    audit_req = audit.reply("classify-goal", result={"outcome": "AUDIT", "context_kind": "feature"})["request"]
    assert audit_req["role"] == "sdd-qa" and audit_req["operation"] == "sdd.converge" and audit_req["mode"] == "AUDIT"
    done = audit.reply("audit-readonly", result={"outcome": "CONVERGED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert "sdd-planner" not in audit.dispatched_roles()
    assert "sdd-implementer" not in audit.dispatched_roles()

    # All tasks outside authorized scope -> deterministic assign-tasks returns NO_ASSIGNABLE_TASKS -> clean finish without implement
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-002/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-002 | Refs: F-002 | Depends: none | Done when: test passes"],
    )
    bug_dec = stage_human_decision(
        project,
        decision_id="DEC-205",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-002",
        version="v1",
        target_files=[tasks_rel],
        included=["F-001"],
        excluded=["F-002"],
        rel_path="decisions/DEC-205-bug2.json",
    )
    empty = UnifiedDriver(project, "Fix F-001")
    empty.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    empty.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    empty.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    empty.answer("approve-partial")
    empty.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec})
    empty.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    done_empty = empty.reply("qa-task-review", result={"outcome": "PASS"})
    assert done_empty["type"] == "done" and done_empty["status"] == "completed"
    assert "sdd-implementer" not in empty.dispatched_roles()
    sr = json.loads(empty.state_path.read_text(encoding="utf-8"))["step_results"]
    assign_out = next(v["output"]["data"] for k, v in sr.items() if re.sub(r":\d+$", "", k).split(":")[-1] == "assign-tasks")
    eval_out = next(v["output"]["data"] for k, v in sr.items() if re.sub(r":\d+$", "", k).split(":")[-1] == "evaluate-cycle")
    assert assign_out["outcome"] == "NO_ASSIGNABLE_TASKS"
    assert eval_out["outcome"] == "NO_ASSIGNABLE_TASKS"


def test_unified_sdd_deliver_remediation_round_two_still_runs_deliver_exit(project: Path) -> None:
    """Bug A regression: round-2 REMEDIATION_REQUIRED must still execute validate-deliver-exit."""
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Deliver specs/001-wrong-char-retry/v1 with remediation")
    driver.reply("classify-goal", result={"outcome": "DELIVER", "context_kind": "feature"})
    driver.answer("authorize-delivery")
    driver.bind_decision(fx["authorization_path"], "authorize-delivery")
    driver.reply("record-authorization", result=fx["auth"])
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-202.json",
        evidence_id="EVD-202",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "evidence_records": [ev_rel],
        },
    )
    driver.reply("verify-deliverable", result=fx["deliverable"])
    # Round 1 converge requests remediation -> loops back automatically to tasks-remediate
    remed_req = driver.reply("converge", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "r1-gap"})["request"]
    assert remed_req["role"] == "sdd-planner" and remed_req["operation"] == "sdd.tasks" and remed_req["mode"] == "REMEDIATE"

    # Planner adds T002 remediation task
    tpath.write_text(
        json.dumps(
            make_deliver_exit_tasks_json(
                status="COMPLETED",
                revision=2,
                extra_tasks=[
                    {
                        "task_id": "T002",
                        "task_type": "FEATURE",
                        "description": "Cover FR-002 edge case",
                        "refs": ["FR-002"],
                        "depends": ["T001"],
                        "done_when": "test passes",
                        "status": "PENDING",
                    }
                ],
            ),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    driver.reply("tasks-remediate", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "REMEDIATION"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    tpath.write_text(
        json.dumps(
            make_deliver_exit_tasks_json(
                status="COMPLETED",
                revision=3,
                extra_tasks=[
                    {
                        "task_id": "T002",
                        "task_type": "FEATURE",
                        "description": "Cover FR-002 edge case",
                        "refs": ["FR-002"],
                        "depends": ["T001"],
                        "done_when": "test passes",
                        "status": "COMPLETED",
                    }
                ],
            ),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    ev_rel2 = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-203.json",
        evidence_id="EVD-203",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-002", "T002"],
        product_version="1.0.0",
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T002"],
            "product_version": "1.0.0",
            "evidence_records": [ev_rel2],
        },
    )
    driver.reply("verify-deliverable", result=fx["deliverable"])
    driver.reply("converge", result=fx["converge"])
    done = driver.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(
        re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-deliver-exit"
        and rec.get("status") == "completed"
        for sid, rec in step_results.items()
    ), f"validate-deliver-exit was skipped on round 2: {sorted(step_results)}"


def test_unified_sdd_accept_entry_blocks_missing_engineering_exit(project: Path) -> None:
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1")
    driver.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature"})
    halted = driver.reply(
        "prepare-acceptance",
        result={
            "outcome": "CONTRACT_UAT",
            "product_version": "1.0.1",
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
        },
    )
    assert halted["status"] == "failed"
    assert "MISSING_ENGINEERING_EXIT" in halted["error"]


def test_unified_sdd_accept_full_cycle_repair_reacceptance_and_exact_signoff(project: Path) -> None:
    # Stage v1.0.0 initial engineering exit AND v1.0.1 repaired exit/signoff fixtures
    deliver_100 = stage_deliver_exit(project, state_name="deliver-100-exit.json")
    fx = stage_accept_exit(project, findings=("F-001",), product_version="1.0.1", signoff_key="item_signoff", prefix="uacc")
    prepare_100 = {
        "outcome": "CONTRACT_UAT",
        "product_version": "1.0.0",
        "contract_id": "wrong-char-retry",
        "contract_revision": "v1",
        "engineering_exit_path": deliver_100["state_path"],
    }
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-ACC-1/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    bug_dec = stage_human_decision(
        project,
        decision_id="DEC-301",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-ACC-1",
        version="v1",
        target_files=[tasks_rel],
        included=["F-001"],
        rel_path="decisions/DEC-301-acc.json",
    )
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1")
    driver.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature"})
    driver.reply("prepare-acceptance", result=prepare_100)
    driver.reply("present-uat-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("report-deviations")
    bug_req = driver.reply("record-uat-feedback", result={"outcome": "DEVIATIONS_FOUND"})["request"]
    assert bug_req["role"] == "sdd-analyst" and bug_req["operation"] == "sdd.bug"
    driver.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    driver.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    driver.answer("approve-all")
    plan_req = driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec})["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-ACC-1/EVD-401.json",
        evidence_id="EVD-401",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.1",
            "evidence_records": [ev_rel],
        },
    )
    driver.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    driver.reply("converge", result={"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})
    # Handoff provides BOTH verified repair state AND fresh-version 1.0.1 READY_FOR_ACCEPTANCE exit -> deterministic NEEDS_REACCEPTANCE
    reaccept_req = driver.reply(
        "handoff-acceptance",
        result={**fx["verified"], "product_version": "1.0.1", "engineering_exit_path": fx["engineering_exit_path"]},
        evidence=[fx["verified_path"]],
    )["request"]
    assert reaccept_req["step_id"].startswith("prepare-acceptance")

    # Round 2: re-acceptance on fresh build 1.0.1 with exact item signoff
    driver.reply("prepare-acceptance", result=fx["prepare"])
    driver.reply("present-uat-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("pass-batch")
    gate = driver.reply("record-uat-feedback", result={"outcome": "NO_DEVIATIONS"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "confirm-signoff"
    driver.answer("signoff-item UAT-001 exclude UAT-002")
    driver.reply("record-signoff", result=fx["record_signoff"])
    done = driver.reply("closeout-accept", result=fx["accepted"], evidence=[fx["accepted_path"]])
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-accept-entry" and rec.get("status") == "completed" for sid, rec in step_results.items())
    assert any(re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-accept-repair-exit" and rec.get("status") == "completed" for sid, rec in step_results.items())
    assert any(re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-accept-exit" and rec.get("status") == "completed" for sid, rec in step_results.items())


def test_unified_sdd_standalone_bug_handoff_blocks_arbitrary_evidence(project: Path) -> None:
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-EXIT-BAD/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    bug_dec = stage_human_decision(
        project,
        decision_id="DEC-302",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-EXIT-BAD",
        version="v1",
        target_files=[tasks_rel],
        included=["F-001"],
        rel_path="decisions/DEC-302-bugbad.json",
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-EXIT-BAD/EVD-501.json",
        evidence_id="EVD-501",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    bogus = project / "bogus-bug.txt"
    bogus.write_text("not a state file", encoding="utf-8")

    bad = UnifiedDriver(project, "Fix standalone F-001")
    bad.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    bad.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    bad.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    bad.answer("approve-all")
    bad.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec})
    bad.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    bad.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    bad.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1", "evidence_records": [ev_rel]})
    bad.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    bad.reply("converge", result={"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})
    halted = bad.reply("handoff-acceptance", result={"outcome": "READY_FOR_ACCEPTANCE", "state_path": bogus.name}, evidence=[bogus.name])
    assert halted["status"] == "failed"
    assert "validate-remediation-exit" in halted["error"]


def test_unified_sdd_standalone_bug_handoff_passes_remediation_exit_guard(project: Path) -> None:
    fx = stage_accept_exit(project, findings=("F-001",), product_version="1.0.1", signoff_key="item_signoff", prefix="sbug")
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-EXIT-OK/tasks.md",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    bug_dec = stage_human_decision(
        project,
        decision_id="DEC-303",
        decision_kind="FIX_AUTHORIZATION",
        object_kind="acceptance_batch",
        object_id="BUG-EXIT-OK",
        version="v1",
        target_files=[tasks_rel],
        included=["F-001"],
        rel_path="decisions/DEC-303-bugok.json",
    )
    ev_rel = _write_task_evidence(
        project,
        "bugs/BUG-EXIT-OK/EVD-501.json",
        evidence_id="EVD-501",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"],
        product_version="1.0.1",
        object_kind="finding",
        object_id="F-001",
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )

    good = UnifiedDriver(project, "Fix standalone F-001 verified")
    good.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    good.reply("bug", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})
    good.reply("qa-bug-spec-review", result={"outcome": "PASS"})
    good.answer("approve-all")
    good.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "authorization_path": bug_dec})
    good.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    good.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    good.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1", "evidence_records": [ev_rel]})
    good.reply("verify-deliverable", result={"outcome": "DELIVERABLE_READY", "product_version": "1.0.1"})
    good.reply("converge", result={"outcome": "CONVERGED", "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}]})
    done = good.reply("handoff-acceptance", result=fx["verified"], evidence=[fx["verified_path"]])
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(good.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(
        re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-remediation-exit"
        and rec.get("status") == "completed"
        for sid, rec in step_results.items()
    )


def test_unified_sdd_standalone_audit_remediation_blocks_arbitrary_evidence(project: Path) -> None:
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project, state_name="sconv-bad-state.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(description="Remediate FR-001"), indent=2) + "\n", encoding="utf-8")
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-502.json",
        evidence_id="EVD-502",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
    )
    bogus = project / "bogus-conv.txt"
    bogus.write_text("not a state file", encoding="utf-8")

    bad = UnifiedDriver(project, "Audit and remediate FR-001")
    bad.reply("classify-goal", result={"outcome": "AUDIT", "context_kind": "feature", "audit_fix_requested": True})
    gate = bad.reply("audit-readonly", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "g-1"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "authorize-delivery"
    bad.answer("authorize-delivery")
    bad.bind_decision(fx["authorization_path"], "authorize-delivery")
    bad.reply("record-authorization", result=fx["auth"])
    bad.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "REMEDIATION"})
    bad.reply("qa-task-review", result={"outcome": "PASS"})
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(status="COMPLETED", description="Remediate FR-001"), indent=2) + "\n", encoding="utf-8")
    bad.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ev_rel]})
    bad.reply("verify-deliverable", result=fx["deliverable"])
    bad.reply("converge", result=fx["converge"])
    halted = bad.reply("handoff-acceptance", result={"outcome": "READY_FOR_ACCEPTANCE", "state_path": bogus.name}, evidence=[bogus.name])
    assert halted["status"] == "failed"
    assert "validate-remediation-exit" in halted["error"]


def test_unified_sdd_standalone_audit_remediation_passes_exit_guard(project: Path) -> None:
    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    fx = stage_deliver_exit(project, state_name="sconv-state.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(description="Remediate FR-001"), indent=2) + "\n", encoding="utf-8")
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-502.json",
        evidence_id="EVD-502",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
    )

    good = UnifiedDriver(project, "Audit and remediate FR-001 valid")
    good.reply("classify-goal", result={"outcome": "AUDIT", "context_kind": "feature", "audit_fix_requested": True})
    good.reply("audit-readonly", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "g-1"})
    good.answer("authorize-delivery")
    good.bind_decision(fx["authorization_path"], "authorize-delivery")
    good.reply("record-authorization", result=fx["auth"])
    good.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "REMEDIATION"})
    good.reply("qa-task-review", result={"outcome": "PASS"})
    tpath.write_text(json.dumps(make_deliver_exit_tasks_json(status="COMPLETED", description="Remediate FR-001"), indent=2) + "\n", encoding="utf-8")
    good.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "evidence_records": [ev_rel]})
    good.reply("verify-deliverable", result=fx["deliverable"])
    good.reply("converge", result=fx["converge"])
    done = good.reply("handoff-acceptance", result=fx["handoff"], evidence=[fx["state_path"]])
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(good.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(
        re.sub(r":\d+$", "", sid).split(":")[-1] == "validate-remediation-exit"
        and rec.get("status") == "completed"
        for sid, rec in step_results.items()
    )


def test_unified_sdd_research_dual_research_and_demo_blocks_report_only(project: Path) -> None:
    """One research spec yields RESEARCH + DEMO; report-only fails DEMO, runnable demo passes."""
    exp_dir = "tests/explore/EXP-002-dual"
    tasks_rel = _write_tasks_file(
        project,
        f"{exp_dir}/tasks.md",
        [
            "- [ ] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [ ] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    (project / exp_dir / "demo.py").write_text("print('ok')\n", encoding="utf-8")
    ta = {"test_id": "EXP-002", "asset_path": f"{exp_dir}/demo.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []}
    ev_research = _write_task_evidence(
        project, f"{exp_dir}/EVD-801.json", evidence_id="EVD-801", evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-002", "T001"], object_kind="experiment", object_id="EXP-002",
        method_kind="benchmark", test_asset=ta,
    )
    ev_demo = _write_task_evidence(
        project, f"{exp_dir}/EVD-802.json", evidence_id="EVD-802", evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-002", "T002"], object_kind="experiment", object_id="EXP-002",
        method_kind="demo_execution", demo_runnable=True, artifacts=[f"{exp_dir}/demo.py"], test_asset=ta,
    )
    exp_rev, exp_dec = stage_research_auth_pair(
        project,
        review_id="DEC-314",
        auth_id="DEC-304",
        object_id="EXP-002",
        version="v1",
        target_files=[tasks_rel],
        included=["EXP-002"],
        review_rel_path="decisions/DEC-314-exp2-review.json",
        auth_rel_path="decisions/DEC-304-exp2.json",
    )

    bad = UnifiedDriver(project, "Benchmark and demo offline speech")
    bad.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})
    bad.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir})
    bad.reply("qa-research-checklist-design", result={"outcome": "CHECKLIST_READY"})
    bad.reply("qa-research-spec-review", result={"outcome": "PASS"})
    bad.reply("qa-research-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    bad.answer("approve")
    bad.reply(
        "record-research-auth",
        result={
            "outcome": "AUTHORIZED",
            "review_approval_path": exp_rev,
            "authorization_path": exp_dec,
        },
    )
    bad.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "EXPERIMENT", "explore_dir": exp_dir})
    bad.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project, tasks_rel,
        [
            "- [X] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [X] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    halted = bad.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001", "T002"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/demo.py"], "evidence_records": [ev_research]})
    assert halted["status"] == "failed" and "WRONG_EVIDENCE_TYPE" in halted["error"]
    assert "cannot complete a Demo" in halted["error"]

    # Reset tasks unchecked for the passing run
    _write_tasks_file(
        project, tasks_rel,
        [
            "- [ ] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [ ] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    exp_rev_good, exp_dec_good = stage_research_auth_pair(
        project,
        review_id="DEC-315",
        auth_id="DEC-305",
        object_id="EXP-002",
        version="v1",
        target_files=[tasks_rel],
        included=["EXP-002"],
        review_rel_path="decisions/DEC-315-exp2ok-review.json",
        auth_rel_path="decisions/DEC-305-exp2ok.json",
    )
    good = UnifiedDriver(project, "Benchmark and demo offline speech with runnable demo")
    good.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})
    good.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir})
    good.reply("qa-research-checklist-design", result={"outcome": "CHECKLIST_READY"})
    good.reply("qa-research-spec-review", result={"outcome": "PASS"})
    good.reply("qa-research-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    good.answer("approve")
    good.reply(
        "record-research-auth",
        result={
            "outcome": "AUTHORIZED",
            "review_approval_path": exp_rev_good,
            "authorization_path": exp_dec_good,
        },
    )
    good.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "EXPERIMENT", "explore_dir": exp_dir})
    good.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project, tasks_rel,
        [
            "- [X] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [X] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    good.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001", "T002"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/demo.py"], "evidence_records": [ev_research, ev_demo]})
    good.reply("verify-experiment", result={"outcome": "DELIVERABLE_READY"})
    good.reply("converge-experiment", result={"outcome": "CONVERGED"})
    good.reply("evaluate-experiment", result={"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/demo.py"]}, evidence=[ev_research, ev_demo])
    done = good.reply("archive-experiment", result={"outcome": "FEASIBLE"})
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_mixed_dag_infeasible_blocks_dependent_and_preserves_independent(project: Path) -> None:
    from tests.workflows._exit_fixtures import make_tasks_json

    fx = stage_deliver_exit(project)
    mixed_vc = [
        {"condition_id": "FR-001/UNIT", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "passes"},
        {"condition_id": "FR-001/INTEGRATION", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T002", "depends": ["T002"], "done_when": "passes"},
        {"condition_id": "UAT-002/DELIVERABLE", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T002", "depends": ["T002"], "done_when": "passes"},
    ]
    tasks_rel = "specs/001-mixed/tasks.json"
    (project / tasks_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / tasks_rel).write_text(
        json.dumps(
            make_tasks_json(
                [
                    {"task_id": "T001", "task_type": "RESEARCH", "mode": "TECH", "description": "Test infeasible option", "refs": ["FR-001"], "depends": [], "done_when": "measured", "status": "COMPLETED"},
                    {"task_id": "T002", "task_type": "FEATURE", "description": "Build infeasible option", "refs": ["FR-001", "proto:retry-entry", "UAT-002"], "depends": ["T001"], "done_when": "passes"},
                    {"task_id": "T003", "task_type": "BUGFIX", "description": "Fix independent F-001", "refs": ["F-001"], "depends": [], "done_when": "regression passes"},
                ],
                verification_coverage=mixed_vc,
            ),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    # Only dependent T002 exists -> deterministic assign-tasks excludes T002 (RESEARCH_BLOCKED) -> NO_ASSIGNABLE_TASKS
    only_dep = "specs/001-mixed/tasks-dep-only.json"
    (project / only_dep).write_text(
        json.dumps(
            make_tasks_json(
                [
                    {"task_id": "T001", "task_type": "RESEARCH", "mode": "TECH", "description": "Test infeasible option", "refs": ["FR-001"], "depends": [], "done_when": "measured", "status": "COMPLETED"},
                    {"task_id": "T002", "task_type": "FEATURE", "description": "Build infeasible option", "refs": ["FR-001", "proto:retry-entry", "UAT-002"], "depends": ["T001"], "done_when": "passes"},
                ],
                verification_coverage=mixed_vc,
            ),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    contract_files = [
        "specs/001-wrong-char-retry/v1/contract.json",
        "specs/001-wrong-char-retry/v1/prototype.html",
        "specs/001-wrong-char-retry/v1/uat.json",
    ]
    mixed_rev = stage_human_decision(
        project,
        decision_id="DEC-316",
        decision_kind="REVIEW_APPROVAL",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=contract_files,
        included=["FR-001", "F-001"],
        rel_path="decisions/DEC-316-mixed-review.json",
    )
    mixed_dec = stage_human_decision(
        project,
        decision_id="DEC-306",
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=contract_files,
        included=["FR-001", "F-001"],
        prerequisites=["DEC-316"],
        rel_path="decisions/DEC-306-mixed-auth.json",
    )
    auth_res = {
        "outcome": "AUTHORIZED",
        "contract_path": fx["contract_path"],
        "review_approval_path": mixed_rev,
        "authorization_path": mixed_dec,
    }
    bad = UnifiedDriver(project, "Deliver infeasible dependent task only")
    bad.reply("classify-goal", result={"outcome": "DELIVER"})
    bad.answer("authorize-delivery")
    bad.bind_decision(mixed_dec, "authorize-delivery")
    bad.reply("record-authorization", result=auth_res)
    bad.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED", "research_conclusions": {"T001": "INFEASIBLE"}})
    bad.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": only_dep, "work_kind": "DELIVER"})
    partial_or_done = bad.reply("qa-task-review", result={"outcome": "PASS"})
    # T001 is already completed, T002 is blocked by T001:INFEASIBLE -> PARTIAL without dispatching sdd-implementer
    assert partial_or_done["type"] == "done" and partial_or_done["status"] == "completed"
    assert "sdd-implementer" not in bad.dispatched_roles()

    # With independent T003 present -> deterministic assign-tasks excludes T002 and assigns ONLY T003 with bugfix guide
    ok = UnifiedDriver(project, "Deliver independent authorized task alongside infeasible research")
    ok.reply("classify-goal", result={"outcome": "DELIVER"})
    ok.answer("authorize-delivery")
    ok.bind_decision(mixed_dec, "authorize-delivery")
    ok.reply("record-authorization", result=auth_res)
    ok.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED", "research_conclusions": {"T001": "INFEASIBLE"}})
    ok.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = ok.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"
    assert '"assigned_tasks": ["T003"]' in impl_req["args"]
    assert '"excluded_tasks": ["T002"]' in impl_req["args"]
    assert '[".sdd/commands/implement/guides/bugfix.md"]' in impl_req["args"]
    assert "RESEARCH_BLOCKED:T001:INFEASIBLE" in impl_req["args"]
