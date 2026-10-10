#include "cix_libarchive_c.h"
#include <archive.h>
#include <archive_entry.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
static unsigned char encoded[1048576];
struct io {size_t used,at;int fault;};
static cix_la_error_v1 error_record(void){cix_la_error_v1 e={0};e.abi_version=CIX_LA_ABI_V1;e.struct_size=sizeof e;return e;}
static cix_la_limits_v1 limits(uint64_t in,uint64_t out){cix_la_limits_v1 l={CIX_LA_ABI_V1,sizeof l,in,out};return l;}
static cix_options_v1 options(void){cix_options_v1 o={0};assert(cix_options_v1_default(&o)==CIX_STATUS_OK);o.profile=CIX_PROFILE_FAST;o.workers=1;return o;}
static int write_bytes(void *context,const uint8_t *data,size_t offered,size_t *count){
    struct io *io=context;if(io->fault==1)return 73;if(io->fault==2){*count=offered+1;return 0;}
    size_t n=offered<3?offered:3;assert(n && io->used+n<=sizeof encoded);memcpy(encoded+io->used,data,n);io->used+=n;*count=n;return 0;
}
static int read_bytes(void *context,uint8_t *data,size_t offered,size_t *count){
    struct io *io=context;if(io->fault==1)return 91;if(io->fault==2){*count=offered+1;return 0;}
    size_t n=io->used-io->at;if(n>offered)n=offered;if(n>7)n=7;if(n)memcpy(data,encoded+io->at,n);io->at+=n;*count=n;return 0;
}
static cix_la_status create_tar(const unsigned char *plain,size_t length,struct io *io,cix_la_limits_v1 cap,cix_la_error_v1 *error){
    cix_la_handle *h=NULL;cix_options_v1 o=options();cix_la_status status=cix_la_encoder_create(&o,&cap,write_bytes,io,&h,error);if(status!=CIX_LA_OK)return status;
    struct archive *writer=archive_write_new();assert(writer);
    assert(archive_write_set_format_pax_restricted(writer)==ARCHIVE_OK);assert(archive_write_set_bytes_per_block(writer,512)==ARCHIVE_OK);
    status=cix_la_open(h,writer);
    for(int index=0;status==CIX_LA_OK && index<2;++index){
        struct archive_entry *entry=archive_entry_new();assert(entry);
        archive_entry_set_pathname(entry,index?"empty.bin":"binary.bin");archive_entry_set_filetype(entry,AE_IFREG);
        archive_entry_set_perm(entry,0600);archive_entry_set_size(entry,index?0:(la_int64_t)length);
        status=cix_la_check_archive_result(h,archive_write_header(writer,entry));archive_entry_free(entry);
        if(status==CIX_LA_OK && !index && length){
            la_ssize_t n=archive_write_data(writer,plain,length);
            if(n!=(la_ssize_t)length)status=cix_la_check_archive_result(h,ARCHIVE_FATAL);
        }
    }
    if(status==CIX_LA_OK)status=cix_la_encoder_finish(h,archive_write_close(writer));
    assert(cix_la_get_error(h,error)==CIX_LA_OK);
    if(status!=CIX_LA_OK){assert(error->status==status);assert(cix_la_encoder_finish(h,ARCHIVE_OK)==status);}
    archive_write_free(writer);cix_la_destroy(h);return status;
}
static cix_la_status read_tar(const unsigned char *plain,size_t length,struct io *io,cix_la_limits_v1 cap,cix_la_error_v1 *error){
    cix_la_handle *h=NULL;cix_options_v1 o=options();cix_la_status status=cix_la_decoder_create(&o,&cap,read_bytes,io,&h,error);if(status!=CIX_LA_OK)return status;
    struct archive *reader=archive_read_new();assert(reader);assert(archive_read_support_format_tar(reader)==ARCHIVE_OK);
    assert(archive_read_support_filter_none(reader)==ARCHIVE_OK);status=cix_la_open(h,reader);
    int index=0,rc=ARCHIVE_FATAL;struct archive_entry *entry=NULL;
    while(status==CIX_LA_OK && (rc=archive_read_next_header(reader,&entry))==ARCHIVE_OK){
        assert(index<2 && strcmp(archive_entry_pathname(entry),index?"empty.bin":"binary.bin")==0);
        assert(archive_entry_filetype(entry)==AE_IFREG && archive_entry_size(entry)==(index?0:(la_int64_t)length));
        size_t at=0;unsigned char buffer[5];
        for(;;){la_ssize_t n=archive_read_data(reader,buffer,sizeof buffer);
            if(n<0){status=cix_la_check_archive_result(h,ARCHIVE_FATAL);break;}
            if(!n)break;assert(!index && at+(size_t)n<=length && memcmp(buffer,plain+at,(size_t)n)==0);at+=(size_t)n;}
        if(status==CIX_LA_OK)assert(at==(index?0:length));++index;
    }
    if(status==CIX_LA_OK){status=cix_la_decoder_complete(h,rc);if(status==CIX_LA_OK)assert(index==2);}
    assert(cix_la_get_error(h,error)==CIX_LA_OK);
    cix_la_counts_v1 counts={CIX_LA_ABI_V1,sizeof counts,0,0};assert(cix_la_get_counts(h,&counts)==CIX_LA_OK);
    counts.struct_size=1;assert(cix_la_get_counts(h,&counts)==CIX_LA_INVALID_ARGUMENT);
    if(status==CIX_LA_OK)assert(counts.input_bytes==io->used);
    else{assert(error->status==status);assert(cix_la_decoder_complete(h,ARCHIVE_EOF)==status);}
    archive_read_free(reader);cix_la_destroy(h);return status;
}
int main(void){
    unsigned char plain[4096];for(size_t i=0;i<sizeof plain;++i)plain[i]=(unsigned char)(i*37);
    for(size_t length=0;length<=4096;length+=4096){
        fprintf(stderr,"C ABI tar roundtrip length=%zu\n",length);
        struct io io={0};cix_la_error_v1 error=error_record();
        assert(create_tar(plain,length,&io,limits(1048576,1048576),&error)==CIX_LA_OK);size_t encoded_size=io.used;
        assert(read_tar(plain,length,&io,limits(encoded_size,1048576),&error)==CIX_LA_OK);
        io.at=0;assert(read_tar(plain,length,&io,limits(encoded_size-1,1048576),&error)!=CIX_LA_OK);
        io.at=0;assert(read_tar(plain,length,&io,limits(encoded_size,1),&error)!=CIX_LA_OK);
        io.at=0;--io.used;assert(read_tar(plain,length,&io,limits(encoded_size,1048576),&error)==CIX_LA_NATIVE_ERROR);
        assert(error.native_status!=CIX_STATUS_OK && error.message[0]);
        io.at=0;io.used=encoded_size;encoded[io.used++]=42;assert(read_tar(plain,length,&io,limits(io.used,1048576),&error)!=CIX_LA_OK);
        io.at=0;io.used=encoded_size;io.fault=1;assert(read_tar(plain,length,&io,limits(1048576,1048576),&error)==CIX_LA_CALLBACK_ERROR);assert(error.callback_code==91);
        io.at=0;io.fault=2;assert(read_tar(plain,length,&io,limits(1048576,1048576),&error)==CIX_LA_BRIDGE_ERROR);
        io.used=io.at=0;io.fault=1;assert(create_tar(plain,length,&io,limits(1048576,1048576),&error)==CIX_LA_CALLBACK_ERROR);assert(error.callback_code==73);
        io.used=0;io.fault=2;assert(create_tar(plain,length,&io,limits(1048576,1048576),&error)==CIX_LA_BRIDGE_ERROR);
        io.used=0;io.fault=0;assert(create_tar(plain,length,&io,limits(1,1048576),&error)!=CIX_LA_OK);
        io.used=0;assert(create_tar(plain,length,&io,limits(1048576,1),&error)!=CIX_LA_OK);
    }
    cix_options_v1 o=options();cix_la_limits_v1 cap=limits(1024,1024);cix_la_error_v1 error=error_record();
    struct io io={0};cix_la_handle *h=(cix_la_handle *)(uintptr_t)1;cap.struct_size=1;
    assert(cix_la_encoder_create(&o,&cap,write_bytes,&io,&h,&error)==CIX_LA_INVALID_ARGUMENT && h==NULL);
    cap=limits(1024,1024);o.abi_version=0;assert(cix_la_encoder_create(&o,&cap,write_bytes,&io,&h,&error)==CIX_LA_NATIVE_ERROR && h==NULL && error.native_status!=CIX_STATUS_OK);
    o=options();error=error_record();assert(cix_la_encoder_create(&o,&cap,write_bytes,&io,&h,&error)==CIX_LA_OK);
    assert(cix_la_encoder_finish(h,ARCHIVE_FATAL)==CIX_LA_ARCHIVE_ERROR);assert(cix_la_get_error(h,&error)==CIX_LA_OK && error.archive_status==ARCHIVE_FATAL);
    assert(cix_la_check_archive_result(h,ARCHIVE_OK)==CIX_LA_ARCHIVE_ERROR);error.abi_version=99;assert(cix_la_get_error(h,&error)==CIX_LA_INVALID_ARGUMENT);
    cix_la_destroy(h);cix_la_destroy(NULL);fprintf(stderr,"CIX298_C_ABI_LIBARCHIVE_CASES_PASS\n");return 0;
}
