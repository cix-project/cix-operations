# Optional in-process CIXG1 libarchive host bridge

This separate optional C++17 module requires the installed native CIX public
`cix.h`/`cix_stream.h` API and libarchive development headers/dynamic library.
It connects public libarchive host I/O callbacks to incremental independent-block
native CIXG1. It does not register a stock compression filter, run a program,
support the full-engine CIXW1 route, or replace the external-program adapter.
The default SDK and frozen candidate are unchanged by this source module.

Keep each adapter at a stable address until its libarchive object is freed;
callbacks must not concurrently access, reset, destroy or reenter the adapter.
`EncoderSink::open` attaches an existing configured tar writer. Its host callback
receives encoded bytes and may return partial positive writes. After a successful
`archive_write_close`, call `finish` with that actual result to drain the native
terminator. Close and destructors never finish. If any entry/write/close fails,
do not finish and do not publish output. Destruction discards native state.

`DecoderSource::open` attaches an existing tar reader configured with
`archive_read_support_format_tar` and filter-none. Its host callback supplies
encoded bytes and may return short reads; zero means permanent EOF. After
libarchive entry EOF, call `complete` with that actual result to validate native
completion/encoded EOF and drain only zero tar padding. This validates native
framing, not strict tar-parser interpretation of bytes already read ahead by
libarchive. No general extraction or hostile-path filesystem policy is provided.

C callbacks are `noexcept`: errors are captured as an exception pointer and
reported to libarchive using an error return/message. After failed libarchive
calls, use `rethrow_error` to recover original host exceptions or `NativeError`
with the exact native status. Libarchive's own errors remain its status/message.
Failed adapters cannot be reused. Limits count admitted source bytes and emitted
output; decoder output counts include zero padding drained during completion.
EOF probing may consume one excess encoded byte without forwarding/counting it.
An output probe may generate one scratch byte but never deliver over the cap.
Partial output/input are not rolled back; discard output on any failure.

Encoder scratch is 1024 bytes; decoder scratch is two 4096-byte arrays. Native
state, libarchive buffers, std::function captures, exceptions and host callbacks
allocate independently. These scratch/cumulative byte limits are not total RSS
limits. The host controls entry count, per-entry size and publication policy.
The bridge performs no filesystem writes, process creation or format autodetection.

The standalone optional CMake target installs this header, documentation and
consumer only when explicitly configured with CIX and LibArchive. Qualified
private libarchive prefixes may require explicit include/dynamic-link paths;
relocated pkg-config or static-library support is not assumed. The authored
consumer is UNRUN in source delivery; source review is not packaging/runtime
qualification, and no libarchive native filter registration is claimed.
