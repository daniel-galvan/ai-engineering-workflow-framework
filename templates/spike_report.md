---
title: Technical Spike Report
version: 0.5.39
status: Pilot
owner: Engineering
last_updated: 2026-12-14
depends_on:
  - ../contracts/claims.md
  - ./work_record.md
---

# Technical Spike Report

Draft `spike_report.candidate.md` beside the finalization packet. Use the Technical Spike publisher to create
`spike_report.md`. Stay within the question and evidence budget. The report does not authorize implementation.

## Metadata

| Field | Value |
| --- | --- |
| Work item | |
| Objective | `execute_spike` / `review_spike` |
| Primary question | |
| Assessment criteria or control domains | Supplied and recovered criteria separated by semicolons / None declared |
| Timebox or evidence budget | |
| Success criterion | |
| Execution profile | `standard` / `deep` |
| Repositories and revisions | |
| Review target | Path or URL / Not applicable |
| Comparison reference | Path or URL / Not applicable |
| Last updated | |

Use `Not applicable` for Review target in `execute_spike` and for Comparison reference in `review_spike`.

For duration-based runs, record the numeric prepared timebox or a bounded numeric evidence count (for example,
`35 minutes; within_budget`), not only a profile name or completion status. The finalizer supplies the prepared numeric
timebox when `run_budget.json` declares one.

Separate multiple assessment criteria or control domains with semicolons in this Metadata field. Commas inside a
criterion or domain name are content and must be preserved.

## Scope and Non-goals

State what was investigated or reviewed and what was intentionally excluded.

## Plain-Language Summary

Explain the result before the detailed evidence. Use as many short sentences as needed to say what was checked, what
the evidence shows, what is still unknown, and what should happen next. Define an acronym or technical term the first
time it appears. Keep exact IDs, revisions, commands, and file paths in the detailed sections; explain their meaning
here in everyday words. Keep labels such as `Workflow result` in Disposition, not in this summary.

## Integration Participants and Boundaries

Record material integration participants or technologies named by supplied context or current evidence. State whether
the path or control evidence is verified, supplied but unverified, or unknown. Use `Not applicable` when none are
material.

| Participant or technology | Role or boundary | Evidence refs | Evidence status or unknown |
| --- | --- | --- | --- |
| | | | |

## Method and Evidence

| Evidence ID | Input ID | Method or source | Observation | Status | Limitation |
| --- | --- | --- | --- | --- | --- |
| | | | | Verified / Inferred / Contradicted / Unknown | |

For required sources, use the review statuses in the shared
[Input Delivery and Consumption Gate](../contracts/workflow_execution.md#input-delivery-and-consumption-gate).
The status examples above apply to other evidence. Describe the review and its finding or access failure in Observation.
Leave Input ID blank for evidence without a corresponding registered input.

For every Evidence ID cited by a decision, assessment, check, finding, option, or recommendation, either include an
exact direct-evidence row below or make this row source-specific: include an exact source locator or command and the
actual source-backed observation. `Current-run artifact`, `analytical artifact`, and `observation retained` are not
traceability.

## Direct Evidence

Keep final report independently usable. Cite direct repository, work-item, document, experiment, or runtime evidence;
use an exact file/line, URL or work-item identifier, runtime artifact, or command. Do not use globs, broad directory
labels, or a search name without the location or command that can be independently checked. Record an exact revision
or version; `current`, `latest`, `HEAD`, and working-tree labels are not sufficient by themselves.
For a new current-run Spike, every external document URL or stable locator in an evidence source must be declared in
`run_inputs.json`; a linked historical document is not current-run evidence by discovery alone. Cite current evidence in
the report. Cite a prior source only when the current user identified and authorized that exact source for this run and
it was used. Do not cite unassigned artifacts from prior runs.
Each Evidence ID must identify one source and one source-backed observation. Give corroborating repository, Jira, Slack,
or runtime sources separate Evidence IDs, then connect those IDs through the relevant claim or finding.

| Evidence ID | Repository or source | Revision or version | File or artifact location | Observation | Status |
| --- | --- | --- | --- | --- | --- |
| | | | | | Verified / Supplied / Inferred / Unknown |

## Decision Context

Use `Confirmed fact`, `Assumption or hypothesis`, `Open decision`, or `Recommended default` in Category. Record one
`Not applicable` row when no additional decision remains. Use `Recommended default` for a proposed choice.

| Category | Statement or branch | Evidence refs | Owner or decision needed | Status |
| --- | --- | --- | --- | --- |
| | | | | |

## Assessment Criteria

Include applicable criteria from both the request and selected governing sources in Metadata. Use one matching row
per criterion or control domain. Group related checks only when their individual outcomes remain clear. Preserve
unknowns and explain unavailable sources. Use one `Not applicable` row only when no criteria apply.

| Criterion or domain | Evidence refs | Assessment | Gap or limitation | Required next evidence or decision |
| --- | --- | --- | --- | --- |
| | | | | |

## Experiments and Checks

| Hypothesis or review criterion | Observable seam | Command or method | Expected discriminating outcomes | Actual result | Disposition impact |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

Use `Not run` when no experiment was necessary and explain why the existing evidence answered the question.
Record at least one exact source-backed Evidence ID in each check. A `CHK-*` label identifies a check but does not
replace its `E-*` evidence reference.

## Findings

Answer each material engineering question from the request and selected sources directly. Cite exact Evidence IDs.
Distinguish verified behavior, recommended defaults and unresolved decisions. For a review, identify the target's
answer or omission and its impact.

## Options and Tradeoffs

Use comma-separated exact Evidence IDs for each option and list every directly supporting ID. Do not use grouped or
range references such as `E-01-E-05`.

| Option | Evidence | Benefits | Costs or risks | When to choose |
| --- | --- | --- | --- | --- |
| | | | | |

## Recommendation

State the answer or best-supported direction, confidence, rationale, and material limitations. Include the exact
Evidence IDs supporting the answer and rationale. `Inconclusive` is valid when the budget was exhausted without enough
evidence.

For proposed changes, identify the minimum viable scope, deferred work and what would justify it. Include a proposed
work breakdown only when the request or governing work item calls for one. Keep it at the level of outcomes and
dependencies. Leave implementation planning to Feature Delivery.

## Reference Comparison

Complete this only after the independent recommendation. For `execute_spike` with no declared comparison reference,
or for `review_spike`, use one `Not applicable` row.

| Reference | Agreement | Difference or omission | Impact on recommendation |
| --- | --- | --- | --- |
| | | | |

## Remaining Unknowns and Follow-up

Include only remaining gaps. In Why it matters, identify the first affected step and whether work can proceed.

| Unknown or follow-up | Why it matters | Owner | Next evidence or decision |
| --- | --- | --- | --- |
| | | | |

## Disposition

Use the exact disposition allowed by the Technical Spike playbook for the selected objective.

| Field | Value |
| --- | --- |
| Workflow result | |
| Question or review conclusion | |
| Budget status | within_budget / exhausted_with_useful_result / exceeded_during_finalization / stopped_by_indispensable_evidence |
| Feature Delivery handoff | Ready to consume / Needs follow-up / Not applicable |

Separate the Spike conclusion from whether planning can start and what must be verified before activation. Identify
the evidence a later Feature Delivery run can consume and the decisions it must still validate.
