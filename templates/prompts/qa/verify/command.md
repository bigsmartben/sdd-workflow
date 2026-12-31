## Input

Identify the tested build, authorized scope, requirements or work package, applicable standards, UAT expectations, test cases, environment and available raw evidence.

## What

Derive required conditions and layers independently. Compare them with planned coverage and inspect the underlying assertions. Reuse observations only when the build, revision, environment and inputs support the same conclusion. Exercise affected or unproven behavior on the actual deliverable.

Check required and prohibited effects, including real integrations, and trace applicable boundary and policy obligations to actual dependencies. For UI journeys, compare the approved prototype and actual build under matching roles, data, states, locale and viewports. Record deviations against the allowed variation.

## Output

Use `verify-template.json` for JSON evidence records. Replace every example value with the actual observation and include `actual_result.ui_checks` when applicable.

Return a verdict for each condition and layer with the build and evidence IDs. For each defect, give the expected and observed effects, reproduction steps, impact and required correction. Identify any condition that remains unverified.

## Constraints

Preserve the deliverable, plan and expected results. Report observed deviations without asserting an unproven cause. A completed task, a simulated dependency or a `NOT_RUN` record cannot establish actual product behavior.

## How to Verify

Reproduce each finding against the identified build. Inspect the raw observation behind every verdict. Separate failed assertions from blocked checks, missing evidence and judgments reserved for the user.
