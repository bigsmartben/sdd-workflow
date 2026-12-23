"""Helpers to stage valid, digest-verified Deliver exit artifacts in tests."""

from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"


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
