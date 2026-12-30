# Architecture boundaries and SOLID review

## Current behavior

The [project charter](core-workflow-only.md#delivery-phase-and-cleanup-contract)
records systems, subsystems and components in `.sdd/governance.json`.
The [governance schema](../contracts/governance.schema.json) defines
responsibilities, owned paths and allowed dependencies. Invariants have
an ID, a statement and optional references to checks.

[Boundary validation](../scripts/python/sdd_conditions.py) checks parent
relationships, duplicate path ownership, dependency targets and cycles.
For Python imports it considers permissions on the owner and its ancestors
and includes descendants of an allowed target. This can allow an import
of a subsystem's internal component. It cannot establish that a caller
used a published interface or that a dynamic call respected that interface.

## Proposed extension

Keep one approved charter. Give reviewers a way to distinguish a public
capability from access to its implementation. The remaining sections
describe a proposal. The current schema rejects `exclusions`,
`provided_interfaces` and `required_interfaces` on boundaries and
`boundary_ref`, `scope` and `interface_refs` on invariants.
Do not install the example as a live charter.

## Optional SOLID review questions

| Boundary level | S · Responsibility | O · Extension | L · Substitution | I · Segregation | D · Dependency inversion |
| --- | --- | --- | --- | --- | --- |
| System | Business capabilities and exclusions | Supported integration points | Interchangeable system contracts | Public surfaces by audience | External capabilities and ports |
| Subsystem | Domain and data ownership | Supported domain extensions | Interchangeable service contracts | Capabilities exposed to peers | Dependencies across subsystems |
| Component | Decisions and operations owned | Replaceable strategies | Implementation obligations | Interfaces by caller | Policy dependencies on abstractions |

The rows describe boundary levels. The five SOLID dimensions are optional
review questions. Select any that help explain the impact of a change on
a specific boundary, including none when no design question arises.
Reviewers can use the table directly without generating a matrix or
justifying unused dimensions.

For each selected question, record the contract, rules and findings.

| Part | Question | Authoritative input |
| --- | --- | --- |
| Applicable Contract | Which boundary and interface commitments apply to this change? | Approved boundary, referenced interface contracts and scoped feature or work package |
| Semantic Rules | What must remain true here? | Boundary declarations, applicable invariants and specific contract clauses |
| Logical Rules | Which parts can a static check decide? | Project lint rules linked to those clauses and their explicit coverage limits |
| Review Findings | What did the reviewer observe on this revision? | Located violations, missing coverage and engineering judgments with evidence |

The charter stores stable decisions. Tasks uses those decisions to identify
the responsible boundary and relevant interfaces. Implement follows the
applicable contracts and inherited constraints for assigned work. Neither
role needs to classify tasks by SOLID dimension. All applicable obligations
remain binding regardless of which review questions the reviewer selects.

## What belongs in the charter

Keep `.sdd/governance.json` as the single approved architecture map. Use
one record per boundary in `boundaries[]` and one record per architectural
invariant in `invariants[]`. Preserve the other governance sections.

| Boundary field | Meaning |
| --- | --- |
| `id`, `kind`, `parent_id` | Stable identity and containment. A SYS is a root, a SUB belongs to a SYS and a CMP belongs to a SUB. |
| `responsibility` | The outcome, decisions or state this boundary owns. |
| `exclusions[]` | Explicitly excluded responsibilities that could otherwise be confused with its own. |
| `owned_paths[]` | Project-relative files or directories owned directly. An aggregate may own no files and contain child boundaries. |
| `provided_interfaces[]` | Public commitments owned here. Each has a globally unique `id`, a short `capability` and a `contract_ref`. |
| `required_interfaces[]` | IDs of capabilities consumed directly. Resolve the provider from its declaration. |
| `allowed_dependencies[]` | Peer boundaries this branch may depend on. Permission alone establishes no actual use. |
| `retired` | Existing retirement marker. Active declarations cannot depend on a retired provider. |

Declare an interface once. A project-relative `contract_ref` selects a
versioned artifact and, where appropriate, a stable fragment. Signatures,
payloads, errors and behavioral guarantees stay in the
[interface or feature contract](../docs/reference/agentic-sdd.md#sddgovern-sdd-architect).
Use a separate interface ID for a parent facade when its promise differs
from a child's. Publishing a facade does not publish its implementation.
Represent a third-party dependency through the project's own required
port and its adapter when that architecture exists. Do not invent an
internal subsystem for an external service.

For an invariant, retain `id` and `statement`. Add `boundary_ref` for the
governed boundary, `scope` (`SELF` or `SUBTREE`) and optional `interface_refs[]`
for the interfaces named in the obligation. A child may refine an inherited restriction
within its permitted scope. Conflicts require an architecture decision.
Existing `enforced_by[]` references can identify checks. A reference alone
does not establish execution or complete coverage.

## Example charter fragment

This example assumes the proposed schema extension.
The shop exposes checkout. Its orders subsystem owns order creation. The
order writer needs stock reservation, while the stock subsystem keeps
ledger updates internal. Paths and contract anchors below belong to this
illustrative project.

```json
{
  "boundaries": [
    {
      "id": "SYS-SHOP",
      "kind": "SYS",
      "parent_id": null,
      "responsibility": "Accept customer purchases.",
      "exclusions": ["Settle bank transactions."],
      "owned_paths": ["src/api/"],
      "provided_interfaces": [
        {"id": "IF-CHECKOUT", "capability": "Submit a purchase", "contract_ref": "contracts/shop.md#checkout"}
      ],
      "required_interfaces": ["IF-PLACE-ORDER"],
      "allowed_dependencies": []
    },
    {
      "id": "SUB-ORDERS",
      "kind": "SUB",
      "parent_id": "SYS-SHOP",
      "responsibility": "Own order creation and order state.",
      "exclusions": ["Change the stock ledger."],
      "owned_paths": ["src/orders/api/"],
      "provided_interfaces": [
        {"id": "IF-PLACE-ORDER", "capability": "Place an order", "contract_ref": "contracts/orders.md#place"}
      ],
      "required_interfaces": ["IF-CREATE-ORDER"],
      "allowed_dependencies": ["SUB-STOCK"]
    },
    {
      "id": "CMP-ORDER-WRITER",
      "kind": "CMP",
      "parent_id": "SUB-ORDERS",
      "responsibility": "Persist an order after reservation.",
      "exclusions": ["Choose the stock allocation strategy."],
      "owned_paths": ["src/orders/writer/"],
      "provided_interfaces": [
        {"id": "IF-CREATE-ORDER", "capability": "Create an order record", "contract_ref": "contracts/orders.md#create"}
      ],
      "required_interfaces": ["IF-RESERVE-STOCK"],
      "allowed_dependencies": []
    },
    {
      "id": "SUB-STOCK",
      "kind": "SUB",
      "parent_id": "SYS-SHOP",
      "responsibility": "Own stock availability and reservations.",
      "exclusions": ["Change order state."],
      "owned_paths": ["src/stock/api/"],
      "provided_interfaces": [
        {"id": "IF-RESERVE-STOCK", "capability": "Reserve available stock", "contract_ref": "contracts/stock.md#reserve"}
      ],
      "required_interfaces": ["IF-POST-LEDGER"],
      "allowed_dependencies": []
    },
    {
      "id": "CMP-LEDGER",
      "kind": "CMP",
      "parent_id": "SUB-STOCK",
      "responsibility": "Record stock movements.",
      "exclusions": ["Accept orders."],
      "owned_paths": ["src/stock/ledger/"],
      "provided_interfaces": [
        {"id": "IF-POST-LEDGER", "capability": "Post a movement", "contract_ref": "contracts/stock.md#post"}
      ],
      "required_interfaces": [],
      "allowed_dependencies": []
    }
  ],
  "invariants": [
    {
      "id": "INV-001",
      "boundary_ref": "SUB-ORDERS",
      "scope": "SUBTREE",
      "interface_refs": ["IF-RESERVE-STOCK"],
      "statement": "Orders may reserve stock only through IF-RESERVE-STOCK. Orders must never write the stock ledger directly."
    }
  ]
}
```

## How to resolve a dependency

1. Resolve the consumer's required ID to exactly one active provider.
   The provider owns the interface contract. The consumer owns its use.
2. A parent may use a directly contained child's declared interface.
   For a dependency between branches, find the first pair of peers where
   the paths diverge. Check the consuming peer's `allowed_dependencies`
   and require the interface to be published by the providing peer.
   Treat roots as peers. Other directions need an explicit architecture
   decision before this model can represent them.
3. Apply all relevant invariants. Permission to depend on a subsystem
   grants no access to its private components. A required interface is
   a capability dependency. Source import direction must be checked
   separately against the actual port and adapter design.

In the example the branches diverge at `SUB-ORDERS` and `SUB-STOCK`.
The writer can require `IF-RESERVE-STOCK` because Stock publishes it and
Orders allows that peer. Replacing it with `IF-POST-LEDGER` violates the
public boundary even though the peer permission stays the same.

## Review example

For an illustrative change to `CMP-ORDER-WRITER × D`, the reviewer derives
the following four entries.

| Part | Example |
| --- | --- |
| Applicable Contract | `CMP-ORDER-WRITER`, its parent `SUB-ORDERS`, and `IF-RESERVE-STOCK` in `contracts/stock.md#reserve` |
| Semantic Rules | Inherited `INV-001` requires the reservation port. Ledger access belongs to Stock. |
| Logical Rules | A proposed declaration check would resolve the provider and peer permission. A proposed project import check would reject direct imports of `src/stock/ledger/` from Orders. Dynamic calls remain outside that check. |
| Review Findings | Example violation at `src/orders/writer/create.py:18` importing `stock.ledger`. Report the bypass against `INV-001`. Review unresolved dispatch separately. |

Derive affected boundaries from the authorized work and actual changes,
including affected providers, consumers and inherited constraints. Here
the new import raises a dependency question (D). If the writer also starts
deciding stock allocation, review responsibility (S) as well. A local
variable rename that leaves the boundary unchanged needs no SOLID analysis.

A finding does not amend the charter. A new lint rule must trace to an
existing obligation or await a decision on the proposed constraint.
Missing contract information leaves an open question. Missing automation
leaves a coverage gap. Neither is evidence of compliance.

## Adoption and checks

- Preserve the current empty-boundary case. An empty map supplies no
  architecture to infer. Missing interface fields in an older charter
  mean unspecified, while a declared empty list means none.
- Validate ID uniqueness, kind and parent consistency, unambiguous path
  ownership, resolvable interface and invariant references, contract
  anchors and dependency permissions. Report the exact conflicting IDs.
- A changed contract at the same path requires reassessing the affected
  obligations against its new revision. A changed responsibility, public capability,
  permitted dependency or invariant requires a governance proposal.
- Introduce these declarations through a versioned schema change. Show
  interface, scope and dependency changes in the human proposal summary.
  Keep the prior approved charter in force until ratification. Never infer
  approved access from an existing import.
