//! One fresh-process, single-thread synthetic inverse allocation control.
//! Run the identical harness against frozen baseline and candidate libraries.
use cix_native::full_engine::{address_relations as address, arithmetic::vdecode};
use sha2::{Digest, Sha256};
use std::{alloc::{GlobalAlloc, Layout, System}, sync::atomic::{AtomicBool, AtomicUsize, Ordering}, time::Instant};
struct Meter;
static ACTIVE: AtomicBool = AtomicBool::new(false);
static LIVE: AtomicUsize = AtomicUsize::new(0);
static PEAK: AtomicUsize = AtomicUsize::new(0);
static BYTES: AtomicUsize = AtomicUsize::new(0);
static CALLS: AtomicUsize = AtomicUsize::new(0);
fn add(n: usize) {
    BYTES.fetch_add(n, Ordering::SeqCst);
    CALLS.fetch_add(1, Ordering::SeqCst);
    let live = LIVE.fetch_add(n, Ordering::SeqCst) + n;
    PEAK.fetch_max(live, Ordering::SeqCst);
}
unsafe impl GlobalAlloc for Meter {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        let p = unsafe { System.alloc(layout) };
        if !p.is_null() && ACTIVE.load(Ordering::SeqCst) { add(layout.size()); }
        p
    }
    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        let p = unsafe { System.alloc_zeroed(layout) };
        if !p.is_null() && ACTIVE.load(Ordering::SeqCst) { add(layout.size()); }
        p
    }
    unsafe fn dealloc(&self, p: *mut u8, layout: Layout) {
        if ACTIVE.load(Ordering::SeqCst) { LIVE.fetch_sub(layout.size(), Ordering::SeqCst); }
        unsafe { System.dealloc(p, layout) };
    }
    unsafe fn realloc(&self, p: *mut u8, layout: Layout, n: usize) -> *mut u8 {
        let q = unsafe { System.realloc(p, layout, n) };
        if !q.is_null() && ACTIVE.load(Ordering::SeqCst) {
            LIVE.fetch_sub(layout.size(), Ordering::SeqCst);
            add(n);
        }
        q
    }
}
#[global_allocator]
static ALLOCATOR: Meter = Meter;
// Linux process CPU ticks, reported raw; no throughput portability claim.
unsafe extern "C" { fn clock() -> std::ffi::c_long; }
fn hash(b: &[u8]) -> String { format!("{:x}", Sha256::digest(b)) }
fn synthetic_object() -> Vec<u8> {
    let mut b = vec![0u8; 8 << 20];
    b[..2].copy_from_slice(b"\x83\x01");
    b[2..4].copy_from_slice(&5u16.to_le_bytes());
    b[20..22].copy_from_slice(&80u16.to_le_bytes());
    b[22..24].copy_from_slice(&0x2005u16.to_le_bytes());
    for (i, (name, offset, size)) in [(&b".hash"[..], 512u64, 16u64), (&b".dynsym"[..], 528, 24), (&b".dynstr"[..], 552, 1), (&b".msym"[..], 560, 8), (&b".rel.dyn"[..], 576, 16)].into_iter().enumerate() {
        let at = 104 + i * 64;
        b[at..at + name.len()].copy_from_slice(name);
        b[at + 24..at + 32].copy_from_slice(&size.to_le_bytes());
        b[at + 32..at + 40].copy_from_slice(&offset.to_le_bytes());
    }
    b[512..516].copy_from_slice(&1u32.to_le_bytes());
    b[516..520].copy_from_slice(&1u32.to_le_bytes());
    b
}
fn metadata(raw: &[u8]) -> &[u8] {
    let n = u64::from_le_bytes(raw[raw.len()-13..raw.len()-5].try_into().unwrap()) as usize;
    &raw[raw.len()-13-n..raw.len()-13]
}
#[test]
fn synthetic_inverse_allocation_and_byte_parity() {
    let source = synthetic_object();
    assert_eq!(address::discover_ecoff_objects(&source).len(), 1);
    let source_hash = hash(&source);
    for family in ["constraints", "fields"] {
        for mode in 0..=3 {
            let raw = if family == "constraints" { address::constraints_transform(&source, mode) } else { address::fields_transform(&source, mode) }.unwrap();
            let (count, _) = vdecode(metadata(&raw), if family == "constraints" { 0 } else { 1 }).unwrap();
            assert_eq!(count, u64::from(mode != 0), "synthetic control must exercise inverse loop");
            let raw_hash = hash(&raw);
            LIVE.store(0, Ordering::SeqCst); PEAK.store(0, Ordering::SeqCst);
            BYTES.store(0, Ordering::SeqCst); CALLS.store(0, Ordering::SeqCst);
            let cpu = unsafe { clock() }; let start = Instant::now();
            ACTIVE.store(true, Ordering::SeqCst);
            let result = if family == "constraints" { address::constraints_inverse(&raw) } else { address::fields_inverse(&raw) };
            ACTIVE.store(false, Ordering::SeqCst);
            let elapsed = start.elapsed(); let ticks = unsafe { clock() } - cpu;
            let restored = result.unwrap();
            assert_eq!(restored, source);
            assert_eq!(LIVE.load(Ordering::SeqCst), restored.capacity());
            println!("CONTROL family={family} mode={mode} source_bytes={} transformed_sha256={raw_hash} restored_sha256={source_hash} allocation_calls={} allocated_bytes={} peak_live_bytes={} wall_ns={} process_cpu_ticks={ticks}", source.len(), CALLS.load(Ordering::SeqCst), BYTES.load(Ordering::SeqCst), PEAK.load(Ordering::SeqCst), elapsed.as_nanos());
            let mut corrupt = raw.clone();
            // A trailer length beyond the available input must fail before parsing.
            let n = corrupt.len(); corrupt[n-13..n-5].copy_from_slice(&u64::MAX.to_le_bytes());
            let error = if family == "constraints" { address::constraints_inverse(&corrupt) } else { address::fields_inverse(&corrupt) }.unwrap_err();
            println!("ERROR family={family} mode={mode} oversized_trailer={error}");
            if mode != 0 {
                let mut corrupt = raw.clone();
                // Invalid object magic reaches the changed parser path in both versions.
                corrupt[0] ^= 1;
                let error = if family == "constraints" { address::constraints_inverse(&corrupt) } else { address::fields_inverse(&corrupt) }.unwrap_err();
                println!("ERROR family={family} mode={mode} invalid_magic={error}");
            }
        }
    }
}
