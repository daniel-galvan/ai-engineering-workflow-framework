---
title: Technical Spike Run Prompt
version: 0.5.39
status: Pilot
owner: Engineering
last_updated: 2026-12-14
depends_on:
  - ../contracts/workflow_execution.md
  - ../playbooks/technical_spike.md
---

# Technical Spike Run Prompt

These fields define run-specific plugin inputs. Invoke `$ai-engineering-workflows:run` with the relevant fields and
context. The shared contract and selected playbook own execution behavior. Preserve supplied context and place explicit
decisions in the authoritative confirmed-input section. Populate
the prompt only from the current user request, references explicitly named for this run, and facts retrieved from those
references. `MEMORY.md` may be read as background guidance only. Current user instructions and current-run evidence take
precedence.
Memory alone MUST NOT establish a task finding or justify an implementation decision. Verify task-specific memory claims
against currently authorized sources. References in memory do not authorize opening previous chats, sessions, or runs.
Use only this chat and current-run artifacts, and verified worker chats created by this run. Do not include or rely on
unrelated chats, sessions, or other memory files
unless the current user explicitly identifies and authorizes the exact source. Verify current claims against
current evidence. Do not open unassigned `.thoughts` run archives. Use `None` for unused optional fields.

```text
Run the Technical Spike playbook.
I explicitly request each worker's assigned model and reasoning effort from the Model Effort Policy.

Work item: <JIRA-TICKET-ID-OR-URL-OR-STABLE-ID>
Playbook: <PATH-TO>/ai-engineering-workflow-framework/playbooks/technical_spike.md
Framework revision (required for evaluation runs): <FULL-GIT-COMMIT>
Framework worktree status: clean
Execution profile: standard
Lifecycle: planning
Requested outcome: technical_answer
Spike objective: execute_spike

Use `technical_answer + execute_spike` to investigate a bounded technical question. Use
`spike_assessment + review_spike` to assess an existing Spike report or document. A request for
`implementation_plan` belongs to Feature Delivery and conflicts with this playbook. Record Playbook Selection
`Primary goal` exactly as `Execute technical spike` or `Review technical spike`. The machine-facing
`Requested outcome` (`technical_answer` or `spike_assessment`) and `Spike objective` (`execute_spike` or
`review_spike`) select the route; neither value may be copied into `Primary goal`.

Execution repository (optional; omit when running from the main checkout root):
<ABSOLUTE-PATH-OR-OMIT>

Primary code scope (optional; when known):
<PROJECT-PATH-OR-UNKNOWN>

Provider/runtime configuration (optional execution-repository runtime view; use `Not provided` when absent):
<PATH-TO-EXECUTION-REPOSITORY-PROVIDER-CONFIGURATION-OR-Not-provided>

Continuation (omit this entire section for a new investigation):
- Run type: Spike follow-up / Interrupted profile recovery
- Previous work record or Spike report: <ABSOLUTE-PATH-OR-REFERENCE>
- New evidence, decision, constraint, or recovery reason: <DESCRIPTION>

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
- For a new `execute_spike`, Jira-discovered linked historical Spikes, designs, prior decisions, and archived work
  records are excluded unless the prompt explicitly declares them as comparison or supporting inputs; discovery alone
  does not authorize reading or citing them.
- Compare an explicit requested outcome with the selected objective before preparation. Stop with `run_goal_conflict`
  when they disagree; use the playbook default when the outcome or objective is omitted.
- Copy an explicit `Requested outcome:` line into input-manifest row `RUN-GOAL-001`; when omitted, record the selected
  playbook default with playbook provenance.
- The requested profile and planning lifecycle default to the playbook values. The Delivery Activation Barrier is not applicable:
  Technical Spike never enters remediation or changes production source or external systems.
- The Coordinator must activate the required workers without substituting for them and report actual worker outcomes,
  fan-in, and runtime closure. Never claim successful execution when the required graph is incomplete.
- Workers receive prepared role envelopes and typed stage assignments. Do not make them reread the complete framework
  contract, run skill, prompt template, or examples.

Spike question and bounds:
- Primary question: <ONE-DECISION-RELEVANT-TECHNICAL-QUESTION>
- Assessment criteria or control domains: <NONE-OR-SEMICOLON-SEPARATED-LIST-OF-CRITERIA>
- Timebox or evidence budget override (optional): <OMIT TO USE THE PLAYBOOK DEFAULT>
- Success criterion override (optional): <OMIT TO USE THE PLAYBOOK DEFAULT>
- Explicit non-goals: <NONE-OR-DESCRIPTION>

Prompt-completeness gate: only Primary question is mandatory for a new execute_spike run. The playbook supplies the
timebox, baseline success criterion, requested outcome, and objective. Pass `--primary-question` to preparation and
pass `--success-criterion` or `--timebox-minutes` only for explicit run-specific overrides. Do not invoke the launcher,
create a temporary manifest, query Jira, or read repositories until the question is present and non-placeholder.

Review target (required for `review_spike`; otherwise `None`):
- Existing Spike report or document: <URL-OR-ABSOLUTE-PATH-OR-NONE>
- Claimed conclusion or recommendation: <DESCRIPTION-OR-UNKNOWN>

Comparison reference (optional for `execute_spike`; otherwise `None`):
- Existing Spike report or document: <URL-OR-ABSOLUTE-PATH-OR-NONE>
- Comparison rule: Establish findings and a recommendation independently, then record agreements, contradictions,
  or omissions. Never use the reference as the answer or as the investigation's source of truth.

Additional supporting artifacts (optional; guides, reports, logs, or other non-code materials):
- Path or URL: <SUPPORTING-ARTIFACT-OR-NONE>
  Intended use: <REASON-OR-OMIT>

Additional code scopes (optional; include only when relevant):
- Path: <PROJECT-OR-REPOSITORY-PATH-OR-NONE>
  Why it is relevant: <REASON-OR-OMIT>
  Intended ref: <USER-SELECTED-BRANCH-REVISION-OR-UNKNOWN>

Confirmed user decisions and constraints (authoritative; do not reopen):
- <NONE-OR-DECISION-OR-CONSTRAINT>

Known Jira context (unverified until recovered):
- Immediate parent: <UNKNOWN-OR-URL>
- Ancestor Story, Epic, or Initiative: <UNKNOWN-OR-URLS>
- Relevant siblings or linked work: <NONE-OR-URLS>
- Related documents, pull requests, or decisions: <NONE-OR-REFERENCES>

Evidence and experiment hints (unverified until reconciled):
- Suspected repositories, components, services, or owners: <HINT-OR-NONE>
- Candidate checks, experiments, logs, metrics, or test commands: <HINT-OR-NONE>
- Constraints, dependencies, privacy boundaries, or environment limits: <NONE-OR-DESCRIPTION>

Additional supplied context (preserve and classify):
- <NONE-OR-DESCRIPTION-OR-REFERENCE>

Additional run-specific constraints or approvals:
- <NONE-OR-ENTER-CONSTRAINT>

Follow the selected playbook and its required dependencies.

Writing requirement: make the report and handoff easy to read. Start the report with the required
Plain-Language Summary. Use short sentences, define technical terms the first time they appear, and explain why a
command, revision,
or file path matters. Keep exact technical values for verification, but pair them with a simple explanation. Do not use
technical detail as a substitute for stating the answer, the uncertainty, or the next action.

At handoff, copy the contract's canonical human-readable block emitted by the finalizer exactly. Do not add a summary
before or after it. The block contains the disposition, evidence, uncertainty, next action, budget, and artifact links.
Do not include Run Metrics or
Worker Timing unless this prompt explicitly declares an evaluation or benchmark run. Reserve `plan_only` for a run that
produced a usable implementation plan; Technical Spike never does. Keep workflow and engineering outcomes distinct.

Keep `Execution profile` exactly `standard` or `deep`; record `Lifecycle` separately as `planning`. Keep prompt
conformance as `pass` or `fail:<missing fields>`. Keep `State`, `Engineering state`, `Workflow outcome`, and
`Engineering outcome` as separate fields. Engineering state must use a canonical enum value, never a lifecycle phrase.
A pre-release `State: handoff` packet must not claim `Workflow outcome: completed`; the packaged finalizer performs that
terminal transition. The handoff `Workflow result` must be exactly one allowed disposition, not a combined status sentence.

Make `spike_report.md` self-contained with compact direct repository/document evidence. The final response is the
complete canonical block emitted after terminal validation; do not write a separate summary. On finalization failure,
link `finalization_failure.json` instead of claiming terminal validation passed.
For every Evidence ID cited outside Method and Evidence, include an exact Direct Evidence row or a source-specific
Method and Evidence row with an exact locator or command and a substantive observation. Preserve named material
integration participants and explicitly mark their evidence status or unknown.

For `execute_spike`, keep `Review target` as `None`. An existing Spike is a comparison reference only and may be read
after independent findings and a recommendation are established. For `review_spike`, the existing Spike is the review
target and `Comparison reference` is `None`.

For `execute_spike`, choose exactly one `Workflow result`: `Question answered`, `Partially answered`, or `Inconclusive`.
For `review_spike`, choose exactly one: `Accepted`, `Changes required`, or `Inconclusive`.
```
