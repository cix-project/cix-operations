use cix_native::core::{encode_buffer,NativeOptions,NativeProfile,NativeError};
use cix_native::core::incremental_read::DecoderReader;
use std::io::{self,Read};
#[derive(Default)]
struct Source { bytes:Vec<u8>,offset:usize,calls:usize,interrupt:bool,fail_at:Option<usize>,overreport:bool }
impl Read for Source {
    fn read(&mut self,out:&mut [u8])->io::Result<usize> {
        self.calls+=1;
        if self.interrupt {self.interrupt=false;return Err(io::ErrorKind::Interrupted.into());}
        if self.overreport {return Ok(out.len()+1);}
        if self.fail_at.is_some_and(|n|self.offset>=n) {return Err(io::Error::new(io::ErrorKind::PermissionDenied,"source fixture failure"));}
        let n=out.len().min(1).min(self.bytes.len()-self.offset);
        out[..n].copy_from_slice(&self.bytes[self.offset..self.offset+n]);self.offset+=n;Ok(n)
    }
}
fn options()->NativeOptions {NativeOptions{profile:NativeProfile::Fast,..Default::default()}}
fn source(bytes:Vec<u8>)->Source {Source{bytes,..Default::default()}}
#[test]
fn binary_empty_short_input_output_and_interrupted() {
    for size in [0,4096] {
        let original:Vec<u8>=(0..size).map(|i|(i*37)as u8).collect();
        let archive=encode_buffer(&original,&options()).unwrap();let mut src=source(archive);src.interrupt=true;
        let mut scratch=[0;7];let mut reader=DecoderReader::new(src,options(),&mut scratch).unwrap();
        assert_eq!(reader.read(&mut []).unwrap(),0);assert_eq!(reader.get_ref().calls,0);
        let mut restored=Vec::new();let mut byte=[0];
        for _ in 0..200000 {let n=reader.read(&mut byte).unwrap();if n==0{break;}restored.extend_from_slice(&byte[..n]);}
        assert_eq!(restored,original);assert_eq!(reader.read(&mut byte).unwrap(),0);
    }
}
#[test]
fn truncated_and_trailing_input_fail_and_poison() {
    let archive=encode_buffer(b"reader payload",&options()).unwrap();
    let mut trailing=archive.clone();trailing.push(7);
    for bytes in [archive[..archive.len()-1].to_vec(),trailing] {
        let mut scratch=[0;3];let mut reader=DecoderReader::new(source(bytes),options(),&mut scratch).unwrap();
        let mut output=Vec::new();assert!(reader.read_to_end(&mut output).is_err());
        let calls=reader.get_ref().calls;assert!(reader.read(&mut[0]).is_err());assert!(reader.read(&mut[]).is_err());assert_eq!(reader.get_ref().calls,calls);
    }
}
#[test]
fn source_errors_and_invalid_counts_are_preserved_or_rejected() {
    let archive=encode_buffer(b"reader payload",&options()).unwrap();
    for overreport in [false,true] {
        let mut src=source(archive.clone());src.overreport=overreport;src.fail_at=Some(1);
        let mut scratch=[0;3];let mut reader=DecoderReader::new(src,options(),&mut scratch).unwrap();let mut output=Vec::new();
        let e=reader.read_to_end(&mut output).unwrap_err();assert_eq!(e.kind(),if overreport{io::ErrorKind::InvalidData}else{io::ErrorKind::PermissionDenied});
        let calls=reader.get_ref().calls;assert!(reader.read(&mut[0]).is_err());assert_eq!(reader.get_ref().calls,calls);
    }
}
#[test]
fn empty_scratch_typed_native_error_and_drop_no_reads() {
    assert!(DecoderReader::new(source(Vec::new()),options(),&mut[]).is_err());
    let mut scratch=[0;3];let mut bad=options();bad.memory_limit=0;
    let e=match DecoderReader::new(source(Vec::new()),bad,&mut scratch){Err(e)=>e,Ok(_)=>panic!("invalid options")};
    assert!(e.get_ref().unwrap().downcast_ref::<NativeError>().is_some());
    let mut src=source(Vec::new());{let _reader=DecoderReader::new(&mut src,options(),&mut scratch).unwrap();}assert_eq!(src.calls,0);
    let mut reader=DecoderReader::new(source(Vec::new()),options(),&mut scratch).unwrap();
    let e=reader.read(&mut[0]).unwrap_err();assert!(e.get_ref().unwrap().downcast_ref::<NativeError>().is_some());
}
