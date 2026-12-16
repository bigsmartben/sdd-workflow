# Component Research: [TARGET_COMPONENT]
<!--
  Authoring contract for __SPECKIT_COMMAND_RESEARCH__ (remove authoring comments
  when writing the snapshot):
  - Granularity: L3 Component (CMP-*). Bridge authoritative requirements and
    repository reality by mapping fourth-level MOD-* modules (sunk below
    Constitution's SYS/SUB/CMP boundary map), component Data Models, Component
    API Contracts, Interface Sequence Diagrams, Requirement Delta, reusable
    assets, and component test/coverage baselines & blind spots.
  - Constitution positioning: cite ratified Constitution principles, evidence
    clauses, and SYS/SUB/CMP IDs by reference — never copy Constitution prose.
  - Keep internal new-code design open for __SPECKIT_COMMAND_IMPLEMENT__:
    anchor existing facts and cross-boundary contracts without locking in
    private class designs, internal helper names, or new file-by-file code plans.
-->

- **Granularity**: `L3-CMP`
- **Repo Mode**: `[brownfield | greenfield | hybrid]`
- **Scenario**: `[task-grounding | constitution-sync | standalone]`
- **Target Scope**: `[SYS-### -> SUB-### -> CMP-###]`
- **Feature Context**: `[FEATURE_DIR or none]`
- **As Of**: `[YYYY-MM-DD] | [GIT_SHORT_SHA or unversioned]`
- **Authority**: Non-authoritative evidence snapshot (governed by `.sdd/memory/constitution.md` and frozen feature contracts)

<!-- Include only for constitution-sync. Keep the applicable boundary and drift
     sections below. Omit unrelated technical detail. -->
## Source Inspection

- **Record**: `[EVIDENCE_PATH]` at `[RECORD_SHA256]`
- **Mandate**: [MODE_ROOTS_EXCLUSIONS_AND_GATE_REFS]
- **Primary files and entrypoints**: [EXACT_COUNTS_OR_GREENFIELD_BASIS]
- **Reused / refreshed / pending paths**: [INSPECTION_DELTA]
- **Unresolved gaps**: [GAPS_OR_NONE]

| Finding or candidate | Production or executable config anchor | Dependencies | Drift / open decision |
| --- | --- | --- | --- |
| [OBSERVATION] | `[PATH_AND_SYMBOL]` | [DEPENDENCIES] | [ASSESSMENT] |

## Component Anchor & Module Breakdown (`CMP-*` -> `MOD-*`)

- **Hierarchy Anchor**: `[SYS-### -> SUB-### -> CMP-###: Component Name]` (boundary authority in `.sdd/memory/constitution.md`, or `Proposed Candidate` if not yet ratified)
- **Cited Constitution Clauses**: `[Applicable principle/quality/evidence IDs by reference only, or "none ratified"]`
- **Mode Evidence**: `[concise factual basis for brownfield / greenfield / hybrid classification]`

### Fourth-Level Module Inventory (`MOD-*`)

| Module ID | Name | Status | Responsibility | Source Location / Basis | Drill-Down Needed? |
| --- | --- | --- | --- | --- | --- |
| `MOD-001` | `[Module Name]` | `[As-Is Verified \| Proposed Boundary]` | `[Focused module responsibility]` | `[file/package path or greenfield placeholder]` | `[No \| Yes (L4)]` |

## Component Data Model (Entities, Schemas & State Transitions)

<!--
  Component-level data model: record authoritative entities owned or consumed
  by this component, real schema/field invariants, state transitions, and
  change impact (Unchanged / Extend / New / Migrate).
-->

| Entity / Model | Owner (`MOD-*`) | Status | Key Fields, Types & Invariants | State Transitions / Lifecycle | Feature Change Impact | Evidence Anchor / Basis |
| --- | --- | --- | --- | --- | --- | --- |
| `[Entity / Schema]` | `MOD-001` | `[As-Is Verified \| Proposed Boundary]` | `[essential fields, constraints, serialization format]` | `[e.g., pending -> active -> done]` | `[Unchanged \| Extend \| New \| Migrate \| N/A]` | `[path:symbol or spec ref]` |

## Component API Contracts (Public Endpoints, Commands & Interfaces)

<!--
  Document every public interface exposed or directly consumed by this component
  for the target scope. Distinguish frozen existing contracts from proposed new
  boundary contracts.
-->

| Interface / Endpoint / Command | Role | Status | Input Schema / Args | Output Schema / Return | Error & Compatibility Rules | Evidence Anchor / Basis |
| --- | --- | --- | --- | --- | --- | --- |
| `[Public API / Command / Method]` | `[Exposed \| Consumed]` | `[As-Is Verified \| Proposed Boundary]` | `[required/optional inputs]` | `[return shape / exit codes / side effects]` | `[error cases, idempotency, backward compatibility]` | `[path:symbol or spec ref]` |

## Component Interface Sequence Diagrams

<!--
  Provide Mermaid sequenceDiagram blocks for the key component or feature use
  cases, showing boundary entry, MOD-* / downstream CMP-* interactions, and
  error/edge paths.
-->

### Scenario 1: [KEY_COMPONENT_OR_FEATURE_SCENARIO]

```mermaid
sequenceDiagram
    participant Entry as [Caller / UI / CLI]
    participant MOD1 as MOD-001 ([Module Name])
    participant MOD2 as MOD-002 ([Module Name])
    participant Dep as [Adjacent CMP / Store]

    Entry->>MOD1: [Component API Call]
    MOD1->>MOD2: [Validate / Transform Data Model]
    alt Valid & Authorized
        MOD2->>Dep: [Read / Persist / Delegate]
        Dep-->>MOD2: [Result]
        MOD2-->>MOD1: [Updated State]
        MOD1-->>Entry: [Success Contract Response]
    else Validation / State Failure
        MOD2-->>MOD1: [Constraint Error]
        MOD1-->>Entry: [Error Contract Response]
    end
```

## Requirement-to-Code Delta

<!--
  Include when Feature Context is present (omit section when running standalone
  without a feature contract). Maps frozen contract refs to repository reality
  to inform incremental work packages, dependencies, and parallelism.
-->

| Spec Ref (`FR`/`SC`/`proto`/`UAT`) | Target (`CMP`/`MOD`) | Current State | Change Kind | Coupling / Dependency Hint |
| --- | --- | --- | --- | --- |
| `[FR-001, proto:anchor]` | `CMP-001 / MOD-001` | `[Present \| Partial \| Missing \| Conflict]` | `[Reuse \| Extend \| New \| Migrate & Compat]` | `[shared contract/state affecting task order or [P]]` |

## Reusable Modules, Test & Coverage Baseline

- **Reusable Modules & Patterns**: `[existing helpers, base classes, policy guards, or sibling patterns to reuse]`
- **Component Test Locations & Commands**: `[unit/contract test paths and exact commands, or "none yet" for greenfield]`
- **Coverage Baseline & Untested Blind Spots**: `[Scoped coverage result if configured & run, or NOT_AVAILABLE / NOT_RUN / GREENFIELD + statically identified untested paths/branches; never fabricate numbers or install new dependencies]`
- **Downstream Evidence Obligations**: `[Constitution- or contract-mandated verification evidence to produce during implementation/UAT]`
- **L4 Drill-Down & Tech Research Candidates**: `[high-risk modules, complex call chains, fragile invariants, or unresolved technology selections recommended for L4 MOD or TECH research]`
