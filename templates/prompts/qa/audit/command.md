## Input

Use the requested scope, quality risks, applicable obligations, existing checks, coverage records, unresolved defects and available evidence. Identify the builds and revisions each source describes.

## What

For each material risk, describe a plausible failure and inspect whether the existing safeguard would detect it. Trace the inputs, dependencies, assertions and observations. Look for omitted layers, simulations that hide failures, stale evidence and conflicting results.

Rank gaps by affected users, exposure and consequences. Merge duplicate observations of the same gap and retain their evidence references. State what remains unknown when the evidence cannot resolve a risk.

## Output

Return an inline assessment using `audit-template.md`, with examined and unexamined scope, conclusions, residual risk and one stably referenced entry per gap. When correction is needed, include `remediation_items` with affected source references for Core to fingerprint.

## Constraints

Keep the audit read-only. Leave evidence unchanged and write no report file. Do not assign repair tasks or infer a product verdict from missing coverage.

## How to Verify

Trace each gap to a specific obligation and the evidence examined. Explain what observation would close it. Even when no gaps are found, state the limits of the review and the conclusions those limits allow.
