# Run the Core workflow

[Install the global Skill](installation.md), then invoke `sdd-init` in
your project's Harness. You can start with `sdd-constitution` to record
project principles. Ask the Harness to start the `speckit` workflow with
your feature description.

The Harness starts the engine using the `source` value in
`.sdd/core.json`:

```bash
uvx --from '<pinned-source>' sdd workflow run speckit --input 'spec=Add a keyboard shortcut to save drafts' --json
```

The first request names `sdd-specify`. After the Harness completes that
request, review `spec.md`, `prototype.html`, and the UAT scenarios in
`quickstart.md`. Approve or reject the review; only your decision should be
passed to the gate. The next requests are `sdd-tasks` and
`sdd-implement`. Tasks must cover the frozen contract; implementation
records the actual build and UAT evidence.

If interrupted, use `workflow next <run-id> --json` with the same pin.
The [CLI reference](workflows/cli.md) shows how the Harness reports each result
and resumes a gate. The Skills can also be invoked individually using the
Harness's native Skill invocation syntax.

## Other entry points

See [scenario workflows](workflows/scenarios.md) for exploration, delivery,
refactoring, human decisions, interruption and manual recovery.
