# Core assets

Core installs the following Harness-neutral assets in a project:

- **Sole shared project runtime Skill** (`.agents/skills/sdd-workflow/SKILL.md`):
  rendered from `workflows/entry.md`, `workflows/sdd/workflow.yml`, and the
  Command-to-Role mapping in `contracts/roles.json` (`workflow.id: sdd`,
  `entry_input: goal`). Managed directly by Core in `.sdd/core.manifest.json`
  as the single runtime Skill. Legacy
  vertical Skills (including `sdd-tasks`) are retired and no longer distributed.
- **Five logical Role definitions** (`.sdd/roles/`): `sdd-analyst`,
  `sdd-architect`, `sdd-planner`, `sdd-implementer`, and `sdd-qa` (retired
  `sdd-cleanup` is removed). SDD defines responsibilities, permission ceilings,
  model tiers, reasoning effort and QA isolation. The global `sdd-init`
  Skill binds these requirements to [local instances](../installation.md#shared-entry-across-harnesses)
  independently for each Harness.
- **Eight on-demand Command modules & five Guides** (`.sdd/commands/` and
  `.sdd/commands/implement/guides/{feature,bugfix,research,demo,refactor}.md`):
  loaded on demand by their owning Role rather than registered as separate
  Skills.
- **Contracts, templates, Python scripts, and workflow definition**:
  `.sdd/contracts/` (sole `roles.json` v2.0 registry plus JSON schemas
  including `governance.schema.json`, `work-package.schema.json`, and
  `acceptance-ledger.schema.json`), `.sdd/templates/` (with project overrides
  under `.sdd/templates/overrides/`), `.sdd/scripts/python/`, and
  `.sdd/workflows/sdd/workflow.yml`.

The installer tracks managed files by SHA-256 hash; use `core status --json` to
inspect modified, missing, or pre-v4 `legacy_runs`. `core install` repairs
missing managed files, blocks explicitly when `.agents/skills/sdd-workflow/SKILL.md`
is unmanaged or locally modified (unless `--force` is given), and `core uninstall`
preserves user-modified files, sibling Skills, and the shared `.agents/` and
`.agents/skills/` parent directories. The project owns its root `AGENTS.md`
(mechanically initialized or merged by `sdd-init` from `agents-template.md`;
project prose belongs to maintainers).
