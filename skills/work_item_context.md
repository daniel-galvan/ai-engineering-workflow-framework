---
title: Work-Item Context
version: 0.5.39
status: Pilot
category: Context
provider_independent: true
owner: Engineering
last_updated: 2026-12-14
---

# Work-Item Context

> Recover the authoritative request, acceptance criteria, constraints, and related work before analysis begins.

## Inputs

* Work-item identifier or supplied request
* Existing work record, if present
* Linked tickets, documents, and prior decisions
* Source-specific integration context, when configured

## Produces

* Objective and scope
* Acceptance criteria
* Constraints and non-goals
* Related work and prior context
* Context-source map and conflicts
* A coverage inventory for selected related-work and asset scopes, with issue identity, relationship, relevance,
  read state, and selected attachments' owner and review result; unselected scopes remain explicit
* Unknowns requiring validation
* A normalized `work_item_read` request/result pair conforming to the shared
  [Work-Item Read Contract](../contracts/workflow_execution.md#work-item-read-contract)
* A complete current-run `asset_manifest.json` for Jira attachments, remote links, and every explicitly supplied file,
  folder, or URL source when used by Feature Delivery

## Source-Specific Recovery

Apply the configured integration when source-specific retrieval is needed. For Jira-sourced work items, use the
[Jira Integration](../integrations/jira.md).

This skill owns normalized context outputs and context sufficiency; the integration owns source-specific retrieval,
freshness, evidence states, and write rules. Preserve the normalized request/result pair in the context artifact before
downstream workers consume it.

Read the parent when identified and accessible, and check related-work references for overlap or dependencies before
assigning scope. Search and read plausible matches when the answer could change; record the search scope and
limitations. Follow the shared contract for complete inventories, user decisions, and the validity of reused or
recovered results.

For Jira, record the playbook's evidence question, selected scopes, selection reasons, and stop condition. Start with
the exact issue; expand according to the integration only when the question or a playbook gate requires it. Preserve
coverage for selected scopes in the context artifact. A complete primary issue read does not make an unqueried child,
attachment, or remote-link collection empty. If material context cannot be read, state which conclusion is limited
and classify the context as partial; an unselected optional scope does not prevent bounded context sufficiency.

## Context Sufficiency

Classify the recovered context as one of:

* `sufficient_for_planning`: outcome, affected surface, and observable acceptance conditions are supported;
* `partially_recovered`: investigation may continue, but important acceptance criteria or constraints remain unknown; or
* `clarification_required`: the minimum implementable outcome, affected surface, or acceptance condition cannot be
  established.

For `clarification_required`, preserve the recovered evidence and ask focused questions. Before escalating, use bounded
repository, contract, test, and related-work discovery when it can reduce the uncertainty; record feasible options,
recommendation, and the smallest decision needed. Do not create an implementation plan or invent requirements.

For Feature Delivery, context is not sufficient until attachment, remote-link, and supplied-asset inventory is complete.
Review each available image or visual asset directly. Classify every asset as material or non-material. Record its
observation, disposition, and downstream consumer. Missing or inaccessible assets remain explicit unknowns; they are
not silently treated as empty.

References classified as `engineering guidance` remain registered and deferred until an assigned code, test, build,
infrastructure or repository question needs relevant sections. Issue-only recovery does not require reading them.
Record deferral honestly; do not classify product requirements or acceptance evidence as engineering guidance.

## Completion Criteria

The work can be described without relying on memory or unstated assumptions, or its remaining clarification questions
are explicit.

## Safety

Do not treat a ticket, dashboard, or prior record as proof of current repository behavior. Reconcile it with current
evidence.
