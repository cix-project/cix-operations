//! Independent application of the installed crate's public independent-block API.
use cix_native::core::incremental_io::EncoderWriter;
use cix_native::core::incremental_read::DecoderReader;
use cix_native::core::{NativeOptions, NativeProfile};
use std::io::{self, Read, Write};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc,
};

fn require(ok: bool, message: &str) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::other(message))
    }
}
fn refused<T>(result: io::Result<T>, name: &str) -> io::Result<()> {
    require(result.is_err(), name)?;
    println!("PASS {name}");
    Ok(())
}
fn options() -> NativeOptions {
    NativeOptions {
        profile: NativeProfile::Fast,
        workers: 1,
        memory_limit: 32 << 20,
        output_limit: 1 << 20,
        ..Default::default()
    }
}
struct Source<'a> {
    data: &'a [u8],
    at: usize,
    fragment: usize,
    fail: bool,
    cancel: Option<Arc<AtomicBool>>,
    interrupted: bool,
}
impl<'a> Source<'a> {
    fn new(data: &'a [u8], fragment: usize) -> Self {
        Self {
            data,
            at: 0,
            fragment,
            fail: false,
            cancel: None,
            interrupted: false,
        }
    }
}
impl Read for Source<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        if self.interrupted {
            self.interrupted = false;
            return Err(io::Error::from(io::ErrorKind::Interrupted));
        }
        if self.fail {
            return Err(io::Error::other("injected source error"));
        }
        let n = out.len().min(self.fragment).min(self.data.len() - self.at);
        out[..n].copy_from_slice(&self.data[self.at..self.at + n]);
        self.at += n;
        if n != 0 {
            if let Some(token) = &self.cancel {
                token.store(true, Ordering::Release);
            }
        }
        Ok(n)
    }
}
struct Sink {
    bytes: Vec<u8>,
    fragment: usize,
    cap: usize,
    fail: bool,
    flush_fail: bool,
    flushed: bool,
}
impl Sink {
    fn new(fragment: usize) -> Self {
        Self {
            bytes: Vec::new(),
            fragment,
            cap: 1 << 20,
            fail: false,
            flush_fail: false,
            flushed: false,
        }
    }
}
impl Write for Sink {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if self.fail {
            return Err(io::Error::other("injected sink error"));
        }
        let n = bytes.len().min(self.fragment);
        if n > self.cap - self.bytes.len() {
            return Err(io::Error::other("sink byte cap"));
        }
        self.bytes.extend_from_slice(&bytes[..n]);
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        if self.flush_fail {
            return Err(io::Error::other("injected flush error"));
        }
        self.flushed = true;
        Ok(())
    }
}
fn copy_bounded<R: Read, W: Write>(source: &mut R, sink: &mut W, limit: usize) -> io::Result<()> {
    let mut scratch = [0; 257];
    let mut count = 0usize;
    loop {
        let n = match source.read(&mut scratch) {
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            other => other?,
        };
        if n == 0 {
            return Ok(());
        }
        if n > limit - count {
            return Err(io::Error::other("input byte cap"));
        }
        count += n;
        sink.write_all(&scratch[..n])?;
    }
}
fn encode<R: Read, W: Write>(
    source: &mut R,
    sink: &mut W,
    o: NativeOptions,
    limit: usize,
) -> io::Result<()> {
    let mut scratch = [0; 127];
    let mut encoder = EncoderWriter::new(sink, o, &mut scratch)?;
    copy_bounded(source, &mut encoder, limit)?;
    encoder.finish()?;
    Ok(())
}
fn decode<R: Read, W: Write>(source: &mut R, sink: &mut W, o: NativeOptions) -> io::Result<()> {
    let mut scratch = [0; 113];
    let mut decoder = DecoderReader::new(source, o, &mut scratch)?;
    copy_bounded(&mut decoder, sink, 1 << 20)?;
    sink.flush()
}
fn archive(input: &[u8]) -> io::Result<Vec<u8>> {
    let mut source = Source::new(input, 7);
    source.interrupted = true;
    let mut sink = Sink::new(3);
    encode(&mut source, &mut sink, options(), input.len())?;
    require(sink.flushed, "encode finish did not flush")?;
    Ok(sink.bytes)
}
fn restore(input: &[u8], o: NativeOptions) -> io::Result<Vec<u8>> {
    let mut source = Source::new(input, 11);
    source.interrupted = true;
    let mut sink = Sink::new(1);
    decode(&mut source, &mut sink, o)?;
    require(sink.flushed, "decode completion did not flush")?;
    Ok(sink.bytes)
}
fn save(root: &std::path::Path, name: &str, input: &[u8], data: &[u8]) -> io::Result<()> {
    std::fs::write(root.join(format!("{name}.input")), input)?;
    std::fs::write(root.join(format!("{name}.cix")), data)
}
fn main() -> io::Result<()> {
    let root = std::env::args_os()
        .nth(1)
        .ok_or_else(|| io::Error::other("pass owned fixture directory"))?;
    let root = std::path::PathBuf::from(root);
    std::fs::create_dir_all(&root)?;
    let inputs = [
        Vec::new(),
        (0..4097).map(|i| (i * 31 + (i >> 4)) as u8).collect(),
        (0..196613).map(|i| (i * 17 + (i >> 10)) as u8).collect(),
    ];
    let mut binary = Vec::new();
    for (i, input) in inputs.iter().enumerate() {
        let encoded = archive(input)?;
        require(
            restore(&encoded, options())? == *input,
            "stream restore mismatch",
        )?;
        save(&root, &format!("fixture-{i}"), input, &encoded)?;
        let repeated = archive(input)?;
        require(repeated == encoded, "repeated archive changed")?;
        save(&root, &format!("fixture-{i}-repeat"), input, &repeated)?;
        if i == 1 {
            binary = encoded;
        }
        println!(
            "PASS fixture-{i} input={} archive={}",
            input.len(),
            repeated.len()
        );
    }
    refused(restore(&[], options()), "missing archive")?;
    refused(
        restore(&binary[..binary.len() - 1], options()),
        "truncated footer",
    )?;
    let mut invalid = binary.clone();
    invalid[0] ^= 1;
    refused(restore(&invalid, options()), "malformed header")?;
    let mut invalid = binary.clone();
    *invalid.last_mut().unwrap() ^= 1;
    refused(restore(&invalid, options()), "checksum")?;
    let mut invalid = binary.clone();
    invalid.push(1);
    refused(restore(&invalid, options()), "trailing bytes")?;
    let mut limited = options();
    limited.output_limit = 1;
    refused(restore(&binary, limited.clone()), "decode output cap")?;
    let mut source = Source::new(&inputs[1], 7);
    let mut sink = Sink::new(3);
    refused(
        encode(&mut source, &mut sink, limited, inputs[1].len()),
        "encode output cap",
    )?;
    let mut tiny = options();
    tiny.memory_limit = 1;
    refused(restore(&binary, tiny), "native memory cap")?;
    let mut source = Source::new(&inputs[1], 7);
    let mut sink = Sink::new(3);
    refused(
        encode(&mut source, &mut sink, options(), 3),
        "input cap and no implicit finish",
    )?;
    require(!sink.flushed, "failed input unexpectedly finalized")?;
    let mut source = Source::new(&inputs[1], 7);
    source.fail = true;
    let mut sink = Sink::new(3);
    refused(
        encode(&mut source, &mut sink, options(), inputs[1].len()),
        "source error",
    )?;
    require(!sink.flushed, "source failure unexpectedly finalized")?;
    let mut source = Source::new(&inputs[1], 7);
    let mut sink = Sink::new(3);
    sink.fail = true;
    refused(
        encode(&mut source, &mut sink, options(), inputs[1].len()),
        "sink error",
    )?;
    let mut source = Source::new(&inputs[1], 7);
    let mut sink = Sink::new(3);
    sink.flush_fail = true;
    refused(
        encode(&mut source, &mut sink, options(), inputs[1].len()),
        "finish flush error",
    )?;
    let mut source = Source::new(&binary, 11);
    let mut sink = Sink::new(1);
    sink.cap = 3;
    refused(
        decode(&mut source, &mut sink, options()),
        "decoded sink cap",
    )?;
    for decoding in [false, true] {
        let token = Arc::new(AtomicBool::new(true));
        let mut o = options();
        o.cancellation = Some(token.clone());
        let mut source = Source::new(if decoding { &binary } else { &inputs[1] }, 7);
        let mut sink = Sink::new(3);
        let result = if decoding {
            decode(&mut source, &mut sink, o)
        } else {
            encode(&mut source, &mut sink, o, inputs[1].len())
        };
        refused(
            result,
            if decoding {
                "pre-cancel decode"
            } else {
                "pre-cancel encode"
            },
        )?;
        let token = Arc::new(AtomicBool::new(false));
        let mut o = options();
        o.cancellation = Some(token.clone());
        let mut source = Source::new(if decoding { &binary } else { &inputs[1] }, 7);
        source.cancel = Some(token);
        let mut sink = Sink::new(3);
        let result = if decoding {
            decode(&mut source, &mut sink, o)
        } else {
            encode(&mut source, &mut sink, o, inputs[1].len())
        };
        refused(
            result,
            if decoding {
                "cancel next decode operation"
            } else {
                "cancel next encode operation"
            },
        )?;
    }
    let mut unfinalized = Sink::new(3);
    {
        let mut scratch = [0; 127];
        let mut writer = EncoderWriter::new(&mut unfinalized, options(), &mut scratch)?;
        writer.write_all(&inputs[1])?;
    }
    require(!unfinalized.flushed, "Drop finalized borrowed sink")?;
    refused(
        restore(&unfinalized.bytes, options()),
        "Drop archive incomplete",
    )?;
    let fresh = archive(&inputs[1])?;
    require(
        restore(&fresh, options())? == inputs[1],
        "post-failure isolation",
    )?;
    save(&root, "post-failure", &inputs[1], &fresh)?;
    println!("PASS borrowed sink lifetime and post-failure isolation");
    for line in std::fs::read_to_string("/proc/self/maps")?.lines() {
        println!("{line}");
    }
    println!("PASS installed Cargo consumer");
    Ok(())
}
