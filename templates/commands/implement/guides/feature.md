# Implement Guide: `FEATURE` Tasks

Load only when `assigned_tasks` includes `FEATURE` tasks.

## Goal

Deliver the assigned frozen behavior in its owning production modules.

## What

1. Cover the assigned conditions with test-first unit and real-boundary
   integration checks. Preserve compatibility in ONLINE_MAINTENANCE and
   retire obsolete local paths in OFFLINE_ITERATION.
2. Match the approved prototype's styling, layout, navigation, interaction
   and state transitions. Replace simulations with real integrations.
   Test persistence, side effects and permissions including direct requests.
3. Reuse equivalent case results for mapped UAT conditions. Verify actual
   startup and remaining real-product gaps at the deliverable layer.

## What NOT

- Never revise the frozen baseline to match a deviation. Manual observations
  or exploratory results alone cannot establish delivery.

## How to Verify

- Compare every assigned UI journey and viewport under equivalent locale,
  role, fixture and state. Judge only against the predeclared variation.
  Record `actual_result.ui_checks` with UAT and `proto:` refs. Bind frozen
  contract, prototype and UAT digests in `contract_ref.content_digests`,
  paired renders and assertion reports in `artifacts` and `source_digests`.
- Require each `done_when` to pass on the current build without required skips,
  failures or unresolved differences. Refer intended changes upstream.
