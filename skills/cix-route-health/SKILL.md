---
name: cix-route-health
description: Organize current CIX delivery observations and check a supplied diagnostic report for consistency without contacting live routes.
---

# CIX route report consistency

Use the assigned task, its current accepted inputs, and the tools available in the current environment. No workstation files, historical IDs, archived receipts, services, or locally cached reports are required. If a current input is unavailable, record the missing input and leave the affected conclusion unknown. This skill does not authorize a route probe, send, retry, login, or service change.

1. Write the specific current scope and record what was inspected. Label current observations separately from any unverified statements supplied in the task.
2. Keep route stages separate: resolved, admitted, consumed, executed, replied, acknowledged. Evidence of an earlier stage is not evidence of a later one. Record unknown when there is no current, in-scope observation.
3. Give separate paths and operations separate records. Name the first supported blocker or mark it unknown. Describe one next action and who can authorize or perform it.
4. Prepare a sanitized JSON report using [the report contract](references/report.md). Use case-local pseudonyms rather than copying real identifiers or private configuration.
5. From the repository root, run `python3 skills/cix-route-health/scripts/check_report.py /path/to/sanitized-report.json`. This checks basic structure and consistency only. A passing result does not establish receipt authenticity, authorization, delivery, or live route health.

For a self-contained check from a fresh checkout, run `python3 -m unittest discover -s skills/cix-route-health/tests -p 'test_*.py'`. Only Python's standard library and synthetic fixtures are used.
