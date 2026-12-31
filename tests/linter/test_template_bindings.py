"""Check that examples bind to the same identities used in a project."""

import json
from pathlib import Path
import shutil

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def lint(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/python"))
    from linter.rules.sdd.contracts import check_templates

    shutil.copytree(ROOT / "templates", tmp_path / "templates")
    catalog = json.loads((ROOT / "contracts/domain-rules.json").read_bytes())
    return lambda: check_templates(tmp_path, catalog)


def test_shipped_examples_bind_without_covering_every_condition(lint):
    assert lint() == []


@pytest.mark.parametrize("example, diagnostic", [
    ('<!-- data-spec-ref="fr-001:project-list" -->', "only on HTML elements"),
    ('<script>const ref = \'[data-spec-ref="us1:title"]\'</script>', "only on HTML elements"),
    ('<section data-spec-ref="FR-001:project-list"></section>', "FR-001:project-list"),
    ('<main data-spec-ref="[us1:primary-flow]"></main>', "[us1:primary-flow]"),
])
def test_reject_invalid_prototype_examples(tmp_path, lint, example, diagnostic):
    path = tmp_path / "templates/prototype-template.md"
    path.write_text(example + "\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    assert any(f"SDD101 templates/{path.name}" in str(e) and diagnostic in str(e) for e in lint())


def set_condition(tmp_path, source, condition):
    path = tmp_path / "templates/tasks-template.json"
    plan = json.loads(path.read_bytes())
    row = next(r for r in plan["verification_coverage"] if r["source_id"] == source)
    row["condition_id"] = condition
    path.write_text(json.dumps(plan), encoding="utf-8")


@pytest.mark.parametrize("source, condition", [
    ("FR-001", "FR-001"),
    ("FR-001", "FR-001/DELIVERABLE"),
    ("UAT-001", "UAT-001"),
])
def test_require_exact_condition_for_source_and_layer(tmp_path, lint, source, condition):
    set_condition(tmp_path, source, condition)
    assert any("SDD101 templates/tasks-template.json" in str(e) and f"condition_id {condition!r}" in str(e)
               for e in lint())


def test_condition_tracks_its_uat_pass_criterion(tmp_path, lint):
    set_condition(tmp_path, "UAT-001", "UAT-001/PC2/DELIVERABLE")
    assert any("UAT-001/PC2/DELIVERABLE" in str(e) for e in lint())
    uat = tmp_path / "templates/uat-template.json"
    doc = json.loads(uat.read_bytes())
    doc["scenarios"][0]["pass_criteria"].append("The updated value persists after reopening.")
    uat.write_text(json.dumps(doc), encoding="utf-8")
    assert lint() == []
