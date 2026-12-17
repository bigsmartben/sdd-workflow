"""Report the cleanup precondition, delivery phase and residual references, read-only."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

PHASES = ("OFFLINE_ITERATION", "ONLINE_MAINTENANCE")
DEFAULT_PHASE = "ONLINE_MAINTENANCE"
MAX_TEXT_BYTES = 1_000_000
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
FIELD = re.compile(r"^\s*[-*]\s+\*\*(?P<name>[^*]+)\*\*\s*:\s*(?P<value>.*?)\s*$")
LINK = re.compile(r"!?\[[^\]\n]*\]\(\s*<?(?P<target>[^)\s>]+)>?(?:\s+\"[^\"\n]*\")?\s*\)")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
FENCE = re.compile(r"^\s*(```|~~~)")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(root, *args):
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, check=False,
        )
    except OSError as exc:
        raise ValueError(f"Git is unavailable: {exc}") from exc
    return result.returncode, result.stdout


def unfilled(value):
    return not value or (value.startswith("[") and value.endswith("]"))


def dirty_paths(status):
    """Parse ``git status --porcelain=v1 -z``; renames and copies carry a source field."""
    entries = iter(status.split("\0"))
    found = set()
    for entry in entries:
        if len(entry) < 4:
            continue
        found.add(entry[3:])
        if entry[0] in "RC" or entry[1] in "RC":
            source = next(entries, "")
            if source:
                found.add(source)
    return sorted(found)


def read_phase(root):
    path = root / ".sdd" / "memory" / "constitution.md"
    require(path.is_file(), "Missing .sdd/memory/constitution.md")
    text = COMMENT.sub("", path.read_text(encoding="utf-8"))
    sections = re.findall(r"^## Delivery Phase[ \t]*$", text, flags=re.MULTILINE)
    require(len(sections) <= 1, "Duplicate Delivery Phase section")
    fields = {}
    if sections:
        body = re.split(r"^## Delivery Phase[ \t]*$", text, flags=re.MULTILINE)[1]
        body = re.split(r"^#{1,2} ", body, maxsplit=1, flags=re.MULTILINE)[0]
        for line in body.splitlines():
            match = FIELD.match(line)
            if not match:
                continue
            name = match["name"].strip().lower()
            require(name not in fields, f"Duplicate Delivery Phase field: {match['name'].strip()}")
            fields[name] = match["value"].strip().strip("`")
    phase = fields.get("phase", "")
    baseline = fields.get("compatibility baseline", "")
    if unfilled(phase):
        return {"phase": DEFAULT_PHASE, "phase_source": "default", "compatibility_baseline": None}
    require(phase in PHASES, f"Unknown delivery phase: {phase}")
    if phase == "ONLINE_MAINTENANCE":
        require(not unfilled(baseline) and baseline.upper() != "N/A",
                "ONLINE_MAINTENANCE requires a Compatibility Baseline")
    else:
        baseline = None
    return {"phase": phase, "phase_source": "declared", "compatibility_baseline": baseline}


def tracked_files(root):
    code, out = git(root, "ls-files", "-z")
    require(code == 0, "Cannot list tracked files")
    names = [name for name in out.decode("utf-8").split("\0") if name]
    # Align owns the corpus, including intentional references to deprecated aliases.
    return sorted(
        name for name in names
        if not name.startswith(".sdd/")
        or (name.startswith(".sdd/memory/") and name != ".sdd/memory/domain.md")
    )


def read_text(path):
    try:
        if not path.is_file() or path.stat().st_size > MAX_TEXT_BYTES:
            return None
        data = path.read_bytes()
        if b"\0" in data:
            return None
        return data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def broken_links(root, name, text):
    found = []
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        for match in LINK.finditer(line):
            target = match["target"]
            if target.startswith(("#", "/")) or SCHEME.match(target) or any(c in target for c in "[]{}<"):
                continue
            relative = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not relative:
                continue
            resolved = (root / name).parent / relative
            try:
                resolved.resolve().relative_to(root.resolve())
            except ValueError:
                continue
            if not resolved.exists():
                found.append({"file": name, "line": number, "target": target})
    return found


def retired_references(name, text, tokens):
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for token in tokens:
            if token in line:
                found.append({"token": token, "file": name, "line": number})
    return found


def main():
    # Importing an installed helper must not create an untracked file before git status.
    sys.dont_write_bytecode = True
    from common import get_repo_root

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", required=True)
    parser.add_argument("--retired", action="append", default=[], metavar="TOKEN",
                        help="Retired path or ID whose remaining references are reported")
    args = parser.parse_args()
    try:
        tokens = []
        for token in args.retired:
            require(token.strip() == token and token and "\n" not in token,
                    f"Invalid retired token: {token!r}")
            if token not in tokens:
                tokens.append(token)
        root = get_repo_root(Path(__file__))
        code, out = git(root, "rev-parse", "--show-toplevel")
        require(code == 0, "Cleanup requires a Git repository")
        require(Path(out.decode("utf-8").strip()).resolve() == root.resolve(),
                "The project root must be the Git repository root")
        code, out = git(root, "rev-parse", "--verify", "--quiet", "HEAD")
        require(code == 0, "Cleanup requires a committed HEAD")
        base_commit = out.decode("ascii").strip()
        code, out = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
        require(code == 0, "Cannot read the Git working tree status")
        dirty = dirty_paths(out.decode("utf-8"))
        result = {"clean": not dirty, "dirty": dirty, "base_commit": base_commit}
        result.update(read_phase(root))
        links = []
        references = []
        for name in tracked_files(root):
            text = read_text(root / name)
            if text is None:
                continue
            if name.lower().endswith(".md"):
                links.extend(broken_links(root, name, text))
            if tokens:
                references.extend(retired_references(name, text, tokens))
        result["broken_links"] = links
        result["retired_references"] = references
        result["residue_free"] = not dirty and not links and not references
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
