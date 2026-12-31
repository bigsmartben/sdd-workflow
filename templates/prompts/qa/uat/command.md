## Input

Use confirmed business acceptance criteria, user roles, intended journeys and the applicable prototype. Compare them with previous scenarios and identify changes in the requirements revision.

## What

For each user goal, define a realistic starting state, permissions, data and actions in order. Describe what the user should observe, including persistent effects and relevant rejection or recovery paths. Preserve exact localized product strings.

Give each objective outcome a checkable pass criterion. For judgments that genuinely require a person, state the cues the user should consider and what remains for them to decide.

## Output

Use `uat-template.json` to define the expectations in `uat.json` for the specified `contract_id` and `contract_revision`. Preserve stable `uat_id` values and list `subjective_judgments` only where a person must decide.

## Constraints

Keep execution results, evidence and signoff out of the expectations. Define scenarios only for user-visible outcomes that require acceptance and report missing or ambiguous criteria instead of inventing expectations. If approved criteria and a prototype disagree, identify the conflict and preserve the disputed expectation until the intent is resolved.

## How to Verify

Walk through each scenario from its stated starting point. Trace each expected result to a requirement and check that applicable UI references exactly match reachable prototype anchors. Leave `prototype_refs` empty for scenarios without a UI.
