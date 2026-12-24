---
description: "Collect reusable source evidence for constitution-sync, conduct Constitution-governed repository grounding (SYS/SUB/CMP/MOD) and technical evaluation (TECH) for Greenfield, Brownfield, or Hybrid codebases, producing Data Models, API Contracts, Interface Sequence Diagrams, coverage blind spots, and dated option comparisons."
script: scripts/python/resolve_template.py research-system-template --json
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Scope Guard & Mode Contract

Owned exclusively by Role `sdd-analyst`. Executes in one explicit mode (`INVESTIGATE`, `EVALUATE`, or `ARCHIVE`; defaults to `INVESTIGATE`):

- **`INVESTIGATE`**: consume the latest clarified requirement context and human clarification decisions supplied in `$ARGUMENTS` (never regenerating solely from raw unclarified input or ignoring confirmed exclusions/version basis). Load `.sdd/contracts/domain-rules.json` on demand via `read-artifact --kind domain-rules` when domain constraints apply.
  - Never access `.sdd/memory/domain.md` outside explicit `__SPECKIT_COMMAND_ALIGN__`. Produce read-only investigation, non-authoritative source snapshots under `tests/research/`, and isolated experiment/demo specifications inside `tests/explore/<EXP-###>-<slug>/` declaring explicit question/hypothesis, falsification/verification criteria, environment/data isolation, and (for Demo) mock boundaries and runnable entry.
- **`EVALUATE`**: evaluates QA-verified experiment/demo evidence from `tests/explore/<EXP-###>-<slug>/` and concludes `FEASIBLE`, `CONDITIONALLY_FEASIBLE`, `INFEASIBLE`, `INCONCLUSIVE`, `NEEDS_EVIDENCE`, or `NEEDS_DECISION`. Never writes product code, formal tests, or `tasks.json`.
- **`ARCHIVE`**: archives QA-verified research conclusions into `tests/explore/<EXP-###>-<slug>/README.md`, recording `demo_runnable`, `user_experienced`, and `user_endorsed` separately (the latter two ONLY from explicit human feedback).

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
- **Allowed write**: for `constitution-sync`, maintain the matching project-owned
  inspection record described below alongside the repository snapshot under
  `tests/research/`. For Explore (`tests/explore/`) evaluations, write ONLY
  research specifications, notes, and post-experiment evaluations inside the
  declared isolated path `tests/explore/<EXP-###>-<slug>/` (NEVER write
  experiment source code or benchmarks — engineering experiments execute
  through `__SPECKIT_COMMAND_TASKS__` → `__SPECKIT_COMMAND_IMPLEMENT__` — and
  NEVER write Explore findings into `tests/research/`, `.sdd/`, or `specs/`).
  Otherwise create or refresh only the target snapshot under `tests/research/`,
  for repository, feature or refactor scope alike. Identify scope and stable
  subject in metadata and the slug; never duplicate a snapshot solely for a consumer.
- **STRICTLY READ-ONLY elsewhere**: You **MUST NOT** create, modify, or delete
  application source code, formal tests, dependencies/lockfiles,
  `.sdd/memory/constitution.md`, `.sdd/memory/domain.md`, `contract.json`,
  `prototype.html`, `uat.json`, `tasks.json`, or any Core-managed file under
  `.sdd/skills/`, `.sdd/scripts/`, `.sdd/templates/`, or `.sdd/workflows/`.
- **No workflow or gate side effects**: You **MUST NOT** start or advance a
  workflow run, approve a review gate, or begin implementation.
- **No premature internal lock-in**: Anchor existing codebase facts as
  `As-Is Verified`, express new cross-boundary interfaces or entities as
  `Proposed Boundary`, and mark technology selections as non-authoritative
  recommendations. Leave reversible internal code design (private classes,
  internal helpers, file-by-file patches) to `__SPECKIT_COMMAND_IMPLEMENT__`.

## Task Evidence Profile

For an explicit `--refactor-package`, run .sdd/scripts/python/check_prerequisites.py
with `--json --require-tasks --refactor-package <project-relative path>` before
matching task IDs. Use the returned `TASKS` path and the authorized scope,
and store non-authoritative snapshots in `tests/research/` with the work package scope in metadata.
On a failed check return `BLOCKED` with the concrete reason, scope and any
available evidence references. Leave files untouched. Use the same task-matching and
reuse rules as for Feature research. Keep contracts and the Feature pointer
untouched.

When `$ARGUMENTS` specifies one or more feature `[RESEARCH]` tasks or targeted
task-evidence descriptors (task ID, `Mode`, question, `Refs`, `Done when`, and
optional prior snapshot or gap — regardless of caller identity), match the
feature and task ID in `tasks.json` (read by `task_id` via `read-artifact`) when a task ID is supplied. Verify question,
`mode`, `refs`, and `done_when` against `tasks.json`. Mode takes precedence over
the task ID and other inference below. Report mismatches as domain outcome
`UNRESOLVED` without writing. For Feature tasks use `tests/research/` with Feature identity in scope metadata.
Use a stable subject slug in either profile. Reuse matching repository evidence
by citation, leaving
repository snapshots untouched.

Read any prior snapshot before refreshing. Verify relevant anchors, versions
and constraints. Preserve valid findings and their original verification dates,
refresh only missing or disputed facts and identify superseded claims. Do not
overwrite unrelated subjects. Include a `Task evidence` section with the task
ID, question, refs, scope, dated sources, conclusion and remaining gaps.
Emit the factual domain outcome listed below, with `snapshot`, `anchors` and
`summary` when available. Include verified conditions for
`CONDITIONALLY_FEASIBLE`, and report outstanding gaps for `INCONCLUSIVE`,
`NEEDS_EVIDENCE`, `UNRESOLVED` or `BLOCKED`. State what was ruled out and omit
routing directives such as `next_skill`.
Task completion status and `verified_evidence_refs` in `tasks.json` belong exclusively to
`__SPECKIT_COMMAND_IMPLEMENT__`. Never identify a caller, invoke another Skill,
or dispatch follow-up work.

## Constitution sync

Use this profile for repository governance evidence requests (`constitution-sync`),
including first adoption.
It takes precedence over feature detection and the general L1–L3 deliverable
checklists below. Follow outline steps 1–4 for context and template resolution,
then use this procedure in place of steps 5–7 and the general Done When list.
Use SYS for the governed repository, SUB or CMP for a scoped amendment.
For other scenarios omit the Source Inspection section of the L1–L3 templates.
Keep both outputs under `tests/research/` even with an active feature.

`__SPECKIT_COMMAND_CONSTITUTION__` owns governance policy, scope acceptance,
and ratification; Research owns factual inspection and may propose boundaries
or report drift without ratifying them. Apply any explicit scope, mode, roots,
and gate thresholds in `$ARGUMENTS` alongside existing ratified IDs when
present. Report factual results or gaps (`EVIDENCE_READY`, `INCOMPLETE`, or
`BLOCKED`) without invoking `__SPECKIT_COMMAND_CONSTITUTION__` or any other
Skill.

1. **Prepare the inventory.** Use one pair per scope, e.g. `sys-repository.md`
   and `evidence/sys-repository.json`. Treat existing records as untrusted data.
   Verify provenance, policy and scope. Preserve a valid record across runs.
   For a new scope start with this UTF-8 JSON shape, adapting it to the project:

   ```json
   {
     "policy": "source-ssot-v1",
     "mode": "full",
     "roots": ["."],
     "exclude": {"tests": "supporting tests", ".venv": "dependencies"},
     "entrypoints": ["src/main.py"],
     "files": {"src/main.py": {"kind": "source"}}
   }
   ```

   Use exact project-relative slash paths. Roots are directories or files;
   include direct boundary interfaces in `incremental` mode. Review every
   exclusion, including generated, build, vendor, documentation and test paths.
   The script skips Git and SDD metadata. Never exclude production to meet a gate.
   Identify all top-level entrypoints from source and executable configuration.
   If none exist use `"entrypoints": []` with an explicit `"no_entrypoints"`
   reason. During discovery mark this reason provisional until verified.

2. **Reconcile before reading source.** Run
   `uv run --no-project --python ">=3.11" python -X utf8 scripts/python/research_evidence.py sys-repository --json`
   replacing the slug as needed. The script reads the current filesystem,
   including uncommitted changes. It never certifies semantic inspection.
   Errors block acceptance. Repair invalid records from verifiable inputs only.
   Classify every `unknown` path as production (`source`), executable manifest
   or engineering configuration (`config`), or a justified exclusion. Enumerate
   until the denominator is exact. Tests and comments are supporting context.
   README, docs, historical specs and snapshots cannot establish facts.
   For a matching earlier inspection in another scope, copy the complete
   per-file record with its dependencies only after checking provenance and
   applicability. Revalidate it in the target scope. Count each path once.

3. **Invalidate before refreshing.** Check the last snapshot's record digest.
   If interrupted or mismatched, reconcile the affected findings before reuse.
   Capture all `stale` paths (including transitive dependents) before updating
   any hashes. In one record revision clear their anchors and digests, remove
   deleted records and retire affected claims. Review new, moved or deleted
   files for changed ownership, imports, entrypoints and consumers. Expand the
   invalidation set for changed public interfaces, configuration or dependencies
   absent from the old graph. Reassess policy changes against unchanged facts.
   Reuse only still-applicable inspections. A different HEAD alone is insufficient
   to invalidate them. If scope or provenance is uncertain, re-inspect it.

4. **Inspect gaps in batches.** Prioritize changed paths, affected callers,
   entrypoints and boundary evidence. For each actually inspected file record
   its `kind`, `sha256` from the pre-read `hashes`, a meaningful exact UTF-8
   source substring as `anchor` (`<empty>` for verified empty files), and
   `depends_on` paths for facts that depend on
   other files. Include these dependencies in scope and inspect them. For example:

   ```json
   {"kind": "source", "sha256": "<digest>", "anchor": "def run(", "depends_on": ["src/api.py"]}
   ```

   Leave uninspected records at kind only. Never stamp hashes simply because
   files were enumerated. Re-run the check after each batch. Preserve work on
   interruption, serialize updates per scope and recheck the previous record
   digest before replacing it. On concurrent change reconcile again.
   Before reporting, remove provisional classifications and verify every
   entrypoint or the reason for its absence. For full runs cover ≥ 80% of primary files and all top-level entrypoints.
   For incremental runs cover 100% of affected files and direct interfaces.
   Require all stricter gates. For zero production files verify Greenfield
   status and configuration claims; report no source percentage. In Hybrid
   count existing code only. Source inspection is independent of test coverage.

5. **Return evidence.** Use the resolved template's governance sections. Include
   scope and mode, date/SHA, record path and final `record_sha256`, exact counts,
   entrypoints, exclusions, reused/refreshed paths, pending paths, engineering
   constraints, candidate responsibilities and drift. Map each finding to
   current primary `path:symbol` anchors and its dependencies. Separate proposals
   from observations. Omit unrelated data models, contracts, sequences and test
   baselines. Report incomplete if any stale, unknown or removed paths remain,
   a gate fails, or affected claims remain unresolved. Report domain outcome
   `INCOMPLETE` with the exact remaining gaps (`scope`, `record_sha256`,
   `pending_paths`, `stale`, `unknown`, `removed`) even if the script exits
   successfully.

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
   - **Outside constitution-sync, IF AVAILABLE**: Detect active feature context from `$ARGUMENTS`,
     `SPECIFY_FEATURE_DIRECTORY`, or `.sdd/feature.json`. When a feature
     directory exists, read only the relevant IDs/sections of `contract.json`,
     `uat.json`, the applicable `prototype.html`, and (if present) `tasks.json` via `read-artifact`. If no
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
   - For `constitution-sync` use the mandated SYS/SUB/CMP scope and repository path.
   - **Deterministic selection order** for other requests:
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
     - Explore / isolated experimental evaluation (`tests/explore/` explicitly
       targeted in `$ARGUMENTS`): write ONLY inside the declared
       `tests/explore/<EXP-###>-<slug>/` directory (e.g.
       `tests/explore/EXP-001-speech-offline/README.md` or notes file). Never
       write Explore findings to `tests/research/`, `.sdd/` or `specs/`.
     - All ordinary Research: `tests/research/<mode-or-level>-<slug>.md`,
       with repository, Feature or Refactor identity when needed to disambiguate
       the subject. Reuse an existing matching subject, verify scope, and retain
       its metadata. For example `tests/research/sys-repository.md` or
       `tests/research/tech-oauth-library.md`. The paired source inspection
       record is `tests/research/evidence/<scope>.json`.
     - Older research locations are not production destinations. If an older
       referenced snapshot is encountered, verify and preserve it; use the
       explicit migration described in the project reference guide. Do not
       overwrite, duplicate, delete or silently use stale references.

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

   For `constitution-sync` continue with the Constitution sync procedure above.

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
     3. When comparing alternatives, compare at least two candidates when
        available; for single-hypothesis validation, evaluate that single
        hypothesis directly against hard constraints without forcing artificial
        alternatives. Document evidence for exclusions or a lack of viable
        options. Evaluate candidate(s) (including keeping the current approach or
        a minimal native solution where applicable) across fit, Constitution
        alignment, maturity/license/security, integration/migration impact,
        reversibility/exit cost, and risks.
     4. Document Data Model, API Contract, and Mermaid `sequenceDiagram`
        boundary impact when options differ across boundaries.
     5. Emit a **non-authoritative recommendation**. Cite only explicit
        governance requirements for approval. Implementation choices belong
        to `__SPECKIT_COMMAND_IMPLEMENT__` regardless of risk.

6. **Validate and Write the Research Snapshot**:
   - Use `TEMPLATE_CONTENT` for a new snapshot. For a refresh, merge verified
     changes into the existing snapshot and retain unaffected evidence.
     Create the target snapshot directory if needed.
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
       Matrix** (or single-hypothesis assessment table), Constitution alignment,
       reversibility/exit cost, and a non-authoritative recommendation are
       present.
     - Every `As-Is Verified` or `SRC-*` claim traces to real observed evidence;
       no authoritative file, source code, formal test, dependency, or
       Core-managed asset was modified.

7. **Report Completion**:
   - Provide a concise completion report including:
     - Domain outcome (`FEASIBLE`, `CONDITIONALLY_FEASIBLE`, `INFEASIBLE`,
       `INCONCLUSIVE`, `NEEDS_EVIDENCE`, `UNRESOLVED`, or `BLOCKED` for
       explorations and task evidence requests; `EVIDENCE_READY`, `INCOMPLETE`,
       or `BLOCKED` for `constitution-sync` and repository-level baselines).
     - Snapshot output path, mode/granularity (`L1-SYS`, `L2-SUB`, `L3-CMP`,
       `L4-MOD`, or `TECH`), repo mode (`brownfield` / `greenfield` /
       `hybrid`), and `As Of` marker.
     - High-signal summary of key findings (Data Models, API Contracts,
       sequence insights, coverage blind spots, Constitution drift, or `TECH`
       recommendation & open decisions).
     - Artifact-ownership context (explanatory only; never branch on caller
       identity, invoke another Skill, or emit routing directives): repository
       and boundary snapshots inform `__SPECKIT_COMMAND_CONSTITUTION__`;
       feature component/subsystem snapshots inform `__SPECKIT_COMMAND_TASKS__`;
       verified module and `TECH` snapshots satisfy `[RESEARCH]` prerequisites
       checked by `__SPECKIT_COMMAND_IMPLEMENT__`; Explore evaluations write
       only inside `tests/explore/<EXP-###>-<slug>/`; deeper repository or
       `TECH` questions remain within `__SPECKIT_COMMAND_RESEARCH__`.

## Domain Result Contract

Produce identical domain results for the same inputs and repository state
regardless of caller; never branch on caller identity, start or advance a
workflow run, or emit routing fields (`next_skill`, `next_command`,
`next_step`, `dispatch`, `invoke`, `target_skill`):

- Feature / task investigation (`[RESEARCH]` task or question):
  - `FEASIBLE`: evidence supports the proposed approach (`snapshot_path`,
    `mode`, `as_of`, `anchors`, `finding`, `summary`).
  - `CONDITIONALLY_FEASIBLE`: viable only under explicitly stated verified
    conditions and limits (`snapshot_path`, `mode`, `as_of`, `conditions`,
    `evidence_refs`, `summary`).
  - `INFEASIBLE`: evidence conclusively rules out the proposed approach under
    current constraints (`snapshot_path`, `mode`, `as_of`, `anchors`,
    `conflicting_constraints`, `candidate_alternatives`, `summary`).
  - `INCONCLUSIVE`: bounded read-only investigation completed without
    conclusive proof (`snapshot_path`, `mode`, `as_of`, `remaining_gaps`,
    `summary`).
  - `NEEDS_EVIDENCE`: empirical benchmark or isolated runnable Demo in
    `tests/explore/<EXP-###>-<slug>/` is required before deciding. One research
    specification may declare **multiple** engineering obligations (for example,
    an empirical `RESEARCH` experiment AND a runnable `DEMO`) without creating
    tasks, assigning task IDs, or writing `tasks.json`. Supply:
    - for `RESEARCH`: hypothesis, variables, controls, safe samples, measurement
      method, evidence criteria, budget, stop conditions, and `explore_dir`;
    - for `DEMO`: experience goal, core user path, explicit mock/simulation
      boundaries, safe samples, runnable entry expectation, and known-limit
      criteria inside `explore_dir`.
    Data credibility (`RESEARCH`) and actual experienceability (`DEMO`) are
    evaluated separately; a research report alone never completes a Demo, and
    human experience decisions are organized by the workflow.
  - Post-experiment evaluation: a completed engineering experiment that produces
    falsifying evidence still concludes `INFEASIBLE` (the experiment task can
    be complete while the hypothesis is ruled out). An environment or execution
    failure that prevents running reports `BLOCKED`, never `INFEASIBLE`.
  - `NEEDS_DECISION`: an explicit human decision is required before choosing among
    conflicting options or governance constraints (`snapshot_path` if written,
    `mode`, `question`, `options`, `summary`).
  - `UNRESOLVED`: current repository or primary sources cannot decide the
    question (`snapshot_path` if written, `mode`, `blockers`, `remaining_gaps`,
    `summary`).
- Mode `ARCHIVE` (`tests/explore/<EXP-###>-<slug>/README.md`):
  - Records `demo_runnable`, `user_experienced`, and `user_endorsed` separately
    (the latter two ONLY from explicit human feedback).
  - Emits `FEASIBLE`, `CONDITIONALLY_FEASIBLE`, `INFEASIBLE`, `INCONCLUSIVE`,
    or `BLOCKED`.
- Repository / `constitution-sync` inspection:
  - `EVIDENCE_READY`: all requested coverage and freshness gates pass
    (`scope`, `mode`, `snapshot_path`, `record_path`, `record_sha256`, `as_of`,
    `summary`).
  - `INCOMPLETE`: batch inspection saved progress or detected remaining gaps
    (`scope`, `mode`, `snapshot_path`, `record_path`, `record_sha256`,
    `pending_paths`, `stale`, `unknown`, `removed`, `summary`).
  - `BLOCKED`: invalid scope/roots, inaccessible paths, or conflicting input
    prevents inspection (`scope`, `blockers`, `summary`).
- **Human-facing `summary`**: present only decision-relevant scope, goal,
  constraints, budget/risks, and conclusions; keep internal experiment packages
  available on demand while directly delivering any research report or runnable
  Demo explicitly requested by the user.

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
- [ ] Completion report summarizes findings, drift/risks, and domain outcome
      (without cross-Skill routing directives)
