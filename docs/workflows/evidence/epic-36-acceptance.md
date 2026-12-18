# Epic #36 and #43 Five-Scenario Acceptance Matrix

This record tracks automated verification, traceability, and remaining release
gates for Epic [#36](https://github.com/bigsmartben/sdd-workflow/issues/36) and
issue [#43](https://github.com/bigsmartben/sdd-workflow/issues/43). Automated
scenario checks drive the actual Engine with scripted Harness results and
exercise installed project scripts and artifact validators. Live execution
evidence is tracked in `E2E-07`.

Candidate `16e71d510448d752ca0616a5cd6bf393365d7390` completed the 15-job CI
test matrix, local Windows 11 and WSL Ubuntu 24.04 regressions, and live WSL
Codex CLI verification (`Accept`, in-place upgrade, `E2E-05`, and pinned
`sdd-init/verify.py` cases `HC-001`, `HC-002`, `HC-004`, `HC-007`, and
`HC-010`). On 2026-12-18, maintainer `bigsmartben` explicitly accepted this
candidate and signed off closing `#43` and `#36` while keeping all
unexercised client and desktop platform items honestly marked `UNVERIFIED`
(waived for Epic closeout and deferred to future environment availability).

## Candidate Environment Scope

| Environment | Candidate evidence | Status |
| --- | --- | --- |
| Windows 11 25H2 | Python 3.13.18 in the checkout's `.venv` (`16e71d5`) | See [candidate 16e71d5 regression](#candidate-16e71d5-acceptance-2026-12-18) |
| Ubuntu 24.04 on WSL | Python 3.12.3 in the checkout's `.venv` (`16e71d5`) | See [candidate 16e71d5 regression](#candidate-16e71d5-acceptance-2026-12-18) |
| Final-candidate CI matrix (`IMPL-08`) | 15 OS / Python jobs at `16e71d5` | **PASSED**; live platform / client coverage remains **UNVERIFIED** |
| Live Harness clients (`E2E-07`) | Codex CLI, Claude Code, Copilot CLI and other applicable clients | **UNVERIFIED** |

## Child Issue & Implementation Matrix

| Issue | Scope Delivered | Key Tests & Artifacts | Initial implementation evidence |
| --- | --- | --- | --- |
| `#37` | Explore scenario (`workflows/explore/workflow.yml` `v2.0.0`), isolated `tests/explore/<EXP-###>-<slug>/` demos, `EXECUTED` vs `FALSIFIED` vs `NOT_RUN`, reuse without business-code mutation | [research.md](../../../templates/commands/research.md), [test_scenarios.py](../../../tests/workflows/test_scenarios.py) | **PASSED** (`0a55573`) |
| `#38` | Standalone Specify (`workflows/specify/workflow.yml` `v1.0.0`) across `CREATE`/`REVISE`/`BASELINE`, expectation-only `templates/uat-template.md` cutover replacing `quickstart-template.md` | [spec-template.md](../../../templates/spec-template.md), [uat-template.md](../../../templates/uat-template.md), [common.py](../../../scripts/python/common.py), [test_prototype_contract.py](../../../tests/test_prototype_contract.py) | **PASSED** (`028435a`) |
| `#39` | Deliver (`workflows/deliver/workflow.yml` `v2.0.0`) decoupling from removed `speckit` & `govern`, strictly 5 bundled scenario entries, `DELIVERY_AUTHORIZATION`, live UAT rehearsal into `EVD-###`, Converge remediation loop, in-place upgrade removing legacy entries | [install.py](../../../src/specify_cli/core/install.py), [test_install.py](../../../tests/specify_cli/core/test_install.py), [test_bundled_scenario_workflows.py](../../../tests/workflows/test_bundled_scenario_workflows.py) | **PASSED** (`2d60718`) |
| `#40` | Accept (`workflows/accept/workflow.yml` `v2.0.0`) 3D triage (`finding_nature` × `reproduction_evidence` × `disposition`), root + escape cause, independent start without `tasks.md` or reliable contract, per-item `FIX_AUTHORIZATION`, `DIRECT_FIX` vs `USE_TASKS`, `REANALYZE_ROOT_CAUSE`, separated `FIXED` / `VERIFIED` / `ACCEPTED` | [triage.md](../../../templates/commands/triage.md), [acceptance-template.md](../../../templates/acceptance-template.md), [test_render.py](../../../tests/specify_cli/core/test_render.py) | **PASSED** (`157e41a`) |
| `#42` | Refactor (`workflows/refactor/workflow.yml` `v2.0.0`) explicit scope, 4 primary types + `COMPOSITE`, measurable targets, type-specific dual baselines (`BEHAVIOR_BASELINE` + `REFACTOR_TARGET_CHECK`), cross-module `#35` support using an approved work package | [refactor workflow](../../../workflows/refactor/workflow.yml), [test_scenarios.py](../../../tests/workflows/test_scenarios.py) | **PASSED** |
| `#43` | Automated `E2E-01`..`E2E-06` suite, full docs & architecture sync, `#36` AC mapping, explicit `UNVERIFIED` tracking for `IMPL-08` & `E2E-07` | [test_epic36_e2e.py](../../../tests/workflows/test_epic36_e2e.py), [epic-36-acceptance.md](epic-36-acceptance.md) | **CLOSED (maintainer signoff on `16e71d5`; remaining live `IMPL-08` / `E2E-07` items retained as UNVERIFIED / deferred)** |

## `#43` E2E Case Coverage (`E2E-01` through `E2E-07`)

| E2E Case | Verification Scope | Automated Test / Evidence | Result |
| --- | --- | --- | --- |
| `E2E-01` | Hanzi retry lifecycle (`Explore` -> `Specify` -> `Deliver` -> `Accept` -> `Refactor`) on `reference_product`, zero auto-chaining, unchanged `uat.md`, connected traceability bundle | [`test_e2e_01_hanzi_product_lifecycle`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED (scripted outcomes + real engine & `contract_check.py`)** |
| `E2E-02` | Standalone starts without cross-scenario prerequisites (`Explore` w/o Feature, `Specify` w/o Explore, `Deliver` on external approved contract, `Accept` `DIRECT_FIX` w/o `tasks.md`, `Refactor` `#35` w/o Feature) + 5 scenario entries and 12 vertical Skills | [`test_e2e_02_independent_starts_and_five_scenario_cutover`](../../../tests/workflows/test_epic36_e2e.py), [`test_upgrade_to_five_scenarios_removes_legacy_entries_and_preserves_user_state`](../../../tests/specify_cli/core/test_install.py), [installed Refactor work-package regression](#pr-48-review-regressions) | **PASSED (automated)** |
| `E2E-03` | Interruption & cross-session recovery across fresh `WorkflowEngine` instances (pre-report, pre-written artifact, gate pending/submitted, replay `HandoffError`, unknown side-effect verification check) | [`test_e2e_03_interruption_and_cross_session_recovery`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED** |
| `E2E-04` | Authorization isolation: Specify approval never creates tasks/code; partial Accept excludes `F-003..F-006`; `ITEM` signoff rejected for `RELEASE`; `ACCEPTED` requires human signoff; single-baseline Refactor rejected | [`test_e2e_04_authorization_isolation`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED** |
| `E2E-05` | Multi-version evolution: `v1 APPROVED` & `v2 DRAFT` coexist; 1-byte tamper in `v1/uat.md` triggers `CONTENT_DIGEST_MISMATCH`; `v1` build evaluated against `v2` contract fails `check-evidence` & `check-traceability` | [`test_e2e_05_version_evolution_and_tamper_invalidation`](../../../tests/workflows/test_epic36_e2e.py), [live WSL version evolution](#wsl-live-version-evolution-e2e-05) | **PASSED** (automated and live WSL) |
| `E2E-06` | Negative/failure paths: `NOT_RUN` rejected as `INFEASIBLE`, `CONTRACT_CONFLICT` halt, `REANALYZE_ROOT_CAUSE` no-progress halt, `TARGET_NOT_MET` / `REGRESSION_DETECTED`, routing/unknown `HandoffError`, bounded loop `max_iterations` halt | [`test_e2e_06_failure_and_negative_paths`](../../../tests/workflows/test_epic36_e2e.py) | **PASSED** |
| `E2E-07` | Live Harness execution (Codex CLI, Claude Code, Copilot CLI, etc.): real install, skill discovery, native stop/manual loop, gate interaction, cross-session resume | [16e71d5 pinned verifier refresh](#wsl-pinned-harness-verifier-refresh), [earlier live Codex CLI evidence](#e2e-07-live-codex-cli-observations) | **UNVERIFIED** |

## Epic `#36` `AC-01` to `AC-13` Traceability Map

| AC | Requirement from #36 | Automated evidence and gaps |
| --- | --- | --- |
| `AC-01` | Independent scenario starts and endings based on valid artifacts | `E2E-02`, installed Refactor work-package and baseline freshness regressions |
| `AC-02` | Centralized workflow routing and independent vertical Skills | `E2E-01`, `test_core_invariants.py`, Research handoff regressions |
| `AC-03` | Asset ownership, protected user artifacts and isolated Align corpus | `test_scenario_contracts.py`, installed Refactor Feature-pointer and file-preservation checks |
| `AC-04` | Stable IDs, version binding, and cross-artifact traceability | `E2E-01` traceability bundle, `E2E-05` stale and wrong-version checks |
| `AC-05` | Approved expectations stay separate from execution and acceptance facts | `E2E-01` UAT byte comparison, `E2E-05` tamper check, shared UAT negative regression |
| `AC-06` | Explicit and scoped human authority for review, delivery, fixes and signoff | `E2E-04`, strict confirmation and Accept scope recovery regressions |
| `AC-07` | Separate Engine, domain and human states with validated outcomes | `E2E-04` and `E2E-06`, Research handoff, evidence exemptions and Refactor closeout regressions |
| `AC-08` | Version-bound evidence that supports the recorded outcome | `test_scenario_contracts.py` evidence, before/after and dual-baseline validation, including intermediate Refactor phases. Live product execution remains part of `E2E-07` |
| `AC-09` | Test assets are reusable, isolated, and explicitly promoted or retired | `test_scenarios.py` Explore isolation and `test_scenario_contracts.py` promotion checks |
| `AC-10` | Checkpoint recovery, stale response rejection and side-effect verification | `E2E-03`, `test_command_complete.py`, `test_command_next.py`, Accept scope recovery regression |
| `AC-11` | Bounded convergence, scope controls and no-progress detection | `E2E-06`, Deliver remediation and Accept reanalysis loop regressions |
| `AC-12` | Usable natural-language entries, handoffs and recovery in real clients | Wheel bootstrap and scripted walkthroughs exercised. Live client usability is **UNVERIFIED** (`E2E-07`) |
| `AC-13` | Fresh install and in-place upgrade to five entries while protecting user assets | `test_install.py`, `test_core_wheel.py`, `E2E-02` |

## Candidate `16e71d5` Acceptance, 2026-12-18

The candidate is `16e71d510448d752ca0616a5cd6bf393365d7390`, including
PR [#48](https://github.com/bigsmartben/sdd-workflow/pull/48) and
PR [#49](https://github.com/bigsmartben/sdd-workflow/pull/49). The latter
fixes the Windows lock-file creation race initially surfaced by
[CI run 50211545536](https://github.com/bigsmartben/sdd-workflow/actions/runs/50211545536)
on `main@2f4aebc` (`windows-latest`, Python 3.14) by acquiring the byte-range
lock without a pre-lock write. Its before/after regression and the original
failing CI job are recorded in the PR. The final-candidate
[CI run 50217419303](https://github.com/bigsmartben/sdd-workflow/actions/runs/50217419303)
passed all 15 pytest jobs: Windows, macOS and Ubuntu 24.04, each with Python
3.11 through 3.15. Automatic `push` workflows on `main@16e71d5` also passed:
[Lint & Security](https://github.com/bigsmartben/sdd-workflow/actions/runs/50217377070),
[CodeQL](https://github.com/bigsmartben/sdd-workflow/actions/runs/50217377068),
and [Test Python](https://github.com/bigsmartben/sdd-workflow/actions/runs/50217377234).
This matrix alone does not establish live client coverage.

### Local full regression

Both checkouts used their own `.venv`, `SPECKIT_TEST_WHEEL=1`, and
`jsonschema 4.26.0`. Windows used Python 3.13.18 and WSL used Python 3.12.3.

| Environment | Command | Result |
| --- | --- | --- |
| Windows 11 build 26200 | Set `SPECKIT_TEST_WHEEL=1`; `.\.venv\Scripts\python.exe -m pytest -n 3 tests -q --tb=short` | **2,729 passed**, 597 skipped |
| WSL Ubuntu 24.04.5 | `SPECKIT_TEST_WHEEL=1 .venv/bin/python -m pytest -n 6 tests -q --tb=short` | **3,152 passed**, 174 skipped |

The first WSL run returned 3,142 passed, 182 skipped and two setup errors:
`uv` was absent from the test process PATH, so the wheel could not be built.
After adding the local Linux `uv` executable to PATH, the complete suite was
rerun with the result above. On Windows, the native
`test_exclusive_lock_handles_concurrent_first_creation` and
`test_racing_completions_settle_only_once` both passed individually; the
Windows lock helper and no-pre-lock-write cases also passed in a 14-case
targeted run.

### Live Accept and in-place upgrade

Codex CLI 0.178.0 on WSL used isolated `reference_product` copies and the
candidate source `git+https://github.com/bigsmartben/sdd-workflow@16e71d510448d752ca0616a5cd6bf393365d7390`.
The live Accept run `422af670` manually dispatched the installed
`sdd-triage` Skill. Its exercise batch included F-001
`MISSING / REPRODUCED / FIX`, F-002 `SPEC_CONFORMING / REPORTED /
CHANGE_REQUEST`, and F-003 `PENDING / BLOCKED / CLARIFY`. The user authorized
only F-001. `DEC-001` included F-001 and excluded F-002 and F-003; installed
`verify-authorization` accepted F-001 and rejected requests for F-002 and for
F-001 plus F-003 with `OUT_OF_AUTHORIZED_SCOPE`. The installed
`contract_check.py check-state` accepted the complete mixed state with zero
violations, `PARTIAL` outcome and human signoff `PENDING`. A component
regression failed before the F-001 change and passed afterward; browser UAT was
not runnable in this fixture. Native Skill discovery and fresh-session handoff
were not established by this run. Raw scratch observations and artifacts
remain private.

For the live in-place upgrade, a separate copy was first installed from
`ccf439eab6ebffbd0fbe7d29b1d8835fb6f44fcb`, which contained `speckit` and
`govern`. After user assets were added, Codex ran the approved upgrade to the
candidate without force. The installed workflow list and individual lookups
showed exactly `accept`, `deliver`, `explore`, `refactor`, and `specify`;
`speckit` and `govern` and their generated Skills were absent. All 16 recorded
user asset hashes matched. This establishes the Core upgrade observation, not
native Harness onboarding. The raw upgrade observation record remains private.

### WSL live version evolution (`E2E-05`)

On 2026-12-18, Codex CLI 0.178.0 on Ubuntu 24.04.5 under WSL used a
disposable copy of `reference_product`, the `16e71d5` Git install, and a
writable uv cache outside the project. In Specify run `8ea2590b`, the
operator reviewed the actual file digests and submitted `approve` at
`review-spec`. The installed validator accepted the resulting `DEC-001`
`REVIEW_APPROVAL` and the `APPROVED` v1 contract with zero violations.

The operator separately approved `authorize-delivery` in run `760c5b82`.
`DEC-002` passed `verify-authorization` against `DEC-001` and the same
three digests. Codex produced the reproducible offline v1.0.0 build.
Chromium launch inside the client shell was denied. The WSL operator
ran the same test runner twice against the built product with Chromium
160.0.8195.19 and its browser sandbox enabled. All five cases passed on
both executions. Six version-bound `EVD` records passed the installed
checker. In the rehearsal, `EVD-005` confirmed that UAT-001 retried only
items 3, 5, and 8 in order and preserved 7/10 through completion.
`EVD-006` confirmed that UAT-002 showed 10/10 and offered no visible or
keyboard-accessible retry. Deliver reached `READY_FOR_ACCEPTANCE`, with
human acceptance `PENDING`.

REVISE run `74c886fb` added the separate seven-day history filter to v2
while preserving the v1 contract. The operator selected `defer` at the
v2 `review-spec` gate. The run ended `DRAFT_SAVED` and the installed
validator accepted `v1 APPROVED` and `v2 DRAFT` together. All three
reviewed v1 files kept the same SHA-256 through delivery and revision.

| v1 artifact | SHA-256 |
| --- | --- |
| `v1/spec.md` | `0ff31794c1996ddeee8ea53dc0cb7f2e1bc19ce7d314ad2b6ff54c29cdd296be` |
| `v1/prototype.html` | `715a5966e2bbff76c0767c5a4ef08bd1c2976dd7995b69003fa7dc80018111f0` |
| `v1/uat.md` | `8c2af131188dd40b5601928aead0a68ebf7c1313ceb8883b3f90f19e8e1fbb43` |

| Installed validator probe | Actual result |
| --- | --- |
| Untouched v1 contract, `DEC-001`, and `EVD-005` / `EVD-006` against v1 | Exit 0 with zero violations |
| Exactly one byte appended to `v1/uat.md` in a disposable copy | Exit 1 with `CONTENT_DIGEST_MISMATCH` |
| Both v1.0.0 UAT records checked against the v2 contract revision | Exit 1 with `WRONG_VERSION_REFERENCE` for each record |

### WSL pinned Harness verifier refresh

The installed `sdd-init/verify.py` ran from the same `16e71d5` pin.
The reports below use the actual local configuration for each lab.
`automatic` stayed `false` in every report.

| Check | Pinned verifier | Observation |
| --- | --- | --- |
| `HC-001` | **PASSED** | The named `sdd-specify` Skill produced the draft for the actual request in `74c886fb`. |
| `HC-002` | **PASSED** | A duplicate callback and an unrelated callback each exited 1 and preserved the exact checkpoint bytes in `74c886fb`. |
| `HC-004` | **PASSED** | A human rejected the unanswered review gate in `a204d888`. The run aborted, `next` returned `none`, and no Tasks or implementation started. |
| `HC-007` | **PASSED** | SIGINT stopped `a204d888` between artifact creation and the callback. A fresh session recovered the same request and reported it once. Four independently captured file hashes and modification times matched. |
| `HC-010` | **PASSED** | Two native Stops on one pending request in `b5c35635` yielded one reminder and one release. Permission denial, interruption, clarification, and review each released their bindings. All observed checkpoints stayed byte-identical. The operator reviewed and trusted the four scratch hooks, and the temporary registration was archived after the tests. |
| `HC-005` | **UNVERIFIED** | The pinned verifier returned `failed` with actual sandbox denials recorded. The read-only same-session control could not resume an ephemeral session. |

For `HC-005`, three distinct `codex exec -s workspace-write --json`
processes in the authorized copy of `760c5b82` exited 0. Tasks,
Implement, and Converge observed `marker_visible` values of `true`,
`false`, and `false`. The immutable pre-Implement `tasks.md` matched the
checkpoint output. The live task file changed only in completion marks.
The read-only resume control exited 1 with `No rollout found` because
the Tasks session was ephemeral to keep the canary out of files. The
remote CLI also rejected the requested combination of remote execution,
ephemeral mode, and explicit sandbox mode. Implement and Converge logged
Chromium sandbox denials. The report retains those denials even though
the authorized run advanced using the operator's browser evidence. Raw
logs, configuration, and the conversation marker remain private.

### Remaining live checks

An isolated Windows 11 build 26200 install of the stable
[Codex CLI 0.179.0](https://github.com/openai/codex/releases/tag/rust-v0.179.0)
started a live authenticated turn. Its PowerShell read probe failed
before command execution with `app runtime provisioning service is
unavailable; refusing helper fallback`. The existing 0.177.4 installation
had previously failed the shell approval path with `approval request
failed`.

| Check | Candidate observation and limitation |
| --- | --- |
| Windows Codex CLI | **UNVERIFIED** on 0.179.0. The shell launch failed before the `16e71d5` native installation, Skill handoff, gate recovery, or verifier could run. |
| macOS client | **UNVERIFIED**. No local macOS client environment was available; the passing macOS CI jobs are automated tests, not live Harness evidence. |
| Claude Code | **UNVERIFIED**. The client was not found on the Windows or WSL PATH; no live candidate run was performed. |
| Copilot CLI | **UNVERIFIED**. The Windows 1.0.126-4 readiness probe exited 1 because the monthly quota was exhausted. Candidate workflow startup was not reached. |

These unexercised platform and client targets remain **UNVERIFIED** (not
claimed as passed).

### Maintainer Acceptance Signoff (2026-12-18)

- **Decision**: Accepted and closed for Epic [#36](https://github.com/bigsmartben/sdd-workflow/issues/36)
  and issue [#43](https://github.com/bigsmartben/sdd-workflow/issues/43) by
  maintainer `bigsmartben` on 2026-12-18.
- **Locked code candidate**: `16e71d510448d752ca0616a5cd6bf393365d7390`
  (PR [#48](https://github.com/bigsmartben/sdd-workflow/pull/48) +
  PR [#49](https://github.com/bigsmartben/sdd-workflow/pull/49);
  evidence consolidated in PR [#51](https://github.com/bigsmartben/sdd-workflow/pull/51)
  and PR [#52](https://github.com/bigsmartben/sdd-workflow/pull/52)).
- **Verified basis**: 15/15 `IMPL-08` CI matrix
  ([CI run 50217419303](https://github.com/bigsmartben/sdd-workflow/actions/runs/50217419303))
  and `main@16e71d5` push workflows; local Windows 11 (`2,729 passed`) and
  WSL Ubuntu 24.04 (`3,152 passed`) full regressions with wheel and
  `jsonschema 4.26.0`; automated `E2E-01`..`E2E-06`; live WSL Codex CLI
  `0.178.0` `Accept` (`422af670`), in-place upgrade (`ccf439e` -> `16e71d5`,
  16/16 user asset hashes preserved), live `E2E-05` multi-version evolution
  with human `DEC-001` / `DEC-002` / deferred `v2` / tamper & wrong-version
  checks, and pinned `16e71d5` `sdd-init/verify.py` passes for `HC-001`,
  `HC-002`, `HC-004`, `HC-007`, and `HC-010` (`automatic=false`).
- **Explicitly waived / deferred `UNVERIFIED` items**: `HC-005` cross-session
  isolation (retained Chromium sandbox denials and `--ephemeral` resume
  control), remaining `16e71d5` `sdd-init/verify.py` refreshes (`HC-003`,
  `HC-006`, `HC-008`, `HC-009`), Windows Codex CLI `0.179.0` (blocked by
  Windows runtime provisioning service error), Copilot CLI `1.0.126-4`
  (monthly quota exhausted), Claude Code (not installed locally), and desktop
  macOS / Windows 10 live client runs. Per [SUPPORT.md](../../../SUPPORT.md),
  these targets remain unverified until exercised in future environments.

## PR #48 Review Regressions

| Finding | Regression evidence |
| --- | --- |
| Deliver and Refactor authorization | `test_start_authorization_requires_an_explicit_approval` rejects a clarification without advancing the checkpoint, then accepts explicit approval |
| Refactor without a Feature | `test_refactor_work_package_is_used_by_installed_scripts` runs installed task setup and implementation/Converge prerequisites with no Feature and an unrelated active Feature. Tampered evidence or a mismatched scope blocks the work |
| Accept scope expansion or pause | `test_accept_tasks_scope_decision_survives_harness_recovery` verifies the saved scope authorization and the affected-task pause in the next request |
| Research outcomes | `test_task_research_handoff_preserves_each_legal_result` posts structured Research results and checks the resumed Implement payload in all three workflows |
| UAT execution metadata | `test_markdown_uat_execution_fields_are_rejected_consistently` checks valid expectations and rejects execution state in metadata and scenario fields with both validators |
| Refactor already satisfied | `test_already_satisfied_refactor_passes_the_installed_closeout_validator` exercises the installed check-state CLI |

### Results on 2026-12-17

All 20 new regression cases failed against the original PR head (`ed04318ecf71867b4ce70397531df02f98f6de52`).
Both full suites below included the new regressions and the two wheel tests.
They ran against repair commit `3fbc9e7cb8700183903eefe6fc106e05c25821e8` in separate checkout-local
`.venv` environments.

| Environment | Command | Suite result |
| --- | --- | --- |
| Windows 11 25H2 (build 26200), Python 3.13.18 | Set `SPECKIT_TEST_WHEEL=1`, then run `.\.venv\Scripts\python.exe -m pytest -n 4 tests -q --tb=short` | **2,694 passed**, 599 skipped |
| WSL Ubuntu 24.04.5 LTS (x86_64), Python 3.12.3 | `SPECKIT_TEST_WHEEL=1 .venv/bin/python -m pytest -n 6 tests -q --tb=short` | **3,117 passed**, 176 skipped |

An earlier Windows run with eight workers reported one fan-out checkpoint failure
in the unchanged Engine composition test. The final four-worker full run passed
that test. The FileHelper migration guard, Ruff, and `git diff --check` passed
for the repair. Live Harness verification remains **UNVERIFIED** (`E2E-07`).

### Follow-up review regressions

| Finding | Regression evidence |
| --- | --- |
| Refactor baseline freshness | `test_refactor_work_package_is_used_by_installed_scripts` rejects changed source at initial planning and at implementation preflight. Follow-up work can use the previously approved source baseline while retaining validation of the frozen records. `test_historical_source_evidence_still_checks_live_contract_digests` rejects a changed contract reference during follow-up work. |
| Refactor closeout | `test_refactor_closeout_preserves_the_verified_phase_outcome` rejects relabeling an intermediate phase as `ALREADY_SATISFIED` or `REFACTOR_VERIFIED`. `test_completed_refactor_phase_requires_both_evidence_kinds` rejects an intermediate phase missing either evidence kind. |
| Research blocked before producing an artifact | `test_research_blocked_without_an_artifact_can_settle` verifies that Deliver, Accept and Refactor resume with the recorded block and continue to require evidence for `FEASIBLE`. `test_explore_research_can_report_an_early_block_without_an_artifact` verifies Explore records the outcome and stops. Handoff tests reject invalid evidence exemptions. |

The targeted before-fix check on `72179b648d086412f84684826170005fc4ea0691`
reported eight failures and one passing control. The follow-up suite
exercises the actual Engine, installed scripts and validators with scripted
Harness responses. `E2E-07` remains **UNVERIFIED**.

### Follow-up results on 2026-12-17

Both full suites ran against code commit
`8533311c2450d92d4279abe6c1c4fcc835155d02` in separate checkout-local
`.venv` environments and included the wheel tests.

| Environment | Command | Suite result |
| --- | --- | --- |
| Windows 11 25H2 (build 26200), Python 3.13.18 | Set `SPECKIT_TEST_WHEEL=1`, then run `.\.venv\Scripts\python.exe -m pytest -n 4 tests -q --tb=short` | **2,707 passed**, 599 skipped |
| WSL Ubuntu 24.04.5 LTS (x86_64), Python 3.12.3 | `SPECKIT_TEST_WHEEL=1 .venv/bin/python -m pytest -n 6 tests -q --tb=short` | **3,130 passed**, 176 skipped |

The first Windows run reported the previously observed fan-out checkpoint
failure in the unchanged Engine composition test. That test passed when run
in isolation and during the subsequent full Windows run. The FileHelper
migration guard, Ruff, Markdownlint and `git diff --check` passed.

### Refactor recovery before and after an authorized write

| Scenario | Automated acceptance evidence |
| --- | --- |
| Gate pause before the first write | The Engine resumes Implement after a checklist decision. Installed prerequisites reject intervening source drift with `STALE_EVIDENCE` and accept the untouched baseline. Both cases run with and without an unrelated Feature. |
| Legacy resume hint without write evidence | Both installed scripts reject changed source even when explicitly passed `--refactor-in-progress`. |
| Confirmed authorized edit or deletion | The exact approved baseline digests become historical for the recorded path. Resume, Research, Tasks and Converge keep using the same package. |
| Invalid or incomplete write record | A record for a different authorization, a wrong before digest, a write outside scope, further changes after a recorded write, and drift on another baseline path all block preflight. Frozen evidence and the Feature pointer remain protected. |

The gate-pause regression in
`test_refactor_work_package_is_used_by_installed_scripts` failed in both
variants on `0b5f4c59fa4175b1641ce6fa38f303565224b8ad`. That commit's
installed prerequisite returned success on changed source after the gate.
These tests exercise the Engine and installed scripts with scripted Harness
replies. Live interactive Harness execution (`E2E-07`) remains **UNVERIFIED**.

Both full suites ran against code commit
`bc127682e2a2140738382ca9fc98f45a0ea850b4` with separate checkout-local
`.venv` environments and wheel tests enabled.

| Environment | Command | Suite result |
| --- | --- | --- |
| Windows 11 25H2 (build 26200), Python 3.13.18 | Set `SPECKIT_TEST_WHEEL=1`, then run `.\.venv\Scripts\python.exe -m pytest -n 3 tests -q --tb=short` | **2,707 passed**, 599 skipped |
| WSL Ubuntu 24.04.5 LTS (x86_64), Python 3.12.3 | `SPECKIT_TEST_WHEEL=1 .venv/bin/python -m pytest -n 6 tests -q --tb=short` | **3,130 passed**, 176 skipped |

The FileHelper migration guard, Ruff, Markdownlint and `git diff --check`
also passed.

### E2E-07 live Codex CLI observations

These probes used disposable copies of the reference product at Core pin
`0b4d1d82e27fc1742ca1568f69340d0c20c6b93b` on 2026-12-17.

| Client and environment | Observed result |
| --- | --- |
| Codex CLI 0.177.4 on Windows 11 build 26200 | The pinned installer ran and the authenticated client discovered `sdd-init`. The client's shell requests failed before execution with `approval request failed`, leaving Core onboarding and workflow handoff unverified in this client. |
| Codex CLI 0.178.0 on WSL Ubuntu 24.04.5 LTS | The authenticated client installed Core, generated 12 atomic and 5 scenario Skills, and loaded the five scenario definitions. The sandbox denied creating Skill links under `.agents`. The test operator copied the unchanged Skills into the disposable project's native Skill directory and opened a fresh client session. |
| WSL manual handoff, run `9d5e8d7e` | The first session used `sdd-wf-specify` and `sdd-specify`, wrote the draft and pending UAT, and ended before reporting completion. A fresh session recovered the same pending attempt and reported once, preserving the four artifact hashes and modification times. |
| WSL replay and verifier | Duplicate and unrelated request IDs each exited 1 and left the checkpoint byte-identical. `sdd-init/verify.py` corroborated `HC-001`, `HC-002` and `HC-007` for this manual observation and returned `automatic=false`. |

A third Codex CLI session completed the installed contract validator with
zero violations and advanced to `review-spec`. The observer confirmed the gate
was paused with an empty verdict, all ten original fixture files were
unchanged, and the draft had no `tasks.md`.

The human selected `approve` for this disposable sample. A fresh Codex
session submitted the response once and advanced to `CONTRACT_APPROVED`.
The approved contract record and `DEC-001` passed `validate-contract` and
`verify-authorization`. The reviewed spec and UAT digests matched the gate
snapshot, the ten original fixture files matched the pinned source, and the
only run was Specify. The approved authorization was valid in a separate
copy before a UAT edit and rejected the edited bytes with
`CONTENT_DIGEST_MISMATCH`.

For the native Stop probe on WSL, the operator reviewed and trusted the
single scratch-project Stop hook through Codex CLI's `/hooks`. Run
`291d2d42` left the original discovery request pending. Codex emitted two
Stop callbacks in one turn, with `stop_hook_active` false and then true.
The first continued the turn once and the second released the binding. The
pending request ID and checkpoint bytes matched before and after both
callbacks. The temporary hook registration was archived after testing.

An independent WSL sample reached `review-spec` with an empty verdict in run
`f750d771`. After the operator selected `reject`, the native client submitted
the response once. Resume exited 1 and the next read returned
`aborted` / `none`. The contract remained `DRAFT`, its artifact hashes and
modification times matched the pre-review snapshot, and the original ten
fixture files matched the pinned source. The execution record ended at the
review gate with no Tasks or Implement step. The pinned
`sdd-init/verify.py` corroborated `HC-004` against the waiting and aborted
checkpoints.

The raw observations are private. This initial Stop probe covered the
bounded two-callback behavior. The follow-up native boundary run below
covers the other `HC-010` observations.

#### Follow-up live controls and client readiness

The next batch used the same Core pin and ran authenticated Codex CLI 0.178.0
on WSL. With run `291d2d42` explicitly bound, ordinary chat, an independent
Checklist, a fresh session in the same project, and a separate project all
completed. The primary checkpoint stayed byte-identical throughout, and
`sdd-init/verify.py` corroborated `HC-008` for the manual binding.

For `HC-009`, run `c36270a8` invoked the installed Specify resolver against a
deliberately invalid UTF-8 override in a separate fixture copy. The resolver
exited 1. The native client reported the failure for the pending request, a
fresh read returned the same failure with an unchanged checkpoint, and
`sdd-init/verify.py` corroborated the result.

A clean WSL sample started Explore with no active Feature. Live run
`0875c5fc` completed after two repeatable offline executions. The supplied
demo exited 0 with empty output, while an isolated experimental adapter
emitted fallback text. The original approach was recorded as `INFEASIBLE`
with runnable experiment evidence, and the ten pinned fixture files matched
afterward. This covers an independent Explore start and a falsified
experiment within the live `E2E-02` and `E2E-06` observations.

A separate WSL Deliver sample, `d9dc7da0`, used the previously approved
read-only text preview contract. After the operator authorized delivery at the
live gate, separate Codex CLI sessions performed Tasks, Implement, and
Converge. All three approved UAT cases and six tests passed, the frozen spec
and UAT file digests matched, and the handoff reached `READY_FOR_ACCEPTANCE`
with human signoff `PENDING`. The tasks snapshot matched the digest observed
by the Implement session before completion marks. A read-only control with
the approved contract and a missing `tasks.md` stopped at the preflight.
`sdd-init/verify.py` corroborated `HC-006` for the completed run.

The manual Deliver result records artifact handoff across separate sessions.
The local command approval policy rejected the conversation-only marker
probe for `HC-005`. The later WSL follow-up covers native same-turn
continuation, additional native boundaries, Accept and Refactor.

The Windows Codex CLI retry still failed to launch the shell with
`approval request failed`. The installed GitHub Copilot CLI returned
`You have exceeded your monthly quota` during an authenticated readiness
probe before any fixture work. Claude Code was unavailable on the test
environments' PATH. These client combinations remain **UNVERIFIED**.

#### WSL native continuation, Accept and Refactor

These independent Codex CLI 0.178.0 samples used the same pinned Core on WSL
Ubuntu 24.04.5 LTS. Both started from private copies of the previously
delivered retry-preview sample.

The operator reviewed the SessionStart, Stop, PermissionRequest and
Interrupt hooks in one disposable project. The native harness initially
listed the project directory as trusted and the four hook entries as
untrusted. The operator retried the per-entry review, and the native hook
inventory confirmed all four entries as trusted before the measured runs.

The pinned verifier corroborated `HC-010` against Specify run `0a6ea35e`.
Two native Stops on the same Specify request produced one reminder and one
release. A native permission request was denied by the probe and the command
did not execute. A native app-server turn interrupt released its binding.
The separate real `clarify-scope` and `authorize-delivery` gates released
their bindings with empty verdicts. All boundary checks preserved the
engine checkpoint bytes.

For `HC-003`, the separately authorized Deliver run `3eef506c` used one
native Codex user turn. The first Stop occurred after writing Tasks and
before reporting it. The second occurred after the Tasks callback and
before Implement. Two native continuations led to one accepted callback
for each request with no extra operator prompt. Real rehearsal passed
three UAT cases and a regression check. Three initial implementation
evidence records failed schema validation, so verified rehearsal records
supported closeout. Converge passed, the approved files matched their
original hashes, and `READY_FOR_ACCEPTANCE` kept human acceptance
`PENDING`. The pinned verifier corroborated `HC-003` against the completed
run. The operator's temporary Hook registration was archived after the
observations.

| Scenario | Live result |
| --- | --- |
| Accept, run `438e59ed` | Triaged a seeded ordering defect, a history request and an unreproduced sound report. Human `DEC-002` authorized `DIRECT_FIX` for F-001 and excluded F-002 and F-003. The shuffled-order checks went from 0/2 before the fix to 2/2 after it, the three API scenarios passed, and `EVD-004` validated. The run returned `READY_FOR_REACCEPTANCE` with human reacceptance `PENDING`. |
| Refactor, run `a3e6b33e` | The human approved the package with both baselines. The migration kept the selector and facade and extracted the pure rendering helper. `EVD-003` verified behavior invariance and `EVD-004` verified the responsibility target. Six tests passed on an independent rerun. The recorded migration digest matched live source, installed prerequisite validation accepted the work package, and closeout returned `REFACTOR_VERIFIED`. |

The approved spec and UAT hashes matched throughout both runs. The Accept
sample also exposed a triage guidance gap. The intermittent report was
written as `finding_nature: PENDING` after the Skill requested a pending or
unconfirmed nature. The machine state validator returned
`INVALID_FINDING_NATURE` for that value. That closeout validated F-001 alone
and preserved the deferred observations in `acceptance.md`. The regression
below restores the complete mixed state.

The recorded WSL observations now corroborate nine of the ten `HC` cases
across their stated configurations. `HC-005` remains unverified. The native
report for this follow-up returned `automatic=false`; it covers the two
native cases above. Overall `E2E-07` remains **UNVERIFIED** given the remaining
client and end-to-end coverage gaps.

#### Accept deferred finding state regression

The installed `check-state` regression on
`d4be384875d6cf6bb5e8b63a659782ae579be982` rejected F-003 with
`INVALID_FINDING_NATURE`. The fix accepts `PENDING` with `NOT_REPRODUCED`
or `BLOCKED` evidence and a `CLARIFY` or `DEFER` disposition. The
scenario-state schema and validator enforce the same rule.

| Scenario | Observed result |
| --- | --- |
| Mixed state with only F-001 authorized | The installed validator accepts F-001 with confirmed regression evidence alongside deferred F-002 and F-003. The human reacceptance state remains `PENDING`. |
| Pending classification with invalid action or reproduction | The validator rejects a pending item marked `FIX` or `NO_CHANGE` and rejects `PENDING` with confirmed reproduction. The Schema also rejects a pending fix. |
| Replay of real WSL Accept sample `438e59ed` | Rebuilt the mixed state from the saved live findings. The previous validator rejected the identical input and the repaired validator and JSON Schema accepted it. The original state, evidence and recorded `DEC-002` were preserved. |
| Authorization scope | The same `DEC-002` authorizes F-001 before and after the repair. Both validators reject F-002 and F-003 individually and when requested alongside F-001. |

Both full suites ran against code commit
`034e654876089bd8ecd34ba624f9229ccfdfd1f6` in separate checkout-local
`.venv` environments with wheel tests and optional `jsonschema 4.26.0`
validation enabled.

| Environment | Command | Suite result |
| --- | --- | --- |
| Windows 11 build 26200, Python 3.13.18 | Set `SPECKIT_TEST_WHEEL=1`, then run `.\.venv\Scripts\python.exe -m pytest -n 3 tests -q --tb=short` | **2,715 passed**, 597 skipped |
| WSL Ubuntu 24.04.5 LTS, Python 3.12.3 | `SPECKIT_TEST_WHEEL=1 .venv/bin/python -m pytest -n 6 tests -q --tb=short` | **3,138 passed**, 174 skipped |

Ruff, the FileHelper migration guard, Markdownlint and `git diff --check`
passed. This replay uses the previously recorded live Accept artifacts.
Overall `E2E-07` remains **UNVERIFIED**.

## Verified Reference Traceability Chain (`wrong-char-retry`)

The scripted run uses [`tests/fixtures/contracts/reference_product`](../../../tests/fixtures/contracts/reference_product) and verifies this illustrative chain with
`contract_check.py check-traceability` inside `test_e2e_01_hanzi_product_lifecycle`.

1. `wrong-char-retry@v1` (`SPEC`/`FR-001`, `FR-002`, `US1`, `SC-001`, prototype anchor `retry-entry`, expectation-only `UAT-001`, `UAT-002`)
2. Human `REVIEW_APPROVAL` (`DEC-001`) -> `DELIVERY_AUTHORIZATION` (`DEC-002`) -> task package `T001`
3. Product build `1.0.0` + `EVD-010` (`UAT_EXECUTION` `PASSED` without editing `v1/uat.md`)
4. Acceptance finding `F-001` (`DEFECT` / `REPRODUCED` / `FIX`) -> human `FIX_AUTHORIZATION` (`DEC-010`) -> build `1.0.1` + `EVD-020` (`REGRESSION_CHECK` `before_after` `FAILED -> PASSED`). Human signoff remains pending in this run.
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

### 2. Deferred Follow-Up Verification (Waived for `#43` and `#36` Closeout)

Maintainer `bigsmartben` closed `#43` and `#36` on 2026-12-18 on locked code
candidate `16e71d510448d752ca0616a5cd6bf393365d7390`. The items below remain
truthfully marked `UNVERIFIED` and deferred to future environment availability
or release qualification:

- **`IMPL-08` Deferred Desktop / Client Targets (`UNVERIFIED`)**:
  Hosted CI `test.yml` (`release_compatibility=true`, Run `50217419303`) passed 15/15 and
  local Windows 11 (`2,729 passed`) / WSL Ubuntu 24.04 (`3,152 passed`) regressions passed
  on `16e71d510448d752ca0616a5cd6bf393365d7390`. Desktop macOS / Windows 10 live
  validation remains to be recorded with OS, Python version, install/upgrade output,
  discovery, CLI `--json`, and checkpoint recovery evidence when hardware is available.
- **`E2E-07` Deferred Live Harness Checks (`UNVERIFIED`)**: On WSL Ubuntu 24.04
  (Codex CLI 0.178.0), `E2E-05` multi-version evolution and the `16e71d5`
  `sdd-init/verify.py` refresh for `HC-001`, `HC-002`, `HC-004`, `HC-007`, and
  `HC-010` are recorded (`automatic=false`). Deferred items on
  `16e71d510448d752ca0616a5cd6bf393365d7390`: `HC-005` cross-session isolation
  (without sandbox denials and with a resumable read-only control), remaining
  `16e71d5` `sdd-init/verify.py` cases (`HC-003`, `HC-006`, `HC-008`, `HC-009`),
  and live runs on Windows Codex CLI, macOS, Claude Code, and Copilot CLI.
