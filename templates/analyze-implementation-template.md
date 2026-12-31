## Source comparisons

<!-- Follow actual calls and configuration, including indirect providers and
alternate paths. Checklist IDs use `RC-IMP`, such as: Does [alternate path]
preserve [consumer guarantee] under [failure condition] without bypassing
[boundary]? Rules flag the exact symbol, import or setting. -->

| Task and obligation | Expected behavior | Source evidence | Observed effect | Result |
| --- | --- | --- | --- | --- |
| [Task ID, contract clause and invariant] | [Trigger, required outcome and forbidden effects] | [Entry point, call chain and path with line or symbol] | [Branch, state change or error path] | [Agreement, deviation or unknown] |

- **Boundary trace** — [Actual caller, imported or configured provider, public interface and permitted dependency. Identify any bypass.]
- **Reverse trace** — [Tie each changed behavior to an assignment. Identify unassigned effects and surviving obsolete paths.]
- **Proof limits** — [Separate conclusions supported by source from behavior requiring execution or independent QA.]
