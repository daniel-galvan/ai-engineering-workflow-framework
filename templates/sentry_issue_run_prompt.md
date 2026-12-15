---
title: Sentry Issue Remediation Run Prompt
version: 0.5.39
status: Pilot
owner: Engineering
last_updated: 2026-12-14
depends_on:
  - ../contracts/workflow_execution.md
---

# Sentry Issue Remediation Run Prompt

Invoke the installed `$ai-engineering-workflows:run` skill from the product repository. For a new investigation
using live Sentry, supply the issue details and include the primary code scope only if you know it.
Select the `ai-engineering-workflows:run` skill in Codex; mentioning the plugin alone does not invoke it.

```text
Use $ai-engineering-workflows:run. Run the Sentry Issue Remediation playbook.

Work item: <STABLE-WORK-ITEM-ID-OR-URL>
Sentry issue: <FULL-SENTRY-ISSUE-URL>
Playbook: playbooks/sentry_issue_remediation.md
```

## Defaults and optional inputs

Omit anything that does not apply. The Coordinator resolves defaults, classifies inputs, and verifies access.

| Field | When to supply it |
| --- | --- |
| Work item | Required. Supply the issue key or URL used to identify this work. A Sentry short ID does not by itself identify a Jira issue. |
| Sentry issue | For live evidence, use the full URL or give the stable Sentry issue ID and organization slug. A work-item key alone does not identify a live Sentry issue. |
| Evidence source | Omit for an ordinary live-only run with a Sentry issue URL. Use `mixed` to combine live evidence with supplied occurrence artifacts, or `supplied_occurrence` for an explicitly offline run with a supplied occurrence. |
| Execution profile | Defaults to `standard`. Specify `deep` when you want the deeper analysis. |
| Lifecycle | A new run defaults to `planning`. Request `remediation` only when reentering with an approved implementation plan and its approval reference. |
| Execution repository | Defaults to the task's product repository. Give its absolute path when the task starts elsewhere. |
| Primary and additional code scopes | Optional absolute component or repository paths. Include the intended ref when it matters. Reference-only scopes can be marked as such. |
| Supporting artifacts and context | Optional paths or URLs for payloads, logs, screenshots, or other evidence. Include relevant symptoms, expected behavior, known boundaries, and confirmed decisions or constraints when available. |
| Provider/runtime configuration | Omit to use bundled definitions. Supply a verified path only when using an optional execution-repository runtime view. |
| Continuation | Omit for a fresh run. To continue or recover, give the previous record or handoff and what changed or needs recovery. |

For extra context, add only the lines you need:

```text
Primary code scope: <ABSOLUTE-COMPONENT-PATH>
Supporting artifact: <PATH-OR-URL>

Confirmed user decisions and constraints (authoritative; do not reopen):
- <DECISION-OR-CONSTRAINT>

Additional supplied context (preserve and classify):
- <SYMPTOM-EXPECTED-BEHAVIOR-OR-REPRODUCTION-CLUE>
```

For an evaluation only, include the following fields to pin a comparable build:

```text
Framework revision (required for evaluation runs): <FULL-GIT-COMMIT>
Framework worktree status: clean
```

## Coordinator reference

The launcher and selected playbook own execution. Users do not paste this reference into the prompt.
Use only this chat and current-run artifacts, and verified worker chats created by this run. Read other sources only
when this run authorizes them. Background memory cannot establish a task finding. Verify material current-state
claims against current evidence and do not open unassigned `.thoughts` run archives.

Run-input rules:

- Treat all user-supplied prose, including context written before the formal run fields, as input to classify into the
  fields below.
- Preserve explicit decisions as authoritative constraints.
- Register every material detail in the current request in the run input manifest before worker activation, including
  supplied repository paths and supporting artifacts. Preserve the original value, source, authority, classification,
  expected use, and status; do not reduce an asset path to an unverified hint.
- Use `Classification: code scope` for repository or project paths and `Classification: supporting artifact` for
  separately supplied non-code materials.
- Explicitly supplied current-run context and artifacts take precedence over historical conclusions. Live Sentry or
  runtime evidence is additive unless the user explicitly selects live-only analysis; it must not replace named assets.
- Manifest keys are case-sensitive. Use `schema_version: 1`, `status: "explicit"`, the canonical `precedence_rule`,
  and `inputs` rows with `Input ID`, `Input or artifact`, `Source or path`, `Authority`, `Classification`,
  `Expected use`, and `Status`; add one row for every material current-run input.
  The minimum shape is:
  ```json
  {"schema_version":1,"status":"explicit","precedence_rule":"<canonical precedence rule>","inputs":[
    {"Input ID":"IN-001","Input or artifact":"<short value>","Source or path":"<source or absolute path>",
     "Authority":"<authority>","Classification":"<classification>","Expected use":"<use>","Status":"Registered"}
  ]}
  ```
- Treat possible causes and suspected fault locations as unverified hints.
- Map an explicit flow `A emits or sends to B; B returns a response to A` as `event_origin_repository: A` and
  `downstream_or_return_path: B -> A`. Do not infer these roles from a “primary code repository” label.
- Set `candidate_fault_repository` from the stated suspected fault location; otherwise use `Unknown`. Never swap it with
  the event-origin repository just because it is the primary or execution repository.
- Populate the full framework Git commit and require a clean framework worktree for comparable evaluation runs.

If the session runs in a managed worktree, use that worktree for source operations and keep durable
`.thoughts/<WORK-ITEM-ID>/` artifacts under the execution repository root resolved by the shared contract.

## Runtime bootstrap

- For a versioned evaluation, compare the populated prompt with this template. Record `prompt_conformance` and
  stop with `run_prompt_nonconformant` when a required field is missing or altered.
- Use the launcher and prepared worker contracts as the compact runtime surface for every profile and lifecycle.
  Read the selected playbook identity, defaults and active-stage instructions. Load specific contract, integration or
  provider sections only when needed; read missing ranges if output is truncated. Do not bulk-load reference documents;
  templates and examples are not runtime instructions.
- The shared contract and selected playbook own lifecycle, worker activation, recovery, fan-in, and handoff behavior.
- Preserve all supplied context. Current explicit user decisions and constraints are authoritative and must not be
  reopened or overridden by historical conclusions.
- Honor the requested profile and lifecycle, or use the defaults above. Planning is read-only. Remediation requires
  explicit approval and
  a passed Delivery Activation Barrier before edits.
- The Coordinator must activate the required workers without substituting for them and report actual worker outcomes,
  fan-in, and runtime closure. Never claim successful execution when the required graph is incomplete.
- Verify the framework revision and clean status before loading instructions. Stop with `framework_revision_mismatch`
  and regenerate the prompt if the checkout differs or is dirty. Do not create, switch, or detach another framework
  worktree to make a stale prompt match.
- Pin the preflight-resolved packaged framework root for the entire run. If that root disappears or changes, stop with
  `plugin_revision_mismatch`; do not discover or switch to another installed plugin package.
- The execution-repository `.codex/agents/` path is an optional runtime view. When it is absent, resolve each named
  provider agent definition from the bundled framework/plugin or selected work-graph binding.
- After preflight, follow the launcher's status check and preparation steps. The Coordinator creates the explicit
  current-run input manifest. Preparation archives prior attempts as applicable and persists `run_inputs.json`.
  If preparation reports a generated-minimum manifest, stop with `run_input_manifest_required` before activating
  workers. Pass each prepared role's exact configured model and effort explicitly.
  Capture the current turn start before checking activity. A task created at or after the
  captured current turn start is the current run.
  If an earlier run still has an active writer, stop with `run_already_active`.
  Immediately inspect each provider activation's applied model, effort, and fresh-context metadata against the manifest
  when the runtime exposes those values. The native dispatch record must prove the exact explicit launch arguments;
  if applied telemetry is unavailable, record `Not exposed; ...` with that binding and do not claim it was observed as
  applied. Unavailable telemetry alone is not a mismatch. A returned mismatch or rejected binding is a
  configuration-conformance failure and must not reach fan-in. Do not adapt, escalate, or inherit
  Coordinator values. If a required definition cannot be
  resolved or bound, stop with `provider_configuration_unavailable`; do not use inherited defaults.
- Activate every delegated worker with `fork_context: false` or the provider-equivalent fresh-context option. Start
  every packet with `Coordinator initialization: complete` and prohibit the worker from running the launcher skill,
  `run_preflight.py`, or `prepare_run.py`. Use only the current task's in-task `spawn_agent`/collaboration runtime.
  Never use `create_thread`, `fork_thread`, or `send_message_to_thread` for workers. Verify the in-task runtime before
  `prepare_run.py`; stop with `worker_runtime_unavailable` when it is absent.
- Downstream workers consume their provider role, typed assignment, and relevant artifacts. Do not instruct them to
  reread the complete playbook or core contracts.
- Active artifacts are direct children of the prepared artifact root. Do not recursively search or reuse
  `archive/` or legacy `runs/` archives unless this is an explicit continuation or recovery run.
- For Standard planning, do not activate a Documenter for either readiness result. The packaged deterministic Standard
  finalizer owns implementation-plan or clarification-brief rendering plus terminal rendering. Retain the final
  Documenter only for Deep planning and remediation. An initialization acknowledgement never satisfies final handoff.
- The Coordinator performs Standard initialization directly; never spawn or delegate an `initialize` worker.
- Before preparation or worker activation, the Coordinator applies the Sentry source-access gate: read the exact
  supplied issue and latest event, or stop with `required_source_unavailable`, zero workers, and no artifact root.
  Supplied logs do not waive required live access or silently change the run to `supplied_occurrence`. An offline
  investigation requires the user's explicit selection. After the gate, the
  evidence worker exclusively owns raw Sentry queries and initial repository topology. It reuses the successful gate
  observations and selected route. A direct issue
  lookup requires a stable issue identifier and organization slug (or a URL carrying both). When only a work-item
  key is present, record `supplied_occurrence` and do not call the issue endpoint with a missing organization.
  If required access later fails, stop analysis and downstream activation and close active workers.
  Request the latest event first (`limit: 1` when supported). For Standard, allow one Sentry tool-discovery call.
  Allow at most three Sentry data queries, 30 seconds per query, and 90 seconds total. Never enumerate projects or fan
  out across organizations and
  datasets. When only a supplied occurrence exists, use it without broad Sentry discovery.
- Apply the [Loki preflight](../integrations/sentry.md#conditional-correlated-loki-preflight)
  before preparation when its event and service scope are already known. Pass its observation or skip reason to the
  evidence worker; do not block on optional log access.
- Before that worker starts, Standard initialization is limited to turn-start capture, framework/repository/path
  verification, applicable source-access checks, authoritative-input registration, the minimal work-record skeleton,
  and worker configuration/activation. Do not search candidate source, history, or tests during initialization;
  Sentry reads are limited to the access gate.
- Before worker activation, record the concurrent-run decision. Read-only planning may share a clean revision. When
  another run is active, remediation or any writer requires a separate managed worktree and artifact root. Stop with
  `run_already_active` for the same work item unless this is an explicit continuation or recovery run.
- Before recording no active related run, check provider-visible active tasks and sibling work-item artifact roots.
  Record the method and timestamp; when neither is available, record `Unknown; detection unavailable`, not `None`.
- Every activation packet must include each assigned Input ID's short value, source, authority, and expected use. An ID
  without its value is not a delivered input; reconcile all assigned IDs with `inputs_consumed`.
- Use the exact hashed role envelope and `worker_runtime_guard` paths emitted in `role_bindings.json`. Validate the
  envelope before spawn, include it unchanged before the typed assignment, and run the guard before interrupt, close,
  replacement, or fan-in. A running worker must remain active; elapsed time alone never authorizes interruption.
- Pass every explicit current-run skill or plugin enable/disable directive to every worker and correction turn. A
  disabled skill or plugin must not be loaded, invoked, or reactivated.
- The active parent session is the Coordinator by default. The `orchestrator` binding is policy metadata unless the
  provider explicitly creates a coordinator child; record the actual parent model/effort and
  `Coordinator execution: active parent session; no dedicated Coordinator worker spawned`.
- When a user supplies a relative framework artifact reference, preserve it and include the verified canonical path in
  the same input manifest. Do not report the relative reference unavailable when the canonical artifact is delivered.
- Do not poll a released handle. Count any post-closure poll as a coordination error and report it separately.
- For Standard planning, create one minimal work-record skeleton and do not edit it before deterministic finalization.
  Start the evidence worker after initialization with the prepared `normalized_evidence_contract.md` and assigned
  output path; validate completed `normalized_evidence.md`, then run any required conditional analytical worker and
  activate Fix Design with every validated analytical input. Retain intermediate
  ledgers in Coordinator state. For either readiness result, the packaged deterministic finalizer is the sole writer of
  the selected plan/clarification artifact, final packet, closure receipt, and terminal work record.
- Pass Fix Design `UPSTREAM-001`, the exact validated `normalized_evidence.md` path, every original
  supporting artifact path, the prepared `fix_design_result_contract.json`, and the assigned
  `fix_design_result.json` output path. Do not activate it while normalized
  evidence is absent or still being written; do not replace either with a Coordinator-written summary. Immediately
  send the provider-returned activation handle to Fix Design; it must not write the assigned file before receiving that
  exact value. Validate the assigned file directly; the Coordinator must not reconstruct its JSON from a worker reply.
- Require normalized evidence to contain the playbook's canonical Contract Delta table with its Markdown separator,
  exact five boundary rows, and evidence references. Accept any Markdown heading level for `Contract Delta`.
- Select `live_sentry` only from an explicit Sentry issue URL or separately identified Sentry issue ID with an
  organization slug. `mixed` adds supplied current-run occurrence/artifacts after that direct resolution. A
  Sentry-shaped work-item key is not an issue ID unless the prompt labels it as one. Without an explicit identity, use
  `supplied_occurrence`, do not perform organization/project/issue discovery, and record `Sentry issue: not supplied`
  plus `Sentry identity: unresolved (no stable Sentry issue identifier was supplied; a work-item key is not treated
  as one)`.
  Never send an issue request with a missing organization parameter.
- Require Evidence Topology to run `validate_library.py --normalized-evidence <artifact-path>` before returning. A
  producer-format repair within the initial activation does not consume the analytical correction allowance.
- During planning, run a unit or integration test only when one existing focused command can change the diagnosis,
  owning boundary, or readiness. First record the hypothesis, discriminating outcomes, disposition change, and runner
  availability. Otherwise put the regression and remaining suites in the implementation plan.
- For Standard, activate Repository Integrator only for one recorded cross-repository question, the local evidence that
  can answer it, and the exact ownership, readiness, or scope disposition that will change. If that disposition cannot
  be stated or the question requires production state, skip it. Record both gate answers; missing production state that
  local source cannot supply fails the gate.
- Before any repository becomes evidence, record its role, branch, full revision, clean status, selected ref, release
  mapping, and evidence eligibility. Reject undeclared feature-branch behavior as baseline or production evidence.
- Use only this chat and current-run artifacts, and verified worker chats created by this run. Do not include or rely on
unrelated chats, sessions, or other memory files
unless
  the current user explicitly identifies and authorizes the exact source. Keep authorized historical context distinct
  from current evidence and verify current-state claims against current evidence.
- Before analytical fan-in, audit each exposed provider tool trace with `validate_worker_runtime.py --trace`. Reject or
  quarantine results containing `forbidden_context_reference:*` or `context_conformance_failed`; an unavailable trace
  is `context-unverified` and must not be reported as independently audited. The Pilot Standard finalizer may continue
  with the worker's self-attested result when every other contract gate passes; trace-unavailable evidence is never
  stronger than self-attestation.
- Separate event emitter, comparison owner, baseline producer, deployed route owner, candidate divergence owner, and
  confirmed defect owner. A local checkout mismatch does not exclude a deployed service without release mapping.
- When Contract Delta shows field-keyed baseline content reduced to scalar or message-only destination input, Fix Design
  must include the upstream producer/request boundary and an affirmative field-preservation change. A downstream-only
  plan or an interface contract that leaves the scalar request unchanged is not ready for implementation.
- When Standard Fix Design returns either `ready_for_implementation/create` or `awaiting_input/omit`, first validate
  `normalized_evidence.md` and `fix_design_result.json`, then release every activated analytical worker. Run the
  `standard_planning_finalization.finalizer` recorded in `role_bindings.json` exactly once. Pass the artifact root, the
  exact Evidence Topology handle, the active Coordinator model/effort, the preflight framework revision/status, and
  every relevant repository as `--repository 'ROLE=/absolute/path'` and each conditional analytical worker as
  `--completed-worker 'WORKER=UUID'`. Include only conditional workers that actually activated; omit a skipped
  conditional worker and let the finalizer record its `not_applicable` decision. Provider-role aliases for the implicit
  Evidence/Fix workers are accepted only when their handles match those results. Pass `--provider-release-confirmed`
  only after every analytical release succeeds.
  When provider traces are exposed, pass validated traces as `--worker-trace 'WORKER=/absolute/trace.json'`; otherwise
  the finalizer records trace auditing as unavailable and does not imply independent context conformance.
  The script renders exactly one disposition artifact: `implementation_plan.md` from the complete structured plan and
  interface contract, or `clarification_brief.md` from the complete structured clarification. It stages and validates
  `finalization_packet.json`, `runtime_closure.json`, the selected artifact, and `work_record.md`, then publishes that
  terminal set transactionally. Do not activate a Documenter, create a candidate plan/packet, run pre-release
  finalization, or patch generated Markdown on this path. A nonzero result is
  `finalization_contract_failure`; preserve the artifacts and error instead of adding a model-based fallback.
- For Deep planning or remediation, pass the final Documenter one immutable finalized packet. It
  populates `templates/finalization_packet.json` as the
  structured `finalization_packet.json`; it does not select, normalize, or reinterpret state, readiness, outcomes,
  worker results, or artifact actions. While that worker remains active, the Coordinator runs packaged
  `scripts/finalize_work_record.py --pre-release` against a pending closure probe and returns any error to the same
  worker. After the pre-release check passes, release the worker, write exact provider closure rows to
  `runtime_closure.json`, then run the finalizer normally; neither role patches terminal Markdown by hand.
- On a Documenter-owned path, if finalization finds inconsistencies, return the aggregated error to the same Documenter
  once; the Coordinator must
  not edit the packet or rendered record. If the corrected packet still fails, stop within two minutes with
  `finalization_contract_failure`, preserve the error and artifacts, and release all handles.
- Before release, reconcile the final artifact and answer with the durable record. Workflow state, profile status,
  workflow/engineering outcome, plan action, worker outcomes, active handles, artifacts, and runtime closure must agree;
  return stale `pending` or `active` values to the same Documenter for correction.
- The final handoff is rendered from the finalized `work_record.md`; copy it verbatim and do not write a competing
  summary. If it contains `Best current explanations:`, copy that complete section without omission or rewriting.
- Finalization must retain the contract's required terminal fields and playbook artifact set. Keep `state`,
  `engineering_state`, `workflow_outcome`, and `engineering_outcome` distinct and copy their exact values to the final
  answer as `Workflow outcome` and `Engineering outcome`; matching artifact counts alone do not pass.
- Use canonical Sentry artifacts: `normalized_evidence.md`, `fix_design_result.json`, and `clarification_brief.md` when
  the result is `awaiting_input`; create `implementation_plan.md` only when the readiness gate allows it.
- The fix-design result must be one structured JSON object containing the shared identity, input, conformance, checks,
  supported boundary/change, `interface_change`, `interface_contract`, `plan_readiness`,
  `implementation_plan_action`, and blocking-unknown fields. For an interface change, the contract must state the exact
  surface and semantic request/response behavior, absence semantics, compatibility precedence, and rollout. Proposed
  wire names may remain explicitly proposed when those semantics and the remediation boundary are selected; record
  exact-name confirmation as a plan check. Fix Design includes complete structured `plan` content in the same canonical
  JSON result when readiness is
  `ready_for_implementation`, or complete structured `clarification_brief` content when readiness is `awaiting_input`;
  the deterministic Standard finalizer copies that content into the selected artifact. A Documenter persists it only
  on Deep/remediation Documenter-owned paths.
- `awaiting_input` means `omit` and produces a Clarification Brief. Every blocker must identify its decision type,
  question, unavailable reason, evidence, and at least two materially different fix implications. Do not defer an
  established boundary and intended change unless every blocker is evidenced to invalidate that change. Any blocker
  marked `invalidates_supported_change: true` must include `contradicting_evidence_refs` and at least one structured
  `observed_competing_boundaries` entry containing an affirmative current-run observation for a materially different
  boundary or fix. A missing observation, unavailable release mapping, or merely possible code path is not competing
  evidence. Only `ready_for_implementation` permits plan creation; both Standard readiness results use deterministic
  finalization, while other profiles and lifecycles follow their playbook-defined Documenter path.
- Before validating Fix Design, run packaged `normalize_fix_design_result.py --artifact-root <artifact-root>`. This
  explicit producer-format repair may only convert equivalent values to the canonical contract and does not consume the
  analytical correction allowance. Return a blocked or still-invalid result to the same worker. Never semantically
  normalize or silently reinterpret readiness, outcomes, evidence, boundaries, or intended changes. Send each
  analytical worker at most one aggregated
  correction. If its corrected result still fails, stop with `analytical_contract_failure`, preserve the errors and
  artifacts, and release all handles; do not resume or replace that worker.
- After an analytical contract failure, mechanically finalize the packet, closure receipt, and authoritative work
  record with packaged `finalize_work_record.py --analytical-failure`, the exact
  `--analytical-failure-stage`, and one `--completed-handle` for every released
  analytical worker, plus its required runtime and framework arguments before answering. Pass the evidence artifact
  only when it exists; an Evidence Topology runtime failure before artifact creation omits that argument. The final
  response must be copied from that finalized record.

When the user supplies repository or project paths, preserve their `Intended ref:` when stated. Register supporting
artifacts with their purpose and preserve any known topology, reporter context, and explicit decisions. Treat suspected
causes and ownership as hints until verified.

## Integration and handoff

Integration:
- Use the playbook's configured Sentry MCP integration.
- Do not request or use SENTRY_AUTH_TOKEN.
- Do not load a token-based Sentry skill when the configured MCP integration is available.

Additional run-specific constraints or approvals:
- For `planning`: document any needed source changes, honor user restrictions, and make no external-system changes.
- For `remediation`: execute only the approved implementation plan after the
  explicit approval gate and required-worker fan-in; do not update external
  systems without separate approval.

Follow the selected playbook and its required dependencies.

At handoff, report requested/executed profile, profile status,
required-worker activation, fan-in status, and runtime-closure status.
If analytical workers returned hypotheses, include `Best current explanations`: the strongest hypothesis and up to two
alternatives, with confidence and one short reason each. Use common words, short sentences, and explain framework terms.
Use the contract's canonical human-readable handoff. Do not include Run Metrics or Worker Timing unless this prompt
explicitly declares an evaluation or benchmark run. Reserve `plan_only` for a run that produced a usable implementation
plan; otherwise use `partially_solved` for useful incomplete diagnosis. Preserve distinct `Workflow outcome` and
`Engineering outcome` fields. Use the exact ordered labels and canonical enum spellings from the contract, including
`State`, `Workflow outcome`, `Engineering outcome`, and `Implementation plan`. Copy artifact paths exactly.
