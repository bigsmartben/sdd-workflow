"""Real catalog bindings and source preservation in the review model."""

from html import unescape
import json
import re
import shutil
import subprocess

import pytest

from tests.tools.test_review import copy_sources
from tools.review.model import ROOT, build


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js needed for UI checks")
def test_template_renderer_preserves_source_and_escapes_template_text():
    # The non-DOM renderers run in Node without a browser or npm dependencies.
    cases = [
        ("json", '{"rules":[{"note":"[RULE] <b>text</b>"}],"active":false}'),
        ("markdown", "# [Topic]\n\n<!-- Fill this -->\n- **Evidence** [path]\n"),
        (
            "markdown",
            (ROOT / "templates/analyze-architecture-template.md").read_text(
                encoding="utf8"
            ),
        ),
        ("py", 'def f():\n    return "<script>"\n'),
        ("json", '{"broken": "<img>'),
        ("xml", "<!DOCTYPE example><root/>"),
    ]
    script = """
        const fs = require('node:fs'), vm = require('node:vm'), ctx = {};
        vm.runInNewContext(fs.readFileSync('tools/review/template-render.js', 'utf8'), ctx);
        const results = JSON.parse(fs.readFileSync(0, 'utf8')).map(([format, raw]) => [
            ctx.renderTemplateContent(raw, format),
            ctx.renderTemplateSource(raw, format),
        ]);
        process.stdout.write(JSON.stringify(results));
    """
    result = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        input=json.dumps(cases),
        encoding="utf8",
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    rendered = json.loads(result.stdout)
    for (_, raw), (preview, source) in zip(cases, rendered, strict=True):
        assert unescape(re.sub("<[^>]+>", "", source)) == raw
        assert "<script>" not in preview and "<img>" not in preview
    tree, md, report, code, invalid_json, invalid_xml = [p for p, _ in rendered]
    assert "<details" in tree and "[RULE] &lt;b&gt;text&lt;/b&gt;" in tree
    assert "false" in tree
    assert "<h2>" in md and "[Topic]" in md and "<strong>Evidence</strong>" in md
    assert "tpl-guide" in md and "Fill this" in md and "[path]" in md
    assert "<table>" in report and "Repeat by affected boundary" in report
    assert "tpl-keyword" in code and "&lt;script&gt;" in code
    for fallback in (invalid_json, invalid_xml):
        assert "无法解析" in fallback and "tpl-source" in fallback


def test_output_templates_follow_commands_and_guides():
    data = build()
    outputs = {n["key"]: n["outputs"] for n in data["tree"] if n["kind"] != "role"}
    assert all(n["outputs"] for n in data["tree"] if n["kind"] == "command")
    assert [(o["title"], o["owner"], o["kind"]) for o in outputs["analyst.specify"]] == [
        ("contract.json", "Analyst", "primary")
    ]
    assert [(o["title"], o["owner"], o["kind"]) for o in outputs["analyst.prototype"]] == [
        ("prototype.html", "Analyst", "primary")
    ]
    assert [(o["title"], o["owner"], o["kind"]) for o in outputs["qa.uat"]] == [
        ("uat.json", "QA", "primary")
    ]
    templates = data["templates"]
    for name, source in templates.items():
        assert source["path"] == "templates/" + name
        assert source["raw"] == (ROOT / source["path"]).read_bytes().decode("utf8")
    prototype = templates["prototype-template.md"]
    assert prototype["format"] == "html"
    assert "<title>[PRODUCT TITLE]</title>" in prototype["raw"]
    assert "__SDD_COMMAND_SPECIFY__" in prototype["raw"]
    assert templates["spec-template.json"]["format"] == "json"
    assert templates["audit-template.md"]["format"] == "markdown"
    assert "agents-template.md" not in templates

    def files(key):
        result = [o["file"] for o in outputs[key]]
        assert len(result) == len(set(result))
        return set(result)

    assert files("architect.blueprint") == files("architect.govern") == {
        "governance-template.json", "decision-template.md",
    }
    assert files("planner.tasks") == {"tasks-template.json"}
    assert files("implementer.diagnose") == {"bug-template.json", "acceptance-template.json"}
    assert outputs["implementer.diagnose"][1]["kind"] == "conditional"
    assert files("implementer.retirement") == {"retirement-template.json"}
    assert files("qa.verify") == {"verify-template.json"}
    assert files("qa.audit") == {"audit-template.md"}
    assert files("qa.test-design") == {"test-design-template.md"}
    assert files("implementer.research") == {
        "research-template.json", "explore-template.json", "decision-template.md",
    }
    assert all(o["owner"] == "Implementer" for o in outputs["implementer.research"])
    assert files("implementer.implement") == {
        "implement-template.md", "implement-rules-template.md", "cleanup-template.md",
        "refactor-template.json", "decision-template.md",
    }
    assert files("implementer.implement.refactor") == {"refactor-template.json"}
    assert files("implementer.demo") == {"demo-template.md"}
    assert files("implementer.automate") == {"automate-template.md"}
    assert files("implementer.experiment") == {"experiment-template.md"}
    assert not files("implementer.implement.feature") and not files("implementer.implement.bugfix")
    assert files("analyzer.analyze") == {"analyze-template.md"} | {
        f"analyze-{name}-template.md"
        for name in ("requirements", "architecture", "tasks", "implementation")
    }
    assert [o["kind"] for o in outputs["analyzer.analyze"]][0] == "primary"
    assert all(o["kind"] == "guide" for o in outputs["analyzer.analyze"][1:])
    assert not files("analyzer.analyze.documentation")
    for node in data["tree"]:
        if node["kind"] == "guide":
            assert files(node["key"]) <= files(node["role"])
            assert all(o["source"] == node["key"] for o in node["outputs"])
    assert {o["file"] for values in outputs.values() for o in values} == templates.keys()


def test_template_edits_and_new_bindings_are_visible(tmp_path):
    copy_sources(tmp_path)
    before = build(tmp_path)
    root = tmp_path / "templates"
    index = root / "command-templates.json"
    catalog = json.loads(index.read_bytes())
    for ext in ("xml", "py"):
        name = "example-template." + ext
        (root / name).write_text("[PLACEHOLDER]", encoding="utf8")
        catalog["Planner"]["tasks"]["templates"].append(name)
    index.write_text(json.dumps(catalog), encoding="utf8")
    with (root / "tasks-template.json").open("a", encoding="utf8") as fp:
        fp.write("  ")
    after = build(tmp_path)
    assert after["meta"] != before["meta"]
    changed = after["templates"]["tasks-template.json"]
    old = before["templates"]["tasks-template.json"]
    assert changed["digest"] != old["digest"]
    assert changed["raw"] == old["raw"] + "  "
    task = next(n for n in after["tree"] if n["key"] == "planner.tasks")
    assert [after["templates"][o["file"]]["format"] for o in task["outputs"]] == [
        "json",
        "xml",
        "py",
    ]


@pytest.mark.parametrize(
    "name",
    (
        "../README.md",
        r"..\secret-template.md",
        "commands/specify.md",
        "agents-template.md",
    ),
)
def test_reject_non_output_template_sources(tmp_path, name):
    copy_sources(tmp_path)
    index = tmp_path / "templates/command-templates.json"
    catalog = json.loads(index.read_bytes())
    catalog["Analyst"]["specify"]["templates"] = [name]
    index.write_text(json.dumps(catalog), encoding="utf8")
    with pytest.raises(ValueError, match="Invalid output template"):
        build(tmp_path)
