# Acceptance Record: [FEATURE OR PRODUCT NAME]

<!--
  Written by __SPECKIT_COMMAND_TRIAGE__ and updated by authorized acceptance
  repair/verification steps. Append a new `## Session` or re-acceptance round
  for each run; never rewrite earlier sessions or recycle F-### IDs.
  This record NEVER modifies spec.md, prototype.html, or uat.md expectations.
-->

- **Product Version**: `[version_id]`
- **Applicable Approved Contract**: `[contract_id@revision | N/A — unreliable/missing]`
- **Session / Batch ID**: `[accept-batch-###]`
- **Environment**: `[platform, runtime, deployment target, safe sample dataset]`

## Session [YYYY-MM-DD]

- **Reviewer Input**: `[verbatim reviewer observations or resumed F-### IDs]`
- **Fix Authorization**: `[DEC-### FIX_AUTHORIZATION | PENDING]`
- **Human Acceptance Signoff**: `[DEC-### ACCEPTANCE_SIGNOFF (ITEM|BATCH|RELEASE) | PENDING]`

### Summary

| Finding | Severity | Nature | Reproduction | Recommended Disposition | Authorized Disposition | Contract / Version | Decision / Evidence | State |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F-001 | high | DEFECT | REPRODUCED | FIX | FIX | contract@v1 FR-003 / UAT-002 | DEC-010 / EVD-020 | FIXED / VERIFIED |

<!--
  finding_nature: MISSING | DEFECT | SPEC_CONFORMING | UNSPECIFIED | CONTRACT_CONFLICT | ENVIRONMENT | PENDING
  reproduction_evidence: REPORTED | REPRODUCED | NOT_REPRODUCED | BLOCKED
  disposition: FIX | CHANGE_REQUEST | CLARIFY | ENVIRONMENT_ACTION | DEFER | NO_CHANGE
  PENDING nature requires NOT_REPRODUCED or BLOCKED evidence and CLARIFY or DEFER disposition.
  Keep pending findings outside the fix scope.
  State distinguishes FIXED (code updated), VERIFIED (EVD-### before/after regression passed),
  and ACCEPTED (explicit human DEC-### signoff only; never agent-assigned).
-->

### F-001: [short title]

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
- **Evidence**: `[EVD-### path — logs, screenshots, recordings]`
- **Resume Requirements (when `NOT_REPRODUCED` or `BLOCKED`)**: `[exact device/log/recording/preconditions needed to continue under F-###]`

#### Root Cause & Escape Cause (Fix Candidates)

- **Root Cause (Why It Failed)**: `[hypothesis and path:line citations]` (`confidence: high | medium | low`)
- **Escape Cause (Why Deliver Missed It)**: `[specification coverage gap | missing test fixture | UI state omission | false UAT evidence | ...]`
- **Minimal Fix Shape**: `[bounded fix description; alternatives + trade-offs]`
- **Files Likely to Change**: `[path/to/file]`
- **Pre-Fix Failing Regression Check**: `[test or script failing on version X and passing on version Y]`
- **Risks & Shared-Cause Scope Impact**: `[potential shared root-cause expansion requiring confirmation]`

#### Next-Action & Handoff Material (Non-Fix Dispositions)

- **Change Request Draft (`CHANGE_REQUEST` for `sdd-wf-specify`)**: `[self-contained behavior change draft without editing contract]`
- **Clarification Questions (`CLARIFY`)**: `[NEEDS CLARIFICATION: ...]`
- **Environment Action (`ENVIRONMENT_ACTION`)**: `[setup / runtime / data remediation note]`

#### Verification & Regression (Agent Evidence Only)

| Check | Command / Action | Result | Version & Evidence |
| --- | --- | --- | --- |
| Original reproduction (after fix) | `[command]` | `PASSED / FAILED / NOT_RUN / SKIPPED` | `[version_id / EVD-###]` |
| Regression check (before -> after) | `[command]` | `PASSED / FAILED / NOT_RUN / SKIPPED` | `[version_id / EVD-###]` |
| Existing regression & contract/UAT suite | `[command]` | `PASSED / FAILED / NOT_RUN / SKIPPED` | `[version_id / EVD-###]` |

- **Repair Status (`FIXED`)**: `[not_started | fixed | partial | blocked]`
- **Verification Status (`VERIFIED`)**: `[unverified | verified | failed]` — `[requires actual EVD-### before/after evidence; zero false passes]`
- **Human Signoff Status (`ACCEPTED`)**: `[PENDING | ITEM_ACCEPTED | BATCH_ACCEPTED | RELEASE_ACCEPTED via DEC-###]`
- **Signoff Scope Notes**: `[Item signoff covers only listed F-### IDs; never implies release signoff]`
- **Re-Acceptance Package**: `[fixed version_id, safe entrypoint, sample dataset, exact human verification path, open items]`
