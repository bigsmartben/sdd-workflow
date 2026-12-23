# [PROJECT_NAME] Constitution
<!-- Example: Spec Constitution, TaskFlow Constitution, etc. -->
<!--
  This template governs repository-wide principles and work constraints. Its
  architecture section records only the approved system/subsystem/component
  boundary decomposition; product behavior and technical design details belong
  in feature specifications or design artifacts.
-->

## Core Principles

### [PRINCIPLE_1_NAME]
<!-- Example: I. Library-First -->
[PRINCIPLE_1_DESCRIPTION]
<!-- Example: Every feature starts as a standalone library; Libraries must be self-contained, independently testable, documented; Clear purpose required - no organizational-only libraries -->

### [PRINCIPLE_2_NAME]
<!-- Example: II. CLI Interface -->
[PRINCIPLE_2_DESCRIPTION]
<!-- Example: Every library exposes functionality via CLI; Text in/out protocol: stdin/args -> stdout, errors -> stderr; Support JSON + human-readable formats -->

### [PRINCIPLE_3_NAME]
<!-- Example: III. Evidence-Based Verification -->
[PRINCIPLE_3_DESCRIPTION]
<!-- Example:
  Changes to deterministic behavior MUST have reproducible evidence covering
  intended outcomes and relevant failure cases. For bug fixes, demonstrate
  the failure before the fix and the expected outcome afterward. When automated
  checks are infeasible, document the limitation and reproducible alternative
  evidence. Completion reports MUST distinguish verified outcomes from assumptions.
-->

### [PRINCIPLE_4_NAME]
<!-- Example: IV. Behavioral Compatibility -->
[PRINCIPLE_4_DESCRIPTION]
<!-- Example:
  Changes MUST preserve observable behavior outside the approved change scope.
  Refactoring MUST preserve externally observable contracts. Intentional
  compatibility changes require explicit support in the approved requirements.
  Verification MUST cover the behavior at risk.
-->

### [PRINCIPLE_5_NAME]
<!-- Example: V. Observability, VI. Versioning & Breaking Changes, VII. Simplicity -->
[PRINCIPLE_5_DESCRIPTION]
<!-- Example: Text I/O ensures debuggability; Structured logging required; Or: MAJOR.MINOR.BUILD format; Or: Start simple, YAGNI principles -->

## [SECTION_2_NAME]
<!-- Example: Security Requirements, Performance Standards, Compliance Constraints, etc. -->

[SECTION_2_CONTENT]
<!--
  Use repository-wide constraints that govern work. Keep system boundary
  decomposition in the architecture section below rather than duplicating it
  here.
-->

## [SECTION_3_NAME]
<!-- Example: Development Workflow, Review Process, Quality Gates, etc. -->

[SECTION_3_CONTENT]
<!-- Example: Code review requirements, testing gates, deployment approval process, etc. -->

## Repository Architecture

[ARCHITECTURE_BOUNDARY_SCOPE]

<!--
  Keep this section limited to the repository's approved system, subsystem,
  and component boundary decomposition. Record purpose, responsibility, and
  boundary only; keep all other behavioral or technical detail in its owning
  feature or design artifact.
-->

### Responsibility Boundaries

<!--
  Model the repository as System -> Subsystem -> Component. Assign each mutable
  domain concept one responsibility boundary and avoid source-file, interface,
  or private-class prescriptions.
-->

#### SYS-[SYSTEM_ID]: [SYSTEM_NAME]

- **Purpose**: [SYSTEM_PURPOSE]
- **Boundary**: [SYSTEM_BOUNDARY]

##### SUB-[SUBSYSTEM_ID]: [SUBSYSTEM_NAME]

- **Responsibility**: [SUBSYSTEM_RESPONSIBILITY]
- **Boundary**: [SUBSYSTEM_BOUNDARY]

###### CMP-[COMPONENT_ID]: [COMPONENT_NAME]

- **Responsibility**: [COMPONENT_RESPONSIBILITY]
- **Boundary**: [COMPONENT_BOUNDARY]

## Delivery Phase

<!--
  Declare exactly one repository delivery phase from an explicit owner
  decision. Never infer it from releases, device usage, or existing data.
  Downstream Skills apply it; an absent or unfilled declaration means
  ONLINE_MAINTENANCE.

  - OFFLINE_ITERATION (in-place upgrade): support only the latest version,
    overwrite the in-use test build, and rebuild owner-confirmed disposable
    data. Plan no legacy compatibility, migration, dual read/write, rollback,
    parallel deployment, or mixed old/new client work. Use N/A as the
    Compatibility Baseline.
  - ONLINE_MAINTENANCE (online compatibility): keep behavior released at or
    after the Compatibility Baseline supported and preserve historical data.
    The baseline is the release current when the phase was adopted.

  Rebuildable data never authorizes deleting project files, real credentials,
  or unknown data. Neither phase relaxes test fixtures, concurrency exclusion,
  account permissions, or controlled browser isolation. Changing the phase is
  a MAJOR amendment.
-->

- **Phase**: [DELIVERY_PHASE]
- **Compatibility Baseline**: [COMPATIBILITY_BASELINE]
- **Decided By**: [PHASE_DECIDED_BY]
- **Decided On**: [PHASE_DECIDED_DATE]
<!-- Example: Phase: OFFLINE_ITERATION | Compatibility Baseline: N/A | Decided By: Product owner | Decided On: 2026-12-16 -->

## Verification Obligations

<!--
  Keep these defaults in every constitution. Owners may add stricter rules but never
  weaker ones. An absent section means these defaults apply. Adding or keeping this
  section states no repository fact.
-->

- Automated test assets are product deliverables. Every required unit test and
  automated integration test MUST run from the project's standard test entry
  without an Agent session, preparing its own data, driving the product, asserting
  results, related state, persistence and forbidden side effects, cleaning up, and
  reporting a machine-readable pass or fail. Repeat runs from the same initial
  conditions MUST produce the same verdict without polluting each other.
- New and changed deterministic behavior MUST be developed test-first: write the
  case, observe it fail because the target behavior is missing, then implement,
  refactor and keep it passing. A defect MUST first be reproduced by a regression
  test at the lowest layer that stably captures its root cause. A refactor MUST
  prove behavior is unchanged.
- Delivery MAY exit only when the current build passes every applicable unit and
  automated integration test, and UI work passes real rendered verification. The
  native output of the test program or CI is the evidence; no separate proof
  document is required. Results are bound to the target build and contract
  revision; reuse valid results, rerun only missing, invalidated, or failed checks
  and downstream dependents, and never select a passing run to mask a failure.
- Human acceptance MUST NOT substitute for engineering verification, and passing
  tests MUST NOT substitute for a human decision. Never hand an objective condition
  to human acceptance.

## Governance
<!--
  Define amendment, review, versioning, and compliance rules for both the
  principles and the system boundary map. Behavioral and technical details are
  governed by their own owning artifacts, not by this boundary map.
-->

[GOVERNANCE_RULES]
<!-- Optional separately ratified engineering decisions: if present, add a
  section named '## Approved Engineering Decisions' containing one line per
  existing verified human GOVERNANCE_DECISION record:
  - Decision: `project-relative/path/to/DEC-001.json`
  Bind the actual owning engineering artifact(s), version and applicable scope
  in the decision's content_digests and scope. Do not copy technology choices
  into this template or add an empty section. Only Constitution may establish
  or amend these references after explicit human approval.
-->
<!--
  Example: All PRs/reviews verify compliance; SYS/SUB/CMP boundary changes use
  this constitution's amendment process and version; feature artifacts may
  consume the boundary map but must not redefine it.
-->

**Version**: [CONSTITUTION_VERSION] | **Ratified**: [RATIFICATION_DATE] | **Last Amended**: [LAST_AMENDED_DATE]
<!-- Example: Version: 2.1.1 | Ratified: 2025-06-13 | Last Amended: 2025-07-16 -->
