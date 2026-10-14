package cix

/*
#cgo pkg-config: cix-native
#include <cix.h>
*/
import "C"

import "unsafe"

// The returned struct_size field must be able to describe the selected C type.
// This is a compile-time constraint; no query or native initialization runs.
const _ uint32 = C.sizeof_cix_native_buffer_capabilities_v1

// NativeBufferCapabilities is an owned value snapshot of the linked native
// complete-buffer descriptor. It contains no native pointers or handles.
// Masks retain all 64 bits, including unknown bits; zero is not a successful
// query unless QueryNativeBufferCapabilities returned a nil error.
//
// CIXDecodeFamilies describes linked native decoder families, not acceptance
// of every archive variant. StandardDecodeFormats uses bit (CIX_FORMAT_* - 1)
// from cix_formats.h for its separate selected-standard-buffer operations.
// Neither mask advertises HTTP/gRPC encoders, full-engine/CIXW1 support,
// provider or target qualification, or redistribution rights. ExecutionFlags
// does not promise hard RSS, deadline or cancellation enforcement.
type NativeBufferCapabilities struct {
	ABIVersion            uint32
	StructSize            uint32
	CIXDecodeFamilies     uint64
	StandardDecodeFormats uint64
	ExecutionFlags        uint64
	DefaultWorkers        uint32
	// Reserved preserves the returned reserved field without interpreting it.
	Reserved uint32
}

// QueryNativeBufferCapabilities queries the linked library without creating a
// Context or performing input, provider, file or process work. It requires the
// capability-query symbol and its matching v1 C header; an older SDK may fail
// compilation or linking. It does not probe or acquire an alternative provider.
//
// On native failure it returns the zero value and the original status through
// the existing *Error convention. An OK reply with an incompatible ABI version
// or prefix size returns the zero value and StatusInvalidOptions instead.
// Returned masks and worker counts are copied without filtering or defaults.
func QueryNativeBufferCapabilities() (NativeBufferCapabilities, error) {
	// The actual C type is writable, integer-only storage. C receives its
	// address only for this synchronous call and retains no pointer to it.
	var native C.cix_native_buffer_capabilities_v1
	status := C.cix_native_buffer_capabilities_query(
		C.CIX_NATIVE_CAPABILITIES_ABI_VERSION_1,
		unsafe.Pointer(&native),
		C.size_t(C.sizeof_cix_native_buffer_capabilities_v1),
	)
	if status != C.CIX_STATUS_OK {
		return NativeBufferCapabilities{}, statusError(Status(status), "query native buffer capabilities")
	}
	if native.abi_version != C.CIX_NATIVE_CAPABILITIES_ABI_VERSION_1 ||
		uint64(native.struct_size) != uint64(C.sizeof_cix_native_buffer_capabilities_v1) {
		return NativeBufferCapabilities{}, statusError(StatusInvalidOptions, "native buffer capabilities: incompatible ABI version or size")
	}
	return NativeBufferCapabilities{
		ABIVersion:            uint32(native.abi_version),
		StructSize:            uint32(native.struct_size),
		CIXDecodeFamilies:     uint64(native.cix_decode_families),
		StandardDecodeFormats: uint64(native.standard_decode_formats),
		ExecutionFlags:        uint64(native.execution_flags),
		DefaultWorkers:        uint32(native.default_workers),
		Reserved:              uint32(native.reserved),
	}, nil
}
