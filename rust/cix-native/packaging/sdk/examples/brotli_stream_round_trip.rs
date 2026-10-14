// Incremental Brotli consumer example: source-checked; compilation owned by Eli.
// Use a matched cix_native SDK exposing standard_brotli_stream.
use cix_native::standard_brotli_stream::{
    decode_stream, encode_stream, StreamError, StreamOptions, StreamProgress,
};
use std::sync::atomic::AtomicBool;

fn round_trip() -> Result<(StreamProgress, StreamProgress), StreamError> {
    let plain = b"A bounded incremental Brotli consumer example.";
    let cancellation = AtomicBool::new(false);
    let encode_options = StreamOptions {
        level: 6,
        input_limit: plain.len() as u64,
        output_limit: 64 * 1024,
        cancellation: Some(&cancellation),
    };

    // Keep each sink private until success. A failure drops the partial vectors.
    // Vec capacity is additional caller memory; byte caps do not bound total RSS.
    let mut source = plain.as_slice();
    let mut encoded = Vec::new();
    let encoded_progress = encode_stream(&mut source, &mut encoded, &encode_options)?;

    let decode_options = StreamOptions {
        level: 6,
        input_limit: encoded.len() as u64,
        output_limit: plain.len() as u64,
        cancellation: Some(&cancellation),
    };
    let mut compressed_source = encoded.as_slice();
    let mut restored = Vec::new();
    let decoded_progress =
        decode_stream(&mut compressed_source, &mut restored, &decode_options)?;

    assert_eq!(restored.as_slice(), plain.as_slice());
    assert!(source.is_empty() && compressed_source.is_empty());
    assert_eq!(encoded_progress.input_read, plain.len() as u64);
    assert_eq!(encoded_progress.input_consumed, plain.len() as u64);
    assert_eq!(encoded_progress.output_written, encoded.len() as u64);
    assert_eq!(decoded_progress.input_read, encoded.len() as u64);
    assert_eq!(decoded_progress.input_consumed, encoded.len() as u64);
    assert_eq!(decoded_progress.output_written, plain.len() as u64);
    Ok((encoded_progress, decoded_progress))
}

fn main() {
    match round_trip() {
        Ok((encoded, decoded)) => {
            eprintln!(
                "encoded {} bytes; restored {} bytes",
                encoded.output_written, decoded.output_written
            );
        }
        Err(error) => {
            // Report the failure and progress, never publish a partial sink.
            eprintln!("Brotli stream failed: {:?}; {:?}", error.failure, error.progress);
            std::process::exit(1);
        }
    }
}
