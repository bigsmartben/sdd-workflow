"""Shared helpers for Spec Kit Python scripts."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


def _trim_trailing_separators(value: Path) -> str:
    text = str(value)
    while len(text) > 1 and text.endswith((os.sep, "/")):
        text = text[:-1]
    return text


def find_specify_root(start_dir: Path | None = None) -> Path | None:
    current = (start_dir or Path.cwd()).resolve()
    while True:
        if (current / ".sdd").is_dir():
            return current
        parent = current.parent
        if parent == current:
            return None
        current = parent


def resolve_specify_init_dir() -> Path:
    raw = os.environ.get("SPECIFY_INIT_DIR", "")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    try:
        init_root = candidate.resolve(strict=True)
    except OSError:
        print(
            f"ERROR: SPECIFY_INIT_DIR does not point to an existing directory: {raw}",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if not init_root.is_dir():
        print(
            f"ERROR: SPECIFY_INIT_DIR does not point to an existing directory: {raw}",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if not (init_root / ".sdd").is_dir():
        print(
            "ERROR: SPECIFY_INIT_DIR is not a Spec Kit project "
            f"(no .sdd/ directory): {init_root}",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return init_root


def get_repo_root(script_file: Path | None = None) -> Path:
    if os.environ.get("SPECIFY_INIT_DIR"):
        return resolve_specify_init_dir()

    specify_root = find_specify_root()
    if specify_root is not None:
        return specify_root

    if script_file is not None:
        script_root = find_specify_root(script_file.resolve().parent)
        if script_root is not None:
            return script_root

        # Installed scripts live at .sdd/scripts/python/<script>.py.
        return script_file.resolve().parents[3]
    return Path.cwd().resolve()


def get_current_branch() -> str:
    return os.environ.get("SPECIFY_FEATURE", "")


def read_feature_json_feature_directory(repo_root: Path) -> str:
    feature_json = repo_root / ".sdd" / "feature.json"
    if not feature_json.is_file():
        return ""
    try:
        data = json.loads(feature_json.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return ""
    value = data.get("feature_directory") if isinstance(data, dict) else None
    return value if isinstance(value, str) else ""


def _json_dump(data: dict[str, str]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


def persist_feature_json(repo_root: Path, feature_dir_value: str) -> None:
    # Strip the repo root prefix lexically so symlinked specs paths remain
    # project-relative instead of persisting machine-specific absolute paths.
    value = feature_dir_value
    relative = Path(value)
    if relative.is_absolute():
        try:
            value = relative.relative_to(repo_root).as_posix()
        except ValueError:
            value = str(relative)

    current = read_feature_json_feature_directory(repo_root)
    if current == value:
        return

    sdd_dir = repo_root / ".sdd"
    sdd_dir.mkdir(parents=True, exist_ok=True)
    (sdd_dir / "feature.json").write_bytes(
        _json_dump({"feature_directory": value}).encode("utf-8")
    )


@dataclass(frozen=True)
class FeaturePaths:
    repo_root: Path
    current_branch: str
    feature_dir: Path
    feature_spec: Path
    prototype: Path
    tasks: Path
    uat: Path


def get_feature_paths(
    *, no_persist: bool = False, script_file: Path | None = None
) -> FeaturePaths:
    repo_root = get_repo_root(script_file)
    current_branch = get_current_branch()

    # SPECIFY_FEATURE_NO_PERSIST is the environment-level equivalent of no_persist=True,
    # letting an orchestrator (multi-agent runner, CI matrix) guarantee that no
    # script invocation in the process tree writes .sdd/feature.json, even
    # scripts that don't pass no_persist themselves (#4128).
    no_persist = no_persist or os.environ.get("SPECIFY_FEATURE_NO_PERSIST", "") in ("1", "true")

    feature_dir_raw = os.environ.get("SPECIFY_FEATURE_DIRECTORY", "")
    if feature_dir_raw:
        feature_dir = Path(feature_dir_raw)
        if not feature_dir.is_absolute():
            feature_dir = repo_root / feature_dir
        if not no_persist:
            persist_feature_json(repo_root, feature_dir_raw)
    elif (repo_root / ".sdd" / "feature.json").is_file():
        stored = read_feature_json_feature_directory(repo_root)
        if not stored:
            print(
                "ERROR: Feature directory not found. Set SPECIFY_FEATURE_DIRECTORY "
                "or ensure .sdd/feature.json contains feature_directory.",
                file=sys.stderr,
            )
            raise SystemExit(1)
        feature_dir = Path(stored)
        if not feature_dir.is_absolute():
            feature_dir = repo_root / feature_dir
    else:
        print(
            "ERROR: Feature directory not found. Set SPECIFY_FEATURE_DIRECTORY "
            "or run the specify command to create .sdd/feature.json.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    if not current_branch:
        current_branch = Path(_trim_trailing_separators(feature_dir)).name

    return FeaturePaths(
        repo_root=repo_root,
        current_branch=current_branch,
        feature_dir=feature_dir,
        feature_spec=feature_dir / "contract.json",
        prototype=feature_dir / "prototype.html",
        tasks=feature_dir / "tasks.json",
        uat=feature_dir / "uat.json",
    )


FORBIDDEN_UAT_EXECUTION_FIELDS = frozenset(
    {
        "status",
        "execution_status",
        "actual_result",
        "actual_results",
        "evidence",
        "evidence_refs",
        "deviation",
        "signoff",
        "signoff_decision",
        "verdict",
        "executed_at",
        "baseline_status",
    }
)
_PLACEHOLDER_REASON_RE = re.compile(r"^(?:N/A|TBD|TODO|\[.*\])$", re.IGNORECASE)


def _prototype_required_from_contract(contract: dict) -> bool:
    """Read structured prototype applicability directly from contract.json v2.0."""
    proto = contract.get("prototype")
    if not isinstance(proto, dict):
        raise ValueError("contract.json requires a 'prototype' object")
    applicability = proto.get("applicability")
    if applicability == "REQUIRED":
        return True
    if applicability != "NOT_APPLICABLE":
        raise ValueError(
            "prototype Applicability in contract.json must be REQUIRED or NOT_APPLICABLE"
        )
    reason = proto.get("reason")
    if (
        not isinstance(reason, str)
        or not reason.strip()
        or _PLACEHOLDER_REASON_RE.fullmatch(reason.strip())
    ):
        raise ValueError(
            "NOT_APPLICABLE requires a concrete prototype Reason in contract.json"
        )
    if proto.get("path") is not None:
        raise ValueError("NOT_APPLICABLE prototype in contract.json must not declare path")
    return False


def _uat_required_from_contract(contract: dict) -> bool:
    """Read structured UAT applicability directly from contract.json v2.0."""
    uat = contract.get("uat")
    if not isinstance(uat, dict):
        raise ValueError("contract.json requires a 'uat' object")
    applicability = uat.get("applicability")
    if applicability == "REQUIRED":
        uat_path = uat.get("path")
        if isinstance(uat_path, str) and uat_path.lower().endswith(".md"):
            raise ValueError(
                f"LEGACY_DATA_PROTOCOL: contract.json uat.path {uat_path!r} must point to uat.json, not Markdown"
            )
        return True
    if applicability != "NOT_APPLICABLE":
        raise ValueError(
            "uat.applicability in contract.json must be REQUIRED or NOT_APPLICABLE"
        )
    reason = uat.get("reason")
    if (
        not isinstance(reason, str)
        or not reason.strip()
        or _PLACEHOLDER_REASON_RE.fullmatch(reason.strip())
    ):
        raise ValueError("NOT_APPLICABLE uat requires a concrete reason in contract.json")
    return False


def _validate_uat_json_file(uat_path: Path) -> None:
    dc = _import_data_contracts()
    raw = uat_path.read_bytes()
    try:
        doc = dc.load_strict_json_bytes(raw, uat_path.name)
    except ValueError as exc:
        raise ValueError(f"uat.json is not valid strict JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError("uat.json must contain a JSON object")
    if doc.get("schema_version") != dc.UAT_SCHEMA_VERSION:
        raise ValueError(
            f"UNSUPPORTED_CONTRACT_VERSION: uat.json schema_version must be "
            f"{dc.UAT_SCHEMA_VERSION!r}, got {doc.get('schema_version')!r}"
        )
    if doc.get("artifact") != "uat-expectation":
        raise ValueError("uat.json must declare artifact='uat-expectation'")
    for forbidden in sorted(FORBIDDEN_UAT_EXECUTION_FIELDS.intersection(doc)):
        raise ValueError(f"uat.json must be expectation-only and must not declare {forbidden!r}")
    scenarios = doc.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("uat.json must declare at least one UAT scenario")
    for idx, sc in enumerate(scenarios):
        if not isinstance(sc, dict):
            raise ValueError(f"uat.json scenarios[{idx}] must be a JSON object")
        for forbidden in sorted(FORBIDDEN_UAT_EXECUTION_FIELDS.intersection(sc)):
            raise ValueError(f"uat.json must be expectation-only and must not declare {forbidden!r}")


def validate_contract(paths: FeaturePaths) -> list[Path]:
    """Validate structured JSON contract inputs for task setup and downstream checks."""
    dc = _import_data_contracts()

    def require(path: Path) -> None:
        if not path.is_file():
            raise ValueError(f"{path.name} not found in {paths.feature_dir}")
        if path.stat().st_size == 0:
            raise ValueError(f"{path.name} is empty in {paths.feature_dir}")

    legacy_spec = paths.feature_dir / "spec.md"
    legacy_uat = paths.feature_dir / "uat.md"
    if not paths.feature_spec.is_file() and legacy_spec.exists():
        raise ValueError(
            f"LEGACY_DATA_PROTOCOL: legacy spec.md found in {paths.feature_dir}; "
            "contract.json (schema_version 2.0) is required"
        )
    require(paths.feature_spec)
    if legacy_spec.exists() or legacy_spec.is_symlink():
        raise ValueError(
            f"MIXED_LEGACY_ARTIFACTS: legacy spec.md coexists with contract.json in {paths.feature_dir}"
        )

    try:
        contract_doc = dc.load_strict_json_bytes(
            paths.feature_spec.read_bytes(), paths.feature_spec.name
        )
    except ValueError as exc:
        raise ValueError(f"contract.json is not valid strict JSON: {exc}") from exc
    if not isinstance(contract_doc, dict):
        raise ValueError("contract.json must contain a JSON object")
    if contract_doc.get("schema_version") != dc.CONTRACT_SCHEMA_VERSION:
        raise ValueError(
            f"UNSUPPORTED_CONTRACT_VERSION: contract.json schema_version must be "
            f"{dc.CONTRACT_SCHEMA_VERSION!r}, got {contract_doc.get('schema_version')!r}"
        )
    if contract_doc.get("artifact") != "requirement-contract":
        raise ValueError("contract.json must declare artifact='requirement-contract'")
    if "spec_path" in contract_doc or "ids" in contract_doc:
        raise ValueError("contract.json v2.0 must not declare legacy 'spec_path' or manual 'ids'")

    files = [paths.feature_spec]
    if _prototype_required_from_contract(contract_doc):
        require(paths.prototype)
        files.append(paths.prototype)
    elif paths.prototype.exists() or paths.prototype.is_symlink():
        raise ValueError("prototype.html conflicts with NOT_APPLICABLE in contract.json")

    if _uat_required_from_contract(contract_doc):
        if not paths.uat.is_file() and legacy_uat.exists():
            raise ValueError(
                f"LEGACY_DATA_PROTOCOL: legacy uat.md found in {paths.feature_dir}; uat.json is required"
            )
        require(paths.uat)
        if legacy_uat.exists() or legacy_uat.is_symlink():
            raise ValueError(
                f"MIXED_LEGACY_ARTIFACTS: legacy uat.md coexists with uat.json in {paths.feature_dir}"
            )
        _validate_uat_json_file(paths.uat)
        files.append(paths.uat)
    elif paths.uat.exists() or paths.uat.is_symlink():
        raise ValueError("uat.json conflicts with NOT_APPLICABLE uat in contract.json")
    return files


_SAFE_COMPONENT_PATTERN = re.compile(r"[a-z0-9-]+")


def _is_safe_component(value: object) -> bool:
    return (
        isinstance(value, str)
        and _SAFE_COMPONENT_PATTERN.fullmatch(value) is not None
    )


JSON_DATA_TEMPLATES = frozenset({"spec-template", "uat-template", "tasks-template"})


class TemplateResolutionError(RuntimeError):
    """Raised when a resolved template layer cannot be read or uses an incompatible legacy override."""


def _import_data_contracts():
    try:
        import data_contracts
        return data_contracts
    except ImportError:
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import data_contracts
        return data_contracts


def resolve_template(template_name: str, repo_root: Path) -> Path | None:
    """Resolve a template name to a file path.

    JSON data-contract templates resolve ``.json`` exclusively and fail closed
    when an incompatible legacy ``.md`` override is present. Markdown templates
    continue resolving ``.md``:
      1. .sdd/templates/overrides/<name>.<ext> (project override)
      2. .sdd/templates/<name>.<ext> (core)
    """
    if not _is_safe_component(template_name):
        return None

    base = repo_root / ".sdd" / "templates"
    if template_name in JSON_DATA_TEMPLATES:
        legacy_override = base / "overrides" / f"{template_name}.md"
        if legacy_override.exists() or legacy_override.is_symlink():
            raise TemplateResolutionError(
                f"Incompatible legacy Markdown override '{legacy_override.name}' found for JSON "
                f"data contract template '{template_name}'; migrate to '{template_name}.json'."
            )
        for candidate in (
            base / "overrides" / f"{template_name}.json",
            base / f"{template_name}.json",
        ):
            if candidate.is_file():
                return candidate
        return None

    for candidate in (
        base / "overrides" / f"{template_name}.md",
        base / f"{template_name}.md",
    ):
        if candidate.is_file():
            return candidate
    return None


def resolve_template_content(template_name: str, repo_root: Path) -> str | None:
    """Return the verbatim UTF-8 content of the resolved template, if any."""
    path = resolve_template(template_name, repo_root)
    if path is None:
        return None
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise TemplateResolutionError(
            f"Failed to read template layer for '{template_name}': {exc}"
        ) from exc
    if template_name in JSON_DATA_TEMPLATES:
        dc = _import_data_contracts()
        try:
            dc.validate_json_template_bytes(template_name, raw)
        except ValueError as exc:
            raise TemplateResolutionError(
                f"Invalid JSON template '{template_name}' at {path}: {exc}"
            ) from exc
    return text


def format_speckit_command(command_name: str, repo_root: Path | None = None) -> str:
    """Return the canonical Spec Kit operation ID (``speckit.<name>``) for a command."""
    name = command_name.lstrip("/")
    if name.startswith(("speckit.", "speckit-")):
        name = name[len("speckit.") :]
    elif name.startswith("sdd-"):
        name = name[len("sdd-") :]
    return f"speckit.{name.replace('-', '.')}"
