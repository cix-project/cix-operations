#include "cix.hpp"
#include "cix_capabilities.hpp" // reverse header order; no Context is created
#include <cassert>
#include <initializer_list>

int main() {
    using cix::NativeBufferCapabilities;
    using cix::NativeCixFamily;
    using cix::NativeStandardFormat;
    NativeBufferCapabilities value;
    assert(NativeBufferCapabilities::query(
        value, CIX_NATIVE_CAPABILITIES_ABI_VERSION_1) == CIX_STATUS_OK);
    assert(value.abi_version() == CIX_NATIVE_CAPABILITIES_ABI_VERSION_1);
    assert(value.struct_size() == sizeof(cix_native_buffer_capabilities_v1));
    for (NativeCixFamily family : {NativeCixFamily::G1, NativeCixFamily::G2,
             NativeCixFamily::M5, NativeCixFamily::M6, NativeCixFamily::B1,
             NativeCixFamily::Z1}) {
        assert(value.supports(family));
    }
    for (NativeStandardFormat format : {NativeStandardFormat::Gzip,
             NativeStandardFormat::Zlib, NativeStandardFormat::Deflate,
             NativeStandardFormat::Bzip2, NativeStandardFormat::Xz,
             NativeStandardFormat::Zstd, NativeStandardFormat::Brotli,
             NativeStandardFormat::Lz4Frame, NativeStandardFormat::SnappyFramed}) {
        assert(value.supports(format));
    }
    assert(value.default_workers() == 1 && value.single_worker_default());
    assert(value.process_free() && value.host_scheduled() && value.complete_buffer());
    assert(value.cooperative_budgets() && value.no_c_deadline_option());
    assert(value.no_hard_rss_cap() && value.no_full_engine_fallback());
    assert(value.no_c_cancellation_option());
    assert(!value.supports(static_cast<NativeCixFamily>(UINT64_MAX)));
    assert(!value.supports(static_cast<NativeStandardFormat>(UINT32_MAX)));
    return 0;
}
