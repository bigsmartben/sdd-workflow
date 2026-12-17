---
schema_version: "1.0"
artifact: "uat-expectation"
---

# User Acceptance Expectations: [FEATURE NAME]

**Feature**: [Link to spec.md]

<!-- Omit this link for NOT_APPLICABLE. -->
**Prototype**: [Link to prototype.html]

**Contract Revision**: v1

**Created**: [DATE]

## Contract

This document freezes the expectation-only user acceptance contract authored by
`__SPECKIT_COMMAND_SPECIFY__`. It records **expected** user-observable outcomes and
pass criteria only. Execution results, actual results, evidence, deviations, and
human signoffs MUST NEVER be written into `uat.md` (they belong separately in
version-bound `EVD-###` evidence records and `DEC-###` human decision records).

Replace the sample item below with the complete set of `UAT-*` scenarios.
Remove this sample item rather than leaving it as an unfilled artifact.

## Acceptance Expectations

### UAT-001 - [SHORT SCENARIO NAME]

- **User / Role**: [Who performs the scenario]
- **Preconditions**: [Required account, data, permissions, or starting state]
- **User Actions**:
  1. [Observable user action]
  2. [Next observable user action]
- **Expected Result**:
  - [Technology-agnostic, directly observable result]
  - [Visible state or business outcome]
- **Pass Criteria**:
  - [Objective, unambiguous pass/fail criterion]
- **Requirement Refs**: [US1, FR-###, SC-###]
- **Prototype Refs**: [Exact `data-spec-ref` values for UI contract scenarios, otherwise N/A]
- **Subjective Judgments**: [Optional observable cues reserved for human judgment; omit if none]

## Traceability Summary

| UAT ID | Requirement Refs | Prototype Refs |
|--------|------------------|----------------|
| UAT-001 | [US1 / FR-### / SC-###] | [data-spec-ref or N/A] |

## Expectation Validation

- [ ] Every UAT ID is unique and follows `UAT-###` format
- [ ] Every user story with user-visible behavior has at least one UAT
- [ ] Every UAT maps to a requirement and uses the same prototype refs in both places
- [ ] UI contract scenarios cite exact `data-spec-ref` values. Only scenarios outside the UI contract use `N/A`, including all scenarios for NOT_APPLICABLE
- [ ] Expected results and pass criteria are observable and do not assume a specific implementation
- [ ] Zero execution status, actual result, evidence, deviation, or signoff fields appear in this document
