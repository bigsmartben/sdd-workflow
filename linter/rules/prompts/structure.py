"""Structural rules for repository prompts and guide discovery."""

import posixpath
import re
from pathlib import Path

from sdd_workflow.core.render import split_frontmatter
from sdd_workflow.core.roles import load_role_registry, render_role_markdown

from linter.diagnostics import Finding


EXPECTED_SCRIPTS = {
    "bug": "resolve-template bug-template --json",
    "converge": "check-prerequisites --json --include-tasks",
    "govern": "resolve-template governance-template --json",
    "implement": "check-prerequisites --json --require-contract --require-tasks --include-tasks",
    "refactor": "resolve-template refactor-template --json",
    "research": "resolve-template research-template --json",
    "specify": "resolve-template spec-template --json",
    "tasks": "setup-tasks --json",
}

_VERTICAL_COUPLING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("static_handoff_heading", re.compile(r"(?:^|\n)##\s+Handoffs\b", re.IGNORECASE)),
    (
        "static_handoff_prompt",
        re.compile(
            r"\b(?:offer\s+these\s+follow-up\s+Skills|may\s+run\s+without\s+further\s+confirmation|"
            r"Provide\s+Next\s+Actions|Prepare\s+hand-offs)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "harness_delegated_skill_call",
        re.compile(
            r"\b(?:(?:ask|instruct|tell|request)\s+the\s+Harness\s+to\s+(?:invoke|run|call|dispatch)|"
            r"request\s+(?:__SDD_COMMAND_[A-Z0-9_-]+__|sdd-[a-z0-9-]+)[^.\n]{0,80}\bthrough\s+the\s+Harness|"
            r"The\s+Harness\s+owns\s+dispatch|"
            r"Keep\s+the\s+current\s+[A-Za-z0-9_-]+\s+request\s+open|"
            r"Resume\s+at\s+this\s+step\s+after\s+[A-Za-z0-9_-]+\s+returns)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "direct_cross_skill_call",
        re.compile(
            r"(?<!not\s)(?<!never\s)\b(?:auto-invoke|directly\s+invoke)\s+"
            r"(?:__SDD_COMMAND_[A-Z0-9_-]+__|sdd-[a-z0-9-]+)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "caller_identity_branching",
        re.compile(
            r"\b(?:On\s+a\s+request\s+from\s+(?:__SDD_COMMAND_[A-Z0-9_-]+__|sdd-[a-z0-9-]+|"
            r"Implement|Tasks|Constitution|Research)|"
            r"For\s+an\s+(?:Implement|Tasks|Constitution|Research)\s+handoff|"
            r"When\s+a\s+workflow\s+request\s+asks|"
            r"In\s+(?:interactive\s+)?standalone\s+mode|"
            r"In\s+(?:non-interactive\s+or\s+)?workflow\s+mode|"
            r"For\s+standalone\s+requests,\s+recommended\s+next\s+action)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "workflow_control_plane_command",
        re.compile(
            r"`[^`\n]*\b(?:sdd|ENGINE)\s+workflow\s+(?:run|next|complete|resume)\b[^`\n]*`"
        ),
    ),
)


def find_vertical_skill_coupling_violations(text: str) -> list[str]:
    """Return rule IDs of any vertical-Skill coupling pattern matched in *text*."""
    collapsed = re.sub(r"[ \t]+", " ", text)
    compact = " ".join(text.split())
    violations: list[str] = []
    for rule_id, pattern in _VERTICAL_COUPLING_PATTERNS:
        target = collapsed if rule_id in {"static_handoff_heading", "workflow_control_plane_command"} else compact
        if pattern.search(target):
            violations.append(rule_id)
    return violations


SECTIONS = ("Goal", "What", "What NOT", "How to Verify")
AUTHORITY_FIELDS = {"commands", "guides", "permission_ceiling", "permissions", "reads", "writes",
                    "requires_human_decision", "requires_non_empty_assignment", "outcomes"}
RETIRED = re.compile(
    r"domain\.md|\bsdd\.align\b|align-template|extensions\.yml|hooks\.(?:before|after)_|"
    r"Extension Hooks?|\b(?:Pre|Post)-Execution Checks\b|\.sdd/(?:presets|extensions)|"
    r"\bTASKS_APPENDED\b|\[BUILD\]|(?:tasks|plan)\.md\b",
    re.IGNORECASE,
)


def command_dependencies(text: str, owner: str | None = None, source: str = "") -> list[str]:
    """Identify foreign Command files, without treating shared artifacts or IDs as calls."""
    dependencies = []
    for match in re.finditer(r"(?<![\w./-])(?:[\w.-]+/)*([\w-]+)\.md(?![\w/-])", text.replace("\\", "/")):
        ref, name = match[0], match[1]
        if name.endswith("-template"):
            continue
        relative = posixpath.join(posixpath.dirname(source), ref)
        if source.startswith("templates/prompts/") and any(
            re.fullmatch(r"templates/prompts/.+/(?:role|command|guides/[\w-]+)\.md", posixpath.normpath(path))
            for path in (ref, relative)
        ):
            dependencies.append(ref)
            continue
        if name not in EXPECTED_SCRIPTS or owner == f"sdd.{name}":
            continue
        if any(posixpath.dirname(posixpath.normpath(path)) in (".sdd/commands", "templates/commands")
               for path in (ref, relative)):
            dependencies.append(ref)
    return dependencies


def sections(text, *, command=False):
    headings = {}
    current = None
    fence = ""
    for line in re.sub(r"<!--.*?-->", "", text, flags=re.S).splitlines():
        if line.startswith(('```', '~~~')):
            fence = "" if line.startswith(fence) and fence else line[:3]
            continue
        if fence:
            continue
        if line.startswith("## "):
            current = line[3:].strip()
            if current in headings:
                yield f"duplicate heading {current}"
            headings[current] = []
        elif current:
            headings[current].append(line)
    if tuple(h for h in headings if h in SECTIONS) != SECTIONS:
        yield f"expected headings in order {SECTIONS}"
    required = (*SECTIONS, "Input", "Output") if command else SECTIONS
    for name in required:
        if name not in headings:
            yield f"missing section {name}"
        elif not any(line.strip() for line in headings[name]):
            yield f"empty section {name}"
    numbers = [int(m[1]) for line in headings.get("What", []) if (m := re.match(r"^(\d+)\. ", line))]
    if numbers != list(range(1, len(numbers) + 1)):
        yield f"What section ordinals must start at 1 and increase by one, got {numbers}"


def check_guide(rel, meta, body, mapping):
    forbidden = AUTHORITY_FIELDS | {"operation", "role", "modes", "default_mode", "command_path",
                                    "script", "scripts", "handoffs"}
    for key in sorted(forbidden & meta.keys()):
        yield Finding("ROLE301", rel, f"Guide may not declare {key}")
    if "{SCRIPT}" in body:
        yield Finding("ROLE301", rel, "Guide cannot expand {SCRIPT}")
    kind = Path(rel).stem.upper()
    title = body.lstrip().partition("\n")[0]
    if mapping.get(kind) != rel.replace("templates/", ".sdd/", 1):
        yield Finding("ROLE301", rel, "unregistered Command support file")
    elif not title.startswith("# ") or re.findall(r"`([A-Z_]+)`", title) != [kind]:
        yield Finding("ROLE301", rel, f"Guide title must identify task type {kind}")


def check(root: Path, registry: dict):
    commands = root / "templates/commands"
    guides = commands / "implement/guides"
    expected = {name.removeprefix("sdd.") for name in registry["commands"]}
    if expected != set(EXPECTED_SCRIPTS):
        yield f"command registry differs from script contracts {sorted(expected ^ EXPECTED_SCRIPTS.keys())}"
    for name in sorted(expected ^ {p.stem for p in commands.glob("*.md")}):
        yield f"unexpected or missing command {name}.md"
    for op, definition in registry["commands"].items():
        name = op.removeprefix("sdd.")
        for field, value in (("name", name), ("command_path", f".sdd/commands/{name}.md")):
            if definition.get(field) != value:
                yield Finding("PROMPT101", "contracts/roles.json", f"{op}.{field} must be {value}")
        if op != "sdd.implement" and definition.get("guides"):
            yield Finding("ROLE301", "contracts/roles.json", f"{op}.guides belong only to sdd.implement")
    mapping = registry["commands"].get("sdd.implement", {}).get("guides", {})
    guide_types = {"FEATURE", "BUGFIX", "RESEARCH", "DEMO", "REFACTOR"}
    if set(mapping) != guide_types or {p.stem.upper() for p in guides.glob("*.md")} != guide_types:
        yield "guides must match the five registered task types"
    for kind, rel in mapping.items():
        source = guides / f"{kind.lower()}.md"
        if rel != f".sdd/commands/implement/guides/{kind.lower()}.md" or not source.is_file():
            yield Finding("PROMPT101", "contracts/roles.json", f"incorrect implementation guide reference {kind} -> {rel}")
        if not source.is_file():
            yield Finding("ROLE301", source.relative_to(root).as_posix(), f"missing registered Guide {kind}")
    if (root / "templates/align-template.md").exists():
        yield "remove retired align-template.md"
    entry = root / "workflows/entry.md"
    for path in [entry, *sorted(commands.rglob("*.md"))]:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        meta, body = split_frontmatter(text)
        for reason in sections(body, command=path.parent == commands):
            yield Finding("PROMPT101", rel, reason)
        if path != entry:
            owner = path.stem if path.parent == commands else path.relative_to(commands).parts[0]
            for ref in command_dependencies(text, f"sdd.{owner}", rel):
                yield Finding("ROLE202", rel, f"references another Command prompt {ref}")
            for reason in find_vertical_skill_coupling_violations(text):
                yield Finding("PROMPT102", rel, reason)
            if path.parent != commands:
                yield from check_guide(rel, meta, body, mapping)
        if path.parent == commands:
            op = f"sdd.{path.stem}"
            definition = registry["commands"].get(op, {})
            modes = definition.get("modes", {})
            for key in sorted(AUTHORITY_FIELDS & meta.keys()):
                yield Finding("PROMPT101", rel, f"{op} frontmatter may not grant {key}")
            identity = {key: definition.get(key) for key in ("name", "role", "command_path", "default_mode",
                                                              "explicit_only")}
            for key, expected_value in dict(identity, operation=op, modes=list(modes)).items():
                if key in meta and meta[key] != expected_value:
                    yield Finding("PROMPT101", rel, f"{op} frontmatter {key} conflicts with registry")
            script, *args = str(meta.get("script", "")).split() or [""]
            source = Path(script)
            actual = " ".join([source.stem.replace("_", "-"), *args])
            if ({"scripts", "handoffs"} & meta.keys() or source.parent.as_posix() != "scripts/python"
                    or source.suffix != ".py" or not (root / source).is_file()
                    or actual != EXPECTED_SCRIPTS.get(path.stem)):
                yield Finding("PROMPT101", rel, "frontmatter has a handoff or incorrect Python script")
            for mode in modes:
                if not re.search(rf"\b{re.escape(mode)}\b", text):
                    yield Finding("PROMPT101", rel, f"missing mode {mode}")
            if path.stem == "specify" and any(marker in text for marker in
                    ("prototype.path: null", "prototype.anchors: []", "Cross-artifact mapping summary", "Checklist results summary")):
                yield Finding("PROMPT102", rel, "retired placeholder or internal summary")
            if path.stem == "converge" and "EXISTING_TASKS_PENDING" in text:
                yield Finding("PROMPT102", rel, "retired task outcome for Converge")
    for path in [entry, root / "workflows/sdd/workflow.yml", root / "templates/agents-template.md",
                 *sorted(commands.rglob("*.md"))]:
        text = path.read_text(encoding="utf-8")
        for hit in RETIRED.finditer(text):
            yield Finding("PROMPT102", path.relative_to(root).as_posix(), f"retired reference {hit[0]}")
    roles = load_role_registry(root / "contracts")
    for role in roles.roles:
        for reason in sections(render_role_markdown(role, roles)):
            yield Finding("PROMPT101", "contracts/roles.json", f"{role}: {reason}")
    example = (root / "templates/prototype-template.md").read_text(encoding="utf-8")
    for token in ("[PAGE PURPOSE]", "[Replace this scaffold with the exact page structure", "documented state links",
                  "<title>[FEATURE NAME] - Prototype</title>", "<header data-spec-ref", "[PRIMARY USER TASK]"):
        if token in example:
            yield Finding("PROMPT102", "templates/prototype-template.md", f"internal UI placeholder {token}")
