## Input

Use agreed capabilities, exclusions, constraints, accepted decisions and boundary evidence.

- **First model** — Identify confirmed responsibilities.
- **Revision** — Cite the current model and version. Flag a missing baseline or disputed owner that could change the proposal.

## What

Assign each capability and business decision to one accountable system (`SYS`), subsystem (`SUB`) or component (`CMP`). Define responsibilities, exclusions, parent relationships, permitted dependency directions and which guarantees descendants inherit.

Select only views that resolve a material question. Use logical for ownership, physical for trust and isolation, engineering for dependency direction, data for authority, runtime for interruptions and evolution for compatibility. Use the same IDs across views.

## Output

Use `governance-template.json` for the shared record.

- **Model** — Put stable IDs, responsibilities, exclusions, hierarchy and permitted dependencies in `boundaries`. Put guarantees in `invariants`. For a scoped guarantee, set `boundary_ref` and choose `SELF` or `SUBTREE`.
- **Proposal text outside the JSON** — Explain the change and the selected views. For each affected ID, compare current and proposed responsibilities or guarantees. Explain the consumer impact. If adding a boundary, show why existing ones are insufficient.
- **Optional decision** — Attach `decision-template.md` for a consequential choice.

## Constraints

Keep views conceptual. Reference existing interfaces and contracts by identity. Leave technology, detailed interfaces, storage schemas, algorithms and implementation to engineering. Preserve policy and verified asset mappings. Flag unknown paths or contracts without inventing references. Respect the schema and return read-only proposals inline.

## How to Verify

Trace each agreed capability to its owner. Check exclusions for gaps or overlaps. Contrast a permitted dependency with a prohibited crossing where relevant. For inherited guarantees, check one affected descendant under normal and failure conditions across the selected views. Cite the model version, structural checks, results and limits. Flag assumptions and pending user decisions.
