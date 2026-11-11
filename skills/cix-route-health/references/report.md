# Diagnostic report contract

JSON version 1. All timestamps are UTC ISO 8601 with timezone. Do not copy secrets, tokens, denied payloads, private session contents or raw environment variables. Receipts are sanitized summaries with stable references and provenance. Historical and parent-reported evidence remains labeled as such.

Required top-level fields:
- `schema_version`: 1
- `observed_at`: UTC timestamp
- `scope`: requested targets/path, bounds and exclusions
- `coverage`: `{requested: integer, inspected: integer, uninspected: [reason strings]}`
- `environment`: `{caller_host: string, tools: [names], ui: string}`
- `routes`: records below
- `next_action`: concrete smallest next step and accountable owner

Each route requires `target_id`, `target_host`, `caller_host`, `path` (task/message/read/callback/connector/execution), `observed_at`, `stages`, `blocker`, `next_action`. Every stage in `resolved, admitted, consumed, executed, replied, acknowledged` has `{status, evidence, observed_at}`. Evidence may be null only for unknown/not_applicable; passed/failed needs an actual sanitized receipt/reference. Record turn/request IDs in evidence where available. Distinct operations use distinct records; a failed direct send and a successful relay reply must never be collapsed into one successful route.

For each unprobed access dimension (connectivity, binding, tool, approval, login, MCP/API, model capacity), say unknown with reason. `blocker` is an evidenced class or `unknown`; `next_action` includes the missing field/probe, owner, and authorization boundary. Report coverage and age; stale success cannot certify current health.

Example: successful read + direct `NOT_FOUND`: resolved passed, admitted failed, consumed/executed/replied/acknowledged unknown. Relay admission without recipient-visible input: admitted passed, subsequent stages unknown. Empty long-running turn: admitted passed only if an actual admission receipt exists; execution unknown. Explicit permission rejection: classify authorization rather than login. No native app surface: tool availability blocker; no Stop claim.
