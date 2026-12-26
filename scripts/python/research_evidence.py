"""Reconcile Research inspection records with current project files, read-only."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import sys
from collections import defaultdict
from pathlib import Path, PureWindowsPath

from common import get_repo_root


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_path(name):
    require(isinstance(name, str) and name and not PureWindowsPath(name).anchor,
            f"Expected a project-relative path: {name!r}")
    require("\\" not in name and ":" not in name and
            all(part not in {"", ".", ".."} and part.rstrip(" .") == part
                for part in name.split("/")), f"Unsafe path: {name!r}")


def paths(values):
    require(isinstance(values, list), "Expected a list of paths")
    for name in values:
        validate_path(name)
    return set(values)


def checked_mode(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and
            not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            f"Linked path: {path}")
    return info.st_mode


def inventory(root, roots, exclude):
    """Enumerate actual directory entries, including new and untracked files."""
    require(isinstance(exclude, dict), "Expected exclusion reasons")
    for name, reason in exclude.items():
        validate_path(name)
        require(isinstance(reason, str) and reason.strip(), f"Missing exclusion reason: {name}")
    selected = set() if roots == ["."] else paths(roots)  # A single dot selects the project root.
    require(roots, "Missing scope roots")
    ancestors = {parent.as_posix() for name in selected for parent in Path(name).parents}
    missing = selected.copy()
    found = {}

    def visit(directory, inside):
        for item in directory.iterdir():
            name = item.relative_to(root).as_posix()
            if (
                item.name == ".git"
                or name in {".sdd", ".agents/skills/sdd-workflow", "tests/research", "tests/explore"}
                or name in exclude
            ):
                continue
            included = inside or name in selected
            if not included and name not in ancestors:
                continue
            missing.discard(name)
            mode = checked_mode(item)
            if stat.S_ISDIR(mode):
                visit(item, included)
            else:
                require(included and stat.S_ISREG(mode), f"Unsupported file: {name}")
                found[name] = item

    visit(root, not selected)
    require(not missing, f"Missing or excluded scope roots: {sorted(missing)}")
    return found


def reconcile(root, record):
    require(isinstance(record, dict) and record.get("policy") == "source-ssot-v1",
            "Missing or unsupported evidence policy")
    mode = record["mode"]
    require(mode in ("full", "incremental"), "Unknown inspection mode")
    current = inventory(root, record["roots"], record["exclude"])
    entries = paths(record["entrypoints"])
    reason = record.get("no_entrypoints")
    require(entries or (isinstance(reason, str) and reason.strip()), "Unconfirmed entrypoints")
    files = record["files"]
    require(isinstance(files, dict), "Expected file records")
    hashes = {}
    valid = set()
    recorded = set()
    consumers = defaultdict(set)
    for name, details in files.items():
        validate_path(name)
        require(isinstance(details, dict) and details.get("kind") in ("source", "config"),
                f"Invalid file record: {name}")
        for dependency in paths(details.get("depends_on", [])):
            consumers[dependency].add(name)
        if name not in current:
            continue
        data = current[name].read_bytes()
        hashes[name] = hashlib.sha256(data).hexdigest()
        if "sha256" in details or "anchor" in details:
            recorded.add(name)
        anchor = details.get("anchor")
        if details.get("sha256") != hashes[name] or not isinstance(anchor, str):
            continue
        if anchor == "<empty>" and not data.strip():
            valid.add(name)
        elif anchor.strip() and anchor.encode("utf-8") in data:
            valid.add(name)

    # Propagate stale evidence through callers, including cyclic dependency graphs.
    stale = list(consumers.keys() - valid)
    while stale:
        for caller in consumers[stale.pop()] & valid:
            valid.remove(caller)
            stale.append(caller)

    unknown = current.keys() - files.keys()
    removed = files.keys() - current.keys()
    complete = not unknown and not removed and entries <= valid
    total = len(current)
    required = total if mode == "incremental" else total - total // 5
    invalidated = recorded - valid
    return {
        "stale": sorted(invalidated),
        "production": sum(files[name]["kind"] == "source" for name in hashes),
        "mode": mode, "roots": record["roots"], "total": total, "inspected": len(valid),
        "hashes": dict(sorted(hashes.items())), "pending": sorted(current.keys() - valid),
        "unknown": sorted(unknown), "removed": sorted(removed),
        "entrypoints": len(entries), "missing_entrypoints": sorted(entries - valid),
        "meets_minimum": complete and not invalidated and len(valid) >= required,
    }


def unique_fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON field")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope")
    parser.add_argument("--json", action="store_true", required=True)
    args = parser.parse_args()
    try:
        require(re.fullmatch(r"(sys|sub|cmp)-[a-z0-9]+(-[a-z0-9]+)*", args.scope),
                "Expected a sys-, sub- or cmp- scope slug")
        root = get_repo_root(Path(__file__))
        path = root
        for part in ("tests", "research", "evidence", args.scope + ".json"):
            path = path / part
            mode = checked_mode(path)
        require(stat.S_ISREG(mode), "Expected a regular evidence file")
        raw = path.read_bytes()
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
        result = reconcile(root, record)
        result["record_sha256"] = hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
