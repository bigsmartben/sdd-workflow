# Changelog

## [Unreleased]

- The constitution declares an `OFFLINE_ITERATION` (in-place upgrade) or
  `ONLINE_MAINTENANCE` (online compatibility) delivery phase that Specify,
  Clarify, Tasks, Analyze and Converge apply. Phase changes and other
  policy-only amendments no longer require a `constitution-sync` snapshot.
- New opt-in `sdd-cleanup` Skill and read-only `cleanup_check.py` script
  delete wholly retired, tracked content from a clean Git state.

## [0.1.0]

- Initial standalone baseline: nine SDD Skills, a resumable workflow engine,
  Python-only project scripts, and Harness-neutral onboarding.
