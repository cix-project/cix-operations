---
name: cix-route-health
description: Diagnose CIX task and message delivery, environment access, and stalled turns using bounded supported probes and retained receipts; prepare a precise recovery handoff.
---

# CIX route health

Produce a timestamped route matrix and the smallest executable next action. Start with available tools, caller environment/host, exact target IDs, and recent receipts. Linear is TASK HANDOFF ONLY: save substantive scope, findings and artifacts in the matching task; never use issue comments as chat transport.

## Cheap triage

1. Define the requested path (task creation/handoff, message delivery, reply/callback, connector/API, or local execution). Discover supported tools before assuming browser, desktop, shell, MCP or API access. For UI recovery, inspect the enabled surface inventory first; immediately report absent native controls. Pause if a human is manipulating the same screen.
2. Resolve the exact canonical ID and returned host through `list_threads` or `read_thread`; prefer known exact IDs over broad listings. Use the returned host, never sidebar identity keys or titles alone. Read [known-cases.md](references/known-cases.md) only for CIX canonical identities and retained incident evidence. Refresh mutable identities/status at use time.
3. Reuse recent scoped receipts, distinguishing their observer/caller host and observation time. One bounded read per target is normally enough; batch independent reads. Limit scope to requested targets, cache results within this run and stop when the discrepancy is localized. No N-squared pings, ACK campaigns, duplicate sends, service or repeated schedule.
4. Record each stage independently: **resolved**, **admitted**, **consumed**, **executed**, **replied**, **acknowledged**. Use `passed`, `failed`, `unknown`, or `not_applicable`, with receipt and timestamp. Admission is a provider acceptance/turn-ID receipt; consumption requires recipient-visible exact input; execution requires actual progress/tool/result evidence; reply requires recipient output; acknowledgment requires destination receipt. Empty `inProgress` proves none of consumption/execution. Idle is not a safe ownership release. Evidence from different directions does not establish bidirectional health.
5. Classify the first evidenced blocker using the table below; leave unprobed dimensions unknown. No inference that silence means authentication failure, model exhaustion, disconnection or safe STOP.
6. Use [report.md](references/report.md) for the deterministic report. Optionally run `python3 scripts/check_report.py report.json` to reject missing fields and unsupported success claims; it performs no network or mutations.

| Dimension | Cheapest useful evidence | Next step if blocked |
|---|---|---|
| Address/host routing | Exact ID, returned host, prior send receipt, native read | `NOT_FOUND` with a successful read is a send/read route mismatch; retain receipt, stop that route, use an already verified authorized relay or hand off |
| Task versus message | Existing task ID/creation receipt versus message/turn ID and exact input | Do not create replacement tasks to repair messaging; resolve the failing stage |
| Environment/connectivity | Supported caller binding, workspace/cwd, unavailable-host result, one harmless service read | Report exact inaccessible host/endpoint; do not change binding or migrate sessions |
| Tools/MCP/API | Callable tool metadata plus one relevant harmless read | Tool absent differs from callable-but-failed, MCP transport failure, API refusal or schema error |
| Authorization/approval | Exact denial and authorized scope | Approval rejection/403/policy denial is not login failure; obey denial, report required authorized next action without bypass |
| Login | Explicit connect/reconnect, expired session or 401 receipt | Stop dependent probes; ask for the supported login/reconnect flow; never inspect credentials |
| Capacity/model | Explicit rate-limit/usage/model-unavailable receipt or supported usage read | Record exact window/reset or unsupported model; a verified elapsed reset can justify one authorized retry after checking admission; avoid speculative retries, process kills or concurrency changes |
| Stalled turn | Exact turn ID/start time, status/error/items at two retained observation times | Cause remains unknown without further evidence; compare actual progress and ownership; request finite supported recovery only for the verified authorized turn |

## Finite recovery

Diagnosis does not authorize recovery. If the user explicitly permits Stop/resume, verify exact session, turn and input scope; preserve history, queued messages, current atomic work and unrelated claims. Use only an exposed Stop/interrupt action. Record the action receipt and separate terminal readback, then resume the SAME session only within the authorized scope and verify its resulting reply. If controls or turn input are unavailable, state that blocker and hand off to the human; do not guess UI controls or count navigation as Stop. A terminal `interrupted` readback does not identify who performed it. No session recreation/migration, archive, internal DB edits, restricted session reads, unidentified process kills, permission changes or Symphony service changes.

Use retry only after an evidenced correction and recheck whether the original request was already admitted; uncertain admission stays unknown until resolved. If sending is authorized and a fresh probe is essential, use one uniquely identifiable scoped request along one established path, with a finite deadline. Do not resend merely because a reply is late. Preserve sender, relay, recipient and callback receipts separately.
