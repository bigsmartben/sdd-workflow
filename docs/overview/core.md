# Core assets

Core includes twelve atomic Skills and six generated workflow entry Skills
(`sdd-wf-*`) under `.sdd/skills/`, templates under `.sdd/templates/`, Python
project scripts under `.sdd/scripts/python/`, and the bundled workflow
definitions under `.sdd/workflows/`. Projects can provide template overrides
under `.sdd/templates/overrides/`. No other template layers are used.

The installer tracks managed files by hash; use `core status --json` to
inspect modified or missing files. Install and uninstall preserve modified
files by default. The project owns its root `AGENTS.md` (initialized or
merged by `sdd-init` from `agents-template.md`), and the Harness owns its
own copies or links, bridge configuration, and permissions; Core does not
manage them.
