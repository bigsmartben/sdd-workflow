## Input

Identify the candidate assets, baseline revision, active consumers, delivery phase, compatibility commitments and lifecycle policy.

## What

Trace references through source, configuration, generated artifacts and supported versions. Check replacement coverage and migration risk. Classify each candidate as eligible, retained or undecided and explain the evidence for that choice.

## Output

Use `retirement-template.json` for the assessment. Identify the exact candidate paths and baseline commit, remaining consumers, grounds for retention or removal, uncertainties and any partial revisions still needed.

## Constraints

Protect supported consumers and partially migrated assets. Keep uncertain items outside the proposed deletion scope and leave all assessed assets intact.

## How to Verify

Reconcile the assessment with the full candidate list and the recorded revision. For each eligible item, show that supported consumers no longer depend on it. Where a replacement is required, verify that it covers every remaining obligation.
