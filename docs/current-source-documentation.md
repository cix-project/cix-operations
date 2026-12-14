# Source-bound documentation

This index distinguishes active source contracts from archived operational
records. An active source document may identify an earlier interface, an exact
preimage or a retained receipt when that information is necessary to compile,
decode, preserve compatibility or reproduce a bounded qualification. It never
turns that information into a current operational state or permission.

| Location | Current purpose | Boundary |
| --- | --- | --- |
| `rust/cix-native/docs/formats/`, `codecs/`, `adapters/` and `vendor/` | Format, decoder, compatibility and upstream-source contracts | Compatibility labels and upstream provenance remain part of the supported source surface. |
| `rust/cix-native/bindings/`, `packaging/`, `qualification/` and `integrations/` | Source packaging and consumer qualification contracts | Pinned inputs, source receipts and unrun limits prevent an unsupported package or release claim. |
| `ops/symphony/primary/` and `primary-successor/` | Current configured workflow and provisioning inputs | Do not move or rewrite named workflow files. Provisioners and pin manifests consume them. |
| `ops/symphony/failure-isolation/` and `startup-compatibility/` | Active patch/source interfaces | README receipts remain next to the patch and manifest. They describe source validation only. |
| `ops/symphony/integration-v5/native/` | Current native integration source contract | Preserve patch inputs verbatim. Configuration aliases and reconciliation rules are source behaviour. Two optional upstream preview images are outside this checkout. |
| `runtime/docs/` and `tools/sonar-*/` | Runtime boundary and validation tooling | Stated limits prevent source-only evidence from being treated as activation. |
| `skills/cix-route-health/` | Current route-health procedure | Sanitized case references support verification and never authorise a send or state change. |

Consult the current Linear issue and [AGENTS.md](../AGENTS.md) before acting on a
source-bound document. Follow [current operations](current-operations.md) for evidence routing.
