"""Governance is usable only after an approval covering the live policy."""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from sdd_workflow.core.index import sync_index
from sdd_workflow.core.install import CoreInstallError, core_install
from sdd_workflow.workflows.handoff import HandoffError
from tests.governance import apply_proposal, proposal, ratify
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/python"))
import contract_check as cc  # noqa: E402

GOV = ".sdd/governance.json"


def test_governance_states(tmp_path: Path) -> None:
    result = cc.check_engineering_governance(tmp_path)
    assert result["status"] == "MISSING" and not result["usable"]
    core_install(tmp_path, source="test-pin")
    seed = cc.check_engineering_governance(tmp_path)
    assert seed["status"] == "UNRATIFIED" and not seed["usable"]
    assert not cc.check_engineering_governance(tmp_path, require_ratified=True)["valid"]
    path = tmp_path / GOV
    doc = json.loads(path.read_bytes())
    doc["ratified_at"] = "2026-01-01T00:00:00Z"
    for raw in (json.dumps(doc), "{", "null", '{"boundaries":7}', '{"approved_decisions":[{}]}'):
        path.write_text(raw, encoding="utf-8")
        bad = cc.check_engineering_governance(tmp_path)
        assert bad["status"] == "INVALID" and bad["reasons"] and bad["next_action"]
        assert not bad["usable"]


def test_install_does_not_reseed_after_approval(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")
    (tmp_path / GOV).unlink()
    (tmp_path / "decisions").mkdir(exist_ok=True)
    (tmp_path / "decisions/DEC-001.json").write_text(
        json.dumps({"decision_kind": "GOVERNANCE_DECISION", "verdict": "APPROVE"}))
    with pytest.raises(CoreInstallError, match="Restore"):
        core_install(tmp_path, source="test-pin", force=True)
    assert not (tmp_path / GOV).exists()
    assert cc.check_engineering_governance(tmp_path)["next_action"] == "RESTORE_GOVERNANCE"


def begin(root: Path, intent: str = "SPECIFY") -> UnifiedDriver:
    core_install(root, source="test-pin")
    sync_index(root)
    driver = UnifiedDriver(root, "Support offline use")
    first = driver.reply("classify-goal", result={
        "outcome": intent, "scope_included": ["ALL"], "summary": "Offline use", "contract_id": "offline",
    })
    assert first["request"]["step_id"] == "initial-governance-proposal"
    return driver


def initial(root: Path) -> dict:
    proposed = proposal(root, "1.0.0")
    proposed["candidate"]["delivery_phase"] = {"phase": "OFFLINE_ITERATION", "compatibility_baseline": "N/A"}
    proposed["candidate"]["principles"] = [{"id": "PRN-001", "title": "Offline", "statement": "Work offline."}]
    return proposed


@pytest.mark.parametrize("intent", ["SPECIFY", "ARCHITECTURE", "BUG", "ACCEPT", "DELIVER", "REFACTOR", "RESEARCH", "CLEANUP"])
def test_seed_cannot_skip_first_approval(tmp_path: Path, intent: str) -> None:
    driver = begin(tmp_path, intent)
    for outcome in ("UNCHANGED", "NO_ARCHITECTURAL_CHANGE"):
        with pytest.raises(HandoffError):
            driver.reply("initial-governance-proposal", result={"outcome": outcome})
    assert cc.check_engineering_governance(tmp_path)["status"] == "UNRATIFIED"


@pytest.mark.parametrize("choice", ["reject", "defer"])
def test_no_approval_no_baseline_change(tmp_path: Path, choice: str) -> None:
    driver = begin(tmp_path)
    seed = (tmp_path / GOV).read_bytes()
    driver.reply("initial-governance-proposal", result=initial(tmp_path))
    end = driver.answer(choice)
    assert end["status"] == ("aborted" if choice == "reject" else "completed")
    assert seed == (tmp_path / GOV).read_bytes()
    assert not list((tmp_path / "decisions").glob("DEC-*.json"))
    assert driver.dispatched_operations() == ["sdd.specify", "sdd.govern"]


def test_first_approval_revise_resume_and_continue_goal(tmp_path: Path) -> None:
    driver = begin(tmp_path)
    question = driver.reply("initial-governance-proposal", result={"outcome": "NEEDS_CLARIFICATION", "question": "Phase?"})
    assert question["gate"]["message"] == "Phase?"
    driver.answer("offline")
    first = initial(tmp_path)
    review = driver.reply("initial-governance-proposal", result=first)
    assert "OFFLINE_ITERATION" in review["gate"]["message"] and "Work offline." in review["gate"]["message"]
    driver.answer("revise-spec")
    revised_req = driver.answer("Protect local data")["request"]
    assert json.loads(revised_req["args"])["feedback"] == "Protect local data"
    revised = initial(tmp_path)
    revised["candidate"]["invariants"] = [{"id": "INV-001", "statement": "No remote writes."}]
    driver.reply("initial-governance-proposal", result=revised)
    req = driver.answer("approve-governance")["request"]
    driver.engine().resume(driver.run)
    assert driver.next()["request"] == req
    rejected = apply_proposal(driver, req, patch=first["candidate"], expect_success=False)
    assert rejected["violations"][0]["code"] == "GOVERNANCE_CONTENT_MISMATCH"
    assert cc.check_engineering_governance(tmp_path)["status"] == "UNRATIFIED"
    apply_proposal(driver, req)
    assert not apply_proposal(driver, req)["changed"]
    gate = driver.reply("apply-initial-governance", result={"outcome": "RATIFIED"}, evidence=[GOV])
    analysis = gate["request"]
    assert json.loads(analysis["args"])["goal"] == "Support offline use"
    author = driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    assert author["request"]["mode"] == "AUTHOR"


def test_governance_lifecycle_and_index_are_independent(tmp_path: Path) -> None:
    driver = begin(tmp_path, "ARCHITECTURE")
    agents = tmp_path / "AGENTS.md"
    original = agents.read_bytes()
    driver.reply("initial-governance-proposal", result=initial(tmp_path))
    with patch("sdd_workflow.core.data_contracts.datetime") as clock:
        clock.now.return_value = datetime(2021, 1, 2, tzinfo=timezone.utc)
        req = driver.answer("approve-governance")["request"]
    apply_proposal(driver, req)
    end = driver.reply("apply-initial-governance", result={"outcome": "APPLIED"}, evidence=[GOV])
    assert end["status"] == "completed" and "sdd-planner" not in driver.dispatched_roles()
    charter = tmp_path / GOV
    first = json.loads(charter.read_bytes())
    assert first["ratified_at"] and first["delivery_phase"]["decided_by_decision_id"] == "DEC-001"
    revise = UnifiedDriver(tmp_path, "Add a boundary")
    revise.reply("classify-goal", result={"outcome": "ARCHITECTURE"})
    change = proposal(tmp_path)
    change["candidate"]["boundaries"] = [{
        "id": "SYS-APP", "kind": "SYS", "responsibility": "Offline app",
        "owned_paths": ["src/"], "allowed_dependencies": [],
    }]
    revise.reply("govern-propose", result=change)
    apply_proposal(revise, revise.answer("confirm-spec")["request"])
    assert revise.reply("apply-governance-arch-cmd", result={"outcome": "APPLIED"}, evidence=[GOV])["status"] == "completed"
    updated = charter.read_bytes()
    doc = json.loads(updated)
    assert doc["ratified_at"] == first["ratified_at"] == "2021-01-02T00:00:00Z"
    assert doc["updated_at"] != first["updated_at"] and len(doc["approved_decisions"]) == 2
    assert cc.check_engineering_governance(tmp_path)["usable"]
    core_install(tmp_path, source="new-pin")
    assert not sync_index(tmp_path)["changed"]
    assert agents.read_bytes() == original
    assert charter.read_bytes() == updated


def test_direct_scripts_and_status(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")

    def run(script, *args):
        return subprocess.run([sys.executable, str(tmp_path / ".sdd/scripts/python" / script), *args],
                              cwd=tmp_path, capture_output=True, text=True, check=False)

    check = run("contract_check.py", "check-engineering-governance", "--require-ratified", "--json")
    assert check.returncode == 1 and json.loads(check.stdout)["status"] == "UNRATIFIED"
    from sdd_workflow.core.data_contracts import read_artifact

    report = read_artifact(tmp_path, artifact_kind="governance", rel_path=GOV)
    standalone = run("contract_check.py", "read-artifact", "--kind", "governance", "--json")
    assert report == json.loads(standalone.stdout)
    assert report["status"] == "UNRATIFIED" and not report["usable"]
    for script, args in (("create_new_feature.py", ["--json", "new"]), ("setup_tasks.py", ["--json"])):
        result = run(script, *args)
        assert result.returncode == 1 and "PROPOSE_GOVERNANCE" in result.stderr
    assert not (tmp_path / "specs").exists()
    ratify(tmp_path)
    result = run("contract_check.py", "check-engineering-governance", "--require-ratified", "--json")
    assert result.returncode == 0 and json.loads(result.stdout)["usable"]


@pytest.mark.parametrize("fault", ["phase", "policy", "missing", "wrong_decision", "expired", "time", "unbound", "unreviewed", "binding", "role"])
def test_invalid_charter_cannot_grant_authority(tmp_path: Path, fault: str) -> None:
    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    doc = json.loads((tmp_path / GOV).read_bytes())
    ref = tmp_path / doc["approved_decisions"][0]
    decision = json.loads(ref.read_bytes())
    if fault == "phase":
        doc["delivery_phase"]["decided_by_decision_id"] = "DEC-999"
    elif fault == "policy":
        doc["verification_obligations"]["require_test_first"] = False
    elif fault == "time":
        doc["ratified_at"] = "2021-01-01T00:00:00Z"
    elif fault == "missing":
        ref.unlink()
    elif fault == "expired":
        decision["expires_at"] = "2020-01-01T00:00:00Z"
    elif fault == "unreviewed":
        decision["source"]["choice"] = "defer"
    elif fault == "binding":
        decision["target"]["content_digests"] = {"prompt_digest": "sha256:" + "0" * 64}
        decision["source"]["prompt_digest"] = "sha256:" + "0" * 64
    elif fault == "role":
        del decision["actor"]["role"]
    elif fault == "unbound":
        del decision["target"]["governance_digest"]
    else:
        decision["target"]["object_id"] = "another-project"
    if ref.exists():
        ref.write_text(json.dumps(decision), encoding="utf-8")
    (tmp_path / GOV).write_text(json.dumps(doc), encoding="utf-8")
    result = cc.check_engineering_governance(tmp_path)
    assert result["status"] == "INVALID" and not result["usable"] and result["violations"]


def test_resume_rechecks_decisions_without_consuming_pending_request(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    driver = UnifiedDriver(tmp_path, "Make a feature")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "summary": "Feature", "scope_included": ["ALL"]})
    pending = driver.reply("govern-propose", result={"outcome": "NO_ARCHITECTURAL_CHANGE"})
    assert pending["request"]["mode"] == "AUTHOR"
    decision = tmp_path / json.loads((tmp_path / GOV).read_bytes())["approved_decisions"][0]
    original = decision.read_bytes()
    checkpoint = driver.state_path.read_bytes()
    decision.unlink()
    assert driver.next()["type"] == "resume"
    with pytest.raises(ValueError, match="REPAIR_GOVERNANCE"):
        driver.engine().resume(driver.run)
    assert driver.state_path.read_bytes() == checkpoint
    decision.write_bytes(original)
    driver.engine().resume(driver.run)
    assert driver.next()["request"] == pending["request"]


def test_reject_stale_baseline_between_decision_and_apply(tmp_path: Path) -> None:
    driver = begin(tmp_path)
    driver.reply("initial-governance-proposal", result=initial(tmp_path))
    req = driver.answer("approve-governance")["request"]
    path = tmp_path / GOV
    seed = path.read_bytes()
    path.write_bytes(seed + b" ")
    result = apply_proposal(driver, req, expect_success=False)
    assert result["violations"][0]["code"] == "GOVERNANCE_BASELINE_CHANGED"
    assert path.read_bytes() == seed + b" "
    path.write_bytes(seed)
    apply_proposal(driver, req)
    driver.engine().resume(driver.run)
    assert driver.next()["request"] == req


def test_missing_governance_after_defer_can_initialize(tmp_path: Path) -> None:
    (tmp_path / "decisions").mkdir()
    (tmp_path / "decisions/DEC-001.json").write_text(
        json.dumps({"decision_kind": "GOVERNANCE_DECISION", "verdict": "DEFER"}))
    assert cc.check_engineering_governance(tmp_path)["next_action"] == "INITIALIZE_GOVERNANCE"
    core_install(tmp_path, source="test-pin")
    assert cc.check_engineering_governance(tmp_path)["status"] == "UNRATIFIED"


def test_missing_pending_approval_blocks_apply_until_repaired(tmp_path: Path) -> None:
    driver = begin(tmp_path)
    driver.reply("initial-governance-proposal", result=initial(tmp_path))
    req = driver.answer("approve-governance")["request"]
    record = tmp_path / req["authorization"]
    original = record.read_bytes()
    record.unlink()
    blocked = driver.next()
    assert blocked["type"] == "resume" and req["authorization"] in blocked["error"]
    with pytest.raises(ValueError, match="REPAIR_GOVERNANCE"):
        driver.engine().resume(driver.run)
    record.write_bytes(original)
    assert driver.next()["request"] == req


def test_invalid_revision_never_reaches_author(tmp_path: Path) -> None:
    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    driver = UnifiedDriver(tmp_path, "Revise governance for a new feature")
    driver.reply("classify-goal", result={"outcome": "SPECIFY", "summary": "Feature", "scope_included": ["ALL"]})
    result = driver.reply("govern-propose", result={"outcome": "PROPOSAL_READY", "target_version": "2.0.0"})
    assert result["status"] == "failed" and "request" not in result
    assert cc.check_engineering_governance(tmp_path)["usable"]


def test_apply_report_cannot_substitute_for_writing_the_approved_charter(tmp_path: Path) -> None:
    driver = begin(tmp_path)
    driver.reply("initial-governance-proposal", result=initial(tmp_path))
    driver.answer("approve-governance")
    failed = driver.reply("apply-initial-governance", result={"outcome": "APPLIED"}, evidence=[GOV])
    assert failed["status"] == "failed" and "INVALID_GOVERNANCE_DECISION" in failed["error"]
    assert cc.check_engineering_governance(tmp_path)["status"] == "UNRATIFIED"


@pytest.mark.parametrize("choice", ["reject", "defer"])
def test_declined_revision_keeps_last_ratified_policy(tmp_path: Path, choice: str) -> None:
    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    before = cc.require_governance(tmp_path)
    driver = UnifiedDriver(tmp_path, "Change the baseline")
    driver.reply("classify-goal", result={"outcome": "ARCHITECTURE"})
    change = proposal(tmp_path, "2.0.0")
    change["candidate"]["delivery_phase"]["compatibility_baseline"] = "v3.0.0"
    driver.reply("govern-propose", result=change)
    end = driver.answer(choice)
    assert end["status"] in {"completed", "aborted"}
    assert cc.require_governance(tmp_path) == before
    assert driver.dispatched_operations() == ["sdd.specify", "sdd.govern"]


def _amend_ratified(root: Path, version: str, *, summary: str = "Amend charter") -> str:
    amend = UnifiedDriver(root, f"Amend governance to {version}")
    amend.reply("classify-goal", result={"outcome": "ARCHITECTURE"})
    change = proposal(root, version, summary)
    change["candidate"]["principles"] = [
        {"id": "PRN-001", "title": f"Rule {version}", "statement": f"Enforce {version}.", "verification_layer": "INTEGRATION"}
    ]
    amend.reply("govern-propose", result=change)
    req = amend.answer("confirm-spec")["request"]
    apply_proposal(amend, req)
    done = amend.reply("apply-governance-arch-cmd", result={"outcome": "APPLIED"}, evidence=[GOV])
    assert done["status"] == "completed", done
    return cc.require_governance(root)["fingerprint"]


def test_review_gates_show_human_summary_and_validate_revised_proposal(tmp_path: Path) -> None:
    driver = begin(tmp_path, "ARCHITECTURE")
    review = driver.reply("initial-governance-proposal", result=initial(tmp_path))
    msg = review["gate"]["message"]
    assert "OFFLINE_ITERATION" in msg and "Work offline." in msg
    assert '"schema_version"' not in msg and "{" not in msg
    req = driver.answer("approve-governance")["request"]
    apply_proposal(driver, req)
    driver.reply("apply-initial-governance", result={"outcome": "RATIFIED"}, evidence=[GOV])

    revise = UnifiedDriver(tmp_path, "Revise governance")
    revise.reply("classify-goal", result={"outcome": "ARCHITECTURE"})
    first = proposal(tmp_path, "1.1.0", "Add boundary summary")
    gate = revise.reply("govern-propose", result=first)
    assert "1.1.0" in gate["gate"]["message"] and "Add boundary summary" in gate["gate"]["message"]
    assert '"schema_version"' not in gate["gate"]["message"]
    revise.answer("revise-spec")
    revise.answer("Change version")
    bad = revise.reply("revise-governance-proposal", result={"outcome": "PROPOSAL_READY", "target_version": "9.9.9"})
    assert bad["status"] == "failed" and "gate" not in bad


def _start_deliver_at_tasks(tmp_path: Path) -> tuple[UnifiedDriver, dict, str]:
    from tests.workflows._exit_fixtures import reference_delivery, reference_plan

    core_install(tmp_path, source="test-pin")
    ratify(tmp_path)
    fx = reference_delivery(tmp_path, state_name="gov-drift-deliver.json")
    tasks_rel = "specs/001-wrong-char-retry/v1/tasks.json"
    tasks_doc = reference_plan()
    for task in tasks_doc["tasks"]:
        task["status"] = "PENDING"
        task["verified_evidence_refs"] = []
    (tmp_path / tasks_rel).write_text(json.dumps(tasks_doc, indent=2) + "\n", encoding="utf-8")
    driver = UnifiedDriver(tmp_path, "Deliver specs/001-wrong-char-retry/v1/contract.json")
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
    tasks_req = driver.answer("authorize-delivery")["request"]
    assert tasks_req["step_id"] == "tasks"
    return driver, fx, tasks_rel


def _complete_inflight(driver: UnifiedDriver, req: dict, result: dict, *, evidence: list[str] | None = None) -> dict:
    from sdd_workflow.workflows.handoff import build_outcome

    driver.engine().resume(
        driver.run,
        outcome=build_outcome(
            req["request_id"],
            "completed",
            evidence=evidence or [],
            result=result,
            invoked_role=req["role"],
            invoked_mode=req["mode"],
        ),
    )
    return driver.next()


def test_stage05_tasks_ratified_drift_reenters_upstream_without_deadlock(tmp_path: Path) -> None:
    driver, fx, tasks_rel = _start_deliver_at_tasks(tmp_path)
    tasks_req = driver.next()["request"]
    f2 = _amend_ratified(tmp_path, "1.1.0")
    blocked = driver.next()
    assert blocked["type"] == "resume" and "REAUTHORIZE" in blocked["error"]

    # Completing in-flight tasks settles, skips QA review, and escalates to upstream-reentry-gate.
    gate = _complete_inflight(
        driver, tasks_req, {"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"}, evidence=[tasks_rel]
    )
    assert gate["type"] == "gate" and gate["gate"]["step_id"] == "upstream-reentry-gate"
    assert "GOVERNANCE_DRIFT" in gate["gate"]["message"]
    assert "sdd-qa" not in driver.dispatched_roles()

    # Choosing return-to-upstream re-baselines governance to f2 so upstream-revise-spec & next iteration work.
    revise_req = driver.answer("return-to-upstream")["request"]
    assert revise_req["step_id"] == "upstream-revise-spec"
    confirm = driver.reply(
        "upstream-revise-spec",
        result={"outcome": "DRAFT_READY", "contract_path": fx["contract_path"], "contract_revision": "v1"},
        evidence=[fx["contract_path"]],
    )
    prop_req = confirm["request"]
    assert json.loads(prop_req["args"])["governance_fingerprint"] == f2
    next_change = proposal(tmp_path, "1.2.0", "Follow-up after drift")
    after_prop = driver.reply("govern-propose", result=next_change)
    assert after_prop["type"] == "request" and after_prop["request"]["mode"] == "AUTHOR"


def test_stage06_implement_stage07_converge_drift_and_step_results_recency(tmp_path: Path) -> None:
    from tests.workflows._exit_fixtures import reference_plan

    driver, fx, tasks_rel = _start_deliver_at_tasks(tmp_path)
    state_doc = fx["converge"]
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"}, evidence=[tasks_rel])
    (tmp_path / "qa.txt").write_text("QA pass", encoding="utf-8")
    impl_req = driver.reply("qa-task-review", result={"outcome": "PASS"}, evidence=["qa.txt"])["request"]
    assert impl_req["step_id"] == "implement"

    # Amend governance while implement is pending -> skips converge and routes to upstream-reentry-gate.
    f2 = _amend_ratified(tmp_path, "1.1.0")
    done_tasks = reference_plan(status="COMPLETED")
    (tmp_path / tasks_rel).write_text(json.dumps(done_tasks, indent=2) + "\n", encoding="utf-8")
    gate1 = _complete_inflight(
        driver,
        impl_req,
        {
            "outcome": "COMPLETE",
            "completed_tasks": [t["task_id"] for t in done_tasks["tasks"]],
            "product_version": fx["deliverable"]["product_version"],
            "test_reports": state_doc["test_reports"],
            "evidence_records": state_doc["evidence_records"],
        },
        evidence=[tasks_rel],
    )
    assert gate1["type"] == "gate" and gate1["gate"]["step_id"] == "upstream-reentry-gate", gate1
    assert "sdd.converge" not in driver.dispatched_operations()

    # Reauthorize expanded scope: iteration 2 re-runs verify-governance-stage05 (f2) after iteration-1 recheck-governance (f1).
    tasks_req2 = driver.answer("authorize-expanded-scope")["request"]
    assert tasks_req2["step_id"] == "tasks"
    assert driver.next()["request"] == tasks_req2
    def amended_plan(status):
        plan = reference_plan(status=status)
        task = next(t for t in plan["tasks"] if t["task_type"] == "FEATURE")
        task["refs"].append("PRN-001")
        plan["verification_coverage"].append({
            "condition_id": "PRN-001/INTEGRATION", "source_id": "PRN-001",
            "layer": "INTEGRATION", "kind": "OBJECTIVE",
            "responsible_task": task["task_id"], "depends": [task["task_id"]],
            "done_when": "Integration case enforces the amended principle.",
        })
        return plan

    pending_tasks = amended_plan("PENDING")
    (tmp_path / tasks_rel).write_text(json.dumps(pending_tasks, indent=2) + "\n", encoding="utf-8")
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": tasks_rel, "work_kind": "DELIVER"}, evidence=[tasks_rel])
    impl_req2 = driver.reply("qa-task-review", result={"outcome": "PASS"}, evidence=["qa.txt"])["request"]
    assert impl_req2["step_id"] == "implement"
    done_tasks2 = amended_plan("COMPLETED")
    bindings = state_doc["test_reports"][-1]["case_bindings"]
    binding = next(row for row in bindings if row["layer"] == "INTEGRATION")
    binding["condition_refs"] = [*binding["condition_refs"], "PRN-001"]
    condition = {"condition_ref": "PRN-001", "layer": "INTEGRATION"}
    state_doc["required_conditions"].append(condition)
    state_doc["required_verifications"].append({**condition, "tests": [binding["test_id"]]})
    (tmp_path / tasks_rel).write_text(json.dumps(done_tasks2, indent=2) + "\n", encoding="utf-8")
    conv_req = driver.reply(
        "implement",
        result={
            "outcome": "COMPLETE",
            "completed_tasks": [t["task_id"] for t in done_tasks2["tasks"]],
            "product_version": fx["deliverable"]["product_version"],
            "test_reports": state_doc["test_reports"],
            "evidence_records": state_doc["evidence_records"],
        },
        evidence=[tasks_rel],
    )["request"]
    assert conv_req["step_id"] == "converge"

    # Amend governance while converge is pending -> skips persisting deliver-exit.json and escalates.
    f3 = _amend_ratified(tmp_path, "1.2.0")
    assert f3 != f2
    gate2 = _complete_inflight(
        driver,
        conv_req,
        {**fx["converge"], "outcome": "CONVERGED", "test_reports": state_doc["test_reports"], "evidence_records": state_doc["evidence_records"]},
        evidence=["qa.txt"],
    )
    assert gate2["type"] == "gate" and gate2["gate"]["step_id"] == "upstream-reentry-gate", gate2
    assert not (tmp_path / "evidence" / "state" / "deliver-exit.json").exists()


def test_direct_domain_guards_check_prerequisites_preflight_and_windows_paths(tmp_path: Path) -> None:
    from sdd_workflow.workflows.base import StepContext, StepStatus
    from sdd_workflow.workflows.step.validate import ValidateStep
    from tests.script_helpers import write_feature_json, write_sample_json_contract
    from tests.workflows._exit_fixtures import make_tasks_json, stage_deliver_exit

    # 1. core_install preflight must fail before creating .sdd/ when approval history exists (case-insensitive .JSON).
    preflight_proj = tmp_path / "preflight"
    (preflight_proj / "decisions").mkdir(parents=True)
    (preflight_proj / "decisions" / "DEC-001.JSON").write_text(
        json.dumps({"decision_kind": "GOVERNANCE_DECISION", "verdict": "APPROVE"}), encoding="utf-8"
    )
    assert cc.check_engineering_governance(preflight_proj)["next_action"] == "RESTORE_GOVERNANCE"
    with pytest.raises(CoreInstallError, match="Restore"):
        core_install(preflight_proj, source="test-pin")
    assert not (preflight_proj / ".sdd").exists()

    # 2. Domain-layer checks, ValidateStep, and check_prerequisites.py must reject UNRATIFIED seeds directly.
    proj = tmp_path / "unratified"
    proj.mkdir()
    core_install(proj, source="test-pin")
    fx = stage_deliver_exit(proj, state_name="unratified-exit.json")
    write_feature_json(proj, "specs/001-demo")
    write_sample_json_contract(proj / "specs" / "001-demo", with_tasks=True)
    tasks_rel = "specs/001-demo/tasks.json"
    (proj / tasks_rel).write_text(
        json.dumps(make_tasks_json([{"task_id": "T001", "task_type": "FEATURE", "description": "x", "refs": ["FR-001"], "done_when": "ok"}])),
        encoding="utf-8",
    )

    def run_prereq(*args: str):
        return subprocess.run(
            [sys.executable, str(proj / ".sdd/scripts/python/check_prerequisites.py"), *args],
            cwd=proj, capture_output=True, text=True, check=False,
        )

    assert run_prereq("--json", "--paths-only").returncode == 0
    assert run_prereq("--json", "--no-persist").returncode == 0
    for blocked_args in (("--json", "--require-contract"), ("--json", "--require-tasks"), ("--json",)):
        res = run_prereq(*blocked_args)
        assert res.returncode == 1 and "PROPOSE_GOVERNANCE" in res.stderr

    assert not cc.check_tasks(proj, tasks_rel, mode="assignment", assigned_tasks=["T001"])["valid"]
    assert not cc.check_deliver_exit(proj, inputs={"authorization": fx["auth"], "deliverable": fx["deliverable"], "converge": fx["converge"], "handoff": fx["handoff"], "handoff_evidence": [fx["state_path"]]})["valid"]
    assert not cc.check_accept_entry_readiness(proj, inputs={"prepare": {"outcome": "DIRECT_FEEDBACK"}})["valid"]
    assert cc.stage05_review_snapshot(proj, inputs={"tasks_path": tasks_rel})["outcome"] == "BLOCKED"
    assert not cc.check_state(proj, json.loads((proj / fx["state_path"]).read_bytes()), verify_files=True)["valid"]
    val_res = ValidateStep().execute(
        {"id": "v-assign", "type": "validate", "check": "task_assignment", "inputs": {"tasks_path": tasks_rel, "assigned_tasks": ["T001"]}},
        StepContext(project_root=str(proj)),
    )
    assert val_res.status is StepStatus.FAILED

    # 3. After ratification, CLI normalizes relative OS path spellings while strict API still rejects unsafe separators.
    ratify(proj)
    dec_ref = json.loads((proj / GOV).read_bytes())["approved_decisions"][0]
    variants = [f"./{dec_ref}"]
    if sys.platform == "win32":
        variants.append(dec_ref.replace("/", "\\"))
    for variant in variants:
        cli_ok = subprocess.run(
            [
                sys.executable,
                str(proj / ".sdd/scripts/python/contract_check.py"),
                "check-engineering-governance",
                "--approved-decision",
                variant,
                "--require-approved-decision",
                "--json",
            ],
            cwd=proj,
            capture_output=True,
            text=True,
            check=False,
        )
        assert cli_ok.returncode == 0, (variant, cli_ok.stdout, cli_ok.stderr)
        assert json.loads(cli_ok.stdout)["usable"] is True
    assert not cc.check_engineering_governance(proj, approved_decision_path=dec_ref.replace("/", "\\"), require_approved_decision=True)["valid"]
