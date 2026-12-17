# Workflows

Core ships five scenario workflow definitions under `.sdd/workflows/`:
`explore`, `specify`, `deliver`, `accept`, and `refactor`. The shared `entry.md`
template renders the matching `sdd-wf-*` launcher Skills from each workflow's
metadata, while `.sdd/contracts/` and `.sdd/scripts/python/contract_check.py`
enforce contract integrity, authorization, and evidence isolation. See
[scenarios](../docs/workflows/scenarios.md),
[local workflow authoring](../docs/workflows/developing.md), and the
[Harness handoff protocol](../docs/workflows/cli.md).
