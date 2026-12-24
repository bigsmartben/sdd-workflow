# Acceptance Record: [FEATURE OR PRODUCT NAME]

<!--
  Written by __SPECKIT_COMMAND_BUG__ and updated by authorized acceptance
  repair/verification steps. This record is append-only: add a new `## Session`
  or re-acceptance round for each run and keep every earlier version and round.
  Never rewrite earlier sessions, recycle F-### IDs, or copy a signoff from an
  older product version to a newer one.
  This record NEVER modifies contract.json, prototype.html, or uat.json expectations.
  The workflow run cursor lives in `.sdd/workflows/runs/`, never in this file.
-->

- **Product Version**: `[version_id]`
- **Applicable Approved Contract**: `[contract_id@revision | N/A — unreliable/missing]`
- **Entry Mode**: `[CONTRACT_UAT | DIRECT_FEEDBACK]`
- **Engineering Verification Status**: `[verified | incomplete | missing | stale | unknown]` — human signoff never claims the Deliver exit
- **Session / Batch ID**: `[accept-batch-###]`
- **Environment**: `[platform, runtime, deployment target]`
- **Safe Entrypoint**: `[URL, command or launcher]`
- **Roles & Preconditions**: `[roles, accounts, required setup]`
- **Safe Sample Data**: `[dataset or fixtures safe to use]`

## Session [YYYY-MM-DD]

- **Reviewer Input**: `[verbatim reviewer observations or resumed F-### IDs]`
- **Fix Authorization**: `[DEC-### FIX_AUTHORIZATION | PENDING | not needed]`
- **Human Acceptance Signoff**: `[DEC-### ACCEPTANCE_SIGNOFF (ITEM|BATCH|RELEASE) | PENDING]`

### UAT Scenario Progress

<!--
  Append rows per round; never edit earlier rows. `UAT-###` comes from the read-only uat.json.
  Status: PENDING | FEEDBACK_PASSED | DEVIATION | DEFERRED | BLOCKED | PENDING_REACCEPTANCE | ACCEPTED
  A scenario that passed gets no F-###, fix authorization or regression record.
  Only a deviation is allocated an F-### linked to its UAT-###.
  A confirmed result keeps applying until the build or contract it was confirmed on changes.
-->

| Round | Product Version | Contract | UAT | Journey | Status | Human Note | Linked Finding / Decision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `1.0.0` | `contract@v1` | UAT-001 | `[user journey]` | FEEDBACK_PASSED | `[note]` | — |
| 1 | `1.0.0` | `contract@v1` | UAT-002 | `[user journey]` | DEVIATION | `[note]` | F-001 |

### Summary

| Finding | UAT | Severity | Nature | Reproduction | Recommended Disposition | Authorized Disposition | Contract / Version | Decision / Verification | State |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F-001 | UAT-002 | high | DEFECT | REPRODUCED | FIX | FIX | contract@v1 FR-003 / UAT-002 | DEC-010 / test_reports before-1.0.0, after-1.0.1 | FIXED / VERIFIED |

<!--
  finding_nature: MISSING | DEFECT | SPEC_CONFORMING | UNSPECIFIED | CONTRACT_CONFLICT | ENVIRONMENT | PENDING
  reproduction_evidence: REPORTED | REPRODUCED | NOT_REPRODUCED | BLOCKED
  disposition: FIX | CHANGE_REQUEST | CLARIFY | ENVIRONMENT_ACTION | DEFER | NO_CHANGE
  PENDING nature requires NOT_REPRODUCED or BLOCKED evidence and CLARIFY or DEFER disposition.
  Keep pending findings outside the fix scope.
  Without a reliable contract keep the expected behavior unknown: use CLARIFY or DEFER and never infer a defect.
  State distinguishes FIXED (code updated), VERIFIED (automated regression failed before and passes now on the
  fixed build) and ACCEPTED (explicit human DEC-### signoff only; never agent-assigned).
-->

### F-001: [short title]

- **Linked UAT**: `[UAT-###]`
- **Reviewer Observation**: `[verbatim observation text]`
- **Expected by Reviewer**: `[what the human expected]`
- **Contract Reference & Expectation**: `[contract_id@revision — FR-### / SC-### / UAT-### / prototype anchor; note allowed responsive adaptations vs violations]`
- **Severity**: `[critical | high | medium | low]` — `[impact rationale]`
- **3D Classification**:
  - `finding_nature`: `DEFECT`
  - `reproduction_evidence`: `REPRODUCED`
  - **Recommended Disposition**: `FIX`
  - **Authorized Disposition**: `[FIX | DEFER | ... via DEC-###]`

#### Reproduction Evidence

1. `[reproducible step]`
2. `[reproducible step]`

- **Commands / Environment / Data**: `[command, OS/browser/device, safe sample dataset]`
- **Actual Result**: `[observed runtime state and output]`
- **Evidence**: `[path — logs, screenshots, recordings]`
- **Resume Requirements (when `NOT_REPRODUCED` or `BLOCKED`)**: `[exact device/log/recording/preconditions needed to continue under F-###]`

#### Root Cause & Escape Cause (Fix Candidates)

- **Root Cause (Why It Failed)**: `[hypothesis and path:line citations]` (`confidence: high | medium | low`)
- **Escape Cause (Why Verification Missed It)**: `[specification coverage gap | missing test fixture | UI state omission | false UAT evidence | unknown when Deliver history or evidence is absent]`
- **Minimal Fix Shape**: `[bounded fix description; alternatives + trade-offs]`
- **Files Likely to Change**: `[path/to/file]`
- **Pre-Fix Failing Regression Check**: `[automated test at the lowest applicable layer, run from the project's standard test entry without an Agent, failing on version X and passing on version Y; manual reproduction is diagnostic only and never replaces it]`
- **Boundary / UI / Deliverable Checks**: `[affected real collaboration boundary, real UI rendering or deliverable usability check]`
- **Risks & Shared-Cause Scope Impact**: `[potential shared root-cause expansion requiring confirmation]`

#### Next-Action & Handoff Material (Non-Fix Dispositions)

- **Change Request Draft (`CHANGE_REQUEST` for `speckit.specify` / `sdd-analyst`)**: `[self-contained behavior change draft without editing contract]`
- **Clarification Questions (`CLARIFY`)**: `[NEEDS CLARIFICATION: ...]`
- **Environment Action (`ENVIRONMENT_ACTION`)**: `[setup / runtime / data remediation note]`

#### Verification & Regression (Agent Results Only)

<!--
  One run of the project's standard test entry on the target build can cover several findings.
  Link each finding to its test IDs in the native JUnit XML (`test_reports`, phase BEFORE_FIX or AFTER_FIX).
  Do not create an extra EVD-###, screenshot or report per finding. Rerun only missing, invalidated or
  failed checks and the checks downstream of a change.
-->

| Check | Command / Action | Result | Version & Report |
| --- | --- | --- | --- |
| Regression test before the fix (earlier build) | `[standard test entry]` | `FAILED` | `[version_id / report_id BEFORE_FIX]` |
| Regression test after the fix (fixed build) | `[standard test entry]` | `PASSED / FAILED / NOT_RUN / SKIPPED` | `[version_id / report_id AFTER_FIX]` |
| Affected boundary, UI or deliverable check | `[command]` | `PASSED / FAILED / NOT_RUN / SKIPPED` | `[version_id / report_id or EVD-###]` |

- **Repair Status (`FIXED`)**: `[not_started | fixed | partial | blocked]`
- **Verification Status (`VERIFIED`)**: `[unverified | verified | failed]` — `[requires native results for the fixed build; zero false passes]`
- **Repair Verification Links**: `[F-### -> test IDs -> report IDs]`
- **Re-Acceptance Package**: `[fixed version_id (after_product_version), before/after regression references, impact scope, affected UAT-### scenarios, safe entrypoint, sample data, exact human verification path, open items]`

### Human Acceptance Signoff History

<!-- Append-only. Each row binds one exact product version, contract revision, scope and granularity. -->

| Date | Product Version | Contract | Granularity | Included | Excluded | Decision |
| --- | --- | --- | --- | --- | --- | --- |
| `[YYYY-MM-DD]` | `[version_id]` | `[contract_id@revision]` | `[ITEM, BATCH or RELEASE]` | `[UAT-### / F-###]` | `[excluded or deferred items]` | `[DEC-### or PENDING]` |

- **Signoff Scope Notes**: `[Item or batch signoff never implies release signoff; an old-version signoff never applies to a new version]`
