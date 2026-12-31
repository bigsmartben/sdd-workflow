"""Derive verification obligations before looking at assignments or results."""

from __future__ import annotations

import ast
import hashlib
import json


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode()).hexdigest()


def target_criteria(doc):
    """Keep criterion IDs independent of ordering, paths and evidence."""
    targets = doc.get("targets")
    if isinstance(targets, dict):
        for key, target in targets.items():
            criteria = target.get("criteria") if isinstance(target, dict) else None
            if isinstance(criteria, dict):
                for cid, criterion in criteria.items():
                    yield key, f"{key}/{cid}", criterion


def meets(criterion, observed):
    """Execution status describes the check. The criterion judges its observation."""
    expected = criterion["expected"]
    if criterion["operator"] == "eq":
        return observed == expected and isinstance(observed, bool) == isinstance(expected, bool)
    if type(observed) not in (int, float):
        return False
    return observed <= expected if criterion["operator"] == "lte" else observed >= expected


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
    policy_inputs = (governance or {}).get("policy_inputs", {})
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
                     if sid == "GOV-PHASE" or name == sid or not entry.get("applies_to") or sid in entry["applies_to"]
                     or set(entry["applies_to"]) & constraints.keys()]
        governing.extend(policy_inputs.get(r["id"], {}) for r in list(governing))
        rows[key] = {
            "condition_id": key, "condition_ref": ref, "source_id": sid, "layer": layer,
            "criterion": criterion, "rule_id": rule, "revision": source["source_revision"],
            "dependency_digest": digest([ref, layer, criterion, phase, governing, *bindings]),
        }

        if doc.get("artifact") == "refactor-package" and sid in doc["targets"]:
            rows[key]["measured_paths"] = doc["targets"][sid]["paths"]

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
                baseline = [sid, source["source_revision"], doc.get("content_digests")]
                add(sid, layer, "Preserve: " + ", ".join(doc["behaviors"]), baseline)
                for key, ref, criterion in target_criteria(doc):
                    if key in active:
                        add(ref, criterion["layer"], criterion, baseline, doc["targets"][key]["paths"])
            elif name == "findings":
                finding = next((f for f in doc.get("findings", []) if isinstance(f, dict) and f.get("finding_id") == sid), None)
                add(sid, layer, sid, finding)
            else:
                add(sid, layer, sid, doc.get("experiment_spec"), doc.get("demo_spec"))
    for decision in decisions:
        if decision["status"] in {"EXEMPT", "OUT_OF_SCOPE"}:
            continue
        rid = decision["rule_id"]
        if decision["status"] not in {"PASSED", "APPLICABLE"}:
            problems.append(f"{rid} has no current applicability verdict")
        for kind in ("positive", "negative"):
            for index, check in enumerate(decision[kind], 1):
                add(f"{rid}/{kind.upper()}{index}", "INTEGRATION", check, rules[rid], rule=rid)
    if governance and rows:
        add("GOV-PHASE", "DELIVERABLE", phase["compatibility_baseline"], governance["verification_obligations"])
        rows["GOV-PHASE/DELIVERABLE"]["governance_refs"] = sorted(constraints)
        for entry in constraints.values():
            if layer := entry.get("verification_layer"):
                add(entry["id"], layer, entry["statement"], entry)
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
            if len(options) == 1 and not source.startswith("T-"):
                aliases.add(f"{source}/{row['layer']}")
            if source.startswith("F-"):
                aliases.add(f"{source}/REGRESSION")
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

def applicable_rules(doc, catalog, domains, items, *, approved=None, active=None, lint=False):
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
            if lint:
                # Carry applicable checks into planning. This is not evidence of delivery.
                status = "APPLICABLE"
                refs.update(declared)
                if any(b.get("applicability") == "NOT_APPLICABLE" for b in bindings):
                    status = "EXEMPT" if declared_exclusion else "UNRESOLVED"
                    basis = [b.get("not_applicable_reason", "") for b in bindings]
            elif rows:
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
                        "authority": "linter" if lint else "sdd-qa", "revision": doc.get("revision"), "target_refs": sorted(refs or targets),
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


def governance_errors(doc, root=None):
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
    providers = {}
    for key, node in nodes.items():
        for api in node.get("provided_interfaces", []):
            from sdd_impact import _matches
            import data_contracts as dc

            ref = api["id"]
            if ref in providers:
                yield "AMBIGUOUS_INTERFACE", ref, f"Multiple providers: {providers[ref]}, {key}."
            providers[ref] = key
            if not any(_matches(api["path"], pattern) for pattern in node["owned_paths"]):
                yield "INVALID_OWNERSHIP", ref, f"{key} does not own {api['path']}."
            if root:
                try:
                    dc.validate_rel_path(api["path"])
                    if not dc.checked_regular_file(root, api["contract_ref"].split("#")[0]).read_bytes().strip():
                        raise ValueError("Empty contract")
                except (ValueError, OSError) as exc:
                    yield "MISSING_INTERFACE_CONTRACT", ref, str(exc)
    for key, node in nodes.items():
        for ref in node.get("required_interfaces", []):
            if ref not in providers:
                yield "MISSING_INTERFACE_PROVIDER", key, f"Unknown interface {ref}."
            elif not permitted_provider(nodes, key, providers[ref]):
                yield "INVALID_DEPENDENCY", key, f"No permission for provider of {ref}."
    for entry in doc["principles"] + doc["invariants"]:
        for ref in entry.get("applies_to", []) + entry.get("interface_refs", []) + [entry.get("boundary_ref", "")]:
            if ref.startswith(("SYS-", "SUB-", "CMP-", "IF-")) and ref not in nodes and ref not in providers:
                yield "INVALID_GOVERNANCE_SCOPE", entry["id"], f"Unknown scope {ref}."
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

def lineage(nodes, key):
    seen = set()
    while key in nodes and key not in seen:
        seen.add(key)
        key = nodes[key].get("parent_id")
    return seen


def permitted_provider(nodes, source, target):
    if nodes[target].get("parent_id") == source:
        return True
    for owner in lineage(nodes, source):
        if nodes[owner].get("parent_id") == nodes[target].get("parent_id"):
            return target in nodes[owner]["allowed_dependencies"]
    return False


def planning_policy(project, source, active):
    """Resolve declared use and existing callers without granting write access to providers."""
    doc = source["source_doc"]
    paths, interfaces = set(), set()
    if doc.get("artifact") == "refactor-package":
        items = (doc["targets"][key] for key in active & doc["targets"].keys())
        path_key = "paths"
    else:
        items = (row for row in doc.get("requirements", []) + doc.get("findings", [])
                 if isinstance(row, dict) and (row.get("req_id") or row.get("finding_id")) in active)
        path_key = "affected_paths"
    for item in items:
        paths.update(item.get(path_key, []))
        interfaces.update(item.get("interface_refs", []))
    source["affected_paths"] = sorted(paths)
    source["interface_refs"] = sorted(interfaces)
    # A prohibited dependency may itself be the subject of this work. Require its
    # removal at verification, without making that path part of the desired design.
    edges = implementation_edges(project, paths, interfaces) if paths or interfaces else []
    edges = [edge for edge in edges if edge["allowed"]]
    return scoped_policy(project, paths, active, edges, interfaces)


def owned_snapshot(project):
    return {path: project.digest(path) for node in project.nodes.values()
            for pattern in node["owned_paths"] for path in project._files(pattern)}


def scoped_policy(project, paths, active, edges, interfaces=()):
    """Select owners and consumers independently of the checkers used as proof."""
    from sdd_impact import _matches

    doc = project.governance
    direct, used = set(), set(interfaces)
    for path in paths:
        owners = {key for key, node in project.nodes.items()
                  if any(_matches(path, pattern) for pattern in node["owned_paths"])}
        direct.update(owners - project._ancestors(owners))
        # Retain charter declarations for aggregate paths and unscanned languages.
        if not path.endswith(".py"):
            for key in owners | project._ancestors(owners):
                used.update(project.nodes[key].get("required_interfaces", []))
    direct.update(key for edge in edges for key in (edge["source"], edge["target"]))
    providers = {api["id"]: (key, api["path"]) for key, node in project.nodes.items()
                 for api in node.get("provided_interfaces", [])}
    affected = {ref for ref, (_, path) in providers.items() if any(_matches(path, p) for p in paths)}
    used.update(affected)
    for edge in edges:
        used.update(api["id"] for api in project.nodes[edge["target"]].get("provided_interfaces", [])
                    if api["path"] == edge["target_path"])
    if missing := used - providers.keys():
        raise ValueError(f"Missing interface providers: {sorted(missing)}")
    direct.update(providers[ref][0] for ref in used)
    direct.update(key for key, node in project.nodes.items() if affected.intersection(node.get("required_interfaces", [])))
    owners = direct | project._ancestors(direct)
    policy = {**doc, "boundaries": [node for key, node in project.nodes.items() if key in owners]}
    for name in ("principles", "invariants"):
        policy[name] = []
        for row in doc[name]:
            applicable = direct if row.get("scope") == "SELF" else owners
            if row.get("boundary_ref") and row["boundary_ref"] not in applicable:
                continue
            if row.get("interface_refs") and not used.intersection(row["interface_refs"]):
                continue
            if not row.get("applies_to") or set(row["applies_to"]) & (active | used | applicable):
                policy[name].append(row)
    bindings = {}
    for entry in policy["principles"] + policy["invariants"] + policy["boundaries"]:
        refs = set(entry.get("checker_paths", []))
        refs.update(api["contract_ref"].split("#")[0] for api in entry.get("provided_interfaces", []) if api["id"] in used)
        if refs:
            bindings[entry["id"]] = {path: project.digest(path) for path in sorted(refs)}
    policy["policy_inputs"] = bindings
    return policy


def implementation_edges(project, paths=None, interfaces=()):
    """Trace local Python imports from affected files, including same-owner forwarding."""
    import data_contracts as dc
    from sdd_impact import _closure, _matches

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
    graph = {}
    reverse = {}
    syntax_errors = {}
    for path in sorted(owners):
        source = modules[path[:-3].replace("/", ".").removesuffix(".__init__")][1]
        chain = lineage(project.nodes, source)
        uses = {ref for key in chain for ref in project.nodes[key].get("required_interfaces", [])}
        try:
            tree = ast.parse(dc.checked_regular_file(project.root, path).read_bytes(), filename=path)
        except SyntaxError as exc:
            syntax_errors[path] = exc
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                prefix = path.split("/")[:-node.level] if node.level else []
                base = ".".join([*prefix, node.module or ""]).rstrip(".")
                names = [f"{base}.{a.name}" if f"{base}.{a.name}" in modules else base for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            for name in names:
                if name in modules:
                    destination, target = modules[name]
                    graph.setdefault(path, set()).add(destination)
                    reverse.setdefault(destination, set()).add(path)
                    if target in chain:
                        continue
                    exports = project.nodes[target].get("provided_interfaces", [])
                    public = [api["id"] for api in exports if api["path"] == destination]
                    declared = "provided_interfaces" in project.nodes[target]
                    permitted = permitted_provider(project.nodes, source, target) and (not declared or bool(uses.intersection(public)))
                    results.append({"source": source, "target": target, "path": path, "line": node.lineno,
                                    "target_path": destination, "allowed": permitted, "digest": project.digest(path),
                                    "target_digest": project.digest(destination)})
    reachable = set(owners)
    if paths is not None:
        roots = {path for path in owners if any(_matches(path, p) for p in paths)}
        # An interface used by a new caller brings its implementation into review.
        # Only a change to the provider itself affects the other callers.
        providers = {api["path"] for node in project.nodes.values()
                     for api in node.get("provided_interfaces", []) if api["id"] in interfaces}
        reachable = _closure(_closure(roots, reverse) | providers, graph)
    for path in sorted(syntax_errors.keys() & reachable):
        raise syntax_errors[path]
    return [row for row in results if row["path"] in reachable]
