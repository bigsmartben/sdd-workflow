# Core workflows

The bundled `sdd` workflow orchestrates six native Harness Roles and fourteen
on-demand `speckit.*` Command modules (authoritatively defined in
`contracts/roles.json`): `sdd-analyst` (`specify`, `align`, `clarify`,
`research`, `bug`, `refactor`), `sdd-architect` (`constitution`, `architect`),
`sdd-planner` (`tasks`), `sdd-implement` (`implement`), `sdd-qa` (`checklist`,
`analyze`, `converge`), and explicit-only `sdd-cleanup` (`cleanup`). The engine
owns step order, expressions, gates, deterministic `validate` checks,
authorization verification, task assignment, and checkpoints. The Harness
executes command and prompt requests and reports results through the
[handoff protocol](cli.md).

Run a project definition either by ID (read from
`.sdd/workflows/<id>/workflow.yml`) or by a YAML file path.
See [authoring](developing.md) for the local schema. A run records the
definition it started with; later changes to YAML do not rewrite it.
