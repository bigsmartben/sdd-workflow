## 3×5 SOLID review matrix

Select only questions relevant to the affected boundaries. Skip unrelated
cells and scoring. Review every applicable obligation, including those outside SOLID.

| Level | S · Single responsibility | O · Open/closed | L · Liskov substitution | I · Interface segregation | D · Dependency inversion |
| --- | --- | --- | --- | --- | --- |
| SYS | Which capabilities belong here or are excluded? | Where can integrations extend the system? | Which guarantees survive a system replacement? | What does each audience need? | Which ports isolate external dependencies? |
| SUB | Who owns each domain decision and its data? | How can domain behavior extend? | Which service guarantees must alternatives preserve? | Which capabilities must peers see? | Do peers depend on published contracts? |
| CMP | Which operation or state does this component own? | Which strategy can vary independently? | Which caller expectations must every implementation meet? | Which operations does each caller need? | Does policy depend on an abstraction or a concrete detail? |

## Boundary comparisons

<!-- Repeat by affected boundary and selected dimension or other applicable
obligation. Checklist IDs use `RC-ARC`, such as: Does [boundary] preserve
[inherited constraint] for [affected consumer] when [capability] changes?
Rules flag the exact declaration. -->

- **Applicable contract** — [Boundary ID, dimension if relevant, decision and contract clause]
- **Required behavior** — [Responsibility, exclusions and inherited invariants with their scope]
- **Interface trace** — [Consumer, required interface ID, unique active provider, public path and contract clause]
- **Permission** — [At the first diverging peers, identify the allowed dependency and separately confirm that the provider publishes this interface.]
- **Observation** — [Declaration and location, evidence of agreement or conflict, unresolved interpretation]
