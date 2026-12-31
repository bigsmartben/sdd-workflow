## Practice

Use `refactor-template.json` to capture the behavior to preserve, measurable targets, affected paths, migration limits and baseline observations. Trace the callers of each changed interface. Apply SOLID principles where they explain a concrete problem with responsibilities or dependencies.

When authorized to migrate, move callers through the supported interface and check for residual access paths. Compare behavior and every target with the original baseline under equivalent conditions. Require evidence of both preservation and improvement. Keep new business behavior outside the refactor.
