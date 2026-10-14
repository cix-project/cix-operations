//! Borrowed incremental standard Brotli I/O through the existing linked provider.
//! Exactly one stream and physical EOF; no format autodetection or CIX envelope.
//! Two fixed 8 KiB Rust buffers; native codec allocations are not an RSS bound.
//! Input may be probed one byte beyond its limit; output is never written beyond
//! its limit. Errors can leave a prefix in the sink: discard that prefix.
//! Successful return includes native finish, strict EOF and sink flush.
//! Cancellation is checked between steps and I/O; blocking calls cannot be interrupted.
//! The standard intrinsic dictionary is retained; no external dictionary is attached.
//! Brotli supplies no checksum guarantee. Large-window extensions are disabled.
use crate::standard_formats::StandardError;
pub use crate::standard_stream::{
    IoStage, StreamError, StreamFailure, StreamOptions, StreamProgress, SCRATCH_BYTES,
};
use std::{ffi::{c_char, c_int, c_void, CStr}, io::{self, Read, Write},
    sync::atomic::Ordering};

#[repr(C)]
struct BrotliEncoderState { _opaque: [u8; 0] }
#[repr(C)]
struct BrotliDecoderState { _opaque: [u8; 0] }
// Allocator arguments mirror the existing internal declarations. Only null
// callbacks are passed, selecting the provider's default allocators.
#[link(name = "brotlienc")]
unsafe extern "C" {
    fn BrotliEncoderCreateInstance(alloc: *const c_void, free: *const c_void,
        opaque: *mut c_void) -> *mut BrotliEncoderState;
    fn BrotliEncoderDestroyInstance(state: *mut BrotliEncoderState);
    fn BrotliEncoderSetParameter(state: *mut BrotliEncoderState,
        parameter: c_int, value: u32) -> c_int;
    fn BrotliEncoderCompressStream(state: *mut BrotliEncoderState,
        operation: c_int, available_in: *mut usize, next_in: *mut *const u8,
        available_out: *mut usize, next_out: *mut *mut u8, total_out: *mut usize) -> c_int;
    fn BrotliEncoderIsFinished(state: *mut BrotliEncoderState) -> c_int;
}
#[link(name = "brotlidec")]
unsafe extern "C" {
    fn BrotliDecoderCreateInstance(alloc: *const c_void, free: *const c_void,
        opaque: *mut c_void) -> *mut BrotliDecoderState;
    fn BrotliDecoderDestroyInstance(state: *mut BrotliDecoderState);
    fn BrotliDecoderSetParameter(state: *mut BrotliDecoderState,
        parameter: c_int, value: u32) -> c_int;
    fn BrotliDecoderDecompressStream(state: *mut BrotliDecoderState,
        available_in: *mut usize, next_in: *mut *const u8,
        available_out: *mut usize, next_out: *mut *mut u8, total_out: *mut usize) -> c_int;
    fn BrotliDecoderGetErrorCode(state: *const BrotliDecoderState) -> c_int;
    fn BrotliDecoderErrorString(code: c_int) -> *const c_char;
}
fn failed(failure: StreamFailure, progress: StreamProgress) -> StreamError {
    StreamError { failure, progress }
}

fn checkpoint(
    options: &StreamOptions<'_>,
    progress: StreamProgress,
) -> Result<(), StreamError> {
    if options
        .cancellation
        .is_some_and(|flag| flag.load(Ordering::Acquire))
    {
        Err(failed(StreamFailure::Cancelled, progress))
    } else {
        Ok(())
    }
}

fn add(
    value: u64,
    count: usize,
    progress: StreamProgress,
) -> Result<u64, StreamError> {
    value
        .checked_add(count as u64)
        .ok_or_else(|| failed(StreamFailure::CounterOverflow, progress))
}

fn read_once<R: Read>(
    source: &mut R,
    buffer: &mut [u8],
    options: &StreamOptions<'_>,
    progress: StreamProgress,
) -> Result<usize, StreamError> {
    loop {
        checkpoint(options, progress)?;
        match source.read(buffer) {
            Ok(count) if count <= buffer.len() => return Ok(count),
            Ok(_) => {
                return Err(failed(
                    StreamFailure::InvalidIoCount(IoStage::Read),
                    progress,
                ));
            }
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => {
                return Err(failed(
                    StreamFailure::Io { stage: IoStage::Read, error },
                    progress,
                ));
            }
        }
    }
}

fn read_capped<R: Read>(
    source: &mut R,
    buffer: &mut [u8],
    options: &StreamOptions<'_>,
    progress: &mut StreamProgress,
) -> Result<usize, StreamError> {
    let remaining = options.input_limit - progress.input_read;
    if remaining == 0 {
        let mut probe = [0_u8; 1];
        let count = read_once(source, &mut probe, options, *progress)?;
        progress.input_read = add(progress.input_read, count, *progress)?;
        return if count == 0 {
            Ok(0)
        } else {
            Err(failed(StreamFailure::InputLimit, *progress))
        };
    }
    let capacity = remaining.min(buffer.len() as u64) as usize;
    let count = read_once(source, &mut buffer[..capacity], options, *progress)?;
    progress.input_read = add(progress.input_read, count, *progress)?;
    Ok(count)
}

fn require_eof<R: Read>(
    source: &mut R,
    options: &StreamOptions<'_>,
    progress: &mut StreamProgress,
) -> Result<(), StreamError> {
    let before = progress.input_read;
    let mut probe = [0_u8; 1];
    let count = read_once(source, &mut probe, options, *progress)?;
    progress.input_read = add(progress.input_read, count, *progress)?;
    if count == 0 {
        Ok(())
    } else if before == options.input_limit {
        Err(failed(StreamFailure::InputLimit, *progress))
    } else {
        Err(failed(StreamFailure::TrailingData, *progress))
    }
}

fn write_chunk<W: Write>(
    sink: &mut W,
    bytes: &[u8],
    options: &StreamOptions<'_>,
    progress: &mut StreamProgress,
) -> Result<(), StreamError> {
    let mut offset = 0;
    while offset < bytes.len() {
        checkpoint(options, *progress)?;
        match sink.write(&bytes[offset..]) {
            Ok(0) => {
                return Err(failed(
                    StreamFailure::Io {
                        stage: IoStage::Write,
                        error: io::Error::new(
                            io::ErrorKind::WriteZero,
                            "standard-stream sink made no progress",
                        ),
                    },
                    *progress,
                ));
            }
            Ok(count) if count <= bytes.len() - offset => {
                progress.output_written =
                    add(progress.output_written, count, *progress)?;
                offset += count;
            }
            Ok(_) => {
                return Err(failed(
                    StreamFailure::InvalidIoCount(IoStage::Write),
                    *progress,
                ));
            }
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => {
                return Err(failed(
                    StreamFailure::Io { stage: IoStage::Write, error },
                    *progress,
                ));
            }
        }
    }
    Ok(())
}

fn flush_sink<W: Write>(
    sink: &mut W,
    options: &StreamOptions<'_>,
    progress: StreamProgress,
) -> Result<(), StreamError> {
    loop {
        checkpoint(options, progress)?;
        match sink.flush() {
            Ok(()) => return Ok(()),
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => {
                return Err(failed(
                    StreamFailure::Io { stage: IoStage::Flush, error },
                    progress,
                ));
            }
        }
    }
}


enum Codec {
    Encoder(*mut BrotliEncoderState),
    Decoder(*mut BrotliDecoderState),
}
impl Drop for Codec {
    fn drop(&mut self) {
        unsafe { match self {
            Self::Encoder(p) => BrotliEncoderDestroyInstance(*p),
            Self::Decoder(p) => BrotliDecoderDestroyInstance(*p),
        }}
    }
}
struct Step { consumed: usize, produced: usize, status: Result<bool, String> }
impl Codec {
    fn new(decoding: bool, level: u8, options: &StreamOptions<'_>, progress: StreamProgress)
        -> Result<Self, StreamFailure>
    {
        checkpoint(options, progress).map_err(|e| e.failure)?;
        let ctx = unsafe {
            if decoding {
                let p = BrotliDecoderCreateInstance(std::ptr::null(), std::ptr::null(),
                    std::ptr::null_mut());
                if p.is_null() { return Err(StreamFailure::Format(StandardError::Codec(
                    "Brotli decoder allocation failed".into()))); }
                Self::Decoder(p)
            } else {
                let p = BrotliEncoderCreateInstance(std::ptr::null(), std::ptr::null(),
                    std::ptr::null_mut());
                if p.is_null() { return Err(StreamFailure::Format(StandardError::Codec(
                    "Brotli encoder allocation failed".into()))); }
                Self::Encoder(p)
            }
        };
        checkpoint(options, progress).map_err(|e| e.failure)?;
        let ok = unsafe { match &ctx {
            // QUALITY = 1; LARGE_WINDOW decoder parameter = 1.
            Self::Encoder(p) => BrotliEncoderSetParameter(*p, 1, u32::from(level)),
            Self::Decoder(p) => BrotliDecoderSetParameter(*p, 1, 0),
        }};
        if ok == 0 { return Err(StreamFailure::Format(StandardError::Codec(
            "Brotli parameter rejected".into()))); }
        if let Self::Encoder(p) = &ctx {
            checkpoint(options, progress).map_err(|e| e.failure)?;
            // LGWIN = 2. Matches the existing one-shot standard Brotli route.
            if unsafe { BrotliEncoderSetParameter(*p, 2, 22) } == 0 {
                return Err(StreamFailure::Format(StandardError::Codec(
                    "Brotli window parameter rejected".into())));
            }
        }
        Ok(ctx)
    }
    fn step(&mut self, input: &[u8], output: &mut [u8], eof: bool)
        -> Result<Step, StreamFailure>
    {
        let mut available_in = input.len();
        let mut next_in = input.as_ptr();
        let mut available_out = output.len();
        let mut next_out = output.as_mut_ptr();
        // Live, non-overlapping buffers for each synchronous call. total_out is
        // optional per the provider API; checked Rust counters are authoritative.
        let status = unsafe { match self {
            Self::Encoder(p) => {
                // PROCESS = 0; FINISH = 2. EOF remains latched throughout finish.
                if BrotliEncoderCompressStream(*p, if eof { 2 } else { 0 },
                    &mut available_in, &mut next_in, &mut available_out,
                    &mut next_out, std::ptr::null_mut()) == 0 {
                    Err("Brotli encoder stream failure".into())
                } else {
                    Ok(eof && BrotliEncoderIsFinished(*p) != 0)
                }
            }
            Self::Decoder(p) => {
                match BrotliDecoderDecompressStream(*p, &mut available_in,
                    &mut next_in, &mut available_out, &mut next_out,
                    std::ptr::null_mut()) {
                    0 => {
                        let code = BrotliDecoderGetErrorCode(*p);
                        let name = BrotliDecoderErrorString(code);
                        Err(if name.is_null() { "Brotli decoder stream failure".into() }
                            else { CStr::from_ptr(name).to_string_lossy().into_owned() })
                    }
                    1 => Ok(true),
                    2 | 3 => Ok(false),
                    _ => return Err(StreamFailure::InvalidCodecProgress),
                }
            }
        }};
        if available_in > input.len() || available_out > output.len() {
            return Err(StreamFailure::InvalidCodecProgress);
        }
        Ok(Step { consumed: input.len() - available_in,
            produced: output.len() - available_out, status })
    }
}
fn run<R: Read, W: Write>(
    mut codec: Codec,
    source: &mut R,
    sink: &mut W,
    options: &StreamOptions<'_>,
    seed: &[u8],
    mut progress: StreamProgress,
) -> Result<StreamProgress, StreamError> {
    let decoding = matches!(&codec, Codec::Decoder(_));
    let mut input = [0_u8; SCRATCH_BYTES];
    let mut output = [0_u8; SCRATCH_BYTES];
    let mut offset = 0;
    input[..seed.len()].copy_from_slice(seed);
    let mut length = seed.len();
    let mut eof = false;
    loop {
        checkpoint(options, progress)?;
        let remaining = options.output_limit - progress.output_written;
        // One extra native-output byte detects overflow, including a decoder
        // that still needs to consume a trailer after reaching its exact cap.
        let capacity = if remaining >= SCRATCH_BYTES as u64 {
            SCRATCH_BYTES
        } else {
            remaining as usize + 1
        };
        let step = codec
            .step(&input[offset..length], &mut output[..capacity], eof)
            .map_err(|failure| failed(failure, progress))?;
        progress.input_consumed =
            add(progress.input_consumed, step.consumed, progress)?;
        progress.output_produced =
            add(progress.output_produced, step.produced, progress)?;
        offset += step.consumed;
        let status = step.status.map_err(|message| {
            failed(StreamFailure::Format(StandardError::Codec(message)), progress)
        })?;
        if step.produced as u64 > remaining {
            // Do not write any bytes from this overflowing chunk.
            return Err(failed(StreamFailure::OutputLimit, progress));
        }
        write_chunk(sink, &output[..step.produced], options, &mut progress)?;
        if status {
            if decoding {
                if offset != length {
                    return Err(failed(StreamFailure::TrailingData, progress));
                }
                require_eof(source, options, &mut progress)?;
            } else if !eof || offset != length {
                return Err(failed(StreamFailure::InvalidCodecProgress, progress));
            }
            flush_sink(sink, options, progress)?;
            return Ok(progress);
        }
        if step.consumed == 0 && step.produced == 0 {
            if eof {
                return Err(failed(
                    if decoding {
                        StreamFailure::Truncated
                    } else {
                        StreamFailure::InvalidCodecProgress
                    },
                    progress,
                ));
            }
            let retained = length - offset;
            if retained == SCRATCH_BYTES {
                return Err(failed(StreamFailure::InvalidCodecProgress, progress));
            }
            input.copy_within(offset..length, 0);
            let count = read_capped(
                source,
                &mut input[retained..],
                options,
                &mut progress,
            )?;
            offset = 0;
            length = retained + count;
            eof = count == 0;
        }
    }
}


fn admit(options: &StreamOptions<'_>) -> Result<(), StreamError> {
    let p = StreamProgress::default();
    if options.level > 9 || options.input_limit == u64::MAX || options.output_limit == u64::MAX {
        return Err(failed(StreamFailure::Format(StandardError::InvalidOptions(
            "Brotli stream level must be 0..=9 and byte limits less than u64::MAX")), p));
    }
    checkpoint(options, p)
}
/// Encode one standard Brotli stream. Quality is the caller's 0..=9 level;
/// the native encoder uses its standard generic mode and a 22-bit window.
pub fn encode_stream<R: Read, W: Write>(
    source: &mut R, sink: &mut W, options: &StreamOptions<'_>,
) -> Result<StreamProgress, StreamError> {
    admit(options)?;
    let p = StreamProgress::default();
    let codec = Codec::new(false, options.level, options, p).map_err(|f| failed(f, p))?;
    run(codec, source, sink, options, &[], p)
}
/// Decode exactly one standard Brotli stream with normal intrinsic dictionary
/// behavior and large-window extensions disabled. Empty input truncates;
/// concatenated streams and trailing bytes are rejected.
pub fn decode_stream<R: Read, W: Write>(
    source: &mut R, sink: &mut W, options: &StreamOptions<'_>,
) -> Result<StreamProgress, StreamError> {
    admit(options)?;
    let p = StreamProgress::default();
    let codec = Codec::new(true, options.level, options, p).map_err(|f| failed(f, p))?;
    run(codec, source, sink, options, &[], p)
}
#[cfg(test)]
mod count_and_window_contract {
    use super::*;
    #[test]
    fn cumulative_counter_overflow_preserves_last_progress() {
        let p = StreamProgress { input_read: u64::MAX, input_consumed: 2,
            output_produced: 3, output_written: 4 };
        let err = add(u64::MAX, 1, p).unwrap_err();
        assert!(matches!(err.failure, StreamFailure::CounterOverflow));
        assert_eq!(err.progress, p);
    }
    #[test]
    fn standard_decoder_rejects_large_window_extension() {
        let options = StreamOptions { level: 6, input_limit: 1024,
            output_limit: 4096, cancellation: None };
        let encoder = Codec::new(false, 6, &options, StreamProgress::default()).unwrap();
        if let Codec::Encoder(p) = &encoder {
            // Encoder LARGE_WINDOW = 6, enabling the non-standard extension.
            assert_ne!(unsafe { BrotliEncoderSetParameter(*p, 6, 1) }, 0);
            assert_ne!(unsafe { BrotliEncoderSetParameter(*p, 2, 25) }, 0);
        } else { unreachable!(); }
        let input = b"real Brotli large-window extension fixture";
        let mut src = &input[..];
        let mut frame = Vec::new();
        run(encoder, &mut src, &mut frame, &options, &[], StreamProgress::default()).unwrap();
        let mut src = frame.as_slice();
        let mut restored = Vec::new();
        let error = decode_stream(&mut src, &mut restored, &options).unwrap_err();
        assert!(matches!(error.failure, StreamFailure::Format(StandardError::Codec(_))));
    }
}
