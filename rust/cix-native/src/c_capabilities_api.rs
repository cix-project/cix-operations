//! Discovery for the linked, process-free complete-buffer C APIs.
use crate::c_api::{CIX_STATUS_INVALID_ARGUMENT, CIX_STATUS_INVALID_OPTIONS,
    CIX_STATUS_OK, CIX_STATUS_OUTPUT_TOO_SMALL};
use std::{ffi::c_void, mem::size_of, ptr};

pub const CIX_NATIVE_CAPABILITIES_ABI_VERSION_1: u32 = 1;
#[repr(C)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct cix_native_buffer_capabilities_v1 {
    pub abi_version: u32,
    pub struct_size: u32,
    pub cix_decode_families: u64,
    pub standard_decode_formats: u64,
    pub execution_flags: u64,
    pub default_workers: u32,
    pub reserved: u32,
}

/// Masks follow the unconditional native engine and selected standard-format
/// decoder branches. They are not the CLI/full-engine specialist catalogue.
const V1: cix_native_buffer_capabilities_v1 = cix_native_buffer_capabilities_v1 {
    abi_version: CIX_NATIVE_CAPABILITIES_ABI_VERSION_1,
    struct_size: size_of::<cix_native_buffer_capabilities_v1>() as u32,
    cix_decode_families: 0x3f,
    standard_decode_formats: 0x1ff,
    execution_flags: 0xff,
    default_workers: 1,
    reserved: 0,
};

/// # Safety
/// For success, out must identify a writable v1 prefix, without concurrent
/// accesses. No output bytes are read; arbitrary non-NULL pointers cannot be
/// validated. Larger advertised storage retains its trailing bytes.
#[no_mangle]
pub unsafe extern "C" fn cix_native_buffer_capabilities_query(
    abi_version: u32, out: *mut c_void, out_size: usize,
) -> i32 {
    if out.is_null() || out_size > isize::MAX as usize
        || (out as usize).checked_add(out_size).is_none() {
        return CIX_STATUS_INVALID_ARGUMENT;
    }
    if abi_version != CIX_NATIVE_CAPABILITIES_ABI_VERSION_1 {
        return CIX_STATUS_INVALID_OPTIONS;
    }
    if out_size < size_of::<cix_native_buffer_capabilities_v1>() {
        return CIX_STATUS_OUTPUT_TOO_SMALL;
    }
    // SAFETY: caller guarantees the writable prefix; unaligned writes preserve
    // the C ABI's byte-buffer contract without forming an aligned reference.
    unsafe { ptr::write_unaligned(out.cast::<cix_native_buffer_capabilities_v1>(), V1) };
    CIX_STATUS_OK
}
