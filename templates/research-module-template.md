# Module Research: [TARGET_MODULE_OR_TASK]
<!--
  Authoring contract for __SPECKIT_COMMAND_RESEARCH__ (remove authoring comments
  when writing the snapshot):
  - Granularity: L4 Module (MOD-*). Pre-implementation source grounding: verify
    real data structures, exact module interface contracts & side effects,
    source-level call-chain sequence diagrams, reusable helpers, and observed
    pre-change test & coverage baselines (including untested branch blind spots).
  - Constitution positioning: cite applicable Constitution principles, evidence
    clauses, and parent SYS/SUB/CMP IDs by reference — never copy Constitution
    prose.
  - Facts and constraints only: give __SPECKIT_COMMAND_IMPLEMENT__ verified
    ground truth without prescribing the final implementation code or patch.
  - Never fabricate file paths, symbol names, coverage metrics, or test outputs.
-->

- **Granularity**: `L4-MOD`
- **Repo Mode**: `[brownfield | greenfield | hybrid]`
- **Scenario**: `[implement-grounding | task-grounding | standalone]`
- **Target Scope**: `[SYS-### -> SUB-### -> CMP-### -> MOD-###]`
- **Related Task / Contract Refs**: `[T###, FR-###, proto:anchor, UAT-### or none]`
- **As Of**: `[YYYY-MM-DD] | [GIT_SHORT_SHA or unversioned]`
- **Authority**: Non-authoritative evidence snapshot (governed by `.sdd/memory/constitution.md` and frozen feature contracts)

## Module Anchor & Constitution References

- **Hierarchy Anchor**: `[SYS-### -> SUB-### -> CMP-### -> MOD-###: Module Name]`
- **Cited Constitution Clauses**: `[Applicable principle/quality/evidence IDs by reference only, or "none ratified"]`
- **Verified Source Files**: `[exact repository paths, or "none yet (greenfield)" with planned integration entrypoints]`
- **Mode Evidence**: `[concise factual basis for brownfield / greenfield / hybrid classification]`

## Verified Data Structures (Source-Level Data Model)

<!--
  Cite exact classes, dataclasses, structs, TypedDicts, schemas, or config
  formats from source with path:symbol anchors. For greenfield/new models, mark
  as Proposed Boundary and state only boundary-required fields and invariants.
-->

| Type / Schema | Status | Location (`path:symbol`) | Verified Fields, Types & Defaults | Nullability, Serialization & Invariants |
| --- | --- | --- | --- | --- |
| `[Class / Dataclass / Schema]` | `[As-Is Verified \| Proposed Boundary]` | `[src/path.py:SymbolName]` | `[exact field names, types, defaults]` | `[validation rules, JSON/UTF-8 encoding, ordering, invariants]` |

## Module Interface Contracts & Side Effects

<!--
  Record exact callable signatures, preconditions, postconditions, error/exit
  semantics, and external/state side effects for affected symbols.
-->

| Symbol (`path:symbol`) | Role | Status | Exact Signature / Protocol | Preconditions & Postconditions | Errors / Exit Codes & Side Effects |
| --- | --- | --- | --- | --- | --- |
| `[src/path.py:func_name]` | `[Entrypoint \| Modified \| Callee \| Caller]` | `[As-Is Verified \| Proposed Boundary]` | `[exact parameters and return type]` | `[required invariants before/after call]` | `[raised exceptions, locks, file writes, env vars, state mutations]` |

## Call-Chain Sequence Diagram (Source-Level)

<!--
  Provide a Mermaid sequenceDiagram tracing real callers, target module
  symbols, callees, IO/persistence calls, and failure/rollback paths so
  __SPECKIT_COMMAND_IMPLEMENT__ cannot break hidden call chains or ordering.
-->

```mermaid
sequenceDiagram
    participant Caller as [Caller (path:symbol)]
    participant Target as [Target MOD (path:symbol)]
    participant Helper as [Callee / Helper (path:symbol)]
    participant State as [File / DB / External IO]

    Caller->>Target: [Exact Call & Inputs]
    Target->>Helper: [Validation / Lookup]
    alt Normal Execution
        Target->>State: [Read / Lock / Write]
        State-->>Target: [Result]
        Target-->>Caller: [Return Value / Output]
    else Error / Boundary Failure
        Helper-->>Target: [Exception / Error Result]
        Target-->>Caller: [Error Propagation / Non-Zero Exit]
    end
```

## Reusable Helpers, Local Conventions & Guardrails

- **Directly Reusable Helpers**: `[path:symbol — what it already solves so implementation does not duplicate it]`
- **Reference Sibling Implementations**: `[path — established local pattern for error handling, CLI wiring, file I/O, or tests]`
- **Implementation Guardrails & Pitfalls**: `[concurrency/locking, path traversal, platform/encoding issues, backward-compatibility invariants — constraints only, not a prescribed code patch]`

## Pre-Change Test & Coverage Baseline

<!--
  Record real pre-change test and scoped coverage evidence for before/after
  regression comparison. When coverage tooling is unavailable or cannot run
  safely, record NOT_AVAILABLE or NOT_RUN and identify untested branch blind
  spots statically — never fabricate metrics or install new dependencies.
-->

| Test File / Scope | Exact Command | Pre-Change Observed Result | Scoped Coverage / Status | Untested Blind Spots & Regression Target |
| --- | --- | --- | --- | --- |
| `[tests/path/test_x.py]` | `[exact test or coverage command executed]` | `[PASS (N passed) \| FAIL (detail) \| NOT_RUN (reason) \| GREENFIELD]` | `[e.g., 74% stmt / NOT_AVAILABLE / NOT_RUN / GREENFIELD]` | `[untested error/edge branches needing regression protection before or during change]` |

### Downstream Evidence Obligations

- `[Cite Constitution evidence/quality clauses or contract criteria (e.g., positive/negative deterministic tests, before/after regression evidence, UAT) that __SPECKIT_COMMAND_IMPLEMENT__ must satisfy after editing code]`
