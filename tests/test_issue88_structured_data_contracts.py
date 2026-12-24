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

from specify_cli.core.data_contracts import read_artifact, update_artifact  # noqa: E402
from specify_cli.core.install import (  # noqa: E402
    DATA_CONTRACT_VERSION,
    CoreInstallError,
    core_install,
    core_status,
)
from specify_cli.workflows.command_next import next_action  # noqa: E402
from specify_cli.workflows.engine import (  # noqa: E402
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
    return make_tasks_json(tasks, phases=phases, verification_coverage=coverage)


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
        actor="speckit.converge",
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
        actor="speckit.implement",
        role="sdd-implement",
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
        actor="speckit.implement",
        role="sdd-implement",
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
        actor="speckit.implement",
        role="sdd-implement",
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
        actor="speckit.implement",
        role="sdd-implement",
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
        actor="speckit.implement",
        role="sdd-implement",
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
        actor="speckit.tasks",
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
        actor="speckit.tasks",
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
        actor="speckit.tasks",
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
            "speckit.implement",
            "--role",
            "sdd-implement",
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
    # Wrong role for active request (sdd-implement claiming sdd-analyst's pending request) fails without mutating
    wrong_role = update_artifact(
        proj,
        artifact_kind="tasks",
        rel_path=trel,
        actor="speckit.implement",
        role="sdd-implement",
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
        actor="speckit.implement",
        role="sdd-implement",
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
    from specify_cli import app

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
                "speckit.implement",
                "--role",
                "sdd-implement",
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
