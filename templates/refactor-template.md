# Refactor Specification: [REFACTOR TITLE]

- **Refactor ID**: `[REF-###]`
- **Revision**: `[v1]`
- **Primary Type**: `[RESPONSIBILITY_ALIGNMENT | DATA_FLOW_ALIGNMENT | ALGORITHM_OPTIMIZATION | INFRASTRUCTURE_MIGRATION | COMPOSITE]`
- **Baseline Product Version**: `[version_id]`
- **Applicable Approved Contracts**: `[0 / 1 / N project-relative contract JSON paths, or none]`
- **Delivery Phase**: `[OFFLINE_ITERATION | ONLINE_MAINTENANCE — copied from Constitution]`
- **Declared Obligation Types**: `[REFACTOR (plus RESEARCH prerequisite if explicitly needed; never creates tasks or T### IDs)]`
- **Authorization Reference**: `[DEC-### REFACTOR_AUTHORIZATION | PENDING]`

## Scope Boundaries

- **Included Modules / Paths**:
  - `[project-relative path or directory]`
- **Excluded Modules / Paths**:
  - `[project-relative path or directory]`
- **Out-of-Scope Behavior**: `[behavior, API, or contract rules that MUST NOT change]`

## Diagnosis & Verifiable Targets

- **Current Problem / Evidence**: `[observed structural, data-flow, performance, or infrastructure evidence]`
- **Verifiable Target Criteria**:
  - `[measurable target condition and acceptance threshold]`
- **Non-Goals**: `[what this refactor explicitly does not attempt]`

## Dual Baselines (Required Before Code Changes)

Both baselines MUST pass against the same `REF-###` and `baseline_product_version`
before any implementation work begins.

1. **Behavior Invariance Baseline (`BEHAVIOR_BASELINE`)**:
   - **Record Path**: `[refactors/REF-###/v1/behavior-baseline.json]`
   - **Covered Inputs / Outputs / Side Effects / Error Semantics**: `[list or characterization suites]`
   - **Contract Cross-Checks**: `[0/1/N contract invariants]`
2. **Type-Specific Target Baseline (`REFACTOR_TARGET_CHECK`)**:
   - **Record Path**: `[refactors/REF-###/v1/target-baseline.json]`
   - **Measurement Method / Environment / Data Scale / Ceilings**: `[exact reproducible method]`
   - **Current Observed Value vs. Target**: `[baseline -> target]`

## Migration Stages

| Stage | Goal | Behavior-Equivalence Check | Target Check | Stop Condition | Recovery Plan |
| --- | --- | --- | --- | --- | --- |
| 1 | `[bounded stage goal]` | `[how invariance is proved]` | `[how target metric is proved]` | `[drift / failure / scope trigger]` | `[safe stop or restore under Delivery Phase]` |

## Post-Change Dual Verification

- **Behavior Invariance Evidence**: `[EVD-### / test_reports bound to target product_version]`
- **Type-Specific Target Evidence**: `[EVD-### / test_reports bound to target product_version]`
- **Dual-Track / Leftover Cleanup Status**: `[none remaining | explicit follow-up]`
- **Closeout Verdict**: `[PENDING | REFACTOR_VERIFIED | PHASE_COMPLETED | REGRESSION_DETECTED | TARGET_NOT_MET | BLOCKED]`
