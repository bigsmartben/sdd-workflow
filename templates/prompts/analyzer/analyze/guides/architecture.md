## Practice

Use the 3×5 SOLID matrix in `analyze-architecture-template.md` for affected systems (`SYS`), subsystems (`SUB`) and components (`CMP`).

For single responsibility (S), identify which decisions and state each boundary owns. For open/closed (O), locate the intended extension point and the behavior it protects. For Liskov substitution (L), check which guarantees a replacement must preserve for callers.

For interface segregation (I), compare what each consumer needs with the operations it must depend on. For dependency inversion (D), trace whether policy relies on a published abstraction or a concrete detail.

Compare blueprint responsibilities, exclusions, inherited invariants and governance obligations with engineering contracts. Trace each required interface from the consumer to a unique active provider, public path and contract clause. At the first diverging peers in the hierarchy, confirm the permitted dependency and separately verify that the provider publishes the interface.

Cite the boundary ID and exact conflicting declarations. Distinguish an ambiguous model from an incorrect engineering declaration or a private dependency in source. Direct each correction to its owner.
