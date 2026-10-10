#include "cix_libarchive_c.h"
#include "cix_libarchive.hpp"
#include <cstring>
#include <memory>
#include <new>
struct HostFailure { int code; };
struct ArchiveFailure { int status; };
struct cix_la_handle {
    std::unique_ptr<cix_libarchive::EncoderSink> encoder;
    std::unique_ptr<cix_libarchive::DecoderSource> decoder;
    cix_la_error_v1 error{CIX_LA_ABI_V1,sizeof(cix_la_error_v1),CIX_LA_OK,CIX_STATUS_OK,0,0,{0}};
    void rethrow(){if(encoder)encoder->rethrow_error();else decoder->rethrow_error();}
};
template<class Record>static bool valid(const Record *p){return p && p->abi_version==CIX_LA_ABI_V1 && p->struct_size>=sizeof(Record);}
static void message(cix_la_error_v1 &out,const char *text)noexcept{
    std::size_t n=0;while(n+1<sizeof(out.message) && text[n]){out.message[n]=text[n];++n;}out.message[n]=0;
}
static cix_la_status caught(cix_la_error_v1 &out)noexcept{
    try{throw;}
    catch(const cix_libarchive::NativeError &e){out.status=CIX_LA_NATIVE_ERROR;out.native_status=e.status;message(out,e.what());}
    catch(const HostFailure &e){out.status=CIX_LA_CALLBACK_ERROR;out.callback_code=e.code;message(out,"host callback failure");}
    catch(const ArchiveFailure &e){out.status=CIX_LA_ARCHIVE_ERROR;out.archive_status=e.status;message(out,"libarchive operation failed");}
    catch(const std::bad_alloc &){out.status=CIX_LA_RESOURCE_ERROR;message(out,"bridge allocation failed");}
    catch(const std::invalid_argument &e){out.status=CIX_LA_INVALID_ARGUMENT;message(out,e.what());}
    catch(const std::exception &e){out.status=CIX_LA_BRIDGE_ERROR;message(out,e.what());}
    catch(...){out.status=CIX_LA_INTERNAL_ERROR;message(out,"unexpected bridge error");}
    return out.status;
}
template<class Action>static cix_la_status protect(cix_la_handle *h,Action action)noexcept{
    if(!h)return CIX_LA_INVALID_ARGUMENT;if(h->error.status!=CIX_LA_OK)return h->error.status;
    try{action();return CIX_LA_OK;}catch(...){return caught(h->error);}
}
template<class Action>static cix_la_status create(const cix_options_v1 *options,const cix_la_limits_v1 *limits,
    cix_la_handle **out,cix_la_error_v1 *error,Action action)noexcept{
    if(out)*out=nullptr;
    if(!out || !options || !valid(limits) || (error && !valid(error)))return CIX_LA_INVALID_ARGUMENT;
    cix_la_error_v1 detail{CIX_LA_ABI_V1,sizeof(cix_la_error_v1),CIX_LA_OK,CIX_STATUS_OK,0,0,{0}};
    try{auto h=std::make_unique<cix_la_handle>();action(*h);*out=h.release();if(error)*error=detail;return CIX_LA_OK;}
    catch(...){caught(detail);if(error)*error=detail;return detail.status;}
}
extern "C" cix_la_status cix_la_encoder_create(const cix_options_v1 *options,const cix_la_limits_v1 *limits,
    cix_la_write_fn write,void *context,cix_la_handle **out,cix_la_error_v1 *error){
    return create(options,limits,out,error,[&](cix_la_handle &h){
        if(!write)throw std::invalid_argument("write callback required");
        h.encoder=std::make_unique<cix_libarchive::EncoderSink>(*options,
            cix_libarchive::Limits{limits->input_bytes,limits->output_bytes},
            [write,context](const std::uint8_t *p,std::size_t n){std::size_t count=0;const int code=write(context,p,n,&count);if(code)throw HostFailure{code};return count;});
    });
}
extern "C" cix_la_status cix_la_decoder_create(const cix_options_v1 *options,const cix_la_limits_v1 *limits,
    cix_la_read_fn read,void *context,cix_la_handle **out,cix_la_error_v1 *error){
    return create(options,limits,out,error,[&](cix_la_handle &h){
        if(!read)throw std::invalid_argument("read callback required");
        h.decoder=std::make_unique<cix_libarchive::DecoderSource>(*options,
            cix_libarchive::Limits{limits->input_bytes,limits->output_bytes},
            [read,context](std::uint8_t *p,std::size_t n){std::size_t count=0;const int code=read(context,p,n,&count);if(code)throw HostFailure{code};return count;});
    });
}
extern "C" cix_la_status cix_la_open(cix_la_handle *h,struct archive *archive){
    return protect(h,[&]{if(!archive)throw std::invalid_argument("archive required");const int result=h->encoder?h->encoder->open(archive):h->decoder->open(archive);
        if(result!=ARCHIVE_OK){h->error.archive_status=result;h->rethrow();throw ArchiveFailure{result};}});
}
extern "C" cix_la_status cix_la_check_archive_result(cix_la_handle *h,int result){
    return protect(h,[&]{if(result!=ARCHIVE_OK)h->error.archive_status=result;h->rethrow();if(result!=ARCHIVE_OK)throw ArchiveFailure{result};});
}
extern "C" cix_la_status cix_la_encoder_finish(cix_la_handle *h,int result){
    return protect(h,[&]{if(!h->encoder)throw std::invalid_argument("encoder handle required");
        if(result!=ARCHIVE_OK){h->error.archive_status=result;h->rethrow();throw ArchiveFailure{result};}h->encoder->finish(result);});
}
extern "C" cix_la_status cix_la_decoder_complete(cix_la_handle *h,int result){
    return protect(h,[&]{if(!h->decoder)throw std::invalid_argument("decoder handle required");
        if(result!=ARCHIVE_EOF){h->error.archive_status=result;h->rethrow();throw ArchiveFailure{result};}h->decoder->complete(result);});
}
extern "C" cix_la_status cix_la_get_error(const cix_la_handle *h,cix_la_error_v1 *out){
    if(!h || !valid(out))return CIX_LA_INVALID_ARGUMENT;*out=h->error;return CIX_LA_OK;
}
extern "C" cix_la_status cix_la_get_counts(const cix_la_handle *h,cix_la_counts_v1 *out){
    if(!h || !valid(out))return CIX_LA_INVALID_ARGUMENT;
    out->input_bytes=h->encoder?h->encoder->input_bytes():h->decoder->input_bytes();
    out->output_bytes=h->encoder?h->encoder->output_bytes():h->decoder->output_bytes();return CIX_LA_OK;
}
extern "C" void cix_la_destroy(cix_la_handle *h){delete h;}
