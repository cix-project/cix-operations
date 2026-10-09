// SPDX-License-Identifier: MIT
#ifndef CIX_STREAM_HPP
#define CIX_STREAM_HPP

#include <cstddef>
#include <utility>

#include "cix.hpp"
#include "cix_stream.h"

namespace cix {

/** Move-only owner of a native independent-block CIXG1 encoder.
 * Input/output buffers remain caller-owned and disjoint. NULL is valid only
 * at length zero. Progress counts are for this call, with native states intact.
 * Calls are serialized by the native handle; no concurrent move or destruction.
 * Methods perform exactly one native call: callers drain flush/finish themselves.
 * This adapter provides no full-engine routing or retained-history guarantee.
 */
class StreamEncoder {
public:
    StreamEncoder() : StreamEncoder(Context::default_options()) {}

    explicit StreamEncoder(const cix_options_v1 &options) {
        cix_stream_encoder *created = nullptr;
        check(cix_stream_encoder_create(&options, &created), "cix_stream_encoder_create");
        encoder_ = created;
    }

    ~StreamEncoder() { destroy(); }
    StreamEncoder(const StreamEncoder &) = delete;
    StreamEncoder &operator=(const StreamEncoder &) = delete;

    StreamEncoder(StreamEncoder &&other) noexcept
        : encoder_(std::exchange(other.encoder_, nullptr)) {}

    StreamEncoder &operator=(StreamEncoder &&other) noexcept {
        if (this != &other) {
            destroy();
            encoder_ = std::exchange(other.encoder_, nullptr);
        }
        return *this;
    }

    /** Consume offered input without flushing a block; return native progress. */
    cix_stream_result_v1 process(const std::uint8_t *input, std::size_t length,
                                 std::uint8_t *output, std::size_t capacity) {
        require_handle();
        cix_stream_result_v1 result{};
        check(cix_stream_encoder_process(encoder_, input, length, output, capacity, &result),
              "cix_stream_encoder_process");
        return result;
    }

    /** End a block; keep draining while native state requests output space. */
    cix_stream_result_v1 flush(std::uint8_t *output, std::size_t capacity) {
        require_handle();
        cix_stream_result_v1 result{};
        check(cix_stream_encoder_flush(encoder_, output, capacity, &result),
              "cix_stream_encoder_flush");
        return result;
    }

    /** Emit a terminator; call again with space until native state is FINISHED. */
    cix_stream_result_v1 finish(std::uint8_t *output, std::size_t capacity) {
        require_handle();
        cix_stream_result_v1 result{};
        check(cix_stream_encoder_finish(encoder_, output, capacity, &result),
              "cix_stream_encoder_finish");
        return result;
    }

    /** Discard completed/error state without transferring handle ownership. */
    void reset() {
        require_handle();
        check(cix_stream_encoder_reset(encoder_), "cix_stream_encoder_reset");
    }

private:
    static void check(cix_status status, const char *operation) {
        if (status != CIX_STATUS_OK) {
            throw StatusError(status, std::string(operation) + " failed");
        }
    }

    void require_handle() const {
        if (!encoder_) {
            throw StatusError(CIX_STATUS_INVALID_ARGUMENT, "moved-from StreamEncoder");
        }
    }

    void destroy() noexcept {
        if (encoder_) {
            cix_stream_encoder_destroy(encoder_);
            encoder_ = nullptr;
        }
    }

    cix_stream_encoder *encoder_ = nullptr;
};

} // namespace cix
#endif // CIX_STREAM_HPP
