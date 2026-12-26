# AGENTS.md
<!--
  Authoring contract for sdd-init (remove authoring comments when writing AGENTS.md):
  - Global entrypoint loaded automatically by coding agents. Keep it concise and scannable.
  - sdd-init maintains mechanical index entries only. Governance prose belongs to sdd-architect (__SDD_COMMAND_GOVERN__) after human approval.
  - Do NOT copy full specs, governance JSON, glossary entries, or CLI manuals here. Do NOT hard-code a Core commit SHA; point to `.sdd/core.json`.
-->

[PROJECT_MISSION_AND_TOP_LEVEL_BOUNDARY]

## Governance Authority & Index

- **Global entrypoint**: `AGENTS.md` (this file) — repository entrypoint and index.
- **Governance & boundaries**: `.sdd/governance.json` — single JSON authority for delivery phase (`OFFLINE_ITERATION` / `ONLINE_MAINTENANCE`), verification obligations, principles, `SYS/SUB/CMP` boundaries, and invariants (managed via `__SDD_COMMAND_GOVERN__`).
- **Role & Command registry**: `.sdd/contracts/roles.json`, `.sdd/roles/*.md`, and `.sdd/commands/*.md` — single source of truth for the five logical Roles, nine Command modules, asset ownership, and five Implement Guides.
- **Core pin & engine**: `.sdd/core.json` — pinned `source` and `engine` invocation (`uvx --from <source> sdd`).
- **Authoritative docs**: [REPOSITORY_DOC_INDEX]

## Agent Collaboration & Responsibility Boundaries

- **Single runtime entry**: Users invoke only `sdd-workflow` (`.agents/skills/sdd-workflow/SKILL.md`, backed by `.sdd/workflows/sdd/workflow.yml`, input `goal`). The Core Engine owns orchestration, deterministic persistence (`DEC-###.json`, contract freezes, acceptance rounds, scenario state), checks, task assignment, and human gates.
- **Five Logical Roles (9 Commands, fixed mapping; Harness chooses execution mechanism while preserving role boundaries & QA isolation)**:
{{ROLE_COMMAND_INDEX}}
- **Human gates**: Three independent upstream decisions (requirement confirmation, spec/prototype freeze, delivery/specialist authorization) plus cleanup confirmation and Stage 08 acceptance signoff. Stages 05–07 have zero human business decision gates.
- **Managed assets & overrides**: Never hand-edit Core-managed files under `.sdd/` or `.agents/skills/sdd-workflow/SKILL.md`. Put project template overrides under `.sdd/templates/overrides/`.
- **Agent & Harness rules**: [AGENT_COLLABORATION_AND_HARNESS_NOTES]

## Repository Operations

- **Environment & verification**: [BUILD_TEST_AND_VERIFICATION_RULES]
- **Branches, commits & releases**: [GIT_AND_REVIEW_RULES]
