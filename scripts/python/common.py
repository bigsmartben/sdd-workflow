"""Shared helpers for Spec Kit Python scripts."""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterator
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
        feature_spec=feature_dir / "spec.md",
        prototype=feature_dir / "prototype.html",
        tasks=feature_dir / "tasks.md",
        uat=feature_dir / "uat.md",
    )


def _prototype_required(spec: str) -> bool:
    """Only an explicit, justified declaration can change the legacy default."""
    # Ignore template notes and fenced examples. Only top-level fields in
    # the Prototype Contract section belong to the machine-readable contract.
    in_contract = False
    seen_contract = False
    fence = ""
    fields: dict[str, str] = {}
    for line in re.sub(r"<!--.*?(?:-->|\Z)", "", spec, flags=re.S).splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = ""
            continue
        opening = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if opening:
            fence = opening[1]
            continue
        if re.match(r"^#{1,6}\s", line):
            heading = line.rstrip()
            in_contract = heading == "## Prototype Contract" or (
                heading.startswith("## Prototype Contract *(")
                and heading.endswith(")*")
            )
            if in_contract:
                if seen_contract:
                    raise ValueError("duplicate Prototype Contract in spec.md")
                seen_contract = True
        if in_contract:
            field = re.fullmatch(r"- \*\*(Applicability|Reason)\*\*:\s*(.*)", line)
            if field:
                if field[1] in fields:
                    raise ValueError(f"duplicate prototype {field[1]} in spec.md")
                fields[field[1]] = field[2].strip()

    applicability = fields.get("Applicability", "REQUIRED")
    if applicability == "REQUIRED":
        return True
    if applicability != "NOT_APPLICABLE":
        raise ValueError("prototype Applicability in spec.md must be REQUIRED or NOT_APPLICABLE")
    reason = fields.get("Reason", "")
    if not reason or reason.upper() in {"N/A", "TBD", "TODO"} or re.fullmatch(r"\[.*\]", reason):
        raise ValueError("NOT_APPLICABLE requires a concrete prototype Reason in spec.md")
    return False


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


def uat_execution_fields(uat_text: str) -> Iterator[tuple[int, str]]:
    """Find execution fields in Markdown UAT metadata and scenario lists."""
    lines = uat_text.lstrip("\ufeff").splitlines()
    offset = 0
    if lines and lines[0].strip() == "---":
        close = next((idx for idx in range(1, len(lines)) if lines[idx].strip() == "---"), None)
        if close is not None:
            for line_no, line in enumerate(lines[1:close], start=2):
                match = re.match(r"""^\s*["']?([A-Za-z_][A-Za-z0-9_ -]*?)["']?\s*:""", line)
                if match and _is_uat_execution_field(match[1]):
                    yield line_no, match[1]
            offset = close + 1

    body = "\n".join(lines[offset:])
    visible = re.sub(r"<!--.*?(?:-->|\Z)", lambda match: "\n" * match[0].count("\n"), body, flags=re.S)
    fence = ""
    for line_no, line in enumerate(visible.splitlines(), start=offset + 1):
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence) + fence[0] + r"*\s*", line):
                fence = ""
            continue
        opening = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if opening:
            fence = opening[1]
            continue
        match = re.match(r"^\s*[-*+]\s+\*\*([^*]+)\*\*\s*:", line)
        if match and _is_uat_execution_field(match[1]):
            yield line_no, match[1]


def _is_uat_execution_field(field: str) -> bool:
    return re.sub(r"[\s-]+", "_", field.strip().lower()) in FORBIDDEN_UAT_EXECUTION_FIELDS


def validate_contract(paths: FeaturePaths) -> list[Path]:
    """Validate frozen inputs for both task setup and downstream checks."""

    def require(path: Path) -> None:
        if not path.is_file():
            raise ValueError(f"{path.name} not found in {paths.feature_dir}")
        if path.stat().st_size == 0:
            raise ValueError(f"{path.name} is empty in {paths.feature_dir}")

    require(paths.feature_spec)
    files = [paths.feature_spec]
    if _prototype_required(paths.feature_spec.read_text(encoding="utf-8-sig")):
        require(paths.prototype)
        files.append(paths.prototype)
    elif paths.prototype.exists():
        raise ValueError("prototype.html conflicts with NOT_APPLICABLE in spec.md")
    require(paths.uat)
    forbidden = next(uat_execution_fields(paths.uat.read_text(encoding="utf-8-sig")), None)
    if forbidden:
        _, field = forbidden
        raise ValueError(f"uat.md must be expectation-only and must not declare {field!r}")
    files.append(paths.uat)
    return files


_SAFE_COMPONENT_PATTERN = re.compile(r"[a-z0-9-]+")


def _is_safe_component(value: object) -> bool:
    return (
        isinstance(value, str)
        and _SAFE_COMPONENT_PATTERN.fullmatch(value) is not None
    )


class TemplateResolutionError(RuntimeError):
    """Raised when a resolved template layer cannot be read."""


def resolve_template(template_name: str, repo_root: Path) -> Path | None:
    """Resolve a template name to a file path.

    Order:
      1. .sdd/templates/overrides/<name>.md (project override)
      2. .sdd/templates/<name>.md (core)
    """
    if not _is_safe_component(template_name):
        return None

    base = repo_root / ".sdd" / "templates"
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
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise TemplateResolutionError(
            f"Failed to read template layer for '{template_name}': {exc}"
        ) from exc


def format_speckit_command(command_name: str, repo_root: Path | None = None) -> str:
    """Return the canonical Spec Kit operation ID (``speckit.<name>``) for a command."""
    name = command_name.lstrip("/")
    if name.startswith(("speckit.", "speckit-")):
        name = name[len("speckit.") :]
    elif name.startswith("sdd-"):
        name = name[len("sdd-") :]
    return f"speckit.{name.replace('-', '.')}"
