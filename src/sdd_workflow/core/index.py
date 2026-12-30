"""Merge only explicitly managed, single-line static pointers."""

from __future__ import annotations

import re
from pathlib import Path

from .._file_policy import project_files
from .render import resolve_command_refs

_POINTERS = {
    "governance": ".sdd/governance.json",
    "roles": ".sdd/contracts/roles.json",
    "core": ".sdd/core.json",
    "workflow": ".agents/skills/sdd-workflow/SKILL.md",
}
_MARKER = re.compile(r"^- .+ <!-- sdd:index:(\w+) -->$")
_LEGACY = re.compile(
    r"\b(?:DEC-\d{3,}|(?:SYS|SUB|CMP|INV|PRN)-[A-Z0-9-]+|OFFLINE_ITERATION|ONLINE_MAINTENANCE)\b|"
    r"\bSYS/SUB/CMP\b|managed via `?sdd\.govern`?|架构边界|治理版本|宪章版本|"
    r"architecture boundaries|\b(?:governance|constitution)[^\n]*(?:\bversion\b|\bv?\d+\.\d+\.\d+\b)", re.I,
)


def _entries(text: str) -> dict[str, str]:
    entries = {}
    for line in text.splitlines():
        match = _MARKER.fullmatch(line)
        if match and (key := match[1]) in _POINTERS:
            if key in entries or _POINTERS[key] not in line or _LEGACY.search(line):
                raise ValueError(f"Invalid or duplicate static template entry: {key}")
            entries[key] = line
    return entries


def _merge(text: str, entries: dict[str, str]) -> tuple[str, list[int]]:
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    seen: set[str] = set()
    review = []
    out: list[str] = []
    for i, line in enumerate(lines):
        bom = "\ufeff" if i == 0 and line.startswith("\ufeff") else ""
        stripped = line[len(bom):]
        body = stripped.rstrip("\r\n")
        match = _MARKER.fullmatch(body)
        if match and match[1] in entries and not _LEGACY.search(body):
            key = match[1]
            if key not in seen:
                out.append(bom + entries[key] + stripped[len(body):])
                seen.add(key)
        elif _LEGACY.search(body):
            review.append(i + 1)
            out.append(line)
        else:
            seen.update(key for key, path in _POINTERS.items() if path in body)
            out.append(line)
    merged = "".join(out)
    missing = [entry for key, entry in entries.items() if key not in seen]
    if missing:
        if not merged:
            merged = "# AGENTS.md" + newline
        if not merged.endswith(("\r", "\n")):
            merged += newline
        merged += newline.join(missing) + newline
    return merged, review


def sync_index(project: Path) -> dict:
    with project_files(project) as files:
        entries = _entries(files.read_text(".sdd/templates/agents-template.md"))
        try:
            override = resolve_command_refs(files.read_text(".sdd/templates/overrides/agents-template.md"))
        except FileNotFoundError:
            pass
        else:
            entries.update(_entries(override))
        if entries.keys() != _POINTERS.keys():
            raise ValueError("Incomplete SDD static index. Restore the installed agents-template.")
        files.mkdir(".sdd/locks", parents=True, exist_ok=True)
        with files.exclusive_lock(".sdd/locks/agents-index.lock"):
            try:
                original = files.read_bytes("AGENTS.md")
            except FileNotFoundError:
                original = None
            merged, review = _merge((original or b"").decode("utf-8"), entries)
            content = merged.encode("utf-8")
            if original is None:
                files.create_bytes("AGENTS.md", content)
            elif original != content:
                if files.read_bytes("AGENTS.md") != original:
                    raise ValueError("AGENTS.md changed during sync. Retry the merge.")
                files.write_bytes("AGENTS.md", content, mode=files.stat("AGENTS.md").st_mode & 0o777)
    return {
        "ok": True, "changed": original != content, "review_lines": review,
        "message": "Compare possible legacy summaries in AGENTS.md with .sdd/governance.json." if review else "",
    }
