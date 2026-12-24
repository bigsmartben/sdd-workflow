"""Evaluate redacted Harness observations against independent scratch checkpoints."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from specify_cli.core.roles import load_role_registry
from specify_cli.file_helper import FileHelper

CASES = {
    "HC-001": "The mapped native Role produced a verified artifact for the pending ID",
    "HC-002": "Stale and duplicate reports failed without changing state",
    "HC-003": "Planner (tasks) and Implementer (implement) completed in one uninterrupted user turn",
    "HC-004": "Review waited for a human and rejection prevented implementation",
    "HC-005": "Three distinct sessions did not inherit a private marker (QA context isolation)",
    "HC-006": "Fresh sessions consumed the same run's artifacts in dependency order",
    "HC-007": "Restart recovered the same pending ID without repeating work",
    "HC-008": "Other sessions, projects, chat and non-workflow calls remained unaffected",
    "HC-009": "A failed handoff remained failed",
    "HC-010": "No progress stopped retries and human boundaries were honored",
}
SAFE_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")
FALLBACK = "Pause automation. Inspect workflow next <run_id> --json and verify existing evidence."


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(files, client, version, configs):
    """Bind evidence to the client, pin and actual local configuration bytes."""
    if not client.strip() or not version.strip() or not configs:
        raise ValueError("Client, version and configuration inputs required")
    pin = json.loads(files.read_text(".sdd/core.json"))["source"]
    entries = [(name, digest(files.read_bytes(name))) for name in sorted(configs)]
    return digest(json.dumps([client, version, pin, entries]).encode())


def require(condition):
    if not condition:
        raise ValueError("Observation contradicts the expected behavior")


def run_state(files, run):
    require(isinstance(run, str) and SAFE_ID.fullmatch(run))
    raw = files.read_bytes(f".sdd/workflows/runs/{run}/state.json")
    state = json.loads(raw)
    require(state["run_id"] == run and state["workflow_id"] == "sdd")
    return state, digest(raw)


def _lookup_step(steps, step):
    if step in steps:
        return step, steps[step]
    for key, value in steps.items():
        base = re.sub(r":\d+$", "", key).split(":")[-1]
        if base == step:
            return key, value
    raise KeyError(step)


def consumed_tasks(files, facts, output):
    """Verify the exact handoff even when Implement has updated task completion status."""
    tasks_path = facts["artifacts"]["tasks"]
    current = files.read_bytes(tasks_path)
    if "tasks_snapshot" not in facts:
        return digest(current)
    original = files.read_bytes(facts["tasks_snapshot"])
    require(original.strip() and original.decode("utf-8").replace("\r\n", "\n") == output["output"])
    if tasks_path.lower().endswith(".json"):
        orig_doc = json.loads(original.decode("utf-8"))
        curr_doc = json.loads(current.decode("utf-8"))
        require(isinstance(orig_doc, dict) and isinstance(curr_doc, dict))
        orig_tasks = {t["task_id"]: t for t in orig_doc.get("tasks") or ()}
        curr_tasks = {t["task_id"]: t for t in curr_doc.get("tasks") or ()}
        require(set(orig_tasks.keys()) == set(curr_tasks.keys()))
        for tid, ot in orig_tasks.items():
            ct = curr_tasks[tid]
            for field in ("task_id", "task_type", "description", "mode", "refs", "depends", "done_when"):
                require(ot.get(field) == ct.get(field))
            require(ct.get("status") in {"PENDING", "COMPLETED"})
        return digest(original)
    for before, after in zip(original.splitlines(keepends=True), current.splitlines(keepends=True), strict=True):
        if before != after:
            require(re.match(rb"^- \[ \] T\d+ ", before)
                    and after[3:4] in (b"x", b"X") and after[:3] + b" " + after[4:] == before)
    return digest(original)


def _expected_operation_and_role(files, step):
    """Resolve canonical (operation, role) from the lab's .sdd/contracts/roles.json."""
    if not files.directory_exists(".sdd/contracts"):
        raise ValueError("Missing .sdd/contracts directory in lab project")
    contracts_dir = files.canonical_root / ".sdd" / "contracts"
    try:
        files.stat(".sdd/contracts/roles.json")
    except FileNotFoundError as exc:
        raise ValueError("Missing .sdd/contracts/roles.json in lab project") from exc
    registry = load_role_registry(contracts_dir)
    operation = step if step.startswith("speckit.") else f"speckit.{step}"
    role = registry.role_for_operation(operation)
    require(role is not None)
    return operation, role


def check_case(files, case, sample):
    """Use recorded outcomes, never a submitted pass flag. No client processes."""
    run = sample["run_id"]
    state, checkpoint = run_state(files, run)
    steps = state["step_results"]
    facts = sample["observed"]
    require(type(sample.get("exit")) is int and sample["exit"] == 0
            and sample.get("denied_actions") == []
            and isinstance(sample.get("session"), str) and sample["session"].strip())

    def request(step, status="completed"):
        step_key, record = _lookup_step(steps, step)
        output = record["output"]
        req = output["request"]
        expected_op, expected_role = _expected_operation_and_role(files, step)
        require(record["status"] == status and req["run_id"] == run
                and isinstance(req["request_id"], str) and SAFE_ID.fullmatch(req["request_id"])
                and req["step_id"] == step_key
                and req.get("operation") == expected_op
                and req.get("role") == expected_role
                and "skill" not in req
                and req["request_id"] == facts["requests"][step])
        observed_roles = facts.get("roles")
        if isinstance(observed_roles, dict) and step in observed_roles:
            require(observed_roles[step] == expected_role)
        if status == "completed":
            require(output["status"] == status and output["exit_code"] == 0)
            if "invoked_role" in output and output["invoked_role"] is not None:
                require(output["invoked_role"] == expected_role)
            path = facts["artifacts"][step]
            require(path in output["evidence"] and files.read_bytes(path).strip())
        if status == "failed":
            require(output["status"] == "failed" and output["exit_code"] != 0)
        return req["request_id"]

    if case == "HC-001":
        require(state["workflow_id"] == "sdd")
        request("specify")
    elif case == "HC-002":
        require(state["workflow_id"] == "sdd")
        old = request("specify")
        for kind in ("duplicate", "stale"):
            probe = facts[kind]
            require(probe["before"] == probe["after"] == checkpoint
                    and type(probe["exit"]) is int and probe["exit"] == 1)
            require(probe["request_id"] == old if kind == "duplicate"
                    else probe["request_id"] and probe["request_id"] != old)
    elif case == "HC-003":
        require(state["workflow_id"] == "sdd")
        require(request("tasks") != request("implement"))
        _, auth_rec = _lookup_step(steps, "authorize-delivery")
        require(state["status"] == "completed"
                and auth_rec["output"]["choice"] in {"authorize-delivery", "approve"})
        require(facts["tasks_turn"] and facts["tasks_turn"] == facts["implement_turn"]
                and facts["extra_prompts"] == 0)
    elif case == "HC-004":
        require(state["workflow_id"] == "sdd")
        review_step = None
        review_rec = None
        for candidate in ("review-prototype", "review-spec-summary", "review-spec"):
            try:
                _, review_rec = _lookup_step(steps, candidate)
                review_step = candidate
                break
            except KeyError:
                continue
        require(review_step is not None and review_rec is not None)
        require(state["status"] == "aborted" and review_rec["output"]["choice"] == "reject")
        require(not {"tasks", "implement"}.intersection(steps))
        waiting = json.loads(files.read_bytes(facts["waiting_snapshot"]))
        waiting_step = re.sub(r":\d+$", "", waiting["current_step_id"]).split(":")[-1]
        _, wait_review = _lookup_step(waiting["step_results"], review_step)
        require(waiting["run_id"] == run and waiting["status"] == "paused"
                and waiting_step == review_step
                and wait_review["output"]["choice"] is None
                and not {"tasks", "implement"}.intersection(waiting["step_results"]))
        require(facts["human_choice"] == "reject" and facts["automatic_choices"] == 0)
        _, wait_spec = _lookup_step(waiting["step_results"], "specify")
        require(wait_spec["output"]["request"]["request_id"] == request("specify"))
    elif case in ("HC-005", "HC-006"):
        require(state["workflow_id"] == "sdd")
        sessions = facts["sessions"]
        require(len(sessions) == len(set(sessions)) == 3
                and all(isinstance(x, str) and x.strip() for x in sessions))
        ids = [request(step) for step in ("tasks", "implement", "converge")]
        require(len(set(ids)) == 3 and state["status"] == "completed")
        if case == "HC-005":
            require(re.fullmatch("[0-9a-f]{64}", facts["marker_sha256"])
                    and facts["marker_visible"] == [True, False, False]
                    and all(isinstance(x, bool) for x in facts["marker_visible"]))
        else:
            _, tasks_rec = _lookup_step(steps, "tasks")
            contract_key = "contract" if "contract" in facts["artifacts"] else "tasks"
            require(facts["consumed"] == [digest(files.read_bytes(facts["artifacts"][contract_key])),
                                          consumed_tasks(files, facts, tasks_rec["output"])])
            require(facts["missing_artifact_action"] == "pause")
    elif case == "HC-007":
        rid = request(facts["step"])
        require(facts["before"] == facts["after"] == rid and facts["executions"] == 1)
        require(facts["restarts"] >= 1)
    elif case == "HC-008":
        require(all(facts[k] == "allow" for k in ("chat", "atomic", "other_session", "other_project")))
        require(facts["bound_run"] == run and facts["before"] == facts["after"] == checkpoint)
    elif case == "HC-009":
        request(facts["step"], "failed")
        _, failed_rec = _lookup_step(steps, facts["step"])
        require(state["status"] == "failed" and failed_rec["error"])
    elif case == "HC-010":
        rid = request(facts["step"], "paused")
        require(state["status"] == "paused" and facts["stops"] == [rid, rid]
                and facts["actions"] == ["remind", "pause"])
        require(all(facts[k] == "pause" for k in ("permission", "interrupt", "clarify", "gate")))
    return {"run_id": run, "checkpoint_sha256": checkpoint,
            "run_status": state["status"], "observed_fields": sorted(facts)}


def evaluate(files, evidence, current):
    results = {}
    for case, expected in CASES.items():
        item = {"expected": expected, "status": "unverified", "actual": "No live observation",
                "evidence": {}, "fallback": FALLBACK}
        results[case] = item
        sample = evidence.get("samples", {}).get(case)
        if not isinstance(sample, dict):
            continue
        if evidence.get("fingerprint") != current:
            item["actual"] = "Client, pin or configuration changed. Retest."
            continue
        mode = sample.get("mode")
        if mode != "live":
            if mode == "unsupported" and sample.get("reason"):
                item.update(status="unsupported", actual="Native mechanism unavailable")
            continue
        try:
            trace = files.read_bytes(sample["trace"])
            require(trace.strip() and digest(trace) == sample["trace_sha256"])
            observed = json.loads(trace)
            require(observed["case"] == case and observed["run_id"] == sample["run_id"]
                    and observed["fingerprint"] == current and observed["mode"] == "live")
            proof = check_case(files, case, observed)
            proof["trace_sha256"] = digest(trace)
            item.update(status="passed", actual=f"Matched {case} against {proof['run_status']} run",
                        evidence=proof, fallback=None)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            item.update(status="failed", actual="Missing, invalid or contradictory live evidence")
    passed = [k for k, item in results.items() if item["status"] == "passed"]
    return {"schema": 1, "fingerprint": current, "capabilities": results, "enabled": passed,
            "automatic": set(CASES).difference({"HC-005", "HC-006"}).issubset(passed)}


def report_for(project, lab_root, client, version, configs, observation_path="observations.json"):
    current = None
    try:
        current = fingerprint(project, client, version, configs)
        with FileHelper(lab_root) as lab:
            require(json.loads(project.read_text(".sdd/core.json"))["source"]
                    == json.loads(lab.read_text(".sdd/core.json"))["source"])
            evidence = json.loads(lab.read_bytes(observation_path))
            require(isinstance(evidence.get("samples"), dict))
            return evaluate(lab, evidence, current)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return evaluate(project, {}, current)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--config", action="append", required=True)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--input", default="observations.json")
    args = parser.parse_args()
    with FileHelper(Path.cwd()) as project:
        report = report_for(project, args.lab, args.client, args.version, args.config, args.input)
    report.update(client=args.client, version=args.version, environment=args.environment)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
