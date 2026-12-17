---
title: TechOps Issue Remediation Run Prompt
version: 0.5.39
status: Pilot
owner: Engineering
last_updated: 2026-12-14
depends_on:
  - ../contracts/workflow_execution.md
  - ../playbooks/techops_issue_remediation.md
---

# TechOps Issue Remediation Run Prompt

## Minimal launch

For a new TechOps planning run, send this to Codex:

```text
$ai-engineering-workflows:run Run the TechOps Issue Remediation playbook.
I explicitly request each worker's assigned model and reasoning effort from the Model Effort Policy.

Work item: <TECHOPS-JIRA-ID-OR-URL>
Playbook: playbooks/techops_issue_remediation.md
```

That is enough to start. Omit `Execution profile` and `Lifecycle` to use the TechOps defaults: `standard` and
`planning`. Start the workflow from the main checkout root; for a monorepo, use its root. That checkout root is the
execution repository and artifact root. The installed package supplies the framework and provider definitions.

The active run skill and shared contract own preflight, source-access gates, input-manifest creation, worker selection,
artifact placement, validation, and handoff. Do not copy framework commands, worker lists, internal paths, or evaluation
metadata into an ordinary run prompt. Use compact stage-specific instructions from the active run skill and prepared
contracts; do not bulk-load framework reference documents at startup.
`MEMORY.md` may be read as background guidance only. Current user instructions and
current-run evidence take precedence.
Memory alone MUST NOT establish a task finding or justify an implementation decision. Verify task-specific memory claims
against currently authorized sources. References in memory do not authorize opening previous chats, sessions, or runs.
Use only this chat and current-run artifacts, and verified worker chats created by this run. Do not include or rely on
unrelated chats, sessions, or other memory files unless the current user explicitly identifies and authorizes
the exact source.

## Optional user context

Add only information the user actually knows and considers relevant. These fields are optional; omit them when they do
not apply.

- `Execution profile: deep` when the investigation crosses systems, ownership is unclear, or the failure is
  intermittent.
- `Lifecycle: remediation` only for an approved remediation re-entry with its existing plan and approval.
- `Primary code scope: <project path>` when the relevant project is known; omit it when the playbook must identify it
  from the work item. Register it as `Classification: code scope`.
- `Additional code scopes: <project or repository path, with reason>` only when another code area is relevant.
- `Supporting artifacts: <guide, specification, log, screenshot, or other material>` for separately supplied non-code
  files, registered as `Classification: supporting artifact`.
- Unanswered material user decisions carried from the current request, if any.
- Confirmed decisions and constraints, reported and expected behavior, reproduction details, or additional context.

Unanswered material user decisions carried from the current request are asked and resolved in this run when needed. Do
not invent unknown details or ask the user to prepare framework-generated manifests or worker instructions.

## Evaluation-only fields

Use this extension only when the user explicitly declares a versioned evaluation. Normal runs do not need these fields.

```text
Evaluation run ID: <UNIQUE-ID>
Framework revision (required for evaluation runs): <FULL-GIT-COMMIT>
Framework worktree status: clean
Execution repository: <ABSOLUTE-PATH>
Provider/runtime configuration (optional execution-repository runtime view): <REPRODUCIBLE-SOURCE>
Execution profile: standard
Lifecycle: planning
Confirmed user decisions and constraints (authoritative; do not reopen): <DECISIONS-OR-NONE>
Intended ref: <USER-SELECTED-REF-OR-UNKNOWN>
Workflow outcome: <OUTCOME>
Engineering outcome: <OUTCOME>
Additional supplied context (preserve and classify): <CONTEXT-OR-NONE>
```

For a versioned evaluation, compare the populated prompt with this template, record `prompt_conformance` and the
template revision, and stop with `run_prompt_nonconformant` if a required evaluation field is missing or altered.
