# Role and Core Prompt Review Rules

This guide defines the normative review rules for SDD Workflow Roles, Command
prompts, on-demand Guides, and workflow entry protocols (`contracts/roles.json`,
`workflows/entry.md`, `workflows/sdd/workflow.yml`, and `templates/commands/`).

## Core Positioning

SDD Workflow is a **software engineering process best practice**, not a security
compliance gatekeeper or adversarial policing system. Every Role boundary and
core prompt exists solely to serve three primary engineering outcomes:

1. **Deterministic delivery**: Clear goals, explicit contracts, and objective
   verification criteria produce predictable, verifiable outcomes.
2. **Orderly continuity across high-frequency iterations**: Agents evolve,
   consolidate, and replace existing structures within established boundaries
   rather than stacking additive patches or accumulating context entropy.
3. **Deterministic landing of architectural constraints**: System boundaries,
   module invariants, and architectural constraints penetrate specifications,
   task graphs, code, and verification rather than stopping at paper approval.

## The Five Review Rules

### Rule 1: Reject Security Theater and Step-by-Step Friction (Flow)

- **Standard**: Reserve human gates strictly for high-leverage human decisions
  (intent ambiguity resolution, cross-boundary architectural trade-offs, and
  final delivery acceptance). Authorized engineering flows should advance
  smoothly without bureaucratic friction.
- **Red flags**: Ceremonial checkpoints created purely for control or policing
  (for example, cryptographic signature rituals for routine workflow progress,
  rejecting clear natural-language confirmation in favor of rigid machine option
  codes, asking humans to re-confirm the same decision repeatedly, or lecturing
  the model with defensive prose over invariants already enforced by the engine).
  Remove them or push mechanical checks silently into deterministic code.

### Rule 2: Orderly Continuity Over Additive Bloat (Anti-Entropy)

- **Standard**: Prompts and Role responsibilities must require understanding
  existing architecture and contracts first—favoring coherent evolution,
  consolidation, and clean retirement over bolted-on additions.
- **Red flags**:
  - *Target-project drift*: Allowing Roles to add parallel mechanisms, duplicate
    abstractions, or compatibility shims without reconciling existing boundaries
    and retiring superseded assets.
  - *Prompt self-bloat*: Retaining warnings about retired task types or legacy
    commands, dual-command fallback prose, or issue-by-issue defensive patches
    inside active prompts. Prune historical residue aggressively.

### Rule 3: Replace Micro-"How" With the Four Core Elements (Reasoning)

- **Standard**: Software engineering is a mature domain; do not micromanage how
  frontier models reason, quote shell arguments, or traverse routine code.
  Structure every Role and core prompt around four high-signal elements:
  1. **Goal**: What core engineering problem and determinism this step guards.
  2. **What**: Which authoritative decisions or artifact states this Role owns.
  3. **What NOT**: True role-separation lines and architectural non-negotiables.
  4. **How to Verify**: Objective, deterministic criteria proving delivery and
     architectural compliance.
- **Red flags**: Step-by-step mechanical recipes, tool-invocation micromanagement,
  or long prose restatements of JSON schemas that constrain model reasoning and
  inflate context cost.

### Rule 4: End-to-End Architectural Constraint Penetration (Landing)

- **Standard**: Architectural boundaries, layering rules, and invariants owned
  by `sdd-architect` must have explicit handoff and verification hooks across
  `sdd-analyst` (specs), `sdd-planner` (task decomposition), `sdd-implementer`
  (code and tests), and `sdd-qa` (independent verification).
- **Red flags**: Treating architecture as an isolated document-approval ritual
  while downstream implementation and QA evaluate only local feature behavior
  and ignore boundary erosion.

### Rule 5: Determinism in Code, Judgment in Roles (Orthogonality)

- **Standard**: Schema validation, state transitions, digest checks, and task
  assignment belong in the Python engine and validation scripts. Role prompts
  carry only responsibilities requiring domain comprehension, architectural
  trade-offs, engineering reasoning, and quality judgment. Each core artifact
  has a single authoritative writer.
- **Red flags**: Duplicating deterministic engine checks as lengthy prompt rules
  (causing token waste and contract drift) or overlapping write ownership across
  Roles.

## Stepwise Review Protocol

When reviewing Roles and core prompts across `core-workflow`, proceed stage by
stage along the actual execution order (`workflows/entry.md` and
`contracts/roles.json`, then Stages 01 through 08 of
`workflows/sdd/workflow.yml`) and report three decision-focused outputs per
stage instead of line-by-line dumps:

1. **Signal-to-noise diagnosis**: Prompt size, actual ownership, and ratio of
   Four-Element signal versus micro-"how", policing friction, and additive
   residue.
2. **Rule violations**: Concrete violations of Rules 1–5 with file references
   and pruning/restructuring recommendations.
3. **Four-Element target skeleton**: Proposed concise `Goal / What / What NOT /
   How to Verify` specification for human alignment before editing contracts or
   templates.
