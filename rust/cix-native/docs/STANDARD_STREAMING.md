# Rust standard-format streaming

`cix_native::standard_stream` incrementally encodes and decodes ordinary gzip,
zlib and raw DEFLATE through borrowed `Read` and `Write` values.

**Integration status (11 October 2026):** this guide describes the API from
[PR70](https://github.com/cix-project/cix-operations/pull/70) at qualified revision
`d4b6602cf7c15a6fbddef2565989a191d855ef92`
(native tree `552f6de6368042e3979aa15b340436f2cc8b64d3`).
PR70 was merged as commit
[`7135d4c77caec187d84c74640c2af4e516dc50ab`](https://github.com/cix-project/cix-operations/commit/7135d4c77caec187d84c74640c2af4e516dc50ab),
preserving the reviewed public export, implementation and contract-test bytes.
Select a library built from this merge; package version `0.1.0` alone does
not identify this API. Release availability remains separate from the
qualification below.

## Public API

Import `StandardFormat` from `cix_native::standard_formats` and the following
items from `cix_native::standard_stream`:

```rust
pub struct StreamOptions<'a> {
    pub level: u8,
    pub input_limit: u64,
    pub output_limit: u64,
    pub cancellation: Option<&'a AtomicBool>,
}

pub struct StreamProgress {
    pub input_read: u64,
    pub input_consumed: u64,
    pub output_produced: u64,
    pub output_written: u64,
}

pub struct StreamError {
    pub failure: StreamFailure,
    pub progress: StreamProgress,
}

pub fn encode_stream<R: Read, W: Write>(
    format: StandardFormat,
    source: &mut R,
    sink: &mut W,
    options: &StreamOptions<'_>,
) -> Result<StreamProgress, StreamError>

pub fn decode_stream<R: Read, W: Write>(
    format: StandardFormat,
    source: &mut R,
    sink: &mut W,
    options: &StreamOptions<'_>,
) -> Result<StreamProgress, StreamError>
```

`Read`, `Write` and `AtomicBool` above are the standard-library types. Each
function processes the complete selected stream during one call. The caller
retains ownership of both I/O objects; the API borrows them and never closes
them. Concrete `File`, `Cursor` and custom I/O adapters can supply these traits.

| Format | Wire representation |
| --- | --- |
| `StandardFormat::Gzip` | One gzip member |
| `StandardFormat::Zlib` | One zlib-wrapped DEFLATE stream |
| `StandardFormat::Deflate` | Raw DEFLATE, without a gzip or zlib wrapper |

Choose the format explicitly. Other `StandardFormat` variants return
`StreamFailure::UnsupportedFormat`. Set `level` to `0..=9`; decoding also
validates this field, although it does not select a compression level.
Both byte limits must be less than `u64::MAX`; zero is valid.

## File usage

This example adapts the File-backed call pattern of the qualified standalone
consumer. It creates a new uncommitted output file and leaves publication to
the caller after success. The example itself has not received a separate
compilation or execution qualification.

```rust
use cix_native::{
    standard_formats::StandardFormat,
    standard_stream::{encode_stream, StreamOptions},
};
use std::{
    error::Error,
    fs::{self, File},
    sync::atomic::AtomicBool,
};

fn main() -> Result<(), Box<dyn Error>> {
    let mut source = File::open("input.bin")?;
    let partial = "output.gz.partial";
    let mut sink = File::options()
        .write(true)
        .create_new(true)
        .open(partial)?;
    let cancelled = AtomicBool::new(false);
    let options = StreamOptions {
        level: 6,
        input_limit: 32 << 20,
        output_limit: 40 << 20,
        cancellation: Some(&cancelled),
    };

    let result = encode_stream(
        StandardFormat::Gzip, &mut source, &mut sink, &options,
    );
    drop(sink);
    match result {
        Ok(progress) => {
            println!("Complete output at {partial}; {progress:?}");
            Ok(())
        }
        Err(error) => {
            if let Err(cleanup) = fs::remove_file(partial) {
                eprintln!("Discard uncommitted output manually: {cleanup}");
            }
            Err(Box::new(error))
        }
    }
}
```

For restoration, open the encoded file as the source and a new uncommitted
destination, import and call `decode_stream` with its matching format.
On encode, the input cap counts plain bytes and the output cap counts encoded
bytes; on decode, input is encoded and output is plain. Pick both caps for
the application. The qualified consumer used level 6, caller-supplied caps
and I/O adapters limited to 37 bytes per read and 53 bytes per write.

## Caps, counters and I/O

| Progress field | Counted bytes |
| --- | --- |
| `input_read` | Successful source reads, including an excess or trailing probe |
| `input_consumed` | Input actually consumed by the codec |
| `output_produced` | Codec output, including a refused overflow probe |
| `output_written` | Bytes accepted by successful sink writes |

At the input cap the API may read one additional byte to distinguish EOF from
excess input. That byte increments `input_read` but is never fed to the codec;
an excess byte yields `InputLimit`. Thus `input_read` can reach cap + 1.
The codec may similarly produce one byte beyond the output allowance to
detect overflow. `output_produced` can reach cap + 1, but `output_written`
never exceeds the output cap. The entire offending output chunk is refused;
an earlier output prefix may already exist.

A nonzero short read is progress, not EOF. Absent cancellation or an I/O error, short writes are drained until the
chunk is complete. `Interrupted` read, write and flush errors are retried;
other I/O failures retain their `IoStage::{Read, Write, Flush}`.
A zero write fails with `WriteZero`. Counts larger than the offered buffer
are refused as `InvalidIoCount`.

Inspect `error.failure` and `error.progress` directly. Failure variants also
include `Format`, `Truncated`, `TrailingData`, `Cancelled`, `CounterOverflow`
and `InvalidCodecProgress`; display text is not a structured error protocol.

## Completion, cancellation and output disposal

Decode accepts exactly one stream/member and requires codec completion
followed by physical source EOF. Buffered trailing bytes and concatenated
members are refused. An incomplete stream at EOF fails; a trailing probe at
the exact input cap returns `InputLimit` rather than `TrailingData`.
The source must reach a terminating EOF, including for pipes or sockets.

Successful encoding completes the format trailer. Both functions return
success only after an explicit successful `sink.flush()`. This does not
provide filesystem synchronization or atomic publication.

Cancellation is an optional borrowed `AtomicBool`. A cooperating caller can
set it with `Ordering::Release`; the API checks with `Ordering::Acquire`
between I/O and codec steps. It cannot interrupt a blocking read, write,
flush or native codec call, and supplies no hard deadline.

The implementation uses two fixed 8 KiB scratch buffers (`SCRATCH_BYTES` is
`8 << 10`). Codec state and native allocations are additional. Byte caps
are accounting limits, not a process-memory or RSS ceiling.

**On every error, discard or quarantine the output.** Even trailing-input,
cancellation or final-flush failure can leave an output prefix, potentially
the complete first decoded member. The API does not roll back writes or
rewind input. Recovery or retry requires caller-managed source and sink state;
the source may already have advanced through a probe byte.

## Qualified scope and references

At the revision above, twelve contract tests passed, the standalone public-API
consumer compiled, and six bidirectional gzip/zlib/raw cases restored the
exact 131071-byte input. GNU gzip and Python stock-format paths supplied the
counterpart encode/decode checks. Python zlib/raw and the native API share
libz: these cases prove interface and wire interoperability, not independent
codec implementations. Independent review accepted the selected results with
observer coverage limits. These results do not qualify performance, other
platforms, installation or a broader CIX release.

- [Exact public implementation](https://github.com/cix-project/cix-operations/blob/d4b6602cf7c15a6fbddef2565989a191d855ef92/rust/cix-native/src/standard_stream.rs)
- [Public module export](https://github.com/cix-project/cix-operations/blob/d4b6602cf7c15a6fbddef2565989a191d855ef92/rust/cix-native/src/lib.rs)
- [Twelve contract tests](https://github.com/cix-project/cix-operations/blob/d4b6602cf7c15a6fbddef2565989a191d855ef92/rust/cix-native/tests/standard_stream_contract.rs)
- [Source acceptance](https://linear.app/maldous/issue/CIX-303#comment-47c6d561-88ca-44cc-bfb3-2716081c6aa9)
- [Actual qualification](https://linear.app/maldous/issue/CIX-303#comment-b2a254a1-f9fd-404b-8ca5-4fda555c91e6)
- [Independent qualification verdict](https://linear.app/maldous/issue/CIX-303#comment-3f09b04d-4242-4388-a793-7f521007ee39)

The qualified consumer source is 4258 UTF-8 bytes, SHA-256
`d0173255a4d2daeb9cd0d84e3321f0cc06f6cf1ab2bddb3abe2ba08c755d3c63`.
