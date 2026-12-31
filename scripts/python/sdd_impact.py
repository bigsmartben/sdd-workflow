"""Project-local verification inputs and conservative component impact analysis."""

from __future__ import annotations

import fnmatch
import stat
from pathlib import Path

import data_contracts as dc

GOVERNANCE = ".sdd/governance.json"
_SHARED = {
    "Cargo.lock",
    "Cargo.toml",
    "pubspec.lock",
    "pubspec.yaml",
    "pyproject.toml",
    "uv.lock",
    "requirements.txt",
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "go.mod",
    "go.sum",
    "pom.xml",
    "build.gradle",
    "CMakeLists.txt",
    "Makefile",
    "conftest.py",
    "tests/conftest.py",
}
_IGNORED_DIRS = frozenset({
    ".git",
    "__pycache__",
    ".venv",
    "node_modules",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
})
_IGNORED_REL_DIRS = frozenset({".sdd/workflows", ".sdd/locks"})


def _matches(path, pattern):
    pattern = pattern.rstrip("/")
    if path == pattern or path.startswith(pattern + "/") or fnmatch.fnmatchcase(path, pattern):
        return True
    return "**/" in pattern and _matches(path, pattern.replace("**/", "", 1))


def _closure(initial, edges):
    found = set(initial)
    queue = list(found)
    while queue:
        for node in edges.get(queue.pop(), ()):
            if node not in found:
                found.add(node)
                queue.append(node)
    return found


def execution_changes(paths, acceptance, contract):
    """Separate frozen, reviewed inputs from executable source changes."""
    if not acceptance:
        return paths
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        raise ValueError("changed_paths must be a list of project-relative paths.")
    reviewed = {GOVERNANCE, ".sdd/contracts/domain-rules.json"}
    reviewed.update(acceptance[k] for k in ("authorization_path", "review_approval_path", "contract_path"))
    reviewed.update(p for p in contract["content_digests"] if p.endswith(("/uat.json", "/prototype.html")))
    return [p for p in paths if p not in reviewed]


def condition_changes(original, current, *, build_changed):
    """Compare independently derived baselines, never a subset selected by test results."""
    from sdd_conditions import compare

    if not original or not current:
        return []
    return compare(original["conditions"], current["conditions"], build_changed=build_changed)


def condition_gap(case, changes):
    by_id = {row["condition_id"]: row for row in changes}
    for ref in case["condition_refs"]:
        key = f"{ref}/{case['layer']}"
        row = by_id.get(key)
        if not row:
            return f"REVALIDATE {key}: Missing condition dependency binding."
        if row["action"] != "CHECK_REUSE":
            return f"{row['action']} {key}: {row['reason']}"
    return None


class ProjectInputs:
    """Resolve both source dependencies and reverse consumers from the same graph."""

    def __init__(self, root: Path, *, verified_before_digests=None):
        self.root = root
        # Only the baseline resolver supplies these after verifying authorization,
        # original digests and current bytes (including confirmed deletions).
        self.verified_before_digests = verified_before_digests or {}
        self.governance = {}
        self.shared = {}
        try:
            raw = dc.checked_regular_file(root, GOVERNANCE).read_bytes()
        except FileNotFoundError:
            pass
        else:
            self.governance = dc.load_strict_json_bytes(raw)
            self.shared[GOVERNANCE] = dc.sha256_bytes(raw)
        self.nodes = {}
        self.edges = {}
        self.reverse = {}
        self.children = {}
        self.gaps = []
        for node in self.governance.get("boundaries", []):
            key = node["id"]
            if node.get("retired"):
                continue
            if key in self.nodes:
                raise ValueError(f"Duplicate boundary {key}.")
            self.nodes[key] = node
            self.edges[key] = set(node["allowed_dependencies"])
        for key, node in self.nodes.items():
            parent = node.get("parent_id")
            if parent:
                if parent not in self.nodes:
                    self.gaps.append(f"Missing parent {parent}")
                else:
                    # A dependency on a subsystem includes its children.
                    self.edges[parent].add(key)
                    self.children.setdefault(parent, set()).add(key)
                    ancestor = parent
                    seen = {key}
                    while ancestor in self.nodes and ancestor not in seen:
                        seen.add(ancestor)
                        self.edges[key].update(self.nodes[ancestor]["allowed_dependencies"])
                        ancestor = self.nodes[ancestor].get("parent_id")
                    if ancestor in seen:
                        self.gaps.append(f"Parent cycle at {key}")
            if node["kind"] == "CMP" and not node["owned_paths"]:
                self.gaps.append(f"No owned paths for {key}")
        for key, dependencies in self.edges.items():
            for dependency in dependencies:
                if dependency not in self.nodes:
                    self.gaps.append(f"Unknown dependency {dependency}")
                self.reverse.setdefault(dependency, set()).add(key)
        for name in sorted(_SHARED):
            try:
                self.shared[name] = self.digest(name)
            except FileNotFoundError:
                continue

    def digest(self, path):
        if path in self.verified_before_digests:
            return self.verified_before_digests[path]
        return dc.sha256_bytes(dc.checked_regular_file(self.root, path).read_bytes())

    def impact(self, changed):
        if not isinstance(changed, list) or not all(isinstance(path, str) for path in changed):
            raise ValueError("changed_paths must be a list of project-relative paths.")
        reasons = list(self.gaps)
        direct = set()
        for path in changed:
            dc.validate_rel_path(path)
            owners = {
                key
                for key, node in self.nodes.items()
                if any(_matches(path, pattern) for pattern in node["owned_paths"])
            }
            components = {key for key in owners if self.nodes[key]["kind"] == "CMP"}
            if not owners or path == GOVERNANCE or path in self.shared or Path(path).name in _SHARED:
                reasons.append(f"Shared or unowned input: {path}")
            else:
                resolved = components or {
                    k for k in _closure(owners, self.children) if self.nodes.get(k, {}).get("kind") == "CMP"
                }
                if not resolved and not any(
                    self.nodes.get(k, {}).get("kind") == "CMP" for k in _closure(owners, self.reverse)
                ):
                    reasons.append(f"No component boundary owns: {path}")
                else:
                    direct.update(resolved or owners)
        affected = set(self.nodes) if reasons else _closure(direct, self.reverse)
        return {
            "affected_components": sorted(k for k in affected if self.nodes[k]["kind"] == "CMP"),
            "full_regression": bool(reasons),
            "reasons": sorted(set(reasons)),
        }

    def _ancestors(self, keys):
        found = set()
        for key in keys:
            parent = self.nodes.get(key, {}).get("parent_id")
            seen = {key}
            while parent in self.nodes and parent not in seen:
                seen.add(parent)
                found.add(parent)
                parent = self.nodes[parent].get("parent_id")
        return found

    def _files(self, pattern):
        """Expand a file, directory, or glob without walking links or escaping the root."""
        pattern = dc.validate_rel_path(pattern.rstrip("/"))
        for path in self.verified_before_digests:
            if _matches(path, pattern):
                yield path
        prefix = []
        for part in pattern.split("/"):
            if any(c in part for c in "*?["):
                break
            prefix.append(part)
        base = self.root
        for part in prefix:
            base = base / part
            try:
                base.lstat()
            except FileNotFoundError:
                return
            if dc._is_symlink_or_reparse(base):
                raise ValueError(f"Linked input: {base}")
        pending = [base]
        while pending:
            path = pending.pop()
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                continue
            if path != self.root and dc._is_symlink_or_reparse(path):
                raise ValueError(f"Linked input: {path}")
            rel = "." if path == self.root else path.relative_to(self.root).as_posix()
            if stat.S_ISDIR(mode):
                if rel in _IGNORED_REL_DIRS:
                    continue
                pending.extend(p for p in path.iterdir() if p.name not in _IGNORED_DIRS)
            elif rel != "." and rel not in self.verified_before_digests and _matches(rel, pattern):
                yield rel

    def snapshot(self, case, *, condition_bound=False):
        paths = set()
        asset_path = dc.validate_rel_path(case["asset_path"])
        components = set(case["components"])
        if not components <= self.nodes.keys():
            raise ValueError(f"Unknown components: {sorted(components - self.nodes.keys())}")
        if not components and not case["inputs"]:
            raise ValueError("Specify components or source inputs for each case.")
        dep_nodes = _closure(components, self.edges)
        for key in dep_nodes | self._ancestors(dep_nodes):
            for pattern in self.nodes.get(key, {}).get("owned_paths", []):
                paths.update(self._files(pattern))
        for pattern in case["inputs"]:
            files = set(self._files(pattern))
            if not files:
                raise ValueError(f"No inputs matching {pattern}.")
            paths.update(files)
        if not paths:
            raise ValueError("No source inputs found for the case.")
        paths.add(asset_path)
        shared = dict(self.shared)
        if condition_bound:
            # A scoped claim binds the execution policy and relevant constraints
            # separately. An explicit source dependency still hashes its bytes.
            shared.pop(GOVERNANCE, None)
        return {**shared, **{path: self.digest(path) for path in sorted(paths)}}
