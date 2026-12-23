---
description: Implement the task work package, own the technical approach and the automated tests, and verify delivery
script: scripts/python/check_prerequisites.py --json --require-contract --require-tasks --include-tasks
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

Select the invocation scope from `$ARGUMENTS` before executing any task:

- **Explicit non-empty task selection is REQUIRED.** Empty task selection
  never defaults to selecting all unchecked tasks. If `$ARGUMENTS` does not
  specify explicit task IDs (`assigned_tasks`), stop immediately and return
  `BLOCKED` with `EMPTY_TASK_SELECTION` without editing any file.
- Execute ONLY the explicitly assigned task IDs (`assigned_tasks`), respecting
  any `excluded_tasks`. Preserve this original selection across runs; never
  store runtime session-recovery pointers in `tasks.md`. Announce and include
  only necessary transitive `[RESEARCH]` prerequisites when explicitly
  assigned. Never override explicit exclusions or permissions. Never
  auto-select a BUILD or UAT (including a legacy `[UAT]` task). An incomplete
  excluded prerequisite blocks its dependents, as does any unfinished BUILD or
  UAT outside the original selection.
- A selected BUILD carries its own verification: the covering automated tests,
  and the Verification Coverage rows it is responsible for, are part of that
  BUILD. A legacy `[UAT]` task is executed only when explicitly assigned.
- Leave out-of-scope tasks and their UAT entries unchanged.

## Non-Feature Work Package Profiles

Pass the matching context flag to `{SCRIPT}` as a separate quoted argument:

- **`--refactor-package <refactors/REF-###/vN/work-package.json>`**: Use the
  validated `TASKS`, `AUTHORIZATION`, `BASELINES`, and `CONTRACTS` (0/1/N)
  instead of resolving a Feature. Never touch `.sdd/feature.json`.
- **`--explore-dir <tests/explore/EXP-###-slug>`**: Execute assigned
  experiment tasks **strictly inside `tests/explore/<EXP-###>-<slug>/`**.
  Use isolated dependencies and safe desensitized samples. NEVER modify
  product code, production config, formal contracts, or routine CI suites;
  keep `ci_discovery: excluded` and zero reverse imports. Never touch
  `.sdd/feature.json`.
- **`--bug-package <bugs/<id>/bug-package.json>`** (or Feature-scoped
  `bug-package.json`): Validate the human `FIX_AUTHORIZATION`, `F-###` scope,
  target `product_version`, and optional 0/1 approved contract. Execute only
  the assigned corrective tasks with automated before/after regression tests
  that fail on the earlier build and pass on the fixed build from the standard
  test entry without an Agent. Never fabricate a Feature contract or touch
  `.sdd/feature.json`.

For each authorized refactor write to a path in either baseline's
`version_binding.source_digests`, confirm the expected live digest immediately
before writing. Once the write succeeds, verify the result and persist it before
returning control to the Harness. Maintain `migration-writes.json` beside the
work package with these fields:

- `authorization_digest`: the SHA-256 digest of the validated `authorization.json`.
- `writes`: a map keyed by project-relative source path. Each value has
  `before` (the original approved baseline digest) and `after` (the current
  verified digest, or JSON `null` for a verified deletion).
- Use lowercase `sha256:<hex>` strings. Preserve the original `before` digest
  across writes and update `after` only after another confirmed authorized
  write. If the file returns to its original digest, remove that entry.
  Keep the record absent while it has no entries.

Persist the record atomically after verifying the write result. A pause, a
checklist approval or task progress supplies no write evidence. If interrupted
before the record was persisted, reconcile only a write whose successful
operation and before/after digests can be established from the previous
Harness invocation and verified against the current file. Report `BLOCKED`
when this evidence is missing or when unexpected changes are present. Never
record an unexplained source change as an authorized write.

Execute only authorized migration stages. Compare observable behavior against
the pre-change baseline and verify the stated refactor targets separately.
Keep applicable approved contracts read-only. Stop affected stages on drift,
scope expansion or failed checks. Leave unrelated Feature artifacts and pointers
untouched. Record current-version evidence for both baseline checks. Report
`PHASE_COMPLETED` for an intermediate verified stage with later work remaining,
or `COMPLETE` for the completed selection once its checks pass.

## Outline

1. Run `{SCRIPT}` from repo root and parse FEATURE_DIR and AVAILABLE_DOCS list. All paths must be absolute. For single quotes in args like "I'm Groot", use escape syntax: e.g 'I'\''m Groot' (or double-quote if possible: "I'm Groot").

2. **Check checklists status** (if FEATURE_DIR/checklists/ exists):
   - Treat checklist markers as a read-only gate: scan checkbox state, report status, and ask before proceeding when needed; do NOT modify checklist files or markers
   - `checklists/requirements.md` is the built-in spec-quality checklist maintained by `__SPECKIT_COMMAND_SPECIFY__` and `__SPECKIT_COMMAND_CLARIFY__`; custom checklists generated by `__SPECKIT_COMMAND_CHECKLIST__` are reviewer-owned requirements-quality review artifacts
   - For custom checklists, `[x]` means the reviewer determined the requirements-quality criterion is satisfied; it does NOT mean implementation work is complete
   - Scan all checklist files in the checklists/ directory
   - For each checklist, count:
     - Total items: All lines matching `- [ ]` or `- [X]` or `- [x]`
     - Checked items: Lines matching `- [X]` or `- [x]`
     - Unchecked items: Lines matching `- [ ]`
   - Create a status table:

     ```text
     | Checklist | Total | Checked | Unchecked | Status |
     |-----------|-------|---------|-----------|--------|
     | ux.md     | 12    | 12      | 0         | ✓ PASS |
     | test.md   | 8     | 5       | 3         | ✗ FAIL |
     | security.md | 6   | 6       | 0         | ✓ PASS |
     ```

   - Calculate overall status:
     - **PASS**: All checklists have 0 unchecked items
     - **FAIL**: One or more checklists have unchecked items

   - **If any checklist has unchecked items** (and explicit human approval to proceed was not supplied in `$ARGUMENTS`):
     - Display the table with unchecked item counts
     - **STOP** before editing, present the question `"Some checklists have unchecked items. Do you want to proceed with implementation anyway?"`, and report domain outcome `NEEDS_DECISION` with the checklist status summary. Never bypass this decision autonomously; proceed to step 3 only when explicit human approval to proceed is provided, or report `BLOCKED` if declined.

   - **If all checklists are checked**:
     - Display the table showing all checklists passed
     - Automatically proceed to step 3

3. Load and analyze the implementation context:
   - **REQUIRED**: Read tasks.md for the complete task list and execution plan
   - **REQUIRED**: Read spec.md for requirements, stories, and success criteria
   - **When REQUIRED** (including legacy specs): Read prototype.html and
     reproduce its visual styling, layout, component hierarchy, interactions,
     responsive behavior and states. Verify the result against the approved
     HTML. Do not redesign from source references or substitute a design link.
   - For justified `NOT_APPLICABLE`, skip HTML and verify preserved behavior.
     Check `AVAILABLE_DOCS` against the spec. If an exemption contradicts a UI
     change or a UI scenario lacks anchors, stop and return the contract to
     `__SPECKIT_COMMAND_SPECIFY__`. Preserve `N/A` for non-UI scenarios.
   - **REQUIRED**: Read uat.md for UAT scenarios and expected results
   - **IF EXISTS**: Read .sdd/memory/constitution.md for governance constraints
   - Resolve Constitution-approved engineering decisions using
     `contract_check.py check-engineering-governance`; within Deliver compare
     the initial run fingerprint before each selected BUILD or resumed write.
     Read the owning artifacts and applicable decision scope. Invalid, altered
     or missing references block affected writes. A proposed deviation requires
     NEEDS_DECISION and explicit governance approval; a general delivery
     authorization is insufficient. If the governing baseline changes, stop the
     old Deliver and reauthorize with the newly ratified baseline.
   - Do not use `plan.md`, data-model, research, or API-contract artifacts as
     authority. Task owns work decomposition; Implement owns the technical
     design and may choose the repository structures required by the task.

4. **Prepare the selected invocation**:
   - Parse tasks.md for task phases, explicit dependencies, task type
     (`[RESEARCH]`, `[BUILD]` or `[UAT]`), story, exact source references,
     `Mode` for research and `Done when` conditions. Legacy BUILD/UAT lists
     need no new fields.
   - Check the whole graph for duplicate IDs, missing references, self-links
     and cycles. Reject malformed research modes, research depending on
     delivery and UAT depending directly on anything except BUILD. Verify
     selected IDs exist. Follow higher-numbered prerequisites as declared.
   - Apply Evidence Verification and Prerequisite Reporting below before
     choosing an approach for each affected BUILD and whenever new evidence
     invalidates it. Skip setup, ignore-file changes and coding for
     research-only work or blocked tasks.
   - **Choose the technical approach**: Select the architecture, languages,
     libraries, component boundaries, testing mechanisms, and file paths that
     best satisfy the selected work, frozen outcomes, and constitution.
     Decide autonomously even for high-impact or irreversible choices only where
     no ratified engineering decision constrains that choice. Observe
     explicit Constitution approvals, frozen scope and execution permissions.
     Record the choice and supporting citations in Research evidence when used.
   - Optional file paths in legacy/custom tasks are hints only; generate and
     own file paths for the core work packages during implementation.
   - **Assess change impact**: Before editing for a selected BUILD, identify
     affected files, dependencies, observable contracts and checks for behavior
     at risk. Reassess as dependencies emerge. Apply Evidence Verification and
     Prerequisite Reporting for material gaps and keep delivery within the
     selected scope.
   - Only after choosing the approach, perform Project Setup Verification when
     it introduces or uses the corresponding tooling. Do not make unrelated
     setup edits for out-of-scope work.
   - Create/verify ignore files based on the actual selected implementation:

   **Detection & Creation Logic**:
   - If the selected approach creates repository-generated artifacts, check
     whether this is a git repository and create/verify .gitignore:

     ```sh
     git rev-parse --git-dir 2>/dev/null
     ```

   - Check if Dockerfile* exists or the chosen implementation uses Docker -> create/verify .dockerignore
   - Check if .eslintrc* exists → create/verify .eslintignore
   - Check if eslint.config.* exists → ensure the config's `ignores` entries cover required patterns
   - Check if .prettierrc* exists → create/verify .prettierignore
   - Check if .npmrc or package.json exists → create/verify .npmignore (if publishing)
   - Check if terraform files (*.tf) exist → create/verify .terraformignore
   - Check if .helmignore needed (helm charts present) → create/verify .helmignore

   **If ignore file already exists**: Verify it contains essential patterns, append missing critical patterns only
   **If ignore file missing**: Create with full pattern set for detected technology

   **Common Patterns by Technology** (selected by Implement and detected in the
   repository):
   - **Node.js/JavaScript/TypeScript**: `node_modules/`, `dist/`, `build/`, `*.log`, `.env*`
   - **Python**: `__pycache__/`, `*.pyc`, `.venv/`, `venv/`, `dist/`, `*.egg-info/`
   - **Java**: `target/`, `*.class`, `*.jar`, `.gradle/`, `build/`
   - **C#/.NET**: `bin/`, `obj/`, `*.user`, `*.suo`, `packages/`
   - **Go**: `*.exe`, `*.test`, `vendor/`, `*.out`
   - **Ruby**: `.bundle/`, `log/`, `tmp/`, `*.gem`, `vendor/bundle/`
   - **PHP**: `vendor/`, `*.log`, `*.cache`, `*.env`
   - **Rust**: `target/`, `debug/`, `release/`, `*.rs.bk`, `*.rlib`, `*.prof*`, `.idea/`, `*.log`, `.env*`
   - **Kotlin**: `build/`, `out/`, `.gradle/`, `.idea/`, `*.class`, `*.jar`, `*.iml`, `*.log`, `.env*`
   - **C++**: `build/`, `bin/`, `obj/`, `out/`, `*.o`, `*.so`, `*.a`, `*.exe`, `*.dll`, `.idea/`, `*.log`, `.env*`
   - **C**: `build/`, `bin/`, `obj/`, `out/`, `*.o`, `*.a`, `*.so`, `*.exe`, `*.dll`, `autom4te.cache/`, `config.status`, `config.log`, `.idea/`, `*.log`, `.env*`
   - **Swift**: `.build/`, `DerivedData/`, `*.swiftpm/`, `Packages/`
   - **R**: `.Rproj.user/`, `.Rhistory`, `.RData`, `.Ruserdata`, `*.Rproj`, `packrat/`, `renv/`
   - **Universal**: `.DS_Store`, `Thumbs.db`, `*.tmp`, `*.swp`, `.vscode/`, `.idea/`

   **Tool-Specific Patterns**:
   - **Docker**: `node_modules/`, `.git/`, `Dockerfile*`, `.dockerignore`, `*.log*`, `.env*`, `coverage/`
   - **ESLint**: `node_modules/`, `dist/`, `build/`, `coverage/`, `*.min.js`
   - **Prettier**: `node_modules/`, `dist/`, `build/`, `coverage/`, `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`
   - **Terraform**: `.terraform/`, `*.tfstate*`, `*.tfvars`, `.terraform.lock.hcl`
   - **Kubernetes/k8s**: `*.secret.yaml`, `secrets/`, `.kube/`, `kubeconfig*`, `*.key`, `*.crt`

5. Execute implementation following the task plan:
   - **Scope-limited execution**: Execute only the selected tasks
   - **Dependency-aware execution**: Treat phase headings as organization, not
     as permission to run unselected work. Respect explicit task dependencies
     and independently verifiable delivery checkpoints.
   - **Respect dependencies**: Execute selected tasks in dependency order. A
     task is ready only after every task ID in its `Depends:` field is
     complete. Use priority then ID only among ready peers. Independent tasks whose
     dependencies are satisfied may also be coordinated independently when
     their chosen implementation paths do not conflict.
   - **File-based coordination**: After choosing implementation paths, run
     tasks affecting the same files sequentially even if the requirement-level
     work packages were otherwise independent
   - **Validation checkpoints**: Verify each selected delivery checkpoint before
     proceeding

6. Implementation execution rules:
   - **Verify `[RESEARCH]` tasks**: Apply Evidence Verification and Prerequisite
     Reporting below for selected research, including research-only runs. A
     conclusive negative answer allows dependent TECH evaluation of
     alternatives, but cannot by itself release the dependent BUILD.
   - **Diagnose defects**: Before changing production code, reproduce the
     failure when feasible and use observations to test the suspected cause.
     Distinguish confirmed causes from hypotheses in the reported evidence.
   - **Tests before code (mandatory)**: Apply Constitution `## Verification Obligations`
     (template defaults if absent) and the `## Verification Coverage` rows in
     `tasks.md`. Verification is required even when the task does not ask for tests:
     for new or changed deterministic behavior, write the test first and observe it
     fail because the target behavior is missing, then implement and keep it passing;
     for defects, add or reuse the lowest-layer regression test; for refactors, prove
     behavior is unchanged. If automation is infeasible, keep the work unchecked and
     report the gap and available alternative.
   - **Own the automated test assets**: Design, reuse, and maintain the tests and
     data preparation they need, wired into the project's standard test discovery,
     entry, and CI or delivery checks per project policy. Choose the means; the
     standard entry's native output is the record (without an Agent session).
   - **Cover real collaboration boundaries**: Cover every boundary and risk named
     in each BUILD's `Done when` and `## Verification Coverage` row without a test
     double or driver that bypasses the boundary it claims to cover.
   - **UI**: Verify a UI BUILD on the real rendered product against the prototype
     anchors (layout, styling, interaction states) and fix deviations before
     completion. Non-UI work needs no screenshots.
   - **Reuse results**: Follow Constitution's build-bound reuse rule; a blocked
     environment leaves verification unverified until it actually passes.
   - **Preserve behavior during refactoring**: Establish a baseline for
     affected observable contracts before editing. Add characterization tests
     where needed. Run the same checks afterward and investigate differences
     against the frozen contract. Checks for unchanged behavior should pass
     both before and after the refactor.
   - **Deliver `[BUILD]` tasks**: Implement the exact requirement/prototype/SC
     contract and preserve source identifiers in progress and results. Mark a
     `[BUILD]` complete only when its `Done when` holds, its covering automated
     tests exist, were discovered by the standard entry, and passed on the current
     build, and its UI verification (if any) shows no deviation.
   - **Legacy `[UAT]` tasks** (present only in older `tasks.md` files):
     - Locate the exact `UAT-*` in `uat.md` and treat `uat.md` as strictly read-only.
     - Satisfy its objective Pass Criteria through automated tests plus the
       deliverable check; do not rehearse the scenario by hand. Subjective-judgment
       cues stay for human acceptance.
     - Never write `Status`, `Actual Result`, `Evidence`, `Deviation`, or
       human signoffs into `uat.md`, and leave every baseline field verbatim.
     - Never change a frozen expectation to make a failing implementation pass.
     - Do not treat `FAILED`, `NOT_RUN`, or `UNVERIFIABLE` (blocked
       environment/data) as task completion. Leave failed/blocked work unchecked
       and report the exact blocker or missing environment/data.
     - Check the task off only when every objective condition it covers has a
       passing current-build result. A separate `EVD-###` record is optional and
       only for what native test output cannot show.
     - When the results indicate a defect or conflict in the frozen
       requirement, prototype, or UAT expectation rather than in the
       implementation, stop the affected work and report the contract conflict
       to `__SPECKIT_COMMAND_SPECIFY__` or `__SPECKIT_COMMAND_CLARIFY__` before
       regenerating dependent tasks with `__SPECKIT_COMMAND_TASKS__`.

7. Progress tracking and error handling:
   - Report progress after each completed task
   - When a task fails or is blocked, leave it unchecked, record the failure
     or blocker with context, skip any selected tasks that directly or
     transitively depend on it (leaving them unchecked and reporting the
     upstream blocker), and continue executing remaining selected tasks whose
     dependencies are satisfied
   - Do not convert a selected task's failure, a failed required test, or a
     `NOT_RUN`/`UNVERIFIABLE` block into completion or a checked task
   - Provide clear error messages with context for debugging
   - Explain missing prerequisites, missing environment/data, or evidence gaps
     clearly if implementation cannot proceed
   - **IMPORTANT** For completed tasks, make sure to mark the task off as [X] in the tasks file.

8. Completion validation:
   - Review the actual changes against the selected scope, frozen contract
     and applicable Constitution. Check failure paths, compatibility, missing
     evidence and unrelated edits. Correct in-scope issues, rerun affected
     checks and report unresolved findings or verification limits.
   - A scoped run is complete only when every selected task satisfies its
     `Done when` condition; every required automated test it names was
     discovered and passed from the project's standard test entry on the current
     build.
   - If selected work is incomplete, failed, or blocked, report the invocation
     as `PARTIAL` or `BLOCKED` (or `NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, or
     `NEEDS_DECISION` when paused on an explicit prerequisite, research task,
     or human choice); this is not full feature completion.
   - Leave out-of-scope tasks unchanged and preserve `uat.md` byte-for-byte
     unchanged.
   - Check that implemented features match `spec.md`, the required UI contract
     (if applicable), and the frozen UAT expectations in `uat.md`.
   - Run the affected tests through the project's standard entry, confirm every
     required test was discovered, executed, and passed (not filtered, skipped, or
     zero executed), and record the entry, target build, and native report paths.
   - Confirm no required test depends on an Agent for operation or judgment.

Note: This command assumes a complete task breakdown exists in `tasks.md`
(owned by `__SPECKIT_COMMAND_TASKS__`). If `tasks.md` is missing or
structurally invalid, report `BLOCKED` explaining the missing task breakdown
without invoking other Skills.

## Evidence Verification and Prerequisite Reporting

Only Task may add tasks or change edges (`__SPECKIT_COMMAND_TASKS__` owns the
task graph and `Depends:` edges; `__SPECKIT_COMMAND_RESEARCH__` or any
compliant producer owns research snapshots under `tests/research/` and Explore assets
under `tests/explore/`). Implement **MUST NOT** directly invoke or delegate to
other Skills, keep a cross-Skill request open, or store session-recovery
pointers in `tasks.md`. On resume with updated artifacts, reload the original
selection from `$ARGUMENTS`, revalidate `tasks.md`, and recheck saved snapshots.

1. **Verify existing snapshots regardless of producer**: Recheck applicable
   snapshots under `tests/research/` and `tests/explore/` against
   current refs using Task's recorded paths and
   `contract_check.py find-experiment-evidence --target-ref <ref> --json` where
   relevant. Candidate records do not decide suitability; verify actual
   conditions and question against the consuming task. Check the snapshots against
   current source anchors, versions, constraints, and `Done when`. Accept any
   valid snapshot whose anchors, scope, and freshness satisfy the task contract,
   regardless of whether it was produced by `__SPECKIT_COMMAND_RESEARCH__` or
   prepared beforehand. Reject stale, narrower-scope, or mismatched snapshots.
   Reuse verified answers across tasks. A checkbox alone cannot establish
   feasibility. Routine code inspection stays in Implement.
2. **Finish independent ready work first**: Before stopping on a missing
   prerequisite or unverified research task, execute any remaining selected
   `[BUILD]` or `[UAT]` tasks whose `Depends:` chains and evidence are already
   satisfied, marking completed tasks `[X]`.
3. **Evaluate ready `[RESEARCH]` prerequisites from saved snapshots**: When a
   matching verified snapshot exists for an unchecked `[RESEARCH]` task in
   scope, record its snapshot path, source anchors, version or date, finding
   (`FEASIBLE`, `INFEASIBLE`, or `UNRESOLVED`), and affected IDs under
   `## Research evidence` in `tasks.md`. Check off (`[X]`) the `[RESEARCH]`
   task only when its finding is conclusive (`FEASIBLE` or supported
   `INFEASIBLE`). Use the same record for a reused answer. Never re-request a
   completed negative finding for the same constraints. Recheck the latest
   evidence for the actual chosen approach:
   - `FEASIBLE`: resume and execute the dependent selected work once all
     prerequisites hold.
   - `INFEASIBLE`: a supported negative answer completes that investigation.
     Adopt a verified compliant alternative if already available. If choosing a
     compliant alternative requires a distinct `TECH` investigation not yet
     modeled in `tasks.md`, report `NEEDS_PREREQUISITES` with the alternative
     question and affected IDs. With no compliant option, leave dependent
     delivery unchecked and report `BLOCKED` with conflicting constraints and
     sources.
   - `UNRESOLVED` or missing/stale snapshot: keep the `[RESEARCH]` task
     unchecked. If the `[RESEARCH]` task is ready in `tasks.md` and awaits
     investigation, report `NEEDS_EVIDENCE` with the exact ready research task
     metadata (`id`, `mode`, `question`, `refs`, `done_when`, `prior_snapshot`,
     `gap`). If a prior investigation concluded `UNRESOLVED` under unchanged
     constraints and no ready prerequisite can resolve it, record the exact
     blocker, skip its dependent chain, and report `PARTIAL` or `BLOCKED`.
4. **Report missing task-graph prerequisites without editing the graph**: When a
   new material evidence gap or invalidated assumption requires adding a
   `[RESEARCH]` task or updating `Depends:` edges in `tasks.md`, pause only the
   affected work and report `NEEDS_PREREQUISITES` with the preserved
   `original_selection`, `affected_tasks`, `refs`, `questions`, observed facts,
   prior citations, and deterministic `gap_fingerprint`. If no evidence or
   dependency changed and no prerequisite can resolve the gap, report `BLOCKED`
   instead of repeating the same gap.
5. **Preserve delivery truth**: Report added research IDs separately from the
   original scope, reused evidence, decisions, and blockers. Do not claim
   delivery or verification success from research alone.

## Domain Result Contract

Produce the same domain result for identical inputs and repository artifacts
regardless of caller; never branch on caller identity, start or advance a
workflow run, or emit routing fields (`next_skill`, `next_command`,
`next_step`, `dispatch`, `invoke`, `target_skill`):

- `COMPLETE`: every selected task satisfies its `Done when` condition and its
  required automated tests passed on the current build (`test_results`: the
  standard entry, target build, and native report paths).
- `NEEDS_PREREQUISITES`: one or more selected tasks require incremental
  `[RESEARCH]` task additions or `Depends:` edge updates in `tasks.md`
  (`original_selection`, `completed_tasks`, `affected_tasks`, `questions`,
  `observed_facts`, `prior_citations`, `gap_fingerprint`, `summary`).
- `NEEDS_EVIDENCE`: one or more ready `[RESEARCH]` tasks in `tasks.md` lack
  valid, current snapshot evidence (`original_selection`, `completed_tasks`,
  `affected_tasks`, `research_tasks`, `gap_fingerprint`, `summary`).
- `NEEDS_DECISION`: an explicit human approval or boundary choice is required
  before proceeding (such as unchecked review checklists), with the exact
  `question`, a distinct string list `options` including `reject` (use
  `["approve", "reject"]` for unchecked checklists), `affected_tasks`, and
  `summary`. Apply a recorded human choice only to the question and task scope
  presented with it.
- `SCOPE_EXCEEDED`: corrective repair would exceed its authorized findings
  or files. Stop the affected work and report the tested product version,
  contract revision, required scope change, `affected_tasks`, and
  `affected_findings`. Continue only independent authorized work.
- `PARTIAL`: some selected tasks completed while remaining selected tasks failed
  or remain blocked by unresolved upstream dependencies (`completed_tasks`,
  `remaining_tasks`, `blockers`, `summary`).
- `BLOCKED`: no selected work can proceed due to missing/invalid contract or
  task graph, declined gate decision, or conclusive `INFEASIBLE` constraints
  without a compliant alternative (`affected_tasks`, `blockers`, `summary`).

## Completion Report

Report the selected scope and final domain outcome (`COMPLETE`,
`NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, `SCOPE_EXCEEDED`,
`PHASE_COMPLETED`, `PARTIAL`, or `BLOCKED`), completed and remaining selected tasks, untouched out-of-scope
work, test results, evidence, deviations, and any required contract revision in
`__SPECKIT_COMMAND_SPECIFY__` or `__SPECKIT_COMMAND_CLARIFY__`.

## Done When

- [ ] Invocation scope derived from `$ARGUMENTS`; only necessary research prerequisites included
- [ ] Every completed selected task marked `[X]`; failed or blocked selected
      tasks remain unchecked; out-of-scope task state remains unchanged
- [ ] A scoped run is reported `COMPLETE` only when every selected task satisfies
      its completion condition and every required automated test passes on the
      current build
- [ ] Implementation validated against the frozen Specify contract and task completion conditions
- [ ] Every required test runs from the standard entry without an Agent session
- [ ] Structured domain outcome and completion summary reported without cross-Skill routing directives
