## Obligation coverage

<!-- Derive the expected conditions from authorized sources before reading the
plan. Checklist IDs use `RC-TSK`, such as: Does [task completion criterion]
preserve the meaning of [obligation], including [exception or excluded
effect]? Rules flag the exact coverage row or dependency edge. -->

| Source obligation | Condition and layer | Task or reused evidence | Semantic comparison | Result |
| --- | --- | --- | --- | --- |
| [Requirement, target or invariant ID] | [condition_id, layer and required effect] | [Task ID and done_when, evidence reference or human judgment] | [Compare actual work, preconditions and exceptions with the source.] | [Covered, missing, duplicated or unresolved] |

- **Reverse trace** — [Map each task and planned check to its authority. Identify unapproved work or excluded effects.]
- **Dependencies** — [Required producer and consumer, declared order, missing edges, cycles or conflicting assignments]
- **Evidence reuse** — [Condition, layer, revision and environment covered by prior evidence, plus any changes that invalidate it]
