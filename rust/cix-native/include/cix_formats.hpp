#ifndef CIX_FORMATS_HPP
#define CIX_FORMATS_HPP

#include <cstddef>
#include <cstdint>
#include "cix_formats.h"

namespace cix {

/** Standard wire formats for complete-buffer operations, not CIX streams. */
enum class StandardFormat : std::uint32_t {
    gzip = CIX_FORMAT_GZIP, zlib = CIX_FORMAT_ZLIB,
    deflate = CIX_FORMAT_DEFLATE, bzip2 = CIX_FORMAT_BZIP2,
    xz = CIX_FORMAT_XZ, zstd = CIX_FORMAT_ZSTD,
    brotli = CIX_FORMAT_BROTLI, lz4_frame = CIX_FORMAT_LZ4_FRAME,
    snappy_framed = CIX_FORMAT_SNAPPY_FRAMED
};

/** Construct a complete ABI record. The native operation validates all values.
 * memory_limit is native workspace accounting, not an OS RSS limit. */
inline cix_format_options_v1 standard_format_options(
    StandardFormat format, std::uint32_t level,
    std::uint64_t output_limit, std::uint64_t memory_limit) noexcept {
    return {CIX_FORMAT_ABI_V1, sizeof(cix_format_options_v1),
            static_cast<std::uint32_t>(format), level, output_limit, memory_limit};
}

/** Exact native status and written/required capacity; no exception translation. */
struct FormatBufferResult {
    int status;
    std::size_t written;
};

/** One native call into caller-owned, disjoint buffers. No output allocation or
 * retry. OUTPUT_TOO_SMALL retains required capacity and leaves output untouched.
 * NULL buffers are valid only with zero length. Native validation and limits apply. */
inline FormatBufferResult encode_format_into(
    const cix_format_options_v1 &options, const std::uint8_t *input,
    std::size_t input_size, std::uint8_t *output, std::size_t output_capacity) {
    std::size_t written = 0;
    const int status = cix_format_encode_v1(&options, input, input_size,
                                          output, output_capacity, &written);
    return {status, written};
}

/** Decode one complete selected standard-format buffer under the same contract. */
inline FormatBufferResult decode_format_into(
    const cix_format_options_v1 &options, const std::uint8_t *input,
    std::size_t input_size, std::uint8_t *output, std::size_t output_capacity) {
    std::size_t written = 0;
    const int status = cix_format_decode_v1(&options, input, input_size,
                                          output, output_capacity, &written);
    return {status, written};
}

}  // namespace cix
#endif
