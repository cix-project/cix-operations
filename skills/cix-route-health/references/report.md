# Diagnostic report contract

Use version 1 JSON and UTC ISO 8601 timestamps with a time zone. Supply only current task inputs and sanitized observations. Use case-local pseudonyms in fields that require a target or host. Do not copy real identifiers, private route labels, live configuration, raw messages, secrets, or historical records.

- Top-level fields: `schema_version` (1), `observed_at`, `scope`, `coverage`, `environment`, `routes`, and `next_action`.
- Coverage fields: `requested` and `inspected` integer counts, with `0 <= inspected <= requested`, and `uninspected` as a list of reasons.
- Environment fields: `caller_host`, `tools`, and `ui`.
- Route fields: `target_id`, `target_host`, `caller_host`, `path`, `observed_at`, `stages`, `blocker`, and `next_action`.
- Each route has stages named `resolved`, `admitted`, `consumed`, `executed`, `replied`, and `acknowledged`. Each stage has `status`, `evidence`, and `observed_at`. Status is `passed`, `failed`, `unknown`, or `not_applicable`. A pass or failure needs a sanitized observation about that stage; use null evidence when there is no observation.
- Make a separate record for every distinct operation. A stage on the same path cannot pass after a failed predecessor. Do not infer downstream progress from admission alone.

The CLI checks the presence of selected fields, UTC offsets, coverage bounds, accepted stage states, non-empty evidence for pass/failure, and same-record failure ordering. It is not a full schema validator: it does not verify identifier semantics, coverage against the number of records, the meaning or provenance of evidence, authorization, outcomes, or live route health.
