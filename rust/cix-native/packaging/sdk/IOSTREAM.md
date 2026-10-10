# Bounded C++ standard-stream composition

`cix_iostream.hpp` adds `encode_stream` and `decode_stream` for existing native
independent-block CIXG1 handles. Pass input/output streams, explicit cumulative
`StreamLimits{input_bytes, output_bytes}`, and a native options snapshot.
`StreamTransfer` reports admitted input and successfully written output bytes.

The adapter uses 4096-byte input and 1024-byte output scratch arrays. Native state,
standard stream buffers, and error construction allocate independently; this is
not a total-memory bound. Handles remain local and destruction never completes
an archive. Successful encoding finishes after confirmed source EOF; decoding
requires native completion and source EOF, rejecting trailing bytes. Both flush
the destination only after successful native finish. Empty input is supported.

At a limit boundary or decoder footer, an EOF probe can consume one excess byte.
That byte is never passed to native code or counted as admitted input. Output
over the limit is never written; one byte of scratch output can be generated to
detect an exceeded exact limit. Errors do not roll back input or partial output:
discard output on any failure. Native errors preserve `StatusError`; stream,
progress and limit failures use `std::ios_base::failure`. Exceptions originating
from custom stream buffers can propagate under the stream's exception policy.
Initially failed streams are rejected. Streams, underlying buffers and adapter
calls must not be accessed concurrently. There is no framing autodetection,
full-engine route, retained-history promise, filesystem or atomic-file wrapper.

The installed-consumer fixture is authored for empty/binary/multiple-buffer
round trips, exact and exceeded limits, trailing/truncated archive, read/write/
flush failures and EOF exception masks. Source delivery does not claim it ran;
installed-header linkage and native qualification are separately scheduled.
