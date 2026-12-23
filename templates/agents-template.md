# AGENTS.md
<!--
  Authoring contract for sdd-init (remove authoring comments when writing
  AGENTS.md):
  - Global, top-level governance entrypoint loaded automatically at the start
    of every coding-agent session. Keep it concise, high-signal, and scannable.
  - sdd-init performs mechanical initialization and incremental maintenance of
    managed entry/index sections only. Authoritative product/architecture
    governance content in AGENTS.md, .sdd/memory/constitution.md, user-case.md,
    and blueprint.md is owned by Architect (sdd-architect) after human approval.
  - Do NOT copy full specifications, design documents, constitution prose,
    SYS/SUB/CMP inventories, domain glossary entries, CLI reference manuals, or
    feature-specific task plans into this file. Index their paths instead.
  - Do NOT hard-code a Core commit SHA; point to `.sdd/core.json`.
-->

[PROJECT_MISSION_AND_TOP_LEVEL_BOUNDARY]

## Governance Authority & Index

- **Global entrypoint**: `AGENTS.md` (this file) — supreme repository governance entrypoint, Agent collaboration boundaries, and routing index.
- **Principles, delivery phase & system boundaries**: `.sdd/memory/constitution.md` — repository principles, declared delivery phase (`OFFLINE_ITERATION` in-place upgrade or `ONLINE_MAINTENANCE` online compatibility), verification obligations, and approved `SYS/SUB/CMP` responsibility boundaries (managed via `__SPECKIT_COMMAND_CONSTITUTION__` under Role `sdd-architect`).
- **Upper-tier product & system blueprints**: `user-case.md` and `blueprint.md` (or project-equivalent authoritative paths indexed below) — cross-requirement product models and system invariants maintained by `sdd-architect` (`__SPECKIT_COMMAND_ARCHITECT__`) after human approval; candidate proposals carry zero governance authority.
- **Domain DSL corpus (Align-only)**: `.sdd/memory/domain.md` — structured repository DSL corpus used and maintained **only** on explicit `__SPECKIT_COMMAND_ALIGN__` invocation (never read, modified, or deleted by other operations or Roles).
- **Authoritative Role & Command registry**: `.sdd/contracts/roles.json`, `.sdd/roles/*.md`, and `.sdd/commands/*.md` — single source of truth for the six native Roles, fourteen Command modules, operation modes, and five on-demand Implement Guides.
- **Core pin & engine**: `.sdd/core.json` — pinned `source` and `engine` invocation (`uvx --from <source> sdd`).
- **Authoritative docs**: [REPOSITORY_DOC_INDEX]

## Agent Collaboration & Responsibility Boundaries

- **Single runtime entry & Engine vs. Harness**: Users invoke only the single project Skill `sdd-workflow` (backed by `.sdd/workflows/sdd/workflow.yml` with entry input `goal`). The Core workflow engine owns sequencing, deterministic checks (`validate`), deterministic task assignment, bounded loops, checkpoints, and human gates. Main Agent drives `workflow run` / `next` / `complete` / `resume`, invokes the mapped native Role, and submits verified outcomes and evidence. Retired standalone per-command vertical Skills are never shipped or invoked.
- **Six Native Roles (14 Commands, fixed mapping)**:
  - `sdd-analyst` (Analyst): `__SPECKIT_COMMAND_SPECIFY__` (`CLASSIFY` / `AUTHOR`), `__SPECKIT_COMMAND_ALIGN__` (explicit-only), `__SPECKIT_COMMAND_CLARIFY__`, `__SPECKIT_COMMAND_RESEARCH__` (`INVESTIGATE` / `EVALUATE` / `ARCHIVE`), `__SPECKIT_COMMAND_BUG__`, `__SPECKIT_COMMAND_REFACTOR__` — unified requirement analysis and spec/package authoring; never approves, plans tasks, or writes code.
  - `sdd-architect` (Architect): `__SPECKIT_COMMAND_CONSTITUTION__` (`PROPOSE` / `APPLY`), `__SPECKIT_COMMAND_ARCHITECT__` (`PROPOSE` / `APPLY`) — pre-freeze candidate impact/design and post-approval upper-tier governance maintenance (`AGENTS.md`, `constitution.md`, `user-case.md`, `blueprint.md`); downstream Roles are strictly read-only on these assets.
  - `sdd-planner` (Planner): `__SPECKIT_COMMAND_TASKS__` (`PLAN` / `REMEDIATE` / `PREREQUISITES`) — sole owner of typed `tasks.md` (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`); never selects execution batches, edits contracts/code, or toggles `[X]` checkboxes.
  - `sdd-implement` (Implementer): `__SPECKIT_COMMAND_IMPLEMENT__` (loads only matching `.sdd/commands/implement/guides/<type>.md` on demand) — sole writer of product code, formal tests, isolated `tests/explore/` experiments/demos, and task checkboxes within an explicit non-empty Engine task assignment and verified authorization.
  - `sdd-qa` (QA, context-isolated from Analyst and Implementer): `__SPECKIT_COMMAND_CHECKLIST__` (`DESIGN` / `RECORD_REVIEW`), `__SPECKIT_COMMAND_ANALYZE__` (`SPEC_REVIEW` / `TASK_REVIEW`, read-only), `__SPECKIT_COMMAND_CONVERGE__` (`VERIFY` isolated evidence / `AUDIT` strictly read-only) — never edits specs, expectations, tasks, product code, or tests.
  - `sdd-cleanup` (Cleanup, explicit-only): `__SPECKIT_COMMAND_CLEANUP__` (`PLAN` / `APPLY`) — deletes only human-confirmed wholly retired tracked items from a clean committed Git baseline; never triggered automatically and never touches `.sdd/memory/domain.md`.
- **Human governance & zero in-loop business gates**: Human decisions (`REVIEW_APPROVAL`, `GOVERNANCE_DECISION`, `DELIVERY_AUTHORIZATION`, `FIX_AUTHORIZATION`, `REFACTOR_AUTHORIZATION`, `ACCEPTANCE_SIGNOFF`, and Cleanup plan confirmation) happen upstream (Stages 01–04), at Cleanup confirmation, or in independent post-delivery acceptance (Stage 08). The authorized engineering loop (Stages 05–07) contains **zero** human business decision gates; scope or contract conflicts exit the loop cleanly with saved evidence.
- **Managed assets & overrides**: Never hand-edit Core-managed files under `.sdd/` (`core status --json` tracks them). Put project template overrides under `.sdd/templates/overrides/`.
- **Agent & Harness rules**: [AGENT_COLLABORATION_AND_HARNESS_NOTES]

## Repository Operations

- **Environment & verification**: [BUILD_TEST_AND_VERIFICATION_RULES]
- **Branches, commits & releases**: [GIT_AND_REVIEW_RULES]
