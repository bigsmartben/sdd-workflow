"""Comprehensive test suite for Issue #88: structured versioned JSON internal data contracts.

Covers:
1. Schema & domain consistency across contract.json v2.0, uat.json v1.0, tasks.json v1.0.
2. Single-parse / single-read invariants in compute_task_assignment and validate_contract.
3. Fail-closed evaluate_cycle_state and check_experiment_exit on bad/missing tasks_path.
4. By-ID read projections (Core FileHelper + standalone script CLI) with byte metrics.
5. Controlled field-level atomic updates (Core FileHelper + standalone script CLI):
   - Role & field ownership (Planner vs Implementer vs read-only QA)
   - Retry idempotency, optimistic concurrency (expected_digest / expected_revision),
     crash/validation atomicity, and active workflow run_id/request_id binding.
6. Non-self-referential freeze digests & 1-byte tamper invalidation of DEC-### records.
7. P4 upgrade preflight & read-only resume compatibility matrix (all 5 scenarios).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "python"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "contracts"
REF_PRODUCT_DIR = FIXTURES_DIR / "reference_product"

sys.path.insert(0, str(SCRIPTS_DIR))
import contract_check as cc  # noqa: E402
import data_contracts as dc  # noqa: E402

from sdd_workflow.core.data_contracts import read_artifact, update_artifact  # noqa: E402
from sdd_workflow.core.install import (  # noqa: E402
    DATA_CONTRACT_VERSION,
    CoreInstallError,
    core_install,
    core_status,
)
from sdd_workflow.workflows.command_next import next_action  # noqa: E402
from sdd_workflow.workflows.engine import (  # noqa: E402
    RunState,
    WorkflowEngine,
    checkpoint_data_protocol_error,
    is_resumable_checkpoint,
)
from tests.workflows._exit_fixtures import make_tasks_json, stage_deliver_exit  # noqa: E402


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _copy_ref(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    shutil.copytree(REF_PRODUCT_DIR, proj)
    core_install(proj, source="test-pin-88")
    return proj


def _build_large_tasks_doc(n: int = 60) -> dict:
    tasks = []
    coverage = []
    for i in range(1, n + 1):
        tid = f"T{i:03d}"
        deps = [f"T{i - 1:03d}"] if i > 1 and i % 10 != 1 else []
        tasks.append(
            {
                "task_id": tid,
                "task_type": "FEATURE",
                "story_id": f"US{(i - 1) // 10 + 1}",
                "phase_id": f"P{(i - 1) // 10 + 1}",
                "description": f"Deliver requirement outcome {i:03d} with deterministic behavior",
                "mode": None,
                "refs": [f"FR-{i:03d}", f"UAT-{i:03d}"],
                "depends": deps,
                "done_when": f"Standard-entry automated test for item {i:03d} passes without Agent",
                "status": "COMPLETED" if i <= 5 else "PENDING",
                "verified_evidence_refs": [f"EVD-{i:03d}"] if i <= 5 else [],
                "research_conclusion": None,
            }
        )
        coverage.append(
            {
                "condition_id": f"FR-{i:03d}",
                "source_id": f"FR-{i:03d}",
                "kind": "OBJECTIVE",
                "layer": "UNIT",
                "responsible_task": tid,
                "depends": deps,
                "done_when": f"Unit test covers FR-{i:03d}",
            }
        )
    phases = [
        {
            "phase_id": f"P{p}",
            "title": f"Story Phase {p}",
            "story_id": f"US{p}",
            "priority": f"P{p}",
            "goal": f"Deliver US{p}",
            "independent_outcome": f"US{p} verifiable",
            "checkpoint": f"US{p} done",
        }
        for p in range(1, (n - 1) // 10 + 2)
    ]
    return make_tasks_json(
        tasks,
        contract_path=None,
        uat_path=None,
        prototype_path=None,
        phases=phases,
        verification_coverage=coverage,
    )


# ---------------------------------------------------------------------------
# 1. Schema vs Domain Consistency (Strict JSON, Forbidden Fields, Versions)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_text", "expected_code"),
    [
        ('{"schema_version": "1.0", "schema_version": "1.0"}', "INVALID_TASKS_SCHEMA"),
        ('{"schema_version": "1.0", "revision": NaN}', "INVALID_TASKS_SCHEMA"),
        ('{"schema_version": "1.0", "revision": Infinity}', "INVALID_TASKS_SCHEMA"),
    ],
)
def test_strict_json_rejects_duplicate_keys_and_non_finite_numbers(
    tmp_path: Path, raw_text: str, expected_code: str
) -> None:
    proj = _copy_ref(tmp_path)
    tpath = proj / "specs/001-wrong-char-retry/v1/tasks.json"
    tpath.write_text(raw_text, encoding="utf-8")
    res = cc.check_tasks(proj, "specs/001-wrong-char-retry/v1/tasks.json", mode="graph")
    assert res["valid"] is False
    assert expected_code in {v["code"] for v in res["violations"]}


@pytest.mark.parametrize(
    "forbidden_key",
    ["assigned_tasks", "current_batch", "runtime_continuation_pointers", "run_id", "cursor", "resume_from"],
)
def test_tasks_json_forbids_runtime_state_fields(tmp_path: Path, forbidden_key: str) -> None:
    proj = _copy_ref(tmp_path)
    doc = make_tasks_json(
        [{"task_id": "T001", "task_type": "FEATURE", "description": "Work", "refs": ["FR-001"], "done_when": "ok"}]
    )
    doc[forbidden_key] = "runtime-leak"
    trel = "specs/001-wrong-char-retry/v1/tasks.json"
    (proj / trel).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    res = cc.check_tasks(proj, trel, mode="graph")
    assert res["valid"] is False
    assert {v["code"] for v in res["violations"]} & {"UNKNOWN_FIELD", "FORBIDDEN_FIELD", "SCHEMA_CONSTRAINT_ERROR"}


def test_contract_v2_rejects_v1_schema_legacy_fields_and_self_referential_digest(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)
    crel = "specs/001-wrong-char-retry/v1/contract.json"
    base = json.loads((proj / crel).read_text(encoding="utf-8"))

    # 1. v1.0 schema_version rejected
    v1_doc = deepcopy(base)
    v1_doc["schema_version"] = "1.0"
    r_v1 = cc.validate_contract(proj, v1_doc, contract_path=crel)
    assert r_v1["valid"] is False
    assert "UNSUPPORTED_CONTRACT_VERSION" in {v["code"] for v in r_v1["violations"]}

    # 2. Legacy fields (spec_path, uat_path, ids) rejected
    for legacy_key, legacy_val in (
        ("spec_path", "specs/001-wrong-char-retry/v1/spec.md"),
        ("uat_path", "specs/001-wrong-char-retry/v1/uat.md"),
        ("ids", {"requirements": ["FR-001"]}),
    ):
        bad = deepcopy(base)
        bad[legacy_key] = legacy_val
        r_leg = cc.validate_contract(proj, bad, contract_path=crel)
        assert r_leg["valid"] is False
        assert {v["code"] for v in r_leg["violations"]} & {"FORBIDDEN_FIELD", "UNKNOWN_FIELD"}

    # 3. Self-referential digest (contract.json hashing itself) rejected
    self_hash = deepcopy(base)
    self_hash["content_digests"][crel] = _sha256_file(proj / crel)
    r_self = cc.validate_contract(proj, self_hash, contract_path=crel)
    assert r_self["valid"] is False
    assert "SELF_REFERENTIAL_DIGEST" in {v["code"] for v in r_self["violations"]}


def test_contract_and_uat_mixed_legacy_md_rejected(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)
    crel = "specs/001-wrong-char-retry/v1/contract.json"
    cdir = proj / "specs/001-wrong-char-retry/v1"
    doc = json.loads((proj / crel).read_text(encoding="utf-8"))

    (cdir / "spec.md").write_text("# Legacy spec\n", encoding="utf-8")
    r_spec = cc.validate_contract(proj, doc, contract_path=crel)
    assert r_spec["valid"] is False
    assert "MIXED_LEGACY_ARTIFACTS" in {v["code"] for v in r_spec["violations"]}
    (cdir / "spec.md").unlink()

    (cdir / "uat.md").write_text("# Legacy uat\n", encoding="utf-8")
    r_uat = cc.validate_contract(proj, doc, contract_path=crel)
    assert r_uat["valid"] is False
    assert "MIXED_LEGACY_ARTIFACTS" in {v["code"] for v in r_uat["violations"]}
    (cdir / "uat.md").unlink()

    # Clean directory passes
    assert cc.validate_contract(proj, doc, contract_path=crel)["valid"] is True


# ---------------------------------------------------------------------------
# 2. Single-Parse / Single-Read Invariants
# ---------------------------------------------------------------------------


def test_compute_task_assignment_reads_and_parses_tasks_json_exactly_once(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)
    trel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = (proj / trel).resolve()
    tpath.write_text(json.dumps(_build_large_tasks_doc(40), indent=2) + "\n", encoding="utf-8")

    task_reads = 0
    orig_read_bytes = Path.read_bytes

    def counting_read_bytes(self: Path) -> bytes:
        nonlocal task_reads
        if self.resolve() == tpath:
            task_reads += 1
        return orig_read_bytes(self)

    parse_calls = 0
    orig_parse = cc._parse_tasks_document

    def counting_parse(*args, **kwargs):
        nonlocal parse_calls
        parse_calls += 1
        return orig_parse(*args, **kwargs)

    with patch.object(Path, "read_bytes", counting_read_bytes), patch.object(cc, "_parse_tasks_document", counting_parse):
        res = cc.compute_task_assignment(proj, tasks_path=trel, authorized_refs=["ALL"], max_batch=5)

    assert res["valid"] is True and res["outcome"] == "TASKS_ASSIGNED"
    assert res["assigned_tasks"] == ["T006", "T007", "T008", "T009", "T010"]
    assert task_reads == 1, f"Expected single disk read of tasks.json, got {task_reads}"
    assert parse_calls == 1, f"Expected single parse of tasks.json, got {parse_calls}"


def test_validate_contract_reads_external_uat_and_prototype_once_each(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)
    crel = "specs/001-wrong-char-retry/v1/contract.json"
    uat_path = (proj / "specs/001-wrong-char-retry/v1/uat.json").resolve()
    proto_path = (proj / "specs/001-wrong-char-retry/v1/prototype.html").resolve()
    doc = json.loads((proj / crel).read_text(encoding="utf-8"))

    reads: dict[Path, int] = {uat_path: 0, proto_path: 0}
    orig_read_bytes = Path.read_bytes

    def counting_read_bytes(self: Path) -> bytes:
        resolved = self.resolve()
        if resolved in reads:
            reads[resolved] += 1
        return orig_read_bytes(self)

    with patch.object(Path, "read_bytes", counting_read_bytes):
        res = cc.validate_contract(proj, doc, contract_path=crel)

    assert res["valid"] is True, res
    assert reads[uat_path] == 1, f"Expected uat.json to be read once, got {reads[uat_path]}"
    assert reads[proto_path] == 1, f"Expected prototype.html to be read once, got {reads[proto_path]}"


# ---------------------------------------------------------------------------
# 3. Fail-Closed evaluate_cycle_state and check_experiment_exit
# ---------------------------------------------------------------------------


def test_evaluate_cycle_state_fails_closed_on_missing_legacy_or_corrupt_tasks_path(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)

    # Missing tasks_path must NOT fall back to caller completed_tasks
    res_missing = cc.evaluate_cycle_state(
        proj,
        inputs={
            "tasks_path": "specs/001-wrong-char-retry/v1/missing-tasks.json",
            "assigned_tasks": ["T001"],
            "completed_tasks": ["T001"],
            "implement_outcome": "COMPLETE",
        },
    )
    assert res_missing["valid"] is False and res_missing["outcome"] == "BLOCKED"

    # Legacy tasks.md must fail closed
    legacy = proj / "specs/001-wrong-char-retry/v1/tasks.md"
    legacy.write_text("- [X] T001 [FEATURE] Legacy | Refs: FR-001 | Depends: none | Done when: ok\n", encoding="utf-8")
    res_legacy = cc.evaluate_cycle_state(
        proj,
        inputs={
            "tasks_path": "specs/001-wrong-char-retry/v1/tasks.md",
            "assigned_tasks": ["T001"],
            "completed_tasks": ["T001"],
            "implement_outcome": "COMPLETE",
        },
    )
    assert res_legacy["valid"] is False and res_legacy["outcome"] == "BLOCKED"
    assert "LEGACY_DATA_PROTOCOL" in {v["code"] for v in res_legacy["violations"]}
    legacy.unlink()

    # Corrupt tasks.json must fail closed
    corrupt = proj / "specs/001-wrong-char-retry/v1/tasks.json"
    corrupt.write_text("{corrupt json", encoding="utf-8")
    res_corrupt = cc.evaluate_cycle_state(
        proj,
        inputs={
            "tasks_path": "specs/001-wrong-char-retry/v1/tasks.json",
            "assigned_tasks": ["T001"],
            "completed_tasks": ["T001"],
            "implement_outcome": "COMPLETE",
        },
    )
    assert res_corrupt["valid"] is False and res_corrupt["outcome"] == "BLOCKED"

    # Legitimate no-tasks branch (empty tasks_path on ALREADY_SATISFIED) still passes
    res_no_tasks = cc.evaluate_cycle_state(
        proj,
        inputs={"converge_outcome": "CONVERGED", "implement_outcome": "COMPLETE"},
    )
    assert res_no_tasks["valid"] is True and res_no_tasks["outcome"] == "CONVERGED"


def test_check_experiment_exit_fails_closed_on_missing_or_corrupt_tasks_path(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)
    exp_dir = "tests/explore/EXP-001-speech-offline"
    res = cc.check_experiment_exit(
        proj,
        inputs={
            "explore_dir": exp_dir,
            "tasks_path": f"{exp_dir}/missing-tasks.json",
            "written_paths": [],
            "evidence_paths": [],
        },
    )
    assert res["valid"] is False
    assert "MISSING_TASKS_FILE" in {v["code"] for v in res["violations"]}


# ---------------------------------------------------------------------------
# 4. By-ID Read Projections (Core FileHelper + Standalone Script)
# ---------------------------------------------------------------------------


def test_by_id_read_projections_reduce_payload_and_reject_unknown_ids(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)
    trel = "specs/001-wrong-char-retry/v1/tasks.json"
    (proj / trel).write_text(json.dumps(_build_large_tasks_doc(60), indent=2) + "\n", encoding="utf-8")

    # 1. Tasks projection via Core FileHelper API
    proj_tasks = read_artifact(proj, artifact_kind="tasks", rel_path=trel, ids=["T006", "T011"])
    assert proj_tasks["valid"] is True
    assert [t["task_id"] for t in proj_tasks["tasks"]] == ["T006", "T011"]
    assert proj_tasks["metrics"]["projected_bytes"] < proj_tasks["metrics"]["disk_bytes_read"] * 0.25
    assert "T005" in {d["task_id"] for d in proj_tasks["dependencies"]}

    # 2. Same projection via standalone script CLI
    cli_tasks = subprocess.run(
        [
            sys.executable,
            str(proj / ".sdd/scripts/python/contract_check.py"),
            "read-artifact",
            "--project-root",
            str(proj),
            "--kind",
            "tasks",
            "--path",
            trel,
            "--id",
            "T006",
            "--id",
            "T011",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_tasks.returncode == 0, cli_tasks.stderr
    cli_payload = json.loads(cli_tasks.stdout)
    assert cli_payload["tasks"] == proj_tasks["tasks"]
    assert cli_payload["dependencies"] == proj_tasks["dependencies"]

    # 3. UAT projection by UAT ID
    uat_res = read_artifact(proj, artifact_kind="uat", rel_path="specs/001-wrong-char-retry/v1/uat.json", ids=["UAT-002"])
    assert uat_res["valid"] is True
    assert [s["uat_id"] for s in uat_res["scenarios"]] == ["UAT-002"]

    # 4. Contract projection by requirement ID
    con_res = read_artifact(proj, artifact_kind="contract", rel_path="specs/001-wrong-char-retry/v1/contract.json", req_ids=["FR-001"])
    assert con_res["valid"] is True
    assert [r["req_id"] for r in con_res["requirements"]] == ["FR-001"]

    # 5. Unknown ID fails closed
    bad_id = read_artifact(proj, artifact_kind="tasks", rel_path=trel, ids=["T999"])
    assert bad_id["valid"] is False
    assert "TASK_NOT_FOUND" in {v["code"] for v in bad_id["violations"]}


# ---------------------------------------------------------------------------
# 5. Controlled Field-Level Atomic Updates (Core FileHelper + Standalone CLI)
# ---------------------------------------------------------------------------


def test_controlled_updates_enforce_role_field_ownership_idempotency_and_concurrency(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)
    trel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = proj / trel
    init_doc = make_tasks_json(
        [
            {"task_id": "T001", "task_type": "FEATURE", "description": "Task 1", "refs": ["FR-001"], "done_when": "test 1"},
            {"task_id": "T002", "task_type": "FEATURE", "description": "Task 2", "refs": ["FR-002"], "done_when": "test 2"},
        ]
    )
    tpath.write_text(json.dumps(init_doc, indent=2) + "\n", encoding="utf-8")
    r0 = read_artifact(proj, artifact_kind="tasks", rel_path=trel)

    # 1. QA is strictly read-only -> blocked without mutating disk
    before = tpath.read_bytes()
    qa_upd = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.converge",
        role="sdd-qa",
        mode="AUDIT",
        patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
        expected_revision=r0["revision"],
    )
    assert qa_upd["valid"] is False
    assert {v["code"] for v in qa_upd["violations"]} & {"OWNERSHIP_VIOLATION", "MODE_WRITE_VIOLATION", "ROLE_WRITE_FORBIDDEN"}
    assert tpath.read_bytes() == before

    # 2. Implementer cannot edit planning fields or unassigned tasks
    bad_field = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T001", "description": "Hacked"}]},
        expected_revision=r0["revision"],
        assigned_tasks=["T001"],
    )
    assert bad_field["valid"] is False
    assert "FIELD_OWNERSHIP_VIOLATION" in {v["code"] for v in bad_field["violations"]}
    assert tpath.read_bytes() == before

    bad_unassigned = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T002", "status": "COMPLETED"}]},
        expected_revision=r0["revision"],
        assigned_tasks=["T001"],
    )
    assert bad_unassigned["valid"] is False
    assert "OUT_OF_AUTHORIZED_SCOPE" in {v["code"] for v in bad_unassigned["violations"]}
    assert tpath.read_bytes() == before

    # 3. Implementer valid status + verified_evidence_refs update succeeds and bumps revision -> 2
    ok_impl = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED", "append_evidence_refs": ["EVD-001"]}]},
        expected_digest=r0["digest"],
        assigned_tasks=["T001"],
    )
    assert ok_impl["valid"] is True and ok_impl["revision"] == 2 and ok_impl["changed"] is True

    # 4. Retry idempotency: applying identical evidence/status is a no-op (no duplicate ref, no revision bump)
    noop = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED", "append_evidence_refs": ["EVD-001"]}]},
        expected_revision=2,
        assigned_tasks=["T001"],
    )
    assert noop["valid"] is True and noop["revision"] == 2 and noop["changed"] is False
    saved = json.loads(tpath.read_text(encoding="utf-8"))
    assert saved["tasks"][0]["verified_evidence_refs"] == ["EVD-001"]

    # 5. Stale expected_digest / expected_revision fails with CONFLICT_STALE_VERSION and preserves bytes
    before_stale = tpath.read_bytes()
    stale = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T002", "status": "COMPLETED"}]},
        expected_digest=r0["digest"],
        assigned_tasks=["T002"],
    )
    assert stale["valid"] is False
    assert "CONFLICT_STALE_VERSION" in {v["code"] for v in stale["violations"]}
    assert tpath.read_bytes() == before_stale

    # 6. Planner cannot toggle status or rewrite COMPLETED task T001, but CAN add T003 while preserving T001 state!
    planner_status = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.tasks",
        role="sdd-planner",
        mode="PLAN",
        patch={"upsert_tasks": [{"task_id": "T001", "status": "PENDING"}]},
        expected_revision=2,
    )
    assert planner_status["valid"] is False
    assert "FIELD_OWNERSHIP_VIOLATION" in {v["code"] for v in planner_status["violations"]}

    planner_rewrite_done = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.tasks",
        role="sdd-planner",
        mode="PLAN",
        patch={"upsert_tasks": [{"task_id": "T001", "task_type": "FEATURE", "description": "Rewrite done", "refs": ["FR-001"], "depends": [], "done_when": "x"}]},
        expected_revision=2,
    )
    assert planner_rewrite_done["valid"] is False
    assert "IMMUTABLE_COMPLETED_TASK" in {v["code"] for v in planner_rewrite_done["violations"]}

    planner_add = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.tasks",
        role="sdd-planner",
        mode="REMEDIATE",
        patch={
            "upsert_tasks": [
                {
                    "task_id": "T003",
                    "task_type": "FEATURE",
                    "story_id": "US1",
                    "phase_id": "P1",
                    "description": "Added task 3",
                    "mode": None,
                    "refs": ["SC-001"],
                    "depends": ["T001"],
                    "done_when": "SC-001 passes",
                }
            ]
        },
        expected_revision=2,
    )
    assert planner_add["valid"] is True and planner_add["revision"] == 3
    after_add = json.loads(tpath.read_text(encoding="utf-8"))
    assert [t["task_id"] for t in after_add["tasks"]] == ["T001", "T002", "T003"]
    assert after_add["tasks"][0]["status"] == "COMPLETED"
    assert after_add["tasks"][0]["verified_evidence_refs"] == ["EVD-001"]

    # 7. Standalone CLI update-artifact also enforces role/concurrency atomically and puts lock under .sdd/locks/
    patch_file = proj / "standalone-patch.json"
    patch_file.write_text(
        json.dumps({"mark_task_status": [{"task_id": "T002", "status": "COMPLETED", "append_evidence_refs": ["EVD-002"]}]}),
        encoding="utf-8",
    )
    cli_upd = subprocess.run(
        [
            sys.executable,
            str(proj / ".sdd/scripts/python/contract_check.py"),
            "update-artifact",
            "--project-root",
            str(proj),
            "--kind",
            "tasks",
            "--path",
            trel,
            "--actor",
            "sdd.implement",
            "--role",
            "sdd-implementer",
            "--mode",
            "EXECUTE",
            "--expected-revision",
            "3",
            "--assigned-task",
            "T002",
            "--patch-file",
            "standalone-patch.json",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_upd.returncode == 0, cli_upd.stdout + cli_upd.stderr
    cli_res = json.loads(cli_upd.stdout)
    assert cli_res["valid"] is True and cli_res["revision"] == 4
    assert "locks/" in (proj / ".sdd/.gitignore").read_text(encoding="utf-8")


def test_controlled_update_verifies_active_workflow_run_and_request_binding(tmp_path: Path) -> None:
    proj = _copy_ref(tmp_path)
    trel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = proj / trel
    tpath.write_text(
        json.dumps(
            make_tasks_json(
                [{"task_id": "T001", "task_type": "FEATURE", "description": "Work", "refs": ["FR-001"], "done_when": "ok"}]
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # Start a real workflow run — pending request is sdd-analyst (classify-goal)
    engine = WorkflowEngine(proj, allow_gate_prompt=False)
    st = engine.execute(engine.load_workflow("sdd"), {"goal": "Test request binding"})
    pending = next_action(RunState.load(st.run_id, proj))["request"]
    assert pending["role"] == "sdd-analyst"

    before = tpath.read_bytes()
    # Wrong role for active request (sdd-implementer claiming sdd-analyst's pending request) fails without mutating
    wrong_role = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
        expected_revision=1,
        assigned_tasks=["T001"],
        run_id=st.run_id,
        request_id=pending["request_id"],
    )
    assert wrong_role["valid"] is False
    assert {"ROLE_MISMATCH", "INVALID_REQUEST_BINDING"} <= {v["code"] for v in wrong_role["violations"]}
    assert tpath.read_bytes() == before

    # Forged/stale request_id fails without mutating
    forged = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
        expected_revision=1,
        assigned_tasks=["T001"],
        run_id=st.run_id,
        request_id="forged-req-id",
    )
    assert forged["valid"] is False
    assert "INVALID_REQUEST_BINDING" in {v["code"] for v in forged["violations"]}
    assert tpath.read_bytes() == before


def test_core_cli_read_and_update_commands(tmp_path: Path) -> None:
    from sdd_workflow import app

    proj = _copy_ref(tmp_path)
    trel = "specs/001-wrong-char-retry/v1/tasks.json"
    (proj / trel).write_text(
        json.dumps(
            make_tasks_json(
                [{"task_id": "T001", "task_type": "FEATURE", "description": "CLI test", "refs": ["FR-001"], "done_when": "ok"}]
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    patch_file = proj / "p.json"
    patch_file.write_text(json.dumps({"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]}), encoding="utf-8")

    with patch.object(Path, "cwd", return_value=proj):
        r = CliRunner().invoke(app, ["core", "read", "--kind", "tasks", "--path", trel, "--id", "T001", "--json"])
        assert r.exit_code == 0, r.output
        rdata = json.loads(r.stdout)
        assert rdata["valid"] is True and rdata["tasks"][0]["task_id"] == "T001"

        u = CliRunner().invoke(
            app,
            [
                "core",
                "update",
                "--kind",
                "tasks",
                "--path",
                trel,
                "--actor",
                "sdd.implement",
                "--role",
                "sdd-implementer",
                "--mode",
                "EXECUTE",
                "--expected-revision",
                "1",
                "--assigned-task",
                "T001",
                "--patch-file",
                "p.json",
                "--json",
            ],
        )
        assert u.exit_code == 0, u.output
        udata = json.loads(u.stdout)
        assert udata["valid"] is True and udata["revision"] == 2


# ---------------------------------------------------------------------------
# 6. Freeze & Digest Boundary Regression (Tampering any of 3 invalidates DEC-###)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tamper_rel",
    [
        "specs/001-wrong-char-retry/v1/contract.json",
        "specs/001-wrong-char-retry/v1/prototype.html",
        "specs/001-wrong-char-retry/v1/uat.json",
    ],
)
def test_one_byte_tamper_on_any_frozen_artifact_invalidates_review_and_delivery_decisions(
    tmp_path: Path, tamper_rel: str
) -> None:
    proj = tmp_path / "freeze_proj"
    proj.mkdir()
    core_install(proj, source="test-pin-88")
    fx = stage_deliver_exit(proj)
    rev_doc = json.loads((proj / fx["review_approval_path"]).read_text(encoding="utf-8"))
    del_doc = json.loads((proj / fx["authorization_path"]).read_text(encoding="utf-8"))

    # Baseline valid
    assert cc.verify_authorization(proj, rev_doc, required_kind="REVIEW_APPROVAL")["valid"] is True
    assert cc.verify_authorization(proj, del_doc, required_kind="DELIVERY_AUTHORIZATION", prerequisites=(rev_doc,))["valid"] is True

    # Mutate 1 byte -> BOTH invalidated
    target = proj / tamper_rel
    target.write_bytes(target.read_bytes() + b"\n")
    r_rev = cc.verify_authorization(proj, rev_doc, required_kind="REVIEW_APPROVAL")
    r_del = cc.verify_authorization(proj, del_doc, required_kind="DELIVERY_AUTHORIZATION", prerequisites=(rev_doc,))
    assert r_rev["valid"] is False and "CONTENT_DIGEST_MISMATCH" in {v["code"] for v in r_rev["violations"]}
    assert r_del["valid"] is False and "CONTENT_DIGEST_MISMATCH" in {v["code"] for v in r_del["violations"]}


# ---------------------------------------------------------------------------
# 7. P4 Upgrade Preflight & Read-Only Resume Compatibility Matrix (All 5 Cases)
# ---------------------------------------------------------------------------


def test_p4_compatibility_matrix_all_five_scenarios(tmp_path: Path) -> None:
    # Case 1: Clean fresh install succeeds with data_contract_version == 2
    p1 = tmp_path / "case1_clean"
    p1.mkdir()
    res1 = core_install(p1, source="pin-88")
    assert res1.written
    st1 = core_status(p1)
    assert st1.installed and st1.data_contract_version == DATA_CONTRACT_VERSION == 2
    assert st1.compatibility_issues == []

    # Case 2: Unfinished pre-JSON v3 run (checkpoint_schema=3 without data_contract_version=2)
    # blocks core_install BEFORE any write AND is rejected read-only by WorkflowEngine.resume()
    p2 = tmp_path / "case2_unfinished_v3"
    p2.mkdir()
    core_install(p2, source="pin-old")
    run_dir = p2 / ".sdd/workflows/runs/prejson-v3"
    run_dir.mkdir(parents=True, exist_ok=True)
    prejson_bytes = json.dumps(
        {
            "run_id": "prejson-v3",
            "workflow_id": "sdd",
            "checkpoint_schema": 3,
            "status": "paused",
            "workflow_snapshot": "workflow: {id: sdd}",
            "inputs": {"goal": "Deliver specs/001/spec.md"},
            "step_results": {},
            "cursor": [],
        }
    ).encode("utf-8")
    (run_dir / "state.json").write_bytes(prejson_bytes)
    core_json_before = (p2 / ".sdd/core.json").read_bytes()

    with pytest.raises(CoreInstallError, match="UNFINISHED_LEGACY_RUN"):
        core_install(p2, source="pin-new")
    assert (p2 / ".sdd/core.json").read_bytes() == core_json_before
    assert (run_dir / "state.json").read_bytes() == prejson_bytes

    loaded = RunState.load("prejson-v3", p2)
    assert checkpoint_data_protocol_error(loaded) is not None
    assert is_resumable_checkpoint(loaded) is False
    with pytest.raises(ValueError, match="cannot be resumed"):
        WorkflowEngine(p2, allow_gate_prompt=False).resume("prejson-v3")
    assert (run_dir / "state.json").read_bytes() == prejson_bytes

    # Case 3: Completed historical project (historical .md specs/uat/tasks + completed pre-JSON run)
    # upgrades cleanly and preserves EVERY historical byte untouched (zero auto-migration!)
    p3 = tmp_path / "case3_historical_completed"
    p3.mkdir()
    core_install(p3, source="pin-old")
    hist_files = {
        "specs/001-legacy/spec.md": b"# Historical Approved Spec\n",
        "specs/001-legacy/uat.md": b"# Historical UAT\n",
        "specs/001-legacy/tasks.md": b"- [X] T001 [FEATURE] Done | Refs: FR-001 | Depends: none | Done when: ok\n",
        ".sdd/workflows/runs/done-old/state.json": json.dumps(
            {"run_id": "done-old", "workflow_id": "sdd", "checkpoint_schema": 3, "status": "completed", "step_results": {}}
        ).encode("utf-8"),
    }
    for rel, raw in hist_files.items():
        fp = p3 / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_bytes(raw)
    res3 = core_install(p3, source="pin-new")
    assert res3.source == "pin-new"
    for rel, raw in hist_files.items():
        assert (p3 / rel).read_bytes() == raw
    assert not (p3 / "specs/001-legacy/contract.json").exists()
    assert not (p3 / "specs/001-legacy/tasks.json").exists()

    # Case 4: Mixed old+new active directory blocks preflight before any write
    p4 = tmp_path / "case4_mixed_dir"
    p4.mkdir()
    core_install(p4, source="pin-old")
    mix_dir = p4 / "specs/002-mixed"
    mix_dir.mkdir(parents=True)
    (mix_dir / "tasks.md").write_text("- [ ] T001 [FEATURE] Old\n", encoding="utf-8")
    (mix_dir / "tasks.json").write_text(
        json.dumps(make_tasks_json([{"task_id": "T001", "task_type": "FEATURE", "description": "New", "refs": ["FR-001"], "done_when": "ok"}])),
        encoding="utf-8",
    )
    core_json_p4 = (p4 / ".sdd/core.json").read_bytes()
    with pytest.raises(CoreInstallError, match="MIXED_LEGACY_ARTIFACTS"):
        core_install(p4, source="pin-new")
    assert (p4 / ".sdd/core.json").read_bytes() == core_json_p4

    # Case 5: Legacy .md template override OR invalid .json override blocks preflight before any write
    p5 = tmp_path / "case5_bad_override"
    p5.mkdir()
    core_install(p5, source="pin-old")
    ov_dir = p5 / ".sdd/templates/overrides"
    ov_dir.mkdir(parents=True)
    (ov_dir / "tasks-template.md").write_text("# Old markdown override\n", encoding="utf-8")
    core_json_p5 = (p5 / ".sdd/core.json").read_bytes()
    with pytest.raises(CoreInstallError, match="INCOMPATIBLE_TEMPLATE_OVERRIDE"):
        core_install(p5, source="pin-new")
    assert (p5 / ".sdd/core.json").read_bytes() == core_json_p5

    (ov_dir / "tasks-template.md").unlink()
    (ov_dir / "tasks-template.json").write_text('{"schema_version": "1.0", "bad": true}\n', encoding="utf-8")
    with pytest.raises(CoreInstallError, match="INVALID_TEMPLATE_OVERRIDE"):
        core_install(p5, source="pin-new")
    assert (p5 / ".sdd/core.json").read_bytes() == core_json_p5


# ---------------------------------------------------------------------------
# 8. PR #90 Review Security & Integrity Regressions (Core + Standalone)
# ---------------------------------------------------------------------------


def _create_dir_link(link_path: Path, target_dir: Path) -> None:
    """Create a directory symlink (POSIX) or NTFS junction (Windows, no admin required)."""
    if os.name == "nt":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
    else:
        link_path.symlink_to(target_dir, target_is_directory=True)


def test_pr90_finding1_draft_contract_and_uat_require_expected_digest_concurrency(tmp_path: Path) -> None:
    """Mutable contract.json and uat.json drafts must require expected_digest so concurrent writers cannot clobber each other."""
    proj = _copy_ref(tmp_path)
    crel = "specs/001-api-health/v1/contract.json"
    urel = "specs/001-api-health/v1/uat.json"
    cpath = proj / crel
    upath = proj / urel

    # Flip api-health contract to mutable DRAFT so AUTHOR edits are permitted
    doc = json.loads(cpath.read_text(encoding="utf-8"))
    doc["lifecycle_state"] = "DRAFT"
    cpath.write_bytes(dc.canonical_json_bytes(doc))

    d0 = _sha256_file(cpath)
    before_c = cpath.read_bytes()

    # 1. Supplying only expected_revision='v1' without expected_digest is rejected in BOTH Core and Standalone
    for fn in (update_artifact, dc.standalone_update_artifact):
        res = fn(
            proj,
            artifact_kind="contract",
            rel_path=crel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"title": "Should not write without digest"},
            expected_revision="v1",
        )
        assert res["valid"] is False
        assert "MISSING_CONCURRENCY_TOKEN" in {v["code"] for v in res["violations"]}
        assert cpath.read_bytes() == before_c

    # 2. First writer succeeds with expected_digest=d0 -> d1; second writer with stale d0 fails in BOTH Core and Standalone
    w1 = update_artifact(
        proj,
        artifact_kind="contract",
        rel_path=crel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch={"title": "First Writer Title"},
        expected_digest=d0,
        expected_revision="v1",
    )
    assert w1["valid"] is True and w1["changed"] is True
    d1 = w1["digest"]
    assert d1 != d0
    after_w1 = cpath.read_bytes()

    for fn in (update_artifact, dc.standalone_update_artifact):
        w2 = fn(
            proj,
            artifact_kind="contract",
            rel_path=crel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"title": "Stale Second Writer Title"},
            expected_digest=d0,
            expected_revision="v1",
        )
        assert w2["valid"] is False
        assert "CONFLICT_STALE_VERSION" in {v["code"] for v in w2["violations"]}
        assert cpath.read_bytes() == after_w1
        assert json.loads(cpath.read_text(encoding="utf-8"))["title"] == "First Writer Title"

    # 3. Same concurrency enforcement for mutable uat.json drafts
    u0 = _sha256_file(upath)
    before_u = upath.read_bytes()
    for fn in (update_artifact, dc.standalone_update_artifact):
        no_dig = fn(
            proj,
            artifact_kind="uat",
            rel_path=urel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={
                "upsert_scenarios": [
                    {
                        "uat_id": "UAT-099",
                        "title": "Draft check",
                        "role": "operator",
                        "preconditions": ["service running"],
                        "actions": ["GET /health"],
                        "expected_results": ["HTTP 200"],
                        "pass_criteria": ["200 returned"],
                        "requirement_refs": ["FR-001"],
                        "prototype_refs": [],
                    }
                ]
            },
            expected_revision="v1",
        )
        assert no_dig["valid"] is False
        assert "MISSING_CONCURRENCY_TOKEN" in {v["code"] for v in no_dig["violations"]}
        assert upath.read_bytes() == before_u

    u_ok = dc.standalone_update_artifact(
        proj,
        artifact_kind="uat",
        rel_path=urel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch={
            "upsert_scenarios": [
                {
                    "uat_id": "UAT-099",
                    "title": "Draft check",
                    "role": "operator",
                    "preconditions": ["service running"],
                    "actions": ["GET /health"],
                    "expected_results": ["HTTP 200"],
                    "pass_criteria": ["200 returned"],
                    "requirement_refs": ["FR-001"],
                    "prototype_refs": [],
                }
            ]
        },
        expected_digest=u0,
    )
    assert u_ok["valid"] is True and u_ok["changed"] is True
    after_u = upath.read_bytes()

    for fn in (update_artifact, dc.standalone_update_artifact):
        u_stale = fn(
            proj,
            artifact_kind="uat",
            rel_path=urel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"remove_scenarios": ["UAT-099"]},
            expected_digest=u0,
        )
        assert u_stale["valid"] is False
        assert "CONFLICT_STALE_VERSION" in {v["code"] for v in u_stale["violations"]}
        assert upath.read_bytes() == after_u


def test_pr90_finding2_symlinked_sdd_ancestor_blocks_lock_creation_before_mkdir(tmp_path: Path) -> None:
    """When .sdd is linked to an external directory, neither standalone nor Core may create locks/ outside project_root."""
    proj = tmp_path / "proj"
    proj.mkdir()
    external_sdd = tmp_path / "external_sdd"
    external_sdd.mkdir()
    _create_dir_link(proj / ".sdd", external_sdd)

    trel = "specs/001-api-health/v1/tasks.json"
    tpath = proj / trel
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_bytes(
        dc.canonical_json_bytes(
            make_tasks_json(
                [{"task_id": "T001", "task_type": "FEATURE", "description": "Health", "refs": ["FR-001"], "done_when": "ok"}]
            )
        )
    )
    before = tpath.read_bytes()

    # Standalone update must reject linked .sdd ancestor BEFORE creating external_sdd/locks/
    st_res = dc.standalone_update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
        expected_revision=1,
        assigned_tasks=["T001"],
    )
    assert st_res["valid"] is False
    assert list(external_sdd.iterdir()) == []
    assert tpath.read_bytes() == before

    # Core FileHelper update must also reject linked .sdd ancestor without creating external_sdd/locks/
    core_res = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
        expected_revision=1,
        assigned_tasks=["T001"],
    )
    assert core_res["valid"] is False
    assert list(external_sdd.iterdir()) == []
    assert tpath.read_bytes() == before

    # Target parent ancestor symlink escape is also blocked before mkdir in _standalone_atomic_write
    external_specs = tmp_path / "external_specs"
    external_specs.mkdir()
    _create_dir_link(proj / "linked_specs", external_specs)
    with pytest.raises(dc.DataContractError):
        dc._standalone_atomic_write(proj, "linked_specs/001/v1/tasks.json", b"{}\n")
    assert list(external_specs.iterdir()) == []


def test_pr90_finding3_engine_request_binding_enforces_target_assignment_and_authorization(tmp_path: Path) -> None:
    """During an active workflow run, Engine request binding is authoritative over caller-supplied task/target/auth assertions."""
    from tests.workflows.test_unified_sdd_workflow import UnifiedDriver

    proj = tmp_path / "wf_bind_proj"
    proj.mkdir()
    core_install(proj, source="test-pin-88")
    fx = stage_deliver_exit(proj)

    from tests.workflows._exit_fixtures import make_deliver_exit_tasks_json

    trel = "specs/001-wrong-char-retry/v1/tasks.json"
    tpath = proj / trel
    tasks_doc = make_deliver_exit_tasks_json(
        description="Task 1",
        done_when="t1",
        extra_tasks=[
            {
                "task_id": "T002",
                "task_type": "FEATURE",
                "phase_id": "P1",
                "description": "Task 2",
                "refs": ["FR-001"],
                "depends": ["T001"],
                "done_when": "t2",
            }
        ],
    )
    tpath.write_bytes(dc.canonical_json_bytes(tasks_doc))
    # Create a second unrelated work package and a second unrelated DEC file
    other_trel = "specs/002-other/v1/tasks.json"
    other_tpath = proj / other_trel
    other_tpath.parent.mkdir(parents=True, exist_ok=True)
    other_tpath.write_bytes(tpath.read_bytes())

    other_dec_rel = "specs/001-wrong-char-retry/v1/DEC-OTHER.json"
    (proj / other_dec_rel).write_bytes((proj / fx["authorization_path"]).read_bytes())

    # Drive real WorkflowEngine to paused `implement` with Engine assignment == ["T001"]
    driver = UnifiedDriver(proj, "Deliver T001 first")
    driver.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "context_kind": "feature",
            "contract_path": fx["contract_path"],
            "review_approval_path": fx["review_approval_path"],
            "authorization_path": fx["authorization_path"],
        },
    )
    driver.reply("inventory-gaps", result={"outcome": "GAPS_INVENTORIED"})
    driver.reply("tasks", result={"outcome": "TASKS_READY", "tasks_path": trel, "work_kind": "DELIVER", "excluded_tasks": ["T002"]})
    impl_action = driver.reply("qa-task-review", result={"outcome": "PASS"})
    impl_req = impl_action["request"]
    assert impl_req["operation"] == "sdd.implement"
    assert impl_req["assignment"] == ["T001"]
    assert "T002" not in impl_req["assignment"]
    assert trel in impl_req["input_versions"]
    assert impl_req["authorization"] == fx["authorization_path"]

    before_t = tpath.read_bytes()
    before_other = other_tpath.read_bytes()

    for fn in (update_artifact, dc.standalone_update_artifact):
        # 3a. Omitting run_id/request_id while active paused run exists MUST fail closed
        missing = fn(
            proj,
            artifact_kind="tasks",
            rel_path=trel,
            actor="sdd.implement",
            role="sdd-implementer",
            mode="EXECUTE",
            patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
            expected_revision=1,
            assigned_tasks=["T001"],
        )
        assert missing["valid"] is False
        assert "MISSING_REQUEST_BINDING" in {v["code"] for v in missing["violations"]}
        assert tpath.read_bytes() == before_t

        # 3b. Same request, self-reported unassigned task T002 MUST fail with ASSIGNMENT_MISMATCH
        wrong_task = fn(
            proj,
            artifact_kind="tasks",
            rel_path=trel,
            actor="sdd.implement",
            role="sdd-implementer",
            mode="EXECUTE",
            patch={"mark_task_status": [{"task_id": "T002", "status": "COMPLETED"}]},
            expected_revision=1,
            assigned_tasks=["T002"],
            run_id=driver.run,
            request_id=impl_req["request_id"],
        )
        assert wrong_task["valid"] is False
        assert "ASSIGNMENT_MISMATCH" in {v["code"] for v in wrong_task["violations"]}
        assert tpath.read_bytes() == before_t

        # 3c. Same request, wrong target work package MUST fail with TARGET_PATH_MISMATCH
        wrong_target = fn(
            proj,
            artifact_kind="tasks",
            rel_path=other_trel,
            actor="sdd.implement",
            role="sdd-implementer",
            mode="EXECUTE",
            patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
            expected_revision=1,
            assigned_tasks=["T001"],
            run_id=driver.run,
            request_id=impl_req["request_id"],
        )
        assert wrong_target["valid"] is False
        assert "TARGET_PATH_MISMATCH" in {v["code"] for v in wrong_target["violations"]}
        assert tpath.read_bytes() == before_t
        assert other_tpath.read_bytes() == before_other

        # 3d. Same request, mismatched authorization_path MUST fail with AUTHORIZATION_BINDING_MISMATCH
        wrong_auth = fn(
            proj,
            artifact_kind="tasks",
            rel_path=trel,
            actor="sdd.implement",
            role="sdd-implementer",
            mode="EXECUTE",
            patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
            expected_revision=1,
            assigned_tasks=["T001"],
            run_id=driver.run,
            request_id=impl_req["request_id"],
            authorization_path=other_dec_rel,
        )
        assert wrong_auth["valid"] is False
        assert "AUTHORIZATION_BINDING_MISMATCH" in {v["code"] for v in wrong_auth["violations"]}
        assert tpath.read_bytes() == before_t

    # 3e. Tampering the live bound DEC file blocks write even when caller omits authorization_path
    dec_path = proj / fx["authorization_path"]
    dec_orig = dec_path.read_bytes()
    dec_tampered = json.loads(dec_orig.decode("utf-8"))
    dec_tampered["verdict"] = "REJECT"
    dec_path.write_bytes(dc.canonical_json_bytes(dec_tampered))
    try:
        for fn in (update_artifact, dc.standalone_update_artifact):
            revoked = fn(
                proj,
                artifact_kind="tasks",
                rel_path=trel,
                actor="sdd.implement",
                role="sdd-implementer",
                mode="EXECUTE",
                patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED"}]},
                expected_revision=1,
                run_id=driver.run,
                request_id=impl_req["request_id"],
            )
            assert revoked["valid"] is False
            assert "DECISION_NOT_APPROVED" in {v["code"] for v in revoked["violations"]}
            assert tpath.read_bytes() == before_t
    finally:
        dec_path.write_bytes(dec_orig)

    # 3f. Positive: valid request uses Engine's persisted assignment even when caller omits assigned_tasks
    ok_core = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="sdd.implement",
        role="sdd-implementer",
        mode="EXECUTE",
        patch={"mark_task_status": [{"task_id": "T001", "status": "COMPLETED", "append_evidence_refs": ["EVD-101"]}]},
        expected_revision=1,
        run_id=driver.run,
        request_id=impl_req["request_id"],
    )
    assert ok_core["valid"] is True and ok_core["revision"] == 2

    # Standalone CLI succeeds idempotently on the same Engine-bound request
    cli_ok = subprocess.run(
        [
            sys.executable,
            str(proj / ".sdd/scripts/python/contract_check.py"),
            "update-artifact",
            "--project-root",
            str(proj),
            "--kind",
            "tasks",
            "--path",
            trel,
            "--actor",
            "sdd.implement",
            "--role",
            "sdd-implementer",
            "--mode",
            "EXECUTE",
            "--expected-revision",
            "2",
            "--run-id",
            driver.run,
            "--request-id",
            impl_req["request_id"],
            "--patch",
            json.dumps({"mark_task_status": [{"task_id": "T001", "status": "COMPLETED", "append_evidence_refs": ["EVD-101"]}]}),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_ok.returncode == 0, cli_ok.stdout + cli_ok.stderr
    assert json.loads(cli_ok.stdout)["valid"] is True


def test_pr90_finding4_frozen_uat_blocks_update_and_create_while_new_draft_revision_writable(tmp_path: Path) -> None:
    """APPROVED v1 uat.json must reject both update and replacement create; new draft v2 uat.json stays writable."""
    proj = _copy_ref(tmp_path)
    v1_urel = "specs/001-wrong-char-retry/v1/uat.json"
    v1_upath = proj / v1_urel
    v1_before = v1_upath.read_bytes()
    v1_digest = _sha256_file(v1_upath)

    # 4a. Updating frozen APPROVED v1 uat.json with valid live digest is blocked in BOTH Core and Standalone
    for fn in (update_artifact, dc.standalone_update_artifact):
        res = fn(
            proj,
            artifact_kind="uat",
            rel_path=v1_urel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={
                "upsert_scenarios": [
                    {
                        "uat_id": "UAT-001",
                        "title": "Tampered frozen UAT",
                        "role": "learner",
                        "preconditions": ["x"],
                        "actions": ["y"],
                        "expected_results": ["z"],
                        "pass_criteria": ["p"],
                        "requirement_refs": ["FR-001"],
                        "prototype_refs": ["retry-entry"],
                    }
                ]
            },
            expected_digest=v1_digest,
        )
        assert res["valid"] is False
        assert "IMMUTABLE_APPROVED_REVISION" in {v["code"] for v in res["violations"]}
        assert v1_upath.read_bytes() == v1_before

    # 4b. Creating a replacement v1 uat.json when absent while v1 contract.json is APPROVED is blocked
    proj_absent = tmp_path / "proj_absent"
    shutil.copytree(proj, proj_absent)
    absent_u = proj_absent / v1_urel
    absent_u.unlink()
    replacement_doc = json.loads(v1_before.decode("utf-8"))
    for fn in (update_artifact, dc.standalone_update_artifact):
        res = fn(
            proj_absent,
            artifact_kind="uat",
            rel_path=v1_urel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch=replacement_doc,
            create=True,
        )
        assert res["valid"] is False
        assert "IMMUTABLE_APPROVED_REVISION" in {v["code"] for v in res["violations"]}
        assert not absent_u.exists()

    # 4c. Creating a UAT in another folder claiming APPROVED peer revision v1 is also blocked
    v3_bad_rel = "specs/001-wrong-char-retry/v3/uat.json"
    for fn in (update_artifact, dc.standalone_update_artifact):
        res = fn(
            proj,
            artifact_kind="uat",
            rel_path=v3_bad_rel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch=replacement_doc,
            create=True,
        )
        assert res["valid"] is False
        assert "IMMUTABLE_APPROVED_REVISION" in {v["code"] for v in res["violations"]}
        assert not (proj / v3_bad_rel).exists()

    # 4d. Positive: new draft revision v3 uat.json (contract_revision='v3') is creatable & updatable while v1 stays byte-identical
    v3_doc = deepcopy(replacement_doc)
    v3_doc["contract_revision"] = "v3"
    created = update_artifact(
        proj,
        artifact_kind="uat",
        rel_path=v3_bad_rel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch=v3_doc,
        create=True,
    )
    assert created["valid"] is True and (proj / v3_bad_rel).is_file()
    updated = dc.standalone_update_artifact(
        proj,
        artifact_kind="uat",
        rel_path=v3_bad_rel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch={
            "upsert_scenarios": [
                {
                    "uat_id": "UAT-009",
                    "title": "New v3 draft scenario",
                    "role": "learner",
                    "preconditions": ["ready"],
                    "actions": ["practice"],
                    "expected_results": ["ok"],
                    "pass_criteria": ["pass"],
                    "requirement_refs": ["FR-001"],
                    "prototype_refs": [],
                }
            ]
        },
        expected_digest=created["digest"],
    )
    assert updated["valid"] is True and updated["changed"] is True
    assert v1_upath.read_bytes() == v1_before


def test_pr90_finding5_contract_freeze_requires_verified_signed_gate2_and_live_digests(tmp_path: Path) -> None:
    """Freezing contract.json to APPROVED must reject --allow-freeze, absent/wrong gate, tampered digests, and pass real signed Gate 2."""
    from sdd_workflow import app
    from tests.workflows._exit_fixtures import create_gate_test_authority
    from tests.workflows.test_unified_sdd_workflow import UnifiedDriver

    proj = tmp_path / "freeze_gate2_proj"
    proj.mkdir()
    core_install(proj, source="test-pin-88")
    fx = stage_deliver_exit(proj)

    # Confirm caller-controlled --allow-freeze flag is completely removed from BOTH CLIs
    with patch.object(Path, "cwd", return_value=proj):
        bad_core_flag = CliRunner().invoke(app, ["core", "update", "--allow-freeze"])
        assert bad_core_flag.exit_code != 0
    bad_standalone_flag = subprocess.run(
        [sys.executable, str(proj / ".sdd/scripts/python/contract_check.py"), "update-artifact", "--allow-freeze"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_standalone_flag.returncode != 0

    crel = fx["contract_path"]
    cpath = proj / crel
    urel = "specs/001-wrong-char-retry/v1/uat.json"
    upath = proj / urel
    prel = "specs/001-wrong-char-retry/v1/prototype.html"
    ppath = proj / prel

    # 5a. Direct create=True with lifecycle_state='APPROVED' is always rejected
    new_crel = "specs/001-wrong-char-retry/v9/contract.json"
    approved_doc = json.loads(cpath.read_text(encoding="utf-8"))
    approved_doc["revision"] = "v9"
    approved_doc["lifecycle_state"] = "APPROVED"
    for fn in (update_artifact, dc.standalone_update_artifact):
        bad_create = fn(
            proj,
            artifact_kind="contract",
            rel_path=new_crel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch=approved_doc,
            create=True,
        )
        assert bad_create["valid"] is False
        assert "MISSING_HUMAN_APPROVAL" in {v["code"] for v in bad_create["violations"]}
        assert not (proj / new_crel).exists()

    # Stage DRAFT contract.json with exact live external digests for real Gate 1 -> QA -> Gate 2 -> finalize-review flow
    draft_doc = json.loads(cpath.read_text(encoding="utf-8"))
    draft_doc["lifecycle_state"] = "DRAFT"
    draft_doc["content_digests"] = {
        prel: _sha256_file(ppath),
        urel: _sha256_file(upath),
    }
    cpath.write_bytes(dc.canonical_json_bytes(draft_doc))
    draft_bytes = cpath.read_bytes()
    draft_digest = _sha256_file(cpath)

    driver = UnifiedDriver(proj, "Freeze wrong-char-retry v1 via real signed Gate 2")
    g1 = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": True,
            "requirement_summary": {
                "goal": "Retry wrong characters",
                "scope_included": ["US1"],
                "scope_excluded": ["Cloud sync"],
                "constraints": ["Offline"],
                "expected_outcome": "Wrong characters retried",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    g1_id = g1["gate"]["gate_id"]
    driver.answer("confirm-requirements")
    driver.reply(
        "specify",
        result={
            "outcome": "DRAFT_READY",
            "contract_path": crel,
            "contract_revision": "v1",
            "prototype_applicability": "REQUIRED",
            "prototype_path": prel,
            "summary": "Draft v1 ready for review",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"].split(":")[-1] == "review-prototype"
    g2_id = g2["gate"]["gate_id"]
    assert g2["gate"]["binding"]["contract_digest"] == draft_digest
    assert g2["gate"]["binding"]["content_digests"] == draft_doc["content_digests"]

    fin_action = driver.answer("confirm-prototype")
    fin_req = fin_action["request"]
    assert fin_req["step_id"].split(":")[-1] == "finalize-review"

    # 5b. Standalone freeze MUST ALWAYS be rejected (CORE_FREEZE_REQUIRED) — never bypasses SSH signature verification
    st_freeze = dc.standalone_update_artifact(
        proj,
        artifact_kind="contract",
        rel_path=crel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch={"lifecycle_state": "APPROVED"},
        expected_digest=draft_digest,
        run_id=driver.run,
        request_id=fin_req["request_id"],
    )
    assert st_freeze["valid"] is False
    assert "CORE_FREEZE_REQUIRED" in {v["code"] for v in st_freeze["violations"]}
    assert cpath.read_bytes() == draft_bytes

    cli_st_freeze = subprocess.run(
        [
            sys.executable,
            str(proj / ".sdd/scripts/python/contract_check.py"),
            "update-artifact",
            "--project-root",
            str(proj),
            "--kind",
            "contract",
            "--path",
            crel,
            "--actor",
            "sdd.specify",
            "--role",
            "sdd-analyst",
            "--mode",
            "AUTHOR",
            "--expected-digest",
            draft_digest,
            "--run-id",
            driver.run,
            "--request-id",
            fin_req["request_id"],
            "--patch",
            '{"lifecycle_state":"APPROVED"}',
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_st_freeze.returncode == 1
    assert "CORE_FREEZE_REQUIRED" in {v["code"] for v in json.loads(cli_st_freeze.stdout)["violations"]}
    assert cpath.read_bytes() == draft_bytes

    # Standalone CLI no longer accepts --gate-id
    cli_st_gate_flag = subprocess.run(
        [sys.executable, str(proj / ".sdd/scripts/python/contract_check.py"), "update-artifact", "--gate-id", g2_id],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_st_gate_flag.returncode != 0

    # 5c. Core freeze with missing gate_id -> rejected without writing
    r_no_gate = update_artifact(
        proj,
        artifact_kind="contract",
        rel_path=crel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch={"lifecycle_state": "APPROVED"},
        expected_digest=draft_digest,
        run_id=driver.run,
        request_id=fin_req["request_id"],
        gate_trust_anchor=driver.gate_trust_anchor,
    )
    assert r_no_gate["valid"] is False
    assert "MISSING_GATE_RECORD" in {v["code"] for v in r_no_gate["violations"]}
    assert cpath.read_bytes() == draft_bytes

    # 5d. Core freeze citing Gate 1 confirm-requirements ID -> rejected without writing
    r_wrong_gate = update_artifact(
        proj,
        artifact_kind="contract",
        rel_path=crel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch={"lifecycle_state": "APPROVED"},
        expected_digest=draft_digest,
        run_id=driver.run,
        request_id=fin_req["request_id"],
        gate_id=g1_id,
        gate_trust_anchor=driver.gate_trust_anchor,
    )
    assert r_wrong_gate["valid"] is False
    assert "GATE_BINDING_MISMATCH" in {v["code"] for v in r_wrong_gate["violations"]}
    assert cpath.read_bytes() == draft_bytes

    # 5e. Core freeze smuggling a content edit alongside lifecycle_state='APPROVED' -> rejected without writing
    r_smuggle = update_artifact(
        proj,
        artifact_kind="contract",
        rel_path=crel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch={"lifecycle_state": "APPROVED", "title": "Mutated after Gate 2"},
        expected_digest=draft_digest,
        run_id=driver.run,
        request_id=fin_req["request_id"],
        gate_id=g2_id,
        gate_trust_anchor=driver.gate_trust_anchor,
    )
    assert r_smuggle["valid"] is False
    assert "FIELD_OWNERSHIP_VIOLATION" in {v["code"] for v in r_smuggle["violations"]}
    assert cpath.read_bytes() == draft_bytes

    # 5f. Modifying external prototype.html on disk after Gate 2 -> rejected (verify_digests=True!)
    proto_orig = ppath.read_bytes()
    ppath.write_bytes(proto_orig + b"<!-- modified after gate 2 -->\n")
    try:
        r_mod_proto = update_artifact(
            proj,
            artifact_kind="contract",
            rel_path=crel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"lifecycle_state": "APPROVED"},
            expected_digest=draft_digest,
            run_id=driver.run,
            request_id=fin_req["request_id"],
            gate_id=g2_id,
            gate_trust_anchor=driver.gate_trust_anchor,
        )
        assert r_mod_proto["valid"] is False
        assert "CONTENT_DIGEST_MISMATCH" in {v["code"] for v in r_mod_proto["violations"]}
        assert cpath.read_bytes() == draft_bytes
    finally:
        ppath.write_bytes(proto_orig)

    # 5g. Modifying draft contract.json after Gate 2 -> rejected with STALE_GATE_DIGEST even with fresh expected_digest
    mutated_draft = deepcopy(draft_doc)
    mutated_draft["title"] = "Edited post-Gate2"
    cpath.write_bytes(dc.canonical_json_bytes(mutated_draft))
    mutated_bytes = cpath.read_bytes()
    mutated_digest = _sha256_file(cpath)
    try:
        r_stale_draft = update_artifact(
            proj,
            artifact_kind="contract",
            rel_path=crel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"lifecycle_state": "APPROVED"},
            expected_digest=mutated_digest,
            run_id=driver.run,
            request_id=fin_req["request_id"],
            gate_id=g2_id,
            gate_trust_anchor=driver.gate_trust_anchor,
        )
        assert r_stale_draft["valid"] is False
        assert "STALE_GATE_DIGEST" in {v["code"] for v in r_stale_draft["violations"]}
        assert cpath.read_bytes() == mutated_bytes
    finally:
        cpath.write_bytes(draft_bytes)

    # 5h. Real installed Core CLI (`sdd core update`) enforces external OS trust anchor:
    #     absent anchor and untrusted/invalid signer both reject without writing!
    from sdd_workflow.workflows.step.gate import attestation as gate_att_mod

    missing_anchor = tmp_path / "nonexistent-anchor-dir" / "gate-allowed-signers"
    attacker = create_gate_test_authority(tmp_path / "attacker_anchor", signer="attacker@example.test")
    core_cli_args = [
        "core",
        "update",
        "--kind",
        "contract",
        "--path",
        crel,
        "--actor",
        "sdd.specify",
        "--role",
        "sdd-analyst",
        "--mode",
        "AUTHOR",
        "--expected-digest",
        draft_digest,
        "--run-id",
        driver.run,
        "--request-id",
        fin_req["request_id"],
        "--gate-id",
        g2_id,
        "--patch",
        '{"lifecycle_state":"APPROVED"}',
        "--json",
    ]
    with patch.object(Path, "cwd", return_value=proj):
        with patch.object(gate_att_mod, "default_gate_trust_anchor", return_value=missing_anchor):
            r_absent_cli = CliRunner().invoke(app, core_cli_args)
            assert r_absent_cli.exit_code == 1
            assert "UNVERIFIED_GATE_PROVENANCE" in {v["code"] for v in json.loads(r_absent_cli.stdout)["violations"]}
            assert cpath.read_bytes() == draft_bytes

        with patch.object(gate_att_mod, "default_gate_trust_anchor", return_value=attacker.trust_anchor):
            r_untrusted_cli = CliRunner().invoke(app, core_cli_args)
            assert r_untrusted_cli.exit_code == 1
            assert "UNVERIFIED_GATE_PROVENANCE" in {v["code"] for v in json.loads(r_untrusted_cli.stdout)["violations"]}
            assert cpath.read_bytes() == draft_bytes

        # 5i. Positive Core CLI (`sdd core update`) with valid external Ed25519 trust anchor freezes cleanly
        with patch.object(gate_att_mod, "default_gate_trust_anchor", return_value=driver.gate_trust_anchor):
            r_ok_cli = CliRunner().invoke(app, core_cli_args)
            assert r_ok_cli.exit_code == 0, r_ok_cli.output
            core_freeze = json.loads(r_ok_cli.stdout)
            assert core_freeze["valid"] is True and core_freeze["changed"] is True
            assert json.loads(cpath.read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"

    # Update REVIEW_APPROVAL DEC to bind newly frozen contract.json digest + Gate 2 and complete finalize-review
    rev_path = proj / fx["review_approval_path"]
    rev_doc = json.loads(rev_path.read_text(encoding="utf-8"))
    rev_doc["target"]["content_digests"][crel] = core_freeze["digest"]
    rev_path.write_bytes(dc.canonical_json_bytes(rev_doc))
    driver.bind_decision(fx["review_approval_path"], "confirm-prototype")
    g3 = driver.reply(
        "finalize-review",
        result={
            "outcome": "CONTRACT_APPROVED",
            "human_decision_state": "APPROVED",
            "contract_path": crel,
            "review_approval_path": fx["review_approval_path"],
        },
    )
    assert g3["type"] == "gate" and g3["gate"]["step_id"].split(":")[-1] == "authorize-post-freeze-delivery"


def test_pr90_finding5_reapproval_gates_bind_exact_draft_digest_and_reject_post_gate_mutation(tmp_path: Path) -> None:
    """Every freeze-capable Gate 2 reapproval binds exact validated contract_digest/content_digests and rejects missing/stale bindings."""
    import yaml

    from sdd_workflow import app
    from sdd_workflow.workflows.step.gate import attestation as gate_att_mod
    from tests.workflows.test_unified_sdd_workflow import UnifiedDriver, _all_steps

    # 1. Static structural invariant: all 5 freeze-capable Gate 2 steps in workflow.yml bind contract_digest + content_digests
    wf_doc = yaml.safe_load((REPO_ROOT / "workflows" / "sdd" / "workflow.yml").read_text(encoding="utf-8"))
    steps_by_id = {s["id"]: s for s in _all_steps(wf_doc["steps"]) if isinstance(s, dict) and "id" in s}
    for gate_step_id in (
        "review-prototype",
        "review-spec-summary",
        "reapprove-after-reverify",
        "upstream-reapprove-prototype",
        "upstream-reapprove-spec",
    ):
        binding = steps_by_id[gate_step_id]["binding"]
        assert "contract_digest" in binding and "content_digests" in binding, gate_step_id

    # 2. Runtime reapproval regression: DELIVER with DRAFT contract -> NEEDS_SPEC_REVIEW -> qa-reverify-spec
    #    -> validate-reverify-contract -> reapprove-after-reverify -> record-reapproval-after-reverify (no extra human gate)
    proj = tmp_path / "reapprove_proj"
    proj.mkdir()
    core_install(proj, source="test-pin-88")
    fx = stage_deliver_exit(proj)

    crel = fx["contract_path"]
    cpath = proj / crel
    urel = "specs/001-wrong-char-retry/v1/uat.json"
    upath = proj / urel
    prel = "specs/001-wrong-char-retry/v1/prototype.html"
    ppath = proj / prel

    draft_doc = json.loads(cpath.read_text(encoding="utf-8"))
    draft_doc["lifecycle_state"] = "DRAFT"
    draft_doc["content_digests"] = {
        prel: _sha256_file(ppath),
        urel: _sha256_file(upath),
    }
    cpath.write_bytes(dc.canonical_json_bytes(draft_doc))
    draft_bytes = cpath.read_bytes()
    draft_digest = _sha256_file(cpath)

    driver = UnifiedDriver(proj, "Re-approve unapproved v1 before delivery")
    qa_req = driver.reply(
        "classify-goal",
        result={
            "outcome": "DELIVER",
            "context_kind": "feature",
            "contract_path": crel,
            "contract_revision": "v1",
        },
    )
    assert qa_req["type"] == "request" and qa_req["request"]["step_id"].split(":")[-1] == "qa-reverify-spec"

    reapprove_gate = driver.reply("qa-reverify-spec", result={"outcome": "PASS"})
    assert reapprove_gate["type"] == "gate"
    assert reapprove_gate["gate"]["step_id"].split(":")[-1] == "reapprove-after-reverify"
    assert reapprove_gate["gate"]["binding"]["contract_digest"] == draft_digest
    assert reapprove_gate["gate"]["binding"]["content_digests"] == draft_doc["content_digests"]
    reapprove_gid = reapprove_gate["gate"]["gate_id"]

    rec_action = driver.answer("confirm-spec")
    rec_req = rec_action["request"]
    assert rec_req["step_id"].split(":")[-1] == "record-reapproval-after-reverify"

    # Negative A: Post-reapproval draft edit at SAME v1 (passing fresh expected_digest) MUST fail with STALE_GATE_DIGEST
    edited = deepcopy(draft_doc)
    edited["title"] = "Mutated after reapproval"
    cpath.write_bytes(dc.canonical_json_bytes(edited))
    edited_bytes = cpath.read_bytes()
    edited_digest = _sha256_file(cpath)
    try:
        r_stale = update_artifact(
            proj,
            artifact_kind="contract",
            rel_path=crel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"lifecycle_state": "APPROVED"},
            expected_digest=edited_digest,
            run_id=driver.run,
            request_id=rec_req["request_id"],
            gate_id=reapprove_gid,
            gate_trust_anchor=driver.gate_trust_anchor,
        )
        assert r_stale["valid"] is False
        assert "STALE_GATE_DIGEST" in {v["code"] for v in r_stale["violations"]}
        assert cpath.read_bytes() == edited_bytes
    finally:
        cpath.write_bytes(draft_bytes)

    # Negative B: Missing contract_digest/content_digests in Gate 2 binding MUST fail closed (MISSING_GATE_DIGEST_BINDING)
    state_path = proj / ".sdd" / "workflows" / "runs" / driver.run / "state.json"
    state_orig = state_path.read_bytes()
    state_obj = json.loads(state_orig.decode("utf-8"))

    def _strip_digest_binding(obj: object) -> None:
        if isinstance(obj, dict):
            if obj.get("gate_id") == reapprove_gid and isinstance(obj.get("binding"), dict):
                obj["binding"].pop("contract_digest", None)
                obj["binding"].pop("content_digests", None)
                new_bd = dc.sha256_bytes(dc._compact_canonical_json_bytes(obj["binding"]))
                obj["binding_digest"] = new_bd
                if isinstance(obj.get("provenance"), dict):
                    obj["provenance"]["binding_digest"] = new_bd
            for v in obj.values():
                _strip_digest_binding(v)
        elif isinstance(obj, list):
            for item in obj:
                _strip_digest_binding(item)

    _strip_digest_binding(state_obj)
    state_path.write_bytes(dc.canonical_json_bytes(state_obj))
    try:
        r_missing_dig = update_artifact(
            proj,
            artifact_kind="contract",
            rel_path=crel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"lifecycle_state": "APPROVED"},
            expected_digest=draft_digest,
            run_id=driver.run,
            request_id=rec_req["request_id"],
            gate_id=reapprove_gid,
            gate_trust_anchor=driver.gate_trust_anchor,
        )
        assert r_missing_dig["valid"] is False
        assert "MISSING_GATE_DIGEST_BINDING" in {v["code"] for v in r_missing_dig["violations"]}
        assert cpath.read_bytes() == draft_bytes
    finally:
        state_path.write_bytes(state_orig)

    # Negative C: Standalone update_artifact MUST NOT freeze reapproved contract
    r_st = dc.standalone_update_artifact(
        proj,
        artifact_kind="contract",
        rel_path=crel,
        actor="sdd.specify",
        role="sdd-analyst",
        mode="AUTHOR",
        patch={"lifecycle_state": "APPROVED"},
        expected_digest=draft_digest,
        run_id=driver.run,
        request_id=rec_req["request_id"],
    )
    assert r_st["valid"] is False
    assert "CORE_FREEZE_REQUIRED" in {v["code"] for v in r_st["violations"]}
    assert cpath.read_bytes() == draft_bytes

    # Positive: Installed Core CLI (`sdd core update`) with valid external Ed25519 trust anchor freezes cleanly
    with patch.object(Path, "cwd", return_value=proj):
        with patch.object(gate_att_mod, "default_gate_trust_anchor", return_value=driver.gate_trust_anchor):
            r_cli = CliRunner().invoke(
                app,
                [
                    "core",
                    "update",
                    "--kind",
                    "contract",
                    "--path",
                    crel,
                    "--actor",
                    "sdd.specify",
                    "--role",
                    "sdd-analyst",
                    "--mode",
                    "AUTHOR",
                    "--expected-digest",
                    draft_digest,
                    "--run-id",
                    driver.run,
                    "--request-id",
                    rec_req["request_id"],
                    "--gate-id",
                    reapprove_gid,
                    "--patch",
                    '{"lifecycle_state":"APPROVED"}',
                    "--json",
                ],
            )
            assert r_cli.exit_code == 0, r_cli.output
            assert json.loads(r_cli.stdout)["valid"] is True
            assert json.loads(cpath.read_text(encoding="utf-8"))["lifecycle_state"] == "APPROVED"


def test_pr90_finding5_non_ui_no_uat_empty_content_digests_freeze_via_core(tmp_path: Path) -> None:
    """Valid non-UI/no-UAT draft with explicit empty content_digests={} preserves {} in Gate 2 binding and freezes via Core."""
    from sdd_workflow import app
    from sdd_workflow.workflows.step.gate import attestation as gate_att_mod
    from tests.workflows.test_unified_sdd_workflow import UnifiedDriver

    proj = _copy_ref(tmp_path)
    base_doc = json.loads((proj / "specs/001-api-health/v1/contract.json").read_text(encoding="utf-8"))
    draft_doc = deepcopy(base_doc)
    draft_doc["contract_id"] = "internal-invariant"
    draft_doc["title"] = "Internal Invariant Contract"
    draft_doc["lifecycle_state"] = "DRAFT"
    draft_doc["requirement_types"] = ["ARCHITECTURE/GOVERNANCE"]
    draft_doc["summary"]["scope_included"] = ["Formalize internal invariant"]
    draft_doc["summary"]["scope_excluded"] = ["UI"]
    draft_doc["delivery_obligations"][0]["kind"] = "GOVERNANCE"
    draft_doc["delivery_obligations"][0]["summary"] = "Formalize internal invariant policy."
    draft_doc["delivery_obligations"][0]["target_refs"] = ["FR-001", "SC-001"]
    draft_doc["prototype"] = {
        "applicability": "NOT_APPLICABLE",
        "reason": "Internal library invariant without UI surfaces.",
    }
    draft_doc["uat"] = {
        "applicability": "NOT_APPLICABLE",
        "reason": "Verified strictly by automated unit tests; no UAT baseline.",
    }
    draft_doc["content_digests"] = {}

    crel = "specs/002-internal-invariant/v1/contract.json"
    cpath = proj / crel
    cpath.parent.mkdir(parents=True, exist_ok=True)
    cpath.write_bytes(dc.canonical_json_bytes(draft_doc))
    draft_bytes = cpath.read_bytes()
    draft_digest = _sha256_file(cpath)

    # Confirm draft validates cleanly with empty external digests
    assert cc.validate_contract(proj, draft_doc, contract_path=crel, verify_digests=True)["valid"] is True

    driver = UnifiedDriver(proj, "Freeze internal non-UI/no-UAT contract")
    driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "prototype_applicability": "NOT_APPLICABLE",
            "requirement_summary": {
                "goal": "Formalize internal invariant",
                "scope_included": ["Formalize internal invariant"],
                "scope_excluded": ["UI"],
                "constraints": ["No external artifacts"],
                "expected_outcome": "Frozen internal spec",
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
            "contract_path": crel,
            "contract_revision": "v1",
            "prototype_applicability": "NOT_APPLICABLE",
            "prototype_reason": "Internal library invariant without UI surfaces.",
            "summary": "Internal non-UI/no-UAT draft ready.",
        },
    )
    driver.reply("qa-checklist-design", result={"outcome": "CHECKLIST_READY"})
    driver.reply("qa-spec-review", result={"outcome": "PASS"})
    g2 = driver.reply("qa-checklist-record", result={"outcome": "REVIEW_RECORDED"})
    assert g2["type"] == "gate" and g2["gate"]["step_id"].split(":")[-1] == "review-spec-summary"
    assert g2["gate"]["binding"]["contract_digest"] == draft_digest
    assert g2["gate"]["binding"]["content_digests"] == {}
    g2_id = g2["gate"]["gate_id"]

    fin_req = driver.answer("confirm-spec")["request"]
    assert fin_req["step_id"].split(":")[-1] == "finalize-review"

    # Mutating the draft after Gate 2 approval MUST still fail with STALE_GATE_DIGEST
    mutated = deepcopy(draft_doc)
    mutated["title"] = "Tampered after Gate 2"
    cpath.write_bytes(dc.canonical_json_bytes(mutated))
    mutated_bytes = cpath.read_bytes()
    mutated_digest = _sha256_file(cpath)
    try:
        r_stale = update_artifact(
            proj,
            artifact_kind="contract",
            rel_path=crel,
            actor="sdd.specify",
            role="sdd-analyst",
            mode="AUTHOR",
            patch={"lifecycle_state": "APPROVED"},
            expected_digest=mutated_digest,
            run_id=driver.run,
            request_id=fin_req["request_id"],
            gate_id=g2_id,
            gate_trust_anchor=driver.gate_trust_anchor,
        )
        assert r_stale["valid"] is False
        assert "STALE_GATE_DIGEST" in {v["code"] for v in r_stale["violations"]}
        assert cpath.read_bytes() == mutated_bytes
    finally:
        cpath.write_bytes(draft_bytes)

    # Valid signed Core CLI freeze succeeds with explicit content_digests={}
    with patch.object(Path, "cwd", return_value=proj):
        with patch.object(gate_att_mod, "default_gate_trust_anchor", return_value=driver.gate_trust_anchor):
            r_cli = CliRunner().invoke(
                app,
                [
                    "core",
                    "update",
                    "--kind",
                    "contract",
                    "--path",
                    crel,
                    "--actor",
                    "sdd.specify",
                    "--role",
                    "sdd-analyst",
                    "--mode",
                    "AUTHOR",
                    "--expected-digest",
                    draft_digest,
                    "--run-id",
                    driver.run,
                    "--request-id",
                    fin_req["request_id"],
                    "--gate-id",
                    g2_id,
                    "--patch",
                    '{"lifecycle_state":"APPROVED"}',
                    "--json",
                ],
            )
            assert r_cli.exit_code == 0, r_cli.output
            frozen = json.loads(cpath.read_text(encoding="utf-8"))
            assert frozen["lifecycle_state"] == "APPROVED"
            assert frozen["content_digests"] == {}
