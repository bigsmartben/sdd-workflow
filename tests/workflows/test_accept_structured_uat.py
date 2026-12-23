"""Accept 3.0.0: structured human UAT, pause and resume, re-acceptance rounds and strict signoff."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from specify_cli.core.install import core_install
from specify_cli.workflows.base import RunStatus
from specify_cli.workflows.engine import RunState, WorkflowEngine
from tests.workflows.test_scenarios import Driver

COLLECT_OPTIONS = ["pass-batch", "report-deviations", "confirm-and-signoff", "pause", "reject"]
REPAIR_SKILLS = {"sdd-triage", "sdd-converge", "sdd-implement", "sdd-tasks", "sdd-specify"}


@pytest.fixture
def project(tmp_path):
    core_install(tmp_path, source="example-pin")
    return tmp_path


def _base(step_id):
    return re.sub(r":\d+$", "", step_id)


def _round(number, version, outcome):
    return {"outcome": outcome, "round": number, "product_version": version, "progress": {"round": number}}


def _results(driver):
    return json.loads(driver.state.read_text(encoding="utf-8"))["step_results"]


def _dispatched(driver):
    skills = set()
    for entry in _results(driver).values():
        request = ((entry.get("output") or {}).get("request") or {}) if isinstance(entry, dict) else {}
        if request.get("skill"):
            skills.add(request["skill"])
    return skills


def _at_collect_gate(project):
    driver = Driver(project, "accept", {"spec": "Formal UAT of wrong-char-retry@v1 on build 1.0.0"})
    first = driver.next()["request"]
    assert first["step_id"] == "prepare-acceptance"
    assert "tasks.md" in first["prompt"] and "engineering_verification_status" in first["prompt"]
    assert driver.reply("prepare-acceptance", result={"outcome": "CONTRACT_UAT"})["request"]["step_id"].endswith(
        "present-scenarios"
    )
    gate = driver.reply("present-scenarios", result={"outcome": "SCENARIOS_READY"})
    assert gate["type"] == "gate" and gate["gate"]["options"] == COLLECT_OPTIONS
    assert gate["gate"]["allow_text"] is True
    return driver


def test_contract_uat_without_deliver_history_signs_off_in_one_pass(project):
    from tests.workflows._exit_fixtures import stage_accept_exit

    assert not list(project.glob("specs/**/tasks.md"))
    fx = stage_accept_exit(project, findings=("F-001",), signoff_key="release_signoff", prefix="onepass")
    driver = _at_collect_gate(project)
    record = driver.answer("collect", "confirm-and-signoff")["request"]
    assert record["step_id"] == "record-uat-feedback"
    assert "ACCEPTANCE_SIGNOFF" in record["prompt"] and "without asking twice" in record["prompt"]
    evaluate = driver.reply("record-uat-feedback", result={"outcome": "SIGNED_OFF"})["request"]
    assert evaluate["step_id"] == "evaluate-round"
    closeout = driver.reply("evaluate-round", result=_round(1, fx["signoff_version"], "SIGNED_OFF"))["request"]
    assert closeout["step_id"] == "closeout"
    done = driver.reply("closeout", result=fx["accepted"], evidence=[fx["accepted_path"]])
    assert done["type"] == "done"
    assert not _dispatched(driver) & REPAIR_SKILLS
    ids = set(_results(driver))
    assert not ids & {"triage", "record-fix-authorization", "verify", "confirm-signoff", "record-signoff"}


@pytest.mark.parametrize("choice", ["signoff-release", "signoff-batch", "signoff-item", "pause", "reject"])
def test_no_deviation_feedback_goes_to_human_conclusion_without_triage(project, choice):
    from tests.workflows._exit_fixtures import stage_accept_exit

    driver = _at_collect_gate(project)
    assert driver.answer("collect", "pass-batch")["request"]["step_id"] == "record-uat-feedback"
    evaluate = driver.reply("record-uat-feedback", result={"outcome": "NO_DEVIATIONS"})["request"]
    assert evaluate["step_id"] == "evaluate-round"
    gate = driver.reply("evaluate-round", result=_round(1, "1.0.1", "READY_FOR_SIGNOFF"))
    assert gate["type"] == "gate"
    assert gate["gate"]["options"] == ["signoff-release", "signoff-batch", "signoff-item", "pause", "reject"]
    assert not _dispatched(driver) & REPAIR_SKILLS and "triage" not in _results(driver)
    if choice == "reject":
        aborted = driver.answer("confirm", "reject")
        assert aborted["status"] == "aborted" and aborted["type"] == "none"
        return
    if choice == "pause":
        record = driver.answer("confirm", choice)["request"]
        assert record["step_id"] == "record-signoff" and "verify-authorization" in record["prompt"]
        closeout = driver.reply("record-signoff", result={"outcome": "PAUSED"})["request"]
        assert closeout["step_id"] == "closeout"
        assert driver.reply("closeout", result={"outcome": "PAUSED"})["type"] == "done"
        return
    key = {"signoff-release": "release_signoff", "signoff-batch": "batch_signoff", "signoff-item": "item_signoff"}[choice]
    choice_text = {
        "signoff-release": "signoff-release",
        "signoff-batch": "signoff-batch UAT-001, UAT-002",
        "signoff-item": "signoff-item UAT-001 exclude UAT-002",
    }[choice]
    fx = stage_accept_exit(project, findings=("F-001",), signoff_key=key, prefix=f"nd-{choice}")
    record = driver.answer("confirm", choice_text)["request"]
    assert record["step_id"] == "record-signoff" and "verify-authorization" in record["prompt"]
    closeout = driver.reply("record-signoff", result=fx["record_signoff"])["request"]
    assert closeout["step_id"] == "closeout"
    assert driver.reply("closeout", result=fx["accepted"], evidence=[fx["accepted_path"]])["type"] == "done"


def test_unfinished_uat_pauses_and_survives_a_new_session(project):
    driver = _at_collect_gate(project)
    gate = driver.next()
    session = WorkflowEngine(project, allow_gate_prompt=False)
    assert session.resume(driver.run).status is RunStatus.PAUSED
    assert driver.next() == gate
    record = driver.answer("collect", "pause")["request"]
    assert record["step_id"] == "record-uat-feedback"
    driver.reply("record-uat-feedback", result={"outcome": "PAUSED"})
    closeout = driver.reply("evaluate-round", result=_round(1, "1.0.0", "PAUSED"))["request"]
    assert closeout["step_id"] == "closeout"
    assert driver.reply("closeout", result={"outcome": "PAUSED"})["type"] == "done"
    assert RunState.load(driver.run, project).status is RunStatus.COMPLETED
    ids = set(_results(driver))
    assert not ids & {"confirm-signoff", "record-signoff", "triage"}


@pytest.mark.parametrize(
    ("choice", "reprepared", "expected"),
    [
        ("provide-matching-baseline", "CONTRACT_UAT", "present-scenarios"),
        ("direct-feedback", "DIRECT_FEEDBACK", "triage"),
        ("pause-affected", "PAUSED", "closeout"),
        ("reject", None, None),
    ],
)
def test_version_mismatch_never_judges_against_the_wrong_baseline(project, choice, reprepared, expected):
    driver = Driver(project, "accept", {"spec": "Build 1.0.0 against contract v2"})
    gate = driver.reply("prepare-acceptance", result={"outcome": "VERSION_MISMATCH", "summary": "1.0.0 vs v2"})
    assert gate["type"] == "gate" and "1.0.0 vs v2" in gate["gate"]["message"]
    assert gate["gate"]["options"] == ["provide-matching-baseline", "pause-affected", "direct-feedback", "reject"]
    assert not _dispatched(driver) & REPAIR_SKILLS
    if choice == "reject":
        assert driver.answer("version", "reject")["status"] == "aborted"
        return
    request = driver.answer("version", choice)["request"]
    assert request["step_id"] == "reprepare-acceptance" and choice in request["prompt"]
    follow = driver.reply("reprepare-acceptance", result={"outcome": reprepared})["request"]
    assert follow["step_id"].endswith(expected)


def test_multiple_rounds_repair_reaccept_and_sign_off_without_stale_state(project):
    from tests.workflows._exit_fixtures import stage_accept_exit

    fx1 = stage_accept_exit(project, findings=("F-001",), product_version="1.0.1", signoff_key="release_signoff", prefix="r1")
    fx2 = stage_accept_exit(project, findings=("F-002",), product_version="1.0.1", signoff_key="release_signoff", prefix="r2")
    driver = Driver(project, "accept", {"spec": "Formal UAT of wrong-char-retry@v1 on build 1.0.0"})
    driver.reply("prepare-acceptance", result=fx1["prepare"])
    driver.reply("present-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("collect", "report-deviations")

    # Round 1: only the deviation enters Triage; the tasks repair meets a decision and a wrong root cause.
    assert driver.reply("record-uat-feedback", result={"outcome": "DEVIATIONS_FOUND"})["request"]["skill"] == "sdd-triage"
    driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
    driver.answer("review", "approve F-001")
    driver.reply(
        "record-fix-authorization",
        result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "repair_mode": "USE_TASKS"},
    )
    driver.reply("converge", result={"outcome": "TASKS_APPENDED"})
    first_implement = driver.next()["request"]
    ask = {"outcome": "NEEDS_DECISION", "question": "Use the restricted helper?", "options": ["approve", "reject"]}
    gate = driver.reply("implement", result={**ask, "affected_tasks": ["T001"]})
    assert gate["gate"]["step_id"].endswith("initial-review-implementation")
    resumed = driver.answer("impl", "approve")["request"]
    assert f"Implement request: {first_implement['request_id']}" in resumed["args"]
    assert resumed["args"].startswith(first_implement["args"] + "\n")
    driver.reply("resume-implement", result={"outcome": "COMPLETE"})
    first_verify = driver.next()["request"]
    assert first_verify["step_id"] == "verify" and "test_reports" in first_verify["prompt"]
    driver.reply("verify", result={"outcome": "REANALYZE_ROOT_CAUSE", "gap_fingerprint": "rc-1"})
    driver.reply("reanalyze-triage", result={"outcome": "FIX_REQUIRED"})
    driver.answer("reauth", "approve")
    driver.reply("remediate-fix", result={"outcome": "COMPLETE"})
    reverify = driver.next()["request"]
    assert first_verify["request_id"] in reverify["prompt"]
    driver.reply("reverify", result={**fx1["verified"], "verify_request": first_verify["request_id"]}, evidence=[fx1["verified_path"]])
    evaluate = driver.next()["request"]
    assert evaluate["step_id"] == "evaluate-round"
    present = driver.reply("evaluate-round", result=_round(1, "1.0.1", "NEEDS_REACCEPTANCE"))["request"]
    assert present["step_id"].endswith("present-scenarios") and "after_product_version" in present["prompt"]

    # Round 2: nothing from round 1 may leak into the gap handling, verification or reanalysis.
    driver.reply("present-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("collect", "report-deviations")
    driver.reply("record-uat-feedback", result={"outcome": "DEVIATIONS_FOUND"})
    driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
    driver.answer("review", "approve F-002")
    driver.reply(
        "record-fix-authorization",
        result={"outcome": "FIX_AUTHORIZED", "included": ["F-002"], "repair_mode": "USE_TASKS"},
    )
    driver.reply("converge", result={"outcome": "TASKS_APPENDED"})
    second_implement = driver.next()["request"]
    assert second_implement["request_id"] != first_implement["request_id"]
    gate = driver.reply("implement", result={**ask, "affected_tasks": ["T002"]})
    assert gate["gate"]["step_id"].endswith("initial-review-implementation")
    resumed = driver.answer("impl", "approve")["request"]
    assert f"Implement request: {second_implement['request_id']}" in resumed["args"]
    assert driver.reply("resume-implement", result={"outcome": "COMPLETE"})["request"]["step_id"] == "verify"
    after_verify = driver.reply("verify", result=fx2["verified"], evidence=[fx2["verified_path"]])["request"]
    assert _base(after_verify["step_id"]).endswith("evaluate-round")
    driver.reply("evaluate-round", result=_round(2, "1.0.1", "NEEDS_REACCEPTANCE"))

    # Round 3: the human signs off the fixed version; no deviation, so no Triage or repair runs.
    driver.reply("present-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("collect", "confirm-and-signoff")
    signed = driver.reply("record-uat-feedback", result={"outcome": "SIGNED_OFF"})["request"]
    assert _base(signed["step_id"]).endswith("evaluate-round")
    closeout = driver.reply("evaluate-round", result=_round(3, "1.0.1", "SIGNED_OFF"))["request"]
    assert closeout["step_id"] == "closeout"
    assert driver.reply("closeout", result=fx2["accepted"], evidence=[fx2["accepted_path"]])["type"] == "done"
    assert not _results(driver).get("confirm-signoff")


def test_direct_feedback_without_a_reliable_contract_stays_clarification_safe(project):
    driver = Driver(project, "accept", {"spec": "The retry button feels wrong"})
    driver.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
    gate = driver.reply("triage", result={"outcome": "NEEDS_CLARIFICATION"})
    assert gate["type"] == "gate"
    record = driver.answer("review", "defer")["request"]
    assert record["step_id"] == "record-fix-authorization"
    driver.reply("record-fix-authorization", result={"outcome": "NO_FIX_AUTHORIZED"})
    driver.reply("evaluate-round", result=_round(1, "1.0.0", "NEEDS_CLARIFICATION"))
    assert driver.reply("closeout", result={"outcome": "NEEDS_CLARIFICATION"})["type"] == "done"
    assert not _dispatched(driver) & (REPAIR_SKILLS - {"sdd-triage"})
    ids = set(_results(driver))
    assert not ids & {"direct-fix", "converge", "implement", "verify", "confirm-signoff"}


# --- Independent sample project: real pytest, real checker, real engine ---------------------------

_BUGGY = '''VERSION = "1.0.0"


def retry_items(answers):
    return [char for char, _ in answers]


def show_retry_entry(answers):
    return bool(answers)
'''
_FIXED = '''VERSION = "1.0.1"


def retry_items(answers):
    return [char for char, correct in answers if not correct]


def show_retry_entry(answers):
    return any(not correct for _, correct in answers)
'''
_TESTS = '''import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from retry_app import retry_items, show_retry_entry


def test_f001_only_wrong_chars():
    assert retry_items([("a", True), ("b", False)]) == ["b"]


def test_f002_hide_when_all_right():
    assert show_retry_entry([("a", True)]) is False
'''
_UAT = "# UAT\n\n## UAT-001 Retry lists only the wrong characters\n\n## UAT-002 A perfect round hides the retry entry\n"


def _digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _run_pytest(proj: Path, report: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", f"--junitxml=test-results/{report}"],
        cwd=proj, capture_output=True, text=True, check=False,
    )


def _junit_status(path: Path) -> dict[str, str]:
    statuses = {}
    for case in ET.parse(path).getroot().iter("testcase"):
        failed = case.find("failure") is not None or case.find("error") is not None
        statuses[f"{case.get('classname')}::{case.get('name')}"] = "FAILED" if failed else "PASSED"
    return statuses


def _report(proj: Path, filename: str, report_id: str, version: str, phase: str) -> dict:
    path = proj / "test-results" / filename
    return {
        "report_id": report_id,
        "path": f"test-results/{filename}",
        "format": "junit-xml",
        "digest": _digest(path),
        "product_version": version,
        "contract_revision": "v1",
        "entrypoint": f"python -m pytest tests -q --junitxml=test-results/{filename}",
        "phase": phase,
    }


def _check(proj: Path, state: dict, name: str = "state.json") -> subprocess.CompletedProcess[str]:
    (proj / name).write_text(json.dumps(state), encoding="utf-8")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"
    return subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", name, "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )


def test_independent_sample_project_repairs_with_one_native_run_and_signs_off(tmp_path):
    proj = tmp_path / "mini-retry"
    (proj / "src").mkdir(parents=True)
    (proj / "tests").mkdir()
    (proj / "specs/001-mini/v1").mkdir(parents=True)
    (proj / "src/retry_app.py").write_text(_BUGGY, encoding="utf-8")
    (proj / "tests/test_retry_app.py").write_text(_TESTS, encoding="utf-8")
    spec, uat = proj / "specs/001-mini/v1/spec.md", proj / "specs/001-mini/v1/uat.md"
    spec.write_text("# Spec\n\nFR-001 Retry lists wrong characters.\n", encoding="utf-8")
    uat.write_text(_UAT, encoding="utf-8")
    core_install(proj, source="sample-pin")
    assert not list(proj.glob("specs/**/tasks.md"))
    uat_before = uat.read_bytes()

    # Build 1.0.0: one real run of the standard entry shows both deviations.
    before = _run_pytest(proj, "before-1.0.0.xml")
    assert before.returncode != 0
    before_status = _junit_status(proj / "test-results/before-1.0.0.xml")
    f1, f2 = sorted(before_status)
    assert set(before_status.values()) == {"FAILED"}

    # Build 1.0.1: ONE shared run covers both findings. No EVD, screenshot or extra report is created.
    (proj / "src/retry_app.py").write_text(_FIXED, encoding="utf-8")
    after = _run_pytest(proj, "after-1.0.1.xml")
    assert after.returncode == 0, after.stdout
    assert set(_junit_status(proj / "test-results/after-1.0.1.xml").values()) == {"PASSED"}
    assert not list(proj.glob("**/EVD-*"))

    def repaired(outcome="VERIFIED"):
        return {
            "scenario": "accept",
            "execution_status": "completed",
            "product_version": "1.0.1",
            "human_decision_state": "PENDING",
            "test_reports": [
                _report(proj, "before-1.0.0.xml", "RUN-B1", "1.0.0", "BEFORE_FIX"),
                _report(proj, "after-1.0.1.xml", "RUN-A1", "1.0.1", "AFTER_FIX"),
            ],
            "evidence_records": [],
            "domain_result": {
                "outcome": outcome,
                "scope": {
                    "object_id": "mini-retry", "contract_revision": "v1",
                    "included": ["F-001", "F-002"], "excluded": [],
                },
                "required_verifications": [
                    {"condition_ref": finding, "layer": "UNIT", "finding_refs": [finding], "tests": [test],
                     "before_fix": {"report_id": "RUN-B1", "product_version": "1.0.0", "comparable_conditions": True}}
                    for finding, test in (("F-001", f1), ("F-002", f2))
                ],
                "human_decision_state": "PENDING",
            },
        }

    for outcome in ("VERIFIED", "READY_FOR_REACCEPTANCE"):
        result = _check(proj, repaired(outcome))
        assert result.returncode == 0, result.stdout + result.stderr

    one_fails = repaired()
    after_path = proj / "test-results/after-1.0.1.xml"
    passing = after_path.read_text(encoding="utf-8")
    tree = ET.parse(after_path)
    for case in tree.getroot().iter("testcase"):
        if case.get("name") == "test_f002_hide_when_all_right":
            ET.SubElement(case, "failure", message="x")
    tree.write(after_path, encoding="utf-8")
    one_fails["test_reports"][1]["digest"] = _digest(after_path)
    assert _check(proj, one_fails).returncode == 1
    after_path.write_text(passing, encoding="utf-8")
    assert _check(proj, repaired()).returncode == 0

    wrong_build = repaired()
    wrong_build["test_reports"][1]["product_version"] = "1.0.0"
    stale = repaired()
    stale["test_reports"][1]["digest"] = "sha256:" + "0" * 64
    no_native_results = repaired()
    no_native_results["test_reports"] = []
    for broken in (wrong_build, stale, no_native_results):
        assert _check(proj, broken).returncode == 1

    # Strict signoff: only a verified human decision for this exact build, contract and scope is ACCEPTED.
    def signoff(**scope):
        return {
            "schema_version": "1.0", "decision_id": "DEC-050", "decision_kind": "ACCEPTANCE_SIGNOFF",
            "verdict": "APPROVE",
            "actor": {"actor_id": "owner-alice", "actor_kind": "human", "role": "product_owner"},
            "source": {"channel": "interactive_session", "trust_level": "verified_human", "reference": "session:mini"},
            "target": {
                "object_kind": "product_release", "object_id": "mini-retry", "contract_id": "mini-retry",
                "contract_revision": "v1", "version": "1.0.1",
                "content_digests": {
                    "specs/001-mini/v1/spec.md": _digest(spec), "specs/001-mini/v1/uat.md": _digest(uat),
                },
            },
            "scope": {"included": ["UAT-001", "UAT-002"], "excluded": [], "signoff_granularity": "RELEASE", **scope},
            "decided_at": "2026-12-17T12:00:00Z",
        }

    def accepted(decision=None, **domain):
        decision = decision or signoff()
        return {
            "scenario": "accept", "execution_status": "completed", "product_version": "1.0.1",
            "human_decision_state": "APPROVED", "human_decision": decision,
            "engineering_exit_ref": "mini-eng-exit.json",
            "uat_progress": [
                {"uat_id": uat_id, "status": "ACCEPTED", "product_version": "1.0.1"} for uat_id in ("UAT-001", "UAT-002")
            ],
            "domain_result": {
                "outcome": "ACCEPTED",
                "scope": {
                    "object_id": "mini-retry", "contract_revision": "v1",
                    "included": ["UAT-001", "UAT-002"], "excluded": [], "signoff_granularity": "RELEASE",
                },
                "engineering_verification_status": "INCOMPLETE", "deliver_exit_satisfied": False,
                **domain,
            },
        }

    eng_exit = {
        "scenario": "deliver",
        "execution_status": "completed",
        "product_version": "1.0.1",
        "human_decision_state": "PENDING",
        "test_reports": [_report(proj, "after-1.0.1.xml", "RUN-A1", "1.0.1", "AFTER_FIX")],
        "evidence_records": [
            {
                "schema_version": "1.0",
                "evidence_id": "EVD-900",
                "evidence_kind": "UAT_EXECUTION",
                "subject": {"object_kind": "uat_scenario", "object_id": "UAT-001", "target_refs": ["UAT-001", "UAT-002"]},
                "version_binding": {
                    "product_version": {"version_id": "1.0.1"},
                    "contract_ref": {
                        "contract_id": "mini-retry",
                        "revision": "v1",
                        "content_digests": {
                            "specs/001-mini/v1/spec.md": _digest(spec),
                            "specs/001-mini/v1/uat.md": _digest(uat),
                        },
                    },
                    "source_digests": {},
                },
                "environment": {
                    "os": "Windows 11",
                    "runtime": "Python 3.14",
                    "deployment_target": "local",
                    "data_profile": "synthetic",
                    "contains_sensitive_data": False,
                },
                "input": {"summary": "mini-retry run", "sample_refs": [], "parameters": {}},
                "method": {"kind": "live_product_run", "command_or_steps": "pytest", "reproducible": True},
                "recorded_at": "2026-12-23T00:00:00Z",
                "execution_status": "PASSED",
                "actual_result": {"summary": "live build verified", "metrics": {}, "artifacts": []},
                "producer": {"producer_kind": "vertical_skill", "producer_id": "sdd-implement"},
            }
        ],
        "domain_result": {
            "outcome": "READY_FOR_ACCEPTANCE",
            "scope": {
                "object_id": "mini-retry", "contract_revision": "v1",
                "included": ["UAT-001", "UAT-002"], "excluded": [],
            },
            "required_verifications": [
                {"condition_ref": "UAT-001", "layer": "UNIT", "tests": [f1]},
                {"condition_ref": "UAT-002", "layer": "UNIT", "tests": [f2]},
                {"condition_ref": "UAT-001", "layer": "DELIVERABLE", "evidence_refs": ["EVD-900"]},
            ],
            "human_decision_state": "PENDING",
        },
    }
    (proj / "mini-eng-exit.json").write_text(json.dumps(eng_exit), encoding="utf-8")
    (proj / "mini-verified.json").write_text(json.dumps(repaired("VERIFIED")), encoding="utf-8")
    (proj / "mini-accepted.json").write_text(json.dumps(accepted()), encoding="utf-8")

    # The real engine drives the same project: pause and resume, a repair round, re-acceptance, signoff.
    driver = Driver(proj, "accept", {"spec": "Formal UAT of mini-retry@v1 on build 1.0.0"})
    driver.reply("prepare-acceptance", result={
        "outcome": "CONTRACT_UAT", "product_version": "1.0.0", "contract_id": "mini-retry", "contract_revision": "v1"})
    gate = driver.reply("present-scenarios", result={"outcome": "SCENARIOS_READY"})
    assert WorkflowEngine(proj, allow_gate_prompt=False).resume(driver.run).status is RunStatus.PAUSED
    assert driver.next() == gate
    driver.answer("collect", "report-deviations")
    driver.reply("record-uat-feedback", result={"outcome": "DEVIATIONS_FOUND"})
    driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
    driver.answer("review", "approve-all")
    driver.reply("record-fix-authorization", result={
        "outcome": "FIX_AUTHORIZED", "included": ["F-001", "F-002"], "repair_mode": "DIRECT_FIX"})
    driver.reply("direct-fix", result={"outcome": "COMPLETE"})
    driver.reply("verify", result={"outcome": "VERIFIED", "state_path": "mini-verified.json"}, evidence=["mini-verified.json"])
    driver.reply("evaluate-round", result=_round(1, "1.0.1", "NEEDS_REACCEPTANCE"))
    driver.reply("present-scenarios", result={"outcome": "SCENARIOS_READY"})
    driver.answer("collect", "confirm-and-signoff")
    driver.reply("record-uat-feedback", result={"outcome": "SIGNED_OFF"})
    driver.reply("evaluate-round", result=_round(2, "1.0.1", "SIGNED_OFF"))
    assert driver.reply("closeout", result={"outcome": "ACCEPTED", "state_path": "mini-accepted.json"}, evidence=["mini-accepted.json"])["type"] == "done"

    ok = _check(proj, accepted(), "accepted.json")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    old_build = accepted()
    old_build["product_version"] = "1.0.0"
    wrong_revision = accepted()
    wrong_revision["domain_result"]["scope"]["contract_revision"] = "v2"
    item_as_release = accepted(signoff(signoff_granularity="ITEM"))
    claims_deliver_exit = accepted(deliver_exit_satisfied=True)
    deferred = accepted(remaining_items=["UAT-003"])
    for broken in (old_build, wrong_revision, item_as_release, claims_deliver_exit, deferred):
        assert _check(proj, broken, "accepted.json").returncode == 1

    # acceptance.md history is append-only and never holds the engine run cursor.
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    def ownership(actor, field, operation):
        return subprocess.run(
            [sys.executable, str(validator), "check-ownership", "--actor", actor,
             "--path", "specs/001-mini/v1/acceptance.md", "--operation", operation, "--field", field,
             "--project-root", str(proj), "--json"],
            capture_output=True, text=True, check=False,
        ).returncode

    assert ownership("sdd-bug", "scenario_progress", "append") == 0
    assert ownership("sdd-bug", "runtime_continuation_pointers", "write") == 1
    assert ownership("sdd-bug", "acceptance_signoff", "write") == 1
    assert ownership("sdd-triage", "scenario_progress", "append") == 1
    assert uat.read_bytes() == uat_before


@pytest.mark.parametrize(
    "bypass",
    ["bare_accepted", "pass_batch_forged_accepted", "item_choice_release_state", "wrong_version_signoff", "bare_verified"],
)
def test_accept_engine_blocks_bypass_outcomes_and_mismatched_signoffs(project, bypass):
    from tests.workflows._exit_fixtures import stage_accept_exit

    fx = stage_accept_exit(project, findings=("F-001",), signoff_key="release_signoff", prefix=f"byp-{bypass}")
    if bypass == "bare_verified":
        driver = Driver(project, "accept", {"spec": "Direct feedback"})
        driver.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
        driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
        driver.answer("review", "approve-all")
        driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "repair_mode": "DIRECT_FIX"})
        driver.reply("direct-fix", result={"outcome": "COMPLETE"})
        halted = driver.reply("verify", result={"outcome": "VERIFIED"})
        assert halted["status"] == "failed" and halted["type"] == "resume"
        assert _base(RunState.load(driver.run, project).current_step_id).endswith("check-accept-repair-exit")
        return

    driver = _at_collect_gate(project)
    if bypass == "pass_batch_forged_accepted":
        driver.answer("collect", "pass-batch")
        driver.reply("record-uat-feedback", result={"outcome": "SIGNED_OFF"})
        driver.reply("evaluate-round", result=_round(1, "1.0.1", "SIGNED_OFF"))
        halted = driver.reply("closeout", result=fx["accepted"], evidence=[fx["accepted_path"]])
    elif bypass == "bare_accepted":
        driver.answer("collect", "confirm-and-signoff")
        driver.reply("record-uat-feedback", result={"outcome": "SIGNED_OFF"})
        driver.reply("evaluate-round", result=_round(1, "1.0.1", "SIGNED_OFF"))
        halted = driver.reply("closeout", result={"outcome": "ACCEPTED"})
    elif bypass == "item_choice_release_state":
        driver.answer("collect", "pass-batch")
        driver.reply("record-uat-feedback", result={"outcome": "NO_DEVIATIONS"})
        driver.reply("evaluate-round", result=_round(1, "1.0.1", "READY_FOR_SIGNOFF"))
        driver.answer("confirm", "signoff-item")
        driver.reply("record-signoff", result=fx["record_signoff"])
        halted = driver.reply("closeout", result=fx["accepted"], evidence=[fx["accepted_path"]])
    else:  # wrong_version_signoff
        driver.answer("collect", "confirm-and-signoff")
        driver.reply("record-uat-feedback", result={"outcome": "SIGNED_OFF"})
        driver.reply("evaluate-round", result=_round(1, "9.9.9", "SIGNED_OFF"))
        halted = driver.reply("closeout", result=fx["accepted"], evidence=[fx["accepted_path"]])

    assert halted["status"] == "failed" and halted["type"] == "resume"
    assert RunState.load(driver.run, project).current_step_id == "verify-accept-exit"


def test_accept_engine_blocks_tampered_reacceptance_state_and_recovers_without_rerun(project):
    from tests.workflows._exit_fixtures import stage_accept_exit

    fx = stage_accept_exit(project, findings=("F-001",), prefix="recov")
    state_file = project / fx["reaccept_path"]
    good_bytes = state_file.read_bytes()
    tampered = json.loads(good_bytes.decode("utf-8"))
    tampered["test_reports"][1]["digest"] = "sha256:" + "0" * 64
    state_file.write_text(json.dumps(tampered), encoding="utf-8")

    driver = Driver(project, "accept", {"spec": "Direct feedback"})
    driver.reply("prepare-acceptance", result={"outcome": "DIRECT_FEEDBACK"})
    driver.reply("triage", result={"outcome": "FIX_REQUIRED"})
    driver.answer("review", "approve-all")
    driver.reply("record-fix-authorization", result={"outcome": "FIX_AUTHORIZED", "included": ["F-001"], "repair_mode": "DIRECT_FIX"})
    driver.reply("direct-fix", result={"outcome": "COMPLETE"})
    driver.reply("verify", result=fx["verified"], evidence=[fx["verified_path"]])
    driver.reply("evaluate-round", result=_round(1, "1.0.1", "READY_FOR_REACCEPTANCE"))
    halted = driver.reply("closeout", result=fx["reaccept"], evidence=[fx["reaccept_path"]])
    assert halted["status"] == "failed" and halted["type"] == "resume"
    assert RunState.load(driver.run, project).current_step_id == "verify-accept-exit"

    # Fixing the state file on disk (no test rerun) lets resume complete cleanly.
    state_file.write_bytes(good_bytes)
    driver.engine().resume(driver.run)
    assert driver.next()["type"] == "done"
