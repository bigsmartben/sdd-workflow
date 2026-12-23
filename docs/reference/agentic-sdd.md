# Agentic SDD: Native Roles and Command Modules

SDD Workflow exposes **one runtime project Skill** (`sdd-workflow`) and organizes
all professional capabilities into **six native Harness Roles** and **fourteen
on-demand Command modules** (authoritatively declared in `contracts/roles.json`,
installed under `.sdd/roles/` and `.sdd/commands/`, with five `implement` guides
under `.sdd/commands/implement/guides/`). For a guided workflow run, see the
[quickstart](../quickstart.md), [Core overview](../overview/core.md), and
[workflow scenarios](../workflows/scenarios.md).

Users express goals through `sdd-workflow` without picking Roles or vertical
Skills. The Workflow Engine orchestrates eight logical stages (`01` Intent →
`02` Analysis & Candidate Design → `03` Spec Production & Independent QA Review →
`04` Human Confirmation & Authorization → `05–07` Autonomous Planning,
Execution, QA Verification & Exit → `08` Independent Human Acceptance), plus
explicit standalone `ALIGN`, `CLEANUP`, and read-only `AUDIT` branches.

## Native Roles and Command Modules

After `sdd-init`, the Harness registers these six native Roles and maps the
fourteen on-demand Command modules exclusively as follows (retired vertical
Skills including `sdd-tasks` are no longer distributed):

| Command (`speckit.*`) | Owning Role | Controlled Modes | Core Responsibility |
| --- | --- | --- | --- |
| `speckit.specify` | `sdd-analyst` | `CLASSIFY`, `AUTHOR` | Read-only intent/obligation classification; unified spec, prototype, UAT, and author self-check authoring |
| `speckit.align` | `sdd-analyst` | `ALIGN` | Explicit-only domain terminology alignment and `.sdd/memory/domain.md` DSL maintenance |
| `speckit.clarify` | `sdd-analyst` | `CLARIFY` | Cross-domain ambiguity resolution into editable draft specs |
| `speckit.research` | `sdd-analyst` | `INVESTIGATE`, `EVALUATE`, `ARCHIVE` | Source grounding (`SYS/SUB/CMP/MOD`), `TECH` evaluation, experiment/demo specs, and QA-backed conclusions |
| `speckit.bug` | `sdd-analyst` | `TRIAGE` | Append `F-###` findings, reproduction evidence, root/escape causes, and fix packages |
| `speckit.refactor` | `sdd-analyst` | `SPECIFY` | Behavior-invariance & target-property dual baselines and refactor work packages |
| `speckit.constitution` | `sdd-architect` | `PROPOSE`, `APPLY` | Candidate governance amendments (`PROPOSE`) and ratified `.sdd/memory/constitution.md` updates (`APPLY`) |
| `speckit.architect` | `sdd-architect` | `PROPOSE`, `APPLY` | Pre-freeze candidate product/system architecture (`PROPOSE`) and ratified `AGENTS.md`/`user-case.md`/`blueprint.md` sync (`APPLY`) |
| `speckit.tasks` | `sdd-planner` | `PLAN`, `REMEDIATE`, `PREREQUISITES` | Sole owner of the typed `tasks.md` DAG (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`) and deduplicated remediation |
| `speckit.implement` | `sdd-implement` | `EXECUTE` | Sole writer of product code, formal tests, isolated experiments/demos, and task checkboxes on non-empty Engine assignments (loads matching guides only) |
| `speckit.checklist` | `sdd-qa` | `DESIGN`, `RECORD_REVIEW` | Unchecked QA quality checklists and version-bound QA review conclusions |
| `speckit.analyze` | `sdd-qa` | `SPEC_REVIEW`, `TASK_REVIEW` | Strictly read-only pre-freeze spec review (zero `tasks.md` required) and post-planning coverage audit |
| `speckit.converge` | `sdd-qa` | `VERIFY`, `AUDIT` | Independent deliverable/baseline verification (`VERIFY`) and strictly read-only convergence audit (`AUDIT`) |
| `speckit.cleanup` | `sdd-cleanup` | `PLAN`, `APPLY` | Explicit-only retired tracked asset deletion from a clean Git tree after human confirmation |

## `sdd-align`

Invoke Align directly; it needs no feature or active run. Align serves two
purposes on explicit invocation:

1. **Maintain the repository DSL corpus (`.sdd/memory/domain.md`)**: records
   confirmed, cross-feature reusable domain symbols as structured Markdown
   tables covering `ACT-*` (Actors), `ENT-*` (Entities & States), `OP-*`
   (Actions / Operations), `UI-*` (Surfaces & Controls), Constitution
   `SYS/SUB/CMP` boundary references (by ID only, never duplicating
   Constitution prose), and `Deprecated & Disambiguation` mappings. Supports
   both incremental updates after confirmed alignment and an explicit
   bootstrap/sync pass that drafts candidate entries as `DRAFT` for user review.
2. **Output structured DSL alignment contracts**: uses `align-template.md`
   (overridable under `.sdd/templates/overrides/`) to produce a structured
   **Requirement Alignment Contract** (what the user experiences) and/or
   **Solution Alignment Contract** (how components deliver the same `UseCase`),
   with explicit `[NEW: ...]`, `[CONFLICT: ...]`, `[CANDIDATE]`, and
   `[ASSUMPTION]` markers plus `Status: DRAFT | ALIGNED`.

Align is strictly opt-in and isolated: `.sdd/memory/domain.md` is read and
updated **only** when the user explicitly invokes `sdd-align`. Ordinary
conversation and other Skills do not load or update it, avoiding intrusion on
general-domain descriptions elsewhere. Before saving confirmed changes, Align
creates a missing corpus or rereads and merges into a readable one. If it
cannot determine whether the file exists or cannot read an existing file,
it reports the error without writing. Alignment replies stay in the
conversation (no alignment report file is created) and never advance or approve
the delivery workflow. Non-authoritative research snapshots
(`tests/research/*`), draft proposals, and unresolved conflicts do not
become confirmed DSL entries without explicit user confirmation.

To try both structured contracts in a scratch project, give the Harness a
prototype with a **Return for edits** button and a Constitution or architecture
note naming `CMP-REVIEW` (**Review service**) as the owner of the return
reason:

1. Invoke Align and ask what “send it back” means for the applicant. Expect a
   `DRAFT` **Requirement Alignment Contract** describing `ACT-*`, `OP-*`,
   `UI-*`, `ENT-*`, `As-Is` vs `To-Be`, and `[NEW: ...]` markers — not a list
   of internal modules. Withhold confirmation: no corpus entry should be
   written.
2. Confirm that “send it back” is the team's alias for `OP-RETURN_FOR_EDITS`
   exposed via **Return for edits**. Expect `Status: ALIGNED` and check that
   the structured DSL entries and alias are saved in `.sdd/memory/domain.md`
   while unrelated existing notes remain untouched.
3. In a fresh conversation invoke Align to discuss how the reason reaches the
   applicant. Expect a **Solution Alignment Contract** anchored to the same
   `UseCase`, reusing the saved DSL IDs and `CMP-REVIEW`, tracing boundary flow
   to the visible result, and separating verified facts from `[ASSUMPTION]`.
   Without a new shared symbol the corpus should not change. Neither invocation
   should create a feature or alignment report.

## `sdd-research`

Invoke Research directly whenever you need factual repository grounding or
cross-boundary technical evaluation before updating the constitution, planning
tasks, or changing existing code. It is governed by `.sdd/memory/constitution.md`
(citing ratified principles, evidence gates, and `SYS/SUB/CMP` IDs by reference
without duplicating Constitution prose), separates research-phase verified
facts from downstream implementation/UAT evidence obligations, and supports
**Brownfield**, **Greenfield**, and **Hybrid** repositories. Research selects
one of five templates through `resolve_template.py` (honoring
`.sdd/templates/overrides/`):

- **L1 (`SYS-*`)** — `research-system-template.md`: repository profile,
  observed system mapping, domain data ownership, external API surfaces,
  cross-system sequence diagrams, global verification/coverage gate inventory,
  and constitution drift.
- **L2 (`SUB-*`)** — `research-subsystem-template.md`: component topology,
  cross-subsystem shared data models, sub-to-sub contracts, collaboration
  sequence diagrams, coupling hotspots, and subsystem verification/coverage
  configuration.
- **L3 (`CMP-*`)** — `research-component-template.md`: fourth-level `MOD-*`
  breakdown, component Data Model, Component API Contracts, feature/component
  sequence diagrams, Requirement-to-Code Delta, reusable modules, and component
  test/coverage baselines and blind spots.
- **L4 (`MOD-*`)** — `research-module-template.md`: source-level verified data
  structures, exact module signatures and side effects, call-chain sequence
  diagrams, reusable helpers, guardrails, and observed pre-change test and
  scoped coverage baselines with untested branch blind spots.
- **`TECH`** — `research-tech-template.md`: orthogonal technical evaluation and
  feasibility research against cited Constitution and hard constraints, with
  dated evidence sources, candidate comparison matrix, reversibility/exit cost,
  and a non-authoritative recommendation.

Research snapshots are non-authoritative evidence written to
`tests/research/` for repository, Feature and Refactor scopes. Explore
experiments and their evidence remain in `tests/explore/`. Research never modifies source code, tests, dependencies,
`.sdd/memory/constitution.md`, or frozen feature contracts, and never advances
the workflow.

## `sdd-constitution`

Creates or updates the project **constitution** — the guiding principles,
the repository delivery phase, and the optional repository-wide architecture
boundary map that later phases honor. Its
architecture section is intentionally limited to stable `SYS-*`, `SUB-*`, and
`CMP-*` system/subsystem/component responsibilities and boundaries. Product
behavior, interface contracts, compatibility, failures, interaction sequences,
and invariants remain in feature specifications or explicit design artifacts.
In brownfield repositories, production/main source code and executable project
manifests/configurations are the single source of truth (SSOT) for observed
repository state (`main > test`, with tests and comments serving only as
supporting context and prose docs excluded as fact evidence), and writing is
blocked unless in-scope source-code inspection coverage meets the required
threshold (`>= 80%` main source plus `100%` top-level entrypoints for full runs;
`100%` affected main source and boundary interfaces for incremental runs).
For a first adoption, Constitution supplies the minimum inspection policy.
For amendments, ratified constraints also apply. Constitution specifies the
scope and accepts evidence. The Harness dispatches `sdd-research` with the
`constitution-sync` scenario when evidence is missing or stale. Research
can also prepare evidence before Constitution runs:

```text
sdd-research constitution-sync SYS full for the repository
sdd-constitution Review the observed system boundaries and flag drift
```

Research pairs `tests/research/sys-repository.md` with
`tests/research/evidence/sys-repository.json`. Use matching `sub-*` or
`cmp-*` names for a narrower scope. This profile focuses on responsibilities,
enforced constraints and drift. The read-only project script checks the
working tree, including uncommitted edits:

```sh
uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/research_evidence.py sys-repository --json
```

A successful command returns a comparison even when `meets_minimum` is false.
Research classifies new paths, retires deleted anchors and rechecks changed
files and their affected callers. Only verified inspections count. Old Markdown
alone cannot establish coverage. Constitution checks the scope, record digest,
stricter gates and decisive source anchors before ratifying a boundary.
Test coverage is measured separately.

```text
sdd-constitution This project follows a "Library-First" approach. All features must be implemented as standalone libraries first. We use TDD strictly. We prefer functional programming patterns.
```

For a more general starting point:

```text
sdd-constitution Create principles focused on code quality, testing standards, user experience consistency, and performance requirements.
```

### Delivery phase

The owner declares one phase when the constitution is created. Specify and
Tasks apply it, Implement follows the resulting tasks, and Analyze reports
mismatches. An absent or unfilled declaration means `ONLINE_MAINTENANCE`.

| Phase | Strategy | Effect |
| --- | --- | --- |
| `OFFLINE_ITERATION` | In-place upgrade | Only the latest version is supported. No legacy compatibility, migration, dual read/write, rollback, parallel deployment or mixed old/new client work is specified or planned. |
| `ONLINE_MAINTENANCE` | Online compatibility | Behavior released at or after the `Compatibility Baseline` stays supported, and historical data is preserved. |

Changing the phase is a MAJOR amendment. When nothing else changes, it needs
the owner's explicit decision but no `constitution-sync` snapshot:

```text
sdd-constitution The product is now live. Switch the delivery phase to ONLINE_MAINTENANCE with v1.0.0 as the compatibility baseline.
```

## `sdd-specify`

Creates or updates the feature specification contract from a natural-language
description. Specify writes the business requirements and success criteria
in `spec.md` first. Under `## Prototype Contract`, use one of two forms.

For any new or changed interface, interaction or state:

```markdown
- **Applicability**: REQUIRED
```

Determine the design basis for each affected screen before writing HTML.
An existing backend can have a greenfield UI. A new module that shares an
existing application's layout and components has a brownfield UI.

| Target UI | No supplied design | Supplied design (for example, Figma) |
| --- | --- | --- |
| Greenfield | Design from requirements and project guidance. | Follow the intended aspects of the design and extend its patterns to uncovered states. |
| Brownfield | Preserve existing flows and components outside the requested change. | Apply the design to the specified area and retain existing conventions elsewhere. |

For example, a design for an export dialog does not authorize redesigning
the surrounding order list. Clarify material conflicts or inaccessible
required designs before proceeding. Specify writes a self-contained
`prototype.html` and adds its exact anchors to the spec. The approved HTML
defines the visuals and behavior Implement must reproduce.

For a feature that preserves the UI and interactions:

```markdown
- **Applicability**: NOT_APPLICABLE
- **Reason**: This refactor changes only internal storage and preserves every user flow.
```

Keep these labels and values verbatim, including in translated specifications.
Omit the prototype and its links in this case. Older specs without the field
still require HTML. Never infer an exemption from a missing file.

Specify writes expectation-only `uat.md` last. Every UAT captures expectations and
references requirements. Use exact prototype anchors for scenarios exercising
the UI contract and `N/A` for all others, including non-UI scenarios within
a mixed feature. Specify does not execute acceptance or record evidence.

This workflow may also maintain `checklists/requirements.md`, the built-in spec-quality checklist that `sdd-specify` creates and `sdd-clarify` re-evaluates. That lifecycle is separate from custom checklists generated by `sdd-checklist`.

```text
sdd-specify Build an application that can help me organize my photos in separate photo albums. Albums are grouped by date and can be re-organized by dragging and dropping on the main page. Albums are never in other nested albums. Within each album, photos are previewed in a tile-like interface.
```

## `sdd-clarify`

Asks up to five targeted questions about underspecified areas of the current
contract and encodes the answers into `spec.md`, `prototype.html`, and
`uat.md` as needed to keep them aligned. Run it as many times as needed
before task generation, each time tackling a different area. Optionally pass a
focus area as an argument.

```text
sdd-clarify Focus on the task card behavior: status changes, comment limits, and who can be assigned.
```

Clarifying before Task keeps implementation choices from masking requirement
gaps. If `sdd-analyze` later surfaces contract gaps, come back and run
`sdd-clarify` or `sdd-specify` again.

When `checklists/requirements.md` exists, `sdd-clarify` may update its evaluated state as part of tightening the spec. This exception applies only to the built-in requirements checklist, not to custom review checklists.

## `sdd-checklist`

Generates a quality checklist for the feature — think of it as **"unit tests for your requirements."** Rather than testing code, it checks whether the spec itself is complete, clear, unambiguous, and consistent (for example: "Are the drag-and-drop rules defined for every column?", "Is behavior specified for a deleted assigned user?").

Custom checklists generated by this command are reviewer-owned requirements-quality review artifacts. An agent may help evaluate them when explicitly asked, but implementation must not silently self-approve them. In a custom checklist, `[x]` means the reviewer determined the requirements-quality criterion is satisfied; it does not mean implementation work is complete.

Run it with no arguments for a broad pass, or pass a focus area to target one aspect:

```text
sdd-checklist
```

```text
sdd-checklist Focus on the Kanban board interactions and comment permissions.
```

Review the generated checklist. If it surfaces gaps, loop back to `sdd-clarify` or `sdd-specify` to tighten the spec before breaking the work down, then mark each custom checklist item `[x]` only after the requirements-quality criterion has been reviewed and satisfied.

## `sdd-tasks`

Reads only `spec.md`, the applicable `prototype.html`, `uat.md`, and the project
constitution. It does not inspect the source tree, an existing `plan.md`, or
other technical design artifacts.

The command writes `tasks.md` as dependency-ordered work packages that are
independently deliverable and expressed at the requirement level. A package
states the intended outcome and the source contract references it fulfills; it
does not select a stack, architecture, framework, file, module, directory, or
implementation path.

Task guarantees that at least one package maps to every:

- `FR-*` functional requirement
- `SC-*` success criterion
- prototype `data-spec-ref`
- `UAT-*` acceptance scenario

Engineering obligations use five typed tasks (`[FEATURE]`, `[BUGFIX]`,
`[RESEARCH]`, `[DEMO]`, `[REFACTOR]`; retired `[BUILD]` is rejected and never
defaulted to `[FEATURE]`). Verification is mandatory:
each task's `Done when` names the automated tests that must pass from the
project's standard test entry without an Agent session, and a `## Verification
Coverage` section lists every objective condition with its layer (unit,
integration, deliverable) and responsible task. Subjective judgments stay
reserved for human acceptance. Task no longer generates `[UAT]` execution
packages; older `tasks.md` files that contain them remain valid.

When the frozen contract contains a conflict or cannot supply one of those
mappings, Task blocks. It reports the problem and returns it to
`sdd-specify` or `sdd-clarify`; it does not invent a requirement,
prototype reference, UAT case, or technical design. After the contract is
corrected, rerun Task.

```text
sdd-tasks
```

## `sdd-analyze`

Performs a **read-only** consistency and quality analysis across `spec.md`,
the applicable `prototype.html`, `uat.md`, and `tasks.md`. It reports contract
conflicts, missing FR/SC/prototype/UAT mappings, packages that cannot be
delivered independently, and task packages that prematurely lock technical
choices. It never edits files.

```text
sdd-analyze
```

Run it before implementing. Return requirement, prototype, expected-result, and
UAT-reference problems to `sdd-specify` or `sdd-clarify`; return
coverage, dependency, independence, or technology-neutrality problems to
`sdd-tasks`. Rerun analysis after correcting the owning stage.

## `sdd-implement`

Makes the technical decisions Task intentionally leaves open, including the
stack, architecture, libraries, file structure, interfaces, and implementation
paths. It executes `tasks.md` in dependency order. It owns the automated tests:
it writes them first, wires them into the project's standard test entry, and
makes them run without an Agent session.

Before executing tasks, it reads checklist checkbox state as a gate. Checklist markers are read-only for this command: `sdd-implement` counts checked and unchecked items and asks before proceeding when any are unchecked, but it must not change checklist markers. For custom checklists, checked items mean reviewer approval of requirements quality, not completed implementation work.

For a small feature, run it once to build and verify everything:

```text
sdd-implement
```

For a large feature, work in stages to avoid overwhelming the agent's context — scope each run with an argument, validate the result, then continue:

```text
sdd-implement Implement work packages T001-T005, with their automated tests, and stop.
```

A work package is complete only when its covering tests were discovered and
passed on the current build from the standard test entry. The native test
output is the record, and Implement leaves expectation-only `uat.md`
byte-for-byte unchanged. Implement preserves all `User / Role`,
`Preconditions`, `User Actions`, `Expected Result`, requirement and prototype
references, and UAT identifiers untouched. A legacy `[UAT]` task is checked off
only when every objective condition it covers has a passing current-build
result. Do not use implementation discoveries
to silently rewrite the frozen contract. If the implementation shows that the
intended behavior must change, return cleanly to Specify or Clarify and then
regenerate dependent tasks.

## `sdd-converge`

Runs after Implement to compare the present codebase with the frozen product
contract, the existing work packages, and the Constitution's governance and
system boundary map. It can assess feature behavior, UAT evidence, and
responsibility or boundary placement. Contract semantics, interface
compatibility, interaction order, and invariants remain owned by the frozen
feature artifacts or explicit design artifacts, not by the Constitution.

Converge is strictly read-only. It never changes application code, `tasks.md`,
the frozen Specify artifacts, or the Constitution. When gaps remain, it emits a
structured `REMEDIATION_SPEC_READY` payload classifying each item with
`recommended_task_type` (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, or
`REFACTOR`). `sdd-tasks` deduplicates those items against existing tasks before
creating new typed tasks (preserving prior history and IDs).

Verification is audited per objective condition. Converge treats a missing case
at the required layer, a missing boundary or side-effect assertion, an
Agent-dependent test, a test the standard entry did not discover or that was
skipped, a failed or stale result, and a failed deliverable check as remaining
work. It never proposes a new `[UAT]` task; valid results are reused, and only
affected layers and their downstream results are rechecked.

```text
sdd-converge
```

The possible outcomes are:

- `REMEDIATION_SPEC_READY`: structured remediation items were emitted with
  `recommended_task_type` for `sdd-tasks` deduplication and subsequent
  `sdd-implement` execution.
- `CONVERGED`: implementation satisfies the frozen contract, Constitution
  authority, and task outcomes; proceed to review or human acceptance without
  another implementation pass.
- `CONTRACT_CONFLICT` / `SCOPE_EXPANSION_REQUIRED` / `BLOCKED`: stop and route
  back to the owning specification or decision authority.

## `sdd-cleanup`

Invoke Cleanup directly, at any time, when retired content should leave the
working tree. It is not a workflow step or hook, it neither calls nor is
called by another Skill, and it is the only Skill that deletes retired
content.

Cleanup starts only from a clean Git state with a committed `HEAD`, so every
deletion stays recoverable from Git history. It reads the constitution's
delivery phase: under `OFFLINE_ITERATION`, legacy compatibility code and
tests are residue; under `ONLINE_MAINTENANCE`, anything supporting releases
at or after the compatibility baseline is kept. It presents a plan and
deletes only tracked, wholly retired items you confirm. A partially retired
specification is reported for a new `sdd-specify` revision instead. Cleanup
never commits. It scans other project memory but never reads or changes
`.sdd/memory/domain.md`: deprecated aliases there are intentional, not residue.

```text
sdd-cleanup Remove the specs, code and tests of the replaced legacy import flow.
```

The read-only project script reports the precondition, the effective phase,
broken Markdown links and remaining references to retired tokens:

```sh
uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/cleanup_check.py --json --retired specs/003-legacy-import
```

The result is `CLEAN` only when no unexpected change, broken link or
retired reference remains and the project's regression checks pass;
otherwise it is `BLOCKED` with the exact residue.

### Migrating previously recorded Research

The stable asset roots are tests/research/ and tests/explore/. For existing
project snapshots, migrate only known Research-owned files from the old
.sdd/memory/research/, Feature research/ and Refactor research/ directories,
using their stable subject and recorded scope. Preserve bytes, dates and
IDs; keep a distinct scope-qualified slug if names collide, never overwrite.
Copy and verify byte hashes before updating references in their owning
non-frozen artifacts; keep the old asset until all existing references have
been reconciled and the owner approves deletion. Do not modify immutable
contracts or previously approved evidence/decision records to change a hash.
If immutable references cannot be retained or verified, stop the migration
for those assets and report the exact conflict; do not claim a new proof.
New research and discovery use the two asset roots only. Core installs and
upgrades never delete user-owned historical evidence.
