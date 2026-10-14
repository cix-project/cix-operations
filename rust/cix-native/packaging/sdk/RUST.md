# Rust SDK capability and streaming example

The source example [sdk_capabilities_streaming.rs](../../examples/sdk_capabilities_streaming.rs)
is a small synchronous file application using the public `cix_native` crate.
It provides a capability report, native complete-buffer encode/decode, and
incremental ordinary Zstd encode/decode. It uses normal crate imports and no
private build paths, subprocess codec wrappers or service runtime.

## Build a consuming application

Use the matching CIX source distribution. Preserve the relative layout of
`rust/cix-native` and its sibling `rust/cix-codec-primitives`, including the
vendored sources. Rust/Cargo must meet the crate's declared Rust 1.98 minimum.
The native build also needs a C/C++17 toolchain and the codec development
libraries required by that target. The public codec bridge directly links
`z`, `bz2`, `lzma`, `zstd`, `brotlienc` and `brotlidec`; their transitive native
libraries must also resolve. Other enabled modules can add their own links.
Build dependencies include the vendored libzpaq/libbsc bridges and their
platform C++ runtime (`c++` on Apple, `stdc++` on other non-MSVC targets;
MSVC uses its toolchain runtime). Follow the source distribution's dependency
instructions rather than substituting empty libraries.

Create a separate application outside the CIX workspace. Copy the example to
that application's `src/main.rs` and use this minimal `Cargo.toml`, replacing
the path with the actual source-distribution location:

~~~toml
[package]
name = "sdk-capabilities-streaming"
version = "0.1.0"
edition = "2021"
publish = false

[dependencies]
cix-native = { path = "/absolute/cix-source/rust/cix-native", default-features = false }
~~~

Then, from that application directory:

~~~sh
cargo build --jobs 1
cargo run -- capabilities
cargo run -- --help
~~~

Cargo builds the Rust dependency and resolves its native dependencies. A shared
C/C++ SDK installation alone supplies neither the Rust crate sources nor a
compatible Rust `rlib`; CIX's CMake imported target does not link Rust imports.
The library's Rust dependency graph and an existing `rlib` must match the Rust
compiler used by a consumer. Prefer Cargo to assemble that graph.

For an explicit existing native dependency prefix, `CIX_NATIVE_LIBRARY_DIR`
must name an existing absolute directory. It adds a build-time native search
path; it does not set runtime loader paths. Keep the selected target's runtime
dependencies available through its normal loader configuration. The `server`
feature is disabled in this example.

The CIX crate sets `autoexamples = false`, and this file is not an explicitly
registered Cargo example. `cargo run --example sdk_capabilities_streaming`
therefore does not discover it. The consumer application above is the runnable
source journey. This guide and example are source-side additions; the existing
C/C++ SDK CMake installer does not install them or a Rust crate.

## Run file operations

Both limits are required decimal byte counts, less than `u64::MAX`. File paths
are ordinary OS paths; filenames do not need to be UTF-8. Output must be a new
path. The application uses `create_new`, refuses existing files and symlinks,
and never overwrites an existing input/output file.

For a small input file, from the consumer application directory:

~~~sh
cargo run -- native-encode input.bin native.cix 1048576 1048576
cargo run -- native-decode native.cix native-restored.bin 1048576 1048576
cargo run -- zstd-encode input.bin stream.zst 1048576 1048576
cargo run -- zstd-decode stream.zst stream-restored.bin 1048576 1048576
~~~

Use a byte comparison appropriate to your platform to check the two restored
files against the input. Give each run a fresh output path. Decode's input limit
counts compressed bytes; its output limit counts restored bytes. Compression
can expand data, so an encode output limit equal to the input limit is not a
guarantee of success. Zero limits are accepted but can make an operation fail
when its format needs nonempty output.

Native commands additionally require both limits to be at most 1 MiB. The
example reads the complete input, with at most one extra byte to detect excess,
then calls `core::encode_buffer` or `core::decode_buffer`. It selects `Fast`,
one worker, a 16 MiB cooperative codec memory budget and the requested output
limit. These limits bound accepted byte counts, not total process memory.
The input `Vec`, returned output `Vec`, their allocation capacity, Rust/runtime
state and codec allocations all contribute to memory. Native codec errors occur
before the output file is created. A later output write/flush error can leave
an output prefix that must be discarded.

Zstd commands pass borrowed files to `standard_zstd_stream::encode_stream` or
`decode_stream` with level 1, explicit byte limits and no cancellation flag.
They use the API's fixed scratch buffers and codec state rather than collecting
the entire file in a `Vec`. The decoder accepts one ordinary frame, rejects
dictionary-ID fields, skippable frames, trailing or concatenated data, and caps
the advertised decoding window at 8 MiB. This is separate from complete-buffer
native support and does not add incremental APIs for other formats.

## Capability report and resource responsibilities

`capabilities` calls `c_capabilities_api::cix_native_buffer_capabilities_query`
with the named v1 ABI version and writable `MaybeUninit` storage of the exact
record size. The example reads the initialized record only after
`CIX_STATUS_OK`; the unsafe call has no borrowed aliases to that storage.

The report prints the ABI version, record size, CIX/standard decode masks,
execution flags and default worker count. Hex masks preserve the actual linked
library's values. Interpret known bits using [CAPABILITIES.md](CAPABILITIES.md).
The masks describe the native complete-buffer surface, not proof that a selected
stream operation, every wire-format variant, specialist full-engine route or
platform package is qualified. A query does not start codec work or create
a context. Rust's `NativeOptions` has its own deadline/cancellation controls;
the C buffer capability flags describe the C ABI, not the absence of those
separate Rust options.

This example is synchronous and sets no deadline or cancellation flag.
Cooperative checks cannot interrupt a blocked filesystem read/write or a
native call. The host application owns scheduling, input/output storage and
any external memory/time constraints. One selected codec worker and
`cargo build --jobs 1` are separate controls; neither establishes a process-wide
thread or RSS limit.

## Progress, errors and incomplete output

Native success reports input/output byte counts and the selected worker count.
Zstd success reports `input_read`, `input_consumed`, `output_produced` and
`output_written`. `input_read` includes successful EOF/excess/trailing probes;
`input_consumed` counts bytes accepted by the codec. `output_produced` can
include a refused overflow probe, while `output_written` counts successful
sink writes. The stream API never writes beyond the output limit and requires
codec completion, strict input EOF and a successful sink flush for success.

Exit 0 means the requested command completed. Exit 2 means invalid command
syntax or limits, before opening files. Exit 1 reports a query, codec or I/O
failure. A stream error includes the typed failure and progress counters.
Streaming may already have created an empty file or written a prefix before
failure; discard that output. The example leaves it in place for inspection
and a retry must use a fresh path. It performs no automatic removal, atomic
publication, `fsync`, or rollback. A successful flush is not a durability
guarantee; applications that publish durable files must implement that policy.

Focused qualification of a changed example and its selected production Rust
library is distinct from the complete Cargo source-distribution journey,
cross-platform packaging, exhaustive codecs and release acceptance.
