"""Set up a previously approved project for tests of downstream behavior."""

import json
from pathlib import Path

from sdd_workflow.core.data_contracts import record_human_decision, update_artifact
from sdd_workflow.workflows.step.gate import compute_gate_binding_digest
from sdd_workflow.workflows.step.validate import _load_contract_check

GOV = ".sdd/governance.json"


def proposal(root: Path, version: str = "1.1.0", summary: str = "Update governance") -> dict:
    cc = _load_contract_check()
    candidate = cc.governance_policy(json.loads((root / GOV).read_bytes()))
    candidate["version"] = version
    return {"outcome": "PROPOSAL_READY", "target_version": version, "summary": summary, "candidate": candidate}


def apply_proposal(driver, request: dict, *, patch=None, expect_success=True) -> dict:
    cc = _load_contract_check()
    args = json.loads(request["args"])
    assert args["decision_path"] == request["authorization"]
    result = update_artifact(
        driver.root, artifact_kind="governance", rel_path=GOV, actor="sdd.govern", role="sdd-architect", mode="APPLY",
        patch=args["proposal"]["candidate"] if patch is None else patch,
        expected_digest=cc.sha256_digest(driver.root / GOV), run_id=driver.run, request_id=request["request_id"],
    )
    assert result["valid"] is expect_success, result
    return result


def ratify(root: Path) -> None:
    cc = _load_contract_check()
    path = root / GOV
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((Path(__file__).resolve().parents[1] / "templates/governance-template.json").read_bytes())
    seed = cc.check_engineering_governance(root)
    assert seed["status"] == "UNRATIFIED", seed
    initial = proposal(root, "1.0.0")
    binding = {"proposal": initial, "governance_fingerprint": seed["fingerprint"]}
    decision = record_human_decision(
        root, decision_kind="GOVERNANCE_DECISION", object_kind="governance", object_id="project-governance",
        version="1.0.0", digest_paths=[], included=["ALL"], gate_decision={
            "step_id": "review-initial-governance", "choice": "approve-governance", "gate_id": "fixture-initial",
            "binding": binding, "binding_digest": compute_gate_binding_digest(binding),
        },
    )
    assert decision["valid"], decision
    result = update_artifact(
        root, artifact_kind="governance", rel_path=GOV, actor="sdd.govern", role="sdd-architect", mode="APPLY",
        patch=initial["candidate"], expected_digest=cc.sha256_digest(path), authorization_path=decision["path"],
    )
    assert result["valid"], result
    assert cc.check_engineering_governance(root)["usable"]
