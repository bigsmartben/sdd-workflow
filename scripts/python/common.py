"""Shared helpers for SDD Workflow Python scripts."""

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


def find_sdd_root(start_dir: Path | None = None) -> Path | None:
    current = (start_dir or Path.cwd()).resolve()
    while True:
        if (current / ".sdd").is_dir():
            return current
        parent = current.parent
        if parent == current:
            return None
        current = parent


def resolve_sdd_init_dir() -> Path:
    raw = os.environ.get("SDD_INIT_DIR", "")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    try:
        init_root = candidate.resolve(strict=True)
    except OSError:
        print(
            f"ERROR: SDD_INIT_DIR does not point to an existing directory: {raw}",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if not init_root.is_dir():
        print(
            f"ERROR: SDD_INIT_DIR does not point to an existing directory: {raw}",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if not (init_root / ".sdd").is_dir():
        print(
            "ERROR: SDD_INIT_DIR is not a SDD Workflow project "
            f"(no .sdd/ directory): {init_root}",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return init_root


def get_repo_root(script_file: Path | None = None) -> Path:
    if os.environ.get("SDD_INIT_DIR"):
        return resolve_sdd_init_dir()

    sdd_root = find_sdd_root()
    if sdd_root is not None:
        return sdd_root

    if script_file is not None:
        script_root = find_sdd_root(script_file.resolve().parent)
        if script_root is not None:
            return script_root

        # Installed scripts live at .sdd/scripts/python/<script>.py.
        return script_file.resolve().parents[3]
    return Path.cwd().resolve()


def get_current_branch() -> str:
    return os.environ.get("SDD_FEATURE", "")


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

    # SDD_FEATURE_NO_PERSIST is the environment-level equivalent of no_persist=True,
    # letting an orchestrator (multi-agent runner, CI matrix) guarantee that no
    # script invocation in the process tree writes .sdd/feature.json, even
    # scripts that don't pass no_persist themselves (#4128).
    no_persist = no_persist or os.environ.get("SDD_FEATURE_NO_PERSIST", "") in ("1", "true")

    feature_dir_raw = os.environ.get("SDD_FEATURE_DIRECTORY", "")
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
                "ERROR: Feature directory not found. Set SDD_FEATURE_DIRECTORY "
                "or ensure .sdd/feature.json contains feature_directory.",
                file=sys.stderr,
            )
            raise SystemExit(1)
        feature_dir = Path(stored)
        if not feature_dir.is_absolute():
            feature_dir = repo_root / feature_dir
    else:
        print(
            "ERROR: Feature directory not found. Set SDD_FEATURE_DIRECTORY "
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


JSON_DATA_TEMPLATES = frozenset({
    "governance-template",
    "spec-template",
    "uat-template",
    "tasks-template",
    "research-template",
    "explore-template",
    "refactor-template",
    "bug-template",
    "acceptance-template",
})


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
    """Resolve a template name under .sdd/templates/overrides/ then .sdd/templates/."""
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


def format_sdd_command(command_name: str, repo_root: Path | None = None) -> str:
    """Return the canonical SDD Workflow operation ID (``sdd.<name>``) for a command."""
    name = command_name.lstrip("/")
    if name.startswith(("sdd.", "sdd-")):
        name = name[len("sdd.") :]
    return f"sdd.{name.replace('-', '.')}"


def resolve_work_package_context(
    root: Path,
    *,
    refactor_package: str | None = None,
    explore_dir: str | None = None,
    bug_package: str | None = None,
    require_tasks: bool = False,
    in_progress: bool = False,
    authorization_path: str | None = None,
    require_authorization: bool = True,
) -> dict[str, object]:
    """Unified non-Feature context resolver for refactor, explore, and bug packages."""
    from pathlib import PurePosixPath
    from contract_check import (
        DIGEST_RE, check_evidence, checked_regular_file, load_strict_json, require_governance,
        sha256_digest, validate_contract as cc_validate_contract, verify_authorization,
        _is_symlink_or_reparse, validate_rel_path,
    )

    def _doc(ref: str) -> dict:
        d = load_strict_json(checked_regular_file(root, ref))
        if not isinstance(d, dict):
            raise ValueError(f"{ref} must contain a JSON object")
        return d

    def _ok(res: dict) -> None:
        if not res["valid"]:
            v = res["violations"][0]
            raise ValueError(f"{v['code']}: {v['message']}")

    def _refs(val: object, field: str) -> list[str]:
        if not isinstance(val, list) or not all(isinstance(i, str) and i for i in val) or len(set(val)) != len(val):
            raise ValueError(f"{field} must be a list of distinct project-relative references")
        return val

    def _tasks_info(directory: PurePosixPath, must_exist: bool) -> tuple[Path, list[str]]:
        tref = (directory / "tasks.json").as_posix()
        leg = root / (directory / "tasks.md").as_posix()
        try:
            tp = checked_regular_file(root, tref)
            if leg.exists() or leg.is_symlink():
                raise ValueError(f"MIXED_LEGACY_ARTIFACTS: both {tref} and tasks.md exist")
            return tp, ["tasks.json"]
        except FileNotFoundError:
            if must_exist:
                if leg.exists() or leg.is_symlink():
                    raise ValueError(f"LEGACY_DATA_PROTOCOL: legacy tasks.md found in {directory.as_posix()}; tasks.json is required") from None
                raise ValueError(f"Run sdd.tasks (sdd-planner) to create {tref} before proceeding") from None
            return root / tref, []

    if explore_dir is not None:
        norm = explore_dir.rstrip("/")
        m = re.fullmatch(r"tests/explore/(EXP-[0-9]{3,})-[a-z0-9-]+", norm)
        if not m:
            raise ValueError("Expected tests/explore/<EXP-###>-<slug>")
        validate_rel_path(norm)
        cur = root
        if _is_symlink_or_reparse(cur):
            raise ValueError(f"Project root is a symlink: {cur}")
        for part in norm.split("/"):
            cur = cur / part
            if not cur.exists() and not cur.is_symlink():
                raise ValueError(f"Directory not found: {norm}")
            if _is_symlink_or_reparse(cur) or not cur.is_dir():
                raise ValueError(f"Expected non-symlink directory: {norm}")
        cur.resolve().relative_to(root.resolve())
        tp, avail = _tasks_info(PurePosixPath(norm), require_tasks)
        return {"CONTEXT_KIND": "explore", "EXPERIMENT_ID": m.group(1), "EXPLORE_DIR": str(cur), "TASKS": str(tp), "AVAILABLE_DOCS": avail}

    if refactor_package is not None:
        from data_contracts import refactor_errors
        from sdd_conditions import target_criteria

        pkg = _doc(refactor_package)
        errors = refactor_errors(root, refactor_package, pkg)
        if errors:
            raise ValueError(errors[0]["message"])
        rid, rev = pkg["package_id"], pkg["revision"]
        bver = pkg.get("baseline_product_version")
        if not isinstance(bver, str) or not bver.strip():
            raise ValueError("baseline_product_version must be a non-empty version ID")
        scope_obj = pkg["scope"]
        incl = _refs(scope_obj.get("included"), "included")
        excl = _refs(scope_obj.get("excluded"), "excluded")
        baselines = _refs(pkg.get("baseline_records"), "baseline_records")
        contracts = _refs(pkg.get("contracts"), "contracts")
        for ref in baselines + contracts:
            if pkg["content_digests"].get(ref) != sha256_digest(checked_regular_file(root, ref)):
                raise ValueError(f"CONTENT_DIGEST_MISMATCH: bind the reviewed digest of {ref}")
        if len(baselines) != 2:
            raise ValueError("Work package requires one record for each of its two baselines")
        d = PurePosixPath(refactor_package).parent
        auth_ref = ""
        if require_authorization:
            auth_ref = (authorization_path or (pkg.get("authorization") if isinstance(pkg.get("authorization"), str) else "") or (d / "authorization.json").as_posix()).strip()
            auth = _doc(auth_ref)
            _ok(verify_authorization(root, auth, required_kind="REFACTOR_AUTHORIZATION", object_id=rid, version=rev))
            auth_inc = auth["scope"]["included"]
            if not set(auth_inc) <= set(incl) or not set(excl) <= set(auth["scope"]["excluded"]):
                raise ValueError("REFACTOR_AUTHORIZATION scope must match the reviewed work package scope")
            if auth["target"].get("object_kind") not in ("refactor_proposal", "work_package"):
                raise ValueError("REFACTOR_AUTHORIZATION must target the refactor proposal")
            req_digs = {refactor_package, *baselines, *contracts}
            if not req_digs <= auth["target"]["content_digests"].keys():
                raise ValueError("REFACTOR_AUTHORIZATION must bind the package, both baselines, and contract records")
        recs = [_doc(b) for b in baselines]
        smaps = [r["version_binding"]["source_digests"] if isinstance(r.get("version_binding"), dict) and isinstance(r["version_binding"].get("source_digests"), dict) else {} for r in recs]
        confirmed: dict[str, str] = {}
        mw_ref = (d / "migration-writes.json").as_posix()
        if require_authorization:
            try:
                mw = _doc(mw_ref)
                if mw.get("authorization_digest") != sha256_digest(checked_regular_file(root, auth_ref)):
                    raise ValueError(f"STALE_EVIDENCE: {mw_ref} does not bind the current authorization")
                writes = mw.get("writes")
                if not isinstance(writes, dict) or not writes:
                    raise ValueError(f"INVALID_MIGRATION_WRITES: {mw_ref} requires a non-empty writes map")
                for wp, tr in writes.items():
                    if not isinstance(tr, dict) or tr.keys() != {"before", "after"}:
                        raise ValueError(f"INVALID_MIGRATION_WRITES: {wp!r} requires before and after digests")
                    bef, aft = tr["before"], tr["after"]
                    if not isinstance(bef, str) or not DIGEST_RE.fullmatch(bef) or (aft is not None and (not isinstance(aft, str) or not DIGEST_RE.fullmatch(aft))) or bef == aft:
                        raise ValueError(f"INVALID_MIGRATION_WRITES: invalid digest transition for {wp!r}")
                    if not any(sm.get(wp) == bef for sm in smaps):
                        raise ValueError(f"INVALID_MIGRATION_WRITES: {wp!r} does not match an approved source baseline")
                    norm_w = wp.casefold() if sys.platform == "win32" else wp
                    def _match(sc: list[str]) -> bool:
                        return any(e == "ALL" or norm_w == (e.casefold() if sys.platform == "win32" else e).rstrip("/") or norm_w.startswith((e.casefold() if sys.platform == "win32" else e).rstrip("/") + "/") for e in sc)
                    writable = [p for key in auth_inc for p in pkg["targets"][key]["paths"]]
                    if not _match(writable) or _match(auth["scope"]["excluded"]):
                        raise ValueError(f"OUT_OF_AUTHORIZED_SCOPE: migration write to {wp!r}")
                    try:
                        live = sha256_digest(checked_regular_file(root, wp))
                    except FileNotFoundError:
                        live = None
                    if aft != live:
                        raise ValueError(f"STALE_EVIDENCE: {wp!r} does not match its recorded migration write")
                    confirmed[wp] = bef
            except FileNotFoundError:
                pass
        kinds, eids = set(), set()
        for b, r, sm in zip(baselines, recs, smaps, strict=True):
            if confirmed and sm:
                r = {**r, "version_binding": {**r["version_binding"], "source_digests": {k: v for k, v in sm.items() if k not in confirmed or confirmed[k] != v}}}
            _ok(check_evidence(root, r, product_version=bver, expected_target_refs=(rid,)))
            if r["execution_status"] != "PASSED" or r["subject"].get("object_kind") != "refactor_scope" or r["subject"]["object_id"] != rid:
                raise ValueError(f"{b} must be passing baseline evidence for {rid}")
            if not sm:
                raise ValueError(f"{b} must bind the measured sources.")
            if r["evidence_kind"] == "REFACTOR_TARGET_CHECK":
                metrics = r["actual_result"]["metrics"]
                for _, ref, _ in target_criteria(pkg):
                    if ref not in r["subject"]["target_refs"] or metrics.get(ref) is None:
                        raise ValueError(f"{b} needs a baseline observation for {ref}.")
            kinds.add(r["evidence_kind"])
            eids.add(r["evidence_id"])
        if kinds != {"BEHAVIOR_BASELINE", "REFACTOR_TARGET_CHECK"} or len(eids) != 2:
            raise ValueError("Expected distinct BEHAVIOR_BASELINE and REFACTOR_TARGET_CHECK evidence")
        interfaces = {ref for target in pkg["targets"].values() for ref in target.get("interface_refs", [])}
        approved = {}
        if contracts or interfaces:
            charter = require_governance(root)["data"]
            approved = {api["id"]: api["contract_ref"].split("#")[0]
                        for node in charter["boundaries"] if not node.get("retired")
                        for api in node.get("provided_interfaces", [])}
            if missing := interfaces - approved.keys():
                raise ValueError(f"MISSING_INTERFACE_PROVIDER: {sorted(missing)}")
            if unbound := {approved[ref] for ref in interfaces} - set(contracts):
                raise ValueError(f"Bind approved interface contracts: {sorted(unbound)}")
        for c in contracts:
            if c in approved.values() and not (c.startswith("specs/") and c.endswith("/contract.json")):
                continue
            cd = _doc(c)
            _ok(cc_validate_contract(root, cd, contract_path=c))
            if cd.get("lifecycle_state") != "APPROVED":
                raise ValueError(f"{c} must describe an approved requirement contract")
        tp, avail = _tasks_info(d, require_tasks or in_progress)
        return {"REFACTOR_ID": rid, "REFACTOR_PACKAGE": str(root / refactor_package), "AUTHORIZATION": str(root / auth_ref) if auth_ref else "", "BASELINES": [str(root / p) for p in baselines], "CONTRACTS": [str(root / p) for p in contracts], "TASKS": str(tp), "AVAILABLE_DOCS": avail}

    assert bug_package is not None
    m = re.fullmatch(r"(?:bugs/([A-Za-z0-9][A-Za-z0-9_-]*)|specs/[a-z0-9][a-z0-9-]*(?:/v[1-9][0-9]*)?)/bug-package\.json", bug_package)
    if not m:
        raise ValueError("Expected bugs/<BUG-or-batch-id>/bug-package.json or specs/<feature>/[vN/]bug-package.json")
    pkg = _doc(bug_package)
    bid = pkg.get("package_id") or pkg.get("bug_id") or pkg.get("batch_id")
    if not isinstance(bid, str) or not bid.strip() or (m.group(1) is not None and bid != m.group(1)):
        raise ValueError("bug-package.json identity must be non-empty and match its bugs/<id> directory")
    raw_findings = pkg.get("findings")
    findings = [f["finding_id"] if isinstance(f, dict) and isinstance(f.get("finding_id"), str) else f for f in raw_findings] if isinstance(raw_findings, list) else []
    if not findings or not all(isinstance(f, str) and re.fullmatch(r"F-[0-9]{3,}", f) for f in findings) or len(set(findings)) != len(findings):
        raise ValueError("bug-package.json requires a non-empty distinct list of F-### findings")
    pver = pkg.get("product_version")
    if not isinstance(pver, str) or not pver.strip():
        raise ValueError("bug-package.json requires a non-empty product_version")
    scope_obj = pkg.get("scope") if isinstance(pkg.get("scope"), dict) else pkg
    incl = _refs(scope_obj.get("included"), "included")
    excl = _refs(scope_obj.get("excluded"), "excluded")
    if set(incl) & set(excl):
        raise ValueError("CONFLICTING_AUTHORIZATION_SCOPE: included and excluded overlap")
    auth_ref = ""
    if require_authorization:
        raw_auth = authorization_path or pkg.get("authorization")
        if not isinstance(raw_auth, str) or not raw_auth.strip():
            raise ValueError("bug-package.json requires an authorization JSON path (FIX_AUTHORIZATION)")
        auth_ref = raw_auth.strip()
        auth = _doc(auth_ref)
        _ok(verify_authorization(root, auth, required_kind="FIX_AUTHORIZATION", requested_scope=tuple(findings)))
        if any(i in auth["scope"]["excluded"] for i in findings):
            raise ValueError("OUT_OF_AUTHORIZED_SCOPE: finding is excluded by FIX_AUTHORIZATION")
    contracts_out = []
    if pkg.get("contract") is not None:
        rc = pkg["contract"]
        if not isinstance(rc, str) or not rc.strip():
            raise ValueError("bug-package.json 'contract' must be a project-relative JSON path or null")
        cd = _doc(rc)
        _ok(cc_validate_contract(root, cd, contract_path=rc))
        if cd.get("lifecycle_state") != "APPROVED":
            raise ValueError(f"{rc} must describe an approved requirement contract")
        contracts_out.append(str(root / rc))
    tp, avail = _tasks_info(PurePosixPath(bug_package).parent, require_tasks)
    return {"CONTEXT_KIND": "bug", "BUG_ID": bid, "FINDINGS": findings, "PRODUCT_VERSION": pver, "BUG_PACKAGE": str(root / bug_package), "AUTHORIZATION": str(root / auth_ref) if auth_ref else "", "CONTRACTS": contracts_out, "TASKS": str(tp), "AVAILABLE_DOCS": avail}
