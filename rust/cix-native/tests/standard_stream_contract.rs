use cix_native::{
    standard_formats::{self, StandardFormat, StandardOptions},
    standard_stream::{
        decode_stream, encode_stream, IoStage, StreamFailure, StreamOptions,
        SCRATCH_BYTES,
    },
};
use std::{
    io::{self, Cursor, Read, Write},
    sync::atomic::AtomicBool,
};

const FORMATS: [StandardFormat; 3] = [
    StandardFormat::Gzip,
    StandardFormat::Zlib,
    StandardFormat::Deflate,
];

fn options(input: u64, output: u64) -> StreamOptions<'static> {
    StreamOptions {
        level: 6,
        input_limit: input,
        output_limit: output,
        cancellation: None,
    }
}

fn one_shot_options(output: usize) -> StandardOptions {
    StandardOptions {
        level: 6,
        output_limit: output.max(1),
        memory_limit: 8 << 20,
    }
}

fn frame(format: StandardFormat, input: &[u8]) -> Vec<u8> {
    standard_formats::encode(
        format,
        input,
        &one_shot_options(input.len().saturating_add(1024)),
    )
    .unwrap()
}

struct ShortRead<'a> {
    bytes: &'a [u8],
    position: usize,
    step: usize,
    largest_request: usize,
    interrupt_once: bool,
}

impl Read for ShortRead<'_> {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        self.largest_request = self.largest_request.max(buffer.len());
        if self.interrupt_once {
            self.interrupt_once = false;
            return Err(io::Error::new(io::ErrorKind::Interrupted, "retry read"));
        }
        let count = buffer
            .len()
            .min(self.step)
            .min(self.bytes.len() - self.position);
        buffer[..count]
            .copy_from_slice(&self.bytes[self.position..self.position + count]);
        self.position += count;
        Ok(count)
    }
}

fn reader(bytes: &[u8]) -> ShortRead<'_> {
    ShortRead {
        bytes,
        position: 0,
        step: 3,
        largest_request: 0,
        interrupt_once: true,
    }
}

#[derive(Default)]
struct ShortWrite {
    bytes: Vec<u8>,
    step: usize,
    largest_request: usize,
    flushes: usize,
    fail_after: Option<usize>,
    fail_flush: bool,
    interrupt_once: bool,
}

impl Write for ShortWrite {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.largest_request = self.largest_request.max(bytes.len());
        if self.interrupt_once {
            self.interrupt_once = false;
            return Err(io::Error::new(io::ErrorKind::Interrupted, "retry write"));
        }
        let remaining = self
            .fail_after
            .map_or(usize::MAX, |limit| limit.saturating_sub(self.bytes.len()));
        if remaining == 0 {
            return Err(io::Error::other("selected sink failure"));
        }
        let count = bytes.len().min(self.step).min(remaining);
        self.bytes.extend_from_slice(&bytes[..count]);
        Ok(count)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.flushes += 1;
        if self.fail_flush {
            Err(io::Error::other("selected flush failure"))
        } else {
            Ok(())
        }
    }
}

fn writer() -> ShortWrite {
    ShortWrite {
        step: 2,
        interrupt_once: true,
        ..ShortWrite::default()
    }
}

#[test]
fn irregular_io_restores_and_preserves_public_one_shot_interoperability() {
    let binary: Vec<u8> = (0..3 * SCRATCH_BYTES + 17)
        .map(|index| ((index * 73 + index / 19) % 256) as u8)
        .collect();
    for format in FORMATS {
        for input in [&[][..], binary.as_slice()] {
            let mut source = reader(input);
            let mut sink = writer();
            let progress = encode_stream(
                format,
                &mut source,
                &mut sink,
                &options(input.len() as u64, 1 << 20),
            )
            .unwrap();
            assert_eq!(progress.input_read, input.len() as u64);
            assert_eq!(progress.input_consumed, input.len() as u64);
            assert_eq!(progress.output_produced, sink.bytes.len() as u64);
            assert_eq!(progress.output_written, sink.bytes.len() as u64);
            assert_eq!(sink.flushes, 1);
            assert!(source.largest_request <= SCRATCH_BYTES);
            assert!(sink.largest_request <= SCRATCH_BYTES);
            let archive = sink.bytes;
            assert_eq!(
                standard_formats::decode(
                    format,
                    &archive,
                    &one_shot_options(input.len()),
                )
                .unwrap(),
                input,
            );
            for archive in [archive, frame(format, input)] {
                let mut source = reader(&archive);
                let mut sink = writer();
                let progress = decode_stream(
                    format,
                    &mut source,
                    &mut sink,
                    &options(archive.len() as u64, input.len() as u64),
                )
                .unwrap();
                assert_eq!(sink.bytes, input);
                assert_eq!(progress.input_read, archive.len() as u64);
                assert_eq!(progress.input_consumed, archive.len() as u64);
                assert_eq!(progress.output_produced, input.len() as u64);
                assert_eq!(progress.output_written, input.len() as u64);
                assert_eq!(sink.flushes, 1);
                assert!(source.largest_request <= SCRATCH_BYTES);
                assert!(sink.largest_request <= SCRATCH_BYTES);
            }
        }
    }
}

#[test]
fn input_limit_probe_counts_one_extra_byte_without_feeding_it_to_codec() {
    let mut source = reader(b"abcd");
    let mut sink = writer();
    let error = encode_stream(
        StandardFormat::Deflate,
        &mut source,
        &mut sink,
        &options(3, 1024),
    )
    .unwrap_err();
    assert!(matches!(error.failure, StreamFailure::InputLimit));
    assert_eq!(error.progress.input_read, 4);
    assert!(error.progress.input_consumed <= 3);
    assert_eq!(source.position, 4);
    assert!(error.progress.output_written <= 1024);
    assert_eq!(sink.flushes, 0);
}

#[test]
fn exact_zero_and_overflow_output_caps_do_not_allow_an_extra_write() {
    for format in FORMATS {
        for input in [&[][..], &b"exact output boundary"[..]] {
            let archive = frame(format, input);
            let mut source = reader(&archive);
            let mut sink = writer();
            let progress = decode_stream(
                format,
                &mut source,
                &mut sink,
                &options(archive.len() as u64, input.len() as u64),
            )
            .unwrap();
            assert_eq!(sink.bytes, input);
            assert_eq!(progress.output_written, input.len() as u64);
            assert_eq!(sink.flushes, 1);

            if !input.is_empty() {
                let cap = input.len() as u64 - 1;
                let mut source = reader(&archive);
                let mut sink = writer();
                let error = decode_stream(
                    format,
                    &mut source,
                    &mut sink,
                    &options(archive.len() as u64, cap),
                )
                .unwrap_err();
                assert!(matches!(error.failure, StreamFailure::OutputLimit));
                assert!(error.progress.output_produced > cap);
                assert!(error.progress.output_written <= cap);
                assert!(sink.bytes.len() as u64 <= cap);
                assert_eq!(sink.flushes, 0);
            }
        }

        let mut source = reader(&[]);
        let mut sink = writer();
        let error = encode_stream(
            format,
            &mut source,
            &mut sink,
            &options(0, 0),
        )
        .unwrap_err();
        assert!(matches!(error.failure, StreamFailure::OutputLimit));
        assert!(sink.bytes.is_empty());
        assert_eq!(sink.flushes, 0);
    }
}

#[test]
fn truncated_trailing_and_concatenated_streams_refuse_without_final_flush() {
    let input = b"trailer and trailing policy";
    for format in FORMATS {
        let archive = frame(format, input);
        let truncated = archive[..archive.len() - 1].to_vec();
        let mut trailing = archive.clone();
        trailing.push(0x7f);
        let mut concatenated = archive.clone();
        concatenated.extend_from_slice(&archive);
        for (case, bytes) in [
            (0, truncated),
            (1, trailing),
            (2, concatenated),
        ] {
            let mut source = reader(&bytes);
            let mut sink = writer();
            let error = decode_stream(
                format,
                &mut source,
                &mut sink,
                &options(bytes.len() as u64, 1024),
            )
            .unwrap_err();
            if case == 0 {
                assert!(matches!(
                    error.failure,
                    StreamFailure::Truncated | StreamFailure::Format(_),
                ));
            } else {
                assert!(matches!(error.failure, StreamFailure::TrailingData));
            }
            assert_eq!(sink.flushes, 0);
        }
    }
}

#[test]
fn gzip_optional_headers_crc_and_trailer_are_checked() {
    let input = b"gzip optional fields";
    let original = frame(StandardFormat::Gzip, input);
    assert_eq!(original[3], 0);
    let mut archive = original[..10].to_vec();
    // FHCRC, FEXTRA, FNAME and FCOMMENT.
    archive[3] = 0x1e;
    archive.extend_from_slice(&3_u16.to_le_bytes());
    archive.extend_from_slice(b"xyz");
    archive.extend_from_slice(b"name\0");
    archive.extend_from_slice(b"comment\0");
    let crc_offset = archive.len();
    let header_crc = crc32fast::hash(&archive) as u16;
    archive.extend_from_slice(&header_crc.to_le_bytes());
    archive.extend_from_slice(&original[10..]);

    let mut source = reader(&archive);
    let mut sink = writer();
    decode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &options(archive.len() as u64, input.len() as u64),
    )
    .unwrap();
    assert_eq!(sink.bytes, input);
    assert_eq!(sink.flushes, 1);

    for offset in [crc_offset, archive.len() - 8] {
        let mut corrupted = archive.clone();
        corrupted[offset] ^= 1;
        let mut source = reader(&corrupted);
        let mut sink = writer();
        let error = decode_stream(
            StandardFormat::Gzip,
            &mut source,
            &mut sink,
            &options(corrupted.len() as u64, 1024),
        )
        .unwrap_err();
        assert!(matches!(error.failure, StreamFailure::Format(_)));
        assert_eq!(sink.flushes, 0);
    }

    let mut incomplete = original[..10].to_vec();
    incomplete[3] = 0x08;
    incomplete.extend_from_slice(b"unterminated-name");
    let mut source = reader(&incomplete);
    let mut sink = writer();
    assert!(decode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &options(incomplete.len() as u64, 1024),
    )
    .is_err());
    assert_eq!(sink.flushes, 0);
}

#[test]
fn sink_and_final_flush_failures_report_partial_output_without_success() {
    let input = b"sink failure and explicit final flush";
    let archive = frame(StandardFormat::Gzip, input);
    let mut source = reader(&archive);
    let mut sink = ShortWrite {
        fail_after: Some(5),
        ..writer()
    };
    let error = decode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &options(archive.len() as u64, 1024),
    )
    .unwrap_err();
    assert!(matches!(
        error.failure,
        StreamFailure::Io { stage: IoStage::Write, .. },
    ));
    assert_eq!(error.progress.output_written, 5);
    assert_eq!(sink.bytes, input[..5]);
    assert_eq!(sink.flushes, 0);

    let mut source = reader(&archive);
    let mut sink = ShortWrite {
        fail_flush: true,
        ..writer()
    };
    let error = decode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &options(archive.len() as u64, input.len() as u64),
    )
    .unwrap_err();
    assert!(matches!(
        error.failure,
        StreamFailure::Io { stage: IoStage::Flush, .. },
    ));
    assert_eq!(error.progress.output_written, input.len() as u64);
    assert_eq!(sink.bytes, input);
    assert_eq!(sink.flushes, 1);
}

#[test]
fn source_error_and_zero_write_report_provider_failures() {
    struct BrokenRead;
    impl Read for BrokenRead {
        fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
            Err(io::Error::other("selected source failure"))
        }
    }
    let mut source = BrokenRead;
    let mut sink = writer();
    let error = encode_stream(
        StandardFormat::Deflate,
        &mut source,
        &mut sink,
        &options(64, 1024),
    )
    .unwrap_err();
    assert!(matches!(
        error.failure,
        StreamFailure::Io { stage: IoStage::Read, .. },
    ));
    assert_eq!(error.progress.input_read, 0);
    assert_eq!(sink.flushes, 0);

    let archive = frame(StandardFormat::Gzip, b"nonempty");
    let mut source = reader(&archive);
    let mut sink = ShortWrite {
        step: 0,
        ..writer()
    };
    let error = decode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &options(archive.len() as u64, 1024),
    )
    .unwrap_err();
    assert!(matches!(
        &error.failure,
        StreamFailure::Io { stage: IoStage::Write, error }
            if error.kind() == io::ErrorKind::WriteZero,
    ));
    assert_eq!(error.progress.output_written, 0);
    assert_eq!(sink.flushes, 0);
}

#[test]
fn unsupported_invalid_and_precancelled_options_do_not_touch_providers() {
    let mut source = Cursor::new(b"bytes");
    let mut sink = writer();
    let error = encode_stream(
        StandardFormat::Bzip2,
        &mut source,
        &mut sink,
        &options(5, 1024),
    )
    .unwrap_err();
    assert!(matches!(
        error.failure,
        StreamFailure::UnsupportedFormat(StandardFormat::Bzip2),
    ));
    assert_eq!(source.position(), 0);
    assert!(sink.bytes.is_empty());

    let mut selected = options(5, 1024);
    selected.level = 10;
    assert!(encode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &selected,
    )
    .is_err());
    assert_eq!(source.position(), 0);

    let cancelled = AtomicBool::new(true);
    // Construct directly: this is a local borrow, not options()'s 'static.
    let selected = StreamOptions {
        level: 6,
        input_limit: 5,
        output_limit: 1024,
        cancellation: Some(&cancelled),
    };
    let error = encode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &selected,
    )
    .unwrap_err();
    assert!(matches!(error.failure, StreamFailure::Cancelled));
    assert_eq!(source.position(), 0);
    assert!(sink.bytes.is_empty());
    assert_eq!(sink.flushes, 0);
}

#[test]
fn invalid_read_count_is_refused_without_counter_fabrication() {
    struct InvalidRead;
    impl Read for InvalidRead {
        fn read(&mut self, bytes: &mut [u8]) -> io::Result<usize> {
            // Deliberately violates Read's reported-count contract.
            Ok(bytes.len() + 1)
        }
    }
    let mut source = InvalidRead;
    let mut sink = writer();
    let error = encode_stream(
        StandardFormat::Deflate,
        &mut source,
        &mut sink,
        &options(64, 1024),
    )
    .unwrap_err();
    assert!(matches!(
        error.failure,
        StreamFailure::InvalidIoCount(IoStage::Read),
    ));
    assert_eq!(error.progress.input_read, 0);
    assert_eq!(error.progress.input_consumed, 0);
    assert_eq!(sink.flushes, 0);
}

#[test]
fn invalid_write_count_is_refused_without_counter_fabrication() {
    #[derive(Default)]
    struct InvalidWrite {
        flushes: usize,
    }
    impl Write for InvalidWrite {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            // Deliberately violates Write's reported-count contract.
            Ok(bytes.len() + 1)
        }
        fn flush(&mut self) -> io::Result<()> {
            self.flushes += 1;
            Ok(())
        }
    }
    let input = b"invalid counts";
    let mut source = Cursor::new(input);
    let mut sink = InvalidWrite::default();
    let error = encode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &options(input.len() as u64, 1024),
    )
    .unwrap_err();
    assert!(matches!(
        error.failure,
        StreamFailure::InvalidIoCount(IoStage::Write),
    ));
    assert_eq!(error.progress.output_written, 0);
    assert!(error.progress.output_produced > 0);
    assert_eq!(sink.flushes, 0);
}

#[test]
fn exact_cap_trailing_byte_prioritizes_input_limit() {
    let input = b"bounded trailing";
    for format in FORMATS {
        let archive = frame(format, input);
        assert!(archive.len() + 1 < SCRATCH_BYTES);
        let mut trailing = archive.clone();
        trailing.push(0x7f);

        // The first read is limited to exactly the member. Its following byte
        // is the permitted excess probe, and InputLimit takes precedence.
        let mut source = Cursor::new(&trailing);
        let mut sink = writer();
        let error = decode_stream(
            format,
            &mut source,
            &mut sink,
            &options(archive.len() as u64, input.len() as u64),
        )
        .unwrap_err();
        assert!(matches!(error.failure, StreamFailure::InputLimit));
        assert_eq!(error.progress.input_read, archive.len() as u64 + 1);
        assert_eq!(error.progress.input_consumed, archive.len() as u64);
        assert_eq!(error.progress.output_written, input.len() as u64);
        assert_eq!(sink.bytes, input);
        assert_eq!(sink.flushes, 0);

        // An in-budget trailing byte already buffered is TrailingData.
        let mut source = Cursor::new(&trailing);
        let mut sink = writer();
        let error = decode_stream(
            format,
            &mut source,
            &mut sink,
            &options(trailing.len() as u64, input.len() as u64),
        )
        .unwrap_err();
        assert!(matches!(error.failure, StreamFailure::TrailingData));
        assert_eq!(error.progress.input_read, trailing.len() as u64);
        assert_eq!(error.progress.input_consumed, archive.len() as u64);
        assert_eq!(error.progress.output_written, input.len() as u64);
        assert_eq!(sink.flushes, 0);

        // The same in-budget trailing byte found by require_eof's separate
        // one-byte read has the same TrailingData result.
        let mut source = ShortRead {
            bytes: &trailing,
            position: 0,
            step: archive.len(),
            largest_request: 0,
            interrupt_once: false,
        };
        let mut sink = writer();
        let error = decode_stream(
            format,
            &mut source,
            &mut sink,
            &options(trailing.len() as u64, input.len() as u64),
        )
        .unwrap_err();
        assert!(matches!(error.failure, StreamFailure::TrailingData));
        assert_eq!(error.progress.input_read, trailing.len() as u64);
        assert_eq!(error.progress.input_consumed, archive.len() as u64);
        assert_eq!(error.progress.output_written, input.len() as u64);
        assert_eq!(sink.flushes, 0);
    }
}

#[test]
fn cancellation_after_a_successful_partial_sink_write_stops_at_next_checkpoint() {
    struct CancellingWriter<'a> {
        bytes: Vec<u8>,
        writes: usize,
        flushes: usize,
        cancelled: &'a AtomicBool,
    }
    impl Write for CancellingWriter<'_> {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            assert!(!bytes.is_empty());
            self.bytes.push(bytes[0]);
            self.writes += 1;
            self.cancelled
                .store(true, std::sync::atomic::Ordering::Release);
            Ok(1)
        }
        fn flush(&mut self) -> io::Result<()> {
            self.flushes += 1;
            Ok(())
        }
    }

    let cancelled = AtomicBool::new(false);
    let mut source = Cursor::new(b"cancellation after partial sink progress");
    let mut sink = CancellingWriter {
        bytes: Vec::new(),
        writes: 0,
        flushes: 0,
        cancelled: &cancelled,
    };
    let selected = StreamOptions {
        level: 6,
        input_limit: 1024,
        output_limit: 1024,
        cancellation: Some(&cancelled),
    };
    let error = encode_stream(
        StandardFormat::Gzip,
        &mut source,
        &mut sink,
        &selected,
    )
    .unwrap_err();
    assert!(matches!(error.failure, StreamFailure::Cancelled));
    assert_eq!(sink.writes, 1);
    assert_eq!(sink.bytes.len(), 1);
    assert_eq!(sink.flushes, 0);
    assert_eq!(error.progress.output_written, 1);
    assert!(error.progress.output_produced > error.progress.output_written);
}
