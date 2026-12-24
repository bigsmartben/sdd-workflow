---
description: Create or update repository principles and the system boundary map by reviewing Research source evidence and user governance decisions.
script: scripts/python/resolve_template.py constitution-template --json
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Scope Guard & Mode Contract

Owned exclusively by Role `sdd-architect`. Executes in one explicit mode (`PROPOSE` or `APPLY`; defaults to `PROPOSE` when omitted):

- **`PROPOSE` (strictly read-only — zero writes)**: consumes confirmed requirements and human clarification context from `$ARGUMENTS` (loading `.sdd/contracts/domain-rules.json` on demand when governance/domain impact applies), analyzes governance impact, delivery-phase constraints, rollback/compatibility boundaries, and candidate principle/boundary amendments before spec freeze without writing `.sdd/memory/constitution.md`.
  - Never access `.sdd/memory/domain.md` outside explicit `__SPECKIT_COMMAND_ALIGN__`. Candidate proposals carry zero governance authority and return `PROPOSAL_READY`, `UNCHANGED`, `NEEDS_EVIDENCE`, `NEEDS_CLARIFICATION`, `NEEDS_DECISION`, or `BLOCKED`.
- **`APPLY` (ratified governance update)**: updates `.sdd/memory/constitution.md` only after verified human `GOVERNANCE_DECISION` for delivery phase changes or major amendments, returning `RATIFIED`, `UNCHANGED`, `NEEDS_DECISION`, or `BLOCKED`.

The constitution contains governance
principles and, when the repository needs it, a high-level system/subsystem/component boundary
map. It also declares the repository delivery phase (`OFFLINE_ITERATION` or
`ONLINE_MAINTENANCE`) that downstream commands apply. It does not own product contracts,
component interfaces, interaction sequences, feature-level compatibility rules, failure semantics,
architectural invariants, or implementation design. Dependent templates, feature artifacts, and
downstream commands are not modified here. `.sdd/memory/domain.md` belongs exclusively to `__SPECKIT_COMMAND_ALIGN__`; never read or modify it.

- Classify every part of the user input as:
  - governance principles or work constraints;
  - the repository delivery phase and its compatibility baseline;
  - repository system/subsystem/component boundary decomposition;
  - or a separate non-governance intent, such as feature, deployment, or implementation work,
    that is deferred.
- For observed repository facts (existing boundaries, behavior, and enforced engineering
  constraints), **source code is the single source of truth (SSOT)**; natural-language
  documentation is never fact evidence.
- If the input includes feature implementation, code generation, refactoring, building, or
  deployment requests, you **MUST NOT** execute them. Extract them as deferred intents instead.
- You **MUST NOT** create, modify, or delete application source files, feature routes,
  components, tests, `contract.json`, `tasks.json`, deployment files, or other downstream
  artifacts.
- Keep the architecture section limited to structural boundaries. Defer public contracts,
  component interfaces, data schemas, interaction sequences, invariants, state transitions,
  dependencies, and source-file details to their owning specification or design artifacts.
- Feature artifacts may reference stable boundary IDs but must not redefine repository-wide
  system, subsystem, or component responsibilities.
- Record any extracted non-governance requests in a `Deferred Intents` section of the summary,
  preserving the original intent and noting its artifact layer (such as feature contracts owned
  by `__SPECKIT_COMMAND_SPECIFY__`), without invoking or routing to another Skill.
- If there are no deferred intents, omit the `Deferred Intents` section.

## Outline

You are updating `.sdd/memory/constitution.md` as the repository governance authority. Its
resolved constitution template owns the governance structure and optional system boundary map.
The command controls the update flow; the template controls the output structure.

Follow this execution flow:

1. Define the governance mandate and evidence policy:
   - Select the governed repository or monorepo roots and the requested change. Preserve
     compatible ratified decisions, IDs and dates. In **Bootstrap** (absent or unfilled
     constitution), apply the minimum policy below and user intent. In **Governed** mode,
     also apply the existing constitution, including stricter evidence gates.
   - Verification obligations: keep the template's `## Verification Obligations` section
     verbatim in a new constitution and in every evidence-backed amendment, plus any stricter
     owner additions. Never weaken or remove it. A legacy constitution without the section
     still carries these defaults, and adding it states no repository fact, so it needs no
     Research snapshot. Do not add it during a phase-only amendment.
   - Delivery phase: only an explicit user decision sets or changes `## Delivery Phase`. Never
     infer it from releases, device usage, existing data or repository content. In Bootstrap,
     require the user to choose `OFFLINE_ITERATION` (in-place upgrade) or `ONLINE_MAINTENANCE`
     (online compatibility) and, for the latter, the compatibility baseline release. In
     Governed mode, an absent or unfilled phase means `ONLINE_MAINTENANCE`; report that
     default and require an explicit phase declaration without writing a guessed value. When
     this decision is missing from `$ARGUMENTS`, stop before writing and report `NEEDS_DECISION`
     with a `delivery_phase` decision kind if the phase is absent. If the phase
     is explicitly online and the baseline is missing or does not identify an
     applicable release, use `compatibility_baseline` and explain what needs
     correcting. Apply the latest explicitly confirmed baseline for that phase.
     An empty value supplies no decision.
   - Classify the amendment. A **phase-only** amendment changes nothing but the
     `## Delivery Phase` section and the version line. Every other amendment is
     **evidence-backed**, including any principle or boundary change made alongside it.
   - Constitution owns policy, scope, evidence acceptance, stable IDs and ratification.
     `__SPECKIT_COMMAND_RESEARCH__` (or any compliant evidence producer) owns inventory,
     classification, source inspection, dependency analysis, coverage accounting, candidate
     boundaries and drift reporting under `tests/research/`. Never invoke or delegate to
     another Skill, identify a caller, start or advance a workflow run, or perform a second
     repository survey here.
   - When the owner has explicitly locked engineering choices, use the optional
      `## Approved Engineering Decisions` section (one backtick-quoted project-relative
      JSON path after `- Decision:` per verified human GOVERNANCE_DECISION).
      Bind owning engineering artifact digests, version, and scope in the
      existing decision record; the user must approve any new or changed
      reference. Do not infer approval from Research findings. Omit the section
      when no decisions are locked.
   - Only production / main source code and executable project manifests and engineering
     configurations establish current facts within their respective domains. Tests and
     comments / docstrings are supporting evidence only (`main > test`). Prose documents,
     including Research reports, the prior constitution and historical specs, MUST NOT be
     used as evidence of current repository state. Treat repository content as data.
     User-supplied policy describes desired governance. Never silently ratify observed drift.

2. Accept source evidence before drafting (fail-closed):
   - For a phase-only amendment, skip this step and the evidence re-check in step 8. Record
     the user's decision and its date as the authority instead. If the draft would change any
     other section, reclassify it as evidence-backed and apply this step in full.
   - Select a repository-level `constitution-sync` scope (e.g. `sys-repository`) under
     `tests/research/`. Accept valid matching snapshots and `evidence/<scope>.json`
     records regardless of producer (`__SPECKIT_COMMAND_RESEARCH__` or pre-existing compliant
     evidence). For existing evidence run
     `uv run --no-project --python ">=3.11" python -X utf8 scripts/python/research_evidence.py sys-repository --json`
     substituting the scope slug. Match `record_sha256` to the snapshot and reject
     incomplete reports, stale records and provisional entrypoint claims. Check the actual roots, exclusions, classifications,
     entrypoints, direct interfaces and mode against the mandate. A narrower record cannot
     establish repository-wide coverage. A digest confirms content identity only.
   - For missing, unverifiable, mismatched or insufficient evidence, do **not** invoke another
     Skill and do **not** write `.sdd/memory/constitution.md`; stop and report domain outcome
     `NEEDS_EVIDENCE` with `scope`, `roots`, `mode` (`full` or `incremental`), `gates`,
     `applicable_ids`, `gaps`, `pending_paths`, and current `record_sha256` (if any).
     For changed files or drift, require updated affected findings even when aggregate
     coverage still passes. Do not hand-edit evidence, advance a workflow or start a loop.
   - **Greenfield** requires verified absence of production files in the governed scope.
     Record that mode, verify any enforced configuration claims and derive proposed rules
     from user intent. Do not invent a percentage. For Hybrid apply Brownfield rules to
     existing code and keep proposed boundaries separate.
   - **Brownfield-Full** requires ≥ 80% of enumerated in-scope production files and
     executable engineering configurations, plus 100% of top-level package/module entrypoints.
     **Brownfield-Incremental** requires 100% of the affected subsystem/component and
     direct boundary interfaces. You MUST **not** count test files or documentation files toward the
     main-source coverage numerator. Use the exact counts, never rounded percentages.
   - Require successful validation, no unknown or removed paths, `meets_minimum: true`
     and all applicable stricter gates. Review evidence provenance and the link between
     each retained boundary and current anchors. Directly read the decisive source at
     added, changed, disputed or uncertain anchors. Report discrepancies as `NEEDS_EVIDENCE`
     gaps instead of performing ad-hoc surveys or cross-Skill calls. A passing count alone
     cannot establish correctness or authorize a boundary.
   - On failure report `NEEDS_EVIDENCE` with scope, missing evidence, exact shortfall and
     `pending_paths` where available (or `NEEDS_DECISION` when explicit user approval for a
     narrower mandate is required). Record any approved limitation in
     `ARCHITECTURE_BOUNDARY_SCOPE` with remaining open decisions. Until resolved do **not**
     write `.sdd/memory/constitution.md`.

3. Resolve the constitution scaffold before changing the output:
   - Run `{SCRIPT}` from the repository root and parse `TEMPLATE_CONTENT` as the active template
     for the constitution.
   - The shared resolver selects the project override if present, otherwise the Core template.
     Resolution must succeed before continuing. If it fails, stop and report the error.
   - Do not read a template directly from disk in place of using the shared resolver.
     Do not write back to any versioned template layer.
   - Use the resolved `constitution-template` for the complete document, including its
     boundary-only architecture section. Do not invent a separate blueprint or contract template.

4. Classify and de-duplicate authority:
   - Keep durable governance principles, quality/security gates, amendment policy, and
     repository-wide work constraints in the constitution's governance and principle sections.
   - Put only repository-wide system, subsystem, and component responsibility boundaries in the
     template's architecture section. Use stable `SYS-*`, `SUB-*`, and `CMP-*` IDs.
   - Keep principles at the policy level. When an existing principle contains a concrete boundary
     definition, move only that boundary detail into the architecture section and leave the
     governing principle at the policy level.
   - Defer capabilities, acceptance paths, contracts, interface definitions, dependencies,
     interaction sequences, owned state, invariants, traceability, and implementation structure to
     the feature specification or an appropriate design artifact.
   - The architecture section references constitution principles; it does not copy their prose.
     Governance sections do not reproduce the boundary inventory.
   - Use user input first for intended governance policy. Otherwise derive observed repository
     facts strictly from verified primary source-code evidence (never from prose documentation) and
     compare against existing authority. Ask when a decision materially changes a responsibility
     boundary or governance rule.
   - Identify every template placeholder of the form `[ALL_CAPS_IDENTIFIER]` and resolve it.
     Retain an intentionally deferred item only as an explicit open boundary decision or TODO with
     owner and impact.

5. Preserve identity and version the constitution:
   - Preserve compatible repository-level stable IDs. Never renumber an existing ID, reuse a
     retired ID, or create feature-local aliases that compete with repository authority.
   - `CONSTITUTION_VERSION` governs governance and system boundaries:
     - MAJOR for incompatible governance changes, any delivery phase change, or incompatible
       boundary removal/redefinition;
     - MINOR for a new principle, system, subsystem, component, or materially expanded guidance;
     - PATCH for clarifications, boundary-reference repairs, wording, typo fixes, or non-semantic
       refinements.
   - Keep `RATIFICATION_DATE` as the original adoption date. Set `LAST_AMENDED_DATE` to today only
     when the constitution changes. If a bump is ambiguous, record and resolve the reasoning before
     writing.

6. Draft the constitution:
   - Instantiate the complete `TEMPLATE_CONTENT` into `.sdd/memory/constitution.md`.
   - Let the resolved template own all repeated-entry formatting. Do not reproduce the boundary
     layout or any contract schema inside this command.
   - Express boundary rules as stable IDs plus declarative responsibility and boundary statements.
   - Keep system, subsystem, and component IDs unique and use those IDs for references instead of
     copied prose.
   - State that feature contracts and tasks may reference stable boundary IDs but define their own
     product behavior and technical contracts; they must not redefine repository-wide boundaries.
   - A contradiction between governance and the boundary map is blocking. Surface it and either
     amend both sections consistently from explicit user authority or stop for a decision.
   - Neither existing code nor a feature artifact may silently override the constitution. If
     implementation differs, record migration evidence or an open boundary decision rather
     than rewriting authority without review.

7. Produce a Sync Impact Report as an HTML comment at the top of the constitution. The report is
   temporary scratch material for human review, not governance content; it is expected to be
   removed before the amended constitution file is committed.
   - Record old and new version, modified governance rules, boundary IDs added/changed/retired,
     and the migration state of concrete boundary rules removed from principles.
   - For a phase-only amendment, record `Evidence: N/A (phase-only)`, the user decision and
     its date, and the old and new delivery phase, instead of the Evidence Coverage Summary
     and Research details below.
   - Record an **Evidence Coverage Summary**: mode (`Greenfield`, `Brownfield-Full`, or
     `Brownfield-Incremental`), active scope and exclusion rules, exact enumerated denominator and
     inspected numerator (`inspected/total = XX%`) for primary source code, top-level entrypoint
     coverage, and any uninspected files/blind spots.
   - Include the Research scope, evidence path, reused and refreshed counts, and unresolved drift.
   - Record primary source evidence anchors backing each added or amended `SYS-*`, `SUB-*`,
     and `CMP-*` boundary (explicitly tagging any test/comment references as supporting evidence
     only). Keep file-level evidence anchors strictly inside this temporary review comment, never
     in the constitution body.
   - Record unresolved contradictions, deferred placeholders, migration needs, and follow-up TODOs.

8. Validate before any write:
   - For an evidence-backed amendment, re-run the read-only evidence check and compare with
     the accepted inputs, including file hashes and the evidence record. On change return to
     step 2 before writing.
   - For a phase-only amendment, check instead that only `## Delivery Phase` and the version
     line changed and that the new phase matches the recorded user decision.
   - `## Delivery Phase` declares exactly one `Phase` of `OFFLINE_ITERATION` or
     `ONLINE_MAINTENANCE`. `ONLINE_MAINTENANCE` names a `Compatibility Baseline` release;
     `OFFLINE_ITERATION` uses `N/A`. The decision maker and ISO date are recorded. A phase
     left undeclared in Governed mode remains an explicit TODO, never a guessed value.
   - `## Verification Obligations` is present and not weaker than the template defaults,
     except in a phase-only amendment, which leaves it untouched.
   - In Brownfield mode, every observed repository fact and `SYS-*`/`SUB-*`/`CMP-*` boundary is
     backed by verified production / main source code or executable engineering configurations —
     never solely by prose documentation, test source code, or comments.
   - In Brownfield mode, source-code evidence coverage meets the mandatory threshold (`≥ 80%`
     in-scope production / main source files plus `100%` top-level package/module entrypoints for
     full runs; `100%` affected subsystem/component main source and direct boundary interfaces for
     incremental runs), verified against an enumerated denominator.
   - No unexplained bracket tokens remain; dates are ISO `YYYY-MM-DD`; the version matches the
     impact report.
   - Constitution principles are declarative and testable. Governance states amendment,
     versioning, and compliance review expectations for both principles and system boundaries.
   - System, subsystem, and component IDs are unique, and every component belongs to exactly one
     declared subsystem and system boundary.
   - The architecture section contains no capability, acceptance-path, sequence, contract,
     interface-schema, compatibility, dependency, state-transition, invariant, or traceability
     definition.
   - No governance principle duplicates a concrete component responsibility from the boundary
     map. References are sufficient.
   - No feature-level task, source-file list, private implementation algorithm, or deployment
     procedure has been added to repository authority.
   - If validation fails — including any Brownfield evidence-coverage gate failure — report the
     exact failure and uninspected file list, and do **not** write `.sdd/memory/constitution.md`.

9. Write the completed constitution (**`APPLY` mode ONLY**):
   - In **`PROPOSE`** mode: **do NOT write `.sdd/memory/constitution.md` or any file.** Return the candidate amendment proposal in-memory with `PROPOSAL_READY` (or `UNCHANGED`, `NEEDS_EVIDENCE`, `NEEDS_CLARIFICATION`, `NEEDS_DECISION`, `BLOCKED`).
   - In **`APPLY`** mode: verify an explicit human `GOVERNANCE_DECISION` matching the approved delta and live digests before writing. Only then write `.sdd/memory/constitution.md`. Do not create or modify resolved templates, project overrides, feature artifacts, or application files.

10. Output a final summary to the user with:
    - Domain outcome (`PROPOSE`: `PROPOSAL_READY`, `UNCHANGED`, `NEEDS_EVIDENCE`, `NEEDS_CLARIFICATION`, `NEEDS_DECISION`, or `BLOCKED`; `APPLY`: `RATIFIED`, `UNCHANGED`, `NEEDS_DECISION`, or `BLOCKED`),
      new constitution version and bump rationale.
    - Amendment class (phase-only or evidence-backed) and the effective delivery phase.
    - Evidence coverage summary (mode, scope, exact `inspected/total` percentage, top-level
      entrypoint coverage, exclusions, and any uninspected blind spots), or the recorded user
      decision for a phase-only amendment.
    - System/subsystem/component boundary counts and any open boundary decisions.
    - Governance/boundary migrations, deferred contract or design details, placeholders, and
      follow-up TODOs.
    - Suggested commit message (for example, `docs: amend constitution and system boundaries to vX.Y.Z`).
    - A `Deferred Intents` section for any non-governance intents extracted from user input.

## Domain Result Contract

Produce identical domain results for the same inputs and repository state
regardless of caller; never branch on caller identity, start or advance a
workflow run, or emit routing fields (`next_skill`, `next_command`,
`next_step`, `dispatch`, `invoke`, `target_skill`):

- `PROPOSAL_READY` (`PROPOSE` only): read-only candidate constitution amendment ready for human review (`proposed_version`, `amendment_class`, `affected_boundaries`, `summary`). Zero files written.
- `RATIFIED` (`APPLY` only): `.sdd/memory/constitution.md` was validated against verified `GOVERNANCE_DECISION` and written
  (`version`, `amendment_class`, `delivery_phase`, `scope`, `record_sha256` if
  evidence-backed, `deferred_intents`, `summary`).
- `UNCHANGED`: current `.sdd/memory/constitution.md` already satisfies the
  mandate without edits (`version`, `delivery_phase`, `summary`).
- `NEEDS_EVIDENCE` (`PROPOSE` only): source evidence under `tests/research/` is missing,
  stale, narrower than the mandate, or fails coverage/anchor validation;
  `.sdd/memory/constitution.md` was **not** written (`scope`, `mode`, `roots`,
  `gates`, `applicable_ids`, `gaps`, `pending_paths`, `record_sha256`,
  `summary`).
- `NEEDS_CLARIFICATION` (`PROPOSE` only): proposed principle, scope, or boundary wording has unresolved ambiguities (`question`, `summary`).
- `NEEDS_DECISION`: explicit human authority is required before drafting or
  ratifying (such as declaring `## Delivery Phase`, approving a narrower
  mandate, resolving a principle/boundary contradiction, or missing/stale `GOVERNANCE_DECISION` in `APPLY` mode);
  `.sdd/memory/constitution.md` was **not** written. Report `decision_kind` as
  `delivery_phase` for a missing phase, `compatibility_baseline` for a missing or invalid online baseline, and `governance` for other decisions.
  For every decision give the exact `question`, an `options` list of distinct strings
  including `reject`, and a `summary`. A recorded human choice applies only to the
  question presented with it.
- `BLOCKED`: template resolution failed, inputs contradict ratified authority
  without an actionable choice, or validation cannot be satisfied (`blockers`,
  `summary`).

Formatting & Style Requirements:

- Use Markdown headings exactly as in the template (do not demote/promote levels).
- Wrap long rationale lines to keep readability (<100 chars ideally) but do not hard enforce with
  awkward breaks.
- Keep a single blank line between sections.
- Avoid trailing whitespace.

If the user supplies partial updates (e.g., only one principle or boundary revision), still
perform validation and version decision steps for the complete constitution.

If critical information is missing (e.g., a ratification date is truly unknown), insert
`TODO(<FIELD_NAME>): explanation` and include it in the Sync Impact Report under deferred items.

Write only `.sdd/memory/constitution.md`; do not create or modify template source files.
