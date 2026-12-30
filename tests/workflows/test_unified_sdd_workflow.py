"""End-to-end orchestration and regression tests for the unified workflows/sdd/workflow.yml (v2.0)."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from sdd_workflow.core.install import core_install
from tests.governance import apply_proposal, proposal, ratify
from sdd_workflow.workflows.command_next import next_action
from sdd_workflow.workflows.engine import RunState, WorkflowDefinition, WorkflowEngine, validate_workflow
from sdd_workflow.workflows.handoff import build_outcome
from sdd_workflow.workflows.step.gate import GateResponse
from tests.workflows._exit_fixtures import add_ui_evidence, reference_delivery, specialist_report

REPO_ROOT = Path(__file__).resolve().parents[2]
RULES_VERSION = json.loads((REPO_ROOT / "contracts/domain-rules.json").read_text(encoding="utf-8"))["rules_version"]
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
    vc: list[dict] = []
    if kind in {"bug", "refactor", "experiment"}:
        for t in tasks:
            tid = t["task_id"]
            src_id = (t.get("refs") or [tid])[0]
            if t.get("task_type") == "BUGFIX":
                vc.append({"condition_id": f"{src_id}/REGRESSION", "source_id": src_id, "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": tid, "depends": [], "done_when": t["done_when"]})
            elif t.get("task_type") == "REFACTOR":
                vc.append({"condition_id": f"{src_id}/BEHAVIOR", "source_id": src_id, "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": tid, "depends": [], "done_when": t["done_when"]})
                vc.append({"condition_id": f"{src_id}/INTEGRATION", "source_id": src_id, "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": tid, "depends": [tid], "done_when": t["done_when"]})
                vc.append({"condition_id": f"{src_id}/TGT-001/INTEGRATION", "source_id": src_id, "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": tid, "depends": [tid], "done_when": t["done_when"]})
            elif t.get("task_type") == "DEMO":
                vc.append({"condition_id": f"{src_id}/DELIVERABLE", "source_id": src_id, "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": tid, "depends": [], "done_when": t["done_when"]})
    if tasks and kind in {"bug", "refactor", "experiment"}:
        t = next((t for t in tasks if t["task_type"] != "RESEARCH"), tasks[0])
        t["refs"].append("GOV-PHASE")
        vc.append({"condition_id": "GOV-PHASE/DELIVERABLE", "source_id": "GOV-PHASE", "kind": "OBJECTIVE",
                   "layer": "DELIVERABLE", "responsible_task": t["task_id"], "depends": [], "done_when": "Verify phase compatibility"})
    doc = make_tasks_json(tasks, kind=kind, verification_coverage=vc, **extra_ctx)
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
    contract_ref: dict | None = None,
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
            "contract_ref": contract_ref,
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
    g1_binding = sr.get("scope-baseline", {}).get("output", {}).get("data", {}).get("snapshot", {}).get("context", {})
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
                        "prototype_refs": proto_anchors if proto_app == "REQUIRED" else [],
                    }
                ],
            }
            (root / u_rel).write_text(json.dumps(uat_doc, indent=2) + "\n", encoding="utf-8")
            digests = {u_rel: "sha256:" + hashlib.sha256((root / u_rel).read_bytes()).hexdigest()}
            if proto_app == "REQUIRED":
                digests[p_rel] = "sha256:" + hashlib.sha256((root / p_rel).read_bytes()).hexdigest()
            summary = g1_binding.get("requirement_summary")
            if isinstance(summary, dict):
                g1_binding = {**summary, **g1_binding}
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
                        "rules_version": RULES_VERSION,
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
                "domain_rules_version": RULES_VERSION,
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
                        "comparison": {"locale": "en", "viewports": ["1280x800"], "allowed_variation": "None"},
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
            "experiment_id": out.get("experiment_id") or exp_dir.split("/")[-1][:7],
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

    if step in {"bug", "bug-triage", "bug-revise"} and out.get("outcome") == "FIX_REQUIRED" and not (out.get("bug_package") or out.get("package_path")):
        acc_rel = str((sr.get("collect-uat-feedback", {}).get("output", {}).get("persisted") or {}).get("acceptance_path") or "")
        if acc_rel and (root / acc_rel).is_file():
            try:
                acc_doc = json.loads((root / acc_rel).read_text(encoding="utf-8"))
                rds = [r for r in (acc_doc.get("rounds") or ()) if isinstance(r, dict)]
                if rds and rds[-1].get("findings"):
                    return out
            except (OSError, ValueError):
                pass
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
    snapshot = sr.get("review-scope", {}).get("output", {}).get("data", {})
    g1_binding = snapshot.get("snapshot", {}).get("context", {})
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
    elif step == "qa-research-review":
        target_kind = "research"
        res = sr.get("research-revise", {}).get("output", {}).get("result") or sr.get("research", {}).get("output", {}).get("result") or {}
        target_rel = str(res.get("package_path") or "")
    elif step == "qa-refactor-review":
        target_kind = "refactor"
        res = sr.get("refactor-revise", {}).get("output", {}).get("result") or sr.get("refactor", {}).get("output", {}).get("result") or {}
        target_rel = str(res.get("work_package") or res.get("package_path") or "")
    elif step == "qa-bug-review":
        target_kind = "bug"
        res = sr.get("bug-revise", {}).get("output", {}).get("result") or sr.get("bug-triage", {}).get("output", {}).get("result") or sr.get("bug", {}).get("output", {}).get("result") or {}
        target_rel = str(res.get("bug_package") or res.get("package_path") or res.get("acceptance_path") or (sr.get("collect-uat-feedback", {}).get("output", {}).get("persisted") or {}).get("acceptance_path") or "")

    target_doc = None
    uat_doc = None
    live_digest = ""
    live_rev = ""
    if target_rel and (root / target_rel).is_file():
        live_digest = "sha256:" + hashlib.sha256((root / target_rel).read_bytes()).hexdigest()
        if target_rel.lower().endswith(".json"):
            target_doc = json.loads((root / target_rel).read_text(encoding="utf-8"))
            if target_kind == "bug":
                import sys as _sys
                if str(REPO_ROOT / "scripts" / "python") not in _sys.path:
                    _sys.path.insert(0, str(REPO_ROOT / "scripts" / "python"))
                import contract_check as _cc_n
                target_doc = _cc_n._normalize_bug_source_doc(target_doc)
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
        if set(xr["domain_ids"]).issubset(dset):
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
        "rules_version": RULES_VERSION,
        "independent_domains": domains,
        "coverage_items": items,
        "critical_open_count": 0,
        "unresolved_conflicts": [],
    }
    if target_doc and (target_doc.get("prototype") or {}).get("comparison"):
        rep["ui_checks"] = [
            dict(uat_id=sc["uat_id"], viewport="1280x800", locale="en", role=sc["role"],
                 visual="PASSED", behavior="PASSED", observed="Main view displays the expected result.")
            for sc in uat_doc["scenarios"] if sc["prototype_refs"]
        ]
    if live_digest:
        rep["target_digest"] = live_digest
    if live_rev:
        rep["target_revision"] = live_rev
    if snapshot and step in {"qa-spec-review", "upstream-qa-spec-review"}:
        rep["scope_snapshot_digest"] = snapshot["scope_snapshot_digest"]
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
        auto_qa_coverage: bool = True,
        delivery_intent: str = "ask",
    ):
        self.root = root
        self.auto_qa_coverage = auto_qa_coverage
        definition = WorkflowDefinition.from_yaml(SDD_WORKFLOW_PATH)
        assert validate_workflow(definition) == []
        state = self.engine().execute(definition, {"goal": goal, "delivery_intent": delivery_intent})
        self.run = state.run_id
        self.state_path = state.runs_dir / "state.json"
        self.last_gate: dict | None = None
        self.gates_by_step: dict[str, dict] = {}

    def engine(self) -> WorkflowEngine:
        return WorkflowEngine(self.root, allow_gate_prompt=False)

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
                step in {"qa-spec-review", "qa-research-review", "qa-refactor-review", "qa-bug-review", "upstream-qa-spec-review"}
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
            outcome = build_outcome(
                request["request_id"],
                status,
                evidence=evidence,
                result=result,
                invoked_role=role,
                invoked_mode=mode,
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

    def answer(self, option: str) -> dict:
        action = self.next()
        assert action["type"] == "gate", f"Expected gate, got {action}"
        gate = action["gate"]
        gate_id = gate["gate_id"]
        step_base = re.sub(r":\d+$", "", gate["step_id"]).split(":")[-1]
        self.last_gate = gate
        self.gates_by_step[step_base] = gate
        self.engine().resume(self.run, gate_response=GateResponse(gate_id, option))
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
    ratify(tmp_path)
    return tmp_path


def test_unified_sdd_specify_approves_without_tasks_or_implement(project: Path) -> None:
    driver = UnifiedDriver(project, "Define wrong-char retry spec v1")
    req_gate = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "scope_included": ["Deliver feature"],
            "scope_excluded": [],
        },
    )
    gov_req = req_gate["request"]
    assert gov_req["role"] == "sdd-architect" and gov_req["operation"] == "sdd.govern" and gov_req["mode"] == "PROPOSE"
    req = driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})["request"]
    assert req["role"] == "sdd-analyst" and req["operation"] == "sdd.specify" and req["mode"] == "AUTHOR"

    qa_review = driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "prototype_applicability": "REQUIRED",
            "prototype_path": "specs/001-fixture/v1/prototype.html",
            "contract_revision": "v1",
            "contract_id": "fixture",
            "scope_included": ["Deliver feature"],
            "scope_excluded": [],
        },
    )["request"]
    assert qa_review["role"] == "sdd-qa" and qa_review["operation"] == "sdd.analyze" and qa_review["mode"] == "SPEC_REVIEW"

    gate = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-prototype"
    assert "approve-and-build" in gate["gate"]["options"]
    auth_gate = driver.answer("confirm-prototype")
    assert json.loads((project / "specs/001-fixture/v1/contract.json").read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"
    done = auth_gate
    assert done["type"] == "done" and done["status"] == "completed"
    roles = driver.dispatched_roles()
    assert "sdd-analyst" in roles and "sdd-architect" in roles and "sdd-qa" in roles
    assert "sdd-planner" not in roles
    assert "sdd-implementer" not in roles
    decs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((project / "decisions").glob("DEC-*.json"))]
    assert {d["decision_kind"] for d in decs} == {"GOVERNANCE_DECISION", "REVIEW_APPROVAL"}


@pytest.mark.parametrize("qa_outcome", ["DELIVERABLE_READY", "BLOCKED", "NEEDS_EVIDENCE"])
def test_unified_sdd_research_experiment_runs_unified_loop_and_validates_isolation(project: Path, qa_outcome: str) -> None:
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
    assert req["role"] == "sdd-architect" and req["operation"] == "sdd.research" and req["mode"] == "INVESTIGATE"

    driver.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir, "experiment_id": "EXP-001"})
    driver.reply("qa-research-review", result={"outcome": "PASS"})
    plan_req = driver.answer("approve")["request"]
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
            "test_reports": [specialist_report(project, "EXP-001", "DELIVERABLE", source=f"{exp_dir}/probe.py")],
            "evidence_records": [ev_rel],
        },
    )["request"]
    assert verify_req["role"] == "sdd-qa" and verify_req["operation"] == "sdd.converge" and verify_req["mode"] == "VERIFY"

    response = driver.reply("converge", result={"outcome": qa_outcome, "evidence_refs": [ev_rel]})
    if qa_outcome != "DELIVERABLE_READY":
        steps = json.loads(driver.state_path.read_bytes())["step_results"]
        assert "evaluate-experiment" not in steps
        assert steps["evaluate-cycle"]["output"]["data"]["outcome"] == "BLOCKED"
        return
    eval_req = response["request"]
    assert eval_req["role"] == "sdd-architect" and eval_req["operation"] == "sdd.research" and eval_req["mode"] == "EVALUATE"

    done = driver.reply(
        "evaluate-experiment",
        result={"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/probe.py", ev_rel]},
        evidence=[ev_rel],
    )
    assert done["type"] == "done" and done["status"] == "completed"
    assert not (project / ".sdd" / "feature.json").exists()
    steps = json.loads(driver.state_path.read_bytes())["step_results"]
    assert steps["evaluate-cycle"]["output"]["data"]["outcome"] == "FEASIBLE"


@pytest.mark.parametrize("owner", ["implement", "split", "qa"])
@pytest.mark.parametrize("resume", [False, True])
def test_unified_sdd_deliver_reuses_contract_and_passes_validate_exit(project: Path, owner: str, resume: bool) -> None:
    from tests.workflows._exit_fixtures import reference_plan, split_reports

    fx = reference_delivery(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Deliver specs/001-wrong-char-retry/v1")
    gate = driver.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "context_kind": "feature",
            "contract_path": fx["contract_path"],
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "scope_included": fx["auth"]["scope"]["included"],
            "scope_excluded": fx["auth"]["scope"]["excluded"],
        },
    )
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "authorize-delivery"
    plan_req = driver.answer("authorize-delivery")["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"

    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"

    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-201.json",
        evidence_id="EVD-201",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
        contract_ref={"contract_id": "wrong-char-retry", "revision": "v1"},
    )
    reports = split_reports(project, fx["converge"]["test_reports"][0])
    completion = fx["converge"]["test_reports"][1]
    impl_reports = [] if owner == "qa" else reports[:1] if owner == "split" else reports
    fx["converge"]["test_reports"] = [] if owner == "implement" else reports[1:] if owner == "split" else reports
    impl_reports = [*impl_reports, completion]
    if resume:
        driver.reply("implement", result={"outcome": "NEEDS_PREREQUISITES", "gap_fingerprint": "test-gap"})
        driver.reply("derive-prerequisites", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel})
        driver.reply("investigate-gap", result={"outcome": "FEASIBLE"})
        driver.reply("qa-prereq-review", result={"outcome": "PASS"})
    tpath.write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    verify = driver.reply(
        "resume-implement" if resume else "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "evidence_records": [ev_rel],
            "test_reports": impl_reports,
        },
    )
    args = json.loads(verify["request"]["args"])
    assert args["evidence_records"] == [ev_rel]
    assert args["test_reports"] == impl_reports
    done = driver.reply("converge", result=fx["converge"])
    assert done["type"] == "done" and done["status"] == "completed"
    assert (project / "evidence/state/deliver-exit.json").is_file()
    # Only CLASSIFY ran for sdd.specify; never AUTHOR
    assert not any(
        req.get("operation") == "sdd.specify" and req.get("mode") == "AUTHOR"
        for req in driver.dispatched_requests()
    )


@pytest.mark.parametrize("omit", [None, "metric", "phase"])
def test_unified_sdd_refactor_passes_dual_baseline_exit(project: Path, omit: str | None) -> None:
    closeout_rel, closeout_res, ev_paths = _stage_refactor_closeout(project)
    tasks_rel = _write_tasks_file(
        project,
        "refactors/REF-001/v1/tasks.md",
        ["- [ ] T001 [REFACTOR] Align module | Refs: REF-001 | Depends: none | Done when: baselines hold"],
    )
    driver = UnifiedDriver(project, "Refactor src/app.py responsibility")
    ref_req = driver.reply("classify-goal", result={"outcome": "REFACTOR", "context_kind": "refactor"})["request"]
    assert ref_req["role"] == "sdd-architect" and ref_req["operation"] == "sdd.refactor"

    driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001"})
    gate = driver.reply("qa-refactor-review", result={"outcome": "PASS"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-refactor-plan"
    plan_req = driver.answer("approve")["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"

    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "REFACTOR"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project,
        tasks_rel,
        ["- [X] T001 [REFACTOR] Align module | Refs: REF-001 | Depends: none | Done when: baselines hold"],
    )
    report = specialist_report(project, "REF-001", "INTEGRATION", source="src/app.py")
    report["case_bindings"] = [b for b in report["case_bindings"] if b["test_id"] != omit]
    result = driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "test_reports": [report],
            "evidence_records": ev_paths,
        },
    )
    if omit:
        assert result.get("status") == "failed" and "MISSING_REQUIRED_VERIFICATION" in result["error"]
        return
    done = driver.reply("converge", result=closeout_res, evidence=[closeout_rel])
    assert done["type"] == "done" and done["status"] == "completed"
    saved = json.loads((project / "evidence/state/refactor-exit.json").read_bytes())
    assert {c["condition_ref"] for c in saved["domain_result"]["required_conditions"]} == {
        "REF-001", "REF-001/TGT-001", "GOV-PHASE",
    }
    from sdd_workflow.workflows.step.validate import _load_contract_check

    steps = json.loads(driver.state_path.read_bytes())["step_results"]
    result = _load_contract_check().check_refactor_exit(project, inputs={
        "acceptance_version": 1, "plan_review": steps["validate-task-review"]["output"]["data"],
        "authorization": steps["review-refactor-plan"]["output"]["persisted"]["decision_path"],
        "closeout": closeout_res, "closeout_evidence": [closeout_rel],
        "deliverable": {"product_version": "1.0.0", "evidence_records": ev_paths},
    })
    assert any("REF-001/TGT-001" in v["message"] for v in result["violations"])


def test_unified_sdd_standalone_bug_remediation_and_outside_loop_exit(project: Path) -> None:
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-001/tasks.md",
        [
            "- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes",
            "- [ ] T002 [BUGFIX] Excluded task | Refs: F-002 | Depends: none | Done when: deferred",
        ],
    )
    driver = UnifiedDriver(project, "Fix crash F-001")
    bug_req = driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})["request"]
    assert bug_req["role"] == "sdd-architect" and bug_req["operation"] == "sdd.bug"
    driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-001", "findings": ["F-001", "F-002"]})
    gate = driver.reply("qa-bug-review", result={"outcome": "PASS"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-bug-triage"
    plan_req = driver.answer("approve-partial")["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"

    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX", "excluded_tasks": ["T002"]})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"
    impl_args = json.loads(impl_req["args"])
    assert impl_args["assigned_tasks"] == ["T001"]
    assert impl_args["required_guides"] == [".sdd/commands/implement/guides/bugfix.md"]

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
            "test_reports": [specialist_report(project, "F-001", "UNIT", version="1.0.1")],
            "evidence_records": [ev_rel],
        },
    )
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
    exit_driver = UnifiedDriver(project, "Fix crash F-001 hitting scope question")
    exit_driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    exit_driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-001B", "findings": ["F-001"]})
    exit_driver.reply("qa-bug-review", result={"outcome": "PASS"})
    exit_driver.answer("approve-all")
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
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: test passes"],
    )
    empty = UnifiedDriver(project, "Fix F-001")
    empty.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    empty.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-002", "findings": ["F-001"]})
    empty.reply("qa-bug-review", result={"outcome": "PASS"})
    empty.answer("approve-all")
    empty.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX", "excluded_tasks": ["T001"]})
    done_empty = empty.reply("qa-task-review", result={"outcome": "PASS"})
    assert done_empty["type"] == "done" and done_empty["status"] == "completed"
    assert "sdd-implementer" not in empty.dispatched_roles()
    sr = json.loads(empty.state_path.read_text(encoding="utf-8"))["step_results"]
    assign_out = next(v["output"]["data"] for k, v in sr.items() if re.sub(r":\d+$", "", k).split(":")[-1] == "assign-tasks")
    eval_out = next(v["output"]["data"] for k, v in sr.items() if re.sub(r":\d+$", "", k).split(":")[-1] == "evaluate-cycle")
    assert assign_out["outcome"] == "NO_ASSIGNABLE_TASKS"
    assert eval_out["outcome"] == "NO_ASSIGNABLE_TASKS"


def test_unified_sdd_deliver_remediation_round_two_still_runs_deliver_exit(project: Path) -> None:
    """Bug A regression: round-2 REMEDIATION_REQUIRED must still execute persist-deliver-exit."""
    from tests.workflows._exit_fixtures import reference_plan

    fx = reference_delivery(project)
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = project / tasks_rel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Deliver specs/001-wrong-char-retry/v1 with remediation")
    driver.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "context_kind": "feature",
            "contract_path": fx["contract_path"],
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "scope_included": fx["auth"]["scope"]["included"],
            "scope_excluded": fx["auth"]["scope"]["excluded"],
        },
    )
    driver.answer("authorize-delivery")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    tpath.write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    ev_rel = _write_task_evidence(
        project,
        "specs/001-wrong-char-retry/v1/EVD-202.json",
        evidence_id="EVD-202",
        evidence_kind="REGRESSION_CHECK",
        target_refs=["FR-001", "T001"],
        product_version="1.0.0",
        contract_ref={"contract_id": "wrong-char-retry", "revision": "v1"},
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.0",
            "test_reports": [fx["converge"]["test_reports"][1]],
            "evidence_records": [ev_rel],
        },
    )
    # Round 1 converge requests remediation -> loops back automatically to tasks-remediate
    remed_req = driver.reply("converge", result={"outcome": "REMEDIATION_SPEC_READY", "gap_fingerprint": "r1-gap"})["request"]
    assert remed_req["role"] == "sdd-planner" and remed_req["operation"] == "sdd.tasks" and remed_req["mode"] == "REMEDIATE"

    tpath.write_text(
        json.dumps(
            reference_plan(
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
            reference_plan(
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
        contract_ref={"contract_id": "wrong-char-retry", "revision": "v1"},
    )
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T002"],
            "product_version": "1.0.0",
            "test_reports": [fx["converge"]["test_reports"][1]],
            "evidence_records": [ev_rel2],
        },
    )
    done = driver.reply("converge", result=fx["converge"])
    assert done["type"] == "done" and done["status"] == "completed"
    step_results = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]
    assert any(
        re.sub(r":\d+$", "", sid).split(":")[-1] == "persist-deliver-exit"
        and rec.get("status") == "completed"
        for sid, rec in step_results.items()
    ), f"persist-deliver-exit was skipped on round 2: {sorted(step_results)}"
    assert (project / "evidence/state/deliver-exit.json").is_file()


def test_unified_sdd_accept_entry_blocks_missing_engineering_exit(project: Path) -> None:
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1")
    halted = driver.reply(
        "classify-goal",
        result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": "missing-exit.json"},
    )
    assert halted["status"] == "failed"
    assert "MISSING_ENGINEERING_EXIT" in halted["error"]


def test_unified_sdd_accept_full_cycle_repair_reacceptance_and_exact_signoff(project: Path) -> None:
    deliver_100 = reference_delivery(project, state_name="deliver-100-exit.json")
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1")
    gate = driver.reply(
        "classify-goal",
        result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]},
    )
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "collect-uat-feedback"
    signoff_gate = driver.answer("pass-batch UAT-001")
    assert signoff_gate["type"] == "gate" and signoff_gate["gate"]["step_id"] == "confirm-signoff"
    blocked = driver.answer("signoff-release")
    assert blocked["status"] == "failed" and "UNRESOLVED_ACCEPTANCE_ITEMS" in blocked["error"]
    ledger_path = project / "specs/001-wrong-char-retry/v1/acceptance.json"
    assert ledger_path.is_file()
    assert not (project / "specs/wrong-char-retry/acceptance.json").exists()
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    schema = json.loads((REPO_ROOT / "contracts" / "acceptance-ledger.schema.json").read_text(encoding="utf-8"))
    assert set(schema["required"]) <= set(ledger) and set(ledger) <= set(schema["properties"])
    assert len(ledger["rounds"]) == 1
    rnd = ledger["rounds"][0]
    round_schema = schema["properties"]["rounds"]["items"]
    assert set(round_schema["required"]) <= set(rnd) and set(rnd) <= set(round_schema["properties"])
    assert isinstance(rnd.get("gate_id"), str) and rnd["gate_id"]
    assert [row["uat_id"] for row in rnd["uat_progress"]] == ["UAT-001", "UAT-002"]
    assert {row["uat_id"]: row["status"] for row in rnd["uat_progress"]} == {
        "UAT-001": "FEEDBACK_PASSED",
        "UAT-002": "PENDING",
    }
    # Replaying the exact same gate_id must be idempotent without appending a duplicate round
    from sdd_workflow.workflows.base import StepContext
    from sdd_workflow.workflows.step.gate import _execute_record_uat_round

    replay = _execute_record_uat_round(
        {
            "path": "specs/001-wrong-char-retry/v1/acceptance.json",
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "product_version": "1.0.0",
            "uat_path": "specs/001-wrong-char-retry/v1/uat.json",
        },
        project,
        StepContext(project_root=str(project)),
        "pass-batch UAT-001",
        {"gate_id": rnd["gate_id"]},
    )
    assert replay["idempotent"] is True and replay["round_id"] == 1
    assert len(json.loads(ledger_path.read_text(encoding="utf-8"))["rounds"]) == 1
    # Unknown UAT scenario IDs must be rejected before mutating the ledger
    with pytest.raises(ValueError, match="Unknown UAT scenario ID"):
        _execute_record_uat_round(
            {
                "path": "specs/001-wrong-char-retry/v1/acceptance.json",
                "contract_id": "wrong-char-retry",
                "contract_revision": "v1",
                "product_version": "1.0.0",
                "uat_path": "specs/001-wrong-char-retry/v1/uat.json",
            },
            project,
            StepContext(project_root=str(project)),
            "pass-batch UAT-999",
            {"gate_id": "gate-unknown-uat"},
        )
    # Exact partial signoff for UAT-001 excluding pending UAT-002 succeeds.
    partial = UnifiedDriver(project, "Accept wrong-char-retry@v1 partial item")
    partial.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]})
    partial.answer("pass-batch UAT-001")
    done = partial.answer("signoff-item UAT-001 exclude UAT-002")
    assert done["type"] == "done" and done["status"] == "completed"
    acc_exit = json.loads((project / "evidence/state/accept-exit.json").read_text(encoding="utf-8"))
    assert acc_exit["domain_result"]["outcome"] == "ACCEPTED"
    assert acc_exit["human_decision_state"] == "PARTIAL_APPROVED"
    assert acc_exit["domain_result"]["scope"]["signoff_granularity"] == "ITEM"
    assert acc_exit["domain_result"]["remaining_items"] == ["UAT-002"]
    decs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((project / "decisions").glob("DEC-*.json"))]
    assert any(d["decision_kind"] == "ACCEPTANCE_SIGNOFF" for d in decs)


def test_unified_sdd_accept_pause_and_unresolved_ledger_findings(project: Path) -> None:
    import sys

    if str(REPO_ROOT / "scripts" / "python") not in sys.path:
        sys.path.insert(0, str(REPO_ROOT / "scripts" / "python"))
    import contract_check as cc

    deliver_100 = reference_delivery(project, state_name="deliver-100-pause.json")
    # Case A: pause at confirm-signoff (both workflow E2E and direct check_accept_exit call)
    driver_a = UnifiedDriver(project, "Accept wrong-char-retry@v1 pause after pass-batch")
    driver_a.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]})
    driver_a.answer("pass-batch UAT-001")
    done_a = driver_a.answer("pause")
    assert done_a["type"] == "done" and done_a["status"] == "completed"
    exit_a = json.loads((project / "evidence/state/accept-exit.json").read_text(encoding="utf-8"))
    assert exit_a["domain_result"]["outcome"] == "PAUSED"
    assert exit_a["human_decision_state"] == "PENDING"
    state_a = json.loads(driver_a.state_path.read_text(encoding="utf-8"))
    persisted_round = state_a["step_results"]["collect-uat-feedback"]["output"]["persisted"]
    direct = cc.check_accept_exit(project, inputs={"feedback_choice": "pass-batch UAT-001", "signoff_choice": "pause", "record_signoff": persisted_round, "engineering_exit_path": deliver_100["state_path"]})
    assert direct["valid"] is True and direct["outcome"] == "PAUSED"

    # Case B: direct pause at collect-uat-feedback
    driver_b = UnifiedDriver(project, "Accept wrong-char-retry@v1 pause immediately")
    driver_b.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]})
    done_b = driver_b.answer("pause")
    assert done_b["type"] == "done" and done_b["status"] == "completed"
    exit_b = json.loads((project / "evidence/state/accept-exit.json").read_text(encoding="utf-8"))
    assert exit_b["domain_result"]["outcome"] == "PAUSED"

    # Case C: deferred finding in acceptance ledger blocks signoff-release
    ledger_path = project / "specs/001-wrong-char-retry/v1/acceptance.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    ledger["rounds"].append({
        "round_id": len(ledger["rounds"]) + 1,
        "product_version": "1.0.0",
        "contract_revision": "v1",
        "uat_progress": [{"uat_id": "UAT-001", "status": "FEEDBACK_PASSED"}, {"uat_id": "UAT-002", "status": "FEEDBACK_PASSED"}],
        "findings": [{"finding_id": "F-001", "disposition": "DEFER"}],
    })
    ledger_path.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
    driver_c = UnifiedDriver(project, "Accept wrong-char-retry@v1 with deferred finding")
    driver_c.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]})
    driver_c.answer("pass-batch")
    blocked_c = driver_c.answer("signoff-release")
    assert blocked_c["status"] == "failed" and "UNRESOLVED_ACCEPTANCE_ITEMS" in blocked_c["error"]


def test_unified_sdd_accept_report_deviations_routes_to_bug_triage(project: Path) -> None:
    deliver_100 = reference_delivery(project, state_name="deliver-100-dev.json")
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1 with deviations")
    gate = driver.reply(
        "classify-goal",
        result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]},
    )
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "collect-uat-feedback"
    feedback_text = "report-deviations UAT-001: incorrect result"
    bug_req = driver.answer(feedback_text)["request"]
    assert bug_req["role"] == "sdd-architect" and bug_req["operation"] == "sdd.bug" and bug_req["mode"] == "TRIAGE"
    assert feedback_text in bug_req["args"]
    ledger_path = project / "specs/001-wrong-char-retry/v1/acceptance.json"
    assert ledger_path.is_file()
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert {row["uat_id"]: row["status"] for row in ledger["rounds"][0]["uat_progress"]} == {
        "UAT-001": "DEVIATION",
        "UAT-002": "PENDING",
    }
    done = driver.reply("bug-triage", result={"outcome": "NO_FIX_REQUIRED", "summary": "No code defect"})
    assert done["type"] == "done" and done["status"] == "completed"


def _verify_repaired_product(root, result):
    from tests.workflows._exit_fixtures import REFERENCE_CONDITIONS, reference_report

    report = result["test_reports"][0]
    report["case_bindings"] = [{"test_id": "tests.unit.test_retry::test_f_001_reg", "layer": "UNIT", "condition_refs": ["F-001"]}]
    report["environment"] = result["evidence_records"][0]["environment"]
    report["source_digests"] = {"src/hanzi_practice/retry.py": _sha256_file(root / "src/hanzi_practice/retry.py")}
    updated = reference_report(root, version=result["product_version"])
    updated.update(environment=report["environment"], source_digests=report["source_digests"])
    result["test_reports"].append(updated)
    for layer, refs in REFERENCE_CONDITIONS.items():
        for ref in refs:
            item = {"condition_ref": ref, "layer": "HUMAN_JUDGMENT" if layer == "HUMAN" else layer}
            result["required_conditions"].append(item)
            result["required_verifications"].append(item if layer == "HUMAN" else {**item, "tests": [f"reference-{layer}"]})


@pytest.mark.parametrize("omit_check", [False, True])
def test_unified_sdd_accept_post_repair_reacceptance_loop_and_signoff(project: Path, omit_check: bool) -> None:
    from tests.workflows._exit_fixtures import _write_junit

    deliver_100 = reference_delivery(project, state_name="deliver-100-repair.json")
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1 repair cycle")
    gate = driver.reply(
        "classify-goal",
        result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]},
    )
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "collect-uat-feedback"
    bug_req = driver.answer("report-deviations UAT-001: broken")["request"]
    assert bug_req["operation"] == "sdd.bug" and bug_req["mode"] == "TRIAGE"
    driver.reply(
        "bug-triage",
        result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-001", "findings": [{"finding_id": "F-001", "finding_nature": "DEFECT", "disposition": "FIX", "reproduction_evidence": "REPRODUCED"}]},
    )
    driver.reply("qa-bug-review", result={"outcome": "PASS"})
    tasks_rel = _write_tasks_file(
        project,
        "bugs/BUG-001/tasks.json",
        ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    driver.answer("approve-all")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project,
        "bugs/BUG-001/tasks.json",
        ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"],
    )
    j101_dig = _write_junit(
        project,
        "junit-1.0.1.xml",
        [("tests.unit.test_retry", "test_f_001_reg", "PASSED")],
    )
    evd = json.loads(json.dumps(deliver_100["converge"]["evidence_records"][0]))
    evd["evidence_id"] = "EVD-101"
    evd["evidence_kind"] = "REGRESSION_CHECK"
    evd["subject"] = {"object_kind": "finding", "object_id": "F-001", "target_refs": ["F-001", "T001"]}
    evd["version_binding"]["product_version"]["version_id"] = "1.0.1"
    evd["method"] = {"kind": "automated_test", "command_or_steps": "pytest tests.unit.test_retry::test_f_001_reg", "reproducible": True}
    evd["actual_result"]["before_after"] = {
        "before_status": "FAILED",
        "after_status": "PASSED",
        "before_product_version": "1.0.0",
        "after_product_version": "1.0.1",
        "finding_refs": ["F-001"],
        "comparable_conditions": True,
    }
    evd_rel = "evidence/implement/EVD-101.json"
    (project / evd_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / evd_rel).write_text(json.dumps(evd), encoding="utf-8")
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": "1.0.1",
            "test_reports": [specialist_report(project, "F-001", "UNIT", version="1.0.1",
                                                source="src/hanzi_practice/retry.py", env=evd["environment"])],
            "evidence_records": [evd],
        },
        evidence=[tasks_rel, evd_rel],
    )
    uat_evd = json.loads(json.dumps(deliver_100["converge"]["evidence_records"][0]))
    uat_evd["evidence_id"] = "EVD-102"
    uat_evd["version_binding"]["product_version"]["version_id"] = "1.0.1"
    conv_101 = {
        "outcome": "CONVERGED",
        "product_version": "1.0.1",
        "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}],
        "required_verifications": [
            {"condition_ref": "F-001", "layer": "UNIT", "tests": ["tests.unit.test_retry::test_f_001_reg"]},
            {"condition_ref": "UAT-001", "layer": "DELIVERABLE", "evidence_refs": ["EVD-102"]},
        ],
        "test_reports": [
            {
                "report_id": "RUN-101",
                "path": "test-results/junit-1.0.1.xml",
                "format": "junit-xml",
                "digest": j101_dig,
                "product_version": "1.0.1",
                "contract_revision": "v1",
                "entrypoint": "python -m pytest tests -q --junitxml=test-results/junit-1.0.1.xml",
            }
        ],
        "evidence_records": [evd, uat_evd],
    }
    _verify_repaired_product(project, conv_101)
    if omit_check:
        for key in ("required_conditions", "required_verifications"):
            conv_101[key] = [row for row in conv_101[key] if row["condition_ref"] != "UAT-002/PC1"]
    reaccept = driver.reply("converge", result=conv_101, evidence=[evd_rel])
    if omit_check:
        assert reaccept["status"] == "failed" and "UAT-002/PC1" in reaccept["error"]
        assert not (project / "evidence/state/accept-exit.json").exists()
        return
    assert reaccept["type"] == "gate" and reaccept["gate"]["step_id"] == "collect-uat-feedback"
    assert "1.0.1" in reaccept["gate"]["message"]
    signoff_gate = driver.answer("pass-batch")
    assert signoff_gate["type"] == "gate" and signoff_gate["gate"]["step_id"] == "confirm-signoff"
    done = driver.answer("signoff-release")
    assert done["type"] == "done" and done["status"] == "completed"
    acc_exit = json.loads((project / "evidence/state/accept-exit.json").read_text(encoding="utf-8"))
    assert acc_exit["product_version"] == "1.0.1"


def test_unified_sdd_version_mismatch_reclassified_to_accept_enters_uat(project: Path) -> None:
    deliver_100 = reference_delivery(project, state_name="deliver-100-vm.json")
    driver = UnifiedDriver(project, "Accept wrong-char-retry after version check")
    vm_gate = driver.reply("classify-goal", result={"outcome": "VERSION_MISMATCH", "summary": "Confirm baseline version"})
    assert vm_gate["type"] == "gate" and vm_gate["gate"]["step_id"] == "resolve-version-mismatch"
    reclass_req = driver.answer("provide-matching-baseline")["request"]
    assert reclass_req["step_id"] == "reclassify-version-mismatch"
    uat_gate = driver.reply(
        "reclassify-version-mismatch",
        result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]},
    )
    assert uat_gate["type"] == "gate" and uat_gate["gate"]["step_id"] == "collect-uat-feedback"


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

    bad = UnifiedDriver(project, "Benchmark and demo offline speech")
    bad.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})
    bad.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir, "experiment_id": "EXP-002"})
    bad.reply("qa-research-review", result={"outcome": "PASS"})
    bad.answer("approve")
    bad.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "EXPERIMENT", "explore_dir": exp_dir})
    bad.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project, tasks_rel,
        [
            "- [X] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [X] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    halted = bad.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001", "T002"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/demo.py"],
        "test_reports": [specialist_report(project, "EXP-002", "DELIVERABLE", source=f"{exp_dir}/demo.py")],
        "evidence_records": [ev_research]})
    assert halted["status"] == "failed" and "WRONG_EVIDENCE_TYPE" in halted["error"]

    # Reset tasks unchecked for the passing run
    _write_tasks_file(
        project, tasks_rel,
        [
            "- [ ] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [ ] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    good = UnifiedDriver(project, "Benchmark and demo offline speech with runnable demo")
    good.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})
    good.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir, "experiment_id": "EXP-002"})
    good.reply("qa-research-review", result={"outcome": "PASS"})
    good.answer("approve")
    good.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "EXPERIMENT", "explore_dir": exp_dir})
    good.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(
        project, tasks_rel,
        [
            "- [X] T001 [RESEARCH] Measure latency | Mode: TECH | Refs: EXP-002 | Depends: none | Done when: metrics saved",
            "- [X] T002 [DEMO] Runnable experience demo | Refs: EXP-002 | Depends: none | Done when: demo starts",
        ],
    )
    good.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001", "T002"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/demo.py"],
        "test_reports": [specialist_report(project, "EXP-002", "DELIVERABLE", source=f"{exp_dir}/demo.py")],
        "evidence_records": [ev_research, ev_demo]})
    good.reply("converge", result={"outcome": "DELIVERABLE_READY", "evidence_refs": [ev_research, ev_demo]})
    done = good.reply("evaluate-experiment", result={"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/demo.py"]}, evidence=[ev_research, ev_demo])
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_mixed_dag_infeasible_blocks_dependent_and_preserves_independent(project: Path) -> None:
    from tests.workflows._exit_fixtures import make_tasks_json, plan_reference_conditions

    fx = reference_delivery(project)
    mixed_vc = [
        {"condition_id": "FR-001/UNIT", "source_id": "FR-001", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "passes"},
        {"condition_id": "FR-002/UNIT", "source_id": "FR-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "passes"},
        {"condition_id": "SC-001/INTEGRATION", "source_id": "SC-001", "kind": "OBJECTIVE", "layer": "INTEGRATION", "responsible_task": "T002", "depends": ["T002"], "done_when": "passes"},
        {"condition_id": "UAT-001/DELIVERABLE", "source_id": "UAT-001", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T002", "depends": ["T002"], "done_when": "passes"},
        {"condition_id": "UAT-002/UNIT", "source_id": "UAT-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T002", "depends": [], "done_when": "passes"},
    ]
    tasks_rel = "specs/001-mixed/tasks.json"
    (project / tasks_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / tasks_rel).write_text(
        json.dumps(
            plan_reference_conditions(make_tasks_json(
                [
                    {"task_id": "T001", "task_type": "RESEARCH", "mode": "TECH", "description": "Test infeasible option", "refs": ["FR-001"], "depends": [], "done_when": "measured", "status": "COMPLETED", "research_conclusion": "INFEASIBLE"},
                    {"task_id": "T002", "task_type": "FEATURE", "description": "Build infeasible option", "refs": ["FR-001", "FR-002", "SC-001", "UAT-001", "UAT-002", "proto:retry-entry", "proto:retry-list", "proto:score-keep"], "depends": ["T001"], "done_when": "passes"},
                    {"task_id": "T003", "task_type": "BUGFIX", "description": "Fix independent F-001", "refs": ["F-001"], "depends": [], "done_when": "regression passes"},
                ],
                verification_coverage=[*mixed_vc, {"condition_id": "F-001/UNIT", "source_id": "F-001",
                    "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T003", "depends": [], "done_when": "Regression passes"}],
            )),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    only_dep = "specs/001-mixed/tasks-dep-only.json"
    (project / only_dep).write_text(
        json.dumps(
            plan_reference_conditions(make_tasks_json(
                [
                    {"task_id": "T001", "task_type": "RESEARCH", "mode": "TECH", "description": "Test infeasible option", "refs": ["FR-001"], "depends": [], "done_when": "measured", "status": "COMPLETED", "research_conclusion": "INFEASIBLE"},
                    {"task_id": "T002", "task_type": "FEATURE", "description": "Build infeasible option", "refs": ["FR-001", "FR-002", "SC-001", "UAT-001", "UAT-002", "proto:retry-entry", "proto:retry-list", "proto:score-keep"], "depends": ["T001"], "done_when": "passes"},
                ],
                verification_coverage=list(mixed_vc),
            )),
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    bad = UnifiedDriver(project, "Deliver infeasible dependent task only")
    bad.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "contract_path": fx["contract_path"],
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "scope_included": fx["auth"]["scope"]["included"],
            "scope_excluded": [],
        },
    )
    bad.answer("authorize-delivery")
    bad.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": only_dep, "work_kind": "DELIVER"})
    done_dep = bad.reply("qa-task-review", result={"outcome": "PASS"})
    assert done_dep["type"] == "done" and done_dep["status"] == "completed"
    assert "sdd-implementer" not in bad.dispatched_roles()

    rev_path = project / fx["review_approval_path"]
    rev_doc = json.loads(rev_path.read_text(encoding="utf-8"))
    contract = project / fx["contract_path"]
    doc = json.loads(contract.read_bytes())
    doc["delivery_obligations"][0]["target_refs"].append("F-001")
    contract.write_text(json.dumps(doc))
    rev_doc["target"]["content_digests"][fx["contract_path"]] = _sha256_file(contract)
    if "F-001" not in rev_doc["scope"]["included"]:
        rev_doc["scope"]["included"].append("F-001")
        rev_path.write_text(json.dumps(rev_doc, indent=2) + "\n", encoding="utf-8")

    ok = UnifiedDriver(project, "Deliver independent authorized task alongside infeasible research")
    ok.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "contract_path": fx["contract_path"],
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "scope_included": list(fx["auth"]["scope"]["included"]) + ["F-001"],
            "scope_excluded": [],
        },
    )
    ok.answer("authorize-delivery")
    ok.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = ok.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["role"] == "sdd-implementer"
    impl_args = json.loads(impl_req["args"])
    assert impl_args["assigned_tasks"] == ["T003"]
    assert impl_args["required_guides"] == [".sdd/commands/implement/guides/bugfix.md"]


def test_unified_sdd_expanded_scope_auth_resumes_delivery_with_new_decision(project: Path) -> None:
    fx = reference_delivery(project, state_name="deliver-expanded.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    from tests.workflows._exit_fixtures import reference_plan

    driver = UnifiedDriver(project, "Deliver feature requiring expanded scope")
    driver.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "contract_path": fx["contract_path"],
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "scope_included": ["US1", "FR-001"],
            "scope_excluded": [],
        },
    )
    driver.answer("select-partial-scope")
    driver.answer("US1 FR-001")
    driver.answer("authorize-selected-scope")
    gate = driver.reply("tasks", result={"outcome": "SCOPE_EXPANSION_REQUIRED", "summary": "Need expanded scope"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "upstream-reentry-gate"
    next_req = driver.answer("authorize-expanded-scope")["request"]
    assert next_req["operation"] == "sdd.tasks" and next_req["mode"] == "PLAN"
    decs = sorted((project / "decisions").glob("DEC-*.json"))
    latest_dec_path = decs[-1]
    latest_dec = latest_dec_path.relative_to(project).as_posix()
    assert json.loads(next_req["args"])["authorization_path"] == latest_dec
    latest_doc = json.loads(latest_dec_path.read_text(encoding="utf-8"))
    assert latest_doc["scope"]["included"] == fx["auth"]["scope"]["included"]
    (project / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    ev_doc = fx["converge"]["evidence_records"][0]
    ev_rel = "evidence/implement/EVD-010.json"
    (project / ev_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / ev_rel).write_text(json.dumps(ev_doc), encoding="utf-8")
    driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": ["T001"],
            "product_version": fx["deliverable"]["product_version"],
            "evidence_records": [ev_doc],
            "test_reports": [fx["converge"]["test_reports"][1]],
        },
        evidence=[tasks_rel, ev_rel],
    )
    done = driver.reply("converge", result=fx["converge"], evidence=[ev_rel])
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_scoped_bug_approval_enters_engineering_loop(project: Path) -> None:
    driver = UnifiedDriver(project, "Fix crash F-001 with scoped approval")
    driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-001", "findings": ["F-001", "F-002"]})
    gate = driver.reply("qa-bug-review", result={"outcome": "PASS"})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-bug-triage"
    plan_req = driver.answer("approve-partial F-001")["request"]
    assert plan_req["role"] == "sdd-planner" and plan_req["operation"] == "sdd.tasks"


def test_unified_sdd_gap_loop_progress_key_permits_multiple_distinct_gaps(project: Path) -> None:
    from tests.workflows._exit_fixtures import reference_plan

    fx = reference_delivery(project, state_name="deliver-gap-loop.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    (project / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(project, "Deliver with two distinct prerequisite gaps")
    driver.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "contract_path": fx["contract_path"],
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "scope_included": fx["auth"]["scope"]["included"],
            "scope_excluded": [],
        },
    )
    driver.answer("authorize-delivery")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["step_id"] == "implement"
    driver.reply("implement", result={"outcome": "NEEDS_PREREQUISITES", "gap_fingerprint": "gap-1", "completed_tasks": []})
    driver.reply("derive-prerequisites", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel})
    driver.reply("investigate-gap", result={"outcome": "FEASIBLE"})
    driver.reply("qa-prereq-review", result={"outcome": "PASS"})
    res_req = driver.reply("resume-implement", result={"outcome": "NEEDS_PREREQUISITES", "gap_fingerprint": "gap-2", "completed_tasks": []})["request"]
    assert "derive-prerequisites" in res_req["step_id"]


def test_unified_sdd_pure_arch_governance_mutates_file_and_passes_rebaseline(project: Path) -> None:
    import sys

    if str(REPO_ROOT / "scripts" / "python") not in sys.path:
        sys.path.insert(0, str(REPO_ROOT / "scripts" / "python"))
    import contract_check as cc

    driver = UnifiedDriver(project, "Ratify new subsystem boundary")
    driver.reply("classify-goal", result={"outcome": "ARCHITECTURE", "requires_engineering": False})
    driver.reply("govern-propose", result=proposal(project, "1.1.0", "Add SUB-001 boundary"))
    apply_req = driver.answer("confirm-spec")["request"]
    assert apply_req["operation"] == "sdd.govern" and apply_req["mode"] == "APPLY"
    dec_path = json.loads(apply_req["args"])["decision_path"]
    dec_doc = json.loads((project / dec_path).read_text(encoding="utf-8"))
    assert dec_doc["decision_kind"] == "GOVERNANCE_DECISION"
    assert ".sdd/governance.json" not in dec_doc["target"]["content_digests"]
    apply_proposal(driver, apply_req)
    done = driver.reply("apply-governance-arch-cmd", result={"outcome": "APPLIED"})
    assert done["type"] == "done" and done["status"] == "completed"
    assert cc.check_engineering_governance(project)["valid"] is True


def test_unified_sdd_feature_with_governance_proposal_persists_both_decisions_and_applies(project: Path) -> None:
    fx = reference_delivery(project, state_name="deliver-gov-prop.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    from tests.workflows._exit_fixtures import reference_plan

    driver = UnifiedDriver(project, "Deliver feature with governance update")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "contract_id": "wrong-char-retry", "scope_included": ["US1", "FR-001", "FR-002", "SC-001", "UAT-001", "UAT-002"], "scope_excluded": [], "version_basis": "v1", "summary": "Feature + gov"})
    driver.reply("govern-propose", result=proposal(project, "1.1.0", "Update boundary"))
    draft_c = json.loads((project / fx["contract_path"]).read_text(encoding="utf-8"))
    draft_c["lifecycle_state"] = "DRAFT"
    draft_c["prototype"]["comparison"] = {"locale": "en", "viewports": ["1280x800"], "allowed_variation": "None"}
    (project / fx["contract_path"]).write_text(json.dumps(draft_c, indent=2) + "\n", encoding="utf-8")
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": fx["contract_path"],
            "uat_path": "specs/001-wrong-char-retry/v1/uat.json",
            "prototype_path": "specs/001-wrong-char-retry/v1/prototype.html",
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "prototype_applicability": "REQUIRED",
            "scope_included": fx["auth"]["scope"]["included"],
            "scope_excluded": [],
        },
        evidence=[fx["contract_path"]],
    )
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    governance = driver.answer("approve-and-build")
    assert governance["gate"]["step_id"] == "review-feature-governance"
    apply_req = driver.answer("approve-governance")["request"]
    assert apply_req["operation"] == "sdd.govern" and apply_req["mode"] == "APPLY"
    gov_dec_path = json.loads(apply_req["args"])["decision_path"]
    assert json.loads((project / gov_dec_path).read_text(encoding="utf-8"))["decision_kind"] == "GOVERNANCE_DECISION"
    apply_proposal(driver, apply_req)
    driver.reply("apply-governance", result={"outcome": "APPLIED"})
    (project / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    ev_doc = fx["converge"]["evidence_records"][0]
    add_ui_evidence(project, fx["contract_path"], ev_doc)
    ev_rel = "evidence/implement/EVD-010.json"
    (project / ev_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / ev_rel).write_text(json.dumps(ev_doc), encoding="utf-8")
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": fx["deliverable"]["product_version"], "test_reports": [fx["converge"]["test_reports"][1]], "evidence_records": [ev_doc]}, evidence=[tasks_rel, ev_rel])
    done = driver.reply("converge", result=fx["converge"], evidence=[ev_rel])
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_stale_resume_implement_does_not_skip_cycle2_gap_loop(project: Path) -> None:
    fx = reference_delivery(project, state_name="deliver-stale-resume.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    from tests.workflows._exit_fixtures import reference_plan

    (project / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    ev_doc = fx["converge"]["evidence_records"][0]
    ev_rel = "evidence/implement/EVD-010.json"
    (project / ev_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / ev_rel).write_text(json.dumps(ev_doc), encoding="utf-8")

    driver = UnifiedDriver(project, "Deliver with cycle-2 prerequisite gap")
    driver.reply("classify-goal", result={"outcome": "DELIVER", "contract_path": fx["contract_path"], "contract_id": "wrong-char-retry", "contract_revision": "v1", "scope_included": fx["auth"]["scope"]["included"], "scope_excluded": []})
    driver.answer("authorize-delivery")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    driver.reply("implement", result={"outcome": "NEEDS_PREREQUISITES", "gap_fingerprint": "cycle1-gap", "completed_tasks": []})
    driver.reply("derive-prerequisites", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel})
    driver.reply("investigate-gap", result={"outcome": "FEASIBLE"})
    driver.reply("qa-prereq-review", result={"outcome": "PASS"})
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    verified = driver.reply("resume-implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": fx["deliverable"]["product_version"], "evidence_records": [ev_doc], "test_reports": fx["converge"]["test_reports"]}, evidence=[tasks_rel, ev_rel])
    args = json.loads(verified["request"]["args"])
    assert args["evidence_records"] == [ev_doc]
    assert args["test_reports"] == fx["converge"]["test_reports"]
    driver.reply("converge", result={"outcome": "DEVIATIONS_FOUND", "remediation_items": ["Fix edge case"]})
    (project / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks-remediate", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    c2_next = driver.reply("implement", result={"outcome": "NEEDS_PREREQUISITES", "gap_fingerprint": "cycle2-gap", "completed_tasks": []})["request"]
    assert "derive-prerequisites" in c2_next["step_id"]


def test_unified_sdd_prototype_feedback_updates_scope_across_multiple_rounds(project: Path) -> None:
    # Revising scope at the prototype invalidates the previous review.
    driver = UnifiedDriver(project, "Iterative requirement scoping")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "contract_id": "iter-req", "summary": "Scope v1", "scope_included": ["US1"], "scope_excluded": [], "version_basis": "v1"})

    def change_scope() -> None:
        driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
        driver.reply("specify", result={"outcome": "DRAFT_READY", "prototype_applicability": "REQUIRED"})
        driver.reply("qa-spec-review", result={"outcome": "PASS"})
        driver.answer("return-to-requirements")

    change_scope()
    driver.answer("Add US2")
    driver.reply("revise-requirements-summary", result={"outcome": "SPECIFY", "contract_id": "iter-req", "summary": "Scope v2", "scope_included": ["US1", "US2"], "scope_excluded": [], "version_basis": "v2"})
    change_scope()
    driver.answer("Exclude US3 and add FR-002")
    driver.reply("revise-requirements-summary", result={"outcome": "SPECIFY", "contract_id": "iter-req", "summary": "Scope v3", "scope_included": ["US1", "US2", "FR-002"], "scope_excluded": ["US3"], "version_basis": "v3"})
    spec_req = driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})["request"]
    assert spec_req["step_id"] == "specify"
    spec_args = json.loads(spec_req["args"])
    assert spec_args["scope_included"] == ["US1", "US2", "FR-002"]
    assert spec_args["scope_excluded"] == ["US3"]

    assert "confirm-requirements" not in driver.gates_by_step


def test_unified_sdd_repair_then_revise_draft_new_contract_path_and_revision_authorizes_and_delivers(project: Path) -> None:
    import copy

    fx = reference_delivery(project, state_name="deliver-revised-contract.json")
    from tests.workflows._exit_fixtures import reference_plan

    init_dir = project / "specs" / "001-wrong-char-retry" / "v1"
    init_c_rel = "specs/001-wrong-char-retry/v1/contract.json"
    init_u_rel = "specs/001-wrong-char-retry/v1/uat.json"
    init_p_rel = "specs/001-wrong-char-retry/v1/prototype.html"
    draft_v1 = json.loads((init_dir / "contract.json").read_text(encoding="utf-8"))
    draft_v1["lifecycle_state"] = "DRAFT"
    draft_v1["prototype"]["comparison"] = {"locale": "en", "viewports": ["1280x800"], "allowed_variation": "None"}
    draft_v1["revision"] = "v1"
    (init_dir / "contract.json").write_text(json.dumps(draft_v1, indent=2) + "\n", encoding="utf-8")

    rev_dir = project / "specs" / "001-wrong-char-retry-rev" / "v3"
    rev_dir.mkdir(parents=True, exist_ok=True)
    rev_c_rel = "specs/001-wrong-char-retry-rev/v3/contract.json"
    rev_u_rel = "specs/001-wrong-char-retry-rev/v3/uat.json"
    rev_p_rel = "specs/001-wrong-char-retry-rev/v3/prototype.html"
    rev_uat = json.loads((init_dir / "uat.json").read_text(encoding="utf-8"))
    rev_uat["contract_id"] = "wrong-char-retry-rev"
    rev_uat["contract_revision"] = "v3"
    (rev_dir / "uat.json").write_text(json.dumps(rev_uat, indent=2) + "\n", encoding="utf-8")
    (rev_dir / "prototype.html").write_bytes((init_dir / "prototype.html").read_bytes())
    rev_c = copy.deepcopy(draft_v1)
    rev_c["contract_id"] = "wrong-char-retry-rev"
    rev_c["revision"] = "v3"
    rev_c["lifecycle_state"] = "DRAFT"
    rev_c["prototype"]["path"] = rev_p_rel
    rev_c["uat"]["path"] = rev_u_rel
    rev_c["content_digests"] = {rev_u_rel: _sha256_file(rev_dir / "uat.json"), rev_p_rel: _sha256_file(rev_dir / "prototype.html")}
    (rev_dir / "contract.json").write_text(json.dumps(rev_c, indent=2) + "\n", encoding="utf-8")

    scope_inc = list(fx["auth"]["scope"]["included"])
    driver = UnifiedDriver(project, "Deliver revised contract")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "contract_id": "wrong-char-retry", "scope_included": scope_inc, "scope_excluded": [], "version_basis": "v1", "summary": "Feature"})
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    driver.reply(
        "specify",
        result={"outcome": "DRAFT_READY", "contract_path": init_c_rel, "uat_path": init_u_rel, "prototype_path": init_p_rel, "contract_id": "wrong-char-retry", "contract_revision": "v1", "prototype_applicability": "REQUIRED", "scope_included": scope_inc, "scope_excluded": []},
        evidence=[init_c_rel],
    )
    driver.reply("qa-spec-review", result={"outcome": "CRITICAL_ISSUES", "gap_fingerprint": "g1", "findings": ["Bump to v2"]})
    # repair-draft updates contract revision in place to v2
    draft_v2 = copy.deepcopy(draft_v1)
    draft_v2["revision"] = "v2"
    (init_dir / "contract.json").write_text(json.dumps(draft_v2, indent=2) + "\n", encoding="utf-8")
    init_uat = json.loads((init_dir / "uat.json").read_text(encoding="utf-8"))
    init_uat["contract_revision"] = "v2"
    (init_dir / "uat.json").write_text(json.dumps(init_uat, indent=2) + "\n", encoding="utf-8")
    draft_v2["content_digests"][init_u_rel] = _sha256_file(init_dir / "uat.json")
    (init_dir / "contract.json").write_text(json.dumps(draft_v2, indent=2) + "\n", encoding="utf-8")
    driver.reply(
        "repair-draft",
        result={"outcome": "DRAFT_READY", "contract_path": init_c_rel, "uat_path": init_u_rel, "prototype_path": init_p_rel, "contract_id": "wrong-char-retry", "contract_revision": "v2", "prototype_applicability": "REQUIRED", "scope_included": scope_inc, "scope_excluded": []},
        evidence=[init_c_rel],
    )
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    driver.answer("revise-prototype")
    driver.answer("Move contract to revised path and v3")
    driver.reply(
        "revise-draft",
        result={"outcome": "DRAFT_READY", "contract_path": rev_c_rel, "uat_path": rev_u_rel, "prototype_path": rev_p_rel, "contract_id": "wrong-char-retry-rev", "contract_revision": "v3", "prototype_applicability": "REQUIRED", "scope_included": scope_inc, "scope_excluded": []},
        evidence=[rev_c_rel],
    )
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    tasks_req = driver.answer("approve-and-build")["request"]
    assert json.loads((rev_dir / "contract.json").read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"
    assert json.loads((init_dir / "contract.json").read_text(encoding="utf-8"))["lifecycle_state"] == "DRAFT"

    assert tasks_req["step_id"] == "tasks"
    tasks_args = json.loads(tasks_req["args"])
    assert tasks_args["contract_path"] == rev_c_rel
    auth_doc = json.loads((project / tasks_args["authorization_path"]).read_text(encoding="utf-8"))
    assert auth_doc["decision_kind"] == "DELIVERY_AUTHORIZATION"
    assert auth_doc["target"]["object_id"] == "wrong-char-retry-rev"
    assert auth_doc["target"]["contract_id"] == "wrong-char-retry-rev"
    assert auth_doc["target"]["contract_revision"] == "v3"
    assert rev_c_rel in auth_doc["target"]["content_digests"]

    tasks_rel = "specs/001-wrong-char-retry-rev/v3/tasks.json"
    rev_ctx = {"contract_id": "wrong-char-retry-rev", "contract_revision": "v3", "contract_path": rev_c_rel, "uat_path": rev_u_rel, "prototype_path": rev_p_rel}
    tasks_doc = reference_plan()
    tasks_doc["context"].update(rev_ctx)
    (project / tasks_rel).write_text(json.dumps(tasks_doc, indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    tasks_done = reference_plan(status="COMPLETED")
    tasks_done["context"].update(rev_ctx)
    (project / tasks_rel).write_text(json.dumps(tasks_done, indent=2) + "\n", encoding="utf-8")
    ev_doc = copy.deepcopy(fx["converge"]["evidence_records"][0])
    ev_doc["version_binding"]["contract_ref"] = {
        "contract_id": "wrong-char-retry-rev",
        "revision": "v3",
        "content_digests": {
            rev_c_rel: _sha256_file(rev_dir / "contract.json"),
            rev_p_rel: _sha256_file(rev_dir / "prototype.html"),
            rev_u_rel: _sha256_file(rev_dir / "uat.json"),
        },
    }
    add_ui_evidence(project, rev_c_rel, ev_doc)
    ev_rel = "evidence/implement/EVD-020.json"
    (project / ev_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / ev_rel).write_text(json.dumps(ev_doc), encoding="utf-8")
    fx["converge"]["test_reports"][1]["contract_revision"] = "v3"
    conv_req = driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": fx["deliverable"]["product_version"], "test_reports": [fx["converge"]["test_reports"][1]], "evidence_records": [ev_doc]}, evidence=[tasks_rel, ev_rel])["request"]
    assert conv_req["step_id"] == "converge"
    assert json.loads(conv_req["args"])["contract_path"] == rev_c_rel
    conv_doc = copy.deepcopy(fx["converge"])
    conv_doc["evidence_records"] = [ev_doc]
    for report in conv_doc["test_reports"]:
        report["contract_revision"] = "v3"
    done = driver.reply("converge", result=conv_doc, evidence=[ev_rel])
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_reclassified_goal_binds_snapshot_and_contract_validation(project: Path) -> None:
    fx = reference_delivery(project, state_name="deliver-reclassified.json")
    init_c_rel = "specs/001-wrong-char-retry/v1/contract.json"
    init_u_rel = "specs/001-wrong-char-retry/v1/uat.json"
    init_p_rel = "specs/001-wrong-char-retry/v1/prototype.html"
    draft_c = json.loads((project / init_c_rel).read_text(encoding="utf-8"))
    draft_c["lifecycle_state"] = "DRAFT"
    draft_c["prototype"]["comparison"] = {"locale": "en", "viewports": ["1280x800"], "allowed_variation": "None"}
    (project / init_c_rel).write_text(json.dumps(draft_c, indent=2) + "\n", encoding="utf-8")

    driver = UnifiedDriver(project, "Deliver feature with reclassified scope")
    driver.reply(
        "classify-goal",
        result={
            "outcome": "NEEDS_CLARIFICATION",
            "contract_id": "wrong-char-retry",
            "summary": "Initial scope without US1",
            "scope_included": ["FR-001"],
            "scope_excluded": ["US1"],
            "version_basis": "v1",
        },
    )
    driver.reply("clarify-goal-questions", result={"outcome": "NEEDS_CLARIFICATION", "question": "Include US1 in scope?"})
    driver.answer("confirm")
    full_scope = list(fx["auth"]["scope"]["included"])
    g1_action = driver.reply(
        "reclassify-goal",
        result={
            "outcome": "SPECIFY",
            "contract_id": "wrong-char-retry",
            "summary": "Include US1 and full retry scope",
            "scope_included": full_scope,
            "scope_excluded": [],
            "version_basis": "v2",
        },
    )
    assert g1_action["request"]["step_id"].endswith("govern-propose")
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    snapshot = state["step_results"]["scope-baseline"]["output"]["data"]["snapshot"]
    assert snapshot["context"]["scope_included"] == full_scope
    assert snapshot["context"]["scope_excluded"] == []
    assert snapshot["context"]["version_basis"] == "v2"
    assert all(json.loads(path.read_bytes())["decision_kind"] != "REQUIREMENT_CONFIRMATION"
               for path in (project / "decisions").glob("DEC-*.json"))
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": init_c_rel,
            "uat_path": init_u_rel,
            "prototype_path": init_p_rel,
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "prototype_applicability": "REQUIRED",
            "scope_included": full_scope,
            "scope_excluded": [],
        },
        evidence=[init_c_rel],
    )
    g2_action = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert g2_action["type"] == "gate" and g2_action["gate"]["step_id"] == "review-prototype"
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    assert state["step_results"]["validate-draft-contract"]["output"]["data"]["outcome"] == "VALID"


def test_unified_sdd_repair_draft_needs_clarification_routes_to_clarify_gate_and_resumes(project: Path) -> None:
    import copy

    fx = reference_delivery(project, state_name="deliver-repair-clarify.json")
    init_dir = project / "specs" / "001-wrong-char-retry" / "v1"
    init_c_rel = "specs/001-wrong-char-retry/v1/contract.json"
    init_u_rel = "specs/001-wrong-char-retry/v1/uat.json"
    init_p_rel = "specs/001-wrong-char-retry/v1/prototype.html"
    draft_v1 = json.loads((init_dir / "contract.json").read_text(encoding="utf-8"))
    draft_v1["lifecycle_state"] = "DRAFT"
    draft_v1["prototype"]["comparison"] = {"locale": "en", "viewports": ["1280x800"], "allowed_variation": "None"}
    draft_v1["revision"] = "v1"
    (init_dir / "contract.json").write_text(json.dumps(draft_v1, indent=2) + "\n", encoding="utf-8")
    scope_inc = list(fx["auth"]["scope"]["included"])

    driver = UnifiedDriver(project, "Deliver feature with repair clarification")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "contract_id": "wrong-char-retry", "scope_included": scope_inc, "scope_excluded": [], "version_basis": "v1", "summary": "Feature"})
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    driver.reply(
        "specify",
        result={"outcome": "DRAFT_READY", "contract_path": init_c_rel, "uat_path": init_u_rel, "prototype_path": init_p_rel, "contract_id": "wrong-char-retry", "contract_revision": "v1", "prototype_applicability": "REQUIRED", "scope_included": scope_inc, "scope_excluded": []},
        evidence=[init_c_rel],
    )
    driver.reply("qa-spec-review", result={"outcome": "CRITICAL_ISSUES", "gap_fingerprint": "g1", "findings": ["Clarify timer reset"]})
    clarify_action = driver.reply("repair-draft", result={"outcome": "NEEDS_CLARIFICATION", "question": "Should retry reset timer?"})
    assert clarify_action["type"] == "gate" and clarify_action["gate"]["step_id"] == "clarify-gate"
    assert "Should retry reset timer?" in clarify_action["gate"]["message"]
    driver.answer("Keep elapsed timer")
    draft_v2 = copy.deepcopy(draft_v1)
    draft_v2["revision"] = "v2"
    init_uat = json.loads((init_dir / "uat.json").read_text(encoding="utf-8"))
    init_uat["contract_revision"] = "v2"
    (init_dir / "uat.json").write_text(json.dumps(init_uat, indent=2) + "\n", encoding="utf-8")
    draft_v2["content_digests"][init_u_rel] = _sha256_file(init_dir / "uat.json")
    (init_dir / "contract.json").write_text(json.dumps(draft_v2, indent=2) + "\n", encoding="utf-8")
    driver.reply("clarify-apply", result={"outcome": "CLARIFIED", "contract_path": init_c_rel, "uat_path": init_u_rel}, evidence=[init_c_rel])
    g2_action = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert g2_action["type"] == "gate" and g2_action["gate"]["step_id"] == "review-prototype"
    driver.answer("confirm-prototype")
    assert json.loads((init_dir / "contract.json").read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"


def test_unified_sdd_pure_arch_governance_revise_and_return_to_requirements(project: Path) -> None:

    driver = UnifiedDriver(project, "Refine governance boundary")
    driver.reply("classify-goal", result={"outcome": "ARCHITECTURE", "requires_engineering": False, "summary": "Gov v1"})
    g_action1 = driver.reply("govern-propose", result=proposal(project, "1.1.0", "Add SUB-001"))
    assert g_action1["type"] == "gate" and "review-governance-summary" in g_action1["gate"]["step_id"]
    driver.answer("revise-spec")
    driver.answer("Include SUB-002 boundary")
    g_action2 = driver.reply("revise-governance-proposal", result=proposal(project, "1.2.0", "Add SUB-001 and SUB-002"))
    assert g_action2["type"] == "gate" and "review-governance-summary" in g_action2["gate"]["step_id"]
    assert g_action2["gate"]["binding"]["proposal"]["target_version"] == "1.2.0"

    driver.answer("return-to-requirements")
    driver.answer("Expand to platform governance")
    driver.reply("revise-requirements-summary", result={"outcome": "ARCHITECTURE", "requires_engineering": False, "summary": "Gov v2", "scope_included": ["SUB-001", "SUB-002"], "scope_excluded": [], "version_basis": "v2"})
    g_action3 = driver.reply("govern-propose", result=proposal(project, "1.3.0", "Platform governance 1.3.0"))
    assert g_action3["type"] == "gate" and "review-governance-summary" in g_action3["gate"]["step_id"]
    assert g_action3["gate"]["binding"]["proposal"]["target_version"] == "1.3.0"
    apply_req = driver.answer("confirm-spec")["request"]
    assert apply_req["operation"] == "sdd.govern" and apply_req["mode"] == "APPLY"
    apply_args = json.loads(apply_req["args"])
    assert apply_args["proposal"]["target_version"] == "1.3.0"
    dec_path = apply_args["decision_path"]
    assert json.loads((project / dec_path).read_text(encoding="utf-8"))["target"]["version"] == "1.3.0"
    apply_proposal(driver, apply_req)
    done = driver.reply("apply-governance-arch-cmd", result={"outcome": "APPLIED"})
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_revise_prototype_to_non_ui_does_not_reprompt_feedback(project: Path) -> None:
    import copy

    fx = reference_delivery(project, state_name="deliver-ui-to-cli.json")
    init_dir = project / "specs" / "001-wrong-char-retry" / "v1"
    init_c_rel = "specs/001-wrong-char-retry/v1/contract.json"
    init_u_rel = "specs/001-wrong-char-retry/v1/uat.json"
    init_p_rel = "specs/001-wrong-char-retry/v1/prototype.html"
    draft_ui = json.loads((init_dir / "contract.json").read_text(encoding="utf-8"))
    draft_ui["lifecycle_state"] = "DRAFT"
    draft_ui["prototype"]["comparison"] = {"locale": "en", "viewports": ["1280x800"], "allowed_variation": "None"}
    draft_ui["revision"] = "v1"
    (init_dir / "contract.json").write_text(json.dumps(draft_ui, indent=2) + "\n", encoding="utf-8")
    scope_inc = list(fx["auth"]["scope"]["included"])

    driver = UnifiedDriver(project, "Switch UI contract to CLI-only")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "contract_id": "wrong-char-retry", "scope_included": scope_inc, "scope_excluded": [], "version_basis": "v1", "summary": "Feature"})
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    driver.reply(
        "specify",
        result={"outcome": "DRAFT_READY", "contract_path": init_c_rel, "uat_path": init_u_rel, "prototype_path": init_p_rel, "contract_id": "wrong-char-retry", "contract_revision": "v1", "prototype_applicability": "REQUIRED", "scope_included": scope_inc, "scope_excluded": []},
        evidence=[init_c_rel],
    )
    g2_ui = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert g2_ui["type"] == "gate" and "review-prototype" in g2_ui["gate"]["step_id"]
    driver.answer("revise-prototype")
    driver.answer("Drop UI prototype; CLI only")

    cat = json.loads((REPO_ROOT / "contracts" / "domain-rules.json").read_text(encoding="utf-8"))
    cli_dom = next(d for d in cat["domains"] if d["domain_id"] == "DOM-CLI-SDK")
    draft_cli = copy.deepcopy(draft_ui)
    draft_cli["revision"] = "v2"
    draft_cli["requirement_types"] = ["FEATURE"]
    draft_cli["prototype"] = {"applicability": "NOT_APPLICABLE", "reason": "CLI-only workflow without UI."}
    for sc in draft_cli.get("scope_items") or []:
        sc["domain_ids"] = ["DOM-CLI-SDK"]
    for ob in draft_cli.get("delivery_obligations") or []:
        ob["domain_ids"] = ["DOM-CLI-SDK"]
    for req in draft_cli.get("requirements") or []:
        req["domain_ids"] = ["DOM-CLI-SDK"]
    draft_cli["domain_assessments"] = [
        {
            "domain_id": "DOM-CLI-SDK",
            "rules_version": RULES_VERSION,
            "scope_refs": ["SCOPE-001"],
            "applicability": "APPLICABLE",
            "rationale": "CLI-only interface.",
            "evidence_basis": ["explicit_request"],
            "rule_bindings": [
                {
                    "rule_id": r["rule_id"],
                    "severity": r["severity"],
                    "applicability": "APPLICABLE",
                    "basis": f"Covered by FR-001 and UAT-001 ({r['title']}).",
                    "target_refs": ["FR-001", "UAT-001"],
                }
                for r in cli_dom["rules"]
                if r["severity"] == "REQUIRED"
            ],
        }
    ]
    draft_cli["cross_domain_conditions"] = []
    init_uat = json.loads((init_dir / "uat.json").read_text(encoding="utf-8"))
    init_uat["contract_revision"] = "v2"
    for scen in init_uat.get("scenarios") or []:
        scen["prototype_refs"] = []
    (init_dir / "uat.json").write_text(json.dumps(init_uat, indent=2) + "\n", encoding="utf-8")
    draft_cli["content_digests"] = {init_u_rel: _sha256_file(init_dir / "uat.json")}
    (init_dir / "prototype.html").unlink()
    (init_dir / "contract.json").write_text(json.dumps(draft_cli, indent=2) + "\n", encoding="utf-8")

    driver.reply(
        "revise-draft",
        result={"outcome": "DRAFT_READY", "contract_path": init_c_rel, "uat_path": init_u_rel, "contract_id": "wrong-char-retry", "contract_revision": "v2", "prototype_applicability": "NOT_APPLICABLE", "scope_included": scope_inc, "scope_excluded": []},
        evidence=[init_c_rel],
    )
    g2_cli = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert g2_cli["type"] == "gate" and g2_cli["gate"]["step_id"] == "authorize-delivery"
    assert json.loads((init_dir / "contract.json").read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"


def test_unified_sdd_bug_retriage_new_package_path_propagates_to_tasks_and_delivery(project: Path) -> None:
    from tests.workflows._exit_fixtures import make_tasks_json

    bug1_dir = project / "bugs" / "BUG-001"
    bug1_dir.mkdir(parents=True, exist_ok=True)
    bug1_rel = "bugs/BUG-001/bug-package.json"
    (project / bug1_rel).write_text(
        json.dumps({"bug_id": "BUG-001", "product_version": "v1", "findings": [{"finding_id": "F-001", "finding_nature": "DEFECT", "disposition": "FIX", "reproduction_evidence": "REPRODUCED"}]}, indent=2) + "\n",
        encoding="utf-8",
    )
    bug2_dir = project / "bugs" / "BUG-002"
    bug2_dir.mkdir(parents=True, exist_ok=True)
    bug2_rel = "bugs/BUG-002/bug-package.json"
    (project / bug2_rel).write_text(
        json.dumps({"bug_id": "BUG-002", "product_version": "v1", "findings": [{"finding_id": "F-002", "finding_nature": "DEFECT", "disposition": "FIX", "reproduction_evidence": "REPRODUCED"}]}, indent=2) + "\n",
        encoding="utf-8",
    )

    driver = UnifiedDriver(project, "Fix retriaged bug")
    driver.reply("classify-goal", result={"outcome": "BUG", "summary": "Investigate defect", "scope_included": ["F-001"], "scope_excluded": [], "version_basis": "v1"})
    driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-001", "package_path": bug1_rel, "findings": ["F-001"]})
    g_bug1 = driver.reply("qa-bug-review", result={"outcome": "PASS"})
    assert g_bug1["type"] == "gate" and "review-bug-triage" in g_bug1["gate"]["step_id"]
    rev_req = driver.answer("retriage narrow to F-002 in v2 package")["request"]
    assert rev_req["operation"] == "sdd.bug" and rev_req["mode"] == "TRIAGE"
    assert "retriage" in json.loads(rev_req["args"])["feedback"]
    driver.reply("bug-revise", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-002", "package_path": bug2_rel, "findings": ["F-002"]})
    g_bug2 = driver.reply("qa-bug-review", result={"outcome": "PASS"})
    assert g_bug2["type"] == "gate" and "review-bug-triage" in g_bug2["gate"]["step_id"]
    assert bug2_rel not in g_bug2["gate"]["message"]
    tasks_req = driver.answer("approve-all")["request"]
    assert tasks_req["step_id"] == "tasks"
    tasks_args = json.loads(tasks_req["args"])
    assert tasks_args["package_path"] == bug2_rel
    auth_doc = json.loads((project / tasks_args["authorization_path"]).read_text(encoding="utf-8"))
    assert auth_doc["target"]["object_id"] == "BUG-002"
    assert bug2_rel in auth_doc["target"]["content_digests"]

    tasks_rel = "bugs/BUG-002/tasks.json"
    tasks_doc = make_tasks_json(
        [
            {
                "task_id": "T001",
                "task_type": "BUGFIX",
                "story_id": None,
                "phase_id": "P1",
                "description": "Fix F-002",
                "refs": ["F-002", "GOV-PHASE"],
                "done_when": "Regression test passes",
                "status": "PENDING",
                "verified_evidence_refs": [],
            }
        ],
        kind="bug",
        bug_id="BUG-002",
        contract_id=None,
        contract_revision=None,
        contract_path=None,
        uat_path=None,
        prototype_path=None,
        verification_coverage=[
            {"condition_id": "GOV-PHASE/DELIVERABLE", "source_id": "GOV-PHASE", "kind": "OBJECTIVE",
             "layer": "DELIVERABLE", "responsible_task": "T001", "depends": [], "done_when": "Verify compatibility"},
            {"condition_id": "F-002/REGRESSION", "source_id": "F-002", "kind": "OBJECTIVE", "layer": "UNIT", "responsible_task": "T001", "depends": [], "done_when": "Regression test passes"},
        ],
    )
    (project / tasks_rel).write_text(json.dumps(tasks_doc, indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl_req["step_id"] == "implement"
    assert json.loads(impl_req["args"])["tasks_path"] == tasks_rel


def test_unified_sdd_stale_reassign_after_prerequisites_does_not_override_cycle2_assignment(project: Path) -> None:
    from sdd_workflow.workflows.base import StepContext
    from sdd_workflow.workflows.expressions import evaluate_expression
    from tests.workflows._exit_fixtures import reference_plan

    fx = reference_delivery(project, state_name="deliver-stale-reassign.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    (project / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    ev_doc = fx["converge"]["evidence_records"][0]
    ev_rel = "evidence/implement/EVD-010.json"
    (project / ev_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / ev_rel).write_text(json.dumps(ev_doc), encoding="utf-8")

    driver = UnifiedDriver(project, "Deliver with stale reassign-after-prerequisites")
    driver.reply("classify-goal", result={"outcome": "DELIVER", "contract_path": fx["contract_path"], "contract_id": "wrong-char-retry", "contract_revision": "v1", "scope_included": fx["auth"]["scope"]["included"], "scope_excluded": []})
    driver.answer("authorize-delivery")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    driver.reply("implement", result={"outcome": "NEEDS_PREREQUISITES", "gap_fingerprint": "c1-gap", "completed_tasks": []})
    driver.reply("derive-prerequisites", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel})
    driver.reply("investigate-gap", result={"outcome": "FEASIBLE"})
    driver.reply("qa-prereq-review", result={"outcome": "PASS"})
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    driver.reply("resume-implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": fx["deliverable"]["product_version"], "test_reports": [fx["converge"]["test_reports"][1]], "evidence_records": [ev_doc]}, evidence=[tasks_rel, ev_rel])
    driver.reply("converge", result={"outcome": "DEVIATIONS_FOUND", "remediation_items": ["Add T002"]})

    t2 = {"task_id": "T002", "task_type": "FEATURE", "description": "Remediate retry edge case", "refs": ["FR-001"], "done_when": "test passes", "status": "PENDING", "verified_evidence_refs": []}
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED", extra_tasks=[t2]), indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks-remediate", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    impl2_req = driver.reply("qa-task-review", result={"outcome": "PASS"})["request"]
    assert impl2_req["step_id"] == "implement"
    assert json.loads(impl2_req["args"])["assigned_tasks"] == ["T002"]
    t2_done = dict(t2, status="COMPLETED")
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED", extra_tasks=[t2_done]), indent=2) + "\n", encoding="utf-8")
    conv2_req = driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T002"], "product_version": fx["deliverable"]["product_version"], "test_reports": [fx["converge"]["test_reports"][1]], "evidence_records": [ev_doc]}, evidence=[tasks_rel, ev_rel])["request"]
    assert conv2_req["step_id"] == "converge"

    wf_def = WorkflowDefinition.from_yaml(SDD_WORKFLOW_PATH)
    comp_step = next(s for s in _all_steps(wf_def.steps) if s.get("id") == "validate-task-completion")
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    ctx = StepContext(steps={k: {"output": v.get("output", {})} for k, v in state["step_results"].items()})
    assert evaluate_expression(comp_step["inputs"]["assigned_tasks"], ctx) == ["T002"]


def test_unified_sdd_remediation_needs_clarification_skips_converge_and_opens_upstream_reentry(project: Path) -> None:
    from tests.workflows._exit_fixtures import reference_plan

    fx = reference_delivery(project, state_name="deliver-remed-clarify.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    (project / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    ev_doc = fx["converge"]["evidence_records"][0]
    ev_rel = "evidence/implement/EVD-010.json"
    (project / ev_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / ev_rel).write_text(json.dumps(ev_doc), encoding="utf-8")

    driver = UnifiedDriver(project, "Deliver with remediation clarification")
    driver.reply("classify-goal", result={"outcome": "DELIVER", "contract_path": fx["contract_path"], "contract_id": "wrong-char-retry", "contract_revision": "v1", "scope_included": fx["auth"]["scope"]["included"], "scope_excluded": []})
    driver.answer("authorize-delivery")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": fx["deliverable"]["product_version"], "test_reports": [fx["converge"]["test_reports"][1]], "evidence_records": [ev_doc]}, evidence=[tasks_rel, ev_rel])
    driver.reply("converge", result={"outcome": "DEVIATIONS_FOUND", "remediation_items": ["Clarify ambiguous retry cap"]})
    nxt = driver.reply("tasks-remediate", result={"outcome": "NEEDS_CLARIFICATION", "question": "What is the maximum retry count?"})
    assert nxt["type"] == "gate" and nxt["gate"]["step_id"] == "upstream-reentry-gate"


def test_unified_sdd_converge_phase_completed_with_remaining_obligations_loops_until_converged(project: Path) -> None:
    from tests.workflows._exit_fixtures import reference_plan

    fx = reference_delivery(project, state_name="deliver-phase-rem-ob.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    (project / tasks_rel).write_text(json.dumps(reference_plan(), indent=2) + "\n", encoding="utf-8")
    ev_doc = fx["converge"]["evidence_records"][0]
    ev_rel = "evidence/implement/EVD-010.json"
    (project / ev_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / ev_rel).write_text(json.dumps(ev_doc), encoding="utf-8")

    driver = UnifiedDriver(project, "Deliver multi-phase feature")
    driver.reply("classify-goal", result={"outcome": "DELIVER", "contract_path": fx["contract_path"], "contract_id": "wrong-char-retry", "contract_revision": "v1", "scope_included": fx["auth"]["scope"]["included"], "scope_excluded": []})
    driver.answer("authorize-delivery")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED"), indent=2) + "\n", encoding="utf-8")
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": fx["deliverable"]["product_version"], "remaining_obligations": ["OBL-002"], "test_reports": [fx["converge"]["test_reports"][1]], "evidence_records": [ev_doc]}, evidence=[tasks_rel, ev_rel])
    c2_req = driver.reply("converge", result={"outcome": "PHASE_COMPLETED", "remaining_obligations": ["OBL-002"]})["request"]
    assert "tasks" in c2_req["step_id"] and c2_req["mode"] == "PLAN"

    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    eval1 = state["step_results"]["evaluate-cycle"]["output"]["data"]
    assert eval1["outcome"] == "MORE_TASKS_REMAINING"
    assert eval1["remaining_obligations"] == ["OBL-002"]

    t2 = {"task_id": "T002", "task_type": "FEATURE", "description": "Deliver phase 2 obligation", "refs": ["FR-001"], "done_when": "test passes", "status": "PENDING", "verified_evidence_refs": []}
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED", extra_tasks=[t2]), indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    t2_done = dict(t2, status="COMPLETED")
    (project / tasks_rel).write_text(json.dumps(reference_plan(status="COMPLETED", extra_tasks=[t2_done]), indent=2) + "\n", encoding="utf-8")
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T002"], "product_version": fx["deliverable"]["product_version"], "test_reports": [fx["converge"]["test_reports"][1]], "evidence_records": [ev_doc]}, evidence=[tasks_rel, ev_rel])
    done = driver.reply("converge", result=fx["converge"])
    assert done["type"] == "done" and done["status"] == "completed"
    assert (project / "evidence/state/deliver-exit.json").is_file()
    state2 = json.loads(driver.state_path.read_text(encoding="utf-8"))
    eval2 = state2["step_results"]["evaluate-cycle"]["output"]["data"]
    assert eval2["outcome"] == "READY_FOR_ACCEPTANCE"
    assert eval2["remaining_obligations"] == []


def test_unified_sdd_experiment_evaluate_feasible_with_remaining_obligations_loops_next_cycle(project: Path) -> None:
    from tests.workflows._exit_fixtures import make_tasks_json

    exp_dir = "tests/explore/EXP-003-loop"
    tasks_rel = f"{exp_dir}/tasks.json"
    t1 = {"task_id": "T001", "task_type": "DEMO", "story_id": None, "phase_id": "P1", "description": "Build probe step 1", "mode": None, "refs": ["EXP-003"], "depends": [], "done_when": "step 1 runs", "status": "PENDING", "verified_evidence_refs": [], "research_conclusion": None}
    t2 = {"task_id": "T002", "task_type": "DEMO", "story_id": None, "phase_id": "P2", "description": "Build probe step 2", "mode": None, "refs": ["EXP-003"], "depends": [], "done_when": "step 2 runs", "status": "PENDING", "verified_evidence_refs": [], "research_conclusion": None}
    vc1 = [{"condition_id": "EXP-003/DELIVERABLE", "source_id": "EXP-003", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T001", "depends": [], "done_when": "step 1 runs"}]
    t1["refs"].append("GOV-PHASE")
    vc1.append({"condition_id": "GOV-PHASE/DELIVERABLE", "source_id": "GOV-PHASE", "kind": "OBJECTIVE",
                "layer": "DELIVERABLE", "responsible_task": "T001", "depends": [], "done_when": "Verify compatibility"})
    vc2 = vc1 + [{"condition_id": "EXP-003/DELIVERABLE-2", "source_id": "EXP-003", "kind": "OBJECTIVE", "layer": "DELIVERABLE", "responsible_task": "T002", "depends": [], "done_when": "step 2 runs"}]
    tasks_path = project / tasks_rel
    tasks_path.parent.mkdir(parents=True, exist_ok=True)
    tasks_path.write_text(json.dumps(make_tasks_json([t1], kind="experiment", explore_dir=exp_dir, verification_coverage=vc1), indent=2) + "\n", encoding="utf-8")
    (project / exp_dir / "demo.py").write_text("print('ok')\n", encoding="utf-8")
    ta = {"test_id": "EXP-003", "asset_path": f"{exp_dir}/demo.py", "lifecycle_state": "EXPERIMENTAL", "ci_discovery": "excluded", "reverse_imports": []}
    ev_rel1 = _write_task_evidence(
        project, f"{exp_dir}/EVD-901.json", evidence_id="EVD-901", evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-003", "T001"], object_kind="experiment", object_id="EXP-003",
        method_kind="demo_execution", demo_runnable=True, artifacts=[f"{exp_dir}/demo.py"], test_asset=ta,
    )
    ev_rel2 = _write_task_evidence(
        project, f"{exp_dir}/EVD-902.json", evidence_id="EVD-902", evidence_kind="EXPERIMENT_RUN",
        target_refs=["EXP-003", "T002"], object_kind="experiment", object_id="EXP-003",
        method_kind="demo_execution", demo_runnable=True, artifacts=[f"{exp_dir}/demo.py"], test_asset=ta,
    )

    driver = UnifiedDriver(project, "Iterative experiment evaluation")
    driver.reply("classify-goal", result={"outcome": "RESEARCH", "context_kind": "experiment"})
    driver.reply("research", result={"outcome": "NEEDS_EVIDENCE", "explore_dir": exp_dir, "experiment_id": "EXP-003"})
    driver.reply("qa-research-review", result={"outcome": "PASS"})
    driver.answer("approve")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "explore_dir": exp_dir})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    t1_done = dict(t1, status="COMPLETED")
    tasks_path.write_text(json.dumps(make_tasks_json([t1_done], kind="experiment", explore_dir=exp_dir, verification_coverage=vc1), indent=2) + "\n", encoding="utf-8")
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/demo.py", ev_rel1],
        "test_reports": [specialist_report(project, "EXP-003", "DELIVERABLE", source=f"{exp_dir}/demo.py")],
        "evidence_records": [ev_rel1]})
    driver.reply("converge", result={"outcome": "DELIVERABLE_READY", "evidence_refs": [ev_rel1]})
    c2_req = driver.reply("evaluate-experiment", result={"outcome": "FEASIBLE", "remaining_obligations": ["EXP-STEP-2"], "written_paths": [f"{exp_dir}/demo.py", ev_rel1]}, evidence=[ev_rel1])["request"]
    assert "tasks" in c2_req["step_id"] and c2_req["mode"] == "PLAN"

    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    eval1 = state["step_results"]["evaluate-cycle"]["output"]["data"]
    assert eval1["work_kind"] == "EXPERIMENT"
    assert eval1["outcome"] == "MORE_TASKS_REMAINING"
    assert eval1["remaining_obligations"] == ["EXP-STEP-2"]

    tasks_path.write_text(json.dumps(make_tasks_json([t1_done, t2], kind="experiment", explore_dir=exp_dir, verification_coverage=vc2), indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "explore_dir": exp_dir})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    t2_done = dict(t2, status="COMPLETED")
    tasks_path.write_text(json.dumps(make_tasks_json([t1_done, t2_done], kind="experiment", explore_dir=exp_dir, verification_coverage=vc2), indent=2) + "\n", encoding="utf-8")
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T002"], "product_version": "1.0.0", "written_paths": [f"{exp_dir}/demo.py", ev_rel2], "evidence_records": [ev_rel2]})
    driver.reply("converge", result={"outcome": "DELIVERABLE_READY", "evidence_refs": [ev_rel1, ev_rel2]})
    done = driver.reply("evaluate-experiment", result={"outcome": "FEASIBLE", "written_paths": [f"{exp_dir}/demo.py", ev_rel2]}, evidence=[ev_rel2])
    assert done["type"] == "done" and done["status"] == "completed"


def test_unified_sdd_accept_ledger_backed_bug_triage_without_package_path_repairs_and_reaccepts(project: Path) -> None:
    from tests.workflows._exit_fixtures import _write_junit

    deliver_100 = reference_delivery(project, state_name="deliver-100-ledger-bug.json")
    driver = UnifiedDriver(project, "Accept wrong-char-retry@v1 ledger-backed bug")
    driver.reply("classify-goal", result={"outcome": "ACCEPT", "context_kind": "feature", "engineering_exit_path": deliver_100["state_path"]})
    driver.answer("report-deviations UAT-001: broken")

    ledger_path = project / "specs/001-wrong-char-retry/v1/acceptance.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    ledger["rounds"][-1]["findings"].append({"finding_id": "F-001", "finding_nature": "DEFECT", "disposition": "FIX", "reproduction_evidence": "REPRODUCED"})
    ledger_path.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")

    qa_req = driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "findings": ["F-001"]})["request"]
    assert not (project / "bugs/BUG-001/bug-package.json").exists()
    assert json.loads(qa_req["args"])["package_path"] == "specs/001-wrong-char-retry/v1/acceptance.json"
    bug_gate = driver.reply("qa-bug-review", result={"outcome": "PASS"})
    assert bug_gate["type"] == "gate" and "review-bug-triage" in bug_gate["gate"]["step_id"]

    tasks_req = driver.answer("approve-all")["request"]
    assert json.loads(tasks_req["args"])["package_path"] == "specs/001-wrong-char-retry/v1/acceptance.json"
    auth_doc = json.loads((project / json.loads(tasks_req["args"])["authorization_path"]).read_text(encoding="utf-8"))
    assert "specs/001-wrong-char-retry/v1/acceptance.json" in auth_doc["target"]["content_digests"]

    tasks_rel = _write_tasks_file(project, "bugs/LEDGER-001/tasks.json", ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    j101_dig = _write_junit(project, "junit-ledger-1.0.1.xml", [("tests.unit.test_retry", "test_f_001_reg", "PASSED")])
    evd = json.loads(json.dumps(deliver_100["converge"]["evidence_records"][0]))
    evd.update({"evidence_id": "EVD-111", "evidence_kind": "REGRESSION_CHECK", "subject": {"object_kind": "finding", "object_id": "F-001", "target_refs": ["F-001", "T001"]}})
    evd["version_binding"]["product_version"]["version_id"] = "1.0.1"
    evd["method"] = {"kind": "automated_test", "command_or_steps": "pytest tests.unit.test_retry::test_f_001_reg", "reproducible": True}
    evd["actual_result"]["before_after"] = {"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True}
    evd_rel = "evidence/implement/EVD-111.json"
    (project / evd_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / evd_rel).write_text(json.dumps(evd), encoding="utf-8")
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1",
        "test_reports": [specialist_report(project, "F-001", "UNIT", version="1.0.1",
                                            source="src/hanzi_practice/retry.py", env=evd["environment"])],
        "evidence_records": [evd]}, evidence=[tasks_rel, evd_rel])

    uat_evd = json.loads(json.dumps(deliver_100["converge"]["evidence_records"][0]))
    uat_evd["evidence_id"] = "EVD-112"
    uat_evd["version_binding"]["product_version"]["version_id"] = "1.0.1"
    conv_101 = {
        "outcome": "CONVERGED", "product_version": "1.0.1",
        "required_conditions": [{"condition_ref": "F-001", "layer": "UNIT"}],
        "required_verifications": [{"condition_ref": "F-001", "layer": "UNIT", "tests": ["tests.unit.test_retry::test_f_001_reg"]}, {"condition_ref": "UAT-001", "layer": "DELIVERABLE", "evidence_refs": ["EVD-112"]}],
        "test_reports": [{"report_id": "RUN-111", "path": "test-results/junit-ledger-1.0.1.xml", "format": "junit-xml", "digest": j101_dig, "product_version": "1.0.1", "contract_revision": "v1", "entrypoint": "python -m pytest tests -q --junitxml=test-results/junit-ledger-1.0.1.xml"}],
        "evidence_records": [evd, uat_evd],
    }
    _verify_repaired_product(project, conv_101)
    reaccept = driver.reply("converge", result=conv_101, evidence=[evd_rel])
    assert reaccept["type"] == "gate" and reaccept["gate"]["step_id"] == "collect-uat-feedback"
    driver.answer("pass-batch")
    done = driver.answer("signoff-release")
    assert done["type"] == "done" and done["status"] == "completed"


@pytest.mark.parametrize("qa_version", ["1.0.1", "2.0.0"])
def test_unified_sdd_standalone_bug_completes_verified_exit_without_feature_contract(project: Path, qa_version: str) -> None:
    tasks_rel = _write_tasks_file(project, "bugs/BUG-001/tasks.json", ["- [ ] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    ev_rel = _write_task_evidence(
        project, "bugs/BUG-001/EVD-301.json", evidence_id="EVD-301", evidence_kind="REGRESSION_CHECK",
        target_refs=["F-001", "T001"], product_version="1.0.1", object_kind="finding", object_id="F-001", contract_ref=None,
        before_after={"before_status": "FAILED", "after_status": "PASSED", "before_product_version": "1.0.0", "after_product_version": "1.0.1", "finding_refs": ["F-001"], "comparable_conditions": True},
    )
    driver = UnifiedDriver(project, "Fix standalone crash F-001")
    driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-001", "findings": ["F-001"]})
    driver.reply("qa-bug-review", result={"outcome": "PASS"})
    driver.answer("approve-all")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "BUG_FIX"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    _write_tasks_file(project, tasks_rel, ["- [X] T001 [BUGFIX] Fix F-001 | Refs: F-001 | Depends: none | Done when: regression passes"])
    driver.reply("implement", result={"outcome": "COMPLETE", "completed_tasks": ["T001"], "product_version": "1.0.1",
        "test_reports": [specialist_report(project, "F-001", "UNIT", version="1.0.1")],
        "evidence_records": [ev_rel]}, evidence=[tasks_rel, ev_rel])
    done = driver.reply("converge", result={"outcome": "CONVERGED", "product_version": qa_version})
    if qa_version != "1.0.1":
        assert done.get("status") == "failed" and "VERSION_MISMATCH" in done["error"]
        assert not (project / "evidence/state/bug-exit.json").exists()
        return
    assert done["type"] == "done" and done["status"] == "completed"
    bug_exit_path = project / "evidence/state/bug-exit.json"
    assert bug_exit_path.is_file()
    assert not (project / "evidence/state/deliver-exit.json").exists()
    assert json.loads(bug_exit_path.read_text(encoding="utf-8"))["domain_result"]["outcome"] == "VERIFIED"
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    assert state["step_results"]["evaluate-cycle"]["output"]["data"]["outcome"] == "VERIFIED"


def test_specialist_regression_requires_same_case_for_each_authorized_finding(project: Path) -> None:
    from sdd_workflow.workflows.step.validate import _load_contract_check

    findings = ["F-001", "F-002"]
    lines = [f"- [ ] T00{i} [BUGFIX] Fix {f} | Refs: {f} | Depends: none | Done when: regression passes"
             for i, f in enumerate(findings, 1)]
    path = _write_tasks_file(project, "bugs/BUG-001/tasks.json", lines)
    driver = UnifiedDriver(project, "Fix both crashes")
    driver.reply("classify-goal", result={"outcome": "BUG", "context_kind": "bug"})
    driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "bug_id": "BUG-001", "findings": findings})
    driver.reply("qa-bug-review", result={"outcome": "PASS"})
    driver.answer("approve-all")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": path, "work_kind": "BUG_FIX"})
    driver.reply("qa-task-review", result={"outcome": "PASS"})
    steps = json.loads(driver.state_path.read_bytes())["step_results"]
    review = steps["validate-task-review"]["output"]["data"]
    _write_tasks_file(project, path, [line.replace("[ ]", "[X]") for line in lines])
    after = specialist_report(project, "F-001", "UNIT", version="1.0.1")
    prior = project / "src/before.json"
    prior.write_text(json.dumps({"cases": [{"test_id": "scope", "status": "FAILED"}]}))
    before = {
        **after, "path": "src/before.json", "digest": _sha256_file(prior), "report_id": "prior",
        "phase": "BEFORE_FIX", "product_version": "1.0.0",
        "case_bindings": [{"test_id": "scope", "layer": "UNIT", "condition_refs": findings}],
    }
    implementation = {"product_version": "1.0.1", "test_reports": [before, after]}
    inputs = {
        "acceptance_version": 1, "plan_review": review, "deliverable": implementation,
        "authorization": steps["review-bug-triage"]["output"]["persisted"]["decision_path"],
        "converge": {"outcome": "CONVERGED", "product_version": "1.0.1", "required_verifications": [{
            "condition_ref": "F-001", "layer": "UNIT", "finding_refs": findings, "tests": ["scope"],
            "before_fix": {"report_id": "prior", "product_version": "1.0.0", "comparable_conditions": True},
        }]},
    }
    cc = _load_contract_check()
    for prior_refs, current_refs, expected in [
        (findings, findings, True),
        (["F-999"], findings, False),
        (findings, ["F-001"], False),
    ]:
        before["case_bindings"][0]["condition_refs"] = prior_refs
        after["case_bindings"][0]["condition_refs"] = current_refs
        completed = cc.check_tasks(project, path, mode="completion", assigned_tasks=["T001", "T002"],
                                   completed_tasks=["T001", "T002"], work_kind="BUG_FIX",
                                   plan_review=review, acceptance_version=1, **implementation)
        exit_result = cc.check_accept_repair_exit(project, inputs=inputs)
        for result in (completed, exit_result):
            assert result["valid"] is expected, result["violations"]
            if not expected:
                assert any("F-002" in v["message"] for v in result["violations"])


def test_unified_sdd_refactor_qa_loop_resolves_distinct_gaps_across_three_iterations(project: Path) -> None:
    import hashlib

    import contract_check as cc

    goal = "Refactor src/app.py responsibility"
    pkg_rel = "refactors/REF-001/v1/work-package.json"
    pkg_path = project / pkg_rel
    pkg_path.parent.mkdir(parents=True, exist_ok=True)
    ctx = {"outcome": "REFACTOR", "context_kind": "refactor"}
    ctx_digest = cc._compute_effective_context_digest(ctx, user_goal=goal)

    def _write_pkg(note: str) -> str:
        doc = {
            "refactor_id": "REF-001",
            "revision": "v1",
            "refactor_type": "RESPONSIBILITY",
            "included": ["REF-001"],
            "summary": note,
            "behavior_baseline": "Existing behavior preserved",
            "target_baseline": "Cleaner module boundaries",
            "baseline_records": [
                {"kind": "BEHAVIOR_BASELINE", "status": "PASSED", "evidence": "tests/test_app.py"},
                {"kind": "REFACTOR_TARGET_CHECK", "status": "PASSED", "evidence": "metrics/coupling.json"},
            ],
            "targets": [{"target_id": "TGT-001", "metric": "coupling"}],
        }
        raw = (json.dumps(doc, indent=2) + "\n").encode("utf-8")
        pkg_path.write_bytes(raw)
        return "sha256:" + hashlib.sha256(raw).hexdigest()

    def _report(digest: str, items: list[dict]) -> dict:
        return {
            "rules_version": RULES_VERSION,
            "target_digest": digest,
            "target_revision": "v1",
            "scope_snapshot_digest": ctx_digest,
            "independent_domains": [],
            "coverage_items": items,
        }

    scope_it = {"item_id": "CHK-SC-1", "dimension": "confirmed_scope", "scope_ref": "REF-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["REF-001"], "basis": "Covered", "conclusion": "PASS"}
    obl_it = {"item_id": "CHK-OB-1", "dimension": "delivery_obligations", "scope_ref": "REF-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["REF-001"], "basis": "Covered", "conclusion": "PASS"}
    acc_it = {"item_id": "CHK-AC-1", "dimension": "acceptance_mapping", "scope_ref": "TGT-001", "severity": "REQUIRED", "applicability": "APPLICABLE", "target_refs": ["TGT-001"], "basis": "Covered", "conclusion": "PASS"}

    driver = UnifiedDriver(project, goal)
    driver.reply("classify-goal", result=ctx)
    d1 = _write_pkg("Initial draft")
    driver.reply("refactor", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001", "package_path": pkg_rel})

    # Iteration 1: omits both confirmed_scope and delivery_obligations -> GAPS_FOUND (fp_1)
    rev1 = driver.reply("qa-refactor-review", result={"outcome": "ISSUES_FOUND", "qa_coverage_report": _report(d1, [acc_it])})
    assert re.sub(r":\d+$", "", rev1["request"]["step_id"]).split(":")[-1] == "refactor-revise"
    fp1 = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]["validate-refactor-qa-coverage"]["output"]["data"]["gap_fingerprint"]
    assert fp1.startswith("sha256:")

    # Iteration 2: resolves confirmed_scope in place (same pkg_rel), still omits delivery_obligations -> GAPS_FOUND (fp_2 != fp_1)
    d2 = _write_pkg("Added scope details")
    driver.reply("refactor-revise", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001", "package_path": pkg_rel})
    rev2 = driver.reply("qa-refactor-review", result={"outcome": "ISSUES_FOUND", "qa_coverage_report": _report(d2, [scope_it, acc_it])})
    assert re.sub(r":\d+$", "", rev2["request"]["step_id"]).split(":")[-1] == "refactor-revise"
    fp2 = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]["validate-refactor-qa-coverage"]["output"]["data"]["gap_fingerprint"]
    assert fp2.startswith("sha256:") and fp2 != fp1

    # Iteration 3: resolves remaining delivery_obligations in place -> VALID (fp_3 == "") and advances to review-refactor-plan
    d3 = _write_pkg("Complete coverage")
    driver.reply("refactor-revise", result={"outcome": "WORK_PACKAGE_READY", "refactor_id": "REF-001", "package_path": pkg_rel})
    gate = driver.reply("qa-refactor-review", result={"outcome": "PASS", "qa_coverage_report": _report(d3, [scope_it, obl_it, acc_it])})
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "review-refactor-plan"
    fp3 = json.loads(driver.state_path.read_text(encoding="utf-8"))["step_results"]["validate-refactor-qa-coverage"]["output"]["data"]["gap_fingerprint"]
    assert fp3 == ""


def test_unified_sdd_specify_blocked_skips_qa_spec_review(project: Path) -> None:
    driver = UnifiedDriver(project, "Add CLI status --json")
    gate1 = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "requires_govern_proposal": False,
            "requirement_summary": "Add CLI status --json",
            "scope_included": ["Add status --json"],
            "scope_excluded": [],
            "matched_domains": ["DOM-CLI-SDK"],
            "domain_rules_version": RULES_VERSION,
            "prototype_applicability": "NOT_APPLICABLE",
        },
    )
    assert gate1["request"]["step_id"].endswith("govern-propose")
    spec_req = driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    assert spec_req["request"]["step_id"] == "specify"
    done = driver.reply("specify", result={"outcome": "BLOCKED", "summary": "Cannot author draft yet."})
    assert done["type"] == "done"
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    assert "qa-spec-review" not in state["step_results"]


def test_unified_sdd_forwards_scope_snapshot_and_qa_findings_across_loops(project: Path) -> None:
    goal = "Fix rate limiter off-by-one"
    driver = UnifiedDriver(project, goal)
    triage_req = driver.reply(
        "classify-goal",
        result={
            "outcome": "BUG",
            "requirement_summary": goal,
            "scope_included": ["Fix src/limiter.py"],
            "scope_excluded": [],
            "matched_domains": ["DOM-CLI-SDK"],
            "domain_rules_version": RULES_VERSION,
        },
    )
    assert triage_req["request"]["step_id"] == "bug-triage"
    pkg_rel = "bugs/BUG-001/bug-package.json"
    (project / pkg_rel).parent.mkdir(parents=True, exist_ok=True)
    (project / pkg_rel).write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "artifact": "bug-package",
                "package_id": "BUG-001",
                "title": "Off-by-one",
                "revision": "v1",
                "lifecycle_state": "DRAFT",
                "product_version": "1.0.0",
                "contract": None,
                "summary": "Reproduced",
                "scope": {"included": ["F-001"], "excluded": []},
                "findings": [{"finding_id": "F-001", "finding_nature": "DEFECT", "disposition": "FIX", "summary": "Bug"}],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    qa_req = driver.reply("bug-triage", result={"outcome": "FIX_REQUIRED", "package_path": pkg_rel})
    assert qa_req["request"]["step_id"] == "qa-bug-review"
    qa_args = json.loads(qa_req["request"]["args"])
    assert qa_args["scope_snapshot_digest"].startswith("sha256:")
    assert qa_args["effective_context"]["outcome"] == "BUG"
    assert qa_args["prior_qa_coverage_gaps"] == []

    finding = [{"severity": "HIGH", "description": "Missing boundary domain assessment"}]
    rev_req = driver.reply("qa-bug-review", result={"outcome": "CRITICAL_ISSUES", "findings": finding, "summary": "Add domain assessment"})
    assert rev_req["request"]["step_id"].endswith("bug-revise")
    rev_args = json.loads(rev_req["request"]["args"])
    assert rev_args["qa_findings"] == finding
    assert rev_args["qa_summary"] == "Add domain assessment"


def test_authorize_delivery_persists_all_scope_when_specify_uses_prose_scope(project: Path) -> None:
    goal = "Add non-UI CLI status --json command"
    prose_inc = ["Add status --json subcommand in src/cli.py."]
    prose_exc = ["UI or HTML prototype work."]
    driver = UnifiedDriver(project, goal)
    g1 = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "requires_govern_proposal": False,
            "requirement_summary": goal,
            "scope_included": prose_inc,
            "scope_excluded": prose_exc,
            "matched_domains": ["DOM-CLI-SDK"],
            "domain_rules_version": RULES_VERSION,
            "prototype_applicability": "NOT_APPLICABLE",
        },
    )
    assert g1["request"]["step_id"].endswith("govern-propose")
    driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_id": "fixture",
            "contract_revision": "v1",
            "prototype_applicability": "NOT_APPLICABLE",
            "scope_included": prose_inc,
            "scope_excluded": prose_exc,
        },
    )
    g2 = driver.reply("qa-spec-review", result={"outcome": "PASS"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"] == "authorize-delivery"
    tasks_req = driver.answer("authorize-delivery")
    assert tasks_req["request"]["step_id"] == "tasks"
    tasks_args = json.loads(tasks_req["request"]["args"])
    dec_path = tasks_args["authorization_path"]
    assert dec_path
    dec = json.loads((project / dec_path).read_text(encoding="utf-8"))
    assert dec["decision_kind"] == "DELIVERY_AUTHORIZATION"
    assert dec["scope"] == {"included": ["ALL"], "excluded": prose_exc}

    # Editing a settled review cannot silently change the authorized scope.
    from sdd_workflow.core.data_contracts import record_human_decision

    rev_dec_path = next(
        p for p in (project / "decisions").glob("DEC-*.json")
        if json.loads(p.read_bytes())["decision_kind"] == "REVIEW_APPROVAL"
    )
    rev_dec = json.loads(rev_dec_path.read_text(encoding="utf-8"))
    rev_dec["scope"] = {"included": ["SCOPE-001"], "excluded": []}
    rev_dec_path.write_text(json.dumps(rev_dec, indent=2) + "\n", encoding="utf-8")
    state = json.loads(driver.state_path.read_text(encoding="utf-8"))
    g3_entry = state["step_results"]["authorize-delivery"]["output"]["last_decision"]
    c_path = state["step_results"]["validate-draft-contract"]["output"]["data"]["contract_path"]
    rec_scope = record_human_decision(
        project,
        rel_path="decisions/DEC-099.json",
        decision_id="DEC-099",
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id="fixture",
        contract_id="fixture",
        contract_revision="v1",
        version="v1",
        digest_paths=[c_path],
        included=["ALL"],
        excluded=[],
        run_id=state["run_id"],
        gate_step_or_id="authorize-delivery",
        gate_decision=g3_entry,
    )
    assert not rec_scope["valid"]
    assert "PREREQUISITE_INVALID" in {v["code"] for v in rec_scope["violations"]}
