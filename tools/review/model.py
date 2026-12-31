"""Read the working tree for each review, including uncommitted edits."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from sdd_workflow.core.render import (
    render_commands,
    render_roles,
    render_workflow_entry,
    split_frontmatter,
)
from sdd_workflow.core.roles import load_role_registry
from sdd_workflow.file_helper import FileHelper
from tools.prompt_sources import CATALOG, HEADINGS, sources

from .outputs import read_outputs
from .workflow import PENDING, workflow

ROOT = Path(__file__).resolve().parents[2]
GUIDE = "docs/agent-guides/role-prompt-review.md"
REGISTRY = "contracts/roles.json"
SKILL = "skills/sdd-init/SKILL.md"
# Only used for review navigation from legacy operation IDs. These links never
# register a prompt, change a runtime parent or confer write access.
RELATED = {
    "sdd.bug": "implementer.diagnose",
    "sdd.refactor": "implementer.implement.refactor",
    "sdd.converge": "qa.verify",
    "guide.research": "implementer.research",
    "guide.demo": "implementer.demo",
}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def blocks(content):
    content = content.replace("\r\n", "\n")
    body = split_frontmatter(content)[1] if content.startswith("---") else content
    for par in re.split(r"\n\s*\n", body.strip()):
        for block in re.split(r"\n(?= *(?:- |\d+\. |#{1,4} ))", par.strip()):
            block = block.strip()
            yield block if block.startswith("|") else re.sub(r"\n\s*", " ", block)


def runtime_reference(prompt, reg):
    """Match an installed identity separately from the professional source."""
    if prompt.kind == "role":
        return next((k for k, v in reg.roles.items() if v.display_name == prompt.name), "")
    if prompt.kind == "command":
        op = "sdd." + prompt.name
        return op if op in reg.commands else ""
    op = "sdd." + prompt.parent.split(".")[-1]
    if op in reg.commands and any(
        Path(path).stem == prompt.name for path in reg.commands[op].guides.values()
    ):
        return "guide." + prompt.name
    return ""


class Prompts:
    def __init__(self, data, labels, terms):
        self.data = data
        self.labels = labels
        self.terms = terms
        self.ids = {}
        data.update(en=[], zh=[], tree=[], docs={})

    def index(self, text):
        if text not in self.ids:
            self.ids[text] = len(self.ids)
            self.data["en"].append(text)
            term = self.terms.get(text, PENDING)
            self.data["zh"].append(term["zh"] if isinstance(term, dict) else term)
        return self.ids[text]

    def document(self, key, path, raw):
        if not re.fullmatch(r"[\w.-]+", key) or key in self.data["docs"]:
            raise ValueError(f"Invalid or duplicate document key: {key}")
        _, body = split_frontmatter(raw)
        self.data["docs"][key] = dict(
            path=path,
            raw=raw,
            blocks=[self.index(b) for b in blocks(raw)],
            characters=len("".join(body.split())),
        )

    def skill(self, key, path, raw, node_id, title):
        meta, _ = split_frontmatter(raw)
        self.document(key, path, raw)
        doc = self.data["docs"][key]
        intro = [
            self.index(meta[k]) for k in ("description", "compatibility") if meta.get(k)
        ]
        doc["blocks"][:0] = intro
        headings = []
        for pos, i in enumerate(doc["blocks"]):
            if self.data["en"][i].startswith(("## ", "### ")):
                headings.append(pos)
        return dict(
            id=node_id,
            key=key,
            title=title,
            name=meta.get("name", key),
            role="",
            op=key,
            kind="skill",
            type="tree",
            line=1,
            group=title,
            raw=meta,
            headings=headings,
            intro=len(intro),
        )

    def professional(self, sources, reg, outputs):
        links = {}
        for source in sources:
            key = source.key
            runtime = runtime_reference(source, reg)
            fields = {heading: [] for heading in HEADINGS[source.kind]}
            current = None
            for i in self.data["docs"][key]["blocks"]:
                text = self.data["en"][i]
                if text.startswith("## "):
                    current = fields.get(text[3:])
                elif current is not None:
                    current.append(i)
            actor = ""
            calls = []
            if runtime:
                links[runtime] = key
                if runtime in reg.commands:
                    actor = reg.roles[reg.commands[runtime].role].display_name
                calls = [
                    node["id"] for node in self.data["nodes"]
                    if node["type"] == "command"
                    and (runtime in (node["op"], node["role"]) or runtime in node["guides"])
                ]
            self.data["tree"].append(dict(
                id="tree-" + key, key=key, title=self.labels["professional"].get(key, source.name),
                name="sdd." + source.name if source.kind == "command" else source.name,
                role=source.parent, owner=source.owner, op=key, kind=source.kind, type="tree",
                runtime=runtime, actor=actor, calls=calls, lens=list(fields.values()),
                line=1, raw={}, group="专业提示词", outputs=outputs[key],
            ))
        self.data["runtimeLinks"] = {**RELATED, **links}
        self.data["runtimeRoles"] = {
            key: self.labels["names"].get(key, role.display_name)
            for key, role in reg.roles.items()
        }


def build(root=ROOT):
    root = root.resolve()
    with FileHelper(root) as files:
        read = files.read_text
        terms = json.loads(read("tools/review/zh.json"))
        labels = json.loads(read("tools/review/labels.json"))
        guide = read(GUIDE).replace("\r\n", "\n")
        skill = read(SKILL)
        professional = list(sources(json.loads(read(CATALOG))))
        raw = {p.path: read(p.path) for p in professional}
        templates, outputs = read_outputs(files, professional)
        reg = load_role_registry(root / "contracts")
        source = read("workflows/sdd/workflow.yml")
        entry = render_workflow_entry(
            "sdd", source, read("workflows/entry.md"), None, role_registry=reg
        )
        validator = read("src/sdd_workflow/workflows/step/validate/__init__.py")
    data = workflow(source, reg, labels, terms, validator)
    prompts = Prompts(data, labels, terms)
    # The project Skill and the workflow entry share a single review target.
    data["projectSkill"] = prompts.skill(
        "entry", "workflows/entry.md", entry.content, "entry", "项目技能"
    )
    for role in render_roles(role_registry=reg):
        prompts.document(role.name, REGISTRY, role.content)
    for cmd in render_commands(root / "templates/commands", role_registry=reg):
        path = "templates/commands/" + cmd.name
        prompts.document(cmd.operation, path + ".md", cmd.content)
        for rel, body in cmd.supporting_files:
            prompts.document("guide." + Path(rel).stem, path + "/" + rel, body)
    for node in data["nodes"]:
        if node["type"] == "command":
            op = node["op"]
            node["guides"] = [
                "guide." + Path(path).stem
                for path in reg.commands[op].guides.values()
                if node["mode"] == "EXECUTE" or path in data["docs"][op]["raw"]
            ]
            if op == "sdd.tasks" and "guides/refactor.md" in data["docs"][op]["raw"]:
                node["guides"].append("guide.refactor")
    for prompt in professional:
        prompts.document(prompt.key, prompt.path, raw[prompt.path])
    prompts.professional(professional, reg, outputs)
    data["templates"] = templates
    for template in templates.values():
        template["digest"] = digest(template["raw"])
    data["skill"] = prompts.skill(
        "sdd-init", SKILL, skill, "skill-sdd-init", "全局技能"
    )
    data.update(
        od=labels["outcomes"], reviewVersion=digest(guide + json.dumps(raw)), project=digest(str(root))
    )
    data["meta"] = digest(json.dumps(data, ensure_ascii=False))
    data["head"] = (
        subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            text=True,
            capture_output=True,
            check=False,
        ).stdout.strip()
        or "本地"
    )
    return data
