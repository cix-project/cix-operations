// Installed SDK embedding example, C++17.
// Requires the new installed cix.h/cix_capabilities.hpp/cix_formats.h and a
// matching library exporting cix_native_buffer_capabilities_query.
// An older installed SDK/library is not a substitute for that prerequisite.
// This discovers only native complete-buffer support, not the full engine.
// The capability query itself has no input, context or provider work.
// Any subsequent decoding uses the caller's buffers and selected options.
// Error presentation below uses the existing cix::StatusError convention;
// constructing the exception is the embedding's error path, not query work.
// The companion CMakeLists.txt links the installed CIX::native imported target.

#include <cix.hpp>
#include <cix_capabilities.hpp>
#include <array>
#include <cstdio>

int run_example() {
    cix::NativeBufferCapabilities capabilities;
    const cix_status query_status = cix::NativeBufferCapabilities::query(
        capabilities, CIX_NATIVE_CAPABILITIES_ABI_VERSION_1);
    if (query_status != CIX_STATUS_OK) {
        throw cix::StatusError(
            query_status, "cix_native_buffer_capabilities_query failed",
            cix::ErrorMessage::operation_failed,
            "cix_native_buffer_capabilities_query");
    }

    if (!capabilities.supports(cix::NativeStandardFormat::Gzip) ||
        !capabilities.process_free() || !capabilities.host_scheduled() ||
        !capabilities.complete_buffer() ||
        !capabilities.single_worker_default() ||
        !capabilities.no_full_engine_fallback()) {
        std::fprintf(stderr, "The selected native buffer path is unavailable.\n");
        return 2;
    }

    // Formats are a separate stateless buffer API. Discovery of gzip does not
    // advertise CIXW1, specialist full-engine routes, or every gzip variant.
    // Host scheduling remains the embedding's responsibility. Admission
    // budgets below are not hard RSS enforcement or a hard deadline.
    if (!capabilities.cooperative_budgets() ||
        !capabilities.no_hard_rss_cap() ||
        !capabilities.no_c_deadline_option() ||
        !capabilities.no_c_cancellation_option()) {
        std::fprintf(stderr, "Review the linked library's execution contract.\n");
        return 2;
    }

    // A complete empty gzip member: fixed empty DEFLATE block, zero CRC/size.
    // Replace this member and caller-owned output storage in the embedding.
    constexpr std::array<std::uint8_t, 20> input{
        0x1f, 0x8b, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x03,
        0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00
    };
    std::array<std::uint8_t, 1> output{};
    cix_format_options_v1 options{};
    options.abi_version = CIX_FORMAT_ABI_V1;
    options.struct_size = sizeof(options);
    options.format = CIX_FORMAT_GZIP;
    options.level = 0;
    options.output_limit = output.size();
    options.memory_limit = UINT64_C(128) * 1024 * 1024;
    std::size_t written = 0;
    const int decode_status = cix_format_decode_v1(
        &options, input.data(), input.size(), output.data(), output.size(),
        &written);
    if (decode_status != CIX_STATUS_OK) {
        throw cix::StatusError(
            static_cast<cix_status>(decode_status), "cix_format_decode_v1 failed",
            cix::ErrorMessage::operation_failed, "cix_format_decode_v1");
    }
    if (written != 0) {
        std::fprintf(stderr, "The empty gzip member produced unexpected bytes.\n");
        return 3;
    }
    std::printf("Native buffer capability v%u: default workers=%u; gzip selected.\n",
                capabilities.abi_version(), capabilities.default_workers());
    return 0;
}

int main() {
    try {
        return run_example();
    } catch (const cix::StatusError& error) {
        std::fprintf(stderr, "%s (status=%d)\n", error.what(),
                     static_cast<int>(error.status()));
        return 3;
    }
}
