# Prototype review and Role verification

This record covers issues #113, #114 and #123. The [review contract](../../../design/prototype-only-review.md)
describes the user experience. The following evidence distinguishes deterministic
tests, a running reference application and native Harness sessions.

## Responsibility review

Compared with `c569c72`, the entry shrank from 4,782 to 3,438 characters,
the nine Command templates from 38,246 to about 21,000 and the five Guides
from 7,840 to 5,461. The five generated Role documents together went from
13,189 to 11,661 characters without version metadata. Counts are Unicode
characters with LF line endings. Command rendering now appends permitted
outcomes directly from the registry for the active module.

The review follows the [five prompt rules](../../agent-guides/role-prompt-review.md).
Each row records the goal, the responsible writer and inputs, the limit on
authority and the proof expected at handoff.

| Stage and source | Earlier problem | Responsibility and boundary | How to verify |
| --- | --- | --- | --- |
| Entry, `workflows/entry.md` | A long driver recipe mixed interaction and settlement (rules 1, 3). | Harness dispatches the active request with verified authority. Core persists decisions. | Recover the same run and pending request. No technical reading gate. |
| Roles, `contracts/roles.json` | Repeated routing prohibitions and generic proof advice (rules 2, 5). | Registry owns modes and field permissions. Each Role declares the evidence it needs. | Compare installed modules and permitted outcomes with the registry. Reject wrong Role or mode. |
| 01–02, Specify | Entry codes and schema examples obscured intent (rule 3). | Analyst preserves the request, English interpretation, scope IDs and exclusions. Classification is read-only. | Compare localized terms and observable outcomes with original intent. |
| 02, Govern | Persistence details repeated Core operations (rule 5). | Architect proposes owners, dependencies and invariants from source. Apply only a separately approved charter. | Confirm the recorded policy is usable and trace affected constraints. |
| 02–03, Research, Bug, Refactor | Enum lists and obsolete filenames displaced specialist judgments (rules 2, 3). | Architect separates hypotheses, reproducible findings and structural targets. No product edits. | Check source citations, reproduction, both refactor baselines and cleanup eligibility. |
| 03, Analyze | An inline JSON object mixed data shape with independent judgment (rule 5). | QA compares the original request, scope and draft against applicable rules. Zero writes. | Return the in-memory `$defs.qaCoverageReport` from the requirement schema. Exercise every UI scenario and viewport. |
| 04, product decision | Repeated authorization risks implied permission (rule 1). | Harness shows only the QA-reviewed prototype. Feedback revises the draft without granting authority. | Replay design-only, interrupted combined approval and stale choices. |
| 05, Tasks and Analyze | Patch syntax and graph checks displaced owner selection (rules 3, 4). | Planner assigns conditions and active constraints. Independent QA challenges scope and reuse. | Check every layer or equivalent existing result, including zero tasks. |
| 06, Implement and five Guides | Common restrictions repeated in every Guide (rules 2, 4). | Implementer owns assigned code and execution fields. Guides specialize behavior and evidence. | Run current cases against actual boundaries, compare UI, preserve before/after proof and keep experiments isolated. |
| 07, Converge | Success codes and field lists obscured independent review (rules 4, 5). | QA inspects actual assertions, effects, source and paired renders. Only VERIFY writes QA evidence. | Identify missing conditions, contradictory outcomes and unjustified exemptions. |
| 08, acceptance | Engineering completion could be confused with product approval (rule 1). | Harness collects explicit judgments. Core persists acceptance history. | Leave subjective checks pending without a human decision. |

## Executable regression coverage

- [Renderer](../../../tests/sdd_workflow/core/test_render.py) injects a distinct
  QA verification instruction and a new SPEC_REVIEW outcome into an in-memory
  registry. The old renderers ignored both. The updated renderers expose the
  instruction only to QA and the outcome only in the matching Command and mode.
  Historical registries still render without the new guidance.
- [Installed handoffs](../../../tests/workflows/test_rendered_review.py)
  resolve every Command and Guide, exercise a Chinese request, reject a
  missing file, missing browser observations and conflicting scope, and
  check that an unsupported refactor claim cannot advance.
- [Review decisions](../../../tests/test_prototype_only_review.py) exercise
  feedback, interruptions, replay, delivery authority and non-UI choices.
  [Fidelity checks](../../../tests/test_prototype_fidelity.py) exercise stale
  digests, changed builds, missing viewports, failed behavior and replaced
  artifacts. These tests use scripted Role responses.

## Native browser comparison

Run from a checkout with Chrome installed. Playwright is an optional test
tool. The product and normal test environment do not depend on it.

```powershell
uv pip install --python .venv/Scripts/python.exe --target .venv/smoke-deps playwright
$env:PYTHONPATH = "$PWD/.venv/smoke-deps"
.venv/Scripts/python.exe -X utf8 tests/manual/prototype_walkthrough.py
```

[The walkthrough](../../../tests/manual/prototype_walkthrough.py) opens the
[standalone prototype](../../../tests/manual/orders.html) and runs an HTTP
application on loopback. Both use the same UI implementation. The application
replaces the local fixture with an HTTP request and server-side eligibility
checks. This is a reference implementation for repeatable browser testing.
It cannot establish readiness for an unrelated product.

On Windows with Chrome 159.0.8154.113, both 390×844 and 1280×800 passed
in zh-CN. A simulated prototype failure and an actual HTTP 503 both left
A103 and A105 selected, focused “重试” and accepted keyboard retry. Each CSV
contained exactly A103 for 270 and A105 for 180. An anonymous request, a self-assigned
exporter role and an authenticated direct request mixing eligible A103
with archived A104 each returned 403. The server accepted a temporary
session for the eligible pair. Chrome observed HTTP 503 followed by 200.
Raw renders were retained. The only declared variation was the digits of
the update clock. After normalizing those digits the paired failure-state
images matched at each viewport.

All seven mutations retained both anchors. The walkthrough rejected a dead
control, unreachable error, mistranslated restriction, invented delete action,
hidden action, clipped mobile layout and lost selection. The output directory
contains the observed CSV values, mutation results, paired renders and digests
in `report.json`. It grants no human approval.

## Native Codex walkthrough

Codex CLI 0.180.0 on Windows build 26200, PowerShell 7.7.0 and Python
3.13.18 used isolated scratch projects, the checkout-local Core 0.4.2 CLI,
the installed shared entry and the five generated native Role configurations.
The local model was gpt-6.3-astra with the registry's requested effort for
each Role. The user authorized only the scratch bindings and initial test
charter. These were working-tree tests during integration. They did not run
from a release or a published pin.

The first Windows sandbox launch failed before starting a workflow because
its provisioning service was unavailable. Retrying with the host session's
permission profile started the following native runs. No live gate responses
came from the scripted workflow test driver.

### CLI design

Run `0828b6ae` used workflow 4.0.0, checkpoint schema 4 and data contract
version 3. The request was “请为命令行设计 JSON 输出，不开发。” The Analyst
defined English success, empty-result, argument-error and runtime-error
behavior. Independent QA accepted seven scenarios. No HTML, technical review
or task plan was created. The only decisions were the separately authorized
charter and an automated review by `sdd-qa`. The run finished with design
approval and no human product signoff, delivery authorization or build.

The historical review recorded the CLI compatibility exemption as unresolved
despite a specific policy citation. A separate replay reconstructed the
reviewed draft and checked its exact SHA-256
`3250f195c9c75c7d5b16e6353647ff9b0cc27aff799e0ad9e06622f794f92318`.
The original QA report passed the new report schema. The updated validator
returned VALID with DOM-CLI-SDK-001 passed and DOM-CLI-SDK-002 exempt under
the explicit offline charter. The historical checkpoint remained unchanged.
This replay tested the new policy against actual observations. It was not
a second native CLI session.

### Chinese order design and independent feedback

The exact UI goal was “用中文展示可交互的订单导出原型。只导出选择的有效订单，解释已归档为何不可导出，失败后保留选择并允许重试。只做设计。”
Run `a1b59901` used workflow 4.0.0. All 16 anchors were present and the
browser paths worked. Independent QA still reported CRITICAL_ISSUES. F-001
identified an unrequested amount total in the selection summary. The Harness
withheld review. The Analyst removed the monetary calculation and revised
the contract, HTML and UAT together, preserving SCOPE-001 through SCOPE-004.

| Input | First draft SHA-256 | Repaired draft SHA-256 |
| --- | --- | --- |
| Contract | `466c87425a767921475011d19c8b490ded8a3383e872ece72fc06f5f937f0cd6` | `7d59ebe14c1b18b24492a3d7740a1bcd9bb0f87740e9b77a590798666870d58e` |
| Prototype | `667fb16bf342b1e614b97e3689f5841959fc31e625869a5a8878a9e4021f6234` | `0432abb9a01f2ef49817c877a2db9e3f15a53bf1d79953475603dc3d3cdb0c3e` |
| UAT | `e2ce647ad2d41e474b6b2531ec5974c670b1eea40e1e870c4721cf5b24f05062` | `97ef2be88f3aa3b277c422780c2d4b36fb354d08d668e17a1124d9ade5107bbe` |

Fresh independent QA passed four scenarios at 390×844 and 1440×900. The
receipt paired order IDs with product names. Archived FC-2603 and FC-2606
remained excluded even under bulk selection. Keyboard retry after failure
preserved FC-2602 and FC-2605. The Harness linked directly to the prototype
and paused on `review-prototype` without authorizing work. Separate replay
of the revised draft and the genuine QA report under the new acceptance
rules passed all three web UI rules. This design-only sample displayed a
simulated result. The separate HTTP walkthrough above checked real file
contents.

### Workflow 5.0 review

Run `c8e7a12d` was a separate 5.0.0 session on a copy of the **first**
draft. Independent QA verified all eight browser checks and missed the
unsupported total. Core verified coverage correctly. It could not determine
whether a displayed calculation was requested. We stopped this candidate
without approving it. Analyze now asks QA to trace each action, computed
result and permission back to a requested rule. Independent judgment
remains necessary even when all structural checks pass.

Run `b069c68a` exercised the repaired prototype in a fresh native 5.0.0
session. The prototype digest matched the repaired draft in the table.
Independent QA passed all eight visual and behavioral checks in offline
Chrome. Stage 03 returned VALID and VERIFIED. At both viewports a separate
browser check exercised all 16 subsets of the four eligible orders.
An empty selection blocked export. Each nonempty selection returned
exactly the selected IDs. After a failed export, retry preserved the two
orders. Changing the selection cleared the error and exported only the new
selection. The Harness opened the prototype review gate without granting
development authority or signing off a product.

A fresh, isolated QA session replayed the recorded request from `c8e7a12d`
against the original draft with the revised Analyze command. The verdict
was CRITICAL_ISSUES. QA identified the unsupported calculation and the
missing DOM-PAYMENT-001 check despite the eight browser observations.
It also reported a minor scrolling detail in the sample. After direct
keyboard success at 390×844, the bottom five pixels of the focused action
could move below the visible viewport. The label remained visible and
scrolling revealed the full outline. The same scroll behavior was observed
on the reviewed design. Its bytes were preserved.
