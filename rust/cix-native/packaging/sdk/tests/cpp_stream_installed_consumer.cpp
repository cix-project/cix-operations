// SPDX-License-Identifier: MIT
// Qualification source: must be compiled against installed headers and run
// against the selected real native library; source/static checks are not PASS.
#include <cix_stream.hpp>
#include <algorithm>
#include <stdexcept>
#include <type_traits>
#include <vector>

static_assert(!std::is_copy_constructible<cix::StreamEncoder>::value, "move-only");
static_assert(!std::is_copy_assignable<cix::StreamEncoder>::value, "move-only");
static_assert(std::is_nothrow_move_constructible<cix::StreamEncoder>::value, "noexcept move");
static_assert(std::is_nothrow_move_assignable<cix::StreamEncoder>::value, "noexcept move");

using Bytes = std::vector<std::uint8_t>;
static void require(bool value) { if (!value) throw std::runtime_error("stream contract"); }
static void progress(cix_stream_result_v1 p, std::size_t input, std::size_t output) {
    require(p.consumed <= input && p.produced <= output);
    require(p.state == CIX_STREAM_NEEDS_INPUT || p.state == CIX_STREAM_NEEDS_OUTPUT ||
            p.state == CIX_STREAM_FINISHED);
}
template<class F> static void error(F operation, cix_status expected) {
    try { operation(); } catch (const cix::StatusError &e) { require(e.status() == expected); return; }
    throw std::runtime_error("expected native status");
}
static void append(Bytes &out, const std::uint8_t *data, std::size_t size) {
    require(out.size() + size <= 1024 * 1024);
    out.insert(out.end(), data, data + size);
}
static void feed(cix::StreamEncoder &encoder, const Bytes &input,
                 std::size_t begin, std::size_t end, Bytes &archive) {
    std::size_t offset = begin;
    for (std::size_t calls = 0; offset < end && calls < 200000; ++calls) {
        std::uint8_t output[3];
        const std::size_t offered = std::min<std::size_t>(17, end - offset);
        auto p = encoder.process(input.data() + offset, offered, output, sizeof(output));
        progress(p, offered, sizeof(output));
        append(archive, output, p.produced);
        require(p.consumed || p.produced);
        offset += p.consumed;
    }
    require(offset == end);
}
static void flush(cix::StreamEncoder &encoder, Bytes &archive) {
    auto zero = encoder.flush(nullptr, 0);
    progress(zero, 0, 0);
    for (std::size_t calls = 0; calls < 200000; ++calls) {
        std::uint8_t output[3];
        auto p = encoder.flush(output, sizeof(output));
        progress(p, 0, sizeof(output));
        append(archive, output, p.produced);
        if (p.state == CIX_STREAM_NEEDS_INPUT) return;
        require(p.state == CIX_STREAM_NEEDS_OUTPUT && p.produced);
    }
    throw std::runtime_error("flush bound");
}
static void finish(cix::StreamEncoder &encoder, Bytes &archive) {
    auto zero = encoder.finish(nullptr, 0);
    progress(zero, 0, 0);
    if (zero.state == CIX_STREAM_FINISHED) return;
    for (std::size_t calls = 0; calls < 200000; ++calls) {
        std::uint8_t output[3];
        auto p = encoder.finish(output, sizeof(output));
        progress(p, 0, sizeof(output));
        append(archive, output, p.produced);
        if (p.state == CIX_STREAM_FINISHED) return;
        require(p.state == CIX_STREAM_NEEDS_OUTPUT && p.produced);
    }
    throw std::runtime_error("finish bound");
}
static Bytes restore(const Bytes &archive, const cix_options_v1 &options) {
    cix_stream_decoder *decoder = nullptr;
    require(cix_stream_decoder_create(&options, &decoder) == CIX_STATUS_OK);
    struct Owner { cix_stream_decoder *p; ~Owner() { cix_stream_decoder_destroy(p); } } owner{decoder};
    Bytes result;
    std::size_t offset = 0;
    for (std::size_t calls = 0; offset < archive.size() && calls < 200000; ++calls) {
        std::uint8_t output[5];
        cix_stream_result_v1 p{};
        auto offered = std::min<std::size_t>(11, archive.size() - offset);
        require(cix_stream_decoder_process(decoder, archive.data() + offset, offered,
                                          output, sizeof(output), &p) == CIX_STATUS_OK);
        progress(p, offered, sizeof(output)); append(result, output, p.produced);
        require(p.consumed || p.produced); offset += p.consumed;
    }
    require(offset == archive.size());
    for (std::size_t calls = 0; calls < 200000; ++calls) {
        std::uint8_t output[5]; cix_stream_result_v1 p{};
        require(cix_stream_decoder_finish(decoder, output, sizeof(output), &p) == CIX_STATUS_OK);
        progress(p, 0, sizeof(output)); append(result, output, p.produced);
        if (p.state == CIX_STREAM_FINISHED) return result;
        require(p.produced);
    }
    throw std::runtime_error("decoder finish bound");
}
int main() {
    try {
        auto options = cix::Context::default_options();
        options.profile = CIX_PROFILE_FAST;
        options.workers = 1;
        cix::StreamEncoder encoder(options);
        progress(encoder.process(nullptr, 0, nullptr, 0), 0, 0);
        Bytes input(4096);
        for (std::size_t i = 0; i < input.size(); ++i) input[i] = static_cast<std::uint8_t>(i * 37);
        Bytes archive;
        feed(encoder, input, 0, 2048, archive);
        flush(encoder, archive);
        cix::StreamEncoder moved(std::move(encoder));
        error([&] { encoder.reset(); }, CIX_STATUS_INVALID_ARGUMENT);
        cix::StreamEncoder destination(options);
        destination = std::move(moved);
        error([&] { moved.finish(nullptr, 0); }, CIX_STATUS_INVALID_ARGUMENT);
        destination = std::move(destination);
        feed(destination, input, 2048, input.size(), archive);
        finish(destination, archive);
        require(restore(archive, options) == input);
        destination.reset();
        Bytes empty; finish(destination, empty);
        require(restore(empty, options).empty());
        destination.reset();
        error([&] { destination.process(nullptr, 1, nullptr, 0); }, CIX_STATUS_INVALID_ARGUMENT);
        destination.reset();
        Bytes fresh; feed(destination, input, 0, input.size(), fresh); finish(destination, fresh);
        require(restore(fresh, options) == input);
        auto invalid = options; invalid.memory_limit = 0;
        error([&] { cix::StreamEncoder rejected(invalid); }, CIX_STATUS_INVALID_OPTIONS);
        return 0;
    } catch (const std::exception &) { return 1; }
}
