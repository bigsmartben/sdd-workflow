"""Publish a reviewed revision and its decisions as one replayable event."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sdd_workflow.core.data_contracts import (
    _allocate_decision_target,
    _load_data_contracts,
)
from sdd_workflow.file_helper import FileHelper


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _encode(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def _existing(files: FileHelper, path: str) -> dict | None:
    try:
        return json.loads(files.read_bytes(path))
    except FileNotFoundError:
        return None


def _receipt_key(run_id: str, gate_id: str) -> str:
    return hashlib.sha256(_encode([run_id, gate_id])).hexdigest()


def pending_qa_result(root: Path, run_id: str, inputs: dict[str, Any], digest: str, *, lint: bool = False) -> dict | None:
    """Replay a validated result if freezing changed the draft before checkpointing."""
    draft = inputs["validate_contract_data"]
    if draft.get("prototype_applicability") != "NOT_APPLICABLE":
        return None
    channel = "lint" if lint else "qa"
    gid = f"{channel}-{draft['scope_snapshot_digest']}-{draft['contract_digest']}"
    with FileHelper(root) as files:
        receipt = _existing(files, f"decisions/events/{_receipt_key(run_id, gid)}.json")
    if not receipt or channel not in receipt:
        return None
    qa = receipt[channel]
    if qa["input_digest"] != digest or not qa["result"]["valid"] or qa["result"]["outcome"] != "VALID":
        raise ValueError("Interrupted review belongs to different validation inputs.")
    # settle_review still checks the policy, draft/frozen digest and all artifacts.
    return qa["result"]


def settle_review(
    root: Path,
    run_id: str,
    binding: dict[str, Any],
    *,
    gate: dict[str, Any] | None = None,
    build_request: str = "",
    qa: dict[str, Any] | None = None,
    lint: bool = False,
) -> dict[str, str]:
    """Commit the event only after every decision and the frozen revision are durable."""
    from sdd_workflow.workflows.step.gate import compute_gate_binding_digest
    from sdd_workflow.workflows.step.validate import _load_contract_check

    dc = _load_data_contracts()
    path = dc.validate_rel_path(binding["contract_path"])
    expected = binding["contract_digest"]
    snapshot = binding["scope_snapshot_digest"]
    choice = gate["choice"] if gate else ("linted" if lint else "qa-reviewed")
    if not run_id or not snapshot or choice not in {"confirm-prototype", "approve-and-build", "qa-reviewed", "linted"}:
        raise ValueError("A current review event is required.")
    if gate and (
        gate["step_id"] != "review-prototype"
        or choice in {"qa-reviewed", "linted"}
        or binding.get("lint_status", binding.get("qa_coverage_status")) != "VERIFIED"
        or compute_gate_binding_digest(binding) != gate.get("binding_digest")
    ):
        raise ValueError("Only a prototype decision may settle a UI review.")
    build = choice == "approve-and-build" if gate else bool(build_request)
    channel = "lint" if lint else "qa"
    gid = gate["gate_id"] if gate else f"{channel}-{snapshot}-{expected}"
    key = _receipt_key(run_id, gid)
    receipt = f"decisions/events/{key}.json"
    with FileHelper(root) as files:
        files.mkdir(".sdd/locks", parents=True, exist_ok=True)
        with files.exclusive_lock(".sdd/locks/review.lock"), files.exclusive_lock(dc.artifact_lock_relpath(path)):
            raw = files.read_bytes(path)
            doc = json.loads(raw)
            proto = doc["prototype"]
            if proto["applicability"] != ("REQUIRED" if gate else "NOT_APPLICABLE"):
                raise ValueError("Review channel does not match the current contract.")
            if gate and proto["path"] != binding["prototype_path"]:
                raise ValueError("Displayed prototype differs from the reviewed file.")
            external = doc["content_digests"]
            uat = doc.get("uat") or {}
            if (
                binding.get("content_digests") != external
                or binding.get("contract_revision") != doc["revision"]
                or (uat.get("applicability") == "REQUIRED" and uat.get("path") not in external)
                or path in external
                or (gate and proto["path"] not in external)
                or any(_digest(files.read_bytes(p)) != sha for p, sha in external.items())
            ):
                raise ValueError("Reviewed artifacts changed. Repeat validation.")
            frozen = _encode({**doc, "lifecycle_state": "APPROVED"})
            event = {
                "contract_path": path,
                "run_id": run_id,
                "event_id": key,
                "choice": choice,
                "scope_snapshot_digest": snapshot,
                "draft_digest": expected,
                "build": build,
                "request": build_request,
            }
            if "review_context" in binding:
                if binding["review_context"] != _load_contract_check().review_context(root):
                    raise ValueError("Review context changed. Repeat validation.")
                event["review_context"] = binding["review_context"]
                event["proposal_digest"] = binding.get("proposal_digest", "")
                event["rule_decisions"] = binding.get("rule_decisions", [])
            journal = _existing(files, receipt)
            if journal is not None:
                if journal["event"] != event:
                    raise ValueError("A different decision already owns this review.")
            else:
                if _digest(raw) != expected or doc["lifecycle_state"] not in {"DRAFT", "IN_REVIEW"}:
                    raise ValueError("The displayed draft is stale. Review the current revision.")
                cid, rev = doc["contract_id"], doc["revision"]
                target = {
                    "object_kind": "requirement_contract",
                    "object_id": cid,
                    "contract_id": cid,
                    "version": rev,
                    "contract_revision": rev,
                    "content_digests": {path: _digest(frozen), **external},
                }
                source = {
                    "run_id": run_id,
                    "event_id": key,
                    "scope_snapshot_digest": snapshot,
                    "reference": f"run:{run_id}:review:{key}",
                    "choice": choice,
                }
                if gate:
                    source.update(
                        channel="workflow_gate",
                        trust_level="verified_human",
                        **{k: gate[k] for k in ("gate_id", "step_id", "prompt_digest", "binding_digest")},
                    )
                elif lint:
                    source.update(channel="linter", trust_level="automated", step_id="lint-stage03-coverage")
                else:
                    source.update(channel="independent_qa", trust_level="automated", step_id="qa-spec-review")
                review_path, did = _allocate_decision_target(
                    files,
                    run_id=run_id,
                    gate_id=gid,
                    decision_kind="REVIEW_APPROVAL",
                    rel_path="",
                    decision_id="",
                )
                human = {"actor_id": "user", "actor_kind": "human", "role": "owner"}
                excluded = list(doc.get("summary", {}).get("scope_excluded") or [])
                excluded.extend(
                    item["scope_id"]
                    for item in doc.get("scope_items", [])
                    if item.get("status") in {"EXCLUDED", "DEFERRED"} and item.get("scope_id") not in excluded
                )
                reviewer = ({"actor_id": "linter", "actor_kind": "script", "role": "validator"} if lint
                            else {"actor_id": "sdd-qa", "actor_kind": "agent", "role": "reviewer"})
                review = {
                    "schema_version": "1.0",
                    "decision_id": did,
                    "decision_kind": "REVIEW_APPROVAL",
                    "actor": human if gate else reviewer,
                    "target": target,
                    "source": source,
                    "verdict": "APPROVE",
                    "scope": {"included": ["ALL"], "excluded": excluded},
                    "decided_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
                records = {review_path: review}
                if build:
                    aid = f"DEC-{int(did[4:]) + 1:03d}"
                    auth_source = (
                        source
                        if gate
                        else {
                            **source,
                            "channel": "user_request",
                            "trust_level": "verified_human",
                            "reference": f"run:{run_id}:goal",
                            "step_id": "classify-goal",
                            "choice": "build",
                        }
                    )
                    records[f"decisions/{aid}.json"] = {
                        **review,
                        "decision_id": aid,
                        "decision_kind": "DELIVERY_AUTHORIZATION",
                        "actor": human,
                        "source": auth_source,
                        "prerequisites": [did],
                    }
                journal = {"event": event, "records": records}
                if qa:
                    journal[channel] = qa
                files.mkdir("decisions/events", parents=True, exist_ok=True)
                files.write_bytes(receipt, _encode(journal))
            if _digest(raw) != expected and raw != frozen:
                raise ValueError("Review replay no longer matches the contract.")
            result = {"contract_path": path, "contract_digest": _digest(frozen), "lifecycle_state": "APPROVED"}
            for rel, record in journal["records"].items():
                if rel != f"decisions/{record['decision_id']}.json" or record["source"]["event_id"] != key:
                    raise ValueError("Invalid decision receipt.")
                if record["target"]["content_digests"] != {path: _digest(frozen), **external}:
                    raise ValueError("Review replay no longer matches the approved files.")
                existing = _existing(files, rel)
                if existing is not None:
                    if existing != record:
                        raise ValueError("Conflicting decision at " + rel)
                elif raw != frozen:
                    files.write_bytes(rel, _encode(record))
                else:
                    raise ValueError("Missing committed decision at " + rel)
                if record["decision_kind"] == "REVIEW_APPROVAL":
                    result.update(decision_path=rel, decision_id=record["decision_id"])
                else:
                    result["authorization_path"] = rel
            if raw != frozen:
                files.write_bytes(path, frozen)
            if journal.get("committed") is not True:
                files.write_bytes(receipt, _encode({**journal, "committed": True}))
            return result


def authorize_reviewed(root: Path, run_id: str, inputs: dict[str, Any], request: str) -> str:
    """Bind a later explicit build request to a single unchanged, previously reviewed revision."""
    dc = _load_data_contracts()
    path = dc.validate_rel_path(inputs["contract_path"])
    review_path = dc.validate_rel_path(inputs["review_approval_path"])
    key = hashlib.sha256(_encode([run_id, "build", review_path])).hexdigest()
    with FileHelper(root) as files:
        files.mkdir(".sdd/locks", parents=True, exist_ok=True)
        with files.exclusive_lock(".sdd/locks/review.lock"), files.exclusive_lock(dc.artifact_lock_relpath(path)):
            review = json.loads(files.read_bytes(review_path))
            doc = json.loads(files.read_bytes(path))
            snapshot = review["source"].get("scope_snapshot_digest")
            if not snapshot or not request.strip() or path not in review["target"]["content_digests"]:
                return ""
            from sdd_workflow.workflows.step.validate import _load_contract_check

            if not _load_contract_check().verify_authorization(
                root, review, required_kind="REVIEW_APPROVAL", verify_digests=True
            )["valid"]:
                raise ValueError("Stale review.")
            scope = set(inputs.get("requested_scope") or [])
            if scope and scope not in ({"ALL"}, set(doc["summary"]["scope_included"])):
                return ""
            event = {
                "choice": "build",
                "run_id": run_id,
                "event_id": key,
                "request": request,
                "build": True,
                "contract_path": path,
                "review_path": review_path,
                "scope_snapshot_digest": snapshot,
            }
            return _publish_request(files, event, review["target"], "DELIVERY_AUTHORIZATION", {review_path: review})


_PACKAGE_DECISIONS = {
    "research": ("experiment_id", "work_package", "REVIEW_APPROVAL"),
    "refactor": ("package_id", "work_package", "REFACTOR_AUTHORIZATION"),
    "bug": ("bug_id", "bug_package", "FIX_AUTHORIZATION"),
}


def authorize_package(root: Path, run_id: str, inputs: dict, digest: str, snapshot: str) -> str:
    """Use explicit authority for the original standalone work package after validation."""
    branch = inputs["target_kind"]
    if inputs["effective_context"].get("outcome") != branch.upper():
        return ""
    field, kind, decision = _PACKAGE_DECISIONS[branch]
    dc = _load_data_contracts()
    path = dc.validate_rel_path(inputs["package_path"])
    key = hashlib.sha256(_encode([run_id, branch, snapshot, digest])).hexdigest()
    with FileHelper(root) as files:
        files.mkdir(".sdd/locks", parents=True, exist_ok=True)
        with files.exclusive_lock(".sdd/locks/review.lock"), files.exclusive_lock(dc.artifact_lock_relpath(path)):
            raw = files.read_bytes(path)
            if _digest(raw) != digest:
                raise ValueError("Work package changed after validation.")
            package = json.loads(raw)
            target = {
                "object_kind": kind,
                "object_id": package[field],
                "version": package.get("revision", "v1"),
                "content_digests": {path: digest},
            }
            event = {
                "choice": "build-package",
                "run_id": run_id,
                "event_id": key,
                "request": inputs["user_goal"],
                "build": True,
                "contract_path": path,
                "scope_snapshot_digest": snapshot,
                "kind": decision,
                "review_context": inputs["review_context"],
                "rule_decisions": inputs.get("rule_decisions", []),
            }
            if branch == "refactor":
                from sdd_workflow.workflows.step.validate import _load_contract_check

                target["workspace"] = _load_contract_check().authorization_workspace(root, path)
                event["scope"] = {k: package["scope"][k] for k in ("included", "excluded")}
                for rel, expected in package["content_digests"].items():
                    if _digest(files.read_bytes(dc.validate_rel_path(rel))) != expected:
                        raise ValueError(f"Reviewed input changed: {rel}")
                    target["content_digests"][rel] = expected
            return _publish_request(files, event, target, decision, {})


def _publish_request(files: FileHelper, event: dict, target: dict, kind: str, prior: dict) -> str:
    run_id, key, snapshot = event["run_id"], event["event_id"], event["scope_snapshot_digest"]
    receipt = f"decisions/events/{key}.json"
    review = next(iter(prior.values()), None)
    journal = _existing(files, receipt)
    if journal is None:
        rel, did = _allocate_decision_target(
            files,
            run_id=run_id,
            gate_id=key,
            decision_kind=kind,
            rel_path="",
            decision_id="",
        )
        source = {
            "run_id": run_id,
            "event_id": key,
            "scope_snapshot_digest": snapshot,
            "channel": "user_request",
            "trust_level": "verified_human",
            "reference": f"run:{run_id}:goal",
            "step_id": "classify-goal",
            "choice": "build",
        }
        auth = {
            "schema_version": "1.0",
            "decision_id": did,
            "decision_kind": kind,
            "actor": {"actor_id": "user", "actor_kind": "human", "role": "owner"},
            "target": target,
            "source": source,
            "verdict": "APPROVE",
            "scope": review["scope"] if review else event.get("scope", {"included": ["ALL"], "excluded": []}),
            "decided_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if review:
            auth["prerequisites"] = [review["decision_id"]]
        journal = {"event": event, "records": {**prior, rel: auth}, "committed": True}
        files.mkdir("decisions/events", parents=True, exist_ok=True)
        files.write_bytes(receipt, _encode(journal))
    if journal["event"] != event or any(journal["records"].get(k) != v for k, v in prior.items()):
        raise ValueError("Review changed during authorization.")
    (rel,) = set(journal["records"]) - set(prior)
    auth = journal["records"][rel]
    if (
        auth["target"] != target
        or rel != f"decisions/{auth['decision_id']}.json"
        or auth["source"]["event_id"] != key
    ):
        raise ValueError("Invalid request receipt.")
    existing = _existing(files, rel)
    if existing is None:
        files.write_bytes(rel, _encode(auth))
    elif existing != auth:
        raise ValueError("Conflicting decision at " + rel)
    return rel
