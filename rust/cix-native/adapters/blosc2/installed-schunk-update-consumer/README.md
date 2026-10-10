# Persisted SChunk middle replacement consumer

This independent consumer qualifies one additional public host operation:
`blosc2_schunk_update_chunk(store, 2, replacement, true)` against an existing
five-chunk contiguous persisted store. Each uncompressed chunk is exactly
32768 bytes. The selected installed CIX adapter registers local experimental
codec 240, metadata 1 and codec version 1. Codec 240 remains a private
qualification choice.

The new fixture is separate from PR58's accepted three-chunk store. PR58's
producer, random-read order, absent-codec checks and negative cases are not
part of this consumer.

## Source and provider scope

Only this directory's `main.c`, `CMakeLists.txt` and `README.md` are new.
The adapter, SDK, Blosc2 sources and installed providers remain read-only.
CMake links existing installed libraries directly and installs only the new
consumer executable. It does not include the parent adapter build project.

Supply explicit absolute header directories and library files through:

- `BLOSC2_INCLUDE_DIR` and `BLOSC2_LIBRARY`
- `CIX_NATIVE_INCLUDE_DIR` and `CIX_NATIVE_LIBRARY`
- `CIX_BLOSC2_ADAPTER_INCLUDE_DIR` and `CIX_BLOSC2_ADAPTER_LIBRARY`
- `CIX_BLOSC2_EXPERIMENTAL_CODEC_ID=240`

The adapter include directory directly contains `cix_blosc2_adapter.h`.
The existing adapter must already implement the selected local codec 240.
This consumer offers at most 32768 bytes per block; it does not change the
existing adapter's admission bound.

The read-only candidate library SHA-256 identities are:

| Provider | SHA-256 |
| --- | --- |
| Blosc2 3.3.2 | `17e142a2904899a2274faa248a205a116738ede3c9a9b667cc493b4e4c04312a` |
| CIX adapter | `f279c5272499961ef78686053039783fd4249a868ec168ca313a40e9ed85fd59` |
| CIX SDK | `c950448f909f194e47d7afaa127541bf59acd3db443b1379a08d19f4792b9255` |

These are required candidate inputs, not a claim of current accessibility,
loaded identity or current custody closure. CMake checks the selected files'
hashes when a separately admitted configure step eventually runs. Actual
loaded provider paths and full hashes require independent qualification.

The executable has explicit absolute build and install RPATH entries and a
direct selected SDK dependency. Qualification must exclude loader environment
fallbacks such as `LD_LIBRARY_PATH` and `LD_PRELOAD`. This is scoped to the
private installed Linux host and makes no relocation claim.

## Finite qualification sequence

Build, install and native execution require a separate exact admission.
After that admission, use a new owned store path and three fresh invocations
of installed `bin/cix_blosc2_schunk_update_consumer`:

1. `prepare OWNED_STORE`
2. `update OWNED_STORE`
3. `read OWNED_STORE`

`prepare` refuses an existing path. While the new store is empty, it adds a
fixed-size 184-byte metalayer containing the schema tuple and zero baseline
placeholders. It then creates five deterministic 32 KiB chunks. Index 2 uses
compression level 0 to establish a guaranteed raw chunk; the other four must
be CIX-coded. After all five chunks have been serialized, it fills the
existing same-size metalayer with the five serialized chunk lengths and
SHA-256 values through public `blosc2_meta_update`. It closes the store,
reopens it, requires exact final metalayer bytes and verifies the original
state. The baseline is immutable after preparation. That raw fixture
preparation does not claim a new incompressible-fallback qualification.

`update` requires the original raw-index-2 state and exact initial payloads.
It captures all five serialized chunks, encodes a different deterministic
32 KiB index-2 payload through the actual registered CIX codec, and requires
a coded result. It calls public `blosc2_schunk_update_chunk` once with
`copy=true` and requires return value 5. It releases the caller's replacement
buffer, closes the store, creates a fresh handle, checks the unchanged
metalayer and restores chunks in order 0,4,2,1,3.

The four unaffected chunks must preserve serialized byte identity, length
and SHA-256. Index 2 must be coded, differ from its original serialized hash,
match the replacement's pre-update serialized hash and restore the new exact
payload. A repeat `update` refuses the already updated state before mutation.

`read` runs in a fresh registered process and requires the updated state,
the four original serialized hashes and exact payloads in order 0,4,2,1,3.
Independent qualification must also compare its reported index-2 serialized
hash with the successful update process's reported hash.

The local SHA-256 implementation requires three standard known vectors,
including a two-block padding case, before each invocation proceeds.
Qualification must independently corroborate the reported digests.

Capture each invocation's exit status, separate stdout and stderr, exact
source/tool/header/provider identities, installed executable identity,
store hashes before and after mutation, and the bounded provider-map section
on stderr. Every intended invocation must return 0. The provider-map section
is evidence for external path and full-hash verification, not loaded-provider
acceptance by itself.

Preserve failed logs and partial owned stores. This consumer does not delete
or overwrite a failed preparation, retry native execution automatically, or
touch the accepted PR58 store.

## Resource facts and limits

Initial uncompressed fixture bytes are 163840; the replacement adds one
32768-byte input. A serialized chunk is bounded by 32768 plus the selected
Blosc2 maximum overhead. The five captured serialized chunks therefore occupy
at most five such buffers. Hashing uses fixed local state and no external
hash provider. Compression and decompression request one Blosc2 thread, and
the existing adapter requests one SDK worker.

These buffer facts are not a native RSS, CPU or wall-time admission. The
existing adapter's native contexts and build tools need a separate supported
forecast and exact resource approval.

Source authoring or review alone establishes no build, installed loading,
persisted roundtrip, performance, release, activation or complete CIX-32
acceptance. Independent source-bound receipts are required.
