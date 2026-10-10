#include <cix_dictionary.hpp>
#include <stdexcept>
#include <vector>

std::vector<std::uint8_t> dictionary_roundtrip() {
    using Bytes = std::vector<std::uint8_t>;
    constexpr std::uint64_t memory = 16 * 1024 * 1024;
    Bytes asset(1024), input(4096);
    for (std::size_t i = 0; i < asset.size(); ++i)
        asset[i] = static_cast<std::uint8_t>(i * 37);
    for (std::size_t i = 0; i < input.size(); ++i)
        input[i] = asset[i % asset.size()];
    cix::ZstdDictionary dictionary(asset.data(), asset.size(), memory);
    auto identity = dictionary.identity();
    auto options = cix::ZstdDictionary::options(3, 1024 * 1024, memory);
    auto size = dictionary.encode(options, input.data(), input.size(), nullptr, 0);
    if (size.status != CIX_STATUS_OUTPUT_TOO_SMALL)
        throw std::runtime_error("expected output capacity query");
    Bytes frame(size.written);
    auto encoded = dictionary.encode(options, input.data(), input.size(),
                                     frame.data(), frame.size());
    if (encoded.status != CIX_STATUS_OK || encoded.written != frame.size())
        throw std::runtime_error("dictionary encode failed");
    auto needed = dictionary.decode(options, identity, frame.data(), frame.size(),
                                     nullptr, 0);
    if (needed.status != CIX_STATUS_OUTPUT_TOO_SMALL)
        throw std::runtime_error("expected plaintext capacity query");
    Bytes restored(needed.written);
    auto decoded = dictionary.decode(options, identity, frame.data(), frame.size(),
                                      restored.data(), restored.size());
    if (decoded.status != CIX_STATUS_OK || decoded.written != restored.size()
        || restored != input)
        throw std::runtime_error("dictionary roundtrip failed");
    return restored;
}
