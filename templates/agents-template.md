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
{{ROLE_COMMAND_INDEX}}
- **Human governance & zero in-loop business gates**: Human decisions (`REVIEW_APPROVAL`, `GOVERNANCE_DECISION`, `DELIVERY_AUTHORIZATION`, `FIX_AUTHORIZATION`, `REFACTOR_AUTHORIZATION`, `ACCEPTANCE_SIGNOFF`, and Cleanup plan confirmation) happen upstream (Stages 01–04), at Cleanup confirmation, or in independent post-delivery acceptance (Stage 08). The authorized engineering loop (Stages 05–07) contains **zero** human business decision gates; scope or contract conflicts exit the loop cleanly with saved evidence.
- **Managed assets & overrides**: Never hand-edit Core-managed files under `.sdd/` (`core status --json` tracks them). Put project template overrides under `.sdd/templates/overrides/`.
- **Agent & Harness rules**: [AGENT_COLLABORATION_AND_HARNESS_NOTES]

## Repository Operations

- **Environment & verification**: [BUILD_TEST_AND_VERIFICATION_RULES]
- **Branches, commits & releases**: [GIT_AND_REVIEW_RULES]
