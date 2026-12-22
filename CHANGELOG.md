# Changelog

## [Unreleased]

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
