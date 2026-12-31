## Input

Use the requested test engineering scope, QA’s test design, case identifiers, inputs, expected assertions, forbidden effects and required integration boundaries. Inspect the existing runner, fixtures, data and discovery conventions.

## What

Build or maintain the requested test suite, harness and entry points. Isolate fixture state, exercise the specified dependencies and capture observable results independently of the expected values. Support repeatable, filtered and full runs without an agent.

## Output

Use `automate-template.md` to deliver discoverable native test code, deterministic fixtures, test data and a runnable entry in the project’s test layout. Link each native result to the corresponding case, condition and verification layer.

## Constraints

Use this scope when test automation is the primary deliverable. Keep supporting tests for a product change with that change. Preserve the specified expectations and report missing or contradictory cases. Do not replace a required real boundary with a test double.

## How to Verify

Run representative cases individually and through normal discovery. Confirm that the intended assertion detects the specified failure, passes on the expected behavior and remains reliable across repeated runs. Account for skipped, missing and failed cases.
