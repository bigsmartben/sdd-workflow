## Input

Identify affected blueprint IDs, assets and consumers using actual paths, manifests and published contracts.

- **Initial policy** — Separate confirmed commitments from proposed defaults.
- **Amendment** — Cite the policy revision, approvals and authorized exceptions. Identify the current delivery phase and compatibility baseline.

## What

Define applicable standards for ownership, dependencies, contract publication, quality and lifecycle. State who MUST do what, where the rule applies, which descendants inherit it and what evidence would show a breach. Bound each exception by its authority, scope and expiry. Identify conflicts and consumer impact.

## Output

Use `governance-template.json` for the shared record.

- **Rules** — In `principles`, give each rule a stable ID and title. Put the duty, applicable exception and observable evidence in `statement`. For a scoped rule, set `boundary_ref` and choose `SELF` or `SUBTREE`. Set `verification_layer` when the rule needs a dedicated objective check.
- **Commitments** — Use `verification_obligations` for project-wide test policy and `delivery_phase` for phase and compatibility baseline. Preserve unaffected commitments.
- **Proposal text outside the JSON** — Compare the baseline and proposed rule. Explain why it changes, who is affected and which approvals apply. Mark pending choices. Optionally attach `decision-template.md` for a consequential choice.

## Constraints

Preserve blueprint identities, responsibilities, permitted directions and invariants. Respect the schema and return read-only proposals inline. Defaults grant no approval. Refer unresolved precedence conflicts to the user. Leave contract bodies, concrete solutions, violation predicates and executable checks to their owners.

## How to Verify

Contrast a compliant case with an in-scope violation for each changed rule. Cite distinguishing evidence. For an authorized exception, check its scope and expiry. Compare the proposal with the baseline for unintended changes. Confirm each approval covers the affected scope and revision. Report checks, results, limits and pending decisions.
