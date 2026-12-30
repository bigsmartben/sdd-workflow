"""Derive verification obligations before looking at assignments or results."""

from __future__ import annotations

import ast
import hashlib
import json


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode()).hexdigest()


def derive(source, inventory, selected, excluded, *, governance=None, decisions=()):
    """Return stable identities with semantic dependencies, including pending human work."""
    doc = source["source_doc"]
    uat = source.get("uat_doc") or {}
    phase = {k: v for k, v in (governance or {}).get("delivery_phase", {}).items() if k != "decided_by_decision_id"}
    rows = {}
    problems = []
    active = selected - excluded
    requirements = {r["req_id"]: r for r in doc.get("requirements", [])}
    anchors = {f"proto:{a['anchor']}": a for a in (doc.get("prototype") or {}).get("anchors", []) if isinstance(a, dict)}
    prototype = doc.get("prototype") or {}
    prototype_digest = doc.get("content_digests", {}).get(prototype.get("path"))
    rules = {r["rule_id"]: {k: v for k, v in r.items() if k not in {"revision", "rules_version"}} for r in decisions}
    constraints = {r["id"]: r for name in ("principles", "invariants", "boundaries")
                   for r in (governance or {}).get(name, ()) if not r.get("retired")}
    deps = {**requirements, **anchors, **rules}

    def add(ref, layer, criterion, *bindings, rule=None):
        sid = ref.split("/")[0]
        if layer == "HUMAN":
            layer = "HUMAN_JUDGMENT"
        key = f"{ref}/{layer}"
        if key in rows:
            problems.append(f"Duplicate condition {key}")
            return
        governing = [entry for name, entry in constraints.items()
                     if name == sid or not entry.get("enforced_by") or sid in entry["enforced_by"]]
        rows[key] = {
            "condition_id": key, "condition_ref": ref, "source_id": sid, "layer": layer,
            "criterion": criterion, "rule_id": rule, "revision": source["source_revision"],
            "dependency_digest": digest([ref, layer, criterion, phase, governing, *bindings]),
        }

    for sid in sorted(active & requirements.keys()):
        req = requirements[sid]
        for layer in req.get("verification_layers") or ["UNIT"]:
            add(sid, layer, req.get("verifiable_condition") or req["statement"], req,
                [rules.get(r) for r in req.get("rule_refs", [])])
    for sc in doc.get("success_criteria", []):
        if sc["sc_id"] in active:
            add(sc["sc_id"], "INTEGRATION", sc["statement"], sc,
                [deps.get(r) for r in sc.get("requirement_refs", [])])
    for sid in sorted(active & inventory["anchors"]):
        anchor = anchors.get(sid, {})
        add(sid, "DELIVERABLE", anchor.get("behavior", sid), anchor, prototype.get("comparison"), prototype_digest,
            [deps.get(r) for r in anchor.get("requirement_refs", [])])
    for scenario in uat.get("scenarios", []):
        sid = scenario["uat_id"]
        if sid not in active:
            continue
        basis = {k: v for k, v in scenario.items() if k not in ("pass_criteria", "subjective_judgments")}
        linked = [deps.get(r) for r in scenario.get("requirement_refs", [])]
        linked.extend(deps.get("proto:" + r.removeprefix("proto:")) for r in scenario.get("prototype_refs", []))
        for name, prefix, layer in (("pass_criteria", "PC", "DELIVERABLE"), ("subjective_judgments", "SJ", "HUMAN")):
            for index, text in enumerate(scenario.get(name, []), 1):
                add(f"{sid}/{prefix}{index}", layer, text, basis, linked, prototype_digest if scenario.get("prototype_refs") else None)
    for ob in [*doc.get("delivery_obligations", []), *doc.get("scope", {}).get("delivery_obligations", [])]:
        sid = ob.get("obligation_id") or ob.get("id")
        refs = set(ob.get("target_refs", []))
        if sid in excluded or (sid not in active and not (active & refs)):
            continue
        if ob.get("status") in {"DEFERRED", "UNAUTHORIZED"}:
            continue
        targets = sorted((refs & active) - {"ALL"})
        for index, text in enumerate(ob.get("acceptance_criteria") or [ob.get("summary") or sid], 1):
            for layer in ob.get("verification_layers") or ["INTEGRATION"]:
                add(f"{sid}/AC{index}", layer, text, targets, [deps.get(r) for r in targets], ob.get("preconditions"),
                    prototype_digest if any(r in anchors for r in targets) or ob.get("kind") == "PROTOTYPE" else None)
    for row in doc.get("cross_domain_conditions", []):
        sid = row["condition_id"]
        if sid in active:
            targets = sorted(active & set(row.get("target_refs", [])))
            for index, criterion in enumerate(row["acceptance_criteria"], 1):
                add(f"{sid}/AC{index}", "INTEGRATION", criterion, targets, [deps.get(r) for r in targets],
                    rules.get(row.get("rule_id")), rule=row.get("rule_id"))
    for name in ("findings", "refactors", "experiments"):
        for sid in sorted(active & inventory[name]):
            layer = {"findings": "UNIT", "experiments": "DELIVERABLE"}.get(name, "INTEGRATION")
            if name == "refactors":
                add(sid, layer, "Preserve behavior", doc.get("behavior_baseline"))
                for target in doc.get("targets", []):
                    add(f"{sid}/{target['target_id']}", layer, target.get("description") or target["target_id"], target)
            elif name == "findings":
                finding = next((f for f in doc.get("findings", []) if isinstance(f, dict) and f.get("finding_id") == sid), None)
                add(sid, layer, sid, finding)
            else:
                add(sid, layer, sid, doc.get("experiment_spec"), doc.get("demo_spec"))
    for decision in decisions:
        if decision["status"] in {"EXEMPT", "OUT_OF_SCOPE"}:
            continue
        rid = decision["rule_id"]
        if decision["status"] != "PASSED":
            problems.append(f"{rid} has no current applicability verdict")
        for kind in ("positive", "negative"):
            for index, check in enumerate(decision[kind], 1):
                add(f"{rid}/{kind.upper()}{index}", "INTEGRATION", check, rules[rid], rule=rid)
    if governance and rows:
        add("GOV-PHASE", "DELIVERABLE", phase["compatibility_baseline"], governance["verification_obligations"])
        for name in ("principles", "invariants", "boundaries"):
            for entry in governance[name]:
                if not entry.get("retired"):
                    add(entry["id"], "INTEGRATION", entry.get("statement") or entry.get("responsibility"), entry)
    return list(rows.values()), problems


def assign(conditions, plan, reused):
    """Exact coverage. A legacy condition alias is safe only with one possible meaning."""
    candidates = {}
    for item in conditions:
        candidates.setdefault((item["source_id"], item["layer"]), []).append(item)
    tasks = {t["task_id"]: t for t in plan.get("tasks", [])}
    assigned = {}
    for row in plan.get("verification_coverage", []):
        source = row["source_id"]
        layer = "HUMAN_JUDGMENT" if row["layer"] == "HUMAN" else row["layer"]
        options = candidates.get((source, layer), [])
        for item in options:
            aliases = {item["condition_id"], item["condition_ref"], item["condition_ref"] + "/" + row["layer"]}
            if len(options) == 1:
                aliases.add(f"{source}/{row['layer']}")
            if source.startswith("F-"):
                aliases.add(f"{source}/REGRESSION")
            if source.startswith("REF-") and (len(options) == 1 or len(options) == 2 and item["condition_ref"] != source):
                aliases.add(f"{source}/TARGET")
            if row["condition_id"] not in aliases:
                continue
            task = tasks.get(row["responsible_task"])
            if layer == "HUMAN_JUDGMENT":
                if row["kind"] != "HUMAN" or task:
                    continue
            elif not task or row["kind"] != "OBJECTIVE" or not row["done_when"].strip():
                continue
            elif source not in [*task["refs"], *task.get("obligation_refs", []), *task.get("rule_ids", [])]:
                continue
            assigned[item["condition_id"]] = row["responsible_task"]
    missing = []
    for item in conditions:
        key = item["condition_id"]
        if key in assigned:
            item["responsible_task"] = assigned[key]
        elif (item["condition_ref"], item["layer"]) in reused:
            item["reused"] = True
        elif item["layer"] == "HUMAN_JUDGMENT" and not tasks:
            item["responsible_task"] = None
        else:
            missing.append(key)
    return {"conditions": conditions, "numerator": len(conditions) - len(missing),
            "denominator": len(conditions), "missing": missing}


def compare(previous, current, *, build_changed=False):
    """Explain each transition without rewriting the original decisions."""
    old = {row["condition_id"]: row for row in previous}
    changes = []
    for item in current:
        key = item["condition_id"]
        before = old.pop(key, {})
        if not before:
            action, reason = "AUTHORIZE", "Newly in scope"
        elif not before.get("dependency_digest") or not item.get("dependency_digest"):
            action, reason = "REVALIDATE", "Missing dependency binding"
        elif before["dependency_digest"] != item["dependency_digest"]:
            action, reason = "REVIEW", "Criterion, rule or governing inputs changed"
        elif build_changed and item["layer"] == "DELIVERABLE":
            action, reason = "RERUN", "New build requires current deliverable evidence"
        elif item["layer"] == "HUMAN_JUDGMENT":
            action, reason = "REVIEW", "Human judgment must remain explicit"
        else:
            action, reason = "CHECK_REUSE", "Equivalent criterion, verify execution bindings"
        changes.append({"condition_id": key, "action": action, "reason": reason,
                        "previous": before.get("dependency_digest"), "current": item.get("dependency_digest")})
    changes.extend({"condition_id": key, "action": "OUT_OF_SCOPE", "reason": "Removed from authorization",
                    "previous": item.get("dependency_digest")} for key, item in old.items())
    return changes

def applicable_rules(doc, catalog, domains, items, *, approved=None, active=None):
    """Resolve the catalog once. Reuse only decisions with unchanged scope and policy."""
    decisions = []
    scoped = {r["req_id"]: r for r in doc.get("requirements", [])}
    policy = [(r, {d["domain_id"]}) for d in catalog["domains"] for r in d["rules"]]
    policy.extend((r, set(r["domain_ids"])) for r in catalog["cross_domain_rules"])
    for rule, owners in policy:
        if not owners <= domains:
            continue
        rid = rule["rule_id"]
        bindings = [binding for domain in doc.get("domain_assessments", []) if domain.get("domain_id") in owners
                    for binding in domain.get("rule_bindings", []) if binding.get("rule_id") == rid]
        declared = {ref for binding in bindings for ref in binding.get("target_refs", [])}
        declared.update(ref for ref, req in scoped.items() if rid in req.get("rule_refs", []))
        targets = {ref for ref, req in scoped.items() if owners & set(req.get("domain_ids", []))}
        if not targets:
            targets = set(scoped)
        declared_exclusion = bool(bindings) and all(
            b.get("applicability") == "NOT_APPLICABLE" and str(b.get("not_applicable_reason") or "").strip()
            for b in bindings
        )
        rows = [row for row in items if isinstance(row, dict) and row.get("rule_id") == rid]
        signature = digest([rule, {ref: scoped[ref] for ref in sorted(targets)}, doc.get("prototype"),
                            bindings, [r for r in doc.get("cross_domain_conditions", []) if r.get("rule_id") == rid], doc.get("scope")])
        previous = next((r for r in (approved or []) if r["rule_id"] == rid), None)
        if previous and previous["binding"] == signature and previous["rules_version"] == catalog["rules_version"]:
            decision = dict(previous)
        else:
            status = "UNRESOLVED"
            basis = []
            refs = set()
            if rows:
                outcomes = set()
                for row in rows:
                    why = str(row.get("not_applicable_reason") or row.get("basis") or "").strip()
                    basis.append(why)
                    affected = {ref for ref in row.get("target_refs") or [] if isinstance(ref, str) and ref.strip()}
                    refs.update(affected)
                    if row.get("conclusion") == "NOT_APPLICABLE" or row.get("applicability") == "NOT_APPLICABLE":
                        accepted = (row.get("qa_approved_exemption") is True and why and affected
                                    and "ALL" not in affected and row.get("conclusion") in {"PASS", "NOT_APPLICABLE"}
                                    and (not targets or targets <= affected or (
                                        declared_exclusion and bool(targets & affected) and declared <= affected)))
                        outcomes.add("EXEMPT" if accepted else "UNRESOLVED")
                    elif row.get("conclusion") in {"PASS", "PASSED"}:
                        outcomes.add("PASSED")
                    else:
                        outcomes.add("FAILED")
                status = outcomes.pop() if len(outcomes) == 1 else "UNRESOLVED"
            decision = {"rule_id": rid, "version": rule.get("version"), "rules_version": catalog["rules_version"],
                        "severity": rule["severity"], "binding": signature, "status": status, "basis": basis,
                        "authority": "sdd-qa", "revision": doc.get("revision"), "target_refs": sorted(refs or targets),
                        "positive": rule.get("qa_positive_checks", []), "negative": rule.get("qa_negative_checks", [])}
        if active is not None and targets and not targets & active and not (declared & active):
            decision["status"] = "OUT_OF_SCOPE"
        decisions.append(decision)
    return decisions


def report_matches(report, ref, layer, test, *, strict=False):
    """Apply all supplied constraints to the same case, never to a batch union."""
    targets, links = report.get("target_refs"), report.get("target_tests")
    if targets and ref not in targets and ref.split("/")[0] not in targets:
        return False
    if links and test not in links.get(ref, []) and not (report.get("case_bindings") and test in links.get(ref.split("/")[0], [])):
        return False
    if report.get("layer") and report["layer"] != layer:
        return False
    mappings = report.get("case_bindings")
    if mappings is not None:
        return any(row["test_id"] == test and row["layer"] == layer and ref in row["condition_refs"] for row in mappings)
    return not strict or bool(links and report.get("layer") == layer)


def governance_errors(doc):
    """Validate the active hierarchy, dependency graph and unambiguous ownership."""
    for field in ("principles", "invariants", "boundaries"):
        ids = [row["id"] for row in doc[field]]
        if len(set(ids)) != len(ids):
            yield ("DUPLICATE_BOUNDARY_ID" if field == "boundaries" else "DUPLICATE_ID", field, "Use unique IDs.")
    nodes = {row["id"]: row for row in doc["boundaries"] if not row.get("retired")}
    owners = {}
    for key, node in nodes.items():
        kind = node["kind"]
        if not key.startswith(kind + "-"):
            yield "INVALID_BOUNDARY_ID", key, f"Expected {kind} prefix."
        parent_kind = {"SUB": "SYS", "CMP": "SUB"}.get(kind)
        parent = node.get("parent_id")
        if (parent_kind and nodes.get(parent, {}).get("kind") != parent_kind) or (not parent_kind and parent):
            yield "INVALID_BOUNDARY_PARENT", key, f"Expected parent kind {parent_kind}, got {parent!r}."
        for target in node["allowed_dependencies"]:
            if target not in nodes or target == key:
                yield "INVALID_DEPENDENCY", key, f"Invalid dependency {target}."
        for path in node["owned_paths"]:
            norm = path.strip().replace(chr(92), "/").rstrip("/")
            if not norm or norm.startswith("/") or ":" in norm or ".." in norm.split("/"):
                yield "INVALID_OWNERSHIP", key, f"Invalid project path {path!r}."
            if norm in owners:
                yield "INVALID_OWNERSHIP", key, f"Duplicate owner of {norm}: {owners[norm]}."
            owners[norm] = key
    visited = set()

    def visit(key, stack):
        if key in stack:
            yield "DEPENDENCY_CYCLE", key, f"Dependency cycle through {key}."
        elif key not in visited and key in nodes:
            visited.add(key)
            for target in nodes[key]["allowed_dependencies"]:
                yield from visit(target, stack | {key})

    for key in nodes:
        yield from visit(key, set())

def implementation_edges(project):
    """Inspect imports among owned Python sources. Other languages need their own executable checks."""
    import data_contracts as dc
    from sdd_impact import _closure

    owners = {}
    for key, node in project.nodes.items():
        for pattern in node["owned_paths"]:
            for path in project._files(pattern):
                if path.endswith(".py"):
                    owners.setdefault(path, set()).add(key)
    modules = {}
    for path, candidates in owners.items():
        most_specific = candidates - project._ancestors(candidates)
        if len(most_specific) != 1:
            raise ValueError(f"Ambiguous ownership for {path}: {sorted(candidates)}")
        module = path[:-3].replace("/", ".").removesuffix(".__init__")
        for name in {module, module.removeprefix("src.")}:
            modules[name] = (path, next(iter(most_specific)))
    results = []
    for path in sorted(owners):
        source = modules[path[:-3].replace("/", ".").removesuffix(".__init__")][1]
        allowed = set()
        for key in {source} | project._ancestors({source}):
            allowed.update(_closure(project.nodes[key]["allowed_dependencies"], project.children))
        tree = ast.parse(dc.checked_regular_file(project.root, path).read_bytes(), filename=path)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                prefix = path.split("/")[:-node.level] if node.level else []
                base = ".".join([*prefix, node.module or ""]).rstrip(".")
                names = [base, *(f"{base}.{a.name}" for a in node.names)]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            for name in names:
                if name in modules:
                    target = modules[name][1]
                    if source != target and target not in project._ancestors({source}):
                        results.append({"source": source, "target": target, "path": path, "line": node.lineno,
                                        "allowed": target in allowed, "digest": project.digest(path)})
    return results
