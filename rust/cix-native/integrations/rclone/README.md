# Rclone staged-archive companion

**AUTHORED / UNTESTED.** Static AST/compile checks passed for the authored script; the eight synthetic test/source groups and real acceptance operations remain UNRUN. No CIX/Rclone process, filesystem workflow, transfer or provider qualification is established.

## Usage

Use the exact qualified Python interpreter and source bound by an admitted packet. In these UNRUN examples, `python3` denotes that selected interpreter, not permission to use an arbitrary PATH executable. `--admission` comes before the subcommand; every path shown is an absolute placeholder.

```sh
python3 transfer.py --admission /absolute/packet.json pack --input /abs/source/name --bundle-root /abs/stage --work-root /abs/work
python3 transfer.py --admission /absolute/packet.json upload --bundle /abs/stage/BUNDLE_ID --remote-root /abs/remote --work-root /abs/work
python3 transfer.py --admission /absolute/packet.json download --remote-bundle /abs/remote/BUNDLE_ID --download-root /abs/download --work-root /abs/work
python3 transfer.py --admission /absolute/packet.json restore --bundle /abs/download/BUNDLE_ID --restore-root /abs/restore --work-root /abs/work
python3 transfer.py --admission /absolute/packet.json inspect --bundle /abs/stage/BUNDLE_ID
```

`inspect` takes no `--work-root`. It requires admission but is read-only and reports `ABSENT`, `INCOMPLETE`, `VALID_COMMITTED` or `INVALID_COMMITTED`; it does not retry, purge or overwrite.

## Admission and scope

See [Sage's dependency guide handoff](https://linear.app/maldous/issue/CIX-139#comment-6730ff8f-b38d-49d1-b756-63c7d4a643ac) for the prerequisite record; its separate DEPENDENCIES.md addition belongs to the custodian. Admission is `cix.rclone.admission` version 1, canonical JSON capped at 262144 bytes. It binds private disjoint roots, pinned CIX/cixcat/Rclone tools and input digests, deadlines, CPU/memory/storage controls, scope and a dependency receipt. Linux/Python >=3.11 with required pidfd APIs and an exclusive bounded cgroup are required. No complete qualified packet has been supplied; provider closure, Rclone, filesystem qualification and aggregate runtime admission remain gated. Setting `execution_authorized=true` yourself does not satisfy those gates.

This workflow copies completed opaque CIXG1 bundles through a private **local-filesystem** destination. One stable regular input is capped at 65536 bytes, empty allowed; archive size is capped at 147456 bytes. These are per-file limits, not an aggregate resource lease. No network/cloud remote, credentials, mount, transparent decoding, directory recursion or random access is selected.

## Failure and validation

Existing bundle IDs and restored destinations are refused. Completion requires validated marker/manifest/archive and exact restored size/hash/mtime before no-replace publication. A nonzero child exit with an output prefix is failure. Keep failed temporary outputs, incomplete bundles and diagnostics for disposition; do not automatically retry or delete published output as rollback.

Exit codes: 0 completed or inspection reported; 2 arguments/schema/policy; 3 dependencies; 4 I/O/child failure; 5 integrity/source change; 6 cancellation/deadline/cap; 7 post-commit uncertainty. A failure after the commit point must retain its committed/uncertain status.

The script's static check is not runtime PASS. Source tests and the real acceptance workflow remain UNRUN. Final source/test/README hashes, independent review and an explicitly admitted execution receipt are separate gates. Existing execution and activation holds remain unchanged.

## Packet and source boundaries

The exact top-level packet fields are schema, version, execution_authorized, roots, tools, pins, effects_deadline_ns, cleanup_deadline_ns, cpus, memory_max, storage_max, scope and dependency_receipt. Roots map source/stage/remote/download/restore/work; tools map cix/cixcat/rclone; pins map absolute regular dependency paths to full SHA-256. Cixcat is a relative alias of pinned CIX. All dependencies, including the selected interpreter and actual loaded providers, require the separate qualified receipt; the source does not prove closure completeness.

One Engine instance represents one command; the CLI creates a fresh instance. The test runner is injected and synthetic: its bytes do not establish codec or provider correctness. Python AST parsing and compile() are source checks and do not import or execute either module.

Child lifecycle uses an exclusive admitted cgroup and pidfd APIs, with actual reconciliation still UNRUN. The monitor enforces the stderr policy and gross-storage planning stop. RLIMIT_FSIZE uses the archive-sized ceiling between monitor samples; the lower stderr policy can be exceeded between samples. This is not an aggregate OS disk quota or qualified power-loss/hostile-writer guarantee. Read the [preserved design proposal](../../docs/integrations/RCLONE-STAGED-ARCHIVE-PROPOSAL.md) for the agreed contract.
