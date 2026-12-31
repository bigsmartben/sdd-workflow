"""Regression checks for the read-only working tree review pages."""

import json
import shutil
from collections import Counter
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest

from tools.review.__main__ import HOST, Handler
from tools.review.model import GUIDE, REGISTRY, ROOT, SKILL, build
from tools.review.workflow import PENDING
from tools.prompt_sources import CATALOG, HEADINGS, sources


def copy_sources(root):
    for rel in (
        REGISTRY,
        GUIDE,
        SKILL,
        "sdd-init.html",
        "sdd-workflow.html",
        "workflows/entry.md",
        "workflows/sdd/workflow.yml",
        "src/sdd_workflow/workflows/step/validate/__init__.py",
        "review.html",
        "role-command.html",
    ):
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
    for rel in ("templates", "tools/review"):
        shutil.copytree(
            ROOT / rel, root / rel, ignore=shutil.ignore_patterns("__pycache__")
        )


@pytest.fixture
def review(tmp_path):
    copy_sources(tmp_path)
    with ThreadingHTTPServer((HOST, 0), Handler) as server:
        server.root = tmp_path
        server.mermaid = None
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def get(path="/api/review", status=200, headers=None):
            conn = HTTPConnection(HOST, server.server_port, timeout=10)
            try:
                conn.request("GET", path, headers=headers or {})
                response = conn.getresponse()
                assert response.status == status
                if status == 200:
                    assert response.getheader("Cache-Control") == "no-store"
                body = response.read()
                return (
                    json.loads(body)
                    if status == 200 and path == "/api/review"
                    else body
                )
            finally:
                conn.close()

        try:
            yield get
        finally:
            server.shutdown()
            thread.join()


def test_global_skill_and_body_sizes_reload(tmp_path, review):
    assert b'data-view="skill"' in review("/sdd-init.html")
    before = review()
    original = before["docs"]["sdd-init"]
    assert original["path"] == SKILL
    assert before["skill"]["key"] == "sdd-init"
    assert before["skill"]["headings"]
    for key in ("sdd-init", "sdd-planner", "sdd.tasks"):
        doc = before["docs"][key]
        body = doc["raw"].split("---", 2)[-1]
        assert doc["characters"] == sum(not ch.isspace() for ch in body)
    with (tmp_path / SKILL).open("a", encoding="utf8") as f:
        f.write("\n\nNew   test.\n")
    after = review()
    changed = after["docs"]["sdd-init"]
    assert changed["characters"] == original["characters"] + len("Newtest.")
    assert after["zh"][changed["blocks"][-1]] == PENDING
    assert (
        after["docs"]["sdd-planner"]["characters"]
        == before["docs"]["sdd-planner"]["characters"]
    )


def test_project_skill_reuses_rendered_entry_and_reloads(tmp_path, review):
    assert b'data-view="project"' in review("/sdd-workflow.html")
    before = review()
    project = before["projectSkill"]
    assert project["name"] == "sdd-workflow"
    assert project["id"] == project["key"] == "entry"
    doc = before["docs"]["entry"]
    assert doc["path"] == "workflows/entry.md"
    assert "workflow run sdd" in doc["raw"]
    assert "{{COMMAND_ROLE_TABLE}}" not in doc["raw"]
    headings = [before["en"][doc["blocks"][i]] for i in project["headings"]]
    assert "## Goal" in headings
    assert "## How to Verify" in headings
    with (tmp_path / doc["path"]).open("a", encoding="utf8") as f:
        f.write("\n\n## Added section\n\nFresh project instruction.\n")
    after = review()
    updated = after["docs"]["entry"]
    assert updated["raw"] != doc["raw"]
    assert after["docs"]["sdd-init"]["raw"] == before["docs"]["sdd-init"]["raw"]
    assert after["projectSkill"]["headings"][-1] == len(updated["blocks"]) - 2
    assert after["zh"][updated["blocks"][-1]] == PENDING


def test_review_serves_template_ui_without_exposing_template_paths(review):
    assert b"sdd-workflow" in review("/tools/review/frame.html")
    assert b"renderTemplateContent" in review("/tools/review/template-render.js")
    assert b"tpl-" in review("/tools/review/template-render.css")
    review("/templates/spec-template.json", 404)
    review("/tools/review/outputs.py", 404)


def test_review_reloads_prompts_and_graph(tmp_path, review):
    before = review()
    assert before["meta"] == build(tmp_path)["meta"]
    assert any(not n["runtime"] and n["key"] == "analyzer" for n in before["tree"])
    registry = tmp_path / REGISTRY
    data = json.loads(registry.read_text(encoding="utf8"))
    data["roles"]["sdd-planner"]["summary"] = "Changed planner goal."
    registry.write_text(json.dumps(data, indent=2), encoding="utf8")
    for path in ("tasks.md", "implement/guides/feature.md"):
        with (tmp_path / "templates/commands" / path).open("a", encoding="utf8") as f:
            f.write("\n\nFresh prompt.\n")
    workflow = tmp_path / "workflows/sdd/workflow.yml"
    text = workflow.read_text(encoding="utf8")
    workflow.write_text(
        text.replace(
            "steps:\n",
            "steps:\n  - id: extra-review-step\n    type: validate\n    check: engineering_governance\n    inputs: {require_present: true}\n",
            1,
        ),
        encoding="utf8",
    )
    after = review()
    assert after["docs"]["planner.tasks"]["raw"] == before["docs"]["planner.tasks"]["raw"]
    assert after["docs"]["implementer.implement.feature"]["raw"] == before["docs"]["implementer.implement.feature"]["raw"]
    assert after["docs"]["sdd.tasks"]["characters"] == before["docs"]["sdd.tasks"][
        "characters"
    ] + len("Freshprompt.")
    assert after["meta"] != before["meta"]
    assert after["project"] == before["project"]
    assert after["nodes"][1]["id"] == "extra-review-step"
    assert "N001 extra-review-step" in after["mmd"]
    for key, quote in (
        ("sdd-planner", "Changed planner goal."),
        ("sdd.tasks", "Fresh prompt."),
        ("guide.feature", "Fresh prompt."),
    ):
        i = after["en"].index(quote)
        assert i in after["docs"][key]["blocks"]
        assert after["zh"][i] == PENDING
    assert after["zh"][after["en"].index("## Goal")] != PENDING
    terms = tmp_path / "tools/review/zh.json"
    zh = json.loads(terms.read_text(encoding="utf8"))
    zh["Fresh prompt."] = "新正文。"
    terms.write_text(json.dumps(zh), encoding="utf8")
    latest = review()
    assert latest["zh"][latest["en"].index("Fresh prompt.")] == "新正文。"


def test_bad_source_is_visible_and_recovers(tmp_path, review):
    path = tmp_path / "templates/prompts/analyzer/role.md"
    text = path.read_text(encoding="utf8")
    path.unlink()
    assert review(status=500)
    path.write_text(text + "\nCheck inconsistencies.\n", encoding="utf8")
    assert "Check inconsistencies" in review()["docs"]["analyzer"]["raw"]
    path = tmp_path / "workflows/sdd/workflow.yml"
    original = path.read_bytes()
    path.write_bytes(b"broken: [")
    assert review(status=500)
    path.write_bytes(original)
    assert review()["nodes"]
    review("/contracts/roles.json", 404)
    review("/../.git/config", 404)
    review(status=403, headers={"Host": "untrusted.example"})


def test_professional_tree_reads_real_sources_in_catalog_order():
    data = build()
    prompts = list(sources(json.loads((ROOT / CATALOG).read_bytes())))
    nodes = data["tree"]
    assert Counter(n["kind"] for n in nodes) == {"role": 6, "command": 17, "guide": 38}
    assert len({n["id"] for n in nodes}) == len({p.path for p in prompts}) == len(nodes)
    for node, prompt in zip(nodes, prompts, strict=True):
        assert (node["key"], node["role"], node["kind"]) == (prompt.key, prompt.parent, prompt.kind)
        assert node["title"] != prompt.name
        doc = data["docs"][prompt.key]
        assert doc["path"] == prompt.path
        assert doc["raw"] == (ROOT / prompt.path).read_text(encoding="utf8")
        assert doc["characters"] == len("".join(doc["raw"].split()))
        assert all(data["zh"][i] != PENDING for i in doc["blocks"])
        assert all(node["lens"]) and len(node["lens"]) == len(HEADINGS[prompt.kind])
        assert [i for field in node["lens"] for i in field] == [
            i for i in doc["blocks"] if not data["en"][i].startswith("## ")
        ]
    by_key = {n["key"]: n for n in nodes}
    assert [n["key"] for n in nodes if n["role"] == "analyst"] == ["analyst.specify", "analyst.prototype"]
    assert by_key["analyst.specify"]["calls"]
    for node in nodes:
        if node["owner"] == "Analyst" and node["kind"] == "guide":
            assert not node["runtime"] and not node["calls"] and not node["outputs"]
    assert by_key["implementer.research"]["actor"] == "Architect"
    for key in ("analyst.prototype", "architect.blueprint", "qa.uat", "analyzer.analyze"):
        assert not by_key[key]["runtime"] and not by_key[key]["calls"]
    assert data["docs"]["sdd.specify"]["path"] == "templates/commands/specify.md"
    assert data["docs"]["architect.govern.contract"]["raw"] != data["docs"]["implementer.implement.contract"]["raw"]


def test_review_reloads_independent_sources_and_preserves_installed_prompts(tmp_path, review):
    before = review()
    for key in ("analyst", "analyst.prototype", "analyzer.analyze.documentation"):
        with (tmp_path / before["docs"][key]["path"]).open("a", encoding="utf8") as f:
            f.write(f"\n\nRevised {key}.\n")
    after = review()
    assert after["reviewVersion"] != before["reviewVersion"]
    for key in ("analyst", "analyst.prototype", "analyzer.analyze.documentation"):
        idx = after["docs"][key]["blocks"][-1]
        assert after["en"][idx] == f"Revised {key}."
        assert after["zh"][idx] == PENDING
    for key in ("sdd-analyst", "sdd.specify", "analyst.specify"):
        assert after["docs"][key]["raw"] == before["docs"][key]["raw"]
    review("/templates/prompts/analyst/prototype/command.md", 404)


def test_review_rejects_non_identifier_prompt_paths(tmp_path):
    copy_sources(tmp_path)
    path = tmp_path / CATALOG
    index = json.loads(path.read_bytes())
    index["QA"]["../other"] = index["QA"].pop("uat")
    path.write_text(json.dumps(index), encoding="utf8")
    with pytest.raises(ValueError, match="Invalid professional prompt identifier"):
        build(tmp_path)
