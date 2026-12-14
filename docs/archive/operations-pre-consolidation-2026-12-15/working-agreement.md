# CIX working agreement

Version 1, 2026-10-05. Owner: Matthew Aldous. Operational custodian: service
manager. Applies to every CIX agent, Dot role and human contributor.

## Organization and source of truth

Use one CIX product team in the existing paid Linear workspace. Projects describe
outcomes, milestones describe exit criteria, issues describe bounded work, and
labels describe type/component/risk. Agent roles do not require separate teams.
Split teams only when enduring access, workflow or ownership boundaries justify
it. Never create fictitious people or claim a personal Dot is a shared enterprise
service account. A future organizational ChatGPT service identity is a separate
access/governance decision.

Linear is the mandatory communication and historical documentation platform.
Its issue thread records decisions, ownership, dependencies, handovers, evidence,
feedback, review and acceptance. Project documents hold the current charter,
architecture index, working agreement, risk register and runbooks. Status updates
retain dated delivery reports. Repository specifications and executed receipts
remain technical truth; Linear links them and records their acceptance. A chat
answer alone never completes a deliverable. Never paste secrets or unnecessary
customer personal information into either platform.

## Responsibilities and admission

Service manager: prioritization, triage, dispatch, conflict/lease registry,
dependency reconciliation, reporting and stop controls. Engineering: bounded
implementation and exact evidence. Independent QA/release: acceptance verification
and release gates. Support/admin: intake, documented replies, moderation, settings
reviews and recovery. The same human may be accountable for all roles; executor
and reviewer agents must be distinct for an issue. Agent review is not a GitHub
human approval and must never be represented as one.

Default concurrency: at most two implementers and one reviewer. Root engineering
alone schedules heavy work within aggregate 4 physical cores, 12,000,000,000 bytes
RAM, 4,000,000,000 bytes temporary storage, no swap. Existing occupied storage counts.
One issue has one active executor lease and explicit owned paths/interfaces.
No overlapping writer leases; shared interfaces require an assigned integrator.
Linear records issue, executor thread, reviewer, checkout, branch, HEAD, paths,
lease start/expiry and resource reservation. Check live tasks before replacing an
expired lease. Ambiguous state stops admission rather than spawning duplicates.

Ready requires approved scope, concrete outcome and acceptance criteria, source
requirement IDs, one executor, independent reviewer, owned paths/interfaces,
dependencies, budget and evidence destination. Approval already present in the
user's scope is sufficient; do not repeatedly ask for permission. The service
manager chooses the highest-impact unblocked item, respecting risk/dependencies.
Any new commitment, paid purchase or held publication remains an owner decision.

## Workflow and mandatory updates

Triage: untrusted/new requests and duplicates. Backlog: agreed scope awaiting
refinement. Ready: dispatchable contract. In Progress: accepted executor lease.
Blocked: reason, dependency owner and next check recorded; no active writer lease.
Review: exact source/evidence and residual limitations available. Done: acceptance
criteria independently verified and all source mappings/current docs reconciled.
Canceled and Duplicate preserve reason and superseding issue; never delete history.

Before work: read issue, relevant project documents and dependencies; post a
claim/handover comment with ownership and resource reservation. During work:
record material decisions, scope changes, blockers and results promptly, and at
least at each work-session checkpoint. Before handover/end: post changed files,
revision, commands and results, failures/unrun checks, artifacts, remaining scope,
risks, child tasks/jobs and the next named owner/action. Update state/dependencies.
Before Done: reviewer records acceptance/rejection, exact evidence and residual
limits; executor cannot self-certify. Update affected documents and linked source
ledger before completion. Date every status/decision and use durable URLs/IDs.

Decision record: context, options, chosen result, rationale, approver/authority,
affected requirements, consequences and supersedes link. Preserve rejected and
superseded decisions. Reports distinguish source written, compiled, executed,
independently accepted and published; these are different facts.

## Planning, reports and feedback

Use two initial projects: Next release and Managed service rollout. Milestones
have measurable exit criteria, not invented deadlines. Link native blocking
relations only for true dependencies; validate the graph is acyclic. Construction
and final validation are separate issues so integration dependencies do not form
cycles. Map every source requirement with a stable source ID and preserve its full
contract. Do not silently defer approved scope or advance acceptance on import.

Maintain views for critical path, external decisions, security, customer feedback,
admin/operations and review. Weekly cycles contain only realistically dispatchable
work; blocked/publication-held requirements stay outside committed capacity.
Use customer requests/SLAs/releases/initiatives when available and applicable;
record tier restrictions and an explicit equivalent practice. Never enable every
automation merely because it exists: one dispatcher and one source of truth.

Daily 09:00 Australia/Melbourne: project health update with delivered evidence,
next critical actions, blocked age, risks, support/security status, control drift,
backup result, resource/usage limits and owner decisions. Weekly Monday 09:30:
priority/cycle review, trend metrics, dependency/access/integration audit and
retrospective actions. Monthly: restore/recovery exercise and full control review.
Significant incidents get immediate issue/update; otherwise quiet no-op polling.
Every report links underlying issues and evidence. Correct errors with a dated
amendment, preserving history. Report freshness and broken evidence links are
themselves monitored work, never optional housekeeping.

Public feedback links to private delivery records only through sanitized outbound
summaries. Do not sync private comments or internal security details publicly.
Routine acknowledgements/documented troubleshooting may be sent autonomously;
promise dates, refunds, legal/security disclosure and account access need owner
judgment. Clear spam may be reversibly hidden; ambiguous abuse and broad bans go
to owner review. Keep moderation reason/evidence and restore route.

## Reconciliation and stop

Before unattended dispatch, all existing agents acknowledge this agreement in a
Linear comment with role, owned scope and any conflict. Resolve disagreements in
the issue history; the service manager publishes the accepted version. A written
agreement is not evidence of agent adoption until acknowledgements are recorded.

Pause Dot, stop new dispatch, checkpoint/stop child tasks, disable schedules and
unsubscribe events separately. Pausing Dot alone is insufficient. Preserve queued
event IDs and cursors. Auth errors, quota/cost limit, repeated tool failure, stale
ownership or missing Linear access stop writes and produce one tracked incident.
Resume only after readback/reconciliation, never by blindly retrying mutations.
