// SPDX-License-Identifier: MIT
#ifndef CIX_STREAM_CALLBACKS_HPP
#define CIX_STREAM_CALLBACKS_HPP
#include "cix_stream.hpp"
#include <stdexcept>
#include <functional>
#include <cstdint>
namespace cix {
/** Synchronous CIXG1 encoder callback pump. Both scratch buffers must be
 * nonempty, writable, disjoint and valid throughout the call. Read accepts
 * (uint8_t*, capacity), returns a bounded count; zero means permanent EOF.
 * Write accepts (const uint8_t*, length), returns a bounded positive count.
 * Callbacks must not access the encoder or reuse scratch concurrently.
 * Pending output is delivered before another native call. Callback exceptions
 * propagate unchanged; native failures retain StatusError. After failure the
 * caller must reset/discard the encoder and discard partial archive output.
 * Successful return means finish drained; no destructor output, hidden output
 * allocation, decoder, cancellation or full-engine routing is provided.
 */
template<class Read, class Write>
void encode_callbacks(StreamEncoder &encoder, Read &&read, Write &&write,
                      std::uint8_t *input, std::size_t input_capacity,
                      std::uint8_t *output, std::size_t output_capacity) {
    if (!input || !output || !input_capacity || !output_capacity)
        throw std::invalid_argument("nonempty callback scratch required");
    const auto a = reinterpret_cast<std::uintptr_t>(input);
    const auto b = reinterpret_cast<std::uintptr_t>(output);
    if ((a <= b && b-a < input_capacity) || (b < a && a-b < output_capacity))
        throw std::invalid_argument("callback scratch must be disjoint");
    auto deliver = [&](std::size_t count) {
        if (count > output_capacity) throw std::runtime_error("native output count");
        std::size_t offset = 0;
        while (offset < count) {
            const auto n = std::invoke(write, output+offset, count-offset);
            if (!n || n > count-offset) throw std::runtime_error("invalid callback write count");
            offset += n;
        }
    };
    for (;;) {
        const auto count = std::invoke(read, input, input_capacity);
        if (count > input_capacity) throw std::runtime_error("invalid callback read count");
        if (!count) break;
        std::size_t offset = 0;
        while (offset < count) {
            auto p = encoder.process(input+offset, count-offset, output, output_capacity);
            if (p.consumed > count-offset || p.state == CIX_STREAM_FINISHED ||
                (p.state != CIX_STREAM_NEEDS_INPUT && p.state != CIX_STREAM_NEEDS_OUTPUT))
                throw std::runtime_error("invalid native process progress");
            deliver(p.produced);
            if (!p.consumed && !p.produced) throw std::runtime_error("native process stalled");
            offset += p.consumed;
        }
    }
    for (;;) {
        auto p = encoder.finish(output, output_capacity);
        if (p.consumed) throw std::runtime_error("native finish consumed input");
        deliver(p.produced);
        if (p.state == CIX_STREAM_FINISHED) return;
        if (p.state != CIX_STREAM_NEEDS_OUTPUT || !p.produced)
            throw std::runtime_error("native finish stalled");
    }
}
} // namespace cix
#endif
