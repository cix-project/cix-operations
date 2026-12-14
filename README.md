# CIX operations

This private repository holds the CIX operations source and the source-only
native release-preparation candidate. Native Linear is the authoritative record
for current work, ownership, acceptance, decisions and handover. This
repository is not a second intake queue or a claim that a service is active.

## Current operating boundary

- Read [AGENTS.md](AGENTS.md), the selected environment policy and the current
  Linear issue before any affected action.
- Keep CIX product, private operations and Cloud infrastructure boundaries
  separate. The operations repository never grants product activation,
  publication, scheduling, credential or deployment authority.
- The native source candidate lives in
  [rust/cix-native](rust/cix-native/README.md). Its build, qualification,
  packaging and release statements are source contracts. They do not establish
  an installed artifact or a release.
- Preserve current holds, source custody, original operation identities and
  the sole integration authority. Read back uncertain effects before retrying.

## Find current guidance

[Current operations](docs/current-operations.md) states the durable rules for
this repository. [Instruction and decision index](docs/agents/index.md)
provides scoped discovery. Read the full source document before acting.

## Historical material

[Archive index](docs/archive/README.md) separates retained evidence from active
guidance. Archived records have no execution authority. Do not replay them,
infer a current state from them, or change their preserved contents.
