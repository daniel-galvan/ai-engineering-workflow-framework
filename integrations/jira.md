---
title: Jira Integration
version: 0.5.39
status: Pilot
provider_independent: true
owner: Engineering
last_updated: 2026-12-14
---

# Jira Integration

Jira supplies work-item context and issue-state evidence to provider-neutral
workflows. It is a source for what the work item requests and what Jira reports;
it is not proof of current repository or runtime behavior.

This document is the normative home for Jira-specific retrieval, evidence,
freshness, privacy, and write rules. Skills, roles, and playbooks consume the
normalized result and own workflow behavior; they must not restate Jira
retrieval policy.

## Source boundary

- Use the configured Jira connector for the narrowest operation that answers the
  current question.
- A stable issue key or URL is the preferred identity. Preserve the exact source
  system, project, issue key, and URL supplied by the user or resolved from Jira.
- Do not infer a project, issue type, field, component, label, transition, or
  repository from a key or from a similarly named issue.
- If the issue identity or project scope is ambiguous, record the ambiguity and
  continue only with bounded discovery that can resolve it. Do not broaden the
  search silently.
- Jira observations may be incomplete, stale, permission-limited, or changed
  during a run. Preserve those states instead of presenting them as complete
  context.

## Transient Read Recovery

Apply this policy to required read-only Jira connector operations, including the initial exact-issue probe and
worker evidence reads. After a completed `MCP_REQUEST_TIMEOUT`, explicit request timeout, connection reset, or
temporary service-unavailable response, allow at most two retries: wait 1 minute before the first retry and
3 minutes before the second retry. There are at most three calls total for the same read. Keep retries in the same
invocation; do not create a fresh run to reset this allowance.
For an exact-issue read only, after a completed transient failure or confirmed provider cancellation, one retry may use
one distinct configured connector for the same exact issue and requested fields, if that route supports them. It
counts toward the three-call limit and follows the same 1-minute and 3-minute retry schedule. Verify the returned issue
key; record the original route, reason, alternate route, and result. For all other retries, use the same connector,
operation, and arguments. Do not
switch routes for item-specific denial, not-found, invalid input, writes, or an unresolved in-flight request.
Stop retrying immediately on success or a non-transient failure. Do not automatically retry authentication failures,
`permission_denied`, `not_found`, invalid requests, or Jira writes. An ambiguous failure is not evidence of a
transient error.

Use a 60-second observation checkpoint for each required read. If it remains pending, report the wait and continue only
independent work. A wrapper or wait timeout does not prove provider cancellation; request cancellation only when the
provider supports it, and treat it as completed only after confirmed provider cancellation. If cancellation is
unavailable or unconfirmed, keep waiting on the existing handle. A pending call or an observation timeout is not a
completed connector failure. Never issue a duplicate request while that call is pending or its completion is unknown.
Use interruptible waits, honor cancellation and any existing deadline, and do not retry early if the required delay
cannot be honored.
Announce each failure and scheduled retry. Preserve the connector, operation, arguments, safe failure code, attempt
number, failure time, retry due time, and outcome in current-run evidence. Before initialization, keep this evidence
in the chat/tool trace without creating files; afterward use the existing authorized artifact root. Preserve accepted
evidence, completed work, run identity, and analytical correction counts. Connector retries do not consume an
analytical correction allowance.

Only a successful payload establishes access; scheduling or acknowledging a retry does not. After retry exhaustion,
use the existing source-access blocked receipt for the initial probe, or report the unavailable scope through the
worker's existing evidence/failure path. A failed parent cannot schedule its own retry: require a supported host
mechanism or an authorized live supervisor; otherwise report the next delay without promising automatic recovery.

## TechOps Issue Remediation Source-Access Gate

Before preparing a Jira-backed TechOps Issue Remediation run, read the exact supplied issue through an available
configured connector. The launcher performs this narrow check before repository analysis or input-manifest creation.
Use the direct Atlassian MCP connector first when available; Rovo is an app-backed alternative, not a mandatory route.
A resource or account lookup does not prove exact-issue access. On authentication failure or when no issue-read
operation exists, try at most one distinct configured Jira connector, never another operation on the failed route.
Apply [Transient Read Recovery](#transient-read-recovery) before treating a transient read failure as unavailable.
Preserve `not_found` and `permission_denied` as item-specific outcomes. If no route can read the exact issue, record the
attempted source and operation, a safe provider code (or `OPERATION_UNAVAILABLE`), and one access-restoration action
with this blocked source-access receipt:

```bash
python3 <framework-root>/scripts/source_access_receipt.py --source Jira --work-item <key> \
  --operation <attempted-operation> --provider-code <SAFE_ERROR_CODE> \
  --started-at <current-turn-RFC3339-start>
```

Exit status 2 with a JSON `status: blocked` receipt is expected; a parser error is not a receipt. Stop before
repository analysis, input-manifest creation, preparation, artifact-root or work-record creation, and worker
activation. Do not use historical issue data as a substitute. A successful issue read establishes only item access;
report-bearing comments and other evidence required by the TechOps playbook
must still be collected and reconciled after initialization.

## Feature Delivery Source-Access Gate

Before initializing a Jira-backed Feature Delivery run, read the exact supplied issue through an available configured
connector after the selected adapter's launch-readiness checks. Concrete connector preference, operations, launcher
sequencing, and blocked-receipt rendering belong to the provider adapter; for Codex, see its
[launcher rules](../providers/codex.md#launcher-and-package-preflight) and
[Jira read mapping](../providers/codex.md#jira-work-item-read-mapping).

Bind the successful connector and issue-read operation to the context worker. A resource lookup on one connector MUST
NOT authorize reads through another. On authentication failure or an absent issue-read operation, try at most one
distinct configured Jira connector, never another operation on the failed route. If neither route succeeds, stop before
initialization, preparation, input-manifest creation, or worker activation. Record the attempted source and operation,
safe failure code, and one access-restoration action. Create no artifact root or work record; this is not an assessment
disposition. `not_found` and `permission_denied` are item-specific outcomes, not connector-wide authentication failures.
A successful item read does not prove hierarchy, link, history, or asset access. For a required scope absent on the
selected connector, the worker may use one distinct alternative connector only after an exact-key read succeeds there;
it MUST record the route for each scope. Apply [Transient Read Recovery](#transient-read-recovery) to transient
read failures before declaring access unavailable; a failed route is not silently retried. Other playbooks retain
their own source-access rules; do not probe optional sources.

## Read path

When a source-access gate has already read the issue, the Coordinator passes the successful route, exact issue
identity, update time when available, and material safe facts already returned to the context worker. Include relevant
reported behavior, constraints, and acceptance criteria without dropping material details. Pass the safe values or a
safe current-run artifact reference, and identify missing or truncated fields. For a fresh run, use the input manifest
or typed assignment. For a continuation or recovery with a frozen manifest, leave it unchanged and pass current
observations in the typed assignment or assigned current-run evidence.

The worker reuses the observation when its identity, coverage, and freshness are sufficient. Otherwise, it reads the
missing or updated fields through the applicable authorized route and records any limitation. This does not establish
access to comments, attachments, hierarchy, or other scopes that the playbook requires separately.

Start with `item`: read the exact issue's summary, current description, acceptance criteria, status, type, and
explicit constraints. The selected playbook states what evidence its question requires. Add a scope only for that
requirement or a recorded unresolved question; do not request `hierarchy`, `selected_links`, and `history` together by
default. For any playbook, read the identified parent when accessible and check related-issue references for relevant
scope or dependencies. When a
related-work question could change the answer, search the parent's children using relevant terms or known links, and
read current details for plausible matches. Record filters and coverage: no matches in a filtered search does not
prove that the parent has no other children. Do not impose a fixed sibling count as proof of absence. Expand to the
complete paginated roster when the question or playbook requires complete collection coverage, or a targeted search
cannot reliably resolve a material question. Do not silently treat a partial or inaccessible search as complete.

| Tier | Escalation trigger | Minimum Jira evidence |
| --- | --- | --- |
| Required | Jira is the work-item source | Exact issue by key or URL; current scope, criteria, status, type, and constraints |
| Parent / hierarchy | Parent is identified, or the question concerns inherited context or cross-issue coverage | Read the identified parent; select further ancestors and direct children only as needed |
| Linked issues | A reference, dependency, precedent, or conflicting requirement could change the answer | Selected issue or document with a recorded selection reason |
| History | Current fields cannot resolve a reported symptom, prior decision, or status/delivery conflict | Relevant comments or change history for selected issues |
| Attachments / remote links | Supplied or referenced assets, unresolved evidence, or a playbook asset gate requires them | Attachment/remote-link inventory and selected contents for in-scope issues |
| Write metadata | An explicitly approved external write is being prepared | Live project, issue-type, field, allowed-value, and transition metadata |

Record the question, selected scopes and issues, and stop condition in the normalized request's `selection_reason` and
context artifact. Reuse the successful exact-issue read; expand only the missing fields or collections. When the
question is answered, stop retrieval. Record unselected scopes as `not requested` in selection notes or limitations,
not as a result state, `empty`, or `unavailable`;
`complete` applies to the requested scope and does not imply all related work or assets were reviewed.

When collection coverage is required, page through the complete direct-child inventory for the supplied Epic or
selected parent, or the selected link/attachment collection. Inventory every member of that collection regardless of
type or status. A bounded summary roster may precede per-issue expansion: mark unopened records
`not selected; summary-only` with a reason, not as proven non-material. Fully read issues whose requirements,
dependencies, prior fixes, or assets could change the answer. A Done status alone does not establish relevance or
absence of output. Do not scan an entire project or recursively traverse unrelated links.

Empty collections require a successful query; failed, truncated, or unpaged collections are `partial` or `unavailable`.
Before downstream analysis or fan-in, reconcile coverage for the selected scopes in the context artifact and return
one correction to the owning worker for omissions. Missing indispensable evidence limits readiness; an unselected
optional scope does not block a bounded conclusion. Prior issues remain context, not inherited current-run requirements.

## Adapter Contract

The Jira adapter conforms to the shared
[Work-Item Read Contract](../contracts/workflow_execution.md#work-item-read-contract).
It maps Jira-specific reads to the shared scopes without exposing Jira API
shapes or provider-specific operation names:

| Shared scope | Jira-specific read |
| --- | --- |
| `item` | Direct issue read by exact key or URL. |
| `hierarchy` | Selected parent/ancestors; complete direct-child inventory only when collection coverage is required. |
| `selected_links` | Selected linked issues, pull requests, documents, or remote links relevant to the question. |
| `history` | Selected comments, change history, delivery records, or attachment inventory for in-scope issues; record which reads are required. |
| `write_metadata` | Live project, issue-type, field, allowed-value, and transition metadata before an approved write. |

The canonical offline fixture shape is
[`tests/fixtures/jira_adapter_contract.json`](../tests/fixtures/jira_adapter_contract.json).
It is tracked in this repository, bundled with the plugin, and validated by `python3 scripts/validate_library.py`;
it is not generated or downloaded during a run. It contains synthetic issue data, not live Jira evidence.

## Attachment and Asset Inventory

Inventory attachments on the supplied item and every issue selected under the applicable retrieval gate when the
playbook requires an asset inventory or an asset could answer the question. Inventory remote links separately when
selected; empty `issuelinks` or attachment fields do not prove an empty remote-link collection. Preserve owner issue,
source locator, retrieval method, availability, redaction, and review/disposition state for every discovered asset.
Issue descriptions and selected comments may contain relevant links outside the remote-link collection; select those
needed to answer the question and record optional links as not selected with a reason. Do not recursively follow
incidental links or make optional links required assets.
Review material assets' actual contents before using them as evidence: render or visually inspect images and video;
read logs and documents. Other discovered assets may remain `not selected` with a reason unless the playbook requires
complete review. An unread filename or count is not consumed evidence.

For a selected collection, preserve inaccessible, redacted, unsupported, or irrelevant assets explicitly. A missing
material asset remains `partial` or `unavailable` with its effect on the answer; never describe it as reviewed.
Reconcile selected issue and asset inventories before downstream analysis or fan-in. An omitted collection is not an
empty result. If `history` was selected for comments or changelog alone, preserve the normalized `assets` list and
state that attachment inventory was `not requested`; an empty list then makes no claim that Jira has no attachments.

For Feature Delivery, `feature-context` additionally produces the plan-level `asset_manifest.json` gate.
The normalized result must preserve each attachment's stable name/locator, type, availability, redaction state, and
retrieval limitation. A valid empty attachment collection is recorded as `empty`; an omitted attachment field is not an
empty result. If the connector cannot enumerate or retrieve the collection, record `unavailable`, `partial`, or
`permission_denied` with the attempted operation and keep planning at `awaiting_input` when the missing material could
change scope, acceptance, or the implementation boundary.

The Feature Delivery `asset_manifest.json` is the review-level companion to the normalized Jira read. It must include
the Jira attachment source even when the collection is empty, that source's `remote_link_inventory`, a source and asset
row for every remote link discovered within the selected issue scope, plus every explicitly supplied file, folder, or
URL source. It is not valid to cite the issue description, an attachment count, or a filename as proof that an image or
document was reviewed.

## Context recovery order

When the issue is thin or incomplete, recover context in this order:

1. The issue itself for task-specific scope, acceptance criteria, and constraints.
2. The immediate parent for the immediate business outcome.
3. Ancestors for broader goals, boundaries, and sequencing.
4. Selected siblings for dependencies, shared interfaces, precedents, or rollout
   order.
5. Linked documents, pull requests, releases, and prior decisions.
6. Current repository and runtime evidence for what exists and is feasible today.

Parent, ancestor, and sibling material is context, not automatically inherited
requirements. Explicit requirements on the issue remain authoritative for that
issue. Preserve conflicts and resolve them through current evidence or an
explicit user decision.

## Evidence normalization

Record Jira observations in the framework's evidence chain and Input Register.
Each material observation must preserve:

- source system and exact issue key or URL;
- project and issue type when observed;
- source location, such as field, comment, attachment, link, or hierarchy edge;
- the observed value without interpretation;
- the issue's update timestamp or version when available;
- retrieval timestamp and query or selection scope;
- the worker that collected it;
- authority classification, such as direct requirement, reported symptom,
  supporting context, hypothesis, conflict, or unavailable;
- redaction status and any limitation on using the value; and
- evidence status: `verified`, `inferred`, `contradicted`, or `unknown`.

Keep issue text, comments, attachments, and linked records distinguishable. Do
not collapse a comment's opinion into an issue requirement or a Jira status into
an engineering outcome. Preserve stable source identifiers when evidence moves
between workers, artifacts, claims, and the work record.

## Retrieval result states

Use the shared retrieval states from the
[Work-Item Read Contract](../contracts/workflow_execution.md#work-item-read-contract).
For Jira, `empty` means a valid collection read returned no records, while
`not_found` means the exact issue identity was absent. A permission failure on
an optional supporting source need not block all planning, but its scope and
effect must remain visible in the work record.

## Freshness and reconciliation

- Include `retrieved_at` for every live Jira observation and preserve Jira's
  `updated` timestamp or version when available.
- If an issue changes while a run is active, retain the earlier observation,
  collect the current observation, and record the conflict or reconciliation.
- Re-read the exact issue and relevant metadata immediately before an external
  Jira write. A prior issue read or cached field map is not sufficient by itself.
- Treat cached data as a timestamped supporting observation, never as freshly
  verified data. Refresh when the issue identity, scope, relevant field, or
  writable metadata is unknown, changed, contradictory, or outside the configured
  safety window.
- Reconcile Jira identifiers, status, severity, component, repository, revision,
  and timestamps with repository, runtime, scanner, or Sentry evidence when the
  conclusion depends on them.

## Write boundary

- Planning is read-only: do not create, edit, transition, assign, comment on, or
  otherwise mutate Jira state.
- A Jira draft or write must be represented as an approved framework action with
  an explicit scope and applicable gate. This integration does not grant write
  authority.
- Before creating or editing an issue, verify the exact project, issue type,
  writable fields, allowed values, component or ownership mapping, and transition
  against live Jira metadata.
- Present the final proposed payload before a write unless the user supplied and
  confirmed the complete payload. Record omitted or unresolved fields explicitly.
- A repository change, Sentry resolution, scanner result, or deployment does not
  imply a Jira status, assignment, comment, or transition. Treat each external
  Jira mutation as a separate approved action.

## Privacy and sharing

- Redact credentials, tokens, secrets, personal data, customer payloads, and
  unrelated issue content before copying Jira evidence into artifacts, chat,
  tickets, or documents.
- Preserve the source reference and enough field path or shape to make the
  observation reviewable without copying unnecessary sensitive content.
- Record when an attachment, comment, or field was unavailable or redacted;
  absence of visible content is not evidence that the source was empty.

## Playbook use

- Technical Spike starts with its exact ticket and expands only to evidence needed for the bounded question or review.
- Feature Delivery declares its related-work and asset needs in the playbook. Its asset
  review gate is not passed until the attachment collection and all declared supporting asset sources are explicitly
  accounted for.
- TechOps Issue Remediation requires the issue and report-bearing comments; other scopes answer named diagnosis gaps.
- Vulnerability Investigation may use it for `VULN-*` work-item context and
  related tickets; scanner or advisory evidence remains usable when Jira is not
  configured or is only an optional supporting source.

The selected playbook owns worker order, claims, approvals, fan-in, and durable
artifacts. This integration only defines how Jira evidence is scoped, retrieved,
normalized, refreshed, and separated from external writes.
