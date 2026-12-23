---
description: "Traceable work-package template for the frozen Specify contract"
---

# Tasks: [FEATURE NAME]

**Input contract**:
<!-- For NOT_APPLICABLE, omit the prototype link and coverage row. Omit
     proto: references for any task outside the UI contract. Never use N/A as an ID. -->
- [spec.md](./spec.md)
- [prototype.html](./prototype.html)
- [uat.md](./uat.md)

**Authority**: Specify defines what must be delivered. Task translates that
frozen contract into independently deliverable, verifiable work and owns the
task graph (`T###`, `Mode`, `Refs`, `Depends`, `Done when`, `Contract Coverage`;
Converge may only append a `Convergence` phase). Implement chooses the technical
approach, repository paths, and testing mechanisms, and exclusively owns task
completion checkboxes (`- [ ]` / `- [X]`). Workflow run continuation belongs to
Engine checkpoints under `.sdd/workflows/runs/`, never to `tasks.md`.

**Task types**:
- `[RESEARCH]`: evidence needed to resolve a material question (optional)
- `[BUILD]`: a requirement-level delivery or verification-enabling obligation
- Legacy `[UAT]` tasks already in an existing `tasks.md` stay valid; new lists contain none.
  Each `UAT-*` is covered by Verification Coverage rows instead.

**Format**:

```text
- [ ] T001 [US1] [BUILD] Requirement-level outcome | Refs: FR-001, proto:anchor | Depends: none | Done when: observable condition
```

<!--
  Replace every sample phase and task below.
  Do not create work for technology choices that the frozen contract does not
  make. Do not name frameworks, architectures, libraries, APIs, component
  classes, or file paths. Keep stable IDs and prototype anchors exact.
-->

<!-- Optional prerequisite in its owning phase. Remove this example.
- [ ] T008 [US1] [RESEARCH] Can export meet the memory limit? | Mode: CMP | Refs: FR-001, SC-003 | Depends: none | Done when: a cited baseline establishes whether the limit is met
Use Mode only for research: SYS, SUB, CMP, MOD or TECH. A consuming BUILD
lists T008 in Depends. Research may depend only on other research.
-->

## Phase 1: User Story 1 - [TITLE] (Priority: P1)

**Goal**: [Observable value delivered by this story]

**Independent Outcome**: [How this increment is verifiable on its own]

- [ ] T001 [US1] [BUILD] [Requirement-level work outcome] | Refs: [US1, FR-###, SC-###, proto:anchor] | Depends: none | Done when: [observable contract condition]
- [ ] T002 [US1] [BUILD] [Additional independent work outcome] | Refs: [FR-###, proto:anchor] | Depends: none | Done when: [observable contract condition]

**Checkpoint**: [User Story 1 is complete as an independently observable increment]

---

## Phase 2: User Story 2 - [TITLE] (Priority: P2)

**Goal**: [Observable value delivered by this story]

**Independent Outcome**: [How this increment is verifiable on its own]

- [ ] T003 [US2] [BUILD] [Requirement-level work outcome] | Refs: [US2, FR-###, SC-###, proto:anchor] | Depends: [task IDs, or none] | Done when: [observable contract condition]

**Checkpoint**: [User Story 2 is complete independently]

---

<!-- Add one phase per additional story in priority order. -->

## Phase [N]: Cross-Story Obligations

**Purpose**: Explicit FR/SC obligations that cannot be owned by one story
without changing the contract.

- [ ] TXXX [BUILD] [Requirement-level cross-story outcome] | Refs: [FR-###, SC-###, proto:anchor] | Depends: [task IDs] | Done when: [observable contract condition]

Remove this phase when no cross-story obligation exists.

---

## Verification Coverage

**Purpose**: Every verifiable condition in the frozen contract, the layer that
proves it, and the `[BUILD]` responsible. Automated verification is mandatory and
runs from the project's standard test entry without an Agent session. Implement
chooses the cases, tools and files and keeps the current-build results; the human
rows are reserved for Accept and are never Deliver work. `uat.md` stays unchanged.

<!-- Condition IDs are the source ID, optionally suffixed with /<detail>, such as
     UAT-001/PC1 (pass criterion) or UAT-001/SJ1 (subjective judgment). Kind is
     OBJECTIVE or HUMAN. Layer is UNIT, INTEGRATION, DELIVERABLE or HUMAN.
     An INTEGRATION row depends on every participating BUILD and requires
     assertions on results, related state, persistence and forbidden side effects,
     plus actual failure and recovery risks; without a collaboration boundary,
     write an auditable reason. Add at least one DELIVERABLE row. -->
| Condition | Source | Kind | Layer | Responsible BUILD | Depends | Done when |
|-----------|--------|------|-------|-------------------|---------|-----------|
| FR-001 | FR-001 | OBJECTIVE | UNIT | T001 | none | [normal, error, boundary and state-change cases pass from the standard test entry] |
| UAT-001/PC1 | UAT-001 | OBJECTIVE | INTEGRATION | T003 | T001, T002 | [participating components pass the success and failure paths with result, state and side-effect assertions] |
| UAT-001/SJ1 | UAT-001 | HUMAN | HUMAN | none | none | [left for human acceptance] |
| UAT-001 | UAT-001 | OBJECTIVE | DELIVERABLE | T004 | T003 | [the actual build starts and reaches the agreed entry in the acceptance environment] |

A failed, skipped, filtered, unexecuted or stale required test leaves its responsible
`[BUILD]` unchecked.

## Research evidence

<!-- Omit when unused. Keep citations outside task descriptions. Record durable
domain citations and findings only (never runtime continuation pointers or
workflow session state). Use one row per question and consumer set. Preserve
prior evidence on refresh. -->
| Consumers | Research ID or reuse | Subject and refs | Snapshot, anchor and version/date | Finding and decision |
|-----------|----------------------|------------------|----------------------------------|----------------------|
| [consumer IDs] | [ID or reuse] | [question and refs] | [source and scope] | [pending or evidenced conclusion, chosen approach or blocker] |

## Contract Coverage

Research never counts as delivery coverage.

| Source Kind | Source ID | Task IDs | Coverage Note |
|-------------|-----------|----------|---------------|
| FR | FR-001 | T001 | [How the work satisfies the requirement] |
| SC | SC-001 | T001 | [Observable completion evidence] |
| Prototype | [data-spec-ref] | T001 | [Behavior/state covered] |
| UAT | UAT-001 | T001, T003 | [BUILD and verification coverage] |

Every source item in the applicable contract artifacts must have
at least one task mapping. Every objective UAT condition must have a Verification
Coverage row with a layer and a responsible `[BUILD]`.

---

## Dependencies & Execution Order

### Phase Dependencies

- [User Story 1]: [none or exact task/phase dependency]
- [User Story 2]: [exact dependency; do not assume all stories are independent]
- Cross-Story Obligations: [exact dependency]
- Verification Coverage: Each row depends on the `[BUILD]` tasks that must be complete first

### Within Each Phase

- List task-ID dependencies explicitly.
- Keep `Depends:` minimal (direct prerequisites only). Assign new IDs from
  the maximum existing ID plus one. Preserve IDs and completed evidence.
- Follow dependencies even for higher-numbered prerequisites. Reject duplicate
  IDs, missing references, self-dependencies and cycles.
- Respect the frozen acceptance scenarios and requirement boundaries.
- Complete observable delivery before its dependent verification.

---

## Incremental Delivery

1. Complete the P1 story and its covering automated verification.
2. STOP and confirm the automated results pass on the current build.
3. Complete the next priority story without regressing completed outcomes.
4. Complete shared obligations and the deliverable verification.

Implement may choose how to realize the work, but may not use that freedom to
alter the frozen requirements, prototype contract, UAT expectations, or source
references.

## Notes

- `Depends:` expresses minimal direct prerequisites; independent work
  packages use `Depends: none`.
- `[BUILD]` does not prescribe a technical design.
- Verification rows are not tasks. Automated verification is mandatory and lives in
  `[BUILD]` `Done when` conditions and the Verification Coverage section.
  Implement records the results of the standard test entry for the current build;
  `uat.md` stays unchanged.
- Stop and return to Specify/Clarify for missing, conflicting, or unresolvable
  contract information.
