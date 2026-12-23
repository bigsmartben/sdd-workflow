"""Command steps request an operation from the mapped native Role in the Harness."""

from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path
from typing import Any

from specify_cli.core.roles import RoleRegistry, load_role_registry
from specify_cli.file_helper import FileHelper, FileHelperError
from ...base import StepBase, StepContext, StepResult, StepStatus
from ...expressions import evaluate_expression
from ...handoff import handoff_step, unsupported_step_fields

_ALLOWED_BINDING_KEYS = frozenset({"input_files", "authorization", "scope", "assignment"})


def _load_registry(project_root: Path | None = None) -> RoleRegistry:
    """Load roles.json from the project's .sdd/contracts when installed, else packaged Core."""
    if project_root is not None:
        try:
            with FileHelper(project_root) as files:
                if files.directory_exists(".sdd/contracts"):
                    try:
                        st = files.stat(".sdd/contracts/roles.json")
                    except FileNotFoundError:
                        st = None
                    if st is not None and stat.S_ISREG(st.st_mode):
                        return load_role_registry(files.canonical_root / ".sdd" / "contracts")
        except (FileHelperError, OSError):
            pass
    return load_role_registry()


def _coerce_input_files(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if isinstance(item, str) and item.strip()]
        return [text]
    if isinstance(value, list):
        return [str(item).strip() for item in value if isinstance(item, str) and item.strip()]
    return []


def _eval_binding_value(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    if isinstance(value, dict):
        return {k: _eval_binding_value(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [_eval_binding_value(item, context) for item in value]
    return value


def _hash_input_files(project_root: Path | None, input_files: list[str]) -> dict[str, str]:
    if project_root is None or not input_files:
        return {}
    digests: dict[str, str] = {}
    try:
        with FileHelper(project_root) as files:
            for rel in sorted(set(input_files)):
                path = Path(rel)
                if path.is_absolute() or ".." in path.parts:
                    continue
                try:
                    st = files.stat(path)
                except (FileNotFoundError, FileHelperError, NotADirectoryError):
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                try:
                    with files.open_read(path) as stream:
                        digests[path.as_posix()] = (
                            "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
                        )
                except (FileNotFoundError, FileHelperError, OSError):
                    continue
    except (FileHelperError, OSError):
        return {}
    return digests


class CommandStep(StepBase):
    type_key = "command"

    @staticmethod
    def _resolve_role_and_mode(
        command: str,
        raw_mode: Any,
        raw_role: Any = None,
        *,
        project_root: Path | None = None,
        registry: RoleRegistry | None = None,
    ) -> tuple[str, str | None, RoleRegistry | None]:
        """Resolve canonical ``(role, effective_mode, registry)`` for *command*."""
        if command.startswith("speckit."):
            reg = registry if registry is not None else _load_registry(project_root)
            mode = raw_mode if isinstance(raw_mode, str) and raw_mode.strip() else None
            role, effective_mode = reg.validate_operation_and_mode(command, mode)
            if isinstance(raw_role, str) and raw_role.strip() and raw_role != role:
                raise ValueError(
                    f"Command {command!r} binds exclusively to Role {role!r}, not {raw_role!r}."
                )
            return role, effective_mode, reg
        role = (
            raw_role.strip()
            if isinstance(raw_role, str) and raw_role.strip()
            else command.replace(".", "-")
        )
        mode = raw_mode.strip() if isinstance(raw_mode, str) and raw_mode.strip() else None
        return role, mode, None

    @classmethod
    def _errors(
        cls, config: dict[str, Any], *, project_root: Path | None = None
    ) -> list[str]:
        errors = unsupported_step_fields(config)
        command = config.get("command")
        if not isinstance(command, str) or not command.strip():
            errors.append("'command' must be a non-empty string")
            return errors
        if not isinstance(config.get("input", {}), dict):
            errors.append("'input' must be a mapping")
        if "binding" in config:
            binding = config["binding"]
            if not isinstance(binding, dict):
                errors.append("'binding' must be a mapping")
            else:
                unknown_keys = sorted(
                    k for k in binding if not isinstance(k, str) or k not in _ALLOWED_BINDING_KEYS
                )
                if unknown_keys:
                    errors.append(
                        f"unknown 'binding' key(s) {unknown_keys!r}; allowed: {sorted(_ALLOWED_BINDING_KEYS)}"
                    )
        if "mode" in config and (
            not isinstance(config["mode"], str) or not config["mode"].strip()
        ):
            errors.append("'mode' must be a non-empty string")
        if "role" in config and (
            not isinstance(config["role"], str) or not config["role"].strip()
        ):
            errors.append("'role' must be a non-empty string")
        if not errors:
            cmd_name = command.strip()
            try:
                _, effective_mode, reg = cls._resolve_role_and_mode(
                    cmd_name, config.get("mode"), config.get("role"), project_root=project_root
                )
            except ValueError as exc:
                errors.append(str(exc))
            else:
                if reg is not None and effective_mode is not None:
                    declared = config.get("outcomes")
                    if isinstance(declared, list) and declared:
                        mode_spec = reg.commands[cmd_name].modes[effective_mode]
                        allowed = set(mode_spec.outcomes)
                        invalid = [item for item in declared if item not in allowed]
                        if invalid:
                            errors.append(
                                f"Command {cmd_name!r} mode {effective_mode!r} declares unsupported "
                                f"outcome(s) {invalid!r}; allowed by roles.json: {list(mode_spec.outcomes)}"
                            )
        return errors

    def validate(self, config: dict[str, Any]) -> list[str]:
        return [*super().validate(config), *self._errors(config)]

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        project_root = Path(context.project_root) if context.project_root else None
        errors = self._errors(config, project_root=project_root)
        if errors:
            return StepResult(StepStatus.FAILED, error="; ".join(errors))
        command = config["command"].strip()
        role, effective_mode, _ = self._resolve_role_and_mode(
            command, config.get("mode"), config.get("role"), project_root=project_root
        )
        inputs = {
            key: evaluate_expression(value, context)
            for key, value in config.get("input", {}).items()
        }
        args = inputs.get("args")
        base_output: dict[str, Any] = {
            "command": command,
            "role": role,
            "input": inputs,
        }
        if effective_mode is not None:
            base_output["mode"] = effective_mode

        input_versions: dict[str, str] | None = None
        authorization: Any = None
        scope: Any = None
        assignment: Any = None
        raw_binding = config.get("binding")
        if isinstance(raw_binding, dict):
            evaluated = _eval_binding_value(raw_binding, context)
            if "input_files" in evaluated:
                try:
                    files_list = _coerce_input_files(evaluated["input_files"])
                except (ValueError, json.JSONDecodeError) as exc:
                    return StepResult(
                        StepStatus.FAILED,
                        error=f"Invalid 'binding.input_files': {exc}",
                    )
                hashed = _hash_input_files(project_root, files_list)
                if hashed:
                    input_versions = hashed
            if "authorization" in evaluated and evaluated["authorization"] not in (None, ""):
                authorization = evaluated["authorization"]
            if "scope" in evaluated and evaluated["scope"] not in (None, ""):
                scope = evaluated["scope"]
            if "assignment" in evaluated and evaluated["assignment"] not in (None, ""):
                assignment = evaluated["assignment"]

        return handoff_step(
            config,
            context,
            kind="command",
            base_output=base_output,
            operation=command,
            role=role,
            mode=effective_mode,
            args="" if args is None else str(args),
            input_versions=input_versions,
            authorization=authorization,
            scope=scope,
            assignment=assignment,
        )
