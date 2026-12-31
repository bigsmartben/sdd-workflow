## Input

Identify the requested design or authorized change, its scope, completion criteria and source revision. Use the agreed requirements, applicable prototype, architecture blueprint, repository policy, engineering contracts and relevant test or check specifications.

For DevOps changes, establish the target environments, delivery phase, compatibility baseline, release policy, health signals and recovery objectives that apply.

## What

Investigate uncertainties, diagnose faults and choose a concrete solution within the approved boundaries. Define affected interfaces and failure behavior. When implementation is in scope, change the owning modules, add supporting tests, inspect the results, correct defects and rerun affected checks. Keep this work together unless the requested outcome is itself a separate investigation, test suite, experiment or demo.

For infrastructure, make provisioning repeatable. In CI/CD, connect existing checks to the build and promotion of the same artifact. For operations, implement the agreed health checks, alerts, stop conditions and recovery procedures.

## Output

Use `implement-template.md` for the applicable design and engineering contracts. Record important choices with the solution and optionally attach `decision-template.md` for a consequential one.

For implementation, deliver the native source, scripts, configuration and supporting tests in place, including the applicable DevOps assets. Identify changed paths, self-check results, raw evidence and unresolved gaps.

## Constraints

Preserve business behavior outside the authorized change. Keep credentials out of assets and logs. Releases, live changes and destructive cleanup need their own authorization.

## How to Verify

Trace the proposed guarantees through affected callers under normal and failure conditions. For executed changes, exercise real dependencies and compare required and preserved behavior on the identified build. Retain failed results. Label dry runs and state which effects remain unverified.

Check the infrastructure change set for unintended replacement or deletion and repeat provisioning with unchanged inputs in an authorized environment. Trace the CI/CD artifact to its source revision and demonstrate that failed checks block promotion. Exercise applicable operational signals and show containment and recovery against the stated objective.
