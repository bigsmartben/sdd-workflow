# Adopt Core in an existing project

[Install the global Skill](../installation.md) and run `sdd-init` in the
existing checkout. It reads existing `AGENTS.md` and project instructions
first, preserves unrelated content while merging missing SDD governance and
index entries, and asks before replacing conflicting guidance; do not
overwrite an existing constitution or customized template without reviewing
it. If Core is already installed, follow the [upgrade guide](../upgrade.md)
before changing its pin.

Use `sdd-workflow` (which routes governance proposals to `sdd-architect` via
`sdd.govern`) to derive established conventions and system boundaries into
`.sdd/governance.json` from source code and executable engineering
configurations (meeting its brownfield source-code inspection coverage gate
rather than trusting prose docs), then specify one upcoming change rather than
reconstructing a full product spec. Implement it within the existing
architecture and preserve regression evidence linked to the feature's
`acceptance.json` and `evidence/` records.
