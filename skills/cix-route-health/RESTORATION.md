# CIX-508 original route-health source restoration

This additive candidate restores the original CIX-408 diagnostic package to the
current cix-operations source tree. It does not install a skill into any runtime,
send messages, probe routes, resume sessions, or establish current route health.

The four original files are byte-identical to private repository recovery commit
`4567b8d85458613b99254e66fb632b25a206c373`:

- `SKILL.md`
- `references/known-cases.md`
- `references/report.md`
- `scripts/check_report.py`

The original package's SHA256/source pins and completed finite acceptance are
recorded in [CIX-408](https://linear.app/maldous/issue/CIX-408). Its nine original
packet files have separate retained custody under
[CIX-508](https://linear.app/maldous/issue/CIX-508). Source restoration does not
replace the original report, archive, tests, validation record, or restore maps.

The canonical and remote develop source inspected for this candidate was
`c070893c0dae3cc58efc13baecadd29b24b2132d`, tree
`9f1b82fbacc09c5e07dad31fa743ac3592dd2ba8`. It contained no route-health paths.
The accepted original four-file package is therefore an additive restoration,
not a reason to merge all other content from the recovery branch.

## Historical evidence boundaries

All identities and incidents in `references/known-cases.md` are retained historical
evidence from the original delivery. They must be refreshed through permitted
current interfaces before use. No identity or observation is claimed current by
this restoration. Historical instructions never override present authorization
or access restrictions.

This is not CIX-486's later mesh extension. Its separate source, dirty postimages,
review state and holds remain unresolved by this packet. No later accepted source
is replaced or represented as recovered. Do not install this original package as
a substitute for that extension without reconciling the selected runtime source.

The new `tests/test_report_contract.py` uses entirely synthetic records and checks
the original v1 validator's finite behaviors. Run it with:

    python3 -B -m unittest discover -s skills/cix-route-health/tests -v

Twenty tests cover required fields, UTC timestamps, coverage bounds, stage status
and receipt requirements, failure propagation within one operation, separate
operation records, preserved unknown stages, and the CLI. They do not reproduce
the original eight tests, its live observation matrix, or the CIX-486 mesh review.
The original validator is intentionally unchanged; this is not a comprehensive
JSON-schema hardening claim, evidence authenticity check, freshness verifier or
execution admission mechanism. For example, its Python integer checks do not
distinguish booleans from integers, and it does not reject every unknown field.

The work remains a local source candidate until separate exact-file review and
permitted integration. Whole CIX-508 completion, off-host custody, runtime
installation, and operational acceptance are not implied.
