// SPDX-License-Identifier: MIT
#ifndef CIX_IOSTREAM_HPP
#define CIX_IOSTREAM_HPP
#include <algorithm>
#include <array>
#include <cstdint>
#include <istream>
#include <ostream>
#include "cix_stream.hpp"

namespace cix {
struct StreamLimits { std::uint64_t input_bytes; std::uint64_t output_bytes; };
struct StreamTransfer { std::uint64_t input_bytes; std::uint64_t output_bytes; };
namespace iostream_detail {
[[noreturn]] inline void fail(const char *message) { throw std::ios_base::failure(message); }
inline std::size_t read(std::istream &source, std::uint8_t *data, std::size_t count) {
    try { source.read(reinterpret_cast<char *>(data), static_cast<std::streamsize>(count)); }
    catch (const std::ios_base::failure &) {
        if (!source.eof() || source.bad()) throw;
    }
    if (source.bad() || (source.fail() && !source.eof())) fail("CIX input read failed");
    const auto got = source.gcount();
    if (got < 0 || static_cast<std::size_t>(got) > count) fail("CIX invalid input count");
    return static_cast<std::size_t>(got);
}
// At the input limit or a decoded footer, inspect EOF with at most one extra byte.
inline void require_eof(std::istream &source) {
    if (source.bad() || (source.fail() && !source.eof())) fail("CIX input failed");
    if (source.eof()) return;
    char byte = 0;
    try { source.get(byte); }
    catch (const std::ios_base::failure &) {
        if (!source.eof() || source.bad()) throw;
    }
    if (source.bad() || (source.fail() && !source.eof())) fail("CIX input probe failed");
    if (!source.eof()) fail("CIX input limit or trailing bytes");
}
template<class Native>
inline StreamTransfer transfer(std::istream &source, std::ostream &sink,
                               StreamLimits limits, Native &native, bool decode) {
    if (!source.good() || !sink.good()) fail("CIX requires initially good streams");
    std::array<std::uint8_t, 4096> input{};
    std::array<std::uint8_t, 1024> output{};
    StreamTransfer total{};
    bool finished = false;
    auto capacity = [&]() {
        const auto remaining = limits.output_bytes - total.output_bytes;
        return static_cast<std::size_t>(std::min<std::uint64_t>(output.size(),
                                      remaining ? remaining : 1));
    };
    auto emit = [&](const cix_stream_result_v1 &progress, std::size_t offered,
                    std::size_t available) {
        if (progress.consumed > offered || progress.produced > available ||
            (progress.state != CIX_STREAM_NEEDS_INPUT &&
             progress.state != CIX_STREAM_NEEDS_OUTPUT && progress.state != CIX_STREAM_FINISHED))
            fail("CIX invalid native progress");
        if (progress.produced > limits.output_bytes - total.output_bytes)
            fail("CIX output limit exceeded");
        if (progress.produced) {
            sink.write(reinterpret_cast<const char *>(output.data()),
                       static_cast<std::streamsize>(progress.produced));
            if (!sink.good()) fail("CIX output write failed");
            total.output_bytes += progress.produced;
        }
    };
    while (!finished) {
        const auto remaining = limits.input_bytes - total.input_bytes;
        if (!remaining) { require_eof(source); break; }
        const auto count = read(source, input.data(),
                               static_cast<std::size_t>(std::min<std::uint64_t>(input.size(), remaining)));
        total.input_bytes += count;
        if (!count) {
            if (!source.eof()) fail("CIX input made no progress");
            break;
        }
        std::size_t offset = 0;
        bool drain = false;
        do {
            const auto available = capacity();
            const auto progress = native.process(input.data() + offset, count - offset,
                                                  output.data(), available);
            emit(progress, count - offset, available);
            offset += progress.consumed;
            if (progress.state == CIX_STREAM_FINISHED) {
                if (!decode || offset != count) fail("CIX unexpected finish or trailing bytes");
                require_eof(source);
                finished = true;
                break;
            }
            drain = progress.state == CIX_STREAM_NEEDS_OUTPUT;
            if (!progress.consumed && !progress.produced && (offset < count || drain))
                fail("CIX native process made no progress");
        } while (offset < count || drain);
        if (source.eof()) break;
    }
    // Also validate decoder completion after a footer; destructor never finishes.
    for (;;) {
        const auto available = capacity();
        const auto progress = native.finish(output.data(), available);
        emit(progress, 0, available);
        if (progress.state == CIX_STREAM_FINISHED) break;
        if (!progress.produced) fail("CIX native finish made no progress");
    }
    sink.flush();
    if (!sink.good()) fail("CIX output flush failed");
    return total;
}
} // namespace iostream_detail

/** Native independent-block CIXG1 only. Explicit limits, fixed scratch buffers.
 * Throws StatusError for native errors and ios_base::failure for limits/I/O.
 * Failure may consume input and leave partial output; discard it. No rollback.
 * EOF probing may consume one byte beyond input_bytes, never forwarded to native.
 * Stream buffers and native state can allocate independently of scratch storage.
 */
inline StreamTransfer encode_stream(std::istream &source, std::ostream &sink,
                                    StreamLimits limits, const cix_options_v1 &options) {
    StreamEncoder encoder(options);
    return iostream_detail::transfer(source, sink, limits, encoder, false);
}
inline StreamTransfer decode_stream(std::istream &source, std::ostream &sink,
                                    StreamLimits limits, const cix_options_v1 &options) {
    StreamDecoder decoder(options);
    return iostream_detail::transfer(source, sink, limits, decoder, true);
}
} // namespace cix
#endif
