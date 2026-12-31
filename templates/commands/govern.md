---
description: Translate the architecture blueprint into repository policy or apply the approved charter.
script: scripts/python/resolve_template.py governance-template --json
---

## Input

```text
$ARGUMENTS
```

`PROPOSE` uses the goal, scope, charter fingerprint, production sources,
manifests and any existing blueprint, prior proposal or feedback.
`APPLY` requires the approved proposal and verified `GOVERNANCE_DECISION`
for that baseline.

## Goal

Define repository rules that preserve the agreed architectural boundaries.

## What

- **`PROPOSE`** is read-only. Trace the affected `SYS/SUB/CMP` boundaries
  to production sources and manifests. Keep the blueprint abstract across
  logical responsibilities, physical isolation, engineering boundaries,
  data ownership, runtime interactions and evolution constraints.
- Define repository policy for ownership, dependency direction, contract
  publication, quality checks and lifecycle. Map owned paths, allowed
  dependencies and inherited invariants. Link each public interface to its
  provider, authoritative contract and consumers. Specify verification
  obligations, delivery phase and compatibility baseline. Separate rule
  applicability from checker selection.
- **`APPLY`** submits the exact approved candidate with
  `sdd core update --kind governance` against the pending request and live digest.

## Output

- Use `{SCRIPT}` only as a scaffold. For `PROPOSAL_READY`, return the full
  charter `candidate`, `target_version`, downstream `constraints` and a
  `summary` of the impact on the blueprint and repository policy.
  Use MAJOR for phase changes or incompatible removals, MINOR for additions
  and PATCH for clarifications.
- Return a focused question for missing decisions. Report unchanged policy
  only against a ratified baseline.
- For `APPLY`, report the resulting version of `.sdd/governance.json`
  and its approval reference.

## What NOT

- Leave concrete engineering designs and interface contract content to
  the Implementer. Reference those contracts without redefining them.
- Never infer policy from a seed, product approval or build request. Leave
  missing or invalid baselines intact for recovery. Keep `AGENTS.md` static.

## How to Verify

- Check the proposal against `governance.schema.json`. Match `target_version`
  to the candidate and the baseline fingerprint to the current charter.
  Show how to observe each invariant at its boundary.
- After application, run `contract_check.py check-engineering-governance`
  with `--require-ratified --approved-decision <decision_path> --json`.
  Require `RATIFIED` and `usable=true`. Report unresolved errors as `BLOCKED`.
