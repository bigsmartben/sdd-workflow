# Run the Core workflow

[Install the global Skill](installation.md), then invoke `sdd-init` in
your project's Harness. You can start with `sdd-constitution` to record
project principles, then use `sdd-workflow` (`sdd --input goal=...`) to
freeze a requirement contract, deliver an approved contract, research/prototype,
refactor, triage bugs, or run human acceptance.

The Harness starts the engine using the `source` value in
`.sdd/core.json`:

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Add a keyboard shortcut to save drafts' --json
```

`sdd-workflow` classifies the goal, invokes `sdd-specify`, and pauses at `review-spec` so you can
review `spec.md`, `prototype.html`, and expectation-only `uat.md` without
starting development. After `CONTRACT_APPROVED`, run `deliver`:

```bash
uvx --from '<pinned-source>' sdd workflow run sdd --input 'goal=Deliver specs/001-save-draft/v1/spec.md' --json
```

`sdd-workflow` verifies human `DELIVERY_AUTHORIZATION`, executes `sdd-tasks`
and `sdd-implement`, runs the real product against `uat.md` into separate
`EVD-###` evidence records, converges remaining gaps, and hands off
`READY_FOR_ACCEPTANCE`.

If interrupted, use `workflow next <run-id> --json` with the same pin.
The [CLI reference](workflows/cli.md) shows how the Harness reports each result
and resumes a gate. The thirteen atomic Skills can also be invoked individually
using the Harness's native Skill invocation syntax.

## Other entry points

See [scenario workflows](workflows/scenarios.md) for exploration, delivery,
acceptance, refactoring, human decisions, interruption, and manual recovery.
