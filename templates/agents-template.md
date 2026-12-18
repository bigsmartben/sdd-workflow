# AGENTS.md
<!--
  Authoring contract for sdd-init (remove authoring comments when writing
  AGENTS.md):
  - Global, top-level governance entrypoint loaded automatically at the start
    of every coding-agent session. Keep it concise, high-signal, and scannable.
  - Define the repository governance authority order, Agent collaboration and
    responsibility boundaries, document index, and high-frequency operational
    constraints.
  - Do NOT copy full specifications, design documents, constitution prose,
    SYS/SUB/CMP inventories, domain glossary entries, CLI reference manuals, or
    feature-specific task plans into this file. Index their paths instead.
  - Do NOT hard-code a Core commit SHA; point to `.sdd/core.json`.
-->

[PROJECT_MISSION_AND_TOP_LEVEL_BOUNDARY]

## Governance Authority & Index

- **Global entrypoint**: `AGENTS.md` (this file) — supreme repository governance entrypoint, Agent collaboration boundaries, and routing index.
- **Principles, delivery phase & system boundaries**: `.sdd/memory/constitution.md` — repository principles, the declared delivery phase (`OFFLINE_ITERATION` in-place upgrade or `ONLINE_MAINTENANCE` online compatibility), and approved `SYS/SUB/CMP` responsibility boundaries (managed via `__SPECKIT_COMMAND_CONSTITUTION__`).
- **Domain DSL corpus (Align-only)**: `.sdd/memory/domain.md` — structured repository DSL corpus used and maintained **only** on explicit `__SPECKIT_COMMAND_ALIGN__` invocation (not loaded automatically by other Skills or general-domain conversations).
- **Core pin & engine**: `.sdd/core.json` — pinned `source` and `engine` invocation (`uvx --from <source> sdd`).
- **Authoritative docs**: [REPOSITORY_DOC_INDEX]

## Agent Collaboration & Responsibility Boundaries

- **Engine vs. Harness**: Five scenario workflows (`sdd-wf-explore`, `sdd-wf-specify`, `sdd-wf-deliver`, `sdd-wf-accept`, `sdd-wf-refactor`) and the Core workflow engine own cross-Skill sequencing, bounded evidence loops, checkpoints, and human gates. Atomic Skills remain single-responsibility and caller-neutral: Agents execute the requested Skill, perform repository work, run verification, and report domain outcomes through the handoff protocol (`workflow run` / `next` / `complete` / `resume`; see `docs/workflows/cli.md` at the pinned source in `.sdd/core.json`).
- **Human governance gate**: Present gate prompts (`review-spec`, `authorize-delivery`, `review-triage`, `review-refactor-plan`, etc.) and options verbatim to the user and submit only the user's explicit decision. Never approve, reject, or resolve ambiguous requirements on the user's behalf.
- **SDD phase ownership**:
  - `__SPECKIT_COMMAND_SPECIFY__` freezes requirements and expectation-only UAT (`spec.md`, `uat.md`). Any UI or interaction change also requires a binding `prototype.html`. Only a justified `NOT_APPLICABLE` permits its absence.
  - `__SPECKIT_COMMAND_TASKS__` derives traceable work packages (`tasks.md`) without prescribing implementation design.
  - `__SPECKIT_COMMAND_IMPLEMENT__` chooses the technical approach, executes work and UAT, and records verifiable evidence without rewriting the frozen contract.
  - `__SPECKIT_COMMAND_RESEARCH__` is invoked on demand for Constitution-governed repository grounding (`SYS/SUB/CMP/MOD`: Data Models, API Contracts, Interface Sequence Diagrams, coverage blind spots) and technical option evaluation (`TECH`) as non-authoritative snapshots without advancing the workflow.
  - `__SPECKIT_COMMAND_ALIGN__` is opt-in only (explicit user invocation, never a hook); it maintains `.sdd/memory/domain.md` as the repository DSL corpus, outputs structured Requirement/Solution DSL alignment contracts in conversation, and never advances the workflow.
  - `__SPECKIT_COMMAND_CLEANUP__` is opt-in only and the sole owner of deleting retired content. It starts from a clean Git state, deletes only confirmed, wholly retired tracked items, never commits, and never advances the workflow.
- **Managed assets & overrides**: Never hand-edit Core-managed files under `.sdd/` (`core status --json` tracks them). Put project template overrides under `.sdd/templates/overrides/`.
- **Agent & Harness rules**: [AGENT_COLLABORATION_AND_HARNESS_NOTES]

## Repository Operations

- **Environment & verification**: [BUILD_TEST_AND_VERIFICATION_RULES]
- **Branches, commits & releases**: [GIT_AND_REVIEW_RULES]
