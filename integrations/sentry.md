---

title: Sentry Integration
version: 0.5.39
status: Pilot
provider: mcp
owner: Engineering
last_updated: 2026-12-14
---

# Sentry Integration

Sentry supplies production failure evidence to the Sentry Issue Remediation Playbook through MCP.

## Acquisition Ownership

Before Evidence Topology activation, the Coordinator performs the required Sentry source-access gate and applicable
Grafana access checks. Evidence Topology owns subsequent raw Sentry acquisition and initial repository topology. The
Coordinator MUST NOT perform diagnosis or duplicate the worker's Sentry queries; pass the observations to the worker.

## Source-Access Gate

An explicit Sentry issue ID or URL makes live issue and latest-event access a prerequisite for `live_sentry` and
`mixed` runs. Before input-manifest creation, preparation, repository analysis, or worker activation, verify that a
configured route can read the exact issue and its latest event. Tool availability, organization visibility, and logs
containing emitted event IDs do not establish access or association with that issue.

Use at most one tool-discovery call. Try a configured direct MCP route first; after failure, at most one distinct
configured route may read the same records. Limit each read to 30 seconds and the complete gate to 90 seconds.
Missing operations, authentication failures, permission denial, missing records, or an exhausted access deadline stop
this invocation with `required_source_unavailable`. Preserve the attempted operation and safe provider error code;
do not retry an unchanged failed route, search unrelated issues/projects, or request credentials. The provider emits
its small source-access receipt with zero worker activation attempts and no artifact root or work record.

Supplied CloudWatch logs or other artifacts do not waive required live access. Do not silently downgrade `live_sentry`
or `mixed` to `supplied_occurrence`. An offline investigation requires the user's explicit selection of that scope;
record it without claiming the supplied data belongs to the inaccessible issue. A request containing only a supplied
occurrence and no live issue identity remains supported without Sentry access.

If required live access becomes unavailable after activation, stop further analysis and downstream worker activation,
report the access blocker, and close already-started workers. Preserve observations already collected; do not continue
Fix Design or source changes while waiting for access. Pass the selected route and safe gate observations to Evidence
Topology for reuse. Include the selected event ID, timestamp, release, trace or correlation IDs, and material resource,
operation, workflow, or participant identifiers present in its structured context or tags. Pass the safe values or a
safe current-run artifact containing them; a trace-only summary is not enough. Mark material fields not present or
unavailable, and omit secrets and unnecessary personal data.
Also pass the issue title, status, occurrence count, assignee, and material related-issue identities or relationship
labels when returned. These are reported context and leads, not proof that the assignee owns the next action or that
related errors caused the selected event. Do not repeat a query merely to obtain fields already observed.

If a material detail is missing from the handoff, first obtain it from the Coordinator's existing observation when
available. Otherwise, Evidence Topology may read the exact selected event as the justified follow-up within the existing
Sentry query and time limits, or record the limitation. On recovery, check that reused observations belong to the
selected occurrence and retain its needed details. Keep a frozen input manifest unchanged, and record any new
observations in current-run evidence. Do not silently substitute a newer event for the selected occurrence.

## Conditional Correlated Loki Preflight

After any required Sentry source-access gate and before preparation or worker activation, check correlated logs when
the latest event or an already-read supplied occurrence provides a correlation ID or trace ID and timestamp, and the
relevant service, Loki data source, and selective service query can be determined unambiguously from current evidence
or an existing configuration. Do not search other services, guess the data source or labels, or invent an identifier.
If the scope is not known, record that the check was skipped; Evidence Topology checks later when it has enough context.

Use the configured Grafana connector first. Use targeted tool discovery as needed, reusing known tool details and
avoiding repeated unchanged lookups when their results are available. Allow one short-window, bounded-result Loki
query in this preflight. Include the event's correlation or trace ID in the query and stop it after 30 seconds. If the
connector cannot read the needed logs, try an authorized browser route when it can answer the same question, following
the provider's browser-access policy. Do not repeat an unchanged failed route. Linked Grafana evidence still follows its
[shared access check](README.md#linked-grafana-evidence).

Record the service, source, safe identifier, time window, query coverage, access result, and any limit or failure. A
successful empty result proves the query was accepted for that scope, not that the request did not occur. A truncated
result does not establish a complete sequence. Report an access failure promptly and continue with the limitation
unless the missing logs are independently established as indispensable to the current safe decision; in that case,
use the existing unavailable-evidence handling. Do not make optional log access a blanket Sentry prerequisite.

For a fresh run, register the preflight observation or skip reason in the input manifest before preparation. When
continuation or recovery reuses a frozen manifest, leave it unchanged and record the current observation in current-run
evidence instead. Pass the observation and safe values to Evidence Topology when it is activated. The worker reuses the
result without repeating the same complete query or an unchanged failed route. It may run further bounded queries when
coverage is incomplete or access has changed, and checks logs later if the preflight was skipped.

## Read operations

Use the narrowest operation that answers the current question:

Direct issue resolution requires a stable issue ID or URL plus the Sentry organization slug. A work-item key (for
example, a Jira-style `HEARSAYLABS-PYTHON3-J3V`) is not sufficient by itself. When the organization identity is absent,
do not send an issue request with an empty `organizationSlug`. If a live issue identity was explicitly requested,
stop at the source-access gate until the required identity is available. Use a supplied occurrence without live access
only when no live identity was requested or the user explicitly selected an offline investigation.

| Need | MCP capability |
| --- | --- |
| Issue details | `get_sentry_resource` with `resourceType: issue` |
| Representative event | `get_sentry_resource` with `resourceType: event` |
| Search grouped issues | `search_issues` |
| Search event history or counts | `search_events` |
| Optional root-cause assistance | `analyze_issue_with_seer` |

Seer is optional. Use it when the user requests it or repository evidence is insufficient to establish a root cause.
Treat its result as a hypothesis until validated against the repository and tests.

## Write operations

`update_issue` may resolve, reopen, ignore, or assign a Sentry issue. It is not part of automatic diagnosis or
implementation. Use it only after the code fix, validation, rollout decision, and human approval are complete.

## Evidence rules

Record issue and event URLs, timestamps, environments, releases, culprits, stack context, tags, breadcrumbs, and
occurrence history as evidence. Redact PII and secrets. Do not treat a Sentry stack trace as proof of current source
behavior until it is reconciled with the matching repository revision.

The event-emitting repository, suspected fault repository, and downstream or return-path repository may differ. Preserve
those roles separately in the work record instead of collapsing them into a single `repository` field.

## Boundaries

* MCP is the source for Sentry observations, not repository behavior.
* Sentry data may be incomplete, sampled, delayed, or release-mismatched.
* No Sentry status change is implied by a code change.
* Failed, unavailable, or permission-denied MCP calls are recorded as blockers.
