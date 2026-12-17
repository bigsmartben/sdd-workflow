# Workflows

`speckit/workflow.yml` is the canonical Core delivery workflow installed into
each project. Deliver calls it as a scoped child. It defines Specify, the human
specification review, Tasks, Implement, and on-demand prerequisite/evidence
resolution. See [local workflow authoring](../docs/workflows/developing.md)
and the [Harness handoff protocol](../docs/workflows/cli.md).

Govern, Explore, Refactor, and Accept have their own definitions. The shared
`entry.md` renders `sdd-wf-*` launchers from workflow metadata. See
[scenarios](../docs/workflows/scenarios.md).
