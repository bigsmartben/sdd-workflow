# Changelog

## [Unreleased]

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
