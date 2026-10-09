#include <cix_formats.hpp>
#include <algorithm>
#include <array>
#include <vector>

int main() {
    for (auto format : {cix::StandardFormat::gzip, cix::StandardFormat::zstd}) {
        const auto options = cix::standard_format_options(
            format, 6, 4 * 1024 * 1024, 128 * 1024 * 1024);
        for (std::size_t size : {std::size_t(0), std::size_t(4096)}) {
            std::vector<std::uint8_t> input(size);
            for (std::size_t i = 0; i < size; ++i) input[i] = (i * 37) & 255;
            const auto query = cix::encode_format_into(options, input.data(), size, nullptr, 0);
            if (query.status != CIX_STATUS_OUTPUT_TOO_SMALL || !query.written) return 1;
            std::array<std::uint8_t, 1> sentinel{{0xa5}};
            auto small = cix::encode_format_into(options, input.data(), size,
                                                 sentinel.data(), sentinel.size());
            if (small.status != CIX_STATUS_OUTPUT_TOO_SMALL || small.written != query.written ||
                sentinel[0] != 0xa5) return 2;
            std::vector<std::uint8_t> encoded(query.written);
            auto encoded_result = cix::encode_format_into(options, input.data(), size,
                                                          encoded.data(), encoded.size());
            if (encoded_result.status != CIX_STATUS_OK || encoded_result.written != encoded.size()) return 3;
            auto decoded_query = cix::decode_format_into(options, encoded.data(), encoded.size(), nullptr, 0);
            if (decoded_query.written != size || decoded_query.status !=
                (size ? CIX_STATUS_OUTPUT_TOO_SMALL : CIX_STATUS_OK)) return 4;
            if (size) {
                small = cix::decode_format_into(options, encoded.data(), encoded.size(), sentinel.data(), 1);
                if (small.status != CIX_STATUS_OUTPUT_TOO_SMALL || small.written != size || sentinel[0] != 0xa5) return 5;
            }
            std::vector<std::uint8_t> restored(size), independent(size);
            auto result = cix::decode_format_into(options, encoded.data(), encoded.size(), restored.data(), size);
            if (result.status != CIX_STATUS_OK || result.written != size || restored != input) return 6;
            std::size_t c_written = 0;
            if (cix_format_decode_v1(&options, encoded.data(), encoded.size(), independent.data(), size,
                                     &c_written) != CIX_STATUS_OK || c_written != size || independent != input) return 7;
        }
        auto invalid = options;
        invalid.abi_version = 0;
        auto result = cix::encode_format_into(invalid, nullptr, 0, nullptr, 0);
        if (result.status != CIX_STATUS_INVALID_OPTIONS || result.written != 0) return 8;
        invalid = options; invalid.format = 0;
        result = cix::encode_format_into(invalid, nullptr, 0, nullptr, 0);
        if (result.status != CIX_STATUS_INVALID_OPTIONS || result.written != 0) return 9;
        result = cix::encode_format_into(options, nullptr, 1, nullptr, 0);
        if (result.status != CIX_STATUS_INVALID_ARGUMENT || result.written != 0) return 10;
    }
    return 0;
}
