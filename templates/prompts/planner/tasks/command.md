## Input

Use the authorized requirements revision or work package, included and excluded IDs, delivery obligations with their kinds and engineering needs, applicable constraints and decisions, the existing plan and current evidence. For revisions, identify the affected findings, changed obligations or missing prerequisites.

## What

Apply exclusions first. For each remaining obligation, decide whether it needs engineering work. Derive its conditions and required verification layers, including prohibited effects. Credit existing evidence only where its revision, build, environment and observations support the same claim.

Group uncovered work by outcome and responsibility. Type each task by its obligation. Make integration prerequisites explicit. Reuse pending tasks before adding new ones. For revisions, trace each gap or change to its conditions and revise only the affected tasks and dependencies.

## Output

Use `tasks-template.json` to maintain one `tasks.json` with a directed acyclic task graph. Give each task a stable ID, its `task_type`, scope and `obligation_refs`, `depends` and a `done_when` naming the required effect, preserved behavior and prohibited effect it proves. Record justified reuse in `satisfied_by_evidence`.

In `verification_coverage`, map each remaining condition to its layer and responsible task. Keep the exact derived `condition_id`, such as `UAT-001/PC2/DELIVERABLE`, separate from the original `source_id`, such as `UAT-001`.

When no task is needed, leave `tasks` empty and record `zero_tasks_reason` with its category, reason and evidence.

## Constraints

Describe outcomes without prescribing unconfirmed technical solutions. Plan no production work for design-only, prototype-only, governance-only or research-only obligations. Reserve `HUMAN` for explicit subjective UAT judgments and set `responsible_task` to `null` for those rows. Preserve execution fields and verified evidence. Keep research conclusions separate from proof of delivery.

## How to Verify

Check for cycles, duplicates, unresolved references and missing integration steps. Trace each obligation to proof or a planned check and each task back to authorized scope. Compare each `done_when` with its source condition, including exceptions and prohibited effects, and flag an opposite effect even when IDs match. Confirm that completion criteria cover the required effects at each layer, including startup and user journeys on the actual build. For revisions, confirm that unaffected tasks are unchanged.
