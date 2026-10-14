# Native buffer capability discovery

Use the versioned C query or the C++17 value adapter to discover the selected
native complete-buffer interface before choosing an operation. These describe
the library's native buffer route. Stream APIs, specialist routes and the full
CIX engine have their own contracts.

Include `cix.h` for C discovery. Include `cix_capabilities.hpp` for
`cix::NativeBufferCapabilities`; it can be included alongside `cix.hpp`.
The query does not create a context, allocate a buffer, schedule codec work or
start a process. The application owns the output value and any later operation.

## Matching headers and library

Use a library that exports `cix_native_buffer_capabilities_query` and the matching
v1 headers. An older SDK can share the package version string `0.1.0` while
lacking this symbol. A successful `find_package(CIX CONFIG REQUIRED)` identifies
an installed package; it does not by itself prove this query is available or
that a full-engine provider is installed.

The installed example has its own `CMakeLists.txt` and links `CIX::native`.
Keep its headers, package metadata and selected library together.

## C version and output contract

The C entry point is:

```c
cix_status cix_native_buffer_capabilities_query(
    uint32_t abi_version, void *out, size_t out_size);
```

For v1, pass `CIX_NATIVE_CAPABILITIES_ABI_VERSION_1` and storage for
`cix_native_buffer_capabilities_v1`. The fixed v1 prefix is 40 bytes.
It contains the ABI version, prefix size, CIX decode mask, standard-format
decode mask, execution flags, default worker count and a reserved zero field.

A query fragment is:

```c
cix_native_buffer_capabilities_v1 capabilities = {0};
cix_status status = cix_native_buffer_capabilities_query(
    CIX_NATIVE_CAPABILITIES_ABI_VERSION_1,
    &capabilities, sizeof(capabilities));
/* Read capabilities only after status == CIX_STATUS_OK. */
```

The checks occur in this order:

1. A null output or overflowing output address range returns
   `CIX_STATUS_INVALID_ARGUMENT`.
2. An unsupported ABI version returns `CIX_STATUS_INVALID_OPTIONS`.
3. A non-null output shorter than the v1 prefix, including size zero, returns
   `CIX_STATUS_OUTPUT_TOO_SMALL`.

These failures leave the supplied output bytes unchanged. On success only the
40-byte prefix is written, so any larger output tail remains unchanged.
Unaligned output storage is supported. The caller must provide valid writable
storage for the declared range; the query does not validate arbitrary memory
access or confer ownership of that storage.

## C++ value and error behavior

`cix::NativeBufferCapabilities` is a copyable value. Its default value is empty;
query before interpreting it as a library capability report. Copying it does
not share a context or retain a pointer to the C query's output.

```cpp
cix::NativeBufferCapabilities capabilities;
const cix_status status = cix::NativeBufferCapabilities::query(
    capabilities, CIX_NATIVE_CAPABILITIES_ABI_VERSION_1);
/* Inspect capabilities only after status == CIX_STATUS_OK. */
```

The static query is `noexcept` and returns `cix_status`. It forwards the
requested version and the exact local v1 record size to the C entry point.
Any C failure status is returned unchanged and the caller's existing value is
preserved. A nominal C success with an unexpected requested/returned version,
a non-v1 prefix size or a nonzero reserved field is rejected with
`CIX_STATUS_INVALID_OPTIONS`; the existing value is again preserved.
Only a valid success replaces the value.

The query itself does not construct `cix::StatusError`. The installed embedding
example chooses that existing error-presentation convention at its own error
boundary. Existing `cix::Context` ownership, exception and stream behavior are
unchanged.

After a successful query, use `abi_version()`, `struct_size()`,
`cix_decode_mask()`, `standard_decode_mask()`, `execution_flags()`,
`default_workers()` and `single_worker_default()` to inspect the value.

## Known decode support

The current v1 CIX decode mask names six families:
`G1`, `G2`, `M5`, `M6`, `B1` and `Z1`.
Use `supports(cix::NativeCixFamily::G1)` or another named family.
`F1` is a metadata/footer role, not an additional decode family.
The query does not advertise `W1` or a full-engine fallback.

The standard-format decode mask names nine formats:
gzip, zlib, raw DEFLATE, bzip2, XZ, Zstd, Brotli, LZ4 frame and Snappy framed.
Use the named `cix::NativeStandardFormat` values, for example
`supports(cix::NativeStandardFormat::Gzip)`.
The C mask uses bit `CIX_FORMAT_ID - 1` for these known format IDs.
Both C++ `supports` overloads return false for unknown enum values without
performing a shift derived from that unknown value.

These masks describe the native decode surface. They do not guarantee every
variant of a wire format, incremental standard-format streaming, successful
decoding of arbitrary bytes, or encode/decode symmetry for every family.
Use the separate operation API and its input/options contract for actual work.

## Execution and resource limits

The current v1 report has a single-worker default and these flags:

| C++ accessor | Meaning when true |
| --- | --- |
| `process_free()` | The native buffer route executes in process. |
| `host_scheduled()` | Scheduling remains the embedding application's responsibility. |
| `complete_buffer()` | Operations consume complete buffers. |
| `cooperative_budgets()` | The native route uses cooperative admission/budget checks. |
| `no_c_deadline_option()` | This C ABI has no deadline option. |
| `no_hard_rss_cap()` | Its memory admission is not a hard process RSS ceiling. |
| `no_full_engine_fallback()` | The route does not fall back to the full engine. |
| `no_c_cancellation_option()` | This C ABI has no cancellation option. |

The `no_...` accessors report absent facilities; true does not mean a
deadline, hard memory limit or cancellation facility exists.
`single_worker_default()` reports whether `default_workers()` is one.
It is a default descriptor, not a host scheduler or a process-wide thread cap.

The host must admit caller input/output buffers and any codec state, schedule
work and choose the operation's supported options. Cooperative memory/output
budgets do not provide external preemption or a deadline guarantee.
The capability query supplies no cancellation handle or worker-selection
mechanism. It does not broaden the buffer, stream, context or dictionary
ownership rules in the individual public headers.

## Build the installed embedding example

First select an actual matching native library build and install the SDK as
described in [README.md](README.md). If selecting the conventional `lib`
directory, use the typed option `-DCMAKE_INSTALL_LIBDIR:STRING=lib`.
Keep the selected library's target dependencies with the install.

With the default documentation directory, build the installed example using:

```sh
cmake -S /absolute/sdk-prefix/share/doc/CIXSDK/examples \
  -B consumer-build \
  -DCMAKE_PREFIX_PATH=/absolute/sdk-prefix
cmake --build consumer-build --parallel 1
./consumer-build/cix_native_buffer_capabilities
```

If the install uses a different documentation directory, select the example
directory recorded by that install. The companion project requests C++17,
finds the installed CIX package and links its imported `CIX::native` target.

The unchanged example queries v1 before selecting the stateless gzip operation.
It checks the native buffer path, single-worker default and lack of full-engine
fallback, then decodes a complete empty gzip member into caller-owned storage.
It follows the existing `StatusError` convention at its own error boundary and
reports the single-worker default and gzip selection on success.

The query fragments above explain the interface; the complete installed
example is the runnable source. Accepted focused qualification covers that
unchanged example and installation with the selected existing native provider.
A new provider build requires its own consumer result. This guide introduces
no new codec execution, platform qualification or full-release acceptance.
