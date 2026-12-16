---
description: "Conduct Constitution-governed repository grounding (SYS/SUB/CMP/MOD) and technical evaluation (TECH) for Greenfield, Brownfield, or Hybrid codebases, producing Data Models, API Contracts, Interface Sequence Diagrams, coverage blind spots, and dated option comparisons."
script: scripts/python/resolve_template.py research-system-template --json
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Scope Guard

This command produces a **non-authoritative research snapshot** for either an
architectural granularity (`L1 SYS-*`, `L2 SUB-*`, `L3 CMP-*`, or fourth-level
`L4 MOD-*`) or an orthogonal technical evaluation (`TECH`).

- **Constitution supremacy & downward sinking**: `.sdd/memory/constitution.md`
  remains the supreme repository governance authority for normative principles,
  quality/evidence policy, and ratified `SYS/SUB/CMP` responsibility boundaries.
  This command is governed by Constitution rules: cite applicable Constitution
  principle, evidence-gate, and `SYS/SUB/CMP` IDs by reference only — **never
  copy Constitution prose** and **never redefine ratified boundaries**. Sink
  concrete, volatile, or exploratory detail (`MOD-*` mappings, Data Models, API
  Contracts, Interface Sequence Diagrams, test/coverage baselines and blind
  spots, technical option trade-offs, and observed drift) into research
  snapshots rather than into Constitution.
- **Research evidence vs. downstream delivery evidence**: Collect only
  research-phase evidence (verified source/runtime facts, pre-change baselines,
  coverage blind spots, dated external/experimental tech sources, and observed
  drift). Cite Constitution-mandated post-change verification or UAT rules as
  **Downstream Evidence Obligations** without claiming them satisfied here.
- **Allowed write**: create or refresh only the target research snapshot file
  (under `.sdd/memory/research/` for repository-level research,
  `<FEATURE_DIR>/research/` for feature-scoped research, or an explicit
  non-authoritative output path requested by the user inside the repository).
- **STRICTLY READ-ONLY elsewhere**: You **MUST NOT** create, modify, or delete
  application source code, tests, dependencies/lockfiles,
  `.sdd/memory/constitution.md`, `.sdd/memory/domain.md`, `spec.md`,
  `prototype.html`, `quickstart.md`, `tasks.md`, or any Core-managed file under
  `.sdd/skills/`, `.sdd/scripts/`, `.sdd/templates/`, or `.sdd/workflows/`.
- **No workflow or gate side effects**: You **MUST NOT** start or advance a
  workflow run, approve a review gate, or begin implementation.
- **No premature internal lock-in**: Anchor existing codebase facts as
  `As-Is Verified`, express new cross-boundary interfaces or entities as
  `Proposed Boundary`, and mark technology selections as non-authoritative
  recommendations. Leave reversible internal code design (private classes,
  internal helpers, file-by-file patches) to `__SPECKIT_COMMAND_IMPLEMENT__`.

## Outline

1. **Establish Repository, Governance, and Feature Context**:
   - Work from the repository root. Determine `AS_OF_DATE` (ISO `YYYY-MM-DD`)
     and the current Git HEAD short SHA (or `unversioned` if not a Git
     repository or HEAD has no commits yet).
   - **IF EXISTS**: Read `.sdd/memory/constitution.md` to extract:
     - applicable `MUST`/`SHOULD` governance principles and quality, security,
       compatibility, coverage, and evidence-policy clauses (by stable ID/name);
     - approved `SYS-*`, `SUB-*`, and `CMP-*` responsibility boundaries.
     Treat an unfilled template gracefully as absent ratified authority.
   - **IF EXISTS**: Read `.sdd/memory/domain.md` so terminology matches
     confirmed project names.
   - **IF AVAILABLE**: Detect active feature context from `$ARGUMENTS`,
     `SPECIFY_FEATURE_DIRECTORY`, or `.sdd/feature.json`. When a feature
     directory exists, read only the relevant parts of `spec.md`,
     `prototype.html`, `quickstart.md`, and (if present) `tasks.md`. If no
     feature context exists, continue normally in repository-level scope.

2. **Select Mode / Granularity, Scenario, and Output Path**:
   - Choose one of five focused templates matched to the scenario:
     - **L1 (`SYS-*` / `sys`) — System level**: whole-repository topology,
       observed `SYS-*` -> `SUB-*` mapping, domain data ownership, external API
       surfaces, cross-system sequence diagrams, global verification/coverage
       gate inventory, and Constitution drift. Best before
       `__SPECKIT_COMMAND_CONSTITUTION__` or for cross-system onboarding.
     - **L2 (`SUB-*` / `sub`) — Subsystem level**: `SUB-*` -> `CMP-*` topology,
       cross-subsystem shared data models, sub-to-sub API contracts,
       collaboration sequence diagrams, coupling hotspots, and subsystem
       verification/coverage gate configuration. Best for subsystem
       constitution updates or cross-component feature grounding before
       `__SPECKIT_COMMAND_TASKS__`.
     - **L3 (`CMP-*` / `cmp`) — Component level**: `CMP-*` -> fourth-level
       `MOD-*` breakdown, component Data Model and state transitions, component
       API contracts, feature/component sequence diagrams, Requirement-to-Code
       Delta, reusable modules, and component test/coverage baseline & blind
       spots. Default for feature-scoped grounding before
       `__SPECKIT_COMMAND_TASKS__`.
     - **L4 (`MOD-*` / `mod`) — Module level**: pre-implementation source
       grounding — exact `path:symbol` data structures, module signatures and
       side effects, source-level call-chain sequence diagrams, reusable
       helpers, guardrails, and observed pre-change test & scoped coverage
       baselines with untested branch blind spots. Best before
       `__SPECKIT_COMMAND_IMPLEMENT__` or for high-risk modules.
     - **`TECH` (`tech`) — Technical Evaluation & Feasibility (orthogonal)**:
       evaluating irreversible or cross-boundary technical choices (libraries,
       SDKs, protocols, storage engines, external APIs, architecture patterns,
       or feasibility spikes) against Constitution and feature hard constraints
       with dated evidence sources, candidate comparison matrix, reversibility
       and license/security checks, and a non-authoritative recommendation.
   - **Deterministic selection order**:
     1. Honor an explicit mode, level, or ID in `$ARGUMENTS` (`tech` / option
        evaluation / library or protocol selection / feasibility spike ->
        `TECH`; `sys` / `SYS-*` -> L1; `sub` / `SUB-*` -> L2; `cmp` / `CMP-*`
        -> L3; `mod` / `MOD-*` / task ID `T###` / specific file or symbol ->
        L4).
     2. Otherwise infer from scenario intent in `$ARGUMENTS`
        (`constitution` / repo-wide -> L1 or L2; `tasks` / feature grounding ->
        L3, or L2 when multiple subsystems are impacted; `implement` /
        pre-change / call-chain -> L4).
     3. Otherwise fall back to L3 (`cmp`) when an active feature contract is
        present, or L1 (`sys`) when no feature context exists.
     4. If `$ARGUMENTS` names conflicting targets that cannot be disambiguated
        safely, ask the user before continuing.
   - **Determine the snapshot output path** (using a safe lowercase kebab-case
     `<slug>`):
     - Repository-level (`constitution-sync` or standalone without feature
       context): `.sdd/memory/research/<mode-or-level>-<slug>.md` (for example,
       `.sdd/memory/research/sys-repository.md`,
       `.sdd/memory/research/sub-workflow-engine.md`, or
       `.sdd/memory/research/tech-storage-engine.md`).
     - Feature-level (active feature context):
       `<FEATURE_DIR>/research/<mode-or-level>-<slug>.md` (for example,
       `<FEATURE_DIR>/research/cmp-003.md`,
       `<FEATURE_DIR>/research/mod-t001.md`, or
       `<FEATURE_DIR>/research/tech-oauth-library.md`).
     - If the user explicitly provides an output path inside the repository
       that does not collide with authoritative or Core-managed files, use it.

3. **Detect Repository Mode (`brownfield` / `greenfield` / `hybrid`)**:
   - Inspect whether the target scope already has real implementation code,
     manifests, schemas, or tests in the repository:
     - **`brownfield`**: target scope has existing implementation in the
       repository. Ground findings in verified source evidence (`As-Is
       Verified`) with real paths, symbols, and observed command results.
     - **`greenfield`**: repository is empty or the target boundary has no
       implementation code yet. Ground findings in verified toolchain/runtime
       constraints, Constitution clauses, frozen specs, and (for `TECH`) dated
       primary external sources; label proposed architectural models, contracts,
       and sequence flows as `Proposed Boundary`. Never fabricate files,
       symbols, coverage numbers, or test execution outputs.
     - **`hybrid`**: outer boundaries exist in code while new components,
       modules, or external integrations are being added. Label existing assets
       `As-Is Verified` and new additions `Proposed Boundary`, explicitly
       mapping integration points and backward-compatibility constraints.

4. **Resolve the Matching Research Template**:
   - Always obtain the active template through the shared resolver (which
     prefers `.sdd/templates/overrides/` over `.sdd/templates/`). Do not bypass
     the resolver or read template files directly from disk.
   - Select and run the matching resolver command from the repository root,
     parsing JSON for `TEMPLATE_CONTENT`:
     - **L1 (`SYS`)**: Run `{SCRIPT}` as-is (`research-system-template`).
     - **L2 (`SUB`)**: Run the same resolver command, replacing
       `research-system-template` with `research-subsystem-template`.
     - **L3 (`CMP`)**: Run the same resolver command, replacing
       `research-system-template` with `research-component-template`.
     - **L4 (`MOD`)**: Run the same resolver command, replacing
       `research-system-template` with `research-module-template`.
     - **`TECH`**: Run the same resolver command, replacing
       `research-system-template` with `research-tech-template`.
   - If template resolution fails, **STOP** and report the exact error without
     creating or modifying any file.

5. **Conduct Targeted Read-Only Grounding**:
   - Bound your inspection to the selected mode, granularity, and target scope.
     Avoid unbounded full-repo sweeps for L4 tasks and avoid file-level
     internals in L1 summaries.
   - **Apply Constitution constraints explicitly**:
     - Reference every applicable Constitution principle, quality/evidence gate,
       and `SYS/SUB/CMP` ID by identifier/name without copying Constitution
       prose.
     - Separate research-phase verified facts from **Downstream Evidence
       Obligations** that belong to implementation, UAT, or release.
   - **For Architectural Modes (`L1-SYS`, `L2-SUB`, `L3-CMP`, `L4-MOD`)**:
     1. **Data Model**: domain ownership/stores (L1), shared cross-boundary
        entities/events (L2), component authoritative entities/schemas/state
        transitions & change impact (L3), or exact `path:symbol` data
        structures/fields/serialization invariants (L4).
     2. **API Contract**: external entry points & dependency boundaries (L1),
        cross-subsystem contracts & compatibility rules (L2), component
        exposed/consumed public interfaces & error semantics (L3), or exact
        module signatures, preconditions/postconditions, and side effects (L4).
     3. **Interface Sequence Diagram**: valid Mermaid `sequenceDiagram` block(s)
        matched to the level: cross-system flows (L1), cross-subsystem and key
        component collaborations with failure branches (L2), feature/component
        scenario interactions with validation/error branches (L3), or
        source-level `Caller -> Target (MOD:symbol) -> Callee / State` call
        chains (L4).
     4. **Verification & Coverage Baseline**:
        - **L1 / L2**: inventory existing test, lint, security, and coverage
          tooling/threshold gates against Constitution clauses (do not run
          noisy full-repo line-level coverage reports here).
        - **L3 / L4**: locate relevant tests and capture the **Test & Coverage
          Baseline**:
          - When safe, executable, and existing coverage tooling is already
            configured in the project, run the scoped test/coverage command for
            the target component/module and record observed results plus
            untested critical paths/branches.
          - When coverage tooling is unavailable or cannot run safely, record
            `NOT_AVAILABLE`, `NOT_RUN` (with reason), or `GREENFIELD`, and
            perform static test-to-source comparison to flag untested branch
            blind spots. **Never fabricate coverage numbers and never install
            new packages or modify project files to run coverage.**
     5. **Level-specific outputs**:
        - For **L1 / L2**: report factual Constitution alignment and boundary
          drift without modifying `.sdd/memory/constitution.md`.
        - For **L3** with feature context: populate `Requirement-to-Code Delta`
          mapping `FR`/`SC`/`proto`/`UAT` refs to `CMP`/`MOD`, current state,
          change kind, and coupling hints; flag L4 drill-down or `TECH`
          research candidates.
        - For **L4**: document directly reusable helpers, sibling reference
          patterns, and non-prescriptive implementation guardrails.
   - **For Technical Evaluation Mode (`TECH`)**:
     1. Frame the decision question, irreversibility/boundary impact, cited
        Constitution constraints, and hard operational/functional constraints.
     2. Gather dated primary evidence (`Official Doc`, `Repo Evidence`, `Local
        Check`, or `Standard`) with exact versions and verification dates;
        explicitly flag any unverified assumptions instead of relying silently
        on stale memory.
     3. Evaluate at least two viable options (including "keep existing / build
        minimal native solution" where applicable) across fit, Constitution
        alignment, maturity/license/security, integration/migration impact,
        reversibility/exit cost, and risks.
     4. Document Data Model, API Contract, and Mermaid `sequenceDiagram`
        boundary impact when options differ across boundaries.
     5. Emit a **non-authoritative recommendation**, explicitly listing what
        requires human/governance confirmation and what reversible details stay
        open for `__SPECKIT_COMMAND_IMPLEMENT__`.

6. **Validate and Write the Research Snapshot**:
   - Instantiate `TEMPLATE_CONTENT` at the resolved output path (creating the
     target `research/` directory if needed).
   - Remove authoring comments and resolve every `[ALL_CAPS_PLACEHOLDER]`. Omit
     inapplicable optional sections cleanly rather than leaving placeholders.
   - Verify before writing:
     - Metadata header records exact mode/granularity, repo mode, target scope,
       `As Of` date/SHA, and non-authoritative notice.
     - Constitution rules and ratified `SYS/SUB/CMP` boundaries are cited by ID
       only (not copied verbatim or redefined); downstream evidence obligations
       are kept distinct from research-phase verified facts.
     - For `L1-L4`: altitude-appropriate **Data Model**, **API Contract**,
       valid Mermaid **Interface Sequence Diagram(s)**, and **Verification /
       Coverage Baseline** (with blind spots at L3/L4) are present.
     - For `TECH`: dated **Evidence Sources**, **Candidate Options Comparison
       Matrix**, Constitution alignment, reversibility/exit cost, and a
       non-authoritative recommendation are present.
     - Every `As-Is Verified` or `SRC-*` claim traces to real observed evidence;
       no authoritative file, source code, test, dependency, or Core-managed
       asset was modified.

7. **Report Completion**:
   - Provide a concise completion report including:
     - Snapshot output path, mode/granularity (`L1-SYS`, `L2-SUB`, `L3-CMP`,
       `L4-MOD`, or `TECH`), repo mode (`brownfield` / `greenfield` /
       `hybrid`), and `As Of` marker.
     - High-signal summary of key findings (Data Models, API Contracts,
       sequence insights, coverage blind spots, Constitution drift, or `TECH`
       recommendation & open decisions).
     - Recommended next action based on scenario (without auto-invoking it):
       - Repository/boundary research -> `__SPECKIT_COMMAND_CONSTITUTION__`
       - Feature component/subsystem research -> `__SPECKIT_COMMAND_TASKS__`
       - Pre-implementation module research -> `__SPECKIT_COMMAND_IMPLEMENT__`
       - High-risk modules or unresolved technology choices -> another
         `__SPECKIT_COMMAND_RESEARCH__` pass at `L4-MOD` or `TECH`

## Done When

- [ ] Mode/granularity (`L1-SYS`, `L2-SUB`, `L3-CMP`, `L4-MOD`, or `TECH`) and
      repo mode (`brownfield`, `greenfield`, or `hybrid`) determined from
      verified evidence
- [ ] Applicable Constitution principles, evidence gates, and `SYS/SUB/CMP`
      boundaries cited by reference without copying prose or redefining rules
- [ ] Matching template resolved through the shared template resolver (honoring
      `.sdd/templates/overrides/`)
- [ ] Core deliverables match the mode: Data Model, API Contract, valid Mermaid
      Interface Sequence Diagram(s), and coverage/blind-spot baseline for
      `L1-L4`; dated sources, option matrix, and non-authoritative
      recommendation for `TECH`
- [ ] Research-phase facts separated cleanly from downstream delivery/UAT
      evidence obligations; no fabricated files, symbols, or coverage metrics
- [ ] Snapshot written only to the target research path; authoritative files,
      source code, tests, dependencies, and Core-managed assets remain untouched
- [ ] Completion report summarizes findings, drift/risks, and next Skill
