// SPDX-License-Identifier: MIT
#include <cix.hpp>
#include <vector>
#include <algorithm>
using Bytes=std::vector<std::uint8_t>;
static void require(bool p){if(!p)throw std::runtime_error("caller-buffer contract");}
template<class F>void error(F f,cix_status expected){try{f();}catch(const cix::StatusError&e){require(e.status()==expected);return;}throw std::runtime_error("missing error");}
int main(){try{
    auto options=cix::Context::default_options();options.profile=CIX_PROFILE_FAST;options.workers=1;
    cix::Context encoder(options),decoder(options);
    for(auto size:{0u,4096u}){
        Bytes input(size);for(std::size_t i=0;i<input.size();++i)input[i]=static_cast<std::uint8_t>(i*37);
        const auto *data=input.empty()?nullptr:input.data();
        auto needed=encoder.encode_into(data,input.size(),nullptr,0);
        require(needed.status==CIX_STATUS_OUTPUT_TOO_SMALL && needed.written>0);
        std::uint8_t sentinel[1]={91};auto small=encoder.encode_into(data,input.size(),sentinel,1);
        require(small.status==CIX_STATUS_OUTPUT_TOO_SMALL && small.written==needed.written && sentinel[0]==91);
        Bytes archive(needed.written);auto encoded=encoder.encode_into(data,input.size(),archive.data(),archive.size());
        require(encoded.status==CIX_STATUS_OK && encoded.written==archive.size());
        auto capacity=decoder.decode_into(archive.data(),archive.size(),nullptr,0);
        require(capacity.written==input.size());
        require(capacity.status==(input.empty()?CIX_STATUS_OK:CIX_STATUS_OUTPUT_TOO_SMALL));
        if(!input.empty()){
            small=decoder.decode_into(archive.data(),archive.size(),sentinel,1);
            require(small.status==CIX_STATUS_OUTPUT_TOO_SMALL && small.written==input.size() && sentinel[0]==91);
        }
        Bytes output(input.size());auto decoded=decoder.decode_into(archive.data(),archive.size(),output.empty()?nullptr:output.data(),output.size());
        require(decoded.status==CIX_STATUS_OK && decoded.written==input.size() && output==input);
        cix_context *raw=nullptr;require(cix_context_create(&options,&raw)==CIX_STATUS_OK);
        struct Owner{cix_context*p;~Owner(){cix_context_destroy(p);}} independent{raw};
        Bytes restored(input.size());std::size_t written=0;
        require(cix_decode_buffer(raw,archive.data(),archive.size(),restored.empty()?nullptr:restored.data(),restored.size(),&written)==CIX_STATUS_OK && written==input.size() && restored==input);
        // Existing vector convenience API remains available alongside caller buffers.
        require(decoder.decode(archive)==input);
    }
    error([&]{encoder.encode_into(nullptr,1,nullptr,0);},CIX_STATUS_INVALID_ARGUMENT);
    Bytes corrupt={0,1,2,3};
    error([&]{decoder.decode_into(corrupt.data(),corrupt.size(),nullptr,0);},CIX_STATUS_CODEC_ERROR);
    Bytes storage(256,17);error([&]{encoder.encode_into(storage.data(),storage.size(),storage.data(),storage.size());},CIX_STATUS_INVALID_ARGUMENT);
    return 0;
}catch(...){return 1;}}
