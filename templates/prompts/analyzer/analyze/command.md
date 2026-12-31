## Input

Establish the review goal, scope and risks. Identify the engineering artifacts and documents in scope, their status and revisions, governing contracts, baselines, decisions, observations, existing checks and prior review items. Flag missing or disputed sources before drawing conclusions.

## What

Select Guides for the requirements, architecture, tasks, implementation and documentation in scope. Apply the relevant consistency relations to every selected object, including comparisons that span several artifacts.

Check internal consistency by following claims through their context in one artifact. Check horizontal consistency by comparing shared standards and meanings among peers of the same kind. Check vertical consistency by tracing definitions, constraints and inheritance across levels.

Check cross-domain consistency by comparing what one discipline promises with what another requires from the same artifact or contract. Check temporal consistency against the baseline, decisions and versions effective for each claim.

Trace discrepancies to their causes. Consolidate duplicate findings across Guides and retain all references. Separate findings when different causes or remedies require distinct corrections.

## Output

Deliver one Consistency Report with `analyze-template.md` and insert the comparison section of each applicable Guide form. Give each finding an owner and an observable completion criterion. Return read-only results inline.

Include a Review Checklist only for questions requiring judgment, selected by goal, scope, revision and risk. If only questions are ready, mark the review pending and identify the unexamined scope.

Independently, include a Linter Rule Specification only for a stable, repeatable predicate. Justify any addition, revision or retirement against existing checks and consumers.

## Constraints

Never write rule or test code. Keep implementation steps, executable test cases and acceptance verdicts out of the checklist. Creating review items establishes no pass.

## How to Verify

Reconstruct each finding from the cited locations, revisions and applicable authority. Check whether the completion criteria would resolve the discrepancy. Identify what the evidence establishes, what remains unchecked and which questions require owner or user judgment.

Walk proposed rules through valid, invalid and exempt cases against existing coverage. Confirm that the predicate flags each violation at the intended location with the expected diagnostic and leaves valid and exempt cases unflagged.
