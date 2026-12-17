# Epic #36 and #43 Five-Scenario Acceptance Matrix

This record tracks automated verification, traceability, and open release gates for
Epic `#36` (`Explore`, `Specify`, `Deliver`, `Accept`, `Refactor`) and issue `#43`.
Automated workflow and contract checks below ran on **Ubuntu 24.04 Linux (`x86_64`)**
with **Python 3.12.16** in this checkout's `.venv`. Live agent Harness execution
(`E2E-07`) and non-Linux/other-Python matrix combinations (`IMPL-08`) are
explicitly marked **`UNVERIFIED`** until executed on the final candidate commit.

> [!IMPORTANT]
> Per `#43` exit criteria, neither `#36` nor `#43` may be marked closed/accepted
> until every mandatory **`UNVERIFIED`** item (`IMPL-08` cross-platform matrix and
> `E2E-07` live Harness parity) has passing evidence against the final candidate SHA.

## Candidate Environment Scope

| Dimension | Automated Verification Here | Required Before `#43` / `#36` Closeout (`SUPPORT.md`) | Status |
| --- | --- | --- | --- |
| Linux / Python 3.12 | Ubuntu 24.04 LTS (`x86_64`), Python 3.12.16, `.venv` + wheel build (`SPECKIT_TEST_WHEEL=1`) | Linux Ubuntu + supported Python range | **PASSED (automated)** |
| Python 3.11 / 3.13 / 3.14 / 3.15 | Not available in local VM | CI `test.yml` Linux/release matrix (`3.11`..`3.15`) | **UNVERIFIED** |
| Windows 11 / Windows 10 (`#36` `IMPL-08`) | Not available in Linux VM | Local Windows 11 + `release_compatibility` runner: install, upgrade, encoding, skills, CLI/JSON, checkpoint recovery | **UNVERIFIED** |
| macOS (2 latest major releases, `#36` `IMPL-08`) | Not available in Linux VM | Release compatibility macOS runner: install, upgrade, skills, CLI/JSON, checkpoint recovery | **UNVERIFIED** |
| Live Harness clients (`E2E-07`) | Not executed interactively against Codex CLI / Claude Code / Copilot CLI in this sandbox | Fresh disposable projects verifying discovery of 5 `sdd-wf-*` + 12 Skills, stop hooks/manual loop, gates, recovery | **UNVERIFIED** |

## Child Issue & Implementation Matrix

| Issue | Scope Delivered | Key Tests & Artifacts | Status (Ubuntu / Py 3.12) |
| --- | --- | --- | --- |
| `#37` | Explore scenario (`workflows/explore/workflow.yml` `v2.0.0`), isolated `tests/explore/<EXP-###>-<slug>/` demos, `EXECUTED` vs `FALSIFIED` vs `NOT_RUN`, reuse without business-code mutation | [research.md](../../../templates/commands/research.md), [test_scenarios.py](../../../tests/workflows/test_scenarios.py) | **PASSED** (`0a55573`) |
| `#38` | Standalone Specify (`workflows/specify/workflow.yml` `v1.0.0`) across `CREATE`/`REVISE`/`BASELINE`, expectation-only `templates/uat-template.md` cutover replacing `quickstart-template.md` | [spec-template.md](../../../templates/spec-template.md), [uat-template.md](../../../templates/uat-template.md), [common.py](../../../scripts/python/common.py), [test_prototype_contract.py](../../../tests/test_prototype_contract.py) | **PASSED** (`028435a`) |
| `#39` | Deliver (`workflows/deliver/workflow.yml` `v2.0.0`) decoupling from removed `speckit` & `govern`, strictly 5 bundled scenario entries, `DELIVERY_AUTHORIZATION`, live UAT rehearsal into `EVD-###`, Converge remediation loop, in-place upgrade removing legacy entries | [install.py](../../../src/specify_cli/core/install.py), [test_install.py](../../../tests/specify_cli/core/test_install.py), [test_bundled_scenario_workflows.py](../../../tests/workflows/test_bundled_scenario_workflows.py) | **PASSED** (`2d60718`) |
| `#40` | Accept (`workflows/accept/workflow.yml` `v2.0.0`) 3D triage (`finding_nature` × `reproduction_evidence` × `disposition`), root + escape cause, independent start without `tasks.md` or reliable contract, per-item `FIX_AUTHORIZATION`, `DIRECT_FIX` vs `USE_TASKS`, `REANALYZE_ROOT_CAUSE`, separated `FIXED` / `VERIFIED` / `ACCEPTED` | [triage.md](../../../templates/commands/triage.md), [acceptance-template.md](../../../templates/acceptance-template.md), [test_render.py](../../../tests/specify_cli/core/test_render.py) | **PASSED** (`157e41a`) |
| `#42` | Refactor (`workflows/refactor/workflow.yml` `v2.0.0`) explicit scope, 4 primary types + `COMPOSITE`, measurable targets, type-specific dual baselines (`BEHAVIOR_BASELINE` + `REFACTOR_TARGET_CHECK`), cross-module `#35` support without embedded Specify | [refactor workflow](../../../workflows/refactor/workflow.yml), [test_scenarios.py](../../../tests/workflows/test_scenarios.py) | **PASSED** |
| `#43` | Automated `E2E-01`..`E2E-06` suite, full docs & architecture sync, `#36` AC mapping, explicit `UNVERIFIED` tracking for `IMPL-08` & `E2E-07` | [test_epic36_e2e.py](../../../tests/workflows/test_epic36_e2e.py), [epic-36-acceptance.md](epic-36-acceptance.md) | **Automated PASSED; `IMPL-08` / `E2E-07` UNVERIFIED** |

## `#43` E2E Case Coverage (`E2E-01` through `E2E-07`)

| E2E Case | Verification Scope | Automated Test / Evidence | Result |
| --- | --- | --- | --- |
| `E2E-01` | Hanzi retry lifecycle (`Explore` -> `Specify` -> `Deliver` -> `Accept` -> `Refactor`) on `reference_product`, zero auto-chaining, unchanged `uat.md`, connected traceability bundle | [`test_e2e_01_hanzi_product_lifecycle`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED (scripted outcomes + real engine & `contract_check.py`)** |
| `E2E-02` | Standalone starts without cross-scenario prerequisites (`Explore` w/o Feature, `Specify` w/o Explore, `Deliver` on external approved contract, `Accept` `DIRECT_FIX` w/o `tasks.md`, `Refactor` `#35` w/o Feature) + strictly 5 entries & 12 Skills | [`test_e2e_02_independent_starts_and_five_scenario_cutover`](../../../tests/workflows/test_epic36_e2e.py), [`test_upgrade_to_five_scenarios_removes_legacy_entries_and_preserves_user_state`](../../../tests/specify_cli/core/test_install.py) | **PASSED** |
| `E2E-03` | Interruption & cross-session recovery across fresh `WorkflowEngine` instances (pre-report, pre-written artifact, gate pending/submitted, replay `HandoffError`, unknown side-effect verification check) | [`test_e2e_03_interruption_and_cross_session_recovery`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED** |
| `E2E-04` | Authorization isolation: Specify approval never creates tasks/code; partial Accept excludes `F-003..F-006`; `ITEM` signoff rejected for `RELEASE`; `ACCEPTED` requires human signoff; single-baseline Refactor rejected | [`test_e2e_04_authorization_isolation`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED** |
| `E2E-05` | Multi-version evolution: `v1 APPROVED` & `v2 DRAFT` coexist; 1-byte tamper in `v1/uat.md` triggers `CONTENT_DIGEST_MISMATCH`; `v1` build evaluated against `v2` contract fails `check-evidence` & `check-traceability` | [`test_e2e_05_version_evolution_and_tamper_invalidation`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED** |
| `E2E-06` | Negative/failure paths: `NOT_RUN` rejected as `INFEASIBLE`, `CONTRACT_CONFLICT` halt, `REANALYZE_ROOT_CAUSE` no-progress halt, `TARGET_NOT_MET` / `REGRESSION_DETECTED`, routing/unknown `HandoffError`, bounded loop `max_iterations` halt | [`test_e2e_06_failure_and_negative_paths`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED** |
| `E2E-07` | Live Harness execution (Codex CLI, Claude Code, Copilot CLI, etc.): real install, skill discovery, native stop/manual loop, gate interaction, cross-session resume | Requires live authenticated client run outside isolated test sandbox | **UNVERIFIED** |

## Epic `#36` `AC-01` to `AC-13` Traceability Map

| AC | Requirement Summary | Mapped Verification | Status |
| --- | --- | --- | --- |
| `AC-01` | Five scenario entrypoints (`explore`, `specify`, `deliver`, `accept`, `refactor`), legacy `speckit`/`govern` removed, 12 vertical Skills retained | `test_core_invariants.py`, `test_bundled_scenario_workflows.py`, `test_install.py` | **PASSED** |
| `AC-02` | Expectation-only `uat.md` separated from `EVD-###` evidence and `DEC-###` human signoffs | `test_prototype_contract.py`, `test_scenario_contracts.py`, `test_scenarios.py` | **PASSED** |
| `AC-03` | Non-transferable SHA-256 bound human decisions (`REVIEW_APPROVAL`, `DELIVERY_AUTHORIZATION`, `FIX_AUTHORIZATION`, `ACCEPTANCE_SIGNOFF`, `REFACTOR_AUTHORIZATION`) | `test_scenario_contracts.py`, `test_scenarios.py`, `test_epic36_e2e.py` (`E2E-04`, `E2E-05`) | **PASSED** |
| `AC-04` | Independent Explore experiments under `tests/explore/`, no business code mutation, `EXECUTED` vs `FALSIFIED` vs `NOT_RUN` | `test_scenarios.py` (`test_explore_*`), `test_scenario_contracts.py`, `E2E-01`/`E2E-06` | **PASSED** |
| `AC-05` | Standalone Specify across `CREATE`/`REVISE`/`BASELINE`, multi-round review, zero Tasks/Implement dispatch | `test_scenarios.py` (`test_specify_*`), `E2E-01`/`E2E-02` | **PASSED** |
| `AC-06` | Deliver starts from approved contracts without Specify, scopes batches (`错题重练`), runs live UATs & Converge loop (`全对时隐藏入口`) | `test_scenarios.py` (`test_deliver_*`), `test_bundled_scenario_workflows.py`, `E2E-01` | **PASSED** |
| `AC-07` | Accept 3D triage without `tasks.md` lock-in, per-item authorization, `DIRECT_FIX` vs `USE_TASKS`, root + escape cause, reanalysis loop | `test_render.py`, `test_install.py`, `test_scenarios.py` (`test_accept_*`), `E2E-01` | **PASSED** |
| `AC-08` | Refactor explicit scope/4-type/target, dual baselines (`BEHAVIOR_BASELINE` + `REFACTOR_TARGET_CHECK`), cross-module `#35`, zero embedded Specify | `test_scenarios.py` (`test_refactor_*`), `test_scenario_contracts.py`, `E2E-01` | **PASSED** |
| `AC-09` | Engine checkpoints, no-progress & budget exhaustion halts, side-effect verification (`unknown` blocked) | `test_epic36_e2e.py` (`E2E-03`, `E2E-06`), `test_command_complete.py`, `test_command_next.py` | **PASSED** |
| `AC-10` | Multi-version coexistence (`v1` approved + `v2` draft) and 1-byte tamper invalidation | `test_scenario_contracts.py`, `test_epic36_e2e.py` (`E2E-05`) | **PASSED** |
| `AC-11` | Client-neutral Harness integration (`guard.py`, `verify.py`, `--gate-response`) and Wheel packaging | `test_core_wheel.py`, `test_verify.py`, `test_speckit_connection.py` | **PASSED (automated)**; live client **UNVERIFIED** (`E2E-07`) |
| `AC-12` | Architecture invariants (FileHelper boundaries, zero Skill coupling, `contract_check.py` ownership & schema checks) | `check_file_helper_migration.py`, `test_core_invariants.py`, `test_scenario_contracts.py` | **PASSED** |
| `AC-13` | Documentation synchronization, security lockfile audit, Markdown lint, and cross-platform release gate (`IMPL-08`) | `ruff`, `pip-audit`, `markdownlint-cli2`, `git diff --check`; `IMPL-08` Windows/macOS pending | **Linux/Py3.12 PASSED; `IMPL-08` UNVERIFIED** |

## Verified Reference Traceability Chain (`wrong-char-retry`)

Constructed on [`tests/fixtures/contracts/reference_product`](../../../tests/fixtures/contracts/reference_product) and verified via
`contract_check.py check-traceability` inside `test_e2e_01_hanzi_product_lifecycle`:

1. `wrong-char-retry@v1` (`SPEC`/`FR-001`, `FR-002`, `US1`, `SC-001`, prototype anchor `retry-entry`, expectation-only `UAT-001`, `UAT-002`)
2. Human `REVIEW_APPROVAL` (`DEC-001`) -> `DELIVERY_AUTHORIZATION` (`DEC-002`) -> task package `T001`
3. Product build `1.0.0` + `EVD-010` (`UAT_EXECUTION` `PASSED` without editing `v1/uat.md`)
4. Acceptance finding `F-001` (`DEFECT` / `REPRODUCED` / `FIX`) -> human `FIX_AUTHORIZATION` (`DEC-010`) -> build `1.0.1` + `EVD-020` (`REGRESSION_CHECK` `before_after` `FAILED -> PASSED`) -> `ACCEPTANCE_SIGNOFF` (`DEC-011` `ITEM` granularity)
5. Cross-component refactor `REF-001` (`RESPONSIBILITY_ALIGNMENT`, human `REFACTOR_AUTHORIZATION` `DEC-030`) -> `EVD-030` (`BEHAVIOR_BASELINE`) + `EVD-031` (`REFACTOR_TARGET_CHECK`) on build `refactor-after-1`

## How to Re-Run Automated Checks & Close Open `UNVERIFIED` Items

### 1. Automated Linux / Python 3.12 Suite & CI Checks

```bash
.venv/bin/python -m pytest -n auto tests -q
SPECKIT_TEST_WHEEL=1 .venv/bin/python -m pytest tests/contract/test_core_wheel.py -q
uvx ruff@0.15.0 check src tests scripts/python
.venv/bin/python .github/scripts/check_file_helper_migration.py --base main --head HEAD
uvx --from pip-audit==2.10.0 pip-audit --disable-pip --require-hashes -r .github/security-audit-requirements.txt --progress-spinner off
npx --yes markdownlint-cli2 "docs/**/*.md" "README.md" "README.zh-CN.md" "README.ja.md" "README.ko.md" "CODE_OF_CONDUCT.md" "CONTRIBUTING.md" "DEVELOPMENT.md" "SECURITY.md" "SUPPORT.md" "spec-driven.md" "workflows/*.md"
```

### 2. Remaining Verification Before Closing `#43` and `#36`

- **`IMPL-08` Cross-Platform Verification (`UNVERIFIED`)**: Run CI `test.yml` with
  `release_compatibility=true` and run local Windows 11 + macOS validation on the
  final candidate SHA across supported Python versions (`3.11`..`3.15`), recording
  OS, Python version, install/upgrade output, discovery, CLI `--json`, and checkpoint
  recovery evidence.
- **`E2E-07` Live Harness Verification (`UNVERIFIED`)**: Run live interactive sessions
  in supported Harness clients (`Codex CLI`, `Claude Code`, etc.) against a
  disposable copy of `tests/fixtures/contracts/reference_product` pinned to the
  final candidate SHA, verifying `sdd-init` (`verify.py` `HC-001..HC-010`),
  five-scenario discovery, gate pause/resume, and real `E2E-01`..`E2E-06` runs.
