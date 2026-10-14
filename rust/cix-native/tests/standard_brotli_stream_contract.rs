use cix_native::standard_brotli_stream::{
    decode_stream, encode_stream, IoStage, StreamFailure, StreamOptions, StreamProgress,
};
use cix_native::standard_formats::{self, StandardError, StandardFormat, StandardOptions};
use std::io::{self, Read, Write};
use std::sync::atomic::{AtomicBool, Ordering};

fn options() -> StreamOptions<'static> {
    StreamOptions { level: 6, input_limit: 1 << 20, output_limit: 1 << 20, cancellation: None }
}
fn fixture() -> Vec<u8> {
    (0..32771).map(|i| ((i * 31 + (i / 17) * 7) % 251) as u8).collect()
}
fn frame(input: &[u8]) -> Vec<u8> {
    let mut source = input;
    let mut output = Vec::new();
    encode_stream(&mut source, &mut output, &options()).unwrap();
    output
}
struct ShortRead<'a> { bytes: &'a [u8], width: usize, interrupt: bool }
impl Read for ShortRead<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        if self.interrupt {
            self.interrupt = false;
            return Err(io::ErrorKind::Interrupted.into());
        }
        let n = out.len().min(self.width).min(self.bytes.len());
        out[..n].copy_from_slice(&self.bytes[..n]);
        self.bytes = &self.bytes[n..];
        Ok(n)
    }
}
struct ShortWrite { bytes: Vec<u8>, width: usize, interrupt: bool, flush_interrupt: bool, flushed: bool }
impl Write for ShortWrite {
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        if self.interrupt {
            self.interrupt = false;
            return Err(io::ErrorKind::Interrupted.into());
        }
        let n = input.len().min(self.width);
        self.bytes.extend_from_slice(&input[..n]);
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        if self.flush_interrupt {
            self.flush_interrupt = false;
            return Err(io::ErrorKind::Interrupted.into());
        }
        self.flushed = true;
        Ok(())
    }
}
struct NeverIo;
impl Read for NeverIo {
    fn read(&mut self, _: &mut [u8]) -> io::Result<usize> { panic!("unexpected read"); }
}
impl Write for NeverIo {
    fn write(&mut self, _: &[u8]) -> io::Result<usize> { panic!("unexpected write"); }
    fn flush(&mut self) -> io::Result<()> { panic!("unexpected flush"); }
}
struct BadRead;
impl Read for BadRead {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> { Ok(out.len() + 1) }
}
enum WriteCase { Invalid, Zero, FailAfterThree, FlushFail }
struct FaultWrite { case: WriteCase, bytes: Vec<u8> }
impl Write for FaultWrite {
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        match self.case {
            WriteCase::Invalid => Ok(input.len() + 1),
            WriteCase::Zero => Ok(0),
            WriteCase::FailAfterThree => {
                if self.bytes.len() == 3 { return Err(io::ErrorKind::BrokenPipe.into()); }
                let n = input.len().min(3 - self.bytes.len());
                self.bytes.extend_from_slice(&input[..n]);
                Ok(n)
            }
            WriteCase::FlushFail => {
                self.bytes.extend_from_slice(input);
                Ok(input.len())
            }
        }
    }
    fn flush(&mut self) -> io::Result<()> {
        if matches!(self.case, WriteCase::FlushFail) { Err(io::ErrorKind::BrokenPipe.into()) }
        else { Ok(()) }
    }
}
struct CancelAfterRead<'a> { bytes: &'a [u8], flag: &'a AtomicBool }
impl Read for CancelAfterRead<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        let n = out.len().min(self.bytes.len()).min(17);
        out[..n].copy_from_slice(&self.bytes[..n]);
        self.bytes = &self.bytes[n..];
        self.flag.store(true, Ordering::Release);
        Ok(n)
    }
}

#[test]
fn borrowed_irregular_io_round_trip_and_stock_cross_decode() {
    let input = fixture();
    let mut source = ShortRead { bytes: &input, width: 7, interrupt: true };
    let mut sink = ShortWrite { bytes: Vec::new(), width: 3, interrupt: true,
        flush_interrupt: true, flushed: false };
    let encoded = encode_stream(&mut source, &mut sink, &options()).unwrap();
    assert_eq!(encoded.input_read, input.len() as u64);
    assert_eq!(encoded.input_consumed, input.len() as u64);
    assert_eq!(encoded.output_produced, sink.bytes.len() as u64);
    assert_eq!(encoded.output_written, sink.bytes.len() as u64);
    assert!(source.bytes.is_empty() && sink.flushed);
    // Existing one-shot admission estimates the Brotli fallback workspace at
    // 512 MiB. This explicit budget is an admission parameter, not measured RSS.
    let stock = StandardOptions { level: 6, output_limit: 1 << 20, memory_limit: 768 << 20 };
    assert_eq!(standard_formats::decode(StandardFormat::Brotli, &sink.bytes, &stock).unwrap(), input);
    let stock_frame = standard_formats::encode(StandardFormat::Brotli, &input, &stock).unwrap();
    for encoded_bytes in [&sink.bytes, &stock_frame] {
        let mut source = ShortRead { bytes: encoded_bytes, width: 31, interrupt: true };
        let mut restored = ShortWrite { bytes: Vec::new(), width: 3, interrupt: true,
            flush_interrupt: true, flushed: false };
        let progress = decode_stream(&mut source, &mut restored, &options()).unwrap();
        assert_eq!(restored.bytes, input);
        assert!(source.bytes.is_empty() && restored.flushed);
        assert_eq!(progress.input_read, encoded_bytes.len() as u64);
        assert_eq!(progress.input_consumed, encoded_bytes.len() as u64);
        assert_eq!(progress.output_produced, input.len() as u64);
        assert_eq!(progress.output_written, input.len() as u64);
    }
}

#[test]
fn empty_stream_truncation_and_strict_single_stream() {
    let empty = frame(&[]);
    assert!(!empty.is_empty());
    let mut source = empty.as_slice();
    let mut restored = Vec::new();
    let mut zero = options();
    zero.output_limit = 0;
    let progress = decode_stream(&mut source, &mut restored, &zero).unwrap();
    assert_eq!(progress.output_written, 0);
    assert_eq!(progress.input_consumed, empty.len() as u64);
    assert!(restored.is_empty());
    let mut source = &[][..];
    let error = decode_stream(&mut source, &mut restored, &options()).unwrap_err();
    assert!(matches!(error.failure, StreamFailure::Truncated));
    let encoded = frame(b"nonempty single-stream Brotli fixture");
    for n in 0..encoded.len() {
        let mut source = &encoded[..n];
        let mut output = Vec::new();
        assert!(decode_stream(&mut source, &mut output, &options()).is_err(), "prefix {n}");
    }
    for trailing in [vec![0], empty] {
        let mut joined = encoded.clone();
        joined.extend_from_slice(&trailing);
        let mut source = joined.as_slice();
        let mut output = Vec::new();
        let error = decode_stream(&mut source, &mut output, &options()).unwrap_err();
        assert!(matches!(error.failure, StreamFailure::TrailingData));
    }
}

#[test]
fn byte_limits_and_invalid_options() {
    let input = fixture();
    let encoded = frame(&input);
    let mut opts = options();
    opts.input_limit = input.len() as u64 - 1;
    let mut source = input.as_slice();
    let mut sink = Vec::new();
    let error = encode_stream(&mut source, &mut sink, &opts).unwrap_err();
    assert!(matches!(error.failure, StreamFailure::InputLimit));
    assert_eq!(error.progress.input_read, input.len() as u64);
    assert!(error.progress.input_consumed <= opts.input_limit);
    opts = options();
    opts.output_limit = 0;
    let mut source = input.as_slice();
    let mut sink = Vec::new();
    let error = encode_stream(&mut source, &mut sink, &opts).unwrap_err();
    assert!(matches!(error.failure, StreamFailure::OutputLimit));
    assert_eq!(error.progress.output_written, 0);
    assert!(sink.is_empty());
    opts = options();
    opts.output_limit = input.len() as u64 - 1;
    let mut source = encoded.as_slice();
    let mut sink = Vec::new();
    let error = decode_stream(&mut source, &mut sink, &opts).unwrap_err();
    assert!(matches!(error.failure, StreamFailure::OutputLimit));
    assert!(error.progress.output_written <= opts.output_limit);
    assert_eq!(error.progress.output_written, sink.len() as u64);
    opts = options();
    opts.input_limit = input.len() as u64;
    opts.output_limit = encoded.len() as u64;
    let mut source = input.as_slice();
    let mut sink = Vec::new();
    let p = encode_stream(&mut source, &mut sink, &opts).unwrap();
    assert_eq!(p.input_read, input.len() as u64);
    assert_eq!(sink, encoded);
    opts.input_limit = encoded.len() as u64;
    opts.output_limit = input.len() as u64;
    let mut source = encoded.as_slice();
    let mut sink = Vec::new();
    let p = decode_stream(&mut source, &mut sink, &opts).unwrap();
    assert_eq!(p.input_read, encoded.len() as u64);
    assert_eq!(sink, input);
    for (level, input_limit, output_limit) in [(10, 1, 1), (6, u64::MAX, 1), (6, 1, u64::MAX)] {
        let opts = StreamOptions { level, input_limit, output_limit, cancellation: None };
        for decoding in [false, true] {
            let mut source = NeverIo;
            let mut sink = NeverIo;
            let error = if decoding { decode_stream(&mut source, &mut sink, &opts) }
                else { encode_stream(&mut source, &mut sink, &opts) }.unwrap_err();
            assert!(matches!(error.failure, StreamFailure::Format(StandardError::InvalidOptions(_))));
            assert_eq!(error.progress, StreamProgress::default());
        }
    }
}

#[test]
fn partial_io_invalid_counts_zero_write_and_flush_failure_keep_progress() {
    let input = fixture();
    let mut source = BadRead;
    let mut sink = Vec::new();
    let error = encode_stream(&mut source, &mut sink, &options()).unwrap_err();
    assert!(matches!(error.failure, StreamFailure::InvalidIoCount(IoStage::Read)));
    assert_eq!(error.progress.input_read, 0);
    assert_eq!(error.progress.input_consumed, 0);
    for case in [WriteCase::Invalid, WriteCase::Zero, WriteCase::FailAfterThree, WriteCase::FlushFail] {
        let mut source = input.as_slice();
        let mut sink = FaultWrite { case, bytes: Vec::new() };
        let error = encode_stream(&mut source, &mut sink, &options()).unwrap_err();
        assert_eq!(error.progress.output_written, sink.bytes.len() as u64);
        match sink.case {
            WriteCase::Invalid => {
                assert!(matches!(error.failure, StreamFailure::InvalidIoCount(IoStage::Write)));
                assert_eq!(error.progress.output_written, 0);
            }
            WriteCase::Zero => {
                assert!(matches!(error.failure, StreamFailure::Io { stage: IoStage::Write, ref error }
                    if error.kind() == io::ErrorKind::WriteZero));
                assert_eq!(error.progress.output_written, 0);
            }
            WriteCase::FailAfterThree => {
                assert!(matches!(error.failure, StreamFailure::Io { stage: IoStage::Write, .. }));
                assert_eq!(error.progress.output_written, 3);
            }
            WriteCase::FlushFail => {
                assert!(matches!(error.failure, StreamFailure::Io { stage: IoStage::Flush, .. }));
                assert_eq!(error.progress.output_produced, sink.bytes.len() as u64);
                let mut encoded = sink.bytes.as_slice();
                let mut restored = Vec::new();
                decode_stream(&mut encoded, &mut restored, &options()).unwrap();
                assert_eq!(restored, input);
            }
        }
    }
}

#[test]
fn cancellation_before_calls_and_after_successful_read() {
    let flag = AtomicBool::new(true);
    let opts = StreamOptions { cancellation: Some(&flag), ..options() };
    for decoding in [false, true] {
        let mut source = NeverIo;
        let mut sink = NeverIo;
        let error = if decoding { decode_stream(&mut source, &mut sink, &opts) }
            else { encode_stream(&mut source, &mut sink, &opts) }.unwrap_err();
        assert!(matches!(error.failure, StreamFailure::Cancelled));
        assert_eq!(error.progress, StreamProgress::default());
    }
    for decoding in [false, true] {
        flag.store(false, Ordering::Release);
        let input = if decoding { frame(b"cancel after read") } else { fixture() };
        let mut source = CancelAfterRead { bytes: &input, flag: &flag };
        let mut sink = Vec::new();
        let error = if decoding { decode_stream(&mut source, &mut sink, &opts) }
            else { encode_stream(&mut source, &mut sink, &opts) }.unwrap_err();
        assert!(matches!(error.failure, StreamFailure::Cancelled));
        assert_eq!(error.progress.input_read, 17_u64.min(input.len() as u64));
        assert_eq!(error.progress.input_consumed, 0);
        assert_eq!(error.progress.output_written, sink.len() as u64);
    }
}

#[test]
fn malformed_stream_is_rejected() {
    let mut source = &[0xff_u8; 32][..];
    let mut sink = Vec::new();
    let error = decode_stream(&mut source, &mut sink, &options()).unwrap_err();
    assert!(matches!(error.failure, StreamFailure::Format(StandardError::Codec(_))
        | StreamFailure::Truncated));
    assert_eq!(error.progress.output_written, sink.len() as u64);
}
