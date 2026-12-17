# Acceptance Findings: [FEATURE NAME]

<!--
  Written by __SPECKIT_COMMAND_TRIAGE__. One file per feature. Append a new
  `## Session` block for each acceptance session; never rewrite earlier
  sessions or renumber findings. This record never changes spec.md,
  prototype.html, quickstart.md or a UAT baseline.
-->

**Feature**: `[FEATURE_DIR]`
**Contract**: spec.md, quickstart.md, prototype.html (when REQUIRED), tasks.md

## Session [YYYY-MM-DD]

**Environment**: [build or commit, platform, data set, account or role]
**Reviewer input**: [verbatim observations as supplied]

### Summary

| Finding | Severity | Class | Disposition | Contract refs | Status |
| --- | --- | --- | --- | --- | --- |
| F-001 | high | DEFECT | fix | FR-003, UAT-002 | open |

<!--
  Severity: critical | high | medium | low
  Class: MISSING | DEFECT | SPEC_CONFORMING | UNSPECIFIED | SUSPENDED
  Disposition: fix | new-requirement | clarify | suspended
  Status: open | fixed | verified | partial | failed | handed-off | suspended
-->

### F-001: [short title]

- **Observation**: [verbatim reviewer text]
- **Expected by reviewer**: [what the reviewer expected]
- **Severity**: [critical | high | medium | low] — [impact rationale]

#### Reproduction

1. [step]
2. [step]

- **Commands or actions**: `[command]` or [manual steps]
- **Actual result**: [observed output or state]
- **Reproduced**: yes | no — [evidence path]

#### Contract comparison

- **Contract refs**: [FR-### / SC-### / UAT-### / prototype anchor / T###]
- **Contract says**: [quoted or precise reference]
- **Class**: [MISSING | DEFECT | SPEC_CONFORMING | UNSPECIFIED | SUSPENDED]
- **Rationale**: [why this class and not the adjacent ones]

#### Root cause (fix dispositions only)

- **Fault location**: `path/to/file:line` — [why]
- **Hypothesis**: [one paragraph]
- **Confidence**: high | medium | low
- **Origin**: specification gap | task planning gap | implementation error | false UAT evidence

#### Proposed fix (fix dispositions only)

- **Preferred**: [shape of the change, no patch]
- **Alternatives**: [optional alternative and trade-off]
- **Files likely to change**: `path/to/file`
- **Regression check**: [test or reproduction that fails before and passes after]
- **Risks**: [API, data, performance, security]

#### Hand-off (non-fix dispositions only)

- **New requirement draft**: [request text ready for Deliver]
- **Clarification questions**: [NEEDS CLARIFICATION: …]
- **Information needed to resume**: [for SUSPENDED findings]

#### Verification

| Check | Command / action | Result | Notes |
| --- | --- | --- | --- |
| Original reproduction (after fix) | `[command]` | pass / fail / skipped / not-run | |
| Regression check | `[command]` | pass / fail / skipped / not-run | |
| Existing regression suite | `[command]` | pass / fail / skipped / not-run | |

- **Result**: verified | partial | failed
- **Deviations from root cause**: [empty if none]
