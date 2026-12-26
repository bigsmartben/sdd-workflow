# Run the Core workflow

[Install the global Skill](installation.md), then invoke `sdd-init` in
your project's Harness. After onboarding, your project exposes one shared runtime
Skill (`sdd-workflow` at `.agents/skills/sdd-workflow/SKILL.md`), five logical
Roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implementer`,
`sdd-qa`), and nine on-demand Command modules (`sdd.*`). Start with `sdd-workflow`
(`sdd --input goal=...`) to update governance, freeze a requirement contract,
deliver an approved contract, research/prototype, refactor, triage bugs, run
human acceptance, audit, or execute explicit cleanup.

The Harness starts the engine using the `source` value in
`.sdd/core.json`:

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Add a keyboard shortcut to save drafts' --json
```

`sdd-workflow` runs `sdd.specify(CLASSIFY)` via `sdd-analyst` and pauses
at **Requirement Confirmation** (`confirm-requirements`) so you confirm the
concise requirement summary before any specification or prototype is written.
After you confirm, `sdd-architect` evaluates governance (`sdd.govern(PROPOSE)`),
`sdd-analyst` authors the internal structured JSON requirement contract
(`contract.json`, expectation-only `uat.json`, and applicable
`prototype.html`), and `sdd-qa` reviews it independently
(`sdd.analyze(SPEC_REVIEW)`). The workflow then pauses at **Prototype / Non-UI
Spec Review** (`review-prototype` or `review-spec-summary`) so you experience
the prototype or review the concise summary and **freeze the specification only**
(`REVIEW_APPROVAL`, persisted atomically by the Engine) — without having to
read internal engineering files. When engineering is requested, a third separate
gate (`authorize-delivery`) asks for independent **Delivery Authorization**
(full scope, two-step partial scope, or defer). To deliver an already frozen
contract in a later session:

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Deliver specs/001-save-draft/v1/contract.json' --json
```

`sdd-workflow` verifies the Engine-bound human `DELIVERY_AUTHORIZATION` decision
file (separate from `REVIEW_APPROVAL`), dispatches `sdd.tasks`
(`sdd-planner`) and `sdd.implement` (`sdd-implementer`), runs independent
`sdd.converge(VERIFY)` (`sdd-qa`) into isolated `evidence/qa/` records,
converges remaining gaps, and persists `evidence/state/deliver-exit.json`
(`READY_FOR_ACCEPTANCE`).

If interrupted, use `workflow next <run-id> --json` with the same pin.
The [CLI reference](workflows/cli.md) shows how the Harness reports each result
(`--role` and `--mode`) and resumes strict-choice gates with `--gate-response`.
Retired vertical Skills and legacy Commands (such as `sdd-tasks`,
`sdd-cleanup`, `sdd.clarify`, `sdd.checklist`, `sdd.constitution`,
`sdd.architect`, and `sdd.cleanup`) are no longer distributed; invoke
capabilities through `sdd-workflow` (which hands off work to the owning logical
Role with its `sdd.*` Command module).

## Other entry points

See [scenario workflows](workflows/scenarios.md) for exploration, delivery,
acceptance, refactoring, human decisions, interruption, and manual recovery.
