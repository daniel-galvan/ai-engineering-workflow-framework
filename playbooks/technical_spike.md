---
title: Technical Spike Playbook
version: 0.5.39
status: Pilot
maturity: exercising
supported_lifecycles: planning
exercise_scope: standard + planning; deep + planning
default_timebox_minutes: 35
default_success_criterion: "Report verified evidence, unknowns, options, and a recommendation or unresolved decision."
exercise_status_standard_planning: exercised
exercise_status_deep_planning: pending
exercise_status_standard_remediation: unsupported
exercise_status_deep_remediation: unsupported
validation_summary: tiered Jira retrieval contract-tested; live rerun pending
owner: Engineering
last_updated: 2026-12-14
depends_on:
  - ../contracts/workflow_execution.md
  - ../contracts/claims.md
  - ../integrations/jira.md
  - ../frameworks/investigation.md
  - ../strategies/collaborative.md
  - ../skills/work_item_context.md
  - ../templates/work_record.md
  - ../templates/spike_report.md
  - ../templates/technical_spike_run_prompt.md
  - ../examples/technical_spike.md
---

# Technical Spike Playbook

> Answer or assess one bounded technical question with explicit evidence, experiments, options, and uncertainty.

## Use When

Use this playbook when the primary goal is learning needed for a later decision: feasibility, current behavior, an
integration boundary, a technology choice, an operational unknown, or review of an existing Spike report.

Do not use it to create an implementation plan, design and deliver an already-defined feature, remediate a production
failure, or investigate a known security finding. A request for an implementation plan belongs to Feature Delivery;
an existing Spike remains supporting evidence and does not become the source of truth or imply implementation readiness.

## Defaults and Objectives

- Execution profile: `standard`
- Lifecycle: `planning`
- Mode: `investigation`
- Requested outcome: `technical_answer`
- Objective: `execute_spike`
- Default timebox: `35` minutes end-to-end. The runner records the actual start timestamp and uses this value when no
  run-specific override is supplied.
- Baseline success criterion: Report verified evidence, unknowns, options, and a recommendation or unresolved decision.
  A run-specific criterion may override this when the question needs one.

Supported objectives:

- `execute_spike`: investigate one question within the declared timebox or evidence budget. Record Playbook Selection
  `Primary goal` exactly as `Execute technical spike`.
- `review_spike`: assess an existing Spike's question, method, evidence, conclusions, and remaining unknowns. Record
  Playbook Selection `Primary goal` exactly as `Review technical spike`.

This playbook is planning-only. It never enters remediation, never changes production source or external systems, and
never creates `implementation_plan.md`. A later Feature Delivery run decides whether accepted Spike evidence is
sufficient for implementation planning.

Use [`templates/technical_spike_run_prompt.md`](../templates/technical_spike_run_prompt.md) for every run. The shared
contract and selected playbook own lifecycle, worker activation, recovery, fan-in, and handoff behavior.

## Worker Graph

Follow the shared [initialization rules](../contracts/workflow_execution.md#coordinator-and-worker-initialization).
Activate one final Documenter after analytical fan-in. When `RECOVER` preparation returns `resume_at: documenter`,
reuse the verified analytical results and resume at handoff. Run the normal audit and release checks.
For a same-run continuation, pass the recorded primary question and input manifest. Preserve the original
objective, requested outcome, and success criterion with their recorded provenance.

| Worker | Role | Skills | Tools | Activation / dependency |
| --- | --- | --- | --- | --- |
| `spike-context` | `current_state_investigator` | `work_item_context`, `repository_exploration`, `architecture_mapping` | `work_item_read`, `repository_read`, `repository_search`, `history_read`, `artifact_write` | Required; after Coordinator initialization |
| `spike-investigation` | `solution_architect` | `architecture_mapping`, `dependency_mapping` | `repository_read`, `repository_search`, `history_read`, `dependency_inspect`, `build_run`, `test_run`, `runtime_observe`, `artifact_write` | Required for `execute_spike`; after `spike-context` |
| `spike-assessment` | `reviewer` | `architecture_mapping`, `operational_readiness` | `repository_read`, `repository_search`, `diff_review`, `build_run`, `test_run`, `runtime_observe`, `artifact_write` | Required for `review_spike`; after `spike-context` |
| `repository-integration` | `repository_integrator` | `destination_integration`, `architecture_mapping`, `operational_readiness` | `repository_read`, `repository_search`, `history_read`, `dependency_inspect`, `build_run`, `test_run`, `runtime_observe`, `artifact_write` | Deep only; after `spike-context` |
| `spike-review` | `reviewer` | `architecture_mapping`, `operational_readiness` | `repository_read`, `diff_review`, `artifact_write` | Deep `execute_spike` only; after analytical fan-in |
| `handoff` | `documenter` | `work_record_maintenance` | `work_record_read`, `work_record_write`, `artifact_write` | Required once after applicable fan-in |

Required worker sets:

- `standard + execute_spike`: `spike-context`, `spike-investigation`, and final `handoff`.
- `deep + execute_spike`: standard workers plus `repository-integration` and independent `spike-review`.
- `standard + review_spike`: `spike-context`, `spike-assessment`, and final `handoff`.
- `deep + review_spike`: standard review workers plus `repository-integration`.

For Deep runs, start the objective's analytical worker and `repository-integration` in parallel after `spike-context`.
Each owns a distinct question and repeats upstream discovery only for a recorded discrepancy.

## Stages

### Stage 0 — Initialize

Create or recover:

```text
<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/work_record.md
```

Prompt-completeness gate: before any manifest, repository, or Jira work, validate that the prompt contains a populated
primary question. Use this playbook's default timebox and baseline success criterion unless the prompt supplies an
override. Missing or placeholder run-specific values stop the run with a focused request; do not create temporary
inputs or begin discovery. Record the objective, one primary question, the resolved timebox, and the resolved success
criterion.
The runner represents the bounded evidence budget through the captured `--started-at` plus the playbook default or
run-specific `--timebox-minutes`; it must never invent an open-ended investigation. Record evidence sources, execution
repository, constraints, non-goals, and the resolved success criterion.

Before worker activation, classify the decision context as confirmed facts, assumptions or hypotheses, open decisions,
and recommended defaults. Discoverable facts belong to the workers; ask the user only for a material business, scope,
ownership, or incompatible-alternatives decision that bounded discovery cannot resolve. If no decision remains, record
`Not applicable` in the report.

### Stage 1 — Frame the Spike

Recover the Jira item and only the hierarchy, links, documents, or repository context needed to interpret the question.
Apply the [Jira Integration](../integrations/jira.md) when Jira is supplied. Separate verified facts, assumptions,
conflicts, and unknowns. An Epic or related feature provides context, not automatic Spike scope.
Before repository investigation, `spike-context` reads the exact supplied issue. Add parent/hierarchy or linked issues
only to resolve the bounded question's scope, dependencies, or comparison; add comments/history for an unresolved
claim or conflict, and assets when supplied or referenced material is needed. Record the question, selection reason,
and stop condition in `spike_context.md`. If the question concerns an Epic's resulting work, request complete
collection coverage and record issue identity, relationship, relevance, and read/asset status. A Done child Spike and
Stories it produced are work-item evidence when selected, even without a report attachment. Missing indispensable
material makes context partial; unselected optional scopes do not require enumeration.
When a work-item identifier is supplied, `spike-context` must consume that input through `work_item_read` before
repository analysis. If the capability is unavailable, record the normalized unavailable result and preserve the
supplied identifier; do not silently omit the work-item read.

Before submitting `spike-context`, apply the shared
[input delivery and consumption gate](../contracts/workflow_execution.md#input-delivery-and-consumption-gate).
If a supporting artifact is available and needs investigation beyond context framing, pass it to the assigned
investigator and record which part remains unreviewed.

For `review_spike`, identify the exact report or document under review and its claimed conclusion. Missing review
material is indispensable-evidence failure, not authority to recreate the Spike from unrelated context.

For `execute_spike`, keep any existing Spike or design document as an optional comparison reference, not a review
target. Establish the current-run findings and recommendation from independent evidence before reading or comparing
the reference. A reference may reveal agreement, contradiction, or omission; it does not define the answer.
For a new current-run `execute_spike`, a Jira-discovered historical report, design document, prior-decision document,
or archived work record is not a current-run comparison input merely because Jira links it. Do not open or cite that
document unless the prompt explicitly declares it as comparison/supporting input in `run_inputs.json`; record it as
excluded context. This restriction does not exclude related Jira issues, their comments, or their attachments.

#### First context assignment

Recover applicable acceptance criteria and exclusions from governing sources and explicit engineering questions
from selected supporting materials, even when the prompt omits them. In `spike_context.md`, cite their origins and
distinguish requirements from examples and proposals. Preserve any request for a work breakdown. Identify unavailable
criteria and their impact. Pass these findings to the analytical workers. Keep comparison references separate until
the independent recommendation.

Assign one reader for each required prototype review. When the Coordinator owns the browser review, complete the
bounded read-only walkthrough before activating `spike-context`. Include the Input ID, who observed it, the exact
locator, observed screens and behaviors, and unexercised states in the first guarded assignment. The context worker
uses those observations with that attribution and compares them with the supplied handoff evidence. An inaccessible
second browser session adds no evidence gap when the assigned observations already cover the material question.
Report any actual gap through the shared input delivery and consumption gate.

### Stage 2 — Investigate or Assess

Use the shared [proportionality rule](../contracts/workflow_execution.md#scenario-relevance-and-proportionality)
and its engineering recommendations. Record consequential cases in the report's existing risk or decision sections.
Assign any decision-changing operational check to one authorized analyst. Prioritize unresolved engineering questions
over report polish while reserving time for required review and publication.

For `execute_spike`, run the smallest checks or disposable experiments that can distinguish the credible answers.
Choose the highest observable or public seam that can falsify the hypothesis. Record the seam, hypothesis, command or
method, expected discriminating outcomes, actual result, limitations, and evidence reference. Prefer behavior-level
checks over implementation-coupled checks; tests and benchmarks are allowed when they do not require production-source
changes. Keep any generated Spike artifacts inside the prepared artifact root.

For `review_spike`, test whether the question is precise, the scope and method fit the question, evidence supports the
claims, material alternatives were considered, limitations are visible, and the recommendation follows from the
findings. Run a focused check only when it can change the assessment.

Stop when the question is answered, the review disposition is stable, the declared budget is exhausted, or
indispensable evidence is unavailable. Do not expand into adjacent services or repositories merely because they may be
related; record them as follow-up unless they can change the primary conclusion.
Component or service names do not establish team ownership. Preserve explicit user-owned scope, and mark ownership as
unknown when current evidence does not establish it.

For a duration budget, use prepared `run_budget.json`. Report exactly `within_budget`,
`exhausted_with_useful_result`, `exceeded_during_finalization`, or `stopped_by_indispensable_evidence`; do not use
`Completed` as a substitute for measured deadline status. An already exhausted duration blocks before worker
activation. The worker runtime guard reserves the last ten percent, capped at two minutes, for reporting and
finalization; once that reserve begins, do not activate another analytical or Documenter worker. The report must retain
the numeric prepared duration or a bounded numeric evidence count; `within_budget` alone is not a measurement.

#### Investigation assignment

Use the context criteria and questions to direct the investigation. For each material question, give a direct answer
or recommended default with evidence, confidence and tradeoffs. If unresolved, name the exact missing evidence or
decision and what turns on it. For a proposed change, identify the smallest viable scope and what can wait, including
the trigger for revisiting it. Cover material integration effects yourself in Standard.

#### Integration assignment

Trace the proposed behavior across the affected boundaries to its observable results. Check whether existing
integration, recovery and rollout patterns suffice. Return evidence and any constraints that change the answer or
when the change can safely be enabled. Avoid repeating the primary analysis.

### Stage 3 — Reconcile and Review

Deep execution adds repository integration and independent review. Reconcile material gaps and disagreements. A blocked
or failed required worker receives one recovery attempt under the shared contract. Do not substitute the Coordinator
or a different role.

Use the [shared result publication procedure](../skills/run/SKILL.md#worker-contracts-and-result-publication) to
collect and merge each analytical result. Treat provider completion as the signal to collect the result. Start the
next dependent stage only after the merger accepts the result and publishes its artifact.

Before analytical fan-in passes, compare `spike_context.md` with each later analytical artifact. Check for omitted
requirements or questions against selected sources even when the analyses agree. Reconcile changes to conclusions,
confidence, scope or recommendations under the shared
[Interactive Decision Gate](../contracts/workflow_execution.md#interactive-decision-gate). Ignore wording differences.

For a material omission or conflict, record the gap or competing claims and their evidence. Send one correction to
the worker responsible for the artifact within the existing worker and time limits. For Deep `review_spike`, return
integration discrepancies to `spike-assessment`. Only that worker updates its artifact.

If unresolved, include the gap or both claims, their evidence and the effect on the conclusion in the Documenter
packet before passing fan-in. Keep the limitation visible in the report. Do not start another worker or broaden the
investigation. For `execute_spike`, use `Partially answered` when an unresolved conflict affects the conclusion.
For `review_spike`, apply the review dispositions below.

#### Review assignment

Check the supplied review target (`spike-assessment`) or current analytical findings (`spike-review`) against the
governing sources and nearest working pattern. Challenge omissions even when the analyses agree. Identify any
unanswered material question, simpler safe option or missed consumer and explain how it changes the conclusion.
For `review_spike`, assess the target and recommend focused corrections without replacing it.

### Stage 4 — Report and Handoff

After required analytical fan-in, use the launcher's prepared packet stager before activating Documenter. The stager
records synchronization from accepted results. Preserve that row in the handoff. The Documenter uses the accepted
evidence to choose the report disposition and writes the template-based candidate at:

```text
<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/spike_report.candidate.md
```

The report must preserve the question, declared assessment criteria or control domains, decision context, and budget,
method, direct source evidence, experiments, findings, options, recommendation, limitations, remaining unknowns, and
exact disposition. It must also preserve any Feature Delivery handoff and, for `execute_spike`, the independent
comparison.
The report must begin its explanation with a `Plain-Language Summary`. Use as many short sentences as needed to explain
what was checked, what the evidence means, what remains unknown, and what should happen next. Define technical terms on
first use and explain why exact IDs, revisions, commands, or paths matter. Keep detailed technical evidence in the
tables and sections that follow; do not make the reader decode jargon to understand the decision.
Keep workflow labels such as `Workflow result` in `Disposition`, not in the summary. Give every direct source one
Evidence ID; when repository evidence and an external report support the same point, record them separately and connect
them through the claim or finding.
When supplied flow or context artifacts name material integration participants or technologies, preserve those names
in evidence or limitations; when a path or control is not established, say so explicitly instead of inferring or
silently collapsing it into an unnamed adjacent participant.
Apply the template's Assessment Criteria rules to supplied and recovered criteria. Direct Evidence must carry exact
revisions or versions. Avoid `current`, `latest`, `HEAD` and working-tree labels alone. Cite exact Evidence IDs for
each option without grouping them or using ranges.
Every Evidence ID cited by a decision, assessment, check, finding, option, or recommendation must either appear in
Direct Evidence or have a source-specific Method and Evidence row with an exact locator or command and a substantive
observation; generic artifact placeholders are not traceability. Preserve named material integration participants or
technologies in the canonical report, with their evidence status or explicit unknown.
The finalization packet must also contain populated Evidence, Claims, Decision Log, and Action Log rows with exact
references; a self-contained `spike_report.md` does not replace those canonical packet fields. Use comma-separated exact
E-* Evidence IDs in checks, findings, options, and handoff text; CHK-* labels may identify checks but never replace
their source-backed Evidence IDs. Never use grouped or range notation. Findings and the
recommendation must cite at least one exact Evidence ID. Keep verified source observations separate from inferred
architectural conclusions, and list every directly supporting Evidence ID for each option. If Standard execution cannot
establish an infrastructure or control domain, name the unsearched surface and record the targeted follow-up or
Deep-profile requirement.
Before activating `handoff`, the prepared packet must contain the durable artifact row for
`<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/spike_report.md` with status
`Expected before terminal finalization`.
The packaged publisher rejects a missing declaration before pre-release finalization.
Before returning, the Documenter must run the packaged
`finalize_work_record.py --packet <finalization-packet> --publish-technical-spike-report <candidate>` command. It
validates the complete packet reasoning graph and canonical report structure, then atomically publishes
`spike_report.md`. Do not replace it with a handwritten heading, table, grep, or reference check. A failed candidate
must not replace the last valid report or consume a pre-release finalization attempt.

Use these exact completed-run dispositions:

| Objective | Workflow result | State | Workflow outcome | Engineering outcome |
| --- | --- | --- | --- | --- |
| `execute_spike` | `Question answered` | `completed` | `completed` | `solved` |
| `execute_spike` | `Partially answered` | `completed` | `completed` | `partially_solved` |
| `execute_spike` | `Inconclusive` | `completed` | `completed` | `partially_solved` |
| `review_spike` | `Accepted` | `completed` | `completed` | `solved` |
| `review_spike` | `Changes required` | `completed` | `completed` | `partially_solved` |
| `review_spike` | `Inconclusive` | `completed` | `completed` | `partially_solved` |

Use `Question answered` only when current-run evidence resolves the primary decision. Use `Partially answered` for a
useful direction that still depends on an unresolved decision or indispensable evidence. A later implementation or
activation check alone does not make an otherwise resolved answer partial.

Use `blocked` only when runtime, permission, environment, or indispensable-evidence failure prevents the selected graph
from completing. Exhausting the declared budget with useful evidence is `Inconclusive` or `Partially answered`, not a
workflow blocker.

The final Documenter may serialize transient workflow `State: handoff`. When every recorded worker result is complete
and the workflow result is valid for the selected objective, the packaged finalizer applies the table above and emits
the terminal state and outcomes. This is deterministic lifecycle bookkeeping, not a new technical conclusion.

The packet fields are independent: `Primary goal` uses the canonical human-readable objective, while the machine
`Requested outcome` and `Spike objective` remain run-input selectors. `Execution profile` is exactly `standard` or
`deep`; `Lifecycle` is separately `planning`; `State: handoff` is pre-terminal and cannot carry
`Workflow outcome: completed`. The handoff `Workflow result` is one exact disposition, not a combined state or outcome
sentence. Prompt conformance is exactly `pass` or `fail:<missing fields>`.

At handoff, use the contract's shared human-readable template. Set `Implementation plan` to `Not created; Technical
Spike produces spike_report.md`, link `spike_report.md`, name the evidence-backed conclusion and limitations, and give
one concrete next action. Since this playbook has no delivery lifecycle, it never activates `implement`, `review`,
`validate`, or final `handoff` after delivery fan-in; Feature Delivery owns any later approved delivery.

If pre-release or terminal finalization fails, preserve the exact failure receipt and report the run as blocked or
incomplete. A generated `spike_report.md` does not authorize `Question answered` or a completed terminal handoff.
When the report is published and worker results are complete but the provider cannot confirm release, record
`Runtime status: Blocked`, include `worker_runtime_release_unavailable` in `Closure evidence or blocker`, and keep
remaining active handles nonzero or unknown. Then use the packaged `--blocked-runtime-snapshot` mode to save a
validated, blocked `work_record.md` alongside the report.

#### First Documenter assignment

Carry the requested report details from the run inputs into the first guarded assignment, with the relevant accepted
evidence references. For a design handoff, include each requested brief or screen and its named components,
behaviors, states, observed prototype differences, and unexercised behavior. Before publishing, the Documenter checks
that the draft covers those details and records any evidence gaps. Use accepted current-run observations for the
comparison and preserve the review limits.

Consolidate user-facing findings in `spike_report.md`. Follow the report template for criteria, direct answers,
recommendations and handoff. Choose the objective's disposition from accepted evidence and remaining limitations.
Keep the required work record and supporting evidence. Do not create a separate findings document.

Before publishing, reconcile Method and Evidence with `required_review_rows`. Automatically repair missing, grouped
or mislabeled coverage using the supplied rows and accepted observations. Keep one row per required input with its
exact locator. Follow the shared input gate for review status and limitations. Report unresolved
`required_review_warnings` as gaps. Never infer review from registration or invent an observation.

Repair candidate errors against the accepted evidence and retry the packaged publisher within the existing limits.
Publication consumes the candidate. For later report corrections, copy the published report to the candidate path,
edit the copy and republish. Never move or edit the valid report in place. For packet-only edits use `--check-packet`.

## Gates

- **Question Gate:** one decision-relevant question is explicit; the playbook baseline or a run-specific success
  criterion is resolved before investigation.
- **Budget Gate:** the playbook default or a run-specific timebox/evidence limit is resolved before investigation.
- **Evidence Gate:** conclusions cite current-run evidence; unsupported certainty is prohibited.
- **Experiment Gate:** each experiment records method, expected outcomes, result, and limitation.
- **Review Gate:** `review_spike` assesses the supplied Spike rather than silently replacing it.
- **Reference Independence Gate:** `execute_spike` establishes its answer before comparing an optional reference.
- **Report Gate:** completed runs create and link `spike_report.md`; `implementation_plan.md` is absent.

## Outputs

- `work_record.md`
- `spike_report.md` for every completed run
- exact disposition and remaining uncertainty
- bounded next action or Feature Delivery handoff
