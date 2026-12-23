"""Helpers to stage valid, digest-verified Deliver exit artifacts in tests."""

from __future__ import annotations

import hashlib
import json
import shutil
from copy import deepcopy
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"


def _write_junit(project: Path, filename: str, cases: list[tuple[str, str, str]]) -> str:
    child = {"PASSED": "", "FAILED": '<failure message="assert"/>', "SKIPPED": "<skipped/>"}
    rows = "".join(
        f'<testcase classname="{cls}" name="{name}">{child[status]}</testcase>'
        for cls, name, status in cases
    )
    raw = (
        f'<?xml version="1.0" encoding="utf-8"?>\n'
        f'<testsuites><testsuite name="pytest">{rows}</testsuite></testsuites>\n'
    ).encode("utf-8")
    path = project / "test-results" / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def stage_accept_exit(
    project: Path,
    *,
    findings: tuple[str, ...] = ("F-001", "F-002"),
    product_version: str = "1.0.1",
    signoff_key: str = "release_signoff",
    prefix: str = "accept",
) -> dict:
    """Copy reference contract + phased JUnit reports + valid Accept repair/signoff states."""
    ref_root = FIXTURES_DIR / "reference_product"
    for rel in (
        "specs/001-wrong-char-retry/v1/spec.md",
        "specs/001-wrong-char-retry/v1/prototype.html",
        "specs/001-wrong-char-retry/v1/uat.md",
        "src/hanzi_practice/retry.py",
    ):
        src = ref_root / rel
        dst = project / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    before_cases = [
        ("tests.unit.test_retry", f"test_{f.lower().replace('-', '_')}_reg", "FAILED")
        for f in findings
    ]
    after_cases = [
        ("tests.unit.test_retry", f"test_{f.lower().replace('-', '_')}_reg", "PASSED")
        for f in findings
    ]
    before_file = f"{prefix}-before-1.0.0.xml"
    after_file = f"{prefix}-after-{product_version}.xml"
    before_digest = _write_junit(project, before_file, before_cases)
    after_digest = _write_junit(project, after_file, after_cases)

    def make_repair_state(outcome: str, name: str) -> str:
        state = {
            "scenario": "accept",
            "execution_status": "completed",
            "product_version": product_version,
            "human_decision_state": "PENDING",
            "test_reports": [
                {
                    "report_id": "RUN-B1",
                    "path": f"test-results/{before_file}",
                    "format": "junit-xml",
                    "digest": before_digest,
                    "product_version": "1.0.0",
                    "contract_revision": "v1",
                    "entrypoint": f"python -m pytest tests -q --junitxml=test-results/{before_file}",
                    "phase": "BEFORE_FIX",
                },
                {
                    "report_id": "RUN-A1",
                    "path": f"test-results/{after_file}",
                    "format": "junit-xml",
                    "digest": after_digest,
                    "product_version": product_version,
                    "contract_revision": "v1",
                    "entrypoint": f"python -m pytest tests -q --junitxml=test-results/{after_file}",
                    "phase": "AFTER_FIX",
                },
            ],
            "evidence_records": [],
            "domain_result": {
                "outcome": outcome,
                "scope": {
                    "object_id": "wrong-char-retry",
                    "contract_revision": "v1",
                    "included": list(findings),
                    "excluded": [],
                },
                "required_verifications": [
                    {
                        "condition_ref": fid,
                        "layer": "UNIT",
                        "finding_refs": [fid],
                        "tests": [f"tests.unit.test_retry::test_{fid.lower().replace('-', '_')}_reg"],
                        "before_fix": {
                            "report_id": "RUN-B1",
                            "product_version": "1.0.0",
                            "comparable_conditions": True,
                        },
                    }
                    for fid in findings
                ],
                "human_decision_state": "PENDING",
            },
        }
        (project / name).write_text(json.dumps(state), encoding="utf-8")
        return name

    verified_path = make_repair_state("VERIFIED", f"{prefix}-verified.json")
    reaccept_path = make_repair_state("READY_FOR_REACCEPTANCE", f"{prefix}-reaccept.json")

    dec = deepcopy(json.loads((FIXTURES_DIR / "accept_valid.json").read_text(encoding="utf-8"))[signoff_key])
    scope = dec["scope"]
    human_state = "APPROVED" if dec["verdict"] == "APPROVE" else "PARTIAL_APPROVED"
    # Stage a live READY_FOR_ACCEPTANCE engineering exit state matching the accepted build/scope.
    eng_exit_path = f"{prefix}-engineering-exit-{dec['target']['version']}.json"
    eng_template = deepcopy(
        json.loads((FIXTURES_DIR / "deliver_valid.json").read_text(encoding="utf-8"))[
            "state_ready_for_acceptance"
        ]
    )
    eng_ver = dec["target"]["version"]
    eng_exit_state = eng_template
    eng_exit_state["product_version"] = eng_ver
    eng_exit_state["test_reports"] = [
        {
            "report_id": "RUN-A1",
            "path": f"test-results/{after_file}",
            "format": "junit-xml",
            "digest": after_digest,
            "product_version": eng_ver,
            "contract_revision": dec["target"]["contract_revision"],
            "entrypoint": f"python -m pytest tests -q --junitxml=test-results/{after_file}",
        }
    ]
    eng_exit_state["evidence_records"][0]["version_binding"]["product_version"]["version_id"] = eng_ver
    eng_exit_state["domain_result"]["scope"] = {
        "object_id": dec["target"]["object_id"],
        "contract_revision": dec["target"]["contract_revision"],
        "included": list(scope["included"]),
        "excluded": list(scope["excluded"]),
    }
    test_names = [
        f"tests.unit.test_retry::test_{f.lower().replace('-', '_')}_reg" for f in findings
    ]
    deliv_ref = next((r for r in scope["included"] if r.startswith("UAT-")), scope["included"][0])
    eng_exit_state["domain_result"]["required_verifications"] = [
        {"condition_ref": ref, "layer": "UNIT", "tests": test_names}
        for ref in scope["included"]
        if ref.startswith(("FR-", "SC-", "UAT-"))
    ] + [
        {"condition_ref": deliv_ref, "layer": "DELIVERABLE", "evidence_refs": ["EVD-010"]}
    ]
    (project / eng_exit_path).write_text(json.dumps(eng_exit_state), encoding="utf-8")

    accepted_state = {
        "scenario": "accept",
        "execution_status": "completed",
        "product_version": dec["target"]["version"],
        "human_decision_state": human_state,
        "human_decision": dec,
        "engineering_exit_ref": eng_exit_path,
        "uat_progress": [
            {
                "uat_id": ref,
                "status": "ACCEPTED",
                "product_version": dec["target"]["version"],
                "decision_id": dec["decision_id"],
            }
            for ref in scope["included"]
            if ref.startswith("UAT-")
        ],
        "domain_result": {
            "outcome": "ACCEPTED",
            "scope": {
                "object_id": dec["target"]["object_id"],
                "contract_revision": dec["target"]["contract_revision"],
                "included": list(scope["included"]),
                "excluded": list(scope["excluded"]),
                "signoff_granularity": scope["signoff_granularity"],
            },
            "engineering_verification_status": "INCOMPLETE",
            "deliver_exit_satisfied": False,
        },
    }
    accepted_path = f"{prefix}-accepted-{signoff_key}.json"
    (project / accepted_path).write_text(json.dumps(accepted_state), encoding="utf-8")

    return {
        "prepare": {
            "outcome": "CONTRACT_UAT",
            "product_version": product_version,
            "contract_id": "wrong-char-retry",
            "contract_revision": "v1",
            "engineering_exit_path": eng_exit_path,
        },
        "engineering_exit_path": eng_exit_path,
        "verified": {"outcome": "VERIFIED", "state_path": verified_path},
        "verified_path": verified_path,
        "reaccept": {"outcome": "READY_FOR_REACCEPTANCE", "human_decision_state": "PENDING", "state_path": reaccept_path},
        "reaccept_path": reaccept_path,
        "record_signoff": {"outcome": "ACCEPTED", "decision_id": dec["decision_id"]},
        "accepted": {"outcome": "ACCEPTED", "human_decision_state": human_state, "state_path": accepted_path},
        "accepted_path": accepted_path,
        "signoff_version": dec["target"]["version"],
        "decision_id": dec["decision_id"],
    }


def stage_deliver_exit(project: Path, *, state_name: str = "deliver-state.json") -> dict:
    """Copy reference contract + passing JUnit report into *project* and write a valid exit state.

    Returns a dict with ``auth``, ``deliverable``, ``converge``, ``handoff``, and ``state_path``.
    """
    ref_root = FIXTURES_DIR / "reference_product"
    for rel in (
        "specs/001-wrong-char-retry/v1/spec.md",
        "specs/001-wrong-char-retry/v1/prototype.html",
        "specs/001-wrong-char-retry/v1/uat.md",
        "src/hanzi_practice/retry.py",
        "test-results/junit-1.0.0.xml",
    ):
        src = ref_root / rel
        dst = project / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    state = deepcopy(
        json.loads((FIXTURES_DIR / "deliver_valid.json").read_text(encoding="utf-8"))[
            "state_ready_for_acceptance"
        ]
    )
    (project / state_name).write_text(json.dumps(state), encoding="utf-8")

    scope = state["domain_result"]["scope"]
    required_conditions = [
        {"condition_ref": item["condition_ref"], "layer": item["layer"]}
        for item in state["domain_result"]["required_verifications"]
    ]
    return {
        "auth": {"outcome": "AUTHORIZED", "scope": deepcopy(scope)},
        "deliverable": {"outcome": "DELIVERABLE_READY", "product_version": state["product_version"]},
        "converge": {"outcome": "CONVERGED", "required_conditions": required_conditions},
        "handoff": {
            "outcome": "READY_FOR_ACCEPTANCE",
            "human_decision_state": "PENDING",
            "state_path": state_name,
        },
        "state_path": state_name,
    }
