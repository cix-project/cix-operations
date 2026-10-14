#include "cix_capabilities.hpp"
#include "cix.hpp" // co-inclusion with the unchanged SDK namespace/error API
#include <cassert>
#include <initializer_list>
#include <cstring>
#include <type_traits>

namespace {
cix_native_buffer_capabilities_v1 reply{};
cix_status next_status = CIX_STATUS_OK;
std::uint32_t seen_version = 0;
std::size_t seen_size = 0;
unsigned calls = 0;

std::uint64_t standard_bit(cix_standard_format format) {
    return std::uint64_t{1} << (static_cast<std::uint32_t>(format) - 1);
}
cix_native_buffer_capabilities_v1 valid_reply() {
    cix_native_buffer_capabilities_v1 value{};
    value.abi_version = CIX_NATIVE_CAPABILITIES_ABI_VERSION_1;
    value.struct_size = sizeof(value);
    value.cix_decode_families = CIX_NATIVE_DECODE_CIXG1;
    value.standard_decode_formats = standard_bit(CIX_FORMAT_GZIP);
    value.execution_flags = CIX_NATIVE_PROCESS_FREE | CIX_NATIVE_HOST_SCHEDULED |
        CIX_NATIVE_COMPLETE_BUFFER | CIX_NATIVE_COOPERATIVE_BUDGETS |
        CIX_NATIVE_NO_C_DEADLINE_OPTION | CIX_NATIVE_NO_HARD_RSS_CAP |
        CIX_NATIVE_NO_FULL_ENGINE_FALLBACK | CIX_NATIVE_NO_C_CANCELLATION_OPTION;
    value.default_workers = 1;
    return value;
}
void unchanged(const cix::NativeBufferCapabilities& value,
               const cix::NativeBufferCapabilities& before) {
    assert(value.abi_version() == before.abi_version());
    assert(value.struct_size() == before.struct_size());
    assert(value.cix_decode_mask() == before.cix_decode_mask());
    assert(value.standard_decode_mask() == before.standard_decode_mask());
    assert(value.execution_flags() == before.execution_flags());
    assert(value.default_workers() == before.default_workers());
}
} // namespace

// A test-only substitute checks the new C++ boundary, not the C library ABI.
extern "C" cix_status cix_native_buffer_capabilities_query(
    std::uint32_t version, void* out, std::size_t size) {
    ++calls;
    seen_version = version;
    seen_size = size;
    assert(out != nullptr);
    assert(size == sizeof(cix_native_buffer_capabilities_v1));
    if (next_status != CIX_STATUS_OK) {
        // Even a broken provider writing before failure must not mutate the
        // caller's previously successful C++ value.
        std::memset(out, 0xa5, size);
        return next_status;
    }
    std::memcpy(out, &reply, sizeof(reply));
    return CIX_STATUS_OK;
}

int main() {
    using cix::NativeBufferCapabilities;
    using cix::NativeCixFamily;
    using cix::NativeStandardFormat;
    static_assert(std::is_trivially_copyable<NativeBufferCapabilities>::value, "");
    static_assert(noexcept(NativeBufferCapabilities::query(
        *static_cast<NativeBufferCapabilities*>(nullptr))), "");
    static_assert(sizeof(cix_native_buffer_capabilities_v1) == 40, "");
    static_assert(offsetof(cix_native_buffer_capabilities_v1, abi_version) == 0, "");
    static_assert(offsetof(cix_native_buffer_capabilities_v1, struct_size) == 4, "");
    static_assert(offsetof(cix_native_buffer_capabilities_v1, cix_decode_families) == 8, "");
    static_assert(offsetof(cix_native_buffer_capabilities_v1, standard_decode_formats) == 16, "");
    static_assert(offsetof(cix_native_buffer_capabilities_v1, execution_flags) == 24, "");
    static_assert(offsetof(cix_native_buffer_capabilities_v1, default_workers) == 32, "");
    static_assert(offsetof(cix_native_buffer_capabilities_v1, reserved) == 36, "");

    NativeBufferCapabilities value;
    assert(value.abi_version() == 0);
    assert(!value.supports(NativeCixFamily::G1));
    reply = valid_reply();
    assert(NativeBufferCapabilities::query(value) == CIX_STATUS_OK);
    assert(calls == 1);
    assert(seen_version == CIX_NATIVE_CAPABILITIES_ABI_VERSION_1);
    assert(seen_size == sizeof(reply));
    assert(value.supports(NativeCixFamily::G1));
    assert(!value.supports(NativeCixFamily::G2));
    assert(value.supports(NativeStandardFormat::Gzip));
    assert(!value.supports(NativeStandardFormat::Zstd));
    assert(!value.supports(static_cast<NativeCixFamily>(0)));
    assert(!value.supports(static_cast<NativeCixFamily>(UINT64_MAX)));
    assert(!value.supports(static_cast<NativeStandardFormat>(0)));
    assert(!value.supports(static_cast<NativeStandardFormat>(UINT32_MAX)));
    assert(value.single_worker_default());
    assert(value.process_free() && value.host_scheduled() && value.complete_buffer());
    assert(value.cooperative_budgets() && value.no_c_deadline_option());
    assert(value.no_hard_rss_cap() && value.no_full_engine_fallback());
    assert(value.no_c_cancellation_option());

    const NativeBufferCapabilities before = value;
    for (cix_status status : {CIX_STATUS_INVALID_ARGUMENT, CIX_STATUS_INVALID_OPTIONS,
             CIX_STATUS_OUTPUT_TOO_SMALL, CIX_STATUS_CODEC_ERROR, CIX_STATUS_PANIC,
             CIX_STATUS_RESOURCE_LIMIT}) {
        next_status = status;
        assert(NativeBufferCapabilities::query(value) == status);
        unchanged(value, before);
    }
    next_status = CIX_STATUS_OK;
    for (unsigned malformed = 0; malformed != 4; ++malformed) {
        reply = valid_reply();
        if (malformed == 0) reply.abi_version += 1;
        if (malformed == 1) reply.struct_size -= 1;
        if (malformed == 2) reply.struct_size += 1;
        if (malformed == 3) reply.reserved = 1;
        assert(NativeBufferCapabilities::query(value) == CIX_STATUS_INVALID_OPTIONS);
        unchanged(value, before);
    }
    reply = valid_reply();
    assert(NativeBufferCapabilities::query(value, UINT32_MAX) ==
           CIX_STATUS_INVALID_OPTIONS);
    assert(seen_version == UINT32_MAX);
    unchanged(value, before);

    reply = valid_reply();
    reply.default_workers = 4;
    reply.execution_flags = 0;
    reply.cix_decode_families = CIX_NATIVE_DECODE_CIXZ1;
    reply.standard_decode_formats = standard_bit(CIX_FORMAT_ZSTD);
    assert(NativeBufferCapabilities::query(value) == CIX_STATUS_OK);
    assert(value.supports(NativeCixFamily::Z1));
    assert(!value.supports(NativeCixFamily::G1));
    assert(value.supports(NativeStandardFormat::Zstd));
    assert(!value.supports(NativeStandardFormat::Gzip));
    assert(!value.single_worker_default());
    assert(!value.process_free() && !value.host_scheduled() && !value.complete_buffer());
    assert(!value.cooperative_budgets() && !value.no_c_deadline_option());
    assert(!value.no_hard_rss_cap() && !value.no_full_engine_fallback());
    assert(!value.no_c_cancellation_option());
    assert(before.supports(NativeCixFamily::G1));
    assert(before.single_worker_default());
    return 0;
}
