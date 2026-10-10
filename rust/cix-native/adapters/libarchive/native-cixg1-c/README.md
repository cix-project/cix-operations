# Optional libarchive bridge C ABI v1

This is a C-compatible opaque-handle interface to the accepted optional C++
native CIXG1 host bridge. C clients need no C++ syntax or exception handling;
the optional adapter implementation requires C++17/runtime plus native CIX and
libarchive. It registers no stock filter, spawns no program and claims no
full-engine CIXW1 equivalence. The default SDK and candidate remain unchanged.

Initialize each limits/error/count record's abi_version to CIX_LA_ABI_V1 and
struct_size to sizeof its declared v1 type. Larger records are accepted but
only the known prefix is read/written. Unknown versions, short records and null
required pointers are rejected. Pointers must address complete valid objects;
record ranges must not alias a handle, each other or options/callback memory.
Create sets the output handle to NULL before failure. Creation error output is
optional; get_error/get_counts require initialized writable output records.

Read/write callbacks return status0 with bounded size_t count output. Read0
means permanent EOF; write must progress. A nonzero callback status preserves
the exact host code, ignores its count and fails the bridge. Callbacks cannot
throw across C and must not reenter/destroy the handle. Context/buffers remain
host-owned. The C++ implementation contains all exceptions at public entrypoints
and libarchive callback boundaries; error records own a bounded copied message,
native status, libarchive status and callback code. The first observed failure
latches, blocking subsequent operations; error/count queries remain available.
Bad query-record shape is rejected without clearing or replacing that failure.

Keep the handle alive until archive_write_free/archive_read_free finishes, then
destroy it. Destroy(NULL) is allowed and destruction never completes output.
Check every entry/header/data/close operation before claiming success; pass an
actual failed library status to check_archive_result to recover a native/host
cause first. Encoder finish takes the actual successful archive_write_close
status. Decoder complete takes actual ARCHIVE_EOF and validates native footer,
encoded EOF and undelivered zero padding. Library parser read-ahead remains
library-owned; already delivered trailing tar bytes are not strictly interpreted
by this bridge. Failed output must be discarded; there is no rollback or general
filesystem extraction policy. Wrong-kind arguments are invalid-argument errors; closed/limit failures are bridge errors.

Counts are current native input/output accounting, including decoder completion
padding; they are not an atomic success receipt after error. One encoded EOF
probe may read one excess byte, never forwarded/counted. Limits do not bound
native/libarchive/host/C++ allocation RSS. Stable addresses, serialized callbacks
and all accepted CIX296 engine contracts remain required. The optional module
builds a separate shared library/header and consumer; CMake/install/platform
packaging is UNRUN in this source delivery. The authored C TU consumer is also
UNRUN until separately admitted native qualification.
