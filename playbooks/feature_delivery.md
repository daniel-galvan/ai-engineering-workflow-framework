---
title: Feature Delivery Playbook
version: 0.5.40
status: Pilot
maturity: exercising
supported_lifecycles: planning, remediation
exercise_scope: standard + planning; deep + planning; standard + remediation; deep + remediation
exercise_status_standard_planning: exercised
exercise_status_deep_planning: pending
exercise_status_standard_remediation: exercised
exercise_status_deep_remediation: pending
validation_summary: standard planning and implementation stable-observed. Fresh planning and RECOVER handoff passed.
owner: Engineering
last_updated: 2026-12-29
depends_on:
  - ../contracts/workflow_execution.md
  - ../contracts/claims.md
  - ../contracts/code_review.md
  - ../integrations/jira.md
  - ../frameworks/investigation.md
  - ../strategies/collaborative.md
  - ../skills/work_item_context.md
  - ../templates/work_record.md
  - ../templates/implementation_plan.md
  - ../templates/code_review.md
  - ../templates/specification_assessment.md
  - ../templates/asset_manifest.json
  - ../templates/feature_delivery_run_prompt.md
  - ../examples/feature_delivery.md
---

# Feature Delivery Playbook

> Turn a Jira feature or improvement within an active initiative into an
> evidence-backed implementation plan, then deliver it through an approved
> remediation lifecycle.

The Standard profile has exercised fresh planning and same-chat `RECOVER` through local implementation, independent
review, focused validation, and terminal handoff. Release verification and Deep-profile execution remain open.

## Use When

Use this playbook for a planned new capability or improvement whose primary source is a Jira ticket. It supports tickets
that are incomplete when parent initiative context, selected sibling work, linked decisions, and repository evidence can
recover the missing context.

Do not use it for a production failure with Sentry evidence or a security finding. Use the corresponding specialized
playbook instead.

## Default

- Execution profile: `standard`
- Lifecycle: `planning`
- Mode: `investigation`
- Planning objective: `implementation_planning`

Planning is read-only. It produces an implementation plan only when planning fan-in passes and the feature is ready for
implementation.

Use `specification_assessment` when the primary goal is to judge an existing Spike, proposal, or specification. Record
the Playbook Selection `Primary goal` exactly as `Specification assessment`. This route reuses the planning graph; it
produces `specification_assessment.md`, not an implementation plan. For an Epic with a completed Spike whose results
are implementation Stories, assess the Story set against the Epic outcome and Spike findings; do not rerun the Spike.

Use [`templates/feature_delivery_run_prompt.md`](../templates/feature_delivery_run_prompt.md) for every run. The prompt
supplies scenario inputs; this playbook owns process, worker activation, gates, and handoff behavior.

## Work-Item Context

The `feature-context` worker owns normalized work-item context recovery for the
run. For Jira work items, it applies the [Jira Integration](../integrations/jira.md)
and records recovered sources, conflicts, inferences, and unknowns in the work
record. The integration owns Jira retrieval policy; this playbook owns worker
order, gates, and feature-specific clarification behavior.

Start with the exact issue and its current acceptance criteria. Apply the shared related-work rule to parent and sibling
scope, dependencies, and ownership; read current details of plausible matches before assigning overlapping work. Record
the search scope and limitations without inferring that unqueried work does not exist. For an Epic specification
assessment, require the complete direct-child inventory, select the Spike and material Stories, and preserve their exact
criteria. Select links and history for named dependencies, decisions, or conflicts; do not recursively expand unrelated
work. The asset gate requires attachment and remote-link inventory for the target and selected related issues, plus
supplied sources. Recovery rechecks reused context against the same relevance, completeness, and freshness rules.

The worker classifies context as `sufficient_for_planning`, `partially_recovered`, or `clarification_required`. A
clarification-required context carries its questions into downstream discovery. Feature Design determines whether
confirmed independent work supports a partial Draft under Stage 3.

## Asset Inventory and Review Gate

Every Feature Delivery run MUST create `asset_manifest.json` before activating downstream planning workers.
The `feature-context` worker MUST return its inventory in the `asset_manifest` key of its final JSON response.
The validated merger materializes the file before the packaged gate. The worker MUST inventory the complete Jira
attachment collections of the supplied issue and selected related issues, and separately query Jira remote links
for each selected issue. Record the remote-link collection as `empty`,
`complete`, or an explicit retrieval limitation in the Jira source's `remote_link_inventory`.
Use exactly one `jira_issue_attachments` source tied to the supplied work-item input; aggregate
the selected issues' attachment and remote-link inventories in that source. Each attachment locator must identify
its owning issue. Every discovered remote link needs a supporting source and disposition even when non-material.
A remote-link source may use the same input ID as
the Jira source when its locator is recorded in that source's remote-link inventory. For a discovered optional link
that is not selected, record a supporting URL source with `discovery_status: not_selected`, an empty `asset_ids` list,
and the reason in `limitation`; this does not claim that the linked content was reviewed. Required or explicitly
supplied assets still need the normal inventory and review. Also identify relevant links embedded in the issue
description or selected comments; the separate remote-link collection does not cover them. Use a separately registered
asset input ID when one exists; otherwise such URL sources may use the Jira input ID. Record `Jira` or `issue` and
`description` or `comment` in the discovery method. Do not add them to
the remote-link inventory unless that separate query returned them. Inventory links needed to
answer the question; record optional links as not selected with a reason instead of making them required assets.
Do not follow incidental or unrelated links. Inventory each supporting artifact explicitly declared
as an asset source in the prompt or `run_inputs.json`. Classify source-code roots as `code scope`; do not enter them in
`asset_manifest.json` or inventory them recursively. A declared supporting directory is inventoried recursively,
including hidden entries and symlinks; an empty filtered search is not a complete inventory. Each source must record
`complete`, `empty`, `unavailable`, `permission_denied`, `partial`, or `conflict` explicitly; the discovered optional
URL case above may instead use `not_selected`.

Apply [Scoped Document Review](../contracts/workflow_execution.md#scoped-document-review) to linked sections.

References explicitly supplied for code, tests, builds, infrastructure or repository work are `engineering guidance`
under the shared input contract. Register and snapshot them without requiring early asset review. Read only relevant
sections when an assigned engineering question needs them, including code investigation during planning. Product
requirements, specifications and acceptance evidence retain the complete asset inventory and review gate.
Classify prior records and selected product evidence under
[Supporting Materials](../contracts/workflow_execution.md#repository-code-scope-and-supporting-materials).

Feature Delivery requires an explicit current-run `run_inputs.json`; a generated-minimum manifest cannot establish the
complete set of additional asset sources and therefore cannot reach planning readiness.

Every selected available supporting asset must receive an individual manifest row, a source locator, an observation,
a review method, a review status, a relevance classification, a disposition, and evidence references. Images,
screenshots, diagrams, and other visual assets require visual inspection or rendered reading; metadata alone is not
review. Material assets must reach `feature-design` (or `planning-review` in `deep`), influence evidence and claims,
and appear in the selected terminal artifact. A Jira description mentioning screenshots does not prove that attachments
were retrieved or reviewed.
Treat unavailable, permission-denied, redacted, conflicting, or unreviewed assets as unresolved inputs. Never infer
that they are empty or non-material.

The pre-fanout command checks source inventory and asset review, not future design or claim links. If an available
asset cannot be reviewed, record `not_reviewed`, its limitation and `awaiting_input`, then continue independent
planning if the other context checks are complete. Report the unreviewed asset and its effect in the final handoff. A
reviewed material asset may pass this first gate with `all_material_assets_linked: false`; keep its relevance and
evidence references. Feature Design includes each material asset in its `Asset Baseline` table with evidence,
observation, and planning consequence. For a complete design, its validated merger records `used_by` and the linkage
gate from that evidence; the Coordinator does not edit those fields manually. Terminal
finalization then requires each reviewed material asset's design/review link and a claim backed by its evidence. Never
relabel a material asset `non_material` merely to pass the early gate.
Before merging feature-context, validate the staged asset manifest identified in its worker trace. When a blocked
inventory or a missing context-owned check can be resolved, keep the original response as history and ask the owner
to update the full response, including findings that changed. Merge the corrected response and require a complete
context outcome before starting dependent workers. An unresolved inventory or context blocker stops dependent workers.
Preserve the blocked response for handoff. Keep the plan unready while required evidence remains unreviewed.
After a complete result is accepted, an asset-only correction may preserve its result unchanged only when its findings
remain valid; otherwise revalidate the affected context and dependent findings through supported recovery.
For an implementation plan, give each material asset its own Asset Baseline row with evidence, observation, and an
implementation or explicit non-impact consequence. Planning Review verifies those rows against the source assets;
matching IDs alone is not proof of use.

If the Jira attachment inventory or a declared supporting source cannot be retrieved, the run records the limitation in
the manifest and returns `awaiting_input`; it MUST NOT create an implementation plan. `ready_for_implementation` is
permitted only when the manifest status is `passed` and every asset gate is true.
A ready plan and terminal work record must register and link `asset_manifest.json`. Preserve the source inventory
and asset review table in the work record.
An assessment may still return `awaiting_input` with a passed asset manifest when the assets were reviewed but a
material specification decision or Story gap remains.

## Execution Profiles and Lifecycle

The profile selects independent evidence and review. It does not change the model or effort assigned to a role by the
provider policy.

| Profile | Use when | Planning behavior |
| --- | --- | --- |
| `standard` | Known initiative, bounded feature, and one credible repository or component | Recovers context, maps current behavior and impact, designs the smallest feature slice, and documents the plan. Repository integration is conditional. |
| `deep` | Cross-repository work, unresolved responsibility affecting scope, public contract, persistence, rollout, security, or disputed requirements | Adds mandatory repository integration and independent planning review. |

During planning, workers may investigate and create needed playbook artifacts. Change project source only when
needed for the task; document what changed and why, and honor explicit user restrictions. The current item’s
`.thoughts` folder contains Framework artifacts, not project source code.

| Lifecycle | Behavior |
| --- | --- |
| `planning` | Recover context, investigate, design, and stop at `ready_for_implementation`. Needed source changes must be documented; honor user restrictions. No external-system changes. |
| `remediation` | Execute the approved plan through implementation, review, validation, stabilization, and handoff. |

The valid combinations are `standard + planning`, `deep + planning`, `standard + remediation`, and `deep + remediation`.
The shared execution contract governs immutable lifecycle, approval, interrupted-run recovery, fan-in, and
worker-runtime closure.

## Continuation and Re-entry

- A planning follow-up may clarify or extend evidence but cannot implement.
- A remediation re-entry requires explicit approval, the existing work record and implementation plan, required worker
  activation, fan-in, and closure of the prior run's worker handles.
  Prepare it with `prepare_run.py --continuation --remediation-reentry --approval-reference <approval-reference>`
  and the explicit input manifest. The helper preserves prior artifacts under `runs/<prior-run-id>`, retains the
  approved plan and accepted decisions, and starts a new remediation identity with profile status `requested`.
  It requires prior runtime closure; reconcile those actual handles first when proof is missing. Never fabricate it.
  Use objective `feature_implementation` and outcome `feature_delivery` for this lifecycle (the re-entry defaults).
  Later remediation follow-ups use `--continuation` without repeating `--remediation-reentry`.
  Re-entry preparation does not replace the Delivery Activation Barrier or grant external-action approval.
  Keep `CURRENT.md`, plan progress, and packet state aligned as delivery proceeds; preserve historical decisions.
  Local file inputs are copied to content-addressed `input_snapshots` before worker activation. Inventory the prepared
  `path`, retaining the original source locator as provenance; workers update output documents, not those snapshots.
  Reconcile every new declared asset source in `asset_manifest.json` before handoff. Never refresh an old input hash
  merely to accept changed output bytes. Legacy unsnapshotted inputs that drifted require their actual approved version.
- An interrupted run uses the canonical prompt with `Interrupted profile recovery`: preserve completed artifacts,
  activate only missing required workers, and complete fan-in. A wait timeout or `running` status is not worker
  unavailability: keep the worker active and do not close it or start a replacement. For a worker confirmed stopped or
  failed, close its original handle and make one fresh replacement attempt. If it also fails, stop with the
  worker-specific runtime-unavailable reason; never substitute the Coordinator or call the requested profile successful.
- Missing approval blocks delivery workers only. It does not prevent remaining planning workers from resolving context
  or design questions.
- If the required graph cannot start, use `not_executed`. If it starts but activation, fan-in, or runtime closure
  remains incomplete, use `blocked`; it is never successful profile execution.

## Worker Graph

Follow the shared [initialization rules](../contracts/workflow_execution.md#coordinator-and-worker-initialization).
Activate one final Documenter after analytical fan-in.

| Worker | Role | Skills | Tools | Activation / dependency |
| --- | --- | --- | --- | --- |
| `feature-context` | `current_state_investigator` | `work_item_context`, `repository_exploration`, `architecture_mapping` | `work_item_read`, `repository_read`, `repository_search`, `history_read`, `artifact_write` | Required; after Coordinator initialization; writes `asset_manifest.json` |
| `impact-analysis` | `dependency_analyst` | `dependency_mapping`, `architecture_mapping` | `repository_read`, `repository_search`, `history_read`, `dependency_inspect`, `artifact_write` | Required; after `feature-context` |
| `repository-integration` | `repository_integrator` | `destination_integration`, `architecture_mapping`, `operational_readiness` | `repository_read`, `repository_search`, `history_read`, `build_run`, `test_run`, `artifact_write` | Required for `deep`; conditional for `standard`; after `feature-context` |
| `feature-design` | `solution_architect` | `architecture_mapping`, `workflow_planning` | `artifact_write`, `work_record_write` | After `impact-analysis` and any required integration analysis |
| `planning-review` | `reviewer` | `architecture_mapping`, `operational_readiness` | `work_item_read`, `repository_read`, `diff_review`, `artifact_write` | Deep only; after `feature-design` |
| `implement` | `implementer` | `build_and_test` | `repository_read`, `repository_write`, `build_run`, `test_run`, `work_record_write` | Remediation only; approval plus completed planning fan-in |
| `review` | `reviewer` | `architecture_mapping`, `build_and_test`, `operational_readiness` | `repository_read`, `diff_review`, `test_run`, `artifact_write` | After `implement` |
| `validate` | `tester` | `build_and_test`, `operational_readiness` | `build_run`, `test_run`, `runtime_observe`, `artifact_write` | After `review` |
| `handoff` | `documenter` | `work_record_maintenance` | `work_record_read`, `work_record_write`, `artifact_write` | Required once after applicable fan-in |

Required worker sets:

- `standard + planning`: `feature-context`, `impact-analysis`, `feature-design`, and final `handoff`.
  `repository-integration` is added when the context crosses a repository, service, ownership, deployment, persistence,
  or public-contract seam that raises a distinct integration question not already answered by impact analysis. Record
  that question and its consequence; tracing existing layers alone does not require a separate worker.
- `deep + planning`: standard planning workers plus mandatory `repository-integration` and `planning-review`.
- `standard + remediation`: reuse completed standard planning artifacts; activate `implement`, `review`, and `validate`
  in order after approval, then activate final `handoff` after delivery fan-in.
- `deep + remediation`: reuse completed deep planning artifacts; activate `implement`, `review`, and `validate` in order
  after approval, then activate final `handoff` after delivery fan-in.

The delivery sequence is `implement` ↔ `review` → `validate` → `handoff`. Do not start additional discovery workers
after approval unless new evidence contradicts the approved plan or expands scope.

For implementation planning, after merging every required analytical result and before activating `handoff`, run the
prepared `documenter_packet_stager` command in `role_bindings.json`. It validates the current-run result, runtime-audit,
asset, and planning fan-in, then writes Coordinator-owned State and outcomes from the accepted
`planning_disposition`. Analytical result merging registers each worker ledger row from its authenticated assignment
and trace. Do not hand-edit these rows or ask Documenter to recreate them.

## Worker Outputs and Non-duplication

- `feature-context` owns current work-item criteria, selected related work, asset review, and enough source evidence to
  locate the primary entry points and identify boundaries that affect routing. The configured integration owns
  source-specific retrieval. Complete reachable context checks before returning and pass deeper questions to Stage 2.
- `impact-analysis` traces behavior, dependencies, affected consumers, and regression scope in the primary code scope.
- `repository-integration` traces the assigned cross-repository, ownership, deployment, or operational boundary when
  activated. It verifies relevant reference claims and records integration constraints for design.
- `feature-design` owns the smallest implementation design and acceptance criteria traceability.
- `planning-review` independently challenges scope, assumptions, rollout, and validation only for `deep`.
- `handoff` records all results, synchronization, model/effort, usage, credits, and next action in the durable work
  record.

When both analysis workers are required and independent, start them in parallel after `feature-context` and the
packaged `scripts/asset_manifest.py --validate` gate succeed. Give them distinct questions and the accepted context
and asset artifacts. Repeat an accepted check only for a recorded discrepancy or material change. Scope a correction
to missing checks owned by the receiving worker.
For `specification_assessment`, bound repository analysis to facts that could change Story coverage or readiness; do
not inventory implementation seams again after the two analysts have answered that question. Use the packet created by
`prepare_run.py` as the finalization source, not a second work-record draft. Keep the pre-fan-out manifest gate, then
populate the packet once after review and launch Documenter promptly. Use the shared `--check-packet` and
`--pre-release` sequence with the same Documenter handle; do not repeat unchanged validation. If provider release is
unavailable, use the blocked-runtime snapshot path immediately. Terminal worker results and
`validate_worker_runtime.py --transition close` are not release.
The same blocked-runtime snapshot path applies to an implementation plan whose pre-release check passed but whose
provider release cannot be verified. It preserves the plan and records a blocked workflow, not completed delivery.

For remediation, each `implement`, `review`, and `validate` worker returns the prepared typed result envelope.
After each fresh terminal observation, collect and audit its trace, then run the prepared
`worker_result_merger --packet <packet> --agent <provider-role> --trace <current-run-trace.json>` command.
The merger validates the result, registers the worker ledger/result rows, and preserves worker-owned evidence; never
populate those rows by hand. A missing Coordinator row is repaired by rerunning the merger with the same accepted
trace. A rejected trace or result requires the bounded recovery protocol. Keep `code_review.md` and
`validation_report.md` as the Reviewer- and Tester-owned evidence; a terminal Tester result may report unverified
tests, but cannot turn them into passed validation.
Save `runtime_audits` using the shared terminal-observation fields plus `Worker` and `Trace path`. Audit each retrieved
trace with the runtime guard and record its completed `fan_in` event and `last_dispatch_at`. If retrieval fails,
record `Trace retrieval: unavailable: <attempted route and concrete failure>` and `context-unverified` in that worker's
result; do not label it audited. Use exact provider handles and current thread mappings.
Unverified context prevents a completed delivery workflow; retain a blocked result until the trace can be verified.
Before activating `handoff`, run the prepared `documenter_packet_stager --packet <packet>` command with
`--coordinator-model-effort`, `--prompt-conformance pass`, and `--engineering-outcome solved|partially_solved|blocked`.
It verifies the approved plan, accepted worker artifacts/results and current-run audits, then derives lifecycle and
synchronization fields and records the disposition. For a blocked disposition, retain the concrete blocker in an
accepted worker result and its owned report. Do not hand-edit Coordinator bookkeeping. The Documenter activation guard
checks those staged inputs and current input/asset reconciliation. If Documenter finds a content error, return it to
its owner or correct the handoff content in this run. Do not ask the user to repair bookkeeping or start another task.
Return result-envelope errors to their owning worker.
After Documenter finishes, save its result and runtime audit, run `--check-packet` and then `--pre-release`, and only
then collect fresh Terminal observations after every worker's last dispatch. The terminal finalizer requires the
passed pre-release receipt for this exact packet and observations no older than that check. For explicit release
runtimes, retain genuine release evidence. If release is unavailable, `--blocked-runtime-snapshot` also supports
remediation and preserves the engineering outcome. Missing MySQL/runtime validation is an engineering limitation;
it does not excuse stopping before a truthful partial or blocked current handoff. Follow existing correction limits.

## Stages

### Stage 0 — Initialize

Create or recover:

```text
<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/work_record.md
```

Record profile, lifecycle, execution repository, known repository paths, constraints, existing artifacts, and explicit
non-goals. Do not create an implementation plan during initialization.

### Stage 1 — Recover Feature Context

Apply the configured work-item integration and map the smallest relevant
current-state surface. For Jira, follow the Jira Integration's bounded
retrieval and evidence rules. Record each source as verified, inferred, contradicted, or unknown.

If context is `clarification_required`, produce a focused clarification packet: what is missing, why it prevents
implementation readiness, the evidence already recovered, and the smallest question for the owner. Before the packet is
handed off, continue bounded impact, integration, and design discovery where repository evidence can reduce the unknown
or frame feasible solutions. Record options, tradeoffs, recommendation, and the decision owner in the work record's
Clarification Brief. If the decision still needs an answer at handoff, use `awaiting_input` with reason
`clarification_required`. Use a blocked context outcome when an indispensable input prevents the bounded research.

Before setting `clarification_required`, consume the material assets and user context required by this stage and apply
the shared [Evidence-to-Hypothesis Gate](../contracts/workflow_execution.md#evidence-to-hypothesis-gate).
The context result must state the strongest supported interpretation of the
feature, the executed check and result in `checks_performed`, any unavailable
checks in `checks_remaining`, and the plain-language decision or action that
remains. Route runnable checks to the owning stage and honor execution authorization.

The Asset Inventory and Review Gate is part of context recovery, not optional supporting work. Do not activate
downstream design workers until the Jira attachment inventory and all declared asset sources have a current manifest.

### Stage 2 — Analyze Impact and Integration

Apply
[scenario relevance and proportionality](../contracts/workflow_execution.md#scenario-relevance-and-proportionality)
before allowing an edge case to change assessment readiness or implementation scope. Keep the Epic's main outcome and
each Story's ownership explicit. Assess existing handling and a supported simpler option before proposing stronger
guarantees; document adjacent pre-existing issues with their effect on this change and a follow-up disposition.

Trace the code path, module seam, data, contracts, configuration, tests, ownership, and operational implications
necessary for the proposed feature. Run Repository Integrator when the activation rules require it.

When a required product, behavior, contract, or rollout decision remains unknown, analyze the existing implementation
enough to identify the feasible options and their impact before escalating to the owner.
For `specification_assessment`, `impact-analysis` owns a bounded repository and contract check of each proposed
behavioral ambiguity that could change readiness. It identifies the supported current or specified future entrypoint,
the smallest discriminating scenario, and the observable consequence; `repository-integration` checks cross-repository
or public-contract evidence when activated. Return the check and result before `feature-design` judges owner input.

### Stage 3 — Design the Feature Slice

Design the smallest change that satisfies verified acceptance criteria. Keep facts, inferences, hypotheses, and
unresolved decisions separate. Map every acceptance criterion to a planned code, test, configuration, documentation, or
explicitly deferred action.

Apply [requirement applicability](../contracts/code_review.md#requirement-applicability) before promoting an inferred
safety or policy rule into required work. `impact-analysis` checks its actual trigger, existing negative tests and
payload/consumer contracts; `feature-design` records the check and result in Behavior Applicability. A conditional
approval or enabled setting is not proof that every mutation requires the same lifecycle. For each new state change,
trace initiation, submission/payload, completion and recovery; atomic persistence alone is insufficient. Independent
planning review challenges these assumptions, not only conformance with upstream conclusions.

For a clarification-required run, design frames supported solutions and the smallest decision needed for readiness.
When independent work has a feasible plan, feature-design returns `plan_readiness: awaiting_input` and
`implementation_plan_action: create_draft`. Documenter preserves a partial `status: Draft` implementation plan with
complete applicability, design and dependency tables and owned unresolved decisions. Use `omit` only when no supported
partial scope exists. Retain the Clarification Brief;
the workflow remains `awaiting_input`, and the draft grants neither full readiness nor implementation approval.

The feature-design result must list the context and artifacts consumed,
confirmed acceptance facts, assumptions or hypotheses, feasible feature
options, recommendation, `checks_performed`, `checks_remaining`, and the next
action. A generic request for more product detail is not a sufficient
clarification result when the repository can answer part of the question.

### Stage 4 — Review, Plan, and Handoff

For `deep`, the Planning Reviewer challenges the design or assessment before acceptance. After all required planning
workers return terminal envelopes and fan-in passes, the Documenter creates the objective-specific artifact. For
`implementation_planning`, when context is sufficient and the Asset Inventory and Review Gate passes, create:

```text
<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/implementation_plan.md
```

The plan is not authorization to make changes. If context remains `clarification_required`, hand off `awaiting_input`
with the Clarification Brief. A partial Draft plan may accompany it under the disposition above.

Apply the shared [planning-readiness rule][planning-readiness].

For `specification_assessment`, create `specification_assessment.md` for either readiness result. Map each requested
outcome and acceptance criterion to the proposed work, verified behavior and evidence, uncovered work, dependencies,
and tests. For a completed-Spike Epic, review the Spike, its resulting Stories, and related assets in the Jira
hierarchy. A missing or empty Spike write-up does not erase its Story outputs; record that provenance and assess the
Stories directly. Name uncovered requirements explicitly, including cross-Story integration and negative cases when
relevant. Link each material asset to its assessment consequence. Do not create `implementation_plan.md`; readiness
means the assessed work is sufficiently specified to enter implementation planning or Story-level delivery. Record
`Engineering outcome: solved` for a ready assessment and `partially_solved` for one needing input.
Before `planning-review`, feature-design writes a `## Coverage` table in `feature_design.md` with each Story's exact
key and criterion. In `deep`, the Reviewer independently re-reads the current Epic and material Story descriptions,
checks every material row against those fields and update timestamps, and separates current criteria from changelog or
removed text; an upstream summary alone is insufficient. Record any mismatch and correct the design before readiness.
Documenter copies the reviewed mapping into `specification_assessment.md`; the rendered
`work_record.md` is not the mapping source. Do not compress distinct requirements into one broad row or reassign Story
ownership. Keep a short but complete table: no arbitrary minimum row count. Put unsupported or non-blocking optional
scenarios in Gaps, Risks, and Decisions, not in the required Coverage mapping. A ready result requires every Coverage
row in the reviewed design to be `Covered`. Resolve a material `Partial`, `Missing`, or `Conflicting` row before
handoff, or report `Not ready for implementation`. If review changes the mapping, update and re-review the design before
Documenter runs. Documenter must not relabel a row to make the report pass validation.
For state-dependent behavior, assess the initial state, the triggering change, and the resulting state; include a
reversal or later upstream change when it can change eligibility. Compare the Epic and Story rules at each step, and
preserve a material difference as a separate coverage row or owner decision. Do not invent unsupported edge cases.
Before calling a criterion missing or conflicting, compare the exact Story acceptance text, including exclusions and
negative cases, with the Epic and repository evidence. A feature absent from the current code is expected future work,
not by itself a specification gap. Cite the exact conflicting or omitted criteria and a concrete scenario whose
behavior changes; keep implementation choices and unsupported possibilities as follow-ups, not readiness blockers.
Distinguish explicit contradiction from an Epic phrase that admits several interpretations. A detailed Story
criterion may refine a broad Epic goal; check related Stories before asking for a decision. If the interpretations
still change acceptance materially, record the uncertainty and request the smallest owner decision rather than claiming
a proven contradiction.
Before escalating a proposed product choice as a readiness blocker, use the bounded source or existing-test check to
record the supported path, result, and observable acceptance consequence. A technically constructible input alone does
not establish a material gap. If the check resolves the behavior, close the coverage row. If it finds no supported
material difference, keep the possibility as a follow-up. If the check is unavailable, record
the access or runtime limit rather than inventing an owner decision. Ask the owner only when supported alternatives
still require different acceptance behavior after bounded investigation.

In the Final Handoff, set `Implementation plan` exactly to
`Not created; specification assessment produces specification_assessment.md`; register and link the assessment report.

Do not equate a feasible plan with a ready specification. An unknown that can change
scope, ownership, architecture, security or privacy controls, acceptance criteria, or validation strategy requires
`awaiting_input`, `implementation_plan_action: omit`, and a Clarification Brief. The final `Workflow result` must be
exactly one of `Ready for implementation`, `Ready with explicit follow-ups`, or `Not ready for implementation`.
`Ready with explicit follow-ups` is valid only when every follow-up is non-critical and cannot change those decisions.

If `planning-review` exhausts its one recovery attempt, stop with `profile_status: blocked` and reason
`planning_review_runtime_unavailable`. Do not create an implementation plan or offer a Coordinator-only plan as a
deep-profile alternative.

### Stage 5 — Approved Remediation

Before source changes, prepare all delivery roles and activate `implement`. Activate `review` after accepting the
Implementer result, then `validate` after accepting review; run the final `handoff` only after accepted delivery fan-in.
The Coordinator must not perform those roles itself. Refresh the current
native dispatch ledger with the prepared `runtime_evidence.collector` before the implementation guard. The guard checks
the current remediation identity, matching activated profile, exact approved plan hash, the live Implementer provider
handle, prepared role bindings and hash-checked dispatch file, and a fresh native inventory. It derives launch
evidence from the provider stream; do not hand-create packet worker rows to satisfy it. If the graph is unavailable,
stop as `remediation_not_activated`; do not edit source. Run the guard in `--before-source-change` mode at each
implementation slice. The guard is an explicit worker obligation; it does not intercept arbitrary editor operations
outside the playbook.
Before accepting a ready plan, require its Design Justification and Complete Solution evidence tables. Compare each
new mechanism against existing handling and the smallest alternative. Keep scenario exposure/disposition in Behavior
Applicability; a schema concern requires reassessment, not an automatic acceptance reduction. Completion requires
verified outcomes marked `required_for_completion`; local ownership does not prove an external consumer works.

Then continue the approved plan through every in-scope implementation step, review the diff, and run the validation
ladder. In-scope review findings return to `implement` until the Reviewer accepts the affected diff; they are not a
handoff report or a new approval gate. A completed slice is `in_progress`, not a new approval gate. Reopen planning only
when new evidence invalidates scope, acceptance criteria, or the selected design; otherwise stop only for a genuine
blocker.

The Reviewer applies the [Evidence-Driven Code Review Contract](../contracts/code_review.md) and returns the complete
`code_review.md` contents from [the shared template](../templates/code_review.md) in the result envelope's `output`
field. The Coordinator merger writes that field to the prepared report path; the Reviewer does not write the file
directly. Establish the exact committed and worktree candidate, trace
every material changed behavior through actual callers and consumers, and challenge tests against unchanged contracts.
Before recording `accepted`, run `scripts/review_evidence.py --review <run-root>/code_review.md --require-accepted` from
the framework package. Missing lifecycle or counterexample evidence is not an accepted review. Finalization rechecks
the report for completed remediation. Preserve the existing read-only Reviewer and delegated Implementer separation.

### Required Test Completion

The Implementer adds the required regression tests and assertions as part of the approved plan. Tester maps every
approved criterion and reviewed behavior to exact checks and execution evidence in
[`validation_report.md`](../templates/validation_report.md) and returns the complete report through the result
envelope's `output` field. The Coordinator merger writes it to the prepared report path; Tester does not write the
file directly. Missing runnable tests return to Implementer, Reviewer,
and Tester automatically; they are not user homework or a new approval gate. Check downstream inputs and forbidden
writes, including fake call tracking when record equality can hide a write.
Every source, test or fixture edit invalidates prior candidate acceptance. Generate the current fingerprint with
`scripts/review_evidence.py --fingerprint --repository <repo> --base <base> --untracked <intended-new-files>` and record
the same candidate fields in review and validation. Reviewer rechecks affected paths and the complete resulting diff.
Before Documenter, run `scripts/review_evidence.py --validation <run-root>/validation_report.md
--review-report <run-root>/code_review.md --repository <repo>`; add `--require-solved` only for a solved engineering
outcome. The finalizer repeats this gate against the execution repository and current candidate.
For older remediation continuations, preserve prior reports as historical and populate the current candidate fields
and coverage from verified evidence plus needed focused checks. Do not restart unchanged research or treat historical
green receipts as proof of subsequent edits.
Reconcile [mixed-scope check failures](../contracts/code_review.md#mixed-scope-check-failures) with Reviewer and Tester
before finalizing validation.
A real environment blocker retains failed-command evidence, impact, owner and next action; report partial/blocked
engineering value honestly. Completed automated checks are closed. Release checks separately name their deployed
boundary, environment, owner and additional proof; a generic remaining D3/D4/D6 or DEV/QA reminder is insufficient.
Reconcile any deliberately omitted planned test with its authority and remaining limitation; accepting either
committed template version does not itself waive proof of content/attachment coherence.

### Stage 6 — Stabilize and Handoff

Record validation, rollout or release steps, rollback, monitoring, ownership, residual risks, and next action. Release
completed worker handles only after their terminal envelopes and artifacts are preserved.
Reconcile active plans, decisions, tests, and review bundles after fixes; retain superseded artifacts as historical.
Register and link the final `code_review.md`. Distinguish source acceptance from validation and release readiness.

## Implementation Plan Requirements

When created, the plan must include:

1. ticket, parent/initiative context, selected siblings, and source map;
2. verified objective, in-scope and out-of-scope behavior, and acceptance criteria traceability;
3. affected repositories, modules, contracts, configuration, and ownership;
4. ordered source, test, configuration, documentation, rollout, and integration changes;
5. validation ladder, including focused regression tests and applicable CI;
6. risks, compatibility, rollback, monitoring, and release evidence; and
7. completion criteria and unresolved assumptions; and
8. the asset baseline: `asset_manifest.json`, source inventory status, review method/status, material-asset
   observations, and acceptance/validation consequences; and
9. Behavior Applicability: authority/condition, actual applicability evidence, counterexample check/result, disposition,
   and planned action or exclusion for every material behavior. Run `scripts/review_evidence.py --plan <plan-path>`;
   for an `awaiting_input` partial Draft use `--draft-plan <plan-path>` instead.

### Requested ticket breakdown

When the user requests an Epic and child tickets, include the recommendation in the implementation plan itself.
Use one table with a row per child, its scope, acceptance checks, dependencies and safe deployment order.
Distinguish a planning Epic from the implementation Epic. Confirm parent, owner and overlapping work before creating
tickets. Label proposals clearly and leave unresolved ownership visible.
Explain any changes to proposed tickets. Link detailed cases from the plan where useful.

## Gates

| Gate | Pass condition |
| --- | --- |
| Context recovered | Jira sources, conflicts, assumptions, and unknowns are recorded. |
| Asset inventory passed | Jira attachments and every declared asset source are enumerated; unreviewed available assets and their limitations are recorded before downstream workers start. |
| Material linkage confirmed | Before terminal handoff, every material asset reaches design or planning review, links to a claim, and appears in the selected terminal artifact. |
| Clarification framed | When needed, bounded discovery, feasible options, recommendation, and the smallest decision request are recorded. |
| Planning context sufficient | Outcome, affected surface, and observable acceptance conditions are supported. |
| Specification assessed | `specification_assessment.md` covers the target specification or Story set and exact readiness disposition; material scope, architecture, security, acceptance, and validation unknowns prevent a ready disposition. |
| Impact understood | Relevant code, dependencies, contracts, tests, and operational implications are known or explicitly blocked. |
| Design ready | Smallest feature slice and acceptance traceability are documented. |
| Implementation ready | For `implementation_planning`, shared semantic readiness and planning fan-in passed; `implementation_plan.md` exists. Assessment readiness is not this gate. |
| Approval ready | Explicit implementation approval and remediation re-entry are recorded. |
| Validation ready | Review findings are resolved or accepted and validation results are preserved. |
| Handoff ready | Release, rollback, monitoring, ownership, residual risk, and next action are explicit. |

## Required Handoff Output

The final handoff reports:

1. shared outcome: feature objective, context sufficiency, verified scope, and next action. The next action must name
   the owner, location, and completion condition in plain language;
2. parent/initiative and selected-sibling context, including conflicts and clarification questions;
3. objective-specific artifact path/status, acceptance traceability, validation, rollout, and rollback;
4. requested, activated, and executed profile, fan-in, and runtime-closure status; and
5. remaining risks, blockers, owner, and follow-up work.

Use the shared canonical Human-Readable Handoff template. Detailed worker results remain in the work record.

Do not imply that implementation, validation, or release completed when the workflow stopped at a planning,
clarification, approval, environment, or worker gate.

## Related Documents

- [`../templates/feature_delivery_run_prompt.md`](../templates/feature_delivery_run_prompt.md)
- [`../integrations/jira.md`](../integrations/jira.md)
- [`../templates/work_record.md`](../templates/work_record.md)
- [`../templates/implementation_plan.md`](../templates/implementation_plan.md)
- [`../templates/specification_assessment.md`](../templates/specification_assessment.md)
- [`../templates/asset_manifest.json`](../templates/asset_manifest.json)
- [`../examples/feature_delivery.md`](../examples/feature_delivery.md)

[planning-readiness]: ../contracts/workflow_execution.md#planning-readiness-and-implementation-work
