"""Workflow engine — loads, validates, and executes workflow YAML definitions.

The engine is the orchestrator that:
- Parses workflow YAML definitions
- Validates step configurations and requirements
- Executes steps sequentially, dispatching to the correct step type
- Manages state persistence for resume capability
- Handles control flow (branching, loops, fan-out/fan-in)
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import uuid
from contextlib import ExitStack
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from ._yaml import fast_safe_dump, fast_safe_load, load_cached_yaml
from .base import RunStatus, StepContext
from .handoff import REMOVED_DEFAULTS
from .step.gate import GateResponse, resolve_choice, validate_gate_source


# -- Safe parsing ---------------------------------------------------------


def _safe_yaml_load(source: Any, label: str) -> Any:
    """``fast_safe_load`` that reports every parse failure as ``ValueError``.

    Pathologically nested documents raise ``RecursionError``, which callers
    relying on the documented ``ValueError`` contract would not expect.
    """
    try:
        return fast_safe_load(source)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in {label}: {exc}") from exc
    except RecursionError:
        raise ValueError(f"Invalid YAML in {label}: nested too deeply") from None


def _safe_cached_yaml_load(source: str, label: str) -> Any:
    """``load_cached_yaml`` that reports every parse failure as ``ValueError``.

    Returns the cached read-only object graph; callers returning mutable
    structures MUST ``deepcopy`` it first.
    """
    try:
        return load_cached_yaml(source)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in {label}: {exc}") from exc
    except RecursionError:
        raise ValueError(f"Invalid YAML in {label}: nested too deeply") from None


def _safe_json_load(stream: Any, label: str) -> Any:
    """``json.load`` that reports excessive nesting as ``ValueError``.

    ``json.JSONDecodeError`` is already a ``ValueError`` and is left as is.
    """
    try:
        return json.load(stream)
    except RecursionError:
        raise ValueError(f"Invalid {label}: nested too deeply") from None


# -- Workflow Definition --------------------------------------------------


class WorkflowDefinition:
    """Parsed and validated workflow YAML definition."""

    def __init__(self, data: dict[str, Any], source_path: Path | None = None) -> None:
        self.data = data
        self.source_path = source_path

        workflow = data.get("workflow", {})
        # A present-but-non-mapping ``workflow:`` block (bare ``workflow:`` ->
        # None, or ``workflow: <str/list>``) would crash the following
        # ``workflow.get(...)`` calls with AttributeError, so construction fails
        # before any validation can run. Normalize the local to {} instead: the
        # header fields fall back to their defaults and ``validate_workflow``
        # (which reads those parsed attributes) reports the missing
        # ``workflow.id``/``workflow.name``. ``self.data`` is deliberately left
        # holding the raw value, since it is what gets written back out when a
        # definition is serialized.
        if not isinstance(workflow, dict):
            workflow = {}
        self.id: str = workflow.get("id", "")
        self.name: str = workflow.get("name", "")
        self.version: str = workflow.get("version", "0.0.0")
        self.author: str = workflow.get("author", "")
        self.description: str = workflow.get("description", "")
        self.max_steps: Any = workflow.get("max_steps")
        self.schema_version: str = data.get("schema_version", "1.0")

        # Advisory Spec Kit version requirement.
        self.requires: Any = data.get("requires", {})

        # Inputs
        self.inputs: dict[str, Any] = data.get("inputs", {})
        self.outputs: Any = data.get("outputs", {})

        # Steps
        self.steps: list[dict[str, Any]] = data.get("steps", [])

    @classmethod
    def from_yaml(cls, path: Path) -> WorkflowDefinition:
        """Load a workflow definition from a YAML file."""
        with open(path, encoding="utf-8") as f:
            data = _safe_cached_yaml_load(f.read(), str(path))
        if not isinstance(data, dict):
            msg = f"Workflow YAML must be a mapping, got {type(data).__name__}."
            raise ValueError(msg)
        return cls(deepcopy(data), source_path=path)

    @classmethod
    def from_string(cls, content: str) -> WorkflowDefinition:
        """Load a workflow definition from a YAML string."""
        if isinstance(content, str):
            data = _safe_cached_yaml_load(content, "workflow definition")
            if not isinstance(data, dict):
                msg = f"Workflow YAML must be a mapping, got {type(data).__name__}."
                raise ValueError(msg)
            return cls(deepcopy(data))
        data = _safe_yaml_load(content, "workflow definition")
        if not isinstance(data, dict):
            msg = f"Workflow YAML must be a mapping, got {type(data).__name__}."
            raise ValueError(msg)
        return cls(data)


def workflow_dir_for(definition: WorkflowDefinition) -> str | None:
    """Return the resolved parent directory of a workflow definition's source."""
    if definition.source_path is None:
        return None
    return str(definition.source_path.resolve().parent)


def load_workflow_id(project_root: Path, workflow_id: str) -> WorkflowDefinition:
    """Load only the local definition matching *workflow_id*."""
    from ._storage import read_local_workflow

    path, content = read_local_workflow(project_root, workflow_id)
    definition = WorkflowDefinition.from_string(content)
    definition.source_path = path
    if definition.id != workflow_id:
        raise ValueError(
            f"Workflow {workflow_id!r} resolves to mismatched ID {definition.id!r}"
        )
    return definition


# -- Workflow Validation --------------------------------------------------

# ID format: lowercase alphanumeric with hyphens
_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*[a-z0-9]$|^[a-z0-9]$")
_WORKFLOW_VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+")


def _is_valid_workflow_version(value: object) -> bool:
    return (
        isinstance(value, str)
        and _WORKFLOW_VERSION_PATTERN.fullmatch(value) is not None
    )

_RECOGNIZED_REQUIRES_KEYS = frozenset({"speckit_version"})

# Valid step types (matching STEP_REGISTRY keys)
def _get_valid_step_types() -> set[str]:
    """Return the explicitly registered step types."""
    from . import STEP_REGISTRY

    return set(STEP_REGISTRY)


def _removed_workflow_fields(definition: WorkflowDefinition) -> list[str]:
    workflow = definition.data.get("workflow")
    fields = REMOVED_DEFAULTS.intersection(workflow) if isinstance(workflow, dict) else set()
    return [
        f"'workflow.{name}' is not supported; command and prompt execution belongs to the Harness."
        for name in sorted(fields)
    ]


def validate_workflow(definition: WorkflowDefinition) -> list[str]:
    """Validate a workflow definition and return a list of error messages.

    An empty list means the workflow is valid.
    """
    from .composition import validate_outputs

    errors: list[str] = validate_outputs(definition.outputs)

    # -- Schema version ---------------------------------------------------
    # str() so an unquoted ``schema_version: 1.0`` (YAML float) is accepted —
    # rejecting it would print "Unsupported schema_version 1.0. Expected '1.0'."
    if str(definition.schema_version) != "1.0":
        errors.append(
            f"Unsupported schema_version {definition.schema_version!r}. "
            f"Expected '1.0'."
        )

    # -- Top-level fields -------------------------------------------------
    # YAML parses unquoted scalars like ``id: 123`` or ``version: 1.0`` as
    # int/float; check types before regex/string operations so authoring
    # mistakes surface as validation errors instead of tracebacks. Only
    # ``None``/empty-string count as missing so falsey non-strings
    # (``id: 0``, ``name: false``) still get the typed error.
    if definition.id is None or definition.id == "":
        errors.append("Workflow is missing 'workflow.id'.")
    elif not isinstance(definition.id, str):
        errors.append(
            f"'workflow.id' must be a string, got "
            f"{type(definition.id).__name__} ({definition.id!r})."
        )
    elif not _ID_PATTERN.fullmatch(definition.id):
        errors.append(
            f"Workflow ID {definition.id!r} must be lowercase alphanumeric "
            f"with hyphens."
        )

    if definition.name is None or definition.name == "":
        errors.append("Workflow is missing 'workflow.name'.")
    elif not isinstance(definition.name, str):
        errors.append(
            f"'workflow.name' must be a string, got "
            f"{type(definition.name).__name__} ({definition.name!r})."
        )

    if definition.version is None or definition.version == "":
        errors.append("Workflow is missing 'workflow.version'.")
    elif not isinstance(definition.version, str):
        errors.append(
            f"'workflow.version' must be a string, got "
            f"{type(definition.version).__name__} ({definition.version!r}) — "
            f'quote it in YAML (version: "1.0.0").'
        )
    elif not _is_valid_workflow_version(definition.version):
        errors.append(
            f"Workflow version {definition.version!r} is not valid "
            f"semantic versioning (expected X.Y.Z)."
        )

    errors.extend(_removed_workflow_fields(definition))
    if definition.max_steps is not None and (
        isinstance(definition.max_steps, bool)
        or not isinstance(definition.max_steps, int)
        or definition.max_steps < 1
    ):
        errors.append(
            f"'workflow.max_steps' must be a positive integer, got {definition.max_steps!r}."
        )

    # -- Inputs -----------------------------------------------------------
    if not isinstance(definition.inputs, dict):
        errors.append("'inputs' must be a mapping (or omitted).")
    else:
        for input_name, input_def in definition.inputs.items():
            if not isinstance(input_def, dict):
                errors.append(f"Input {input_name!r} must be a mapping.")
                continue
            input_type = input_def.get("type")
            if input_type and input_type not in ("string", "number", "boolean"):
                errors.append(
                    f"Input {input_name!r} has invalid type {input_type!r}. "
                    f"Must be 'string', 'number', or 'boolean'."
                )

            # Report an invalid enum separately from a wrong-typed default.
            enum_values = input_def.get("enum")
            if enum_values is not None and not isinstance(enum_values, list):
                errors.append(
                    f"Input {input_name!r} has invalid 'enum': must be a list, "
                    f"got {type(enum_values).__name__}."
                )

            if "default" in input_def:
                default_value = input_def["default"]
                validation_input_def = input_def
                if enum_values is not None and not isinstance(enum_values, list):
                    validation_input_def = {key: val for key, val in input_def.items() if key != "enum"}
                try:
                    WorkflowEngine._coerce_input(
                        input_name, default_value, validation_input_def
                    )
                except ValueError as exc:
                    errors.append(
                        f"Input {input_name!r} has invalid default: {exc}"
                    )

    # -- Requires ---------------------------------------------------------
    # Requirements are advisory, not a permission boundary.
    if not isinstance(definition.requires, dict):
        errors.append("'requires' must be a mapping (or omitted).")
    else:
        for key in definition.requires:
            if key == "permissions":
                errors.append(
                    "'requires.permissions' is not a recognized or "
                    "enforced capability gate. Remove it and gate "
                    "sensitive steps with a 'gate' step instead."
                )
            elif key not in _RECOGNIZED_REQUIRES_KEYS:
                errors.append(
                    f"Unknown 'requires' key {key!r}. Recognized keys: "
                    f"{', '.join(sorted(_RECOGNIZED_REQUIRES_KEYS))}."
                )

    # -- Steps ------------------------------------------------------------
    if not isinstance(definition.steps, list):
        errors.append("'steps' must be a list.")
        return errors
    if not definition.steps:
        errors.append("Workflow has no steps defined.")

    seen_ids: set[str] = set()
    # ``input_defs`` maps declared workflow input names to their definitions —
    # used by ``_validate_steps`` to cross-reference gate ``verdict_input``
    # bindings (both that the name exists and that its ``enum`` permits the
    # reset sentinel). ``None`` means the inputs block itself is malformed
    # (already reported above); the cross-check is then disabled so one
    # authoring mistake does not cascade into N spurious "undeclared" errors.
    input_defs: dict[str, Any] | None = (
        dict(definition.inputs) if isinstance(definition.inputs, dict) else None
    )
    _validate_steps(definition.steps, seen_ids, errors, input_defs)

    return errors


def _validate_steps(
    steps: list[dict[str, Any]],
    seen_ids: set[str],
    errors: list[str],
    input_defs: dict[str, Any] | None = None,
    inside_fan_out: bool = False,
) -> None:
    """Recursively validate a list of steps.

    ``input_defs`` maps declared workflow input names to their definitions (or
    is ``None`` when the inputs block is malformed). ``inside_fan_out`` is
    threaded through nested control-flow steps so gate verdict bindings can be
    rejected anywhere inside a fan-out template.
    """
    from . import STEP_REGISTRY

    for step_config in steps:
        if not isinstance(step_config, dict):
            errors.append(f"Step must be a mapping, got {type(step_config).__name__}.")
            continue

        step_id = step_config.get("id")
        if step_id is None or step_id == "":
            errors.append("Step is missing 'id' field.")
            continue
        if not isinstance(step_id, str):
            errors.append(
                f"Step ID must be a string, got "
                f"{type(step_id).__name__} ({step_id!r})."
            )
            continue

        if ":" in step_id:
            errors.append(
                f"Step ID {step_id!r} contains ':' which is reserved "
                f"for engine-generated nested IDs (parentId:childId)."
            )

        if step_id in seen_ids:
            errors.append(f"Duplicate step ID {step_id!r}.")
        seen_ids.add(step_id)

        # Determine step type
        step_type = step_config.get("type", "command")
        if not isinstance(step_type, str):
            # Registry keys are strings. Checking an unhashable YAML value
            # (for example ``type: [shell]`` or a mapping) against the set
            # below raises a raw TypeError before validation can report the
            # authoring mistake. Guard every non-string shape first, matching
            # the typed validation already applied to workflow and step IDs.
            errors.append(
                f"Step {step_id!r}: 'type' must be a string, got "
                f"{type(step_type).__name__} ({step_type!r})."
            )
            continue
        if step_type == "shell":
            errors.append(
                f"Step {step_id!r} uses retired step type 'shell', which is no longer supported; "
                "use built-in 'validate' for deterministic contract checks or delegate command "
                "execution to the Harness via 'command'/'prompt' steps."
            )
            continue
        if step_type not in _get_valid_step_types():
            errors.append(
                f"Step {step_id!r} has invalid type {step_type!r}."
            )
            continue

        # Delegate to step-specific validation
        step_impl = STEP_REGISTRY.get(step_type)
        if step_impl:
            step_errors = step_impl.validate(step_config)
            errors.extend(step_errors)


        # Validate optional `continue_on_error` field. The engine honours
        # this on any step that returns StepStatus.FAILED so the pipeline can route
        # around the failure via a downstream `if` or `switch` (or a
        # `gate` that surfaces the failure to the operator via message
        # interpolation). The field must be a literal boolean —
        # coercion from truthy strings is deliberately not supported so
        # authoring mistakes surface at validation time rather than
        # silently changing run semantics.
        if "continue_on_error" in step_config:
            coe = step_config["continue_on_error"]
            if not isinstance(coe, bool):
                errors.append(
                    f"Step {step_id!r}: 'continue_on_error' must be a "
                    f"boolean, got {type(coe).__name__}."
                )

        # Fan-in: every wait_for id must reference a step declared at or before
        # this point. An id not yet seen is either a typo (unknown step) or a
        # forward reference (the target runs after this fan-in, so its results
        # cannot exist yet) — both are wiring errors that previously surfaced as
        # a silent empty result + COMPLETED. A step that is declared but only
        # conditionally executed (e.g. inside an if/switch branch) is still
        # "seen" here, so a legitimately-empty result at runtime stays valid.
        if step_type == "fan-in":
            wait_for = step_config.get("wait_for")
            if isinstance(wait_for, list):
                for wid in wait_for:
                    if not isinstance(wid, str):
                        # A non-string entry (e.g. YAML `wait_for: [123]`) can
                        # never match a real step id, so the join is silently
                        # empty at runtime — surface it as a wiring error.
                        errors.append(
                            f"Fan-in step {step_id!r}: 'wait_for' entries must "
                            f"be step-id strings, got {type(wid).__name__} "
                            f"({wid!r})."
                        )
                    elif wid == step_id:
                        # The fan-in's own id is already in seen_ids by now, so
                        # a self-reference would pass the membership check below
                        # while still producing an empty join at runtime.
                        errors.append(
                            f"Fan-in step {step_id!r}: 'wait_for' references "
                            f"itself; a fan-in cannot wait for its own results."
                        )
                    elif wid not in seen_ids:
                        errors.append(
                            f"Fan-in step {step_id!r}: 'wait_for' references "
                            f"unknown or not-yet-declared step id {wid!r}."
                        )

        # Gate verdict_input: fan-out items cannot bind shared workflow inputs
        # as per-item verdicts. Outside fan-out, the binding must reference a
        # declared workflow input because ``_resolve_inputs`` drops undeclared
        # names at both initial run and resume. Only check a non-empty string;
        # malformed shapes are already reported by ``GateStep.validate()``.
        if step_type == "gate":
            if inside_fan_out and step_config.get("record_decisions") is True:
                errors.append(
                    f"Gate step {step_id!r}: 'record_decisions' is not supported inside fan-out templates."
                )
            if inside_fan_out and step_config.get("strict_choice") is True:
                errors.append(
                    f"Gate step {step_id!r}: 'strict_choice' is not supported inside fan-out templates."
                )
            if inside_fan_out and step_config.get("require_provenance") is True:
                errors.append(
                    f"Gate step {step_id!r}: 'require_provenance' is not supported inside fan-out templates."
                )
            verdict_input = step_config.get("verdict_input")
            if isinstance(verdict_input, str) and verdict_input:
                if inside_fan_out:
                    errors.append(
                        f"Gate step {step_id!r}: 'verdict_input' is not "
                        "supported inside fan-out templates."
                    )
                elif input_defs is not None and verdict_input not in input_defs:
                    errors.append(
                        f"Gate step {step_id!r}: 'verdict_input' references "
                        f"undeclared input {verdict_input!r}."
                    )
                elif input_defs is not None:
                    # ``on_reject: retry`` resets the bound input to "" before
                    # pausing, and every later resume re-resolves the persisted
                    # inputs through ``_coerce_input``. If the input declares an
                    # ``enum`` that omits "", that reset value is instantly
                    # illegal: the run pauses fine, but the next resume that
                    # supplies any input raises "value '' not in allowed
                    # values", and no verdict can be routed through the gate
                    # again. Require the enum to admit the sentinel so the
                    # retry cycle the field advertises is actually reachable.
                    verdict_def = input_defs.get(verdict_input)
                    enum_values = (
                        verdict_def.get("enum")
                        if isinstance(verdict_def, dict)
                        else None
                    )
                    if (
                        step_config.get("on_reject") == "retry"
                        and isinstance(enum_values, list)
                        and "" not in enum_values
                    ):
                        errors.append(
                            f"Gate step {step_id!r}: on_reject='retry' resets "
                            f"verdict input {verdict_input!r} to '' when the "
                            f"gate is rejected, but that input's 'enum' does "
                            f"not allow ''. Add '' to the enum or use "
                            f"on_reject='abort'/'skip'."
                        )

        # Recursively validate nested steps
        for nested_key in ("then", "else", "steps"):
            nested = step_config.get(nested_key)
            if isinstance(nested, list):
                _validate_steps(
                    nested,
                    seen_ids,
                    errors,
                    input_defs,
                    inside_fan_out=inside_fan_out,
                )

        # Validate switch cases
        cases = step_config.get("cases")
        if isinstance(cases, dict):
            for _case_key, case_steps in cases.items():
                if isinstance(case_steps, list):
                    _validate_steps(
                        case_steps,
                        seen_ids,
                        errors,
                        input_defs,
                        inside_fan_out=inside_fan_out,
                    )

        # Validate switch default
        default = step_config.get("default")
        if isinstance(default, list):
            _validate_steps(
                default,
                seen_ids,
                errors,
                input_defs,
                inside_fan_out=inside_fan_out,
            )

        # Validate fan-out nested step (template — not added to seen_ids
        # since the engine generates parentId:templateId:index at runtime)
        fan_step = step_config.get("step")
        if isinstance(fan_step, dict):
            fan_errors: list[str] = []
            _validate_steps(
                [fan_step],
                set(),
                fan_errors,
                input_defs,
                inside_fan_out=True,
            )
            errors.extend(fan_errors)


# -- Run State Persistence ------------------------------------------------

CHECKPOINT_SCHEMA = 3
DATA_CONTRACT_VERSION = 2
RETIRED_BUNDLED_WORKFLOW_IDS = frozenset({"accept", "deliver", "explore", "refactor", "specify"})
_LEGACY_DATA_CONTRACT_BASENAMES = frozenset({"spec.md", "uat.md", "tasks.md"})
_DATA_CONTRACT_REF_KEYS = frozenset({"tasks_path", "uat_path", "contract_path", "previous_contract_path", "spec_path"})


def _steps_contain_step_type(steps: Any, target_type: str) -> bool:
    """Return True if *steps* (or any nested branch/loop/fan-out) contains *target_type*."""
    if not isinstance(steps, list):
        return False
    for step in steps:
        if not isinstance(step, dict):
            continue
        if step.get("type", "command") == target_type:
            return True
        for key in ("then", "else", "default", "steps"):
            if _steps_contain_step_type(step.get(key), target_type):
                return True
        cases = step.get("cases")
        if isinstance(cases, dict):
            for branch in cases.values():
                if _steps_contain_step_type(branch, target_type):
                    return True
        fan_step = step.get("step")
        if isinstance(fan_step, dict) and _steps_contain_step_type([fan_step], target_type):
            return True
    return False


def _execution_contains_step_type(execution: Any, target_type: str) -> bool:
    """Return True if a persisted execution tree references *target_type*."""
    if not isinstance(execution, dict):
        return False
    seq = execution.get("sequence")
    if not isinstance(seq, dict):
        return False
    from ._execution import walk_execution
    from ._yaml import load_cached_yaml

    try:
        for config, node, _, _ in walk_execution(seq):
            if isinstance(config, dict) and config.get("type", "command") == target_type:
                return True
            if isinstance(node, dict):
                binding = node.get("binding")
                if isinstance(binding, dict) and isinstance(binding.get("definition"), str):
                    bound = load_cached_yaml(binding["definition"])
                    if isinstance(bound, dict) and _steps_contain_step_type(bound.get("steps"), target_type):
                        return True
                template = node.get("template")
                if isinstance(template, str):
                    tmpl_step = load_cached_yaml(template)
                    if isinstance(tmpl_step, dict) and _steps_contain_step_type([tmpl_step], target_type):
                        return True
    except (KeyError, TypeError, ValueError, yaml.YAMLError):
        return False
    return False


def checkpoint_uses_retired_shell(state: RunState) -> bool:
    """Return True if *state* references retired ``type: shell`` steps (read-only).

    Inspects ``state.execution`` (including bound child workflow definitions and
    fan-out templates) and the persisted root ``workflow.yml`` without invoking
    full execution-tree validation.
    """
    if _execution_contains_step_type(state.execution, "shell"):
        return True
    from ..file_helper import FileHelper, FileHelperError

    try:
        with FileHelper(state.runs_dir) as run_files:
            content = run_files.read_text("workflow.yml")
        raw_def = _safe_cached_yaml_load(content, str(state.definition_path))
    except (FileNotFoundError, NotADirectoryError, FileHelperError, OSError, ValueError):
        raw_def = None
    if isinstance(raw_def, dict) and _steps_contain_step_type(raw_def.get("steps"), "shell"):
        return True
    return False


def _find_legacy_data_refs_in_payload(payload: Any) -> tuple[list[str], list[str]]:
    """Collect (legacy_md_paths, contract_json_paths) from persisted run inputs/step_results."""
    legacy_md: list[str] = []
    contract_paths: list[str] = []
    stack: list[Any] = [payload]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, value in current.items():
                if key in _DATA_CONTRACT_REF_KEYS and isinstance(value, str) and value.strip():
                    norm = value.strip().replace("\\", "/")
                    base = norm.rsplit("/", 1)[-1].lower()
                    if base in _LEGACY_DATA_CONTRACT_BASENAMES:
                        legacy_md.append(norm)
                    elif key in {"contract_path", "previous_contract_path"} and base.endswith(".json"):
                        contract_paths.append(norm)
                elif key == "evidence" and isinstance(value, list):
                    for item in value:
                        if isinstance(item, str) and item.strip():
                            norm = item.strip().replace("\\", "/")
                            base = norm.rsplit("/", 1)[-1].lower()
                            if base in _LEGACY_DATA_CONTRACT_BASENAMES:
                                legacy_md.append(norm)
                elif isinstance(value, (dict, list)):
                    stack.append(value)
        elif isinstance(current, list):
            for item in current:
                if isinstance(item, (dict, list)):
                    stack.append(item)
    return sorted(set(legacy_md)), sorted(set(contract_paths))


def checkpoint_data_protocol_error(state: RunState) -> str | None:
    """Return a refusal reason if *state* uses or references legacy Markdown/v1 data contracts."""
    from ..file_helper import FileHelper, FileHelperError

    dcv = getattr(state, "data_contract_version", None)
    is_bundled_sdd = (
        state.workflow_id == "sdd"
        or state.installed_workflow_id == "sdd"
    )
    if is_bundled_sdd and dcv != DATA_CONTRACT_VERSION:
        return (
            f"data_contract_version={dcv!r} (requires {DATA_CONTRACT_VERSION}; "
            "pre-upgrade Markdown/v1 contract run cannot be replayed on the structured JSON protocol)"
        )
    if dcv is not None and dcv != DATA_CONTRACT_VERSION:
        return (
            f"data_contract_version={dcv!r} (requires {DATA_CONTRACT_VERSION})"
        )

    legacy_md, contract_paths = _find_legacy_data_refs_in_payload(
        {"inputs": state.inputs, "step_results": state.step_results}
    )
    if legacy_md:
        return (
            f"checkpoint references legacy Markdown data contract(s) {legacy_md!r}; "
            "structured JSON contracts (contract.json v2.0 / uat.json / tasks.json) are required"
        )
    if contract_paths:
        try:
            with FileHelper(state.project_root) as files:
                for rel in contract_paths:
                    try:
                        doc = json.loads(files.read_bytes(rel).decode("utf-8"))
                    except (FileNotFoundError, FileHelperError, OSError, UnicodeDecodeError, ValueError):
                        continue
                    if isinstance(doc, dict) and doc.get("schema_version") != "2.0":
                        return (
                            f"checkpoint references legacy requirement contract {rel!r} "
                            f"(schema_version={doc.get('schema_version')!r}, requires '2.0')"
                        )
        except (FileHelperError, OSError):
            pass
    return None


def is_resumable_checkpoint(state: RunState) -> bool:
    """Return True only for current-schema checkpoints compatible with the JSON data contract protocol."""
    if getattr(state, "checkpoint_schema", 1) != CHECKPOINT_SCHEMA:
        return False
    if state.installed_workflow_id in RETIRED_BUNDLED_WORKFLOW_IDS:
        return False
    if checkpoint_uses_retired_shell(state):
        return False
    if checkpoint_data_protocol_error(state) is not None:
        return False
    return True


def legacy_checkpoint_error(state: RunState) -> str:
    """Human-readable read-only refusal message for pre-upgrade, legacy-protocol, or retired-shell checkpoints."""
    reasons: list[str] = []
    schema = getattr(state, "checkpoint_schema", 1)
    if schema != CHECKPOINT_SCHEMA:
        reasons.append(f"checkpoint_schema={schema} (requires {CHECKPOINT_SCHEMA})")
    if state.installed_workflow_id in RETIRED_BUNDLED_WORKFLOW_IDS:
        reasons.append(f"retired bundled workflow {state.installed_workflow_id!r}")
    if checkpoint_uses_retired_shell(state):
        reasons.append("retired step type 'shell' is no longer supported")
    data_err = checkpoint_data_protocol_error(state)
    if data_err is not None:
        reasons.append(data_err)
    detail = "; ".join(reasons) if reasons else "unsupported legacy checkpoint"
    return (
        f"Run {state.run_id!r} cannot be resumed ({detail}). "
        "Historical and pre-upgrade runs are read-only and preserved untouched; "
        "finish existing runs on their original verified pin or start a fresh run "
        "using sdd-workflow ('sdd workflow run sdd --input goal=...')."
    )


def assert_resumable_checkpoint(state: RunState) -> None:
    """Reject pre-upgrade checkpoints before acquiring locks or mutating disk."""
    if not is_resumable_checkpoint(state):
        raise ValueError(legacy_checkpoint_error(state))


class RunState:
    """Manages workflow run state for persistence and resume."""

    # ``run_id`` is interpolated into a filesystem path (``runs/<run_id>``)
    # by both ``save()`` and ``load()``. Constrain it to a charset that
    # cannot contain path separators (``/`` ``\``), parent-directory
    # segments (``..``), or NULs — anything that could escape the
    # ``.sdd/workflows/runs/`` directory or be mis-interpreted by the
    # filesystem. The first-character anchor blocks IDs that start with
    # ``-`` (which would be mistaken for a CLI flag in error messages
    # and shell completions).
    _RUN_ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")

    @classmethod
    def _validate_run_id(cls, run_id: str) -> None:
        """Raise ``ValueError`` if ``run_id`` is not a safe path component.

        This is the single source of truth for what counts as a valid
        ``run_id``. ``__init__`` calls it to reject malformed IDs at
        construction time; ``load`` calls it *before* interpolating the
        ID into a path so a malicious value cannot probe or read files
        outside ``.sdd/workflows/runs/<run_id>/``.
        """
        if not isinstance(run_id, str) or not cls._RUN_ID_PATTERN.fullmatch(run_id):
            raise ValueError(
                f"Invalid run_id {run_id!r}: must be alphanumeric with "
                "hyphens/underscores only (and must start with an "
                "alphanumeric character)."
            )

    @staticmethod
    def _validate_installed_origin(
        installed_workflow_id: str | None,
        installed_registry_root: str | None,
    ) -> None:
        """Validate persisted installed-workflow ownership metadata."""
        if installed_workflow_id is not None:
            if not isinstance(installed_workflow_id, str):
                raise ValueError(
                    "Invalid run state: 'installed_workflow_id' must be a "
                    f"string or null, got {type(installed_workflow_id).__name__}"
                )
            if not _ID_PATTERN.fullmatch(installed_workflow_id):
                raise ValueError(
                    "Invalid run state: 'installed_workflow_id' must be a "
                    "lowercase alphanumeric workflow ID with hyphens"
                )
        if installed_registry_root is not None:
            if not isinstance(installed_registry_root, str):
                raise ValueError(
                    "Invalid run state: 'installed_registry_root' must be a "
                    f"string or null, got {type(installed_registry_root).__name__}"
                )
            if not installed_registry_root or not Path(
                installed_registry_root
            ).is_absolute():
                raise ValueError(
                    "Invalid run state: 'installed_registry_root' must be "
                    "an absolute path or null"
                )
            if installed_workflow_id is None:
                raise ValueError(
                    "Invalid run state: 'installed_registry_root' requires "
                    "'installed_workflow_id'"
                )

    def __init__(
        self,
        run_id: str | None = None,
        workflow_id: str = "",
        project_root: Path | None = None,
        installed_workflow_id: str | None = None,
        installed_registry_root: str | None = None,
        installed_origin_tracked: bool = True,
    ) -> None:
        # ``run_id is None`` (omitted) → auto-generate. An explicit empty
        # string is *not* the same as "omitted" and must be validated like
        # any other caller-provided value — otherwise ``__init__("")``
        # would silently substitute a UUID while ``load("")`` rejects, and
        # the two entry points would diverge on the empty-string vector.
        if run_id is None:
            self.run_id = str(uuid.uuid4())[:8]
        else:
            self.run_id = run_id
        self._validate_run_id(self.run_id)
        self._validate_installed_origin(
            installed_workflow_id, installed_registry_root
        )
        self.workflow_id = workflow_id
        self.project_root = project_root or Path(".")
        # Identifies the installed workflow (if any) this run was started
        # from, and the project root that owns its registry — set by
        # execute() when the source was resolved to an installed ID (see
        # workflow_run's ownership mapping). None for a direct/non-installed
        # YAML source. ``installed_origin_tracked`` distinguishes those
        # explicit None values from legacy state files that predate both
        # fields, allowing the CLI to conservatively infer same-project
        # registry ownership before resuming.
        self.installed_workflow_id = installed_workflow_id
        self.installed_registry_root = installed_registry_root
        self.installed_origin_tracked = installed_origin_tracked
        self.checkpoint_schema: int = CHECKPOINT_SCHEMA
        self.data_contract_version: int | None = DATA_CONTRACT_VERSION
        self.status = RunStatus.CREATED
        self.current_step_index = 0
        self.current_step_id: str | None = None
        self.step_results: dict[str, dict[str, Any]] = {}
        self.execution: dict[str, Any] | None = None
        self.recovery: dict[str, Any] | None = None
        self.budget: dict[str, Any] = {"steps_executed": 0, "max_steps": None}
        self._checkpoint_failed = False
        # The exception this process just recorded as the run's failure (never
        # persisted), so the CLI can tell it apart from an older failure.
        self._recorded_exception: BaseException | None = None
        # Guards step_results mutation and save() so a concurrent fan-out cannot
        # mutate the dict while save() is serializing it (which would raise
        # "dictionary changed size during iteration").
        self._lock = threading.RLock()
        # Reentrant so an execution transition can update views and call save()
        # under the same lock. Step implementations run outside that lock.
        # Serializes append_log's list append + log.jsonl write so concurrent
        # fan-out workers cannot interleave or corrupt log lines. append_log
        # takes _lock first to observe a checkpoint failure atomically, so the
        # order is always _lock -> _log_lock and the two cannot deadlock.
        self._log_lock = threading.Lock()
        self._persisted_inputs_json: str | None = None
        self.inputs: dict[str, Any] = {}
        self.workflow_dir: str | None = None
        self.created_at = datetime.now(timezone.utc).isoformat()
        self.updated_at = self.created_at
        self.log_entries: list[dict[str, Any]] = []
        self.error: str | None = None

    @property
    def runs_dir(self) -> Path:
        return self.project_root / ".sdd" / "workflows" / "runs" / self.run_id

    @property
    def definition_path(self) -> Path:
        """Snapshot of the workflow definition the run was started with.

        Storage contract: ``resume`` and ``sdd workflow definition`` both
        read this file, so its location and persisted shape must not change.
        """
        return self.runs_dir / "workflow.yml"

    def load_definition(self) -> WorkflowDefinition:
        """Load the definition persisted when this run started.

        Raises ``FileNotFoundError`` if no snapshot exists and ``ValueError``
        for invalid YAML or a non-mapping document. Never consults the
        installed workflow.
        """
        return WorkflowDefinition.from_yaml(self.definition_path)

    def load_workflow_scopes(
        self,
    ) -> list[tuple[list[str], str, WorkflowDefinition]]:
        """Bound workflow calls as ``(scope_path, workflow_id, definition)``.

        Returned in execution order, with the same ``scope_path`` and
        ``workflow_id`` that ``status`` reports. Empty when the run has no
        execution tree. Read-only: the tree is structurally validated but never
        cross-checked against the root workflow snapshot.
        Raises ``ValueError`` if the tree or a frozen definition is unusable.
        """
        tree = self.execution
        if tree is None:
            return []
        from ._execution import bound_scopes, validate_execution

        validate_execution(tree)
        scopes = []
        for path, binding, _ in bound_scopes(tree):
            scopes.append(
                (
                    path,
                    binding["workflow"],
                    WorkflowDefinition.from_string(binding["definition"]),
                )
            )
        return scopes

    def save(self) -> None:
        """Persist current state to disk.

        Held under the run lock and written atomically (temp file + ``os.replace``)
        so a concurrent fan-out can neither mutate ``step_results`` mid-serialization
        nor leave a reader observing a half-written file. Racing writers only
        contend to be last; they never corrupt.
        """
        runs_dir = self.runs_dir
        runs_dir.mkdir(parents=True, exist_ok=True)

        with self._lock:
            if self._checkpoint_failed:
                from ._execution import CheckpointError

                raise CheckpointError("A previous checkpoint failed; reload the run")
            # Stamp updated_at inside the lock so the timestamp matches the
            # snapshot this thread serializes (concurrent savers don't race it).
            self.updated_at = datetime.now(timezone.utc).isoformat()
            state_data = {
                "run_id": self.run_id,
                "workflow_id": self.workflow_id,
                "checkpoint_schema": self.checkpoint_schema,
                "data_contract_version": self.data_contract_version,
                "installed_workflow_id": self.installed_workflow_id,
                "installed_registry_root": self.installed_registry_root,
                "status": self.status.value,
                "current_step_index": self.current_step_index,
                "current_step_id": self.current_step_id,
                "step_results": self.step_results,
                "workflow_dir": self.workflow_dir,
                "created_at": self.created_at,
                "updated_at": self.updated_at,
                "error": self.error,
                "inputs": self.inputs,
            }
            if self.execution is not None:
                state_data["execution"] = self.execution
            if self.recovery is not None:
                state_data["recovery"] = self.recovery
            state_data["budget"] = dict(self.budget)
            inputs_payload = {"inputs": self.inputs}
            try:
                self._atomic_write_json(runs_dir / "state.json", state_data)
                inputs_key = json.dumps(
                    inputs_payload, sort_keys=True, ensure_ascii=False
                )
                if self._persisted_inputs_json != inputs_key:
                    self._atomic_write_json(runs_dir / "inputs.json", inputs_payload)
                    self._persisted_inputs_json = inputs_key
            except Exception as exc:
                # Only write failures poison the instance. A graceful interrupt
                # (KeyboardInterrupt) propagates unchanged: during step
                # execution, execute()/resume() pause the run and re-save from
                # memory. The setup save before execution is outside that
                # handler; an interrupt after it replaces state.json leaves the
                # run `running`.
                from ._execution import CheckpointError

                self._checkpoint_failed = True
                raise CheckpointError(str(exc)) from exc

    @staticmethod
    def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
        """Write *data* as indented JSON to *path* atomically (temp + ``os.replace``)."""
        fd, tmp = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
        )
        try:
            # Keep non-ASCII text readable in these human-auditable records;
            # backslashreplace writes a lone surrogate as its JSON \u escape.
            with os.fdopen(
                fd, "w", encoding="utf-8", errors="backslashreplace"
            ) as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @classmethod
    def load(cls, run_id: str, project_root: Path) -> RunState:
        """Load a run state from disk.

        Validates ``run_id`` against ``_RUN_ID_PATTERN`` *before* building
        the lookup path. Without this guard, a caller passing a value like
        ``../escape`` (e.g. via ``sdd workflow resume`` CLI argument)
        would interpolate path-traversal segments into
        ``runs_dir`` below, letting ``state_path.exists()`` probe arbitrary
        paths and ``json.load`` read attacker-planted JSON from outside
        the project's ``runs/`` directory. ``__init__`` already runs this
        check on the stored ``state_data["run_id"]``, but that fires
        *after* the file lookup — too late to prevent the disclosure.
        Mirrors the precedent in ``agents._ensure_within_directory``.
        """
        return cls._load(run_id, project_root, validate_execution=True)

    @classmethod
    def _load(
        cls,
        run_id: str,
        project_root: Path,
        *,
        validate_execution: bool = True,
    ) -> RunState:
        cls._validate_run_id(run_id)
        runs_dir = project_root / ".sdd" / "workflows" / "runs" / run_id
        state_path = runs_dir / "state.json"

        try:
            with open(state_path, encoding="utf-8") as f:
                state_data = _safe_json_load(f, f"run state for {run_id}")
        except FileNotFoundError:
            msg = f"Run state not found: {state_path}"
            raise FileNotFoundError(msg)
        if not isinstance(state_data, dict):
            raise ValueError("Invalid run state: expected a JSON object")
        missing_fields = [
            field
            for field in ("run_id", "workflow_id", "status")
            if field not in state_data
        ]
        if missing_fields:
            raise ValueError(
                "Invalid run state: missing required field(s): "
                + ", ".join(missing_fields)
            )
        if state_data["run_id"] != run_id:
            raise ValueError(
                f"Invalid run state: stored run_id {state_data['run_id']!r} "
                f"does not match requested run_id {run_id!r}"
            )

        workflow_id = state_data["workflow_id"]
        if not isinstance(workflow_id, str) or not _ID_PATTERN.fullmatch(
            workflow_id
        ):
            raise ValueError(
                "Invalid run state: 'workflow_id' must be a lowercase "
                "alphanumeric workflow ID with hyphens"
            )

        has_installed_workflow_id = "installed_workflow_id" in state_data
        has_installed_registry_root = "installed_registry_root" in state_data
        if has_installed_workflow_id != has_installed_registry_root:
            raise ValueError(
                "Invalid run state: installed workflow origin fields must "
                "either both be present or both be absent"
            )

        installed_workflow_id = state_data.get("installed_workflow_id")
        installed_registry_root = state_data.get("installed_registry_root")

        step_results = state_data.get("step_results", {})
        if not isinstance(step_results, dict):
            raise ValueError(
                "Invalid run state: 'step_results' must be a JSON object"
            )
        for step_id, result in step_results.items():
            if not isinstance(result, dict):
                raise ValueError(
                    "Invalid run state: step_results record "
                    f"{step_id!r} must be a JSON object"
                )

        state = cls(
            run_id=state_data["run_id"],
            workflow_id=workflow_id,
            project_root=project_root,
            installed_workflow_id=installed_workflow_id,
            installed_registry_root=installed_registry_root,
            installed_origin_tracked=has_installed_workflow_id,
        )
        raw_schema = state_data.get("checkpoint_schema")
        state.checkpoint_schema = (
            raw_schema
            if isinstance(raw_schema, int) and not isinstance(raw_schema, bool)
            else 1
        )
        raw_dcv = state_data.get("data_contract_version")
        state.data_contract_version = (
            raw_dcv
            if isinstance(raw_dcv, int) and not isinstance(raw_dcv, bool)
            else None
        )
        state.status = RunStatus(state_data["status"])

        # Validate the index shape before restoring it. The upper bound cannot
        # be checked until resume() loads the workflow definition and is handled
        # there. Reject bool explicitly because it subclasses int; otherwise a
        # malformed value could fail during slicing or resume from the wrong step.
        current_step_index = state_data.get("current_step_index", 0)
        if (
            isinstance(current_step_index, bool)
            or not isinstance(current_step_index, int)
            or current_step_index < 0
        ):
            raise ValueError(
                "Invalid run state: 'current_step_index' must be a "
                f"non-negative integer, got {current_step_index!r}"
            )
        state.current_step_index = current_step_index
        state.current_step_id = state_data.get("current_step_id")
        state.step_results = step_results
        state.workflow_dir = state_data.get("workflow_dir")
        state.created_at = state_data.get("created_at", "")
        state.updated_at = state_data.get("updated_at", "")
        state.error = state_data.get("error")
        state.execution = state_data.get("execution")
        if "execution" in state_data and validate_execution:
            from ._execution import validate_execution as _validate_execution_tree

            _validate_execution_tree(state.execution)
        if "recovery" in state_data:
            from ._recovery import validate_recovery_state

            state.recovery = validate_recovery_state(state_data["recovery"])
        if "budget" in state_data:
            raw_budget = state_data["budget"]
            if not isinstance(raw_budget, dict):
                raise ValueError("Invalid run state: 'budget' must be a JSON object")
            steps_exec = raw_budget.get("steps_executed", 0)
            max_steps = raw_budget.get("max_steps")
            if isinstance(steps_exec, bool) or not isinstance(steps_exec, int) or steps_exec < 0:
                raise ValueError("Invalid run state: 'budget.steps_executed' must be a non-negative integer")
            if max_steps is not None and (
                isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps < 1
            ):
                raise ValueError("Invalid run state: 'budget.max_steps' must be a positive integer or null")
            budget: dict[str, Any] = {"steps_executed": steps_exec, "max_steps": max_steps}
            if "exhausted" in raw_budget:
                exhausted = raw_budget["exhausted"]
                if not isinstance(exhausted, bool):
                    raise ValueError("Invalid run state: 'budget.exhausted' must be a boolean")
                budget["exhausted"] = exhausted
            if "remaining_state" in raw_budget:
                remaining_state = raw_budget["remaining_state"]
                if not isinstance(remaining_state, dict):
                    raise ValueError("Invalid run state: 'budget.remaining_state' must be a JSON object")
                budget["remaining_state"] = dict(remaining_state)
            state.budget = budget

        inputs_path = runs_dir / "inputs.json"
        if "inputs" not in state_data and inputs_path.exists():
            with open(inputs_path, encoding="utf-8") as f:
                inputs_data = _safe_json_load(f, f"run inputs for {run_id}")
            if not isinstance(inputs_data, dict):
                raise ValueError(
                    "Invalid run inputs: expected a JSON object"
                )
            inputs = inputs_data.get("inputs", {})
            if not isinstance(inputs, dict):
                raise ValueError(
                    "Invalid run inputs: 'inputs' must be a JSON object"
                )
            state.inputs = inputs

        if "inputs" in state_data:
            if not isinstance(state_data["inputs"], dict):
                raise ValueError("Invalid run inputs: 'inputs' must be a JSON object")
            state.inputs = state_data["inputs"]

        return state

    def append_log(self, entry: dict[str, Any]) -> None:
        """Append a log entry to the run log.

        Held under ``_log_lock`` so concurrent fan-out workers serialize their
        list append and ``log.jsonl`` write rather than interleaving lines.
        The checkpoint-failure check shares ``_lock`` with ``save()``, so no
        worker can log once any checkpoint of this run has failed.
        """
        entry["timestamp"] = datetime.now(timezone.utc).isoformat()
        runs_dir = self.runs_dir
        runs_dir.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if self._checkpoint_failed:
                from ._execution import CheckpointError

                raise CheckpointError("A previous checkpoint failed; reload the run")
            with self._log_lock:
                self.log_entries.append(entry)
                with open(
                    runs_dir / "log.jsonl",
                    "a",
                    encoding="utf-8",
                    errors="backslashreplace",
                ) as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# -- Workflow Engine ------------------------------------------------------


class WorkflowEngine:
    """Orchestrator that loads, validates, and executes workflow definitions."""

    def __init__(
        self,
        project_root: Path | None = None,
        *,
        allow_gate_prompt: bool = True,
        gate_trust_anchor: Path | None = None,
    ) -> None:
        self.project_root = project_root or Path(".")
        self.allow_gate_prompt = allow_gate_prompt
        self.gate_trust_anchor = gate_trust_anchor
        self.on_step_start: Any = None  # Callable[[str, str], None] | None
        # Serializes on_step_start so a concurrent fan-out can't interleave the
        # callback's output (the CLI sets it to a console.print lambda). Uncontended
        # for sequential runs.
        self._callback_lock = threading.Lock()
        self._execution_state: ContextVar[RunState | None] = ContextVar(
            "workflow_execution_state", default=None
        )

    def load_workflow(self, source: str | Path) -> WorkflowDefinition:
        """Load a workflow from an installed ID or a local YAML path.

        Parameters
        ----------
        source:
            Either a workflow ID (looked up in the installed workflows
            directory) or a path to a YAML file.

        Returns
        -------
        A parsed ``WorkflowDefinition`` (not yet validated; call
        ``validate_workflow()`` or ``engine.validate()`` separately).

        Raises
        ------
        FileNotFoundError:
            If the workflow file cannot be found.
        ValueError:
            If the workflow YAML is invalid.
        """
        path = Path(source).expanduser()

        # Try as a direct file path first
        if path.suffix.lower() in (".yml", ".yaml") and path.is_file():
            return WorkflowDefinition.from_yaml(path)

        return load_workflow_id(self.project_root, str(source))

    def validate(self, definition: WorkflowDefinition) -> list[str]:
        """Validate a workflow definition."""
        return validate_workflow(definition)

    def execute(
        self,
        definition: WorkflowDefinition,
        inputs: dict[str, Any] | None = None,
        run_id: str | None = None,
        installed_workflow_id: str | None = None,
        installed_registry_root: Path | None = None,
    ) -> RunState:
        """Execute a workflow definition.

        Parameters
        ----------
        definition:
            The validated workflow definition.
        inputs:
            User-provided input values.
        run_id:
            Optional run ID (uses SPECKIT_WORKFLOW_RUN_ID when set, otherwise auto-generated).
        installed_workflow_id, installed_registry_root:
            When the run was started from an installed workflow (as opposed
            to a direct/non-installed YAML source), identifies it and its
            owning registry root so a later ``resume`` can re-check the
            registry's current disabled state before continuing — see
            ``workflow_resume``.

        Returns
        -------
        The final ``RunState`` after execution completes (or pauses).
        """
        self._execution_state.set(None)
        unsupported_fields = _removed_workflow_fields(definition)
        if unsupported_fields:
            raise ValueError(" ".join(unsupported_fields))

        from .._file_policy import prepare_init_root
        from ..file_helper import FileHelper
        from . import STEP_REGISTRY

        effective_run_id = run_id
        if effective_run_id is None:
            env_run_id = os.environ.get("SPECKIT_WORKFLOW_RUN_ID", "").strip()
            if env_run_id:
                effective_run_id = env_run_id

        explicit_run_id = effective_run_id is not None
        if explicit_run_id:
            RunState._validate_run_id(effective_run_id)
        installed_registry_root_str = (
            str(installed_registry_root)
            if installed_registry_root is not None
            else None
        )
        RunState._validate_installed_origin(
            installed_workflow_id, installed_registry_root_str
        )

        # Validate inputs before creating or claiming any run artifacts.
        resolved_inputs = self._resolve_inputs(definition, inputs or {})
        definition_yaml = fast_safe_dump(
            definition.data, sort_keys=False, allow_unicode=True
        )
        workflow_dir = workflow_dir_for(definition)

        storage = Path(".sdd", "workflows")
        runs_root = storage / "runs"
        max_attempts = 1 if explicit_run_id else 32

        prepare_init_root(self.project_root)
        with FileHelper(self.project_root) as files:
            files.mkdir(runs_root, parents=True, exist_ok=True)
            with ExitStack() as run_lock:
                candidate_id: str | None = None
                for _ in range(max_attempts):
                    attempt_id = (
                        effective_run_id
                        if explicit_run_id
                        else str(uuid.uuid4())[:8]
                    )
                    try:
                        run_lock.enter_context(
                            files.exclusive_lock(
                                storage / f".{attempt_id}.lock", blocking=False
                            )
                        )
                    except BlockingIOError:
                        if explicit_run_id:
                            raise ValueError(
                                f"Workflow run {attempt_id!r} already exists or is currently running. "
                                f"Use 'sdd workflow resume {attempt_id}' to continue it or choose a different run ID."
                            ) from None
                        continue
                    try:
                        files.mkdir(runs_root / attempt_id, parents=False, exist_ok=False)
                    except FileExistsError:
                        run_lock.close()
                        if explicit_run_id:
                            raise ValueError(
                                f"Workflow run {attempt_id!r} already exists. "
                                f"Use 'sdd workflow resume {attempt_id}' to continue it or choose a different run ID."
                            ) from None
                        continue
                    # Persist the definition the run was started with. Storage contract
                    # (see RunState.definition_path): read by resume and by
                    # `sdd workflow definition`; do not change location or content.
                    files.create_text(
                        runs_root / attempt_id / "workflow.yml", definition_yaml
                    )
                    candidate_id = attempt_id
                    break
                if candidate_id is None:
                    raise RuntimeError("Could not allocate a unique workflow run ID.")

                state = RunState(
                    run_id=candidate_id,
                    workflow_id=definition.id,
                    project_root=self.project_root,
                    installed_workflow_id=installed_workflow_id,
                    installed_registry_root=installed_registry_root_str,
                )
                self._execution_state.set(state)
                state.inputs = resolved_inputs
                state.workflow_dir = workflow_dir
                if isinstance(definition.max_steps, int) and not isinstance(definition.max_steps, bool) and definition.max_steps >= 1:
                    state.budget = {"steps_executed": 0, "max_steps": definition.max_steps}
                state.status = RunStatus.RUNNING
                state.save()

                context = StepContext(
                    inputs=resolved_inputs,
                    project_root=str(self.project_root),
                    run_id=state.run_id,
                    workflow_dir=workflow_dir,
                    allow_gate_prompt=self.allow_gate_prompt,
                )

                # Execute steps
                try:
                    self._execute_steps(definition.steps, context, state, STEP_REGISTRY)
                except KeyboardInterrupt:
                    state.status = RunStatus.PAUSED
                    state.append_log({"event": "workflow_interrupted"})
                    state.save()
                    return state
                except Exception as exc:
                    if state._checkpoint_failed:
                        raise
                    state.status = RunStatus.FAILED
                    state.error = str(exc)
                    state._recorded_exception = exc
                    state.append_log({"event": "workflow_failed", "error": str(exc)})
                    state.save()
                    raise

                if state.status == RunStatus.RUNNING:
                    state.status = RunStatus.COMPLETED
                state.append_log({"event": "workflow_finished", "status": state.status.value})
                state.save()
                return state

    def resume(
        self,
        run_id: str,
        inputs: dict[str, Any] | None = None,
        *,
        outcome: dict[str, Any] | None = None,
        gate_response: GateResponse | None = None,
    ) -> RunState:
        """Resume a paused or failed workflow run.

        When ``inputs`` is provided, the values are merged over the run's
        persisted inputs and re-resolved through the same typed validation
        path used by :meth:`execute`, so the resumed step sees updated
        workflow inputs. Keys not supplied keep their persisted values; an
        empty/``None`` ``inputs`` leaves the run's inputs unchanged.

        ``outcome`` is a Harness result built by
        :func:`~specify_cli.workflows.handoff.build_outcome`. It must settle
        the run's pending step request; otherwise ``HandoffError`` is raised
        before the run state changes. A gate response must name the current
        gate occurrence and is validated before it can settle that occurrence.
        """
        from ..file_helper import FileHelper

        self._execution_state.set(None)
        RunState._validate_run_id(run_id)
        # Reject pre-upgrade runs strictly read-only BEFORE creating any lock
        # file or touching checkpoint artifacts on disk.
        assert_resumable_checkpoint(
            RunState._load(run_id, self.project_root, validate_execution=False)
        )
        # Keep locks outside checkpoint directories. A rejected resume must
        # leave every run artifact untouched, including on older installs.
        storage = Path(".sdd", "workflows")
        with FileHelper(self.project_root) as files:
            files.stat(storage / "runs" / run_id / "state.json")
            lock_path = storage / f".{run_id}.lock"
            with ExitStack() as run_lock:
                try:
                    run_lock.enter_context(
                        files.exclusive_lock(lock_path, blocking=False)
                    )
                except BlockingIOError:
                    current = RunState._load(
                        run_id, self.project_root, validate_execution=False
                    )
                    if outcome is not None and current.status == RunStatus.PAUSED:
                        run_lock.enter_context(
                            files.exclusive_lock(lock_path, blocking=True)
                        )
                    elif outcome is not None:
                        from .handoff import HandoffError

                        raise HandoffError(
                            f"Run {run_id!r} is currently running in another process; "
                            "concurrent takeover is not allowed."
                        ) from None
                    else:
                        raise ValueError(
                            f"Cannot resume run {run_id!r} with status 'running': "
                            "another executor currently holds this run."
                        ) from None
                return self._resume_locked(run_id, inputs, outcome, gate_response)

    def _resume_locked(
        self, run_id: str, inputs: dict[str, Any] | None, outcome: dict[str, Any] | None,
        gate_response: GateResponse | None,
    ) -> RunState:
        state = RunState.load(run_id, self.project_root)
        self._execution_state.set(state)

        pending_recovery = (
            state.status == RunStatus.PAUSED
            and isinstance(state.recovery, dict)
            and state.recovery.get("status") == "verification_required"
        )
        assessment = None
        if state.status == RunStatus.RUNNING:
            from ._recovery import assess_orphaned_run

            assessment = assess_orphaned_run(state)

        if outcome is not None:
            from .handoff import HandoffError, check_outcome

            if pending_recovery:
                raise HandoffError(
                    f"Run {run_id!r} requires recovery verification before completing step requests."
                )
            check_outcome(
                state,
                outcome,
                allow_orphaned_running=(
                    assessment is not None and assessment.kind == "pending_request"
                ),
                project_root=self.project_root,
            )
        if state.status not in (RunStatus.PAUSED, RunStatus.FAILED, RunStatus.RUNNING):
            msg = f"Cannot resume run {run_id!r} with status {state.status.value!r}."
            raise ValueError(msg)

        if pending_recovery:
            if gate_response is None:
                if inputs:
                    raise ValueError(
                        f"Run {run_id!r} requires --gate-response "
                        f"{state.recovery['gate_id']}=retry|abort before resuming."
                    )
                return state
            if inputs or outcome is not None:
                raise ValueError("A gate response must be submitted by itself.")
            validated_recovery = self._validate_gate_response(state, gate_response)
            if validated_recovery.choice == "abort":
                recovery_record = state.recovery
                state.recovery = {**recovery_record, "status": "aborted", "choice": "abort"}
                state.status = RunStatus.ABORTED
                state.error = (
                    f"Aborted during recovery verification for step "
                    f"{recovery_record['step_id']!r}."
                )
                state.save()
                state.append_log(
                    {
                        "event": "workflow_recovery_aborted",
                        "step_id": recovery_record["step_id"],
                    }
                )
                return state
            gate_response = None
        elif gate_response is not None:
            if inputs or outcome is not None:
                raise ValueError("A gate response must be submitted by itself.")
            if assessment is not None and assessment.kind != "pending_gate":
                raise ValueError(
                    f"Run {run_id!r} has no pending gate matching the response."
                )
            gate_response = self._validate_gate_response(
                state, gate_response, trust_anchor=self.gate_trust_anchor
            )

        # Load the workflow definition — try the persisted copy in the
        # run directory first so resume works even if the original
        # source (e.g. a local YAML path) is no longer available.
        try:
            definition = state.load_definition()
        except FileNotFoundError:
            definition = self.load_workflow(state.workflow_id)

        if _steps_contain_step_type(definition.steps, "shell"):
            raise ValueError(
                f"Run {run_id!r} cannot be resumed (retired step type 'shell' is no longer supported)."
            )

        # RunState.load() rejects a non-int/negative current_step_index but
        # can't check the upper bound — the step count isn't known until the
        # workflow definition is loaded, above. An out-of-range positive
        # index (e.g. a hand-edited state.json) would otherwise slice
        # definition.steps[state.current_step_index:] into an empty list
        # below, silently completing the run without executing any step.
        if state.current_step_index >= len(definition.steps):
            msg = (
                "Invalid run state: 'current_step_index' "
                f"({state.current_step_index}) is out of range for "
                f"workflow {state.workflow_id!r} with {len(definition.steps)} "
                "step(s)."
            )
            raise ValueError(msg)

        if state.execution is not None:
            from ._execution import validate_execution_root

            validate_execution_root(
                state.execution,
                definition.steps,
                state.current_step_index,
            )

        unsupported_fields = _removed_workflow_fields(definition)
        if unsupported_fields:
            raise ValueError(" ".join(unsupported_fields))

        if inputs and assessment is not None and assessment.kind == "verification_required":
            raise ValueError(
                f"Run {run_id!r} has ambiguous side effects and requires recovery "
                "verification before supplying inputs."
            )

        # Merge any newly-supplied inputs over the persisted ones and
        # re-validate through the same typing path as the initial run.
        merged_inputs = (
            self._merge_inputs(definition, state.inputs, inputs)
            if inputs
            else state.inputs
        )

        if assessment is not None:
            from ._recovery import build_recovery_gate, clear_stale_active_flags

            if assessment.kind == "verification_required":
                clear_stale_active_flags(state.execution)
                state.recovery = build_recovery_gate(
                    state.run_id, assessment.ambiguous_steps
                )
                state.status = RunStatus.PAUSED
                state.error = None
                state.current_step_id = state.recovery["step_id"]
                state.save()
                state.append_log(
                    {
                        "event": "workflow_recovery_required",
                        "step_id": state.recovery["step_id"],
                        "ambiguous_steps": state.recovery["ambiguous_steps"],
                    }
                )
                return state
            # Preserve the pending request only when its inputs are unchanged.
            # Otherwise the normal resume path rebinds and re-evaluates it.
            if (
                assessment.kind == "pending_request"
                and outcome is None
                and merged_inputs == state.inputs
            ):
                clear_stale_active_flags(state.execution)
                state.status = RunStatus.PAUSED
                state.error = None
                state.save()
                state.append_log(
                    {
                        "event": "workflow_recovered",
                        "reason": assessment.reason,
                        "kind": assessment.kind,
                    }
                )
                return state
            if assessment.kind == "pending_gate" and gate_response is None and not inputs:
                clear_stale_active_flags(state.execution)
                state.status = RunStatus.PAUSED
                state.error = None
                state.save()
                state.append_log(
                    {
                        "event": "workflow_recovered",
                        "reason": assessment.reason,
                        "kind": assessment.kind,
                    }
                )
                return state
            if assessment.kind == "finalize_completed":
                state.status = RunStatus.COMPLETED
                state.error = None
                state.save()
                state.append_log(
                    {
                        "event": "workflow_finished",
                        "status": state.status.value,
                        "recovered": True,
                    }
                )
                return state
            if assessment.kind == "finalize_aborted":
                clear_stale_active_flags(state.execution)
                state.status = RunStatus.ABORTED
                state.error = assessment.error
                state.save()
                state.append_log(
                    {
                        "event": "workflow_finished",
                        "status": state.status.value,
                        "recovered": True,
                    }
                )
                return state
            clear_stale_active_flags(state.execution)

        recovery_retry_step = None
        if pending_recovery:
            recovery_retry_step = state.recovery["step_id"]
            state.recovery = None

        if inputs:
            state.inputs = merged_inputs

        # Restore context
        context = StepContext(
            inputs=state.inputs,
            steps=state.step_results,
            project_root=str(self.project_root),
            run_id=state.run_id,
            is_resume=True,
            workflow_dir=state.workflow_dir,
            allow_gate_prompt=self.allow_gate_prompt,
        )

        from . import STEP_REGISTRY

        state.error = None
        state.status = RunStatus.RUNNING
        state.save()
        if recovery_retry_step is not None:
            state.append_log(
                {"event": "workflow_recovery_retry", "step_id": recovery_retry_step}
            )
        elif assessment is not None:
            state.append_log(
                {
                    "event": "workflow_recovered",
                    "reason": assessment.reason,
                    "kind": assessment.kind,
                }
            )

        # Resume from the current step — re-execute it so gates
        # can prompt interactively again.
        remaining_steps = definition.steps[state.current_step_index :]
        step_offset = state.current_step_index

        try:
            self._execute_steps(
                remaining_steps, context, state, STEP_REGISTRY,
                step_offset=step_offset,
                rebind=bool(inputs),
                handoff=outcome,
                gate_response=gate_response,
            )
        except KeyboardInterrupt:
            state.status = RunStatus.PAUSED
            state.save()
            state.append_log({"event": "workflow_interrupted"})
            return state
        except Exception as exc:
            if state._checkpoint_failed:
                raise
            state.status = RunStatus.FAILED
            state.error = str(exc)
            state._recorded_exception = exc
            state.save()
            state.append_log({"event": "resume_failed", "error": str(exc)})
            raise

        if state.status == RunStatus.RUNNING:
            state.status = RunStatus.COMPLETED
        state.save()
        state.append_log({"event": "workflow_finished", "status": state.status.value})
        return state

    def _execute_steps(
        self,
        steps: list[dict[str, Any]],
        context: StepContext,
        state: RunState,
        registry: dict[str, Any],
        *,
        step_offset: int = 0,
        rebind: bool = False,
        handoff: dict[str, Any] | None = None,
        gate_response: GateResponse | None = None,
    ) -> None:
        """Execute or resume the persisted tree (legacy indices adapt once)."""
        from ._execution import Execution, active_step, new_execution
        from copy import deepcopy

        if state.execution is None:
            state.execution = new_execution(steps, step_offset, context.steps)
            state.save()
        context.steps = deepcopy(state.execution.get("initial", {}))
        tree = state.execution["sequence"]
        executor = Execution(
            self, state, registry, rebind=rebind, handoff=handoff, gate_response=gate_response,
        )
        try:
            outcome, error = executor.run(
                tree, context, (state.workflow_id,), root=True
            )
        finally:
            active = active_step(state.execution)
            if active is not None:
                state.current_step_id = active[2]
        state.status = RunStatus.RUNNING if outcome == "completed" else RunStatus(outcome)
        state.error = error

    @staticmethod
    def _validate_gate_response(
        state: RunState,
        response: GateResponse,
        *,
        trust_anchor: Path | None = None,
    ) -> GateResponse:
        recovery = getattr(state, "recovery", None)
        if (
            state.status == RunStatus.PAUSED
            and isinstance(recovery, dict)
            and recovery.get("status") == "verification_required"
        ):
            if not response.gate_id or recovery.get("gate_id") != response.gate_id:
                raise ValueError(
                    "The gate response does not match the pending gate. Read workflow next."
                )
            if not isinstance(response.choice, str):
                raise ValueError("A gate response must be text.")
            choice = resolve_choice(response.choice, list(recovery["options"]), False)
            if choice is None:
                raise ValueError(
                    "Invalid gate response. Submit a displayed option or the requested text."
                )
            return GateResponse(response.gate_id, choice)

        from ._execution import active_step

        active = active_step(state.execution) if state.execution is not None else None
        record = (active[1].get("result") or {}) if active is not None else {}
        output = record.get("output", {})
        if (
            active is None
            or record.get("type") != "gate"
            or record.get("status") != "paused"
            or not response.gate_id
            or output.get("gate_id") != response.gate_id
        ):
            raise ValueError("The gate response does not match the pending gate. Read workflow next.")
        if not isinstance(response.choice, str):
            raise ValueError("A gate response must be text.")
        strict_choice = bool(output.get("strict_choice", False))
        require_provenance = bool(output.get("require_provenance", False))
        allow_text = False if strict_choice else bool(output.get("allow_text", False))
        choice = resolve_choice(
            response.choice,
            output["options"],
            allow_text,
            strict_choice=strict_choice,
        )
        if choice is None:
            if strict_choice:
                raise ValueError(
                    "Invalid gate response. Strict choice requires an exact displayed option value "
                    "without extra text, case changes, numeric indices, or multiple values."
                )
            raise ValueError("Invalid gate response. Submit a displayed option or the requested text.")
        provenance: dict[str, Any] | None = None
        if require_provenance and not response.source:
            raise ValueError(
                "This gate requires a cryptographically signed human-selection attestation via "
                "--gate-source <attestation.json> verified against the external trust anchor. "
                "The run remains PAUSED until an out-of-band attested choice is supplied."
            )
        if response.source is not None:
            provenance = validate_gate_source(
                response.source,
                run_id=state.run_id,
                gate_id=response.gate_id,
                step_id=active[2],
                choice=choice,
                expected_prompt_digest=output.get("prompt_digest"),
                expected_binding=(
                    output.get("binding") if isinstance(output.get("binding"), dict) else None
                ),
                expected_binding_digest=(
                    output.get("binding_digest")
                    if isinstance(output.get("binding_digest"), str)
                    else None
                ),
                project_root=state.project_root,
                trust_anchor=trust_anchor,
            )
        return GateResponse(
            response.gate_id,
            choice,
            source=response.source,
            provenance=provenance,
        )

    def _resolve_inputs(
        self,
        definition: WorkflowDefinition,
        provided: dict[str, Any],
    ) -> dict[str, Any]:
        """Resolve workflow inputs against definitions and provided values."""
        resolved: dict[str, Any] = {}
        # execute()/resume() accept UNVALIDATED definitions (load_workflow does
        # not validate). A non-mapping ``inputs:`` block (bare ``inputs:`` ->
        # None, or ``inputs: []``) is stored raw, so iterating ``.items()`` here
        # would crash the run with AttributeError. Treat a non-mapping inputs
        # block as "no inputs"; validate_workflow reports the malformed shape
        # via its own isinstance check.
        if not isinstance(definition.inputs, dict):
            return {}
        for name, input_def in definition.inputs.items():
            if not isinstance(input_def, dict):
                continue
            if name in provided:
                value = provided[name]
            elif "default" in input_def:
                value = input_def["default"]
            elif input_def.get("required", False):
                msg = f"Required input {name!r} not provided."
                raise ValueError(msg)
            else:
                continue

            resolved[name] = self._coerce_input(name, value, input_def)
        return resolved

    def _merge_inputs(
        self,
        definition: WorkflowDefinition,
        previous: dict[str, Any],
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        """Resolve updates over an existing input snapshot."""
        return self._resolve_inputs(definition, {**previous, **updates})

    @staticmethod
    def _coerce_input(
        name: str, value: Any, input_def: dict[str, Any]
    ) -> Any:
        """Coerce a provided input value to the declared type."""
        input_type = input_def.get("type", "string")
        enum_values = input_def.get("enum")

        # ``enum`` must be a list. A scalar (``enum: 5``, ``enum: true``) makes
        # the ``value not in enum_values`` membership test below raise a raw
        # ``TypeError`` ("argument of type 'int' is not ... iterable"), which
        # escapes ``validate_workflow``'s ``except ValueError`` and breaks its
        # "return errors, never raise" contract — and crashes ``_resolve_inputs``
        # outright at run time. A bare string is just as wrong: ``value in "abc"``
        # is a silent substring/character test, not enum membership. Require a
        # list so both forms fail fast with a clear message. ``None`` means "no
        # enum" and is left alone.
        if enum_values is not None and not isinstance(enum_values, list):
            msg = (
                f"Input {name!r} has invalid 'enum': must be a list, got "
                f"{type(enum_values).__name__}."
            )
            raise ValueError(msg)

        if input_type == "number":
            # Reject bools explicitly: ``bool`` is a subclass of ``int`` so
            # ``float(True)`` succeeds and would silently coerce a YAML
            # authoring mistake like ``type: number`` + ``default: true``
            # into ``1``. Fail fast instead.
            if isinstance(value, bool):
                msg = f"Input {name!r} expected a number, got {value!r}."
                raise ValueError(msg)
            try:
                # Preserve integers (including CLI strings) before float can
                # round identifiers or timestamps above 2**53.
                if isinstance(value, (str, int)):
                    try:
                        value = int(value)
                    except ValueError:
                        value = float(value)
                else:
                    value = float(value)
                if value == int(value):
                    value = int(value)
            except (ValueError, TypeError, OverflowError):
                # OverflowError: `int(value)` raises it for an infinite float
                # (e.g. a `default: .inf` authoring mistake), which would
                # otherwise escape validate_workflow's `except ValueError` and
                # break its "return errors, never raise" contract. Surface it as
                # the same clean "expected a number" error as NaN does.
                msg = f"Input {name!r} expected a number, got {value!r}."
                raise ValueError(msg) from None
        elif input_type == "boolean":
            if isinstance(value, str):
                if value.lower() in ("true", "1", "yes"):
                    value = True
                elif value.lower() in ("false", "0", "no"):
                    value = False
                else:
                    msg = f"Input {name!r} expected a boolean, got {value!r}."
                    raise ValueError(msg)
            elif not isinstance(value, bool):
                msg = f"Input {name!r} expected a boolean, got {value!r}."
                raise ValueError(msg)
        elif input_type == "string":
            # Without this, ``type: string`` accepts any Python value
            # (numbers, lists, dicts) because nothing else rejects it —
            # YAML ``default: 5`` would slip through. Require an actual
            # string so authoring mistakes fail at resolve time.
            if not isinstance(value, str):
                msg = f"Input {name!r} expected a string, got {value!r}."
                raise ValueError(msg)

        if enum_values is not None and value not in enum_values:
            msg = (
                f"Input {name!r} value {value!r} not in allowed "
                f"values: {enum_values}."
            )
            raise ValueError(msg)

        return value

    def list_runs(self) -> list[dict[str, Any]]:
        """List all workflow runs in the project."""
        runs_dir = self.project_root / ".sdd" / "workflows" / "runs"
        if not runs_dir.exists():
            return []

        runs: list[dict[str, Any]] = []
        for run_dir in sorted(runs_dir.iterdir()):
            if not run_dir.is_dir():
                continue
            state_path = run_dir / "state.json"
            if state_path.exists():
                try:
                    with open(state_path, encoding="utf-8") as f:
                        state_data = json.load(f)
                except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                    continue
                if not isinstance(state_data, dict) or "run_id" not in state_data:
                    continue
                runs.append(state_data)
        return runs


class WorkflowAbortError(Exception):
    """Raised when a workflow is aborted (e.g., gate rejection)."""
