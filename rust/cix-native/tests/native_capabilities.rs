use cix_native::c_api::*;
use cix_native::c_capabilities_api::*;
use std::{ffi::c_void, mem::{offset_of, size_of}, ptr};

#[test]
fn native_capability_layout_and_scope() {
    type V = cix_native_buffer_capabilities_v1;
    assert_eq!(size_of::<V>(), 40);
    assert_eq!(offset_of!(V, cix_decode_families), 8);
    assert_eq!(offset_of!(V, standard_decode_formats), 16);
    assert_eq!(offset_of!(V, execution_flags), 24);
    assert_eq!(offset_of!(V, default_workers), 32);
    let mut a = [0u8; 40];
    assert_eq!(unsafe { cix_native_buffer_capabilities_query(1, a.as_mut_ptr().cast(), a.len()) }, CIX_STATUS_OK);
    let v = unsafe { ptr::read_unaligned(a.as_ptr().cast::<V>()) };
    assert_eq!((v.abi_version, v.struct_size, v.default_workers, v.reserved), (1,40,1,0));
    assert_eq!((v.cix_decode_families, v.standard_decode_formats, v.execution_flags), (0x3f,0x1ff,0xff));
    assert_eq!(v.default_workers as usize, cix_native::core::NativeOptions::default().workers);
}
#[test]
fn capability_rejections_preserve_destination() {
    let mut data = [0xa5u8; 48];
    for (version, count, status) in [(99,48,CIX_STATUS_INVALID_OPTIONS),(1,39,CIX_STATUS_OUTPUT_TOO_SMALL),(1,0,CIX_STATUS_OUTPUT_TOO_SMALL),(1,usize::MAX,CIX_STATUS_INVALID_ARGUMENT)] {
        assert_eq!(unsafe { cix_native_buffer_capabilities_query(version, data.as_mut_ptr().cast(), count) },status);
        assert_eq!(data,[0xa5;48]);
    }
    assert_eq!(unsafe { cix_native_buffer_capabilities_query(1, ptr::null_mut::<c_void>(),40) }, CIX_STATUS_INVALID_ARGUMENT);
}
#[test]
fn capability_unaligned_prefix_is_deterministic() {
    let mut data = [0xa5u8; 50];
    let out = unsafe { data.as_mut_ptr().add(1) };
    assert_eq!(unsafe { cix_native_buffer_capabilities_query(1,out.cast(),48) }, CIX_STATUS_OK);
    assert_eq!(data[0],0xa5);
    assert_eq!(&data[41..], &[0xa5;9]);
    let expected = data[1..41].to_vec();
    for _ in 0..8 {
        assert_eq!(unsafe { cix_native_buffer_capabilities_query(1,out.cast(),48) },CIX_STATUS_OK);
        assert_eq!(&data[1..41],expected.as_slice());
    }
}
