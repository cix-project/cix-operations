#include <cix.hpp>
#include <cix_stream.hpp>
#include <cix_dictionary.hpp>
#include <cstring>
#include <string>
#include <vector>

static bool metadata(const cix::StatusError& e, cix_status status,
                     const char* id, const char* operation, const char* english) {
    const auto args = e.parameters();
    return e.status()==status && args.status==status &&
        std::strcmp(e.message_id(),id)==0 && e.operation()==operation &&
        std::strcmp(args.operation,operation)==0 &&
        std::strcmp(e.what(),english)==0 && std::strcmp(e.detail(),english)==0 &&
        std::strcmp(args.detail,english)==0;
}

int main() {
    const std::string detail = "legacy UTF-8: \xc3\xa9 {operation}";
    cix::StatusError legacy(CIX_STATUS_CODEC_ERROR,detail);
    if (!metadata(legacy,CIX_STATUS_CODEC_ERROR,"sdk.native.legacy_error","",detail.c_str())) return 1;
    const auto copied = [&] {
        cix::StatusError original(CIX_STATUS_INVALID_OPTIONS,"kept English",
                                 cix::ErrorMessage::operation_failed,std::string("owned_operation"));
        cix::StatusError copy(original); return copy;
    }();
    if (!metadata(copied,CIX_STATUS_INVALID_OPTIONS,"sdk.native.operation_failed","owned_operation","kept English")) return 2;
    auto bad = cix::Context::default_options(); bad.memory_limit=0;
    try { cix::Context invalid(bad); return 3; }
    catch (const cix::StatusError& e) {
        if (!metadata(e,CIX_STATUS_INVALID_OPTIONS,"sdk.native.operation_failed","cix_context_create","cix_context_create failed")) return 4;
    }
    try { cix::StreamEncoder invalid(bad); return 5; }
    catch (const cix::StatusError& e) {
        if (!metadata(e,CIX_STATUS_INVALID_OPTIONS,"sdk.native.operation_failed","cix_stream_encoder_create","cix_stream_encoder_create failed")) return 6;
    }
    try { cix::StreamDecoder invalid(bad); return 7; }
    catch (const cix::StatusError& e) {
        if (!metadata(e,CIX_STATUS_INVALID_OPTIONS,"sdk.native.operation_failed","cix_stream_decoder_create","cix_stream_decoder_create failed")) return 8;
    }
    auto options=cix::Context::default_options();options.profile=CIX_PROFILE_FAST;options.workers=1;
    cix::StreamEncoder encoder(options), moved_encoder(std::move(encoder));
    try { encoder.reset(); return 9; }
    catch (const cix::StatusError& e) {
        if (!metadata(e,CIX_STATUS_INVALID_ARGUMENT,"sdk.native.moved_from","StreamEncoder","moved-from StreamEncoder")) return 10;
    }
    cix::StreamDecoder decoder(options), moved_decoder(std::move(decoder));
    try { decoder.reset(); return 11; }
    catch (const cix::StatusError& e) {
        if (!metadata(e,CIX_STATUS_INVALID_ARGUMENT,"sdk.native.moved_from","StreamDecoder","moved-from StreamDecoder")) return 12;
    }
    try { cix::ZstdDictionary invalid(nullptr,1,16*1024*1024); return 13; }
    catch (const cix::StatusError& e) {
        if (!metadata(e,CIX_STATUS_INVALID_ARGUMENT,"sdk.native.operation_failed","cix_zstd_dictionary_create_v1","dictionary import")) return 14;
    }
    std::vector<std::uint8_t> asset(1024);
    for(std::size_t i=0;i<asset.size();++i)asset[i]=(i*37)&255;
    cix::ZstdDictionary dictionary(asset.data(),asset.size(),16*1024*1024), moved_dictionary(std::move(dictionary));
    try { dictionary.identity(); return 15; }
    catch (const cix::StatusError& e) {
        if (!metadata(e,CIX_STATUS_INVALID_ARGUMENT,"sdk.native.moved_from","ZstdDictionary","moved-from ZstdDictionary")) return 16;
    }
    auto dict_options=cix::ZstdDictionary::options(3,1024*1024,16*1024*1024);dict_options.reserved=1;
    try { moved_dictionary.encode(dict_options,nullptr,0,nullptr,0); return 17; }
    catch (const cix::StatusError& e) {
        if (!metadata(e,CIX_STATUS_INVALID_OPTIONS,"sdk.native.operation_failed","cix_zstd_dictionary_encode_v1","dictionary encode")) return 18;
    }
    cix::Context context(options);
    try { context.encode_into(nullptr,1,nullptr,0); return 19; }
    catch (const cix::StatusError& e) {
        if(e.status()!=CIX_STATUS_INVALID_ARGUMENT || e.operation()!="cix_encode_buffer" ||
           std::strcmp(e.message_id(),"sdk.native.operation_failed") ||
           std::string(e.what()).find("cix_encode_buffer: ")!=0 ||
           std::strcmp(e.detail(),e.what())) return 20;
    }
    const auto query=context.encode_into(nullptr,0,nullptr,0);
    return query.status==CIX_STATUS_OUTPUT_TOO_SMALL && query.written>0 ? 0 : 21;
}
