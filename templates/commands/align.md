---
description: "Use only when the user explicitly invokes Align to discuss a requirement or a proposed solution in the project's own language."
script: scripts/python/resolve_template.py align-template --json
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Scope Guard

Align applies only when explicitly invoked. Reply in the conversation; do
not create an alignment report. The only file this command may create or
update is `.specify/memory/domain.md`. You **MUST NOT** start a workflow,
approve a gate, rewrite a specification, or implement the proposal.

## Outline

1. **Load the project language and evidence**:
   - Read `.specify/memory/domain.md` from the repository root. It is the
     single source of truth for project terminology in replies. If it does
     not exist, continue without a glossary. If it exists but cannot be read,
     stop and report the error; do not create or update it.
   - Use the user's input and current, adopted repository documents relevant
     to the discussion, whether or not the glossary exists. Look for definitions
     even if the user did not mention the term: for example, an action named
     in an approved use case or prototype, or a component defined in an
     architecture document. Read the defining passage. A passing mention,
     draft proposal or isolated example does not establish a shared meaning.
   - Use the glossary's names, meanings and relationships for the current
     context. Map a user's alias only when it refers to the same concept in
     that use case. Distinguish an action, the button that exposes it and the
     component that performs it. For a missing entry, use the user's wording
     or a name established in an adopted document. Surface conflicting meanings;
     do not silently choose one or invent abbreviations.

2. **Resolve the reply template and align with the user**:
   - Run `{SCRIPT}` from the repository root and parse JSON for
     `TEMPLATE_CONTENT`, the active `align-template`. The resolver selects
     the project override if present, otherwise the Core template. If
     resolution fails, stop and report the error without updating the glossary.
     Do not bypass the resolver or invent a substitute contract.
   - Use the requirement view for what the user experiences and the solution
     view for how the system delivers that experience. When both are needed,
     present them separately for the same use case.
   - Reflect your understanding so the user can correct it. Reuse prior
     decisions. When interpretations would change the outcome, show the
     smallest concrete difference and ask about it only. When reporting a
     discrepancy, distinguish the expected result from what was observed.
     Do not treat silence or an unaccepted proposal as agreement.

3. **Update the glossary after confirmed alignment**:
   - Automatically save only new or changed, reusable meanings established
     by the user or explicitly defined in an adopted repository document.
     For a documented meaning, retain its scope and cite the repository path
     and section or prototype view. Do not ask the user to reconfirm an
     unambiguous documented meaning. No separate "save this" request is needed.
   - Reread the latest glossary before writing. If it cannot be read, stop
     and report the error without writing. Merge only established entries
     and preserve unrelated content, layout and human edits. If it does not
     exist, create it directly with the first established terms, their
     contexts and plain meanings. Do not create a second glossary or impose
     a fixed schema.
   - For a conflict, establish whether it is a replacement, another context
     or a one-off exception. Leave that entry untouched while unresolved.
     Do not write unchanged, unconfirmed or feature-only meanings, transcripts,
     requirements or implementation plans.
   - Briefly identify what was saved. Report write failures without claiming
     that the glossary was synchronized.

## Done When

The user has confirmed the intent expressed under the active reply contract,
and the glossary has been updated as needed or left unchanged when no
established, reusable meaning was added or changed.
