# Decoder callback embedding

`decode_callbacks` composes an existing caller-owned `StreamDecoder` with
synchronous read/write callbacks returning exactly `std::size_t`, caller-owned
nonempty writable disjoint input/output scratch, and explicit
`CallbackDecodeLimits{input_bytes, output_bytes}`. Read receives writable scratch
and a capacity and may return a short count; zero is permanent EOF. Write receives
decoded bytes and a length and must return a positive bounded count until that
chunk is delivered. Pending output is delivered before the next native call.
`CallbackDecodeTransfer` counts admitted archive bytes and successfully delivered
decoded bytes. The decoder must start fresh or reset, not with an earlier partial
archive. Use serialized callbacks and handle access; no concurrent moves/reset.

Successful return validates native completion and source EOF. Trailing bytes
and incomplete archives fail. At an input limit/footer, one extra byte may be
read to probe EOF; it is never passed to native or counted as admitted input.
Output beyond the limit is never delivered, though one scratch byte may be
generated to detect an exceeded exact limit. Callback exceptions propagate
unchanged and native failures retain `StatusError`. Count, limit and stalled
progress failures use `std::runtime_error`; invalid scratch uses
`std::invalid_argument`. Failure can consume input and leave partial output:
reset/discard the decoder and discard that output. There is no rollback.

No hidden output/archive buffer or destructor completion is added. Native state,
callbacks and exception construction can allocate independently: caller scratch
is not a total memory bound. This is independent-block native CIXG1, with no
full-engine/all-format/retained-history guarantee or filesystem policy. Existing
`encode_callbacks` behavior and signature stay unchanged; the new helper is its
explicitly bounded decoder counterpart.

The authored installed fixture covers empty/binary round trips with short reads
and partial writes, exact/exceeded limits, trailing/truncated input, overreported
counts, zero/overreported writes, propagated read/write exceptions and overlapping
scratch. These fixtures are UNRUN in source delivery; runtime qualification is
separately admitted against the selected existing SDK/provider.
