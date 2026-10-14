//! Focused incremental Zstd contract. Execution is separately admitted.
use cix_native::standard_zstd_stream as z;
use cix_native::standard_formats::{self, StandardFormat, StandardOptions};
use std::{io::{self, Read, Write, Cursor}, sync::atomic::{AtomicBool, Ordering}};
const EMPTY: &[u8] = &[0x28,0xb5,0x2f,0xfd,0x20,0,1,0,0];
fn options(input: u64, output: u64) -> z::StreamOptions<'static> {
    z::StreamOptions { level: 3, input_limit: input, output_limit: output, cancellation: None }
}
struct ShortReader<'a> { input: &'a [u8], interrupt: bool, max_request: usize }
impl Read for ShortReader<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        self.max_request = self.max_request.max(out.len());
        if self.interrupt { self.interrupt=false; return Err(io::ErrorKind::Interrupted.into()); }
        self.interrupt=true;
        let n=out.len().min(self.input.len()).min(7);
        out[..n].copy_from_slice(&self.input[..n]); self.input=&self.input[n..]; Ok(n)
    }
}
#[derive(Default)]
struct ShortWriter { bytes: Vec<u8>, interrupt: bool, flushes: usize }
impl Write for ShortWriter {
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        if self.interrupt { self.interrupt=false; return Err(io::ErrorKind::Interrupted.into()); }
        self.interrupt=true;
        let n=input.len().min(3); self.bytes.extend_from_slice(&input[..n]); Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        if self.interrupt { self.interrupt=false; return Err(io::ErrorKind::Interrupted.into()); }
        self.flushes+=1; Ok(())
    }
}
fn stock_frame(data: &[u8]) -> Vec<u8> {
    standard_formats::encode(StandardFormat::Zstd, data, &StandardOptions {
        level: 1, output_limit: 3<<20, memory_limit: 32<<20,
    }).unwrap()
}
#[test]
fn borrowed_short_interrupted_io_round_trip_and_stock_cross_decode() {
    let data: Vec<_>=(0..200_003).map(|i| ((i*37+i/11)%251) as u8).collect();
    let mut source=ShortReader { input:&data, interrupt:true, max_request:0 };
    let mut frame=ShortWriter::default();
    let p=z::encode_stream(&mut source,&mut frame,&options(data.len() as u64,1<<20)).unwrap();
    assert_eq!(p.input_read,data.len() as u64); assert_eq!(p.input_consumed,p.input_read);
    assert_eq!(p.output_written,frame.bytes.len() as u64); assert_eq!(p.output_produced,p.output_written);
    assert!(source.max_request<=z::SCRATCH_BYTES); assert_eq!(frame.flushes,1);
    let decoded=standard_formats::decode(StandardFormat::Zstd,&frame.bytes,&StandardOptions {
        level:1,output_limit:data.len(),memory_limit:32<<20,
    }).unwrap();
    assert_eq!(decoded,data);
    let external=stock_frame(&data);
    let mut source=ShortReader { input:&external, interrupt:true, max_request:0 };
    let mut sink=ShortWriter::default();
    let p=z::decode_stream(&mut source,&mut sink,&options(external.len() as u64,data.len() as u64)).unwrap();
    assert_eq!(sink.bytes,data); assert_eq!(p.input_consumed,external.len() as u64);
    assert_eq!(p.input_read,p.input_consumed); assert_eq!(p.output_written,data.len() as u64);
    assert!(source.max_request<=z::SCRATCH_BYTES); assert_eq!(sink.flushes,1);
}
#[test]
fn empty_frame_exact_zero_output_and_every_truncation() {
    let mut out=Vec::new();
    let p=z::decode_stream(&mut Cursor::new(EMPTY),&mut out,&options(9,0)).unwrap();
    assert_eq!(p.input_read,9); assert_eq!(p.input_consumed,9); assert!(out.is_empty());
    for end in 0..EMPTY.len() {
        let e=z::decode_stream(&mut Cursor::new(&EMPTY[..end]),&mut Vec::new(),&options(9,0)).unwrap_err();
        assert!(matches!(e.failure,z::StreamFailure::Truncated));
    }
    let mut frame=Vec::new();
    z::encode_stream(&mut io::empty(),&mut frame,&options(0,128)).unwrap();
    z::decode_stream(&mut Cursor::new(frame),&mut Vec::new(),&options(128,0)).unwrap();
}
#[test]
fn strict_single_frame_skippable_dictionary_and_bad_magic_policy() {
    for suffix in [vec![42],EMPTY.to_vec()] {
        let mut wire=EMPTY.to_vec(); wire.extend(suffix);
        let e=z::decode_stream(&mut Cursor::new(wire),&mut Vec::new(),&options(128,128)).unwrap_err();
        assert!(matches!(e.failure,z::StreamFailure::TrailingData));
    }
    for wire in [
        vec![0x50,0x2a,0x4d,0x18,0,0,0,0],
        vec![0x28,0xb5,0x2f,0xfd,0x21,0,0,1,0,0],
        vec![0,0,0,0,0],
    ] {
        let mut out=Vec::new();
        let e=z::decode_stream(&mut Cursor::new(wire),&mut out,&options(128,128)).unwrap_err();
        assert!(matches!(e.failure,z::StreamFailure::Format(_)));
        assert!(out.is_empty()); assert_eq!(e.progress.input_consumed,0);
    }
}
#[test]
fn byte_limits_and_early_invalid_options() {
    let frame=stock_frame(b"abcdef");
    let mut out=Vec::new();
    let e=z::decode_stream(&mut Cursor::new(&frame),&mut out,&options(128,5)).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::OutputLimit)); assert!(out.len()<=5);
    assert_eq!(e.progress.output_written,out.len() as u64); assert_eq!(e.progress.output_produced,6);
    let data=[7u8;100];
    let e=z::encode_stream(&mut Cursor::new(data),&mut Vec::new(),&options(31,1024)).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::InputLimit)); assert_eq!(e.progress.input_read,32);
    assert!(e.progress.input_consumed<=31);
    for o in [
        z::StreamOptions { level:10,..options(128,128) },
        options(u64::MAX,128), options(128,u64::MAX),
    ] {
        let e=z::encode_stream(&mut Cursor::new(data),&mut Vec::new(),&o).unwrap_err();
        assert!(matches!(e.failure,z::StreamFailure::Format(_)));
        assert_eq!(e.progress,z::StreamProgress::default());
    }
}
struct BadRead;
impl Read for BadRead { fn read(&mut self,b:&mut[u8])->io::Result<usize>{Ok(b.len()+1)} }
struct BadWrite;
impl Write for BadWrite {
    fn write(&mut self,b:&[u8])->io::Result<usize>{Ok(b.len()+1)}
    fn flush(&mut self)->io::Result<()>{Ok(())}
}
struct PrefixFailure { bytes: Vec<u8>, zero: bool, flush_error: bool }
impl Write for PrefixFailure {
    fn write(&mut self,b:&[u8])->io::Result<usize>{
        if self.flush_error { self.bytes.extend_from_slice(b); return Ok(b.len()); }
        if self.bytes.len()>=2 {
            return if self.zero { Ok(0) } else { Err(io::ErrorKind::BrokenPipe.into()) };
        }
        let n=b.len().min(2-self.bytes.len()); self.bytes.extend_from_slice(&b[..n]); Ok(n)
    }
    fn flush(&mut self)->io::Result<()>{
        if self.flush_error { Err(io::ErrorKind::Other.into()) } else { Ok(()) }
    }
}
#[test]
fn invalid_io_zero_write_partial_output_and_flush_errors_keep_counts() {
    let e=z::encode_stream(&mut BadRead,&mut Vec::new(),&options(128,128)).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::InvalidIoCount(z::IoStage::Read)));
    let frame=stock_frame(b"abcdef");
    let e=z::decode_stream(&mut Cursor::new(&frame),&mut BadWrite,&options(128,128)).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::InvalidIoCount(z::IoStage::Write)));
    for zero in [false,true] {
        let mut sink=PrefixFailure { bytes:Vec::new(),zero,flush_error:false };
        let e=z::decode_stream(&mut Cursor::new(&frame),&mut sink,&options(128,128)).unwrap_err();
        match e.failure {
            z::StreamFailure::Io { stage:z::IoStage::Write,error } =>
                assert_eq!(error.kind(),if zero { io::ErrorKind::WriteZero } else { io::ErrorKind::BrokenPipe }),
            other=>panic!("{other:?}"),
        }
        assert_eq!(sink.bytes,b"ab"); assert_eq!(e.progress.output_written,2);
        assert_eq!(e.progress.output_produced,6);
    }
    let mut sink=PrefixFailure { bytes:Vec::new(),zero:false,flush_error:true };
    let e=z::decode_stream(&mut Cursor::new(&frame),&mut sink,&options(128,128)).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::Io { stage:z::IoStage::Flush,.. }));
    assert_eq!(sink.bytes,b"abcdef"); assert_eq!(e.progress.output_written,6);
}
struct CancellingRead<'a> { flag: &'a AtomicBool, data: &'a [u8] }
impl Read for CancellingRead<'_> {
    fn read(&mut self,b:&mut[u8])->io::Result<usize>{
        let n=b.len().min(self.data.len()); b[..n].copy_from_slice(&self.data[..n]);
        self.data=&self.data[n..]; self.flag.store(true,Ordering::Release); Ok(n)
    }
}
#[test]
fn cancellation_before_calls_and_after_a_successful_read() {
    let flag=AtomicBool::new(true);
    let o=z::StreamOptions { cancellation:Some(&flag),..options(128,128) };
    let e=z::encode_stream(&mut BadRead,&mut BadWrite,&o).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::Cancelled));
    assert_eq!(e.progress,z::StreamProgress::default());
    flag.store(false,Ordering::Release);
    let mut source=CancellingRead { flag:&flag,data:EMPTY };
    let e=z::decode_stream(&mut source,&mut Vec::new(),&o).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::Cancelled));
    assert_eq!(e.progress.input_read,5); assert_eq!(e.progress.input_consumed,0);
}

#[test]
fn advertised_window_limit_unknown_size_and_corrupt_checksum() {
    let unknown=&[0x28,0xb5,0x2f,0xfd,0,0,1,0,0][..];
    z::decode_stream(&mut Cursor::new(unknown),&mut Vec::new(),&options(9,0)).unwrap();
    // Descriptor 0x70 advertises windowLog24 (16 MiB), above fixed23.
    let large=&[0x28,0xb5,0x2f,0xfd,0,0x70,1,0,0][..];
    let e=z::decode_stream(&mut Cursor::new(large),&mut Vec::new(),&options(9,0)).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::Format(_)));
    let bad_checksum=&[0x28,0xb5,0x2f,0xfd,0x24,0,1,0,0,0,0,0,0][..];
    let e=z::decode_stream(&mut Cursor::new(bad_checksum),&mut Vec::new(),&options(13,0)).unwrap_err();
    assert!(matches!(e.failure,z::StreamFailure::Format(_)));
}
