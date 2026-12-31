---
title: Workflow Execution Contract
version: 0.5.40
status: Pilot
provider_independent: true
owner: Engineering
last_updated: 2026-12-29
---

# Workflow Execution Contract

> Define the smallest shared contract for reusable playbooks, roles, skills, tools, workers, and provider-neutral
> execution.

This contract is the seam between the workflow definition and the platform that executes it. A provider may implement
the contract differently, but it must preserve the same inputs, outputs, evidence expectations, and completion
semantics.

The contract contains shared normative behavior. Stage-specific contracts and explanatory guidance remain in linked
documents loaded only when needed. It supports sequential, parallel, and conditional playbooks without requiring a
general orchestration backend or a live work-item connector.

## Normative Language

The keywords **MUST**, **MUST NOT**, **SHOULD**, **SHOULD NOT**, and **MAY** in this document are normative. They mean
respectively: required, prohibited, recommended unless a documented reason applies, discouraged unless a documented
reason applies, and permitted.

## Document Classification

The [Workflow Invariants](#workflow-invariants), contract tables, lifecycle gates, state machine, artifact rules, and
[Pilot Conformance Checklist](#pilot-conformance-checklist) are the normative core. They define the minimum required
behavior. Rationale, provider examples, and explanations of how to satisfy a requirement are implementation guidance;
they do not create additional gates. This keeps the contract authoritative without treating its explanatory prose as a
second specification.

| Classification | Location | Purpose |
| --- | --- | --- |
| Normative core | Invariants, contract tables, lifecycle gates, state machine, artifact rules, extension rules, and conformance checklist | Defines required behavior and conformance. |
| Provider execution rules | Selected [provider adapter](../providers/README.md) | Defines concrete operations and runtime evidence that satisfy the shared semantics. |
| Source-system rules | Applicable [integration](../integrations/README.md) | Defines source identity, retrieval, freshness, privacy, and write boundaries. |
| Implementation guidance | [Workflow Execution Guidance](workflow_execution_guidance.md) and the operating guide | Explains examples and provider flexibility without changing required outcomes. |
| Normative checklist | [Pilot Conformance Checklist](#pilot-conformance-checklist) | Defines the minimum evidence required before a run may be called contract-compliant. |

## Initialization and Layer Boundaries

This contract defines shared workflow semantics. The selected [provider adapter](../providers/README.md) owns concrete
launcher checks, runtime operations, connector routing, and observation mappings. The applicable
[source integration](../integrations/README.md) owns source identity, retrieval scope, freshness, privacy, and writes.
Adapters and integrations MUST preserve the invariants and normalized contracts below; they cannot waive workflow gates.

Before initialization, verify the declared execution framework and required runtime capabilities through the selected
adapter. Apply the selected playbook's required source-access gate through its integration. Stop with the recorded
limitation if either prerequisite fails; do not silently substitute a different framework, source, or execution graph.
For external reads, record the selected route, operation, and limitation. A resource lookup does not establish access
to a required item or collection, and an authentication or permission failure MUST NOT be bypassed.

After adapter preflight passes, the Coordinator uses the launcher and prepared contracts as its compact runtime surface.
For every playbook/profile/lifecycle, read the selected playbook's identity, defaults and active-stage instructions.
Load the specific execution, claims, provider or integration sections needed for the current operation; do not bulk
read complete reference documents or inactive stages. Obtain missing ranges when a required read is truncated.
All normative requirements still apply. Other frontmatter dependencies are maintenance or stage references, not a
request to load the complete framework. Templates and examples MUST NOT override the selected playbook or contracts.
Use documented CLI forms and prepared script paths; consult a helper's `--help` before using an unfamiliar form.
Do not invent flags or transfer options between helpers.

## Test Scope

Choose the smallest reliable check for each required outcome. Reuse an affected test, fixture, or normal repository
command when it provides that evidence. An authorized manual smoke check is sufficient when it directly verifies the
outcome, can be repeated with recorded inputs and results, and no applicable requirement calls for automation.

Before adding a permanent test or its supporting files, identify the material regression it catches, the closest
repository pattern, and why a simpler check or extension of existing coverage is insufficient. Record that decision
in the existing plan or conformance record. During review, return unjustified additions for removal. Apply the same
check on recovery before retaining or expanding earlier test additions. Keep required checks that depend on an
unavailable environment open and state which outcomes any local checks actually verified.

Select tests for the changed behavior, affected callers, and identified regression risks. Do not run a full test suite
for a repository, project, subproject, or test category unless the user specifically requested that full suite. A target
that runs an entire test category in a subproject is a full suite even in a monorepo. A target filtered to affected
tests is not. A general request to test, implement a plan, or follow repository guidance is not a specific
request for a full suite. This rule applies to planning, implementation, review, validation, continuation, and recovery.
A current user restriction overrides a conflicting repository instruction, older plan, or handoff. Record excluded
full-suite checks and their limits without presenting them as passed or treating them as an unresolved approval. Do not
start CI that would run a full suite without the user's specific request; observing existing CI results is separate.

## Coordinator and Worker Initialization

The Coordinator alone performs execution preflight and run preparation. It MUST activate delegated workers with fresh
provider context, and every activation packet MUST begin with `Coordinator initialization: complete`.
Delegated workers MUST NOT invoke the launcher, execution preflight, or run preparation.

Delegated workers MUST run inside the current user task through the selected adapter's worker primitive.
Operations that create, fork, or control separate user-owned tasks MUST NOT be used as worker activation or
communication mechanisms. Before run preparation, the Coordinator MUST verify that an in-task worker/subagent runtime
is available. If it is unavailable, stop with `worker_runtime_unavailable`; do not create separate user-owned tasks
and do not substitute Coordinator analysis for the required graph.

The Coordinator passes typed assignments and relevant artifacts to downstream workers. Those workers MUST NOT reread
the complete playbook or core contracts by default; they load only their provider role instructions and the specific
section or template needed to resolve an ambiguity in their assigned stage. `MEMORY.md` may be read as background
guidance only. Current user instructions and current-run evidence take precedence.
Memory alone MUST NOT establish a task finding or justify an implementation decision. Verify task-specific memory claims
against currently authorized sources. References in memory do not authorize opening previous chats, sessions, or runs.
Use only this chat and the current run's artifacts and verified worker chats. A worker chat belongs to the current run
only when its identity is verified against this run's dispatch evidence. The Coordinator supplies a worker's needed
current-run chat URI in its typed assignment. References within any permitted source do not authorize opening other
sources. Do not include or rely on unrelated chats, sessions, previous runs, or other memory files unless the current
user explicitly identifies and authorizes the exact source. A work-item key or link to the current task does not
authorize prior attempts. When a prior source is authorized, register its exact identifier and provenance as a run
input; verify current-state claims against current evidence.
Register applicable user-confirmed decisions from this chat as explicit current-run inputs, including their source;
fresh preparation does not discard them. If preparation reports an archived prior run and no prior decision source was
authorized, say that earlier decisions were not reviewed. Do not assume no decisions exist. When an unknown decision
would materially change the outcome, resolve it with the user or an explicitly authorized source before claiming
readiness.

For every delegated activation, the Coordinator MUST use the prepared model mode and fresh-context setting. The native
dispatch must prove the exact policy model and effort through a verified named role or explicit settings.
Record provider-observed model and effort when exposed. Otherwise record `Not exposed;` with the configured
binding and do not claim unavailable telemetry was observed.
A rejected or mismatched launch is a configuration-conformance failure. Do not fan in an unverified result.

Active-run artifacts MUST be direct children of the declared durable artifact
root. New items use the item's `run/` directory as the durable artifact root. Existing flat items keep their layout.
Final handoffs preserve the verified artifact links.
After verifying the terminal handoff, publication places the final work record and applicable finished engineering
deliverables at the item root. These include ready implementation plans, portable implementation handoffs,
clarification briefs, specification assessments, and completed Spike reports. Existing files may cause publication
to use a run-specific filename. The publisher lists the actual item-root paths before the verified handoff in its final
response. Published copies retain links to supporting files captured in `archive/`. Working
copies, draft plans, and receipts live in `run/`. Use the work record in `run/` for validation, continuation, and
recovery. Archived directories (`runs/` in the flat layout) are retention only and MUST NOT be searched or
used as current-run inputs unless the user explicitly requests continuation or recovery.

---

# Vocabulary

Canonical terms are defined in the [Workflow Vocabulary](workflow_vocabulary.md). Load that contract only when a term
needs clarification.

## Workflow Invariants

These invariants are the compact, testable surface of the detailed normative rules below. The referenced sections remain
the source of truth.

| ID | Invariant | Detailed rule |
| --- | --- | --- |
| `INV-01` | A run MUST declare one work item and one explicit execution repository. | [Work Item Contract](#work-item-contract); [Durable Artifact Root](#durable-artifact-root) |
| `INV-02` | Planning permits needed, documented source changes and must honor user restrictions; external writes remain gated. | [Workflow State Machine](#workflow-state-machine) |
| `INV-03` | A remediation run MUST have explicit implementation approval and recorded re-entry before source changes. | [Lifecycle Continuation and Re-entry](#lifecycle-continuation-and-re-entry) |
| `INV-04` | A requested execution profile MUST NOT be silently downgraded or reported as successfully executed at a lower profile. | [Profile Execution Semantics](#profile-execution-semantics) |
| `INV-05` | The Coordinator MUST NOT replace a required independent worker. | [Profile Execution Semantics](#profile-execution-semantics) |
| `INV-06` | Completion MUST require terminal envelopes for required workers and passed fan-in. | [Stage Completion and Fan-In](#stage-completion-and-fan-in) |
| `INV-07` | Runtime closure MUST be recorded before a run is closed or a new lifecycle run starts. | [Worker Runtime Closure](#worker-runtime-closure) |
| `INV-08` | Durable workflow artifacts MUST be stored under the execution repository's `.thoughts/<WORK-ITEM-ID>/`. | [Durable Artifact Root](#durable-artifact-root) |
| `INV-09` | Every material claim MUST identify evidence, confidence, uncertainty, and status. | [Evidence and Artifact Minimums](#evidence-and-artifact-minimums); [Claims Contract](claims.md) |
| `INV-10` | A decision is not approval; an action MUST have an authorizing decision and required gate. | [Evidence and Artifact Minimums](#evidence-and-artifact-minimums); [Claims Contract](claims.md) |
| `INV-11` | In-scope Code Review findings MUST return to implementation and review without requiring new approval. | [Delivery Code Review Loop](#delivery-code-review-loop) |
| `INV-12` | A handoff MUST report the actual profile, worker outcomes, limitations, artifact status, and a human-readable next action. | [Stage Completion and Fan-In](#stage-completion-and-fan-in); [Human-Readable Handoff](#human-readable-handoff); [Pilot Conformance Checklist](#pilot-conformance-checklist) |
| `INV-13` | An explicitly named path MUST be verified as a path before its existence, contents, or configuration status is reported. | [Explicit Path Verification](#explicit-path-verification) |
| `INV-14` | A current explicit user decision or constraint MUST be treated as authoritative, MUST override a historical worker conclusion, and MUST NOT be reopened as an unresolved decision. | [Authoritative Run Inputs](#authoritative-run-inputs) |
| `INV-15` | Every material detail supplied by the user MUST be preserved, classified, and either used by the workflow or explicitly recorded as unavailable, conflicting, or out of scope. | [Context Preservation and Classification](#context-preservation-and-classification) |
| `INV-16` | A worker wait timeout MUST NOT be treated as worker failure or authorize closing an active worker. | [Worker Wait and Termination Semantics](#worker-wait-and-termination-semantics) |
| `INV-17` | A portable implementation handoff MUST be self-contained, approval-gated, and based on repository identity and revision rather than source-environment paths. | [Portable Implementation Handoff Contract](portable_implementation_handoff.md) |
| `INV-18` | Material delivery changes MUST pass a strict Code Review covering relevant behavior paths, boundaries, scope, and coverage before validation is accepted. | [Delivery Code Review Loop](#delivery-code-review-loop) |
| `INV-19` | A portable implementation handoff MUST be created only for a cross-session or cross-environment transfer, or an explicit user request. | [Portable Implementation Handoff Contract](portable_implementation_handoff.md) |
| `INV-20` | Diagnosis and fix-design MUST pass the gate before clarification. | [Gate](#evidence-to-hypothesis-gate) |
| `INV-21` | Clarification MUST report executed checks. | [Gate](#evidence-to-hypothesis-gate) |
| `INV-22` | Local reproduction informs the current-code fix. | [Parity](#production-parity-prioritization) |
| `INV-23` | Planning MUST distinguish implementation-plan work from a true planning blocker. | [Planning Readiness and Implementation Work](#planning-readiness-and-implementation-work) |
| `INV-26` | Record why the playbook matches primary evidence and goal. | [Playbook Selection](#playbook-selection) |
| `INV-24` | Barrier before edits. | [Barrier](#delivery-activation-and-completion-barrier) |
| `INV-25` | Delivery gates and closure required. | [Barrier](#delivery-activation-and-completion-barrier) |
| `INV-27` | Initialization MUST load only the selected playbook and core contracts; other framework documents are loaded only when needed. | [Document Classification](#document-classification) |
| `INV-28` | Assigned worker inputs MUST be reconciled with `inputs_consumed` before accepting the result. | [Input Delivery and Consumption Gate](#input-delivery-and-consumption-gate) |
| `INV-29` | Ready independent workers MUST run in parallel when runtime capacity exists; duplicate investigation requires a recorded discrepancy. | [Parallelism Semantics](#parallelism-semantics) |
| `INV-30` | A managed worktree of the declared repository MUST be the source checkout, while durable artifacts remain under the declared repository path. | [Durable Artifact Root](#durable-artifact-root) |
| `INV-31` | After delegation, the owning technical worker MUST perform the assigned investigation; the Coordinator may repeat it only for a recorded discrepancy. | [Stage Completion and Fan-In](#stage-completion-and-fan-in) |
| `INV-32` | Every delegated worker MUST use its policy model and effort; stop if the provider cannot apply them. | [Profile Execution Semantics](#profile-execution-semantics) |
| `INV-33` | A final handoff MUST reconcile durable artifact state with fan-in, runtime closure, worker outcomes, and engineering outcome before release. Evaluation runs additionally reconcile declared metrics and timing. | [Final Handoff Reconciliation](#final-handoff-reconciliation) |
| `INV-34` | A remediation run sharing an execution repository with another active run MUST use an isolated managed worktree and run artifact root. | [Concurrent Run Isolation](#concurrent-run-isolation) |
| `INV-35` | Every worker activation MUST include a compact value/source/authority manifest for its assigned Input IDs. | [Input Delivery and Consumption Gate](#input-delivery-and-consumption-gate) |
| `INV-36` | A terminal work record MUST retain the required finalization fields, and the final answer MUST reproduce their canonical values without relabeling them. | [Final Handoff Reconciliation](#final-handoff-reconciliation) |
| `INV-37` | A terminal work record MUST pass the packaged framework validator before the handoff is released. | [Final Handoff Reconciliation](#final-handoff-reconciliation) |
| `INV-38` | A new run MUST start from fresh current-run artifacts; only an explicit continuation may reuse the current record. Evaluation telemetry is required only for declared evaluation runs. | [Run Identity and Continuation](#run-identity-and-continuation) |
| `INV-39` | Native dispatch MUST prove the configured model and effort; record provider-observed values or an explicit unavailable marker. | [Profile Execution Semantics](#profile-execution-semantics) |
| `INV-40` | Delegated workers MUST start in fresh context and MUST NOT repeat Coordinator initialization. | [Worker Contract](#worker-contract) |
| `INV-41` | Explicit current-run skill or plugin enable/disable directives MUST be propagated to every worker and correction turn. | [Authoritative Run Inputs](#authoritative-run-inputs) |
| `INV-42` | Feature Delivery MUST inventory and review Jira attachments and every declared asset source before planning readiness. | [Feature Delivery Asset Gate](../playbooks/feature_delivery.md#asset-inventory-and-review-gate) |
| `INV-43` | Every Jira-backed run MUST reconcile related-work and attachment coverage before downstream analysis or fan-in. | [Work-Item Read Contract](#work-item-read-contract) |

---

# Human Control Model

The engineer owns scope, decisions, approvals, and interpretation of results. An approval is explicit only when its
type, owner, scope, and recorded decision or plan are clear. One approval may cover more than one type only when that is
recorded explicitly.

| Approval type | Controls | Required for current playbooks |
| --- | --- | --- |
| `scope` | Expanding the declared work item, repositories, operational target, or non-goal. | Conditional: every playbook when the proposed work exceeds its declared scope. |
| `design` | Selecting a material solution, architecture, security posture, or rollout alternative. | Conditional: every playbook when a material decision remains after investigation. It may be combined with implementation approval. |
| `implementation` | Source, configuration, or other remediation changes in the approved plan. | Required: every playbook before `lifecycle: remediation`. |
| `release` | Deployment, cutover, production configuration, or other external operational write. | Conditional: every playbook when its plan includes such an action; implementation approval alone is insufficient. |

```text
User -> scope approval (when needed) -> planning -> design approval (when needed)
     -> implementation plan -> implementation approval -> remediation
     -> independent review -> validation -> release approval (when needed) -> handoff
```

Planning is read-only. An approved design is not implementation approval, and implementation approval is not release
approval.

## Authoritative Run Inputs

Run prompts may contain both authoritative user inputs and unverified investigation hints. They are different kinds of
input:

| Input | Required behavior |
| --- | --- |
| Confirmed user decision or constraint | Treat it as the current decision or constraint. Do not ask the user to confirm it again or replace it with an alternative. |
| Investigation hint, hypothesis, or topology guess | Test it against source, runtime, and work-item evidence. It may be corrected or rejected. |

Workers may explain the technical consequences of an authoritative input and may report direct evidence that makes it
inconsistent with the observed system. They must not silently override it or convert it into a clarification question.
If the user must deliberately change the decision, present the conflict and ask for a new decision explicitly.

A statement such as “FanMgmt is the source of truth for comparison scenarios” is an authoritative comparison rule when
it appears in the confirmed-decisions section or run constraints. It means the workflow must treat FanMgmt's result as
the expected baseline and investigate why the rules engine differs; it must not ask whether FanMgmt rows should instead
be merged, discarded, or treated as duplicates unless the user explicitly requests that decision.

An explicit current-run skill or plugin enable/disable directive is also an
authoritative run constraint. The Coordinator MUST record it and include it in
every delegated worker packet, including fresh-context activations and
correction turns. A worker MUST NOT load, invoke, or reactivate a disabled skill
or plugin. When no explicit directive exists, normal provider and skill trigger rules apply.

## Context Preservation and Classification

All user-supplied context is workflow input. The Coordinator must not discard material
details because they do not fit the first obvious field or because they are not yet verified.

Classify each material detail as one or more of:

- an authoritative decision or constraint;
- an observed report or requested outcome;
- an unverified hypothesis, hint, or topology assumption;
- a supporting artifact, reference, or data source;
- an ambiguity or conflict requiring reconciliation; or
- unavailable or out of scope.

Map the detail to a canonical field when one exists. Otherwise preserve it in the run's additional context and work
record's Input Register with its source and classification. Use `Unknown` only when the information is genuinely
unavailable; do not use it to erase information the user supplied. If inputs conflict, preserve both statements,
identify the conflict, and resolve it through evidence or an explicit user decision. Never silently drop, rewrite, or
replace user context.

The run request may contain context before or after its formal fields. The Coordinator must read all of it and map
material inputs to the canonical run fields. The user must not be required to repeat that information in another
section.

Historical artifacts, including prior plans, work records, and worker conclusions, are supporting evidence by default.
A current explicit user decision or constraint overrides a historical worker conclusion. A statement in a historical
artifact is authoritative only when current user input or an explicitly identified approved decision adopts it. A
worker-created hypothesis may recommend a seam or action, but MUST NOT become a mandatory gate, approval, or user
requirement without supporting evidence and a recorded decision.

The current-run input manifest is the durable source of truth for supplied context, decisions, constraints, and named
supporting artifacts. Live Sentry or runtime observations may add evidence, but MUST NOT replace a supplied current-run
artifact or change its authority classification. A run that contains both supplied artifacts and live evidence MUST
preserve both sources and record any conflict for reconciliation. The manifest and its content hash MUST be persisted
under the active run root before worker activation.
Live runtime evidence is additive unless the user explicitly selects live-only analysis.
The persisted manifest is named `run_inputs.json`.

## Repository Code Scope and Supporting Materials

Start each workflow from the main checkout root. For a monorepo, the workflow MUST start from the monorepo root; resolve
the execution repository and durable-artifact root to that location. A nested project directory is a code scope, not a
second execution repository. The prompt need not repeat an unambiguous current execution repository.

Classify a supplied source-code root or project path with `Classification: code scope`. Resolve one primary code scope
before searching code, using the supplied path or the work item's evidence. Begin there; do not search or inventory the
whole monorepo by default. A code scope sets a search boundary; it is not a supporting artifact and MUST NOT be
recursively inventoried as assets.

Search relevant code and expand into another project or repository only when the issue, user context, or evidence gives
a reason. Record why the scope expanded. Additional code scopes remain code inputs, not asset sources.

Each agent MUST follow applicable repository instructions. Before code inspection, planning, or changes, obtain missing
`AGENTS.md` guidance using explicit candidate paths in the target directory and its ancestors up to the source checkout
root. Use guarded reads to check existence and read each exact candidate without a separate filename listing.
Never discover these files with a recursive repository-wide search. Retain checked directories, absent files,
and complete instruction reads in the current agent's context. When scope expands, check only new ancestor directories.
Reuse complete guidance already available to that agent; repeat checks or reads only for changed paths or instructions,
missing or truncated content, or context lost after compaction. A parent or another worker reading a file does not
deliver its contents to a fresh worker; a locator or summary alone is insufficient. Issue-only context recovery and
workflow-artifact work do not initiate additional source-instruction discovery. Honor explicit instruction-read
requirements. A guide listing possible project paths does not require loading every project's instructions.

Classify separately supplied product evidence such as specifications, logs, screenshots, recordings, or payloads with
`Classification: supporting artifact`. They may relate to the code but remain separate from source-code scope.
Register each path in `run_inputs.json` and inventory its contents under the selected playbook. For a supporting
directory, list its files and symlinks recursively, including hidden entries, in the playbook's inventory or evidence
artifact. Review the listed items or record why review is incomplete.
For Feature Delivery, directly supplied supporting artifacts require inventory. Use `Asset source: true` to declare
additional sources that the gate cannot infer. Do not set it on a code-scope input.
A code-scope input marked as an asset source is a conflicting classification and MUST be corrected before the
asset gate runs.

The Coordinator MUST classify supplied materials from their stated purpose or a bounded outline/content inspection;
the user need not provide routing instructions or classification labels. A filename or generic supporting-artifacts
heading alone is insufficient. Instructions on how to perform code, test, build, infrastructure or repository work use
`Classification: engineering guidance`, their purpose and access status. Task evidence, requirements and acceptance
evidence retain the asset gate, including in mixed-purpose documents. Do not mark engineering guidance as
`Asset source: true` or require its review for the early asset gate. A legacy asset marker does not change its
engineering purpose. Confirm readability without loading the full document; preparation preserves local file snapshots
and hashes. Carry Input IDs and snapshot references through assignments. An assigned engineering question, including
source investigation during planning, triggers reading only
relevant sections; reuse complete sections already in that worker's context. Issue-only workers may leave guidance
deferred with that disposition. Documenter consumes accepted findings and references unless its task needs a section.
Do not copy a whole guide into each payload or claim deferred content was reviewed. This applies to every playbook.

A previous session or workflow backup may be used for decision history only when the current user identifies and
authorizes that exact source. Register it as `Classification: decision continuity`, not a product asset source by
default. Preserve its Input ID and selected-source provenance in the continuity ledger.

### Scoped Document Review

When an input identifies a document section, review that section and its relevant visual content. Images elsewhere on
the page do not by themselves make the selected section unreviewed. Record the section reviewed and any material
uncertainty. Review independently supplied or relevant images and report the scope actually reviewed.
Record why each relevant source or attachment group was included or excluded in the existing selection notes.
On recovery, explain any scope change. Group equivalent exclusions and link the inventory instead of copying it.

## Input Delivery and Consumption Gate

Initialization MUST assign a stable Input ID to every material Input Register entry. Before activating a worker, the
Coordinator MUST record the Input IDs relevant to that worker in its `inputs` and Worker Execution Ledger entry. This
mapping is internal bookkeeping and does not require user approval.

When recovering an older work record without Input IDs, assign IDs before activating new workers. Preserve existing IDs
and never renumber them after a worker has referenced them.

Every result envelope MUST reference the Input IDs actually used in `inputs_consumed`. When a canonical Input ID and a
resolved artifact path identify the same delivered input, a stage-specific validator MAY accept either representation,
but the activation packet MUST deliver both. Before accepting a terminal
result, the Coordinator MUST reconcile assigned and consumed inputs. An assigned authoritative decision or constraint
that is neither consumed nor explicitly recorded as unavailable, conflicting, or out of scope makes the result
incomplete. Return the worker once with the missing Input IDs; never ask the user to repeat the underlying information.
If the worker cannot consume them, preserve the partial result and record the concrete runtime or access limitation.

Before preparation, the Coordinator MUST verify each supplied path's type and access. For separately supplied
supporting files, folders, URLs, or attachments, confirm their contents can be delivered to the assigned worker. For a
code-scope directory, verify the project or repository root and search relevant code without reading or inventorying
every file beneath it. Keep the original locator in `Source or path` and record the access result in that input row's
`Status`; do not leave an inaccessible supporting artifact marked only `Registered`. If access fails, record the
attempted route and which question or conclusion it limits, then tell the user promptly. Continue only if evidence can
support a useful bounded result; otherwise stop for the indispensable input. A name, link, or
attachment count does not prove that its contents were reviewed.
Complete initial access-status updates in the source manifest before preparation hashes it. After preparation,
`run_inputs.json` is frozen; do not edit it or replace its recorded hash. Record later access observations in the
current-run evidence and work record, referencing the original Input IDs.

Supporting inputs may be unused only when the worker records why they were irrelevant to its declared responsibility.
The gate checks information flow; it does not require every worker to consume every run input.

When the user requires a source review, set `Required review: true` on that source's manifest row.
Use one exact URL or absolute path per item in the user's Markdown `Required evidence` list. Quote paths with spaces
in backticks. During preparation, automatically mark each uniquely matched input before freezing the manifest. If
preparation returns `required_review_warnings` for unmatched or ambiguous items, continue with the available evidence
and record what remains unreviewed and which conclusions it limits. Keep the frozen manifest intact on ordinary
continuation.
Where the report checks required reviews, record one evidence row per marked Input ID. Use the exact registered locator,
a distinct Evidence ID, and status `Reviewed`, `Partially reviewed`, `Not reviewed`, or `Unavailable`. Record what was
learned or attempted and, for incomplete coverage, which conclusion is limited. Keep optional references outside this
check.

A mistaken quoted assignment draft may be corrected before activation. Treat its superseded path as draft data only
when the correction and absence of intervening operations are verifiable; actual reads, writes, and active assignments
remain subject to the context boundary.
The Coordinator MUST also reconcile the worker's activity with its assigned context. Unassigned memory or historical
material that appears in an artifact, citation, claim, hypothesis, decision, or result envelope fails
`context_conformance`; that result MUST NOT enter fan-in. Automatically injected or otherwise required memory is not
evidence and remains quarantined; if it influences a worker result, fail `context_conformance`.
A forbidden read in the provider trace requires a fresh worker: a same-worker correction cannot erase its context.
For an output or envelope mistake without a forbidden read, return the same worker once for current-run reverification.
Apply [Worker Response Corrections](#worker-response-corrections) to the corrected assignment and result.
A provider-completed task
with a rejected result is eligible for one replacement when clean isolation requires it: use the worker-runtime
guard's activation mode with its saved rejected trace and a fresh native terminal status observation.
Use `--rejected-trace` with the activation bundle, corrected assignment and dispatch file. The guard resolves the
handle, latest dispatch and status from current-run evidence, and blocks if it is absent, stale or mismatched.
One command validates eligibility and emits the corrected launch;
it records the single recovery authorization against that dispatch hash. A separate replacement-transition check
is read-only eligibility validation; it does not consume the attempt or authorize ordinary activation. An activation
blocked by missing recovery options remains eligible for the complete corrected-activation command.
Before each guarded Documenter dispatch, preserve the current packet in a content-addressed snapshot whose hash is
bound to the dispatched instructions and receipt. For a rejected Documenter result, validate the snapshot and recheck
the normal pre-handoff gates against it; preserve the rejected packet and restore the snapshot before the replacement.
Never treat rejected Documenter edits as accepted. If complete instruction delivery could not be established, the
recovery guard may identify the snapshot from one uniquely matched guarded dispatch and its paired partial read; this
does not establish delivery or accept the result. Missing, ambiguous, altered, or unpaired evidence remains blocked.
Older dispatches without a snapshot remain subject to the existing recovery checks.
Preserve the rejected
evidence and run identity, and activate a fresh handle with the same guarded envelope and typed inputs. Completion
alone never permits replacement; active tasks remain protected. Correction and replacement share one recovery
attempt per rejected stage. If clean isolation cannot be
enforced, preserve the partial result as contaminated evidence, record the control failure, and stop at an incomplete
outcome. Worker self-attestation alone does not pass this gate.

The Coordinator MUST try the supported provider thread-read/export route before declaring a trace unavailable, and audit
its tool trace before fan-in when exposed. Record the attempted route and concrete error or operation absence. Run the
packaged worker-runtime validator with `--trace <current-run-trace.json>` and treat any `forbidden_context_reference:*`
or `context_conformance_failed` result as contaminated evidence. A trace that cannot be obtained is
`context-unverified`; do not report the result as independently audited. For Pilot Standard Sentry and TechOps planning,
a result may continue as context-unverified after a recorded retrieval attempt fails or the operation is absent, when
every other contract gate passes; trace-unavailable evidence is never stronger than self-attestation. The trace audit
covers unauthorized memory and session-log reads, and work-item archives in `archive/` or existing `runs/`. A source
may be read only when the current user identified and authorized it in the run inputs. Automatically injected other
memory files grants no authority, and an empty search still fails the gate.

Every activation packet MUST include a compact input manifest for each assigned Input ID: the short value or fact, its
source, its authority classification, and the expected use or disposition. Assigning an ID without passing its value is
not input delivery. A worker may record an assigned input as unavailable or out of scope only when the packet includes
the input and the worker records the concrete reason it could not use it.

When an input names a relative framework artifact, the activation packet MUST preserve that user-supplied reference and
also include its verified canonical resolved path. A worker must not report the relative reference unavailable when the
resolved artifact was delivered.

## Worker Response Corrections

For a response-format correction, finish the remaining authorized work from the original assignment. Reuse valid
completed work, avoid repeating completed side effects, and report any genuine blocker. A valid response alone does
not establish task completion.

Findings from a valid planning review are design work. They do not consume response or runtime repair attempts.
The Coordinator returns in-scope gaps to the design owner for a focused revision and independent re-review.
Check the changed paths and their acceptance cases. Continue while findings close or evidence identifies a distinct
uncovered path. If findings repeat without progress or a required decision remains, record the unresolved issues,
withhold readiness and follow the playbook's partial or blocked handoff. Never ask the Documenter to fix the design.

For a revision or replacement, identify the failed check and the conclusions it affects. Reuse verified current-run
evidence and unchanged decisions. Revisit only changed inputs, invalidated conclusions and their dependent checks.
A rejected response cannot establish a fact or replace an accepted result.

On re-review, close your own resolved review actions with the same IDs and cite the new evidence. Leave future
implementation and validation work open. Follow the [ownership rules](claims.md) for corrections to accepted rows.

## Evidence-to-Hypothesis Gate

A diagnosis or fix-design worker MUST pass this gate before returning
`needs_input`, `blocked`, or a result that would make the parent workflow enter
`awaiting_input` with reason `clarification_required`.

1. Consume every available user-supplied fact, decision, hint, and supporting
   artifact. List the paths or facts actually used in `inputs_consumed`. If an
   input cannot be read, record the access failure and its owner.
2. Perform bounded repository, contract, test, runtime, or artifact discovery
   when that evidence can reduce the uncertainty. Use relevant, authorized
   read-only tools, such as logs, database records, or execution history, when
   they can be queried safely and narrowly. Do not request evidence that the
   worker can obtain or evaluate with the available inputs and tools.
3. Record confirmed facts with evidence references and confidence.
4. Record the strongest current hypothesis, its supporting evidence, confidence,
   and remaining uncertainty. If no defensible hypothesis is possible, explain
   why the available evidence cannot support one.
5. Execute the smallest safe falsification check or feedback loop that can
   confirm or reject the hypothesis. Record the command, function, fixture,
   artifact comparison, or other concrete check and its result in
   `checks_performed`. A proposed check is not a performed check. If any safe
   authorized local or repository check is available, run it before requesting external
   evidence. Continue with a specific, feasible check that could materially
   change the conclusion when it fits the current scope; record why a material check cannot be performed.
6. Record feasible options and a recommendation when a technical or design
   choice remains. Ask for a business, scope, ownership, or
   incompatible-alternatives decision only when bounded discovery cannot resolve it.
7. State the next action in plain language, including who acts, where the action
   occurs, and what result completes it. If user input is needed, request the
   specific code path, identifier, access, or evidence and how to obtain it when
   known. Do not assume the user needs to ask a separate service owner.

Treat the engineer running the workflow as the task owner. For in-scope work, inspect the available repositories,
identify the normal development path, and establish an isolated fixture when needed and authorized. Do not ask who
owns the code or hand off engineering work solely because it crosses a repository or team boundary. If a required
decision, access, or evidence is unavailable, state the specific gap and its effect, and ask only for what resolves it.
Task ownership does not establish repository access or authorize restricted operations.

One supported hypothesis is sufficient for a simple issue. Record ranked
alternatives when the evidence supports more than one credible explanation.

During planning, run an authorized unit or integration test only when an existing focused command can confirm or reject
a leading hypothesis, identify the owning boundary, or change plan readiness. Before running it, record the hypothesis,
the expected discriminating outcomes, how each outcome changes the disposition, and a bounded executable-availability
check. An existing explicit user authorization for that test may be reused. Otherwise, as soon as the need is known,
the worker gives the Coordinator the exact command, working directory, purpose, expected outcomes, and material side
effects. The Coordinator asks the user for that specific test under the Interactive Decision Gate while independent work
continues. An unanswered request is not approval. If approved after preparation, record the exact question and answer
with `--record-user-decision`; do not change the frozen input manifest. The Coordinator may execute that exact command
on the worker's behalf. Record the Decision ID, command, working directory, source revision, exit status, and relevant
result in a current-run artifact before returning it to the owning worker. This narrow exception does not authorize
other Coordinator analysis, delivery testing, or product builds. On recovery, inspect the exact recorded decision and
result through the permitted recovery path, using the archive manifest if needed. Apply the playbook's recovery checks;
reuse a completed result only if allowed and its command, source revision, and inputs still apply. Do not repeat a
completed check solely because recovery restarted, or silently repeat a check whose completion is unknown. If a fresh
check is needed, apply the authorization rule again. If the user declines, record the limitation and continue
independent work; keep a required
unresolved decision open. An explicit restriction or refusal remains authoritative unless the user later changes it. If
the command only confirms behavior already established by source or event evidence, or its required runner is known to
be unavailable, defer it to the implementation plan. Do not repair the test environment, install tools, or run a broader
suite for triage. Put reproduction and focused regression checks in the implementation plan instead.
Include a full suite only if the user specifically requested it. A source or artifact comparison may satisfy the
planning feedback loop.

The Coordinator MUST reject an incomplete clarification result. A result is
incomplete when it only asks for more data, says that the root cause is unknown,
repeats `Unknown` without explaining why, or gives an internal instruction
without a hypothesis, an executed check, or a concrete next action. It is also
incomplete when `checks_remaining` contains an authorized safe local check that the worker
could have run. The Coordinator must request continuation from the worker when
possible. If the worker cannot continue, preserve its partial result and
report the runtime or access limitation; do not present the incomplete result
as a successful diagnosis or a useful clarification brief.

---

# Pilot Tool IDs

These provider-neutral tool IDs cover the current pilot workflows. Providers map them to concrete capabilities.

| Tool ID              | Meaning                                                                 |
| -------------------- | ----------------------------------------------------------------------- |
| `work_item_read`     | Read normalized work-item and directly related discussion context.      |
| `work_record_read`   | Read the durable work record.                                           |
| `work_record_write`  | Append or update the durable work record.                               |
| `repository_read`    | Read repository files and metadata.                                     |
| `repository_search`  | Search repository content and symbols.                                  |
| `history_read`       | Inspect repository history and change context.                          |
| `dependency_inspect` | Inspect manifests, lockfiles, references, and dependency relationships. |
| `security_scan`      | Run or query a configured security scanner and preserve its result.     |
| `artifact_write`     | Write a durable analysis, design, decision, or validation artifact.     |
| `repository_write`   | Make an approved repository change.                                     |
| `build_run`          | Run the destination or source build.                                    |
| `test_run`           | Run tests or validation commands.                                       |
| `diff_review`        | Inspect and assess a change set.                                        |
| `runtime_observe`    | Inspect runtime, deployment, logs, metrics, traces, health signals, or scoped read-only database state. |

The tool list is an allowlist. A worker may not use an unlisted tool merely because the provider exposes it.

---

# Work-Item Read Contract

`work_item_read` is a read-only capability at the provider seam. A provider
adapter may use a connected work-item or related-discussion read tool, or supplied artifacts, but workers
consume the same normalized result.

Each request preserves:

| Field | Required | Meaning |
| --- | --- | --- |
| `identity` | Yes | Exact source identity, or a bounded discovery target when identity is missing. |
| `scope` | Yes | One or more of `item`, `hierarchy`, `selected_links`, `history`, or `write_metadata`. |
| `requiredness` | Yes | `required` when the source is indispensable; otherwise `optional`. |
| `selection_reason` | Conditional | Why hierarchy, links, or history were selected beyond the issue itself. |
| `freshness` | Conditional | Required freshness boundary when the conclusion depends on current source state. |

Each result preserves:

| Field | Required | Meaning |
| --- | --- | --- |
| `state` | Yes | One of the shared retrieval states below. |
| `work_item` | Conditional | Normalized work item when the requested source data is available. |
| `assets` | Conditional | Selected attachment/reference-asset inventory. History results retain an explicit list; if assets were not requested, record that limitation instead of implying an empty collection. |
| `related_context` | Yes | Inventoried related records with stable identifiers, relationship types, and explicit read/disposition states. |
| `evidence` | Yes | Source locations, observed values, authority, status, redaction, and limitations. |
| `source_updated_at` / `source_version` | Conditional | Source freshness metadata when supplied by the provider. |
| `retrieved_at` | Yes | Time the adapter obtained the result. |
| `limitations` | Yes | Missing, restricted, stale, partial, or otherwise constrained data. |

Retrieval states are evidence states, not workflow states:

| State | Meaning | Required handling |
| --- | --- | --- |
| `complete` | Requested data was retrieved with the required fields and scope. | It may support claims subject to normal evidence rules. |
| `empty` | A valid collection query returned no matching records. | Report zero matches; do not call the source unavailable. |
| `not_found` | A stable source identity was queried and no record exists at that identity. | Preserve the identity; do not substitute a similarly named record. |
| `unavailable` | The source, connector, or required operation could not be reached. | Record the attempted operation and impact. |
| `permission_denied` | The source rejected access to the requested scope or operation. | Preserve the denied scope; do not infer its contents. |
| `partial` | Required fields, links, history, pagination, or related context could not be fully retrieved. | Identify the missing portion; do not claim complete context. |
| `stale` | The result predates the required freshness boundary or was reused from cache. | Include its timestamp; do not present it as current. |
| `conflict` | Source observations or source and current evidence disagree materially. | Preserve both observations and reconcile before relying on the claim. |

An adapter must not silently broaden scope, substitute a similar identity, or
expose a write operation through `work_item_read`. `write_metadata` is a
read-only preparation scope and is valid only for an explicitly approved
external action. Source-specific integrations define how their provider maps
onto this contract; they do not change the shared worker or workflow states.

Before assigning scope or ownership, read the parent when one is identified and accessible, and check available
related-work references for overlap or dependencies. When a related-work question can change the outcome, use bounded
discovery and inspect current details of plausible matches. Follow [Scoped Document Review](#scoped-document-review).
Record search scope, selected sources and limitations;
no matches in a filtered search does not establish that the whole collection is empty. When a sufficient scoped search
finds no relevant matches, continue without inventing a dependency. If missing coverage could change the outcome,
preserve the uncertainty rather than claim absence. A complete related-item inventory is required only when the question
or selected playbook requires complete coverage. Do not use an arbitrary item-count cutoff as proof of absence.
Reused or recovered results must meet the same relevance, completeness and freshness requirements.
If a material user-owned decision remains, ask and pause under the Interactive Decision Gate.

Apply the selected source integration's retrieval and coverage policy. For Jira, use the
[Jira read path](../integrations/jira.md#read-path) and [context recovery
order](../integrations/jira.md#context-recovery-order).
The normalized result MUST preserve incomplete scope and limitations; neither source-specific retrieval nor connector
routing changes the shared worker or workflow states.

## Worker Handoff

The work-item context worker MUST preserve one normalized `work_item_read`
request/result pair in its context artifact. The pair MUST conform to this
contract before downstream workers are activated. The canonical provider-neutral
offline shape is [`tests/fixtures/work_item_read_contract.json`](../tests/fixtures/work_item_read_contract.json).

Downstream workers MUST consume that normalized artifact for work-item context.
They may perform a new read only to resolve a recorded discrepancy, satisfy a
newly selected scope, or meet an explicit freshness requirement; the new read
updates the artifact and remains normalized.

---

# Work Item Contract

Every workflow begins with a normalized work item. The source may be Jira, another work tracker, a document, or manual
input.

| Field                 | Required    | Description                                                              |
| --------------------- | ----------- | ------------------------------------------------------------------------ |
| `id`                  | Yes         | Stable identifier within the source system.                              |
| `source_system`       | Yes         | Jira, GitHub Issues, Linear, Markdown, or another source.                |
| `type`                | Yes         | Story, bug, task, incident, upgrade, vulnerability, or other.            |
| `title`               | Yes         | Short statement of the requested outcome.                                |
| `description`         | Yes         | Available problem or request context.                                    |
| `acceptance_criteria` | Recommended | Conditions supplied by the requester.                                    |
| `priority`            | Recommended | Source priority or urgency.                                              |
| `status`              | Recommended | Current source-system status.                                            |
| `links`               | Optional    | Related work items, pull requests, documents, dashboards, and incidents. |
| `repositories`        | Optional    | Source, destination, or affected repositories.                           |
| `constraints`         | Optional    | Runtime, ownership, compliance, release, or timing constraints.          |

Missing fields become explicit unknowns. They are never silently invented.

## Playbook Selection

Before activating a worker graph, the Coordinator MUST record the primary evidence, primary goal, selected playbook,
and closest alternative considered. The selection must explain why the chosen playbook fits better than the alternative.
This is a classification record, not another user input or approval gate.

---

# Workflow Run Contract

Each run records:

| Field          | Description                                                                          |
| -------------- | ------------------------------------------------------------------------------------ |
| `run_id`       | Unique identifier for this execution.                                                |
| `evaluation_run_id` | Unique experiment identity for comparing this evaluated run.                 |
| `work_item_id` | Identifier of the normalized work item.                                              |
| `playbook`     | Canonical playbook identifier.                                                       |
| `playbook_version` | Version from the selected playbook's front matter.                              |
| `framework_commit` | Full framework Git commit and clean or dirty status.                             |
| `plugin_package` | Installed plugin name/version.              |
| `provider_runtime_view` | Optional provider runtime configuration path, or `Not provided`.      |
| `provider_configuration` | Resolved provider-definition source and status; must not be inherited or guessed. |
| `prompt_template_revision` | Canonical prompt template path, version, and conformance result.          |
| `role_policy_baseline` | Provider role-policy baseline ID or `Not applicable`.                         |
| `provider`     | Execution provider and provider/model configuration reference.                       |
| `profile`      | Requested execution profile selected for this run.                                  |
| `lifecycle`    | Maximum run scope, such as `planning` or `remediation`.                              |
| `activated_profile` | Profile whose worker graph actually started; `None` if no graph started.          |
| `executed_profile` | Profile whose required workers and fan-in completed; `None` if no profile completed. |
| `profile_status` | `requested`, `in_progress`, `executed`, `not_executed`, or `blocked`; `not_executed` means no graph started. |
| `mode`         | Discovery, investigation, delivery, stabilization, review, or another declared mode. |
| `effort`       | Quick, standard, or deep.                                                            |
| `state`        | Current workflow lifecycle state.                                                    |
| `engineering_state` | What has been established about the work item, independently of workflow outcome. |
| `workflow_outcome` | `completed`, `incomplete`, or `blocked`; whether the selected graph actually finished. |
| `engineering_outcome` | `solved`, `partially_solved`, `plan_only`, `blocked`, or `incorrect`. |
| `workers`      | Selected workers and their dependencies.                                             |
| `gates`        | Required conditions and their status.                                                |
| `artifacts`    | Durable outputs produced during the run.                                             |
| `next_action`  | The smallest safe next action.                                                       |
| `owner`        | Person or team responsible for the current state.                                    |

---

# Worker Contract

Each worker must have a stable identifier and an explicit execution profile.

A delegated worker starts in fresh provider context after Coordinator initialization. Its activation packet begins
with `Coordinator initialization: complete`, and it MUST NOT run the launcher, package preflight, or run preparation.
When the provider runtime does not expose a named `agent_role` or `agent_path`, the prepared hashed role envelope MUST
be included unchanged before the typed assignment and becomes the binding-delivery evidence. If provider metadata is
present, it MUST match the selected binding. The prepared runtime guard validates the envelope before activation.

| Field              | Required           | Description                                                                                                          |
| ------------------ | ------------------ | -------------------------------------------------------------------------------------------------------------------- |
| `id`               | Yes                | Unique worker identifier within the workflow run.                                                                    |
| `role`             | Yes                | Canonical role identifier.                                                                                           |
| `mode`             | Yes                | Mode in which this worker operates.                                                                                  |
| `effort`           | Yes                | Provider-neutral worker depth: quick, standard, or deep. It does not select the provider model or reasoning setting. |
| `skills`           | Yes                | Canonical skill identifiers selected for this worker.                                                                |
| `tools`            | Yes                | Allowed concrete tool identifiers. An empty list means no tools are available.                                       |
| `model_profile` | Yes for AI workers | Internal capacity class; not a normal run input. |
| `inputs`           | Yes                | Input Register IDs and artifacts assigned before activation.                                                         |
| `outputs`          | Yes                | Artifacts or decisions the worker must produce.                                                                      |
| `depends_on`       | Yes                | Worker or gate dependencies. Use an empty list when none exist.                                                      |
| `parallelism`      | Yes                | `sequential`, `parallel`, `conditional`, or `continuous`.                                                            |
| `approval`         | Yes                | Whether human approval is required before the worker proceeds or publishes side effects.                             |
| `exit_criteria`    | Yes                | Evidence-based condition for completion.                                                                             |
| `failure_behavior` | Yes                | How errors, uncertainty, missing inputs, and blocked work are recorded.                                              |
| `usage`            | Recommended        | Provider-reported execution usage, such as input/output tokens, duration, or credits. Unknown values remain unknown. |

Provider-reported usage is observational metadata, not a worker input. A provider adapter may populate it after
execution. Workers must not estimate credits when the provider does not expose them.

## Worker Result Envelope

Every worker returns one compact result envelope in addition to its durable artifacts. The envelope is the unit consumed
by the Orchestrator at fan-in.

| Field              | Required    | Description                                                     |
| ------------------ | ----------- | --------------------------------------------------------------- |
| `worker_id`        | Yes         | Worker that produced the result.                                |
| `worker_handle`    | Coordinator | Exact provider-returned handle joined to the result after activation. |
| `outcome`          | Yes         | One of the shared worker outcomes.                              |
| `summary`          | Yes         | The worker's unique contribution in a few sentences.            |
| `inputs_consumed`  | Yes         | Assigned Input IDs and artifacts used, with disposition for assigned inputs not used. |
| `outputs_produced` | Yes         | Artifacts, decisions, or validation results produced.           |
| `checks_performed` | Conditional | Checks actually run and results for diagnosis or fix design.    |
| `checks_remaining` | Conditional | Unavailable or external checks and why they remain.             |
| `evidence_refs`    | Recommended | Evidence IDs or sources supporting or challenging the result.   |
| `claim_refs`       | Recommended | Claim IDs produced or materially used by the result.            |
| `confidence`       | Yes         | `high`, `medium`, `low`, or `unknown`; confidence in the result's material claims. |
| `uncertainties`    | Yes         | Remaining unknowns, conflicts, or confidence limits.            |
| `next_consumer`    | Recommended | Worker, gate, or human decision that should consume the result. |
| `model_effort`     | Recommended | Actual model and reasoning effort, when exposed.                |
| `configuration_conformance` | Yes | Configured and provider-observed model/effort, or the exact unavailable/mismatch reason. |
| `context_conformance` | Yes | `pass` only when the worker used assigned current-run context and no prohibited historical source. |
| `plan_readiness`   | Conditional | Fix-design disposition: `ready_for_implementation` or `awaiting_input`. |
| `implementation_plan_action` | Conditional | Fix-design instruction to `create`, `create_draft` where supported, or `omit` the implementation plan. |
| `supported_remediation_boundary` | Conditional | Fix-design boundary supported by current-run evidence. |
| `supported_intended_change` | Conditional | Fix-design change supported by current-run evidence. |
| `interface_change` | Conditional | Boolean stating whether the fix changes an API, event, payload, schema, or other interface. |
| `interface_contract` | Conditional | Exact surface, request/response shapes, absence semantics, compatibility precedence, and rollout; `null` when no interface changes. |
| `blocking_unknowns` | Conditional | Structured decisions or indispensable evidence that can select a materially different fix. |
| `timing`           | Evaluation only | Coordinator-observed activation, start, terminal, elapsed, and wait timestamps for an explicitly declared evaluation or benchmark run. |
| `usage`            | Recommended | Provider-reported tokens, duration, credits, or `Unknown`.      |
| `errors_blockers`  | Yes         | Errors, blockers, or `None`.                                    |

The worker does not know its provider handle unless the Coordinator explicitly supplies it. For ordinary worker
results, the Coordinator joins the stored spawn handle during fan-in; absence from the worker-authored envelope is not
a correction or retry condition. A playbook-specific durable artifact may require the field only when its protocol
explicitly sends the exact handle to that worker before the artifact is written.

The summary must describe the worker's unique contribution, not repeat the entire input artifact. A downstream worker
must consume the envelope and referenced artifacts rather than independently repeating the same investigation unless it
is checking a stated discrepancy. The envelope's `outcome` is a worker outcome; it does not replace the run-level
`workflow_outcome` or `engineering_outcome`.

The Coordinator MUST validate every terminal envelope before fan-in. For Fix Design,
`ready_for_implementation` pairs only with `create`; `awaiting_input` pairs with `omit`, or `create_draft` for the
supported Feature Delivery partial-plan path. Return an invalid
enum or pair to the same worker. A selected playbook MAY name one packaged producer-format normalizer that runs before
validation, records its changes, and converts only explicitly equivalent representations to canonical field types; that
mechanical repair does not consume an analytical correction. Never semantically normalize, reinterpret, or silently
repair readiness, outcomes, evidence, boundaries, intended changes, or blockers in Coordinator state.
`ready_for_implementation` requires a supported remediation boundary, a supported intended change, and no blocking
unknowns. `awaiting_input` requires at least one discriminating check and a structured blocker naming its decision type,
question, unavailable reason, evidence, and at least two materially different fix implications. It MUST NOT defer an
already supported boundary and intended change unless the evidence shows that each blocker invalidates that change.
When the normalized Contract Delta establishes that field-keyed baseline content is reduced to scalar or message-only
destination input, Fix Design MUST select an upstream producer/request boundary, an affirmative field-preservation
change, and explicit response-side field identity (field property, key, identifier, or equivalent qualification). A
downstream-only plan, explicitly unchanged scalar request, or unqualified response is not ready and MUST be returned
for correction or changed to `awaiting_input`.
When `interface_change` is true, readiness also requires a complete semantic `interface_contract`. Proposed wire
property names or equivalent representations may remain explicitly proposed when the request/response behavior,
absence semantics, compatibility precedence, rollout, and remediation boundary are selected; record their confirmation
as an implementation-plan check. Unresolved semantic shapes, absence semantics, compatibility precedence, rollout, or
the selected boundary/change keep the plan at `awaiting_input`. Do not clear a candidate boundary/change merely to
pass this guard; retain it unless current evidence invalidates it.

Coordinator-observed activation and terminal timestamps are always available and MUST be recorded. When the provider
does not expose a distinct start time or queue wait, use activation as start and record provider queue wait as
`Unavailable`; elapsed wall time remains terminal minus activation and MUST NOT be `Unknown`.

`confidence` must be explainable through the referenced evidence and recorded uncertainties. A `complete` outcome does
not imply high confidence. Use `unknown` when the worker cannot make a defensible confidence assessment. Material
conclusions should use the IDs from the [`Claims, Evidence, Decisions, and Actions Contract`](claims.md).

---

## Execution Profiles and Lifecycle

Execution profile and lifecycle are independent dimensions:

| Dimension         | Selects                                                 | Example values            |
| ----------------- | ------------------------------------------------------- | ------------------------- |
| Execution profile | Worker graph, investigation depth, and validation scope | `standard`, `deep`        |
| Lifecycle         | How far the run may proceed                             | `planning`, `remediation` |

The profile answers “how much investigation is appropriate?” The lifecycle answers “how far may this run proceed?” A
`deep` planning run investigates more thoroughly but still stops before implementation. A standard remediation run may
implement after the required approval gate.

A playbook may support only a declared subset of lifecycle values. Selecting an unsupported lifecycle stops before
worker activation; a provider must not invent delivery behavior for a planning-only playbook.

For a new run, resolve omitted profile and lifecycle values from the selected playbook before preparation; do not treat
omitted defaults as incomplete user input. TechOps Issue Remediation defaults to `standard` + `planning`. A continuation
retains its bound values, and remediation re-entry still requires its explicit approval gate.

Every profile must preserve the shared safety, evidence, work-record, approval, and fan-in requirements. Provider
adapters apply the provider role policy without changing lifecycle gates or the role-quality policy.

## Profile Execution Semantics

For a versioned evaluation, initialization MUST compare the populated run prompt with the selected canonical template.
Record `prompt_conformance`, the template revision, and any missing or altered required fields. A missing framework
revision, execution repository, resolved provider configuration, profile, lifecycle, or authoritative-input section
stops the run with `run_prompt_nonconformant`. The framework resolves provider configuration without requiring a path
in the user prompt. Claiming the expected revision does not make a structurally incomplete prompt conformant.
This evaluation-only requirement does not make those fields mandatory in an ordinary run; use the selected playbook's
defaults and the active framework runtime.

Before preparation, the Orchestrator MUST resolve the requested outcome and objective from the selected playbook or
an explicit compatible pair, then pass both resolved values to `prepare_run.py` as `--requested-outcome` and
`--workflow-objective`. A partial explicit pair is incomplete; an explicit pair that disagrees stops before artifact
creation with `run_goal_conflict`.
The Orchestrator MUST NOT discard an explicit user outcome, silently prefer a conflicting workflow field, or ask a
worker to resolve the contradiction. `implementation_plan` requires Feature Delivery `implementation_planning`;
approved Feature Delivery remediation uses `feature_delivery + feature_implementation`. Its explicit re-entry
preparation preserves the prior lifecycle history and starts a new current remediation identity; later follow-ups
retain that identity and goal. Planning defaults must not override this delivery goal.
Technical Spike accepts only `technical_answer + execute_spike` or `spike_assessment + review_spike`.
When supplied, the explicit populated `Requested outcome:` field MUST be copied verbatim into the input manifest as
`RUN-GOAL-001`. When omitted, preparation records the selected playbook default with playbook provenance. An altered
explicit row remains a `run_goal_provenance_conflict`; a missing row is invalid only when the prompt supplied the
corresponding explicit outcome.

When the selected playbook declares a default or the request declares an end-to-end duration, the Orchestrator MUST
capture the current-turn start before any provider inspection or evidence retrieval. Preparation receives that start
and the resolved duration and creates `run_budget.json`
with `started_at`, `deadline_at`, `activation_deadline_at`, a bounded finalization reserve, and terminal status. Every
worker activation guard rejects a new spawn at or after `activation_deadline_at` with
`run_budget_finalization_reserve`; the run proceeds directly to bounded terminal reporting. `within_budget`,
`exhausted_with_useful_result`, `exceeded_during_finalization`, and `stopped_by_indispensable_evidence` are distinct;
`Completed` is not a valid budget status. An already exhausted duration stops before activation with
`run_budget_exhausted_before_activation`. Finalization updates the receipt and Technical Spike report against the
actual deadline.

The requested profile is an execution requirement, not descriptive metadata. At initialization, the Orchestrator records
the requested profile and its required workers. Before completing the run, it records the executed profile and profile
status.

The Orchestrator must not silently downgrade a profile to a smaller worker graph. If required delegation is unavailable,
the run is `not_executed` or `blocked`; it is not a successful execution of the requested profile.

Before each AI-worker activation, resolve the provider role definition and record its source and status. An absent
optional runtime view does not make the canonical definition unavailable. Use the prepared model mode with the role's
configured model and effort for every delegated worker. If the provider cannot apply them, stop with
`provider_configuration_unavailable`; do not substitute inherited settings. The active Coordinator retains its own
session settings. Record the role baseline separately from provider-observed values. If telemetry is unavailable,
record `Not exposed;` and the explicit binding. Reject a dispatch that violates its binding or uses inherited
conversation context.

`requested` means the graph has not started, `in_progress` means required workers are active or awaiting fan-in, and
`executed` means all required workers returned terminal envelopes and fan-in passed. `not_executed` means the graph
could not start. `blocked` means it started but cannot reach its next gate. Escalation is a new recorded profile
selection, never a profile status.

Set `profile_status: executed` only after every required worker returns a terminal envelope and required fan-in passes.
If a required worker was activated but does not return a terminal envelope, set `profile_status: blocked` and record the
worker-specific runtime reason. A Coordinator cannot replace a required independent worker. A different profile is a
new, explicitly requested run; it does not complete the original profile.

Record `activated_profile` when the selected worker graph starts. Record `executed_profile` only for a profile whose
required workers returned terminal envelopes and whose fan-in passed; use `None` when no profile completed. A run with
an activated graph but incomplete fan-in is `profile_status: blocked`, not `not_executed`.

Before each worker spawn, the Orchestrator MUST run that worker's activation guard and observe an allowed result. The
guard and spawn are an ordered pair: a guard run after dispatch does not satisfy the activation barrier. If a worker
starts first, record `activation_sequence_nonconformant`, stop further dispatch, set `profile_status: blocked` and
`Workflow outcome: blocked`, and reconcile the already-started worker without claiming that its activation was
validated. Preserve a ready plan as `Engineering outcome: plan_only`; runtime closure remains an independent status.
Send the exact guarded activation message; a correct stored bundle alone does not prove delivery. A proven delivery
mismatch pauses downstream dispatch and follows
[Guarded Activation Delivery and Repair](#guarded-activation-delivery-and-repair).
Preserve accepted analysis. Use `finalize_work_record.py --workflow-failure` when Documenter or activation cannot
complete after applicable reconciliation and repair; never end with only a status paragraph and an unfinished skeleton.
A completed provider turn may return a task error or request correction; record both facts separately.

## Clarification Framing

An incomplete requirement or unresolved decision is not automatically a blocker. Confirmed user decisions are not
clarification candidates. Before requesting clarification about anything else, the Orchestrator must use the available
planning workers for bounded discovery of the current implementation, contracts, tests, repository history, and related
work when that evidence can reduce the uncertainty.

For diagnosis and fix design, bounded discovery includes executing the
smallest safe local or repository check that can reduce the uncertainty. A
missing production trace or revision mapping does not justify clarification if
the current checkout and supplied inputs can first be replayed locally.

If a decision still prevents implementation readiness, the Solution Architect must record a Clarification Brief in the
work record, with alternatives summarized in `Alternatives Considered`: the decision needed, evidence researched, one or
more feasible options, tradeoffs and validation impact, recommendation, and the smallest question and owner needed to
proceed.

## Interactive Decision Gate

After bounded discovery, a material user-owned question that changes whether or how the workflow can proceed is an
active gate. The Coordinator must ask separate, concise questions for independent choices in the same user-facing run
session and wait for the user's response. `awaiting_input` is a paused, nonterminal state while that answer is pending;
a Clarification Brief alone does not satisfy the gate. Continue useful independent work, including an explicitly Draft
plan when the selected playbook permits it, while preserving unresolved decisions. Do not continue dependent work or
finalize/publish a completed handoff while waiting. Reconcile a response with any in-progress Draft before accepting it.

Before Documenter activation or terminal finalization, reconcile unanswered user questions from the originating request
and current-run intake with accepted evidence and explicit user decisions. A fresh-run launcher MUST carry each explicit
unanswered material question into that run as a pending decision; it is current user input, not prior-run analysis.
Audit accepted Decision and uncertainty records too: a Coordinator-owned `planning interpretation`, recommendation, or
assumption does not resolve a user-owned choice about desired behavior, scope, or acceptance criteria. Keep that choice
open in the current-run decision record and `open_questions`; do not clear it or mark the run ready. Current code
evidence can establish what the system does, but cannot by itself establish which user-owned behavior the user wants.
Resolve the question with an explicit user decision in current inputs, a response in this run, or evidence that removes
the choice. Check current authoritative requirements before raising a Product or user decision. If the required behavior
is already specified, cite it and record the remaining implementation or verification work as engineering work. Keep
conflicting requirements and unspecified material choices open. Record nonblocking unknowns as risks. Use `blocked`
for unavailable indispensable access or evidence.

After the response, record the exact question and explicit answer in the prepared packet with `prepare_run.py
--record-user-decision` before dispatching dependent work. Keep the prepared, hashed run-input manifest intact.
Return the answer and its Decision ID to the owning worker for a revised result when it changes that
worker's analysis or disposition, then resume the affected gates. If the user defers the decision, retain the open
decision and proceed only as the selected playbook permits. Questions requiring unavailable access or external evidence
follow the existing `blocked` path; do not ask the user to decide in place of missing evidence.

## Scenario Relevance and Proportionality

Apply this rule during investigation, Spike execution or assessment, specification assessment, planning, implementation,
and review. Inventory and consume required sources completely; use their implications to answer the requested outcome.
Discovering an adjacent problem does not automatically add it to the current delivery.
When a parent-level requirement overlaps related work, compare the current items' acceptance and responsibilities
before assigning that work. An issue or assignee does not by itself prove a committed delivery; preserve an unresolved
ownership or scope decision instead of silently duplicating the work or assuming it is covered elsewhere.
Requests for deep, exhaustive, or adversarial work increase evidence rigor within that outcome and scope. They do not
turn every technically possible failure into required hardening.

Before an edge case or race condition changes readiness, scope, or design, the owning worker MUST establish:

- its exact requirement or approved decision, supported entrypoint, actors, and triggering sequence;
- evidence of exposure from code, tests, documentation, incident data, or supplied user context;
- the concrete consequence, existing handling or recovery, and whether the proposed change causes or worsens it; and
- the smallest safe response and its cost in changed components, state, migrations, contracts, and operations.

Code can establish reachability, but does not establish frequency. Record exposure as observed, reported, inferred, or
unknown; do not invent percentages or describe an unmeasured case as common or impossible. Consider normal use and
supported negative cases first. Rare exposure does not excuse a credible security, privacy, data-loss, or serious
correctness failure; frequency and consequence are separate judgments.

Classify each consequential scenario in the existing risk, applicability, or decision record as required current work,
an accepted limitation, follow-up, or an unresolved material decision. Reuse those records; no separate scenario
artifact or scoring system is required. Optional scenarios stay outside required assessment Coverage. An explicit
acceptance criterion remains required until an authorized decision changes it, even if its trigger appears rare.
When a criterion preserves an existing control, carry the affected, source-supported restrictions into the validation
strategy or record why they do not apply. Do not add checks for unsupported hypothetical cases.

Use the smallest source comparison or focused test that can change the disposition. If the remaining question is an
acceptable product tradeoff, ask its owner once with the trigger, practical consequence, simple existing behavior, and
extra work needed for stronger handling. State the uncertain exposure. An unavailable measurement is not authority to
require a larger design. Preserve the question as unresolved when its answer is material to the requested outcome.

Once a bounded check establishes the disposition, stop that investigation. Reopen it only for new relevant evidence,
a changed requirement, or failed validation. A simple follow-up question uses established evidence; it does not restart
triage or broad validation. Additional checks must name the decision their result could change.

Approval to simplify an implementation does not by itself remove an acceptance criterion. Approval to accept a
specific tradeoff does not authorize every technical mechanism or repository needed by a stronger guarantee. Preserve
the exact approval and condition, identify affected criteria, and carry that decision into downstream assignments and
active artifacts. Reconcile conflicting source wording explicitly; do not repeatedly ask an already answered question.

### Engineering recommendations

Within your assignment, reuse verified findings and prioritize gaps that can change the answer. Before asking a
question, check the applicable requirements, exclusions and recorded decisions. Follow explicit precedence and
references to governing criteria. Explain which source controls and why. Recency alone does not settle a conflict.
Resolve discoverable questions from the supplied evidence and available code. Ask only about material choices,
conflicts or missing access that remain.

For engineering analysis, trace the nearest working example through its callers and tests before proposing changes.
Follow affected behavior to its last consumer, including mixed, empty and all-failed results where relevant. Check
realistic load, contention, retry boundaries and partial progress when they affect correctness or cost. Use bounded,
authorized read-only database, log or metric checks only when they can change the decision. State what remains
unmeasured.

Recommend the smallest change that meets the requirements and preserves ordinary behavior. Before adding state,
dependencies, locking, retries, infrastructure or cross-repository changes, explain which verified need the local
pattern cannot meet and the added cost. An approved plan still needs this check. A mechanism's own prerequisites do
not justify it. Where risk warrants it, recommend incremental delivery, separate activation, monitoring and rollback.

Identify when each material gap matters for planning, implementation, activation or monitoring. Block only the step
that depends on it. Preserve required approvals and safety checks. Assigned independent reviewers challenge missing
requirements, unanswered questions and unnecessary complexity against the evidence. On follow-up or recovery, retain
valid decisions and update affected conclusions and downstream assignments when the evidence changes.

### Decision Continuity in Continuation Reviews

Before requesting approval, distinguish preserved accepted behavior, proposed behavior changes, documentation
corrections, and unresolved material conflicts in the existing decision record. Cite the applicable accepted decision
and current code or test evidence. Existing code alone does not establish product approval.

Preserving accepted behavior is not a new product decision. A contradictory sentence in a derived plan or handoff
does not by itself reopen that decision: correct it against the applicable accepted decision and current requirements,
and carry the correction downstream. Ask only when changed requirements, new relevant evidence, or failed validation
leave a material conflict that bounded checks cannot resolve. Explain the recommendation and actual behavior change
in plain language before asking. This rule does not grant missing implementation or external-action approval.

For a continuation, read the execution instructions and relevant saved decisions, verify current requirements and
repository state, and check what changed since the reviewed baseline. Inspect affected code and tests as needed; reuse
completed research rather than restarting the full investigation. Record the reason for each additional check and the
decision its result could change. Stop rereading settled evidence once the named question is resolved.

Before proposing a stronger edge-case guarantee, show the observable failure, affected requirement, existing handling,
and why the simplest existing pattern is insufficient. A hypothetical trigger or stronger mechanism alone is not
evidence of a missing required guarantee. Preserve explicit criteria and credible safety failures under the rules above.

## Planning Readiness and Implementation Work

Planning creates an approval-gated implementation plan; it does not complete implementation, validation, deployment,
or stabilization work. A planning worker MUST classify each finding as either implementation-plan work, a risk or
validation limitation, or a true planning blocker. For independent review findings, follow
[Worker Response Corrections](#worker-response-corrections) before handoff.

Implementation-plan work includes moving or adapting dependencies, imports, configuration, infrastructure, queues,
callbacks, locks, tests, fixtures, deployment definitions, rollout, rollback, and environment setup. Existing test
failures, unavailable test tooling, missing local services, and incomplete destination behavior are plan inputs when
their impact and a safe execution sequence can be described. They MUST be recorded as ordered plan steps, validation
requirements, risks, or residual limitations; they MUST NOT by themselves prevent plan creation.

A true planning blocker exists only when a required source, destination, scope, safety constraint, or indispensable
evidence is unavailable or contradictory such that no safe, feasible plan can be written; when a user business, scope,
ownership, or incompatible-alternatives decision remains after bounded discovery; or when a required worker cannot
return a terminal result. A worker whose investigation is complete MUST return `complete` with recorded limitations,
not `blocked`, merely because implementation or validation work remains.

`ready_for_implementation` requires terminal planning fan-in and, for implementation-planning runs, an implementation
plan with:

- required claims established by source-backed evidence;
- critical assumptions supported, contradicted, or explicitly accepted as implementation risk;
- implementation scope and exclusions defined;
- acceptance criteria recovered or an approved equivalent recorded;
- a validation plan defined; and
- no blocking unknown that could select a materially different cause, boundary, or fix.

The plan must also provide a feasible sequence, risks, and explicit prerequisites. Readiness does not require source
changes, passing tests, available local tooling, provisioned infrastructure, or release approval. Implementation
approval remains the gate for performing those steps.

A prerequisite may verify an already supported change, but it MUST NOT be used to defer diagnosis or fix selection into
remediation. If missing evidence could select among materially different causes, owning repositories, source boundaries,
or fixes, the plan remains `draft` and the workflow returns a Clarification Brief. `ready_for_implementation` requires
an evidence-supported remediation boundary and intended change; a list of mutually conditional candidate files is not
a feasible implementation scope.

For a specification or proposal assessment, the selected playbook may require a coverage/readiness assessment instead
of an implementation plan. This is an assessment-only terminal path: it does not authorize remediation re-entry; an
implementation-planning run must produce a plan before delivery.
For these runs, plan feasibility and specification readiness are separate decisions.
The ability to order future discovery, approval, security, dependency, or implementation work does not make the reviewed
specification ready. An unknown that can materially change scope, ownership, architecture, security or privacy controls,
acceptance criteria, or validation strategy is a blocking unknown. Use `awaiting_input`, omit the implementation plan,
and produce a Clarification Brief until that uncertainty is resolved. Do not demote it to a plan step merely because an
owner could answer it later.

The Coordinator may reconcile envelopes and enforce gates, but MUST NOT change a technical worker's diagnosis, proposed
boundary, or plan-readiness disposition. Return a disputed result to the owning worker or an independent Reviewer.
The final artifact writer MUST follow the owning fix-design worker's `implementation_plan_action`. When readiness is
`awaiting_input`, record a Clarification Brief. The action is `omit` unless the selected playbook supports a partial
Draft: Feature Delivery uses `create_draft` when confirmed independent work has a feasible scope, complete required
planning tables, and owned unresolved decisions. It remains `awaiting_input` and unapproved; it does not select an
unresolved design by inference. Only `ready_for_implementation` permits full-plan `create`.
A selected playbook MAY define deterministic rendering instead
of a Documenter for a specific terminal path; that renderer MUST copy the validated technical result without semantic
reinterpretation.

## Production-Parity Prioritization

When a production symptom is reproduced locally with supplied production input
and a reachable current code path, treat that result as actionable diagnosis
for the current code. Exact deployed-revision mapping is a residual release
risk and rollout-verification step, not a prerequisite for the implementation
plan or a user-facing request to compare versions first, unless it changes the
target code, fix scope, or safety decision.

The next action should be to fix the current path, add the regression test,
run validation, and verify the deployed result. Record production-parity work
as a rollout or pre-release check. If the local path does not match the
reported path, or parity evidence would change the target boundary, preserve
that conflict and request the smallest required decision or evidence.

Use state `awaiting_input` with reason `clarification_required` for this decision gap. Use `blocked` only when an
unavailable environment, permission, or indispensable evidence prevents bounded discovery or meaningful option framing.
Proposed options are not authorization to implement and do not permit creating an implementation plan before the
planning gate passes.

## Stop Conditions

A stop condition stops the affected action or transition; it does not discard already collected evidence. The
Coordinator records the condition, affected claims or decisions, and smallest safe next action in the work record.

| Category | Conditions | Required behavior |
| --- | --- | --- |
| Stop immediately | Required authorization is missing; scope is unsafe or destructive; a security or privacy concern exists; or contradictory evidence invalidates a material claim or approved decision. | Do not perform the affected change or transition. Preserve evidence. Use `awaiting_input` for a needed approval or decision; otherwise use `blocked` until the risk or contradiction is resolved. |
| Continue investigation | Non-critical context, an implementation detail, or a dependency is unclear. | Continue bounded evidence collection, record the uncertainty, and do not present an unsupported material conclusion. |
| Ask the user | A business, scope, ownership, or incompatible-alternatives decision remains after bounded discovery. | Produce a Clarification Brief and enter `awaiting_input`; do not select or implement an alternative on the user's behalf. |

Contradictory evidence stops reliance on the affected claim or decision, not all investigation. The next action is to
reconcile the conflict or request the smallest necessary decision.

## Lifecycle Continuation and Re-entry

The selected lifecycle is immutable for one workflow run. A conversation may continue, but a planning run does not
become a remediation run merely because the user asks a follow-up question or says to continue.

To move from `planning` to `remediation`, the Orchestrator must create or explicitly record a new lifecycle run or
re-entry event that:

1. preserves the existing work record and approved implementation plan;
2. records explicit implementation approval;
3. selects `lifecycle: remediation` without silently changing the profile;
4. re-reads the playbook, work record, and implementation plan;
5. records `profile_status: requested` for the remediation run;
6. prepares every required delivery role and activates the Implementer before source changes, reusing completed
   planning artifacts rather than rerunning planning workers; activate subsequent workers after accepted dependencies;
7. waits for required result envelopes and completes fan-in; and
8. reports the new run's requested lifecycle, activated workers, and fan-in status.

If any condition is missing, the workflow remains in planning or stops with state `awaiting_input` and reason
`approval_required`, or state `blocked` and reason `remediation_not_activated`. A generic implementation workflow must
not replace the selected playbook's remediation worker graph.

Before the first source change, the Orchestrator records the activated delivery workers, their dependencies, and the
required `implement → review → validate → handoff` path in the work record. The Coordinator does not act as the
Implementer, Reviewer, or Tester. If the required remediation graph cannot be activated, do not edit source; stop with
`profile_status: blocked` and reason `remediation_not_activated`.

Initialization and delivery preflight are Coordinator responsibilities and do not require a delegated worker unless the
selected playbook explicitly requires independent initialization analysis. Even then, the delegated worker starts after
Coordinator initialization and MUST NOT repeat package preflight or run preparation.

## Delivery Activation and Completion Barrier

Selection of a worker-based playbook requests its mandatory delegated graph across follow-up turns, including after
a terminal planning handoff. An implementation approval routes to recorded remediation re-entry; it does not replace
the graph with a generic implementation skill. Resolve an actual runtime/instruction conflict before source edits.
Report plan provenance separately from current playbook execution. Preserve prior terminal records as history and
keep the current lifecycle, approved decisions and delivery evidence aligned; never reuse a planning receipt as proof
of completed remediation.

Implementation approval is necessary but not sufficient to start remediation. Before any source, configuration,
dependency, or infrastructure change, the current remediation run MUST record a Delivery Activation Barrier containing:

1. the remediation re-entry event, unchanged execution profile, `lifecycle: remediation`, approved plan, and approval
   type, owner, scope, and reference;
2. the required delivery graph for the selected playbook: `implement`, `review`, `validate`, and `handoff`, with each
   prepared role and dependency; record each worker's actual ID, activation state, and result when dispatched;
3. an active delegated `implement` worker authorized to edit the approved scope; and
4. the current Coordinator's explicit non-authority to edit source or substitute for the Implementer, Reviewer, or
   Tester.

Start delivery workers in dependency order. Prepare all roles before implementation, but dispatch Reviewer only after
the Coordinator accepts Implementer, and Tester only after the Coordinator accepts Reviewer for the current candidate.
The activation guard checks these dependencies; a worker's message alone cannot release another worker. If the required
graph or active Implementer cannot be created,
stop before source changes with `profile_status: blocked` and reason `remediation_not_activated`.
Feature Delivery prepares an exact approved-plan hash and a before-source-change worker-runtime guard. Invoke that
guard before each implementation slice with current provider-observed Implementer status and handle. It validates
recorded re-entry, plan bytes, matching active profile, prepared role bindings and the active Implementer. A changed
plan requires its approval and current evidence to be reconciled; changing the hash alone is not approval. These are
structural checks, not proof of source correctness or an interception of arbitrary edits outside the selected workflow.

The Coordinator may inspect files to coordinate work and maintain durable artifacts, but it MUST NOT implement, review,
or validate source changes. A source change made before the barrier is a workflow violation and invalidates any claim
that the remediation run executed the selected playbook.

Required implementation tools and versions MUST be recorded in the approved plan or resolved during preflight. A
missing tool does not authorize downloading or installing an unpinned replacement. An isolated bootstrap is allowed only
when the approved plan or current explicit user decision authorizes the exact tool, version, source, and isolation
method. The resolved executable path and version become typed inputs inherited by every downstream worker.

The remediation run remains `in_progress` until the Implementer returns a terminal result. It cannot enter `handoff` or
`completed` until the Reviewer returns `accepted`, the Tester returns terminal
validation results, the Documenter records the final handoff, required fan-in
passes, and runtime closure is recorded. A partial implementation is not completion.

## Implementation Plan Conformance Check

Before the first source change, the delegated Implementer MUST record a plan-conformance manifest. For TechOps, write
`implementation_conformance.json` in the active run root and link it from the final work record; keep the prepared work
record unchanged until finalization. The TechOps pre-source-change guard checks its current run and approved-plan hash.
For every proposed changed file, the manifest MUST identify the approved plan step, the existing implementation or
reuse target, the intended change, and the validation that will prove it. Every new table, model, fixture, runtime
abstraction, or dependency MUST be mapped to an explicit plan step. A change that is not mapped, contradicts an
explicit plan boundary, or replaces the approved design to avoid repairing the named implementation MUST stop before
editing with `replanning_required`.

Before selecting a new mechanism, inspect the closest current implementation in the owning component and identify the
helper, type, persistence convention, error path, or test facility to reuse. Record its path and why it fits in the
existing source plan or conformance manifest. Explain a necessary deviation through the verified contract or observed
limitation; do not copy a pattern whose semantics differ. Optional tooling or diagnostic improvements belong in
follow-up work unless they are necessary to validate or deliver the approved change.

The Reviewer MUST compare the current diff with this manifest and the approved plan before reviewing behavior. A
missing manifest, unmapped change, forbidden replacement, hard-coded runtime fixture, or unresolved dependency that the
plan requires to be removed is `changes_required` or `replanning_required`, not an accepted implementation.

## Approved Remediation Continuity

One explicit remediation approval authorizes every in-scope step in the approved implementation plan: implementation,
review, validation, stabilization, and handoff. It does not require approval after each planned implementation slice. A
partial slice leaves the run `in_progress`; the Orchestrator continues the ordered worker graph until the plan is
complete.

Pause for a new user decision only when new evidence invalidates the approved scope or design, a required step exceeds
that scope, an unapproved external or irreversible action is required, or a genuine environment, permission, or
validation blocker prevents progress. Ordinary remaining plan steps, worker handoffs, and focused per-slice checks are
not approval gates.
When new evidence invalidates the approved plan or expands its scope, use the selected playbook's required planning
workers to reassess the change before implementation resumes.

## Continuous Worker Progress

Report changes in evidence, decisions, risk, blockers or deliverables. Combine related updates. Keep unchanged polls,
routine retries and worker bookkeeping in the run record unless the user asks for status or a delay changes the plan.

While a remediation delivery graph is active, an `in_progress`, `running`, or `awaiting_dependency` status is an
intermediate status, not a handoff and not a request for user action. The Coordinator MUST continue polling active
workers. After an Implementer result passes the runtime guard and is merged, the Coordinator MUST advance the same run
to Reviewer; after the Reviewer result passes the runtime guard and is merged with an accepted review, it MUST advance
to Tester; after Tester validation, it MUST advance to Documenter, fan-in, and runtime closure. It MUST NOT end the run
with a final-looking status that requires the user to say “continue” or “what next?” for an ordinary worker transition.

If the provider yields control while a worker remains active, record `in_progress`, identify the active worker and the
next automatic transition in plain language, and state `No action is required from the user.` Resume polling or
continuation when the runtime permits. A user follow-up may resume an interrupted run, but it MUST NOT be required for
normal dependency advancement.

## Delivery Code Review Loop

Code Review is a gate, not a final report. The Reviewer records one disposition: `accepted`, `changes_required`,
`replanning_required`, or `blocked`.

For every material source, configuration, or dependency change, Code Review MUST cover the approved change's:

* intended happy paths and existing behavior that must remain unchanged;
* alternate, error, empty, missing, null, boundary, and other relevant edge paths;
* affected callers, producers, consumers, contracts, persistence, and compatibility boundaries;
* regression coverage, including whether the tests would fail for the original defect where practical; and
* scope, unintended files, security or operational impact, rollback, and remaining validation gaps.

The Reviewer MUST record which dimensions were checked and any paths that could not be verified. A review that only
confirms the happy path is incomplete and MUST NOT be reported as an accepted strict review.

Apply the [Evidence-Driven Code Review Contract](code_review.md). Required change inventory, real caller/consumer
tracing, complete state lifecycles, counterexample checks, and finding causality make the dimensions above auditable.
An approved plan or green test is not authority for an unsupported policy extension. Reconcile active artifacts after
remediation and distinguish source acceptance, executed validation, local candidate, and uploaded/released state.

`changes_required` findings within approved scope return to the Implementer in the same remediation run. The Implementer
fixes them, records the result, and the Reviewer rechecks the affected diff before validation begins. No new user
approval is required. `replanning_required` is reserved for evidence that invalidates the approved scope or design;
`blocked` is reserved for a genuine external, environment, permission, or validation blocker. Numeric priority is
evidence of urgency, not a substitute for this disposition.

## Delivery Test Completion

Honor user limits on test scope in the actual command. When a target includes unrelated tests and supports file or
case selection, the Reviewer MUST record the selectors for affected behaviors and callers in Affected Tests; the
Tester MUST use those selectors. Broader execution requires a concrete dependency or regression reason recorded by
the Reviewer. A full suite additionally requires the user's specific request. If a target cannot be filtered, use
another focused runner or record the limitation. Report the actual target, file/case counts when available, and whether
results were cached; one passing
target is not evidence that only one case ran or that any case executed in the current run.

Required regression coverage is implementation work. The Implementer MUST add missing tests/assertions within the
approved scope; the Tester MUST reconcile each approved criterion and material behavior with objective proof. A green
suite alone does not establish missing assertions. Runnable coverage gaps and failures return through Coordinator to
Implementer, Reviewer and Tester in the same run without another approval. Coordinator MUST NOT perform their roles.
Any source, test or fixture change invalidates the candidate's previous review/validation acceptance. Recompute its
fingerprint, recheck affected paths and the full resulting diff, then validate the accepted candidate. Preserve
unchanged research and historical receipts as history. Genuine environment blockers retain their evidence, owner,
impact and next action and prevent a solved engineering outcome.
Final handoffs MUST close passed automated checks and separately identify release checks, their deployed boundary,
environment, owner and additional proof. Do not leave generic D-label or DEV/QA reminders in place of concrete gaps.

## Interrupted Profile Recovery

An incomplete required-worker graph is not a completed diagnosis or plan. The canonical run prompt must support an
`Interrupted profile recovery` continuation that:

1. preserves the same work record, profile, lifecycle, and completed artifacts;
2. records completed workers, missing workers, and the recovery reason;
3. reuses completed result envelopes unless a specific discrepancy requires a rerun;
4. activates every incomplete required worker for the selected profile;
5. waits for all required result envelopes and completes fan-in; and
6. reports the recovered requested/executed profile, worker activation, fan-in, and next gate.

An explicit transient model-capacity failure follows the selected provider adapter's recovery policy before worker
replacement. Capacity backoff does not consume analytical correction allowances. Preserve the run and reconcile
every live handle before retry; a timeout or unknown status does not authorize redispatch. A failed parent requires
an available host recovery mechanism or authorized supervisor; it cannot promise to retry itself.

For an individual required worker that is confirmed stopped or failed without a terminal envelope, recovery closes its
original handle only when the provider confirms that it is no longer running, then makes one fresh replacement attempt.
It reuses completed artifacts and does not repeat successful work. A wait timeout, empty wait result, or `running`
status is not confirmation that the worker stopped; it keeps the worker active and must not trigger recovery or a
duplicate worker. If the replacement also has a confirmed runtime failure, stop with `profile_status: blocked` and
reason `<normalized-worker-id>_runtime_unavailable`. Do not create an implementation plan, invent a Coordinator-only
review, or present a lower profile as completion of the requested profile.

The Coordinator MUST store the provider-returned worker handle and pass that stored value to wait, follow-up, and close
operations; it MUST NOT manually reproduce or edit the handle. A `not_found` result requires reconciliation against the
original spawn result, durable artifacts, and provider status before replacement. Record every spawn
attempt, handle discrepancy, replacement, and duplicated result.

Use the selected adapter's supported status and release operations to satisfy
[Worker Runtime Closure](#worker-runtime-closure). A terminal snapshot MUST account for every activated worker,
including the final Documenter, after its last correction or follow-up. A missing inventory entry, historical completion
event, or worker self-attestation alone does not establish terminal status. Preserve exact provider identities and fresh
observations; any later dispatch invalidates the affected observation. If neither release nor terminal status is
verifiable, retain the Coordinator-owned blocked receipt and name the missing capability and adapter owner.

Runtime-audit timestamps and provider closure receipts are Coordinator-owned. Repair these from provider evidence
without redispatching Documenter solely for bookkeeping; technical packet or handoff changes still return to their
owning worker. Such substantive corrections require new dispatch and observation evidence.
The Coordinator dispatch ledger preserves actual provider dispatch events and is the source of truth for Last dispatch
at; an earlier clock sample is not a dispatch receipt. Provider metadata may supply a verified child-thread mapping,
but identity metadata is not fresh completion evidence. A correction delivered during an active turn can be accepted
without a new turn start only when a fresh terminal read shows completion after dispatch and the corrected result
confirms consumption. Each correction invalidates the affected
worker's prior audit, trace and terminal observation. Obtain a new supported provider observation after that dispatch
and reconcile the audit and closure from the same evidence before revalidation. Never repair freshness by changing
only a timestamp. Collaboration handles and thread UUIDs are distinct identities; thread-read operations require an
actual provider-returned or verified mapped UUID. Record missing mapping/export capability once.

The approval gate applies to delivery workers. Missing implementation approval must not prevent remaining planning
workers from completing diagnosis and fix design. If recovery delegation is unavailable, remain `blocked` or
`not_executed`; do not substitute a generic workflow or claim success.

## Run Identity and Continuation

Ordinary end-to-end execution MUST NOT depend on recovery mode or additional user instructions that compensate for
framework defects. The framework owns intake classification, routing and stage behavior. Recovery preserves progress
after an exceptional failure or resumes interrupted work; it does not establish that the ordinary path is fixed.
Genuine safety failures retain their stop and recovery requirements.

Every run records its provider run ID when available. Evaluation identity, role-policy baseline, detailed
provider-action history, and timing are required only when the request explicitly declares an evaluation or benchmark
run. For comparisons, report first-pass publication, elapsed time through verified handoff, retries by cause and
accepted cases retained out of those applicable together. Count recovery separately from a first-pass success.
Use the existing receipts and validation tables. Mark missing measurements unavailable.

`Start` creates a new run from the current inputs. Before replacing the canonical artifact root, it MUST preserve
all prior attempt files under `.thoughts/<WORK-ITEM-ID>/archive/<RUN-ID>/` (existing flat items use `runs/`), including
incomplete, failed, unpublished, or malformed records. Use a generated archive ID when the prior ID is unavailable
and a distinct suffix on collision.
Archival preserves history; it does not certify the old outcome or import old findings. A fresh start MUST NOT require
recovery flags, old closure/publication receipts, or permission to read an old chat. Explicit recorded worker or writer
activity still blocks a conflicting archive. `Continue` reuses the current durable record and adds only new inputs and
activity; its identity, source authorization, and recovery gates remain applicable. When the request does not say
continue, treat it as start.

Normal runs record material worker outcomes and control failures, but do not reconstruct provider metrics. Evaluation
runs additionally maintain chronological continuation, activation, and timing ledgers using provider-observed values.

## Worker Wait and Termination Semantics

A wait timeout is a polling boundary, not a worker outcome. When a provider wait returns `timed_out: true`, an empty
status, or a worker status of `pending_init` or `running`, the Coordinator MUST record the worker as active or in
progress. The Coordinator MUST continue waiting with a provider-supported timeout, use a provider-supported graceful
finalization request, or leave the run open; it MUST NOT call `close_agent`, mark the worker failed, or start a
replacement from that result alone.

The Coordinator MAY close a worker only after collecting its terminal result or after the provider explicitly confirms a
terminal failure, interruption, shutdown, or that the worker is no longer running. If a close operation reports
`previous_status: running`, the Coordinator MUST record `coordinator_interrupted_after_wait_timeout` when applicable. It
MUST NOT describe that worker as provider-failed or runtime-unavailable.

Before interrupt, close, replacement, or fan-in, the Coordinator MUST run the prepared worker-runtime guard with the
intended transition and latest provider-observed status. A blocked transition is authoritative. An elapsed-time target
never overrides an active provider status.

If an overall wait budget is exhausted while a required worker remains active, keep fan-in open and report the run as
blocked or in progress with the active-worker status, owner, and exact recovery action. Do not force-close a live worker
to make the run appear closed. Result collection, termination, and provider capacity release remain separate facts.

## Explicit Path Verification

An explicitly named path is any path supplied by the user, run template, derived artifact rule, worker result, or
provider configuration. Before making a claim about it, the Coordinator MUST verify the path itself and record the
result in the work record.

The verification MUST distinguish at least:

* path exists and has the expected type;
* path is absent;
* path is inaccessible or permission denied;
* path exists but is empty;
* no entries matched a particular filter; and
* a symlink exists but its target is missing or inaccessible.

A complete directory inventory MUST include hidden entries and symlinks. Targeted code search within a declared code
scope is not a full directory inventory. Configuration discovery MUST inspect regular files and
symlinks, then verify symlink targets. An empty result from a filtered search MUST NOT be interpreted as evidence that
the directory or configuration is absent. If the path cannot be verified, record `Unknown` or `blocked` with the
attempted check; do not infer absence.

The work record must preserve the path, expected type, observed status, check time, and command or other evidence used
for the conclusion. This applies to the execution repository, provider configuration, code repositories, durable
artifacts, and supporting evidence paths.

---

## Durable Artifact Root

The execution repository is the main checkout of the repository where the workflow is started, or of an explicitly
selected record repository. Resolve nested working directories to that checkout root. The default durable artifact
root for the run is:

```text
<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/
```

The `work_record.md`, worker artifacts, and any working implementation plan belong there. Additional repositories
listed for investigation are not artifact roots. The execution repository may itself contain code. A worker must not
choose an artifact root merely because a repository is suspected or appears first in the topology.

During initialization, resolve a separate source checkout before repository inspection:

* resolve the main checkout through Git worktree metadata; a linked worktree MUST NOT be a durable-artifact root;
* if the runtime starts inside a Git worktree of the selected execution repository, use that active worktree as the
  source checkout and remap source/component paths beneath it;
* for a fresh run, if that checkout differs from the named checkout, compare their committed source trees and check
  for Git-visible changes outside the artifact directory. Stop and identify both paths if the trees differ, either
  checkout has such changes, or the check fails. Select the intended checkout explicitly before retrying; do not switch
  or modify either checkout automatically;
* verify equivalence from Git identity, such as the shared common Git directory or matching canonical remote, rather
  than path text alone;
* record the declared durable-artifact root and resolved source-checkout path separately; and
* if the paths refer to different repositories or equivalence cannot be established, stop with `blocked` instead of
  changing directories to the declared path.

Branch and revision evidence, scope checks, and source commands MUST come from the resolved source checkout. A prompt's
absolute source/component path MUST NOT override an equivalent active worktree once their source has been reconciled.
Durable artifacts MUST remain under the main checkout, never under an ephemeral managed-worktree path.
This also applies when the prompt names a linked worktree. Non-Git record folders retain their declared durable path.
Existing worktree artifacts MUST NOT be silently moved or reused; continuation requiring migration stops with an
explicit migration limitation.

For a successful or failed terminal handoff, the finalizer retains an exact content-addressed plan copy under
the layout's history directory. A shared terminal handoff links to its immutable published plan. The finalizer also
retains local files referenced by relative inline and reference Markdown links inside the run root. It verifies the
plan and its retained files when rendering or recovering the handoff. External, missing, symlinked, and outside-run
targets are excluded. After verifying the canonical response, the shared publisher points chat links to the delivered
work record and retained evidence so a later run cannot redirect them. The active plan remains the working and
approval input. Using retained copies as current-run inputs requires explicit authorization.

Before using any execution, primary, additional, source, or destination repository as evidence, record its declared and
resolved path, repository role, branch or detached state, full revision, clean status, canonical Git identity, and
release/production mapping when relevant. Also record whether the current user or run prompt selected that branch or
revision and set `evidence_eligibility` to `accepted`, `caveated`, or `rejected`.

An undeclared feature branch MUST NOT establish baseline, production, or current-main behavior. Use a user-declared
clean checkout or an explicit stable ref through a read-only Git operation; otherwise reject that repository state as
behavioral evidence and record the required checkout or revision. Preserve unrelated dirty work and never switch or
reset the user's checkout merely to pass this gate.

For a bounded dependency route, the execution repository is the in-scope repository that owns the affected dependency
artifact unless the user explicitly selects a separate record repository. Never infer the framework checkout as the
execution repository merely because it contains the selected playbook.

Record the resolved execution repository explicitly in run identity. An omitted prompt field defaults to the current
repository, resolved as above. Only an ambiguous or unavailable repository requires the smallest missing path; never
infer the execution repository from the framework location or code-repository list.

# Parallelism Semantics

| Value         | Meaning                                                                                                         |
| ------------- | --------------------------------------------------------------------------------------------------------------- |
| `sequential`  | The worker starts only after declared dependencies complete.                                                    |
| `parallel`    | The worker may run alongside independent workers after its dependencies complete.                               |
| `conditional` | The worker may run in parallel only when the playbook or Orchestrator confirms that its inputs are independent. |
| `continuous`  | One worker identity starts after initialization, consumes incremental artifacts, and returns the final result.  |

Dependencies describe readiness to start. Inputs describe artifacts consumed. A worker may consume outputs from another
worker without being blocked from starting when the playbook explicitly supports incremental updates.

Workers that share a completed dependency and do not depend on each other MUST start in parallel when runtime capacity
exists. If they run sequentially, record the dependency, capacity, or provider limitation and its wait time.
Deep does not authorize duplicated investigation: each worker owns a distinct question and artifact, consumes upstream
outputs, and repeats evidence or repository analysis only for a named discrepancy recorded in its result envelope.

A continuous worker MUST keep one worker identity and, when supported, one provider handle through finalization. Do not
spawn a second final worker for the same role. If the provider cannot resume or update an active worker, activate one
final worker after fan-in instead of reserving a continuous handle for the whole run.

## Concurrent Run Isolation

Different read-only planning runs may inspect the same clean, immutable source revision. They MUST still use distinct
run artifact roots and record the shared repository and revision in each run. A run that can write source,
lockfiles, tests, generated files, or external work-item state MUST NOT share a checkout with another active run; it
requires a separate managed worktree and a distinct durable artifact root. A second run for the same work item MUST stop
with `run_already_active` when explicit provider control evidence records a prior worker or artifact writer as active.
Do not infer an active writer solely from an incomplete work record or missing closure receipts. A requested fresh
start archives prior attempt files transactionally, then creates its own run identity and records. It checks only
local control metadata for recorded activity and archive naming; it MUST NOT read previous chats, collect their native
sessions, or import historical analytical content. Unknown prior outcomes stay unknown in the preserved files.
Current input and parent-context validation MUST pass before archival mutates the work-item folder. On a move failure,
restore the prior files before returning an error. Fresh startup uses the main repository's `.thoughts/<WORK-ITEM-ID>/`,
even when source work occurs in a worktree. Confirm current capacity through the new run's own worker activation.

Continuation, approved reentry, and explicit evidence reuse remain distinct from fresh archival. Verify their source
identities, user authorization and required closure/publication receipts before consuming prior work. Starting fresh
does not grant permission to read another chat or inherit its findings.

Every playbook MUST prepare the shared runtime-evidence contract and retain provider closure on failure. A published
pre-dispatch control failure MAY resume through ordinary same-chat continuation when the current parent audit passes
and fresh native evidence still proves zero dispatches. Preserve the original failure and closure before clearing
the active failure; keep the Run ID, provider start, and accepted inputs. This does not approve implementation or
change lifecycle, and it does not authorize recovery of worker-bearing failures through the pre-dispatch path.

Before recording `None` for an active related run, the Coordinator MUST check available provider tasks and sibling
work-item artifact roots, then record the method and timestamp. When neither can be checked, record
`Unknown; detection unavailable`, not `None`. A stale artifact root is not proof of an active writer, and a read-only
related run need not stop when its revision and artifact root are distinct.

# Stage Completion and Fan-In

A stage that launches multiple workers has a fan-in barrier. The Orchestrator must wait for every required worker to
reach a terminal outcome before marking the stage or workflow complete.

The Orchestrator must preserve each worker's result, error, blocker, and usage metadata; summarize every worker result
in the durable work record; distinguish all worker outcomes; and keep the parent workflow `in_progress` while any
required worker is still active.

After activating a technical worker, the Coordinator MUST NOT perform that worker's repository, runtime, issue-system,
or evidence investigation. It may perform minimal initialization and verify the returned artifact, and may repeat a
technical check only when a named discrepancy is recorded and returned to the owning worker.

The selected playbook and source integration define which worker owns raw source acquisition. The Coordinator MUST
respect that boundary; supplied source context remains a current-run input for the assigned worker to consume.

The final workflow handoff contains the shared outcome summary below. Detailed worker results remain in the work record;
do not reproduce the worker ledger in the user-facing answer.
List final deliverables and supporting evidence needed for review; keep intermediate worker outputs in the run.

## Human-Readable Handoff

Every playbook uses this final-answer order. Omit conditional sections that do not apply.

Use easy-to-read wording. Prefer short sentences and common words. Define technical terms and acronyms on first use,
then explain why the detail matters. Keep exact identifiers, commands, revisions, and paths when they are needed for
verification, but do not make them carry the explanation by themselves. State the answer, uncertainty, and next action
in plain language.

For an incident investigation, make the handoff shareable: explain what happened, the evidence, a possible mitigation,
material broader concerns, and the outcome and next step. Cite current-run evidence and label reports, hypotheses, and
proposals; do not add later unassigned sources to the run's account. Use the existing handoff rather than requiring a
separate report file.

```text
Workflow result: <plain-language outcome>

- State: <canonical state>
- Engineering state: <unknown | understood | designed | approved | implemented | validated | released | stabilized | not_applicable>
- Workflow outcome: <completed | incomplete | blocked>
- Engineering outcome: <solved | partially_solved | plan_only | blocked | incorrect>
- Implementation plan: <created path, or omitted and why>

What we established:
- <major verified finding>

Best current explanations:  # unresolved diagnosis only; strongest plus at most two alternatives
- <confidence>: <hypothesis and one-line evidence>

Next action:
- Owner: <person or team able to act>
- Action: <specific evidence, decision, or implementation>
- Complete when: <observable completion condition>

Artifacts:
- <links>

Execution: <profile/lifecycle>; validation <result>; workers <complete/incomplete>;
runtime <released/not released>; source or external changes <none/summary>.
Provenance: plugin <package and version, or Not applicable>; framework revision <Git SHA> (<clean/dirty>);
playbook <name and coordinated release version>.
```

`Workflow outcome: completed` means required workers reached terminal results, fan-in passed, and runtime closure was
recorded. It does not prove the diagnosis, implementation, or release was correct. `Engineering outcome` reports the
value to the engineering work item: a plan can be produced while the task remains unsolved, and a completed workflow can
reveal a wrong direction.

When analytical fan-in and runtime closure complete but the run needs a decision or evidence, use state
`awaiting_input`, `Workflow outcome: completed`, and `Engineering outcome: partially_solved`. Reserve `plan_only` for a
run that produced a usable implementation plan but did not implement it. Use
`Engineering outcome: blocked` only when an environment, permission, runtime, or indispensable-evidence failure
prevented the selected workflow from completing. Do not add a second generic outcome field that contradicts these
values.

Do not expose internal runtime terms such as `fan-in` or terminal envelope without explanation. Do not present an
internal owner as if the user must repair the agent runtime. If the next step is a retry, give the exact request.
For an unapproved ready plan, make the next action the user's review and required approval before implementation.
If approval is already recorded, do not ask again. Name a concrete action the user or assistant can take; identify a
separate owner only when that person is actually needed for the action.

If an analytical worker returned hypotheses, the final summary MUST show the strongest one and up to two credible
alternatives. Use short sentences, confidence labels, and the evidence for each. Show a rejected hypothesis only when it
helps explain why the run did not choose an expected fix. Never reduce a useful hypothesis result to only “root cause
unknown.”

Normal runs MUST NOT include `Run metrics` or `Worker timing` in the final answer. An explicitly declared evaluation or
benchmark run may append those blocks from provider-observed data. Never reconstruct missing timing or usage.

The final Documenter normally owns the implementation plan, clarification brief, and structured
`finalization_packet.json`, populated from `templates/finalization_packet.json`. Standard Sentry planning is the bounded
exception for both `ready_for_implementation/create` and `awaiting_input/omit`: packaged
`scripts/finalize_sentry_planning.py` renders the validated Fix Design `plan` or `clarification_brief`, records every
activated analytical worker, and stages the selected artifact, packet, closure receipt, and terminal work record without
a Documenter activation. For a ready interface change it copies every interface-contract cell exactly. It validates the
staged set before transactional publication and restores the prior terminal set if canonical validation fails.
For Sentry planning, the Coordinator MUST run `scripts/validate_library.py --sentry-artifacts <artifact-root>` after
analytical fan-in and before finalization. Evidence-format errors return to Evidence Topology; Fix Design schema,
readiness, worker identity, plan, or interface errors return to Fix Design. A Documenter never repairs them.
The Evidence and Fix Design activation packets MUST include their prepared contracts and assigned output paths. Each
worker writes only its assigned artifact. The Coordinator validates those files directly and MUST NOT reconstruct a
large worker result from a message relay. A released terminal `--sentry-artifacts` validation also validates the
authoritative `work_record.md`; `--allow-unreleased` is reserved for pre-publication artifact validation.
The packaged `scripts/finalize_work_record.py` renderer is the only writer of the terminal `work_record.md`. It renders
the packet into canonical Markdown, runs the packaged validator, and atomically replaces the record only after
validation passes. If rendering or validation fails, the Coordinator MUST return the exact error to the same
Documenter for a corrected packet on a Documenter-owned path; neither agent may patch the terminal Markdown by hand.

New terminal records MUST use the compact engineering projection: run and outcome summaries, repository baseline,
inputs, worker contributions, evidence, claims, decisions, actions, and the human-readable handoff. Full provider,
worker, synchronization, finalization, and runtime tables remain in a normalized snapshot using the existing
`finalization_packet.json` schema. The renderer publishes this snapshot as `finalization_snapshot.<sha256>.json`
before atomically replacing the Markdown; its content hash is the filename and the record links the exact snapshot.
Source receipts, including `runtime_closure.json`, `role_bindings.json`, `run_inputs.json`, and required
`asset_manifest.json`, remain authoritative for their observations and MUST NOT be replaced by the snapshot.
The validator MUST reject a missing or modified snapshot, a conflicting runtime receipt, or a Markdown projection
that disagrees with the snapshot, then apply all existing terminal checks to the complete normalized packet.
Historical records with full operational tables retain the existing validation path; do not migrate them implicitly.
Pre-release checks MUST NOT replace the current record or retain a new snapshot. Standard Sentry staging MUST publish
or restore the linked snapshot together with its terminal artifact set. Keep evaluation ledgers in the optional
evaluation addendum; normal runs do not acquire new telemetry requirements.

On either deterministic Standard planning path, a nonzero result is
`finalization_contract_failure`; do not add a Documenter fallback or patch generated artifacts.

On Documenter-owned paths, keep the final Documenter handle live until artifact content, plan action, outcomes, and
required artifact disposition pass the packaged finalizer in `--pre-release` mode. Before release, provide a pending
closure probe in the same schema;
the pre-release check validates the packet and candidate record without replacing `work_record.md`. Send every packet
correction to that same handle and collect the revised result. Only after the pre-release check passes, release the
handle, then write one provider-observed `runtime_closure.json` receipt. The receipt contains only the exact closure
table rows from `templates/runtime_closure.json`, records `Receipt owner: Coordinator`, and is not a second
interpretation of the workflow outcome. A Documenter-authored or ownerless released receipt fails finalization.

Before Technical Spike pre-release, the Documenter MUST write `spike_report.candidate.md` from the framework template
and invoke the packaged `--publish-technical-spike-report` mode. That mode validates the finalization-packet reasoning
graph and canonical report structure before atomically replacing `spike_report.md`. A failed candidate MUST preserve
the last valid report and MUST NOT consume a pre-release correction attempt. Handwritten heading, table, grep, or
reference checks are not substitutes for this gate. Publication requires terminal analytical worker results but allows
the Documenter's own `handoff` result to remain pending. After publication, the Documenter records its completed
`handoff` ledger and result rows before returning; pre-release still requires every worker result to be complete.

Once the final Documenter is activated, it is the sole writer for its assigned non-record artifacts and packet. The
Coordinator invokes the renderer but MUST NOT edit the packet or rendered record.

### Planning validation cases

For material regression cases, use the design’s `## Validation` table with columns `Case ID`,
`Starting state and input` and `Expected result`. Use one stable ID per row, such as `V1` or `V1a`.
Reviewers return missing cases to the design owner. When a case changes, record the evidence or decision
that supersedes it. Use only current or explicitly supplied material.
In the plan, cite each ID individually in a test table under `# 4. Test and Validation Plan`. Name rollout-only cases
in their rehearsal step as well. Compare the behavior behind each ID, including adverse outcomes and event order.
An ID match alone cannot establish coverage.

### Planning handoff

When writing a plan, open with the proposed change, its effect and the next decision. Keep technical detail below.
Compare the final validation table with the accepted design and review. Keep each safety case's
starting state, trigger and expected result. Return missing behavior to the design owner before delivery.
Link supporting detail instead of repeating it across sections. Use only current Evidence IDs in `Evidence refs`.
Flag stale actions for their owner to reconcile before publication. Preserve accepted worker rows.

## Final Handoff Reconciliation

Before releasing a final Documenter, the Coordinator MUST compare the final artifact and final answer with the runtime
record. The following values must agree: workflow state, profile status, workflow outcome, engineering outcome, plan
action, worker outcomes, remaining active handles, artifact paths, and runtime closure. A released handoff MUST contain
no stale `pending`, `active`, `in_progress`, or
`closure pending` value for a completed barrier. Return any mismatch to the same Documenter, collect the revised
terminal result, and repeat the comparison before release. A final answer that
contradicts the durable record is a handoff conformance failure even when the worker graph itself completed.

When new evidence or a decision changes an accepted finding, decision or action, return it to the owning worker to
update its status in a revised result and record the resolution with evidence. Preserve the original wording and any
remaining work as separate actions. Before handoff, reconcile those statuses with the plan and final response; apply
the same check to fresh and recovered runs.

Before the first final Documenter activation on a Documenter-owned path, the Coordinator MUST pass one finalized packet
containing worker outcomes, workflow and engineering outcomes, displayed hypotheses, artifact paths, next-action owner,
action, completion condition, plugin package/version, framework Git revision/status, and playbook name/version. The
packet is immutable once passed to the Documenter. The Documenter serializes these values as structured JSON; it does
not select, normalize, reinterpret, or reconstruct them. After the Documenter returns and is released, the Coordinator
invokes `scripts/finalize_work_record.py` with the packet, closure receipt, and record paths. An inconsistent packet is
a validation error returned to the Documenter, not authority to decide a different state or outcome.

The renderer may canonicalize mechanically equivalent representations such as spacing around model/effort separators,
known playbook title-to-path identity, framework commit/status separators, escaped Markdown table pipes, canonical role
labels, labeled provider UUID lists, one `Workflow result:` prefix, and released terminal bookkeeping. For Technical
Spike only, a candidate packet may retain workflow `State: handoff`; when all recorded worker results are complete and
the selected objective's workflow result is valid, the renderer deterministically maps that transient state to
`completed` plus the playbook-defined workflow and engineering outcomes. Released terminal
bookkeeping includes final reconciliation, finalization-schema status, runtime-closure artifact status, and removal of
obsolete finalization steps from an otherwise valid next action. It MUST NOT infer engineering facts, worker completion,
provider release, or a different workflow outcome.

The terminal work record MUST contain the canonical `# Final Handoff` block from this contract. With
`--emit-handoff`, the standalone validator checks its ordered labels, verifies that its state and outcomes equal the Run
Identity and runtime-closure tables, and emits that block after the validation receipt. The Coordinator copies the
emitted block verbatim. The canonical artifact contains workflow content only. Higher-priority instructions may require
surrounding presentation text; publish a separate outgoing file with explicit `--presentation-prefix` and/or
`--presentation-suffix` files. Publication verifies exact prefix + canonical bytes + suffix and records that text in
`handoff_delivery.json`. The shared-layout publisher adds links to the files it published at the item root after
verification and records the emitted response's digest. Send the complete publisher output verbatim. Presentation
alone MUST NOT block investigation or alter evidence, closure, or outcome gates. No replacement summary is allowed.

The terminal work record MUST retain, at minimum: work-item and repository identity; canonical `state`,
`engineering_state`, `workflow_outcome`, and `engineering_outcome`; run-isolation decision and related-run check;
durable artifact paths and required artifact-set disposition; worker result summaries; fan-in and runtime closure;
displayed hypotheses; ownership; next action; and final reconciliation. Explicit evaluation runs additionally retain
evaluation identity, continuation, activation, timing, and evaluation results. Empty
explanatory sections MAY be omitted. A
smaller record that omits any required terminal field fails finalization. Normal runs reference the owning evidence,
design, or plan artifact instead of duplicating it; record size is advisory and never a user-facing metric or gate.

Before releasing a Documenter-owned terminal or blocked handoff, the Coordinator MUST run the packaged finalizer in
`--check-packet` and then `--pre-release` mode against a pending closure probe while the final Documenter handle
remains open. The check catches packet, report, and closure-shape errors without consuming a correction attempt. It
runs the framework validator against the complete packet shape and candidate record without replacing `work_record.md`.
Return check errors to the same Documenter and repeat the non-consuming check after each correction, for at most three
correction rounds. If the check still fails, stop with the exact errors; do not spend a formal pre-release attempt on a
known-invalid packet.
The prepared packet skeleton is the Documenter's pre-release source snapshot; `runtime_closure.json` is the provider
receipt. A prepared Standard Sentry work-record skeleton is not progressively populated during analysis. The rendered
and released `work_record.md` is the authoritative terminal state. A nonzero result is a handoff conformance failure.
The first failure writes `finalization_failure.json`, permits one correction, and returns the aggregated errors to the
same Documenter. If the corrected packet fails, the second receipt sets `correction_allowed` to false, records a
shutdown deadline, and returns `finalization_contract_failure`. Never invoke a third pre-release attempt; the finalizer
rejects it before validation. Pin the declared framework identity for the entire run; if it becomes unavailable or
changes, stop with the selected adapter's identity-mismatch reason instead of substituting another framework.
After confirming the final Documenter released or terminal and recording provider closure in `runtime_closure.json`,
finalization passes only when the finalizer exits zero and its first output line is exactly
`Workflow-framework validation: passed`; the remaining output is the canonical handoff.
For a completed Technical Spike, the finalizer also rejects a released closure receipt when it lists fewer unique
provider handles than completed worker results; the Coordinator must add every completed worker handle before retrying.
If neither released nor terminal runtime closure can be verified after the Technical Spike report is published, or
after a
Feature Delivery assessment report or implementation plan is created, or a TechOps planning plan is ready, and every
worker result is complete, the Coordinator writes the blocked closure row defined under
[Worker Runtime Closure](#worker-runtime-closure) and invokes the packaged `--blocked-runtime-snapshot` mode. It
validates and saves `work_record.md` with `State: blocked` and
`Workflow outcome: blocked`, while preserving the report or plan and the original handoff packet for later
finalization. This is a blocked record, never evidence that provider workers were released or the workflow completed.
For Feature Delivery implementation planning and TechOps planning, preserve `Engineering outcome: plan_only` when the
plan itself passed pre-release validation; it remains unapproved and the workflow is not complete.

If terminal publication fails, the packaged finalizer emits a canonical provisional failure handoff from usable saved
packet fields, retaining recorded findings, explanations, plan, engineering next action, failure reason and artifact
links. It returns nonzero, emits no success receipt and does not replace work_record.md. The provisional handoff is
not a validated terminal record; failed-publication fields are blocked/unknown, and saved engineering claims are
unverified. Copy the full emitted failure report rather than a compact status paragraph. Omit unrelated skill banners.
Precheck and pre-release errors remain bounded correction feedback rather than terminal failure reports.

For successfully published records, the final answer MUST copy `state`, `engineering_state`, `workflow_outcome`, and
`engineering_outcome` from the reconciled record as distinct fields. The terminal `Engineering state` MUST use one value
from the canonical enum; a
handoff lifecycle phrase such as `handoff pending finalization` is invalid. It MUST NOT relabel `state: awaiting_input`
as the engineering state or otherwise substitute one vocabulary value for another. The selected playbook's required
artifact set is part of reconciliation:
an artifact count is not sufficient when a required artifact is absent.

Before Technical Spike pre-release, every required worker MUST have exactly one execution-ledger row and one worker
result, and their `Outcome` values MUST agree. A mismatch is returned to the same Documenter for correction.

When the workflow stops for clarification or a blocker, the next action must
name the specific decision, artifact, file, command, or owner involved. It
must explain why that action is needed and what completion looks like. “Provide
more information,” “investigate further,” and similar generic instructions are not sufficient.

The internal owner and the user action are different fields. A blocked run may have an internal owner while requiring no
technical user action beyond asking the workflow to retry. The handoff must not end with only an internal owner or an
unexplained technical instruction.

The ledger contains one compact row per activated worker and each required worker that did not reach a terminal
envelope:

| Column | Required content |
| --- | --- |
| Worker | Worker ID and role. |
| Activation/state | Required or conditional, and activated, terminal, active, or not started. |
| Outcome and summary | Terminal outcome and the worker's unique contribution; do not repeat the shared summary. |
| Confidence and limitations | Confidence plus material uncertainty, blocker, or reason it did not run. |
| Evidence or artifact | Evidence/claim references or durable artifact path. |
| Model, effort, and usage | Actual provider values when exposed; otherwise `Unknown`. |

A required worker without a terminal envelope must appear with its reason. It keeps fan-in open or the run `blocked`; it
cannot be omitted to make a profile appear successful.

An active subagent is never evidence that a stage is complete. A workflow may finish only after the fan-in barrier
passes or a documented terminal outcome explains why the remaining worker was not required.

## Worker Runtime Closure

Fan-in and runtime closure are separate barriers. A result envelope establishes the returned result, not the absence
of active worker turns or released capacity. Runtime closure accepts two provider-observed states:

- `Released`: exact provider handles, explicit release confirmations, and no active handles.
- `Terminal`: a runtime without a close operation reports every run worker inactive in a fresh status snapshot.
  Preserve exact completed, idle, failed, stopped, interrupted, or cancelled statuses, including rejected and replaced
  workers. Result acceptance separately requires completed execution. The snapshot must follow every dispatch attempt,
  including a failed redispatch, with exact provider-returned identifiers and no active worker turns. Handles may remain
  reusable and capacity release is not asserted.

Use the provider adapter's supported route. A UUID in `subAgentActivity` identifies a worker, but its completion event
alone does not prove release. A subsequent follow-up reopens the worker's activity and requires a new snapshot.
Persist artifacts and result envelopes before closure, include every activated worker and final Documenter, and record
`Receipt owner: Coordinator`. Do not interrupt running workers to manufacture a terminal snapshot. No active-turn count
may be inferred from a result message or a stale snapshot.

If neither route can be verified, `Runtime status` MUST be `Blocked`, `Closure evidence or blocker` MUST include
`worker_runtime_release_unavailable`, and `Remaining active handles` MUST be nonzero or unknown. Keep the engineering
result separate. Report the unavailable capability and adapter owner rather than an unsupported command for the user.

Before starting another lifecycle or remediation run, apply the [Concurrent Run Isolation](#concurrent-run-isolation)
gate. A clean read-only planning run may remain concurrent; any run with a writer
or shared artifact writer must wait for release or use an isolated worktree and artifact root.

Never close a worker before collecting its terminal result envelope unless the provider has explicitly confirmed a
terminal failure or that the worker is no longer running. A later run reuses durable artifacts, not live worker handles
from the previous run. If the provider cannot confirm release or a fresh terminal status snapshot, record
the unavailable-release receipt as defined above and keep that run `blocked`. A separate read-only planning run may
start under Concurrent Run Isolation when old workers are terminal and its first worker activation confirms capacity;
do not silently downgrade or claim that the earlier run was released. A force-closed active worker is a
Coordinator interruption, not evidence of provider release or worker failure.

---

# Worker Outcomes

Every worker ends in one of these outcomes:

| Outcome          | Meaning                                                                               |
| ---------------- | ------------------------------------------------------------------------------------- |
| `complete`       | Exit criteria are satisfied with recorded evidence, limitations, and planned follow-up work. |
| `needs_input`    | Required information is missing and work cannot proceed safely.                       |
| `blocked`        | An external dependency, environment, permission, or decision prevents a safe usable result at the current stage. |
| `failed`         | The worker attempted the work and encountered an error that requires review or retry. |
| `not_applicable` | The playbook determined that this worker is not required.                             |

Partial findings are preserved for every non-complete outcome.

---

# Workflow State Machine

These are the canonical workflow states. They describe where a run is now; `planning` and `remediation` remain lifecycle
values that limit how far the run may proceed.

```mermaid
flowchart TB
    intake["intake"] --> classified["classified"]
    classified --> in_progress["in_progress"]
    in_progress --> awaiting_input["awaiting_input"]
    in_progress --> blocked["blocked"]
    in_progress --> ready["ready_for_implementation"]
    awaiting_input --> in_progress
    awaiting_input --> blocked
    ready -->|approval| implementation["implementation"]
    implementation --> code_review["code_review"]
    code_review -->|changes_required| implementation
    code_review -->|accepted| validation["validation"]
    code_review -->|replanning_required| awaiting_input
    code_review --> blocked
    validation -->|in_scope_failure| implementation
    validation --> handoff["handoff"]
    validation --> blocked
    handoff --> completed["completed"]
    blocked -->|recovery| in_progress
```

| State | Meaning | Allowed continuation |
| --- | --- | --- |
| `intake` | A run was created and its execution repository and work item are being established. | `classified` |
| `classified` | Playbook, profile, lifecycle, mode, and initial constraints are selected. | `in_progress` |
| `in_progress` | A required stage or worker graph is active and has not reached its gate. | `awaiting_input`, `blocked`, or `ready_for_implementation` |
| `awaiting_input` | A human decision or missing requirement remains after bounded discovery. | `in_progress`, or `blocked` if the input cannot be obtained |
| `blocked` | An environment, permission, runtime, or indispensable-evidence problem prevents safe progress. | `in_progress` after recovery, or terminal `blocked` |
| `ready_for_implementation` | Planning fan-in passed and the playbook's required readiness artifact is ready; any needed source changes are documented. | `implementation` only after explicit approval and an implementation plan, or `awaiting_input` / `blocked` |
| `implementation` | Approved source or configuration changes are being made by the Implementer. | `code_review` or `blocked` |
| `code_review` | The Reviewer is assessing the approved change. | `implementation` for in-scope findings, `validation` when accepted, `awaiting_input` for replanning, or `blocked` |
| `validation` | Tests, build, security, runtime, or other declared validation are being run. | `implementation` for an in-scope failure, `handoff` when the gate passes, or `blocked` |
| `handoff` | Results, artifacts, ownership, and next steps are being finalized. | `completed` |
| `completed` | Required gates passed or a documented terminal outcome was recorded. | None; start a new run for new scope. |

Planning normally ends at `ready_for_implementation`, `awaiting_input`, or `blocked`. A proposed ready plan stays in
`handoff` / `in_progress` in the candidate packet; only validated finalization publishes `ready_for_implementation`.
If planning fails, preserve the original plan bytes and mark any working plan that claimed readiness as an unvalidated
draft. If a rejected packet claimed readiness, retain its original bytes and restore the working candidate to handoff;
recovery checks both the retained evidence and the current packet. Implementation re-entry requires the matching
validated terminal record and closure. Feature Delivery and
TechOps also require the passed pre-release receipt for that exact packet. A failed planning finalization cannot
authorize implementation. Preserve failed candidate artifacts as evidence for recovery.
During planning, workers may investigate and create needed playbook artifacts. Change project source only when
needed for the task; document what changed and why, and honor explicit user restrictions. The current item’s
`.thoughts` folder contains Framework artifacts, not project source code.
Shared packet updates use the validated merger or the assigned Documenter staging path. Preserve accepted findings
and report actual conflicts. Command inspection is not a filesystem security boundary; provider sandbox permissions
remain authoritative. Merge completed results sequentially.
An explicit `source_write` restriction records the Git-visible source baseline (tracked files and non-ignored
untracked files), excluding `.thoughts`, and checks it at fan-in. Preserve the baseline during continuation and
recovery. If it cannot be established, report that limitation rather than claiming read-only verification.
Remediation enters `implementation` only through explicit approval and a recorded re-entry. A failed required worker
keeps the run `in_progress` or moves it to `blocked`; it cannot be treated as successful fan-in.

`closed_no_action`, `closed_duplicate`, `closed_not_a_bug`, and `deferred` are terminal outcomes recorded with
`completed`; they are not additional normal delivery states. A playbook may add domain-specific states only when it
preserves these meanings and records every transition reason.

---

# Workflow State and Engineering State

Workflow state describes what the workflow run is doing. Engineering state describes what has been established about the
work item. They are independent: a run can be `blocked` while the work item is `approved`, or a completed planning run
can leave the work item `designed` but not approved.

Every work record MUST record both states at handoff and when recovering an interrupted run. Engineering state is not a
second state machine and does not authorize source changes.

| Engineering state | Meaning |
| --- | --- |
| `unknown` | The work item's current behavior, scope, or outcome is not yet established. |
| `understood` | The current behavior, problem, and material scope are evidence-backed. |
| `designed` | An evidence-backed implementation design or plan exists. |
| `approved` | The implementation plan is explicitly approved for remediation. |
| `implemented` | Approved source or configuration changes are complete. |
| `validated` | Declared validation passed or its limitations are explicitly recorded. |
| `released` | The approved change is deployed or otherwise externally released. |
| `stabilized` | Required post-release observation, ownership, and operational follow-up are complete. |
| `not_applicable` | The state does not apply to the selected work item or terminal outcome. |

Engineering state MAY move backward when evidence invalidates a prior conclusion. The work record MUST preserve the
reason and affected decision or claim.

---

# Evidence and Artifact Minimums

Use the [`Claims, Evidence, Decisions, and Actions Contract`](claims.md) for the durable reasoning chain. Every material
claim must identify its supporting evidence, confidence, uncertainties, and status. Every decision must identify the
claims, options, owner, and approval status. Every action must identify its authorizing decision and required gate.

Every stage must declare the artifacts it produces and the gate those artifacts satisfy.

---

# Special Workflow Extension

A special workflow is valid when it declares the same minimum contract as a normal playbook:

- purpose and entry criteria;
- work-item inputs;
- stages and dependencies;
- roles, skills, tools, and worker profiles;
- artifacts and evidence requirements;
- gates and approval points;
- failure and blocked behavior;
- terminal outcomes;
- work-record requirements.

Special workflows may add domain-specific stages and artifacts. They must not bypass the shared work-item, evidence,
lifecycle, or work-record rules.

---

# Pilot Conformance Checklist

A pilot run MUST NOT be called contract-compliant unless its work record can answer:

- Which work item was handled?
- Which playbook, lifecycle, and profile were selected?
- Which workers ran, with which roles, skills, tools, internal metadata, and observed provider settings?
- What did each worker consume and produce?
- What was each worker's unique result, outcome, and limitation?
- Did every required fan-in barrier pass before completion?
- What evidence supports the current understanding?
- Was selected related-work and asset coverage reconciled, including any required complete inventory and limitations?
- Does every action, decision, claim, and evidence reference resolve to a source-backed chain without orphans?
- Which gates passed or failed?
- What errors, blockers, and unknowns occurred?
- Were all explicitly named paths verified, including symlink targets where applicable?
- Why did the workflow finish, stop, or defer?
- What is the next action and who owns it?

### Feature Delivery and TechOps Planning Recovery

Feature Delivery recovery preserves a closed failed/completed planning invocation. TechOps recovery is limited to a
terminal workflow failure with a hash-verified packet snapshot and Run ID; a `blocked` packet state alone is not proof
that the invocation ended. Both paths preserve the prior invocation, including its attempt counters, before starting a
new planning identity in the same chat. Reconcile actual prior workers and current provider closure before preparation.
Activate every required role for the new planning identity in the playbook's dependency order. Retained findings
narrow assignments but cannot replace current-run worker results or audits. Complete required analysis before design.
Use the accepted findings carried into the new run's `finalization_packet.json`. Include the relevant findings and
their evidence IDs in the current worker assignment. Historical worker results and archive paths belong to run history.
Workers recheck applicability and investigate changed inputs or concrete gaps using current sources.
If inputs still apply, confirm them in the new result. If activation is premature, finish the missing work and retry
the same stage. Preserve accepted results under [Worker Response Corrections](#worker-response-corrections).
Recovery archives use `archive_manifest.json`: each original relative path maps to a SHA256-verified snapshot.
Distinct bytes are stored once in `runs/_objects/`; the packet, work record, failure receipt, and closure remain
readable in the prior run folder, along with the published work-record snapshot. Use the manifest to resolve other files
for historical review. A matching archive can be reused on retry; a conflicting archive must be preserved.

An `awaiting_input` planning handoff may preserve a structurally validated partial Draft plan with owned unresolved
decisions and its Clarification Brief. It grants neither full-ticket readiness nor implementation approval. Only a
ready, explicitly approved plan may enter remediation. Failure publication records current `errors` separately from
`historical_errors`, preserves retry accounting,
and must not reset the exhausted same-invocation correction budget. Historical errors are previously reported;
their presence alone does not establish a current blocker or prove resolution.

### Guarded Activation Delivery and Repair

A provider may deliver the complete guarded instructions through an immutable current-root dispatch file. The
context audit permits an exact echo of that file in tool output only after verifying its hash, current Run ID, prepared
bundle hash, and canonical contract plus typed assignment. The immutable dispatch receipt retains the original
binding across an ordinary supported rebind. Preservation locators inside verified instruction output are metadata.
Only exact historical files explicitly assigned in `input_paths` may be read through supported read commands;
unassigned archives, renamed backup folders, historical writes, and memory references remain subject to the gate.
The trace exporter MUST attach the current Run ID and derive dispatch path/hash and binding role from the recorded
parent launch. It pairs provider calls with their outputs. Quoted commands inside an authorized transcript and locators
inside a current-run inventory are source data, not newly executed operations. Unknown or mixed unsafe operations do
not receive the read-output exception; actual unassigned reads and historical writes remain rejected.
Read provenance also covers mixed source searches and packet reads within an assigned source directory. Comparison
strings in verified read-only JSON inspection are search data; file operands remain audited. These rules apply equally
to fresh and recovered runs and grant no authority to open a referenced session.
Read verification resolves literal Python paths and fixed file lists, including `Path` joins, before classifying output.
Computed reads through packet locators remain unverified; metadata never grants authority to follow those locators.

The canonical launch message names its SHA256 and makes verification and reading the supplied file the self-contained
first task. The worker reads the full file before analysis. Source access includes assigned, verified current-run worker
chats and exact sources the current user authorized; a work-item key or task link does not authorize previous attempts.
A short launch notice is not a replacement for the role contract. Modified instructions require a new file and a fresh
guarded dispatch.

A provider may hide the compact launch message. In that case, a passed runtime audit with a paired, complete read of
the matching immutable dispatch proves the worker received its instructions; it does not prove the exact launch text.
Do not call an opaque message or an unverified suspicion a proven mismatch. Without contrary evidence, continue only
after the usual status, result, and other gates pass, and preserve the visibility limit. If a concrete contradiction
cannot be verified or resolved, keep the affected result unaccepted and report the limitation without inventing proof.

A provider-proven message mismatch rejects that result, not all previously accepted work. Preserve the trace and
actual/expected message hashes, pause downstream dispatch, and reserve one repair for that bound role using the existing
rejected-result guard. A complete file read does not override a proven mismatch. Only completed workers may be
corrected or replaced. Audit the corrected turn before fan-in; another repair for the same role is blocked. Name-only
file discovery does not constitute reading archived analysis.
Unknown tool operations and actual archive content reads retain the context gate.

Do not edit exported launch errors or audit outcomes to manufacture a rejected trace. Recovery rechecks launch errors
against provider evidence. A separately observed violation that the runtime audit cannot establish must retain its
exact operations in a workflow-failure report; it does not authorize rewriting the audit or bypassing recovery guards.

For newly prepared TechOps and Feature Delivery analytical results, trace export records the completed result's path
and SHA256. Merge and final trace checks require those bytes to remain unchanged. The Coordinator must not edit a
worker's result to resolve schema or upstream-row conflicts. Return corrections to the owning worker through the
supported guarded path. Workers reference upstream IDs without copying or redefining upstream rows.

A terminal workflow-failure receipt binds an immutable packet snapshot and its Run ID. It may establish the closed
invocation for explicit planning recovery after reconciliation changes the live packet. Recover from the verified
snapshot, preserve later packet changes in the archive, and disclose that those changes require review. Actual provider
closure remains required. Failed preparation or an exhausted invocation prohibits further dispatch until supported
recovery succeeds.
TechOps and Feature Delivery workflow-failure reporting reconstruct native provider inventory from the registered
ledger and retain Terminal closure or a concrete Blocked receipt. That closure does not validate analytical findings.

Analytical merging uses the same field schema as finalization. Empty tables preserve accepted rows. Repeated IDs must
have identical contents; a corrected finding needs a new ID and an explicit supersession. References must resolve
before fan-in replaces the packet. Never manually delete accepted evidence to make a merge pass.
