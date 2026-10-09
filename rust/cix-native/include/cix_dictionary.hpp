// SPDX-License-Identifier: MIT
#ifndef CIX_DICTIONARY_HPP
#define CIX_DICTIONARY_HPP
#include "cix.hpp"
#include "cix_dictionary.h"
#include <utility>
namespace cix {
/** Success or insufficient caller capacity, preserving native required count.
 * OUTPUT_TOO_SMALL leaves caller output unchanged. Other native errors throw
 * StatusError with their exact status. No output allocation/retry is hidden.
 */
struct DictionaryBufferResult { cix_status status; std::size_t written; };

/** Move-only immutable Zstd dictionary owner. Dictionary assets remain required
 * at decode: persist exported bytes and identity, not just the Zstd ID. All
 * nonempty buffers/options/identity objects must be live and pairwise disjoint
 * per the public C contract. Serialize calls; no concurrent move/destruction.
 */
class ZstdDictionary {
public:
    ZstdDictionary(const std::uint8_t *bytes, std::size_t length, std::uint64_t memory_limit) {
        cix_zstd_dictionary *created=nullptr;
        check(cix_zstd_dictionary_create_v1(bytes,length,memory_limit,&created),"dictionary import");
        handle_=created;
    }
    static ZstdDictionary train(const std::uint8_t *samples, std::size_t length,
                                const std::size_t *sizes, std::size_t count,
                                std::size_t capacity, std::uint64_t memory_limit) {
        cix_zstd_dictionary *created=nullptr;
        check(cix_zstd_dictionary_train_v1(samples,length,sizes,count,capacity,memory_limit,&created),"dictionary train");
        return ZstdDictionary(created);
    }
    ~ZstdDictionary() { destroy(); }
    ZstdDictionary(const ZstdDictionary &)=delete;
    ZstdDictionary &operator=(const ZstdDictionary &)=delete;
    ZstdDictionary(ZstdDictionary &&other) noexcept:handle_(std::exchange(other.handle_,nullptr)) {}
    ZstdDictionary &operator=(ZstdDictionary &&other) noexcept {
        if(this!=&other){destroy();handle_=std::exchange(other.handle_,nullptr);}return *this;
    }
    static cix_dictionary_options_v1 options(std::int32_t level, std::uint64_t output_limit,
                                             std::uint64_t memory_limit) noexcept {
        return {CIX_DICTIONARY_ABI_V1,sizeof(cix_dictionary_options_v1),level,0,output_limit,memory_limit};
    }
    cix_dictionary_identity_v1 identity() const {
        require_handle();cix_dictionary_identity_v1 id{};
        check(cix_zstd_dictionary_identity_v1(handle_,&id),"dictionary identity");return id;
    }
    DictionaryBufferResult bytes(std::uint8_t *output,std::size_t capacity) const {
        require_handle();std::size_t written=0;
        auto status=cix_zstd_dictionary_bytes_v1(handle_,output,capacity,&written);
        return result(status,written,"dictionary export");
    }
    DictionaryBufferResult encode(const cix_dictionary_options_v1 &options,
                                   const std::uint8_t *input,std::size_t length,
                                   std::uint8_t *output,std::size_t capacity) const {
        require_handle();std::size_t written=0;
        auto status=cix_zstd_dictionary_encode_v1(handle_,&options,input,length,output,capacity,&written);
        return result(status,written,"dictionary encode");
    }
    DictionaryBufferResult decode(const cix_dictionary_options_v1 &options,
                                   const cix_dictionary_identity_v1 &identity,
                                   const std::uint8_t *input,std::size_t length,
                                   std::uint8_t *output,std::size_t capacity) const {
        require_handle();std::size_t written=0;
        auto status=cix_zstd_dictionary_decode_v1(handle_,&options,&identity,input,length,output,capacity,&written);
        return result(status,written,"dictionary decode");
    }
private:
    explicit ZstdDictionary(cix_zstd_dictionary *handle) noexcept:handle_(handle) {}
    static void check(cix_status status,const char *operation) {
        if(status!=CIX_STATUS_OK)throw StatusError(status,operation);
    }
    static DictionaryBufferResult result(cix_status status,std::size_t written,const char *operation) {
        if(status!=CIX_STATUS_OUTPUT_TOO_SMALL)check(status,operation);
        return {status,written};
    }
    void require_handle() const {
        if(!handle_)throw StatusError(CIX_STATUS_INVALID_ARGUMENT,"moved-from ZstdDictionary");
    }
    void destroy() noexcept {if(handle_){cix_zstd_dictionary_free(handle_);handle_=nullptr;}}
    cix_zstd_dictionary *handle_=nullptr;
};
} // namespace cix
#endif
