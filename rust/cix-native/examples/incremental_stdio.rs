//! Bounded embedding example: encode/decode stdin to stdout using CIXG1.
//! Usage: incremental_stdio encode|decode INPUT_LIMIT OUTPUT_LIMIT
//! Limits count source/archive bytes and delivered bytes, respectively. Fixed
//! scratch bounds application buffering; native workspace uses its own 128 MiB
//! limit, not an OS RSS guarantee. On any error discard all partial output.
//! Encoding finishes only after source EOF; Drop never finalizes an error path.
use cix_native::core::{NativeOptions, NativeProfile};
use cix_native::core::incremental_io::EncoderWriter;
use cix_native::core::incremental_read::DecoderReader;
use std::io::{self, Read, Write};

struct LimitedSource<R> { inner: R, remaining: usize }
impl<R: Read> Read for LimitedSource<R> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        if out.is_empty() { return Ok(0); }
        // Probe one extra byte at the boundary to distinguish true EOF from
        // silently truncated input, including trailing bytes after a footer.
        let capacity = out.len().min(self.remaining.saturating_add(1));
        let n = self.inner.read(&mut out[..capacity])?;
        if n > capacity { return Err(io::Error::new(io::ErrorKind::InvalidData, "invalid source count")); }
        if n > self.remaining { return Err(io::Error::new(io::ErrorKind::InvalidData, "input byte limit exceeded")); }
        self.remaining -= n;
        Ok(n)
    }
}
struct LimitedSink<W> { inner: W, remaining: usize }
impl<W: Write> Write for LimitedSink<W> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if bytes.len() > self.remaining {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "output byte limit exceeded"));
        }
        let n = self.inner.write(bytes)?;
        if n > bytes.len() { return Err(io::Error::new(io::ErrorKind::InvalidData, "invalid sink count")); }
        self.remaining -= n;
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> { self.inner.flush() }
}
fn copy_chunks<R: Read, W: Write>(source: &mut R, sink: &mut W) -> io::Result<()> {
    let mut bytes = [0; 4096];
    loop {
        let n = match source.read(&mut bytes) {
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            result => result?,
        };
        if n > bytes.len() { return Err(io::Error::new(io::ErrorKind::InvalidData, "invalid read count")); }
        if n == 0 { return Ok(()); }
        sink.write_all(&bytes[..n])?;
    }
}
fn options() -> NativeOptions {
    NativeOptions { profile: NativeProfile::Fast, ..Default::default() }
}
pub fn encode<R: Read, W: Write>(source: R, sink: W, input_limit: usize, output_limit: usize) -> io::Result<()> {
    let mut source = LimitedSource { inner: source, remaining: input_limit };
    let sink = LimitedSink { inner: sink, remaining: output_limit };
    let mut scratch = [0; 1024];
    let mut encoder = EncoderWriter::new(sink, options(), &mut scratch)?;
    copy_chunks(&mut source, &mut encoder)?;
    encoder.finish()?;
    Ok(())
}
pub fn decode<R: Read, W: Write>(source: R, sink: W, input_limit: usize, output_limit: usize) -> io::Result<()> {
    let source = LimitedSource { inner: source, remaining: input_limit };
    let mut sink = LimitedSink { inner: sink, remaining: output_limit };
    let mut scratch = [0; 1024];
    let mut decoder = DecoderReader::new(source, options(), &mut scratch)?;
    copy_chunks(&mut decoder, &mut sink)?;
    sink.flush()
}
fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let usage = || io::Error::new(io::ErrorKind::InvalidInput,
        "usage: incremental_stdio encode|decode INPUT_LIMIT OUTPUT_LIMIT");
    if args.len() != 4 { return Err(usage()); }
    let input = args[2].parse::<usize>().map_err(|_| usage())?;
    let output = args[3].parse::<usize>().map_err(|_| usage())?;
    match args[1].as_str() {
        "encode" => encode(io::stdin().lock(), io::stdout().lock(), input, output),
        "decode" => decode(io::stdin().lock(), io::stdout().lock(), input, output),
        _ => Err(usage()),
    }
}
