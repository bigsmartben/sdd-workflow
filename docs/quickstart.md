# Run the Core workflow

[Install the global Skill](installation.md), then invoke `sdd-init` in
your project's Harness. After onboarding, your project exposes one runtime
Skill (`sdd-workflow`), six native Harness Roles (`sdd-analyst`,
`sdd-architect`, `sdd-planner`, `sdd-implement`, `sdd-qa`, `sdd-cleanup`),
and fourteen on-demand Command modules (`speckit.*`). Start with
`sdd-workflow` (`sdd --input goal=...`) to record principles, freeze a
requirement contract, deliver an approved contract, research/prototype,
refactor, triage bugs, or run human acceptance.

The Harness starts the engine using the `source` value in
`.sdd/core.json`:

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Add a keyboard shortcut to save drafts' --json
```

`sdd-workflow` runs `speckit.specify` (`CLASSIFY` then `AUTHOR`) via
`sdd-analyst`, runs independent `sdd-qa` review (`speckit.checklist` and
`speckit.analyze`), and pauses at Stage 04 (`review-spec` / `review-spec-only`)
so you can review `spec.md`, applicable `prototype.html`, and expectation-only
`uat.md` without starting development. After `CONTRACT_APPROVED` and verified
`DELIVERY_AUTHORIZATION`, run `deliver`:

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Deliver specs/001-save-draft/v1/spec.md' --json
```

`sdd-workflow` verifies the recorded human `DELIVERY_AUTHORIZATION` decision
file, dispatches `speckit.tasks` (`sdd-planner`) and `speckit.implement`
(`sdd-implement`), runs independent `speckit.converge(VERIFY)` (`sdd-qa`) into
isolated `evidence/qa/` records, converges remaining gaps, and hands off
`READY_FOR_ACCEPTANCE`.

If interrupted, use `workflow next <run-id> --json` with the same pin.
The [CLI reference](workflows/cli.md) shows how the Harness reports each result
(including structured `--role-evidence`) and resumes a gate. Retired vertical
Skills (such as `sdd-tasks`, `sdd-checklist`, and `sdd-analyze`) are no longer
distributed; invoke capabilities through `sdd-workflow` or the owning native
Role with its `speckit.*` Command module.

## Other entry points

See [scenario workflows](workflows/scenarios.md) for exploration, delivery,
acceptance, refactoring, human decisions, interruption, and manual recovery.
