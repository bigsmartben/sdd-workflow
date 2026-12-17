# DSL Alignment Contract

Reply in the user's language using canonical DSL IDs and names from `.sdd/memory/domain.md` (and ratified `SYS-*`/`SUB-*`/`CMP-*` IDs from `.sdd/memory/constitution.md` when present). Never silently substitute unmapped synonyms or unexplained shorthand.

- Mark concepts missing from the DSL corpus as `[NEW: <PREFIX>-<ID>]`.
- Mark semantic conflicts with existing corpus entries or Constitution boundaries as `[CONFLICT: <reason>]`.
- Mark unratified components as `[CANDIDATE]` and unverified statements as `[ASSUMPTION]`.
- Keep `Status: DRAFT` until the user confirms; set `Status: ALIGNED` after confirmation.
- Output only the scenario contract(s) needed. When both Requirement and Solution are needed, present them separately in order for the **same `UseCase`**.

## Requirement Alignment Contract

Use this view for **what the user experiences**. Do not leak internal implementation modules or code structure into this section.

- **UseCase**: `<concise use case name>`
- **Status**: `DRAFT` | `ALIGNED`
- **DSL Context**:
  - **Reused**: `<comma-separated DSL IDs or None>`
  - **Proposed `[NEW]`**: `<comma-separated [NEW: ...] entries or None>`
  - **Conflicts `[CONFLICT]`**: `<conflict summary or None>`

### 1. Behavioral Contract (DSL)

| Field | Contract |
| --- | --- |
| **Actor** | `<ACT-* (Name)>` |
| **Precondition / Trigger** | `<initial ENT-* state, role permission, or situation>` |
| **Action & Surface** | `<OP-* triggered via UI-* (or non-visual entry)>` |
| **Expected Result** | `<observable ENT-* state change, visible screen/control/message, or non-visual output>` |
| **Boundary / Failure States** | `<empty, unauthorized, loading/async wait, error/retry, or N/A>` |

### 2. Delta (As-Is vs To-Be)

- **As-Is**: `<current verified behavior with source path, or [ASSUMPTION] if unverified>`
- **To-Be**: `<requested behavior change and explicitly preserved behavior>`

### 3. Decisions Needed

- `<[D1] smallest concrete difference whose interpretation changes the outcome, or None>`

## Solution Alignment Contract

Use this view for **how the system delivers the same `UseCase`**. Anchor every component to ratified boundaries in `.sdd/memory/constitution.md` when present.

- **UseCase**: `<same use case name as Requirement Alignment Contract>`
- **Status**: `DRAFT` | `ALIGNED`
- **Boundary Authority**: `.sdd/memory/constitution.md` (`<cited SYS/SUB/CMP IDs, or None / [CANDIDATE]>`)
- **Options**: `<Single proposal, or Option A vs Option B>`

### 1. Responsibility & Change Scope

| Boundary (`SYS/SUB/CMP`) | Change Type | Owned Action / Entity (DSL) | Responsibility |
| --- | --- | --- | --- |
| `<CMP-* or [CANDIDATE]>` | `Existing` \| `Extend` \| `New` \| `Migrate` | `<OP-* / ENT-* / UI-*>` | `<what this boundary owns for this use case>` |

### 2. End-to-End Flow Contract (DSL)

| Step | From -> To | Action / Payload (DSL) | Boundary Effect | Visible Result Mapped |
| --- | --- | --- | --- | --- |
| `1` | `<ACT-* / UI-* / CMP-* -> CMP-*>` | `<OP-* and ENT-* data crossing boundary>` | `<state change, validation, persistence, or side effect>` | `<exact user-visible state/message or N/A>` |

*(Optional: include a Mermaid `sequenceDiagram` only if it aids clarity, using the exact same DSL IDs and names.)*

### 3. Option Diff & Failure Handling

*(Include when comparing multiple options or when cross-boundary failure/retry/compatibility rules apply; otherwise state `N/A`.)*

| Dimension | Option A / Failure Mode | Option B / Handling & Recovery |
| --- | --- | --- |
| `<UX wait / retry / ownership / compatibility>` | `<concrete difference or failure condition>` | `<concrete difference or recovery mapped to visible result>` |

### 4. Facts vs Assumptions

- **Verified Facts**: `<code, executable config, or ratified contract facts with repo paths>`
- **Assumptions `[ASSUMPTION]`**: `<unverified assumptions or capacity/runtime unknowns, or None>`

### 5. Decisions Needed

- `<[D1] smallest concrete boundary, option, or responsibility decision needed, or None>`

