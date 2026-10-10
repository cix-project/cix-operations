# Proposed Rclone staged-archive contract v1

**Status: PROPOSED / UNIMPLEMENTED. All commands and examples are UNRUN.**

This document specifies a future companion workflow. No Rclone integration,
transfer, installed dependency closure, source implementation or runtime
acceptance is delivered by this document. Existing execution, release and
activation holds remain in force.

Design authority and coordination:

- [Iris's feasibility disposition](https://linear.app/maldous/issue/CIX-139#comment-d041b89d-abd0-481e-bf08-2450d3fdeba0).
- [Iris's implementable contract](https://linear.app/maldous/issue/CIX-139#comment-b4018ecc-5126-49e7-a602-bfaeb6104720).
- [Henri's dependency-linked next task](https://linear.app/maldous/issue/CIX-139#comment-e089a9a0-c39a-4733-9d73-2b4aa6783371).

The initial workflow is complete CIX archive and manifest staging, ordinary
Rclone copies into a separate private local-filesystem directory, fresh
download, and bounded restoration into private output before publication.
It does not qualify a cloud provider, network transport, transparent remote,
mount or random access.

## 1. Selected boundary and assumptions

Linux, Python standard library orchestrator, pinned existing cix/cixcat and Rclone binaries; ONE isolated private local-filesystem Rclone destination. Explicit absolute paths only: SOURCE, WORK, REMOTE_ROOT, DOWNLOAD_ROOT and RESTORE_ROOT; these are disjoint admitted directories under the issue-owned workspace, with REMOTE_ROOT on the same local host. No configured cloud remote, colon-style remote identifier, credentials, network transfer, mounts or transparent compressed remote. Rclone copies opaque archive bytes.

One regular file per bundle, initially at most 65536 input bytes; empty permitted. Logical name is one UTF-8 basename (1–255 UTF-8 bytes), excluding slash, backslash, NUL/control characters, "." and ".."; leading dash is allowed. No directory recursion, arbitrary manifest-selected output path, symlinks, special files or multi-link inputs. Source is a stable snapshot with no concurrent writer. Owned roots and ancestors are private, no symlink components, and free of other writers throughout an operation; otherwise stop. This ownership assumption is required for plain local-path Rclone subprocesses and is not a defence against hostile concurrent filesystem mutation.

Local filesystem must support exclusive mkdir/file creation, hard links of regular files, directory/file fsync and exact nanosecond mtime readback. Unsupported operations fail closed; portability fallback is outside v1. No power-loss durability claim until filesystem-specific qualification. Metadata scope is original basename and mtime only; modes/owner/ACL/xattrs/link/sparse properties are not promised.

## 2. Bundle/schema

Bundle layout: <bundle-id>/archive.cix, manifest.json, COMMITTED.json; private state/diagnostics live outside the bundle. bundle-id is 32 lowercase hex characters from a fresh UUID4; it is an identifier, not a checksum. Root reserves the directory with exclusive mkdir; an existing ID is a collision, never an overwrite.

Manifest v1 has exactly these keys:

```text
schema = "cix.rclone.staged-file"
version = 1
bundle_id = the directory ID
codec = "cix"
format = "CIXG1"
archive = {"file":"archive.cix","size":nonnegative_integer,"sha256":64_lowercase_hex}
original = {"name":validated_basename,"size":nonnegative_integer,"sha256":64_lowercase_hex,"mtime_ns":nonnegative_integer}
metadata_scope = ["name","mtime_ns"]
```

JSON uses UTF-8, sorted keys, ASCII escapes, separators comma/colon without spaces, no float/NaN/duplicate keys, one trailing LF, and a 16384-byte maximum. Integers exclude booleans, are <= 2^63-1 and must also fit the admitted operation caps. Unknown/missing fields or version/format reject. archive.file is literally archive.cix. Default policy caps: input/restored size 65536 B, archive 147456 B, each child stderr 65536 B; aggregate storage/RAM/time are separate Rowan admission inputs. Compute SHA-256 over raw archive/original bytes.

COMMITTED.json uses the same canonical encoding and contains exactly schema="cix.rclone.commit", version=1, bundle_id, manifest_sha256 (over exact manifest bytes). Readers accept a bundle only when this marker exists and validates against manifest, then archive size/hash and CIXG1 signature. SHA-256 detects mismatches; it does not authenticate an attacker who can replace the whole bundle.

Publication: finish/write/fsync archive and manifest; re-read/verify them; write/fsync a private marker temporary inside that reserved directory; hard-link it to COMMITTED.json using no-replace semantics; fsync directory. The link is the logical commit point. Never use overwrite rename for a destination or completion marker. A post-commit fsync/cleanup failure is COMMITTED_UNCERTAIN, not "nothing was published"; retain state and stop. The remaining temporary is harmless retained state, not a second commit.

## 3. Proposed public commands and subprocess argv (examples UNRUN)

`transfer.py pack --input ABS --bundle-root ABS --work-root ABS`

Creates a new reserved bundle, snapshots basename/size/mtime, hashes stable input, and invokes pinned CIX:
```text
[CIX, "--fast", "--format", "cixg1", "--memory", "256MiB", "--threads", "1", "-k", "-o", PRIVATE_ARCHIVE, "--", ABS_INPUT]
```
No -f. PRIVATE_ARCHIVE does not exist before launch. On exit 0 check signature/length/hash and input identity/size/hash/mtime again; changed source is failure. Write manifest and commit. Do not remove input. These controls match retained PR60 qualification; source reference: [exact accepted runner](https://github.com/cix-project/cix-operations/blob/31e34c3962d3739413e11951705db75db22336e5/rust/cix-native/qualification/cli-multifile-alias/run.py).

`transfer.py upload --bundle ABS --remote-root ABS --work-root ABS`

Validate committed local bundle, exclusively reserve REMOTE_ROOT/<same-ID>, then transfer archive and manifest separately, serially:
```text
[RCLONE, "copyto", SOURCE_FILE, NEW_DEST_FILE, "--config", PRIVATE_EMPTY_CONFIG, "--transfers", "1", "--checkers", "1", "--multi-thread-streams", "0", "--retries", "1", "--low-level-retries", "1"]
```
No inherited RCLONE_* variables, config/profile/remote selection, plugin path or metadata flags. Rehash remote files locally after waited zero exits; publish remote marker only after equality. Rclone copyto can overwrite existing files, so private exclusive reservation and absent destination checks are mandatory; --ignore-existing/--immutable are not substitutes for exclusive bundle ownership. [copyto semantics](https://rclone.org/commands/rclone_copyto/), [local backend](https://rclone.org/local/).

`transfer.py download --remote-bundle ABS --download-root ABS --work-root ABS`

Validate remote marker/manifest/archive first; exclusively reserve a new DOWNLOAD_ROOT/<same-ID>; copy archive and manifest with the same argv policy, then revalidate destination and unchanged source marker/manifest/hash before publishing download marker. Refuse existing destination bundle; no automatic resume or merge.

`transfer.py restore --bundle ABS --restore-root ABS --work-root ABS`

Validate committed bundle and policy; destination is RESTORE_ROOT/original.name, never an arbitrary path from JSON. Refuse any existing entry, including symlink. Create exclusive private temporary on the same filesystem as restore root; stdout goes directly to that file (not a pipe held in RAM), stdin /dev/null:
```text
[CIXCAT, "--memory", "64MiB", "--threads", "1", "--max-output", DECIMAL_ORIGINAL_SIZE, "--", ABS_ARCHIVE]
```
CIXCAT is a task-private alias of the pinned CIX binary; no new decoder library/build. Wait for exit 0 AND exact decoded size/SHA, unchanged archive/manifest/marker, and successful mtime_ns application/readback. A correct prefix plus nonzero decoder exit is failure. Flush/fsync private output, then link it into destination with no-replace semantics; fsync directory and remove only own temporary. The link is the commit point. Zero max-output is a real zero-byte cap. Existing CIX-11 source/Quinn documentation review 5b9ae098-da7a-403e-9903-61c3a80d1994 and cixcat final 60ba9f32-129d-4b8e-8706-ef9761e1187c establish these underlying semantics; this wrapper is still unimplemented/unqualified.

All subprocesses use explicit argv/allowlisted environment, no shell. Validate executable/pin/config/cwd before launch; child stdout is empty for pack/copy, private decoded bytes for restore. Keep bounded file-backed stderr and exact child exit/signal results. Nonzero child exit is always failure; never infer success from output existence or Rclone skipping a file.

## 4. Failure, cancellation and recovery

Proposed wrapper exit codes: 0 completed and durability checks passed; 2 invalid arguments/schema/path/policy; 3 dependency/pin/capability missing; 4 I/O/child failure; 5 integrity/source-change failure; 6 cancellation/deadline/resource-cap stop; 7 commit uncertain. One JSON outcome on stdout (operation_id, operation, status, bundle_id, commit_reached, child_exit, error_code, retained_paths); human diagnostics stderr. Child diagnostics are not manifest data.

Parent cancellation/deadline stops launch of further children, signals only its own known process group, bounded TERM then KILL under the admitted cleanup allowance, waits/reconciles all owned descendants and closes files. No claimed interruption of a direct external-library call; if cleanup cannot be confirmed, preserve/fence and report uncertainty. Before commit, retain incomplete bundle/private output with no completion marker; original and existing outputs remain unchanged. After commit, report committed/uncertain accurately and never delete a published result as "rollback".

`transfer.py inspect --bundle ABS`

Read-only recovery: reports ABSENT, INCOMPLETE, VALID_COMMITTED or INVALID_COMMITTED after full validation. No automatic retry, purge or overwrite. An interrupted incomplete ID remains charged/retained; a later explicitly admitted operation uses a fresh ID. A validated committed bundle is reused without retransferring it. Invalid committed data is quarantined by owner disposition, not decoded. No durable journal is authoritative over actual marker/hash state.

## 5. Finite later acceptance and outstanding dependencies

Eight focused acceptance cases, not a permanent broad matrix: binary round trip through pack/upload/download/restore; empty round trip; Unicode/leading-dash name and exact mtime; existing bundle/destination refusal with sentinels preserved; malformed/path-escape/unknown-version manifest refusal; archive/hash mismatch and nonzero decoder after prefix with no publication; cancellation during one copy/restore with all owned children reconciled and no premature marker/output; interruption immediately before/after marker commit with accurate inspect/commit-uncertain disposition. All source bytes/retained failure artifacts checked; no cloud/mount/random-access/performance/full-CIX11 acceptance.

Iris proposed owned paths remain only rust/cix-native/integrations/rclone/{transfer.py,test_transfer.py,README.md}; no source edits now. Quinn is the existing independent reviewer; sole integration custodian handles later publication; Henri links prerequisites and Rowan supplies actual finite resource/lifetime admission.

Select the retained accepted Linux CIX binary SHA-256 04a7a73b56745956478b2a667a53042e6bfb68fb96f9bfc7a1189b93d1eb2729 as the candidate, subject to Henri exact accessible dependency receipt. Its source semantic anchor is 31e34c3962d3739413e11951705db75db22336e5, not a freshly asserted current HEAD. Rclone: select an already retained supported binary first; exact release/version/hash/Go build/runtime closure and presence are unverified, no guessed version or acquisition authority. Python: >=3.11 stdlib API target, actual retained interpreter/hash/provider closure remains unverified. Verify pinned Rclone flag support, alias decode controls, filesystem primitives and environment constraints before later execution admission. If an input is unavailable, stop for bounded prerequisite selection, never build/install/retry silently.

Resource admission remains unresolved until Henri/Rowan close these actual assets. Per-file policy caps above are implementable limits, not an aggregate resource forecast or execution lease. All existing approvals/activation holds and retained failures remain intact.

## Prerequisites and the next task

Status: proposed and unimplemented. This document and its examples have not been executed. The selected next task is to assemble an exact input and admission packet for Iris, then implement the companion only if Morgan separately selects the bounded scope. [Henri's dependency record](https://linear.app/maldous/issue/CIX-139#comment-e089a9a0-c39a-4733-9d73-2b4aa6783371) is the management handoff; this section creates no execution assignment.

Iris is the sole proposed owner of `integrations/rclone/transfer.py`, `test_transfer.py` and `README.md` beneath `rust/cix-native`. Quinn independently reviews the contract and later exact source/result. Rowan assesses the complete resource forecast and accounting. Morgan selects the scope; the existing sole technical custodian reconciles current preimages, candidate composition and merged identity before integration.

The selected journey is Linux, one regular file per bundle, at most 65536 input bytes, including an empty-file case, through an isolated local filesystem remote. It transfers opaque completed archives; it does not establish cloud/network transport, transparent decoding, random access or public distribution. Publication, metadata, cancellation, recovery and the eight later acceptance cases follow this contract.

The input packet must classify each entry as verified with an exact receipt, assumed as a design condition, or missing:

- Rclone: exact retained executable/version/build/platform, path, size/SHA, provenance/license, runtime closure and support for the specified flags. No qualified binary receipt is currently supplied; do not invent a version or acquire one implicitly.
- CIX: retained Linux CLI SHA `04a7a73b56745956478b2a667a53042e6bfb68fb96f9bfc7a1189b93d1eb2729`, matched source/provider tuple and alias identity. Reuse [PR57](https://github.com/cix-project/cix-operations/pull/57) and scoped [PR60](https://github.com/cix-project/cix-operations/pull/60)/[PR61](https://github.com/cix-project/cix-operations/pull/61) evidence without rerunning their campaigns. Source `31e34c3962d3739413e11951705db75db22336e5` is a semantic reference, not a fresh HEAD/build claim.
- Python: >=3.11 standard-library API target; actual executable, full relevant standard-library/helper/provider identities remain to be bound. Retained Python3.12 is a candidate, not a completed closure.
- Filesystem: exclusively owned disjoint roots, stable regular input and supported hard-link/no-replace, file/directory fsync and exact nanosecond-mtime operations.
- Resources: all coexisting source, stage, remote, downloaded, restored/temporary, executable/helper, log, failed-partial and terminal bytes plus ONE full custody. Specify gross partitions, all-child CPU/RAM/swap, effects/custody deadlines and child stop/reap method.

Missing inputs keep the executable task not Ready. No supported aggregate forecast or resource lease is supplied by this design. Quinn's contract verdict, Morgan's exact scope/hold disposition and Rowan's fit precede any actual START. Existing rejected CLI testing, HDF5, browser, deployment and activation holds remain unchanged.

## Independent functionality recommendation

The next useful independent candidate is a bounded native CLI presentation capability, owned by Eli if Morgan selects it: connect the existing message/catalog layer to one selected structured diagnostic and its English fallback, with a stable message ID and explicit argument identity. [Quinn's CIX11 checklist](https://linear.app/maldous/issue/CIX-11#comment-7b5a48bb-864e-4522-99e4-b0dae6730da7) identifies inline CLI literals and missing locale/message wiring. Cathy already owns guide/man wording; this candidate must not duplicate her output or modify the Rclone companion.

First deliver a finite design disposition naming the existing catalog entry or necessary new ID, exact presentation boundary, fallback/locale behavior, proposed paths and one acceptance outcome. Current catalog/source inputs must be bound through connected records. Quinn reviews the design; any later implementation requires separate ownership, realistic forecast, Rowan fit and Morgan selection. This is a product capability recommendation, not an instruction to rerun rejected CLI tests, rebuild codecs, implement all translations or start a general audit. No source lease or execution is authorized here.
