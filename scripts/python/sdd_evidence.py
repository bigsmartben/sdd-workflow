"""Case-bound execution evidence, shared by the project validator and Core CLI."""

from __future__ import annotations

from datetime import UTC, datetime

import data_contracts as dc
from sdd_impact import ProjectInputs, condition_changes, condition_gap, differences, execution_changes, workspace_changes


def _read(root, path):
    return dc.checked_regular_file(root, path).read_bytes()


def _schema(record):
    violations = dc.validate_schema(record, dc.load_contract_schema(None, "evidence"))
    if violations:
        raise ValueError(violations[0]["message"])


def _targets(cases):
    return sorted({ref.split("/", 1)[0] for case in cases for ref in case["condition_refs"]})


def _record_targets(rows, subject):
    targets = set(_targets(rows))
    if subject["object_kind"] == "refactor_scope":
        targets.add(subject["object_id"])
        targets.update(ref for row in rows for ref in row["condition_refs"])
    return sorted(targets)


def _observations(raw, fmt, rows):
    """Read measurements from the very cases whose execution was verified."""
    values = {}
    if fmt == "test-json":
        cases = _index(rows)
        for result in dc.load_strict_json_bytes(raw)["cases"]:
            if result["test_id"] not in cases:
                continue
            observations = result.get("observations", {})
            if not isinstance(observations, dict):
                raise ValueError("Expected observations keyed by condition reference.")
            for ref, value in observations.items():
                if ref not in cases[result["test_id"]]["condition_refs"] or not ref.startswith(("T-", "REF-")):
                    raise ValueError(f"Observation outside the bound case: {ref}")
                previous = values.setdefault(ref, value)
                if not isinstance(value, (str, bool, float, int)) or type(previous) is not type(value) or previous != value:
                    raise ValueError(f"Invalid or conflicting observation: {ref}")
    return values


def _version(record):
    return record["version_binding"]["product_version"]["version_id"]


def _index(cases):
    result = {}
    if not isinstance(cases, list):
        raise TypeError("cases must be an array.")
    for case in cases:
        if not isinstance(case, dict):
            raise TypeError("Each case must be an object.")
        tid = case["test_id"]
        if not isinstance(tid, str) or not tid.strip() or tid in result:
            raise ValueError(f"Missing or duplicate test ID: {tid!r}")
        result[tid] = case
    if not result:
        raise ValueError("At least one case is required.")
    return result


def _declaration(case):
    return {k: case[k] for k in ("test_id", "asset_path", "condition_refs", "layer", "components", "inputs")}


def _snapshot(project, row, *, condition_bound=False):
    for key in ("inputs", "components", "condition_refs"):
        if not isinstance(row[key], list) or not all(isinstance(v, str) and v.strip() for v in row[key]):
            raise ValueError(f"Expected a string array for {key}.")
    if not row["condition_refs"] or row["layer"] not in {"UNIT", "INTEGRATION", "DELIVERABLE"}:
        raise ValueError("Each case requires conditions and an objective layer.")
    if "scratch" in dc.validate_rel_path(row["asset_path"]).lower().split("/"):
        raise ValueError("Temporary scratch scripts cannot supply formal evidence.")
    return project.snapshot(row, condition_bound=condition_bound)


def prepare(project, spec):
    if "cases" not in spec:
        raise ValueError("Expected cases in spec.")
    rows = []
    for case in _index(spec["cases"]).values():
        row = _declaration({"components": [], "inputs": [], **case})
        row["source_digests"] = _snapshot(project, row, condition_bound=bool(spec.get("authorization_path")))
        rows.append(row)
    return rows, _contract(project, spec)


def _contract(project, spec):
    contract = None
    if path := spec.get("contract_path"):
        raw = _read(project.root, path)
        doc = dc.load_strict_json_bytes(raw)
        contract = {
            "contract_id": doc["contract_id"],
            "revision": doc["revision"],
            "content_digests": {**doc.get("content_digests", {}), path: dc.sha256_bytes(raw)},
        }
    return contract


def _union(rows):
    return {k: v for row in rows for k, v in row["source_digests"].items()}


def _validate_env(env):
    if not isinstance(env, dict):
        raise ValueError("environment must be an object.")
    for k in ("os", "runtime", "deployment_target", "data_profile"):
        if not isinstance(env.get(k), str) or not env[k].strip():
            raise ValueError(f"environment.{k} must be a non-empty string.")
    if env.get("contains_sensitive_data") is not False:
        raise ValueError("environment.contains_sensitive_data must be false.")


def preflight(cc, project, spec):
    """Validate collection metadata and inputs before executing any subprocess."""
    pver = spec.get("product_version")
    if not isinstance(pver, str) or not pver.strip():
        raise ValueError("Expected non-empty product_version.")
    _validate_env(spec.get("environment"))
    fmt = spec.get("format")
    if fmt not in cc._report_formats().FORMATS:
        raise ValueError(f"Unsupported report format: {fmt!r}")
    if "report_path" not in spec:
        raise ValueError("Expected report_path in spec.")
    dc.validate_rel_path(spec["report_path"])
    entry = project.governance.get("verification_obligations", {}).get("standard_test_entry") or spec.get("entrypoint")
    if not entry or not isinstance(entry, str) or not entry.strip() or entry != spec.get("entrypoint", entry):
        raise ValueError("Missing standard test entry.")
    rows, contract = prepare(project, spec)
    baseline = spec.get("baseline")
    if baseline is not None or "refactor_id" in spec:
        scope = spec.get("refactor_id", "")
        if not isinstance(scope, str) or not cc.REFACTOR_RE.fullmatch(scope) or baseline not in ("behavior", "target"):
            raise ValueError("Expected REF-### and behavior or target baseline.")
    if "test_asset" in spec:
        asset = spec["test_asset"]
        if (
            not isinstance(asset, dict)
            or asset.get("lifecycle_state") != "PROMOTED"
            or "scratch" in str(asset.get("asset_path", "")).replace("\\", "/").lower().split("/")
            or any(c["asset_path"] != asset.get("asset_path") for c in rows)
        ):
            raise ValueError("Formal test assets must match their promoted record.")
    if prior := spec.get("before_evidence_ref"):
        refs = _targets(rows)
        findings = [r for r in refs if cc.FINDING_RE.fullmatch(r)]
        if not findings:
            raise ValueError("A before/after pair must target a finding.")
        before = dc.load_strict_json_bytes(_read(project.root, prior))
        _schema(before)
        if before["execution_status"] != "FAILED" or _version(before) == pver:
            raise ValueError("Regression needs a failed earlier build.")
    acceptance = cc.evidence_acceptance(project.root, spec)
    if acceptance:
        current = condition_changes(acceptance, acceptance, build_changed=False)
        for row in rows:
            if gap := condition_gap(row, current):
                raise ValueError(gap)
    return rows, contract, entry, acceptance


def _compare_before(root, prior, record):
    before = dc.load_strict_json_bytes(_read(root, prior))
    _schema(before)
    if before["execution_status"] != "FAILED" or _version(before) == _version(record):
        raise ValueError("Regression needs a failed earlier build.")
    if any(r["verification"].get("execution", {}).get("inputs") == "unknown" for r in (before, record)):
        raise ValueError("Regression requires comparable execution inputs.")
    old = before["verification"]["case_results"]
    new = record["verification"]["case_results"]
    if (
        before["evidence_kind"] != "REGRESSION_CHECK"
        or before["environment"] != record["environment"]
        or before["version_binding"]["contract_ref"] != record["version_binding"]["contract_ref"]
        or [_declaration(c) for c in old] != [_declaration(c) for c in new]
        or any(
            c["status"] != "FAILED" or c["source_digests"][c["asset_path"]] != n["source_digests"][n["asset_path"]]
            for c, n in zip(old, new)
        )
    ):
        raise ValueError("Regression cases, test assets and environment must be comparable.")
    return before


def collect(cc, project, spec, evidence_id, metrics, execution=None):
    rows, contract, entry, acceptance = preflight(cc, project, spec)
    path, fmt = spec["report_path"], spec["format"]
    raw = _read(project.root, path)
    results = cc.parse_test_report(raw, fmt)
    for row in rows:
        statuses = results.get(row["test_id"])
        if statuses not in ({"PASSED"}, {"FAILED"}):
            raise ValueError(f"Missing, skipped or conflicting test: {row['test_id']}")
        row["status"] = next(iter(statuses))
    refs = _targets(rows)
    findings = [r for r in refs if cc.FINDING_RE.fullmatch(r)]
    failed = bool(metrics.get("exit_code")) or any("FAILED" in statuses for statuses in results.values())
    record = {
        "schema_version": "1.0",
        "evidence_id": evidence_id,
        "evidence_kind": "REGRESSION_CHECK" if findings or spec.get("before_evidence_ref") else "UAT_EXECUTION",
        "subject": {
            "object_kind": "finding" if findings else "product_slice",
            "object_id": (findings or refs)[0],
            "target_refs": refs,
        },
        "version_binding": {
            "product_version": {"version_id": spec["product_version"]},
            "contract_ref": contract,
            "source_digests": _union(rows),
        },
        "environment": spec["environment"],
        "input": {"summary": "Declared verification inputs", "sample_refs": [], "parameters": {}},
        "method": {"kind": "automated_test", "command_or_steps": entry, "reproducible": True},
        "producer": {"producer_kind": "program", "producer_id": "sdd.core.collect-evidence"},
        "recorded_at": datetime.now(UTC).isoformat(),
        "execution_status": "FAILED" if failed else "PASSED",
        "actual_result": {
            "summary": f"{len(rows)} selected test(s)",
            "artifacts": [path],
            "native_report_ref": path,
            "metrics": {
                **metrics,
                **{k.lower(): sum(s == {k} for s in results.values()) for k in ("PASSED", "FAILED", "SKIPPED")},
            },
        },
        "verification": {
            "format": fmt,
            "report_path": path,
            "report_digest": dc.sha256_bytes(raw),
            "case_results": rows,
        },
    }
    if execution is None:
        declared = spec.get("execution_inputs")
        if declared is not None and declared != _union(rows):
            raise ValueError("Imported execution inputs differ from the selected manifest.")
        execution = {"mode": "import", "inputs": "unknown" if declared is None else "declared",
                     "started_at": None, "argv_digest": None}
    if execution["inputs"] == "unknown":
        # The report proves its native outcomes, never the importer's current bytes.
        record["version_binding"]["source_digests"] = {}
        record["version_binding"]["contract_ref"] = None
        acceptance = None
        for row in rows:
            row["source_digests"] = {}
    record["verification"]["execution"] = execution
    if acceptance:
        record["verification"]["acceptance"] = acceptance
    if baseline := spec.get("baseline"):
        scope = spec["refactor_id"]
        record["evidence_kind"] = "BEHAVIOR_BASELINE" if baseline == "behavior" else "REFACTOR_TARGET_CHECK"
        record["subject"].update(object_id=scope, object_kind="refactor_scope")
        record["subject"]["target_refs"] = _record_targets(rows, record["subject"])
        record["actual_result"]["metrics"].update(_observations(raw, fmt, rows))
    if "test_asset" in spec:
        record["test_asset"] = spec["test_asset"]
    if prior := spec.get("before_evidence_ref"):
        if failed:
            raise ValueError("After-fix proof requires passing results.")
        before = _compare_before(project.root, prior, record)
        record["actual_result"]["before_after"] = {
            "before_evidence_ref": prior,
            "before_product_version": _version(before),
            "after_product_version": spec["product_version"],
            "before_status": "FAILED",
            "after_status": "PASSED",
            "comparable_conditions": True,
        }
        if findings:
            record["actual_result"]["before_after"]["finding_refs"] = findings
    return record


def native_reports(record):
    """Expose directly consumable testReport objects only for their actual build."""
    binding = record["version_binding"]
    block = record["verification"]
    if (not binding["contract_ref"] or "inherited_from" in block
            or (record["execution_status"] == "FAILED" and not any(
                row["status"] == "FAILED" for row in block["case_results"]))
            or block.get("execution", {}).get("inputs") == "unknown"):
        return []
    targets = {}
    for case in block["case_results"]:
        for ref in _targets([case]):
            targets.setdefault(ref, []).append(case["test_id"])
    return [
        {
            "report_id": "RUN-" + record["evidence_id"],
            "path": block["report_path"],
            "digest": block["report_digest"],
            "format": block["format"],
            "entrypoint": record["method"]["command_or_steps"],
            "product_version": _version(record),
            "contract_revision": binding["contract_ref"]["revision"],
            "target_refs": _targets(block["case_results"]),
            "case_bindings": [{k: c[k] for k in ("test_id", "layer", "condition_refs")} for c in block["case_results"]],
            "environment": record["environment"],
            "source_digests": binding["source_digests"],
            "target_tests": targets,
            "phase": "BEFORE_FIX"
            if record["execution_status"] == "FAILED" and record["evidence_kind"] == "REGRESSION_CHECK"
            else "AFTER_FIX",
        }
    ]


def validate(parse_report, root, record, *, live=True, acceptance_resolver=None):
    """Recheck immutable report bindings even for historical and before-fix records."""
    _schema(record)
    block = record["verification"]
    rows = block["case_results"]
    _index(rows)
    if (
        _record_targets(rows, record["subject"]) != sorted(record["subject"]["target_refs"])
        or _union(rows) != record["version_binding"]["source_digests"]
    ):
        raise ValueError("Case targets or input bindings disagree with the evidence.")
    if record["method"]["kind"] != "automated_test" or not record["method"]["reproducible"]:
        raise ValueError("A case record needs reproducible automated results.")
    asset = record.get("test_asset")
    if asset and (asset["lifecycle_state"] != "PROMOTED" or any(c["asset_path"] != asset["asset_path"] for c in rows)):
        raise ValueError("Formal test assets must match their promoted record.")
    if record["actual_result"].get("native_report_ref") != block["report_path"]:
        raise ValueError("Report reference mismatch.")
    raw = _read(root, block["report_path"])
    if dc.sha256_bytes(raw) != block["report_digest"]:
        raise ValueError("Native report digest changed.")
    outcomes = parse_report(raw, block["format"])
    if record["subject"]["object_kind"] == "refactor_scope":
        expected_metrics = _observations(raw, block["format"], rows)
        reported = {k: v for k, v in record["actual_result"]["metrics"].items()
                    if k.startswith(("T-", "REF-")) and k in record["subject"]["target_refs"]}
        if reported != expected_metrics or any(type(reported[k]) is not type(v) for k, v in expected_metrics.items()):
            raise ValueError("Refactor observations disagree with the native report.")
    failed = bool(record["actual_result"]["metrics"].get("exit_code")) or any(
        "FAILED" in statuses for statuses in outcomes.values()
    )
    expected = "FAILED" if failed else "PASSED"
    if expected != record["execution_status"]:
        raise ValueError("Aggregate status does not match case results.")
    execution = block.get("execution")
    if execution:
        if execution["mode"] == "direct":
            if (execution["inputs"] != "observed" or not execution["started_at"] or not execution["argv_digest"]
                    or not execution.get("workspace") or "exit_code" not in record["actual_result"]["metrics"]):
                raise ValueError("Missing direct execution facts.")
        elif (execution["inputs"] == "observed" or execution["started_at"] is not None
              or execution["argv_digest"] is not None or "workspace" in execution):
            raise ValueError("Imported results cannot claim observed execution facts.")
        if execution["inputs"] == "unknown" and (record["version_binding"]["source_digests"]
                                                  or record["version_binding"]["contract_ref"]):
            raise ValueError("Unknown execution inputs cannot supply original digests.")
        if live and execution["inputs"] == "unknown":
            raise ValueError("Unknown execution inputs. Collect a bound result.")
    if not execution or execution["inputs"] != "unknown":
        for case in rows:
            if case["asset_path"] not in case["source_digests"]:
                raise ValueError("Missing historical test asset binding.")
    project = ProjectInputs(root) if live else None
    current = block.get("acceptance")
    if current and live:
        if (not acceptance_resolver or acceptance_resolver(root, current) != current
                or _contract(project, current) != record["version_binding"]["contract_ref"]):
            raise ValueError("Revalidate evidence against the current approved conditions.")
        bindings = condition_changes(current, current, build_changed=False)
        for case in rows:
            if gap := condition_gap(case, bindings):
                raise ValueError(gap)
    changed = []
    if live and execution and execution.get("workspace"):
        changed = _execution_delta(record, project.workspace(), current, record["version_binding"]["contract_ref"])
    impact = project.impact(changed) if live else None
    for case in rows:
        if outcomes.get(case["test_id"]) != {case["status"]}:
            raise ValueError(f"Missing or mismatched report result for {case['test_id']}.")
        if live:
            reason = _invalidation(project, case, _version(record), _version(record), changed, impact=impact,
                                   snapshot=_snapshot(project, case, condition_bound=bool(current)))
            if reason:
                raise ValueError(f"{case['test_id']}: {reason}")
    if origin := block.get("inherited_from"):
        source = _read(root, origin["path"])
        original = dc.load_strict_json_bytes(source)
        if dc.sha256_bytes(source) != origin["digest"] or "inherited_from" in original["verification"]:
            raise ValueError("Invalid original evidence reference.")
        if _version(original) != origin["product_version"] or original["environment"] != record["environment"]:
            raise ValueError("Inherited version or environment mismatch.")
        previous = original["verification"].get("acceptance")
        if previous or current:
            changes = _compare_acceptance(original, current, record["version_binding"]["contract_ref"], _version(record))
            if changes != origin.get("condition_changes") or any(condition_gap(row, changes) for row in rows):
                raise ValueError("Inherited condition differs from the original execution.")
        elif original["version_binding"]["contract_ref"] != record["version_binding"]["contract_ref"]:
            raise ValueError("Inherited contract mismatch.")
        refactor_kinds = {"BEHAVIOR_BASELINE", "REFACTOR_TARGET_CHECK"}
        if (
            original["evidence_kind"] in refactor_kinds
            or record["evidence_kind"] in refactor_kinds
            or original["subject"]["object_kind"] == "refactor_scope"
            or record["subject"]["object_kind"] == "refactor_scope"
        ) and (
            original["evidence_kind"] != record["evidence_kind"]
            or original["subject"]["object_kind"] != record["subject"]["object_kind"]
            or original["subject"]["object_id"] != record["subject"]["object_id"]
        ):
            raise ValueError("Inherited refactor baseline or scope mismatch.")
        validate(parse_report, root, original, live=False)
        if (block.get("execution") != original["verification"].get("execution")
                or record["recorded_at"] != original["recorded_at"]
                or original["verification"].get("execution", {}).get("inputs") == "unknown"):
            raise ValueError("Inherited execution facts differ from the original.")
        if (
            original["execution_status"] != "PASSED"
            or original["verification"]["report_digest"] != block["report_digest"]
        ):
            raise ValueError("Cannot inherit this execution.")
        origin_impact = project.impact(origin["changed_paths"]) if live else None
        for row in rows:
            if row not in original["verification"]["case_results"]:
                raise ValueError("Inherited case differs from original.")
            if live and _invalidation(project, row, _version(original), _version(record), origin["changed_paths"],
                                      snapshot=row["source_digests"], impact=origin_impact):
                raise ValueError("Inherited case requires a fresh execution.")
    if pair := record["actual_result"].get("before_after"):
        before = _compare_before(root, pair["before_evidence_ref"], record)
        if (
            _version(before) != pair["before_product_version"]
            or "before_after" in before["actual_result"]
            or _version(record) != pair["after_product_version"]
            or pair["before_status"] != "FAILED"
            or pair["after_status"] != "PASSED"
            or pair["comparable_conditions"] is not True
            or expected != "PASSED"
        ):
            raise ValueError("Invalid before-fix evidence chain.")
        validate(parse_report, root, before, live=False)


def _compare_acceptance(original, current, contract, version):
    previous = original["verification"].get("acceptance")
    old = original["version_binding"]["contract_ref"]
    if not previous or not current or not old or not contract:
        raise ValueError("REVALIDATE: Missing dependency binding on historical or current evidence.")
    if previous["execution_policy_digest"] != current["execution_policy_digest"]:
        raise ValueError("REVALIDATE: Governance changed the verification obligations.")
    if old["contract_id"] != contract["contract_id"]:
        raise ValueError("REVIEW: Different contract.")
    if old != contract and old["revision"] == contract["revision"]:
        raise ValueError("REVIEW: Changed content needs a newly approved revision.")
    return condition_changes(previous, current, build_changed=_version(original) != version)


def _execution_delta(record, workspace, acceptance, contract):
    block = record["verification"]
    delta = workspace_changes(block["execution"]["workspace"], workspace)
    delta.discard(block["report_path"])
    if record["subject"]["object_kind"] == "refactor_scope":
        # The proposal is assembled after its pre-change observations.
        # A package measured by a post-change check remains a direct input.
        prefix = "refactors/" + record["subject"]["object_id"] + "/"
        delta = {p for p in delta if not (p.startswith(prefix) and p.endswith("/work-package.json")
                                          and p not in record["version_binding"]["source_digests"])}
    return execution_changes(sorted(delta), acceptance, contract)


def _invalidation(project, row, old, new, changes, *, snapshot, impact, complete=False):
    if old != new and row["layer"] == "DELIVERABLE":
        return "New build needs deliverable verification."
    delta = differences(snapshot, row["source_digests"])
    if any(project.direct_input(row, p) for p in delta):
        return "Direct input manifest changed."
    if old != new and not complete and not changes:
        return "Missing change set for cross-build reuse."
    if project.gaps:
        return "Dependency gap: " + "; ".join(project.gaps)
    if impact["full_regression"]:
        return "Mandatory regression: " + "; ".join(impact["reasons"])
    if (changes or old != new) and (not row["components"] or any(
        not key.startswith("CMP-") for key in row["components"]
    )):
        return "Missing component ownership."
    if delta or set(row["components"]) & set(impact["affected_components"]):
        return "Potential dependency impact. Recheck affected behavior."
    return None


def assess(project, spec, check_record, resolve_acceptance):
    """Assess only requested tests, against their current obligations and inputs."""
    if "cases" not in spec:
        raise ValueError("Expected cases in spec.")
    requests = _index(spec["cases"])
    changes = spec.get("changed_paths", [])
    contract = _contract(project, spec)
    acceptance = resolve_acceptance(project.root, spec)
    # Frozen revision data has its own condition impact calculation. Never
    # discount changes to the execution manifest or a fresh product build.
    changes = execution_changes(changes, acceptance, contract)
    if not isinstance(changes, list) or not all(isinstance(path, str) for path in changes):
        raise ValueError("changed_paths must be a list of project-relative paths.")
    impacts = {}

    def impact_for(paths):
        key = tuple(sorted(set(paths)))
        if key not in impacts:
            impacts[key] = project.impact(list(key))
        return impacts[key]

    result = dict(impact_for(changes))
    result["changed_paths"] = sorted(set(changes))
    result["reasons"] = list(result["reasons"])
    workspace = None
    if acceptance:
        result.update(acceptance=acceptance, condition_changes={})
    result.update({key: [] for key in ("reusable", "stale", "failed", "blocked", "missing", "conflicting")})
    result["details"] = {}
    candidates = {key: [] for key in requests}
    seen = {}
    paths = spec.get("evidence_records")
    if not isinstance(paths, list) or not spec.get("product_version") or not spec.get("environment"):
        raise ValueError("Expected evidence_records, product_version and environment.")
    for path in paths:
        try:
            raw = _read(project.root, path)
        except FileNotFoundError:
            result["reasons"].append(f"Missing record: {path}")
            continue
        ev = dc.load_strict_json_bytes(raw)
        _schema(ev)
        key = ev["evidence_id"]
        digest = dc.sha256_bytes(raw)
        if key in seen:
            if seen[key] != ev:
                raise ValueError(f"Conflicting evidence ID: {key}")
            continue
        seen[key] = ev
        if "verification" not in ev:
            result["reasons"].append(f"No case bindings in legacy record: {path}")
            continue
        check = check_record(project.root, ev, verify_source_digests=False)
        error = None
        transitions = []
        execution = ev["verification"].get("execution", {})
        if not check["valid"]:
            error = "Historical record: " + check["violations"][0]["message"]
        elif execution.get("inputs") == "unknown":
            error = "Unknown execution inputs. Collect a bound result."
        elif ev["environment"] != spec["environment"]:
            error = "Environment changed."
        elif not acceptance and not ev["verification"].get("acceptance") and ev["version_binding"]["contract_ref"] != contract:
            error = "Contract binding changed. Missing dependency binding requires revalidation."
        elif (spec.get("entrypoint") or project.governance.get("verification_obligations", {}).get("standard_test_entry")
              or ev["method"]["command_or_steps"]) != ev["method"]["command_or_steps"]:
            error = "Standard test entry changed."
        elif spec.get("refactor_id") and (
            ev["subject"]["object_id"] != spec["refactor_id"]
            or ev["evidence_kind"]
            != {"behavior": "BEHAVIOR_BASELINE", "target": "REFACTOR_TARGET_CHECK"}.get(spec.get("baseline"))
        ):
            error = "Refactor scope or baseline changed."
        if not error and (acceptance or ev["verification"].get("acceptance")):
            try:
                transitions = _compare_acceptance(ev, acceptance, contract, spec["product_version"])
                result["condition_changes"][path] = transitions
            except ValueError as exc:
                error = str(exc)
        # Carry detected file changes into reverse-dependency selection as well as
        # checking declared workspace changes (including deletions and unowned paths).
        changed = set(changes)
        snapshots = {}
        baseline = execution.get("workspace")
        if baseline and not error:
            try:
                if workspace is None:
                    workspace = project.workspace()
                changed.update(_execution_delta(ev, workspace, acceptance, contract))
            except (OSError, ValueError) as exc:
                error = str(exc)
        if not error:
            for row in ev["verification"]["case_results"]:
                try:
                    actual = _snapshot(project, row, condition_bound=bool(acceptance))
                except (OSError, ValueError):
                    actual = {}
                snapshots[row["test_id"]] = actual
                previous = row["source_digests"]
                changed.update(differences(previous, actual))
        impact = impact_for(changed)
        result["changed_paths"] = sorted(set(result["changed_paths"]) | changed)
        result["affected_components"] = sorted(set(result["affected_components"]) | set(impact["affected_components"]))
        result["reasons"] = sorted(set(result["reasons"]) | set(impact["reasons"]))
        result["full_regression"] |= impact["full_regression"]
        for row in ev["verification"]["case_results"]:
            tid = row["test_id"]
            if tid not in requests:
                continue
            target = {"components": [], "inputs": [], **requests[tid]}
            reason = error
            if not reason and _declaration(row) != _declaration(target):
                reason = "Test, layer or condition binding changed."
            if not reason and transitions:
                reason = condition_gap(row, transitions)
            if not reason and _version(ev) != spec["product_version"] and not changes and not baseline:
                reason = "Cross-build reuse requires the complete workspace change set."
            if not reason:
                if origin := ev["verification"].get("inherited_from"):
                    reason = _invalidation(
                        project,
                        row,
                        origin["product_version"],
                        _version(ev),
                        origin["changed_paths"],
                        snapshot=snapshots[tid], impact=impact_for(origin["changed_paths"]),
                    )
                reason = reason or _invalidation(
                    project, row, _version(ev), spec["product_version"], changed, snapshot=snapshots[tid],
                    impact=impact, complete=bool(baseline),
                )
            if reason:
                status = "stale"
            elif row["status"] == "FAILED":
                status = "failed"
            elif ev["execution_status"] != "PASSED":
                status, reason = "blocked", "Passing case in a failed batch. Rerun before acceptance."
            else:
                status = "reusable"
            if transitions and status == "reusable":
                reason = "Equivalent conditions, matching layer, inputs, build policy and environment."
            candidates[tid].append((status, {
                "record_valid": check["valid"], "case_status": row["status"], "batch_status": ev["execution_status"],
                "reason": reason or row["status"], "evidence": path, "digest": digest,
                "product_version": _version(ev), "condition_refs": row["condition_refs"], "layer": row["layer"],
                "recorded_at": ev["recorded_at"], "report_path": ev["verification"]["report_path"],
                "asset_path": row["asset_path"], "changed_paths": sorted(changed),
            }))
    for tid, items in candidates.items():
        current = [i for i in items if i[0] != "stale"]
        status, detail = (current or items or [
            ("missing", {"reason": "No recorded execution.", "evidence": None, "digest": None, "record_valid": False})
        ])[0]
        if len({item[1]["case_status"] for item in current}) > 1:
            status = "conflicting"
            detail = {"reason": "Both passing and failing results.", "evidence": None, "digest": None,
                      "observations": [item[1] for item in current]}
        elif current:
            status, detail = next((item for item in current if item[0] == "reusable"), current[0])
        result[status].append(tid)
        result["details"][tid] = detail
    result["rerun"] = sorted(set(requests) - set(result["reusable"]))
    return result


def project_record(root, spec, decision, evidence_id):
    """Produce a new binding without changing historical records or execution time."""
    if not decision.get("reusable"):
        raise ValueError("No reusable cases available to inherit.")
    paths = {decision["details"][tid]["evidence"] for tid in decision["reusable"]}
    if len(paths) != 1:
        raise ValueError("Select reusable cases from exactly one original execution.")
    path = paths.pop()
    raw = _read(root, path)
    digest = dc.sha256_bytes(raw)
    if any(decision["details"][tid]["digest"] != digest for tid in decision["reusable"]):
        raise ValueError("Evidence changed during assessment.")
    ev = dc.load_strict_json_bytes(raw)
    block = ev["verification"]
    if "inherited_from" in block or "before_after" in ev["actual_result"]:
        raise ValueError("Use the original execution, not a derived or repair record.")
    project = ProjectInputs(root)
    contract = _contract(project, spec)
    current = decision.get("acceptance")
    merged_changes = set(decision["changed_paths"])
    if current:
        ev["version_binding"]["contract_ref"] = contract
        block["acceptance"] = current
    for row in block["case_results"]:
        try:
            actual = _snapshot(project, row, condition_bound=bool(current))
        except (OSError, ValueError):
            actual = {}
        prev = row["source_digests"]
        merged_changes.update(k for k in actual.keys() | prev.keys() if actual.get(k) != prev.get(k))
    rows = [r for r in block["case_results"] if r["test_id"] in decision["reusable"]]
    block["inherited_from"] = {
        "path": path,
        "digest": digest,
        "product_version": _version(ev),
        "changed_paths": sorted(merged_changes),
    }
    if current:
        block["inherited_from"]["condition_changes"] = decision["condition_changes"][path]
    block["case_results"] = rows
    ev["evidence_id"] = evidence_id
    ev["version_binding"]["product_version"] = {"version_id": spec["product_version"]}
    ev["version_binding"]["source_digests"] = _union(rows)
    refs = _targets(rows)
    ev["subject"]["target_refs"] = _record_targets(rows, ev["subject"])
    if ev["subject"]["object_kind"] != "refactor_scope":
        import re as _re

        findings = [r for r in refs if _re.fullmatch(r"F-[0-9]{3,}", r)]
        ev["subject"]["object_kind"] = "finding" if findings else "product_slice"
        ev["subject"]["object_id"] = (findings or refs)[0]
        ev["evidence_kind"] = "REGRESSION_CHECK" if findings else "UAT_EXECUTION"
    ev["actual_result"]["summary"] = f"{len(rows)} inherited test(s) from {path}"
    return ev
