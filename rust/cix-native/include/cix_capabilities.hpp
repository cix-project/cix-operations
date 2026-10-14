#ifndef CIX_CAPABILITIES_HPP
#define CIX_CAPABILITIES_HPP

#include "cix.h"
#include "cix_formats.h"
#include <cstddef>
#include <cstdint>
#include <type_traits>

namespace cix {

/** Native entry families; CIXF1 footer metadata and CIXW1 are not entries here. */
enum class NativeCixFamily : std::uint64_t {
    G1 = CIX_NATIVE_DECODE_CIXG1,
    G2 = CIX_NATIVE_DECODE_CIXG2,
    M5 = CIX_NATIVE_DECODE_CIXM5,
    M6 = CIX_NATIVE_DECODE_CIXM6,
    B1 = CIX_NATIVE_DECODE_CIXB1,
    Z1 = CIX_NATIVE_DECODE_CIXZ1
};

/** These formats use the separate cix_formats.h complete-buffer API. */
enum class NativeStandardFormat : std::uint32_t {
    Gzip = CIX_FORMAT_GZIP,
    Zlib = CIX_FORMAT_ZLIB,
    Deflate = CIX_FORMAT_DEFLATE,
    Bzip2 = CIX_FORMAT_BZIP2,
    Xz = CIX_FORMAT_XZ,
    Zstd = CIX_FORMAT_ZSTD,
    Brotli = CIX_FORMAT_BROTLI,
    Lz4Frame = CIX_FORMAT_LZ4_FRAME,
    SnappyFramed = CIX_FORMAT_SNAPPY_FRAMED
};

/**
 * An independent value snapshot of the linked native buffer descriptor.
 * Querying creates no context and performs no allocation, input/provider/file
 * or process work. It neither takes ownership nor promises every archive
 * variant, hard RSS enforcement, deadline enforcement or full-engine coverage.
 * Requires a library exporting cix_native_buffer_capabilities_query and its
 * matching v1 C header; an older installed library may lack that symbol.
 * This status-returning query is noexcept and does not construct StatusError.
 * An embedding may present a returned status through the existing StatusError
 * convention at its own exception boundary. No Context lifetime is involved.
 */
class NativeBufferCapabilities {
public:
    NativeBufferCapabilities() noexcept = default;

    /** The fixed-size local destination is committed only on a valid success.
     * C failure statuses pass through unchanged and leave out unchanged.
     * An OK reply with a mismatched v1 prefix is rejected as INVALID_OPTIONS.
     * abi_version is forwarded explicitly; discovery normally requests v1.
     */
    static cix_status query(NativeBufferCapabilities& out,
                            std::uint32_t abi_version =
                                CIX_NATIVE_CAPABILITIES_ABI_VERSION_1) noexcept {
        cix_native_buffer_capabilities_v1 next{};
        const cix_status status = cix_native_buffer_capabilities_query(
            abi_version, &next, sizeof(next));
        if (status != CIX_STATUS_OK) {
            return status;
        }
        if (abi_version != CIX_NATIVE_CAPABILITIES_ABI_VERSION_1 ||
            next.abi_version != CIX_NATIVE_CAPABILITIES_ABI_VERSION_1 ||
            next.struct_size != sizeof(next) || next.reserved != 0) {
            return CIX_STATUS_INVALID_OPTIONS;
        }
        out.value_ = next;
        return CIX_STATUS_OK;
    }

    std::uint32_t abi_version() const noexcept { return value_.abi_version; }
    std::uint32_t struct_size() const noexcept { return value_.struct_size; }
    std::uint64_t cix_decode_mask() const noexcept {
        return value_.cix_decode_families;
    }
    std::uint64_t standard_decode_mask() const noexcept {
        return value_.standard_decode_formats;
    }
    std::uint64_t execution_flags() const noexcept {
        return value_.execution_flags;
    }
    std::uint32_t default_workers() const noexcept {
        return value_.default_workers;
    }
    bool single_worker_default() const noexcept { return default_workers() == 1; }

    bool supports(NativeCixFamily family) const noexcept {
        switch (family) {
        case NativeCixFamily::G1:
        case NativeCixFamily::G2:
        case NativeCixFamily::M5:
        case NativeCixFamily::M6:
        case NativeCixFamily::B1:
        case NativeCixFamily::Z1:
            return (value_.cix_decode_families &
                    static_cast<std::uint64_t>(family)) != 0;
        }
        return false;
    }

    bool supports(NativeStandardFormat format) const noexcept {
        switch (format) {
        case NativeStandardFormat::Gzip:
        case NativeStandardFormat::Zlib:
        case NativeStandardFormat::Deflate:
        case NativeStandardFormat::Bzip2:
        case NativeStandardFormat::Xz:
        case NativeStandardFormat::Zstd:
        case NativeStandardFormat::Brotli:
        case NativeStandardFormat::Lz4Frame:
        case NativeStandardFormat::SnappyFramed:
            return (value_.standard_decode_formats &
                    (std::uint64_t{1} <<
                     (static_cast<std::uint32_t>(format) - 1))) != 0;
        }
        return false;
    }

    bool process_free() const noexcept { return has(CIX_NATIVE_PROCESS_FREE); }
    bool host_scheduled() const noexcept { return has(CIX_NATIVE_HOST_SCHEDULED); }
    bool complete_buffer() const noexcept { return has(CIX_NATIVE_COMPLETE_BUFFER); }
    bool cooperative_budgets() const noexcept {
        return has(CIX_NATIVE_COOPERATIVE_BUDGETS);
    }
    bool no_c_deadline_option() const noexcept {
        return has(CIX_NATIVE_NO_C_DEADLINE_OPTION);
    }
    bool no_hard_rss_cap() const noexcept { return has(CIX_NATIVE_NO_HARD_RSS_CAP); }
    bool no_full_engine_fallback() const noexcept {
        return has(CIX_NATIVE_NO_FULL_ENGINE_FALLBACK);
    }
    bool no_c_cancellation_option() const noexcept {
        return has(CIX_NATIVE_NO_C_CANCELLATION_OPTION);
    }

private:
    bool has(std::uint64_t flag) const noexcept {
        return (value_.execution_flags & flag) != 0;
    }
    cix_native_buffer_capabilities_v1 value_{};
};

static_assert(std::is_standard_layout<cix_native_buffer_capabilities_v1>::value,
              "native capability C prefix must have standard layout");
static_assert(std::is_trivially_copyable<NativeBufferCapabilities>::value,
              "native capabilities must remain an independent value");
static_assert(sizeof(NativeBufferCapabilities) ==
                  sizeof(cix_native_buffer_capabilities_v1),
              "native capabilities must retain only the v1 value");

} // namespace cix

#endif // CIX_CAPABILITIES_HPP
