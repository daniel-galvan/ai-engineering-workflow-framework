---
name: run
description: >-
  Select and run the canonical AI Engineering Workflow Framework playbook for a work item. Use only when explicitly
  invoked to start a framework run.
---

# Run an AI Engineering Workflow

## Active run after context compaction

Context compaction does not start a new invocation. Preserve the current Run ID, artifact root, pinned package root,
lifecycle, user decisions, worker handles, and next pending gate in the continuation summary. Resume from the exact
current-run `role_bindings.json`, `finalization_packet.json`, and `runtime_dispatches.json` when present; query the
recorded worker handles for fresh status before dispatch or fan-in. Keep `run_inputs.json` and its hash unchanged.
Do not rerun preflight or preparation, reread this entire launcher, or search plugin caches. Preserve the work-item ID
in the continuation summary.

`MEMORY.md` may be read as background guidance only. Current user instructions and current-run evidence take precedence.

Memory alone MUST NOT establish a task finding or justify an implementation decision. Verify task-specific memory claims
against currently authorized sources. References in memory do not authorize opening previous chats, sessions, or runs.
Use only this chat and current-run artifacts, and verified worker chats created by this run. Do not include or rely on
unrelated chats, sessions, previous runs, or other memory files unless the current user explicitly identifies
and authorizes the exact source. Verify current-state claims against evidence from this chat and its current-run
artifacts.

Use helper paths from the prepared role bindings and read only the section needed for the pending gate. Compaction
does not authorize another worker, restart, lifecycle change, or import of historical evidence. If the current-run
identity cannot be recovered from these exact files, stop with that limitation instead of discovering another run.
The launcher reread restriction avoids unnecessary context growth. If the launcher is accidentally reread, retain
this run and continue from its pending gate; do not report a workflow failure for the reread alone. The runtime
context audit and its guards still apply, and an actual forbidden-context or guard rejection requires truthful
failure handling.

These continuation rules apply only while that run is active. An authorized reentry after terminal closure is a new
invocation: run package preflight first, then the required status projection, before reading or searching run artifacts.

## Test scope

After package preflight, apply the shared [Test Scope](../../contracts/workflow_execution.md#test-scope) rule before
selecting or authorizing tests. For technical decisions, apply
[Engineering recommendations](../../contracts/workflow_execution.md#engineering-recommendations). Run preparation
includes both rules in each worker packet.

## Browser Access

In fresh runs, continuation, and `RECOVER`, use only the user's existing Chrome session for browser-based evidence
reads. Do not use the in-app browser, including for previews and hidden tabs. Select Chrome explicitly by literal
ID `"chrome"` before opening a link. Never let the URL select a browser. Follow the
[Codex browser access rules](../../providers/codex.md#browser-access) for all reads. Every worker receives these rules.

## New invocation

1. Treat the active installed `SKILL.md` location as authoritative. Derive the package root from that file
   (`Path(active_SKILL.md).parents[2]`); do not open or search a user-supplied cache path. A versioned path in the
   prompt is only a declared identity to compare, never an instruction to `sed`, `find`, `rg`, or search another cache
   version. Do not ask the user for a framework checkout path.
   If the active skill's package is no longer available, stop before preparation. Ask the user to start a new task and
   invoke the installed skill again; carry forward the work-item and any already granted approval. Do not silently
   replace the missing package or change an active run's binding.

2. Invocation gate: do not begin with repository discovery, status checks, `AGENTS.md`, or playbook reads.
   Use chat commentary for progress; run preflight in a standalone literal tool call before any summary-tool lookup.
   If the host has not already provided this active skill's contents, read only the active installed `SKILL.md`.
   The first framework tool call that reads the repository, prepares a run or dispatches a worker must follow a
   passing standalone package preflight. Launcher reads and packaged CLI `--help`/`-h` requests are permitted
   beforehand, including together in one command. Do not search other memory files, rollout summaries, unrelated
   session logs, or unrelated chats before or after preflight unless the current user identifies the exact source and
   explicitly authorizes its use. A standalone read-only `MEMORY.md` lookup is background guidance and may precede
   preflight; do not combine it with repository or task discovery.
   A work-item key or link to the current task does not authorize lookup of previous attempts. Never combine the skill
   read with repository guidance or a playbook.
   After preflight, never call `list_threads` directly: its raw output includes unassigned chat content.
   For the related-run check, execute only step 7's exact status-only JavaScript projection through `functions.exec`.
   A direct inventory call makes preparation reject this turn with `parent_unassigned_thread_discovery`.
   Before preflight, do not read `PLAYBOOK_CATALOG.md`, any playbook, contract, provider definition, template,
   validator, sibling `.thoughts` root, or plugin cache directory. Run:
   `python3 <framework-root>/scripts/run_preflight.py`. The script derives the package root from its own location; do
   not construct or pass a separate framework-root argument. Preflight also validates the shipped static library.
   Mandatory presentation text from other active instructions does not block preflight or investigation. Preserve
   higher-priority instructions and record their required surrounding text separately at publication as described below.

   Native Codex preflight resolves the current parent record from its runtime identity and turn metadata.
   An optional `--provider-session <path>` must match that resolved record; it cannot select an older fragment.
   Normal preflight and preparation commands omit `--provider-session`; both resolve and verify the current native
   chat automatically. This also applies when Python constructs the preparation argv and input JSON: do not embed
   a session-log path in that wrapper. The status-projection helper and runtime collector use their documented inputs.
   This audits executed calls in the latest native turn, not quoted instructions or returned text. A rejected parent
   context is an early terminal block; do not activate workers or continue after acknowledging contamination. Read
   only sources named by the current user or required by the selected playbook. Never follow a link, identifier,
   or artifact reference into another chat/session unless the current user explicitly authorizes that exact source.
   Execute all later framework helpers, including delegated Documenter commands, with absolute paths from this root.
   Preparation binds that root and plugin identity; changing directories does not select another framework package.

   Before code inspection, editing or planning, obtain missing local `AGENTS.md` guidance only in the target directory
   and its ancestors up to the verified source checkout root. Use `.thoughts` only for framework-flow artifacts such as
   fan-in/fan-out outputs; it is not a code, test, infrastructure, project, or repository path. Do not check
   `.thoughts/<WORK-ITEM-ID>` or its `.thoughts` parent for `AGENTS.md`, and do not search parent directory trees.
   Instruction files are optional: check existence, read those present, and continue when absent. Never promote a
   missing instruction-file probe into a required worker input.
   Check explicit candidate paths with guarded reads that combine existence checks and content reads; these exact-path
   reads need no separate filename listing. Never run a repository-wide `AGENTS.md` search. Reuse complete instructions
   and absence checks in the current agent's context; when code scope expands, check only new ancestor directories.
   Repeat checks or reads only for changed paths or instructions, incomplete output, or context lost after compaction.
   A parent read or a file-path summary does not deliver complete instructions to a fresh worker. Issue-only analysis
   and workflow-artifact work do not initiate additional source-instruction discovery; honor explicit read requirements.
   Run filename discovery in a separate tool result from content reads or searches; mixed outputs may not prove which
   references are names only. Run gates separately, or use fail-fast command chaining;
   inspect each exit status. When batching independent calls through `functions.exec`, keep each nested `tools.*`
   invocation inline with literal arguments in `Promise.allSettled([...])`; do not build command arrays and invoke tools
   through `.map` callbacks or closures. The parent audit intentionally fails closed when it cannot resolve nested tool
   arguments.
   Pass `--declared-framework-revision <FULL-SHA>` when the prompt declares one, and pass
   `--declared-framework-diff-sha256 <SHA256>` only for a prompt-declared dirty snapshot. Preflight admits that snapshot
   only when its tracked binary diff matches the declared digest exactly, no untracked files exist, and package
   validation passes; it reports `framework_status: dirty_snapshot`. Without the matching digest, dirty source remains
   blocked. This pins an uncommitted evaluation candidate without treating it as clean.
   A declared dirty snapshot cannot hide worktree changes made after the digest was recorded; stop if the digest no
   longer matches.

   For an explicit versioned plugin path in the prompt, pass `--declared-plugin-path <prompt-path>` to
   `run_preflight.py`; do not pass it to `prepare_run.py`. Omit the option when no versioned path is declared.
   A missing, stale, or different path is `plugin_revision_mismatch`; do not search another cache version or silently
   substitute a checkout. An undeclared, changed, or untracked dirty framework is `framework_revision_mismatch`.
   Stop before worker activation and report the preflight reason and `preflight_elapsed_ms`. Treat a completed
   process with exit status 0 as a passed preflight even when the app hides stdout; do not rerun it solely because
   the JSON payload is not visible. Retry only after a timeout, nonzero exit, or an objectively malformed result
   whose status cannot be determined.
   For a `functions.exec` launch, use `const result = await tools.exec_command({...});` followed by
   `text(JSON.stringify(result));` so the audit can bind a yielded session ID to that command. A yield is not a timeout:
   poll that same session without input until it finishes; do not launch a second preflight while the first is running.
   Capture the current-turn start from provider metadata when available; otherwise read the clock immediately after
   this preflight. Use that timestamp only for elapsed-time reporting on an early source-access block.

3. Handle the preflight result.

   ### If preflight is blocked

   On a preflight block, stop this invocation immediately after capturing and reporting the exact preflight JSON. Do
   not create an artifact root or work record, load any playbook, template, validator, or cache file, run another
   framework command, query external systems, or activate workers. This preflight did not initialize a run, so
   no terminal work record is required. Report the reason, `preflight_elapsed_ms`, active package root, and
   `worker_activation_attempts: 0`, then give one remediation and stop. This receipt is terminal: do not retry, repair,
   or continue in the same invocation.
   A later question about why a run blocked is a request for explanation, not authorization to restart it or repeat
   preflight. Start a new run only on an explicit new run request.

   ### If preflight passes

   3a. After a passing preflight and before reading any repository, Jira, playbook, contract, provider, or historical
   artifact, apply the prompt-completeness gate. For Technical Spike require a populated `Primary question`; resolve
   the timebox, success criterion, requested outcome, and spike objective from the selected playbook unless the prompt
   supplies a complete compatible override pair. Reject explicit placeholders such as `<...>` or `None`, and reject
   `Not provided` for required fields unless the selected prompt template defines it as the absent-value sentinel for an
   optional field. The framework resolves provider settings for every playbook; do not request a configuration path
   in the run prompt. Honor an explicitly supplied provider override; `Not provided` means use the defaults. Return
   `run_prompt_incomplete:<field>` only for unresolved required values. Do not create a temporary input manifest, invoke
   `prepare_run.py`, or perform context discovery before this gate passes.
   For a normal new TechOps planning run, the only required user-authored launcher values are the work-item ID or URL
   and the selected TechOps playbook. `Execution profile` and `Lifecycle` are optional and resolve to `standard` and
   `planning`; derive the execution repository from the current task unless the user names another. Do not expand the
   user's prompt with framework revisions, preflight commands, provider/runtime paths, worker lists, artifact paths, or
   other orchestration instructions. Derive these from the active skill, package, current repository, and playbook.
   Ask only for unresolved material user decisions or required input that the playbook cannot derive.

4. The execution repository is the source repository being investigated or remediated, including for planning-only
   runs. When a maintenance Coordinator launches a run from the framework checkout for another source repository,
   explicitly pass that source repository as `--execution-repository`; do not use the framework checkout as its artifact
   root. Product-source edit prohibitions do not relocate the run's artifacts into the framework repository.
   Use the current repository unless the user explicitly names another repository. Preparation resolves its main Git
   checkout as the execution repository and durable artifact root; the active equivalent worktree remains the source
   checkout. Use returned `execution_repository`, `source_checkout`, and `artifact_root` paths unchanged. Never create
   `.thoughts` in a linked worktree, even when that worktree was named explicitly. Non-Git record folders retain their
   declared path. Do not ask for an Execution repository field when the current repository is unambiguous.
   A managed worktree may lack permission to write the main checkout's artifact root. If preparation returns
   `artifact_root_permission_denied`, rerun the same command and complete manifest through the provider's scoped
   filesystem approval mechanism for that exact root. On Codex use `exec_command` with
   `sandbox_permissions: "require_escalated"` and a path-specific justification. This applies only to a local artifact
   permission denial; it never bypasses a connector or source-access restriction. Keep both returned roots unchanged.
   If scoped approval is unavailable or rejected, report the exact restriction and stop; do not relocate artifacts.
   New items use the shared directory layout by default. Use the returned `artifact_root` in commands, playbook
   instructions, and worker assignments. Existing flat items continue to resolve to their recorded layout.
   Publication places the final work record and finished deliverables at the item root as regular files. Keep working
   files and validation receipts in `run/` and history in `archive/`. Use the active record for validation,
   continuation, and recovery. Use the active plan in `artifact_root` for approval and remediation re-entry.
   When an archived run has a `handoff_history*.md`, use that navigation view for its archived artifact links; the
   original handoff remains unchanged as a receipt and may contain paths to the active run.
   Use `work_record_history*.md` for archived work-record navigation when present; the original remains unchanged.
   Keep temporary command output, diagnostic files, and recovery files inside the returned artifact root.
   Never redirect them to `/tmp`, a repository root, or another directory. Before the artifact root is prepared, use
   tool output or this chat's context only; do not create temporary files. Include this restriction in every
   worker assignment and recovery instruction.

5. When the prompt supplies an existing playbook, resolve relative paths against the verified packaged framework root,
   use it directly, and do not read `PLAYBOOK_CATALOG.md`; record the primary evidence, primary goal, closest
   alternative, and selection rationale from the supplied playbook and request.
   Read the catalog only when no playbook was supplied or the supplied path is unavailable or materially contradicted by
   the evidence. Make the requested profile and lifecycle explicit; when omitted, record the playbook defaults
   (`standard` + `planning`) before worker activation.
   Extract one requested outcome before preparation. When omitted, use the selected playbook's configured default. Use
   `technical_answer` for bounded investigation, `spike_assessment` for review of an existing Spike,
   `implementation_plan` for implementation planning, and `specification_assessment` for readiness assessment, and
   `feature_delivery + feature_implementation` for an approved Feature Delivery remediation re-entry. Resolve the goal
   from the approved lifecycle before preparation; a planning default must not carry into delivery. Compare it with the
   supplied playbook objective. If they differ, preserve both as authoritative inputs and stop with `run_goal_conflict`;
   do not silently prefer the later field.
   Copy an explicit populated `Requested outcome:` field when supplied. An unambiguous named objective such as Feature
   Delivery `specification_assessment` is also explicit; use that outcome and its matching objective even without
   labeled fields. If no outcome is named, use the selected playbook default and provenance. A contradictory override
   stops with `run_goal_conflict`.

   Record every explicit current-task skill or plugin enable/disable directive as an authoritative run constraint.
   Include it in every fresh worker packet and correction turn. A worker must not load, invoke, or reactivate a
   disabled skill or plugin.
   Treat every new framework run as current-chat and current-run only, including verified worker chats created by that
   run. Do not consult other memory files, rollout summaries, unrelated session logs, or unrelated chats unless the
   current user explicitly identifies and authorizes that exact source. Do not open an unassigned `.thoughts` run
   archive because a historical note references it.

   Before analytical fan-in for Sentry, TechOps, or Feature Delivery, use the prepared `runtime_evidence.collector` and
   `runtime_evidence.ledger` when declared. Extract dispatches from the verified current parent session and export the
   exact child session with its fresh provider status observation. Use the canonical binding key as `--agent`, not a
   stage label. For TechOps, the `failure-path` workstream's `--agent` value is `dependency_analyst`; keep it distinct
   from the `failure_path` artifact name and `/root/failure_path` task handle. After each worker completes, first
   run the prepared collector in ledger-refresh mode with only its parent-session, parent-thread, run-start, and
   ledger arguments; this creates or refreshes `runtime_dispatches.json`. Do not inspect that file before this call.
   Match the current-run provider handle to its exact child UUID in the refreshed `thread_mappings`, using this run's
   activation or `SubAgentActivity` event. Confirm fresh terminal status before the first trace export using
   [the collection sequence](#worker-trace-collection). Use `list_agents` for status only, never to discover worker
   identity. Never enumerate the native sessions directory or search other session files. If neither status source
   provides a correlated observation, report a collection failure. Never substitute turn completion time for
   observation time.
   Do not manually reconstruct a trace or inject delivery flags. The collector derives omitted dispatch timestamps from
   its verified ledger and recognizes authenticated complete instruction reads. Missing export fields or parser errors
   are collection failures; reconcile them once without repeating analysis or spending a worker replacement. Preserve
   rejected traces and export reconciliation to a new path. If collection still fails, report the framework blocker
   promptly rather than dispatching another analytical worker.

   Before redispatching a worker after an in-turn correction, check its provider trace for a corrected artifact write
   after the message. Confirm that it satisfies the specific requested correction, validate it, and record the tool-call
   identity, dispatch time, artifact hash, and validation result as `Dispatch consumption evidence`, with
   `Dispatch consumed: true`. Obtain fresh terminal status including `Latest turn completed at`; an earlier turn start
   is permitted only with this consumption proof.
   Do not use completion time alone, or request a new turn solely to repair the start timestamp. Empty dispatch
   acknowledgements remain unresolved; reconcile them with mapped child execution and fresh status, not another retry.
   Audit each provider tool trace when exposed with
   `python3 <framework-root>/scripts/validate_worker_runtime.py --trace <current-run-trace.json>`.
   Treat `forbidden_context_reference:*` or `context_conformance_failed` as contamination and do not fan in that
   result. Before declaring a trace unavailable, try the provider thread-read/export operation for the exact child
   (Codex: `read_thread` with `includeOutputs: true`). Record the attempted route and concrete error or capability
   absence.
   Keep collaboration handles separate from Codex thread UUIDs. Use `read_thread`/`wait_threads` only with a verified
   thread UUID returned or mapped by the provider; never pass a `/root/...` task handle to those tools. If no mapping
   or supported export exists, record that operation absence once and use the collaboration status route. Do not
   repeat the same invalid identifier probe.

   The Coordinator collects and audits each worker's trace after its response. A pending audit alone does not make
   the worker's own work blocked or establish an audited pass. Record a successful audit in `runtime_audits` before
   fan-in. If no trace can be obtained, record `context-unverified` in the worker result's `Uncertainties / blockers`
   and do not imply an independently audited pass; self-attestation is not an audited pass.
   For Sentry Fix Design, keep the typed `context_conformance: pass` field as worker self-attestation; record audit
   uncertainty separately and never replace that field with `context-unverified` in an assignment.
   Pilot Standard Sentry and TechOps planning may continue with a context-unverified result only after evidenced
   retrieval failure and when every other contract gate passes; trace-unavailable evidence is never stronger than
   self-attestation.

   ### TechOps Jira access

   5a. For Jira-backed TechOps Issue Remediation, before loading the full playbook, contracts, or template, select an
   available Jira connector and read the exact supplied issue key once through its issue-read operation, with only the
   bounded retries in [Jira Transient Read Recovery](../../integrations/jira.md#transient-read-recovery). Try the direct
   Atlassian MCP connector first when available; Rovo is an app-backed alternative, not a mandatory route. A resource or
   account lookup is not this probe. If authentication fails or no issue-read operation exists, try at most one distinct
   configured Jira connector; never retry the failed route through another operation. Preserve `not_found` and
   `permission_denied` as item-specific results rather than connector-wide failures. If no route reads the exact issue,
   run the blocked receipt command in the Jira Integration's
   [TechOps source-access gate](../../integrations/jira.md#techops-issue-remediation-source-access-gate), using
   `OPERATION_UNAVAILABLE` when no provider code exists. Copy its JSON receipt and give one access-restoration action.
   Stop before repository analysis, before creating an input manifest, before `prepare_run.py`, and before artifact root
   or work-record creation; make zero worker activation attempts. Create no artifact root or work record. Do not
   substitute historical Jira data. After success, pass the route and safe material issue observations to the
   `issue-evidence` worker as specified in the [Jira read path](../../integrations/jira.md#read-path). A successful
   issue read does not prove access to report-bearing comments; collect those under the TechOps playbook's evidence
   requirements after initialization.

   ### Feature Delivery Jira access

   5b. For Jira-backed Feature Delivery, before loading the full playbook, contracts, or template, select an available
   Jira connector and read the exact supplied issue key once through its issue-read operation, with only the
   bounded retries in [Jira Transient Read Recovery](../../integrations/jira.md#transient-read-recovery). Try the direct
   Atlassian MCP connector first when available; Rovo is an app-backed alternative, not a mandatory route. A resource
   or account lookup is not this probe. Bind the successful connector, issue-read operation, and safe material issue
   observations in the `feature-context` worker packet as specified in the
   [Jira read path](../../integrations/jira.md#read-path); the worker MUST use that connector first for its Jira reads.
   A missing required scope may use one distinct app-backed route only after that route reads the same exact issue.
   Record the route per scope. If the initial issue read returns an authentication failure such as `USER_NOT_LOGGED_IN`,
   or no issue-read operation exists, try at most one *distinct* configured Jira connector. Never retry the same failed
   connector through another operation. If neither route can read the issue, run (use `OPERATION_UNAVAILABLE` when no
   provider code exists):

   ```bash
   python3 <framework-root>/scripts/source_access_receipt.py --source Jira --work-item <key> \
     --operation <attempted-operation> --provider-code <SAFE_ERROR_CODE> \
     --started-at <current-turn-RFC3339-start>
   ```

   Exit status 2 with a JSON `status: blocked` receipt is the expected block; a parser error is not a receipt. Copy the
   receipt and give one access-restoration action. Stop without an input manifest, artifact root, work record, worker,
   or assessment. Do not substitute historical Jira data or call the result `awaiting_input` or
   `Not ready for implementation`. Preserve `not_found` and `permission_denied` as item-specific outcomes, not
   connector-wide authentication failures. The context worker must still enumerate the issue hierarchy, links, history,
   and assets; a successful item read proves none of those scopes.

   ### Sentry access

   5c. For Sentry Issue Remediation with an explicit Sentry issue ID or URL, apply the
   [Sentry source-access gate](../../integrations/sentry.md#source-access-gate) before loading the full framework,
   creating an input manifest, preparation, repository analysis, or worker activation. Use the enabled tool inventory
   and at most one tool-discovery call to find a configured Sentry issue/event read route. Read the exact requested
   issue and its latest event through that route; connector discovery or organization visibility is not item access.
   Try at most one distinct configured route after a failure, never an unchanged failed route. Bound each read to
   30 seconds and the whole gate to 90 seconds. Do not search projects or unrelated issues, request credentials, or
   open an unauthenticated public-web route. If no route can read both required records, run:

   ```bash
   python3 <framework-root>/scripts/source_access_receipt.py --source Sentry --work-item <key-or-issue-id> \
     --operation <attempted-operation-or-issue_event_read> --provider-code <SAFE_ERROR_CODE> \
     --started-at <current-turn-RFC3339-start>
   ```

   Use `OPERATION_UNAVAILABLE` when no read operation exists. Report the blocked receipt and one access-restoration
   action, then stop with zero worker activation attempts and no artifact root or work record. Supplied logs do not
   waive this gate or silently change `live_sentry` or `mixed` to `supplied_occurrence`. Proceed without live access
   only when the user explicitly selects an offline supplied-occurrence investigation; record that changed scope and
   do not claim the supplied data belongs to the inaccessible issue. Pass the successful route and safe issue/event
   observations to Evidence Topology, including the selected event's material resource and workflow identifiers as
   specified in the source-access gate, so it can reuse them without repeating the access probe. If live access fails
   later, stop further analysis and downstream activation, report `required_source_unavailable`, and close
   already-started workers.
   For a live Sentry URL, use the current parent record resolved by preflight and preparation.
   Preparation retains provider and supplied-log releases in the hashed input rows before summarization.
   The packaged resolver checks exact parent identity and current-turn metadata across reopened fragments;
   it reads no analytical outputs. A resolution failure is a concrete provider-evidence blocker.
   An explicitly selected offline source uses `Evidence mode: supplied_occurrence` in its input row. Preserve every
   `Observed releases` value with its Input ID in normalized evidence, compare named source revisions for the inspected
   paths, and keep receiver deployment mapping distinct from client release identity.

   ### Linked Grafana evidence

   5d. Before preparation and worker activation, apply the
   [Grafana evidence access check](../../integrations/README.md#linked-grafana-evidence) to links in the current prompt
   and in Jira issue or Sentry issue/event data already retrieved at the source gate.
   For the exact linked dashboard, panel, or query, check for a configured Grafana connector first. If a browser is
   needed, use the user's existing Chrome session under [Browser Access](#browser-access). Record the locator, source,
   access status, and a redacted observation or usable evidence reference in the input manifest. Pass it to the worker
   that needs it.
   For an indispensable input that remains unavailable, use the existing `source_access_receipt.py` blocked path with
   `--source Grafana` and operation `linked_evidence_read`. Use `OPERATION_UNAVAILABLE` when no authorized route exists
   or `AUTH_REQUIRED` when the attempted route requires sign-in. For other failures, notify the user promptly and
   preserve the missing evidence and its impact in the run. Apply the same check to links found later in evidence the
   playbook already selects. The Coordinator resolves access or records the limitation before dependent analysis.
   For Sentry, also apply the [Loki preflight](../../integrations/sentry.md#conditional-correlated-loki-preflight)
   after any required Sentry source-access gate and before preparation when the event and known configuration identify
   correlation or trace ID, timestamp, service, data source, and selective query. Use Grafana MCP first and the existing
   Chrome session only if needed under [Browser Access](#browser-access). Follow the preflight's bounds and pass its
   result or skip reason to Evidence Topology when activated. Register it in a fresh input manifest; for continuation
   or recovery reusing a frozen manifest, leave that manifest unchanged and record the observation in current evidence.
   Do not block on optional log access.

   ### Continuation and remediation source access

   5e. For an explicit continuation or remediation reentry, after the applicable source-access gate and before
   repository discovery, artifact-tree searches, manifest creation, or provider status calls, run the helper with
   `--status-projection --continuation` and execute its complete projection as described below. Use exact current
   artifact paths; never recursively list the artifact root or search its archived runs. Do not issue a direct
   `list_threads` call. If the status-projection helper or its provider status projection blocks, stop before
   preparation. This does not mean stopping on the separate preparation result `existing_run_not_terminal`: for a
   fresh-run request, use ordinary Start preparation and its automatic archival path below. When reentering a terminal
   run from a different chat, do not run the old parent's live evidence collector from the new chat;
   remediation reentry verifies the saved native ledger and terminal closure against their original parent.
   For an approved remediation reentry from a terminal run, prepare with both `--continuation` and
   `--remediation-reentry` plus the recorded `--approval-reference`; `--continuation` alone resumes an existing run.
   A finalized, published TechOps remediation run can reenter with the same approved plan and verified candidate.
   A blocked engineering result does not require a workflow-failure receipt. Preparation verifies the unchanged
   finalized record, original successful finalizer output, delivery, candidate, planning history, and terminal closure
   before archiving anything. Carry accepted planning inputs forward; create fresh review and validation inputs.
   During planning, workers may create needed artifacts in the current item’s `.thoughts` folder using appropriate
   tools. At ordinary fan-in, inspect any source diff and require files and reasons in the worker report and
   work record; honor explicit user restrictions.
   `.thoughts` is Framework artifact storage, not project source code. Shared packet updates go through the validated
   merge or the assigned Documenter staging path. Preserve accepted findings and report actual conflicts.

6. Use this launcher, the prepared worker contracts and binding manifest as the compact runtime surface for every
   playbook, profile and lifecycle. Read the selected playbook's identity, defaults and active-stage instructions;
   load specific contract, integration or provider sections only when the current operation needs them. Do not bulk
   read the complete execution/claims contracts, work-record template, examples or inactive stages at startup.
   Their requirements remain authoritative; compact loading does not waive a gate. Read each needed section completely
   in bounded ranges; if output is truncated, obtain the missing range before acting. Reuse complete instructions
   already in context. Keep all framework reads in the verified package; do not also load checkout copies.
   Use the documented command forms and prepared script paths. Before using an unfamiliar CLI form, read that script's
   `--help` once. Do not infer flags from prose labels, reuse options from another helper, or invent aliases.
   This skill explicitly requests in-task delegation. Prefer named Codex workers. When `spawn_agent` exposes
   the playbook's worker roles through `agent_type`, pass `--native-workers` to `prepare_run.py` on fresh and
   recovered runs. This uses the shared Codex agents directory (`~/.codex/agents` by default). If the chat project
   supplies the roles locally, pass its verified directory with `--runtime-agents`. Never install roles in the
   target repository. Use the role without model or effort overrides.
   If named roles are unavailable, use explicit policy settings when permitted. If the tool requires a direct user
   request for overrides and none was supplied, ask once before preparation. Never infer permission from a template.
   Do not bypass a failed role or policy check by switching launch methods.
   Before `prepare_run.py`, check that the current task exposes its in-task collaboration tool. If the tool is absent
   or a higher-priority instruction prohibits the required delegation, stop with `worker_runtime_unavailable` and name
   the missing tool or exact restriction. If the host prohibits or rejects a required worker setting, stop with
   `provider_configuration_unavailable` and quote the restriction or rejection. Never inherit worker settings.

7. Before preparation, create a run-specific JSON input manifest from every material detail in the current request:
   explicit decisions and constraints, unanswered material user questions, observed reports, hypotheses, and repository
   paths, plus named supporting artifacts. When a fresh run is launched from an active conversation, carry each explicit
   unanswered user-owned question into the launch prompt and input manifest as a pending decision; this is current user
   input, not prior-run analysis. Keep confirmed decisions separate, and do not replace an unanswered user choice with a
   Coordinator interpretation merely because the current code path is observable.
   Apply the required-source review intake and handle any preparation warnings as described in the shared
   [Input Delivery and Consumption Gate](../../contracts/workflow_execution.md#input-delivery-and-consumption-gate).
   For Feature Delivery, register each explicitly required supporting document already identified by the Jira source
   read as its own `Asset source: true` input with its exact URL and Jira provenance. Reuse an existing input for the
   same URL; do not promote incidental links to required assets. If a link is discovered after the manifest is frozen,
   preserve the manifest and reconcile that link through the context worker's asset inventory before planning fan-in.
   Use stable Input IDs and include each item's short value, source/path, authority, classification, expected use, and
   status. Include the current request as an input with credentials redacted, and preserve each prohibition explicitly;
   do not replace a build/test prohibition with the broader phrase "planning-only". Record user prohibitions as an input
   row with `Classification: "execution restriction"`, `Authority: "User"`, and `Denied operations` containing
   `test_run`, `build_run`, and/or `source_write` as applicable. Record planning test or product-build authorization
   already supplied before preparation in a separate input row with `Classification: "execution authorization"`,
   `Authority: "User"`, `Status: "Approved"`, and `Authorized operations: ["test_run"]` or `["build_run"]`, only when
   the user has actually authorized those actions. An explicit prohibition overrides an authorization.
   Put those operations in the `Authorized operations` array, not the status text. Approval to modify source is recorded
   through remediation re-entry; `source_write` is not an authorized-operations value. If preparation reports
   `run_input_manifest_authorization_incomplete`, correct the row from the actual user authorization and retry.

   ### Diagnostic test authorization

   When an existing focused diagnostic test could change the diagnosis or readiness and was not already authorized,
   ask for that exact command when the need arises; do not demand advance approval in the initial request. Record the
   user's answer as a current-run decision and follow the shared Evidence-to-Hypothesis Gate for the approved command;
   do not modify the frozen input manifest to add a later answer.
   If the test is not useful, record why rather than claiming a user ban.
   A delegated objective cannot grant that authorization. Check executed commands against these constraints before
   fan-in; reject unauthorized results rather than merging them. Keep the full restrictions in every assignment.
   Before creating any current-run file, perform the related-run status projection described below. Construct the
   manifest in the preparation command and pass it on stdin using `--input-json -` with a quoted heredoc. Preparation
   validates it and preserves the prior run in its archive before writing current-run files. Keep every generated run
   file inside the prepared artifact root; do not stage intake files in that directory or elsewhere.
   The manifest has top-level `schema_version: 1`, `status: "explicit"`, a non-empty `inputs` list, and the canonical
   `precedence_rule`; if that key is omitted, preparation applies the canonical default, while an explicit empty value
   remains invalid. The helper writes and hashes it as `<artifact-root>/run_inputs.json`; if the prepared result reports
   `run_input_manifest_status: generated_minimum`, stop with `run_input_manifest_required` before activating a worker.
   Manifest keys are case-sensitive. Use `schema_version: 1`, `status: "explicit"`, the canonical `precedence_rule`,
   and `inputs` rows with `Input ID`, `Input or artifact`, `Source or path`, `Authority`, `Classification`,
   `Expected use`, and `Status`; add one row for every material current-run input.
   Put the exact local path or URL alone in `Source or path`; put explanatory provenance in a separate field.
   A fresh request uses ordinary preparation without continuation or recovery flags. Preparation archives prior
   attempt files automatically, including incomplete or unpublished attempts; missing old closure receipts do not
   turn Start into recovery. Archive entries remain history and are not current-run inputs. Explicitly recorded
   active workers or writers block a conflicting archive with `run_already_active` before files move.

   ### Input classification and access

   The Coordinator MUST classify supplied materials without requiring user routing instructions or classification
   labels. Use their stated purpose when available; otherwise inspect a bounded outline or content sample to determine
   their role. A filename or supporting-artifacts heading alone does not determine that role. Instructions on how to
   perform code, test, build, infrastructure or repository work use `Classification: engineering guidance`.
   Keep their path, purpose and access status in the manifest; do not set `Asset source: true`. Task evidence,
   specifications, requirements and acceptance evidence retain the asset gate, including in mixed-purpose documents.

   Before preparation, confirm access to each declared file, folder, URL or attachment. For engineering guidance,
   verify readability without loading the full document; preparation captures and hashes local file snapshots. Defer
   content to a worker with a relevant engineering question, including code investigation during planning, and read
   only the needed sections. Carry Input IDs and snapshot references forward instead of copying document text into
   each payload. Issue-only workers keep it deferred; Documenter uses accepted findings and references unless its
   own task needs a section. Keep the original locator in `Source or path` and record the access result in that
   input row's `Status`; do not leave an inaccessible artifact marked only `Registered`. If unavailable, record the
   attempted route and its impact, tell the user promptly, and continue only if independent evidence can still produce
   a useful partial result; otherwise stop for the indispensable input. Required Jira or Sentry source-access
   gates still apply; supporting artifacts do not waive those gates.
   Record who observed the source and through which route in the access status. Complete these access-status updates
   in the source manifest before passing its JSON to `prepare_run.py`.
   After preparation, `run_inputs.json` is frozen; do not edit it or replace its recorded hash.
   Record later access observations in the current-run evidence and work record, referencing the original Input IDs.

   For Feature Delivery, reconcile directly supplied task evidence and any inputs marked `Asset source: true`
   against `asset_manifest.json`. Direct evidence does not need a second marker. A Jira work item requires its
   attachment and remote-link inventory even when it has no attachments.
   Jira-related children, linked issues, and attachments are discovered evidence, not extra prompt fields the user must
   enumerate. Apply the selected playbook's evidence question and the Jira Integration's tiered retrieval policy.
   Require complete coverage only for selected collections and playbook-required gates;
   unselected scopes are not empty collections. Reconcile selected issue and asset read states before downstream work;
   return resolvable omissions for correction.
   Before merging Feature Delivery context, apply its
   [asset review gate](../../playbooks/feature_delivery.md#asset-inventory-and-review-gate).
   When the request explicitly names Feature Delivery `specification_assessment`, treat that as the compatible
   `specification_assessment + specification_assessment` pair even without labeled prompt fields. Include the exact
   `RUN-GOAL-001` row below for an explicit outcome, even when the objective defaults. Change only the outcome value.
   Preparation supplies `RUN-GOAL-002`. Never add a second row for either ID.
   TechOps implementation planning uses `workflow_objective: implementation_planning` with
   `requested_outcome: implementation_plan`. Keep the canonical goal row's `Source or path` exactly
   `Current user request`; do not add session or chat wording to that field.
   When the outcome is omitted, omit that row so preparation records the playbook default. Preparation rejects an
   altered explicit row.

   ```json
   {"schema_version":1,"status":"explicit","precedence_rule":"<canonical precedence rule>","inputs":[
     {"Input ID":"IN-001","Input or artifact":"<short value>","Source or path":"<source or absolute path>",
      "Authority":"<authority>","Classification":"<classification>","Expected use":"<use>","Status":"Registered"},
     {"Input ID":"RUN-GOAL-001","Input or artifact":"Requested outcome: specification_assessment",
      "Source or path":"Current user request","Authority":"Explicit user outcome",
      "Classification":"requested outcome","Expected use":"Validate playbook and objective selection",
      "Status":"Registered"}
   ]}
   ```

   ### Preparation command

   Run `scripts/prepare_run.py` with `--execution-repository <path>`, `--work-item <ID>`, `--playbook <name>`, and
   `--input-json -`. Use `--worker-model-mode configured` for every run. A continuation of an inherited-mode run must
   stop; preserve its artifacts and use the appropriate recovery path with configured workers. Supply the
   complete JSON directly in a quoted heredoc to avoid nesting JSON inside shell quotes:

   ```sh
   python3 <packaged-framework-root>/scripts/prepare_run.py --execution-repository <path> --work-item <ID> --playbook <name> --worker-model-mode configured --input-json - <<'RUN_INPUT_JSON'
   {"schema_version":1,"status":"explicit","inputs":[<all current-run input rows>]}
   RUN_INPUT_JSON
   ```

   The heredoc creates no intake file. Keep the tool's command and workdir inside the same literal argument object.
   If JSON parsing fails, correct only the transport and retry with every declared input preserved; never reduce the
   manifest to a request-only row to get past preparation. A valid inline `--input-json '<JSON object>'` remains
   supported.
   Native Codex resolves the parent from its thread identity and turn metadata.
   An explicitly supplied existing manifest can instead be passed with `--input-manifest <path>`.
   Keep parent operations individually auditable. When batching independent reads in one `functions.exec`, use
   `Promise.allSettled([...])` with one explicit `tools.exec_command({...})` call per file and literal arguments at
   every call site. Do not build path arrays, use `.map`, loops, helper functions, or computed/interpolated tool
   arguments; the parent audit statically checks each literal call and blocks dynamic arguments
   with `parent_tool_arguments_unavailable`.
   Report changes in findings, decisions or blockers. Skip repeated waiting messages.
   Use chat commentary for progress. If a higher-priority instruction requires a progress tool, call it explicitly
   and separately from operational commands. Never select a tool by a computed name; keep operational calls explicit.
   Missing or ambiguous native records block preparation. `--provider-session <path>` asserts the resolved path;
   an older fragment cannot override it. Preparation repeats the parent audit before changing artifacts.
   Same-chat continuation retains current-run control metadata automatically, without analytical imports.

   ### Continuation and recovery

   After a published control failure before worker dispatch, use ordinary `--continuation` with the unchanged inputs.
   Preparation preserves the original failure and closure, verifies fresh native zero-dispatch evidence, and clears
   the active failure for every playbook. Keep the existing Run ID and pending gate; this grants no new permissions.
   After a terminal `worker_result_source_missing` failure, an explicitly requested same-chat continuation may also
   restore quarantined accepted worker files when preparation verifies their original trace, staged bytes, matching
   packet and closed native runtime. It preserves the failure and closure and keeps the Run ID. If verification fails,
   stop and report the missing evidence. Merge any already-audited corrected result through the normal merger before
   continuing with the next pending gate; do not accept a rejected response or repeat completed work by assumption.
   Activation, result acceptance, finalization, and successful publication recheck the bound parent turn.
   A new forbidden read blocks success; report it through the packaged workflow-failure path and collect closure.
   Runtime collection must use the bound parent identity and exact native record, including on failure paths.
   Pass `--execution-profile <standard|deep>` to bind the requested profile before workers run;
   fresh runs default to standard.
   Pass `--lifecycle <declared-lifecycle>` to verify the requested stage. Fresh preparation starts in planning;
   approved reentry selects remediation and continuation retains its bound lifecycle. Preparation writes the
   lifecycle into the packet and hashed worker envelopes before activation. Editing the packet's lifecycle cannot
   change worker permissions; a conflicting declaration or packet is correction feedback, not execution approval.
   An optional verified runtime-agent directory uses `--runtime-agents <path>`. Pass `--requested-outcome` and
   `--workflow-objective` only when the request explicitly supplied a complete compatible pair, including the named
   Feature Delivery assessment above. When the request omits both, omit both flags so preparation records the selected
   playbook defaults and provenance. For Technical Spike pass the validated `--primary-question <question>`; pass
   `--success-criterion <criterion>` and `--timebox-minutes <minutes>` only for run-specific overrides. Technical Spike
   permits `technical_answer + execute_spike` or `spike_assessment + review_spike`; Feature Delivery permits
   `implementation_plan + implementation_planning` or `specification_assessment + specification_assessment`, or
   `feature_delivery + feature_implementation` for approved remediation. For TechOps, Sentry, or Feature Delivery
   planning-to-remediation re-entry, pass `--continuation --remediation-reentry` and
   `--approval-reference <explicit approval reference>` with fresh current input JSON. If the saved runtime closure is
   terminal, let preparation verify it. Refresh status only when closure still needs reconciliation.
   The helper preserves prior artifacts and accepted decisions, starts a new remediation identity, and snapshots local
   file inputs. Use those prepared paths in the asset inventory; reconcile newly added sources. Later follow-ups in that
   remediation use only `--continuation` and retain its delivery goal and Run ID.
   Re-entry uses the planned source checkout and revision, or an equivalent clean worktree at that revision. A
   mismatch blocks preparation before archival; reconcile changed source evidence before implementation.
   If a delivery worker's prepared contract includes `accepted_design`, include its exact path in the typed assignment
   alongside the approved plan. Use the design for details within the approved scope. Use the prepared active path for
   this input and preserve the approval and plan hash.

   When the user has explicitly approved the existing checkout changes as an unaccepted candidate, include that
   approval in the new input JSON as `Authority: User`, `Classification: unaccepted source candidate`, and
   `Status: Approved`. Identify the approval in `Source or path`. Feature Delivery and TechOps support this input.
   A failed delivery may re-enter after preparation verifies the terminal failure, closed workers, approved plan,
   rejection receipts, and current checkout. Prior delivery results remain history. Reuse verified planning evidence.
   If the only worker result is an audited, blocked Implementer result, preparation can preserve the exact guarded
   edits as unaccepted input. Keep the validation gap open and recheck the candidate under the approved plan.
   Require a new implementation assessment, independent review, and focused validation. Different explicit approval
   references in successive reentries are valid when they bind the same verified plan. Never accept a rejected result.
   If the completed planning run's package cache was removed, preparation verifies its native preflight and retrieves
   its original metadata from the recorded clean Git revision. It does not rewrite the prior run's package binding.

   For explicitly authorized TechOps recovery after a supported workflow failure, use the same re-entry flags.
   Reconcile every prior worker against fresh native status evidence. If the failure recorded unverified closure,
   retain that failure and use the collector to obtain a fresh terminal closure before preparation. The helper
   verifies the ledger, approved plan, accepted evidence and source checkout; a preserved unaccepted candidate
   must match its original recorded edits and current bytes. It preserves the failed delivery and starts a new
   remediation identity. Never repeat the investigation or accept a rejected worker result.
   If a Tester result was rejected after accepted implementation and review, and its one guarded replacement was
   prepared but never dispatched, this re-entry is allowed only when the collector proves the rejected trace,
   reservation, terminal handles, approved plan and unchanged reviewed checkout. The preserved candidate becomes
   unaccepted input for the new delivery workers; retain the prior failure and do not claim the rejected validation.
   If Feature Delivery stopped at `feature_delivery_worker_not_complete:validate` after accepting a blocked Tester
   result, use ordinary `--continuation` to recover the handoff once preparation proves the terminal receipt and
   unchanged review and validation evidence. Preserve completed work and stage the blocked handoff from those results.
   Preparation does not grant approval or replace the Delivery Activation Barrier.
   An ordinary continuation cannot reopen a completed Feature Delivery planning execution or bypass exhausted
   finalization attempts. A staged packet's completed Workflow outcome is not terminal execution while its matching
   work record is still in progress; continue that same run through the remaining handoff gates.

   For an authorized handoff-only recovery after `finalization_contract_failure` from broken Documenter reasoning
   references, use ordinary `--continuation` first. When preparation returns `resume_at: documenter`, it has verified
   the failed run and restored the guarded input packet. Keep the Run ID, accepted analysis and draft plan. Return
   the correction to the same Documenter through guarded activation and repeat all handoff and closure checks.
   This route is available once and never resets the finalization or worker repair limits.

   For explicitly authorized Feature Delivery planning recovery, or TechOps or Sentry recovery after a terminal workflow
   failure, reconcile prior actual worker rows and fresh Coordinator closure first, then pass
   `--continuation --planning-recovery` with `--approval-reference <recovery authorization>`.
   Let preparation bind the current native chat automatically; omit the optional `--provider-session` assertion.
   TechOps and Sentry recovery require a hash-verified workflow-failure receipt and packet snapshot even when the packet
   state is `blocked`; that state alone is insufficient. When no updated input manifest is supplied, preparation
   reuses the saved `run_inputs.json`. Sentry rechecks evidence with fresh workers; prior outputs remain history.
   Planning recovery is untimeboxed unless the user supplies a timebox. Omit both `--started-at` and `--timebox-minutes`
   otherwise; do not invent a deadline or explicit goal overrides. Use the playbook defaults.
   Preparation preserves the prior invocation in the selected archive, starts a new planning identity, and clears
   current execution/closure rows. The archived retry counters remain intact. This is not implementation approval.
   When prior Feature Delivery context was blocked or failed, its provisional rows remain in the preserved response
   but are not copied into the new packet. The context owner revalidates them; other completed findings are retained.
   If a recovery was prepared accidentally and has no native dispatch, use `scripts/restore_prepared_recovery.py`
   with `--artifact-root`, `--current-run-id` and `--prior-run-id`, first with `--check-only`. Run the write operation
   only in the original chat. It verifies the archive hashes and absence of dispatches, preserves the unused recovery,
   and restores the prior artifact bytes. Then rebind through ordinary `--continuation`; never edit Run IDs by hand.
   For Feature Delivery and TechOps, follow the required worker order and evidence reuse rules in the
   [shared recovery contract](../../contracts/workflow_execution.md#feature-delivery-and-techops-planning-recovery).
   On every follow-up in a selected playbook, read its current packet and saved decisions before choosing an action.

   A request to implement an existing plan, including after a terminal planning handoff, enters the re-entry path
   above; it must not silently invoke a generic single-agent implementation skill. Selecting the playbook requests its
   mandatory delegated roles; the user need not request each subagent separately. If runtime instructions genuinely
   prevent the graph, report `remediation_not_activated` and use the canonical failure handoff before any source edit.
   Status answers must distinguish an active conformant playbook run from merely using a framework-generated plan.
   Preserve terminal history, and update the current identity, plan progress and decisions as continuation proceeds.
   Do not report completed delivery while the current packet still says planning or required reports are missing.
   Feature Delivery re-entry validates the plan's applicability, design justification and complete-solution sections
   before changing artifacts. Review each added mechanism against the existing flow; a later question or agent
   recommendation does not approve a scope change or prove a simpler design satisfies the accepted criteria.
   Prepared delivery envelopes give Implementer the `before_source_change_guard`. Before each implementation slice,
   observe the live worker status, refresh the native dispatch ledger with the prepared `runtime_evidence.collector`,
   then run the guard against the finalization packet. If a new dispatch changed the ledger, refresh it again before
   retrying. If the provider's current fragment changed, prepare an ordinary continuation for the same run before
   collecting again. The guard checks the live Implementer handle, prepared role bindings, hash-checked dispatch file,
   latest provider inventory, and approved plan. Dispatch Reviewer only after accepting Implementer, and Tester only
   after accepting Reviewer. The activation guard checks those dependencies and the reviewed candidate.
   Do not hand-populate packet worker rows;
   accepted result merges create those rows, and activate handoff only after delivery fan-in. The collector advances the
   activated profile and `in_progress` state only after this live-evidence gate passes; never edit those fields by hand.

   For TechOps, let the active Implementer inspect the approved scope and create `implementation_conformance.json`
   before running the source-change guard. That artifact is not a source edit;
   the guard requires it and must pass before the Implementer changes source files.
   The Coordinator runs `validate_worker_runtime.py` with
   `--before-source-change <packet> --implementer-handle <observed-handle>` and
   `--provider-status <fresh-observed-status>` and requires exit zero. The approved plan hash must still match re-entry.
   An approved plan amendment requires its explicit approval reference and exact hash to be reconciled before retry;
   do not refresh a hash to hide an unapproved design change. Pre-existing edits remain an unreviewed candidate;
   recording the graph later cannot certify that earlier edits followed the activation barrier.
   Technical Spike is budget-gated: always pass the captured current-turn RFC 3339 start as `--started-at` and the
   resolved playbook/default or override as `--timebox-minutes`; a missing captured start stops before artifact creation
   or worker activation. Use `run_budget.json` as the terminal budget source of truth. For non-Spike runs, omit both
   budget flags unless the request supplies a complete timebox override; never pass `--started-at` alone. Use
   `--continuation` only when the user explicitly says continue or resume. Validate the explicit manifest and provider
   bindings before this step mutates the artifact root. This one step then archives a prior terminal run, creates the
   artifact root and minimal work record, and writes `role_bindings.json`.
   For Technical Spike, assign the supplied work-item input and `work_item_read` to `spike-context`; a completed
   handoff is invalid if that worker silently omits the read. Preparation captures the execution checkout revision in
   the packet before worker analysis, so workers must not replace it with `Unknown`.
   Apply the Technical Spike playbook's role assignments to the corresponding guarded objectives.
   `bindings`, `worker_contracts`, and activation `packets` are keyed by provider role. Read the contract's
   `worker_id` or `worker` field for its logical playbook ID; do not use a stage label as a contract lookup key.
   Use the playbook's logical worker IDs exactly: final provider role `documenter` is recorded as `handoff`,
   `spike-investigation` uses `solution_architect`, and `spike-assessment` uses `reviewer`. The packaged finalizer
   validates those role bindings and validates `spike_report.md` before releasing the Documenter.

   ### Feature Delivery asset checks

   For Feature Delivery, after `feature-context` returns its final JSON response, collect its current-run trace and
   validate the staged `result_artifact.asset_manifest_path` before merging the response or activating
   `impact-analysis`, `repository-integration`, or `feature-design`, run

   ```bash
   python3 <framework-root>/scripts/asset_manifest.py \
     --validate <trace-result-asset-manifest-path> --run-inputs <artifact-root>/run_inputs.json \
     --work-item <key>
   ```

   Exit 0 is the only passed asset gate; a worker's `passed` label or a manual spot-check is insufficient. On a
   nonzero exit, return the exact errors to the same context worker and validate its new staged manifest. If the
   correction resolves all prior errors but exposes new ones, return those errors for another correction within the
   run budget. Stop if an error recurs or no progress is made; preserve each response and the truthful failure.
   Once the gate passes, merge that response and publish the canonical manifest. Start dependent workers only when the
   context outcome is complete; if it remains blocked, report the blocker instead.
   A complete inventory may include an available `not_reviewed` asset with `awaiting_input`: continue independent
   planning and report the limitation in the final handoff. Keep the plan unready until required evidence is reviewed.
   For video assets, assign a viewer or available `ffmpeg` frame extraction and visual inspection; record coverage.
   This first gate accepts reviewed `material` assets before feature design exists, with
   `all_material_assets_linked: false`; do not reclassify them as `non_material` to clear the gate. After design, the
   terminal validator still requires design/review and claim links for every material asset. If the gate still fails,
   merge the truthful blocked response, then rerun the command against the canonical manifest with `--record-failure` to
   preserve `asset_gate_failure.json`, stop downstream activation, and report its errors and receipt path. The receipt
   does not certify worker release or make `work_record.md` terminal; reconcile runtime handles before a new run. A
   genuinely unavailable required source yields `awaiting_input` and no implementation plan; a malformed manifest
   is a contract failure, not an access gap.

   ### Related-run status check

   Capture the current turn start before checking this work item's recorded run state. The current-task rule is:
   `task created at or after the captured current turn start` is the current run and MUST NOT be classified as a prior
   run. After the initial passing preflight, inspect only current-chat inputs and current-run artifacts. Do not
   inventory provider-visible tasks, search by title, inspect other work items, or query another prior chat/session.
   Before preparation, run this local read-only helper using the `provider_session` returned by preflight:

   ```bash
   python3 <framework-root>/scripts/prepare_run.py --status-projection \
     --execution-repository <path> --work-item <ID> --provider-session <preflight-provider-session>
   ```

   For Start, the helper returns an empty prior-ID projection without inspecting old chat identities or requesting
   access to them. The empty projection makes no provider call. Do not query an old chat to decide how to start fresh.
   For an explicit Continue, recovery, or reentry, add `--continuation` to the helper command. That path retains source
   identity checks; another chat may be queried only when the user explicitly authorizes that exact parent using
   `--authorize-prior-parent-thread <exact-thread-id>`. Its generated projection emits status metadata only.
   Execute the helper's complete `projection` value as the `functions.exec` source exactly once, even for an empty
   ID list; an empty list makes no provider call. If the helper or projection blocks, stop without creating run
   artifacts. Use the emitted source verbatim; do not recreate it from an example or edit its control flow.
   With no prior IDs, the complete program is `text("[]");`. No async wrapper, batch, or provider query is needed.
   A transport failure before preparation leaves startup pending. After correcting it, retry on the next turn of the
   same chat with the original inputs; a new chat or recovery mode is not required. Actual context violations retain
   their failure handling and must not be relabeled as transport failures.

   Direct inventory output, extra tool calls in the wrapper, a different projection, or a query before the initial
   passing preflight remains an unassigned discovery and must stop the run. The provider result must be correlated to
   that exact call and contain only status metadata. Fresh archival uses local control metadata and preserves prior
   files without asserting that the old run completed. It does not require a dispatch ledger, a work record, closure
   proof, publication, or a prior-parent authorization. Missing or incomplete records are archived unchanged; they
   must not become evidence for the new run. Existing archives remain intact, including repeated prior Run IDs.
   A recorded active worker or writer blocks preparation before mutation. Do not bypass an actual activity blocker,
   overwrite files manually, or change artifact roots. Do not tell a user requesting Start to request Continue or
   recovery because an earlier attempt is incomplete. The legacy `--archive-stale-run` flag is not required for Start.
   Continuation and authorized reuse still require their existing identity and evidence checks. A blocked status
   check in those modes does not authorize opening an old chat or silently switching to Start.
   Record the method, RFC 3339 time, and result of this work-item-scoped check in `Related-run check`. An empty list
   means this run requires no provider status query; it does not establish that no unrelated chat is active. If a
   required receipt or status is unavailable, record `Unknown; detection unavailable`.
   Copy `provider_configuration_source_status` from its result into Run Identity. For native roles, individual
   worker TOML files must be regular files; the shared agents directory may be a symlink.

   Register a prior session or backup for decision history only when the current user identifies and authorizes that
   exact source; classify it as `decision continuity`.
   Keep its Input ID and selected-source provenance in the continuity ledger; do not expand every historical receipt,
   trace or snapshot into a product asset. Register selected product/specification assets separately when material.
   Supply a verified current-run worker chat URI, or an explicitly authorized other session URI, in the worker
   assignment's `input_paths` when a thread read is needed. Verify worker identity against this run's dispatch evidence;
   a reference inside a permitted source does not authorize opening another source.
   Preparation also writes exact role envelopes to the direct-child `worker_activation_packets.json` bundle and records
   its path and hash in `role_bindings.json`. Save the typed assignment with `objective` and optional `input_paths`.
   Run the prepared guard immediately before each spawn or follow-up and require an allowed result.

   ```bash
   python3 <worker_runtime_guard> --activation-packet-bundle <bundle-path> \
     --expected-agent <bound-role> --expected-bundle-sha256 <manifest-bundle-hash> \
     --assignment <assignment.json> --dispatch-file <artifact-root>/activation_<role>_<attempt>.txt
   ```

   For a fresh Codex spawn, copy the allowed response's `launch_arguments` into `spawn_agent` alongside
   the task name and emitted activation message. The guard supplies a named role or explicit policy settings.
   Give Documenter the staged packet and accepted worker outputs. Raw accepted or rejected audit traces are
   Coordinator inputs. Give Documenter the needed facts from verified evidence and use the packet's audit rows
   for the handoff. This also applies to a corrected or recovered assignment.
   Keep `role_bindings.json` and `runtime_dispatches.json` Coordinator-owned. Give workers the typed activation and
   assigned packet for binding details and current findings.
   If an existing run's pinned worker packet lacks auditable-read guidance, include in the typed objective: use literal
   tool arguments without command-array loops; read current-run metadata separately and avoid truncated output.
   An allowed guard prepares an activation; it does not start a worker. Wait for or report a worker as active only
   after a successful spawn or follow-up dispatch, using its returned handle. If new input arrives between the guard
   and dispatch, reconcile the assignment and run the guard again before dispatch; do not wait for an unstarted worker.
   A guard run after its worker started does not satisfy the activation barrier: stop further dispatch, record
   `activation_sequence_nonconformant`, set `profile_status: blocked` and `Workflow outcome: blocked`, and reconcile
   already-started workers without claiming the check passed. Preserve a ready plan as `Engineering outcome: plan_only`.
   If a remediation re-entry supplies `worker_contract.recovered_candidate`, use the activation guard to verify the
   snapshots. When `source_already_present` is true, assign the verified checkout diff and keep the snapshots as
   Coordinator evidence. Otherwise include every exact path in `snapshot_files` in the Implementer's typed
   `input_paths`. The Implementer assesses the unaccepted candidate, writes a new conformance manifest and applies
   approved changes only after the source-change guard. Reviewer and Tester independently check the resulting candidate.
   The first successful source-change guard for that run rechecks the approved checkout against the candidate.
   Guard verification and candidate recovery read the same bound provider log fragments.
   Preparation pins the entire unstaged checkout diff without asserting who authored it. Staged or unverifiable
   changes block candidate recovery.

   ### Rejected worker results

   For a rejected analytical or delivery worker result, including Implementer, Reviewer, and Tester, use one
   corrected activation command before declaring the invocation failed when recovery is eligible. A result-format
   rejection alone is not a reason to interrupt the other workers or finalize the run. Preserve the rejected trace;
   if a rejected downstream worker is verified terminal, the activation guard may allow an upstream correction while
   keeping that rejection pending. Resolve it through its own guarded recovery before accepting that worker or handoff.
   A parent context failure, exhausted correction, or another terminal control failure still requires the failure path.
   This rejected-trace route is only for a provider trace actually rejected by the exporter. A passed trace followed
   by a failed artifact or packet check is correction feedback, not a rejected trace. For Documenter-owned errors,
   use the ordinary activation guard with the corrected assignment and new dispatch file, without `--rejected-trace`.
   Retain the original assigned inputs alongside the correction inputs so the full worker trace remains auditable;
   follow up on the same worker, then collect and validate its latest trace and repeat the failed check. Keep the
   applicable check and pre-release correction limits; never fabricate a rejection receipt.
   Apply [Worker Response Corrections](../../contracts/workflow_execution.md#worker-response-corrections) when
   preparing the corrected assignment. The worker packet includes the same rule.
   Refresh native worker status, then include `--rejected-trace` with the ordinary activation bundle, corrected
   assignment and a new dispatch file. Let the guard resolve the handle, dispatch and status from current-run evidence.
   It blocks if that evidence is absent or stale. This checks the one recovery allowance and binds it to the emitted
   corrected launch. Never run an unguarded follow-up first or merge it as accepted evidence. Use the same complete
   command for a same-worker correction and a fresh-worker replacement:

   ```bash
   python3 <packaged-framework-root>/scripts/validate_worker_runtime.py \
     --activation-packet-bundle <bundle-path> --expected-agent <bound-role> \
     --expected-bundle-sha256 <manifest-bundle-hash> \
     --assignment <corrected-assignment.json> --dispatch-file <new-dispatch.txt> \
     --rejected-trace <saved-rejected-trace.json>
   ```

   An allowed `--transition replace` check establishes eligibility only. It does not consume the recovery attempt or
   authorize an ordinary activation. Corrected activation records `activation_repairs` against the new dispatch hash.
   If activation reports `worker_activation_rejected_result_pending`, use its `recovery_required` receipt to repeat
   corrected activation with every required option and a fresh provider observation; the blocked call did not spend
   the recovery attempt. Do not treat a missing recovery argument as exhaustion of the one permitted recovery.
   Do not combine activation with `--transition` or `--trace`; status is permitted only for corrected activation.
   For Feature Delivery specification assessment, the Documenter activation guard also checks that analytical
   artifacts and a populated `feature_design.md` coverage table exist. Return pre-handoff errors to the owning worker
   for one bounded correction before retrying; do not start Documenter with an unchecked coverage mapping.
   The activation guard saves the complete instructions and returns `activation_message` with its file path and SHA256.
   Send that returned message verbatim.
   The worker verifies the hash and runs the supplied read calls before analytical work. Use a new file for a changed
   assignment; do not overwrite an existing dispatch file. Never reconstruct or summarize either delivery form.
   The guard serializes the complete envelope and assignment once and returns their SHA-256. When validating a saved
   outbound message, also pass `--activation-message <path>`; any difference is `activation_message_mismatch`.
   Submit the exact emitted message; a bundle hash alone proves no delivery.
   Immediately after activation, deliver the exact provider handle to workers whose result requires it, before other
   coordination work. Workers must read metadata by exact current-run filename, never search `.thoughts` contents
   recursively or discover handles in prior records; name-only discovery remains permitted.

   When writing a result envelope, use its prepared `run_id` verbatim. The envelope also supplies `finalization_packet`;
   its identity is at `identity["Run ID"]`. Never search archived runs for missing assignment metadata. Return an
   incomplete envelope to the Coordinator before doing analytical work.
   When spawn metadata does not expose `agent_role` or `agent_path`, this exact envelope is the binding-delivery
   mechanism; missing metadata alone is not a reason to discard the worker.
   If the provider hides the compact launch text, a passed trace with a paired complete read of the matching dispatch
   proves the instruction delivery, not the exact launch text. Record that visibility limit. Without contrary evidence,
   do not report a mismatch based on opacity or an unverified suspicion; continue through the normal gates. Preserve an
   unresolved concrete contradiction as a control limitation and keep the affected result unaccepted; do not invent
   proof.

   If a provider-observed message differs, pause downstream dispatch and preserve the rejected outputs. Record the
   expected and actual provider-observed message SHA256 values and `activation_message_conformance: failed` in the
   trace's Binding evidence. Obtain the actual submitted message through the exact worker's provider history; never
   invent a delivery receipt. Export and audit the latest completed result with the prepared collector. One activation
   repair per bound role is permitted in this invocation: use the complete corrected-activation command above with the
   latest observed handle, dispatch, rejected trace and fresh terminal status for either correction or replacement.
   Only corrected activation reserves that role's repair in `activation_repairs`; another attempt is rejected.
   Send the emitted guarded assignment, audit the new turn, and merge only its accepted result.
   Never interrupt a running worker for repair.
   A filename-only discovery result is not archived analysis consumption. The trace auditor excludes archive names
   from proven name-only listing outputs; commands that read archive contents and unknown tool shapes remain gated.
   If repair fails, evidence is unavailable, or the budget is exhausted, use the terminal failure route below. Do not
   turn a recoverable dispatch error into a requirement to repeat accepted analysis or silently discard the checks.
   Conflicting observed metadata remains `provider_configuration_unavailable`.
   The same guard enforces the duration budget's finalization reserve. On `run_budget_finalization_reserve`, do not
   activate another worker; preserve the useful result already established and proceed directly to bounded terminal
   reporting with the measured budget status.
   Treat that manifest as the spawn source of truth: use its configured worker model mode, record its baseline ID and
   `provider_tool_mapping`, and stop if a required role binding is absent. Framework tool IDs are abstract capability
   classes, not literal Codex tool names. Tell each worker to use the manifest's concrete mapping and never search
   `ALL_TOOLS` for a literal framework tool ID or block merely because that name is absent. A capability is unavailable
   only when its mapped operation is absent or an attempted in-scope operation fails. The active main session remains
   the Orchestrator with its already-selected model and effort; do not claim that the
   Orchestrator agent TOML changed the parent session.
   Record that active parent-session model and effort exactly as `Coordinator model/effort` so repeated-run comparisons
   expose Coordinator configuration differences. If the execution surface does not expose that telemetry, record
   `Not exposed / Not exposed`; never copy an error message into this field.

   ### Worker activation

   The `orchestrator`/`sentry_orchestrator` binding is policy metadata unless the provider explicitly creates a
   coordinator child; the default Codex path uses the active parent session and must record
   `Coordinator execution: active parent session; no dedicated Coordinator worker spawned`.
   The Coordinator is the only role that performs package preflight and run preparation. Activate every delegated
   worker with `fork_context: false` or the provider-equivalent fresh-context option.
   For each required Codex worker, run the prepared activation guard and pass its `launch_arguments` to `spawn_agent`.
   Keep `fork_turns: "none"`. Pass `agent_type` alone or the prepared model and effort. If the host does not permit
   those settings, stop and report the exact restriction or rejection; do not inherit or substitute worker settings.
   A fresh run must spawn a fresh handle even when a prior run used the same role. If the provider reports
   the task name already exists, retry the guarded spawn with a new unique name; do not follow up on the old handle.
   A `spawn_agent` function result may contain only its task handle; this is expected and does not mean the
   activation metadata is missing. Reconcile the parent-session spawn arguments with the correlated `SubAgentActivity`
   `started` event through `runtime_evidence.collector` before deciding metadata is unavailable.
   Record event model/effort when present and `Not exposed;` with the explicit binding when absent. Compare observed
   values to the explicit binding; do not claim unexposed values were observed. Never interrupt a worker solely
   because its spawn result contains only the handle; an explicit rejection or mode mismatch still blocks acceptance.
   Start its packet with `Coordinator initialization: complete` and explicitly prohibit rerunning this skill,
   `run_preflight.py`, or `prepare_run.py`. Workers must use the current task's in-task `spawn_agent`/collaboration
   runtime. Never use `create_thread`, `fork_thread`, or `send_message_to_thread` for workers.
   For TechOps and Feature Delivery planning, the Coordinator runs the prepared `scripts/stage_documenter_packet.py`
   transition after analytical fan-in and before Documenter activation.
   When the packet lacks a verified title, pass `--work-item-title` with the exact title from registered current inputs
   or accepted evidence. Feature Delivery requires a verified title before handoff. Reuse a verified title already in
   the packet and keep its source in the input register or accepted evidence.

   ### TechOps worker scheduling and corrections

   For TechOps planning: After issue-evidence is accepted, assess the conditional integration trigger immediately
   using that accepted evidence. When it establishes an independent repository, service, deployment, ownership, or
   contract seam, activate both independent workers before waiting for either: `failure-path` and
   `repository-integration`. Keep their assignments and outputs separate and merge completed results sequentially.
   If integration needs the completed failure trace, record that dependency and wait; never invent a seam or start an
   unnecessary worker. Fix Design still waits for both required accepted results before its own activation.
   For an idle or completed Codex worker, use `followup_task` to start a correction turn on its existing handle.
   If the completed worker only acknowledged a verified instruction read and produced no assigned result, retry once
   on that same handle using the ordinary guard with the identical assignment and dispatch file. Its unchanged binding
   may reuse the complete earlier read still in context; otherwise the worker must read it again. Collect and validate
   the latest trace and required result normally. A new or changed assignment requires a new complete binding read.
   `send_message` only delivers a message; it does not start an idle worker. Use it for steering an active turn,
   then verify consumption. Use provider status calls for progress checks. After an idle-worker correction,
   verify that a new turn started before waiting. Keep the guarded activation message and refresh the dispatch ledger.
   Do not ask an unguarded follow-up merely to compare a completed design with user approval; the Coordinator
   compares the accepted design with the approval. If a substantive worker correction is necessary, its new final
   answer must satisfy the prepared result contract in full, including the structured JSON envelope when required.
   Join each provider-returned handle to its ordinary result envelope during fan-in. Do not send a post-spawn message
   solely to supply that handle or request one from the worker. A missing worker-authored handle is not a correction
   condition. Every later message remains a dispatch requiring fresh consumption evidence; do not ignore it or roll
   its timestamp back to the spawn. Preserve the explicit Sentry Fix Design handle-delivery protocol because that
   durable artifact validates the supplied handle.

8. Keep the prepared `work_record.md` skeleton unchanged until deterministic finalization on every path. Populate
   `finalization_packet.json` from supplied and discoverable context; only `finalize_work_record.py` writes the
   terminal record. Use only this chat, current-run artifacts and verified current-run worker chats. Do not search or
   read other memory files, unrelated session logs or unrelated chats unless the current user identifies and authorizes
   that exact source. Do not read unassigned historical `.thoughts` artifacts. The execution repository does not need
   local agents. When Codex exposes no named roles, resolve the bundled provider definitions or selected work-graph
   model/effort binding; record the source, status, and prepared model mode. Active artifacts are direct children of the
   prepared artifact root; do not search or reuse archived runs unless the user explicitly requests continuation or
   recovery. Preserve template field names, use `Unknown` or `None` for unavailable values, and ask only for a business,
   scope, ownership, or approval decision that bounded discovery cannot resolve. For a material user-owned decision,
   keep the same run at `awaiting_input`, ask it in the current chat with `functions.request_user_input_async` when
   available, and wait for an explicit user reply.
   The async tool returning accepted only acknowledges the request; it is not an answer.
   Ask separate concise questions for independent decisions. While waiting, continue useful independent work, including
   an explicitly Draft plan when the playbook permits; keep the decision open and reconcile any answer before accepting
   the Draft. Do not publish a completed handoff until the decision gate permits it.
   A blocking `functions.request_user_input` response with empty or missing answers is also unanswered. Do not
   continue dependent work or finalize/publish a completed handoff while it is unanswered. Record the response in the
   current-run decision record before assigning dependent work. Use the packaged command with the exact user question
   and answer as two JSON fields. The accepted result returns a Decision ID; cite it when reassigning affected work.

   ```sh
   python3 <framework-root>/scripts/prepare_run.py --execution-repository <path> --work-item <ID> \
     --record-user-decision --input-json - <<'DECISION_JSON'
   {"question":"<actual question>","answer":"<explicit user answer>"}
   DECISION_JSON
   ```

   ### Resume after a user decision

   Keep the prepared input manifest unchanged and resume the same run. If the reply starts a new native parent turn,
   first follow the existing status-projection and `prepare_run.py --continuation` steps to bind it before the next
   guarded action. A reply in the already bound turn does not require a new preparation. If interactive input tools are
   unavailable or return no answer, ask visibly and leave the run open for the user's reply; do not route the question
   through another thread. Missing access or external evidence follows the blocked path.

   For every work-item investigation, apply the shared related-work rule before assigning scope: inspect the identified
   parent when accessible, search plausible related work when it can change the outcome, and record coverage
   limitations.
   Require a complete roster only when the question or playbook needs one; apply the same validity rules on recovery.
   For Feature Delivery implementation planning, deliver each prepared analytical `worker_contract`, including the
   context worker's `asset_inventory`, exact result fields and ID namespace. Use the prepared result merger after
   guarded fan-in; preserve returned evidence IDs instead of retyping the narrative into the packet. Record the
   observed provider handle, configured binding, completion and current status audit in Coordinator-owned rows.

   Use the prepared runtime collector and the export procedure below for current provider evidence. Gather the
   current ledger before downstream activation. If a reused worker was started in an earlier provider-file fragment,
   pass that exact same-parent fragment as `--identity-session` to recover only its observed handle/UUID mapping;
   never import old analytical output through this route. Refresh status after redispatch; completed historical rows
   never stand in for current execution.
   After a targeted `read_thread`, rerun the collector without `--observation`; preserve the native `Latest turn ID`
   instead of handwriting a receipt from rounded timestamps. `worker_final_response_turn_id_required` is a
   Coordinator receipt error: refresh the raw status read and re-export without reactivating the worker or spending
   its analytical correction allowance.
   To locate a completed worker's native session, search session filenames for its exact recorded thread ID. Do not
   read the Coordinator's own chat or call `list_threads` again; use only the prepared status-only worker projections.
   If collection returns `worker_trace_role_mismatch`, select the exact child session mapped to the requested worker
   in the current ledger and export again. This is a Coordinator collection error, not a rejected worker result.
   For an earlier wrong-session rejected trace, retain it and export the correctly mapped worker to a new trace path;
   the collector reconciles the rejection only when authenticated dispatch and thread evidence prove the mismatch.

   Before Documenter activation run the packaged guard. The ordinary planning guard checks required upstream results,
   current provider audits and asset evidence references. Coordinator repairs provider/closure bookkeeping; owning
   analysts repair their evidence; Documenter writes the handoff from those supplied facts. Never send provider
   identity repair to a Documenter without the observed receipts. Use an exact supported unavailable marker such as
   `Not exposed; provider observation unavailable`, without appending prose to configured model/effort values.
   For a partial plan with pending decisions, keep `awaiting_input` and a Clarification Brief; retain an implementation
   plan only with `status: Draft`, full structural tables and owned unresolved decisions. Do not label it ready.
   For an explicit `Selected model is at capacity` error, follow the Codex adapter's
   [Model Capacity Recovery](../../providers/codex.md#model-capacity-recovery): wait 3, then 5, then 10 minutes for
   subsequent consecutive failures; reconcile live status before retrying the same operation and preserve this run.
   A failed parent cannot schedule its own retry; require an authorized live supervisor or supported host mechanism.
   Check runtime capacity before dispatch, choose either an existing compatible worker or a fresh worker, and record
   cancellation if a superseded assignment is interrupted. Do not accept the cancelled result as current work.

   ### Worker contracts and result publication

   8a. For TechOps planning, Feature Delivery, and Technical Spike, prepared analytical worker contracts are operative
   instructions. Include the complete `worker_contract` with each fresh assignment. Each analytical worker prepares
   one strict JSON response with `output` (narrative string) and `result` (the prepared JSON envelope), and submits
   it using the prepared response marker; existing strict JSON final answers remain supported.
   Feature `feature-context` also returns `asset_manifest` using its prepared contract. The runtime exporter stores
   immutable per-dispatch response artifacts; workers do not write assigned paths. The merger publishes them only after
   acceptance. Preserve the prepared ID namespace and upstream IDs.
   After the fan-in guard passes, merge it with
   `python3 <worker_result_merger> --packet <packet> --agent <provider-role> --trace <current-run-trace.json>`.
   This validates and records the Coordinator-owned audit entry atomically with the analytical result. A missing audit
   entry is Coordinator bookkeeping: supply the passed trace and rerun the merger; do not reject, rename, or redispatch
   valid worker output for that reason. If collector output reports `phase: coordinator_audit_registration`, the trace
   passed and the result was not merged; correct the Coordinator receipt, then rerun collection or merge from the
   preserved trace. If it reports `phase: worker_recovery_gate`, complete the bounded recovery authorization before
   merging. If it reports `phase: parent_context_nonconformant`, the current invocation is terminal: preserve the passed
   worker trace, collect closure, and use `--workflow-failure`.
   Do not retry collection, rewrite a receipt, or switch sessions to erase already-read context. Never change a passed
   trace to rejected. An actually rejected trace still requires the guarded recovery protocol.
   Do not reconstruct accepted evidence, outcomes or references from prose. The merger preserves immutable identity
   and Coordinator audits; it does not grant readiness or implementation approval. For Feature Delivery remediation
   it also accepts `implementer`, `reviewer`, and `tester` typed terminal results, registering execution/result rows
   from the provider-authenticated trace. For remediation, dispatch these roles in that order only after merging the
   preceding result; run the activation guard before each dispatch. A rejected result still requires guarded recovery.
   Documenter writes the prepared packet directly. Collect its completed trace with
   `worker_runtime_evidence.py --agent documenter` and the prepared collector arguments: the collector automatically
   validates and registers the `handoff` audit in the packet. Then validate that packet through `--check-packet`, not
   the analytical merger. Preserve accepted worker-owned evidence, claims, decisions and actions exactly. Return changed
   references to their owning worker; never attach extra IDs merely to satisfy validation.

   ### Planning and delivery readiness checks

   After all required analytical results are merged and before Documenter activation, run the packet stager when
   `role_bindings.json` provides `documenter_packet_stager`:
   `python3 <documenter_packet_stager> --packet <artifact-root>/finalization_packet.json`
   `--coordinator-model-effort "<observed value or Not exposed / Not exposed>" --prompt-conformance pass`.
   TechOps also requires `--state ready_for_implementation|awaiting_input|blocked`; reconcile this state with the
   accepted Fix Design disposition and the shared planning-readiness rule. Feature Delivery derives State and outcomes
   from the accepted Fix Design `planning_disposition`. The stager validates current-run result/audit fan-in, writes
   Coordinator-owned identity and synchronization fields atomically, and stops on incomplete or conflicting evidence.
   The merger registers each analytical worker ledger row from the authenticated typed assignment, launch binding and
   accepted result. Do not edit those rows by hand or ask Documenter to reconstruct them. Where a stager is
   provided, continue to the packaged activation guard only after it exits successfully.
   For completed Feature Delivery planning designs, the merger records material asset consumption from the accepted
   per-asset `Asset Baseline`. Return missing or invalid coverage to Feature Design; do not patch asset linkage by hand.

   For Feature Delivery remediation, after merging `implement`, `review`, and `validate`, stage the delivery barrier
   with `--engineering-outcome solved|partially_solved|blocked`. The command requires current accepted result artifacts,
   matching provider audits, the approved plan, review and validation reports. It writes the handoff identity and
   `Delivery fan-in` row atomically; a blocked disposition preserves the blocker and stops short of completed delivery
   until finalization confirms the run's terminal state. Reviewer and Tester return their complete report contents in
   the result envelope's `output` field. The prepared merger writes those fields to `code_review.md` and
   `validation_report.md`; do not ask either worker to write those files directly.

   For TechOps planning, resolve State to ready_for_implementation, awaiting_input, or blocked before pre-release;
   Workflow outcome must be completed or blocked. Keep the plan unapproved. Do not use handoff/incomplete as a final
   planning identity or Partially answered as the entire work summary. Before
   accepting Fix Design, verify `techops_checks`:
   `issue_scope`, `history_reconciliation`, `plan_dependencies`, and `regression_fixture`. Each row uses `Check`,
   `Status`, `Evidence refs`, and `Detail`; require `passed`, except evidence-backed `not_applicable` for history with
   no mismatch. Finding a commit without inspecting its patch and associated work item does not pass history
   reconciliation. A passed history check also records `Commit`, `Patch evidence refs`, `Work item` and
   `Work item evidence refs`. Verify that both sources were inspected; a commit message naming a Jira key is not a Jira
   read. Return missing evidence to the owning worker inside this run. Read the actual fixture implementation before
   promising stateful persistence tests; include required fixture changes. Explain any external prerequisite to a local
   step. Before each worker fan-in, run `validate_worker_runtime.py --transition fan_in --provider-status completed`
   using observed current status. Run trace validation and fan-in transition validation as separate invocations;
   `--trace` and `--transition` are mutually exclusive. A completion message alone is insufficient for export.

   ### Worker trace collection

   Collect and validate each finished worker while independent workers continue. Start a dependent stage only after
   all its required results are accepted. Refresh `list_agents` after the worker finishes. If it omits the worker or
   lacks a fresh terminal observation, use the single-target `wait_threads` projection below with the verified child
   UUID before exporting the trace. Only then run `worker_runtime_evidence.py` with its parent session, start and ledger
   flags, plus `--worker-thread-id <verified-child-thread-id> --agent <role> --trace <path>`.
   Run the exporter without `--observation` so it derives the status from the native
   inventory or targeted read. It also accepts `--observation <collector-closure-json>` for a prepared collector
   receipt. If collection returns `status_projections`, execute each complete source through `functions.exec` without
   modification, then rerun the same collector; do not reformat the returned status metadata.
   If it reports `terminal_provider_inventory_required` without projections, refresh `list_agents` or the documented
   targeted worker status first; do not repeat the same collection against unchanged observations.
   Do not construct or normalize an observation with a custom script, computed tool arguments, or hand-written
   timestamps. The collector and exporter establish the last dispatch and fresh terminal status from provider evidence.
   Optional `Binding evidence` must be a JSON object containing provider-observed role or path metadata.
   Prepared runs require the authenticated activation instruction read and its paired provider output;
   a delivery flag or prepared bundle alone does not prove delivery.
   The exporter checks parent/child identity, the latest dispatch and fresh status. It writes canonical
   `last_dispatch_at`, `tool_trace`, `spawn` and fan-in events.
   It also snapshots the worker's authenticated final response under `.worker_responses`; pass the resulting trace to
   `merge_techops_result.py` to validate and write the canonical result and report. Never copy a child response into
   result files by hand, encode it into a shell command, or reconstruct it from a thread read. If a merge reports a
   missing response, inspect the trace's `result_artifact` receipt and correct collection through the exporter.
   Run `--trace <path> --require-freshness` before acceptance. For prepared TechOps and Feature Delivery analytical
   results, the audit checks the same result contract as the merger, including schema and evidence references.
   Every prepared strict JSON worker receives `response_builder`; require its read-only draft preview before the
   worker ends. The worker submits the successful preview with its exact prepared marker; the collector authenticates
   the builder command and uses its output directly. It preserves declared extra fields such as `asset_manifest`.
   Before merging a blocked analytical result, return a resolvable gap to its owner for one bounded correction; for
   staged asset-manifest validation, apply the progress rule above. Merge the blocked result for handoff only if the
   gap remains. Preserve accepted rows and use new IDs for changed findings.
   Completed planning synthesis and later analytical updates must pass the full merged reasoning graph, including
   new rows introduced during a correction.
   Draft errors are repaired in the worker's current turn and do not consume a provider-dispatch correction. Keep
   upstream findings intact; an evidence gap remains an explicit blocked result, never fabricated linkage.
   A malformed result is an audited rejection eligible for the bounded correction below; a legitimate evidence
   blocker with a valid result envelope remains acceptable. Never write an ad
   hoc exporter or repair dispatch timestamps.

   ### Worker trace and correction handling

   For a sequential run, refresh `list_agents`, then run the same collector with its parent, start and ledger arguments
   plus `--closure <artifact-root>/runtime_closure.json`. This derives canonical Terminal observations from the native
   inventory. Export each worker with that file as `--observation`; the collector selects the exact child thread row. Do
   not reconstruct closure prose or edit provider timestamps.
   Request a trace directly under the active artifact root. Use the collector's returned `trace` path for audit,
   merge, or recovery. The collector retains existing bytes and chooses a new path if the requested name is occupied
   by different evidence. If no `trace` is returned, address the reported error before using any trace for that worker.
   The trace retains activity from the worker's first dispatch in this run, including binding reads and pre-correction
   context violations. A later failed required dispatch blocks export and finalization;
   an older completion cannot replace it.

   Keep a rejected trace: the exporter writes its `audit.status: rejected`, exact errors and blocked fan-in receipt
   before returning exit 2. Do not merge that result. A forbidden trace read requires a fresh worker with the same
   typed inputs; correction cannot erase the old worker's context. Output or envelope mistakes may use the same worker,
   including a delivery worker. Attempt the guarded correction before terminal failure if the invocation and parent
   context remain eligible; a saved workflow-failure receipt blocks ordinary corrected activation.

   Leave rejected narrative and result files in place until the corrected-activation guard validates their audit.
   The guard then moves both prepared outputs to `<stem>.rejected.<extension>` in the active root, leaving their
   assigned paths absent. Do not rename or edit these files before the guard; that changes the audited bytes.
   If the user answered during a rejected handoff, retain the answer and recover the handoff first to clear the pending
   rejection. Then return the answer to the owning analyst and refresh the handoff; the restored packet predates it.
   Preserve the rejected trace under its original path for the guard. The guard rejects it as an assignment input.
   Audit traces can contain session references. Do not ask workers to read them. Give the worker only the relevant error
   and required correction. A replacement must never read a rejected output left at its assigned path.
   Export the worker's complete current-run activity to a new trace path using its fresh dispatch observation.
   If clean isolation requires a fresh worker, use the complete corrected-activation command above, then launch
   its emitted `activation_message` with a new handle. A separate transition check does not authorize that launch.
   Inspect `audit.context_violations` for the exact offending operation and path before attributing a context failure;
   print only the audit label and trace index when inspecting a rejected trace, then inspect the associated operation
   without printing raw trace output or private locators into the Coordinator's context.
   A repository instruction file or a product directory containing the word archive is not historical evidence.
   Describe restricted sources by their audit label and current-run provenance in repair instructions; do not copy a
   private session or memory locator into an assignment or diagnostic command. A locator in framework metadata is not
   proof that its target was opened; verify the paired operation before deciding whether isolation is required.
   Before assigning an instruction file during recovery, verify it exists. Preserve optional lookup semantics;
   do not fabricate a required input to silence an audit error.
   The trace must prove rejection of that handle's latest completed result. Completion alone does not authorize
   replacement, and an active worker cannot be replaced. Use a new provider handle, retain the rejected artifacts,
   and keep the same run identity and typed inputs. Allow one recovery attempt total per rejected stage, whether
   correction or replacement; if it fails or isolation cannot be enforced, use the terminal failure route.

   For prepared TechOps and Feature Delivery, a passed collector export automatically registers one `runtime_audits`
   row per completed worker, including handoff, from its validated trace and status observation. Repeating the export
   is idempotent. It registers the audit, not the analytical result; analytical acceptance still requires the merger.
   A registration error is Coordinator bookkeeping: preserve the passed trace and output, correct the reported
   receipt problem, and rerun the collector. Do not relabel a passed trace as a worker rejection.
   On genuine trace unavailability use an empty path and `unavailable:<attempted route and concrete failure>`; also
   retain `context-unverified` in that worker result. Any correction invalidates the audit; reread and recheck its
   latest turn. Before Documenter activation, populate the analytical packet with the accepted checks and runtime
   audits. Its activation guard rejects missing analytical workers or checks. Return technical errors to their owning
   worker. The Documenter preserves these checks and audit rows in the packet. The finalizer revalidates them on
   precheck, pre-release and publication; absent checks cannot be replaced with a generic worker complete label.
   Use `runtime_evidence.run_started_at` as the collector's `--started-at` value. The event ledger is execution
   bookkeeping, not permission to reuse a previous run's analysis or infer completion from a historical event.

9. Execute the selected playbook. Default to `planning`; use `remediation` only when an implementation plan exists and
   the user has explicitly approved implementation. Treat an invocation that says start as a new run. Reuse current
   artifacts only when the user explicitly says continue or resume. Record the installed plugin name/version in Run
   Identity. Populate evaluation identity and telemetry only when the request explicitly
   declares an evaluation or benchmark run.
   The current-run input manifest is authoritative for supplied decisions, context, and artifacts. If a Sentry issue ID
   or live runtime source is also supplied, use it as additive evidence unless the user explicitly selected live-only
   analysis; never replace named supporting artifacts with live results. Every material input must be consumed by an
   assigned worker or explicitly marked unavailable, conflicting, or out of scope before Fix Design can reach readiness.
   Engineering guidance may instead remain deferred when no current task needs it; record that disposition rather
   than claiming it was reviewed or forcing an early full-document read.
   For Standard Sentry planning, activate Evidence Topology first with the exact `normalized_evidence_contract` and
   output paths returned by `prepare_run.py`. Validate its completed `normalized_evidence.md`, then run any
   playbook-required conditional analytical worker. Activate Fix Design with every validated analytical input, the exact
   `fix_design_result_contract`, and its assigned `fix_design_result.json` output path. Do not parallelize these
   dependent stages. Immediately send Fix Design its provider-returned activation handle and require it to wait for
   that value before writing its envelope. The Coordinator validates the assigned file and never reconstructs its JSON
   from a worker message. Require Evidence Topology to run `validate_library.py --normalized-evidence <artifact-path>`
   before its first terminal response.

10. For Sentry planning only, after analytical fan-in, run
    `python3 <packaged-framework-root>/scripts/normalize_fix_design_result.py --artifact-root`
    `<execution-repository>/.thoughts/<WORK-ITEM-ID>`. This deterministic producer-format repair runs before validation
    and does not consume the analytical correction allowance. It may only preserve equivalent values in canonical field
    types; a blocked normalization is returned to Fix Design with the other aggregated errors.

    Then run `python3 <packaged-framework-root>/scripts/validate_library.py --sentry-artifacts`
    `<execution-repository>/.thoughts/<WORK-ITEM-ID>` for Sentry planning. Return Evidence Topology errors to that
    worker and Fix Design schema/readiness errors to Fix Design. For TechOps and other playbooks, skip these Sentry-only
    helpers and follow the selected playbook's own validation and finalization gates.

    For failed contract checks, send each analytical worker at most one aggregated correction. Route findings from
    a valid [planning review](../../contracts/workflow_execution.md#worker-response-corrections) to the design owner.
    If contract validation still fails, stop with `analytical_contract_failure`, preserve validation errors and
    artifacts, and release all handles; do not make the Documenter repair upstream artifacts. Count the correction only
    after a terminal response and revalidation. Then mechanically finalize the packet, runtime closure receipt, and work
    record before answering; never leave the prepared record in `intake` or `Pending`. Run
    `finalize_work_record.py --packet <packet> --closure <closure> --record <record> --analytical-failure <error>`
    `--analytical-failure-stage <evidence_topology|repository_integration|fix_design>`
    `--completed-handle <provider-handle>` once for every analytical worker covered by the closure receipt, then
    `--coordinator-model-effort <model/effort>`
    `--framework-revision <preflight-sha> --framework-status <clean|dirty|dirty_snapshot>`. Pass
    `--evidence-artifact <artifact>` when normalized evidence exists; an Evidence Topology runtime failure before
    artifact creation intentionally omits it.

    Save a verified Terminal snapshot or release receipt before this call. The failure finalizer preserves that receipt
    and the Run ID; completed handles alone never establish release. If closure cannot be verified, use
    `--workflow-failure` to preserve findings and report unverified closure.
    When provider tool traces are exposed, pass each validated trace as `--worker-trace <worker>=<absolute-trace-path>`;
    if none are exposed, the finalizer records the audit as unavailable instead of implying independent context
    conformance. Coordinator Sentry reads before Evidence Topology activation are limited to the required source-access
    gate; subsequent raw evidence acquisition is worker-owned.

### Standard Sentry planning finalization

The no-Documenter rule and deterministic finalizer in this section apply only to Standard Sentry planning.
When Standard Sentry Fix Design returns either `ready_for_implementation/create` or `awaiting_input/omit`, do not
activate a Documenter. Collect a verified release receipt or fresh Terminal snapshot for every activated handle,
save `runtime_closure.json`, then run the manifest's `standard_planning_finalization.finalizer`
(`scripts/finalize_sentry_planning.py`) exactly once with the artifact root, Evidence Topology handle, actual
Coordinator model/effort, preflight framework revision/status, every relevant repository as
`--repository 'ROLE=/absolute/path'`, and each conditional worker as `--completed-worker 'WORKER=HANDLE'`. Use the
exact UUID or canonical task handle returned by the provider. Include only conditional workers that actually
activated; omit a skipped conditional worker and let the finalizer record its `not_applicable` decision.
Provider-role aliases for the two implicit workers are accepted only when their handles match the implicit
Evidence/Fix results. Pass `--provider-release-confirmed` only after every activated analytical release succeeds.
For a provider without release operations, the saved Terminal receipt supports finalization without that flag.

Apply the [worker transition guard](#worker-transition-guard) before stopping or replacing a worker.

That Sentry-only deterministic finalizer copies the exact Fix Design disposition and, according to the validated
readiness/action pair, creates either `implementation_plan.md` or `clarification_brief.md`. It stages and validates
that artifact, the runtime-closure receipt, `finalization_packet.json`, and terminal `work_record.md`, then publishes
the terminal set transactionally. It is the only Standard Sentry planning finalization writer. Do not pre-render or
hand-edit generated Markdown, construct a candidate packet, or run `finalize_work_record.py --pre-release` on that
Sentry path. These restrictions do not apply to TechOps or Feature Delivery: follow 8a and the selected playbook's
Documenter stage, including for Standard TechOps planning.

### Documenter paths and pre-release

Deep planning and remediation retain their playbook-defined Documenter stage. On those paths, require the final
Documenter to populate the prepared `finalization_packet.json` skeleton without changing its flat schema.
Before activation, pass every required template field and the prompt template's frontmatter version;
a framework commit is not a prompt-template revision.
Create the pending closure probe before pre-release with the packaged collector's
`--pending-closure` command described below.

For Technical Spike, the Documenter must first write `spike_report.candidate.md` from the framework template and run

```bash
python3 <packaged-framework-root>/scripts/finalize_work_record.py \
  --packet <artifact-root>/finalization_packet.json \
  --publish-technical-spike-report <artifact-root>/spike_report.candidate.md
```

Require exit status zero and the exact
`Technical Spike artifact validation: passed` output before the first pre-release attempt. This validates the packet
reasoning graph and report structure, then atomically publishes `spike_report.md`; do not substitute a handwritten
heading, table, grep, or reference check. The publisher permits `handoff` to remain pending while the Documenter
publishes; the Documenter then records its own complete ledger/result rows before returning. The publisher consumes
the candidate. Use `--check-packet` to check later packet edits. Pre-release requires the completed `handoff` result.
Supply the current Coordinator model/effort (or the exact `Not exposed / Not exposed` active-parent marker), the
current framework revision, and its clean/dirty status to both finalizer invocations; never leave Coordinator
identity blank or copy it from an older run.

#### Packet checks and closure probes

Before the first pre-release command, compare the handoff's access claims with the input manifest and later
source observations. Also compare each required worker's outcome in `workers` with its `worker_results` row.
If either check finds a conflict, return the exact mismatch to the same Documenter before spending a pre-release
correction attempt. The packaged finalizer repeats the worker-outcome check.
Keep the Documenter handle open after collecting its result. Build the closure probe with the prepared collector
arguments plus `--pending-closure <artifact-root>/runtime_closure.json`. This writes a Coordinator-owned Pending
probe; it makes no claim about completed handles or release.
Replace it with a fresh verified receipt after pre-release.
During authorized recovery, if `runtime_closure.json` contains an earlier Blocked receipt, do not replace it with
Pending. Create `runtime_closure.pending.json` instead and pass that path to the packet and pre-release checks.
Before writing a fresh Terminal receipt to `runtime_closure.json`, preserve the Blocked file as a direct-child
`runtime_closure.blocked.<SHA256>.json` snapshot. Verify its bytes and refuse to overwrite a conflicting snapshot.
Closure retains every activated handle, including failed, stopped, interrupted, and cancelled workers.
Record their exact inactive status; accepting analytical results still requires completed worker execution.
Run the same finalizer arguments below with `--check-packet` first. It checks the report, packet references, and
closure shape without replacing the work record or consuming a pre-release attempt. Return any errors to the same
Documenter and repeat this non-consuming check, allowing at most three correction rounds. If it still fails, stop
with the exact errors instead of spending the formal attempt on a known-invalid packet.
Run `--check-packet` and `--pre-release` as separate invocations. Start the latter only after the former exits zero;
never batch commands so a failed check can still consume a formal pre-release attempt.
Then run:
`python3 <packaged-framework-root>/scripts/finalize_work_record.py --pre-release --packet`
`<artifact-root>/finalization_packet.json --closure` `<artifact-root>/runtime_closure.json --record` (or the separate
pending receipt described above during recovery) to validate the complete packet shape and candidate record without
replacing `work_record.md`. Return the aggregated error to the owning worker once. If the corrected packet still
fails, stop within two minutes with `finalization_contract_failure`, preserve generated `finalization_failure.json`
plus artifacts, and release all worker handles. Never invoke pre-release a third time; the
finalizer enforces this correction limit.
After the second failed pre-release, replace the pending closure probe with the exact provider-observed release
receipt (or the exact unreleased-handle blocker); never leave a pending probe as the run's final closure artifact.

#### Playbook checks before handoff

For Technical Spike packets, `Claims.Evidence refs` may contain only exact IDs from the packet's Evidence rows.
`CHK-*` belongs only to Experiments and Checks; map each check to its source-backed `E-*` Evidence row(s). Never use
grouped or range identifiers such as `E-001..E-008`.
Follow Technical Spike Stages 3 and 4 for reconciliation and disposition. Pass the accepted evidence and remaining
limitations to the Documenter without prescribing the result. After every required worker returns a terminal envelope
and analytical fan-in passes, set the matching Requested, Activated, and Executed profiles and
`Profile status: executed` before activating `handoff`. Only Technical Spike state and workflow outcome remain
pre-terminal. Engineering state must already use a canonical enum value, never a lifecycle phrase such as
`handoff pending finalization`. Choose `understood` only when the problem and material scope are evidence-backed,
otherwise use `unknown`. The Coordinator records this value in the prepared packet before Documenter activation, and
the Documenter preserves it unchanged.
Before activating `handoff`, assert the prepared packet already contains all required identity, input, repository,
worker, synchronization, and artifact rows; the Documenter aggregates them and does not reconstruct missing immutable
values. For Technical Spike, that assertion must include the durable artifact row for
`<artifact-root>/spike_report.md` with status `Expected before terminal finalization`.
If it is absent, add it while the packet is still Coordinator-owned before activating `handoff`; the packaged
publisher also rejects an omitted declaration before pre-release.

For Feature Delivery remediation, missing runnable tests return to the delegated Implementer, then Reviewer and
Tester without another approval. The Coordinator does not edit tests. Any source/test/fixture edit invalidates prior
acceptance; regenerate the candidate fingerprint and obtain Reviewer acceptance for that candidate. Reviewer and
Tester return the full required `code_review.md` and `validation_report.md` contents through their final result
envelopes; the Coordinator merger publishes them at the prepared paths before evidence checks. Require the
canonical validation_report.md and run review_evidence.py --validation with --review-report and --repository before
Documenter. Use --require-solved only for solved engineering value. Close passed automated checks; separate
deployment checks with their environment, owner and extra proof. Never leave generic DEV/QA checks as user homework.

For Feature Delivery planning, the standard packet must contain terminal rows/results for `feature-context`,
`impact-analysis`, `feature-design`, and `handoff`; add `repository-integration` when the standard conditional seam
was activated, and require `repository-integration` plus `planning-review` for deep. Preserve logical IDs and all
execution-ledger/result fields; do not let the Documenter replace analytical rows with only `handoff`.
In a specification assessment, Story coverage alone establishes `understood`, not `designed`; use `designed` only
when an evidence-backed implementation design or plan actually exists.
Build the Documenter packet from immutable run facts before activation, including real provider handles and all
required repository, worker, synchronization, and artifact rows. Persist the first terminal Fix Design envelope
immediately; do not reactivate a completed worker solely to copy its returned JSON. When multiple workers are active,
use one provider-supported multi-handle or event-driven wait with bounded backoff. Before closing a completed
analytical worker, verify its assigned artifact still exists under the active artifact root; keep the handle open
through pre-release when the provider may reclaim worker-owned artifact state on close.

### Worker runtime closure

Follow the shared [Worker Runtime Closure rules](../../contracts/workflow_execution.md#worker-runtime-closure).

#### Worker transition guard

Before any `interrupt_agent`, `close_agent`, or replacement, run the manifest's `worker_runtime_guard` in transition
mode with the intended `--transition` and latest provider-observed `--provider-status`. Use one guard invocation per
mode; never combine transition arguments with activation arguments or `--trace`. A blocked guard result is
authoritative:
leave a `pending_init`, `running`, `in_progress`, or `awaiting_dependency` worker active and wait again or leave the
run open. Never interrupt a live worker to satisfy an elapsed-time target.

#### Release and terminal status

Every close/release instruction below uses the applicable provider route. When no close operation exists,
collect the fresh Terminal snapshot after pre-release instead of issuing a nonexistent close command.
If the collector returns `terminal_observation_predates_pre_release` with `status_projections`, execute each
emitted source unchanged, then retry closure collection before terminal finalization. The collector preserves
the existing receipt until every worker has a post-pre-release observation. A terminal finalization failure
with an unchanged packet can continue in the same run; preserve its failure receipt and accepted analysis.
For a provider with an explicit close/release operation, preserve its exact returned handle and release confirmation;
use `Runtime status: Released` only after all run workers are released and no active handles remain.
For Codex collaboration runtimes without a close operation, collect fresh status reads after pre-release and the last
correction/follow-up. Refresh the inventory, then run the single-target `wait_threads` projection for each omitted
worker or worker without a fresh terminal observation. After those reads, run the collector with `--closure` once
for the run. A pre-release observation cannot satisfy this check. Use `Runtime status: Terminal` only when the
receipt accounts for every activated worker, including Documenter. Use one tool call per verified child UUID.
Do not use Promise.all, map, loops, or computed argument objects, even when several workers need status checks.
The snapshot may combine live inventory and targeted reads; one inventory call need not retain every completed
worker. `read_thread` is also supported for targeted status. Use the exact spawn identifier and child UUID mapping
from provider metadata. Refresh status only with the reads below. A message, status ping, or no-op follow-up starts a
new dispatch, and an idle worker does not consume `send_message`.
Use the prepared runtime-evidence collector to recover a verified mapping from this run's provider events
before declaring child identity unavailable. Sync its ledger after dispatches and status reads, following
`providers/codex.md#worker-identity-and-correction-observations`; derive audit times from actual events.
A targeted `read_thread` closure read must show no active or pending thread and an inactive latest turn. If the
last dispatch was `send_message`, the native ledger and provider-observed turn completion after that dispatch prove
inactivity even when the turn started earlier; this does not prove the message was consumed or accept its result.
Accepting an in-turn correction still requires `Dispatch consumed: true` and concrete consumption evidence from the
corrected result. Missing inventory entries, historical completion events and worker self-attestation alone do not
establish terminal status. If no supported targeted read can verify a worker, retain the blocked receipt.

#### Targeted status examples

Do not hand-build `terminal_observations`. For each literal child UUID, execute this exact status-only projection
in a separate `functions.exec` call, replacing only the example UUID. It avoids truncating a full thread response;
the collector recognizes this exact source and correlates it with the dispatched worker. Do not alter the projection.

```javascript
const r = await tools.mcp__codex_app__read_thread({threadId: "00000000-0000-0000-0000-000000000002", turnLimit: 1, includeOutputs: false});
if (r.isError || !Array.isArray(r.content) || r.content.length !== 1) throw new Error('status unavailable');
const d = JSON.parse(r.content[0].text);
const t = d.turns?.[0];
text(JSON.stringify({thread: {id: d.thread?.id, status: d.thread?.status}, turns: t ? [{id: t.id, status: t.status, startedAt: t.startedAt, completedAt: t.completedAt}] : []}));
```

A direct untruncated `read_thread` response remains supported. The collector maps the response to the exact
provider handle. If the inventory is missing or stale, or `read_thread` cannot certify a `notLoaded` worker, use
this exact single-target status-only wait projection, replacing only the UUID:

```javascript
const r = await tools.mcp__codex_app__wait_threads({targets: [{threadId: "00000000-0000-0000-0000-000000000002"}], timeoutMs: 0});
if (r.isError || !Array.isArray(r.content) || r.content.length !== 1) throw new Error('status unavailable');
const d = JSON.parse(r.content[0].text);
if (!Array.isArray(d.polls) || d.polls.length !== 1) throw new Error('status unavailable');
const p = d.polls[0];
text(JSON.stringify({wake: d.wake, polls: [{thread: p.thread, latestTurn: p.latestTurn}]}));
```

The collector uses only a matching inactive or completed wake and terminal latest turn. It selects the latest
post-dispatch inventory or verified targeted result per handle and validates the combined receipt. Do not dispatch
follow-ups during collection; a later follow-up invalidates that worker's observation and requires another read.
Record `provider status snapshot <RFC3339 timestamp>: <identifier>=completed; ...` in closure evidence.
`Remaining active handles: 0` means no active worker turns; it does not assert capacity release or handle destruction.

#### Blocked closure and saved work

If neither closure route is verifiable, create the Coordinator-owned `Blocked` receipt through the prepared
collector; do not hand-edit `runtime_closure.json`:

```bash
python3 <packaged-framework-root>/scripts/worker_runtime_evidence.py \
  --provider-session <parent-session> --parent-thread-id <parent-thread-id> \
  --started-at <run-started-at> --ledger <artifact-root>/runtime_dispatches.json \
  --blocked-closure <artifact-root>/runtime_closure.json \
  --blocker "<specific missing status or release evidence>"
```

Before running it, query each dispatched thread missing from the latest inventory with `read_thread`. The collector
records every dispatched provider handle and marks remaining activity `Unknown`. For each handle with no
inventory status, it requires a provider-recorded failed query or a `read_thread` response whose status metadata
cannot be verified, after the latest dispatch. A normalized successful `read_thread` becomes a terminal
observation instead; a successful but unparsed `wait_threads` response cannot support a Blocked receipt. The
collector also refuses the Blocked receipt when current evidence already supports a Terminal receipt. Do not
hand-edit the receipt or treat a blocker description as evidence. Do not ask the user to obtain an unsupported
close receipt; name the missing provider status/release capability and its adapter owner.

For a Technical Spike with a published report and complete worker results, write that Coordinator-owned unavailable
receipt to `runtime_closure.json`, then run the pinned `finalize_work_record.py --blocked-runtime-snapshot` with the
packet, closure, record, and Coordinator/framework identity arguments below. Require exit zero and
`Technical Spike blocked work record: saved; runtime release unverified` before linking the blocked work record.
For Feature Delivery `specification_assessment` with a valid report and complete worker results, use the same
blocked-snapshot command when provider release cannot be proved. Require
`Feature Delivery assessment blocked work record: saved; runtime release unverified`. This records a blocked workflow
while preserving the assessment; it does not turn an unverified result into completion.
For Feature Delivery `implementation_planning` with a valid plan, passed pre-release check, and complete worker
results, use the same command and require
`Feature Delivery implementation planning blocked work record: saved; runtime release unverified`. Preserve
`Engineering outcome: plan_only`; the work record must say the workflow is blocked and the plan is unapproved.
For TechOps planning with a ready unapproved plan and complete worker results, use the same blocked-snapshot command
when neither runtime closure route can be verified. Preserve `Engineering outcome: plan_only`; the renderer owns
publication statuses even when the workflow remains blocked. Require exit zero, the canonical first validation line,
and `TechOps planning blocked work record: saved; runtime release unverified`. The receipt follows the canonical
handoff; it is not a publication failure and must not replace the rendered handoff.
Do not claim a completed workflow when neither runtime closure route is verified.
Treat a completed worker requesting correction as a terminal provider turn with an unsatisfied assignment; it is not
an active or awaiting-input runtime. Refresh provider status after its response. For TechOps handoff, the prepared
contract assigns both `implementation_plan` and `output`; do not restrict the worker to the packet or require Sentry
disposition fields. Use current-run accepted TechOps checks and Coordinator engineering outcome.

Successful pre-release writes `pre_release_check.json` with the packet hash and validation time. Packet changes
invalidate it for TechOps planning; revalidate before collecting closure status. Its Terminal observations must
postdate this receipt. The compact Sentry publisher retains its existing owned precheck.

### Finalize after closure

After the pre-release check passes, release the Documenter. Use the documented provider status calls and closure
collector to replace the pending probe with `runtime_closure.json` with `Receipt owner: Coordinator`. Run the
finalizer directly after the collector confirms closure:
`python3 <packaged-framework-root>/scripts/finalize_work_record.py --packet`
`<artifact-root>/finalization_packet.json --closure` `<artifact-root>/runtime_closure.json --record`
`<artifact-root>/work_record.md`.
Keep a Technical Spike packet in `State: handoff` with non-terminal workflow metadata until the packaged finalizer
succeeds; only the finalizer may emit `State: completed` and `Workflow outcome: completed`. The persisted packet is
the Documenter's pre-release source snapshot. `runtime_closure.json` is the provider receipt, and the rendered
`work_record.md` is the authoritative terminal state; do not require the source packet to be rewritten after provider
release. The finalizer mechanically owns released runtime status, final reconciliation, finalization-schema status,
runtime-closure artifact status, and removal of obsolete finalization steps from the next action.

### Finalization recovery

Pin the preflight-resolved packaged framework root through verified publication. Defer
[plugin updates](../../SETUP.md#install-or-update) until closure. If the package disappears or changes, stop with
`plugin_revision_mismatch`; use explicitly authorized recovery to prepare against a refreshed package. Historical
dispatch receipts retain their original binding; do not edit old dispatch files or manually rewrite role bindings.

For a TechOps remediation stopped before any worker dispatch, explicit recovery uses `--continuation` and the current
input manifest. Before preparation, refresh the existing run's native dispatch ledger using its prepared collector;
if that package was removed by a plugin refresh, use the preflight-verified current package's collector instead.
Use the recorded parent, start identity and ledger path. Preparation verifies the approved plan, native ledger, prior
failure and terminal closure; only when those checks pass does it preserve the failure and closure as hash-named
snapshots and clear them for the resumed run.
Do not delete or rewrite either receipt manually. If preparation cannot prove that no worker was dispatched, stop.
A nonzero result is a handoff failure. On a deterministic Standard planning failure, stop with
`finalization_contract_failure`; do not add a Documenter fallback or patch generated artifacts. Return
Documenter-owned packet, path, table and rendering errors to the same Documenter. Dispatch timestamps, runtime-audit
rows and provider closure receipts are Coordinator-owned:
reconcile them from fresh provider evidence without redispatching Documenter solely to rewrite runtime bookkeeping.
The finalizer also refreshes handoff provenance from the prepared identity. A continuation package change alone
requires no Documenter follow-up. If a substantive correction requires reactivation, use the guarded activation
protocol and prove the worker read the complete current binding before accepting its new result.

A failed TechOps planning handoff can use explicitly requested `--continuation` and its guarded rejected-result
correction. Preparation binds the authorization to the exact failure receipt and Run ID; exhausted finalization
attempts and the one-repair limit still block dispatch. The guard preserves the packet and snapshots its rejected
bytes, validates accepted upstream audits before Documenter, and requires the new handoff audit at finalization.
A substantive handoff correction still requires its owning worker and invalidates the affected observations.
If an already accepted analytical worker received later status-only messages or follow-ups, do not ignore the
later dispatch or repeat the investigation. After a terminal workflow failure, use the same-run `--continuation`,
refresh the native ledger and terminal closure, and use the packaged worker guard's `--accepted-refresh-handle`
with that original handle and its terminal `--provider-status`. This is a single bounded attempt per role. Prepare
its typed assignment as JSON with `objective` copied exactly from `OBJECTIVE` in the packaged
`scripts/accepted_result_recovery.py` and `input_paths` containing, in order, that role's accepted `output` and
`result` paths from its prepared worker contract. Supply it with `--assignment` and a new `--dispatch-file`, along
with the usual activation bundle, role and bundle hash. Send only the resulting guarded activation message to the
original worker with `followup_task`; never spawn a replacement for this refresh. The owner must examine its own
intervening messages, attest that they were status or closure requests only, and return the unchanged structured
result and output with the required attestation. If the owner cannot attest, or the guard or collector rejects the
response, preserve the evidence and stop; do not treat it as accepted. Collect the new trace under a new filename,
merge it normally, and refresh terminal closure before another role's refresh. The collector and merger both check
the guarded dispatch and unchanged result. This path does not authorize substantive corrections, bypass pending
rejected results, or change the existing rejected-result repair limit.
Return errors naming Fix Design technical content, worker identity, readiness, blockers, diagnosis, or remediation
boundary to the owning Fix Design worker before resuming the Documenter;
never patch Markdown or technical fields by hand.
Treat finalizer errors as self-contained received/expected corrections. Do not read or search validator source unless
an error lacks an expected value or contradicts the documented packet contract.
For an unverified Coordinator tool call, use the reported call ID and timestamp with the tool history already in
the conversation. Never locate a call by reading or searching a native session log, including the current chat's
log. For worker status, refresh the native inventory or execute the collector's emitted projection verbatim.

### Terminal handoff and failure reporting

For Technical Spike, the emitted canonical handoff already contains the disposition, strongest evidence, unresolved
decisions, measured budget, next workflow, and artifact links. After successful finalization, send only that block;
do not add a second summary. If finalization fails, link `finalization_failure.json`; do not claim validation passed.

A terminal publication failure emits `Workflow-framework validation: failed` and a canonical provisional handoff
after its JSON error. Copy that complete failed handoff, including saved findings, explanations and engineering
next steps. Its states describe failed publication; recorded engineering claims are explicitly unverified. Do not
use the skeleton work record as terminal evidence, claim a passed receipt, or replace the report with a short
status paragraph. Precheck/pre-release failures remain correction feedback, not user-facing terminal reports.

If activation, upstream correction, or Documenter execution cannot be recovered within this run, always invoke
`python3 <packaged-framework-root>/scripts/finalize_work_record.py --packet <artifact-root>/finalization_packet.json`
`--workflow-failure <exact-reason>`. Before this failure report, reconcile every activated ledger handle, including
rejected and replacement workers. Refresh the native inventory and collect `runtime_closure.json` through the
packaged collector's `--closure` route. If a worker is active, follow the provider's supported stop/wait protocol
and observe it again. If closure cannot be verified, retain a Coordinator-owned Blocked receipt with the concrete
observation failure. Rejection does not waive closure collection. Never invent terminal observations or withhold
the failure report when provider evidence is unavailable. TechOps and Feature Delivery failure reporting also
reconstruct native inventory from the registered provider ledger and save a Terminal or Blocked closure receipt.
If the ledger was never collected, the failure collector reuses the prepared parent binding automatically.
When a guard returns `workflow_failure_command` for a rejected parent context, run it in the bound chat and follow
its publication command. The failure reporter collects closure from recorded provider evidence and records any
closure blocker it finds. This is a failure report, with worker dispatch still stopped.
For an older unbound packet, pass `--provider-session <exact-current-parent-record>` and
`--parent-thread-id <current-parent-thread-id>` to the failure command. It reconstructs the ledger from native
dispatches and collects closure against the prepared run start. Missing provider evidence produces a concrete Blocked
closure receipt; it cannot certify terminal closure.
Inspect that receipt; it does not replace refreshing the provider inventory before reporting failure.
This mode needs no invented receipt or implementation plan. It writes `finalization_failure.json` and
`handoff_failure.md`, preserves recorded analytical contributions, limitations, proposed actions and existing
artifacts even when `handoff` is empty, and returns exit 2 with the canonical failed handoff. Copy the complete
report. It does not validate findings, overwrite the work-record skeleton or claim runtime release. Continue only
where the recorded failure and fresh runtime evidence permit it; a fresh run is not automatically required. Never
move or delete an active failure receipt to publish a success; use a supported recovery path, or report the blocker
if none applies. Every post-preparation exit must produce either the successful or failed canonical handoff.

### Coordination timing

Follow [Continuous Worker Progress](../../contracts/workflow_execution.md#continuous-worker-progress) for updates.
After each fan-in, check elapsed coordination time and proceed to the next eligible stage. Issue evidence can enable
independent integration work; record the actual dependency when it must wait. Time spent preparing handoff is part
of the run, and does not justify ending without terminal reporting.
The provider event ledger's `timing` records elapsed time, the union of worker-active intervals and time with no
worker active. Use these observations when reviewing delays; they are not token, cost or CPU measurements.

### Publish the canonical handoff

Canonical success and failure report artifacts must contain only workflow content. A TechOps Workflow result is a
plain-language work summary, never a readiness token.
The canonical report includes its own final Not checked/Risk lines to satisfy concise-response styles; copy those
lines unchanged. A formatting skill must not replace or shorten the report.

Finalization writes `handoff_response.md` and a `handoff_delivery.json` receipt with `status: pending`. Work-record
validation alone is not prepared-response verification. Complete delivery with
`finalize_work_record.py --packet <packet> --publish-response <artifact-root>/handoff_response.md`.
This validates the prepared text and records `status: verified`. For shared-layout runs, it lists the files it just
published at the item root and directs run-local links to the published record and retained evidence.
Send the entire output unchanged.
After publication, the next assistant message is the final answer containing those emitted bytes. Do not perform
another summary pass. Publisher instructions on stderr are control messages, separate from the response on stdout.

#### Required presentation text

If higher-priority instructions require a preamble or footer, keep the canonical artifact unchanged. Save the exact
required UTF-8 prefix and/or suffix (including separating newlines) in current-run files. Publish the canonical
`handoff_response.md` with `--presentation-prefix <prefix-file>` and/or `--presentation-suffix <suffix-file>`;
the publisher verifies the canonical file and emits the composed response with any item-root links. Alternatively,
create and publish a separate file containing prefix + complete canonical bytes + suffix. The helper verifies exact
composition and records surrounding text in the delivery receipt. Do not add discretionary summaries, change
outcomes, or claim surrounding text is canonical. Missing access, evidence, authorization, or closure still blocks
the corresponding workflow gate; presentation requirements alone do not.

If an older checkpoint finalized the record but its publisher rejects required host presentation, preserve the
finalized run. A refreshed publisher from the same plugin release may use `--recover-presentation` with
`--publish-response` and the declared presentation files. This mode verifies the original prepared package,
unchanged pre-release packet, bound native parent turn, terminal closure, and existing record; it requires the
canonical bytes to match the original successful finalizer's native output and records both package roots in the
delivery receipt. It does not rebind the run, rerun workers, or permit changed engineering evidence.
Use normal recovery if any of those checks fail. If refresh removed the original cache, the publisher can reconstruct
its recorded clean commit from local Git history in a temporary directory after authenticating native package
selection. It preserves the original package identity and records the reconstructed package's provenance;
it never rewrites the plugin cache or rebinds the run. Missing history still blocks recovery.
A presentation-only continuation does not start another execution invocation.

Do not end the run with a pending delivery receipt. The preceding `Workflow-framework validation: passed` line is
a validation diagnostic, not part of the canonical report; do not prepend it to the published response.
Include the first `Workflow-framework handoff:` line when emitted, even on failure; it is part of the report.
A verified prepared file is not proof that the final chat response retained that line or the remaining bytes.

Independent proposed-response files may use `--verify-response`. Both commands publish finished shared-layout
deliverables before recording verified delivery. Only a single terminal LF is optional. Internal whitespace,
labels and content must match. Do not introduce Markdown hard-break spaces.
Host-required background-memory citations belong in separately recorded `--presentation-suffix` text, never in
task Evidence or the canonical report. Worker JSON may have one trailing host citation block referencing only
`MEMORY.md`; the exporter parses the strict JSON separately and retains the raw response in provider evidence.
Do not silently correct apparent evidence-ID typos in the chat response. Correct the owning packet before
successful finalization where permitted; a provisional failure report must retain its recorded text verbatim.
The receipt retains both byte hashes and the comparison policy.
This verifies prepared text; do not claim the CLI observed actual chat delivery.
The proposed file must contain the intended outgoing answer; copying the canonical file to another path alone
does not prove that the chat message used those bytes.
For failure, compare against `handoff_failure.md`; for success, use the emitted handoff block. A comparison failure
requires restoring the exact canonical report and any explicitly declared surrounding text.

#### Final response checks

Finalization passes only when the exit status is zero and the first output line is exactly
`Workflow-framework validation: passed`. Copy the subsequently emitted handoff block verbatim; it is rendered from
the finalized work record. Never compose a second summary or regenerate, shorten, or replace it with a compact status
list. If the block contains `Best current explanations:`, copy that complete section; do not omit it. Include
`Engineering state` as a distinct field.

Before sending, verify the exact ordered labels `Workflow result:`, the fields `State:`, `Engineering state:`,
`Workflow outcome:`, `Engineering outcome:`, and `Implementation plan:`, then `What we established:`, optional
`Best current explanations:`, `Next action:` with `Owner:`, `Action:`, and `Complete when:`, `Artifacts:`,
`Execution:`, and `Provenance:`. Only mandatory, separately declared presentation text may surround the report.
Copy artifact links exactly from the finalized packet. Omit Run Metrics and Worker Timing for normal runs. Use
easy-to-read wording in the report and handoff: short sentences, common words, and a simple explanation next to each
necessary technical term. Technical Spike reports must include the required `Plain-Language Summary`. The plugin does
not override any canonical contract, playbook, template, role, skill, or provider policy.
