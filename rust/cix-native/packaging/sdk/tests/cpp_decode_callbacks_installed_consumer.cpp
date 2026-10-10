#include <cix_stream_callbacks.hpp>
#include <algorithm>
#include <cassert>
#include <cstring>
#include <iostream>
#include <vector>
struct CallbackFault {};
template<class Action> void rejects(Action action) {
    bool caught=false;
    try { action(); } catch(const cix::StatusError &) { caught=true; }
    catch(const std::runtime_error &) { caught=true; }
    assert(caught);
}
int main() {
    auto options=cix::Context::default_options();options.profile=CIX_PROFILE_FAST;options.workers=1;
    for(std::size_t length:{std::size_t(0),std::size_t(4096)}) {
        std::cerr << "roundtrip length=" << length << std::endl;
        std::vector<std::uint8_t> plain(length), archive;
        for(std::size_t i=0;i<length;++i) plain[i]=static_cast<std::uint8_t>(i*37);
        std::uint8_t input[7],output[5];std::size_t pos=0;
        cix::StreamEncoder encoder(options);
        cix::encode_callbacks(encoder,[&](std::uint8_t *p,std::size_t n)->std::size_t{
            n=std::min(n,plain.size()-pos);if(n)std::memcpy(p,plain.data()+pos,n);pos+=n;return n;
        },[&](const std::uint8_t *p,std::size_t n)->std::size_t{archive.insert(archive.end(),p,p+n);return n;},input,7,output,5);
        auto decode=[&](const std::vector<std::uint8_t>& bytes,cix::CallbackDecodeLimits caps){
            cix::StreamDecoder decoder(options);std::vector<std::uint8_t> restored;std::size_t at=0;
            auto result=cix::decode_callbacks(decoder,[&](std::uint8_t *p,std::size_t n)->std::size_t{
                n=std::min({n,std::size_t(3),bytes.size()-at});if(n)std::memcpy(p,bytes.data()+at,n);at+=n;return n;
            },[&](const std::uint8_t *p,std::size_t n)->std::size_t{
                assert(n);restored.push_back(*p);return 1;
            },input,7,output,5,caps);
            assert(result.input_bytes==bytes.size() && result.output_bytes==restored.size());return restored;
        };
        assert(decode(archive,{archive.size(),plain.size()})==plain);
        assert(decode(archive,{archive.size()+1,plain.size()+1})==plain);
        rejects([&]{decode(archive,{archive.size()-1,plain.size()});});
        if(length)rejects([&]{decode(archive,{archive.size(),plain.size()-1});});
        auto trailing=archive;trailing.push_back(42);
        rejects([&]{decode(trailing,{trailing.size(),plain.size()+1});});
        auto truncated=archive;truncated.pop_back();
        rejects([&]{decode(truncated,{archive.size(),plain.size()+1});});
        cix::StreamDecoder overread(options);
        rejects([&]{cix::decode_callbacks(overread,[](std::uint8_t*,std::size_t n)->std::size_t{return n+1;},
            [](const std::uint8_t*,std::size_t n)->std::size_t{return n;},input,7,output,5,{archive.size(),plain.size()});});
        for(int mode=0;mode<2 && length;++mode) {
            cix::StreamDecoder badwrite(options);std::size_t at=0;
            rejects([&]{cix::decode_callbacks(badwrite,[&](std::uint8_t*p,std::size_t n)->std::size_t{
                n=std::min(n,archive.size()-at);if(n)std::memcpy(p,archive.data()+at,n);at+=n;return n;
            },[&](const std::uint8_t*,std::size_t n)->std::size_t{return mode ? n+1 : 0;},input,7,output,5,{archive.size(),plain.size()});});
        }
        cix::StreamDecoder throwing_read(options);bool propagated=false;
        try {cix::decode_callbacks(throwing_read,[](std::uint8_t*,std::size_t)->std::size_t{throw CallbackFault{};},
            [](const std::uint8_t*,std::size_t n)->std::size_t{return n;},input,7,output,5,{archive.size(),plain.size()});}
        catch(const CallbackFault &){propagated=true;}assert(propagated);
        if(length) {
            cix::StreamDecoder throwing_write(options);std::size_t at=0;propagated=false;
            try {cix::decode_callbacks(throwing_write,[&](std::uint8_t*p,std::size_t n)->std::size_t{
                n=std::min(n,archive.size()-at);if(n)std::memcpy(p,archive.data()+at,n);at+=n;return n;
            },[](const std::uint8_t*,std::size_t)->std::size_t{throw CallbackFault{};},input,7,output,5,{archive.size(),plain.size()});}
            catch(const CallbackFault &){propagated=true;}assert(propagated);
        }
        cix::StreamDecoder invalid(options);bool invalid_scratch=false;
        try {cix::decode_callbacks(invalid,[](std::uint8_t*,std::size_t)->std::size_t{return 0;},
            [](const std::uint8_t*,std::size_t n)->std::size_t{return n;},input,7,input,1,{0,0});}
        catch(const std::invalid_argument &){invalid_scratch=true;}assert(invalid_scratch);
    }
    std::cerr << "CIX292_ALL_CALLBACK_CASES_PASS" << std::endl;
}
