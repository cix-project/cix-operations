// SPDX-License-Identifier: MIT
#include <cix_stream_callbacks.hpp>
#include <vector>
#include <algorithm>
#include <cstring>
using Bytes = std::vector<std::uint8_t>;
static void require(bool p) { if (!p) throw std::runtime_error("callback contract"); }
struct Marker {};
template<class E, class F> void fails(F f) {
    try { f(); } catch (const E &) { return; }
    throw std::runtime_error("expected failure");
}
static Bytes restore(const Bytes &archive, const cix_options_v1 &options) {
    cix_stream_decoder *raw=nullptr;
    require(cix_stream_decoder_create(&options,&raw)==CIX_STATUS_OK);
    struct Owner { cix_stream_decoder *p; ~Owner(){cix_stream_decoder_destroy(p);} } owner{raw};
    Bytes out; std::size_t pos=0;
    for (std::size_t calls=0;pos<archive.size() && calls<200000;++calls) {
        std::uint8_t buffer[5]; cix_stream_result_v1 p{};
        auto n=std::min<std::size_t>(7,archive.size()-pos);
        require(cix_stream_decoder_process(raw,archive.data()+pos,n,buffer,5,&p)==CIX_STATUS_OK);
        require(p.consumed<=n && p.produced<=5 && (p.consumed || p.produced));
        pos+=p.consumed; out.insert(out.end(),buffer,buffer+p.produced);
    }
    require(pos==archive.size());
    for (std::size_t calls=0;calls<200000;++calls) {
        std::uint8_t buffer[5]; cix_stream_result_v1 p{};
        require(cix_stream_decoder_finish(raw,buffer,5,&p)==CIX_STATUS_OK && p.produced<=5);
        out.insert(out.end(),buffer,buffer+p.produced);
        if(p.state==CIX_STREAM_FINISHED)return out;
        require(p.produced && out.size()<=1024*1024);
    }
    throw std::runtime_error("decode bound");
}
int main() {
    try {
        auto opts=cix::Context::default_options(); opts.profile=CIX_PROFILE_FAST; opts.workers=1;
        std::uint8_t in[13],out[3];
        auto eof=[](std::uint8_t*,std::size_t)->std::size_t{return 0;};
        auto sink=[](const std::uint8_t*,std::size_t n){return n;};
        for(auto size:{0u,4096u}) {
            Bytes original(size),archive; std::size_t pos=0,reads=0,writes=0;
            for(std::size_t i=0;i<size;++i)original[i]=static_cast<std::uint8_t>(i*37);
            cix::StreamEncoder encoder(opts);
            auto read=[&](std::uint8_t *p,std::size_t cap){
                require(++reads<200000); auto n=std::min({cap,original.size()-pos,std::size_t(1+reads%11)});
                if(n)std::memcpy(p,original.data()+pos,n); pos+=n; return n;
            };
            auto write=[&](const std::uint8_t *p,std::size_t n){
                require(++writes<200000 && n>0 && archive.size()<1024*1024);
                archive.push_back(*p);return std::size_t(1);
            };
            cix::encode_callbacks(encoder,read,write,in,13,out,3);
            require(pos==size && writes>0 && restore(archive,opts)==original);
        }
        cix::StreamEncoder encoder(opts);
        fails<std::invalid_argument>([&]{cix::encode_callbacks(encoder,eof,sink,in,0,out,3);});
        fails<std::invalid_argument>([&]{cix::encode_callbacks(encoder,eof,sink,in,13,in+1,3);});
        auto badread=[](std::uint8_t*,std::size_t n){return n+1;};
        fails<std::runtime_error>([&]{cix::encode_callbacks(encoder,badread,sink,in,13,out,3);});
        auto throwread=[](std::uint8_t*,std::size_t)->std::size_t{throw Marker{};};
        fails<Marker>([&]{cix::encode_callbacks(encoder,throwread,sink,in,13,out,3);});
        for(int kind=0;kind<3;++kind) {
            encoder.reset();std::size_t calls=0;
            auto write=[&](const std::uint8_t*,std::size_t n)->std::size_t {
                ++calls;if(kind==0)return 0;if(kind==1)return n+1;
                if(calls==1)return 1;throw Marker{};
            };
            if(kind==2)fails<Marker>([&]{cix::encode_callbacks(encoder,eof,write,in,13,out,3);});
            else fails<std::runtime_error>([&]{cix::encode_callbacks(encoder,eof,write,in,13,out,3);});
            require(calls>0);
        }
        cix::StreamEncoder moved(std::move(encoder));
        try { cix::encode_callbacks(encoder,eof,sink,in,13,out,3); }
        catch(const cix::StatusError &e){require(e.status()==CIX_STATUS_INVALID_ARGUMENT);return 0;}
        return 1;
    } catch(...) {return 1;}
}
