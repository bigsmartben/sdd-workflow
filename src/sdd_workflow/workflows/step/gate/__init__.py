"""Gate step — human review gate."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from sdd_workflow.file_helper import FileHelper, FileHelperError
from sdd_workflow.workflows.base import StepBase, StepContext, StepResult, StepStatus
from sdd_workflow.workflows.expressions import evaluate_expression

DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ALLOWED_PERSIST_KINDS = frozenset(
    {"settle_review", "freeze_contract", "parse_scope_selection", "record_decision", "record_uat_round"}
)
_SCOPE_ID_RE = re.compile(r"\b(?:ALL|(?:SCOPE|OBL|FR|SC|UAT|F|EXP|REF)-[0-9]+|US[0-9]+)\b")


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize *value* into canonical UTF-8 JSON bytes."""
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")


def compute_gate_binding_digest(binding: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 digest over a gate binding object."""
    return "sha256:" + hashlib.sha256(canonical_json_bytes(binding)).hexdigest()

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")
_REJECT_CHOICES = {"reject", "abort"}
GATE_STATE_KEY = "__gate_state__"

__all__ = [
    "DIGEST_RE",
    "GATE_STATE_KEY",
    "GateResponse",
    "GateStep",
    "canonical_json_bytes",
    "compute_gate_binding_digest",
    "compute_gate_prompt_digest",
    "resolve_choice",
]


@dataclass(frozen=True)
class GateResponse:
    gate_id: str
    choice: str


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return str(value)


def _resolve_binding(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return _json_safe(evaluate_expression(value, context))
    if isinstance(value, dict):
        return {str(k): _resolve_binding(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_binding(item, context) for item in value]
    return _json_safe(value)


def compute_gate_prompt_digest(
    *,
    step_id: str,
    message: Any,
    options: list[str],
    show_file: str | None = None,
    binding: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 digest of the displayed gate prompt and binding."""
    payload: dict[str, Any] = {
        "step_id": step_id,
        "message": message,
        "options": list(options),
    }
    if show_file is not None:
        payload["show_file"] = show_file
    if binding is not None:
        payload["binding"] = binding
    encoded = canonical_json_bytes(payload)
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


_LEADING_TOKEN_RE = re.compile(r"[\s:,;]+")
_EXCL_CLAUSE_RE = re.compile(r"\b(?:exclud(?:e|ing)|defer(?:red)?)\b", re.IGNORECASE)


def _choice_matches(choice: str, patterns: Any) -> bool:
    if patterns is None:
        return True
    if not isinstance(patterns, list) or not patterns:
        return False
    low = choice.strip().lower()
    token = _LEADING_TOKEN_RE.split(low, maxsplit=1)[0] if low else ""
    for raw in patterns:
        pat = str(raw).strip().lower()
        if low == pat or token == pat:
            return True
    return False


def _extract_choice_scope(choice: str) -> tuple[list[str], list[str]]:
    stripped = choice.strip()
    token = _LEADING_TOKEN_RE.split(stripped, maxsplit=1)[0].lower() if stripped else ""
    remainder = stripped[len(token):].strip() if token else ""
    parts = _EXCL_CLAUSE_RE.split(remainder, maxsplit=1)
    inc_text, exc_text = parts[0], parts[1] if len(parts) > 1 else ""
    included = list(dict.fromkeys(_SCOPE_ID_RE.findall(inc_text)))
    excluded = list(dict.fromkeys(_SCOPE_ID_RE.findall(exc_text)))
    return included, excluded


def _eval_value(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return _json_safe(evaluate_expression(value, context))
    if isinstance(value, dict):
        return {str(k): _eval_value(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [_eval_value(item, context) for item in value]
    return value


def _collect_target_ids(files: FileHelper, doc: dict[str, Any]) -> set[str]:
    known: set[str] = {"ALL"}
    for item in doc.get("scope_items") or ():
        if isinstance(item, dict) and isinstance(item.get("scope_id"), str):
            known.add(item["scope_id"])
    for item in doc.get("delivery_obligations") or ():
        if isinstance(item, dict) and isinstance(item.get("obligation_id"), str):
            known.add(item["obligation_id"])
    for item in doc.get("requirements") or ():
        if isinstance(item, dict) and isinstance(item.get("req_id"), str):
            known.add(item["req_id"])
    for item in doc.get("success_criteria") or ():
        if isinstance(item, dict) and isinstance(item.get("sc_id"), str):
            known.add(item["sc_id"])
    for item in doc.get("stories") or ():
        if isinstance(item, dict) and isinstance(item.get("story_id"), str):
            known.add(item["story_id"])
    for item in doc.get("findings") or ():
        if isinstance(item, dict) and isinstance(item.get("finding_id"), str):
            known.add(item["finding_id"])
    uat = doc.get("uat")
    if isinstance(uat, dict) and isinstance(uat.get("path"), str) and uat["path"].endswith(".json"):
        try:
            udoc = json.loads(files.read_bytes(uat["path"]).decode("utf-8"))
        except (FileNotFoundError, FileHelperError, OSError, ValueError):
            udoc = None
        if isinstance(udoc, dict):
            for sc in udoc.get("scenarios") or ():
                if isinstance(sc, dict) and isinstance(sc.get("uat_id"), str):
                    known.add(sc["uat_id"])
    return known


def _execute_freeze_contract(
    action: dict[str, Any], project_root: Path, context: StepContext, decision_entry: dict[str, Any],
) -> dict[str, Any]:
    raw_path = str(_eval_value(action.get("path") or "", context) or "").strip()
    target_state = str(_eval_value(action.get("target_state") or "APPROVED", context) or "APPROVED").strip()
    if not raw_path or target_state not in ("APPROVED", "ABANDONED"):
        raise ValueError(f"Invalid freeze_contract action: path={raw_path!r}, target_state={target_state!r}")
    norm = Path(raw_path).as_posix()
    lock_rel = ".sdd/locks/artifact-" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24] + ".lock"
    with FileHelper(project_root) as files:
        files.mkdir(Path(lock_rel).parent, parents=True, exist_ok=True)
        with files.exclusive_lock(lock_rel):
            raw_bytes = files.read_bytes(norm)
            doc = json.loads(raw_bytes.decode("utf-8"))
            if not isinstance(doc, dict):
                raise ValueError(f"Contract {norm!r} must be a JSON object.")
            binding = decision_entry.get("binding") or {}
            draft = context.steps.get("validate-draft-contract", {}).get("output", {}).get("data", {})
            expected = binding.get("contract_digest") or draft.get("contract_digest")
            if binding.get("contract_path", norm) != norm:
                raise ValueError("The review is bound to a different contract.")
            if doc.get("lifecycle_state") != target_state and (target_state == "APPROVED" or expected):
                if "sha256:" + hashlib.sha256(raw_bytes).hexdigest() != expected:
                    raise ValueError("The draft no longer matches the reviewed snapshot. Repeat independent QA.")
            digests = doc.get("content_digests") or {}
            if not isinstance(digests, dict):
                raise ValueError(f"Contract {norm!r} content_digests must be an object.")
            if target_state == "APPROVED":
                for ext_path, expected_sha in digests.items():
                    if ext_path == norm:
                        raise ValueError(f"Self-referential digest forbidden in {norm!r}.")
                    live_sha = "sha256:" + hashlib.sha256(files.read_bytes(ext_path)).hexdigest()
                    if live_sha != expected_sha:
                        raise ValueError(
                            f"External artifact digest drift for {ext_path!r}: expected {expected_sha}, got {live_sha}."
                        )
            cur_state = doc.get("lifecycle_state")
            if cur_state == target_state:
                digest = "sha256:" + hashlib.sha256(raw_bytes).hexdigest()
                return {"contract_path": norm, "lifecycle_state": target_state, "contract_digest": digest, "idempotent": True}
            if cur_state not in ("DRAFT", "IN_REVIEW"):
                raise ValueError(f"Cannot transition {norm!r} from {cur_state!r} to {target_state!r}.")
            doc["lifecycle_state"] = target_state
            encoded = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            files.write_bytes(norm, encoded, mode=0o644)
            digest = "sha256:" + hashlib.sha256(encoded).hexdigest()
            return {"contract_path": norm, "lifecycle_state": target_state, "contract_digest": digest, "gate_id": decision_entry.get("gate_id")}


def _execute_parse_scope(
    action: dict[str, Any], project_root: Path, context: StepContext, choice: str,
) -> dict[str, Any]:
    raw_path = str(_eval_value(action.get("contract_path") or action.get("package_path") or "", context) or "").strip()
    if not raw_path:
        raise ValueError("parse_scope_selection requires contract_path or package_path.")
    with FileHelper(project_root) as files:
        doc = json.loads(files.read_bytes(raw_path).decode("utf-8"))
        if not isinstance(doc, dict):
            raise ValueError(f"Target artifact {raw_path!r} must be a JSON object.")
        known = _collect_target_ids(files, doc)
    text = choice.strip()
    excl_part = ""
    incl_part = text
    m_excl = re.search(r"\b(?:exclud(?:e|ing)|exclude)\b\s*[:=]?\s*(.*)$", text, re.IGNORECASE)
    if m_excl:
        incl_part = text[: m_excl.start()]
        excl_part = m_excl.group(1)
    included = list(dict.fromkeys(_SCOPE_ID_RE.findall(incl_part)))
    excluded = list(dict.fromkeys(_SCOPE_ID_RE.findall(excl_part)))
    if not included:
        raise ValueError(f"No valid scope IDs found in choice {choice!r}.")
    unknown = [tok for tok in included + excluded if tok not in known]
    if unknown:
        raise ValueError(f"Unknown scope ID(s) {unknown!r} not present in {raw_path!r}.")
    overlap = sorted(set(included) & set(excluded))
    if overlap:
        raise ValueError(f"Conflicting scope ID(s) in both included and excluded: {overlap!r}.")
    return {"included": included, "excluded": excluded, "summary": f"included={included}, excluded={excluded}"}


def _execute_record_uat_round(
    action: dict[str, Any], project_root: Path, context: StepContext, choice: str, decision_entry: dict[str, Any],
) -> dict[str, Any]:
    from datetime import datetime, timezone

    raw_path = str(_eval_value(action.get("path") or "", context) or "").strip()
    contract_id = str(_eval_value(action.get("contract_id") or "", context) or "").strip()
    contract_revision = str(_eval_value(action.get("contract_revision") or "v1", context) or "v1").strip()
    product_version = str(_eval_value(action.get("product_version") or "v0.1.0", context) or "v0.1.0").strip()
    uat_path = str(_eval_value(action.get("uat_path") or "", context) or "").strip()
    if not raw_path or not contract_id:
        raise ValueError("record_uat_round requires path and contract_id.")
    norm = Path(raw_path).as_posix()
    lock_rel = ".sdd/locks/artifact-" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24] + ".lock"
    with FileHelper(project_root) as files:
        files.mkdir(Path(lock_rel).parent, parents=True, exist_ok=True)
        with files.exclusive_lock(lock_rel):
            try:
                ledger = json.loads(files.read_bytes(norm).decode("utf-8"))
            except FileNotFoundError:
                ledger = {"schema_version": "1.0", "artifact": "acceptance-ledger", "contract_id": contract_id, "rounds": []}
            from sdd_workflow.workflows.step.validate import _load_contract_check

            cc = _load_contract_check()
            if ledger.get("contract_id") != contract_id or ledger.get("artifact") != "acceptance-ledger":
                raise ValueError("Acceptance ledger belongs to another contract.")
            rounds = list(ledger.get("rounds") or [])
            gid = str(decision_entry.get("gate_id") or "")
            token, selected, omitted, gran = cc.uat_response(choice)
            scope = (decision_entry.get("binding") or {}).get("acceptance", action)
            if scope is not action:
                expected = (scope["contract_id"], scope["contract_revision"], scope["product_version"],
                            scope["acceptance_path"], scope["uat_path"])
                if (contract_id, contract_revision, product_version, norm, uat_path) != expected:
                    raise ValueError("UAT target differs from the reviewed product.")
                for path, digest in scope["reviewed_inputs"].items():
                    if "sha256:" + hashlib.sha256(files.read_bytes(path)).hexdigest() != digest:
                        raise ValueError("Acceptance baseline changed. Review the current product.")
            scenarios = json.loads(files.read_bytes(uat_path))["scenarios"] if uat_path else []
            uat_ids = [s["uat_id"] for s in scenarios]
            if bad := (set(selected) | set(omitted)) - set(uat_ids):
                raise ValueError(f"Unknown UAT scenario ID(s) {sorted(bad)!r} in choice {choice!r}.")
            contract = json.loads(files.read_bytes(scope["contract_path"])) if scope.get("contract_path") else None
            allowed = cc.authorized_uats(scenarios, scope.get("included", ["ALL"]), scope.get("excluded", []), contract)
            active = (set(selected) if selected else allowed) - set(omitted)
            status = {"pass-batch": "FEEDBACK_PASSED", "confirm-and-signoff": "FEEDBACK_PASSED",
                      "report-deviations": "DEVIATION"}.get(token)
            if status and (not active or active - allowed or gran == "RELEASE" and (
                    scope.get("excluded") or len(allowed) != len(uat_ids))):
                raise ValueError("OUT_OF_AUTHORIZED_SCOPE: select scenarios from the current engineering exit.")
            result = {"acceptance_path": norm, "feedback_choice": choice, "choice_token": token}
            for existing in rounds:
                if gid and existing.get("gate_id") == gid:
                    if (existing["feedback_choice"] != choice or existing["product_version"] != product_version
                            or existing["contract_revision"] != contract_revision or existing != rounds[-1]):
                        raise ValueError("A different or superseded round owns this gate.")
                    return {**result, "round_id": existing["round_id"], "idempotent": True,
                            "ledger_digest": "sha256:" + hashlib.sha256(files.read_bytes(norm)).hexdigest()}
            progress = {
                p["uat_id"]: p
                for r in rounds
                if r.get("product_version") == product_version and r.get("contract_revision") == contract_revision
                for p in (r.get("uat_progress") or ())
            }
            for uid in uat_ids:
                item = progress.setdefault(uid, {"uat_id": uid, "status": "PENDING"})
                if status and uid in active and not (status == "FEEDBACK_PASSED" and item["status"] == "ACCEPTED"):
                    progress[uid] = {**item, "status": status}
            round_id = (max((int(r.get("round_id", 0)) for r in rounds), default=0)) + 1
            entry: dict[str, Any] = {
                "round_id": round_id,
                "product_version": product_version,
                "contract_revision": contract_revision,
                "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "feedback_choice": choice,
                "uat_progress": [progress[uid] for uid in uat_ids],
                "findings": [],
                "repair_verifications": [],
                "signoff_refs": [],
            }
            if gid:
                entry["gate_id"] = gid
            rounds.append(entry)
            ledger["rounds"] = rounds
            files.mkdir(Path(norm).parent, parents=True, exist_ok=True)
            raw = (json.dumps(ledger, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            files.write_bytes(norm, raw, mode=0o644)
            return {**result, "round_id": round_id, "ledger_digest": "sha256:" + hashlib.sha256(raw).hexdigest()}


def _execute_persist_actions(
    actions: list[dict[str, Any]],
    *,
    context: StepContext,
    choice: str,
    decision_entry: dict[str, Any],
) -> dict[str, Any]:
    from sdd_workflow.core.data_contracts import record_human_decision

    project_root = Path(context.project_root or ".")
    persisted: dict[str, Any] = {}
    for action in actions:
        kind = action.get("kind")
        if "when_choices" in action and not _choice_matches(choice, action["when_choices"]):
            continue
        if "when" in action and not bool(_eval_value(action["when"], context)):
            continue
        if kind == "settle_review":
            from sdd_workflow.core.review import settle_review

            persisted.update(settle_review(project_root, context.run_id, decision_entry["binding"], gate=decision_entry))
        elif kind == "freeze_contract":
            res = _execute_freeze_contract(action, project_root, context, decision_entry)
            persisted.update(res)
        elif kind == "parse_scope_selection":
            res = _execute_parse_scope(action, project_root, context, choice)
            persisted.update(res)
        elif kind == "record_uat_round":
            res = _execute_record_uat_round(action, project_root, context, choice, decision_entry)
            persisted.update(res)
        elif kind == "record_decision":
            resolved = _eval_value(action, context)
            digest_files = resolved.get("digest_files") or []
            if isinstance(digest_files, str):
                digest_files = [digest_files]
            if resolved["decision_kind"] == "ACCEPTANCE_SIGNOFF":
                from sdd_workflow.workflows.step.validate import _load_contract_check

                _, c_inc, c_exc, c_gran = _load_contract_check().uat_response(choice)
                if not c_gran:
                    continue
                c_exc = list(dict.fromkeys([*c_exc, *resolved.get("excluded", [])]))
            else:
                c_inc, c_exc = _extract_choice_scope(choice)
                c_gran = None
            included = c_inc or resolved.get("included") or persisted.get("included") or ["ALL"]
            if isinstance(included, str):
                included = [included]
            excluded = c_exc or resolved.get("excluded") or persisted.get("excluded") or []
            if isinstance(excluded, str):
                excluded = [excluded]
            granularity = resolved.get("signoff_granularity") or c_gran
            prereqs = resolved.get("prerequisites") or None
            if isinstance(prereqs, str):
                prereqs = [prereqs] if prereqs.strip() else None
            dec_res = record_human_decision(
                project_root,
                rel_path=str(resolved.get("path") or ""),
                decision_id=str(resolved.get("decision_id") or ""),
                decision_kind=str(resolved["decision_kind"]),
                verdict=resolved.get("verdict") or None,
                object_kind=str(resolved["object_kind"]),
                object_id=str(resolved["object_id"]),
                version=str(resolved["version"]),
                digest_paths=[str(x) for x in digest_files if x],
                included=[str(x) for x in included if x],
                excluded=[str(x) for x in excluded if x],
                run_id=context.run_id or None,
                gate_step_or_id=str(decision_entry.get("gate_id") or ""),
                gate_decision=decision_entry,
                contract_id=resolved.get("contract_id") or None,
                contract_revision=resolved.get("contract_revision") or None,
                signoff_granularity=granularity,
                prerequisites=prereqs,
                rationale=resolved.get("rationale") or None,
            )
            if not dec_res.get("valid"):
                viols = dec_res.get("violations") or []
                msg = f"{viols[0].get('code')}: {viols[0].get('message')}" if viols else "record_decision failed"
                raise ValueError(msg)
            rkey = str(resolved.get("result_key") or "").strip()
            if rkey:
                persisted[rkey] = dec_res["path"]
            else:
                persisted["decision_id"] = dec_res["decision_id"]
                persisted["decision_path"] = dec_res["path"]
                persisted["decision_digest"] = dec_res["digest"]
            if "ledger_digest" in dec_res:
                persisted["ledger_digest"] = dec_res["ledger_digest"]
            persisted["verdict"] = dec_res["verdict"]
        else:
            raise ValueError(f"Unknown gate persist action kind: {kind!r}")
    return persisted


def resolve_choice(
    value: str,
    options: list[str],
    allow_text: bool,
    *,
    strict_choice: bool = False,
) -> str | None:
    if strict_choice:
        if not isinstance(value, str) or _CONTROL_CHARS.search(value):
            return None
        return value if value in options else None
    for option in options:
        if option.lower() == value.lower():
            return option
    if allow_text and not _CONTROL_CHARS.search(value):
        return value.strip() or None
    return None


class GateStep(StepBase):
    """Interactive or resumable recording review gate (on_reject: abort, skip, retry)."""

    type_key = "gate"

    MAX_SHOW_FILE_LINES = 200

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        record_decisions = config.get("record_decisions", False)
        if not isinstance(record_decisions, bool):
            return StepResult(StepStatus.FAILED, error="Gate 'record_decisions' must be a boolean.")
        if record_decisions and ("verdict_input" in config or context.inside_fan_out):
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'record_decisions' cannot be used with 'verdict_input' or inside fan-out.",
            )
        strict_choice = config.get("strict_choice", False)
        if not isinstance(strict_choice, bool):
            return StepResult(StepStatus.FAILED, error="Gate 'strict_choice' must be a boolean.")
        if "require_provenance" in config:
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'require_provenance' is retired in protocol v4; remove it from step config.",
            )
        if strict_choice and ("verdict_input" in config or context.inside_fan_out):
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'strict_choice' cannot be used with 'verdict_input' or inside fan-out.",
            )
        if "binding" in config and not isinstance(config["binding"], dict):
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'binding' must be a mapping.",
            )

        state = config.get(GATE_STATE_KEY, {}) if record_decisions else {}
        previous = state.get("output", {})

        pending = record_decisions and "gate_id" in previous
        message = previous["message"] if pending else config.get("message", "Review required.")
        if not pending and isinstance(message, str) and "{{" in message:
            message = evaluate_expression(message, context)
        try:
            json.dumps(message)
        except (TypeError, ValueError):
            message = str(message)

        options = previous["options"] if pending else config.get("options", ["approve", "reject"])
        allow_text = previous.get("allow_text", False) if pending else config.get("allow_text", False)
        resolved_options = not pending and isinstance(options, str) and "{{" in options
        if resolved_options:
            options = evaluate_expression(options, context)
        on_reject = config.get("on_reject", "abort")
        has_verdict_input = "verdict_input" in config
        verdict_input = config.get("verdict_input")

        if (
            not isinstance(options, list)
            or not options
            or not all(isinstance(o, str) for o in options)
        ):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Gate step {config.get('id', '?')!r}: 'options' must be a "
                    f"non-empty list of strings, got {type(options).__name__}."
                ),
                output={
                    "message": message,
                    "options": options,
                    "on_reject": on_reject,
                    "choice": None,
                },
            )

        if on_reject not in ("abort", "skip", "retry"):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Gate step {config.get('id', '?')!r}: 'on_reject' must be "
                    f"'abort', 'skip', or 'retry', got {on_reject!r}."
                ),
                output={
                    "message": message,
                    "options": options,
                    "on_reject": on_reject,
                    "choice": None,
                },
            )

        if has_verdict_input and (
            not isinstance(verdict_input, str) or not verdict_input
        ):
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Gate step {config.get('id', '?')!r}: 'verdict_input' must be "
                    "a non-empty string."
                ),
            )

        if has_verdict_input and context.inside_fan_out:
            return StepResult(
                status=StepStatus.FAILED,
                error=(
                    f"Gate step {config.get('id', '?')!r}: 'verdict_input' is "
                    "not supported inside fan-out templates."
                ),
            )

        if not isinstance(allow_text, bool):
            return StepResult(
                StepStatus.FAILED, error="Gate 'allow_text' must be a boolean."
            )
        if strict_choice and allow_text:
            return StepResult(
                StepStatus.FAILED,
                error="Gate 'strict_choice' cannot be combined with 'allow_text: true'.",
            )
        if strict_choice:
            if len(set(options)) != len(options) or any(
                not option or option != option.strip() or _CONTROL_CHARS.search(option)
                for option in options
            ):
                return StepResult(
                    StepStatus.FAILED,
                    error="Strict gate choices must be distinct non-empty single-line strings without leading or trailing whitespace.",
                )
        if resolved_options or allow_text:
            normalized = {option.casefold() for option in options}
            if len(normalized) != len(options) or any(
                not option.strip() or _CONTROL_CHARS.search(option) for option in options
            ):
                return StepResult(
                    StepStatus.FAILED,
                    error="Gate choices must be distinct non-empty single-line strings.",
                )
            if not normalized.intersection(_REJECT_CHOICES):
                return StepResult(
                    StepStatus.FAILED,
                    error="Gate requires a 'reject' or 'abort' option for dynamic choices or text input.",
                )

        show_file = previous["show_file"] if pending else config.get("show_file")
        if not pending and isinstance(show_file, str) and "{{" in show_file:
            show_file = evaluate_expression(show_file, context)
        if show_file is not None:
            show_file = str(show_file)

        binding: dict[str, Any] | None = None
        if pending and "binding" in previous:
            binding = previous["binding"]
        elif not pending and "binding" in config:
            binding = _resolve_binding(config["binding"], context)

        output: dict[str, Any] = {
            "message": message,
            "options": options,
            "on_reject": on_reject,
            "show_file": show_file,
            "choice": None,
        }

        if allow_text:
            output["allow_text"] = True
        if strict_choice:
            output["strict_choice"] = True
        if binding is not None:
            output["binding"] = binding
            binding_digest = (
                previous["binding_digest"]
                if pending and isinstance(previous.get("binding_digest"), str)
                else compute_gate_binding_digest(binding)
            )
            output["binding_digest"] = binding_digest

        use_enhanced_record = strict_choice or binding is not None
        if record_decisions and use_enhanced_record:
            prompt_digest = (
                previous["prompt_digest"]
                if pending and isinstance(previous.get("prompt_digest"), str)
                else compute_gate_prompt_digest(
                    step_id=str(config.get("id", "")),
                    message=message,
                    options=options,
                    show_file=show_file,
                    binding=binding,
                )
            )
            output["prompt_digest"] = prompt_digest

        choice: str | None = None
        if record_decisions:
            if pending:
                output.update(gate_id=previous["gate_id"], decisions=previous["decisions"])
            else:
                history = context.steps.get(config["id"], {}).get("output", {}).get("decisions", [])
                output.update(gate_id=uuid4().hex, decisions=history)
            choice = state.get("choice")

        bound_verdict_input: str | None = None
        if verdict_input is not None:
            value = context.inputs.get(verdict_input)
            if value is not None and value != "":
                if not isinstance(value, str):
                    return StepResult(
                        status=StepStatus.FAILED,
                        output=output,
                        error=(
                            f"Gate step {config.get('id', '?')!r}: verdict input "
                            f"{verdict_input!r} must be a string, got "
                            f"{type(value).__name__}."
                        ),
                    )
                choice = resolve_choice(value, options, allow_text, strict_choice=strict_choice)
                if choice is None:
                    if allow_text:
                        reason = "must contain non-empty single-line text."
                    else:
                        reason = f"value {value!r} does not match any configured option."
                    return StepResult(
                        status=StepStatus.FAILED,
                        output=output,
                        error=f"Gate step {config.get('id', '?')!r}: verdict input {verdict_input!r} {reason}",
                    )
                bound_verdict_input = verdict_input

        if choice is None:
            if not context.allow_gate_prompt or sys.stdin is None or not sys.stdin.isatty():
                return StepResult(status=StepStatus.PAUSED, output=output)

            prompt = self._compose_prompt(message, show_file)
            if strict_choice:
                choice = self._prompt(prompt, options, strict_choice=True)
            elif allow_text:
                choice = self._prompt(prompt, options, allow_text=True)
            else:
                choice = self._prompt(prompt, options)
        output["choice"] = choice

        if choice.lower() in _REJECT_CHOICES:
            if on_reject == "abort":
                output["aborted"] = True
                return StepResult(
                    status=StepStatus.FAILED,
                    output=output,
                    error=f"Gate rejected by user at step {config.get('id', '?')!r}",
                )
            if on_reject == "retry":
                if bound_verdict_input is not None:
                    context.inputs[bound_verdict_input] = ""
                if record_decisions:
                    output["gate_id"] = uuid4().hex
                    output["choice"] = None
                return StepResult(status=StepStatus.PAUSED, output=output)
            return StepResult(status=StepStatus.COMPLETED, output=output)

        if record_decisions:
            if use_enhanced_record:
                decision_entry: dict[str, Any] = {
                    "gate_id": output["gate_id"],
                    "step_id": str(config.get("id", "")),
                    "question": message,
                    "choice": choice,
                }
                if "prompt_digest" in output:
                    decision_entry["prompt_digest"] = output["prompt_digest"]
                if "binding" in output:
                    decision_entry["binding"] = output["binding"]
                if "binding_digest" in output:
                    decision_entry["binding_digest"] = output["binding_digest"]
            else:
                decision_entry = {
                    "gate_id": output["gate_id"],
                    "step_id": str(config.get("id", "")),
                    "question": message,
                    "choice": choice,
                }
            persist_actions = config.get("persist")
            if isinstance(persist_actions, list) and persist_actions:
                try:
                    persisted = _execute_persist_actions(
                        persist_actions,
                        context=context,
                        choice=choice,
                        decision_entry=decision_entry,
                    )
                except (FileHelperError, OSError, ValueError, KeyError, TypeError) as exc:
                    return StepResult(
                        status=StepStatus.FAILED,
                        output=output,
                        error=f"Gate persistence failed at step {config.get('id', '?')!r}: {exc}",
                    )
                if persisted:
                    output["persisted"] = persisted
            output["decisions"] = [*output["decisions"], decision_entry]
            output["last_decision"] = decision_entry
        return StepResult(status=StepStatus.COMPLETED, output=output)

    @classmethod
    def _compose_prompt(cls, message: object, show_file: str | None) -> str:
        text = str(message)
        if not show_file:
            return text
        header = f"{_CONTROL_CHARS.sub('', show_file)}:"
        body = "\n".join(
            [header, *(f"  {line}" for line in cls._read_show_file(show_file))]
        )
        return f"{text}\n\n{body}"

    @staticmethod
    def _prompt(
        message: str,
        options: list[str],
        *,
        allow_text: bool = False,
        strict_choice: bool = False,
    ) -> str:
        print("\n  ┌─ Gate ─────────────────────────────────────")
        for line in message.split("\n"):
            print(f"  │ {line}" if line else "  │")
        print("  │")
        for i, opt in enumerate(options, 1):
            label = opt if (allow_text or strict_choice) else f"[{i}] {opt}"
            print(f"  │  {label}")
        print("  └────────────────────────────────────────────")

        if strict_choice:
            prompt = "  Enter exact option value: "
        elif allow_text:
            prompt = "  Enter your response or a named option: "
        else:
            prompt = f"  Choose [1-{len(options)}]: "
        while True:
            try:
                raw_input = input(prompt)
            except KeyboardInterrupt:
                print()
                raise
            except EOFError:
                print()
                return next(
                    (o for o in options if o.lower() in _REJECT_CHOICES),
                    options[-1],
                )
            if strict_choice:
                resolved = resolve_choice(raw_input, options, False, strict_choice=True)
                if resolved is not None:
                    return resolved
                print("  Invalid choice. Enter one exact displayed option value.")
                continue
            raw = raw_input.strip()
            if not allow_text and raw.isdecimal() and 1 <= int(raw) <= len(options):
                return options[int(raw) - 1]
            if raw.lower() in [o.lower() for o in options]:
                return next(o for o in options if o.lower() == raw.lower())
            if allow_text:
                if raw and not _CONTROL_CHARS.search(raw):
                    return raw
                print("  Enter a non-empty single-line response.")
            else:
                print(f"  Invalid choice. Enter 1-{len(options)} or an option name.")

    @staticmethod
    def _read_show_file(show_file: str) -> list[str]:
        lines: list[str] = []
        truncated = False
        try:
            with Path(show_file).open(encoding="utf-8") as handle:
                for line in handle:
                    if len(lines) >= GateStep.MAX_SHOW_FILE_LINES:
                        truncated = True
                        break
                    lines.append(_CONTROL_CHARS.sub("", line.rstrip("\n")))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            return [_CONTROL_CHARS.sub("", f"(could not read file: {exc})")]
        if not lines and not truncated:
            return ["(file is empty)"]
        if truncated:
            lines.append(
                f"… (output truncated at {GateStep.MAX_SHOW_FILE_LINES} lines)"
            )
        return lines

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        record_decisions = config.get("record_decisions", False)
        if not isinstance(record_decisions, bool):
            errors.append("Gate 'record_decisions' must be a boolean.")
        if record_decisions is True and "verdict_input" in config:
            errors.append("Gate 'record_decisions' cannot be used with 'verdict_input'.")
        strict_choice = config.get("strict_choice", False)
        if not isinstance(strict_choice, bool):
            errors.append("Gate 'strict_choice' must be a boolean.")
        if "require_provenance" in config:
            errors.append("Gate 'require_provenance' is retired in protocol v4; remove it from step config.")
        if "persist" in config:
            persist = config["persist"]
            if record_decisions is not True:
                errors.append("Gate 'persist' requires 'record_decisions: true'.")
            if not isinstance(persist, list) or not all(
                isinstance(item, dict) and item.get("kind") in _ALLOWED_PERSIST_KINDS
                for item in persist
            ):
                errors.append(
                    f"Gate 'persist' must be a list of actions with kind in {sorted(_ALLOWED_PERSIST_KINDS)}."
                )
        if strict_choice is True and "verdict_input" in config:
            errors.append("Gate 'strict_choice' cannot be used with 'verdict_input'.")
        if "binding" in config:
            binding = config["binding"]
            if not isinstance(binding, dict) or not all(
                isinstance(k, str) and k.strip() for k in binding
            ):
                errors.append("Gate 'binding' must be a mapping with non-empty string keys.")
        if "message" not in config:
            errors.append(
                f"Gate step {config.get('id', '?')!r} is missing 'message' field."
            )
        options = config.get("options", ["approve", "reject"])
        allow_text = config.get("allow_text", False)
        if not isinstance(allow_text, bool):
            errors.append("Gate 'allow_text' must be a boolean.")
        if strict_choice is True and allow_text is True:
            errors.append("Gate 'strict_choice' cannot be combined with 'allow_text: true'.")
        if not (isinstance(options, str) and "{{" in options):
            if not isinstance(options, list) or not options:
                errors.append(
                    f"Gate step {config.get('id', '?')!r}: 'options' must be a non-empty list."
                )
            elif not all(isinstance(o, str) for o in options):
                errors.append(
                    f"Gate step {config.get('id', '?')!r}: all options must be strings."
                )
            elif strict_choice is True and (
                len(set(options)) != len(options)
                or any(not o or o != o.strip() or _CONTROL_CHARS.search(o) for o in options)
            ):
                errors.append(
                    f"Gate step {config.get('id', '?')!r}: strict_choice options must be distinct non-empty single-line strings without leading or trailing whitespace."
                )
        on_reject = config.get("on_reject", "abort")
        if on_reject not in ("abort", "skip", "retry"):
            errors.append(
                f"Gate step {config.get('id', '?')!r}: 'on_reject' must be "
                f"'abort', 'skip', or 'retry'."
            )
        if "verdict_input" in config and (
            not isinstance(config["verdict_input"], str) or not config["verdict_input"]
        ):
            errors.append(
                f"Gate step {config.get('id', '?')!r}: 'verdict_input' must be "
                "a non-empty string."
            )
        if (
            (on_reject in ("abort", "retry") or allow_text is True)
            and isinstance(options, list)
            and all(isinstance(o, str) for o in options)
        ):
            if not any(o.lower() in _REJECT_CHOICES for o in options):
                errors.append(
                    f"Gate step {config.get('id', '?')!r}: on_reject={on_reject!r} "
                    f"but options has no 'reject' or 'abort' choice."
                )
        return errors
