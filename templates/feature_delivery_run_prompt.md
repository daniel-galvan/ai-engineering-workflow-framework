---
title: Feature Delivery Run Prompt
version: 0.5.39
status: Pilot
owner: Engineering
last_updated: 2026-12-14
depends_on:
  - ../contracts/workflow_execution.md
  - ../playbooks/feature_delivery.md
  - ../templates/asset_manifest.json
  - ../templates/specification_assessment.md
---

# Feature Delivery Run Prompt

These fields define run-specific plugin inputs. Invoke `$ai-engineering-workflows:run` with the relevant fields and
context. The shared contract and selected playbook own execution behavior. Preserve supplied context and place explicit
decisions in the authoritative confirmed-input section.
Populate the prompt only from the current user request, references explicitly named for this run, and facts retrieved
from those references. `MEMORY.md` may be read as background guidance only. Current user instructions and current-run
evidence take precedence.
Memory alone MUST NOT establish a task finding or justify an implementation decision. Verify task-specific memory claims
against currently authorized sources. References in memory do not authorize opening previous chats, sessions, or runs.
Use only this chat and current-run artifacts, and verified worker chats created by this run. Do not include or rely on
unrelated chats, sessions, or other memory files unless the current user explicitly identifies and authorizes
the exact source. Verify current claims
against
current evidence.
Do not open unassigned `.thoughts` run archives. Use `None` for unused optional fields.

```text
Run the Feature Delivery playbook.
I explicitly request each worker's assigned model and reasoning effort from the Model Effort Policy.

Work item: <JIRA-TICKET-ID-OR-URL>
Playbook: <PATH-TO>/ai-engineering-workflow-framework/playbooks/feature_delivery.md
Framework revision (required for evaluation runs): <FULL-GIT-COMMIT>
Framework worktree status: clean
Execution profile: standard
Lifecycle: planning
Requested outcome: implementation_plan
Planning objective: implementation_planning

Use `implementation_plan + implementation_planning` to design a feature. Use
`specification_assessment + specification_assessment` to judge an existing Spike, proposal, or specification. For
`specification_assessment`, record Playbook Selection `Primary goal` exactly as `Specification assessment`; do not
infer readiness from the ability to list future work.
For an approved remediation re-entry, use `Lifecycle: remediation`, `Requested outcome: feature_delivery`, and
`Planning objective: feature_implementation`. Prepare with `--continuation --remediation-reentry --approval-reference`
and preserve the prior lifecycle history. A later follow-up within that remediation uses only `--continuation`.

Execution repository (optional; omit when running from the main checkout root, using the monorepo root when applicable):
<ABSOLUTE-PATH-TO-REPOSITORY-ROOT-OR-OMIT>

Provider/runtime configuration (optional execution-repository runtime view; use `Not provided` when absent):
<PATH-TO-EXECUTION-REPOSITORY-PROVIDER-CONFIGURATION-OR-Not-provided>

Continuation (omit this entire section for a new investigation):
- Run type: Planning follow-up / Interrupted profile recovery / Remediation re-entry
- Previous work record, plan, or handoff: <ABSOLUTE-PATH-OR-REFERENCE>
- New evidence, decision, constraint, or recovery reason: <DESCRIPTION>
- Approval reference: <REQUIRED-FOR-REMEDIATION-OR-NONE>

Runtime bootstrap:
- For a versioned evaluation, compare this populated prompt with the canonical template. Record `prompt_conformance` and
  stop with `run_prompt_nonconformant` when a required field is missing or altered.
- Use the launcher and prepared worker contracts as the compact runtime surface for every profile and lifecycle.
  Read the selected playbook identity, defaults and active-stage instructions. Load specific contract, integration or
  provider sections only when needed; read missing ranges if output is truncated. Do not bulk-load reference documents;
  templates and examples are not runtime instructions.
- The shared contract and selected playbook own lifecycle, worker activation, recovery, fan-in, and handoff behavior.
- Preserve all supplied context. Current explicit user decisions and constraints are authoritative and must not be
  reopened or overridden by historical conclusions.
- Compare the requested outcome with the selected objective before preparation. Stop with `run_goal_conflict` when
  they disagree; do not drop either instruction or silently prefer the later field.
- Copy the explicit `Requested outcome:` line into input-manifest row `RUN-GOAL-001` with source `Current user request`,
  authority `Explicit user outcome`, and classification `requested outcome`. Never infer it from `Planning objective`.
- The requested profile and lifecycle are mandatory. Planning is read-only; remediation requires explicit approval and
  a passed Delivery Activation Barrier before edits.
- The Coordinator must activate the required workers without substituting for them and report actual worker outcomes,
  fan-in, and runtime closure. Never claim successful execution when the required graph is incomplete.
- Before activating downstream planning workers, `feature-context` must create `asset_manifest.json` from a complete
  Jira attachment/history read and every declared asset source. A Jira description or attachment filename is not an
  asset review.
- Feature Delivery requires the explicit current-run input manifest; a generated-minimum manifest cannot establish the
  complete set of additional asset sources.

Primary code scope (optional):
- Path: <PROJECT-PATH-OR-NONE>
  Intended ref: <USER-SELECTED-BRANCH-REVISION-OR-UNKNOWN>
  Corresponding input row: `Classification: code scope`; do not set `Asset source: true`

Additional code scopes (optional):
- Path: <ADDITIONAL-PROJECT-OR-REPOSITORY-OR-NONE>
  Intended ref: <USER-SELECTED-BRANCH-REVISION-OR-UNKNOWN>
  Corresponding input row: `Classification: code scope`; do not set `Asset source: true`

Supporting materials (optional):
- Source ID: <OPTIONAL-ID>
  Path or URL: <ABSOLUTE-FILE-OR-FOLDER-PATH-OR-URL>
  Intended use: <DESCRIPTION-OR-UNKNOWN>

The Coordinator classifies supplied materials under the shared input contract; the user need not label or route them.
Inventory task evidence as supporting assets. Register engineering guidance and defer its contents until an assigned
engineering question needs relevant sections. When purpose is unclear, inspect a bounded outline or content sample.

Confirmed user decisions and constraints (authoritative; do not reopen):
- <NONE-OR-DECISION-OR-CONSTRAINT>

Known Jira context (unverified until recovered):
- Immediate parent: <UNKNOWN-OR-URL>
- Ancestor Story, Epic, or Initiative: <UNKNOWN-OR-URLS>
- Relevant siblings or linked work: <NONE-OR-URLS>
- Related documents, pull requests, or decisions: <NONE-OR-REFERENCES>

Feature context and constraints (unverified until reconciled):
- Desired outcome: <DESCRIPTION-OR-UNKNOWN>
- Expected behavior or acceptance criteria: <DESCRIPTION-OR-UNKNOWN>
- Suspected repository, component, owner, or rollout: <HINT-OR-NONE>
- Explicit non-goals: <NONE-OR-DESCRIPTION>
- Constraints, dependencies, or release timing: <NONE-OR-DESCRIPTION>

Register each supplied task-evidence artifact as a current-run input using its exact path or URL. The asset gate
includes direct evidence and any additional sources marked `Asset source: true`. Register a supplied
`codex://threads/` reference used only for decision history as
decision continuity; register material product or specification content separately as an asset source.

Additional supplied context (preserve and classify):
- <NONE-OR-DESCRIPTION-OR-REFERENCE>

Additional run-specific constraints or approvals:
- <NONE-OR-ENTER-CONSTRAINT>

Follow the selected playbook and its required dependencies.

Asset gate:
- Enumerate the complete Jira attachment inventory, including an explicit empty/unavailable result.
- Recursively enumerate every declared folder, including hidden entries and symlinks; enumerate every declared file or
  URL individually.
- Review every available asset with the appropriate method. Images and screenshots require visual inspection or
  rendered reading, not metadata-only review.
- Record source IDs, asset IDs, locators, availability, observations, review status, relevance, disposition, and
  evidence references in `asset_manifest.json`.
- Do not create `implementation_plan.md` or report `ready_for_implementation` until the asset manifest status is
  `passed`; unresolved retrieval or review becomes `awaiting_input`.

At handoff, use the contract's canonical human-readable template. Do not include Run Metrics or Worker Timing unless
this prompt explicitly declares an evaluation or benchmark run. Reserve `plan_only` for a run that produced a usable
implementation plan. Preserve distinct
`Workflow outcome` and `Engineering outcome` fields.

For `specification_assessment`, choose exactly one `Workflow result`:
- `Ready for implementation`
- `Ready with explicit follow-ups`
- `Not ready for implementation`

Map the first two to `ready_for_implementation`; map the last to `awaiting_input` with
`implementation_plan_action: omit` and a Clarification Brief. A follow-up is non-blocking only when it cannot materially
change scope, ownership, architecture, security or privacy controls, acceptance criteria, or validation strategy.
Create `specification_assessment.md` for either result and do not create `implementation_plan.md`. Use Engineering
outcome `solved` for a ready assessment or `partially_solved` when input is needed. The playbook owns the coverage and
readiness criteria; the run prompt only needs its work item, objective pair, and genuinely run-specific context.
```
