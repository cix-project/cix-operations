use cix_native::core::{decode, NativeError, NativeOptions, NativeProfile};
use cix_native::core::incremental_io::EncoderWriter;
use std::io::{self, Write};

#[derive(Default, Debug)]
struct Sink {
    bytes: Vec<u8>, calls: usize, flushes: usize,
    interrupt: bool, zero: bool, fail_after: Option<usize>, flush_error: bool,
}
impl Write for Sink {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.calls += 1;
        if self.interrupt { self.interrupt=false; return Err(io::ErrorKind::Interrupted.into()); }
        if self.zero { return Ok(0); }
        if self.fail_after.is_some_and(|n| self.bytes.len() >= n) {
            return Err(io::Error::new(io::ErrorKind::BrokenPipe, "fixture sink failed"));
        }
        let n=bytes.len().min(1); self.bytes.extend_from_slice(&bytes[..n]); Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.flushes += 1;
        if self.flush_error { Err(io::Error::new(io::ErrorKind::PermissionDenied,"fixture flush failed")) }
        else { Ok(()) }
    }
}
fn options() -> NativeOptions { NativeOptions { profile: NativeProfile::Fast, ..Default::default() } }
fn restore(bytes: &[u8]) -> io::Result<Vec<u8>> {
    let mut result=Vec::new(); decode(bytes,&mut result,&options()).map_err(io::Error::other)?; Ok(result)
}

#[test]
fn fragmented_partial_interrupted_flush_continue_and_finish() {
    let input:Vec<u8>=(0..4096).map(|i|(i*37) as u8).collect();
    let mut scratch=[0;3]; let sink=Sink { interrupt:true,..Default::default() };
    let mut writer=EncoderWriter::new(sink,options(),&mut scratch).unwrap();
    assert_eq!(writer.write(&[]).unwrap(),0); assert_eq!(writer.get_ref().calls,0);
    for part in input[..2048].chunks(7) { writer.write_all(part).unwrap(); }
    writer.flush().unwrap();
    assert!(restore(&writer.get_ref().bytes).is_err(),"flush must not finish archive");
    for part in input[2048..].chunks(1) { writer.write_all(part).unwrap(); }
    let sink=writer.finish().unwrap();
    assert_eq!(restore(&sink.bytes).unwrap(),input); assert_eq!(sink.flushes,2);
}
#[test]
fn empty_finish_and_drop_without_output() {
    let mut scratch=[0;1];let sink=EncoderWriter::new(Sink::default(),options(),&mut scratch).unwrap().finish().unwrap();
    assert!(restore(&sink.bytes).unwrap().is_empty());
    let mut sink=Sink::default();
    { let mut writer=EncoderWriter::new(&mut sink,options(),&mut scratch).unwrap();writer.write_all(b"unfinished").unwrap(); }
    assert_eq!(sink.flushes,0);assert!(restore(&sink.bytes).is_err());
    let calls=sink.calls; { let _writer=EncoderWriter::new(&mut sink,options(),&mut scratch).unwrap(); }
    assert_eq!(sink.calls,calls);
}
#[test]
fn write_zero_and_partial_error_poison_without_retry() {
    for zero in [true,false] {
        let mut scratch=[0;3];let sink=Sink { zero,fail_after:Some(1),..Default::default() };
        let mut writer=EncoderWriter::new(sink,options(),&mut scratch).unwrap();
        let e=writer.write(b"data").unwrap_err();
        assert_eq!(e.kind(),if zero {io::ErrorKind::WriteZero} else {io::ErrorKind::BrokenPipe});
        let calls=writer.get_ref().calls;
        assert!(writer.write(b"data").is_err());assert!(writer.write(&[]).is_err());assert!(writer.flush().is_err());
        assert_eq!(writer.get_ref().calls,calls);assert!(writer.finish().is_err());
    }
}
#[test]
fn sink_flush_failure_poisons_and_finish_failure_preserves_borrowed_sink() {
    let mut scratch=[0;3];let sink=Sink { flush_error:true,..Default::default() };
    let mut writer=EncoderWriter::new(sink,options(),&mut scratch).unwrap();writer.write_all(b"data").unwrap();
    assert_eq!(writer.flush().unwrap_err().kind(),io::ErrorKind::PermissionDenied);
    let calls=writer.get_ref().calls;assert!(writer.write(b"more").is_err());assert_eq!(writer.get_ref().calls,calls);
    let mut sink=Sink { flush_error:true,..Default::default() };
    let writer=EncoderWriter::new(&mut sink,options(),&mut scratch).unwrap();
    assert_eq!(writer.finish().unwrap_err().kind(),io::ErrorKind::PermissionDenied);
    assert_eq!(sink.flushes,1);
}
#[test]
fn empty_scratch_and_typed_native_error() {
    assert!(EncoderWriter::new(Sink::default(),options(),&mut []).is_err());
    let mut scratch=[0;3];let mut bad=options();bad.memory_limit=0;
    let e=match EncoderWriter::new(Sink::default(),bad,&mut scratch) { Err(e)=>e,Ok(_)=>panic!("invalid options accepted") };
    assert!(e.get_ref().unwrap().downcast_ref::<NativeError>().is_some());
}
