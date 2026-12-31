"""Restricted built-in validate step running packaged contract_check.py checks."""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
from pathlib import Path
from types import ModuleType
from typing import Any

from sdd_workflow.file_helper import FileHelper, FileHelperError
from sdd_workflow.workflows.base import StepBase, StepContext, StepResult, StepStatus
from sdd_workflow.workflows.expressions import evaluate_expression

#: Static allowlist mapping check name -> allowed input keys.
ALLOWED_CHECKS: dict[str, frozenset[str]] = {
    "engineering_governance": frozenset(
        {"compare", "expected_fingerprint", "approved_decision_path", "require_approved_decision", "require_ratified", "require_present", "proposal"}
    ),
    "deliver_exit": frozenset(
        {"verification_request", "acceptance_version", "plan_review", "authorization", "deliverable", "converge", "handoff", "handoff_evidence", "repair_entry"}
    ),
    "accept_repair_exit": frozenset(
        {
            "verification_request", "acceptance_version", "plan_review",
            "prepare",
            "fix_auth",
            "fix_auth_request_id",
            "expanded_auth",
            "verify",
            "verify_evidence",
            "verify_request_id",
            "reverify",
            "reverify_evidence",
            "reverify_prompt",
            "authorization",
            "deliverable",
            "converge",
        }
    ),
    "accept_entry_readiness": frozenset(
        {"prepare", "engineering_exit_path", "engineering_exit_state"}
    ),
    "accept_exit": frozenset(
        {
            "prepare",
            "feedback_choice",
            "signoff_choice",
            "fix_auth",
            "fix_auth_request_id",
            "expanded_auth",
            "round",
            "record_signoff",
            "closeout",
            "closeout_evidence",
            "engineering_exit_state",
            "engineering_exit_path",
        }
    ),
    "task_assignment": frozenset({
        "tasks_path", "assigned_tasks", "excluded_tasks", "work_kind", "explore_dir",
        "evidence_records", "research_conclusions", "authorized_refs", "excluded_refs",
    }),
    "task_completion": frozenset({
            "acceptance_version", "plan_review",
        "tasks_path", "assigned_tasks", "excluded_tasks", "completed_tasks", "work_kind",
        "explore_dir", "product_version", "contract_id", "contract_revision",
        "evidence_records", "test_reports", "written_paths", "research_conclusions",
        "authorized_refs", "excluded_refs",
    }),
    "experiment_exit": frozenset(
        {"verification_request", "explore_dir", "tasks_path", "written_paths", "evidence_paths", "require_runnable_demo"}
    ),
    "refactor_exit": frozenset({"verification_request", "acceptance_version", "authorization", "plan_review", "closeout", "closeout_evidence", "deliverable"}),
    "stage05_review_snapshot": frozenset(
        {
            "acceptance_version",
            "tasks_path",
            "work_kind",
            "contract_path",
            "uat_path",
            "package_path",
            "authorization_ref",
            "authorized_refs",
            "excluded_refs",
            "governance_fingerprint",
        }
    ),
    "validate_stage05_review": frozenset(
        {
            "tasks_path",
            "work_kind",
            "contract_path",
            "uat_path",
            "package_path",
            "authorization_ref",
            "authorized_refs",
            "excluded_refs",
            "governance_fingerprint",
            "expected_review_snapshot",
            "qa_review_result",
            "qa_review_evidence",
            "strict",
        }
    ),
    "compute_task_assignment": frozenset(
        {
            "tasks_path",
            "work_kind",
            "authorized_refs",
            "excluded_refs",
            "excluded_tasks",
            "research_conclusions",
            "verified_research_conditions",
            "explore_dir",
            "max_batch",
            "contract_path",
            "uat_path",
            "package_path",
            "authorization_ref",
            "governance_fingerprint",
            "expected_review_snapshot",
            "qa_review_result",
            "qa_review_evidence",
            "require_qa_review",
            "require_coverage_check",
        }
    ),
    "verify_authorization": frozenset(
        {
            "required_kind",
            "require_contract",
            "contract_path",
            "review_approval_path",
            "authorization_path",
            "requested_scope",
            "expected_governance_fingerprint",
            "gate_decision",
            "expected_choices",
            "partial_choices",
            "expected_scope",
            "expected_excluded",
            "require_gate_binding",
        }
    ),
    "evaluate_cycle": frozenset(
        {
            "verification_request", "verified_exit", "experiment_exit",
            "acceptance_version",
            "primary_outcome",
            "work_kind",
            "tasks_path",
            "tasks_outcome",
            "qa_task_review_outcome",
            "qa_task_review_defect_source",
            "tasks_result",
            "qa_task_review_result",
            "qa_prereq_review_result",
            "stage05_review_data",
            "inventory_result",
            "implement_result",
            "converge_result",
            "planning_outcome",
            "implement_outcome",
            "implement_request_id",
            "resumed_implement_outcome",
            "resumed_implement_parent_request_id",
            "resumed_completed_tasks",
            "verify_outcome",
            "converge_outcome",
            "handoff_outcome",
            "converge_findings",
            "converge_gap_fingerprint",
            "assignment_outcome",
            "research_outcome",
            "refactor_outcome",
            "accept_prepare_outcome",
            "accept_present_outcome",
            "accept_feedback_outcome",
            "accept_signoff_outcome",
            "confirm_explore_choice",
            "bug_outcome",
            "bug_auth_outcome",
            "completed_tasks",
            "remaining_obligations",
            "product_version",
            "previous_product_version",
            "new_version_exit_path",
            "has_new_version_exit",
            "governance_valid",
            "expected_governance_fingerprint",
            "governance_applied",
            "requires_engineering",
            "engineering_ran",
            "stage06_ran",
            "stage07_ran",
            "accept_ran",
            "bug_ran",
        }
    ),
    "validate_contract": frozenset({
        "contract_path", "uat_path", "previous_contract_path", "strict",
        "scope_snapshot", "confirmed_requirements_gate", "author_result", "repair_result", "revise_result",
        "previous_author_result", "clarify_result", "same_confirm_gate", "author_request_id",
        "repair_active", "revise_active", "require_confirmed_requirements", "review_proposal",
    }),
    "validate_qa_coverage": frozenset({
            "acceptance_version",
        "target_kind", "contract_path", "uat_path", "package_path", "author_evidence",
        "scope_snapshot", "confirmed_requirements_gate", "effective_context", "user_goal",
        "clarification_decisions", "validate_contract_data", "qa_review_result",
        "qa_review_evidence", "require_coverage_report", "require_confirmed_gate", "strict",
    }),
    "cleanup_plan_check": frozenset({"expected_base_commit", "phase", "planned_paths"}),
    "scope_snapshot": frozenset({"effective_context", "user_goal", "clarification_decisions", "feedback", "revision", "version", "baseline"}),
}

# Current workflows consume only artifact inputs. Older definitions may still supply QA reports.
ALLOWED_CHECKS["lint_spec"] = ALLOWED_CHECKS["validate_qa_coverage"] - {
    "qa_review_result", "qa_review_evidence", "require_coverage_report", "require_confirmed_gate",
}
ALLOWED_CHECKS["lint_tasks"] = ALLOWED_CHECKS["validate_stage05_review"] - {
    "qa_review_result", "qa_review_evidence",
}

#: Checks that allow declarative Engine state persistence on pass.
_PERSIST_ALLOWED_CHECKS: frozenset[str] = frozenset(
    {"deliver_exit", "refactor_exit", "accept_repair_exit", "accept_exit"}
)

#: Fields explicitly forbidden on ``type: validate`` steps to prevent arbitrary execution.
FORBIDDEN_FIELDS: frozenset[str] = frozenset(
    {"run", "command", "cmd", "script", "shell", "eval", "exec", "path", "code", "env"}
)

_LOADER_LOCK = threading.Lock()
_LOADED_MODULE: tuple[Path, ModuleType] | None = None


def _load_contract_check() -> ModuleType:
    global _LOADED_MODULE
    from sdd_workflow.core.install import locate_core_assets

    script_dir = locate_core_assets().scripts / "python"
    script_path = script_dir / "contract_check.py"
    with _LOADER_LOCK:
        if _LOADED_MODULE is not None and _LOADED_MODULE[0] == script_path:
            return _LOADED_MODULE[1]
        spec = importlib.util.spec_from_file_location(
            "_sdd_core_contract_check", script_path
        )
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load packaged contract_check.py from {script_path}")
        module = importlib.util.module_from_spec(spec)
        added_path = str(script_dir)
        inserted = added_path not in sys.path
        if inserted:
            sys.path.insert(0, added_path)
        try:
            spec.loader.exec_module(module)
        finally:
            if inserted and added_path in sys.path:
                sys.path.remove(added_path)
        _LOADED_MODULE = (script_path, module)
        return module


def _coerce_list(value: Any, field: str) -> Any:
    if value is None or isinstance(value, list):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"'{field}' must be a list or JSON-encoded list string: {exc}") from exc
        if not isinstance(parsed, list):
            raise ValueError(f"'{field}' JSON value must be a list.")
        return parsed
    return value


def _coerce_dict(value: Any, field: str) -> Any:
    if value is None or isinstance(value, dict):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"'{field}' must be a mapping or JSON-encoded object string: {exc}") from exc
        if parsed is None or parsed == "":
            return None
        if not isinstance(parsed, dict):
            raise ValueError(f"'{field}' JSON value must be a mapping.")
        return parsed
    return value


def _coerce_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "1", "yes"}:
            return True
        if low in {"false", "0", "no", ""}:
            return False
    return default


def _dispatch_check(
    module: ModuleType,
    check_name: str,
    project_root: Path,
    resolved_inputs: dict[str, Any],
    *,
    run_id: str | None = None,
) -> dict[str, Any]:
    def _opt_str(val: Any) -> str | None:
        return val if isinstance(val, str) and val.strip() else None

    if check_name == "engineering_governance":
        compare = resolved_inputs.get("compare", False)
        if not isinstance(compare, bool):
            raise ValueError("'compare' must be a boolean.")
        expected: str | None = None
        if compare:
            raw_expected = resolved_inputs.get("expected_fingerprint")
            if not isinstance(raw_expected, str) or not module.DIGEST_RE.fullmatch(raw_expected):
                raise ValueError(
                    "Missing or invalid initial engineering governance fingerprint."
                )
            expected = raw_expected
        return module.check_engineering_governance(
            project_root,
            expected=expected,
            approved_decision_path=_opt_str(resolved_inputs.get("approved_decision_path")),
            require_ratified=_coerce_bool(resolved_inputs.get("require_ratified"), False),
            require_present=_coerce_bool(resolved_inputs.get("require_present"), False),
            proposal=_coerce_dict(resolved_inputs["proposal"], "proposal") if "proposal" in resolved_inputs else None,
            require_approved_decision=_coerce_bool(
                resolved_inputs.get("require_approved_decision"), False
            ),
        )
    if check_name == "deliver_exit":
        return module.check_deliver_exit(project_root, inputs=resolved_inputs)
    if check_name == "accept_repair_exit":
        return module.check_accept_repair_exit(project_root, inputs=resolved_inputs)
    if check_name == "accept_entry_readiness":
        return module.check_accept_entry_readiness(project_root, inputs=resolved_inputs)
    if check_name == "accept_exit":
        return module.check_accept_exit(project_root, inputs=resolved_inputs)
    if check_name in {"task_assignment", "task_completion"}:
        mode = "assignment" if check_name == "task_assignment" else "completion"
        return module.check_tasks(
            project_root,
            resolved_inputs.get("tasks_path", ""),
            mode=mode,
            acceptance_version=resolved_inputs.get("acceptance_version"),
            plan_review=_coerce_dict(resolved_inputs.get("plan_review"), "plan_review"),
            assigned_tasks=_coerce_list(resolved_inputs.get("assigned_tasks"), "assigned_tasks"),
            excluded_tasks=_coerce_list(resolved_inputs.get("excluded_tasks"), "excluded_tasks"),
            completed_tasks=_coerce_list(resolved_inputs.get("completed_tasks"), "completed_tasks"),
            work_kind=_opt_str(resolved_inputs.get("work_kind")),
            explore_dir=_opt_str(resolved_inputs.get("explore_dir")),
            product_version=_opt_str(resolved_inputs.get("product_version")),
            contract_id=_opt_str(resolved_inputs.get("contract_id")),
            contract_revision=_opt_str(resolved_inputs.get("contract_revision")),
            evidence_records=_coerce_list(resolved_inputs.get("evidence_records"), "evidence_records"),
            test_reports=_coerce_list(resolved_inputs.get("test_reports"), "test_reports"),
            written_paths=_coerce_list(resolved_inputs.get("written_paths"), "written_paths"),
            research_conclusions=_coerce_dict(
                resolved_inputs.get("research_conclusions"), "research_conclusions"
            ),
            authorized_refs=_coerce_list(resolved_inputs.get("authorized_refs"), "authorized_refs"),
            excluded_refs=_coerce_list(resolved_inputs.get("excluded_refs"), "excluded_refs"),
        )
    if check_name == "stage05_review_snapshot":
        snap_inputs = dict(resolved_inputs)
        for lk in ("authorized_refs", "excluded_refs"):
            if lk in snap_inputs:
                snap_inputs[lk] = _coerce_list(snap_inputs[lk], lk)
        return module.stage05_review_snapshot(project_root, inputs=snap_inputs)
    if check_name in {"lint_tasks", "validate_stage05_review"}:
        s5_inputs = dict(resolved_inputs)
        for lk in ("authorized_refs", "excluded_refs", "qa_review_evidence"):
            if lk in s5_inputs:
                s5_inputs[lk] = _coerce_list(s5_inputs[lk], lk)
        for dk in ("expected_review_snapshot", "qa_review_result"):
            if dk in s5_inputs:
                s5_inputs[dk] = _coerce_dict(s5_inputs[dk], dk)
        if "strict" in s5_inputs:
            s5_inputs["strict"] = _coerce_bool(s5_inputs["strict"], False)
        return module.validate_stage05_review(project_root, inputs=s5_inputs, lint=check_name == "lint_tasks")
    if check_name == "compute_task_assignment":
        raw_batch = resolved_inputs.get("max_batch")
        max_batch: int | None = None
        if raw_batch not in (None, ""):
            if isinstance(raw_batch, bool):
                raise ValueError("'max_batch' must be a positive integer.")
            max_batch = int(raw_batch)
        return module.compute_task_assignment(
            project_root,
            tasks_path=str(resolved_inputs.get("tasks_path") or ""),
            work_kind=str(resolved_inputs.get("work_kind") or "DELIVER"),
            authorized_refs=_coerce_list(resolved_inputs.get("authorized_refs"), "authorized_refs"),
            excluded_refs=_coerce_list(resolved_inputs.get("excluded_refs"), "excluded_refs"),
            excluded_tasks=_coerce_list(resolved_inputs.get("excluded_tasks"), "excluded_tasks"),
            research_conclusions=_coerce_dict(
                resolved_inputs.get("research_conclusions"), "research_conclusions"
            ),
            verified_research_conditions=_coerce_dict(
                resolved_inputs.get("verified_research_conditions"), "verified_research_conditions"
            ),
            explore_dir=_opt_str(resolved_inputs.get("explore_dir")),
            max_batch=max_batch,
            contract_path=_opt_str(resolved_inputs.get("contract_path")),
            uat_path=_opt_str(resolved_inputs.get("uat_path")),
            package_path=_opt_str(resolved_inputs.get("package_path")),
            authorization_ref=_opt_str(resolved_inputs.get("authorization_ref")),
            governance_fingerprint=_opt_str(resolved_inputs.get("governance_fingerprint")),
            expected_review_snapshot=_coerce_dict(
                resolved_inputs.get("expected_review_snapshot"), "expected_review_snapshot"
            ),
            qa_review_result=_coerce_dict(resolved_inputs.get("qa_review_result"), "qa_review_result"),
            qa_review_evidence=_coerce_list(resolved_inputs.get("qa_review_evidence"), "qa_review_evidence"),
            require_qa_review=_coerce_bool(resolved_inputs.get("require_qa_review"), False),
            require_coverage_check=_coerce_bool(resolved_inputs.get("require_coverage_check"), False),
        )
    if check_name == "verify_authorization":
        auth_inputs = dict(resolved_inputs)
        for list_key in (
            "requested_scope",
            "expected_choices",
            "partial_choices",
            "expected_scope",
            "expected_excluded",
        ):
            if list_key in auth_inputs:
                auth_inputs[list_key] = _coerce_list(auth_inputs[list_key], list_key)
        if "gate_decision" in auth_inputs:
            auth_inputs["gate_decision"] = _coerce_dict(auth_inputs["gate_decision"], "gate_decision")
        if "require_contract" in auth_inputs:
            auth_inputs["require_contract"] = _coerce_bool(auth_inputs["require_contract"], True)
        if "require_gate_binding" in auth_inputs:
            auth_inputs["require_gate_binding"] = _coerce_bool(
                auth_inputs["require_gate_binding"], False
            )
        return module.verify_authorization_check(project_root, inputs=auth_inputs, run_id=run_id)
    if check_name == "evaluate_cycle":
        eval_inputs = dict(resolved_inputs, run_id=run_id)
        for list_key in (
            "completed_tasks",
            "resumed_completed_tasks",
            "remaining_obligations",
            "converge_findings",
        ):
            if list_key in eval_inputs:
                eval_inputs[list_key] = _coerce_list(eval_inputs[list_key], list_key)
        for bool_key in (
            "governance_valid",
            "requires_engineering",
            "engineering_ran",
            "stage06_ran",
            "stage07_ran",
            "accept_ran",
            "bug_ran",
        ):
            if bool_key in eval_inputs:
                eval_inputs[bool_key] = _coerce_bool(eval_inputs[bool_key], True)
        for bool_key in ("governance_applied", "has_new_version_exit"):
            if bool_key in eval_inputs:
                eval_inputs[bool_key] = _coerce_bool(eval_inputs[bool_key], False)
        for dict_key in (
            "verified_exit",
            "experiment_exit",
            "tasks_result",
            "qa_task_review_result",
            "qa_prereq_review_result",
            "stage05_review_data",
            "inventory_result",
            "implement_result",
            "converge_result",
        ):
            if dict_key in eval_inputs:
                eval_inputs[dict_key] = _coerce_dict(eval_inputs[dict_key], dict_key)
        return module.evaluate_cycle_state(project_root, inputs=eval_inputs)
    if check_name == "validate_contract":
        vc_inputs = dict(resolved_inputs)
        for bool_key in ("strict", "require_confirmed_requirements", "same_confirm_gate", "repair_active", "revise_active"):
            if bool_key in vc_inputs:
                vc_inputs[bool_key] = _coerce_bool(vc_inputs[bool_key], False)
        for dict_key in ("scope_snapshot", "confirmed_requirements_gate", "author_result", "repair_result", "revise_result", "previous_author_result", "clarify_result"):
            if dict_key in vc_inputs:
                vc_inputs[dict_key] = _coerce_dict(vc_inputs[dict_key], dict_key)
        result = module.validate_contract_check(project_root, inputs=vc_inputs, run_id=run_id)
        if "scope_snapshot" in vc_inputs:
            result["author_request_id"] = vc_inputs.get("author_request_id")
            result["scope_snapshot_digest"] = module.scope_digest(vc_inputs["scope_snapshot"])
            if "review_proposal" in vc_inputs:
                result["review_context"] = module.review_context(project_root)
                proposal = _coerce_dict(vc_inputs["review_proposal"], "review_proposal") or {}
                if proposal.get("outcome") == "PROPOSAL_READY":
                    result["proposal_digest"] = module.governance_digest(proposal["candidate"])
        return result
    if check_name in {"lint_spec", "validate_qa_coverage"}:
        qa_inputs = dict(resolved_inputs)
        for bool_key, default_val in (
            ("strict", False),
            ("require_coverage_report", True),
            ("require_confirmed_gate", False),
        ):
            if bool_key in qa_inputs:
                qa_inputs[bool_key] = _coerce_bool(qa_inputs[bool_key], default_val)
        for dict_key in (
            "scope_snapshot",
            "confirmed_requirements_gate",
            "effective_context",
            "validate_contract_data",
            "qa_review_result",
        ):
            if dict_key in qa_inputs:
                qa_inputs[dict_key] = _coerce_dict(qa_inputs[dict_key], dict_key)
        for list_key in (
            "qa_review_evidence",
            "author_evidence",
            "clarification_decisions",
        ):
            if list_key in qa_inputs:
                qa_inputs[list_key] = _coerce_list(qa_inputs[list_key], list_key)
        result = module.validate_qa_coverage(project_root, inputs=qa_inputs, run_id=run_id, lint=check_name == "lint_spec")
        if result.get("outcome") == "VALID" and qa_inputs.get("target_kind") in {"research", "refactor", "bug"}:
            result["review_context"] = module.review_context(project_root)
        return result
    if check_name == "cleanup_plan_check":
        cp_inputs = dict(resolved_inputs)
        if "planned_paths" in cp_inputs:
            cp_inputs["planned_paths"] = _coerce_list(cp_inputs["planned_paths"], "planned_paths")
        return module.cleanup_plan_check(project_root, inputs=cp_inputs)
    if check_name == "experiment_exit":
        exp_inputs = dict(resolved_inputs, run_id=run_id)
        for key in ("written_paths", "evidence_paths"):
            if key in exp_inputs:
                exp_inputs[key] = _coerce_list(exp_inputs[key], key)
        return module.check_experiment_exit(project_root, inputs=exp_inputs)
    if check_name == "refactor_exit":
        return module.check_refactor_exit(project_root, inputs=resolved_inputs)
    if check_name == "scope_snapshot":
        ctx = _coerce_dict(resolved_inputs.get("effective_context"), "effective_context") or {}
        goal = str(resolved_inputs.get("user_goal") or "").strip()
        clars = _coerce_list(resolved_inputs.get("clarification_decisions"), "clarification_decisions") or []
        if resolved_inputs.get("version") == 1:
            feedback = _coerce_list(resolved_inputs.get("feedback"), "feedback") or []
            revision = _coerce_dict(resolved_inputs.get("revision"), "revision") or {}
            if feedback and revision:
                ctx = {**ctx, **{k: revision[k] for k in (
                    "scope_included", "scope_excluded", "scope_items", "delivery_obligations", "requirement_types", "matched_domains", "assumptions",
                ) if k in revision}}
            baseline = _coerce_dict(resolved_inputs.get("baseline"), "baseline") or {}
            snapshot = {"version": 1, "baseline": baseline, "goal": goal, "context": ctx, "clarifications": clars, "feedback": feedback}
            return {"valid": True, "violations": [], "snapshot": snapshot, "scope_snapshot_digest": module.scope_digest(snapshot)}
        return {"valid": True, "violations": [], "scope_snapshot_digest": module._compute_effective_context_digest(ctx, user_goal=goal, clarification_decisions=clars)}
    raise ValueError(f"Unknown validate check {check_name!r}.")


_STAGE05_07_DRIFT_STEPS = frozenset({
    "tasks",
    "tasks-remediate",
    "implement",
    "derive-prerequisites",
    "investigate-gap",
    "resume-implement",
    "converge",
    "evaluate-experiment",
})


def _base_step_id(step_id: Any) -> str:
    if not isinstance(step_id, str) or not step_id:
        return ""
    parts = step_id.split(":")
    if len(parts) >= 3 and parts[-1].isdigit():
        return parts[-2]
    return parts[-1]


def recheck_resume_guards(state: Any, *, settling: bool) -> None:
    """Recheck the last admitted snapshot before consuming a durable handoff."""
    from ...handoff import pending_request

    guard = next((
        output for entry in reversed(state.step_results.values())
        if isinstance((output := entry.get("output")), dict)
        and output.get("check") == "engineering_governance" and output.get("resume_guard")
    ), None)
    if guard is None:
        # Older bundled runs predate admission. Never let a seed inherit their downstream requests.
        start = state.step_results.get("check-governance-start", {}).get("output", {})
        if state.workflow_id != "sdd" or not start.get("valid") or start.get("check") != "engineering_governance":
            return
        guard = start

    pending = pending_request(state, allow_orphaned_running=True) or {}
    if _base_step_id(state.current_step_id) == "upstream-reentry-gate" and not pending:
        return
    previous = guard["data"]
    cc = _load_contract_check()
    live = cc.check_engineering_governance(
        state.project_root, expected=previous["fingerprint"],
        require_ratified=previous.get("status") != "UNRATIFIED",
    )
    applying = pending.get("operation") == "sdd.govern" and pending.get("mode") == "APPLY"
    if applying:
        ref = pending.get("authorization")
        try:
            norm_ref = cc.validate_rel_path(ref)
            decision = cc.load_strict_json(cc.checked_regular_file(state.project_root, norm_ref))
            errors = cc.governance_approval_errors(state.project_root, decision, norm_ref)
            if errors:
                raise ValueError(errors[0]["message"])
            candidate = json.loads(pending["args"])["proposal"]["candidate"]
            if (decision["target"]["baseline_fingerprint"] != previous["fingerprint"]
                    or decision["target"]["governance_digest"] != cc.governance_digest(candidate)):
                raise ValueError("Restore the approval matching the pending proposal and baseline.")
        except (OSError, TypeError, KeyError, ValueError) as exc:
            raise ValueError(f"REPAIR_GOVERNANCE at {ref}: {exc}") from exc
    if live["valid"]:
        return
    # Allow an in-flight Stage 05-07 request to settle on a valid ratified drift so the workflow routes upstream.
    if (
        settling
        and _base_step_id(pending.get("step_id")) in _STAGE05_07_DRIFT_STEPS
        and live.get("status") == "RATIFIED"
        and {v.get("code") for v in live.get("violations") or ()} == {"GOVERNANCE_BASELINE_CHANGED"}
    ):
        return
    # A retry may find that the approved APPLY already landed before interruption.
    if applying:
        applied = cc.check_engineering_governance(
            state.project_root, approved_decision_path=pending.get("authorization"), require_approved_decision=True,
        )
        if applied["usable"]:
            return
    violation = live["violations"][0]
    raise ValueError(f"{live['next_action']} at {violation['path']}: {violation['message']}")


class ValidateStep(StepBase):
    """Execute one allowlisted read-only deterministic contract check."""

    type_key = "validate"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        step_id = config.get("id", "?")
        prefix = f"Validate step {step_id!r}: "

        forbidden = sorted(FORBIDDEN_FIELDS.intersection(config))
        if forbidden:
            errors.append(
                prefix
                + f"forbidden field(s) {forbidden}; 'validate' only runs allowlisted read-only checks."
            )

        check_name = config.get("check")
        if not isinstance(check_name, str) or not check_name.strip():
            errors.append(prefix + "missing required string field 'check'.")
            return errors
        if "{{" in check_name or "}}" in check_name:
            errors.append(
                prefix
                + "'check' must be a static allowlisted check name; expressions are forbidden."
            )
            return errors
        allowed_keys = ALLOWED_CHECKS.get(check_name)
        if allowed_keys is None:
            errors.append(
                prefix
                + f"unknown check {check_name!r}. Allowed: {', '.join(sorted(ALLOWED_CHECKS))}."
            )
            return errors

        if "inputs" in config:
            inputs = config["inputs"]
            if not isinstance(inputs, dict):
                errors.append(prefix + "'inputs' must be a mapping.")
            else:
                unknown_keys = sorted(
                    k for k in inputs if not isinstance(k, str) or k not in allowed_keys
                )
                if unknown_keys:
                    errors.append(
                        prefix
                        + f"unknown input key(s) {unknown_keys!r} for check {check_name!r}."
                    )
        if "persist" in config:
            persist = config["persist"]
            if check_name == "verify_authorization" and persist == {"review": "existing"}:
                if config["inputs"].get("required_kind") != "DELIVERY_AUTHORIZATION":
                    errors.append(prefix + "A build request requires delivery authorization.")
            elif check_name in {"lint_spec", "validate_qa_coverage"} and persist == {"review": "package"}:
                if config["inputs"].get("target_kind") not in {"bug", "research", "refactor"}:
                    errors.append(prefix + "Package approval requires a standalone work package.")
            elif check_name in {"lint_spec", "validate_qa_coverage"} and persist == {"review": "non_ui"}:
                if "scope_snapshot" not in config.get("inputs", {}):
                    errors.append(prefix + "Review settlement requires a scope snapshot.")
            elif check_name not in _PERSIST_ALLOWED_CHECKS:
                errors.append(
                    prefix + f"'persist' is only supported on {sorted(_PERSIST_ALLOWED_CHECKS)}."
                )
            elif not isinstance(persist, dict) or not isinstance(persist.get("state_path"), str) or not persist["state_path"].strip():
                errors.append(prefix + "'persist' must be a mapping with non-empty string 'state_path'.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        errors = self.validate(config)
        check_name = config.get("check") if isinstance(config.get("check"), str) else ""
        if errors:
            return StepResult(
                status=StepStatus.FAILED,
                output={
                    "valid": False,
                    "check": check_name,
                    "data": None,
                    "violations": [
                        {"code": "INVALID_VALIDATE_CONFIG", "path": check_name, "message": msg}
                        for msg in errors
                    ],
                },
                error="; ".join(errors),
            )

        resolved_inputs: dict[str, Any] = {}
        raw_inputs = config.get("inputs") or {}
        for key, value in raw_inputs.items():
            try:
                resolved_inputs[key] = (
                    evaluate_expression(value, context)
                    if isinstance(value, str) and "{{" in value
                    else value
                )
            except ValueError as exc:
                msg = f"Validate step {config.get('id', '?')!r}: input {key!r}: {exc}"
                return StepResult(
                    status=StepStatus.FAILED,
                    output={
                        "valid": False,
                        "check": check_name,
                        "data": None,
                        "violations": [
                            {"code": "INVALID_VALIDATE_INPUT", "path": key, "message": msg}
                        ],
                    },
                    error=msg,
                )

        try:
            with FileHelper(Path(context.project_root or ".")) as files:
                project_root = files.canonical_root
            module = _load_contract_check()
            payload = None
            if check_name in {"lint_spec", "validate_qa_coverage"} and config.get("persist") == {"review": "non_ui"}:
                from sdd_workflow.core.review import pending_qa_result

                qa_digest = module.scope_digest(resolved_inputs)
                payload = pending_qa_result(project_root, context.run_id, resolved_inputs, qa_digest, lint=check_name == "lint_spec")
            if payload is None:
                payload = _dispatch_check(
                    module,
                    check_name,
                    project_root,
                    resolved_inputs,
                    run_id=context.run_id or None,
                )
        except (FileHelperError, OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            msg = f"Validate step {config.get('id', '?')!r} ({check_name}) failed: {exc}"
            return StepResult(
                status=StepStatus.FAILED,
                output={
                    "valid": False,
                    "check": check_name,
                    "data": None,
                    "violations": [
                        {"code": "VALIDATION_ERROR", "path": check_name, "message": str(exc)}
                    ],
                },
                error=msg,
            )

        violations = list(payload.get("violations") or [])
        if payload.get("valid") is True:
            persisted: dict[str, Any] = {}
            persist_cfg = config.get("persist")
            if check_name == "verify_authorization" and persist_cfg == {"review": "existing"}:
                from sdd_workflow.core.review import authorize_reviewed

                if (payload.get("outcome") == "NEEDS_AUTHORIZATION" and context.inputs.get("delivery_intent") == "build"
                        and resolved_inputs.get("review_approval_path") and not resolved_inputs.get("authorization_path")):
                    try:
                        auth = authorize_reviewed(project_root, context.run_id, resolved_inputs, context.inputs["goal"])
                        if auth:
                            payload = _dispatch_check(module, check_name, project_root,
                                                      {**resolved_inputs, "authorization_path": auth}, run_id=context.run_id)
                    except (FileHelperError, ValueError, OSError, KeyError, TypeError) as exc:
                        return StepResult(status=StepStatus.FAILED, error=f"Build authorization failed: {exc}")
                if payload.get("outcome") == "AUTHORIZED":
                    payload.update(authorization_path=payload["authorization_ref"], authorized_refs=payload["included"],
                                   excluded_refs=payload["excluded"])
            elif check_name in {"lint_spec", "validate_qa_coverage"} and persist_cfg == {"review": "package"}:
                from sdd_workflow.core.review import authorize_package

                if payload.get("outcome") == "VALID" and context.inputs.get("delivery_intent") == "build":
                    try:
                        args = dict(resolved_inputs)
                        args["effective_context"] = _coerce_dict(args["effective_context"], "effective_context")
                        snapshot = module._compute_effective_context_digest(
                            args["effective_context"], user_goal=args["user_goal"],
                            clarification_decisions=_coerce_list(args["clarification_decisions"], "clarification_decisions"),
                        )
                        args["rule_decisions"] = payload.get("rule_decisions", [])
                        args["review_context"] = payload["review_context"]
                        ref = authorize_package(project_root, context.run_id, args, payload["target_digest"], snapshot)
                        if ref:
                            persisted["decision_path"] = ref
                    except (FileHelperError, ValueError, OSError, KeyError, TypeError) as exc:
                        return StepResult(status=StepStatus.FAILED, error=f"Package authorization failed: {exc}")
            elif check_name in {"lint_spec", "validate_qa_coverage"} and persist_cfg == {"review": "non_ui"}:
                from sdd_workflow.core.review import settle_review

                draft = resolved_inputs["validate_contract_data"]
                if payload.get("outcome") == "VALID" and draft.get("prototype_applicability") == "NOT_APPLICABLE":
                    try:
                        persisted = settle_review(
                            project_root, context.run_id, {**draft, "rule_decisions": payload.get("rule_decisions", [])},
                            qa={"input_digest": qa_digest, "result": payload}, lint=check_name == "lint_spec",
                            build_request=context.inputs["goal"] if context.inputs.get("delivery_intent") == "build" else "",
                        )
                    except (FileHelperError, ValueError, OSError, KeyError) as exc:
                        return StepResult(status=StepStatus.FAILED, error=f"Review settlement failed: {exc}")
            elif isinstance(persist_cfg, dict):
                from sdd_workflow.core.data_contracts import write_scenario_state

                state_path_raw = persist_cfg["state_path"]
                state_path = str(
                    evaluate_expression(state_path_raw, context)
                    if "{{" in state_path_raw
                    else state_path_raw
                ).strip()
                scenario = str(persist_cfg.get("scenario") or "sdd")
                out_outcome = str(
                    persist_cfg.get("outcome")
                    or payload.get("outcome")
                    or (resolved_inputs.get("converge") or {}).get("outcome")
                    or "READY_FOR_ACCEPTANCE"
                )
                product_version = str(
                    (
                        evaluate_expression(persist_cfg["product_version"], context)
                        if isinstance(persist_cfg.get("product_version"), str) and "{{" in persist_cfg["product_version"]
                        else persist_cfg.get("product_version")
                    )
                    or payload.get("product_version")
                    or (resolved_inputs.get("converge") or {}).get("product_version")
                    or "v0.1.0"
                )
                hds = str(persist_cfg.get("human_decision_state") or payload.get("human_decision_state") or "PENDING")
                raw_state_payload = persist_cfg.get("payload")
                if isinstance(raw_state_payload, str) and "{{" in raw_state_payload:
                    raw_state_payload = evaluate_expression(raw_state_payload, context)
                if not isinstance(raw_state_payload, dict) and isinstance(payload.get("state_payload"), dict):
                    raw_state_payload = payload["state_payload"]
                if "verification_request" in resolved_inputs:
                    occurrence = resolved_inputs["verification_request"]
                    if not occurrence or not isinstance(raw_state_payload, dict):
                        return StepResult(status=StepStatus.FAILED, error="Missing current verified exit or request identity.")
                    raw_state_payload = dict(raw_state_payload, verification_request=occurrence, run_id=context.run_id)
                write_res = write_scenario_state(
                    project_root,
                    rel_path=state_path,
                    scenario=scenario,
                    outcome=out_outcome,
                    product_version=product_version,
                    human_decision_state=hds,
                    payload=raw_state_payload if isinstance(raw_state_payload, dict) else None,
                )
                if not write_res.get("valid"):
                    wviols = write_res.get("violations") or []
                    wmsg = f"{wviols[0].get('code')}: {wviols[0].get('message')}" if wviols else "write_scenario_state failed"
                    return StepResult(
                        status=StepStatus.FAILED,
                        output={"valid": False, "check": check_name, "data": payload, "violations": wviols},
                        error=f"Validate step {config.get('id', '?')!r} persist failed: {wmsg}",
                    )
                persisted = {"state_path": write_res["path"], "state_digest": write_res["digest"]}
            out_dict: dict[str, Any] = {
                "valid": True,
                "check": check_name,
                "data": payload,
                "violations": [],
            }
            if check_name == "engineering_governance" and any(
                resolved_inputs.get(key) is True for key in ("require_present", "require_ratified", "require_approved_decision")
            ):
                out_dict["resume_guard"] = True
            if persisted:
                out_dict["persisted"] = persisted
            return StepResult(status=StepStatus.COMPLETED, output=out_dict)
        summary = (
            f"{violations[0].get('code')}: {violations[0].get('message')}"
            if violations
            else "validation returned invalid"
        )
        return StepResult(
            status=StepStatus.FAILED,
            output={
                "valid": False,
                "check": check_name,
                "data": payload,
                "violations": violations,
            },
            error=f"Validate step {config.get('id', '?')!r} ({check_name}) failed: {summary}",
        )
