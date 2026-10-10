# Independent .NET Stream consumer

CIX-301 adds public `CixStreams.Encode` and `CixStreams.Decode` adapters and an
independent dependency-free .NET 8 application. The adapters work with forward
only `System.IO.Stream` objects and do not accumulate complete inputs or outputs.
They retain both caller streams, including after errors or cancellation. They
do not flush or dispose the destination. Successful decode requires physical EOF
after one independent-block CIXG1 archive. These APIs do not implement full-engine
or retained-history streaming.

`bufferSize` is bounded to 1 byte through 1 MiB. Two managed scratch arrays are
reserved from `options.MemoryLimit`, leaving the remainder for native admission.
`inputLimit` caps bytes read for processing; `options.OutputLimit` caps produced
bytes. Stream objects, caller storage and managed runtime overhead remain outside
the codec/scratch allowance. The supplied source must obey .NET's synchronous
Read contract: zero means EOF. Write completes the supplied range or throws.

Cancellation is cooperative at each synchronous read, write and native call
boundary. A blocked I/O operation or native call already in progress cannot be
interrupted by this token. A failure may leave partial destination output and
advance the source; callers requiring transactional output must provide it.
Concurrent operations require separate source/destination objects. Successful
completion does not imply durable filesystem persistence.

The application exercises empty/binary/multiple-block input, one-byte buffers,
nonseekable fragmented reads, physical EOF, malformed/truncated/trailing archives,
limits, cancellation at read/write boundaries, caller ownership, disposal and
independent state after failures. Positive archives are written as bounded test
fixtures; a separate fresh public C ABI process restores each archive exactly.
The fixture collector uses memory only in the consumer, never in the adapter.

`check.py NATIVE_ROOT` is a future qualification harness requiring a separately
granted immutable START.json, exact frozen source manifest and CPU0 hard finite
2GB/zero-swap scope. It reuses accepted offline SDK8.0.425/runtime8.0.31 and the
qualified c950 native library with matched headers. It redirects all project
intermediates/outputs to private per-project paths and uses no NuGet packages,
download, installation or native rebuild. Linux x86-64 is the proposed target;
authored fixtures are unrun until that separate qualification phase.
