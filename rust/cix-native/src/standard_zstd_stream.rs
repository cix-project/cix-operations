//! Borrowed incremental Zstd I/O using the already linked libzstd.
//! Exactly one ordinary frame; no advertised dictionary or skippable frame.
//! A fresh context supplies no external dictionary. ID-less dictionary use
//! cannot be identified from the frame alone; libzstd validates decoding.
//! Two 8 KiB buffers plus a five-byte header, not a total codec RSS bound.
//! Limits count bytes; one read/output probe can exceed its limit by one.
//! Errors may leave a prefix in the sink: discard that prefix.
//! Success requires complete frame, physical EOF and a successful sink flush.
//! Cancellation is cooperative; blocking I/O/native calls are not interrupted.
use crate::standard_formats::StandardError;
pub use crate::standard_stream::{
    IoStage, StreamError, StreamFailure, StreamOptions, StreamProgress, SCRATCH_BYTES,
};
use std::{ffi::{c_char, c_int, c_void, CStr}, io::{self, Read, Write},
    sync::atomic::Ordering};

#[repr(C)]
struct InBuffer { src: *const c_void, size: usize, pos: usize }
#[repr(C)]
struct OutBuffer { dst: *mut c_void, size: usize, pos: usize }
// Opaque C contexts are never dereferenced by Rust.
#[link(name = "zstd")]
unsafe extern "C" {
    fn ZSTD_createCStream() -> *mut c_void;
    fn ZSTD_freeCStream(ctx: *mut c_void) -> usize;
    fn ZSTD_initCStream(ctx: *mut c_void, level: c_int) -> usize;
    fn ZSTD_compressStream2(ctx: *mut c_void, out: *mut OutBuffer,
        input: *mut InBuffer, directive: c_int) -> usize;
    fn ZSTD_createDStream() -> *mut c_void;
    fn ZSTD_freeDStream(ctx: *mut c_void) -> usize;
    fn ZSTD_initDStream(ctx: *mut c_void) -> usize;
    fn ZSTD_decompressStream(ctx: *mut c_void, out: *mut OutBuffer,
        input: *mut InBuffer) -> usize;
    fn ZSTD_DCtx_setParameter(ctx: *mut c_void, param: c_int, value: c_int) -> usize;
    fn ZSTD_isError(code: usize) -> u32;
    fn ZSTD_getErrorName(code: usize) -> *const c_char;
}
fn codec_result(code: usize) -> Result<usize, String> {
    if unsafe { ZSTD_isError(code) } == 0 { return Ok(code); }
    let name = unsafe { ZSTD_getErrorName(code) };
    if name.is_null() { Err("Zstd codec error".into()) }
    else { Err(unsafe { CStr::from_ptr(name) }.to_string_lossy().into_owned()) }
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


enum Codec { Encoder(*mut c_void), Decoder(*mut c_void) }
impl Drop for Codec {
    fn drop(&mut self) {
        unsafe { match self {
            Self::Encoder(p) => { ZSTD_freeCStream(*p); }
            Self::Decoder(p) => { ZSTD_freeDStream(*p); }
        }}
    }
}
struct Step { consumed: usize, produced: usize, status: Result<bool, String> }
impl Codec {
    fn new(decoding: bool, level: u8, options: &StreamOptions<'_>, progress: StreamProgress) -> Result<Self, StreamFailure> {
        checkpoint(options, progress).map_err(|e| e.failure)?;
        let ptr = unsafe { if decoding { ZSTD_createDStream() } else { ZSTD_createCStream() } };
        if ptr.is_null() {
            return Err(StreamFailure::Format(StandardError::Codec(
                "Zstd context allocation failed".into())));
        }
        let ctx = if decoding { Self::Decoder(ptr) } else { Self::Encoder(ptr) };
        checkpoint(options, progress).map_err(|e| e.failure)?;
        let init = unsafe {
            if decoding { ZSTD_initDStream(ptr) }
            else { ZSTD_initCStream(ptr, i32::from(level)) }
        };
        codec_result(init).map_err(|s| StreamFailure::Format(StandardError::Codec(s)))?;
        if decoding {
            // Stable d_windowLogMax enum value from the pinned zstd.h.
            // Limits advertised window to 8 MiB; this is not a total RSS cap.
            checkpoint(options, progress).map_err(|e| e.failure)?;
            codec_result(unsafe { ZSTD_DCtx_setParameter(ptr, 100, 23) })
                .map_err(|s| StreamFailure::Format(StandardError::Codec(s)))?;
        }
        Ok(ctx)
    }
    fn step(&mut self, input: &[u8], output: &mut [u8], eof: bool)
        -> Result<Step, StreamFailure>
    {
        let mut i = InBuffer { src: input.as_ptr().cast(), size: input.len(), pos: 0 };
        let mut o = OutBuffer { dst: output.as_mut_ptr().cast(), size: output.len(), pos: 0 };
        // Buffers remain live and non-overlapping during each synchronous call.
        let code = unsafe { match self {
            Self::Encoder(p) => ZSTD_compressStream2(*p, &mut o, &mut i, if eof { 2 } else { 0 }),
            Self::Decoder(p) => ZSTD_decompressStream(*p, &mut o, &mut i),
        }};
        if i.pos > input.len() || o.pos > output.len() {
            return Err(StreamFailure::InvalidCodecProgress);
        }
        let status = codec_result(code).map(|hint| {
            hint == 0 && (matches!(self, Self::Decoder(_)) || eof)
        });
        Ok(Step { consumed: i.pos, produced: o.pos, status })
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
            "Zstd stream level must be 0..=9 and byte limits less than u64::MAX")), p));
    }
    checkpoint(options, p)
}
/// Encode one ordinary Zstd frame, without dictionary or asynchronous workers.
/// Level is the libzstd compression level; zero selects libzstd's default.
pub fn encode_stream<R: Read, W: Write>(
    source: &mut R, sink: &mut W, options: &StreamOptions<'_>,
) -> Result<StreamProgress, StreamError> {
    admit(options)?;
    let p = StreamProgress::default();
    let codec = Codec::new(false, options.level, options, p).map_err(|f| failed(f, p))?;
    run(codec, source, sink, options, &[], p)
}
/// Decode one ordinary Zstd frame with an advertised window of at most 8 MiB.
/// Reject every dictionary-ID field (including an explicitly zero ID).
/// Skippable, concatenated and trailing data are refused; empty input truncates.
pub fn decode_stream<R: Read, W: Write>(
    source: &mut R, sink: &mut W, options: &StreamOptions<'_>,
) -> Result<StreamProgress, StreamError> {
    admit(options)?;
    let mut p = StreamProgress::default();
    let mut header = [0u8; 5];
    let mut n = 0;
    while n < header.len() {
        let got = read_capped(source, &mut header[n..], options, &mut p)?;
        if got == 0 { return Err(failed(StreamFailure::Truncated, p)); }
        n += got;
        if n >= 4 {
            let magic = u32::from_le_bytes(header[..4].try_into().unwrap());
            if magic & 0xfffffff0 == 0x184d2a50 {
                return Err(failed(StreamFailure::Format(StandardError::Codec(
                    "Zstd skippable frames are unsupported".into())), p));
            }
            if magic != 0xfd2fb528 {
                return Err(failed(StreamFailure::Format(StandardError::Codec(
                    "invalid Zstd frame magic".into())), p));
            }
        }
    }
    if header[4] & 3 != 0 {
        return Err(failed(StreamFailure::Format(StandardError::Codec(
            "Zstd dictionary-ID fields are unsupported".into())), p));
    }
    let codec = Codec::new(true, options.level, options, p).map_err(|f| failed(f, p))?;
    run(codec, source, sink, options, &header, p)
}

#[cfg(test)]
mod count_contract {
    use super::*;
    #[test]
    fn cumulative_u64_overflow_retains_last_representable_progress() {
        let p=StreamProgress { input_read:u64::MAX,..StreamProgress::default() };
        let e=add(u64::MAX,1,p).unwrap_err();
        assert!(matches!(e.failure,StreamFailure::CounterOverflow));
        assert_eq!(e.progress,p);
    }
}
