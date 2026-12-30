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
    assert gate["gate"]["step_id"] == "confirm-requirements"
    analysis = driver.answer("confirm-requirements")["request"]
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
    revise.answer("confirm-requirements")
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
    driver.answer("confirm-requirements")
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
    driver.answer("confirm-requirements")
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
    driver.answer("confirm-requirements")
    change = proposal(tmp_path, "2.0.0")
    change["candidate"]["delivery_phase"]["compatibility_baseline"] = "v3.0.0"
    driver.reply("govern-propose", result=change)
    end = driver.answer(choice)
    assert end["status"] in {"completed", "aborted"}
    assert cc.require_governance(tmp_path) == before
    assert driver.dispatched_operations() == ["sdd.specify", "sdd.govern"]
