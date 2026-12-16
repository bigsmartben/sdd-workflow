# System Research: [TARGET_SYSTEM_OR_REPOSITORY]
<!--
  Authoring contract for __SPECKIT_COMMAND_RESEARCH__ (remove authoring comments
  when writing the snapshot):
  - Granularity: L1 System (SYS-*). Keep findings at repository/system boundary
    altitude; do not descend into file-level call chains or internal class plans.
  - Constitution positioning: `.sdd/memory/constitution.md` is the supreme
    governance, evidence-policy, and SYS/SUB/CMP boundary authority. Cite
    ratified IDs and clauses by reference instead of copying Constitution prose.
    Sink concrete repository mappings, Data Models, API Contracts, Sequence
    Diagrams, tool/coverage gate inventory, and observed drift into this snapshot.
  - Mode rules:
    * brownfield: record As-Is Verified facts grounded in repository files,
      manifests, CI, and existing contracts.
    * greenfield: record Proposed Boundary assumptions and verified environment
      constraints; never fabricate non-existent files, symbols, or test runs.
    * hybrid: label existing systems as As-Is Verified and new systems as
      Proposed Boundary.
-->

- **Granularity**: `L1-SYS`
- **Repo Mode**: `[brownfield | greenfield | hybrid]`
- **Scenario**: `[constitution-sync | task-grounding | standalone]`
- **Target Scope**: `[SYS-### or repository root]`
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

## Repository Profile & Mode

- **Repository Topology**: `[single-package | monorepo | multi-service | empty-greenfield]`
- **Verified Toolchain & Runtime**: `[languages, runtimes, package managers, build/CI systems — or "none established yet" for greenfield]`
- **Mode Evidence**: `[concise factual basis for brownfield / greenfield / hybrid classification]`

## System Boundary Mapping (`SYS-*` -> `SUB-*`)

<!--
  Cite ratified SYS-* / SUB-* IDs from Constitution rather than duplicating
  normative boundary prose; focus on observed repository mapping and newly
  proposed candidates not yet in Constitution.
-->

| System ID | Name | Status | Subsystems (`SUB-*`) | Observed Mapping / Candidate Basis | Constitution Ref / Drift |
| --- | --- | --- | --- | --- | --- |
| `SYS-001` | `[System Name]` | `[As-Is Verified \| Proposed Boundary]` | `[SUB-001, SUB-002]` | `[top-level paths, manifests, or spec/input basis]` | `[Aligned with SYS-001 \| Missing in Constitution \| Drift: <brief fact>]` |

## System Data Model (Domain Ownership & Persistence Boundaries)

<!--
  System-level data model: record core domain concepts, which SYS-* owns each
  source of truth, primary persistence/storage boundaries, and cross-system
  data ownership. Omit internal table columns or private class fields.
-->

| Domain Entity / Store | Owning System | Status | Persistence / Source of Truth | Cross-System Consumers & Ownership Rules | Evidence Anchor / Basis |
| --- | --- | --- | --- | --- | --- |
| `[Entity or Store]` | `SYS-001` | `[As-Is Verified \| Proposed Boundary]` | `[e.g., SQL DB, local JSON state, external API]` | `[who reads/writes; ownership invariant]` | `[schema/config/doc anchor]` |

## System API Contracts (External Entry Points & Dependency Boundaries)

<!--
  System-level API contracts: inventory the external protocol surfaces exposed
  by each system and external systems depended upon, plus stability expectations.
-->

| Contract / Surface | Owner / External Party | Direction | Protocol / Format | Status | Stability & Compatibility Constraint | Evidence Anchor / Basis |
| --- | --- | --- | --- | --- | --- | --- |
| `[CLI / HTTP / RPC / Event / File Contract]` | `SYS-001` | `[Inbound \| Outbound]` | `[e.g., CLI JSON, REST, Webhook]` | `[As-Is Verified \| Proposed Boundary]` | `[e.g., backward-compatible, versioned, external SLA]` | `[entrypoint/contract path or spec ref]` |

## System Interface Sequence Diagrams

<!--
  Provide one or more valid Mermaid sequenceDiagram blocks showing key
  end-to-end flows across actors, SYS-* boundaries, and external systems.
  Mark new boundaries clearly in hybrid/greenfield mode.
-->

### Flow 1: [PRIMARY_END_TO_END_FLOW_NAME]

```mermaid
sequenceDiagram
    actor User as [Primary Actor]
    participant SYS1 as SYS-001 ([System Name])
    participant EXT as [External System or Store]

    User->>SYS1: [Trigger / External Contract]
    SYS1->>EXT: [Cross-System Call / Data Exchange]
    EXT-->>SYS1: [Response / Persisted Outcome]
    SYS1-->>User: [Observable Outcome]
```

## Global Quality Gates, Coverage Configuration & Constitution Alignment

### Global Verification & Coverage Gate Inventory

| Gate / Evidence Type | Constitution Ref | Command / Tooling | Coverage / Threshold Config | Current State |
| --- | --- | --- | --- | --- |
| `[Build / Test / Coverage / Lint / Security]` | `[Constitution <ID> or none]` | `[exact command or "not configured"]` | `[e.g., pytest-cov configured, no hard threshold / 80% CI gate / none]` | `[verified \| unverified \| not-configured]` |

### Constitution Alignment, Evidence Policy & Drift

- **Constitution File**: `[.sdd/memory/constitution.md present (vX.Y.Z) | template-unfilled | absent]`
- **Cited Governance & Evidence Clauses**: `[List applicable Constitution principle/gate IDs by reference only — never copy prose]`
- **Observed Drift / Missing Boundaries**: `[Factual mismatches between codebase and Constitution — report only, do not modify Constitution]`
- **Downstream Evidence Obligations**: `[Implementation/UAT/release evidence required by Constitution that cannot be claimed during research]`

## Open Questions, Risks & Tech Research Candidates

- **[RISK-001 / TECH-001]**: `[Ambiguous system boundary, external constraint, or unresolved technology selection needing __SPECKIT_COMMAND_CONSTITUTION__ decision or TECH research]`
