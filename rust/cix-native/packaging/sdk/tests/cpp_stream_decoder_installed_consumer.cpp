#include <cix_stream.hpp>
#include <algorithm>
#include <array>
#include <type_traits>
#include <vector>

static_assert(!std::is_copy_constructible<cix::StreamDecoder>::value, "move only");
static_assert(std::is_nothrow_move_constructible<cix::StreamDecoder>::value, "noexcept move");
static_assert(std::is_nothrow_move_assignable<cix::StreamDecoder>::value, "noexcept assignment");

static std::vector<std::uint8_t> public_c_archive(const std::vector<std::uint8_t>& input,
                                                const cix_options_v1& options) {
    cix_stream_encoder* encoder = nullptr;
    if (cix_stream_encoder_create(&options, &encoder) != CIX_STATUS_OK) throw 1;
    struct Owner { cix_stream_encoder* p; ~Owner() { cix_stream_encoder_destroy(p); } } owner{encoder};
    std::array<std::uint8_t, 8192> output{};
    std::vector<std::uint8_t> archive;
    std::size_t position = 0;
    for (unsigned calls = 0; position < input.size(); ++calls) {
        if (calls > 10000) throw 2;
        cix_stream_result_v1 result{};
        if (cix_stream_encoder_process(encoder, input.data()+position, input.size()-position,
                                      output.data(), output.size(), &result) != CIX_STATUS_OK) throw 3;
        if (result.consumed > input.size()-position || result.produced > output.size()) throw 4;
        position += result.consumed;
        archive.insert(archive.end(), output.begin(), output.begin()+result.produced);
    }
    for (unsigned calls = 0; ; ++calls) {
        if (calls > 10000) throw 5;
        cix_stream_result_v1 result{};
        if (cix_stream_encoder_finish(encoder, output.data(), output.size(), &result) != CIX_STATUS_OK) throw 6;
        if (result.produced > output.size()) throw 7;
        archive.insert(archive.end(), output.begin(), output.begin()+result.produced);
        if (result.state == CIX_STREAM_FINISHED) return archive;
    }
}

static std::vector<std::uint8_t> restore(cix::StreamDecoder& decoder,
                                       const std::vector<std::uint8_t>& archive) {
    std::vector<std::uint8_t> restored;
    std::size_t position = 0;
    std::uint8_t output = 0;
    for (unsigned calls = 0; position < archive.size(); ++calls) {
        if (calls > 100000) throw 8;
        const auto offered = std::min(std::size_t(7), archive.size()-position);
        const auto result = decoder.process(archive.data()+position, offered, &output, 1);
        if (result.consumed > offered || result.produced > 1) throw 9;
        position += result.consumed;
        if (result.produced) restored.push_back(output);
    }
    for (unsigned calls = 0; ; ++calls) {
        if (calls > 100000) throw 10;
        const auto result = decoder.finish(&output, 1);
        if (result.produced > 1 || result.consumed) throw 11;
        if (result.produced) restored.push_back(output);
        if (result.state == CIX_STREAM_FINISHED) return restored;
    }
}

int main() {
    try {
        auto options = cix::Context::default_options();
        options.profile = CIX_PROFILE_FAST; options.workers = 1;
        cix::StreamDecoder original(options), decoder(std::move(original));
        try { original.reset(); return 1; }
        catch (const cix::StatusError& e) { if (e.status()!=CIX_STATUS_INVALID_ARGUMENT) return 2; }
        cix::StreamDecoder assigned(options); assigned = std::move(decoder);
        assigned = std::move(assigned);
        for (auto size : {std::size_t(0), std::size_t(4096)}) {
            std::vector<std::uint8_t> input(size);
            for (std::size_t i=0;i<size;++i) input[i]=(i*37)&255;
            const auto archive = public_c_archive(input, options);
            if (restore(assigned, archive)!=input) return 3;
            assigned.reset();
            auto truncated = archive; truncated.pop_back();
            try { restore(assigned, truncated); return 4; }
            catch (const cix::StatusError& e) { if (e.status()!=CIX_STATUS_CODEC_ERROR) return 5; }
            assigned.reset();
            if (restore(assigned, archive)!=input) return 6;
            assigned.reset();
        }
        try { assigned.process(nullptr, 1, nullptr, 0); return 7; }
        catch (const cix::StatusError& e) { if (e.status()!=CIX_STATUS_INVALID_ARGUMENT) return 8; }
    } catch (...) { return 9; }
    return 0;
}
