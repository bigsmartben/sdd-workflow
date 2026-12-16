# Technical Research: [RESEARCH_TOPIC_OR_DECISION]
<!--
  Authoring contract for __SPECKIT_COMMAND_RESEARCH__ (remove authoring comments
  when writing the snapshot):
  - Scope: orthogonal technical evaluation & feasibility research (libraries,
    SDKs, protocols, storage engines, external APIs, architecture patterns, or
    feasibility spikes). Works across Greenfield, Brownfield, and Hybrid repos.
  - Constitution positioning: Constitution remains the supreme governance and
    evidence-policy authority. Cite applicable Constitution principle, quality,
    security, compliance, and SYS/SUB/CMP IDs by reference — never copy
    Constitution prose or redefine ratified boundaries.
  - Evidence & freshness rules: cite dated primary sources (official docs,
    release versions, licenses, specs, or verified local checks). Clearly
    separate Verified Facts from Unverified Assumptions; never rely silently on
    undated training memory.
  - Anti-lock-in guard: evaluate irreversible or cross-boundary options and
    present a non-authoritative recommendation; leave reversible internal code
    implementation choices to __SPECKIT_COMMAND_IMPLEMENT__.
-->

- **Mode**: `TECH` (Technical Evaluation & Feasibility)
- **Repo Mode**: `[brownfield | greenfield | hybrid]`
- **Affected Boundary Anchor**: `[SYS-### / SUB-### / CMP-### / MOD-### or cross-cutting]`
- **Feature Context**: `[FEATURE_DIR or none]`
- **As Of**: `[YYYY-MM-DD] | [GIT_SHORT_SHA or unversioned]`
- **Authority**: Non-authoritative research recommendation (governed by `.sdd/memory/constitution.md` and frozen feature contracts)

## Problem Statement & Hard Constraints

- **Decision Question**: `[Concrete technical feasibility or option-selection question to resolve]`
- **Why Now (Irreversibility / Boundary Impact)**: `[Why this choice affects system/subsystem/component boundaries, contracts, or risk before implementation]`
- **Constitution Constraints Cited**: `[Cite Constitution principle/gate/boundary IDs only — e.g., Principle III, Security Gate, SYS-001 — without copying prose; or "none ratified"]`
- **Hard Functional & Operational Constraints**: `[Platform/OS, runtime version, performance, offline/security, license, backward-compatibility, or dependency constraints]`

## Evidence Sources & Freshness

<!--
  Every factual claim about an external library, protocol, API, or local spike
  must trace to a concrete dated source or observed local check.
-->

| Source ID | Source / Reference | Version / Date Verified | Kind | Key Verified Fact |
| --- | --- | --- | --- | --- |
| `SRC-001` | `[Official doc URL, repo manifest, spec, or local check command]` | `[vX.Y.Z / YYYY-MM-DD]` | `[Official Doc \| Repo Evidence \| Local Check \| Standard]` | `[Concrete verified capability, limit, or constraint]` |

## Candidate Options Comparison Matrix

| Option | Fit vs Hard Constraints | Constitution Alignment | Maturity, License & Security | Integration & Migration Impact | Reversibility / Exit Cost | Key Risks & Unknowns | Sources |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `[Option A]` | `[Meets / Partial / Fails + reason]` | `[Aligned / Conflicts with <ID>]` | `[version, maintenance, license, audit notes]` | `[impact on existing SYS/SUB/CMP or greenfield setup]` | `[Low \| Medium \| High — why]` | `[concrete risks or unverified assumptions]` | `[SRC-001]` |
| `[Option B]` | `[Meets / Partial / Fails + reason]` | `[Aligned / Conflicts with <ID>]` | `[version, maintenance, license, audit notes]` | `[impact on existing SYS/SUB/CMP or greenfield setup]` | `[Low \| Medium \| High — why]` | `[concrete risks or unverified assumptions]` | `[SRC-001]` |

## Boundary Contract & Interaction Impact

<!--
  Include when candidate options differ in Data Model, API Contract, or
  interaction sequence across boundaries; omit if purely internal/transparent.
-->

- **Data Model / Persistence Impact**: `[Schema, serialization, state ownership, or migration implications]`
- **API / Protocol Contract Impact**: `[External or cross-boundary contract constraints introduced or preserved]`
- **Interaction Sequence Notes**:

```mermaid
sequenceDiagram
    participant Caller as [Owning CMP / Boundary]
    participant Chosen as [Candidate Capability / External System]

    Caller->>Chosen: [Boundary Call / Protocol Exchange]
    alt Supported Path
        Chosen-->>Caller: [Verified Response / Outcome]
    else Constraint / Failure Mode
        Chosen-->>Caller: [Error / Fallback Semantics]
    end
```

## Non-Authoritative Recommendation & Decision Triggers

- **Recommended Direction**: `[Preferred option and concise rationale grounded in verified facts]`
- **Disqualified / Deferred Options**: `[Options ruled out and exact blocking constraint]`
- **Needs Human / Governance Decision**: `[Any Constitution amendment, license approval, new external dependency, or trade-off requiring explicit user confirmation]`
- **Left Open for `__SPECKIT_COMMAND_IMPLEMENT__`**: `[Reversible internal design and implementation details deliberately not locked here]`

## Downstream Evidence Obligations

<!--
  Separate research-phase verified facts from implementation/acceptance
  evidence required later by Constitution or feature contracts.
-->

| Constitution / Contract Ref | Obligation Phase | Required Evidence | Current Research Status |
| --- | --- | --- | --- |
| `[Constitution <ID> / SC-### / UAT-###]` | `[Implement \| UAT \| Release]` | `[e.g., positive/negative deterministic tests, regression baseline, security audit, cross-platform check]` | `[Not Yet Executed — Downstream Obligation]` |
