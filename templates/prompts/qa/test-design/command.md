## Input

Use the requirements revision or work package, UAT expectations, public interfaces, architecture constraints, known failure modes, defect history and existing cases.

## What

Trace each risk to affected users, conditions and consequences. Select the layers that can reveal the failure. Cover normal behavior, boundaries, invalid inputs, prohibited effects, recovery and regressions where relevant.

Define the setup, controls, stimulus and observation point. Identify real and simulated dependencies. Specify the assertions, any justified tolerance and the evidence that would establish a pass, a failure or an inconclusive result.

## Output

Use `test-design-template.md` for a Markdown test plan. Map risks and conditions to layers and case IDs. Give each distinct case a counterexample, an expected observation and the evidence needed to identify the tested build. Explain exclusions and remaining gaps.

## Constraints

Group conditions only when the same assertions distinguish their outcomes. Avoid requiring an implementation detail unless the contract mandates it. Leave executable code and actual results out of the plan.

## How to Verify

For each case, explain which assertion detects the counterexample and why correct behavior would pass. Check that simulations cannot mask a required integration and that each uncovered risk is visible.
