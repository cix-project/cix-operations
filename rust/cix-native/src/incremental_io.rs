//! `Write` adapter for the independent-block CIXG1 encoder.
use super::incremental::{IncrementalEncoder, IncrementalState};
use super::NativeOptions;
use std::io::{self, Write};

/// Owns the encoder and sink, and exclusively borrows nonempty caller scratch.
/// Successful writes report input consumption only after all pending output is
/// delivered. `flush` ends a block and flushes the sink, without a footer.
/// Call `finish` explicitly to complete the archive. Drop never writes output.
/// Any native/sink/progress failure poisons the adapter: discard partial archive
/// bytes and do not retry input. Native errors remain downcastable through the
/// returned `io::Error`; sink errors retain their kind and payload.
pub struct EncoderWriter<'a, W: Write> {
    encoder: IncrementalEncoder,
    inner: W,
    scratch: &'a mut [u8],
    poisoned: bool,
}

impl<'a, W: Write> EncoderWriter<'a, W> {
    pub fn new(inner: W, options: NativeOptions, scratch: &'a mut [u8]) -> io::Result<Self> {
        if scratch.is_empty() {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "empty encoder scratch"));
        }
        let encoder = IncrementalEncoder::new(options).map_err(io::Error::other)?;
        Ok(Self { encoder, inner, scratch, poisoned: false })
    }

    /// Inspect the sink without changing its bytes or encoder state.
    pub fn get_ref(&self) -> &W { &self.inner }

    fn ready(&self) -> io::Result<()> {
        if self.poisoned { Err(io::Error::other("encoder writer is poisoned")) }
        else { Ok(()) }
    }

    fn deliver(&mut self, count: usize) -> io::Result<()> {
        if count > self.scratch.len() {
            return Err(io::Error::other("invalid encoder output progress"));
        }
        self.inner.write_all(&self.scratch[..count])
    }

    fn block_flush(&mut self, finish: bool) -> io::Result<()> {
        loop {
            let p = if finish { self.encoder.finish(self.scratch) }
                    else { self.encoder.flush(self.scratch) }.map_err(io::Error::other)?;
            if p.consumed != 0 { return Err(io::Error::other("invalid flush consumption")); }
            self.deliver(p.produced)?;
            match (finish, p.state) {
                (true, IncrementalState::Finished) | (false, IncrementalState::NeedsInput) => break,
                (_, IncrementalState::NeedsOutput) if p.produced != 0 => (),
                _ => return Err(io::Error::other("encoder flush stalled")),
            }
        }
        self.inner.flush()
    }

    /// Drain the footer and flush the sink. Returns ownership only on success.
    /// On failure this adapter and its owned sink are dropped without further
    /// writes; use a borrowed `&mut W` sink if caller recovery/inspection is needed.
    pub fn finish(mut self) -> io::Result<W> {
        self.ready()?;
        self.block_flush(true)?;
        Ok(self.inner)
    }
}

impl<W: Write> Write for EncoderWriter<'_, W> {
    /// Empty writes succeed without native/sink calls unless already poisoned.
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        self.ready()?;
        if input.is_empty() { return Ok(0); }
        let result = (|| {
            let mut offset = 0;
            loop {
                let p = self.encoder.process(&input[offset..], self.scratch).map_err(io::Error::other)?;
                if p.consumed > input.len()-offset || p.state == IncrementalState::Finished {
                    return Err(io::Error::other("invalid encoder input progress"));
                }
                self.deliver(p.produced)?;
                offset += p.consumed;
                if offset == input.len() && p.state == IncrementalState::NeedsInput { return Ok(offset); }
                if p.consumed == 0 && p.produced == 0 { return Err(io::Error::other("encoder write stalled")); }
            }
        })();
        if result.is_err() { self.poisoned = true; }
        result
    }

    fn flush(&mut self) -> io::Result<()> {
        self.ready()?;
        let result = self.block_flush(false);
        if result.is_err() { self.poisoned = true; }
        result
    }
}
