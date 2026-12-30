# Core Workflow-Only Target Architecture

## Status

This document records the Core design for SDD Workflow.

The target is not to redesign Spec-Driven Development (SDD), simplify its
workflow, or replace its workflow engine. The current core workflow is a frozen
behavioral baseline.

The resolved design decisions are recorded in [Design Decisions](#design-decisions).
All decisions are confirmed by the owner.

## Goal

SDD Workflow provides a Core workflow:

- preserve the current core workflow's SDD semantics, commands, artifacts,
  scripts, dependencies, behavior, and user experience, within the
  [Freeze Boundary](#freeze-boundary);
- retain the SDD Workflow workflow engine, including its state model and lifecycle;
- remove community distribution and Harness-specific implementation from Core;
- ship no user-facing system command: there is no `specify` command on `PATH`,
  and the Core engine runs on demand through `uvx`, as described in
  [Distribution and Invocation](#distribution-and-invocation);
- use a global `sdd-init` Skill, executed inside the target Harness, to
  perform project onboarding and generate any Harness-local connection needed.

In short:

> Core defines and executes the existing SDD Workflow workflow. A Harness executes
> the Skills and supplies the tools. `sdd-init` connects them.

## Non-goals

The refactor must not:

- change or simplify the current `specify -> review gate -> tasks -> implement`
  main workflow;
- remove or merge any current core instruction;
- change current command names;
- change Specify authority or extend Task and Implement beyond the
  [research task contract](#research-task-contract) and
  [centralized orchestration contract](#vertical-skill-independence-and-centralized-orchestration)
  approved below;
- replace the SDD Workflow workflow engine with Harness-owned orchestration;
- move Harness-specific adapter code into Core;
- reinterpret an extension, preset, bundle, integration, or community package
  as a core dependency.

## Frozen Core Scope

The following capability set is part of Core and must be preserved:

| Instruction | Core responsibility |
| --- | --- |
| `constitution` | Establish and update project governance and principles. |
| `specify` | Create and freeze the feature requirement contract. |
| `clarify` | Resolve ambiguity without changing accepted phase boundaries. |
| `checklist` | Generate requirements-quality review checks. |
| `tasks` | Derive traceable work packages from the frozen contract. |
| `analyze` | Check contract, task, and project consistency. |
| `implement` | Execute work packages, own the automated tests, and record verification results. |
| `converge` | Detect and resolve remaining contract-aligned work. |

The implementation must also preserve everything required by these
instructions, including:

- `workflows/speckit/workflow.yml`;
- the existing workflow sequence, dependencies, and expressions;
- current core Skill domain semantics and artifact contracts;
- `spec.md`, `prototype.html`, `quickstart.md`, and `tasks.md` contracts;
- the core artifact templates;
- prerequisite, path-resolution, and template-resolution scripts;
- constitution and feature state;
- the implementation and UAT evidence expected by the current instructions;
- every core command-to-template-to-script dependency.

## Scenario entry points (Unified Role-Based SDD — Issue #84)

Core distributes **one built-in workflow definition** (`workflows/sdd/workflow.yml`,
`workflow.id: sdd`, `entry_input: goal`, `max_steps: 200`) rendered as the
**sole shared runtime project Skill** `.agents/skills/sdd-workflow/SKILL.md`. All thirteen
legacy vertical Skills (`sdd-specify`, `sdd-tasks`, `sdd-implementer`, etc.),
`sdd-triage`, and the five former `sdd-wf-*` entries are retired with no
fallback aliases or dual-track dispatch.

Professional capabilities are organized by responsibility into **five logical
Roles** and **nine on-demand Command modules** (authoritatively
declared in `contracts/roles.json`, rendered into `.sdd/roles/*.md` and
`.sdd/commands/*.md`, plus five on-demand guides under
`.sdd/commands/implement/guides/`):

| Logical Role | Responsibility | Owned Command modules (`sdd.*`) |
| --- | --- | --- |
| `sdd-analyst` | Unified cross-domain requirement alignment, classification, targeted clarification (atomic draft update), and specification/prototype/UAT authoring | `specify` |
| `sdd-architect` | Governance proposals/updates (`.sdd/governance.json`), research/experiment JSON packages, bug triage (`bug-package.json`), refactor work packages, and read-only cleanup plans (`CLEANUP_PLAN`) | `govern`, `research`, `bug`, `refactor` |
| `sdd-planner` | Sole owner of the typed `tasks.json` DAG (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`), coverage links, and deduplicated remediation | `tasks` |
| `sdd-implementer` | Sole writer of product code, automated tests, isolated experiments/demos, confirmed retired-asset deletion (`CLEANUP_APPLY`), and task execution status/evidence fields strictly on non-empty Engine task assignments | `implement` |
| `sdd-qa` | Context-isolated independent QA: pre-freeze `SPEC_REVIEW` (emitting `qa_coverage_report`), post-planning `TASK_REVIEW`, independent `VERIFY` (`evidence/qa/EVD-###.json`), and strictly zero-write `AUDIT` | `analyze`, `converge` |

Effective per-request permissions are the intersection of the Role permission
ceiling, Command and controlled mode read/write scope, verified human
authorization, request scope (plus non-empty Engine assignment for
`sdd.implement`), and Harness permissions (sole `contracts/roles.json` v2.0
registry; `asset-ownership.json` is merged and deleted).

The unified workflow executes eight logical stages (`01` Intent & Context →
`02` Analysis & Candidate Design → `03` Spec Production & Independent QA Review →
`04` Human Confirmation, Freeze & Authorization → `05` Delivery Prep, Pre-Task
Audit & Planning → `06` Autonomous Execution → `07` Independent QA Verification &
Exit → `08` Independent Human Acceptance), plus explicit standalone `ALIGN`,
`CLEANUP`, and read-only `AUDIT` branches. Stages `05–07` contain **zero human
business decision gates**; scope expansion, contract conflicts, governance
drift, or missing decisions exit the engineering loop cleanly to upstream
review/authorization.

Non-Feature work uses isolated task directories without reading or writing
`.sdd/feature.json` or fabricating a Feature contract:

- Experiments & exploratory Demos: `tests/explore/<EXP-###>-<slug>/tasks.json`
- Bugs: `bugs/<BUG-or-batch-id>/tasks.json` (keeping stable links to `F-###`)
- Refactors: `refactors/<REF-###>/<vN>/tasks.json`

## Multi-Domain Feature Matching & Independent QA Coverage (Issue #91)

Workflow definition 5.0.0 retains the single Skill, five logical Roles and
nine Commands. The Engine snapshots scope before authoring and again for
review. Original intent, assumptions, clarifications, feedback and stable
scope IDs accompany the versioned baseline. Independent QA MUST cite the
current snapshot digest and draft digest. The historical `confirmed_scope`
coverage dimension measures baseline coverage without claiming human approval.

For UI changes the Harness opens only the localized prototype. Feedback
revises the draft and requires new QA. `confirm-prototype` freezes design
only. `approve-and-build` additionally authorizes that exact delivery.
For non-UI changes an automated review record identifies QA as the actor.
Only an explicit user request or delivery choice grants build authority.
Charter changes, cleanup, expansion and release retain separate decisions.
Readiness leaves any required human judgment pending.
The [condition and verdict contract](../docs/workflows/evidence/acceptance.md)
defines the Stage 05 to 08 checks and the transition from older runs.

- **Pure-data versioned domain rules catalog**: `contracts/domain-rules.json`
  (`contracts/domain-rules.schema.json`) defines matching signals, exclusion
  rules, reusable fact sources, clarification triggers, deliverables, and QA
  positive/negative checks for 7 Requirement Types and 12 Vertical Domains plus
  cross-domain rules (`XDOM-*`), `DOM-CUSTOM-*` fallback, and a unified
  clarification question budget. Loaded on demand via `sdd core read --kind domain-rules`
  or `contract_check.py read-artifact --kind domain-rules` without touching
  `.sdd/memory/domain.md` or introducing project-dynamic executable steps.
- **Clarification & write-boundary integrity**: latest clarified requirement
  snapshots propagate across all applicable branches (`SPECIFY`, `ARCHITECTURE`,
  `RESEARCH`, `REFACTOR`, `BUG`, `ACCEPT`, `AUDIT`, `CLEANUP`, and upstream
  re-entry). `sdd.specify(CLARIFY)` atomically updates editable draft
  `contract.json`, `prototype.html`, `uat.json`, and external `content_digests`
  in one pass (eliminating the retired `sdd.clarify` command and
  `sync-after-clarify` step).
- **Independent QA admission (`validate_qa_coverage`)** before freeze or
  specialist work-package authorization, deterministic Engine checks verify
  Layer 1/2 structural and bidirectional scope coverage, checklist
  non-BLOCKED status, non-empty evidence, live digest/revision/rules_version/gate
  freshness, independent QA domain union (`OMITTED_DOMAIN_DETECTED`), and
  independent 100% per-dimension coverage without global-average masking. Legacy
  contracts remain valid under their original version (`UNVERIFIED_LEGACY`, never
  marked passed on new domain coverage checks).

## Structured Internal Data Contracts (Issue #88)

SDD's three high-frequency internal data contracts (`contract.json` v2.0,
`uat.json` v1.0, `tasks.json` v1.0) use versioned JSON backed by JSON Schemas
(`contracts/requirement-contract.schema.json`, `contracts/uat-expectation.schema.json`,
`contracts/tasks.schema.json`) and JSON templates (`templates/{spec,uat,tasks}-template.json`)
with zero dual JSON+Markdown writes:

- **Single authoritative source**: `contract.json` v2.0 embeds all structured
  requirement fields (replacing `spec.md` + v1 metadata wrapper); `uat.json`
  replaces `uat.md`; `tasks.json` replaces `tasks.md` and omits duplicated
  manual coverage tables (derived programmatically).
- **Non-self-referential freeze boundary**: `contract.json.content_digests`
  hashes ONLY external sibling artifacts (`uat.json`, applicable `prototype.html`),
  never itself (`SELF_REFERENTIAL_DIGEST`). External `DEC-###` records bind
  live SHA-256 digests of frozen `contract.json` + external artifacts.
- **By-ID read projection & controlled atomic field-level writes**: exposed via
  Core `FileHelper` (`sdd core read` / `sdd core update`) and standalone
  stdlib-only project scripts (`contract_check.py read-artifact` / `update-artifact`)
  with OS file locks (`.sdd/locks/`), optimistic concurrency (`expected_digest` /
  `expected_revision`), active workflow `run_id`+`request_id` binding checks,
  and strict role/field ownership enforcement (`sdd-planner` planning fields vs
  `sdd-implementer` execution status/evidence on `assigned_tasks` vs `sdd-qa` read-only).
- **Upgrade preflight & read-only legacy run rejection**: `data_contract_version: 3`
  blocks `core install` preflight before writes on legacy `.md` template overrides,
  unfinished legacy/pre-v4 runs, or mixed `.md`+`.json` directories, while
  preserving completed historical projects and runs untouched. Pre-v4 runs are
  rejected read-only on `workflow next` / `resume` / `complete`.

Pre-v4 checkpoints (`checkpoint_schema < 4`, including v1–v3 runs) are
rejected read-only without conversion or continuation. User-authored custom
YAML workflows, custom Skills, and custom Roles remain preserved independently.

The global `sdd-init` Skill owns native Role instances and optional client
continuation helpers outside Core installation and orchestration. Core directly
installs and manages the shared `.agents/skills/sdd-workflow/SKILL.md` entry in
`.sdd/core.manifest.json`, remains 100% Harness-neutral, and leaves Role
execution carrier selection to the active Harness. [Scenarios](../docs/workflows/scenarios.md)
describes the user-facing protocol, stages, trust, and manual fallback.

## Research task contract

This Skill-level amendment supersedes the original two-type checklist,
earlier-ID restriction and blanket ban on reading research in Task. It applies
to Tasks, Analyze, Implement, Research and their artifact templates. Existing
legacy `[UAT]` lists remain valid; retired `[BUILD]` tasks are superseded by the
[typed engineering tasks contract](#typed-engineering-tasks-contract-issue-82)
below. Frozen Specify inputs stay unchanged.

Task alone plans work. It matches feature and repository evidence in tests/research/
and isolated Explore evidence in tests/explore/ by subject,
source refs and constraints, cites reusable findings, and schedules only
material gaps. A research question has a mode (SYS/SUB/CMP/MOD or TECH),
source refs and an observable answer condition. Evidence can satisfy several
consumers but cannot fulfill delivery, Demo, or UAT coverage. Analyze validates
this distinction and the entire dependency graph.

For example, with T007 as the highest ID, a selected T003 `FEATURE` may require
T008 CMP and then T009 TECH. Task adds edges so T003 depends on T009 and
T009 on T008. IDs remain stable. In a workflow run, the workflow definition
and engine route incremental planning (`sdd-tasks`), prerequisite
investigations (`sdd-research`), and resumed execution (`sdd-implementer`) over
structured domain results while keeping the original selection in engine
state. No other delivery or acceptance task enters scope. Task owns the task
graph, Research owns its snapshot, Implement owns checkbox completion and
verified citations in `tasks.md`, and the engine owns run checkpoints. In a
standalone invocation, each Skill checks saved evidence and reports any
remaining gap without dispatching another Skill or starting a workflow run.

Implement decides within Constitution, frozen outcomes and Harness permissions.
A conclusive negative finding completes research. Without a viable alternative,
dependent delivery remains unchecked and blocked. Independent work can continue.
No research result changes a requirement, a review decision or a UAT baseline.

## Typed engineering tasks contract (Issue #82)

The broad `[BUILD]` task type is retired with no compatibility execution branch
and no new `Delivery Mode` field. Core keeps the same five upstream spec
producers (`sdd-specify`, `sdd-research`, `sdd-refactor`, `sdd-bug`, read-only
`sdd-converge`), one `sdd-tasks`, one `sdd-implementer`, and one built-in
workflow (`workflows/sdd/workflow.yml`). Every active task declares exactly one
of five types:

| Type | Professional workflow | Completion & failure rule |
| --- | --- | --- |
| `FEATURE` | Test-first unit/integration implementation against frozen requirements & applicable prototype; real-product verification | Current-build `test_reports` or passing reproducible `UAT_EXECUTION`/`REGRESSION_CHECK`. Missing verification blocks exit. |
| `BUGFIX` | Verify root cause (`F-###`), reproduce, write failing regression first, apply minimal scoped fix, verify impact | Reproducible before-fix `FAILED` / after-fix `PASSED` automated regression proof. Root-cause invalidation or expansion stops and reports a gap. |
| `RESEARCH` | Hypothesis, controls, safe samples, isolated run/inspection, raw measurements | Reproducible `EXPERIMENT_RUN` (`PASSED` or `FALSIFIED`) or non-experiment `SOURCE_INSPECTION` (`PASSED`). Credible counterevidence completes research while blocking feasibility-dependent downstream tasks; env failures report `BLOCKED`. |
| `DEMO` | Experience goal, mock boundaries, safe samples, runnable entry & core-path walkthrough | `PASSED` `demo_execution`/`live_product_run` with `demo_runnable: true` and verified artifacts (isolated in `tests/explore/` for exploratory Demos). Research reports alone never complete a Demo. |
| `REFACTOR` | Dual pre-change baselines, live digest guard (`migration-writes.json`), characterization tests, staged migration, residual-path scan | Both passing reproducible `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` on target build. Either failing blocks the stage exit. |

Rules:

- Upstream spec producers declare delivery obligation types and criteria without
  creating tasks, assigning `T###`, or editing `tasks.md`. One research spec may
  declare both `RESEARCH` and `DEMO`. `sdd-converge` emits
  `recommended_task_type` in `REMEDIATION_SPEC_READY` items.
- `sdd-tasks` uniquely owns the mixed-type DAG. Necessary engineering prep maps
  to the primary obligation type it serves. Existing `[BUILD]` tasks must be
  explicitly reclassified by `sdd-tasks` — never defaulted to `FEATURE`. Missing
  or ambiguous type returns `NEEDS_CLARIFICATION` (or `MISSING_TASK_TYPE` /
  `RETIRED_TASK_TYPE` / `INVALID_TASK_TYPE` in deterministic checks).
- `sdd-implementer` owns the `sdd.implement` Command module with internal
  on-demand guides installed under
  `.sdd/commands/implement/guides/{feature,bugfix,research,demo,refactor}.md`.
  It loads only guides matching `assigned_tasks` and never escalates
  permissions based on task type.
- Wrong-type evidence never substitutes for a task type's required evidence.
  Task completion, technical feasibility, engineering exit, and human signoff
  are judged separately.

## Prototype delivery contract

Specify writes `contract.json` and `uat.json`. A visible change, even to a
single state in a mixed feature, requires a standalone `prototype.html`.
Use the product locale, including accessible names, and the intended final
components, typography, hierarchy, spacing and responsive layout. Follow
established design tokens and scoped design inputs. Use realistic fixtures
with local side effects only. Separate any fixture switcher from the product.

For new UI drafts declare `prototype.applicability` as `REQUIRED`, supply the
path and anchors, and record the comparison basis before evaluation. For
example, a Chinese order list might have the following `prototype.comparison`.

```json
{
  "locale": "zh-CN",
  "viewports": ["390x844", "1280x800"],
  "allowed_variation": "Export timestamp values may differ. Keep the format and position."
}
```

Viewport dimensions use CSS pixels. Derive them from supported devices.
Use "None" when no variation is intended. Never adopt a global pixel
tolerance. A timestamp exception cannot hide a changed control. For
`NOT_APPLICABLE`, give a concrete reason and omit HTML, anchors and
comparison data. Earlier approved revisions without a comparison basis
retain their original evidence contract. A revised draft needs a new review.

### Browser review and delivery evidence

Each invisible `data-spec-ref` anchor must share a requirement with each
UAT scenario that cites it. Every anchor needs a scenario. The Engine
derives the required checks from these scenarios and all declared viewports.
Stages 05–07 apply the authorized scope and exclusions to this inventory.

- **Analyze** opens the resolved HTML in a browser and follows the UAT
  actions. Verify the original intent against the reachable behavior in
  both directions. Check applicable permissions, validation, empty and
  loading states, disabled actions, success, failure, recovery, keyboard
  and focus. Return observations in `qa_coverage_report.ui_checks` bound to
  the draft digest. Review stays read-only. Report broken assets, inert
  controls, missing or invented behavior and inaccessible states as gaps.
- **Tasks** assigns each authorized UI scenario and its `proto:<anchor>`
  references to a FEATURE or DEMO task with an objective DELIVERABLE
  criterion. Separate subjective judgments stay in human acceptance.
- **Implement** verifies assigned journeys on the current build. Replace
  simulation with real integrations except for declared DEMO boundaries.
  **Converge** independently evaluates the authorized journeys, reusing
  current reports where valid. A generic passing suite cannot fill a
  missing comparison. Fix unapproved differences or seek a reviewed
  revision upstream. Keep the frozen files unchanged.

A review row includes `uat_id`, `viewport`, `locale`, `role`, `observed`,
`visual` and `behavior`. Both verdicts must be `PASSED`. After implementation,
use reproducible UAT_EXECUTION or REGRESSION_CHECK EVD records. For example,
one row in `actual_result.ui_checks` might read as follows.

```json
{
  "uat_id": "UAT-001",
  "viewport": "390x844",
  "locale": "zh-CN",
  "role": "Administrator",
  "observed": "Retry kept A103 and A105 selected. The CSV contained only these two orders.",
  "visual": "PASSED",
  "behavior": "PASSED",
  "prototype_render": "test-results/export/390/prototype.png",
  "product_render": "test-results/export/390/product.png",
  "assertion_report": "test-results/export/390/export.xml"
}
```

Bind the UAT ID and anchor refs in `subject.target_refs`. Include the frozen
contract, HTML and UAT digests in `version_binding.contract_ref.content_digests`.
The test runner supplies paired renders and executable assertion reports.
Cite those files in `actual_result.artifacts` and bind their bytes in
`version_binding.source_digests`. Record the build, environment, data profile
and reproduction steps on the EVD. Converge cites its verified records in
`evidence_records`. Missing, stale or failed comparisons block exit.

The Harness supplies browser tools. QA judges equivalence under matching
fixtures and states. For the order example, verify the downloaded rows,
retry selection and narrow-screen layout. Exercise direct requests without
permission and requests for archived rows against the actual export service.
The Engine checks traceability and freshness. It cannot infer that a control
works from a matching anchor or that an image proves a server response.

## Delivery phase and cleanup contract

The single charter is `.sdd/governance.json`. The installed template is
`UNRATIFIED`. Only a verified full-policy `GOVERNANCE_DECISION` followed by
`APPLY` establishes a delivery phase. First approval happens upstream of
formal authoring. Existing projects retain their approved policy while
a revision is being reviewed. See [governance admission](../docs/reference/agentic-sdd.md#governance-admission).

| Phase | Strategy | Obligations |
| --- | --- | --- |
| `OFFLINE_ITERATION` | In-place upgrade | Support only the latest version. Overwrite the in-use test build and rebuild owner-confirmed disposable data. Never plan legacy compatibility, migration, dual read/write, rollback, parallel deployment or mixed old/new client work. |
| `ONLINE_MAINTENANCE` | Online compatibility | Keep behavior released at or after the recorded `Compatibility Baseline` supported. Preserve historical data. Plan compatibility, upgrade and migration work when a change affects released behavior or data. |

Missing or invalid declarations require recovery. A phase change is a
MAJOR amendment. Neither phase permits deletion of unknown data or weakens
test isolation.

Specify and Tasks apply the current phase within their existing mechanisms,
and Analyze reports mismatches as HIGH findings. Tasks never schedules
standalone retirement or deletion work. Implement follows its selected tasks
unchanged; in-place edits that replace old logic are part of that work.

`sdd-cleanup` is the only Skill that deletes retired content. It runs only
on explicit invocation, at any time, never as a hook or a workflow step. It
neither calls nor is called by another Skill and needs no workflow run,
Research snapshot or constitution amendment. It reads only the constitution
phase.
It refuses to start unless the Git working tree is clean and `HEAD` is
committed, so every deletion remains recoverable from Git history. It
deletes only tracked, wholly retired items after user confirmation. It
reports partially retired contracts for a new Specify revision instead of
rewriting them. It never commits. The read-only `cleanup_check.py` reports
the clean state, the effective phase, broken Markdown links and remaining
references to retired items. Cleanup excludes the Align-only DSL corpus
`.sdd/memory/domain.md` before reading files but scans other project memory.

## Layered verification and delivery exit contract

This Skill-level and workflow amendment applies to Constitution, Tasks, Analyze,
Implement, Converge, the constitution and tasks templates, the Deliver workflow,
`scenario-state.schema.json` and `check-state`. It supersedes "Tests are OPTIONAL
except for UAT", the one-`[UAT]`-task-per-`UAT-*` rule, Implement's execution of
UAT scenarios, and the Deliver steps `rehearse-uat` and `remediate-rehearse`.
Deliver stops at `READY_FOR_ACCEPTANCE`; the independent Accept scenario owns the
human UAT.

Agents develop and maintain the automated tests. The test program executes and
judges them. Every required unit and automated integration test runs from the
project's standard test entry without an Agent session. An Agent may launch runs,
analyze reports and diagnose failures, but a test that needs an Agent to operate,
decide the next step or judge the result is unfinished and blocks the exit.

| Layer | Must cover | Exit condition |
| --- | --- | --- |
| Unit | Module business rules, state changes, normal and error branches, boundary input, recovery, affected existing behavior | Every applicable case of the owning task passes. UI `[FEATURE]` and `[DEMO]` tasks also pass real rendered verification against the prototype |
| Automated integration | Cross-module, cross-process and real-resource chains, success plus applicable failure and recovery paths, results, related state, persistence and forbidden side effects | Participating tasks exit first, then every applicable case passes with its key results and side effects asserted |
| Deliverable | The actual build starts in the declared acceptance environment with its resources, configuration, roles and safe samples and reaches the agreed entry | Usable as documented. Valid integration results for the same build, environment and entry are reused |
| Deliver | Converge compares the frozen contract, implementation, cases and actual results | Objective conditions covered, current build passes every applicable test, deliverable runs, deviations are zero |

Rules:

- Constitution carries the verification obligations. Tasks turns them into
  `Done when` conditions and `## Verification Coverage` rows (condition, source,
  OBJECTIVE or HUMAN kind, layer, responsible task). One UAT may contain both
  kinds; objective conditions are never handed to the human, and passing tests
  never replace a human decision. No test task type exists and new lists contain
  no `[UAT]` task. Legacy `[UAT]` tasks stay valid and are satisfied by passing
  results rather than manual rehearsal.
- Implement writes tests first, owns test data and standard-entry wiring, covers the
  real collaboration boundaries each task names, and verifies UI on the real product.
  Converge audits boundary coverage, business and side-effect assertions,
  discovery by the standard entry, agent-independence and the actual results on
  the current build. Analyze checks that obligations exist.
- Results are bound to the target build and reused. After a change only missing,
  invalidated or failed tests and their downstream checks rerun. A blocked
  environment leaves the verification unverified.
- The evidence is the native output of the test program or CI. No separate proof
  document is required. `check-state` accepts `READY_FOR_ACCEPTANCE` only when the
  state binds `product_version`, the contract revision and scope, lists the
  `required_verifications` per condition and layer, and cites passing
  [case reports](../docs/workflows/evidence.md) (digest-checked, no XML DOCTYPE)
  or reproducible `EVD-###` records
  for that build. It rejects missing, failed, skipped, conflicting, stale, wrong
  version or unrelated results and a human decision other than `PENDING`.
  Condition-level scope entries require an exact matching verification, and
  conflict checks match the same contract and revision. At exit, the unified
  workflow runs the allowlisted built-in `validate` step (`deliver_exit`,
  reusing `contract_check.py`) against the approved authorization scope,
  verified deliverable build version, and Converge's audited
  `required_conditions` so no handoff can drop a layer or exit with a bare
  outcome.

### Case-level evidence reuse

The Harness authorizes test execution. Core normalizes native reports and
binds cases to conditions, layers, assets and inputs. Stage 07 receives
the current Stage 06 results, including on resume. Merge independent QA
supplements by identity, rejecting conflicting records. Reuse requires
matching inputs and environment. Derived evidence preserves the original
execution and revalidates its applicability. A new build requires fresh
deliverable verification. See [the evidence CLI](../docs/workflows/evidence.md).

## Acceptance triage contract

Human acceptance can surface observations that do not match the reviewer's
expectation. Bug triage handles a batch of them against the applicable approved
contract (or records direct observations without a contract). It never changes
`spec.md`, `prototype.html`, `uat.md`, `tasks.md`, or product code.

`sdd.bug` records every observation as an `F-###` finding in
`<FEATURE_DIR>/acceptance.json` (Feature-backed acceptance) or
`bugs/<BUG-or-batch-id>/bug-package.json` (non-Feature bugs, without
touching `.sdd/feature.json`). It reproduces each finding, classifies it across
three independent dimensions (`finding_nature`, `reproduction_evidence`,
`disposition`), and analyzes root cause and escape cause for fixable findings.
It reads business code but never changes it.

| Class | Meaning | Disposition |
| --- | --- | --- |
| `MISSING` | The contract requires behavior that is absent. | Fix |
| `DEFECT` | Implemented behavior violates the contract. | Fix |
| `SPEC_CONFORMING` | Behavior matches the contract; the expectation changed. | Change request draft for Specify |
| `UNSPECIFIED` | The contract is silent or ambiguous. | Clarification questions |
| `CONTRACT_CONFLICT` | Approved artifacts contradict each other. | Clarification questions |
| `ENVIRONMENT` | Environment, device, permission, or sample-data factor. | Environment action |
| `PENDING` | Unconfirmed nature with `NOT_REPRODUCED` or `BLOCKED` evidence. | Clarify or Defer |

One human gate reviews classifications, root causes, escape causes, and
proposed fixes together. After explicit human `FIX_AUTHORIZATION`, the unified
workflow routes ALL authorized fixes through `sdd-tasks` → explicit task
assignment → `sdd-implementer` → `sdd-converge` → fresh `READY_FOR_ACCEPTANCE`
engineering exit. The `DIRECT_FIX` task-bypass path is removed. Verification
exercises each original reproduction as an agent-independent automated
regression test that failed before the fix and passes after it, plus affected
boundaries, UI rendering, or deliverable usability.

### Structured human UAT (unified `sdd-workflow`)

Formal `CONTRACT_UAT` and post-repair formal re-acceptance BOTH require a
current-version, scope-matched `READY_FOR_ACCEPTANCE` engineering exit verified
by the allowlisted built-in `validate` step (`accept_entry_readiness` and
`accept_exit`). Stale or old-version engineering exits (e.g., `1.0.0` exit after
a fix to `1.0.1`) are rejected. `DIRECT_FEEDBACK` remains allowed to record
observations, clarify, and perform authorized repairs via `sdd-bug` → `sdd-tasks`
→ `sdd-implementer`, but cannot produce a formal `ACCEPTED` signoff without a
matching `READY_FOR_ACCEPTANCE`.

- Scenarios are presented by user journey with the stable `UAT-###`, steps,
  expected results, highlighted human judgment prompts and the reliable results
  already available. The human can run one, a batch, all, or a self-selected
  re-test.
- Progress is appended to `acceptance.json` by product version, contract revision,
  round and `UAT-###` (`PENDING`, `FEEDBACK_PASSED`, `DEVIATION`, `DEFERRED`,
  `BLOCKED`, `PENDING_REACCEPTANCE`, `ACCEPTED`). A session can pause and resume
  from the unfinished items. The engine owns the run cursor and `uat.md` stays
  byte-identical.
- Only a deviation is allocated an `F-###` linked to its `UAT-###`. Passing
  scenarios need no finding, fix authorization or regression record, and an
  unknown escape cause is recorded as `unknown`. Only items named in a human
  `FIX_AUTHORIZATION` are repaired. A wider scope needs a new authorization.
- All authorized repairs go through the single `sdd-tasks` → `sdd-implementer`
  chain (no `DIRECT_FIX` bypass). Each deterministic defect gets a regression
  test at the lowest applicable layer that fails before the fix and passes after
  it from the standard test entry without an Agent. Manual reproduction is
  diagnostic only.
- Verification runs by impact scope and is traced by finding. One standard-entry
  run on the fixed build can cover several findings, and valid native test or CI
  output (`test_reports`) is reused instead of re-running per finding. An
  unchanged resume reruns nothing valid. After a change only missing,
  invalidated or failed checks and their downstream checks rerun.
- After a verified repair achieves a fresh current-version
  `READY_FOR_ACCEPTANCE`, only the affected scenarios return for human
  re-acceptance with the fixed version, the before and after regression
  references and the impact scope. Earlier versions stay in the history and a
  signoff is never copied to a new version. Several feedback and re-acceptance
  rounds are allowed in one run.
- With no deviation the run goes straight to the human conclusion. A single
  message that explicitly states a signoff bound to a version and scope is
  recorded once with its feedback. Ordinary feedback, silence, passing automation,
  unresolved deferred items, or an `ITEM` or `BATCH` signoff never produce a
  `RELEASE` `ACCEPTED`.

`check-state` accepts `VERIFIED` and `READY_FOR_REACCEPTANCE` only when the
target build passes the recorded standard-entry results (native `test_reports`
alone or with `EVD-###`) and `human_decision_state` stays `PENDING`. Conflict
checks inspect every target-build `AFTER_FIX` report even when
`after_report_ids` selects passing reports. It accepts `ACCEPTED` only for a
verified human `ACCEPTANCE_SIGNOFF` that matches the exact product, contract,
`product_version`, `contract_revision`, scope (no exclusions for `RELEASE` in
either the decision or the state), `signoff_granularity`, and a live
current-version, scope-matched `READY_FOR_ACCEPTANCE` engineering exit. The
allowlisted built-in `validate` step (`accept_exit` and `accept_repair_exit`)
verifies that the raw human gate choice (for both single-pass
`confirm-and-signoff` and standalone `confirm-signoff`), the `DEC-###` record,
and the closeout state agree on granularity, exact `UAT-###` set, version, and
contract revision (for example, `signoff-item UAT-001` recorded as `UAT-002` is
rejected). Pre-upgrade checkpoints are rejected read-only and never resumed.

## Vertical Skill independence and centralized orchestration

Vertical Skills remain independent in control flow and caller identity. Only
Workflow Definitions (`workflows/*/workflow.yml`) and the Workflow Engine own
cross-Skill sequencing, conditional routing, bounded evidence loops,
no-progress termination, and human gates:

| Layer | Responsibility |
| --- | --- |
| Workflow Definition | Exclusively declares cross-Skill order, conditions, bounded loops, retries, no-progress keys, and human review gates. |
| Workflow Engine | Evaluates declared transitions, validates domain-result envelopes, and persists requests, checkpoints, attempts, and loop progress fingerprints without hardcoding SDD business judgments or launching agents. |
| Workflow Skill / Harness | Drives `workflow run / next / complete / resume`, verifies produced artifacts, and reports actual execution status and domain results without inventing routing. |
| Vertical Skill | Validates preconditions, performs domain judgment and work, writes authorized fields of owned artifacts, and reports a factual domain result without identifying its caller, naming a next executor, or dispatching another Skill directly or through the Harness. |

Vertical Skill instructions distinguish three categories:

1. **Explanatory references (preserved)** — artifact ownership statements,
   upstream/downstream phase boundaries, missing-prerequisite explanations
   when a standalone call stops without dispatching work, and invocations of
   internal `.sdd/scripts/python/` tools.
2. **Domain judgments (preserved in vertical Skills)** — precondition checks,
   coverage/freshness/anchor/graph validation, feasibility evaluation,
   authorized artifact updates, and producer-agnostic evidence acceptance.
   Identical inputs and repository artifacts yield the same domain result in
   both standalone and workflow invocations.
3. **Runtime caller-identity coupling and nested dispatch (prohibited)** —
   branching on who invoked the Skill, asking the Harness to invoke another
   Skill while keeping an open request, storing ephemeral session-recovery
   pointers inside `tasks.md`, embedding routing directives (`next_skill`,
   `CALL_RESEARCH`) inside domain results, and static frontmatter `handoffs`.

Collaboration across vertical Skills uses three contracts:

- **Artifact contract**: durable domain facts with explicit authority,
  producer-agnostic validity checks, and field-level write ownership. In
  `tasks.md`, the task graph (`sdd-tasks` exclusively — `sdd-converge` is
  read-only and emits remediation specifications instead of editing `tasks.md`),
  task completion checkboxes (`sdd-implementer` only), and durable research
  citations (`sdd-tasks` and `sdd-implementer`) are separated from Engine run
  checkpoints (`.sdd/workflows/runs/`). `.sdd/memory/domain.md` remains
  isolated to explicit `sdd-align` invocations.
- **Input contract**: scope/selection, target task IDs, constraints, and
  evidence references passed through the existing request `args` without
  mandatory intermediate request files.
- **Domain result contract**: separates Harness execution status
  (`completed` vs `failed`) from domain outcome codes (`COMPLETE`,
  `NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, `PARTIAL`,
  `BLOCKED`, `TASKS_READY`, `EVIDENCE_REUSED`, `FEASIBLE`, `INFEASIBLE`,
  `UNRESOLVED`, `EVIDENCE_READY`, `INCOMPLETE`, `RATIFIED`, `UNCHANGED`,
  `CONVERGED`, `TASKS_APPENDED`, `EXISTING_TASKS_PENDING`, `FIX_REQUIRED`,
  `NO_FIX_REQUIRED`). Identifying `NEEDS_EVIDENCE` or concluding `INFEASIBLE`
  is a `completed` Skill execution whose domain outcome drives workflow
  routing rather than silently certifying feature delivery.

## Unified Scenario Contracts (Epic #36 / #44)

Under Epic `#36` and cross-cutting contract foundation `#44`, the five
independent scenario workflows (`explore`, `specify`, `deliver`, `accept`,
`refactor`) and `govern` share one machine-verifiable protocol installed under
`.sdd/contracts/` and checked deterministically by
`.sdd/scripts/python/contract_check.py`:

- **Capability inventory & six asset categories**
  (`contracts/roles.json` v2.0; merged retired `asset-ownership.json`):
  separates `governance`, `requirement_contract`, `product_implementation`,
  `test_assets`, `delivery_acceptance_records`, and `engine_runtime_state` with
  field-level ownership, project-layout neutrality, strict
  `.sdd/workflows/runs/` isolation for the Workflow Engine, and isolated
  `tests/explore/` storage excluded from routine CI.
- **Expectation vs. fact & versioned contracts**
  (`contracts/requirement-contract.schema.json`,
  `contracts/uat-expectation.schema.json`): freezes `uat.md` as the single
  expectation-only UAT contract authored solely by Specify. Execution results,
  evidence, deviations, and human signoffs are forbidden inside `uat.md` and
  recorded separately in version-bound `EVD-###` evidence records and `DEC-###`
  decision records. Approved `v1` and draft `v2` revisions coexist without
  mutating `v1`.
- **Content-bound human authorization**
  (`contracts/human-decision.schema.json`): requires verified human provenance
  (`actor.actor_kind == "human"` and `source.trust_level == "verified_human"`),
  target revision, scope/exclusions, and live SHA-256 digests. Content hash
  integrity alone never substitutes for human authority, and `REVIEW_APPROVAL`
  never authorizes delivery (`DELIVERY_AUTHORIZATION`), requirement change
  (`FIX_AUTHORIZATION`), or full-release acceptance (`ACCEPTANCE_SIGNOFF`).
- **Three-dimensional state & evidence separation**
  (`contracts/scenario-state.schema.json`,
  `contracts/evidence-record.schema.json`, `contracts/step-outcome.schema.json`):
  separates Engine execution status, scenario domain outcome, and human
  decision state; adds generic optional protocol fields (`scope`,
  `evidence_refs`, `blockers`, `remaining_items`, `recovery_refs`, `progress`,
  `budget`, `side_effects`, `human_decision_state`) shared with Engine
  checkpoints; and requires producer-agnostic evidence checks.

Per `IMPL-01`, the following earlier frozen baseline constraints are explicitly
superseded as each scenario cuts over in Epic `#36` (with `#44` publishing the
authoritative contract definitions and deterministic checks first, while keeping
existing bundled `speckit` workflows functional until `#37`–`#42`):

| Superseded frozen constraint | Replacement under Epic `#36` / `#44` | Rationale |
| --- | --- | --- |
| `quickstart.md` combines UAT expectations with Implement execution fields (`Status`, `Actual Result`, `Evidence`, `Deviation`) | Expectation-only `uat.md` authored by Specify; version-bound `EVD-###` evidence records and `ACCEPTANCE_SIGNOFF` records stored separately (cutover in `#38`/`#39`) | Prevents repeated UAT or delivery runs from mutating or invalidating approved expectations |
| `speckit` couples spec review approval (`review-spec`) directly to task generation and coding | Separate `REVIEW_APPROVAL` (ends Specify) and explicit `DELIVERY_AUTHORIZATION` (starts Deliver across sessions) | Confirming how the product should work does not authorize immediate implementation |
| Explore outputs stored under `.sdd/memory/research/` | Explore demos, samples, benchmarks, and conclusions stored in isolated `test_assets` (`tests/explore/`) excluded from routine CI until promoted (cutover in `#37`) | Keeps experimental code/artifacts isolated from project memory, formal contracts, and product code |
| `acceptance-template.md` mixes `SUSPENDED` into finding class | Three-dimensional Accept finding model (`finding_nature` × `reproduction_evidence` × `disposition`, cutover in `#40`) | Distinguishes inability to reproduce from whether a behavior violates the contract |

See [Scenario contracts](../docs/reference/scenario-contracts.md) for the
normative schemas, ownership matrix, and CLI validation reference.

## Freeze Boundary

Core distributes thirteen atomic Skills plus one unified workflow Skill entry
(`sdd-workflow` rendered from `workflows/sdd/workflow.yml`):

- **Five upstream spec producers**: `sdd-specify`, `sdd-research`,
  `sdd-refactor`, `sdd-bug` (replacing `sdd-triage`), and `sdd-converge`
  (read-only review and remediation specification).
- **One midstream planner**: `sdd-tasks`.
- **One downstream executor**: `sdd-implementer`.
- **Six auxiliary Skills**: `sdd-constitution`, `sdd-align`, `sdd-clarify`,
  `sdd-checklist`, `sdd-analyze`, and `sdd-cleanup`.

`sdd-align` maintains the project-owned repository DSL corpus
`.sdd/memory/domain.md` after confirmed alignment and outputs structured
Requirement/Solution DSL alignment contracts strictly on explicit invocation
(not loaded or updated by other Skills); `sdd-research` produces
Constitution-governed, non-authoritative research snapshots across four
architectural granularities (`SYS/SUB/CMP/MOD`: Data Models, API Contracts,
Interface Sequence Diagrams, and test/coverage blind spots) plus orthogonal
technical option evaluation (`TECH`), experiment specifications for Tasks, and
post-experiment feasibility conclusions; `sdd-refactor` produces dual-baseline
refactor specifications and work packages without editing code or tasks;
`sdd-bug` writes append-only `F-###` acceptance/bug findings and reproduction
evidence without editing code or tasks; `sdd-converge` performs read-only
convergence review and emits `CONVERGED` or structured remediation specs
without editing `tasks.md` or code; `sdd-cleanup` follows the
[delivery phase and cleanup contract](#delivery-phase-and-cleanup-contract).
`sdd-align` and `sdd-cleanup` never appear as automatic workflow steps or
hooks.

For `constitution-sync`, Constitution sets scope and evidence gates and owns
ratification. Research maintains the repository snapshot and project-owned
inspection record per scope. The read-only `research_evidence.py` compares
recorded anchors and digests with the working tree, propagates invalidations
and computes coverage. Research performs the semantic review. Constitution
checks provenance and decisive source anchors without checking producer
identity. In the `govern` workflow, the engine routes `NEEDS_EVIDENCE` to
Research and pauses at a human gate for `NEEDS_DECISION`; in standalone
invocation, Constitution accepts valid existing evidence or stops fail-closed
reporting the exact gap without dispatching Research. Only production code
and executable configuration establish observed facts.

"Unchanged" means unchanged SDD semantics, not byte-identical files. Core
removes community hooks and ships one Python implementation of its project
scripts.

Frozen:

- the eight command names and their `sdd.<name>` operation names;
- the `speckit` workflow's initial four top-level steps (`specify`,
  `review-spec`, `tasks`, `implement`), command references, gate message,
  gate options, `verdict_input`, and `on_reject` behavior, with post-`implement`
  gap resolution activating only when `implement` reports an incomplete domain
  outcome;
- every domain obligation in the eight command templates, subject to the
  research task, prototype delivery, delivery phase and cleanup, layered
  verification, and
  centralized orchestration contracts above and the removable blocks listed
  below;
- the `spec.md`, `prototype.html`, `quickstart.md`, `tasks.md`, constitution,
  and checklist artifact templates under those contracts;
- the arguments, environment variables, exit codes, and JSON output of the
  Python core scripts.

Removable, because they exist only to connect Core to removed subsystems or
superseded prompt-owned routing:

- static `handoffs` declarations in command frontmatter, rendered `## Handoffs`
  blocks, caller-identity branches, and nested Harness-dispatch instructions in
  vertical Skill templates once workflow definitions own those transitions;
- the "Check for extension hooks" blocks (`before_*` and `after_*`) and every
  `.specify/extensions.yml` reference in the original command templates;
- the note in `specify.md` that a `before_specify` hook from the git extension
  creates the feature branch;
- the legacy `.specify/presets/<id>/templates/` and
  `.specify/extensions/<id>/templates/` layers of template resolution. The
  project-local `.sdd/templates/overrides/` layer and the Core template
  layer remain;
- `requires.integrations`, `inputs.integration`, and per-step `integration:`
  fields in `workflows/speckit/workflow.yml`. Removing them bumps the workflow
  `version`; its `id`, steps, and usage stay the same;
- recovery hints in script error messages that name removed commands or
  layers, such as `run 'specify init'` and the presets/extensions locations in
  the `setup-tasks` scripts. They point to `sdd-init` instead. Exit codes
  and JSON output stay unchanged.

Older pins keep their original runtimes. On upgrade, the installer removes
obsolete scripts only when managed and unmodified, unless explicitly forced.

## Workflow Engine Boundary

The SDD Workflow workflow engine remains a first-class Core component. It continues
to own deterministic orchestration:

- workflow parsing and validation;
- step registration and execution;
- expression evaluation;
- step ordering and dependencies;
- gate prompting, rejection, and approval;
- pause, checkpoint, resume, gate `on_reject: retry`, and interruption;
- loop-step (`while`, `do-while`) continuation, `on_exhausted` termination, and
  persisted `progress_key` no-progress detection;
- strict `switch` matching (`on_unmatched: fail`) and step-level `outcomes`
  whitelists;
- step status, failure propagation, and run state;
- structured results required by later steps;
- the Harness handoff request and outcome records defined in
  [Harness Execution Protocol](#harness-execution-protocol).

Within a single `implement` invocation, the Implement Skill executes ready,
unblocked tasks in its selected scope. When material evidence gaps require
incremental task planning or research snapshots, the workflow's bounded loop
dispatches `sdd-tasks`, `sdd-research`, and resumed `sdd-implementer` passes
until the selected scope reaches `COMPLETE` or halts on `BLOCKED`, `PARTIAL`,
no progress, or a human gate.

Retained built-in step types (11): `command`, `prompt`, `gate`, `validate`
(allowlisted read-only contract checks; zero arbitrary commands or paths), `if`,
`switch`, `while`, `do-while`, `fan-out`, `fan-in`, and `workflow`.

Removed step types and mechanisms: `shell` (retired by #78; rejected
explicitly on validation, execution, and unfinished-run resume while completed
history remains readable), `init` (runs integration scaffolding),
`github`, `slot` and workflow overlays (project extension points), workflow
function plugins, step and workflow catalogs, and installable step and
workflow packages.

The engine executes logical commands such as:

```text
sdd.specify
sdd.govern
sdd.research
sdd.bug
sdd.refactor
sdd.tasks
sdd.implement
sdd.analyze
sdd.converge
```

These are stable Core operation names. They are not Agent or Harness names.

## Harness Boundary

Core must not contain code that knows how to:

- install into a particular Harness;
- discover a particular Agent command directory;
- translate arguments for a particular Agent CLI;
- dispatch a process for a particular Harness;
- migrate one Harness's historical layout;
- render a Skill into every supported Agent format;
- model a Harness's events, prompts, or lifecycle.

The target Harness is responsible for:

- exposing Skills to its agent;
- running the requested Skill;
- providing its native model, tool, shell, filesystem, and permission model;
- returning a structured step outcome to the workflow engine.

The workflow engine remains the state machine. It decides what should happen
next; the Harness performs the requested work.

```text
Core Workflow Engine
    -> requests a stable Core command/Skill
Harness
    -> executes the Skill with its native capabilities
Harness
    -> returns status, output, domain result, and evidence
Core Workflow Engine
    -> checkpoints the result and advances, pauses, retries, or fails
```

## Harness Execution Protocol

Core never starts an agent process. The Harness drives the run, and the engine
hands work to it through persisted requests. In this section, `<engine>` is the
pinned engine invocation `uvx --from <source> sdd` defined in
[Distribution and Invocation](#distribution-and-invocation).

1. `<engine> workflow run sdd --input "goal=..." --json` starts a run. The
   engine executes until a step needs a Harness Role or human gate, checkpoints
   the run (`checkpoint_schema: 4`, `data_contract_version: 3`), and returns
   `status: paused` with one pending request.
2. A `command` step produces a **step request** instead of dispatching:

   ```json
   {
     "request_id": "<uuid>",
     "run_id": "<run id>",
     "step_id": "tasks",
     "kind": "command",
     "operation": "sdd.tasks",
     "role": "sdd-planner",
     "mode": "PLAN",
     "args": "<resolved args>",
     "attempt": 1
   }
   ```

   Legacy `skill` dispatch is retired with no compatibility fallback. A
   `prompt` step uses `kind: prompt` and a resolved `prompt` field instead of
   `operation`, `role`, and `mode`.
3. The Harness executes the requested logical Role (`request.role`) using its
   confirmed native instance when connected, preserving
   full Role boundaries, `operation`, `mode`, and `args`, then records the
   outcome:

   ```text
   <engine> workflow complete <run_id> --request <request_id> \
     --status completed|failed \
     --role <invoked_role> --mode <invoked_mode> \
     [--output-file <file>] [--result <json>|--result-file <file>] \
     [--evidence <path>]...
   ```

   The engine validates that the request is the run's current pending request,
   verifies `invoked_role == request.role` and `invoked_mode == request.mode`
   for built-in `sdd.*` command steps, verifies every explicit `--evidence`
   path exists on disk, preserves raw `--output-file` text in `output`, stores
   any validated
   structured domain result (`{"outcome": "<CODE>", ...}`) in `result`
   (including auto-projecting JSON `--output-file` objects that declare
   `outcome` without altering raw `output`), stores `status`, `evidence`, and
   `error` in `steps.<id>.output`, checkpoints, and continues until the next
   pause or the end of the run.
4. A gate pauses exactly as today (strictly outside Stages 05–07). The Harness
   shows the gate message to the user and passes only the user's decision back
   with `<engine> workflow resume <run_id> --gate-response "<gate_id>=<option>"`.
5. `<engine> workflow next <run_id> --json` reprints the current pending
   request, gate or step, so an interrupted Harness session can continue.

Protocol rules:

- Request ids are single-use. A stale, duplicate, wrong-role, wrong-mode,
  missing-role-evidence, unknown-outcome, or routing-polluted `complete`
  (including `next_role` or `target_role`) fails without changing run state.
- A `failed` outcome follows the existing step failure propagation (bounded by
  per-step `max_attempts`); a `completed` outcome settles execution while
  `result.outcome` drives declared workflow branches and loops.
- The engine stores evidence paths as given and delegates deterministic checks
  to allowlisted read-only `validate` steps (`verify_authorization`,
  `stage05_review_snapshot`, `validate_stage05_review`,
  `compute_task_assignment`, `evaluate_cycle`, `validate_contract`,
  `cleanup_plan_check`, governance and exit guards).
- Core holds no Harness names, per-CLI Role config formats, invocation prefixes,
  host takeover protocols, or launch commands. The Harness decides how each
  logical Role executes while preserving Role boundaries and independent
  `sdd-qa` context isolation.

## Role, Command, and Workflow Skill Rendering

Core renders three deterministic, Harness-neutral artifact sets directly from
`contracts/roles.json`, `templates/commands/`, and `workflows/sdd/workflow.yml`:

- **Core Role definitions** (`.sdd/roles/<role>.md`): five logical Roles
  (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implementer`, `sdd-qa`)
  with responsibility, permission ceilings, isolation rules, and owned Command
  index.
- **On-demand Command modules & Guides** (`.sdd/commands/<name>.md` and
  `.sdd/commands/implement/guides/<type>.md`): nine Command modules plus five
  `implement` guides. `{SCRIPT}` resolves to
  `uv run --no-project --python ">=3.11" python -X utf8 <script>`; `scripts/`,
  `memory/`, and `templates/` rewrite to `.sdd/`; `$ARGUMENTS` stays generic;
  `__SDD_COMMAND_<NAME>__` resolves to stable operation IDs
  (`sdd.<name>`). Commands are never registered as independent Skills.
- **Sole shared runtime project Skill** (`.agents/skills/sdd-workflow/SKILL.md`):
  rendered from `workflows/entry.md` + `workflows/sdd/workflow.yml`, embedding
  the deterministic Command→Role table from `contracts/roles.json` and tracked
  directly in `.sdd/core.manifest.json` (blocking on unmanaged/modified conflicts
  without `--force` and protecting `.agents` and `.agents/skills` on uninstall).
  Legacy vertical Skills (including `sdd-tasks`) are retired and rejected.
  Static command `handoffs` are omitted; cross-Skill transitions belong to
  workflow definitions and user-facing capability indexes.

The rendered Command modules do not call the engine; they call only the `.sdd/`
scripts. `core install` places `.agents/skills/sdd-workflow/SKILL.md` directly;
`sdd-init` never duplicates or rewrites it. Rendering is covered by
deterministic tests.

## Distribution and Invocation

SDD Workflow installs no system command. Users do not need `uv tool install`.
The package declares a single console script, `sdd`, for both host bootstrap
and Core operations through `uvx`.

**Host bootstrap.** The only manual step on a host machine is:

```text
uvx --from <source> sdd install [--dest <dir>]
```

- `<source>` is the package source. SDD Workflow is not published to PyPI,
  so `<source>` is a Git URL
  such as `git+https://github.com/bigsmartben/sdd-workflow@v<version>`.
- `--dest` defaults to `~/.agents/skills/`, the open Agent Skills user
  location. Users whose Harness reads another global Skill directory pass it
  with `--dest`. Core does not know any Harness-specific directory.
- `sdd install` writes `<dest>/sdd-init/SKILL.md` and bakes in a
  **pinned source**: the Git URL and resolved commit from the package's PEP 610
  `direct_url.json`. If the source cannot be resolved, for example from a
  local wheel, `--source <spec>` is required.
- Re-running `sdd install` with a newer `<source>` upgrades the global
  Skill. It never touches projects.

**Engine invocation.** Every engine and Core call uses the pinned source:

```text
<engine> = uvx --from <pinned source> sdd
```

| Command | Purpose |
| --- | --- |
| `<engine> version` | Report the Core version and pinned source. |
| `<engine> check` | Check Core prerequisites (`uv`, `git`, and a script runtime), without Agent CLIs. |
| `<engine> core sync-index` | Maintain only marked static SDD pointers in `AGENTS.md` on behalf of `sdd-init`. |
| `<engine> core install` | Materialize `.sdd/` (templates, scripts, contracts, roles, commands, workflow, governance seed) and the sole shared project Skill `.agents/skills/sdd-workflow/SKILL.md`, and record the pinned source in the Core manifest. |
| `<engine> core status` | Report installed, modified, and missing Core files against the manifest. |
| `<engine> core uninstall` | Remove unmodified Core-managed files, keeping user-modified files unless forced. |
| `<engine> workflow run / resume / status / list / info` | Existing engine commands, without integration options. |
| `<engine> workflow next / complete` | Harness handoff commands. |

Version rules:

- A project records its pinned source and engine invocation in
  `.sdd/core.json`. Until an upgrade is approved, use that source so
  the engine matches the installed Core assets.
- A newer global `sdd-init` upgrades a project only when the user runs it
  in that project and approves the upgrade, which re-runs `core install`.
- Pins use the resolved commit, so `uvx` can reuse its cache without network
  access after the first run.

The current `specify` command and its `init`, `integration`, `extension`,
`preset`, `bundle`, `workflow add/remove/update/search/enable/disable`,
`workflow catalog`, `workflow step`, artifact inventory, events, `mcp`, and
`self` commands are removed. `.sdd/` is the project directory for Core
assets and state, not a command.

## `sdd-init` Skill

Harness onboarding is performed by the global `sdd-init` Skill inside the
target Harness. It is the only Harness-facing onboarding mechanism.

`sdd-init` checks native discovery, invocation, permissions, and project
instructions. It reads `<engine> core status --json` before deciding to
install. It runs `<engine> check` and `<engine> core install` for a first
install, missing managed files, or an approved pin change. If the user
declines a pin change, it keeps the recorded engine and never installs.
An existing installation at the selected pin with no missing managed files
is reused; report modified files rather than rewriting them. Only Core
materializes the workflow, templates (including `agents-template.md`), Python
scripts, and complete Skill set.

After Core is installed, `sdd-init` runs `sdd core sync-index --json`
(reading `.sdd/templates/agents-template.md` and honoring
`.sdd/templates/overrides/agents-template.md`). Only marked static pointers in
`AGENTS.md` belong to `sdd-init`. It preserves existing project guidance,
reports possible historical summaries for human review and skips unchanged
writes. Governance content lives exclusively in `.sdd/governance.json`.

Harnesses that read `.agents/skills/` (such as Codex CLI, agy CLI, and GitHub
Copilot CLI) discover `.agents/skills/sdd-workflow/SKILL.md` directly with zero
duplicate Skill copies. Each client binds the shared Roles independently.
Keep `AGENTS.md` as the single top-level instruction source: do not duplicate it
into Harness-specific instruction files, and add only a minimal bridge pointing
to `AGENTS.md` if the Harness does not read `AGENTS.md` automatically. Preserve
unrelated instructions and obtain approval before replacing existing
customizations.

### Role contract and local instances

The versioned source of truth is each Role entry in `contracts/roles.json`.
Core validates `model_tier` (flagship, standard, fast) and `reasoning_effort`
(low, medium, high, xhigh) and renders both in the logical Role. Analyst and
Planner require flagship/high, Architect and QA flagship/xhigh, Implementer
standard/high. Fast is available for future contracts. These are capability
requirements. Only the user can settle ambiguous local tier assignments.

On each client's first connection the onboarding Skill inspects local model
IDs and supported efforts, recommends recent available models per tier and
obtains one editable confirmation. Reuse verified choices when unchanged.
The global `instances.py` helper validates every required binding against the
observed inventory. A missing model or effort blocks application. Explicit
per-Role effort exceptions retain both the requested and confirmed levels.
Model upgrades are opt-in refreshes through `sdd-init`.

One client owns five native files and one project-local record under
`.sdd/connection/<client>.instances.json`. The record holds the confirmed
tier selections, exceptions, resolved bindings, native file digests and any
required launch arguments. It belongs to the instance, outside the Core
manifest. See [native formats](../docs/installation.md#shared-entry-across-harnesses).
Plan and check are read-only. Apply and remove serialize writers per client,
preflight all five paths, reject unmanaged or changed files, and roll back
completed writes on failure. Remove instances before Core uninstall.

The active Harness uses the named instance for each command request. A client
with inheritance-only agents starts a separate session with its recorded model
and effort. Keep QA context separate from every build Role. Pause on unavailable
or inconsistent bindings. Older installations without model tiers in their contracts
retain normal logical handoff. No model catalog, selector or launch code enters
the Engine, workflow YAML or checkpoints.

Every onboarding checks Skill visibility, Core file status, workflow loading,
and `AGENTS.md` validity. An unchanged, previously verified setup needs only
these checks. For a new or changed setup, also check prerequisites and use a
separate scratch project to exercise request completion, a human gate decision,
and checkpoint recovery. Report what was verified, the `AGENTS.md` outcome, any
conflicts or unverified behavior, and how to remove only the onboarding
changes.

The Skill may generate a local connection configuration, but that configuration
must not become a Core-owned integration registry or adapter framework.

The `sdd-init` Skill source lives in the Core package. Users obtain it
only through the host bootstrap in
[Distribution and Invocation](#distribution-and-invocation).

## Dependency Rule

If a file, script, template, model, or workflow component is required for a
current Core instruction to preserve its behavior, it remains in Core.

If a component exists only to discover, download, install, render, migrate,
upgrade, or execute a contribution for a particular external ecosystem, it is
outside Core.

## Components to Preserve

The retained package contains only the following logical components:

```text
sdd-workflow-core/
  workflow-engine/
  workflows/
    entry.md
    sdd/
      workflow.yml
  skills/
    align/
    analyze/
    bug/
    checklist/
    clarify/
    cleanup/
    constitution/
    converge/
    implement/
    refactor/
    research/
    specify/
    tasks/
  templates/
  scripts/
  contracts/
```

The `sdd-init` Skill is retained as the generic onboarding entry point:

```text
skills/
  sdd-init/
    SKILL.md
    guard.py
    instances.py
    verify.py
```

They map to repository paths as follows:

| Logical component | Repository path |
| --- | --- |
| `workflow-engine/` | `src/sdd_workflow/workflows/` (engine, expressions, retained steps including `validate`, run commands) |
| `sdd` entry point, Core operations | `src/sdd_workflow/` (`command_install.py`, `command_check.py`, `command_version.py`, `core/`) |
| `workflows/sdd/` | `workflows/sdd/` (single built-in workflow, rendered as `sdd-workflow`) |
| `skills/<command>/` | `templates/commands/*.md`, rendered by Core at installation |
| `skills/sdd-init/` | `skills/sdd-init/SKILL.md`, `instances.py`, `guard.py`, `verify.py` |
| `templates/` | Versioned JSON templates (`spec-template.json`, `uat-template.json`, `tasks-template.json`, `governance-template.json`, `research-template.json`, `explore-template.json`, `refactor-template.json`, `bug-template.json`, `acceptance-template.json`) plus `agents-template.md` and `prototype-template.md` |
| `scripts/` | `scripts/python/` |
| `contracts/` | Step request/outcome schemas, six-category asset ownership matrix, requirement/UAT/decision/evidence/state schemas, Core manifest format |

## Components to Remove from Core

The following are outside the target Core boundary:

- community extensions and their catalogs;
- presets and preset composition/distribution;
- bundles and bundle catalogs;
- community workflow-step packages and their catalogs;
- built-in and external Agent/Harness integrations;
- Agent-specific Skill rendering and migration;
- Agent CLI discovery, option translation, and process dispatch;
- integration install, use, switch, upgrade, and uninstall;
- extension hooks and extension event integration;
- extension/preset resource registries;
- MCP server and MCP adapters;
- `self` installation and upgrade commands;
- authentication systems used only for external catalogs or downloads;
- remote catalog fetching, verification, caching, and installation;
- global integration state;
- command layout migration across many Agent products;
- the bundled `git`, `agent-context`, `assess`, `bug`, and `github`
  extensions, the `lean` and `constitution-sync` presets, and the `bugfix`
  and `assess` workflows;
- the artifact inventory (`artifacts/`) and extension events (`events/`);
- the `init`, `github`, and `slot` step types, workflow overlays, and workflow
  function plugins.

The git extension is not installed by default today, so removing it does not
change default Core behavior. Feature-branch creation remains a user or
Harness responsibility.

Community or Harness-specific work may exist outside Core in the future, but it
must not become a dependency of the Core Workflow.

## Reliability Model

Core reliability comes from four separate mechanisms:

| Concern | Source of reliability |
| --- | --- |
| Workflow sequence, state, pause, resume, retry, and failure | SDD Workflow workflow engine |
| File paths, prerequisites, and template resolution | Deterministic Core scripts |
| SDD phase semantics and agent guidance | Core Skills |
| Specification acceptance and unresolved ambiguity | Human review gate and explicit user decisions |

Skill instructions are not treated as a replacement for deterministic workflow
state or project-native verification. Tests, UAT, repository checks, and
recorded evidence remain the observable basis for Implement completion.

## Invariants

Every restructuring change must preserve these invariants:

1. All eight core instructions remain available.
2. The existing main workflow and command names remain unchanged.
3. The workflow engine remains responsible for state transitions and resume;
   the Harness never advances a run except through the handoff protocol.
4. `sdd-init` is the only generic Harness onboarding mechanism, and no
   SDD Workflow command is installed on `PATH`.
5. Core contains no Harness-specific adapter implementation.
6. Core contains no community extension, preset, bundle, or integration
   dependency.
7. A core command retains every template, script, and contract required for its
   existing behavior.
8. Removing Harness and community code does not change Core SDD semantics.
9. An installation completed by `sdd-init` can run every core instruction.
10. The user-facing Specify review gate remains the human governance boundary.

## Acceptance Criteria

The restructuring is complete only when:

- the current Core Workflow runs without any Agent/Harness integration package;
- the current core instruction set is fully available after `sdd-init`;
- on a host with `uv` and `git`,
  `uvx --from <source> sdd install` followed by `sdd-init` onboards a
  project, and no SDD Workflow command is added to `PATH`;
- `workflow.yml` retains its workflow content and usage within the
  [Freeze Boundary](#freeze-boundary);
- workflow gate, checkpoint, resume, retry, and failure behavior remain intact;
- a full `sdd` run completes through the Harness Execution Protocol, with
  gate approval, gate rejection, interruption and resume, and a failed step
  covered by automated tests;
- Core rendering produces the complete installed Skill set deterministically
  with the same Python commands on each platform;
- all current core templates and required scripts are available;
- Core import and packaging succeed without extension, preset, bundle,
  integration, catalog, authentication, MCP, or self-upgrade modules;
- a target Harness can install the package through `sdd-init` without
  requiring the Engine to contain Harness-specific Python code;
- onboarding never requires modifying or overwriting unrelated user
  configuration silently;
- no community or Harness-specific implementation is required to execute the
  Core Workflow.

## Design Decisions

| # | Decision | State |
| --- | --- | --- |
| D1 | Harness drives execution through the handoff protocol; Core never launches agent processes. | *confirmed* |
| D2 | The freeze covers SDD semantics; hook blocks, preset/extension template layers, workflow integration fields, and recovery hints naming removed commands may be removed. | *confirmed* |
| D3 | Core renders one Harness-neutral Skill set; `sdd-init` binds native Role instances. | *confirmed* |
| D4 | No system command. `uvx --from <source> sdd install` writes the global `sdd-init` Skill (default `~/.agents/skills/`); the same `sdd` entry point serves `version`, `check`, `core`, and `workflow`. | *confirmed* |
| D5 | Core ships one built-in workflow (`workflows/sdd/workflow.yml`, rendered as `sdd-workflow`, `entry_input: goal`) and the 11 explicit built-in step types listed above, including the allowlisted read-only `validate` step. `ShellStep` (`type: shell`) is retired (#78) and explicitly rejected for definitions and unfinished runs; completed history remains readable. | *confirmed* |
| D6 | SDD Workflow is maintained and released independently. | *confirmed* |
| D7 | `.sdd/governance.json` declares an `OFFLINE_ITERATION` or `ONLINE_MAINTENANCE` delivery phase that downstream Roles apply; explicit cleanup splits `sdd.refactor(CLEANUP_PLAN)` (read-only) and confirmed `sdd.implement(CLEANUP_APPLY)`. | *confirmed (updated #97)* |
| D8 | Vertical Skills remain independent in control flow and caller identity and collaborate only through artifact, input, and domain-result contracts; cross-Skill sequencing, conditional routing, bounded evidence loops, no-progress termination, and human gates belong exclusively to Workflow Definitions and the Engine. | *confirmed* |
| D9 | The unified architecture shares normative `.sdd/contracts/` schemas, six-category field-level asset ownership (`sdd-tasks` solely writes `tasks.md` task graph; `sdd-converge` is strictly read-only; `sdd-bug` replaces `sdd-triage`; `sdd-refactor` owns refactor specs), expectation-only `uat.md`, digest-bound verified human authorization records, 3D state separation, producer-agnostic evidence checks, and deterministic validation via `.sdd/scripts/python/contract_check.py` (invoked directly by Skills or via the allowlisted `validate` step). | *confirmed* |
| D10 | Cut over in-place to the unified SDD architecture (#81): five upstream spec-producer Skills (`sdd-specify`, `sdd-research`, `sdd-refactor`, `sdd-bug`, `sdd-converge`), one midstream planner (`sdd-tasks`), one downstream executor (`sdd-implementer`, empty selection forbidden, `DIRECT_FIX` removed), six independent auxiliary Skills, and one built-in workflow (`workflows/sdd/workflow.yml`, entry `sdd-workflow`, `entry_input: goal`). Remove the five old bundled definitions (`explore`, `specify`, `deliver`, `accept`, `refactor`), their `sdd-wf-*` entries, and `sdd-triage`. Require current-version, scope-matched `READY_FOR_ACCEPTANCE` before formal UAT and post-repair formal re-acceptance, bind raw human gate choice / `DEC-###` / closeout state identically for single-pass and standalone signoff, support non-Feature task directories (`tests/explore/<EXP-###>-<slug>/tasks.md`, `bugs/<BUG-or-batch-id>/tasks.md`, `refactors/<REF-###>/<vN>/tasks.md`) without touching `.sdd/feature.json`, and reject pre-upgrade run checkpoints read-only without conversion or continuation. | *confirmed* |

## Relationship to Other Design Documents

This document is the target for the restructuring. As phases land:

- `integration.md`, `mcp.md`, `extension.md`, and `catalogs.md` describe removed
  subsystems and are deleted with them;
- `workflow-step.md` is reduced to the retained built-in step types and the
  handoff protocol;
- `shared.md`, `cli.md`, and `file-helper.md` are updated to the retained
  command surface;
- `AGENTS.md`, `CONTRIBUTING.md`, and `.github/copilot-instructions.md` stop
  indexing removed design documents.

Until a phase lands, the existing documents remain authoritative for the code
they describe.

## Final Architecture Statement

> Preserve the complete current Core Workflow and its engine. Remove all
> community distribution and Harness integration subsystems. Install no system
> command. Use the global `sdd-init` Skill, executed by the target Harness,
> to perform onboarding and generate only the minimum project-local connection.
