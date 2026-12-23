---
description: Assess the codebase against the frozen Specify contract, Constitution principles and system boundaries, and tasks, then append only uncovered corrective work for Implement.
script: scripts/python/check_prerequisites.py --json --require-contract --require-tasks --include-tasks
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Goal

Close the gap between the frozen `spec.md`, `prototype.html`, and
`uat.md` contract, the Constitution principles and system boundaries,
plus `tasks.md` and what the codebase currently implements. Assess the current
state, determine which requirements, success criteria, prototype anchors, UAT
outcomes, Constitution obligations, system/subsystem/component boundaries, and
existing tasks are unmet, incomplete, or partially satisfied, and **append only
work that is not already represented by an existing task** at the bottom of
`tasks.md` so that
`__SPECKIT_COMMAND_IMPLEMENT__` can complete it. This command MUST run only after
`__SPECKIT_COMMAND_IMPLEMENT__` has run on the current `tasks.md`, and after `__SPECKIT_COMMAND_TASKS__` has produced a complete `tasks.md`.

This is **not** a diff tool and does **not** track changes. It assesses the present state
of the code relative to the feature's artifacts — no git, no branch comparison, no history.
Architecture drift may produce a corrective or refactoring `[BUILD]` task, but
the task MUST specify the required authority and observable outcome rather than
preselecting the implementation technique, file path, or internal class design.

## Operating Constraints

**APPEND-ONLY, NEVER REWRITE**: The command's **only** write is appending a new
`## Phase N: Convergence` section to `tasks.md`. It MUST NOT:

- modify the frozen `spec.md`, `prototype.html`, or `uat.md` contract
  or its UAT expectations in any way;
- rewrite, renumber, reorder, or delete any existing task (including tasks from a prior
  Convergence phase);
- modify, create, or delete any application code — completing the appended tasks is the
  job of `__SPECKIT_COMMAND_IMPLEMENT__`.

When the codebase already satisfies everything, the command MUST leave `tasks.md`
**byte-for-byte unchanged** (no empty Convergence header) and report a clean result.

**Constitution Authority**: The project constitution (`/memory/constitution.md`)
is **non-negotiable** for its governance principles and, when present, its
`Repository Architecture` boundary map. Treat only `SYS-*`, `SUB-*`, and
`CMP-*` responsibility boundaries as architecture authority. Product and
technical contracts remain owned by the frozen feature artifacts and any
explicit design artifact; do not infer them from the constitution. Code that
violates a MUST principle or a binding boundary produces a corresponding
remediation task. Feature artifacts may reference boundaries but MUST NOT
redefine system, subsystem, or component responsibility.

If the frozen product contract and Constitution conflict, STOP the affected
assessment path, report the authority conflict, and return the issue to
`__SPECKIT_COMMAND_CONSTITUTION__`, `__SPECKIT_COMMAND_SPECIFY__`, or
`__SPECKIT_COMMAND_CLARIFY__` as appropriate. Do not invent a task that lets code
silently satisfy only one side. If the constitution is an unfilled template,
skip constitution checks gracefully rather than failing. Do not treat an open
boundary decision as an approved rule.

## Approved Refactor Work Package

When the input includes an explicit `--refactor-package`, pass its project-relative
value to `{SCRIPT}` as a separate quoted argument. On validation failure, report
`BLOCKED` without changing files. Use the returned `TASKS`, `AUTHORIZATION`,
`BASELINES`, and `CONTRACTS` in place of Feature setup. Assess the selected
migration stages against their approved scope, observable behavior, architecture
targets and current-version evidence. Apply the append-only task and deduplication
rules below to the returned `TASKS` path. Leave the Feature pointer, contracts
and code untouched. Report any unresolved authority or evidence gap before
claiming convergence.

## Execution Steps

### 1. Initialize Convergence Context

Run `{SCRIPT}` once from repo root and parse JSON for FEATURE_DIR and AVAILABLE_DOCS. Derive absolute paths:

- SPEC = FEATURE_DIR/spec.md
- PROTOTYPE = FEATURE_DIR/prototype.html (REQUIRED only, including legacy specs)
- UAT = FEATURE_DIR/uat.md
- TASKS = FEATURE_DIR/tasks.md
- CONSTITUTION = `/memory/constitution.md` (if present)
If the frozen contract or `tasks.md` is missing, STOP with a clear, actionable
message naming the prerequisite command to run (`__SPECKIT_COMMAND_SPECIFY__`
for a missing contract artifact,
`__SPECKIT_COMMAND_TASKS__` for missing tasks). Do not produce partial output.
For single quotes in args like "I'm Groot", use escape syntax: e.g 'I'\''m Groot' (or double-quote if possible: "I'm Groot").

### 2. Load Artifacts (Progressive Disclosure)

Load only the minimal necessary context from each artifact:

**From spec.md:**

- Functional Requirements (FR-###)
- Success Criteria (SC-###), including outcome and measurement-readiness work
- User Stories and their Acceptance Scenarios
- Edge Cases (if present)
- Under justified `NOT_APPLICABLE`, skip HTML and anchor checks. Keep full
  FR, SC and UAT coverage. Ignore `N/A` as a prototype ref only for scenarios
  outside the UI contract. Return conflicting UI changes or stale references
  to `__SPECKIT_COMMAND_SPECIFY__` instead of inventing UI work.

**From prototype.html (REQUIRED only):**

- Exact `data-spec-ref` anchors and visible/state behavior

**From uat.md, tests and separate EVD-### records:**

- UAT IDs, expected results, pass criteria, and source references from read-only `uat.md`
- The automated test assets and the native results of the project's standard test
  entry (test or CI output) for the current build
- Any separate current-version `EVD-###` records (deliverable checks, `REGRESSION_CHECK`)

**From tasks.md:**

- Task IDs (to compute the next ID and next phase number)
- Checkbox state and phase ownership
- Descriptions, task types, source references, dependencies, and completion
  conditions

**From constitution (if not an unfilled template):**

- Principle names and MUST/SHOULD normative statements
- Resolve the approved engineering decisions and owning artifact digests via
  `contract_check.py check-engineering-governance` (compare the Deliver run
  fingerprint if provided). Include each applicable decision as a separate
  technical obligation; check actual manifests, source, runtime configuration
  and existing declared project checks. Record evidence and exact locations.
  Return BLOCKED if the authority is invalid or changed; report a concrete
  implementation deviation as corrective work, never CONVERGED merely because
  the product UATs passed. Do not treat Research recommendations as ratified.
- If `## Repository Architecture` exists, build a boundary inventory from:
  - `SYS-*` system purpose and boundary
  - `SUB-*` subsystem responsibility and boundary
  - `CMP-*` component responsibility and boundary
- Do not interpret placeholders, template comments, or unresolved open
  boundary decisions as approved implementation obligations. Do not promote
  contract, interface, sequence, dependency, or invariant prose accidentally
  present in a legacy constitution into current architecture authority.

### 3. Build the Intent Inventory

Create an internal model (do not echo raw artifacts):

- **Requirements inventory**: one stable key per FR-### / SC-### / user-story
  acceptance scenario (for example, `US1/AC2`), every prototype anchor, every
  UAT, constitution principle that imposes a buildable obligation, and every
  resolved system boundary item.
- **Existing task map**: record every task ID, checkbox state, task type,
  exact source references, dependencies, phase, and observable `Done when`
  condition. Preserve each task's existing ownership; do not merge tasks solely
  because they share a source identifier.
- **Verification map**: for every objective condition (each FR, SC, prototype
  anchor, and UAT pass criterion) resolve the `## Verification Coverage` row, its
  layer (unit, integration, deliverable), the responsible `[BUILD]`, the concrete
  test cases in the repository, and their actual results on the current build. For
  a legacy `tasks.md` without that section, use each UAT's pass criteria with the
  FR, SC and anchor refs, and resolve any legacy `[UAT]` task. Never infer that
  new execution work is needed merely because a task is unchecked, failed,
  blocked, or stale.
- **Code-scope map**: from task references, source identifiers, the implemented
  technology actually present in the repository, boundary evidence, and
  targeted source search, derive the files/components in scope. Do not infer
  technical obligations beyond the frozen product contract, Constitution
  authority, and existing tasks.

### 4. Assess the Codebase and Classify Findings

Include every existing task in the intent inventory, regardless of checkbox state or
Convergence phase: completion claims are not evidence. Verify current behavior against the frozen contract, tasks, and constitution;
for corrective task chains, assess the resulting
behavior, not superseded implementation details. Check both unmet obligations and
implementation that contradicts, exceeds, or falls outside the stated intent.
Assess Constitution boundary items only against the code's actual system,
subsystem, and component responsibility placement and boundary behavior. Assess
contract semantics, interface compatibility, interaction order, failure
behavior, and invariants from the frozen feature artifacts or an explicit
technical design artifact, not from the constitution.

For each item in the intent inventory, inspect the current code in scope and produce a
`Finding` only where there is a gap. Classify every finding by **gap type**:

- **`missing`**: the required work is absent from the code entirely.
- **`partial`**: the work exists but does not yet fully satisfy the requirement,
  acceptance criterion, prototype anchor, UAT outcome, system boundary, or task.
- **`contradicts`**: the code does something that conflicts with stated intent or a
  Constitution MUST principle or binding boundary obligation.
- **`unrequested`**: the code contains work not called for by the frozen
  contract, Constitution authority, or tasks
  (surfaced for awareness — converge does **not** delete code, it only appends a task to
  review/justify or remove it).

Each `Finding` records: a stable id, the `source-ref` it traces to, the `gap-type`,
a severity, a short human-readable description with the evidence (the file/area
observed), and one disposition:

- **`append_build`**: no existing task adequately covers the corrective work.
- **`reuse_task`**: an existing unchecked task, or a legacy `[UAT]` task that
  must be re-executed, already covers the remaining work.

If the frozen contract, Constitution, or task authority is incomplete or
contradictory, STOP before Step 7; report the exact conflict to its owning
command and do not append implementation work that guesses how to reconcile it.

For a possible duplicate, compare exact source references and observable `Done
when` conditions; keyword similarity alone is insufficient. Reuse an existing
unchecked task when its completion condition already covers the finding. If an
existing task is checked but current evidence contradicts completion, append a
new corrective `[BUILD]` task rather than changing the old task.

**Edge cases:**

- Treat each of the following as remaining work even when the task checkbox is
  checked or an earlier run passed:
  - an objective condition with no test case at its required layer;
  - a missing assertion on a collaboration boundary, business result, related
    state, persistence, or forbidden side effect (for example, no idempotency
    assertion for a retry after a lost response, or a deleted edge case);
  - a required test that depends on an Agent to operate, decide the next step, or
    judge the result;
  - a required test that the standard entry did not discover, or that was
    filtered, skipped, or executed zero times;
  - a required result that failed, conflicts with another run, is absent, or is
    bound to another build, contract revision, or changed source (stale);
  - a test double or direct driver that bypasses the boundary it claims to cover;
  - a UI `[BUILD]` without real rendered verification against its prototype
    anchors, or with an uncorrected deviation;
  - a deliverable check that failed or was never run.
  Treat a result as evidence only when it is bound to the current contract
  revision and product version and consistent with the frozen Expected Result and
  Pass Criteria in `uat.md`. Never rewrite the UAT baseline in Converge.
  Subjective judgments are reserved for human acceptance and are never Deliver
  work.
- Reuse results that are still valid. After remediation recheck only the
  affected layers and their downstream results; never rerun unchanged suites.
- Never append a `[UAT]` task. A verification gap becomes a verification-enabling
  `[BUILD]` task whose `Done when` names the missing cases, boundaries, and
  standard-entry results. A legacy `[UAT]` task may be reused (`reuse_task`) but
  no new one is created, and `PENDING` alone never creates one.
- **Little or no code yet**: treat the entire specified scope as `missing` remaining work
  rather than failing, and reuse the original unchecked tasks that already cover it.
- **Nothing remains**: produce zero findings and follow the converged branch in Step 7.

### 5. Assign Severity

- **CRITICAL**: violates a Constitution MUST principle, explicitly binding
  system boundary rule, or a `missing`/`contradicts` gap that
  blocks baseline functionality of a P1 user story.
- **HIGH**: a `missing` or `partial` gap on a core functional requirement or acceptance
  criterion, or a material system/subsystem/component responsibility or
  boundary gap.
- **MEDIUM**: a `partial` gap on a secondary requirement, or an `unrequested` addition with
  unclear justification.
- **LOW**: minor partial gaps, polish, or low-risk `unrequested` additions.

### 6. Present the In-Session Findings Summary

Before appending anything, output a compact, severity-graded summary (no file writes yet):

## Convergence Findings

| ID | Gap Type | Severity | Source | Evidence | Disposition | Remaining Work |
|----|----------|----------|--------|----------|-------------|----------------|
| F1 | missing  | HIGH     | Constitution CMP-007 | Example: component responsibility overlaps another boundary | append_build | Restore the declared component boundary |
| F2 | partial  | HIGH     | UAT-001 | Existing scenario is still unchecked | reuse_task | Execute T042 |

**Summary metrics:**

- Requirements / acceptance criteria checked
- Prototype anchors, verification layers and UAT conditions checked
- Constitution principles and boundary IDs checked, by ID class
  (`SYS`, `SUB`, `CMP`), or "skipped — template/no repository architecture"
- Findings by gap type (missing / partial / contradicts / unrequested)
- Findings by severity
- Findings by disposition (append_build / reuse_task)

### 7. Append Convergence Tasks (or report converged)

Before writing, resolve every finding against the existing task map:

- Reuse an existing unchecked task when its exact source references and
  observable completion condition already cover the remediation. Do not append
  a duplicate.
- Reuse a legacy `[UAT]` task when one already covers the work. Never append one.
- Confirm that no unresolved authority conflict remains; never convert one into
  guessed implementation work.
- Group uncovered findings into the smallest set of independently deliverable
  `[BUILD]` work packages. Multiple exact source references may share one task
  only when one observable `Done when` condition demonstrably closes every
  referenced finding; repeated symptoms MUST NOT become duplicate tasks.
- Append only `append_build` findings. A prior task with a checked state does not
  satisfy the finding when present-state evidence proves that the obligation
  remains unmet.

**If at least one `append_build` finding remains** (`tasks_appended` outcome):

Append to the **end** of `tasks.md`, per the append contract:

1. Scan all existing task IDs; let `M` be the maximum. Determine the next phase number `N`
   (highest existing phase + 1).
2. Write a single new section header `## Phase N: Convergence`.
3. Emit one checklist item per distinct uncovered remediation, ordered
   CRITICAL/HIGH first, assigning zero-padded IDs
   `T{M+1:03d}, T{M+2:03d}, …`:

   ```markdown
   - [ ] T042 [BUILD] <imperative description> | Refs: <source-ref> | Depends: none or task IDs | Done when: <observable condition> (<gap-type>)
   ```

   `<source-ref>` traces the task to its origin: e.g. `FR-003`, `SC-002`,
   `US1/AC2`, `proto:account-form`, `UAT-001`, `Constitution II`,
   or `Constitution CMP-007`.

   `<gap-type>` is one of `missing`, `partial`, `contradicts`, `unrequested`.

   Constitution-violation tasks MUST be emitted first and described as
   `CRITICAL`.
4. All appended Convergence tasks MUST use `[BUILD]`. Do not create a
   `[UAT]` task. Complete the corrective `[BUILD]` task first; then its
   verification is rerun through the standard test entry as a separate next
   action. Describe the authoritative outcome and evidence, not a guessed
   refactoring technique, file path, framework, or internal design.
5. Never reuse or renumber existing IDs. If a prior Convergence phase exists, add a new,
   separately-numbered one below it — do not touch the old one.

**If findings remain but every one is a `reuse_task` and no append is needed**
(`existing_tasks_pending` outcome):

- Do **not** modify `tasks.md` and do not create an empty Convergence phase.
- List the exact existing task IDs to execute or re-execute, including any
  legacy `[UAT]` task IDs when re-execution is required.
- Report why no new task was appended.

**If there are no actionable findings** (`converged` outcome):

- Do **not** modify `tasks.md` at all — no empty phase header.
- Report: **"Converged - the implementation satisfies the frozen Specify
  contract, Constitution authority, and tasks."**
- Include the summary counts of what was checked.

### 8. Domain Result Contract

Produce identical domain results for the same inputs and repository state
regardless of caller; never branch on caller identity, invoke another Skill,
start or advance a workflow run, or emit routing fields (`next_skill`,
`next_command`, `next_step`, `dispatch`, `invoke`, `target_skill`):

- `TASKS_APPENDED` (`tasks_appended`): state how many `[BUILD]` tasks were
  appended under which `Convergence` phase in `tasks.md` and which verification
  results (and any legacy `[UAT]` task IDs) remain pending (owned by
  `__SPECKIT_COMMAND_IMPLEMENT__`).
- `EXISTING_TASKS_PENDING` (`existing_tasks_pending`): list the exact existing
  unchecked or failed task IDs (owned by `__SPECKIT_COMMAND_IMPLEMENT__`)
  without appending duplicate Convergence tasks.
- `CONVERGED` (`converged`): report zero remaining gaps against the frozen
  Specify contract, Constitution principles and boundaries, and `tasks.md`.
  Include `required_conditions` listing each independently audited
  `{condition_ref, layer}` obligation in scope (with `not_applicable: true` only
  for justified `INTEGRATION` items) so the exit check verifies every required
  layer without adding a duplicate evidence document.
- `CONTRACT_CONFLICT`: approved `spec.md`, `prototype.html`, `uat.md`, or
  Constitution contain conflicting rules blocking correctness judgment; stop
  affected assessment without guessing corrective tasks.
- `BLOCKED`: prerequisite contract artifacts or `tasks.md` are missing or
  structurally invalid.
