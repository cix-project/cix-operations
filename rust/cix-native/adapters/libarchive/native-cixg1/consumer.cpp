#include "cix_libarchive.hpp"
#include <archive_entry.h>
#include <cassert>
#include <cstring>
#include <iostream>
#include <memory>
#include <vector>
struct HostFault {};
using Writer=std::unique_ptr<archive,decltype(&archive_write_free)>;
using Reader=std::unique_ptr<archive,decltype(&archive_read_free)>;
using Entry=std::unique_ptr<archive_entry,decltype(&archive_entry_free)>;
static cix_options_v1 options(){cix_options_v1 o{};cix_libarchive::native_check(cix_options_v1_default(&o));o.profile=CIX_PROFILE_FAST;o.workers=1;return o;}
template<class Action>static void rejects(Action action){bool rejected=false;try{action();}catch(const std::runtime_error&){rejected=true;}assert(rejected);}
static std::vector<std::uint8_t> create(const std::vector<std::uint8_t>&plain,cix_libarchive::Limits limits={1048576,1048576},int fault=0){
    std::vector<std::uint8_t> encoded;
    cix_libarchive::EncoderSink sink(options(),limits,[&](const std::uint8_t*p,std::size_t n)->std::size_t{
        if(fault==1)return 0;if(fault==2)return n+1;if(fault==3)throw HostFault{};
        n=std::min(n,std::size_t(3));encoded.insert(encoded.end(),p,p+n);return n;
    });
    Writer writer(archive_write_new(),&archive_write_free);assert(writer);
    assert(archive_write_set_format_pax_restricted(writer.get())==ARCHIVE_OK);
    assert(archive_write_set_bytes_per_block(writer.get(),512)==ARCHIVE_OK);
    assert(sink.open(writer.get())==ARCHIVE_OK);
    for(int i=0;i<2;++i){
        Entry entry(archive_entry_new(),&archive_entry_free);assert(entry);
        archive_entry_set_pathname(entry.get(),i?"empty.bin":"binary.bin");
        archive_entry_set_filetype(entry.get(),AE_IFREG);archive_entry_set_perm(entry.get(),0600);
        archive_entry_set_size(entry.get(),i?0:static_cast<la_int64_t>(plain.size()));
        if(archive_write_header(writer.get(),entry.get())!=ARCHIVE_OK){sink.rethrow_error();throw std::runtime_error("tar header");}
        if(!i && !plain.empty() && archive_write_data(writer.get(),plain.data(),plain.size())!=static_cast<la_ssize_t>(plain.size())){
            sink.rethrow_error();throw std::runtime_error("tar payload");
        }
    }
    const int closed=archive_write_close(writer.get());sink.rethrow_error();sink.finish(closed);return encoded;
}
static void restore(const std::vector<std::uint8_t>&encoded,const std::vector<std::uint8_t>&plain,
                    cix_libarchive::Limits limits={1048576,1048576},int fault=0){
    std::size_t at=0;
    cix_libarchive::DecoderSource source(options(),limits,[&](std::uint8_t*p,std::size_t n)->std::size_t{
        if(fault==1)return n+1;if(fault==2)throw HostFault{};
        n=std::min({n,std::size_t(7),encoded.size()-at});if(n)std::memcpy(p,encoded.data()+at,n);at+=n;return n;
    });
    Reader reader(archive_read_new(),&archive_read_free);assert(reader);
    assert(archive_read_support_format_tar(reader.get())==ARCHIVE_OK);
    assert(archive_read_support_filter_none(reader.get())==ARCHIVE_OK);
    if(source.open(reader.get())!=ARCHIVE_OK){source.rethrow_error();throw std::runtime_error("tar reader open");}
    archive_entry*entry=nullptr;int status=0,count=0;
    while((status=archive_read_next_header(reader.get(),&entry))==ARCHIVE_OK){
        assert(count<2);assert(std::strcmp(archive_entry_pathname(entry),count?"empty.bin":"binary.bin")==0);
        assert(archive_entry_filetype(entry)==AE_IFREG);
        const auto size=count?std::size_t(0):plain.size();assert(archive_entry_size(entry)==static_cast<la_int64_t>(size));
        std::vector<std::uint8_t> actual;std::uint8_t buffer[5];
        for(;;){const auto n=archive_read_data(reader.get(),buffer,sizeof buffer);
            if(n<0){source.rethrow_error();throw std::runtime_error("tar payload read");}
            if(!n)break;assert(actual.size()+static_cast<std::size_t>(n)<=size);actual.insert(actual.end(),buffer,buffer+n);}
        assert(actual==(count?std::vector<std::uint8_t>{}:plain));++count;
    }
    source.rethrow_error();if(status!=ARCHIVE_EOF)throw std::runtime_error("tar EOF");assert(count==2);
    source.complete(status);
    if(archive_read_close(reader.get())!=ARCHIVE_OK)throw std::runtime_error("tar close");
    assert(source.input_bytes()==encoded.size());
}
int main(){
  try {
    for(std::size_t length:{std::size_t(0),std::size_t(4096)}){
        std::cerr<<"native-libarchive roundtrip length="<<length<<std::endl;
        std::vector<std::uint8_t> plain(length);for(std::size_t i=0;i<length;++i)plain[i]=static_cast<std::uint8_t>(i*37);
        const auto encoded=create(plain);restore(encoded,plain);
        restore(encoded,plain,{encoded.size(),1048576});
        rejects([&]{restore(encoded,plain,{encoded.size()-1,1048576});});
        rejects([&]{restore(encoded,plain,{1048576,1});});
        rejects([&]{create(plain,{1,1048576});});
        rejects([&]{create(plain,{1048576,1});});
        auto trailing=encoded;trailing.push_back(42);rejects([&]{restore(trailing,plain);});
        auto truncated=encoded;truncated.pop_back();rejects([&]{restore(truncated,plain);});
        rejects([&]{create(plain,{1048576,1048576},1);});
        rejects([&]{create(plain,{1048576,1048576},2);});
        rejects([&]{restore(encoded,plain,{1048576,1048576},1);});
        bool propagated=false;try{create(plain,{1048576,1048576},3);}catch(const HostFault&){propagated=true;}assert(propagated);
        propagated=false;try{restore(encoded,plain,{1048576,1048576},2);}catch(const HostFault&){propagated=true;}assert(propagated);
    }
    cix_libarchive::EncoderSink incomplete(options(),{1048576,1048576},[](const std::uint8_t*,std::size_t n){return n;});
    rejects([&]{incomplete.finish(ARCHIVE_FATAL);});
    std::cerr<<"CIX296_NATIVE_LIBARCHIVE_HOST_CASES_PASS"<<std::endl;return 0;
  }catch(const std::exception&error){std::cerr<<"FAILED "<<error.what()<<std::endl;return 1;}
}
