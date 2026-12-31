# Upgrade Core

## Refactor packages

Start a new revision using the [current package contract](reference/scenario-contracts.md#refactor-work-package).
Older subtype packages cannot be read or migrated. Keep historical evidence
intact and review the new criteria and scope before implementation.

## Bind local models after the shared-entry cutover

Refresh the global `sdd-init` Skill and approve the matching project pin.
Run it once per client to confirm [native Role instances](installation.md#shared-entry-across-harnesses).
Older pins retain logical handoff until the contract upgrade. Back up and
reconcile existing unowned Role files if a target conflicts. Remove obsolete
duplicate agent names before verifying native discovery. The shared entry and
existing workflow checkpoints carry across this change.

## Clean cutover to shared `.agents/skills/sdd-workflow/SKILL.md`, logical Role handoff, and Hook compatibility (Issue #100)

Issue #100 performs an **in-place Clean Cutover** (no backward-compatibility
migration layer for legacy per-CLI Role manifests or duplicate `.sdd/` Skill
copies) so Codex CLI, agy CLI, and GitHub Copilot CLI share one project entry
without re-initializing per CLI:

- **Single shared project Skill directly managed by Core**: `sdd core install`
  writes the sole runtime Skill directly to
  `.agents/skills/sdd-workflow/SKILL.md` and tracks its ownership and SHA-256 in
  `.sdd/core.manifest.json` (no internal `.sdd/` Skill copy and no per-CLI Skill
  copies). If `.agents/skills/sdd-workflow/SKILL.md` already exists unmanaged or
  was locally modified, `sdd core install` blocks with an explicit conflict error
  unless `--force` is passed. `sdd core uninstall` and parent-directory pruning
  treat `.agents` and `.agents/skills` as protected stop boundaries so sibling
  Skills, user files, and shared parent directories are never removed.
- **Retired per-CLI Role adapter distribution**: at the #100 cutover, global `sdd install` wrote
  strictly `SKILL.md`, `guard.py`, and `verify.py` under `<dest>/sdd-init/`.
  Per-CLI agent file generation, model/reasoning-effort adapter flags, and
  Role-adapter manifests are removed with no host takeover protocol. Users
  upgrading older checkouts may delete obsolete per-CLI `sdd-*` agent files
  manually if desired.
- **Logical Role semantics with unchanged Engine guards**: Core retains the five
  logical Roles under `.sdd/roles/` (`sdd-analyst`, `sdd-architect`,
  `sdd-planner`, `sdd-implementer`, `sdd-qa`), nine Commands under
  `.sdd/commands/`, five Implement Guides, and strict `--role` / `--mode`
  request-completion validation. `sdd-workflow` hands off full Role
  responsibilities, Command/Mode, scope, authorization, inputs, and evidence
  requirements while letting the active Harness choose the execution carrier and
  pausing cleanly (`SDD_PAUSED`) whenever independent `sdd-qa` isolation or
  authorization cannot be satisfied.
- **Optional continuation Hook compatibility (`HC-001`..`HC-010`)**: `guard.py`
  retains read-only single-reminder continuation without Role files. `verify.py`
  verifies actual `operation`, `role`, and `mode` (plus recorded
  `invoked_role`/`invoked_mode`) on `HC-001`, verifies genuine QA context
  isolation on `HC-005` and cross-role deliverable continuity on `HC-006`
  without requiring a fixed 3-session count (still failing whenever QA sees
  build-role private context), and pauses automatic continuation for re-testing
  when local hook configuration changes.
- **Recheck interruption recovery (HC-010)** after upgrading the verifier.
  Earlier pause-only observations leave HC-010 unverified and automatic
  continuation disabled. Keep matching evidence for other cases and repeat
  the [interruption probes](workflows/scenarios.md#interruption-evidence-hc-010).
  Manual recovery remains available.

## Clean cutover to SSOT JSON, 5 Roles & Engine-native persistence (`data_contract_version: 3`, `checkpoint_schema: 4`, Issue #97)

Issue #97 completes the convergence onto a single versioned JSON source of
truth, five mutually exclusive logical Roles, nine high-cohesion Commands, and
Engine-native atomic persistence with zero security-theater attestation layers
or dual Markdown fallbacks:

- **Persisted non-JSON project artifacts**: strictly root `AGENTS.md` and
  applicable `prototype.html` (`REQUIRED`). Governance merges into
  `.sdd/governance.json` (`governance.schema.json`), specialist packages unify
  on `work-package.schema.json`, acceptance records move to
  `<FEATURE_DIR>/acceptance.json` (`acceptance-ledger.schema.json`), and QA
  checklists move into `qa_coverage_report` + `evidence/qa/EVD-###.json`.
  Retired `.md` templates (`constitution-template.md`, `acceptance-template.md`,
  `checklist-template.md`, `refactor-template.md`, `research-*-template.md`,
  and `explore/README.md`) are deleted.
- **Sole authority registry & 5 Roles / 9 Commands**: `contracts/roles.json`
  (`schema_version: "2.0"`) replaces the split `roles.json` +
  `asset-ownership.json` (deleted). Retired Role `sdd-cleanup` and legacy
  Commands (`sdd.align`, `sdd.clarify`, `sdd.checklist`, `sdd.constitution`,
  `sdd.architect`, `sdd.cleanup`) are removed.
- **Engine-native persistence & stripped security theater**: `workflow attest`,
  `--gate-source`, `require_provenance`, `sshsig`, `--role-evidence`, and
  proxy agent `prompt` transcription steps are removed. The Engine atomically
  persists `decisions/DEC-###.json`, frozen `contract.json`, `acceptance.json`
  rounds, and `evidence/state/*.json` via `FileHelper`.
- **Unfinished pre-v4 runs**: rejected strictly read-only without conversion
  or mutation; completed historical runs and frozen artifacts remain readable.
  Start new work on `data_contract_version: 3` / `checkpoint_schema: 4`.

> Historical upgrade milestones below (`data_contract_version: 2`,
> `checkpoint_schema: 3`, `--gate-source`, `asset-ownership.json`, 6 Roles / 14
> Commands) are preserved solely as release history and superseded by the v3/v4
> cutover above.

Core uses `sdd-init` and a pinned engine. Existing specs, governance records,
evidence records, decisions, and custom YAML/Skills/Roles remain project files.
Review `.sdd/` and your Harness configuration before changing the pin.

Core uses `.sdd/` as its only project directory. It does not discover,
migrate, or remove a previous `.specify/` installation.

To upgrade, follow [installation](installation.md) with the new commit or tag
and approve the project upgrade when prompted:

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<new-commit-or-tag>' sdd install
```

Then invoke `sdd-init` in the target project's Harness. An approved upgrade
refreshes unmodified managed files, reports user-modified files or naming
conflicts without silently overwriting them, and keeps user assets intact.

## Stage 05 domain-aware planning, authorization, research truth, and QA review binding (Issue #93)

Issue #93 strengthens the Stage 05 → Stage 06 admission boundary without adding
human gates inside Stages 05–07 or changing `tasks.json` `schema_version` (`"1.0"`):

- **Additive optional `tasks.json` fields**: `domain_rules_version`,
  `zero_tasks_reason`, `satisfied_by_evidence`, `planning_scope`, task-level
  `context_refs`, `domain_ids`, `rule_ids`, `obligation_refs`,
  `required_conditions`, Implementer-owned `verified_conditions` (on `RESEARCH`
  tasks only), and `verification_coverage` fields `verification_kind`,
  `domain_ids`, `rule_ids`, `participating_tasks`, and `not_applicable_reason`.
- **Deterministic Stage 05 review & assignment guards**:
  `stage05_review_snapshot` and `validate_stage05_review` bind QA `TASK_REVIEW`
  to the live `tasks_planning_digest` (ignoring execution-only `status` /
  `verified_evidence_refs` updates), enforce authorized closure on every
  implementation ref and verification row, reject dangling `source_id`s or
  objective conditions marked `HUMAN`, enforce severity/outcome consistency
  (blocking any unresolved `HIGH`/`CRITICAL` finding under `ISSUES_FOUND`),
  verify reverse coverage across FR/SC/anchors/UAT/domains/cross-domain rules/layers,
  and keep `PENDING`/`INFEASIBLE`/partially-verified `CONDITIONALLY_FEASIBLE`
  `RESEARCH` dependencies blocked regardless of Planner output.
- **Legacy compatibility**: frozen pre-#91 `APPROVED` contracts remain
  read-only (`domain_coverage_status: "UNVERIFIED_LEGACY"`) while still
  enforcing FR/SC/anchor/UAT, version, authorization, verification-row, and
  QA-review-binding checks.

## Clean cutover to `sdd-workflow` naming and `sdd-implementer` (Issue #92)

Issue #92 performs an in-place Clean Cutover with no dual-track compatibility
aliases:

- Python package & distribution: `specify-cli` / `src/specify_cli/` →
  `sdd-workflow` / `src/sdd_workflow/` (`sdd = sdd_workflow:main`).
- Operation IDs & placeholders: `speckit.<name>` → `sdd.<name>`,
  `__SPECKIT_COMMAND_<NAME>__` → `__SDD_COMMAND_<NAME>__`.
- Environment variables: `SPECIFY_INIT_DIR`, `SPECIFY_FEATURE`,
  `SPECIFY_FEATURE_DIRECTORY`, `SPECIFY_FEATURE_NO_PERSIST`,
  `SPECKIT_WORKFLOW_RUN_ID`, and `SPECKIT_TEST_*` → `SDD_*`.
- Workflow constraint key: `requires.speckit_version` → `requires.sdd_version`.
- Manifest: `.sdd/core.manifest.json` now records `"package": "core"` instead
  of legacy `"integration": "core"`. Pre-cutover manifests are accepted during
  in-place upgrade so stale managed files are retired cleanly and rewritten.
- Logical Role ID: `sdd-implement` is retired and replaced by
  `sdd-implementer`. Re-running `sdd core install` removes unmodified
  `.sdd/roles/sdd-implement.md` and records its hash in `retired_hashes`.

## Multi-domain matching, targeted clarification, and independent QA coverage (Issue #91)

Issue #91 adds the declarative, read-only `.sdd/contracts/domain-rules.json`
catalog (`contracts/domain-rules.schema.json`), additive optional fields on
`requirement-contract.schema.json` v2.0, full-branch clarification context
propagation, Engine-scheduled `Clarify -> Specify(AUTHOR)` synchronization, and
the deterministic `validate_qa_coverage` pre-gate check across Stages 01–04 and
specialist packages (`research`, `refactor`, `bug`, `upstream` re-entry):

- **Backward compatibility for existing frozen contracts**: already-frozen
  `contract.json` revisions without `domain_rules_version` or `domain_assessments`
  continue to be read and validated under their original version (`validate-contract`)
  with zero forced migration. New revisions opt into the new domain rules explicitly
  by declaring `domain_rules_version` and `domain_assessments`.
- **Legacy coverage honesty**: older artifacts lacking domain coverage evidence
  are NEVER marked `VERIFIED` / passed under the new domain coverage checks —
  `validate_qa_coverage` marks them `UNVERIFIED_LEGACY`, and strict CLI checks
  (`contract_check.py check-qa-coverage`) fail closed with
  `MISSING_DOMAIN_COVERAGE_EVIDENCE` until an explicit revision adds fresh,
  independent QA coverage.
- **No dynamic executable rules**: `.sdd/contracts/domain-rules.json` is pure
  read-only data installed with Core contracts (rejecting writes with
  `OWNERSHIP_VIOLATION` and rejecting executable schema keys). `.sdd/memory/domain.md`
  remains strictly isolated to explicit `sdd.align`.

## Structured internal data contracts (`data_contract_version: 2`, Issue #88)

This release migrates SDD's three high-frequency internal data contracts from
Markdown parsing and duplicated facts to versioned JSON backed by JSON Schemas,
by-ID read projections, and controlled locked atomic field-level updates:

- `specs/<feature>/spec.md` + v1 `contract.json` → complete **`contract.json`**
  (`contracts/requirement-contract.schema.json` v2.0, `templates/spec-template.json`)
- `specs/<feature>/uat.md` → **`uat.json`**
  (`contracts/uat-expectation.schema.json` v1.0, `templates/uat-template.json`)
- `tasks.md` (Feature, Refactor, Bug, Explore) → **`tasks.json`**
  (`contracts/tasks.schema.json` v1.0, `templates/tasks-template.json`)

Workflow YAML (`workflows/sdd/workflow.yml`), Roles/Commands/Guides, human
conversation summaries, `prototype.html`, `acceptance.md`, `bug.md`,
`refactors/.../spec.md`, and historical archives remain unchanged. Users still
never need to read or edit internal JSON artifacts during routine reviews.

- **Non-self-referential freeze digests**: `contract.json.content_digests`
  hashes ONLY external sibling artifacts (`uat.json` and applicable
  `prototype.html`; self-hashing `contract.json` is rejected with
  `SELF_REFERENTIAL_DIGEST`). External `DEC-###` records (`REVIEW_APPROVAL`,
  `DELIVERY_AUTHORIZATION`) bind live SHA-256 digests of frozen `contract.json`
  plus external artifacts, so mutating any of them invalidates authorization.
- **By-ID read & controlled atomic updates**: Roles read targeted IDs via
  `sdd core read` / `contract_check.py read-artifact` and apply role/field-scoped
  updates with optimistic concurrency (`expected_digest` / `expected_revision`)
  and OS file locks (`.sdd/locks/`, gitignored) via `sdd core update` /
  `contract_check.py update-artifact`.
- **Preflight before any write**: `sdd core status --json` and
  `sdd core install --json` fail closed BEFORE modifying managed files if they
  detect:
  1. Legacy `.md` template overrides (`spec-template.md`, `uat-template.md`,
     `tasks-template.md`) or schema-invalid `.json` overrides under
     `.sdd/templates/overrides/`;
  2. Unfinished (`status != "completed"`) legacy or pre-JSON workflow runs
     (including `checkpoint_schema: 3` runs created before
     `data_contract_version: 2`);
  3. Active directories mixing old `.md` and new `.json` contracts (for example
     both `tasks.md` and `tasks.json`, or `spec.md` alongside v2.0 `contract.json`).
- **In-flight runs & historical assets**:
  - Finish any unfinished runs on the previous pin before upgrading. Pre-JSON
    unfinished runs are rejected strictly read-only by `workflow next`,
    `workflow resume`, and `workflow complete` without mutating disk.
  - Completed historical projects, approved legacy specs, `DEC-###` records,
    `EVD-###` evidence, and completed runs are preserved untouched (zero auto-migration
    and zero dual JSON+Markdown writes). Start new work on the JSON protocol.
- **Rollback**: restore the previous reviewed pin and matching assets while
  leaving run directories and user artifacts intact.

## Prototype review in workflow definition 4.0.0

New runs bind the request and feedback to a versioned scope snapshot.
`review-prototype` accepts design approval alone or a combined approval and
build request. Non-UI review uses independent QA. Neither path creates a
human requirement-confirmation record. Delivery still needs explicit authority.
Existing resumable runs use their saved workflow definition, choices and
decision rules. Leave their records intact. Workflow definition versions
are independent of checkpoint schema versions.

## Historical human interaction protocol (Issue #87)

Issue #87 stays backward-compatible with `checkpoint_schema: 3`, existing
`sdd workflow` commands, `request_id` handoff, and historical `DEC-###` files
(`human-decision.schema.json` remains `1.0` with additive `REQUIREMENT_CONFIRMATION`
and optional `source` provenance fields):

- **Historical strict-choice gates** applied to runs created under the original
  `workflows/sdd/workflow.yml` with `confirm-requirements` before `AUTHOR`,
  freeze-only `review-prototype` / `review-spec-summary` (`REVIEW_APPROVAL`
  only; combined `approve-and-authorize` is removed), and separate
  `DELIVERY_AUTHORIZATION` (`authorize-post-freeze-delivery`,
  `authorize-delivery`, `authorize-after-reverify`, `authorize-upstream-delivery`,
  plus two-step partial-scope confirmation).
- **Cryptographic gate provenance (`--gate-source`)**: strict-choice mandatory
  gates require `--gate-source <attestation.json>` pointing to a signed
  `sdd_gate_attestation` JSON file (`sshsig`, namespace `sdd-workflow-gate-v1`)
  verified against the external OS-home `gate-allowed-signers` allowlist
  outside the project root (created by a trusted Harness signer or out-of-band
  via `sdd workflow attest`), alongside a single `--gate-response
  "<gate_id>=<exact-option>"`. Self-asserted inline tokens, unsigned workspace
  JSON receipts, and raw TTY/PTY stdin are rejected; when no external trust
  anchor is configured, the run stays `PAUSED` and surfaces the capability
  boundary. Non-strict custom gates and recovery `retry`/`abort` gates continue
  working unchanged.
- **In-flight runs**: already-started v3 runs continue using their saved
  workflow snapshot; new runs automatically use the updated `workflow.yml`.

## In-place switch to Role-based SDD (`checkpoint_schema: 3`, Issue #84)

This release switches Core in place to **one** runtime project Skill
(`sdd-workflow`), **six** logical Roles (`sdd-analyst`, `sdd-architect`,
`sdd-planner`, `sdd-implement`, `sdd-qa`, `sdd-cleanup`; narrowed to five Roles
in Issue #97), **fourteen** on-demand Command modules (`.sdd/commands/`;
narrowed to nine in Issue #97), and **five** on-demand `implement` guides
(`.sdd/commands/implement/guides/`). Legacy vertical-Skill distribution,
`sdd-tasks`, legacy `skill`-field request dispatch, and pre-v3 checkpoint
continuation are retired with zero compatibility shims or dual-track fallbacks.

On an approved upgrade:

1. Run `core status --json` to inspect locally modified files and any pre-v3
   `legacy_runs` (`checkpoint_schema < 3`, including v1 and v2 checkpoints).
2. Run `core install --json` (or invoke `sdd-init`):
   - Materializes `.sdd/roles/`, `.sdd/commands/` (+ 5 guides), updated
     `.sdd/contracts/` (`roles.json`, `step-request.schema.json`,
     `step-outcome.schema.json`), and the sole project Skill
     `.agents/skills/sdd-workflow/SKILL.md` (superseded internal copy removed in
     Issue #100).
   - Automatically removes unmodified managed copies of all 13 retired
     vertical Skills (`sdd-specify`, `sdd-tasks`, `sdd-implement`,
     `sdd-research`, `sdd-refactor`, `sdd-bug`, `sdd-converge`, `sdd-align`,
     `sdd-clarify`, `sdd-checklist`, `sdd-analyze`, `sdd-constitution`,
     `sdd-cleanup`), `sdd-triage`, and `sdd-wf-*` launcher Skills.
   - Preserves `.sdd/memory/`, `specs/`, `bugs/`, `refactors/`, `tests/explore/`,
     decisions, evidence, and custom user YAML/Skills/Roles untouched.
3. Verify `workflow list` contains `sdd`, `.agents/skills/sdd-workflow/SKILL.md`
   is the sole SDD runtime Skill, and `.sdd/roles/` exposes the active logical
   Roles (zero `sdd-tasks`).
4. Pre-v3 workflow runs (`checkpoint_schema` 1 or 2, or runs referencing
   `type: shell` or retired bundled workflow IDs) are surfaced under
   `legacy_runs` and rejected strictly read-only by `workflow next`,
   `workflow resume`, and `workflow complete` without mutating a single byte on
   disk. Start new work with `sdd workflow run sdd --input "goal=..."`.
5. Existing `tasks.md` files containing retired `[BUILD]` tasks remain rejected
   (`RETIRED_TASK_TYPE`) until explicitly reclassified via `sdd.tasks`
   (`sdd-planner`) to `FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, or `REFACTOR`.

## Retired workflow `type: shell` step (#78)

`ShellStep` (`type: shell`) remains removed from the workflow engine registry.
Definitions containing `type: shell` fail validation and execution explicitly,
unfinished legacy shell runs are rejected read-only, and completed historical
runs remain readable via `workflow status`, `workflow definition`, and
`workflow next` (`type: "done"`).

Repeat [connection setup](workflows/scenarios.md#connect-the-client) for each
installed client after a pin or path change. To roll back, disconnect new
handlers first, restore the previous reviewed pin and matching assets, and keep
run directories and user evidence intact.

## Project charter recovery

Run `python .sdd/scripts/python/contract_check.py check-engineering-governance --json`
after upgrading. Keep the original charter and decision files together.
Legacy approvals without evidence binding the complete policy do not
establish `RATIFIED`. Restore a verifiable approved pair from project
history. If no such pair exists, preserve the old records and have the
maintainer explicitly reconcile the proposed policy with the original
decisions before submitting it as an unratified draft for fresh review.
Never remove decision history or substitute the stock seed as a repair.
