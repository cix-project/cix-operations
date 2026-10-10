#[allow(dead_code)]
#[path = "../examples/incremental_stdio.rs"]
mod application;
use std::io::{self, Read, Write};

struct ShortSource<'a> { bytes: &'a [u8], interrupt: bool, failure: bool }
impl Read for ShortSource<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        if self.interrupt { self.interrupt=false; return Err(io::ErrorKind::Interrupted.into()); }
        if self.failure { return Err(io::Error::new(io::ErrorKind::PermissionDenied,"source failure")); }
        let n=out.len().min(7).min(self.bytes.len());
        out[..n].copy_from_slice(&self.bytes[..n]);self.bytes=&self.bytes[n..];Ok(n)
    }
}
#[derive(Default)]
struct ShortSink { bytes: Vec<u8>, failure: bool, zero: bool, flush_failure: bool, flushes: usize }
impl Write for ShortSink {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if self.failure { return Err(io::Error::new(io::ErrorKind::BrokenPipe,"sink failure")); }
        if self.zero { return Ok(0); }
        let n=bytes.len().min(1);self.bytes.extend_from_slice(&bytes[..n]);Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.flushes+=1;
        if self.flush_failure { Err(io::ErrorKind::PermissionDenied.into()) } else { Ok(()) }
    }
}
fn source(bytes: &[u8]) -> ShortSource<'_> { ShortSource { bytes, interrupt: true, failure: false } }
#[test]
fn composed_binary_empty_and_exact_limits() {
    for size in [0,4096] {
        let input: Vec<u8>=(0..size).map(|i|(i*37)as u8).collect();let mut archive=ShortSink::default();
        application::encode(source(&input),&mut archive,input.len(),65536).unwrap();
        assert_eq!(archive.flushes,1);
        let mut restored=ShortSink::default();
        application::decode(source(&archive.bytes),&mut restored,archive.bytes.len(),input.len()).unwrap();
        assert_eq!(restored.bytes,input);assert_eq!(restored.flushes,1);
    }
}
#[test]
fn caps_do_not_hide_extra_source_or_deliver_excess_output() {
    let input=b"application cap payload";let mut archive=ShortSink::default();
    let e=application::encode(source(input),&mut archive,input.len()-1,65536).unwrap_err();
    assert_eq!(e.kind(),io::ErrorKind::InvalidData);assert_eq!(archive.flushes,0);
    let mut bad=ShortSink::default();assert!(application::decode(source(&archive.bytes),&mut bad,65536,65536).is_err());
    archive=ShortSink::default();application::encode(source(input),&mut archive,input.len(),65536).unwrap();
    let mut trailing=archive.bytes.clone();trailing.push(1);
    let mut sink=ShortSink::default();
    assert!(application::decode(source(&trailing),&mut sink,archive.bytes.len(),input.len()).is_err());
    let mut sink=ShortSink::default();
    assert_eq!(application::decode(source(&archive.bytes),&mut sink,archive.bytes.len(),input.len()-1).unwrap_err().kind(),io::ErrorKind::InvalidData);
    assert!(sink.bytes.len()<input.len());assert_eq!(sink.flushes,0);
    let mut sink=ShortSink::default();assert!(application::encode(source(input),&mut sink,input.len(),0).is_err());assert!(sink.bytes.is_empty());
}
#[test]
fn source_sink_and_flush_errors_propagate() {
    let mut failed=source(b"payload");failed.failure=true;let mut sink=ShortSink::default();
    assert_eq!(application::encode(failed,&mut sink,100,65536).unwrap_err().kind(),io::ErrorKind::PermissionDenied);assert_eq!(sink.flushes,0);
    for zero in [false,true] {
        let mut sink=ShortSink{failure:!zero,zero,..Default::default()};
        assert_eq!(application::encode(source(b"payload"),&mut sink,100,65536).unwrap_err().kind(),if zero {io::ErrorKind::WriteZero}else{io::ErrorKind::BrokenPipe});
    }
    let mut sink=ShortSink{flush_failure:true,..Default::default()};
    assert_eq!(application::encode(source(b"payload"),&mut sink,100,65536).unwrap_err().kind(),io::ErrorKind::PermissionDenied);
    let mut archive=ShortSink::default();application::encode(source(b"payload"),&mut archive,100,65536).unwrap();
    let mut sink=ShortSink{failure:true,..Default::default()};
    assert_eq!(application::decode(source(&archive.bytes),&mut sink,65536,100).unwrap_err().kind(),io::ErrorKind::BrokenPipe);
}
