# Implementing `FEATURE` tasks

Load only when `assigned_tasks` includes `FEATURE` tasks.

## Goal

Deliver the approved behavior through the real product.

## What

- Trace the behavior from its public entry to the owning module. Define
  how inputs, state transitions, errors and side effects cross each affected
  interface. Preserve existing callers within the compatibility baseline.
- Implement supporting unit and integration tests first. Exercise real
  module boundaries, including persistence, permissions on direct requests
  and prohibited side effects where relevant.
- Preserve released behavior and data in `ONLINE_MAINTENANCE`. Retire
  superseded local paths within scope in `OFFLINE_ITERATION`.
- Match the approved prototype's layout, styling, navigation, interactions
  and state transitions. Connect the product to its real services.

## What NOT

- Never edit the approved prototype to match the build or ship its simulated
  integrations. Manual observations alone cannot establish delivery.

## How to Verify

- Check startup in the delivery environment. Reuse equivalent case results
  for mapped UAT conditions and exercise remaining effects on the live build.
- Compare every assigned UI journey and viewport under equivalent locale,
  role, fixture and state. Allow only the declared variation.
  Record `actual_result.ui_checks` with UAT and `proto:` refs. Bind frozen
  contract, prototype and UAT digests in `contract_ref.content_digests`,
  paired renders and assertion reports in `artifacts` and `source_digests`.
- Report skipped or failed required cases and unresolved differences as gaps.
