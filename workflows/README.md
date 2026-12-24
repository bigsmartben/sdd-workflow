# Workflows

Core ships one unified built-in workflow definition under `.sdd/workflows/`:
`sdd` (`workflows/sdd/workflow.yml`, entry input `goal`). The shared `entry.md`
template renders the `sdd-workflow` launcher Skill from that workflow's
metadata, while `.sdd/contracts/` and `.sdd/scripts/python/contract_check.py`
enforce contract integrity, authorization, task assignment/completion, and
evidence isolation. Upstream `sdd-analyst` (`sdd.specify`,
`sdd.research`, `sdd.refactor`, `sdd.bug`), `sdd-architect`
(`sdd.constitution`, `sdd.architect`), and `sdd-qa`
(`sdd.checklist`, `sdd.analyze`, `sdd.converge`) feed the
autonomous `sdd-planner` (`sdd.tasks`) / `sdd-implementer`
(`sdd.implement`) / `sdd-qa` engineering loop. See
[scenarios](../docs/workflows/scenarios.md),
[local workflow authoring](../docs/workflows/developing.md), and the
[Harness handoff protocol](../docs/workflows/cli.md).
