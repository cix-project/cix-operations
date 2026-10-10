// SPDX-License-Identifier: MIT
#ifndef CIX_STREAM_CALLBACKS_HPP
#define CIX_STREAM_CALLBACKS_HPP
#include "cix_stream.hpp"
#include <stdexcept>
#include <functional>
#include <cstdint>
#include <algorithm>
#include <type_traits>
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
/** Limits count admitted archive bytes and successfully delivered decoded bytes.
 * Read/Write return size_t, are synchronous, and may make short progress.
 * Zero read is permanent EOF. At a limit/footer, one extra byte may be read to
 * verify EOF, never forwarded or counted. Both scratch ranges must be nonempty,
 * writable and disjoint. Callback/native exceptions propagate; on error reset
 * or discard decoder and discard partial output. No hidden output allocation,
 * destructor completion, full-engine routing or concurrent handle access.
 */
struct CallbackDecodeLimits { std::uint64_t input_bytes; std::uint64_t output_bytes; };
struct CallbackDecodeTransfer { std::uint64_t input_bytes; std::uint64_t output_bytes; };
template<class Read, class Write>
CallbackDecodeTransfer decode_callbacks(StreamDecoder &decoder, Read &&read, Write &&write,
    std::uint8_t *input, std::size_t input_capacity,
    std::uint8_t *output, std::size_t output_capacity, CallbackDecodeLimits limits) {
    static_assert(std::is_same_v<std::invoke_result_t<Read &, std::uint8_t *, std::size_t>, std::size_t>,
                  "decoder read callback must return size_t");
    static_assert(std::is_same_v<std::invoke_result_t<Write &, const std::uint8_t *, std::size_t>, std::size_t>,
                  "decoder write callback must return size_t");
    if (!input || !output || !input_capacity || !output_capacity)
        throw std::invalid_argument("nonempty decoder callback scratch required");
    const auto a=reinterpret_cast<std::uintptr_t>(input), b=reinterpret_cast<std::uintptr_t>(output);
    if ((a<=b && b-a<input_capacity) || (b<a && a-b<output_capacity))
        throw std::invalid_argument("decoder callback scratch must be disjoint");
    CallbackDecodeTransfer total{};
    auto eof = [&]() {
        const auto count=std::invoke(read,input,std::size_t(1));
        if (count>1) throw std::runtime_error("invalid decoder callback read count");
        if (count) throw std::runtime_error("decoder input limit or trailing bytes");
    };
    auto capacity = [&]() {
        const auto remaining=limits.output_bytes-total.output_bytes;
        return static_cast<std::size_t>(std::min<std::uint64_t>(output_capacity,remaining ? remaining : 1));
    };
    auto deliver = [&](const cix_stream_result_v1 &p, std::size_t offered, std::size_t space) {
        if(p.consumed>offered || p.produced>space ||
           (p.state!=CIX_STREAM_NEEDS_INPUT && p.state!=CIX_STREAM_NEEDS_OUTPUT && p.state!=CIX_STREAM_FINISHED))
            throw std::runtime_error("invalid decoder native progress");
        if(p.produced>limits.output_bytes-total.output_bytes)
            throw std::runtime_error("decoder output limit exceeded");
        std::size_t offset=0;
        while(offset<p.produced) {
            const auto count=std::invoke(write,static_cast<const std::uint8_t *>(output+offset),p.produced-offset);
            if(!count || count>p.produced-offset)
                throw std::runtime_error("invalid decoder callback write count");
            offset+=count; total.output_bytes+=count;
        }
    };
    bool finished=false;
    while(!finished) {
        const auto remaining=limits.input_bytes-total.input_bytes;
        if(!remaining) { eof(); break; }
        const auto offered=static_cast<std::size_t>(std::min<std::uint64_t>(input_capacity,remaining));
        const auto count=std::invoke(read,input,offered);
        if(count>offered) throw std::runtime_error("invalid decoder callback read count");
        if(!count) break;
        total.input_bytes+=count;
        std::size_t offset=0; bool drain=false;
        do {
            const auto space=capacity();
            const auto p=decoder.process(input+offset,count-offset,output,space);
            deliver(p,count-offset,space); offset+=p.consumed;
            if(p.state==CIX_STREAM_FINISHED) {
                if(offset!=count) throw std::runtime_error("decoder trailing bytes");
                eof(); finished=true; break;
            }
            drain=p.state==CIX_STREAM_NEEDS_OUTPUT;
            if(!p.consumed && !p.produced && (offset<count || drain))
                throw std::runtime_error("decoder native process stalled");
        } while(offset<count || drain);
    }
    for(;;) {
        const auto space=capacity(); const auto p=decoder.finish(output,space);
        deliver(p,0,space);
        if(p.state==CIX_STREAM_FINISHED) return total;
        if(p.state!=CIX_STREAM_NEEDS_OUTPUT || !p.produced)
            throw std::runtime_error("decoder native finish stalled");
    }
}

} // namespace cix
#endif
