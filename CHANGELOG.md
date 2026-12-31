# Changelog

## [Unreleased]

- Keep original test observations separate from current acceptance. Core compares workspace changes with refactor authorization, checks case references on resume and distinguishes passing cases in failed batches. Imported reports need original input digests for reuse. See the [evidence guide](docs/workflows/evidence.md) (#131).

- Collect native test reports, check case-level evidence reuse and identify affected components with `sdd core collect-evidence`, `verify-evidence` and `impact`. Stage 07 receives Stage 06 evidence after normal execution and resume, combines QA supplements and rejects conflicting results. Use the [evidence guide](docs/workflows/evidence.md) for supported formats and planning updates (#110).

## [0.4.2]

- Define model tiers and reasoning effort for all five Roles. Run `sdd-init` once per Harness to confirm local models and generate native agents for Codex, Antigravity or GitHub Copilot. Re-run it to refresh bindings after upgrades. The shared project Skill uses the confirmed instances and preserves independent QA isolation (#106).

## [0.4.1]

- Require HC-010 evidence that normal interruption releases the session binding and that a binding left behind by an abrupt exit cannot trigger continuation during ordinary chat or session reopening. Verify explicit recovery of the pending request and isolation of other sessions. Retest HC-010 before enabling automatic continuation with older pause-only evidence (#100, #104).

## [0.4.0]

- Align role boundaries across all five logical Roles, retire the `sdd.align` command and `.sdd/memory/domain.md` corpus, and refactor role/command prompts around Goal, What, What NOT, and How to Verify (#98).
- Consolidate internal SDD artifacts onto 100% versioned JSON SSOT contracts (`data_contract_version: 3`, `checkpoint_schema: 4`), merge `asset-ownership.json` into `contracts/roles.json` v2.0 (5 Roles, 9 Commands, 5 Implement Guides), strip security-theater gate attestation layers (`workflow attest`, `--gate-source`, `--role-evidence`), and persist `DEC-###.json`, contract freezes, `acceptance.json` rounds, and scenario exit states atomically in the Workflow Engine (#97, #99).
- Resolve live Codex CLI acceptance friction across Stages 01–08: add read-only `--pre-authorization` / `--authorization` / `--no-persist` support, `scope_snapshot` context forwarding, canonical `["ALL"]` / `SCOPE-###` Gate inheritance, paired `BEFORE_FIX`/`AFTER_FIX` regression evidence validation, and conflicting duplicate `evidence_id` rejection (#101).
- Unify project onboarding around a single Core-managed shared Skill at `.agents/skills/sdd-workflow/SKILL.md` (tracked in `.sdd/core.manifest.json` with fail-closed conflict blocking and `.agents`/`.agents/skills` uninstall protection), retire `adapt_roles.py` and per-CLI Role file generation, converge prompts/contracts/CLI onto logical Role handoff semantics, and upgrade `verify.py` (`HC-001` mode verification; `HC-005`/`HC-006` decoupled from fixed 3-session counts while preserving real QA isolation and continuity checks) (#100, #102).

## [0.3.0]

- Unify the SDD workflow into a single `sdd-workflow` Skill and six native Harness Roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implementer`, `sdd-qa`, `sdd-cleanup`) with typed engineering tasks (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`), on-demand `implement` guides, and retirement of `ShellStep` (#78, #81, #82, #84).
- Add layered verification and acceptance-ready delivery exit guards (#75), plus structured human UAT with pause/resume, deviation repair, and fresh-version re-acceptance (#76).
- Minimize human interaction with three independent mandatory strict-choice gates backed by cryptographic gate attestations and zero human decision gates inside Stages 05–07 (#87, #89).
- Adopt structured versioned JSON data contracts (`contract.json` v2.0, `uat.json` v1.0, `tasks.json` v1.0) with locked atomic field-level updates, by-ID projection reads, and single-read invariants (#88, #90).
- Add 12 vertical domain rule catalogs, cross-domain rule checks, and independent QA coverage admission before freeze (#91, #94).
- Complete Clean Cutover naming unification (`sdd-workflow`, `src/sdd_workflow/`, `sdd.<name>`, `SDD_*`, `CoreManifest`, and `sdd-implementer` replacing retired `sdd-implement`) with anti-regression guard tests (#92, #95).
- Harden Stage 05 planning and admission with domain/cross-domain reverse coverage, authorization boundary enforcement, persisted-truth research gating, QA `TASK_REVIEW` version/digest/source freshness binding, severity consistency, zero-task evidence verification, and structured upstream clarification recovery (#93, #95).

## [0.2.2]

- Bind Deliver to constitution-approved engineering decisions and reject unapproved changes to the recorded baseline during delivery (#70).
- Unify research snapshots and runnable experiment evidence under `tests/research/` and `tests/explore/`, with live verification before evidence reuse (#71). Existing research assets are not automatically moved or deleted.

## [0.2.1]

- Reject reuse of an existing workflow run ID without overwriting its state (#56).
- Recover interrupted workflow checkpoints safely and refresh pending requests when inputs change (#57).
- Continue authorized Refactor remediation in the same run and recheck both baselines before closeout (#58).
- Preserve pre-existing project files that match the Core package during uninstall and upgrade (#59).

## [0.2.0]

- Replace the legacy workflow with five standalone scenarios: Explore,
  Specify, Deliver, Accept, and Refactor. Specify freezes reviewed
  requirements and UAT expectations. Deliver requires a separate human
  authorization and hands off a verified build for human acceptance.
- Add version-bound requirement, decision, evidence, and workflow state
  contracts. The engine validates structured step outcomes and preserves
  pending requests across interruptions.
- Add isolated feasibility experiments in Explore and before-and-after
  baseline checks in Refactor.
- Fix a Windows file-locking race by acquiring the lock before writing.
- The constitution declares an `OFFLINE_ITERATION` (in-place upgrade) or
  `ONLINE_MAINTENANCE` (online compatibility) delivery phase that Specify
  and Tasks apply and Analyze checks. A phase-only amendment no longer
  requires a `constitution-sync` snapshot.
- New opt-in `sdd-cleanup` Skill and read-only `cleanup_check.py` script
  delete wholly retired, tracked content from a clean Git state.
- Add the `accept` scenario workflow (`sdd-wf-accept`) and the `sdd-triage`
  Skill. A batch of human acceptance findings is reproduced, classified
  against the frozen contract and root-caused into `acceptance.md`. After one
  review, Converge and Implement fix contract violations, and verification
  reruns each reproduction. New requirements, clarifications and
  unreproducible findings are handed off without changing the contract.

## [0.1.0]

- Initial standalone baseline: nine SDD Skills, a resumable workflow engine,
  Python-only project scripts, and Harness-neutral onboarding.
