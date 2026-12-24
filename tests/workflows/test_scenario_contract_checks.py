"""Contract-check and installed-script tests preserved from legacy scenario suites (#81)."""

import pytest

from specify_cli.core.install import core_install


@pytest.fixture
def project(tmp_path):
    core_install(tmp_path, source="example-pin")
    return tmp_path


def test_explore_isolated_demo_and_contract_validation_against_reference_asset(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    ref_root = Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "reference_product"
    proj = tmp_path / "explore_proj"
    shutil.copytree(ref_root, proj)
    core_install(proj, source="example-pin")

    # Clean-env execution of isolated demo.py produces runnable JSON without touching product code
    demo = proj / "tests" / "explore" / "EXP-001-speech-offline" / "demo.py"
    out = subprocess.run(
        [sys.executable, "-c", "import importlib.util, json, sys; s=importlib.util.spec_from_file_location('d', sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); print(json.dumps(m.run_probe()))", str(demo)],
        cwd=proj,
        capture_output=True,
        text=True,
        check=True,
    )
    probe = json.loads(out.stdout)
    assert probe["demo_runnable"] is True and probe["feasible"] is False

    # Verify contract_check enforces tests/explore isolation & forbids .sdd/memory/research/ for explore-experiment
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"
    ok_own = subprocess.run(
        [sys.executable, str(validator), "check-ownership", "--actor", "explore-experiment", "--path", "tests/explore/EXP-001-speech-offline/demo.py", "--operation", "write", "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert ok_own.returncode == 0, ok_own.stdout + ok_own.stderr

    bad_research = subprocess.run(
        [sys.executable, str(validator), "check-ownership", "--actor", "explore-experiment", "--path", ".sdd/memory/research/tech-speech.md", "--operation", "write", "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert bad_research.returncode == 1


def test_specify_revise_baseline_and_contract_check_tamper_invalidation(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    ref_root = Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "reference_product"
    proj = tmp_path / "specify_proj"
    shutil.copytree(ref_root, proj)
    core_install(proj, source="example-pin")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    # v1 approved coexists with v2 draft; human REVIEW_APPROVAL verified
    minimal = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "minimal_cross_session.json").read_text(encoding="utf-8"))
    spec_valid = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "specify_valid.json").read_text(encoding="utf-8"))
    contract_file = proj / "contract-v1.json"
    decision_file = proj / "dec-001.json"
    contract_file.write_text(json.dumps(spec_valid["contract_v1_approved"]), encoding="utf-8")
    decision_file.write_text(json.dumps(minimal["review_approval"]), encoding="utf-8")
    ok = subprocess.run(
        [sys.executable, str(validator), "validate-contract", "--contract", str(contract_file), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr
    auth = subprocess.run(
        [sys.executable, str(validator), "verify-authorization", "--decision", str(decision_file), "--required-kind", "REVIEW_APPROVAL", "--object-id", "wrong-char-retry", "--version", "v1", "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert auth.returncode == 0, auth.stdout + auth.stderr

    # 1-byte tamper in v1/uat.json invalidates REVIEW_APPROVAL immediately
    uat_file = proj / "specs" / "001-wrong-char-retry" / "v1" / "uat.json"
    before_bytes = uat_file.read_bytes()
    uat_file.write_bytes(before_bytes + b"\n")
    tampered = subprocess.run(
        [sys.executable, str(validator), "verify-authorization", "--decision", str(decision_file), "--required-kind", "REVIEW_APPROVAL", "--object-id", "wrong-char-retry", "--version", "v1", "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert tampered.returncode == 1
    assert "CONTENT_DIGEST_MISMATCH" in tampered.stdout


def test_deliver_contract_check_enforces_uat_readonly_and_evidence_freshness(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    fixtures_dir = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
    proj = tmp_path / "deliver_proj"
    shutil.copytree(fixtures_dir / "reference_product", proj)
    core_install(proj, source="example-pin")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    uat_path = proj / "specs" / "001-wrong-char-retry" / "v1" / "uat.json"
    uat_before = uat_path.read_bytes()

    deliver_valid = json.loads((fixtures_dir / "deliver_valid.json").read_text(encoding="utf-8"))
    deliver_invalid = json.loads((fixtures_dir / "deliver_invalid.json").read_text(encoding="utf-8"))
    evd_file = proj / "evd-010.json"
    evd_file.write_text(
        json.dumps(deliver_valid["state_ready_for_acceptance"]["evidence_records"][0]),
        encoding="utf-8",
    )

    ok = subprocess.run(
        [
            sys.executable, str(validator), "check-evidence",
            "--evidence", str(evd_file), "--product-version", "1.0.0",
            "--contract-id", "wrong-char-retry", "--contract-revision", "v1",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr

    stale_version = subprocess.run(
        [
            sys.executable, str(validator), "check-evidence",
            "--evidence", str(evd_file), "--product-version", "2.0.0",
            "--contract-id", "wrong-char-retry", "--contract-revision", "v1",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert stale_version.returncode == 1

    stale_contract = subprocess.run(
        [
            sys.executable, str(validator), "check-evidence",
            "--evidence", str(evd_file), "--product-version", "1.0.0",
            "--contract-id", "wrong-char-retry", "--contract-revision", "v2",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert stale_contract.returncode == 1

    ready_state = proj / "state-ready.json"
    ready_state.write_text(json.dumps(deliver_valid["state_ready_for_acceptance"]), encoding="utf-8")
    state_ok = subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(ready_state), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert state_ok.returncode == 0, state_ok.stdout + state_ok.stderr

    missing_ev_state = proj / "state-missing.json"
    missing_ev_state.write_text(json.dumps(deliver_invalid["missing_evidence_for_ready"]), encoding="utf-8")
    state_fail = subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(missing_ev_state), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert state_fail.returncode == 1
    assert uat_path.read_bytes() == uat_before


def test_refactor_contract_check_enforces_dual_baselines_and_authorization(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    fixtures_dir = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
    proj = tmp_path / "refactor_proj"
    shutil.copytree(fixtures_dir / "reference_product", proj)
    core_install(proj, source="example-pin")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    ref_valid = json.loads((fixtures_dir / "refactor_valid.json").read_text(encoding="utf-8"))
    ref_invalid = json.loads((fixtures_dir / "refactor_invalid.json").read_text(encoding="utf-8"))

    auth_file = proj / "dec-030.json"
    auth_file.write_text(json.dumps(ref_valid["refactor_authorization"]), encoding="utf-8")
    assert subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(auth_file), "--required-kind", "REFACTOR_AUTHORIZATION",
            "--object-id", "REF-001", "--version", "1.0",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    ).returncode == 0

    dual_ok = proj / "state-dual-ok.json"
    dual_ok.write_text(json.dumps(ref_valid["state_dual_verified"]), encoding="utf-8")
    assert subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(dual_ok), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    ).returncode == 0

    single_fail = proj / "state-single-fail.json"
    single_fail.write_text(json.dumps(ref_invalid["behavior_only_missing_target_check"]), encoding="utf-8")
    assert subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(single_fail), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    ).returncode == 1


def test_accept_contract_check_enforces_3d_triage_signoff_granularity_and_v1_v2_isolation(tmp_path):
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    fixtures_dir = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
    proj = tmp_path / "accept_proj"
    shutil.copytree(fixtures_dir / "reference_product", proj)
    core_install(proj, source="example-pin")
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"

    accept_valid = json.loads((fixtures_dir / "accept_valid.json").read_text(encoding="utf-8"))
    accept_invalid = json.loads((fixtures_dir / "accept_invalid.json").read_text(encoding="utf-8"))

    # Item-level ACCEPTANCE_SIGNOFF cannot satisfy RELEASE signoff granularity
    item_signoff = proj / "item-signoff.json"
    item_signoff.write_text(json.dumps(accept_valid["item_signoff"]), encoding="utf-8")
    item_ok = subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(item_signoff), "--required-kind", "ACCEPTANCE_SIGNOFF",
            "--object-id", "wrong-char-retry", "--version", "1.0.1",
            "--signoff-granularity", "ITEM", "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert item_ok.returncode == 0, item_ok.stdout + item_ok.stderr

    release_reject = subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(item_signoff), "--required-kind", "ACCEPTANCE_SIGNOFF",
            "--object-id", "wrong-char-retry", "--version", "1.0.1",
            "--signoff-granularity", "RELEASE", "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert release_reject.returncode == 1

    # Before/after regression check and VERIFIED!=ACCEPTED state enforcement
    evd_file = proj / "reg-evd.json"
    evd_file.write_text(json.dumps(accept_valid["regression_evidence"]), encoding="utf-8")
    evd_ok = subprocess.run(
        [
            sys.executable, str(validator), "check-evidence",
            "--evidence", str(evd_file), "--product-version", "1.0.1",
            "--contract-id", "wrong-char-retry", "--contract-revision", "v1",
            "--require-before-after", "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert evd_ok.returncode == 0, evd_ok.stdout + evd_ok.stderr

    pending_state = proj / "verified-pending.json"
    pending_state.write_text(json.dumps(accept_valid["state_verified_pending_human"]), encoding="utf-8")
    assert subprocess.run(
        [sys.executable, str(validator), "check-state", "--state", str(pending_state), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    ).returncode == 0

    for bad_key in ("accepted_without_human_signoff", "invalid_3d_findings"):
        bad_file = proj / f"{bad_key}.json"
        bad_file.write_text(json.dumps(accept_invalid[bad_key]), encoding="utf-8")
        assert subprocess.run(
            [sys.executable, str(validator), "check-state", "--state", str(bad_file), "--project-root", str(proj), "--json"],
            capture_output=True, text=True, check=False,
        ).returncode == 1

    # v1 product evaluated against v2 contract draft is rejected by check-traceability
    wrong_bundle = proj / "wrong-version.json"
    wrong_bundle.write_text(json.dumps(accept_invalid["wrong_version_bundle"]), encoding="utf-8")
    trace_fail = subprocess.run(
        [sys.executable, str(validator), "check-traceability", "--bundle", str(wrong_bundle), "--project-root", str(proj), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert trace_fail.returncode == 1


@pytest.mark.parametrize("with_unrelated_feature", [False, True])
def test_refactor_work_package_is_used_by_installed_scripts(project, with_unrelated_feature):
    import hashlib
    import json
    from pathlib import Path

    from tests.script_helpers import clean_env, json_stdout, py_cmd, run

    fixtures = Path(__file__).resolve().parents[1] / "fixtures" / "contracts"
    source = json.loads((fixtures / "refactor_valid.json").read_text(encoding="utf-8"))
    ref_dir = project / "refactors/REF-001/v1"
    ref_dir.mkdir(parents=True)
    package = ref_dir / "work-package.json"
    auth = ref_dir / "authorization.json"
    writes = ref_dir / "migration-writes.json"
    baselines = [ref_dir / "EVD-030.json", ref_dir / "EVD-031.json"]
    baseline_source = project / "app.py"
    baseline_source.write_bytes(b"score = 1\n")
    baseline_bytes = baseline_source.read_bytes()
    support = project / "support.py"
    support.write_bytes(b"limit = 10\n")
    original_support = support.read_bytes()

    def digest(content):
        return "sha256:" + hashlib.sha256(content).hexdigest()

    scope = source["refactor_authorization"]["scope"]
    scope["included"] = ["app.py"]
    scope["excluded"] = ["support.py"]
    for path, record in zip(baselines, source["state_dual_verified"]["evidence_records"], strict=True):
        record["version_binding"]["source_digests"] = {
            "app.py": digest(baseline_bytes),
            "support.py": digest(original_support),
        }
        path.write_text(json.dumps(record), encoding="utf-8")
    package.write_text(json.dumps({
        "refactor_id": "REF-001",
        "revision": "v1",
        "baseline_product_version": "refactor-after-1",
        "baseline_records": [path.relative_to(project).as_posix() for path in baselines],
        "contracts": [],
        "included": source["refactor_authorization"]["scope"]["included"],
        "excluded": source["refactor_authorization"]["scope"]["excluded"],
    }), encoding="utf-8")
    package_ref = package.relative_to(project).as_posix()
    approval = source["refactor_authorization"]
    approval["target"]["version"] = "v1"
    approval["target"]["content_digests"] = {
        path.relative_to(project).as_posix(): digest(path.read_bytes())
        for path in [package, *baselines]
    }
    auth.write_text(json.dumps(approval), encoding="utf-8")

    env = clean_env()
    pointer = project / ".sdd/feature.json"
    unrelated = project / "specs/100-unrelated"
    if with_unrelated_feature:
        unrelated.mkdir(parents=True)
        for name in ("spec.md", "prototype.html", "uat.md", "tasks.md"):
            (unrelated / name).write_text(name, encoding="utf-8")
        pointer.write_text(json.dumps({"feature_directory": "specs/100-unrelated"}), encoding="utf-8")
        env["SPECIFY_FEATURE_DIRECTORY"] = "specs/100-unrelated"
    before = {path: path.read_bytes() for path in [pointer, *unrelated.glob("*")] if path.is_file()}

    setup_cmd = py_cmd(project, "setup-tasks", "--json", "--refactor-package", package_ref)
    baseline_source.write_bytes(b"score = 2\n")
    stale_planning = run(setup_cmd, project, env)
    assert stale_planning.returncode == 1 and not stale_planning.stdout
    assert "STALE_EVIDENCE" in stale_planning.stderr and "app.py" in stale_planning.stderr
    assert not (ref_dir / "tasks.json").exists()
    baseline_source.write_bytes(baseline_bytes)
    setup = run(setup_cmd, project, env)
    assert setup.returncode == 0, setup.stderr
    tasks = ref_dir / "tasks.json"
    assert Path(json_stdout(setup)["TASKS"]) == tasks
    assert not tasks.exists()
    tasks.write_text('{"schema_version":"1.0","artifact":"tasks","revision":1,"context":{"kind":"refactor","contract_id":null,"contract_revision":null,"contract_path":null,"uat_path":null,"prototype_path":null},"phases":[],"tasks":[],"verification_coverage":[],"research_evidence":[]}\n', encoding="utf-8")
    tasks_before = tasks.read_text(encoding="utf-8")

    check = py_cmd(project, "check-prerequisites", "--json", "--require-contract",
                   "--require-tasks", "--include-tasks", "--refactor-package", package_ref)
    baseline_source.write_bytes(b"score = 2\n")
    stale_start = run(check, project, env)
    assert stale_start.returncode == 1 and not stale_start.stdout
    assert "STALE_EVIDENCE" in stale_start.stderr and "app.py" in stale_start.stderr
    baseline_source.write_bytes(baseline_bytes)
    ready = run(check, project, env)
    assert ready.returncode == 0, ready.stderr
    assert Path(json_stdout(ready)["TASKS"]) == tasks
    baseline_source.write_bytes(b"score = 2\n")
    stale_resume = run(check, project, env)
    assert stale_resume.returncode == 1 and not stale_resume.stdout
    assert "STALE_EVIDENCE" in stale_resume.stderr and "app.py" in stale_resume.stderr
    assert baseline_source.read_bytes() == b"score = 2\n"
    assert tasks.read_text(encoding="utf-8") == tasks_before
    baseline_source.write_bytes(baseline_bytes)
    assert run(check, project, env).returncode == 0

    # Old Harness requests may still carry the compatibility option.
    baseline_source.write_bytes(b"score = int(1)\n")
    for command in (check, setup_cmd):
        unconfirmed = run([*command, "--refactor-in-progress"], project, env)
        assert unconfirmed.returncode == 1 and not unconfirmed.stdout
        assert "STALE_EVIDENCE" in unconfirmed.stderr and "app.py" in unconfirmed.stderr

    original_auth = auth.read_bytes()
    original_after = baseline_source.read_bytes()
    transition = {"before": digest(baseline_bytes), "after": digest(original_after)}

    def record_writes(changes, authorization_digest=digest(original_auth)):
        writes.write_text(json.dumps({
            "authorization_digest": authorization_digest,
            "writes": changes,
        }), encoding="utf-8")

    record_writes({"app.py": transition}, digest(b"obsolete approval"))
    obsolete = run(check, project, env)
    assert obsolete.returncode == 1 and not obsolete.stdout
    assert "STALE_EVIDENCE" in obsolete.stderr and "authorization" in obsolete.stderr

    support.write_bytes(b"limit = 11\n")
    support_transition = {"before": digest(original_support), "after": digest(support.read_bytes())}
    record_writes({"app.py": transition, "support.py": support_transition})
    excluded = run(check, project, env)
    assert excluded.returncode == 1 and not excluded.stdout
    assert "OUT_OF_AUTHORIZED_SCOPE" in excluded.stderr and "support.py" in excluded.stderr

    record_writes({"app.py": {**transition, "before": digest(b"other source")}})
    wrong_baseline = run(check, project, env)
    assert wrong_baseline.returncode == 1 and not wrong_baseline.stdout
    assert "INVALID_MIGRATION_WRITES" in wrong_baseline.stderr and "app.py" in wrong_baseline.stderr

    record_writes({"app.py": transition})
    unrelated_drift = run(check, project, env)
    assert unrelated_drift.returncode == 1 and not unrelated_drift.stdout
    assert "STALE_EVIDENCE" in unrelated_drift.stderr and "support.py" in unrelated_drift.stderr
    support.write_bytes(original_support)

    baseline_source.write_bytes(b"score = int(2)\n")
    stale_write = run(check, project, env)
    assert stale_write.returncode == 1 and not stale_write.stdout
    assert "STALE_EVIDENCE" in stale_write.stderr and "app.py" in stale_write.stderr

    baseline_source.unlink()
    record_writes({"app.py": {**transition, "after": None}})
    confirmed_delete = run(check, project, env)
    assert confirmed_delete.returncode == 0, confirmed_delete.stderr
    unexpectedly_present = b"score = int(3)\n"
    baseline_source.write_bytes(unexpectedly_present)
    stale_delete = run(check, project, env)
    assert stale_delete.returncode == 1 and not stale_delete.stdout
    assert "STALE_EVIDENCE" in stale_delete.stderr and "app.py" in stale_delete.stderr

    baseline_source.write_bytes(original_after)
    record_writes({"app.py": transition})
    assert run(check, project, env).returncode == 0
    assert run(setup_cmd, project, env).returncode == 0

    approval["scope"]["included"] = ["src/unrelated.py"]
    auth.write_text(json.dumps(approval), encoding="utf-8")
    wrong_scope = run(check, project, env)
    assert wrong_scope.returncode == 1 and not wrong_scope.stdout
    assert "scope must match" in wrong_scope.stderr
    auth.write_bytes(original_auth)

    baselines[0].write_text("stale baseline", encoding="utf-8")
    blocked = run(check, project, env)
    assert blocked.returncode == 1 and not blocked.stdout
    assert "CONTENT_DIGEST_MISMATCH" in blocked.stderr
    assert before == {path: path.read_bytes() for path in [pointer, *unrelated.glob("*")] if path.is_file()}
    assert list((project / "specs").glob("*")) == ([unrelated] if with_unrelated_feature else [])


def test_issue87_contract_check_cli_enforces_separate_review_and_delivery_decisions(tmp_path):
    import json
    import subprocess
    import sys
    from pathlib import Path
    from tests.workflows._exit_fixtures import stage_deliver_exit, stage_human_decision

    proj = tmp_path / "issue87_cli_proj"
    proj.mkdir()
    core_install(proj, source="example-pin")
    fx = stage_deliver_exit(proj)
    validator = proj / ".sdd" / "scripts" / "python" / "contract_check.py"
    target_files = [
        "specs/001-wrong-char-retry/v1/contract.json",
        "specs/001-wrong-char-retry/v1/prototype.html",
        "specs/001-wrong-char-retry/v1/uat.json",
    ]

    # 1. REQUIREMENT_CONFIRMATION with cryptographic provenance passes CLI verification
    req_dec = stage_human_decision(
        proj,
        decision_id="DEC-901",
        decision_kind="REQUIREMENT_CONFIRMATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=[target_files[0]],
        included=["FR-001", "FR-002"],
        rel_path="decisions/DEC-901-req.json",
        source_override={
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": "sshsig:gate-req-901:.sdd/attestations/req-901.json",
            "gate_id": "gate-req-901",
            "choice": "confirm-requirements",
            "selection_channel": "native_select",
            "verification_method": "sshsig_allowed_signers",
            "signer": "human-reviewer@example.test",
            "attestation_sha256": "sha256:" + "1" * 64,
            "harness": "codex",
            "prompt_digest": "sha256:" + "a" * 64,
        },
    )
    req_ok = subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(proj / req_dec),
            "--required-kind", "REQUIREMENT_CONFIRMATION",
            "--object-id", "wrong-char-retry", "--version", "v1",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert req_ok.returncode == 0, req_ok.stdout + req_ok.stderr

    # 1b. Retired terminal_tty selection_channel is rejected by verify-authorization
    tty_dec = stage_human_decision(
        proj,
        decision_id="DEC-9011",
        decision_kind="REQUIREMENT_CONFIRMATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=[target_files[0]],
        included=["FR-001", "FR-002"],
        rel_path="decisions/DEC-9011-tty.json",
        source_override={
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": "terminal:tty:gate-tty-901",
            "gate_id": "gate-tty-901",
            "choice": "confirm-requirements",
            "selection_channel": "terminal_tty",
            "harness": "terminal",
            "prompt_digest": "sha256:" + "a" * 64,
        },
    )
    tty_bad = subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(proj / tty_dec),
            "--required-kind", "REQUIREMENT_CONFIRMATION",
            "--object-id", "wrong-char-retry", "--version", "v1",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert tty_bad.returncode == 1
    assert "UNAUTHORIZED_DECISION_SOURCE" in tty_bad.stdout

    # 2. REVIEW_APPROVAL and DELIVERY_AUTHORIZATION sharing one gate_id fail with COMBINED_DECISION_FORBIDDEN
    shared_src = {
        "channel": "workflow_gate",
        "trust_level": "verified_human",
        "reference": "sshsig:gate-shared-902:.sdd/attestations/shared-902.json",
        "gate_id": "gate-shared-902",
        "choice": "confirm-prototype",
        "selection_channel": "native_select",
        "verification_method": "sshsig_allowed_signers",
        "signer": "human-reviewer@example.test",
        "attestation_sha256": "sha256:" + "2" * 64,
        "harness": "codex",
        "prompt_digest": "sha256:" + "b" * 64,
    }
    rev_dec = stage_human_decision(
        proj,
        decision_id="DEC-902",
        decision_kind="REVIEW_APPROVAL",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=target_files,
        included=["FR-001", "FR-002"],
        rel_path="decisions/DEC-902-rev.json",
        source_override=shared_src,
    )
    combined_deliv = stage_human_decision(
        proj,
        decision_id="DEC-903",
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=target_files,
        included=["FR-001"],
        prerequisites=["DEC-902"],
        rel_path="decisions/DEC-903-combined.json",
        source_override=shared_src,
    )
    bad = subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(proj / combined_deliv),
            "--prerequisite", str(proj / rev_dec),
            "--required-kind", "DELIVERY_AUTHORIZATION",
            "--object-id", "wrong-char-retry", "--version", "v1",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert bad.returncode == 1
    assert "COMBINED_DECISION_FORBIDDEN" in bad.stdout

    # 3. Separate gate_id and source.reference pass CLI verification
    separate_deliv = stage_human_decision(
        proj,
        decision_id="DEC-904",
        decision_kind="DELIVERY_AUTHORIZATION",
        object_kind="requirement_contract",
        object_id="wrong-char-retry",
        version="v1",
        contract_id="wrong-char-retry",
        contract_revision="v1",
        target_files=target_files,
        included=["FR-001"],
        prerequisites=["DEC-902"],
        rel_path="decisions/DEC-904-separate.json",
        source_override={
            "channel": "workflow_gate",
            "trust_level": "verified_human",
            "reference": "sshsig:gate-auth-904:.sdd/attestations/auth-904.json",
            "gate_id": "gate-auth-904",
            "choice": "authorize-delivery",
            "selection_channel": "human_cli",
            "verification_method": "sshsig_allowed_signers",
            "signer": "human-reviewer@example.test",
            "attestation_sha256": "sha256:" + "3" * 64,
            "harness": "human-cli",
            "prompt_digest": "sha256:" + "c" * 64,
        },
    )
    good = subprocess.run(
        [
            sys.executable, str(validator), "verify-authorization",
            "--decision", str(proj / separate_deliv),
            "--prerequisite", str(proj / rev_dec),
            "--required-kind", "DELIVERY_AUTHORIZATION",
            "--object-id", "wrong-char-retry", "--version", "v1",
            "--project-root", str(proj), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert good.returncode == 0, good.stdout + good.stderr
    assert json.loads(good.stdout)["valid"] is True
    assert Path(proj / fx["contract_path"]).is_file()
