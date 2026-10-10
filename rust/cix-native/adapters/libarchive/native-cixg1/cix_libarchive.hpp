// SPDX-License-Identifier: MIT
#ifndef CIX_LIBARCHIVE_HPP
#define CIX_LIBARCHIVE_HPP
#include <archive.h>
#include <cix_stream.h>
#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdint>
#include <exception>
#include <functional>
#include <limits>
#include <stdexcept>
#include <utility>

namespace cix_libarchive {
struct Limits { std::uint64_t input_bytes; std::uint64_t output_bytes; };
class NativeError : public std::runtime_error {
public:
    explicit NativeError(cix_status value):std::runtime_error("native CIXG1 bridge failure"),status(value) {}
    cix_status status;
};
inline void native_check(cix_status status) { if(status!=CIX_STATUS_OK)throw NativeError(status); }
class Failure {
protected:
    std::exception_ptr error_;
    void capture(struct archive *archive) noexcept {
        if(!error_)error_=std::current_exception();
        archive_set_error(archive,EIO,"CIXG1 host callback failed");
    }
    static void progress(const cix_stream_result_v1 &p,std::size_t offered,std::size_t space) {
        if(p.consumed>offered || p.produced>space ||
           (p.state!=CIX_STREAM_NEEDS_INPUT && p.state!=CIX_STREAM_NEEDS_OUTPUT && p.state!=CIX_STREAM_FINISHED))
            throw std::runtime_error("invalid native bridge progress");
    }
public:
    void rethrow_error() const { if(error_)std::rethrow_exception(error_); }
};

/** Stable-address, noncopyable host-owned writer adapter. Close never finishes. */
class EncoderSink : public Failure {
public:
    using Write=std::function<std::size_t(const std::uint8_t *,std::size_t)>;
    EncoderSink(const cix_options_v1 &options,Limits limits,Write write):limits_(limits),write_(std::move(write)) {
        if(!write_)throw std::invalid_argument("writer callback required");
        native_check(cix_stream_encoder_create(&options,&encoder_));
    }
    ~EncoderSink(){if(encoder_)cix_stream_encoder_destroy(encoder_);}
    EncoderSink(const EncoderSink&)=delete;EncoderSink&operator=(const EncoderSink&)=delete;
    int open(struct archive *archive) {
        if(opened_)throw std::logic_error("writer bridge already opened");
        opened_=true;return archive_write_open(archive,this,nullptr,&write_callback,&close_callback);
    }
    // Caller must pass the actual archive_write_close result, not a cached OK.
    void finish(int close_status) {
        rethrow_error();
        if(close_status!=ARCHIVE_OK || !opened_ || !closed_ || finished_)
            throw std::runtime_error("successful libarchive close required before finish");
        try {
            for(;;) {
                const auto space=capacity();cix_stream_result_v1 p{};
                native_check(cix_stream_encoder_finish(encoder_,scratch_.data(),space,&p));
                progress(p,0,space);deliver(p.produced);
                if(p.state==CIX_STREAM_FINISHED){finished_=true;return;}
                if(p.state!=CIX_STREAM_NEEDS_OUTPUT || !p.produced)throw std::runtime_error("encoder finish stalled");
            }
        } catch(...){if(!error_)error_=std::current_exception();throw;}
    }
    std::uint64_t input_bytes()const{return input_;}std::uint64_t output_bytes()const{return output_;}
private:
    cix_stream_encoder *encoder_=nullptr;Limits limits_;Write write_;
    std::array<std::uint8_t,1024> scratch_{};std::uint64_t input_=0,output_=0;
    bool opened_=false,closed_=false,finished_=false;
    std::size_t capacity()const {
        const auto remaining=limits_.output_bytes-output_;
        return static_cast<std::size_t>(std::min<std::uint64_t>(scratch_.size(),remaining?remaining:1));
    }
    void deliver(std::size_t count) {
        if(count>limits_.output_bytes-output_)throw std::runtime_error("encoded output limit");
        std::size_t offset=0;
        while(offset<count){const auto n=write_(scratch_.data()+offset,count-offset);
            if(!n || n>count-offset)throw std::runtime_error("invalid host write count");
            offset+=n;output_+=n;}
    }
    static la_ssize_t write_callback(struct archive *archive,void *client,const void *data,std::size_t count) noexcept {
        auto &self=*static_cast<EncoderSink*>(client);
        try {
            self.rethrow_error();
            if(self.closed_ || self.finished_ || count>self.limits_.input_bytes-self.input_ ||
               count>static_cast<std::size_t>(std::numeric_limits<la_ssize_t>::max()))
                throw std::runtime_error("encoder input limit or closed bridge");
            const auto *bytes=static_cast<const std::uint8_t*>(data);std::size_t offset=0;bool drain=false;
            while(offset<count || drain) {
                const auto space=self.capacity();cix_stream_result_v1 p{};
                native_check(cix_stream_encoder_process(self.encoder_,bytes+offset,count-offset,self.scratch_.data(),space,&p));
                progress(p,count-offset,space);
                if(p.state==CIX_STREAM_FINISHED)throw std::runtime_error("encoder prematurely finished");
                self.deliver(p.produced);offset+=p.consumed;self.input_+=p.consumed;
                drain=p.state==CIX_STREAM_NEEDS_OUTPUT;
                if(!p.consumed && !p.produced && (offset<count || drain))throw std::runtime_error("encoder process stalled");
            }
            return static_cast<la_ssize_t>(count);
        } catch(...){self.capture(archive);return -1;}
    }
    static int close_callback(struct archive *,void *client) noexcept {
        auto &self=*static_cast<EncoderSink*>(client);self.closed_=true;
        return self.error_?ARCHIVE_FATAL:ARCHIVE_OK;
    }
};

/** Read buffer stays valid until the next libarchive read callback. */
class DecoderSource : public Failure {
public:
    using Read=std::function<std::size_t(std::uint8_t *,std::size_t)>;
    DecoderSource(const cix_options_v1 &options,Limits limits,Read read):limits_(limits),read_(std::move(read)) {
        if(!read_)throw std::invalid_argument("reader callback required");
        native_check(cix_stream_decoder_create(&options,&decoder_));
    }
    ~DecoderSource(){if(decoder_)cix_stream_decoder_destroy(decoder_);}
    DecoderSource(const DecoderSource&)=delete;DecoderSource&operator=(const DecoderSource&)=delete;
    int open(struct archive *archive) {
        if(opened_)throw std::logic_error("reader bridge already opened");opened_=true;
        return archive_read_open(archive,this,nullptr,&read_callback,nullptr);
    }
    // Validate the native footer even if the tar parser stopped before padding.
    // Undelivered tail is accepted only as zero tar padding, within output cap.
    void complete(int archive_eof) {
        rethrow_error();
        if(!opened_ || archive_eof!=ARCHIVE_EOF)throw std::runtime_error("libarchive EOF required");
        try {
            while(!finished_) {
                const auto count=next();
                for(std::size_t i=0;i<count;++i)if(decoded_[i])throw std::runtime_error("nonzero trailing tar payload");
            }
        }catch(...){if(!error_)error_=std::current_exception();throw;}
    }
    std::uint64_t input_bytes()const{return input_;}std::uint64_t output_bytes()const{return output_;}
private:
    cix_stream_decoder *decoder_=nullptr;Limits limits_;Read read_;
    std::array<std::uint8_t,4096> encoded_{},decoded_{};
    std::size_t length_=0,offset_=0;std::uint64_t input_=0,output_=0;
    bool eof_=false,drain_=false,finished_=false,opened_=false,completing_=false;
    void probe_eof() {
        const auto count=read_(encoded_.data(),1);
        if(count>1)throw std::runtime_error("invalid host read count");
        if(count)throw std::runtime_error("encoded input limit or trailing bytes");eof_=true;
    }
    std::size_t next() {
        rethrow_error();if(finished_)return 0;
        for(;;) {
            if(offset_==length_ && !drain_ && !eof_) {
                const auto remaining=limits_.input_bytes-input_;
                if(!remaining){probe_eof();length_=offset_=0;}
                else {
                    const auto offered=static_cast<std::size_t>(std::min<std::uint64_t>(encoded_.size(),remaining));
                    length_=read_(encoded_.data(),offered);offset_=0;
                    if(length_>offered)throw std::runtime_error("invalid host read count");
                    input_+=length_;if(!length_)eof_=true;
                }
            }
            const auto remaining=limits_.output_bytes-output_;
            const auto space=static_cast<std::size_t>(std::min<std::uint64_t>(decoded_.size(),remaining?remaining:1));
            const auto offered=length_-offset_;cix_stream_result_v1 p{};
            if(eof_ && !offered && (!drain_ || completing_)) {
                completing_=true;
                native_check(cix_stream_decoder_finish(decoder_,decoded_.data(),space,&p));
            }
            else native_check(cix_stream_decoder_process(decoder_,encoded_.data()+offset_,offered,decoded_.data(),space,&p));
            progress(p,offered,space);offset_+=p.consumed;
            if(p.produced>remaining)throw std::runtime_error("decoded output limit");
            output_+=p.produced;drain_=p.state==CIX_STREAM_NEEDS_OUTPUT;
            if(p.state==CIX_STREAM_FINISHED) {
                if(offset_!=length_)throw std::runtime_error("trailing encoded bytes");
                if(!eof_)probe_eof();finished_=true;
            }
            if(p.produced)return p.produced;if(finished_)return 0;
            if(!p.consumed && (offered || drain_ || eof_))throw std::runtime_error("decoder stalled");
        }
    }
    static la_ssize_t read_callback(struct archive *archive,void *client,const void **buffer) noexcept {
        auto &self=*static_cast<DecoderSource*>(client);
        try {const auto count=self.next();*buffer=self.decoded_.data();return static_cast<la_ssize_t>(count);}
        catch(...){*buffer=nullptr;self.capture(archive);return -1;}
    }
};
} // namespace cix_libarchive
#endif
