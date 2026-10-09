// SPDX-License-Identifier: MIT
#include <cix_dictionary.hpp>
#include <vector>
#include <type_traits>
#include <cstring>
using Bytes=std::vector<std::uint8_t>;
static_assert(!std::is_copy_constructible<cix::ZstdDictionary>::value,"move only");
static_assert(!std::is_copy_assignable<cix::ZstdDictionary>::value,"move only");
static_assert(std::is_nothrow_move_constructible<cix::ZstdDictionary>::value,"noexcept move");
static_assert(std::is_nothrow_move_assignable<cix::ZstdDictionary>::value,"noexcept move");
static void require(bool p){if(!p)throw std::runtime_error("dictionary contract");}
template<class F>void error(F f,cix_status expected){try{f();}catch(const cix::StatusError&e){require(e.status()==expected);return;}throw std::runtime_error("missing native error");}
int main(){try{
    constexpr std::uint64_t memory=16*1024*1024;
    Bytes dict(1024),input(4096);for(std::size_t i=0;i<dict.size();++i)dict[i]=static_cast<std::uint8_t>(i*37);
    for(std::size_t i=0;i<input.size();++i)input[i]=dict[i%dict.size()];
    cix::ZstdDictionary first(dict.data(),dict.size(),memory);auto id=first.identity();
    auto size=first.bytes(nullptr,0);require(size.status==CIX_STATUS_OUTPUT_TOO_SMALL && size.written==dict.size());
    std::uint8_t sentinel[1]={91};auto small=first.bytes(sentinel,1);require(small.status==CIX_STATUS_OUTPUT_TOO_SMALL && small.written==dict.size() && sentinel[0]==91);
    Bytes exported(size.written);auto copied=first.bytes(exported.data(),exported.size());require(copied.status==CIX_STATUS_OK && copied.written==dict.size() && exported==dict);
    cix::ZstdDictionary moved(std::move(first));error([&]{first.identity();},CIX_STATUS_INVALID_ARGUMENT);
    cix::ZstdDictionary owner(dict.data(),dict.size(),memory);owner=std::move(moved);error([&]{moved.bytes(nullptr,0);},CIX_STATUS_INVALID_ARGUMENT);owner=std::move(owner);
    auto actual=owner.identity();require(actual.zstd_id==id.zstd_id && std::memcmp(actual.sha256,id.sha256,32)==0);
    auto opts=cix::ZstdDictionary::options(3,1024*1024,memory);
    auto required=owner.encode(opts,input.data(),input.size(),nullptr,0);require(required.status==CIX_STATUS_OUTPUT_TOO_SMALL && required.written>0);
    Bytes frame(required.written);auto encoded=owner.encode(opts,input.data(),input.size(),frame.data(),frame.size());require(encoded.status==CIX_STATUS_OK && encoded.written==frame.size());
    small=owner.encode(opts,input.data(),input.size(),sentinel,1);require(small.status==CIX_STATUS_OUTPUT_TOO_SMALL && small.written==frame.size() && sentinel[0]==91);
    required=owner.decode(opts,id,frame.data(),frame.size(),nullptr,0);require(required.status==CIX_STATUS_OUTPUT_TOO_SMALL && required.written==input.size());
    Bytes output(required.written);auto decoded=owner.decode(opts,id,frame.data(),frame.size(),output.data(),output.size());require(decoded.status==CIX_STATUS_OK && decoded.written==input.size() && output==input);
    cix_zstd_dictionary *raw=nullptr;require(cix_zstd_dictionary_create_v1(exported.data(),exported.size(),memory,&raw)==CIX_STATUS_OK);
    struct RawOwner{cix_zstd_dictionary*p;~RawOwner(){cix_zstd_dictionary_free(p);}} independent{raw};
    std::size_t written=0;Bytes restored(input.size());require(cix_zstd_dictionary_decode_v1(raw,&opts,&id,frame.data(),frame.size(),restored.data(),restored.size(),&written)==CIX_STATUS_OK && written==input.size() && restored==input);
    auto wrong=id;wrong.sha256[0]^=1;error([&]{owner.decode(opts,wrong,frame.data(),frame.size(),output.data(),output.size());},CIX_STATUS_CODEC_ERROR);
    auto invalid=opts;invalid.reserved=1;error([&]{owner.encode(invalid,input.data(),input.size(),frame.data(),frame.size());},CIX_STATUS_INVALID_OPTIONS);
    const std::size_t invalid_sizes[]={dict.size()+1};error([&]{auto rejected=cix::ZstdDictionary::train(dict.data(),dict.size(),invalid_sizes,1,256,memory);},CIX_STATUS_INVALID_ARGUMENT);
    return 0;
}catch(...){return 1;}}
