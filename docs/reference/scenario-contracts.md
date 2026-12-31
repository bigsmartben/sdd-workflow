# Scenario Contracts Reference

This reference defines the sole Role/Command and ownership registry
(`contracts/roles.json` v2.0), authorization, state, and evidence contracts for
the unified `sdd` workflow. All rules are backed by `.sdd/contracts/` and
checked deterministically by `.sdd/scripts/python/contract_check.py`.

## 1. Role/Command Capability Inventory and Six Asset Categories

`contracts/roles.json` (v2.0; retired `asset-ownership.json` is merged and
deleted) defines five logical Roles (`sdd-analyst`, `sdd-architect`,
`sdd-planner`, `sdd-implementer`, `sdd-qa`), nine Command modules
(`sdd.specify`, `sdd.govern`, `sdd.research`, `sdd.bug`, `sdd.refactor`,
`sdd.tasks`, `sdd.implement`, `sdd.analyze`, `sdd.converge`), and controlled
modes alongside `workflow-engine`, `human`, `explore-experiment`, and
`external-producer`. Retired actors such as `sdd-tasks`, `sdd-cleanup`, and
legacy commands (`sdd.align`, `sdd.clarify`, `sdd.checklist`,
`sdd.constitution`, `sdd.architect`, `sdd.cleanup`) are explicitly rejected.

Effective write permission for every request is the **intersection** of:
Role permission ceiling ∩ Command & mode allowlist ∩ human authorization (when
required) ∩ request scope (plus non-empty Engine assignment for
`sdd.implement`) ∩ Harness permissions.

| Asset category | Typical artifacts | Authority & versioning | Isolation & invalidation |
| --- | --- | --- | --- |
| `governance` | `.sdd/governance.json`, `AGENTS.md`, `.sdd/contracts/*.json` | `.sdd/governance.json` is the sole policy authority (`sdd-architect` via `sdd.govern(APPLY)` with full-policy `GOVERNANCE_DECISION`; installed seed is `UNRATIFIED` until approved); `sdd-init` maintains only marked static pointers in `AGENTS.md` while project prose belongs to maintainers; `.sdd/contracts/` is read-only Core policy | Only `RATIFIED` governance authorizes downstream delivery, verification, or cleanup; modifications require verified `GOVERNANCE_DECISION` and Engine re-baselining |
| `requirement_contract` | `specs/<feature>/contract.json` (v2.0), `prototype.html` (if `REQUIRED`), `uat.json` (v1.0) | `sdd-analyst` (`sdd.specify`) authors drafts and resolves clarifications atomically; authoritative once Engine persists `REVIEW_APPROVAL` binding revision + SHA-256 digests and freezes `contract.json` | `APPROVED` / `SUPERSEDED` / `ABANDONED` revisions are immutable; any byte edit invalidates approval |
| `product_implementation` | Target repository source, config, build, and migration paths | Written exclusively by `sdd-implementer` on non-empty Engine assignments (plus `sdd.implement(CLEANUP_APPLY)` deletion of approved wholly retired items) | Never imports experimental `test_assets`; code changes invalidate prior affected evidence |
| `test_assets` | Formal suites (`TST-###`) + isolated Explore experiments (`tests/explore/<EXP-###>-<slug>/`) | Formal tests written by `sdd-implementer` (`sdd-qa` never mutates code/tests); experiments are non-authoritative | Experiments require `ci_discovery: "excluded"`, `contains_sensitive_data: false`, and zero reverse imports |
| `delivery_acceptance_records` | `tasks.json` (v1.0), `DEC-###`, `EVD-###`, `acceptance.json` (`F-###`), `refactors/.../work-package.json`, `bugs/.../bug-package.json` | Version-bound execution records, QA verification evidence (`evidence/qa/`), human decisions (Engine-persisted), and triage history | Separate from `uat.json` expectations; `tasks.json` forbids runtime continuation pointers |
| `engine_runtime_state` | `.sdd/workflows/runs/<run_id>/state.json` and `.sdd/workflows/.*.lock` | Single source of truth for workflow execution (`checkpoint_schema: 4`, `data_contract_version: 3`), budgets, and deduplication | Writable exclusively by `workflow-engine`; Roles never read/write run state |

### Field-Level Write Ownership on Shared Artifacts

- **`specs/<feature>/contract.json`** (`contracts/requirement-contract.schema.json` v2.0):
  single authoritative structured requirement contract (replaces `spec.md` + v1 metadata wrapper);
  writable only by `sdd-analyst` (`sdd.specify(AUTHOR|CLARIFY)`) in `DRAFT` or `IN_REVIEW`.
  `content_digests` hashes ONLY external sibling artifacts (`uat.json` and applicable `prototype.html`);
  self-hashing `contract.json` is rejected (`SELF_REFERENTIAL_DIGEST`).
- **`specs/<feature>/uat.json`** (`contracts/uat-expectation.schema.json` v1.0):
  writable only by `sdd-analyst` (`sdd.specify(AUTHOR)`) in `DRAFT` or `IN_REVIEW`; all execution
  and signoff fields (`status`, `execution_status`, `actual_result`, `evidence`, `evidence_refs`,
  `deviation`, `signoff`, `verdict`, `executed_at`) are forbidden.
- **`specs/<feature>/tasks.json`** (`contracts/tasks.schema.json` v1.0, plus non-Feature
  `tests/explore/<EXP-###>-<slug>/tasks.json`, `bugs/<BUG-or-batch-id>/tasks.json`, and
  `refactors/<REF-###>/<vN>/tasks.json`):
  `sdd-planner` (`sdd.tasks`) is the sole writer of `phases`, task planning fields (`description`,
  `refs`, `context_refs`, `domain_ids`, `rule_ids`, `obligation_refs`, `required_conditions`,
  `depends`, `done_when`, `type`, `mode`), root planning metadata (`domain_rules_version`,
  `zero_tasks_reason`, `satisfied_by_evidence`, `planning_scope`), `verification_coverage`
  (including `verification_kind`, `domain_ids`, `rule_ids`, `participating_tasks`, and
  `not_applicable_reason`), and `research_evidence[].planning_citation`;
  `sdd-qa` (`sdd.converge(AUDIT)` / `sdd.analyze(TASK_REVIEW)`) is strictly read-only and never edits `tasks.json`;
  `sdd-implementer` (`sdd.implement`) exclusively owns `status`, `verified_evidence_refs`,
  `research_conclusion`, `verified_conditions` (`RESEARCH` only), and `research_evidence[].verified_citation` strictly on `assigned_tasks`;
  runtime continuation pointers (`assigned_tasks`, `current_batch`, `run_id`, `cursor`, `resume_from`) are forbidden.
  All writes go through controlled locked atomic field-level updates (`sdd core update` or
  `contract_check.py update-artifact` with optimistic concurrency `expected_digest` / `expected_revision`;
  the Engine alone publishes `APPROVED` with the reviewed artifact digests and decisions),
  and scoped reads use by-ID projection (`sdd core read` or `contract_check.py read-artifact`).
- **`specs/<feature>/acceptance.json`** (`contracts/acceptance-ledger.schema.json` v1.0):
  append-only JSON acceptance ledger. Engine atomically appends UAT rounds on
  `collect-uat-feedback`; `sdd-architect` (`sdd.bug(TRIAGE)`) records `F-###`
  findings without rewriting history; `sdd-implementer` appends repair
  verification links; only Engine-persisted human decisions record fix
  authorizations and signoffs; `sdd-qa` (`sdd.converge(VERIFY)`) writes only
  isolated `evidence/qa/EVD-###.json` without editing history, expectations, or
  signoffs.

## 2. Single UAT Expectation Contract and Test Promotion

`contracts/uat-expectation.schema.json` separates UAT into four layers:

1. **Expectation** (`specs/<feature>/uat.json`): `UAT-###`, role, preconditions,
   actions, expected results, pass criteria, `requirement_refs`, and exact
   `prototype_refs` (`[]` when UI is `NOT_APPLICABLE`). Written solely by
   Specify.
2. **Methods & fixtures**: stored in `test_assets` referencing `(contract_id,
   revision, UAT-###)`.
3. **Execution results & evidence**: stored in `EVD-###` records
   (`contracts/evidence-record.schema.json`) bound to `product_version`,
   `contract_ref`, and `environment`. Multiple UAT runs never mutate `uat.json`.
4. **Human signoff**: stored as an `ACCEPTANCE_SIGNOFF` record
   (`contracts/human-decision.schema.json`) with `ITEM`, `BATCH`, or `RELEASE`
   granularity.

Experimental Explore assets (`EXP-###`) transition from `EXPERIMENTAL` to
`PROMOTED` (`TST-###`) only with an explicit `promotion_record`,
`desensitized: true`, `method.reproducible: true`, explicit `contract_or_finding_refs`,
and an explicit CI tier (`routine_ci`, `nightly_ci`, or `manual_release`).
Retiring a test requires `retirement_reason` or `superseded_by`; valid failing
tests must never be deleted to hide failures.

## 3. Stable IDs, Scopes, and Cross-Version Traceability

| Prefix | Scope | Example | Rules |
| --- | --- | --- | --- |
| `vN` | Per `contract_id` | `v1`, `v2` | Monotonic; `v1 APPROVED` and `v2 DRAFT` coexist; old `APPROVED` becomes `SUPERSEDED` only when replacement is approved |
| `US#`, `FR-###`, `SC-###`, `UAT-###` | Per `contract_id` | `FR-001`, `UAT-001` | Preserved across revisions for unchanged items; `retired_ids` cannot be recycled |
| Prototype `data-spec-ref` | Per `contract_id` | `retry-entry` | Lowercase identifier; non-visual anchor linking `contract.json`, `prototype.html`, and `uat.json` |
| `T###`, `F-###` | Feature / acceptance log | `T001`, `F-001` | Append-only (`max + 1`); never renumbered across iterations or sessions |
| `EXP-###`, `TST-###`, `DEC-###`, `EVD-###`, `REF-###` | Repository | `DEC-002`, `REF-001` | Repo-unique; `REF-###` supports system-wide refactors without inventing a fake single feature |

`contract_check.py check-traceability` verifies complete reference chains
(such as `FR-###` -> `data-spec-ref` -> `UAT-###` -> `T###` -> `product_version`
-> `F-###` -> `EVD-###` -> `TST-###`) and rejects dangling IDs, starting new
deliveries on `DRAFT`/`SUPERSEDED` revisions, or evaluating a `v1` product build
against a `v2` contract revision.

## 4. Human Decisions and Minimal Cross-Session Flow

The decision schema retains the following kinds across workflow versions.

- `REQUIREMENT_CONFIRMATION` remains valid for historical workflows. New runs
  preserve an English scope baseline, original request and feedback internally.
  The snapshot digest identifies the scope reviewed by QA.
- `REVIEW_APPROVAL` freezes a reviewed revision. It records a human decision
  for UI changes or independent QA for a change without a visible interface.
- `DELIVERY_AUTHORIZATION` requires a matching review of the same revision,
  digests and compatible scope. Supply the review as `--prerequisite`. Only
  `approve-and-build` may share a gate, using distinct decision IDs and the
  same committed event. A subsequent explicit build request may reuse the
  unchanged review. A design decision alone grants no delivery authority.
- `FIX_AUTHORIZATION` — approves a specific subset (`included` vs `excluded`) of
  reproduced findings for remediation without changing requirements.
- `ACCEPTANCE_SIGNOFF` — human acceptance at `ITEM`, `BATCH`, or `RELEASE`
  granularity (`ITEM`/`BATCH` never implies `RELEASE`).
- `REFACTOR_AUTHORIZATION` — binds the reviewed package revision, included
  targets, exclusions, baselines and applicable contracts.
- `CLEANUP_CONFIRMATION` authorizes deletion of explicitly reviewed retired paths.
- `GOVERNANCE_DECISION` — ratifies repository delivery phase and major
  constitution/architecture governance amendments (`sdd-architect(APPLY)` only;
  never unlocks feature engineering).

Human authority requires a human actor and `verified_human` provenance.
The Engine records the explicit gate or user request that authorized work.
Only an independent non-UI review can use an automated QA actor. It cannot
grant implementation permission or signoff.

The Engine binds each new review event to the scope snapshot, target digest
and decision records under `decisions/events/`. Incomplete publication,
stale artifacts and divergent decision records invalidate the event.
A retry may finish the same publication without duplicating decisions.

Minimal cross-session sequence (exercised in
`tests/fixtures/contracts/minimal_cross_session.json`):

1. Session 1 (`sdd-workflow`, specify goal): `REVIEW_APPROVAL` (`DEC-001`) approves `v1`
   and ends without generating tasks or writing code.
2. A later explicit request records `DELIVERY_AUTHORIZATION` (`DEC-002`),
   references `DEC-001` and starts delivery for the unchanged revision.
3. Altering the contract or asserting a shared gate without a matching
   combined event invalidates authorization.

## 5. Three-Dimensional State Separation and Shared Run Fields

Step outcomes separate three orthogonal axes:

1. **Engine execution status**: `completed` or `failed` (`contracts/step-outcome.schema.json`).
2. **Domain outcome** (`result.outcome`): factual state per scenario (`explore`,
   `specify`, `deliver`, `accept`, `refactor`, or unified `sdd`), never encoding routing
   verbs (`CALL_*`, `INVOKE_*`, `GOTO_*`, `RUN_*`) or routing keys.
3. **Human decision state**: `NOT_REQUIRED`, `PENDING`, `APPROVED`,
   `PARTIAL_APPROVED`, `REJECTED`, `REQUEST_CHANGES`, `DEFERRED`, `ABANDONED`,
   `INVALIDATED`.

Legal and enforced rules in `contracts/scenario-state.schema.json`:

- `(completed, INFEASIBLE, NOT_REQUIRED)` is valid only with executed
  falsification or verified constraint evidence (`NOT_RUN`/`UNVERIFIABLE`
  cannot masquerade as `INFEASIBLE`).
- `(completed, READY_FOR_ACCEPTANCE, PENDING)` and `(completed, VERIFIED,
  PENDING)` are valid when all required passing evidence exists and human
  signoff has not yet occurred; `ACCEPTED` requires verified `ACCEPTANCE_SIGNOFF`.
- `execution_status == "failed"` cannot pair with conclusive outcomes.
- Shared optional `result` fields (`scope`, `evidence_refs`, `blockers`,
  `remaining_items`, `recovery_refs`, `progress`, `budget`, `side_effects`,
  `human_decision_state`) integrate directly with `#35` Engine checkpoints;
  `side_effects` entries with `status == "unknown"` flag
  `requires_side_effect_verification: true` before replay.
- Accept findings separate `finding_nature` (`MISSING`, `DEFECT`,
  `SPEC_CONFORMING`, `UNSPECIFIED`, `CONTRACT_CONFLICT`, `ENVIRONMENT`,
  `PENDING`), `reproduction_evidence` (`REPORTED`, `REPRODUCED`,
  `NOT_REPRODUCED`, `BLOCKED`), and `disposition` (`FIX`,
  `CHANGE_REQUEST`, `CLARIFY`, `ENVIRONMENT_ACTION`, `DEFER`, `NO_CHANGE`).
  A `PENDING` nature requires `NOT_REPRODUCED` or `BLOCKED` evidence and
  a `CLARIFY` or `DEFER` disposition. Keep pending findings outside the
  fix scope and verify the separate human `FIX_AUTHORIZATION` for each fix.

## 6. Evidence Contract and Shared Verification Evaluation

`contracts/evidence-record.schema.json` requires every key evidence record to
bind `subject`, `version_binding` (product version, contract revision, live file
digests), `environment` (`contains_sensitive_data: false`), `input`, `method`,
`recorded_at`, `execution_status` (`PASSED`, `FAILED`, `FALSIFIED` for
experiments only, `NOT_RUN`, `UNVERIFIABLE`), and `actual_result`. Consumers
validate structure, freshness, and binding identically regardless of `producer`.
Defect regression fixes require `before_after` (`FAILED` -> `PASSED` under
`comparable_conditions: true`). For `REFACTOR_VERIFIED` and `PHASE_COMPLETED`,
both the linked `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` must be
`PASSED` and match the refactor ID and product version under verification. A state declares these
with `domain_result.scope.object_id` and `product_version` and links the
records in `domain_result.evidence_refs`. A traceability bundle uses each
refactor's `refactor_id`, `product_version`, and `evidence_ids`.

**Shared Verification Responsibility Evaluation (Deliver / Accept / Refactor)**:
Deterministic verification across Deliver, Accept, and Refactor — contract
integrity, authorization provenance and digest checks, six-category write
ownership, evidence freshness/before-after/double-baseline checks, and 3D state
consistency — is consolidated into `.sdd/contracts/*.json` plus
`.sdd/scripts/python/contract_check.py`. Domain-specific semantic checks (UAT
execution in Deliver, reproduction and root-cause verification in Accept, and
equivalence/target judgment in Refactor) stay inside existing vertical
capabilities and workflow steps rather than pre-creating an extra `sdd-verify`
Skill before `#39`/`#40`/`#42` execute.

### `READY_FOR_ACCEPTANCE` verification exit (Deliver)

`check-state` accepts `domain_result.outcome: READY_FOR_ACCEPTANCE` only when the
state proves that the current build passes every applicable automated test. It
requires:

- `product_version`, `domain_result.scope` (`object_id` as contract ID,
  `contract_revision`, non-empty `included` list) and `human_decision_state:
  PENDING`.
- `domain_result.required_verifications`: items `{condition_ref, layer, tests?,
  evidence_refs?, not_applicable_reason?}`. `condition_ref` is a source ID (`FR-001`,
  `SC-001`, `UAT-001`, `proto:<anchor>`) optionally suffixed `/<detail>` such as
  `UAT-001/PC1`. `layer` is `UNIT`, `INTEGRATION`, `DELIVERABLE`, or
  `HUMAN_JUDGMENT` (which carries no automated verification). Only an
  `INTEGRATION` item may declare a `not_applicable_reason`. Every `FR-*`,
  `UAT-*` and `proto:` ref in scope needs a passing objective item, every `SC-*` a
  passing objective or human item, and at least one `DELIVERABLE` item must pass.
  When a scope entry names a condition-level ref such as `UAT-001/PC2`, that
  exact condition must pass rather than another item sharing the base ID.
  Conflicting `FAILED` evidence is scoped to the same `product_version`,
  `contract_id`, and `contract_revision`.
- Pass `--baseline <path>` to `check-state` (or let Deliver run read-only
  `check-deliver-exit` at `verify-deliver-exit`) to verify the state against the
  approved authorization scope, verified deliverable `product_version`, and
  Converge's independently audited `required_conditions` (`[{condition_ref,
  layer}, ...]`). Every audited condition and layer must be present and passing
  so a handoff cannot drop a required layer. `check-deliver-exit` reads
  `state_path` from `handoff-acceptance` (which must also be listed in step
  evidence) and blocks exit without re-running tests when validation fails.
- Results from the project's standard test entry, cited by `tests` (JUnit id
  `<classname>::<name>`) in `test_reports`, or by `evidence_refs` that name
  reproducible `automated_test` (or, for `DELIVERABLE`, `live_product_run`)
  `EVD-###` records. `test_reports` entries are `{report_id, path, format:
  "junit-xml", digest, product_version, contract_revision, entrypoint}`. The
  digest is re-checked and DOCTYPE or entity declarations are refused. A
  separate evidence record or screenshot is not required.

Violation codes: `INVALID_VERIFICATION_SCHEMA`, `MISSING_REQUIRED_VERIFICATION`,
`MISSING_DELIVERABLE_VERIFICATION`, `REQUIRED_VERIFICATION_FAILED`,
`REQUIRED_VERIFICATION_SKIPPED`, `CONFLICTING_VERIFICATION_RESULTS`,
`AGENT_DEPENDENT_VERIFICATION`, `VERSION_MISMATCH`, `WRONG_VERSION_REFERENCE`,
`CONTRACT_MISMATCH`, `STALE_TEST_REPORT`, `INVALID_TEST_REPORT`,
`UNSAFE_TEST_REPORT`, `HUMAN_DECISION_NOT_PENDING`. Whether a passing test truly
proves its condition and runs without an Agent is judged by Converge; `check-state`
verifies the recorded results.

**Compatibility**: Deliver workflow `3.0.0` replaces `rehearse-uat` and
`remediate-rehearse` with `verify-deliverable` and `remediate-verify-deliverable`.
A run paused under `2.0.0` finishes on its original pin or restarts. Existing
`tasks.md` files with `[UAT]` tasks remain valid.

### Typed Engineering Tasks Validation (`check-tasks`)

Under Issues #82 and #88, the broad `BUILD` task type and Markdown `tasks.md`
parsing are retired with zero compatibility execution branch. Every active task
in `tasks.json` (`contracts/tasks.schema.json` v1.0) declares one of five types
(`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`). `sdd-implementer` loads
matching internal guides on demand from `.sdd/commands/implement/guides/<type>.md`
and reads assigned tasks by ID via `sdd core read` / `contract_check.py read-artifact`.

Deterministic checks enforced by `contract_check.py check-tasks` (and the
allowlisted `validate` steps `task_assignment`, `task_completion`, and
`experiment_exit`):

- Missing type (`MISSING_TASK_TYPE`), retired `[BUILD]` (`RETIRED_TASK_TYPE`),
  or unknown type (`INVALID_TASK_TYPE`) fail closed and never default to
  `FEATURE`.
- `BUGFIX` requires at least one `F-###` ref (`MISSING_FINDING_REF`).
- `RESEARCH` may depend only on `RESEARCH`; legacy `UAT` cannot depend directly
  on `RESEARCH` (`INVALID_TASK_DEPENDENCY`).
- Task types never expand authorization scope (`OUT_OF_AUTHORIZED_SCOPE`).
  `EXPERIMENT` permits only `RESEARCH` and `DEMO`; `BUG_FIX` permits only
  `BUGFIX` and `RESEARCH`; `REFACTOR` permits only `REFACTOR` and `RESEARCH`.
- Credible `FALSIFIED` / `INFEASIBLE` / `UNRESOLVED` / `INCONCLUSIVE` research
  blocks dependent non-`RESEARCH` tasks (`INFEASIBLE_RESEARCH_DEPENDENCY`), while
  independent authorized tasks and dependent `Mode: TECH` research may proceed.
- Wrong-type evidence never substitutes (`WRONG_EVIDENCE_TYPE`):
  - `FEATURE` / legacy `UAT`: passing `test_reports` or reproducible
    `UAT_EXECUTION` / `REGRESSION_CHECK`.
  - `BUGFIX`: reproducible before-fix `FAILED` / after-fix `PASSED` regression
    bound per task ID or cited `F-###` finding(s) via `EVD-###`
    `subject.target_refs` or JUnit `test_reports` `target_tests`/`target_refs`
    (unbound JUnit pairs and shared `FR-###`-only matches never satisfy a
    `BUGFIX`; `INVALID_BEFORE_AFTER_EVIDENCE` if missing or invalid).
  - `RESEARCH`: reproducible `EXPERIMENT_RUN` (`PASSED` or `FALSIFIED`) or
    non-experiment `SOURCE_INSPECTION` (`PASSED`); `NOT_RUN`/`UNVERIFIABLE`
    yields `UNEXECUTED_EVIDENCE`.
  - `DEMO`: `PASSED` `demo_execution`/`live_product_run` with
    `demo_runnable: true` and existing safe regular-file `actual_result.artifacts`
    (scoped inside `explore_dir` for experiments; `DEMO_NOT_RUNNABLE` if missing
    or invalid). Research reports alone never complete a Demo.
  - `REFACTOR`: both passing reproducible `BEHAVIOR_BASELINE` and
    `REFACTOR_TARGET_CHECK` (`INCOMPLETE_REFACTOR_EVIDENCE` if either is missing
    or fails).
- Protected governance, contract, decision, and engine-state paths cannot be
  written (`OWNERSHIP_VIOLATION`); exploratory `RESEARCH`/`DEMO` writes stay
  strictly inside `tests/explore/<EXP-###>-<slug>/` with
  `contains_sensitive_data: false`, `ci_discovery: "excluded"`, and empty
  `reverse_imports`.

### `VERIFIED`, `READY_FOR_REACCEPTANCE` and `ACCEPTED` validation (Accept)

Accept outcomes also include `PAUSED` and `NEEDS_CLARIFICATION`. `check-state`
requires, for `VERIFIED` and `READY_FOR_REACCEPTANCE`:

- `product_version` of the fixed build, `domain_result.scope` (`object_id`,
  `contract_revision`, non-empty `included`, optional `excluded` and
  `contract_id`) and `human_decision_state: PENDING`.
- `domain_result.required_verifications` items as for Deliver, plus optional
  `finding_refs` (the `F-###` a test covers), `before_fix` (`report_id`,
  `product_version` of the earlier build, `tests`, `comparable_conditions`),
  `after_report_ids` and `regression`. `test_reports` entries may carry
  `phase`: `BEFORE_FIX` (the failing run on the earlier build, which names its
  own `product_version`) or `AFTER_FIX` (the default, bound to the fixed build).
  A `BEFORE_FIX` report is refused in Deliver.
- Every repaired `F-###` in `included` needs an automated, reproducible
  regression that failed on the earlier build and passes on the fixed build.
  One standard-entry run may cover several findings, and the native JUnit XML
  alone is enough: no `EVD-###`, screenshot or per-finding report is required.
  Manual-only, agent-dependent, missing, failed, skipped-without-pass,
  conflicting, stale and wrong-version results are rejected. Even when
  `after_report_ids` selects passing reports for coverage, all target-build
  `AFTER_FIX` reports are checked so a failing report cannot be hidden.
  Conflicting `FAILED` evidence is scoped to the same `product_version`,
  `contract_id`, and `contract_revision`.
- `uat_progress` entries (`uat_id`, `status`, `product_version`) with status
  `PENDING`, `FEEDBACK_PASSED`, `DEVIATION`, `DEFERRED`, `BLOCKED`,
  `PENDING_REACCEPTANCE` or `ACCEPTED`. An `ACCEPTED` entry is bound to the build
  it was confirmed on and never carries over to another build.

`ACCEPTED` requires `human_decision_state` `APPROVED` or `PARTIAL_APPROVED` and
a verified `ACCEPTANCE_SIGNOFF` whose target matches the exact product
(`object_id`), `contract_id`, `product_version`, `contract_revision`, scope
(`included` and `excluded`) and `scope.signoff_granularity` (`ITEM`, `BATCH` or
`RELEASE`). It rejects an old version, a wrong contract, an excluded item in
either the decision or `domain_result.scope.excluded`, overlapping
`included`/`excluded` entries, an `ITEM` or `BATCH` signoff presented as
`RELEASE`, a `RELEASE` with unresolved deferred, blocked or remaining items,
and `deliver_exit_satisfied: true`. A `RELEASE` signoff needs a
`product_release` target, verdict `APPROVE` and no excluded item.
`verify-authorization` accepts `--contract-id` and `--contract-revision` for
this binding. A passing scenario needs no `F-###`, fix authorization or
regression record.

The unified `sdd` workflow (`workflows/sdd/workflow.yml`, zero `type: shell`
steps) enforces these gates using the allowlisted built-in `validate` step:
`check-accept-entry-readiness` (`validate-accept-entry`) requires a live,
current-version, scope-matched `READY_FOR_ACCEPTANCE` engineering exit before
contract UAT begins (and `_check_accepted_state` / `check-accept-exit` re-verify
it); `check-accept-repair-exit` (`validate-accept-repair-exit`) binds verified
repair state files to authorized `F-###` scope and contract revision; and
`check-accept-exit` (`validate-accept-exit`) enforces exact three-way binding
(**raw human choice == `DEC-###` == closeout `state`**) for both standalone
(`signoff-release`, `signoff-batch`, `signoff-item`) and single-pass
(`confirm-and-signoff`) signoffs. Bare outcomes, ordinary feedback, mismatched
target IDs, or missing decisions block exit without re-running tests.

`acceptance.json` is append-only: Engine appends UAT rounds, `sdd.bug(TRIAGE)`
appends findings, `sdd-implementer` appends `repair_verification_links`, only
Engine-persisted human decisions record `fix_authorization` and
`acceptance_signoff`, deletion and `runtime_continuation_pointers` are
forbidden (the engine owns the run cursor), and earlier versions and rounds stay
in the history.

**Compatibility**: Accept workflow `3.0.0` adds `prepare-acceptance`, the
`acceptance-rounds` loop (present, collect, triage, repair, verify, re-accept),
`evaluate-round`, `confirm-signoff` and `record-signoff`, and drops the single
pass of `2.0.0`. A run paused under `2.0.0` finishes on its original pin or
restarts.

## Refactor Work Package

Use `sdd-workflow` for a single component or a staged cross-subsystem
change. The Architect reviews real callers, records findings and the basis
for exclusions, and writes `refactors/<REF-###>/<vN>/work-package.json`
from the [installed template](../../templates/refactor-template.json).
The package remains independent of the active Feature.

| Field | Meaning |
| --- | --- |
| `package_id`, `revision` | Match the directory's REF ID and revision. |
| `scope.included`, `scope.excluded` | Select target IDs and exclude targets or paths. Shared files confer no additional authority. |
| `targets.T-001` | A description, writable project-relative `paths` and one or more stable entries in `criteria`. |
| `behaviors`, `findings` | Preserve observable outcomes. Record facts, justified differences and deferred work separately from tasks. |
| `baseline_product_version`, `baseline_records` | Original build and paths to behavior and improvement observations. |
| `contracts`, `content_digests` | Approved contract paths and digests for those contracts and both baseline records. |

Each criterion names `when`, `observe`, an `operator` (`eq`, `lte` or `gte`),
the `expected` value, required `evidence` and verification `layer`. Use the full
reference in QA coverage and case bindings. For example, `T-001/AC-001`
might require zero ledger imports across three cancellation paths.
A scan observing 23 violations establishes a baseline. Five remaining
violations fail acceptance even when the scan ran successfully.
An explicitly requested second target can require P95 at most 200 ms
on a fixed dataset with 100 orders per batch and ten workers. Compare
benchmarks under the same conditions. Preserve final state, released
quantity and repeated cancellation behavior in both cases.

Independent review precedes `REFACTOR_AUTHORIZATION`. Design stops before
implementation. Ask uses the existing approval gate and build uses explicit
request authority. Supply `--refactor-package` and `--authorization` to
`setup_tasks.py --json`. In sibling `tasks.json` use included target IDs in
`refs`, the package ID for behavior, and exact coverage IDs such as
`T-001/AC-001/INTEGRATION`. Tasks and Implement can consult the same
[optional architecture and lint guide](../../templates/commands/implement/guides/refactor.md).

Both evidence kinds bind the package ID and measured build. Reference each
observation in `subject.target_refs` and key `actual_result.metrics` by its
full criterion reference, or by the REF ID for the preservation boolean.
Bind the current package and sources in post-change `source_digests`.
The common cycle rechecks conditions, assignments, proof and remaining
work on recovery. Only verified coverage can justify a zero-task plan.

### Architecture applicability

Use `affected_paths` on requirements or bug findings and `paths` on selected
targets. On any of these items, `interface_refs` can identify planned calls
before implementation. For a refactor, include each named interface's
charter contract file in `contracts` and bind its digest. This brings the
provider into review without expanding the caller's writable paths.
An existing Python caller brings in its actual dependencies. A change to a
provider also affects its consumers. For directory scopes and other
languages, review the boundary's declared dependencies.

Boundaries declare `allowed_dependencies`, `provided_interfaces` entries
(interface `id`, public `path` and authoritative `contract_ref`), and `required_interfaces`
interface IDs. Permission to depend on a subsystem does not expose its
private components. Owned Python imports provide static checks. Use project
lint and independent QA for dynamic calls and other languages.

Principles and invariants can restrict `applies_to` to source IDs, owners
or interfaces. Use `boundary_ref` with `scope` set to `SELF` or `SUBTREE` (default) and optional `interface_refs`. Omitted scope is
global. `enforced_by` names checkers and `checker_paths` binds their files.
An explicit `verification_layer` adds a test obligation. For semantic
review QA cites the rule, actual sources and contract in `governance_reviews`.
The phase and compatibility check always applies to engineering delivery.

## 7. Versioned Domain Rules Catalog and Independent QA Coverage (Issue #91)

Core ships a strictly declarative, read-only rule catalog at
`.sdd/contracts/domain-rules.json` validated against
`.sdd/contracts/domain-rules.schema.json` (Draft 2020-12, explicitly forbidding
executable keys such as `run`, `command`, `script`, `shell`, `exec`, `eval`):

- **Three classification dimensions**: Entry (primary route), **7 Requirement
  Types** (`FEATURE`, `PROTOTYPE`, `ARCHITECTURE/GOVERNANCE`, `BUGFIX`,
  `REFACTOR`, `RESEARCH`, `DEMO`), and **12 built-in Vertical Domains**
  (`DOM-WEB-UI`, `DOM-BACKEND-API`, `DOM-DATA-STORAGE`, `DOM-WORKFLOW-STATE`,
  `DOM-AUTH-PRIVACY`, `DOM-PERF-CAPACITY`, `DOM-EXTERNAL-INT`, `DOM-CLI-SDK`,
  `DOM-AI-ALGO`, `DOM-MOBILE-OFFLINE`, `DOM-INFRA-OPS`, `DOM-PAYMENT`), plus
  cross-domain rules (`XDOM-001`..`XDOM-010`), a `DOM-CUSTOM-*` fallback for
  uncataloged domains, and the unified `clarification_budget` (max 5 questions
  per round across bounded rounds, no silent default-pass on budget exhaustion).
- **On-demand read projection**: Roles query only matched domains or requirement
  types via `sdd core read --kind domain-rules --domain-id <DOM-...>` or
  `contract_check.py read-artifact --kind domain-rules`. Write attempts to
  `domain-rules` fail with `OWNERSHIP_VIOLATION`.
- **Additive v2.0 contract extensions**: `requirement-contract.schema.json` adds
  optional `summary.version_basis`, `domain_rules_version`, `scope_items[]`
  (`SCOPE-###`), `domain_assessments[]`, `cross_domain_conditions[]`,
  `open_decisions[]` (`OPEN-###`), and obligation dependency/type links
  (`depends_on`, `scope_refs`, `domain_ids`, `external_artifact_refs`).
  `sdd.specify(CLARIFY)` atomically updates editable draft `contract.json`,
  `prototype.html`, `uat.json`, and external `content_digests` in one pass
  (no separate `sync-after-clarify` step).
- **Deterministic pre-gate QA coverage (`validate_qa_coverage` / `check-qa-coverage`)**:
  enforces Layer 1/2 non-override, checklist `DESIGN`/`RECORD_REVIEW` non-BLOCKED
  status, non-empty QA evidence, live `target_digest`/`target_revision`/
  `rules_version`/`scope_snapshot_digest` freshness, independent QA domain union
  (flagging `OMITTED_DOMAIN_DETECTED` if Analyst omitted an entire domain),
  verified exemptions only (`qa_approved_exemption: true` + concrete rationale),
  specialist package essentials (`research`, `refactor` with per-criterion checks,
  `bug` separating `SPEC_CONFORMING`), and independent 100% required coverage
  across every dimension (`confirmed_scope`, `delivery_obligations`, each
  applicable `DOM-*`, `cross_domain`, `acceptance_mapping`) with zero
  global-average masking. Legacy contracts lacking domain coverage evidence
  remain readable and valid under their original version (`validate-contract`),
  while strict coverage checks return `UNVERIFIED_LEGACY`
  (`MISSING_DOMAIN_COVERAGE_EVIDENCE`) and never mark them passed.

## Deterministic Validation CLI

Run `.sdd/scripts/python/contract_check.py` (read-only; exit `0` when valid,
`1` with JSON `violations` on stdout, `2` on stderr for unreadable/unsafe
inputs). `check-state` verifies live file digests for evidence and decisions
by default.

```bash
uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  validate-contract --contract specs/001/v1/contract.json --uat specs/001/v1/uat.json --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  read-artifact --kind tasks --path specs/001/v1/tasks.json --id T001 --id T002 --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  update-artifact --kind tasks --path specs/001/v1/tasks.json --actor sdd.implement \
  --role sdd-implementer --mode EXECUTE --expected-revision 1 \
  --run-id <run-id> --request-id <request-id> --patch-file patch.json --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  verify-authorization --decision dec-002.json --required-kind DELIVERY_AUTHORIZATION \
  --object-id wrong-char-retry --version v1 --prerequisite dec-001.json --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  check-ownership --actor sdd-implementer --path specs/001/v1/uat.json --operation write --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  check-evidence --evidence evd-001.json --product-version 1.0.0 --contract-id wrong-char-retry \
  --contract-revision v1 --require-before-after --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  check-state --state state.json --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  read-artifact --kind domain-rules --domain-id DOM-PAYMENT --domain-id DOM-EXTERNAL-INT --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  check-qa-coverage --contract specs/001/v1/contract.json --qa-report qa-report.json --json

uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/contract_check.py \
  check-traceability --bundle bundle.json --json
```

### Ratified engineering decisions in Deliver

Constitution is the superior repository norm. If the owner has locked an
engineering choice, Constitution may reference the existing verified human
GOVERNANCE_DECISION record from an optional exact section:

```markdown
## Approved Engineering Decisions
- Decision: `decisions/DEC-001.json`
```

The record uses the existing decision schema (constitution object, stable
object ID/version, scope and live SHA-256 of the owning engineering artifacts).
Do not add the section to an unlocked project. Research evidence is not an
approval. Deliver validates the declared records with the read-only
contract checker at entry, before implementation and at handoff; the `validate`
steps compare the original fingerprint and reject unauthorized changes.
Implement and Converge must independently check scoped actual technology
against the records, including appropriate project-owned executable checks.
A change to the approved baseline requires a governance decision and a new
authorized Deliver run; unrelated implementation details remain autonomous.

Research snapshots and source inspection records are non-authoritative project test assets under tests/research/. Explore experiment records remain under tests/explore/.
