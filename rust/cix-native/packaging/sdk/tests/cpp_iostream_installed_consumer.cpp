// Authored installed-consumer fixture; execution is separately admitted.
#include <cix_iostream.hpp>
#include <cassert>
#include <iostream>
#include <sstream>
#include <streambuf>
#include <string>

struct RejectOutput : std::streambuf {
    std::streamsize xsputn(const char *, std::streamsize) override { return 0; }
    int_type overflow(int_type) override { return traits_type::eof(); }
};
struct RejectFlush : std::stringbuf { int sync() override { return -1; } };
struct RejectInput : std::streambuf {
    std::streamsize xsgetn(char *, std::streamsize) override {
        throw std::ios_base::failure("injected read failure");
    }
};
template<class Action> void io_failure(Action action) {
    bool caught = false;
    try { action(); } catch (const std::ios_base::failure &) { caught = true; }
    assert(caught);
}
static const char *phase="startup";
int main() {
  try {
    auto options = cix::Context::default_options();
    options.profile=CIX_PROFILE_FAST; options.workers=1;
    for (std::size_t length : {std::size_t(0), std::size_t(4096), std::size_t(8193)}) {
        phase="roundtrip-encode"; std::cerr << "phase=" << phase << " length=" << length << std::endl;
        std::string plain(length, '\0');
        for (std::size_t i=0; i<length; ++i) plain[i]=static_cast<char>(i*37);
        std::istringstream source(plain); std::ostringstream encoded;
        auto sent=cix::encode_stream(source,encoded,{length,1048576},options);
        assert(sent.input_bytes==length && sent.output_bytes==encoded.str().size());
        phase="roundtrip-decode"; std::cerr << "phase=" << phase << std::endl;
        std::istringstream archive(encoded.str()); std::ostringstream restored;
        auto received=cix::decode_stream(archive,restored,{encoded.str().size(),length},options);
        assert(restored.str()==plain && received.input_bytes==encoded.str().size());
        assert(received.output_bytes==length);
        phase="exact-output-limit"; std::cerr << "phase=" << phase << std::endl;
        std::istringstream exact(plain); std::ostringstream exact_sink;
        cix::encode_stream(exact,exact_sink,{length,sent.output_bytes},options);
        assert(exact_sink.str()==encoded.str());
        phase="trailing-refusal"; std::cerr << "phase=" << phase << std::endl;
        std::istringstream trailing(encoded.str()+"x"); std::ostringstream ignored;
        bool trailing_rejected=false;
        try {cix::decode_stream(trailing,ignored,{encoded.str().size()+1,1048576},options);}
        catch(const cix::StatusError &error) {
            std::cerr << "trailing native refusal: " << error.what() << std::endl;
            trailing_rejected=true;
        }
        catch(const std::ios_base::failure &error) {
            std::cerr << "trailing stream refusal: " << error.what() << std::endl;
            trailing_rejected=true;
        }
        assert(trailing_rejected);
        if(length) {
            phase="input-limit"; std::cerr << "phase=" << phase << std::endl;
    std::istringstream capped(plain); std::ostringstream output;
            io_failure([&]{cix::encode_stream(capped,output,{length-1,1048576},options);});
            phase="decoded-output-limit"; std::cerr << "phase=" << phase << std::endl;
    std::istringstream capped_archive(encoded.str()); std::ostringstream decoded;
            io_failure([&]{cix::decode_stream(capped_archive,decoded,{encoded.str().size(),length-1},options);});
        }
        phase="truncated-native-error"; std::cerr << "phase=" << phase << std::endl;
    std::istringstream short_archive(encoded.str().substr(0,encoded.str().size()-1));
        std::ostringstream short_output; bool native_error=false;
        try {cix::decode_stream(short_archive,short_output,{1048576,1048576},options);}
        catch(const cix::StatusError &){native_error=true;}
        assert(native_error);
        phase="encoded-output-limit"; std::cerr << "phase=" << phase << std::endl;
    std::istringstream less_output(plain); std::ostringstream less_sink;
        io_failure([&]{cix::encode_stream(less_output,less_sink,{length,sent.output_bytes-1},options);});
    }
    phase="write-failure"; std::cerr << "phase=" << phase << std::endl;
    std::istringstream empty(""); RejectOutput rejected; std::ostream broken(&rejected);
    io_failure([&]{cix::encode_stream(empty,broken,{0,1048576},options);});
    phase="flush-failure"; std::cerr << "phase=" << phase << std::endl;
    std::istringstream empty2(""); RejectFlush flush; std::ostream flush_sink(&flush);
    io_failure([&]{cix::encode_stream(empty2,flush_sink,{0,1048576},options);});
    phase="read-failure"; std::cerr << "phase=" << phase << std::endl;
    RejectInput input; std::istream bad_source(&input); std::ostringstream output;
    io_failure([&]{cix::encode_stream(bad_source,output,{4096,1048576},options);});
    phase="EOF-exception-mask"; std::cerr << "phase=" << phase << std::endl;
    std::istringstream exception_eof("abc"); exception_eof.exceptions(std::ios::failbit|std::ios::badbit);
    std::ostringstream exception_encoded;
    cix::encode_stream(exception_eof,exception_encoded,{4096,1048576},options);
    std::istringstream exception_archive(exception_encoded.str()); std::ostringstream exception_restore;
    cix::decode_stream(exception_archive,exception_restore,{1048576,1048576},options);
    assert(exception_restore.str()=="abc");
    std::cerr << "CIX289_ALL_PHASES_PASS" << std::endl;
    return 0;
  } catch(const cix::StatusError &error) {
    std::cerr << "FAILED phase=" << phase << " native=" << error.what() << std::endl;
    return 1;
  } catch(const std::ios_base::failure &error) {
    std::cerr << "FAILED phase=" << phase << " stream=" << error.what() << std::endl;
    return 1;
  }
}
