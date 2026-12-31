## Practice

Use `analyze-implementation-template.md` to compare each assigned behavior with its engineering contract, task and applicable standards. Follow actual calls, imports, configuration and indirect providers from the entry point through normal, alternate and error paths. Identify the trigger, observed effects and any forbidden side effects.

Check whether each caller reaches its provider through a permitted dependency and a published interface. Trace changed behavior back to its assignment. Identify bypasses, unauthorized changes and obsolete paths that remain reachable.

Compare the conditions and effects asserted in tests with the required behavior. Cite source locations and distinguish what inspection establishes from what needs execution or independent QA. Flag unresolved dynamic dispatch, configuration variants and uncovered paths.
