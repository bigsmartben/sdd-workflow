# Core workflows

The bundled `sdd` workflow orchestrates five native Harness Roles and nine
on-demand `sdd.*` Command modules (sole authoritative registry in
`contracts/roles.json` v2.0): `sdd-analyst` (`specify[CLASSIFY|CLARIFY|AUTHOR]`),
`sdd-architect` (`govern[PROPOSE|APPLY]`, `research[INVESTIGATE|EVALUATE]`,
`bug[TRIAGE]`, `refactor[SPECIFY|CLEANUP_PLAN]`), `sdd-planner`
(`tasks[PLAN|REMEDIATE|PREREQUISITES]`), `sdd-implementer`
(`implement[EXECUTE|CLEANUP_APPLY]`), and `sdd-qa`
(`analyze[SPEC_REVIEW|TASK_REVIEW]`, `converge[VERIFY|AUDIT]`). The engine owns
step order, expressions, gates, deterministic `validate` checks, atomic
decision/contract/state persistence via `FileHelper`, authorization
verification, task assignment, and checkpoints. The Harness executes command
requests and reports results through the [handoff protocol](cli.md).

Run a project definition either by ID (read from
`.sdd/workflows/<id>/workflow.yml`) or by a YAML file path.
See [authoring](developing.md) for the local schema. A run records the
definition it started with; later changes to YAML do not rewrite it.
