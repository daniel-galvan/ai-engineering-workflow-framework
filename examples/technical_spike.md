---
title: Technical Spike Example
version: 0.5.39
status: Pilot
owner: Engineering
last_updated: 2026-12-14
depends_on:
  - ../playbooks/technical_spike.md
  - ../templates/technical_spike_run_prompt.md
  - ../templates/spike_report.md
  - ../contracts/workflow_execution.md
---

# Technical Spike Example

> Example of answering or reviewing one bounded technical question without turning research into feature delivery.

## Example Scenario

A Jira Spike asks whether an existing service boundary can satisfy a proposed privacy constraint. The run has one
question, a fixed evidence budget, named repositories and documents, and no authorization to change production source.

## Plugin Invocation

Start the Codex task from the main checkout root, using the monorepo root when the code is in a monorepo, and invoke the
installed plugin. Supply known code scope and any separate supporting artifacts; the launcher loads the canonical input
schema and provider definitions. Durable records belong in the resolved main checkout, while source operations use the
active equivalent worktree.

```text
Use $ai-engineering-workflows:run.
I explicitly request each worker's assigned model and reasoning effort from the Model Effort Policy.
Work item: <SPIKE-JIRA-ID-OR-URL>
Playbook: playbooks/technical_spike.md
Execution profile: standard
Lifecycle: planning
Primary code scope: <PROJECT-PATH-OR-UNKNOWN>
Supporting artifacts: <GUIDE-OR-LOG-OR-NONE>
Requested outcome: technical_answer
Spike objective: execute_spike
Primary question: <ONE-DECISION-RELEVANT-QUESTION>
Decision context: <FACTS-ASSUMPTIONS-OPEN-DECISIONS-RECOMMENDED-DEFAULTS>
Assessment criteria or control domains: <NONE-OR-SEMICOLON-SEPARATED-LIST-OF-CRITERIA>
Timebox or evidence budget: <BOUNDED-LIMIT>
Success criterion: <OBSERVABLE-ANSWER-CONDITION>
Review target: None
Comparison reference: <EXISTING-SPIKE-OR-NONE>
```

Use `review_spike` when an existing report or document is the object being assessed. Use `deep` only when the question
crosses repositories, ownership, persistence, security, privacy, or a public contract and needs independent evidence.
For `execute_spike`, establish the answer independently and compare an existing Spike only afterward.

## Expected Outcome

The work record and report are created at:

```text
<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/work_record.md
<execution-repository>/.thoughts/<WORK-ITEM-ID>/run/spike_report.md
```

The report records the question, decision context, any declared assessment criteria, measured budget status, direct
evidence with repository revision and file or artifact location, observable experiment seams, options, recommendation,
post-recommendation reference comparison, limitations, remaining unknowns, and exact disposition. It does not create
`implementation_plan.md`.

If implementation planning is next, start a separate Feature Delivery planning run and supply the accepted Spike report
as current-run supporting evidence.
