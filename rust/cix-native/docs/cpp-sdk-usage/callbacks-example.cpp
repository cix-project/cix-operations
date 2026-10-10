#include <cix_stream_callbacks.hpp>
#include <algorithm>
#include <cstring>
#include <vector>

std::vector<std::uint8_t> archive_bytes(const std::vector<std::uint8_t>& bytes) {
    auto options = cix::Context::default_options();
    options.profile = CIX_PROFILE_FAST;
    options.workers = 1;
    cix::StreamEncoder encoder(options);
    std::uint8_t input[13], output[3];
    std::size_t position = 0;
    std::vector<std::uint8_t> archive;
    auto read = [&](std::uint8_t* destination, std::size_t capacity) {
        auto n = std::min(capacity, bytes.size() - position);
        if (n) std::memcpy(destination, bytes.data() + position, n);
        position += n;
        return n; // zero only when this finite source is exhausted
    };
    auto write = [&](const std::uint8_t* data, std::size_t n) {
        archive.insert(archive.end(), data, data + n);
        return n;
    };
    cix::encode_callbacks(encoder, read, write, input, sizeof input,
                          output, sizeof output);
    return archive; // finish and all pending output have been drained
}
