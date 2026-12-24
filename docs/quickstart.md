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

`sdd-workflow` runs `speckit.specify(CLASSIFY)` via `sdd-analyst` and pauses
at **Requirement Confirmation** (`confirm-requirements`) so you confirm the
concise requirement summary before any specification or prototype is written.
After you confirm, `sdd-analyst` authors the internal structured JSON specification contract
(`contract.json`, expectation-only `uat.json`, and applicable
`prototype.html`) and `sdd-qa` reviews it independently (`speckit.checklist`
and `speckit.analyze`). The workflow then pauses at **Prototype / Non-UI Spec
Review** (`review-prototype` or `review-spec-summary`) so you experience the
prototype or review the concise summary and **freeze the specification only**
(`REVIEW_APPROVAL`) — without having to read internal engineering files. When
engineering is requested, a third separate gate (`authorize-post-freeze-delivery`)
asks for independent **Delivery Authorization** (full scope, two-step partial
scope, or defer). To deliver an already frozen contract in a later session:

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Deliver specs/001-save-draft/v1/contract.json' --json
```

`sdd-workflow` verifies the Engine-bound human `DELIVERY_AUTHORIZATION` decision
file (separate from `REVIEW_APPROVAL`), dispatches `speckit.tasks`
(`sdd-planner`) and `speckit.implement` (`sdd-implement`), runs independent
`speckit.converge(VERIFY)` (`sdd-qa`) into isolated `evidence/qa/` records,
converges remaining gaps, and hands off `READY_FOR_ACCEPTANCE`.

If interrupted, use `workflow next <run-id> --json` with the same pin.
The [CLI reference](workflows/cli.md) shows how the Harness reports each result
(including structured `--role-evidence`) and resumes strict-choice gates with
`--gate-response` and `--gate-source`. Retired vertical Skills (such as
`sdd-tasks`, `sdd-checklist`, and `sdd-analyze`) are no longer distributed; invoke
capabilities through `sdd-workflow` or the owning native Role with its
`speckit.*` Command module.

## Other entry points

See [scenario workflows](workflows/scenarios.md) for exploration, delivery,
acceptance, refactoring, human decisions, interruption, and manual recovery.
