# Incremental Brotli from Rust

Use `cix_native::standard_brotli_stream::{encode_stream, decode_stream}` with a matched SDK that exports this module and links its Brotli provider. These functions handle one ordinary Brotli stream through borrowed `Read` and `Write` values. They do not detect formats, add a CIX envelope, or promote work to the full engine.

## Encode and decode

Construct `StreamOptions` with a level in `0..=9`, finite input/output byte limits less than `u64::MAX`, and an optional borrowed `AtomicBool` cancellation flag. Both APIs validate the level; it controls encoding quality. Encoding uses generic mode and a fixed 22-bit Brotli window.

Call the function once for the supplied stream; the adapter reads and writes incrementally, including short I/O and retrying `Interrupted` operations. The example `brotli_stream_round_trip.rs` encodes into a temporary byte vector and then decodes from that exact vector. Its byte caps are explicit. Vectors are convenient staging sinks, not a fixed-memory guarantee; files or other writers can be used instead.

For encoding, `input_limit` counts source bytes and `output_limit` limits compressed bytes written. For decoding, the input cap counts compressed bytes read and the output cap limits decoded bytes written. A limit is not an expected length; validate any separately required length or digest yourself.

## Finish and EOF

Success means the native encoder finished, or the decoder completed one stream and the supplied reader reached EOF, and the sink's `flush()` succeeded. There is no separate caller finish method. A successful encoding of empty input produces a valid empty Brotli stream; empty compressed input is truncated, not a valid empty stream.

Decoding rejects trailing bytes and concatenated streams. It checks unread buffered bytes and probes the reader after native stream completion. A live source that has not reached EOF can block during this check. Give it an isolated stream reader; a wrapper such as `Read::take` can hide bytes outside that reader, so validate outer framing separately. The EOF contract applies to the supplied reader.

`Write::flush` is not a filesystem durability guarantee. Perform any required persistence or publication step separately after success.

## Errors and partial output

Every error carries `StreamFailure` and the latest `StreamProgress`. Keep output provisional until the function returns success. On any error, discard or quarantine the sink prefix and restart from an independently reset source/sink if appropriate; the call does not roll back I/O or offer a resumable codec state.

* `Truncated`: the decoder needs more data after source EOF. A malformed stream can instead produce `Format(StandardError::Codec(_))`; do not assume every incomplete prefix has one fixed error variant.
* `TrailingData`: bytes remain after the first stream. Buffered trailing bytes report `TrailingData` even at an exact input cap; an excess byte found by the reader probe at the cap reports `InputLimit` instead. Failure variants follow detection order, so codec or sink failures can precede trailing/limit checks.
* `InputLimit`: the adapter can read one probe byte beyond the cap to distinguish exact EOF from excess input. That byte counts in `input_read`; it is not passed as additional admitted codec input.
* `OutputLimit`: no bytes from an overflowing output chunk are written, and total `output_written` stays within the cap. Native production and prior sink writes may already have happened.
* `Io { stage, error }`: read, write or final flush failed. A flush error is still failure even if a complete decodable stream reached the sink.
* `Cancelled`, invalid options, invalid I/O counts, invalid codec progress or checked counter overflow also fail the operation.

The counters distinguish `input_read`, `input_consumed`, `output_produced` and `output_written`. They can differ on failure. Do not treat an error's consumed count as a recovery checkpoint or its produced count as committed output.

## Resource and compatibility contract

The adapter uses two fixed 8 KiB Rust scratch buffers. Provider allocations, the Brotli window, reader/writer buffers and caller staging allocations are additional. `StreamOptions` has byte caps and a cancellation flag; it supplies no total-native-RSS bound, wall-clock deadline, hard cancellation or process-level containment.

Cancellation is checked between codec steps and I/O operations. It cannot interrupt a blocking `Read`, `Write`, `flush` or native codec call. A flag set during the final successful flush may still allow success because there is no cancellation check after that flush. The operation uses no worker thread or subprocess of its own; host scheduling and stronger resource enforcement remain the caller's responsibility.

The standard intrinsic Brotli dictionary is retained, with no external dictionary attachment. Large-window extensions are disabled. Brotli provides no checksum guarantee; use an independent integrity check when your application needs one. This Rust streaming contract is separate from native buffer capability queries, CLI behavior, CIX wire compatibility and full-engine specialist coverage.
