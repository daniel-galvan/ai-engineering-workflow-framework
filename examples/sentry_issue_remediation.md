---
title: Sentry Issue Remediation Example
version: 0.5.39
status: Pilot
owner: Engineering
last_updated: 2026-12-14
depends_on:
  - ../playbooks/sentry_issue_remediation.md
  - ../templates/sentry_issue_run_prompt.md
  - ../templates/implementation_plan.md
  - ../contracts/workflow_execution.md
---

# Sentry Issue Remediation Example

> Example of turning a Sentry issue into an evidence-backed diagnosis and
> approval-gated remediation plan.

## Example Scenario

Sentry reports a production error in one repository, but the fault may exist in another repository, service, or monorepo
component. The workflow records the Sentry event, release mapping or gap, repository topology, code path, proposed fix,
regression test, and validation plan.

## Plugin Invocation

Open a Codex chat from the product repository and select the installed routing skill. A fresh run defaults to
Standard Planning. Add the primary code scope only if it helps identify the affected component.
Select `ai-engineering-workflows:run` in Codex; a plugin mention alone does not invoke the launcher.

```text
Use $ai-engineering-workflows:run. Run the Sentry Issue Remediation playbook.
I explicitly request each worker's assigned model and reasoning effort from the Model Effort Policy.

Work item: MAIL-API-42
Sentry issue: https://example-org.sentry.io/issues/1234567890/
Playbook: playbooks/sentry_issue_remediation.md
Primary code scope: /absolute/path/to/mail-api
```

If you want an offline investigation, state that choice and provide the occurrence evidence:

```text
Use $ai-engineering-workflows:run. Run the Sentry Issue Remediation playbook.
I explicitly request each worker's assigned model and reasoning effort from the Model Effort Policy.

Work item: MAIL-API-42
Playbook: playbooks/sentry_issue_remediation.md
Evidence source: supplied_occurrence
Supporting artifact: /absolute/path/to/occurrence.json
```

See the [run prompt template](../templates/sentry_issue_run_prompt.md) for optional code scopes, supplied evidence,
known boundaries, and continuation or evaluation details.

Use `deep` when ownership, causality, repository boundaries, concurrency, security, data impact, or deployment
responsibility remains uncertain.

Use the configured Sentry MCP integration. Do not request or use `SENTRY_AUTH_TOKEN` when MCP provides the connection.

Standard planning is bounded and latest-event-first. A different local checkout revision, an unavailable Sentry release
lookup, a high event count, or missing database access is recorded as a limitation when it is not material to the
candidate fix. The workflow does not inspect every occurrence by default. It may use one older representative event or
persisted rows only when the latest event and source evidence cannot answer a material question.

## Expected Work Record and Artifacts

Recover or create:

```text
<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/work_record.md
```

Create `implementation_plan.md` under the same execution repository only after all required planning workers complete
and the workflow reaches `ready_for_implementation`. The evidence worker owns raw Sentry queries and publishes
normalized evidence. Fix Design writes `fix_design_result.json`. For Standard Planning, the packaged finalizer
publishes the selected implementation plan or Clarification Brief and links it from the work record. Deep planning
uses the Documenter.

## Planning Follow-up and Remediation Re-entry

Clarifying questions do not change the planning lifecycle. If implementation is approved, start or explicitly record a
new remediation run using the same profile and work record, invoke the plugin with `Lifecycle: remediation`, the
implementation plan, and its approval reference. The Coordinator
loads the playbook, activates the required remediation workers, and completes fan-in before source changes. Do not
replace this re-entry with a generic `implement-plan` workflow.

If the worker graph is interrupted before the selected profile completes, invoke the plugin again with the prior
work-record path and
`Interrupted profile recovery`. Reuse completed artifacts, activate the missing required workers, wait for fan-in, and
report the recovered profile status before claiming diagnosis or fix design complete.

## Safety Boundary

Planning documents any needed source changes and honors user restrictions. Do not update Sentry status, modify Jira,
or enter remediation without
explicit approval. The remediation lifecycle executes only the approved implementation plan.

## Expected Handoff

The final handoff should report:

- requested, activated, and executed profile;
- profile status, required-worker activation, and fan-in status;
- verified repository and component scope;
- evidence-backed root cause and residual uncertainty;
- proposed source and regression-test changes;
- validation plan and unavailable or inconclusive checks;
- implementation-plan path and status; and
- next owner and smallest safe next action. The next action names the owner, file or system, required decision or
  action, and completion condition in plain language.
