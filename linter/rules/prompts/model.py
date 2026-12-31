"""Check the professional review tree against its scenario definitions and installed prompts."""

from collections import Counter
from pathlib import Path
import re

from linter.diagnostics import Finding
from linter.rules.prompts import structure
from tools.prompt_sources import CATALOG, HEADINGS, PROMPTS, sources

REVIEW = "docs/agent-guides/role-prompt-review.md"
REGISTRY = "contracts/roles.json"
OUTPUT_INDEX = CATALOG
PRINCIPLES = HEADINGS["role"]
FIELDS = HEADINGS["command"]

TREE = "Professional prompt tree"
ANALYSIS = "Analyzer Role and Command Tree"
ANALYSIS_COMMANDS = "Consistency analysis Commands"
TEMPLATE_LINK = re.compile(r"\]\(\.\./\.\./templates/([\w-]+-template\.(?:json|md))\)")


def _present(value):
    return isinstance(value, str) and bool(value.strip())


def check_roles(registry: dict):
    # The renderer can fill a section with common instructions even if the Role lost its own text.
    for role, spec in registry["roles"].items():
        for key in ("display_name", "title", "summary", "deliverable", "verification"):
            if not _present(spec.get(key)):
                yield Finding("ROLE101", REGISTRY, f"{role}.{key} must be nonempty text")
        if str(spec.get("display_name")).lower() != role.removeprefix("sdd-"):
            yield Finding("ROLE101", REGISTRY, f"{role}.display_name does not identify this Role")
        limits = spec.get("boundaries")
        if not isinstance(limits, list) or not limits or not all(map(_present, limits)):
            yield Finding("ROLE101", REGISTRY, f"{role}.boundaries requires nonempty entries")


def check_evidence_sections():
    from sdd_workflow.core.roles import load_role_registry, render_role_markdown

    registry = load_role_registry()
    for role in registry.roles:
        text = render_role_markdown(role, registry)
        section = text.partition("## What\n")[2].partition("### Operation Index")[0]
        for heading in ("### Engineering Principle", "### Evidence"):
            if text.count(heading) != 1 or heading not in section:
                yield Finding("ROLE101", "src/sdd_workflow/core/roles.py",
                              f"{role}: render {heading} once before the Operation Index")


def _sections(text, level):
    """Pair each ATX heading with its entire body up to the next sibling."""
    parts = re.split(rf"^#{{{level}}} ([^\n]+)$", text, flags=re.M)
    return parts[0], list(zip(parts[1::2], parts[2::2]))


def _visible(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return re.sub(r"^(`{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$", "", text, flags=re.M | re.S)


def _review(root):
    """Use the same visible headings and links for both halves of ROLE201."""
    text = _visible((root / REVIEW).read_text(encoding="utf-8"))
    chapters = _sections(text, 2)[1]
    bodies = dict(chapters)
    intro, roles = _sections(bodies.get(TREE, ""), 3)
    analyzer = _sections(bodies.get(ANALYSIS, ""), 3)[1]
    # The acceptance criteria for Analyzer have their own chapter.
    roles.append(("Analyzer", dict(analyzer).get(ANALYSIS_COMMANDS, "")))
    return chapters, intro, roles, analyzer


def _scenarios(body):
    for title, scenario in _sections(body, 4)[1]:
        yield title.split(" — ", 1)[0].strip("`"), scenario


def _bullets(body, label):
    # Include indented continuations, but never the next sibling or a new heading.
    return re.findall(rf"^- {label}[ \t]*—[ \t]*([^\n]*(?:\n  [^\n]*)*)", body, re.M)


def _guides(scenario):
    for title, body in _sections(scenario, 5)[1]:
        if title.endswith(" Guides"):
            yield from _bullets(body, r"`([a-z][a-z-]*)`")


def _field_values(body):
    # A Guide cannot supply a missing Command field.
    contract, _ = _sections(body, 5)
    return _bullets(contract, r"\*\*([^*\n]+)\*\*")


def _rows(text):
    for line in text.splitlines():
        if line.startswith("|") and not re.match(r"\|\s*---", line):
            cells = line.strip().removeprefix("|").removesuffix("|")
            yield [cell.strip() for cell in re.split(r"(?<!\\)\|", cells)]


def _inventory(owner, expected, actual, code="ROLE201"):
    counts = Counter(actual)
    for key in sorted(set(expected) | counts.keys()):
        required = int(key in expected)
        if counts[key] != required:
            yield Finding(code, REVIEW, f"{owner}.{key} occurs {counts[key]} times, expected {required}")


def _fields(owner, body, names, code="ROLE201"):
    pairs = _field_values(body)
    yield from _inventory(owner, names, [key for key, _ in pairs], code)
    for key, value in pairs:
        if not value.strip():
            yield Finding(code, REVIEW, f"{owner}.{key} is empty")
    for path in structure.command_dependencies(body, source=REVIEW):
        yield Finding("ROLE202", REVIEW, f"{owner} depends on {path}")


def _analyzer_fields(owner, key, scenario):
    """The review renderer reads Input and What from a single scenario row."""
    rows = list(_rows(scenario))
    if not rows or rows[0] != ["Command scenario", "Input", "What to analyze"]:
        yield Finding("ROLE201", REVIEW, f"{owner} requires scenario, Input and What columns")
    yield from _inventory(owner, [key.capitalize()], [row[0] for row in rows[1:]])
    for row in rows[1:]:
        if len(row) != 3:
            yield Finding("ROLE201", REVIEW, f"{owner} requires three columns")
            continue
        for field, value in zip(FIELDS[:2], row[1:]):
            if not value:
                yield Finding("ROLE201", REVIEW, f"{owner}.{field} is empty")
    yield from _fields(owner, scenario, FIELDS[2:])


def _coverage(intro, installed, commands):
    """Only the coverage column describes runtime parents, even for like-named Commands."""
    owners = {}
    rows = list(_rows(intro))
    if not rows or rows[0] != ["Role", "Scenario labels", "Current prompt coverage"]:
        yield Finding("ROLE201", REVIEW, "missing Role and scenario coverage table")
    yield from _inventory("Role table", {*installed, "Analyzer"}, [row[0] for row in rows[1:]], "ROLE101")
    for row in rows[1:]:
        if len(row) != 3:
            yield Finding("ROLE201", REVIEW, f"{row[0]} requires three coverage columns")
            continue
        role, labels, coverage = row
        for key in map(str.strip, labels.split(",")):
            if not key or key in owners:
                yield Finding("ROLE201", REVIEW, f"{role}: empty or duplicate scenario {key!r}, first owner {owners.get(key)}")
            owners[key] = role
        links = re.findall(r"\]\(\.\./\.\./templates/commands/([\w-]+)\.md\)", coverage)
        expected = {op.removeprefix("sdd.") for op, cmd in commands.items()
                    if cmd["role"] == installed.get(role)}
        yield from _inventory(f"{role}.coverage", expected, links)
        if role == "Analyzer" and "](#analyzer-role-and-command-tree)" not in coverage:
            yield Finding("ROLE201", REVIEW, "Analyzer coverage must link to its review section")
    return owners


def check_tree(root: Path, registry: dict):
    """Check the review table, scenario definitions and installed coverage independently."""
    chapters, intro, roles, analyzer = _review(root)
    for title in (TREE, ANALYSIS):
        if sum(name == title for name, _ in chapters) != 1:
            yield Finding("ROLE101", REVIEW, f"expected one {title} section")
    yield from _inventory("Analyzer", ("Analyzer principles", ANALYSIS_COMMANDS), [name for name, _ in analyzer])
    yield from _fields("Analyzer", dict(analyzer).get("Analyzer principles", ""), PRINCIPLES, "ROLE101")
    installed = {str(role.get("display_name")): key for key, role in registry["roles"].items()}
    owners = yield from _coverage(intro, installed, registry["commands"])
    headings = []
    for title, body in roles:
        role, _, domain = title.partition(" — ")
        headings.append(role)
        if role != "Analyzer" and not domain.strip():
            yield Finding("ROLE101", REVIEW, f"{role} has no professional domain")
        scenarios = list(_scenarios(body))
        yield from _inventory(role, {k for k, parent in owners.items() if parent == role}, [k for k, _ in scenarios])
        for key, scenario in scenarios:
            owner = f"{role}.{key}"
            if role == "Analyzer":
                yield from _analyzer_fields(owner, key, scenario)
            else:
                yield from _fields(owner, scenario, FIELDS)
            guides = list(_guides(scenario))
            names = [name for name, _ in guides]
            yield from _inventory(f"{owner}.guides", set(names), names)
            for name, practice in guides:
                if not practice.strip():
                    yield Finding("ROLE201", REVIEW, f"{owner}.guides.{name} is empty")
    yield from _inventory("Role headings", {*installed, "Analyzer"}, headings, "ROLE101")


def _linked_outputs(intro, roles):
    """Derive the catalog from Output fields, scoped Guide links and optional attachments."""
    attachments = _bullets(intro, r"\[[^\]\n]+" + TEMPLATE_LINK.pattern)
    outputs = {}
    for title, body in roles:
        role = title.partition(" — ")[0]
        commands = outputs[role] = {}
        for key, scenario in _scenarios(body):
            fields = dict(_field_values(scenario))
            entry = commands[key] = {"templates": TEMPLATE_LINK.findall(fields.get("Output", ""))}
            guides = {name: TEMPLATE_LINK.findall(text) for name, text in _guides(scenario)}
            if guides:
                entry["guides"] = guides
            optional = [name for name, targets in attachments if f"`{key}`" in targets]
            if optional:
                entry["attachments"] = optional
    return outputs


def _compare(expected, actual, owner=""):
    """Report the exact Role, Command or Guide even when multiple bindings drift."""
    if isinstance(expected, list):
        if not isinstance(actual, list) or not all(map(_present, actual)):
            yield f"{owner} requires a list of template filenames"
        elif len(set(actual)) != len(actual) or Counter(expected) != Counter(actual):
            yield f"{owner} {actual!r} differ from linked templates {expected!r}"
        return
    if not isinstance(actual, dict):
        yield f"{owner or 'template index'} requires an object"
        return
    for name in sorted(expected.keys() | actual.keys()):
        path = f"{owner}.{name}" if owner else name
        if name not in actual:
            yield f"{path} missing from template index"
        elif name not in expected:
            yield f"{path} missing from professional review tree"
        else:
            yield from _compare(expected[name], actual[name], path)


def check_outputs(root: Path, index: dict):
    """Check all professional bindings, then validate each physical asset once."""
    _, intro, roles, _ = _review(root)
    expected = _linked_outputs(intro, roles)
    yield from _compare(expected, index)
    assigned = {}
    attachments = set()
    for role, commands in expected.items():
        for key, entry in commands.items():
            names = list(entry["templates"])
            for files in entry.get("guides", {}).values():
                names.extend(files)
            if not names:
                yield f"{role}.{key} requires an output template on the Command or its Guides"
            for name in names:
                if assigned.setdefault(name, role) != role:
                    yield f"{name} has conflicting professional owners {assigned[name]} and {role}"
            attachments.update(entry.get("attachments", []))
    for name in sorted(assigned.keys() & attachments):
        yield f"{name} cannot be both an output and a shared attachment"
    files = {p.name for p in (root / "templates").glob("*-template.*")
             if p.is_file() and p.name != "agents-template.md"}
    referenced = assigned.keys() | attachments
    for name in sorted(files | referenced):
        if name not in files:
            yield f"missing output template {name}"
        elif name not in referenced:
            yield f"unreferenced output template {name}"
        elif not (root / "templates" / name).read_text(encoding="utf-8").strip():
            yield f"empty output template {name}"


def check_sources(root: Path, index: dict):
    """Check the independent Markdown sources, including Guides with no separate form."""
    expected = {p.path: p for p in sources(index)}
    present = {p.relative_to(root).as_posix() for p in (root / PROMPTS).rglob("*.md") if p.is_file()}
    for path in sorted(present - expected.keys()):
        yield Finding("ROLE201", path, "professional prompt missing from the catalog")
    for path, prompt in expected.items():
        code = "ROLE101" if prompt.kind == "role" else "ROLE201"
        if path not in present:
            yield Finding(code, path, f"missing professional source for {prompt.key}")
            continue
        body = _visible((root / path).read_text(encoding="utf-8"))
        preface, sections = _sections(body, 2)
        fields = HEADINGS[prompt.kind]
        if preface.strip() or tuple(name for name, _ in sections) != fields:
            yield Finding(code, path, f"{prompt.key} requires these sections in order: {', '.join(fields)}")
        for name, value in sections:
            if not value.strip():
                yield Finding(code, path, f"{prompt.key}.{name} is empty")
            deliverables = set()
            if name in ("Output", "Practice"):
                deliverables.update((*prompt.templates, *prompt.attachments))
            referenced = set(re.findall(r"(?<![\w-])[\w-]+-template\.[a-z0-9]+\b", value))
            for template in sorted(referenced ^ deliverables):
                reason = "missing" if template in deliverables else "unexpected"
                yield Finding(code, path, f"{prompt.key}.{name}: {reason} template {template}")
        for dependency in structure.command_dependencies(body, source=path):
            yield Finding("ROLE202", path, f"{prompt.key} depends on {dependency}")
