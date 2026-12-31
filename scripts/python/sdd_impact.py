"""Project-local verification inputs and conservative component impact analysis."""

from __future__ import annotations

import fnmatch
import re
import stat
import subprocess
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


def _git(root, *args):
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, check=False)
    if result.returncode:
        raise ValueError(f"Cannot establish workspace baseline with git {args[0]}.")
    return result.stdout.decode("utf-8").rstrip("\n")


def _product_file(path):
    # Core journals, outputs and task progress have their own validators.
    return not (path.startswith(("evidence/", "decisions/", ".sdd/locks/", ".sdd/workflows/"))
                or path.startswith(("specs/", "refactors/")) and path.endswith("/tasks.json")
                or re.fullmatch(r"refactors/REF-[0-9]+/v[0-9]+/(?:migration-writes|closeout|EVD-[0-9]+)\.json", path))


def differences(before, after):
    return {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}


def workspace_changes(before, after):
    if (not isinstance(before, dict) or not after or set(before) != {"commit", "index", "files"}
            or not isinstance(before["files"], dict) or not isinstance(before["index"], dict)):
        raise ValueError("Missing workspace baseline. Revalidate the affected inputs.")
    if bool(before["commit"]) != bool(after["commit"]):
        raise ValueError("Git baseline unavailable. Revalidate the affected inputs.")
    return differences(before["files"], after["files"]) | differences(before["index"], after["index"])


def check_legacy_writes(project, path, authorization, sources, writable, excluded):
    """Old packages can explain transitions for known files, never establish a new plan."""
    try:
        raw = dc.checked_regular_file(project.root, path).read_bytes()
    except FileNotFoundError:
        writes = {}
    else:
        data = dc.load_strict_json_bytes(raw)
        if not isinstance(data, dict) or data.get("authorization_digest") != project.digest(authorization):
            raise ValueError(f"STALE_EVIDENCE: {path} must bind the original authorization.")
        writes = data.get("writes")
        if not isinstance(writes, dict) or not writes:
            raise ValueError(f"INVALID_MIGRATION_WRITES: {path}")
    for name, value in writes.items():
        if (not isinstance(value, dict) or value.keys() != {"before", "after"}
                or not any(name in src and src[name] == value["before"] for src in sources)
                or value["before"] == value["after"]):
            raise ValueError(f"INVALID_MIGRATION_WRITES: {name}")
        check_scope(name, writable, excluded)
    for source in sources:
        for name, original in source.items():
            try:
                actual = project.digest(name)
            except FileNotFoundError:
                actual = None
            if actual != writes.get(name, {}).get("after", original):
                raise ValueError(f"STALE_EVIDENCE: {name} differs from its approved legacy transition.")


def check_scope(path, writable, excluded):
    import os

    def matches(path, scopes):
        path = os.path.normcase(path)
        for scope in scopes:
            prefix = os.path.normcase(scope.rstrip("/"))
            if scope == "ALL" or path == prefix or path.startswith(prefix + os.sep):
                return True
        return False

    if not matches(path, writable) or matches(path, excluded):
        raise ValueError(f"OUT_OF_AUTHORIZED_SCOPE: {path}")


def authorized_changes(before, after, writable, excluded):
    """Compare real index and working bytes independently of reported writes."""
    changed = workspace_changes(before, after)
    for path in sorted(changed):
        check_scope(path, writable, excluded)
    return changed


class ProjectInputs:
    """Resolve both source dependencies and reverse consumers from the same graph."""

    def __init__(self, root: Path):
        self.root = root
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

    def workspace(self):
        """Capture content identities only, including uncommitted and staged inputs."""
        index = {}
        commit = None
        if (self.root / ".git").exists():
            # An initialized repository may have an index but no first commit.
            head = _git(self.root, "rev-parse", "--revs-only", "HEAD")
            commit = head or None
            for entry in _git(self.root, "ls-files", "--stage", "-z").split("\0"):
                if entry:
                    meta, path = entry.split("\t", 1)
                    if not meta.endswith(" 0"):
                        raise ValueError(f"Unmerged index entry: {path}")
                    if _product_file(path):
                        index[path] = meta
            paths = set(index) | set(self.shared)
            untracked = _git(self.root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
            # Match input discovery for generated caches. Tracked files and
            # explicitly bound inputs are still checked independently.
            paths.update(p for p in untracked if p and not _IGNORED_DIRS.intersection(p.split("/")[:-1]))
        else:
            paths = self._files("**", workspace=True)
        files = {}
        for path in sorted(paths):
            if not _product_file(path):
                continue
            try:
                files[path] = self.digest(path)
            except FileNotFoundError:
                if path not in index:
                    raise ValueError(f"Workspace changed while reading {path}.") from None
        return {"commit": commit, "index": index, "files": files}

    def digest(self, path):
        return dc.sha256_bytes(dc.checked_regular_file(self.root, path).read_bytes())

    def direct_input(self, case, path):
        return (path == case["asset_path"] or path in self.shared or Path(path).name in _SHARED
                or any(_matches(path, pattern) for pattern in case["inputs"])
                or any(_matches(path, pattern) for key in case["components"]
                       for pattern in self.nodes.get(key, {}).get("owned_paths", [])))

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

    def _files(self, pattern, *, workspace=False):
        """Expand a file, directory, or glob without walking links or escaping the root."""
        pattern = dc.validate_rel_path(pattern.rstrip("/"))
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
                if rel in _IGNORED_REL_DIRS or (workspace and rel in {"evidence", "decisions"}):
                    continue
                pending.extend(p for p in path.iterdir() if p.name not in _IGNORED_DIRS)
            elif rel != "." and _matches(rel, pattern):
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
