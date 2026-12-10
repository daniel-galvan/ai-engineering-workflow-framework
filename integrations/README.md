# Integrations

Integrations define how external systems provide work-item context and runtime evidence to provider-neutral workflows.
They own source identity, required retrieval scope, freshness, privacy, and write boundaries. Concrete connector
selection, launcher sequencing, and tool names belong to the selected [provider adapter](../providers/README.md).
The [execution contract](../contracts/workflow_execution.md) defines normalized inputs, outcomes, and workflow gates.

They do not replace playbooks, roles, skills, or the shared workflow contract. External writes require explicit
authorization and a recorded approval.

Current integrations:

* [Jira](jira.md)
* [Sentry](sentry.md)

## Linked Grafana Evidence

Check each distinct linked Grafana resource in current work-item evidence. Match the parsed hostname for
`grafana.land`, its subdomains, and self-hosted URLs with an exact `grafana` DNS label. Also use organization aliases
explicitly identified as Grafana by the selected source or configured connector. Check only links in the prompt and in
Jira, Sentry, comments, or supporting evidence already selected by the playbook. Skip the check when no link matches.
Preserve the linked panel, variables, query, and time range when relevant. A readable dashboard or query result proves
access. An empty result can still leave the incident unexplained. Treat a login redirect, an app shell without the
linked data, or a data-source permission error as an access failure. Preserve the locator and provenance with a safe
evidence reference or the reason it is unavailable.
Exclude secrets and unnecessary personal data.

Ask for restored authorized access or a redacted export of the exact view or incident window when the evidence is
needed. Stop before initialization if the run cannot proceed without that evidence and no usable equivalent is
already supplied. Otherwise continue with the recorded limitation. If a link is discovered after initialization,
record its access result in the current evidence and work record. Pause dependent analysis if the missing evidence
could change the diagnosis, scope, or safe fix and no equivalent is available.
