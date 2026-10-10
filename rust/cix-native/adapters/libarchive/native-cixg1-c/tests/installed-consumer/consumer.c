#include <cix_libarchive_c.h>
#include <archive.h>
#include <archive_entry.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
static unsigned char bytes[65536];
struct host {size_t count,offset;int code;};
static int write_host(void *context,const uint8_t *data,size_t n,size_t *written){
    struct host*h=context;if(h->code)return h->code;if(n>4)n=4;
    assert(n && h->count+n<=sizeof bytes);memcpy(bytes+h->count,data,n);h->count+=n;*written=n;return 0;
}
static int read_host(void *context,uint8_t *data,size_t n,size_t *read_count){
    struct host*h=context;size_t left=h->count-h->offset;if(n>left)n=left;if(n>9)n=9;
    if(n)memcpy(data,bytes+h->offset,n);h->offset+=n;*read_count=n;return 0;
}
static cix_la_error_v1 error_record(void){cix_la_error_v1 e={0};e.abi_version=1;e.struct_size=sizeof e;return e;}
int main(void){
    const unsigned char payload[]={0,255,37,0,13,10,42,128};
    cix_options_v1 options={0};assert(cix_options_v1_default(&options)==CIX_STATUS_OK);options.profile=CIX_PROFILE_FAST;options.workers=1;
    cix_la_limits_v1 cap={1,sizeof cap,65536,65536};cix_la_error_v1 error=error_record();
    cix_la_handle *encoder=NULL;struct host output={0};
    assert(cix_la_encoder_create(&options,&cap,write_host,&output,&encoder,&error)==CIX_LA_OK);
    struct archive*writer=archive_write_new();assert(writer);
    assert(archive_write_set_format_pax_restricted(writer)==ARCHIVE_OK);assert(archive_write_set_bytes_per_block(writer,512)==ARCHIVE_OK);
    assert(cix_la_open(encoder,writer)==CIX_LA_OK);
    for(int index=0;index<2;++index){struct archive_entry*entry=archive_entry_new();assert(entry);
        archive_entry_set_pathname(entry,index?"empty.bin":"binary.bin");archive_entry_set_filetype(entry,AE_IFREG);archive_entry_set_perm(entry,0600);
        archive_entry_set_size(entry,index?0:sizeof payload);assert(cix_la_check_archive_result(encoder,archive_write_header(writer,entry))==CIX_LA_OK);archive_entry_free(entry);
        if(!index)assert(archive_write_data(writer,payload,sizeof payload)==sizeof payload);}
    assert(cix_la_encoder_finish(encoder,archive_write_close(writer))==CIX_LA_OK);archive_write_free(writer);cix_la_destroy(encoder);
    cix_la_handle*decoder=NULL;cap.input_bytes=output.count;
    assert(cix_la_decoder_create(&options,&cap,read_host,&output,&decoder,&error)==CIX_LA_OK);
    struct archive*reader=archive_read_new();assert(reader);assert(archive_read_support_format_tar(reader)==ARCHIVE_OK);assert(archive_read_support_filter_none(reader)==ARCHIVE_OK);
    assert(cix_la_open(decoder,reader)==CIX_LA_OK);struct archive_entry*entry=NULL;int rc,index=0;
    while((rc=archive_read_next_header(reader,&entry))==ARCHIVE_OK){assert(index<2);
        assert(strcmp(archive_entry_pathname(entry),index?"empty.bin":"binary.bin")==0);
        unsigned char restored[16];la_ssize_t n=archive_read_data(reader,restored,sizeof restored);
        assert(n==(index?0:(la_ssize_t)sizeof payload));if(!index)assert(memcmp(restored,payload,sizeof payload)==0);
        assert(archive_read_data(reader,restored,1)==0);++index;}
    assert(rc==ARCHIVE_EOF && index==2);assert(cix_la_decoder_complete(decoder,rc)==CIX_LA_OK);
    assert(archive_read_close(reader)==ARCHIVE_OK);archive_read_free(reader);cix_la_destroy(decoder);
    output.count=output.offset=0;output.code=42;cap.input_bytes=65536;
    assert(cix_la_encoder_create(&options,&cap,write_host,&output,&encoder,&error)==CIX_LA_OK);
    writer=archive_write_new();assert(writer);assert(archive_write_set_format_pax_restricted(writer)==ARCHIVE_OK);assert(cix_la_open(encoder,writer)==CIX_LA_OK);
    rc=archive_write_close(writer);cix_la_status status=rc==ARCHIVE_OK?cix_la_encoder_finish(encoder,rc):cix_la_check_archive_result(encoder,rc);
    assert(status==CIX_LA_CALLBACK_ERROR);assert(cix_la_get_error(encoder,&error)==CIX_LA_OK && error.callback_code==42);
    archive_write_free(writer);cix_la_destroy(encoder);fprintf(stderr,"CIX300_INSTALLED_C_SHARED_PACKAGE_PASS\n");return 0;
}
