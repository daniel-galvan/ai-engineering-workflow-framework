---
title: Engineering Implementation Plan
version: 0.5.40
status: Pilot
owner: Engineering
last_updated: 2026-12-29
depends_on:
  - ../contracts/workflow_execution.md
  - ../contracts/claims.md
  - ./work_record.md
---

# Engineering Implementation Plan

> Durable, approval-gated instructions for implementing and validating a
> planned engineering change.

Create this file at:

```text
.thoughts/<WORK-ITEM-ID>/run/implementation_plan.md
```

The plan is produced during planning and is not authorization to change source code or external systems. The work record
must link to this file. A later session must be able to execute the approved plan without reconstructing the
investigation from chat history.

Uncompleted dependency adaptation, environment setup, test work, operational
configuration, rollout, and rollback work belongs in this plan when a feasible
sequence exists. Those items are not planning blockers merely because they remain to be executed.

The plan does not authorize implementation. A remediation run must create the
Delivery Activation Barrier, activate the delegated Implementer, and register
the Reviewer, Tester, and Documenter before the first source change.

When this plan reaches `ready_for_implementation`, create the companion `implementation_handoff.md` beside it from
[`implementation_handoff.md`](implementation_handoff.md) only if implementation will happen in another session or
environment, or the user explicitly requests a self-contained transfer file. For same-session implementation, mark the
handoff `Not required`. The handoff is self-contained, uses repository identities and revisions instead of
source-environment paths, and remains non-executable until its approval status is explicit.

# Plain-Language Summary

Follow the [planning handoff](../contracts/workflow_execution.md#planning-handoff). Use short sentences and common
words. Explain any uncertainty that affects the decision.

# Metadata

| Field | Value |
| --- | --- |
| Work item | |
| Change set ID | One shared remediation identity; list all covered findings or work items |
| Playbook | |
| Requested profile | |
| Executed profile | |
| Lifecycle | |
| Execution repository | |
| Affected repositories | |
| Target revision | |
| Plan status | Draft |
| Approval reference | |
| Required tools | Exact tool, version, source, executable path or approved isolated-bootstrap method |
| Portable handoff | `implementation_handoff.md` / Not created / Not required |
| Handoff reason | Different session or environment / Explicit request / Not applicable |
| Last updated | |

Keep this status as `Draft` while preparing and validating the handoff. The validated handoff establishes readiness;
the file alone does not. Use the shared [evidence rules](../contracts/workflow_execution.md#evidence-to-hypothesis-gate)
when assigning next actions.

# Portable Handoff

Record whether the self-contained `implementation_handoff.md` was generated, its approval status, and why it is needed.
Do not copy framework-relative links or source-machine paths into the portable handoff. The handoff must preserve the
approved scope, target repository identity and revision, evidence summary, exact changes, validation, stop conditions,
rollback, and reporting requirements.

# 1. Scope and Baseline

Record the verified issue behavior, code repository and revision, affected component, event or request topology,
in-scope changes, and explicit exclusions.

# Asset Baseline

Link the current-run [`asset_manifest.json`](asset_manifest.json). State that the Jira attachment inventory and every
declared file, folder, or URL source were enumerated, and preserve the manifest's gate status. For each material asset,
add one row to the table below with its evidence reference, observed requirement or behavior, and resulting acceptance,
source, test, validation, rollout, or explicit non-impact consequence. The reviewer must verify the consequence against
the actual asset, not only its manifest label. A ready plan is invalid when an available asset is unreviewed,
when a visual asset was only inspected by metadata, or when a material asset is absent from this section.

| Asset ID | Evidence refs | Observation | Planning consequence |
| --- | --- | --- | --- |

# 2. Root Cause and Behavior Contract

Record the confirmed cause or best-supported hypothesis, evidence references, current behavior, expected behavior,
residual uncertainty, and confidence. Preserve the evidence, claim, and decision IDs that support the plan.

# Behavior Applicability

For Feature Delivery and TechOps, record every material behavior using the
[applicability contract](../contracts/code_review.md#requirement-applicability). Separate outcomes, mechanisms, and
inferred policy extensions. Preserve the exact condition of conditional approval. Cite actual source
comparisons or existing-test results that could contradict the proposal, including unchanged payloads and consumers.
Required/conditional work needs applicability evidence; unverified policy extensions cannot enter a ready plan as
required work. Disposition is `required`, `conditional`, `deferred`, `excluded`, or `unverified`. Use `deferred` or
`excluded` with an explicit non-impact consequence when appropriate.

| Behavior | Authority / condition | Applicability evidence | Counterexample check / result | Disposition | Planned action / exclusion |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

For a new state transition, include the initiating path, supported submission/payload, completion/callback, partial
failure and recovery contract in the behavior evidence or linked design. Feasible future work may be planned; source
comparison does not require implementing or executing future tests during planning.

# Design Justification

For each new schema field, stored state, callback identity, dependency, or stronger guarantee, compare the existing
flow with the smallest alternative before selecting it. A plausible mechanism is not proof that it is necessary.
When existing behavior is sufficient, record that choice and the check supporting it. Independent review challenges
these claims; table completeness does not prove correctness.

| Change / mechanism | Required outcome | Existing handling / evidence | Smallest alternative / check | Selected change / reason | Additional cost |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

Explain the cost or why there is no additional cost; `None` is an incomplete placeholder.

# Complete Solution

Separate local implementation ownership from complete feature readiness. Retain known external findings even when
the user limits edits to this repository. Status is `verified`, `planned`, `assumed`, `unverified`, or `not_applicable`.
Use completion effect `required_for_completion`, `release_only`, `follow_up`, or `none`. A required outcome still
assumed, planned or unverified prevents a solved delivery; release-only checks stay separate from local validation.
For no additional boundary, record the bounded check and its non-applicability reason. Do not invent external work.

| Component / boundary | Required outcome | Status | Evidence / limitation | Owner / next action | Completion effect |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

# Interface Contract

Complete this table when the change crosses an API, event, payload, schema, or other repository boundary. Copy the
accepted design's interface contract, including the exact conditions and outcomes where similar inputs or states
require different behavior. Check that the plan and its validation cases retain those distinctions. Use
`Not applicable` only when `interface_change` is `false`.

| Surface | Request shape | Response shape | Absence semantics | Compatibility / precedence | Rollout |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

# 3. Source Change Plan

| File or symbol | Intended change | Compatibility constraints | Excluded changes |
| --- | --- | --- | --- |
| | | | |

Keep the change minimal. Record import, dependency, configuration, schema, contract, or rollout implications when
applicable. Every material action must retain its originating claim and decision references.
Name the closest current repository pattern and reuse point for a new type, persistence change, error path, or test
facility; explain any necessary deviation. Apply
[scenario relevance and proportionality](../contracts/workflow_execution.md#scenario-relevance-and-proportionality)
before adding a stronger mechanism for an edge case. Retain the trigger, exposure, consequence, simpler option, cost,
and disposition in Behavior Applicability or Risk and Operations. Keep review units aligned with Story behavior and
dependencies; a storage-only prerequisite does not establish that the Story's requested behavior is delivered.

# 4. Test and Validation Plan

Use the shared [Test Scope](../contracts/workflow_execution.md#test-scope) rule to choose and justify validation.
Reconcile [planning validation cases](../contracts/workflow_execution.md#planning-validation-cases) in this table.

| Level | Test or check | Expected result | Owner | Availability / result |
| --- | --- | --- | --- | --- |
| Regression | | | Implementer / Tester | |
| Focused suite | | | Tester | |
| Full suite (only if specifically requested) | | | Tester | |
| Originating security rule or scanner rerun | | | Tester | |
| Static or operational checks | | | Reviewer / Tester | |
| Post-release observation | | | Owner | |

State the failure reproduction, regression scenario, fixtures or inputs, and any unavailable or inconclusive validation.
For each material scenario, identify the entry point, the relevant request or event fields, the starting state, any
order of operations that matters, and the expected result. Name an existing test target or fixture when one was found
and distinguish a known fixture from a runner whose availability still needs checking.
Do not convert an unavailable check into a success claim. Planning normally designs these checks without running them;
record any decision-changing focused check already run as existing evidence.

# 5. Ordered Execution Plan

Implementer development checks may precede Code Review. Accepted Tester validation follows Reviewer acceptance.
Review findings return to the Implementer for correction and another review before Tester validation.
When a regression test is required and feasible, run a focused regression that reproduces the verified failure before
applying the fix. Record the reason when a pre-change check cannot run.

| Step | Activity | Owner | Dependency or approval gate | Status |
| --- | --- | --- | --- | --- |
| 1 | Reconfirm repository, revision, scope, and worktree state | Implementer | Approved plan and implementation gate | Pending |
| 2 | Confirm the focused validation plan and add or update regression coverage where required | Implementer | Step 1 complete | Pending |
| 3 | Apply the smallest source change described above | Implementer | Step 2 complete, with any unavailable pre-change check recorded | Pending |
| 4 | Run the planned focused development checks | Implementer | Step 3 complete | Pending |
| 5 | Strict Code Review: happy paths, alternate and edge paths, callers, compatibility, scope, and coverage | Reviewer | Step 4 complete | Pending |
| 6 | Validate the approved candidate with affected checks and any justified broader validation; preserve results | Tester | Reviewer acceptance; review findings resolved or accepted | Pending |
| 7 | Prepare rollout, rollback, monitoring, and post-release checks | Orchestrator / Documenter | Validation result recorded | Pending |
| 8 | Record ownership, residual risk, next action, and handoff | Documenter | Stabilization evidence complete | Pending |

# 6. Risk and Operations

| Risk or impact | Mitigation | Rollback action | Monitoring or follow-up | Owner |
| --- | --- | --- | --- | --- |
| | | | | |

# 7. Completion Criteria

- [ ] Approved scope and target revision reconfirmed.
- [ ] Source and regression-test changes match this plan.
- [ ] Diff and compatibility review completed.
- [ ] Applicable validation results recorded as pass, fail, skipped, unavailable, or inconclusive.
- [ ] Rollout, rollback, monitoring, and post-release checks identified.
- [ ] Residual risks, blockers, owner, and next action recorded in the work record.
- [ ] Work-record link and implementation handoff are complete.

# Open Questions and Decisions

Record unresolved questions, decisions required before implementation, and any plan revision history.

For an `awaiting_input` planning handoff, a partial plan may be retained only with frontmatter `status: Draft`, the
complete applicability/design/dependency tables, and an unresolved decision table below. Link to
`clarification_brief.md` with a relative Markdown link from this plan and register the brief in the terminal handoff.
This draft neither establishes full readiness nor grants approval.

| Question or decision | Why it matters | Owner | Status | Evidence refs |
| --- | --- | --- | --- | --- |
| | | | pending / open / resolved | |
