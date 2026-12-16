# Subsystem Research: [TARGET_SUBSYSTEM]
<!--
  Authoring contract for __SPECKIT_COMMAND_RESEARCH__ (remove authoring comments
  when writing the snapshot):
  - Granularity: L2 Subsystem (SUB-*). Focus on component topology, cross-subsystem
    data models, sub-to-sub contracts, collaboration sequences, coupling hotspots,
    and verification/coverage gate configuration.
  - Constitution positioning: cite ratified Constitution principles, evidence
    gates, and SYS/SUB/CMP IDs by reference — never copy Constitution prose or
    redefine ratified boundaries.
  - Mode rules:
    * brownfield: cite verified source roots, contracts, and integration tests.
    * greenfield: record Proposed Boundary assumptions and external constraints
      without fabricating non-existent code paths.
    * hybrid: distinguish As-Is Verified components/contracts from Proposed
      Boundary additions.
-->

- **Granularity**: `L2-SUB`
- **Repo Mode**: `[brownfield | greenfield | hybrid]`
- **Scenario**: `[constitution-sync | task-grounding | standalone]`
- **Target Scope**: `[SYS-### -> SUB-###]`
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

## Parent System Context & Constitution References

- **Hierarchy Anchor**: `[SYS-### -> SUB-###: Subsystem Name]` (boundary authority in `.sdd/memory/constitution.md`, or `Proposed Candidate` if not yet ratified)
- **Cited Constitution Clauses**: `[Applicable principle/quality/evidence IDs by reference only, or "none ratified"]`
- **Mode Evidence**: `[concise factual basis for brownfield / greenfield / hybrid classification]`

## Component Topology (`SUB-*` -> `CMP-*`)

| Component ID | Name | Status | Source Area / Candidate Basis | Feature Impact | Constitution Ref / Drift |
| --- | --- | --- | --- | --- | --- |
| `CMP-001` | `[Component Name]` | `[As-Is Verified \| Proposed Boundary]` | `[package/directory path or spec basis]` | `[Unchanged \| Extend \| New \| Migrate \| N/A]` | `[Aligned \| Missing in Constitution \| Drift: <fact>]` |

## Subsystem Data Model (Cross-Boundary Entities & Shared State)

<!--
  Subsystem-level data model: document shared aggregates, cross-subsystem DTOs,
  events, shared state/files, ownership, and consistency boundaries.
-->

| Entity / Message / Shared State | Owner (`CMP-*`) | Consumers (`SUB-*` / `CMP-*`) | Status | Core Fields / Invariants | Persistence / Consistency Boundary | Evidence Anchor / Basis |
| --- | --- | --- | --- | --- | --- | --- |
| `[Entity or Event]` | `CMP-001` | `[SUB-002 / CMP-003]` | `[As-Is Verified \| Proposed Boundary]` | `[key identifiers, state invariants, lifecycle]` | `[transactional, file-locked, eventual, stateless]` | `[path:symbol or spec ref]` |

## Subsystem API Contracts (Sub-to-Sub & Key Cross-Component Boundaries)

<!--
  Document public interfaces crossing this subsystem boundary (inbound and
  outbound), including protocols, payload shapes, error semantics, and backward
  compatibility rules.
-->

| Contract ID / Name | Provider -> Consumer | Protocol / Mechanism | Status | Input / Output Summary | Error & Compatibility Semantics | Evidence Anchor / Basis |
| --- | --- | --- | --- | --- | --- | --- |
| `[API / CLI / Event / Interface]` | `[SUB-001/CMP-001 -> SUB-002]` | `[function, HTTP, CLI JSON, queue, file]` | `[As-Is Verified \| Proposed Boundary]` | `[key request/response shape]` | `[failure behavior; breaking-change constraints]` | `[path:symbol or schema path]` |

## Subsystem Interface Sequence Diagrams

<!--
  Provide Mermaid sequenceDiagram blocks showing cross-subsystem and key
  component collaboration, including async handoffs and failure/fallback paths.
-->

### Collaboration 1: [KEY_SUBSYSTEM_INTERACTION_NAME]

```mermaid
sequenceDiagram
    participant Caller as [Upstream SUB/Actor]
    participant CMP1 as CMP-001 ([Component Name])
    participant CMP2 as CMP-002 ([Component Name])
    participant Down as [Downstream SUB / Store]

    Caller->>CMP1: [Inbound Contract Call]
    CMP1->>CMP2: [Cross-Component Exchange]
    alt Success Path
        CMP2->>Down: [Persist / Downstream Call]
        Down-->>CMP2: [Ack / Data]
        CMP2-->>CMP1: [Result]
        CMP1-->>Caller: [Contract Response]
    else Failure / Validation Error
        CMP2-->>CMP1: [Typed Error / Rejection]
        CMP1-->>Caller: [Failure Contract Response]
    end
```

## Shared Capabilities & Coupling Hotspots

- **Reusable Subsystem Capabilities**: `[existing shared helpers, validators, adapters, or state machinery]`
- **Coupling Hotspots (Ordering / Parallelism Risks)**: `[shared state, lock files, ordering constraints, or cross-component dependencies that constrain parallel execution]`
- **Constitution Alignment / Drift**: `[factual boundary overlap or compliance mismatch observed against cited Constitution clauses]`

## Subsystem Verification & Coverage Configuration

- **Integration / Contract Test Locations**: `[paths or "none yet" for greenfield]`
- **Verification & Coverage Tooling**: `[exact commands and whether coverage instrumentation/gates apply at this subsystem]`
- **Downstream Evidence Obligations**: `[Constitution- or contract-mandated verification evidence to produce during implementation/UAT]`
- **Risks, L3/L4 Drill-Down & Tech Research Candidates**: `[high-risk components or unresolved technical options needing deeper grounding or TECH research]`
