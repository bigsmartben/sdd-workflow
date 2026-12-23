# Core assets

Core includes thirteen atomic Skills and the unified generated workflow entry
Skill (`sdd-workflow`, backed by `.sdd/workflows/sdd/workflow.yml` with entry
input `goal`) under `.sdd/skills/`, on-demand implementation guides under
`.sdd/skills/sdd-implement/guides/`, templates under `.sdd/templates/`, JSON
contract schemas under `.sdd/contracts/`, Python project scripts under
`.sdd/scripts/python/`, and the bundled `sdd` workflow definition under
`.sdd/workflows/`. Projects can provide template overrides under
`.sdd/templates/overrides/`. No other template layers are used.

The installer tracks managed files by hash; use `core status --json` to
inspect modified or missing files. Install and uninstall preserve modified
files by default. The project owns its root `AGENTS.md` (initialized or
merged by `sdd-init` from `agents-template.md`), and the Harness owns its
own copies or links, bridge configuration, and permissions; Core does not
manage them.
