"""Regression tests for sdd.align / domain.md retirement and deterministic Core state/decision writers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from sdd_workflow import app
from sdd_workflow.core.data_contracts import record_human_decision, write_scenario_state
from sdd_workflow.core.install import core_install
from sdd_workflow.core.roles import load_role_registry
from sdd_workflow.workflows.step.gate import attestation as gate_att_mod
from tests.script_helpers import PROJECT_ROOT
from tests.workflows._exit_fixtures import stage_deliver_exit
from tests.workflows.test_unified_sdd_workflow import UnifiedDriver

COMMANDS_DIR = PROJECT_ROOT / "templates" / "commands"
GUIDES_DIR = COMMANDS_DIR / "implement" / "guides"


def test_align_command_template_and_domain_corpus_are_completely_retired() -> None:
    assert not (COMMANDS_DIR / "align.md").exists()
    assert not (PROJECT_ROOT / "templates" / "align-template.md").exists()

    registry = load_role_registry()
    assert "sdd.align" not in registry.commands
    assert "ALIGN" not in registry.commands["sdd.specify"].modes["CLASSIFY"].outcomes

    ownership = json.loads((PROJECT_ROOT / "contracts" / "asset-ownership.json").read_text(encoding="utf-8"))
    assert "sdd.align" not in ownership["capabilities"]
    assert "align_corpus" not in ownership["isolation_rules"]
    assert "domain_corpus" not in ownership["asset_categories"]["governance"]["artifacts"]

    domain_pattern = re.compile(r"domain\.md|\bsdd\.align\b|align-template", re.IGNORECASE)
    for md_path in [
        *sorted(COMMANDS_DIR.glob("*.md")),
        *sorted(GUIDES_DIR.glob("*.md")),
        PROJECT_ROOT / "templates" / "agents-template.md",
        PROJECT_ROOT / "workflows" / "entry.md",
        PROJECT_ROOT / "workflows" / "sdd" / "workflow.yml",
    ]:
        text = md_path.read_text(encoding="utf-8")
        assert not domain_pattern.search(text), f"Retired align/domain.md token remained in {md_path}"


def test_four_element_prompt_structure_across_all_commands_and_guides() -> None:
    required_headings = ("## Goal", "## What", "## What NOT", "## How to Verify")
    for md_path in [*sorted(COMMANDS_DIR.glob("*.md")), *sorted(GUIDES_DIR.glob("*.md"))]:
        text = md_path.read_text(encoding="utf-8")
        positions = []
        for heading in required_headings:
            assert heading in text, f"{md_path.name} missing {heading}"
            positions.append(text.index(heading))
        assert positions == sorted(positions), f"{md_path.name} Four-Element headings out of order"


def test_record_human_decision_and_write_scenario_state_positive_and_negative(tmp_path: Path) -> None:
    proj = tmp_path / "det_writers_proj"
    proj.mkdir()
    core_install(proj, source="test-pin-writers")
    fx = stage_deliver_exit(proj)

    driver = UnifiedDriver(proj, "Confirm requirements and test deterministic writers")
    g1 = driver.reply(
        "classify-goal",
        result={
            "outcome": "SPECIFY",
            "context_kind": "feature",
            "requires_engineering": False,
            "requirement_summary": {
                "goal": "Retry wrong characters",
                "scope_included": ["FR-001"],
                "scope_excluded": ["Cloud sync"],
                "constraints": ["Offline"],
                "expected_outcome": "Wrong characters retried",
                "open_items": [],
                "version_basis": "v1",
            },
        },
    )
    gate_id = g1["gate"]["gate_id"]
    driver.answer("confirm-requirements")

    # Positive: record_human_decision binds real persisted signed Gate 1 provenance & live file digests
    dec_rel = "decisions/DEC-100-req-confirm.json"
    ok_dec = record_human_decision(
        proj,
        rel_path=dec_rel,
        decision_id="DEC-100",
        decision_kind="REQUIREMENT_CONFIRMATION",
        verdict="APPROVE",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        digest_paths=[fx["contract_path"]],
        included=["FR-001"],
        excluded=["Cloud sync"],
        run_id=driver.run,
        gate_step_or_id=gate_id,
    )
    assert ok_dec["valid"] is True, ok_dec
    saved_dec = json.loads((proj / dec_rel).read_text(encoding="utf-8"))
    assert saved_dec["decision_id"] == "DEC-100"
    assert saved_dec["source"]["gate_id"] == gate_id
    assert saved_dec["source"]["verification_method"] == "sshsig_allowed_signers"
    assert fx["contract_path"] in saved_dec["target"]["content_digests"]

    # Negative: missing/unknown gate_id fails closed without writing
    bad_dec_rel = "decisions/DEC-101-bad.json"
    bad_dec = record_human_decision(
        proj,
        rel_path=bad_dec_rel,
        decision_id="DEC-101",
        decision_kind="REQUIREMENT_CONFIRMATION",
        verdict="APPROVE",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        digest_paths=[fx["contract_path"]],
        included=["FR-001"],
        run_id=driver.run,
        gate_step_or_id="nonexistent-gate-id",
    )
    assert bad_dec["valid"] is False
    assert not (proj / bad_dec_rel).exists()

    # Positive CLI: `sdd core write-state` validates against scenario-state.schema.json and writes atomically
    valid_state = json.loads((proj / fx["state_path"]).read_text(encoding="utf-8"))
    state_out_rel = "specs/001-wrong-char-retry/v1/closeout-state.json"
    with patch.object(Path, "cwd", return_value=proj):
        with patch.object(gate_att_mod, "default_gate_trust_anchor", return_value=driver.gate_trust_anchor):
            cli_ok = CliRunner().invoke(
                app,
                [
                    "core",
                    "write-state",
                    "--path",
                    state_out_rel,
                    "--payload",
                    json.dumps(valid_state),
                    "--json",
                ],
            )
            assert cli_ok.exit_code == 0, cli_ok.output
            assert json.loads(cli_ok.stdout)["valid"] is True
            assert (proj / state_out_rel).is_file()

    # Negative: routing directive or invalid schema in write_scenario_state fails closed without writing
    bad_state_rel = "specs/001-wrong-char-retry/v1/bad-state.json"
    bad_state = write_scenario_state(
        proj,
        rel_path=bad_state_rel,
        payload={"scenario": "deliver", "execution_status": "failed", "domain_result": {"outcome": "READY_FOR_ACCEPTANCE"}},
    )
    assert bad_state["valid"] is False
    assert not (proj / bad_state_rel).exists()
