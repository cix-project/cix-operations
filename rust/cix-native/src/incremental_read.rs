//! Pull-based `Read` adapter for independent-block CIXG1 archives.
use super::incremental::{IncrementalDecoder, IncrementalState};
use super::NativeOptions;
use std::io::{self, Read};

/// Owns the source/decoder and exclusively borrows nonempty caller input scratch.
/// Plaintext is written directly into the caller's `read` buffer. Short reads
/// and native backpressure do not require buffering a whole archive. EOF is
/// reported only after the footer validates and the source returns EOF; trailing
/// bytes are errors. Partial plaintext may precede a later integrity/truncation
/// error, so discard the whole decoded output if any read fails.
/// Source/native/progress errors poison the reader; subsequent reads never retry
/// consumed bytes. Native errors remain downcastable through `io::Error`.
/// Interrupted source reads retry. Drop performs no reads or validation.
pub struct DecoderReader<'a, R: Read> {
    decoder: IncrementalDecoder,
    inner: R,
    scratch: &'a mut [u8],
    begin: usize,
    end: usize,
    needs_output: bool,
    source_eof: bool,
    decoder_finished: bool,
    poisoned: bool,
}
impl<'a, R: Read> DecoderReader<'a, R> {
    pub fn new(inner: R, options: NativeOptions, scratch: &'a mut [u8]) -> io::Result<Self> {
        if scratch.is_empty() {
            return Err(io::Error::new(io::ErrorKind::InvalidInput,"empty decoder scratch"));
        }
        let decoder=IncrementalDecoder::new(options).map_err(io::Error::other)?;
        Ok(Self { decoder,inner,scratch,begin:0,end:0,needs_output:false,
                  source_eof:false,decoder_finished:false,poisoned:false })
    }
    pub fn get_ref(&self) -> &R { &self.inner }

    fn refill(&mut self) -> io::Result<()> {
        loop {
            match self.inner.read(self.scratch) {
                Err(e) if e.kind()==io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
                Ok(n) if n>self.scratch.len() => return Err(io::Error::new(io::ErrorKind::InvalidData,"invalid source count")),
                Ok(n) => { self.begin=0;self.end=n;self.source_eof=n==0;return Ok(()); }
            }
        }
    }
    fn pull(&mut self, output:&mut [u8]) -> io::Result<usize> {
        loop {
            if self.decoder_finished {
                if self.begin!=self.end { return Err(io::Error::new(io::ErrorKind::InvalidData,"trailing archive bytes")); }
                if !self.source_eof { self.refill()?; }
                if !self.source_eof { return Err(io::Error::new(io::ErrorKind::InvalidData,"trailing archive bytes")); }
                return Ok(0);
            }
            if self.begin==self.end && !self.needs_output && !self.source_eof { self.refill()?; }
            let p=if self.source_eof { self.decoder.finish(output) }
                  else { self.decoder.process(&self.scratch[self.begin..self.end],output) }
                  .map_err(io::Error::other)?;
            if p.consumed>self.end-self.begin || p.produced>output.len() {
                return Err(io::Error::new(io::ErrorKind::InvalidData,"invalid decoder progress"));
            }
            self.begin+=p.consumed;
            self.needs_output=p.state==IncrementalState::NeedsOutput;
            self.decoder_finished=p.state==IncrementalState::Finished;
            if p.produced!=0 { return Ok(p.produced); }
            if self.decoder_finished { continue; }
            if p.consumed==0 && !(self.begin==self.end && !self.needs_output && !self.source_eof) {
                return Err(io::Error::other("decoder read stalled"));
            }
        }
    }
}
impl<R:Read> Read for DecoderReader<'_,R> {
    /// Empty reads do not touch the source/decoder, unless already poisoned.
    fn read(&mut self, output:&mut [u8]) -> io::Result<usize> {
        if self.poisoned { return Err(io::Error::other("decoder reader is poisoned")); }
        if output.is_empty() { return Ok(0); }
        let result=self.pull(output);
        if result.is_err() { self.poisoned=true; }
        result
    }
}
