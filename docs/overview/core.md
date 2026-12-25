# Core assets

Core installs the following Harness-neutral assets under `.sdd/`:

- **Sole project runtime Skill** (`.sdd/skills/sdd-workflow/SKILL.md`): rendered
  from `workflows/entry.md`, `workflows/sdd/workflow.yml`, and the
  Command-to-Role mapping in `contracts/roles.json` (`workflow.id: sdd`,
  `entry_input: goal`). Legacy vertical Skills (including `sdd-tasks`) are
  retired and no longer distributed.
- **Five native Role definitions** (`.sdd/roles/`): `sdd-analyst`,
  `sdd-architect`, `sdd-planner`, `sdd-implementer`, and `sdd-qa` (retired
  `sdd-cleanup` is removed).
- **Nine on-demand Command modules & five Guides** (`.sdd/commands/` and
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
inspect modified, missing, or pre-v4 `legacy_runs`. Install and uninstall
preserve user-modified files by default. The project owns its root `AGENTS.md`
(mechanically initialized or merged by `sdd-init` from `agents-template.md`;
governed ongoing by `sdd-architect`), and `sdd-init` generates native Harness
Role configurations outside Core.
