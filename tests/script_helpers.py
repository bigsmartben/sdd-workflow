"""Helpers for exercising installed Python project scripts."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PY_DIR = PROJECT_ROOT / "scripts" / "python"


def make_repo(tmp_path: Path, name: str = "proj") -> Path:
    repo = tmp_path / name
    (repo / ".sdd").mkdir(parents=True)
    return repo


def install_scripts(repo: Path, script: str) -> None:
    path = repo / ".sdd" / "scripts" / "python"
    path.mkdir(parents=True, exist_ok=True)
    names = {"common.py", "sdd_conditions.py", "data_contracts.py", "contract_check.py", script.replace("-", "_") + ".py"}
    for name in sorted(names):
        shutil.copy(PY_DIR / name, path / name)
    contracts_dst = repo / ".sdd" / "contracts"
    contracts_dst.mkdir(parents=True, exist_ok=True)
    for schema in (PROJECT_ROOT / "contracts").glob("*.json"):
        shutil.copy(schema, contracts_dst / schema.name)
    if script in {"create-new-feature", "setup-tasks", "check-prerequisites"} and not (repo / ".sdd/governance.json").exists():
        from tests.governance import ratify

        ratify(repo)


def write_sample_json_contract(
    feature_dir: Path,
    *,
    applicability: str = "REQUIRED",
    reason: str | None = None,
    with_prototype: bool | None = None,
    with_uat: bool = True,
    with_tasks: bool = False,
    contract_id: str = "my-feature",
) -> None:
    """Write minimal schema-valid contract.json (v2.0), uat.json (v1.0), and optional prototype.html / tasks.json."""
    feature_dir.mkdir(parents=True, exist_ok=True)
    create_proto = (applicability == "REQUIRED") if with_prototype is None else with_prototype
    rel_dir = feature_dir.name
    if create_proto:
        (feature_dir / "prototype.html").write_text(
            '<!doctype html><html lang="en"><body><main data-spec-ref="main-view">UI</main></body></html>\n',
            encoding="utf-8",
        )
    if with_uat:
        uat_doc = {
            "schema_version": "1.0",
            "artifact": "uat-expectation",
            "contract_id": contract_id,
            "contract_revision": "v1",
            "scenarios": [
                {
                    "uat_id": "UAT-001",
                    "title": "Primary flow",
                    "role": "User",
                    "preconditions": ["Ready"],
                    "actions": ["Perform action"],
                    "expected_results": ["Expected result"],
                    "pass_criteria": ["Criterion holds"],
                    "requirement_refs": ["FR-001"],
                    "prototype_refs": ["main-view"] if applicability == "REQUIRED" else [],
                }
            ],
        }
        (feature_dir / "uat.json").write_text(json.dumps(uat_doc, indent=2) + "\n", encoding="utf-8")
    proto_obj: dict = {"applicability": applicability}
    if applicability == "REQUIRED":
        proto_obj["path"] = f"specs/{rel_dir}/prototype.html"
        proto_obj["anchors"] = [{"anchor": "main-view", "requirement_refs": ["FR-001"], "behavior": "Main view"}]
    elif applicability == "NOT_APPLICABLE":
        proto_obj["reason"] = reason if reason is not None else "No UI or interaction changes in this scope."
    contract_doc = {
        "schema_version": "2.0",
        "artifact": "requirement-contract",
        "contract_id": contract_id,
        "title": "Sample Feature",
        "revision": "v1",
        "lifecycle_state": "DRAFT",
        "mode": "CREATE",
        "requirement_types": ["FEATURE"],
        "summary": {
            "background": "Context",
            "goal": "Deliver feature",
            "current_problem": "Gap",
            "scope_included": ["Capability"],
            "scope_excluded": ["Out of scope"],
            "constraints": ["None"],
            "expected_outcome": "Outcome",
            "open_items": [],
        },
        "delivery_obligations": [
            {
                "obligation_id": "OBL-001",
                "kind": "FEATURE",
                "summary": "Deliver capability",
                "preconditions": [],
                "acceptance_criteria": ["Passes"],
                "verification_layers": ["UNIT"],
                "target_refs": ["FR-001"],
                "status": "UNCONDITIONAL",
            }
        ],
        "prototype": proto_obj,
        "uat": {"applicability": "REQUIRED", "path": f"specs/{rel_dir}/uat.json"},
        "stories": [
            {
                "story_id": "US1",
                "title": "Primary story",
                "priority": "P1",
                "narrative": "Narrative",
                "acceptance_scenarios": [{"given": "a", "when": "b", "then": "c"}],
            }
        ],
        "requirements": [{"req_id": "FR-001", "statement": "System MUST deliver capability.", "story_refs": ["US1"]}],
        "success_criteria": [{"sc_id": "SC-001", "statement": "Measurable outcome.", "requirement_refs": ["FR-001"]}],
        "entities": [],
        "edge_cases": [],
        "assumptions": [],
        "clarifications": [],
        "retired_ids": [],
        "content_digests": {},
    }
    (feature_dir / "contract.json").write_text(json.dumps(contract_doc, indent=2) + "\n", encoding="utf-8")
    if with_tasks:
        tasks_doc = {
            "schema_version": "1.0",
            "artifact": "tasks",
            "revision": 1,
            "context": {
                "kind": "feature",
                "contract_id": contract_id,
                "contract_revision": "v1",
                "contract_path": f"specs/{rel_dir}/contract.json",
                "uat_path": f"specs/{rel_dir}/uat.json",
                "prototype_path": f"specs/{rel_dir}/prototype.html" if applicability == "REQUIRED" else None,
            },
            "phases": [
                {
                    "phase_id": "P1",
                    "title": "Phase 1",
                    "story_id": "US1",
                    "priority": "P1",
                    "goal": "Deliver US1",
                    "independent_outcome": "US1 works",
                    "checkpoint": "US1 done",
                }
            ],
            "tasks": [
                {
                    "task_id": "T001",
                    "task_type": "FEATURE",
                    "story_id": "US1",
                    "phase_id": "P1",
                    "description": "Deliver capability",
                    "mode": None,
                    "refs": ["FR-001"],
                    "depends": [],
                    "done_when": "Tests pass",
                    "status": "PENDING",
                    "verified_evidence_refs": [],
                    "research_conclusion": None,
                }
            ],
            "verification_coverage": [],
            "research_evidence": [],
        }
        (feature_dir / "tasks.json").write_text(json.dumps(tasks_doc, indent=2) + "\n", encoding="utf-8")


def clean_env() -> dict[str, str]:
    return {
        key: value for key, value in os.environ.items()
        if key not in {"SDD_INIT_DIR", "SDD_FEATURE", "SDD_FEATURE_DIRECTORY", "SDD_FEATURE_NO_PERSIST", "SDD_WORKFLOW_RUN_ID", "PYTHONPATH", "PYTHONIOENCODING"}
    }


def py_cmd(repo: Path, script: str, *args: str) -> list[str]:
    return [
        sys.executable, "-X", "utf8",
        str(repo / ".sdd" / "scripts" / "python" / (script.replace("-", "_") + ".py")),
        *args,
    ]


def run(cmd: list[str], repo: Path, env: dict[str, str] | None = None, timeout: float = 30):
    return subprocess.run(
        cmd, cwd=repo, capture_output=True, encoding="utf-8", check=False,
        env=clean_env() if env is None else env, timeout=timeout,
    )


def json_stdout(result):
    return json.loads(result.stdout)


def write_feature_json(repo: Path, feature_directory: str = "specs/001-my-feature") -> None:
    (repo / ".sdd" / "feature.json").write_text(
        json.dumps({"feature_directory": feature_directory}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
