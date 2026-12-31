## Input

Use the reported deviation, expected behavior and its authority, tested build, environment, reproduction evidence, relevant source revision and prior findings.

## What

Compare the observed outcome with the agreed behavior on the tested build. Classify each finding by nature, reproduction status and disposition. Behavior that conforms to the specification is a change request, an ambiguity or contract conflict needs clarification and an unreproduced report cannot be repaired.

For each defect, trace the cause, affected interfaces and consumers, and explain why existing checks missed it. Bound the smallest sufficient repair and define regression criteria that fail before the fix and pass after it.

## Output

Record standalone findings with `bug-template.json`. For an acceptance issue, append the finding to the affected round using `acceptance-template.json`. Include the baseline, causal evidence, escape cause, impact, repair boundary, exclusions and regression criteria.

## Constraints

Preserve original observations and earlier findings. Mark unproven causes as hypotheses. A diagnosis neither authorizes a repair nor changes the expected result. Leave post-repair observations to the repair.

## How to Verify

Reproduce the deviation on the identified build or specify the missing evidence. Show how the suspected mechanism produces the failure and which observation could disprove it. Confirm that the regression criteria fail on the current build for the stated cause.
