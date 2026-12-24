# Requirement Specification: [TITLE]

**Directory / Identifier**: `[###-slug or REF/BUG/EXP/GOV-ID]`

**Created**: [DATE]

<!-- Lifecycle state: DRAFT | IN_REVIEW | APPROVED | SUPERSEDED | ABANDONED -->
**Status**: DRAFT

**Revision**: v1

**Mode**: [CREATE | REVISE | BASELINE]

**Input**: User description: "$ARGUMENTS"

**Requirement Type(s)**: [ARCHITECTURE/GOVERNANCE | FEATURE | BUGFIX | REFACTOR | RESEARCH | PROTOTYPE | DEMO]

## Requirement Summary & Delivery Obligations *(mandatory)*

<!-- Requirement Summary is the human-facing requirement contract presented during
     Requirement Confirmation. The Obligation table and remaining sections below
     serve as internal Agent/program contracts (available on demand; not mandatory
     human reading when prototype.html or a decision summary is reviewed). -->

- **Background**: [Business or system context prompting this requirement]
- **Goal**: [Primary desired outcome in user or system terms]
- **Current Problem**: [Observed gap, pain point, or baseline limitation]
- **Scope / Out of Scope**: [Explicitly included scope and concrete exclusions]
- **Constraints**: [Applicable Constitution principles, delivery phase, upper-tier architecture constraints, or external limits]
- **Expected Outcome**: [Observable, verifiable end state]
- **Open Items**: [Unresolved questions or `None`]

| Obligation ID | Kind | Summary / Target | Preconditions | Acceptance / Done Criteria | Verification Layer & Evidence | Authorization Scope & Exclusions | Target Refs | Status |
|---------------|------|------------------|---------------|----------------------------|-------------------------------|----------------------------------|-------------|--------|
| [OBL-001] | [SPEC / FEATURE / BUGFIX / RESEARCH / DEMO / REFACTOR / GOVERNANCE] | [Expected output or capability] | [Required approvals, baselines, or `None`] | [Observable pass criteria] | [UNIT / INTEGRATION / DELIVERABLE / HUMAN + evidence path] | [Authorized included scope / concrete exclusions] | [FR/SC/UAT/F/REF/EXP IDs] | [UNCONDITIONAL / CONDITIONAL / UNAUTHORIZED] |

## Domain-Specific Requirements

<!-- Document applicable non-feature specifics (governance/architecture invariants,
     dual refactor baselines, research hypotheses/isolation, or bug reproduction
     bounds). Keep concise; write `None` when not applicable. -->

- **Architecture / Governance Impact**: [Affected `SYS/SUB/CMP` boundaries, upper-tier assets, or `None`]
- **Dual Baselines / Reproduction / Isolation**: [Applicable `BEHAVIOR_BASELINE`/`REFACTOR_TARGET_CHECK`, `F-###` repro baseline, `tests/explore/<EXP-###>-<slug>/` isolation, or `None`]

## Human Approval & Authorization References

<!-- REVIEW_APPROVAL (freeze only) and DELIVERY_AUTHORIZATION (autonomous delivery)
     are strictly separate DEC-### records from independent human gate choices. -->

- **`REVIEW_APPROVAL`**: [DEC-### path and digest binding, or `PENDING`]
- **`GOVERNANCE_DECISION`**: [DEC-### path if upper-tier governance/architecture changes apply, or `NOT_REQUIRED`]
- **`DELIVERY_AUTHORIZATION` / `FIX_AUTHORIZATION` / `REFACTOR_AUTHORIZATION`**: [DEC-### path, included scope, excluded scope, or `PENDING`]

## Prototype Contract *(mandatory for FEATURE / PROTOTYPE / DEMO; otherwise `NOT_APPLICABLE`)*

<!-- Keep the heading and field labels exactly as written. Choose one value.
     For NOT_APPLICABLE (including non-feature work), give the concrete reason on
     one line and remove the remaining UI fields, prototype link and table.
     For REQUIRED, remove Reason. -->
- **Applicability**: [REQUIRED or NOT_APPLICABLE]
- **Reason**: [Why the interface and interactions remain unchanged or why this is non-feature work]
- **Design basis**: [Existing product or new UI, applicable design inputs and their scope]
- **Scope**: [What stays and which requirements change the UI]
- **Prototype**: [prototype.html](./prototype.html)
- **Construction authority**: The prototype is the binding source for visual styling,
  layout, information hierarchy, component structure, interaction order,
  responsive behavior, and applicable UI states. Implementation must reproduce
  those behaviors rather than reinterpret the prototype as visual inspiration.
- **Traceability**: List each UI change and its requirement with the
  `data-spec-ref` values it constrains.

| Requirement | Prototype Reference | Covered Behavior / State |
|-------------|---------------------|--------------------------|
| [US1 / FR-###] | [data-spec-ref] | [What is fixed by the prototype] |

## User Acceptance Contract *(mandatory for FEATURE / PROTOTYPE / DEMO; otherwise `NOT_APPLICABLE`)*

- **Applicability**: [REQUIRED or NOT_APPLICABLE]
- **Acceptance baseline**: [uat.md](./uat.md) (or `NOT_APPLICABLE` with concrete rationale for non-feature work)
- The expectation-only baseline defines stable `UAT-*` scenarios before
  implementation.
- Every UAT must map to one or more requirements. Scenarios exercising the UI
  contract must cite exact `data-spec-ref` values. Others use `N/A` for prototype refs.
- `uat.md` contains expectations and pass criteria only; this specification phase
  does not execute acceptance tests or record status, actual results, evidence,
  deviations, or human signoffs in `uat.md`.

## User Scenarios & Testing *(mandatory for FEATURE / PROTOTYPE / DEMO; mark `NOT_APPLICABLE` for non-feature work)*

<!--
  IMPORTANT: User stories should be PRIORITIZED as user journeys ordered by importance.
  Each user story/journey must be INDEPENDENTLY TESTABLE - meaning if you implement just ONE of them,
  you should still have a viable MVP (Minimum Viable Product) that delivers value.

  Assign priorities (P1, P2, P3, etc.) to each story, where P1 is the most critical.
  Think of each story as a standalone slice of functionality that can be:
  - Developed independently
  - Tested independently
  - Deployed independently
  - Demonstrated to users independently
-->

### User Story 1 - [Brief Title] (Priority: P1)

[Describe this user journey in plain language]

**Why this priority**: [Explain the value and why it has this priority level]

**Independent Test**: [Describe how this can be tested independently - e.g., "Can be fully tested by [specific action] and delivers [specific value]"]

**Acceptance Scenarios**:

1. **Given** [initial state], **When** [action], **Then** [expected outcome]
2. **Given** [initial state], **When** [action], **Then** [expected outcome]

---

### User Story 2 - [Brief Title] (Priority: P2)

[Describe this user journey in plain language]

**Why this priority**: [Explain the value and why it has this priority level]

**Independent Test**: [Describe how this can be tested independently]

**Acceptance Scenarios**:

1. **Given** [initial state], **When** [action], **Then** [expected outcome]

---

### User Story 3 - [Brief Title] (Priority: P3)

[Describe this user journey in plain language]

**Why this priority**: [Explain the value and why it has this priority level]

**Independent Test**: [Describe how this can be tested independently]

**Acceptance Scenarios**:

1. **Given** [initial state], **When** [action], **Then** [expected outcome]

---

[Add more user stories as needed, each with an assigned priority]

### Edge Cases

<!--
  ACTION REQUIRED: The content in this section represents placeholders.
  Fill them out with the right edge cases.
-->

- What happens when [boundary condition]?
- How does system handle [error scenario]?

## Requirements *(mandatory)*

<!--
  ACTION REQUIRED: The content in this section represents placeholders.
  Fill them out with the right functional requirements.
-->

### Functional Requirements

- **FR-001**: System MUST [specific capability, e.g., "allow users to create accounts"]
- **FR-002**: System MUST [specific capability, e.g., "validate email addresses"]
- **FR-003**: Users MUST be able to [key interaction, e.g., "reset their password"]
- **FR-004**: System MUST [data requirement, e.g., "persist user preferences"]
- **FR-005**: System MUST [behavior, e.g., "log all security events"]

*Example of marking unclear requirements:*

- **FR-006**: System MUST authenticate users via [NEEDS CLARIFICATION: auth method not specified - email/password, SSO, OAuth?]
- **FR-007**: System MUST retain user data for [NEEDS CLARIFICATION: retention period not specified]

### Key Entities *(include if feature involves data)*

- **[Entity 1]**: [What it represents, key attributes without implementation]
- **[Entity 2]**: [What it represents, relationships to other entities]

## Success Criteria *(mandatory)*

<!--
  ACTION REQUIRED: Define measurable success criteria.
  These must be technology-agnostic and measurable.
-->

### Measurable Outcomes

- **SC-001**: [Measurable metric, e.g., "Users can complete account creation in under 2 minutes"]
- **SC-002**: [Measurable metric, e.g., "System handles 1000 concurrent users without degradation"]
- **SC-003**: [User satisfaction metric, e.g., "90% of users successfully complete primary task on first attempt"]
- **SC-004**: [Business metric, e.g., "Reduce support tickets related to [X] by 50%"]

## Assumptions

<!--
  ACTION REQUIRED: The content in this section represents placeholders.
  Fill them out with the right assumptions based on reasonable defaults
  chosen when the feature description did not specify certain details.
-->

- [Assumption about target users, e.g., "Users have stable internet connectivity"]
- [Assumption about scope boundaries, e.g., "Mobile support is out of scope for v1"]
- [Assumption about data/environment, e.g., "Existing authentication system will be reused"]
- [Dependency on existing system/service, e.g., "Requires access to the existing user profile API"]
