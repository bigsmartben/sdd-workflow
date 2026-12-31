# Run the Core workflow

[Install the global Skill](installation.md), then invoke `sdd-init` in
your project's Harness. After onboarding, your project exposes one shared runtime
Skill (`sdd-workflow` at `.agents/skills/sdd-workflow/SKILL.md`), five logical
Roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implementer`,
`sdd-qa`), and eight on-demand Command modules (`sdd.*`). Start with `sdd-workflow`
(`sdd --input goal=...`) to update governance, freeze a requirement contract,
deliver an approved contract, research/prototype, refactor, triage bugs, run
human acceptance, audit, or execute explicit cleanup.

The Harness starts the engine using the `source` value in
`.sdd/core.json`:

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Add a keyboard shortcut to save drafts' --json
```

The Analyst derives scope from your request and repository facts. The Architect
checks existing policy. Independent QA checks the draft against that scope.
For a visible change, open the supplied `prototype.html` and try the shortcut.
Describe any changes in your language. QA checks each revision before it returns
to you. Choose **Approve design only** to stop or **Approve design and start
development** to authorize the displayed version. You can also decline or pause.

For CLI or API work there is no HTML or summary review. The Harness asks for
development permission only when missing. Governance changes, expanded scope,
destructive cleanup and release need separate authority.

To build an unchanged approved design later, supply the explicit build request
and its intent together.

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Deliver specs/001-save-draft/v1/contract.json' --input delivery_intent=build --json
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
