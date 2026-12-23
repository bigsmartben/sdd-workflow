# Core workflows

The bundled `sdd` workflow routes goals through five upstream spec producers,
the unified `sdd-tasks` planner, `sdd-implement`, deliverable verification, and
structured human acceptance. The engine owns step order, expressions, gates,
deterministic `validate` checks, and checkpoints. The Harness executes command
and prompt requests and reports results through the
[handoff protocol](cli.md).

Run a project definition either by ID (read from
`.sdd/workflows/<id>/workflow.yml`) or by a YAML file path.
See [authoring](developing.md) for the local schema. A run records the
definition it started with; later changes to YAML do not rewrite it.
