# Normalized Sentry Evidence Contract

Write one current-run evidence artifact at the assigned `normalized_evidence.md` path. Preserve exact field names,
field-local coordinates, repository paths, source references, and material uncertainty. Do not include historical-run or
memory evidence unless the user explicitly supplied it for this run.

Use these sections:

1. `# Normalized Evidence`
2. `## Run Scope` — work item, evidence-source classification, declared repositories, and query limits used. When
   no stable Sentry issue identifier was supplied, state `Sentry issue: not supplied` and
   `Sentry identity: unresolved (no stable Sentry issue identifier supplied)`. A work-item key is not treated as a
   Sentry issue identifier.
3. `## Source Register` — stable evidence IDs, exact source or path, observation, authority, and verification status.
   Retain each input's `Observed releases` with its Input ID on the same line. Compare named source releases for the
   inspected paths; separate the Sentry event from supplied-log occurrences and distinguish client revision identity
   from receiver deployment mapping. Preserve the selected event ID, UTC time, and material safe correlation, trace,
   resource, operation, workflow, and participant identifiers when present, with their source. Use the supplied
   occurrence's UTC times and safe identifiers for correlation without assuming it is the same event. Preserve observed
   issue status, occurrence count, assignee, and relevant related-issue leads when available from the source gate.
   Surface Grafana links in selected evidence to the Coordinator with their source and access status.
4. `## Confirmed Facts` — facts with evidence references; do not mix hypotheses into this section.
5. `## Best Current Hypotheses` — each hypothesis, supporting and contradicting evidence, confidence, and limits.
6. `## Topology` — emitter, comparison owner, baseline producer, deployed route owner, candidate divergence owner, and
   confirmed defect owner. Use `Not established` where the current run does not establish a role. For each known entry
   point needed to reproduce the occurrence or verify affected behavior, record how to invoke it, the environment or
   revision, prerequisite state, material data, attributes, payload fields and parameters, and the observed and expected
   behavior. Cite evidence and use sanitized values, a fixture, or a safe reference for the inputs.
7. `## Uncertainty and Checks Remaining` — unresolved items, including missing reproduction inputs or access, and the
   smallest check that could change the disposition.
8. `# Contract Delta` — the exact table below.

When the selected event has a correlation ID or trace ID, search authorized Grafana Loki logs for the relevant known
services in a short window around the event before requesting more evidence. Extend the window only as needed
to check the subsequent outcome. Reuse the assigned preflight observation without repeating a complete query or an
unchanged failed route. If the preflight was skipped, check logs once the scope is known. Further bounded queries may
fill incomplete coverage or use restored access. Use a configured Grafana connector first; use targeted tool discovery
as needed, reusing known tool details and avoiding repeated unchanged lookups when their results are available. If the
connector cannot read the needed logs, try an authorized browser route when it can answer the same question, following
the provider's browser-access policy.
Stay within relevant known services and identifiers; do not invent identifiers or exceed the existing Sentry query
limits. If no identifier, relevant service, or authorized log route is available, record any material limitation.

In the existing sections, preserve the following with safe identifiers and evidence references:

1. The request sequence: what failed first, what retried, and what happened afterward. Record the services, time
   window, identifier, source, result, and limits of each search, including empty, failed, or inaccessible searches.
   An empty result does not prove the request or event did not occur.
2. Related errors identified by Sentry or the logs in the same request or trace: compare available timestamps, resource
   IDs, and call paths, including their order relative to retries or follow-on failures. Keep causal links as hypotheses
   until supported; a shared trace alone does not establish causation.
3. The parent operation's observed outcome after a dependency failure: failed, retried, continued, reported success, or
   unknown. Keep queued, delivered, and archived distinct, and do not infer a later state from an earlier one.

If the matching trace could distinguish a material cause, inspect it with the correct Sentry or application trace ID.
Sentry and application traces can have different IDs and sources: an empty Sentry trace does not establish that the
application trace is empty or unavailable. For each application trace ID retained in the evidence, record one line:
`- Application trace <ID> | inspected | <source, result and limits>`, `unavailable` with the reason, or `not_needed`
with the reason it cannot change the investigation. Do not search an irrelevant trace merely to fill this line. On
recovery, reuse a still-valid recorded observation to populate it; do not repeat an unchanged completed query.
Use the configured connector first and an authorized browser route only if needed. On the first read, summarize spans,
counts, timing, statuses, coverage and limits in memory; avoid printing the entire trace or repeating an unchanged query
when its result is available. When retries use different correlation IDs, use an already known resource ID in a short
relevant-service query if it can establish nearby attempts or the durable outcome. An issue-level `same_trace` relation
is a lead, not proof of the same request or cause.

When coordination context could change the recommendation, search available related-work or discussion sources
read-only for the exact issue, alert, or known resource before asking for additional evidence. An assignee or related
issue is a lead, not proof that a discussion exists. Record the result and limits, or why the check was not useful or
available, and separate reported claims from verified observations. Empty or inaccessible optional sources do not block
the run.

If a material question remains, inspect the supplied repository and use relevant authorized read-only sources, such as
database records or execution history, when a targeted check is feasible. Record the check and result or the specific
reason it cannot be performed. If evidence remains unavailable, identify the smallest useful code path, identifier,
access, or data needed and how to obtain it when known. Do not assume a separate service owner must be asked. Do not
perform a broad search when no correlation or trace ID exists.

```markdown
| Boundary | Representation | Field identity / coordinate space | Evidence refs |
| --- | --- | --- | --- |
| Baseline | ... | ... | ... |
| Outbound | ... | ... | ... |
| Destination input | ... | ... | ... |
| Return | ... | ... | ... |
| Semantic input equivalence | equivalent, not_equivalent, or not_established | ... | ... |
```

The worker must validate the completed artifact with the assigned packaged validator before returning. Reading the
validator implementation or regression fixtures is not part of the evidence assignment.
