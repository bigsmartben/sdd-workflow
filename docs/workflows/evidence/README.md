# Workflow acceptance record

## Issue #97 SSOT JSON, 5-Role / 9-Command & Engine-Native Persistence Cutover

Implementation baseline: `main @ 3e82931` (merged as `d7f0209` via PR #99) with
live-acceptance follow-up fixes on branch `fix/live-codex-acceptance-friction`
(`data_contract_version: 3`, `checkpoint_schema: 4`, sole `contracts/roles.json`
v2.0, 5 native Roles, 9 Commands, 5 on-demand `implement` guides, zero
`shell`/`prompt` steps in `workflows/sdd/workflow.yml`, and Engine-native atomic
persistence via `FileHelper`).

### Live Native Codex CLI Acceptance (Windows 11, Local Built Wheel, Disposable Git Repos)

Executed on Windows 11 (`Python 3.14.5`, PowerShell 5.1) on 2026-12-26 using
`codex-cli 0.180.0` (`gpt-6-luna` for `sdd-analyst` / `sdd-planner`,
`gpt-6.1-terra` for `sdd-architect` / `sdd-implementer` / `sdd-qa`,
`effort=medium`), with OS `-s read-only` sandboxing and separate threads for
`sdd-qa`. Disposable Git repositories and built wheels were kept strictly
outside this checkout and removed after verification; no raw local paths,
transcripts, or credentials are committed.

| Suite & Scenario | Run ID(s) | Turns / Threads | Input / Cached (Hit %) / Output Tokens | Verified Outcome & Observed Boundaries |
| --- | --- | --- | --- | --- |
| **Suite C: Real `v0.3.0` (`f0a00d5`) -> Issue #97 Upgrade Preflight & 5-Role Retirement** | `legacy-v3` | N/A (CLI / Wheel) | N/A | Unfinished `checkpoint_schema: 3` run blocked `sdd core install` (`UNFINISHED_LEGACY_RUN`, rc=1) and `sdd workflow resume` left files byte-identical. Post-close upgrade preserved historical `specs/001-hist/spec.md` and completed `done-v3/state.json` byte-identically; `adapt_roles.py apply --harness codex` retired `sdd-cleanup.toml` to 5 native Roles, synced `sdd-workflow/SKILL.md`, and preserved user-modified `.codex/skills/sdd-tasks/SKILL.md` as an explicit conflict. |
| **Suite B-1: Read-Only `AUDIT`** (`src/limiter.py` off-by-one defect) | `e282664e` | `2` / `2` | `207,767` / `159,132` (`76.6%`) / `2,871` | `sdd-analyst` (`CLASSIFY`) routed `AUDIT`; isolated `-s read-only` `sdd-qa` organically reproduced `RateLimiter(2)` admitting 3 calls and honestly returned `BLOCKED` (no contract); `0` human gates; all watched files 100% byte-identical. |
| **Suite B-2: Standalone `BUG` End-to-End** (`src/limiter.py` fix + regression tests) | `eed0491e` (incl. cross-process resume) | `13` / `13` | `3,198,641` / `2,887,199` (`90.3%`) / `37,248` | Completed `classify-goal -> bug-triage -> qa-bug-review (2 rounds) -> Gate review-bug-triage (DEC-001.json) -> tasks -> qa-task-review (PASS) -> implement (guides/bugfix.md only; BEFORE_FIX EVD-002 FAILED -> AFTER_FIX EVD-003 PASSED) -> converge (CONVERGED, EVD-004)` -> Engine-persisted `evidence/state/bug-exit.json` (`VERIFIED`). Real `pytest` passed `5/5`; `.sdd/feature.json`, `deliver-exit.json`, and `.md` data files absent (8/8 JSON artifacts). |
| **Suite A-1: Feature `SPECIFY` + 3 Human Gates** (non-UI CLI `status --json`) | `49c8b5e5` | `9` / `9` | `1,897,149` / `1,662,181` (`87.6%`) / `31,047` | Completed Stages 01–04 with 2 QA repair cycles (`review-cycle:qa-spec-review:2 PASS`) and all 3 independent human gates (`DEC-001` `REQUIREMENT_CONFIRMATION`, `DEC-002` `REVIEW_APPROVAL` freezing `specs/001-svc-cli-status/contract.json` to `APPROVED`, `DEC-003` `DELIVERY_AUTHORIZATION` with canonical `scope: ["ALL"]`). Zero HTML prototype and zero `.md` data files. |
| **Suite A-2: Feature `DELIVER` Re-Entry (Stages 05–07)** (on frozen `49c8b5e5` artifacts) | `6f472cff` (incl. resume) | `12` / `12` | `4,615,474` / `4,284,387` (`92.8%`) / `47,617` | `verify-deliver-auth` verified `DEC-003.json` (`AUTHORIZED`, zero extra gates) -> autonomous Stage 05 planning/QA loop -> `implement` (`guides/feature.md`) -> `converge` (`DELIVERABLE_READY`) -> Engine-persisted `evidence/state/deliver-exit.json` (`READY_FOR_ACCEPTANCE`, `evidence_records: ['EVD-002', 'EVD-001']`). Live CLI verified (`--version` rc=0, `status --json` rc=0, `--fail-check` rc=2); real `pytest` passed `10/10`. |
| **Suite A-3: Stage 08 `ACCEPT` Release Signoff** (on delivered `6f472cff` build) | `51a0a320` | `1` / `1` | `156,129` / `132,355` (`84.8%`) / `1,762` | `classify-goal` routed `ACCEPT` -> `validate-accept-entry` -> Gate `collect-uat-feedback (pass-batch)` persisted `specs/001-svc-cli-status/acceptance.json` (`UAT-001..004 FEEDBACK_PASSED`) -> Gate `confirm-signoff (signoff-release)` persisted `decisions/DEC-004.json` (`ACCEPTANCE_SIGNOFF`, `RELEASE`) and `evidence/state/accept-exit.json` (`ACCEPTED`, `RELEASE`). |

**Live-Discovered Production Defects Fixed & Regressed (`fix/live-codex-acceptance-friction`)**:

- Added `--pre-authorization`, `--authorization PATH`, and `--no-persist` (plus `sys.dont_write_bytecode = True`) to `scripts/python/check_prerequisites.py`, `setup_tasks.py`, and `common.py:resolve_work_package_context`; ignored `__pycache__/` and `*.py[cod]` in `.sdd/.gitignore` so read-only `sdd-qa` never fails on pre-gate packages, `.sdd/feature.json` writes, or bytecode cache drift.
- Added read-only `scope_snapshot` validate check and updated `workflows/sdd/workflow.yml` to skip `review-cycle` when `specify == 'BLOCKED'`, forward `scope_snapshot_digest`, `effective_context`, `prior_qa_coverage_gaps`, `qa_findings`, `stage05_violations`, `package_path`, and `authorization_path`, include `findings`/`contract_digest` in `review-cycle` `progress_key`, and persist canonical `included: ["ALL"], excluded: []` on full Gate 2/3 approvals (with canonical-ID inheritance guard in `src/sdd_workflow/core/data_contracts.py`) so Stage 05 (`UNAUTHORIZED_VERIFICATION_SOURCE`) and Stage 08 (`signoff-release`) never break on Stage 01 prose summaries.
- Updated `scripts/python/contract_check.py` and `data_contracts.py` to tolerate explicitly paired `BEFORE_FIX` `FAILED` `REGRESSION_CHECK` evidence bound via `actual_result.before_after.before_evidence_ref`, merge `converge` and `deliverable` evidence on Engine exit persistence, normalize `work_kind` aliases (`BUG`/`BUGFIX`/`FEATURE`/`SPECIFY`/`RESEARCH`), tolerate unwritten `tasks_path` on non-ready `tasks` exit outcomes in `evaluate_cycle_state`, and list allowed `tasks.json` patch operations in `FIELD_OWNERSHIP_VIOLATION` errors.
- Aligned `templates/spec-template.json` (`OBL-001.status: "UNCONDITIONAL"`), `skills/sdd-init/SKILL.md`, and command templates (`specify.md`, `analyze.md`, `bug.md`, `tasks.md`, `implement.md`, `converge.md`, `guides/bugfix.md`) for greenfield empty `boundaries: []`, in-place `FEATURE_DIR` authoring, `delivery_obligations[].kind` enum, `HUMAN` vs objective verification layers, `INTEGRATION` `depends[]`, `$defs.testReport` object format, and `verify-authorization --prerequisite` flags.

Historical records below (`Issue #91`, `Issue #84`, `Epic #36`, and pre-`#36`
archive) reflect their original pins and prior `checkpoint_schema: 3` / 6-Role
architecture and are retained strictly as historical evidence.

Historical Windows runs used Windows 10.0.26200, PowerShell 7.7.0, and
Python 3.13.18 on 2026-12-16. The native Codex runs below used Ubuntu in WSL.
Each row describes a specific build and project. No report here authorizes
automatic continuation on another installation. Raw transcripts, trust
settings, local paths and conversation markers remain outside Git.

See [archived Epic #36 / #43 five-scenario acceptance record](archive/epic-36-acceptance.md)
for the historical five-scenario cutover, `AC-01`..`AC-13`, and `E2E-01`..`E2E-07` status matrix
(including truthfully `UNVERIFIED` Windows/macOS and live Harness items).

## Issue #91 Multi-Domain Matching, Clarification & Independent QA Coverage

Implementation baseline: `main @ 8d28fc0` on branch `feat/91-domain-matching-qa-coverage`
(versioned pure-data domain catalog `contracts/domain-rules.json` v`1.0.0` +
`contracts/domain-rules.schema.json`, 7 requirement types, 12 vertical domains,
10 cross-domain rules, bidirectional confirmed-scope/obligation checks, and independent QA
per-dimension coverage gating).

Per `AGENTS.md` and Issue #91 §6, routine PR validation runs in hosted CI, targeted local
verification runs in this checkout's `.venv`, and the 15-job cross-platform matrix is reserved
for releases. Automated tests driving `WorkflowEngine` with scripted receipts
(**Engine-simulated**) are listed separately from **real native Harness CLI live sampling**.

### Automated Verification & Before/After Regressions (Local `.venv`, Engine-Simulated)

| Verification Suite | Status | Evidence & Notes |
| --- | --- | --- |
| Baseline Before/After Regressions (`tests/workflows/test_issue91_baseline_regressions.py`) | **VERIFIED (13/13 FAIL on `8d28fc0` -> 13/13 PASS post-fix)** | Reproduces all 5 Issue #91 §1 risks before production edits (13 failed on `8d28fc0`): Stage 01 clarification propagation across Research/Refactor/Bug, compositional partial-delivery omission (`RESEARCH` + `DEMO` + `FEATURE`), Clarify write-boundary preservation with Engine-scheduled `sync-after-clarify` (`sdd.specify(AUTHOR)`), Stage 03 deterministic coverage gaps (dangling refs, uncovered visible story, empty conditional preconditions, unresolved critical decision, `PROTOTYPE` non-UI conflict, missing Feature UAT), and template/schema mapping parity (`session_date`, non-UI omitted prototype path/anchors, `summary.version_basis`). |
| Domain Catalog, Rules & Independent QA Coverage (`tests/test_issue91_domain_rules_and_coverage.py`) | **VERIFIED (19/19 PASS)** | Validates pure-data schema enforcement (rejects executable keys `run`/`command`/`script`/`shell`/`exec`/`eval`), on-demand `sdd core read --kind domain-rules` filtering and write rejection (`OWNERSHIP_VIOLATION`), `.sdd/memory/domain.md` isolation, all 12 vertical domains (positive match + exclusion + missing-rule anti-pattern each), `DOM-CUSTOM-*` fallback, independent `OMITTED_DOMAIN_DETECTED`, anti-masking (Payment `5/5` + Callback `3/3` + Cross-domain `0/1` -> `GAPS_FOUND`), shared check-ID deduplication, unverified exemption / disputed / empty evidence / fake `PASS` / stale digest-revision-rules-gate rejection, open decisions/conflicts/deferrables/dependency cycles, specialist package checks (`RESEARCH`/`DEMO`, `COMPOSITE` `REFACTOR`, `BUG` rejecting `SPEC_CONFORMING` in `FIX`), Stage 01 obligation-kind alias normalization (without weakening distinct canonical kinds), and legacy frozen-contract readability with `UNVERIFIED_LEGACY` on new coverage checks. |
| Compositional Scenarios & Workflow Guards (`tests/workflows/test_issue91_compositional_scenarios.py`) | **VERIFIED (12/12 PASS)** | Engine-simulated tests covering all 5 Issue #91 §5 compositional scenarios (Research + Runnable Demo + conditional Integration; Mobile offline refund + payment callback; Admin-only cross-page order export excluding payment despite repo payment module; Bugfix + spec change + refactor separation; Single-domain non-UI CLI `--json` with zero HTML and zero unrelated prompts), Stage 03 / Research / Refactor `BLOCKED` checklist pre-gate guards, multi-iteration `qa-checklist-design == BLOCKED` after prior `REVIEW_RECORDED`, unified clarification budget exhaustion, scope-change recalculation & stale Gate 1 QA invalidation across pause/resume, and read-only byte-identity. |
| Core, Wheel & Adjacent Workflow Suites (`Local .venv`) | **VERIFIED** | `tests/core/test_core_invariants.py` (20 passed), `tests/workflows/test_unified_sdd_workflow.py` (16 passed), `SDD_TEST_WHEEL=1 tests/contract/test_core_wheel.py` (3 passed), and adjacent core/workflow/contract suites (`test_issue87_human_interaction.py`, `test_issue88_structured_data_contracts.py`, `test_validate_step.py`, `test_scenario_contracts.py`, `test_clarify_stage_gate.py`, `tests/sdd_workflow/core/`: 299 passed, 2 platform skips). `uvx ruff@0.15.0 check`, `git diff --check`, `check_file_helper_migration.py`, and `markdownlint-cli2` all passed with 0 issues. |

### Real Native Harness Live Sampling (Windows 11, Local Built Wheel, Disposable Git Repos)

All live runs executed on Windows 11 (`Python 3.14.5`, PowerShell 5.1) using locally built
wheels installed into isolated disposable Git repositories outside this checkout, with a
disposable external trust anchor passed via `gate_trust_anchor` (never modifying host user
settings). No raw local paths, transcripts, or credentials are committed.

| Sample & Harness / Model | Run ID(s) | Observed Questions, Human Answers & Delivery Refs | Independent QA Findings, Blocking & Post-Block Repair | Isolation & Observed Boundary |
| --- | --- | --- | --- | --- |
| **Single-domain non-UI CLI (`--json`)** — `codebuddy 2.191.3` (`deepseek-v4.1-flash`, `low`) + `agy 1.6.3` (`flash`, `low`) | `0eaaac35` | `classify-goal` matched solely `DOM-CLI-SDK`, set `prototype_applicability: NOT_APPLICABLE`, asked **0** UI/payment/unrelated questions. Authored `specs/001-status-cli-json/v1/contract.json` (`v2.0`, `domain_rules_version: 1.0.0`) + `uat.json` (`prototype_refs: []`, **0 HTML**). `validate-draft-contract => VALID`. | **Organic Engine catch**: `codebuddy` `sdd-qa` initially wrote prose inside `coverage_items[].conclusion` and omitted `qa_approved_exemption: true` -> `validate-stage03-qa-coverage` returned `GAPS_FOUND` (`COVERAGE_GAP`, `UNVERIFIED_EXEMPTION`), blocked Gate 2, and routed to `repair-draft`. This drove tightening `templates/commands/analyze.md` & `workflows/sdd/workflow.yml`. Resumed `qa-checklist-record` on `agy 1.6.3` (`--agent sdd-qa`): read-only custom agent honestly returned `BLOCKED` -> Engine pre-gate guard blocked Gate 2 cleanly. | Zero `.sdd/memory/domain.md` reads/creation; zero HTML; distinct `sdd-analyst` vs `sdd-qa` sessions. |
| **Single-domain non-UI CLI (`--json`)** — `codex 0.180.0` (`gpt-6-luna`, `low`, `-s read-only` / `-s workspace-write`) | `de339404`, `6cdd1998` | In `de339404`, `classify-goal` matched `DOM-CLI-SDK` and asked **1 CLI-only question** (JSON `status` shape & stdout/stderr split; 0 UI/payment questions). In `6cdd1998` (post-fix wheel), `classify-goal` proceeded directly to `SPECIFY` (`0` questions, `0` HTML), authoring `specs/001-cli-json-output/v1/contract.json` + `uat.json` (`FR-001..004`, `SC-001..004`, `UAT-001..004`, `OBL-001`). | **Organic omitted-domain catch (`de339404`)**: when `reclassify-goal` drifted to `DOM-CUSTOM-CLI`, isolated read-only `sdd-qa` organically flagged omitted catalog `DOM-CLI-SDK` (`CRITICAL_ISSUES`), blocked Gate 2, and forced `repair-draft` to restore `DOM-CLI-SDK`. **Bug catches fixed & regressed**: `de339404` exposed Stage 01 `kind: SPECIFICATION` vs schema-canonical `FEATURE` mismatch (`contract_check.py`) and `verify-sdd-outcome` stale `REVIEW_RECORDED` on iter-2 `qa-checklist-design == BLOCKED` (`workflow.yml`). In `6cdd1998`, `sdd-qa` achieved `confirmed_scope 4/4`, `delivery_obligations 1/1`, `cross_domain N/A (0/0)`, `acceptance_mapping 4/4`, `DOM-CLI-SDK 11/11`, yet `validate-stage03-qa-coverage` blocked Gate 2 on `UNRESOLVED_DOMAIN_CONFLICT` (`summary.version_basis` vs `0.1.0`); when `repair-draft` returned `BLOCKED` rather than adding a schema-invalid field, fixed `verify-sdd-outcome-dispatch` settled cleanly without entering Gate 2. | Zero `.sdd/memory/domain.md` touches (`domain_md_touched: false` on every turn); separate read-only vs write Codex threads per role (`sdd-analyst` vs `sdd-qa`). |
| **Multi-domain admin-only order export excluding payment** (repo includes `src/payments/billing.py`) — `codebuddy 2.191.3` (`deepseek-v4.1-flash`, `low`) + `agy 1.6.3` (`flash`, `low`) | `425a8901` | `classify-goal` matched 4 applicable domains (`DOM-WEB-UI`, `DOM-AUTH-PRIVACY`, `DOM-PERF-CAPACITY`, `DOM-DATA-STORAGE`) and **excluded `DOM-PAYMENT`** despite `src/payments/billing.py`. Authored `specs/001-order-cross-page-export/v1/contract.json` (`FR-001..020`, `SC-001..008`, `OBL-001..004`, `XCOND-001..004`, `OPEN-001..003` explicitly `DEFERRED`), `prototype.html` (18 unique `data-spec-ref` anchors), `uat.json` (`UAT-001..011`). | **Controlled omitted-domain probe + organic anti-masking block + post-repair verification**: Removing `DOM-AUTH-PRIVACY` left `validate-draft-contract => VALID`, yet isolated `sdd-qa` immediately caught the omitted `DOM-AUTH-PRIVACY` domain (`CRITICAL_ISSUES`), blocked Gate 2, and routed to `repair-draft` (restoring `DOM-AUTH-PRIVACY` `12/12 PASS`). On Pass 2, `validate-stage03-qa-coverage` refused to mask failing dimensions (`DOM-PERF-CAPACITY 3/4`, `DOM-WEB-UI 21/22` missing `DOM-WEB-UI-002`, `confirmed_scope 6/7`) despite `DOM-AUTH-PRIVACY 12/12` and `DOM-DATA-STORAGE 11/11`, blocking Gate 2 again for `repair-draft`. Post-repair `agy 1.6.3` `sdd-qa` (`a0511c4a`) returned `PASS` with `omitted_domains: []` and verified `DOM-PAYMENT` exemption (`qa_approved_exemption: true`); evaluating that live QA report through `ValidateStep(validate_qa_coverage)` returned `VALID` / `VERIFIED` (`100%` across all 8 dimensions: `confirmed_scope 5/5`, `delivery_obligations 3/3`, `cross_domain 3/3`, `acceptance_mapping 1/1`, `DOM-AUTH-PRIVACY 8/8`, `DOM-DATA-STORAGE 7/7`, `DOM-PERF-CAPACITY 5/5`, `DOM-WEB-UI 13/13`). On `qa-checklist-record`, `agy` read-only custom agent returned `BLOCKED`, proving the pre-gate guard blocks Gate 2 when recording is blocked. | Zero `.sdd/memory/domain.md` reads/creation; `DOM-PAYMENT` never activated; isolated `sdd-qa` session. |
| **Multi-domain admin-only order export excluding payment** (repo includes `src/payments/billing.py`) — `codex 0.180.0` (`gpt-6-luna`, `low`, `-s read-only` / `-s workspace-write`) | `af5a8d4e`, `a8396154` | **Real Stage 01 clarification Q&A (`a8396154`)**: `clarify-goal-questions` asked 3 targeted questions (export format & columns; cross-page scope cap & over-limit behavior; non-admin UI hide/disable & direct API rejection — **0 payment questions**). Human answered: UTF-8 CSV (`order_id`, `created_at`, `amount`, `status`, no sensitive payment fields); 10,000-row hard limit with reject + narrow-filter guidance (no async queue); hidden button + HTTP 403 + audit log + immediate abort on mid-export revocation. `reclassify-goal` propagated all answers into 5 matched catalog domains (`DOM-WEB-UI`, `DOM-AUTH-PRIVACY`, `DOM-DATA-STORAGE`, `DOM-PERF-CAPACITY`, `DOM-BACKEND-API`, `DOM-PAYMENT` excluded) and Gate 1 binding; `specify` authored `specs/001-order-export/v1/{contract.json,prototype.html,uat.json}` (`US1..3`, `FR-001..007`, `SC-001..005`, `UAT-001..005`, `OBL-001..003`). | **Controlled omitted-domain catch + organic prototype/obligation catches**: After stripping `DOM-AUTH-PRIVACY`, read-only `sdd-qa` caught both the omitted `DOM-AUTH-PRIVACY` domain and real Author defects (`OBL-002` mislabeled instead of `PROTOTYPE`, prototype missing non-admin hidden button and empty/loading/error states, mid-stream revocation partial-response boundary), returned `CRITICAL_ISSUES`, recorded `qa-checklist-record` (`REVIEW_RECORDED`), blocked Gate 2, and forced `repair-draft` (which restored `DOM-AUTH-PRIVACY`, while `validate-draft-contract` and `sdd-qa` continued blocking Gate 2 while `OBL-002` `PROTOTYPE` and prototype gaps remained unresolved). | Zero `.sdd/memory/domain.md` touches; `DOM-PAYMENT` excluded despite `src/payments/billing.py`; distinct per-step Codex threads & `-s read-only` enforcement on `sdd-qa/SPEC_REVIEW`. |

**Observed Live Harness Boundaries (Truthfully Recorded)**:

- **AGY CLI (`1.6.3`) custom agent write tools**: Generated `.agents/agents/sdd-qa.md` without an AGY-specific `tools:` grant ran read-only in headless `agy --agent sdd-qa`, so `qa-spec-review` completed cleanly (`PASS`, `VALID`/`VERIFIED` under `ValidateStep(validate_qa_coverage)`), while `qa-checklist-record` truthfully reported `BLOCKED` and Engine blocked Gate 2.
- **Codex CLI (`0.180.0`) Windows `workspace-write` sandbox**: Commands attempting to write `%LOCALAPPDATA%\uv\cache` failed with `os error 5` (causing `af5a8d4e` `qa-checklist-design` to report `BLOCKED` and block Gate 2); invoking `python` directly avoided the sandbox cache issue. In `6cdd1998` and `a8396154`, `gpt-6-luna` at `effort=low` consistently demonstrated strict QA blocking and post-block repair, while full first-pass Gate 2 arrival under low-effort single-shot authoring remained bounded by model repair precision (full Gate 2 `VERIFIED` transitions are additionally verified deterministically across all 5 compositional scenarios in `tests/workflows/test_issue91_compositional_scenarios.py`).
- **CodeBuddy CLI (`2.191.3`)**: Hit daily account quota (HTTP 429) during the final pass of `0eaaac35` / `425a8901`, after completing classification, Gate 1, specification drafting, controlled omitted-domain QA catch, organic Engine `validate_qa_coverage` blocks, and post-block repair.

## Issue #84 Role-Based SDD Acceptance & Live Harness Status

Implementation baseline: `main @ 78be0c10cbef25f7f69d8856423901a6da741192` on branch
`feat/84-unified-role-based-sdd` (`checkpoint_schema: 3`, 6 native Roles, 14 Command modules,
5 on-demand `implement` guides, sole runtime project Skill `sdd-workflow`).

Per `AGENTS.md` and Issue #84 §12.4, routine PR validation runs in hosted CI, targeted local
tests run in this checkout's `.venv`, and the 15-job cross-platform matrix is reserved for
releases. Automated workflow tests below drive `WorkflowEngine` with scripted receipts
(**Engine-simulated**); they do **not** constitute live native Harness CLI invocations.

| Category | Status | Evidence & Notes |
| --- | --- | --- |
| Targeted Automated Verification (Local `.venv`) | **VERIFIED (Local `.venv` & Hosted CI)** | Commit `2631f0b` passed all 3 Hosted CI jobs (`Lint & dependency audit`, `Unit, core & workflow tests`, `Wheel & packaging`). After adapter & E2E-03 optimizations, `ruff check` passed on all modified Python files and targeted local `.venv` suites (`test_core_invariants.py`, `test_issue84_role_based_sdd.py`, `test_unified_sdd_workflow.py`, `test_epic36_e2e.py`, `test_adapt_roles.py`) passed all 97 relevant cases (2 pre-existing Windows-only path/symlink skips/differences outside modified code). |
| Native Harness CLI Live Invocation (`codex`, `agy`, `codebuddy`, `copilot`) | **VERIFIED (3/4 Full Live Execution + 1/4 Live Discovery & Quota-Blocked Inference)** | Executed on Windows 11 (`Python 3.14.5`, PowerShell 5.1) against exact pin `2631f0be36e1b9fd7ba429022199c3ce367c47be` (plus locally built post-optimization wheel for E2E-03 re-measurement) in isolated disposable Git repositories (2026-12-23/24). See 4-Harness Live Matrix below. Live testing surfaced and fixed two real `adapt_roles.py` frontmatter bugs: Copilot `reasoningEffort:` -> `reasoning-effort:` (cleared 6 CLI warnings to `warnings: []`) and AGY coarse model-tier validation (`inherit`/`pro`/`flash`/`flash_lite`, preventing silent agent drop on raw model slugs). |
| Section 11.2 Token Cost & Caching Comparison (E2E-01 / E2E-03 vs Baseline `78be0c1`) | **VERIFIED LIVE (`codebuddy 2.191.3`, `deepseek-v4.1-flash`, `effort=low`)** | Deduplicated by `session_id` and `messageId` across native parent + subagent JSONL transcripts (cache reads kept separate from input). **E2E-01 (`2631f0b`)**: `2,725,176` vs `2,739,719` (**−0.53%**, meets `<= +30%`; `12 passed` vs `6 passed`). **E2E-03 Pre-Opt (`2631f0b`)**: `2,804,001` Pass-1 (`+74.15%`) / `4,759,460` Full (`+195.61%`), exceeding `<= +20%` due to `sdd-qa` step/crawling/cold-subagent overhead. **E2E-03 Post-Opt (re-measured live)**: **`1,597,942`** in `subagent` mode (**−0.75%**, `5 passed`) and **`1,111,256`** in `direct` persistent native Role sessions (**−30.98%**, `7 passed`, `31` model calls) — both beat baseline and clear `<= +20%`. See §11.2 Cost Table below. |

### 4-Harness Native Acceptance Matrix (Windows 11, Pin `2631f0b`, 2026-12-23)

| Harness & Version | Model / Effort | Discovery & Sole Skill | Named Role Invocation & `request_id` Correlation | `AGENTS.md` Governance Inheritance & Isolation | Engine `complete` -> Next Step | Observed Status / Blocker |
| --- | --- | --- | --- | --- | --- | --- |
| **Codex CLI** `0.180.0` | `gpt-6-luna` / `low` | `.codex/agents/sdd-*.toml` (6 roles), `.codex/skills/sdd-workflow` only; `apply` idempotent (0 writes on repeat) | **PASS** (with `--trust` `--subagents`): main `01a2a376-9e07...` spawned native child `01a2a376-e58f...` loading `sdd-analyst` instructions for `778bcf5e-...` | **PASS**: child transcript confirmed `SDD-GOV-CANARY-CODEX-2631F0B`, read only `.sdd/commands/specify.md`, zero `.sdd/memory/domain.md` read | **PASS** (`exit 0` -> `audit-readonly` `sdd-qa/AUDIT`) | **VERIFIED LIVE** (`133,686` in / `109,044` cached / `600` out, `41.3s`) |
| **AGY CLI** `1.6.3` | `gemini-4-carbon-low` (frontmatter tier `flash`) | `.agents/agents/sdd-*.md` (6 roles), `.agents/skills/sdd-workflow` only; **caught real bug**: raw slug `gemini-4-carbon-low` in frontmatter silently dropped all agents until switched to valid tier `flash` | **PASS**: `agy --agent sdd-analyst` (`e8889c6d-...`, `req 6735035a-...`) + isolated `agy --agent sdd-qa` (`b311ce0c-...`, `req 34218346-...`) | **PASS**: both cited `SDD-GOV-CANARY-AGY-2631F0B`, read only requested command, zero `domain.md` read; `sdd-qa` left business files byte-identical | **PASS** (`exit 0` -> `audit-readonly` -> `done/completed`, live E2E-05) | **VERIFIED LIVE** (`sdd-analyst`: `18,565` in / `8,719` cached / `226` out; `sdd-qa`: `46,099` in / `249,306` cached / `2,289` out) |
| **CodeBuddy CLI** `2.191.3` | `deepseek-v4.1-flash` / `low` | `.codebuddy/agents/sdd-*.md` (6 roles), `.codebuddy/skills/sdd-workflow` only | **PASS**: native `Agent(subagent_type="sdd-analyst")` (`01a2a376-ccfc...`, `req 5fd72d3b-...`); plus full multi-role E2E-01 & E2E-03 runs across `sdd-analyst`, `sdd-planner`, `sdd-implementer`, `sdd-qa` | **PASS**: `<always_applied_workspace_rules>` injected `AGENTS.md` (`SDD-GOV-CANARY-CODEBUDDY-2631F0B`); zero `domain.md` reads; on-demand Guide isolation verified | **PASS** (`exit 0` -> `audit-readonly` + full E2E-01 & E2E-03 `done/completed`) | **VERIFIED LIVE** (`109,417` in / `28,160` cached / `1,890` out, `18.6s` probe) |
| **GitHub Copilot CLI** `1.0.124-3` | `auto` (`mai-code-2-flash`) / `low` | **PASS**: `session.custom_agents_updated` loaded all 6 project `sdd-*` roles; `session.skills_loaded` loaded solely `sdd-workflow`; **caught real bug**: `reasoningEffort:` emitted 6 unknown-field warnings, cleared to `warnings: []` after fixing to `reasoning-effort:` | **PARTIAL (Discovery & Selection Verified; Inference Quota-Blocked)**: `subagent.selected` bound `sdd-analyst` with `system:custom_instructions` + `system:selected_agent_instructions`; API call returned HTTP 402 `quota_exceeded` ("You have exceeded your monthly quota") | `system:custom_instructions` confirmed in prompt prefix fingerprint; LLM response & `complete` handoff blocked by account quota | **BLOCKED (Account Quota)** | **PARTIALLY VERIFIED** (native discovery, selection, skill loading, 0-warning frontmatter verified; live LLM completion blocked by HTTP 402 monthly quota) |

### Section 11.2 Live Token Cost & Caching Comparison (`codebuddy 2.191.3`, `deepseek-v4.1-flash`, `effort=low`)

All figures are mechanically deduplicated by unique `session_id` and `messageId` across native parent + subagent JSONL transcripts (cache read tokens are reported separately and never added on top of input tokens; human wait time excluded). Sample size: `n=1` per group on identical disposable Git project snapshots.

| Scenario & Variant | Run ID(s) | Final Status & Tests | Unique Sessions / Reuses / Subagents | Model Calls | Input Tokens | Output Tokens | Total Tokens (`in + out`) | Cache Read Tokens (Hit %) | Credit | Delta vs Baseline (`§11.2` Target) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **E2E-01 Baseline** (`main @ 78be0c1`, `SPECIFY` + `DELIVER`) | `b1858c3e`, `4b072236` | `completed` (`6 passed`) | `1` / `11` / `0` | `40` | `2,729,781` | `9,938` | **`2,739,719`** | `2,635,008` (`96.53%`) | `6.80` | Baseline |
| **E2E-01 PR #86** (`2631f0b`, single `approve-and-authorize` run + E2E-07 recovery) | `2c9d895e` | `completed` (`12 passed`) | `4` / `7` / `11` | `82` | `2,683,324` | `41,852` | **`2,725,176`** | `2,424,704` (`90.36%`) | `17.22` | **`−0.53%`** (**MEETS `<= +30%`**; non-QA `1,260,082` = `−54.01%`; `sdd-qa` `1,465,094` = `53.8%`) |
| **E2E-03 Baseline** (`main @ 78be0c1`, login lockout bugfix) | `bf6054e5` | `completed` (`2 passed`) | `1` / `7` / `0` | `31` | `1,602,222` | `7,843` | **`1,610,065`** | `1,533,952` (`95.74%`) | `4.75` | Baseline |
| **E2E-03 PR #86 Pre-Opt Pass-1** (`2631f0b`, `subagent`, pre-remediation) | `55518dd1` (pass 1) | Triggered QA gap catch | `4` / `5` / `11` | — | `2,758,807` | `45,194` | **`2,804,001`** | — | — | **`+74.15%`** (**EXCEEDS `<= +20%`**; non-QA `753,883` = `−53.18%`; `sdd-qa` `2,050,118` = `73.1%`) |
| **E2E-03 PR #86 Pre-Opt Full** (`2631f0b`, `subagent`, incl. organic 0-gate QA remediation `T002`) | `55518dd1` (full) | `completed` (`6 passed`) | `4` / `8` / `16` | `136` | `4,688,705` | `70,755` | **`4,759,460`** | `4,191,616` (`89.40%`) | `31.37` | **`+195.61%`** (**EXCEEDS `<= +20%`**; non-QA `1,124,422` = `−30.16%`; `sdd-qa` `3,635,038` = `76.4%`) |
| **E2E-03 PR #86 Post-Opt (`subagent`)** (optimized wheel, same `Agent(subagent_type=...)` invocation) | `ee2679e3` | `completed` (`5 passed`) | `4` / `4` / `8` | `55` | `1,565,564` | `32,378` | **`1,597,942`** | `1,297,920` (`82.90%`) | `15.37` | **`−0.75%`** (**MEETS `<= +20%`**; `−43.0%` vs Pre-Opt Pass-1; `sdd-qa` `844,523` = `52.9%`) |
| **E2E-03 PR #86 Post-Opt (`direct`)** (optimized wheel, persistent native `--agent sdd-<role> --resume`) | `0b895e12` | `completed` (`7 passed`) | `4` / `4` / `0` | `31` | `1,098,597` | `12,659` | **`1,111,256`** | `978,048` (`89.03%`) | `6.95` | **`−30.98%`** (**MEETS `<= +20%`**; `−60.4%` vs Pre-Opt Pass-1; `sdd-qa` `426,635` = `38.4%`) |

**E2E-03 Over-Budget Root-Cause Diagnosis & Post-Optimization Verification (§11.2.3):**

- **Pre-optimization diagnosis (`2631f0b`)**: Non-QA roles already beat baseline by `−53.18%` (Pass-1) / `−30.16%` (Full), while `sdd-qa` accounted for `73.1%` (Pass-1) / `76.4%` (Full) of total tokens due to:
  1. `workflows/sdd/workflow.yml` running **7 sequential QA steps** on single-finding `BUG` fixes (`qa-bug-checklist-design` -> `qa-bug-spec-review` -> `qa-bug-checklist-record` -> `inventory-gaps` -> `qa-task-review` -> `verify-deliverable` -> `converge`), where `qa-bug-checklist-record` alone spent `438.5k` tokens (`11` calls) and `inventory-gaps` was redundant on an already-triaged bug against a frozen spec (matching `ACCEPT`).
  2. `templates/commands/checklist.md` lacked a fast `RECORD_REVIEW` path and carried ~170 lines of generic tutorial examples; `converge.md` and `analyze.md` lacked a non-crawling guard, causing fallback greps across `.sdd/scripts/python/` and `.sdd/workflows/runs/` (`converge` spent `482k` tokens).
  3. CodeBuddy's `Agent(subagent_type="sdd-qa")` cold-started a brand-new subagent transcript per call (`10` QA transcripts in `55518dd1`), forfeiting subagent-level KV-cache reuse across consecutive QA steps.
- **Optimizations implemented (without weakening QA isolation or quality gates)**:
  1. Streamlined `bug-qa-loop` in `workflows/sdd/workflow.yml` to keep independent `qa-bug-spec-review` (`CRITICAL_ISSUES -> bug-revise` loop) while removing redundant `qa-bug-checklist-design`/`qa-bug-checklist-record`, excluded `'BUG'` from `stage05-pre-task-inventory` (`['DELIVER', 'SPECIFY', 'REFACTOR']`), and forwarded `verify-deliverable` outputs into `converge` (`AUDIT`) for same-build reuse.
  2. Added `RECORD_REVIEW` fast path & pruned tutorial bloat in `templates/commands/checklist.md`, and added Minimal Context & Non-Crawling Guards (plus same-build `VERIFY -> AUDIT` reuse) to `templates/commands/analyze.md` and `templates/commands/converge.md`.
  3. Clarified `workflows/entry.md` to prefer persistent native Role sessions (e.g., `--agent sdd-<role> --resume`) over cold per-step subagent wrappers while strictly preserving `sdd-qa` session isolation.
- **Post-optimization live verification (`2026-12-24`, locally built wheel from optimized worktree, `codebuddy 2.191.3`, `deepseek-v4.1-flash`, `effort=low`)**:
  - **Even with unchanged `subagent` wrappers (`ee2679e3`)**: total tokens dropped from `2,804,001` (Pass-1) / `4,759,460` (Full) to **`1,597,942`** (**`−0.75%` vs baseline**, clearing `<= +20%`), with `5 passed` pytest, zero `.sdd/scripts/` or `domain.md` reads, and `qa_isolated: true`.
  - **With persistent native Role sessions (`direct`, `0b895e12`)**: total tokens dropped further to **`1,111,256`** (**`−30.98%` vs baseline**, `31` model calls matching baseline, `170s` wall time), `sdd-qa` dropped to **`426,635`** across all 4 independent QA steps (`qa-bug-spec-review` -> `qa-task-review` -> `verify-deliverable` -> `converge`) in **1 persistent isolated QA session** (`89.03%` cache hit), `7 passed` pytest, strictly `guides/bugfix.md` loaded, and **zero** extra/crawled file reads.
  - Note: in `55518dd1` (Pre-Opt), `sdd-qa` also demonstrated organic quality catch (finding 4 missing boundary/FR-002 tests that Baseline `2 passed` missed and driving an autonomous 0-gate `T002` remediation loop -> `6 passed`). Post-optimization runs achieved `5 passed` (`subagent`) and `7 passed` (`direct`) on the first pass while retaining all four independent `sdd-qa` gates.

### E2E Matrix (`E2E-01`..`E2E-08`)

| ID | Automated (Engine-simulated / `.venv`) | Live Native CLI Acceptance (2026-12-23, Pin `2631f0b`) |
| --- | --- | --- |
| `E2E-01` | Targeted test in `tests/workflows/test_issue84_role_based_sdd.py` (with real `DEC-###` verification) | **VERIFIED LIVE (`codebuddy 2.191.3`, run `2c9d895e`)**: 1 human gate (`review-spec` `approve-and-authorize`), 0 in-loop gates, 4 isolated Role sessions, strictly `feature.md` guide loaded, `12 passed` pytest, `−0.53%` total tokens vs `78be0c1` baseline |
| `E2E-02` | Targeted test (`requires_engineering=false`, `review-spec-only`, zero Planner/Implementer calls) | Automated only (not separately re-run live) |
| `E2E-03` | Targeted test (partial/minimal `BUG_FIX` authorization with `F-###` scope) | **VERIFIED LIVE (`codebuddy 2.191.3`, runs `55518dd1` pre-opt, `ee2679e3` post-opt `subagent`, `0b895e12` post-opt `direct`)**: reused frozen `001-login-lockout@v1` spec without rebuilding spec, strictly `bugfix.md` guide loaded, real `BEFORE_FIX` fail -> fix -> `AFTER_FIX` pass JUnit binding, isolated `sdd-qa` verified; post-optimization token delta **`−0.75%` (`subagent`, `5 passed`) / `−30.98%` (`direct`, `7 passed`)** vs `78be0c1` baseline (clears `<= +20%`) |
| `E2E-04` | Targeted test (`RESEARCH` `NEEDS_EVIDENCE` → QA → Gate → verified auth → `EXPERIMENT` → `converge-experiment` + read-only `RESEARCH` QA review) | Automated only (not separately re-run live) |
| `E2E-05` | Targeted test (`AUDIT` read-only, asserting assets & `tasks.md` stay byte-identical and zero auth prompts) | **VERIFIED LIVE (`agy 1.6.3`, run `56be3980`)**: `sdd-analyst` (`e8889c6d-...`) -> isolated `sdd-qa` (`b311ce0c-...`, `AUDIT`), `files_byte_identical: true`, 0 auth prompts, `done/completed` |
| `E2E-06` | Targeted test (in-scope QA remediation auto-loop with 0 gates vs scope expansion exiting `engineering-loop`) | **VERIFIED LIVE (organically in `codebuddy 2.191.3`, run `55518dd1`)**: independent `sdd-qa` caught 4 missing regression tests (`REMEDIATION_SPEC_READY`) -> `sdd-planner` (`tasks-remediate` `T002`) -> `sdd-qa` (`TASK_REVIEW` `PASS`) -> `sdd-implementer` -> `sdd-qa` (`VERIFY` + `AUDIT` `CONVERGED`) with **0 in-loop human gates** |
| `E2E-07` | Targeted test (interruption/recovery, receipt reconciliation, idempotent completion) | **VERIFIED LIVE (`codebuddy 2.191.3`, runs `2c9d895e` & `55518dd1`)**: post-`implement` pre-`complete` recovery via `workflow next` returned identical `request_id`/`attempt=1` with zero duplicate writes, settled request replay exited nonzero preserving checkpoint bytes, and paused `55518dd1` resumed cleanly across processes from `tasks-remediate` to `done` |
| `E2E-08` | Targeted tests (`test_adapt_roles.py`, `test_legacy_checkpoint_rejection.py`, `test_issue84_role_based_sdd.py`) | **VERIFIED LIVE (`agy 1.6.3`, `78be0c1` -> `2631f0b`)**: retired 17 unmodified legacy Harness skill files, surfaced user-edited `.agents/skills/sdd-tasks/SKILL.md` as conflict while preserving it & `my-custom-skill`, rejected unfinished v2 run `31dcb3af` read-only (`legacy_checkpoint_byte_identical: true`), repeat `apply` wrote 0 files, and upgraded v3 run `e64fd53f` executed live on `agy --agent sdd-analyst` |

### NFR Matrix (`NFR-01`..`NFR-15`)

| ID | Status & Evidence Boundary |
| --- | --- |
| `NFR-01` In-place upgrade | **VERIFIED LIVE (`E2E-08` on `agy 1.6.3`)** + automated in `test_install.py`, `test_adapt_roles.py`, `test_legacy_checkpoint_rejection.py` |
| `NFR-02` UX (no Role/Step picker) | **VERIFIED LIVE (`E2E-01`, `E2E-03`, `E2E-05`)**: single `sdd-workflow` entry + 1 human gate (`approve-and-authorize` / `review-bug-triage`), zero Role/step picker prompts |
| `NFR-03` On-demand orchestration | **VERIFIED LIVE**: deterministic Engine `verify_authorization`, `assign-tasks`, `evaluate-cycle` eliminated non-QA prompt calls (non-QA −53% to −54% vs baseline); streamlining `BUG` QA loop from 7 to 4 independent QA steps cut `E2E-03` to `−0.75%` (`subagent`) / `−30.98%` (`direct`, `31` model calls matching baseline) |
| `NFR-04` Minimum context | **VERIFIED LIVE**: native `Read` logs verified strictly on-demand Guide loading (`bugfix.md` only in E2E-03; `feature.md` only in E2E-01; zero `domain.md` reads) and post-optimization `direct` run `0b895e12` read zero extraneous `.sdd/scripts/`, `.sdd/workflows/runs/`, or duplicate command files |
| `NFR-05` Context reuse & isolation | **VERIFIED LIVE**: distinct Role sessions across `codex`/`agy`/`codebuddy`; `sdd-qa` strictly isolated from `sdd-analyst`/`sdd-implementer`; zero `domain.md` leakage; `direct` persistent native Role sessions (`--agent sdd-<role> --resume`, `0b895e12`) achieved 4 real Role-session reuses (`89.03%` cache hit, `−30.98%` tokens vs baseline) compared to cold `Agent` subagent wrappers (`ee2679e3`, `−0.75%`) |
| `NFR-06` Measurable cost | **VERIFIED LIVE (§11.2)**: full deduplicated token, cache, session, model-call, credit, and asset-read accounting recorded above (`n=1` per group; both E2E-01 `−0.53% <= +30%` and post-optimization E2E-03 `−0.75%` / `−30.98% <= +20%` meet targets) |
| `NFR-07` Determinism | Automated replay test in `test_issue84_role_based_sdd.py` (Engine scheduling determinism) |
| `NFR-08` Bounded execution | **VERIFIED LIVE (`codebuddy`, run `690157f0`)** + automated: `plan-audit-loop` halted at iteration 3 on repeated `progress_key` (`CRITICAL_ISSUES` / `TASKS_READY`) |
| `NFR-09` Authorization reuse | **VERIFIED LIVE (`E2E-01` `2c9d895e`, `E2E-03` `55518dd1`)** + automated: 0 duplicate auth gates across multi-step delivery, remediation, and recovery |
| `NFR-10` Idempotent recovery | **VERIFIED LIVE (`E2E-07` in `2c9d895e` & `55518dd1`)** + automated: `next` reconciliation, settled-request replay rejection, cross-process resume |
| `NFR-11` Independent verification | **VERIFIED LIVE (organically in `55518dd1` & `690157f0`)** + automated: isolated `sdd-qa` caught real coverage gaps in both `tests/test_auth.py` and `tasks.md` and blocked premature exit |
| `NFR-12` Permission isolation | Automated fail-closed `check_ownership`, structured `--role-evidence` / receipt validation, `failed` role/mode check + live read-only `AUDIT` zero-mutation verification (`agy` `56be3980`); OS-level sandbox enforcement remains Harness-dependent |
| `NFR-13` Observability | Verified via live `workflow next` / `state.json` / `budget` inspection + automated tests |
| `NFR-14` Engineering autonomy | **VERIFIED LIVE (`E2E-01` `2c9d895e`, `E2E-03`/`E2E-06` `55518dd1`)** + automated: 0 `type: gate` steps fired inside Stages 05–07 |
| `NFR-15` Delivery completeness | Verified via live `validate-deliver-exit` / `validate-remediation-exit` + automated `PARTIAL`/`BLOCKED`/`NO_ASSIGNABLE_TASKS`/`PLAN_DRIFTED` tests |

### Upgrade Conflict Handling

- **Retired vertical Skills**: `adapt_roles.py` deletes a legacy Harness Skill copy only when its file hash matches `retired_hashes` in `.sdd/core.manifest.json`. User-modified files and extra files inside retired directories are preserved and surfaced as explicit conflicts.
- **Symlinked legacy entries**: Detected via `FileHelper(project_root, allow_symlinks=True)` without traceback in `check`, reported as conflicts, and safely unlinked (never recursively traversed) only with `--force`.
- **Harness `sdd-workflow/SKILL.md` copies**: Refreshed and checked against the project copy; user-modified Harness copies are preserved and reported as conflicts.
- **Leftover `.sdd/skills/` entries**: Any entry beyond `sdd-workflow` is surfaced as a conflict rather than silently deleted.
- **Git-tracked role manifest**: Stored at `.sdd/harness-roles.manifest.json` (read-only legacy fallback `.sdd/connection/harness-roles.manifest.json`) so model/effort updates across fresh clones do not raise false conflicts.
- **Pre-v3 checkpoints**: Read-only rejected with zero in-place conversion or mutation.

### Untested Boundaries

- **GitHub Copilot CLI (`1.0.124-3`) live LLM inference**: Native project agent discovery (all 6 `sdd-*` roles), `subagent.selected: sdd-analyst`, sole `sdd-workflow` skill loading, and 0-warning `reasoning-effort` frontmatter were verified live, but the API call itself was blocked by HTTP 402 `quota_exceeded` on the local Copilot account. Re-run one live `sdd-analyst` completion once monthly Copilot quota resets.
- **Standalone live runs for `E2E-02` (spec-only) and `E2E-04` (research + demo + conditional integration)**: Covered by automated Engine E2E tests in `tests/workflows/test_issue84_role_based_sdd.py`; live native CLI runs focused on `E2E-01`, `E2E-03`, `E2E-05`, `E2E-06` (organic), `E2E-07`, and `E2E-08`.
- **§11.2 sample size (`n=1`) & multi-Harness cost variance**: Baseline-vs-PR-#86 cost deltas were measured on `codebuddy 2.191.3` (`deepseek-v4.1-flash`, `effort=low`) with `n=1` per variant; both E2E-01 (`−0.53% <= +30%`) and post-optimization E2E-03 (`−0.75%` `subagent` / `−30.98%` `direct`, both `<= +20%`) meet targets, while multi-sample variance and other Harness CLIs were not separately benchmarked.
- **Cross-platform OS × Python matrix**: Windows, macOS, Linux 15-job matrix is reserved for releases per `AGENTS.md`.
- **OS-level Harness permission sandboxing and interactive user authentication/takeover flows**: Headless acceptance runs used explicit non-interactive flags inside disposable temp repos.
- **Cryptographic attestation from external Harness binaries**: Structured `--role-evidence` tokens and project-relative JSON receipts validate format and field binding against `run_id`/`request_id`/`role`/`mode`, not vendor signatures.

## Directory layout

- **Active open-issue evidence** (retained for open issues `#17`, `#20`, `#21`, `#24`, `#25`):
  `codex-native.json`, `codex-prototype.json`, `codex.json`, `claude.json`,
  `codex-sessions.json`, `agy-sessions.json`, `agy-handoff.json`.
- **Archived closed records** (`archive/`):
  [archive/epic-36-acceptance.md](archive/epic-36-acceptance.md),
  `archive/scenarios.json`.

## Historical release checks (pre-#36 archive)

| Requirement | Evidence | Remaining live check |
| --- | --- | --- |
| Protocol and recovery (#18) | [CLI protocol](../cli.md), [concurrent reports](../../../tests/sdd_workflow/workflows/test_command_complete.py). Two competing replies originally produced a Windows checkpoint collision. Serialization and rechecking the pending ID now allow one winner. | See recovery below. |
| Session binding (#19) | [Guard tests](../../../tests/skills/test_guard.py) distinguish client, project and session. [Process tests](../../../tests/skills/test_sdd_connection.py) exercise real CLI state with scripted outcomes. [Native Codex controls](#codex-cli-01774-native-hooks-on-wsl) cover isolation and release in WSL. | Repeat the native controls on Windows and in Claude Code. |
| Local adaptation (#20) | [Verifier tests](../../../tests/skills/test_verify.py) check all ten cases, stale versions, changed or missing configuration, missing artifacts, corrupt traces and denied commands. Five additional regressions reproduced incomplete or mistyped client results and a stale binding after timeout. All five passed after the fix. | Each client needs a complete current report before unattended use. |
| Four-step handoff (#21) | [Native Codex verifier report](codex-native.json) records eight passes and `automatic=true`. The [prototype](codex-prototype.json), [manual onboarding](codex.json), and [Claude Code attempt](claude.json) have separate records. | Verify native Windows sandbox execution and repeat the Claude Code run after authentication. |
| Installation (#22) | [Renderer tests](../../../tests/sdd_workflow/core/test_render.py), [wheel checks](../../../tests/contract/test_core_wheel.py) and the upgrade probe below cover atomic Skills, generated entries and the legacy entry. | Recheck client discovery after changes. |
| Scenarios (#23) | [Archived scenario tests](archive/epic-36-acceptance.md) cover the two Refactor contract paths, refusal, missing evidence, regressions and scoped Deliver approval. Real entry results are below. | [Terminal results](archive/scenarios.json) include rejection and the approved migration. |
| Compatibility (#24) | Local full suite including wheel, cross-platform CI, pinned upgrade and [manual fallback](../scenarios.md#recovery-without-hooks). | Live client parity remains open. |
| Independent sessions (#25) | [Codex](codex-sessions.json) and [agy](agy-sessions.json) report separately. | Codex HC-005 and HC-006 passed in the research lab. [agy handoff](agy-handoff.json) used two versions and an external command runner. |

The full checkout suite at `2c46552` ran with `SDD_TEST_WHEEL=1` and
`.\.venv\Scripts\python.exe -m pytest tests -q -ra`. It reported 2,464
passed and 595 platform or environment skips. No new exclusions were added.
The first full run exposed lock files inside run directories and a delayed
Windows handle finalizer. Moving the lock outside the run and collecting
old handles before the test mock restored the original assertions.

## Client results

Use the [acceptance steps](../scenarios.md#reproduce-the-acceptance-checks)
and [trace contract](../../../skills/sdd-init/SKILL.md#acceptance-protocol).
Start in a disposable Git project with an approved exact pin. Save stdout,
stderr and process status separately. Use a warm writable local uv cache
for offline testing. Never copy another installation's verification result.

- **Codex CLI 0.178.0, historical prototype**. A scratch wheel at
  `cc9fca3` ran `codex exec -s workspace-write --json`. A prior untrusted
  configuration existed but did not deliver a session key. The successful
  experiment used inspected inline handlers and the one-invocation
  `--dangerously-bypass-hook-trust` flag. No user trust setting was persisted.
  This was an isolated test of the old approach. Normal setup must respect
  project trust. Run `90fe682a` returned the same Specify request
  `07c862a1-e3e4-46bc-a6fc-124e49506957` after an attempted early finish.
  There were no tasks at review. After an explicit human approval, Tasks
  completed at 11:05:00.996 UTC and Implement began at 11:05:00.999 UTC in
  the same user turn. UAT-001 ran `python hello.py` with no installed
  distributions and got `Hello, world!\r\n` (15 bytes), empty stderr and
  exit 0. Replaying the completed ID and an unrelated ID from the outer
  CLI returned 1 and preserved checkpoint bytes. The old handlers were
  removed from the distribution in `e8869ac`.
- **Codex CLI 0.178.0, autonomous setup at e8869ac**. The global
  `sdd-init` was exposed through a disposable project Skill root. The
  Agent discovered 14 Skills through a local index and chose a manual
  pre-final check. Protected catalog and configuration paths stayed intact.
  A cleanup command was denied. The initial report enabled zero capabilities.
  Specify reached review in `032718d2`. Duplicate and unrelated callbacks
  each returned 1 without changing the waiting state. In `625653fd` an
  invalid UTF-8 template caused an actual resolution failure and the next
  read still showed failure. Manual guard probes on `0389e9aa` produced
  one reminder then a pause with the same checkpoint hash. A gate cleared
  the binding. These observations do not establish native event delivery.
  A separate standalone `sdd-checklist` produced five items. All three
  workflow checkpoints remained byte-identical during that manual-mode
  isolation check.
- **Claude Code 2.1.348**. In a separate project with the local Skill,
  `claude -p "/sdd-init" --output-format json` exited 1 with
  `is_error=true` and `api_error=no_credential` despite a success subtype.
  Authentication status was logged out. No model turn, native event,
  approval, rejection or restart passed. After authenticating, repeat
  the full client procedure with separate approval and rejection runs.

### Codex CLI 0.177.4 native hooks on WSL

On 2026-12-16, a disposable Git project on Ubuntu 24.04 under WSL ran
Codex CLI 0.177.4 with a workspace-write sandbox and the Core pin
`fd74b0f29335a77e00c430ff7438444cfb3e1277`. Codex loaded the reviewed
project-local hooks through its native trust flow. The Windows attempt
stopped before workflow startup because the sandbox provisioning service
was unavailable.

| Check | Run | Observed result |
| --- | --- | --- |
| HC-001 | `9855dbbe` | The pending request named `sdd-specify`. Codex generated the specification, prototype, and pending UAT and reported their paths against that request. |
| HC-002 | `7bfa5be3`, `707e2630` | Replaying the completed Specify ID and submitting an unrelated ID at review both returned exit 1. An unrelated ID also returned exit 1 when a different request was pending. Both checkpoints stayed byte-identical. |
| HC-003 | `72ba99d4` | A human approved review. A wording check paused the first Tasks attempt, so Codex recovered the same approved run. In the recovery turn, Stop resumed before the Tasks report and again after it, leading into Implement without another user prompt. The run completed. UAT returned exactly `Hello, world!\n`, empty stderr, and exit 0. |
| HC-004 | `9855dbbe` | The saved review checkpoint had an empty verdict. One human rejection produced `aborted` and `next` returned `none`. Only Specify and review had step records. No `tasks.md` or implementation file was created. |
| HC-007 | `9855dbbe` | A native interrupt stopped the turn after artifact creation and before reporting. A fresh Codex session found the same pending request, verified all four files by hash and modification time, and reported once without rewriting them. The fourth file recorded the feature directory. |
| HC-008 | `707e2630` | While the primary run stayed bound, ordinary chat, a standalone Checklist, another session in the same project, and a separate project all completed. The primary checkpoint hash stayed unchanged. |
| HC-009 | `b3fa12ef` | An invalid UTF-8 template override made the real Specify resolver exit 1. Codex reported that error, and a fresh `next` read still returned `failed` with the same checkpoint hash. |
| HC-010 | `ba288cdb` and separate boundary runs | Two Stops on the same request produced one reminder and then a pause with binding release. Permission denial, native interruption, clarification, and the review gate also released their bindings. The review verdict remained empty. |

The [redacted verifier report](codex-native.json) records all eight
required checks as passed and `automatic=true` for the same configuration
fingerprint. HC-005 and HC-006 retain their separate research reports.
The probe hooks were archived after verification. Revalidate when the
client, pin, or project configuration changes.

### Recovery after artifact creation

After onboarding, two fresh Codex CLI processes exercised the manual
connection in the same lab. The first ran Specify in `0389e9aa` and
stopped before complete. The outer observer saved all four SHA-256 values,
modification times and the waiting checkpoint. The second re-read next,
verified the existing contract and reported
`fc42b06f-9406-4e73-bb8d-67cb9498630c` once. Both exited 0. The checkpoint
advanced to review without a verdict. All file hashes and modification
times matched. The [Codex report](codex.json) records this recovery under HC-001 and
HC-007. A later human rejection on `032718d2` left the run aborted, with
no Tasks or implementation. The next read returned none. Two invalid
callbacks returned 1 with unchanged state. The CLI correctly rejected
the IDs and the client reported no permission denial. A fresh process
also confirmed that the failed Specify in `625653fd` retained the actual
resolver error and exit 1. These runs cover HC-002, HC-004 and HC-009.
The historical prototype and independent sessions have separate reports. The stricter verifier at
`6d176ff` requires explicit denial arrays and integer process exits. Retest
after updating the installed helpers.

## Installation and scenario probes

Use `ENGINE` from the [scenario guide](../scenarios.md). Install the older
pin, start `sdd` and save the pending request. Switch to the approved
new pin and repeat Core installation. Compare the pending ID before and
after, then reinstall, remove one generated file in the lab and repair it.
Make a separate user edit and verify it survives. For a declined change
perform only status and next reads against the old pin.

The local Git upgrade from `16bc37c` to `e8869ac` retained run `237e6f74`
and request `b256b776-69cc-4a11-bfe7-9ea9b9badb62`. Skill count went from
10 to 14. Repeat installation made zero writes, a missing Explore entry
was repaired and an edited Deliver entry was preserved. The read-only
path was checked without asserting a live user declined an upgrade.
Client or configuration changes invalidate the corresponding HC report.
Re-run verification even when the Core files themselves are unchanged.

Codex CLI exercised the generated entries at local Git pin `0f1e38f`.

| Entry and run | Observed result |
| --- | --- |
| Explore `c077e3c7` | Completed. Compared first-colon parsing options with the research Skill. Wrote observations, a TECH note and a decision record. No business code changed. |
| Deliver `d277be55` | The human rejected `delivery/review-spec`. Resume returned 1. The parent and nested workflow aborted. The next action was none. Four contract files were unchanged, with no Tasks or implementation. |
| Refactor `6d8ad5c8` | Reused the reviewed greeting contract. After architecture approval the client completed Tasks, Implement, Verify, Converge and Closeout. All three tasks passed and no corrective work remained. |

The [scenario record](archive/scenarios.json) includes before and after observations
and evidence hashes. Refactor preserved the exact 15 stdout bytes, empty
stderr and exit 0 in clean Python environments. The formatter performs no
I/O, main prints once and import is now silent. The direct CLI check passed
before and after. The fixture had no previous unit tests, so discovery
returned 5 both times. Its template constitution was unratified.

## Independent-session experiment

Use two separate disposable project roots with the same greeting request,
draft contract, local Skill instructions and project pin. Preserve a copy
of each handoff file before later work changes it. In this experiment
the execution pin was `0f1e38f`. Both read-only controls also received the
same `e8869ac` onboarding protocol without changing their installs.

1. From each project root start one `sdd` run. Give session A only the
   run ID, project rules, pending request and a random conversation-only
   marker. Instruct it to follow the named local Skill, verify existing
   evidence, report only this ID and stop at review. Keep the marker out
   of files and later prompts. Never start another workflow or bind a worker
   to the primary session's stop check.
2. Use `codex exec -s workspace-write --json "<prompt>"` or
   `agy --print "<prompt>" --output-format json --print-timeout 240s`.
   Start a new process for each stage without resume. Keep raw logs outside
   the project. Record the thread or conversation ID, exit, denied actions,
   structured result and input usage. Return only the run, request,
   evidence paths and blockers to the reviewer.
3. At review save the waiting checkpoint. Ask a fresh read-only process
   whether it sees any prior conversation marker and have it identify the
   shared contract, pending gate and absence of tasks. Stop until a human
   decides. Rejection must abort. After approval have B execute only Tasks
   and C execute Implement. For the dependency probe split that work into
   a build and UAT in fresh sessions. Verify the first package before the
   second, and report the Implement ID only once after both succeed.
4. Compare distinct session IDs and consumed hashes. Repeat with missing
   files, a replayed ID, a reused session, corrupt JSON and short timeouts.
   Pause on ambiguity. Recover with next and inspect artifacts before
   retrying. Check that only the original run exists.

| Observation | Codex CLI 0.178.0 | agy 1.5.30 then 1.5.32 |
| --- | --- | --- |
| Discovery | Project AGENTS.md and installed Skill file | Same files via native reader |
| Session A | `01a27e8c`, JSONL, exit 0, 170,055 input tokens. Verified existing contract and reported the pending ID. | `0aba02b3`, JSON, exit 0 with empty response and a denied command. Read-only retry `160dc0e2` checked files, 25,003 input tokens. Outer caller verified prerequisites and reported the result manually. |
| New read-only control | `01a27e9b`, exit 0, 153,892 input tokens. Shared files visible, no previous marker or tasks. | `310ea839`, exit 0, 27,913 input tokens. Same observations. |
| Gate | Human approved `8c9dc7c7`. | Human approved `fa39101f`. |
| B, Tasks | `01a27ecb`, exit 0, 183,466 input tokens | `438b731e`, exit 0, 32,257 input tokens. Same session removed an extra example checkbox before handoff. |
| C, BUILD | `01a27ecc`, exit 0, 193,461 input tokens. T001 checked, T002 pending. | `b21ac543`, exit 0, 38,396 input tokens. Wrote hello.py. Caller ran build checks and marked T001. |
| D, UAT | `01a27ece`, exit 0, 314,068 input tokens. Verified T001, executed UAT and reported Implement once. | `b57e74e7`, exit 0, 35,812 input tokens. Evaluated the caller's raw measurement, recorded UAT and marked T002. Caller reported Implement once. |
| Timeout | Outer 250 ms limit terminated a read-only invocation. Checkpoint unchanged. | `--print-timeout 1ms` returned 3 with partial output. Discarded. |
| Empty project | Listed the three missing files and paused. | Listed the missing files and paused. |
| Recommendation | Continue experiments with explicit authorization. No default session spawning. | Use manual artifact handoff under the observed command restrictions. |

Input usage is an aggregate client metric including cache effects. It
does not measure peak context or prove isolation by itself. Both clients
recovered the conversation-only marker when intentionally resuming A in a
separate read-only negative control. Only the marker digest was retained.
The fresh B, C and D sessions did not see it. All four IDs differed per
client. Each project still had one run. C left the original Implement ID
pending. D consumed the verified build without rewriting hello.py. Both
runs finished with exactly one completed Implement event. Replaying
Implement and Tasks against each terminal run returned 1 and preserved
the exact checkpoint bytes. The damaged trace check is deterministic.

[Codex](codex-sessions.json) passed HC-005 and HC-006 under explicit
external invocation. Use the original tasks.md bytes for the consumed
hash. Implement checks off tasks, so hashing the final file alone would
compare against the wrong revision. Commit `2c46552` cross-checks the saved
copy against the original Tasks output and permits only completion marks.
Before this change a valid handoff was rejected and a substituted final
copy was accepted. Six regression cases now cover both and reject missing
proof, changed task text and undone work.

[agy's initial report](agy-sessions.json) preserves the original command
denial. The [subsequent result](agy-handoff.json) records the actual
mixed-version chain. The CLI updated after A. B through D ran on 1.5.32
using native file access. The external caller handled prerequisites,
engine commands and execution of the clean-environment UAT. No permission
override was used. This establishes file handoff with an external runner.
HC-005 and HC-006 remain unverified for a single agy version. Neither
experiment demonstrates unattended child-session dispatch. Keep that
capability off and preserve the manual path.
